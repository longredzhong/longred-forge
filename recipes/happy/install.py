"""Install the npm-distributed Happy CLI into the conda prefix.

Usage (invoked per-platform by recipe.yaml): install.py <os> <cpu>
  os: linux | darwin | win32      cpu: x64 | arm64

rattler-build strips the npm tarball's single top-level `package/` directory,
so the build directory itself is the package root (package.json sits there
alongside rattler's own script scaffolding, which must not be packaged).

Runs npm install for the *target* platform so cross-builds pick the correct
per-platform optional dependencies. Command shims are placed manually because
npm's global bin linking is host-dependent and relative ESM imports inside
the installed package tree require executing from there.
"""
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

VALID_OS = {"linux", "darwin", "win32"}
VALID_CPU = {"x64", "arm64"}
NPM_INSTALL_ARGS = (
    "install",
    "--omit=dev",
    "--ignore-scripts",
    "--no-audit",
    "--no-fund",
    "--loglevel=error",
)
# rattler-build scaffolding shares the build directory with the unpacked package.
RATTLER_SCAFFOLD = {
    "conda_build.sh",
    "conda_build.bat",
    "conda_build.log",
    "build_env.sh",
    "build_env.bat",
    ".source_info.json",
}
# Static TypeScript declarations and sourcemaps are unused by Node at runtime
# and account for ~35k files in the dependency tree.
PRUNABLE_SUFFIXES = (".map", ".d.ts", ".d.cts", ".d.mts")


def fail(message):
    """Print an error message to stderr and exit nonzero."""
    print(f"install.py: {message}", file=sys.stderr)
    sys.exit(1)


def parse_target_args(argv):
    """Validate and return the target (os_name, cpu) pair from CLI arguments."""
    if len(argv) != 3:
        fail("expected exactly two arguments: <os> <cpu>")
    os_name, cpu = argv[1], argv[2]
    if os_name not in VALID_OS or cpu not in VALID_CPU:
        fail(f"unexpected platform arguments: {os_name!r} {cpu!r}")
    return os_name, cpu


def load_manifest(source_dir):
    """Load package.json and return validated (package_parts, bins_mapping)."""
    manifest_path = os.path.join(source_dir, "package.json")
    if not os.path.isfile(manifest_path):
        fail("unpacked npm package not found (expected package.json in the build directory)")
    with open(manifest_path, "r", encoding="utf-8") as handle:
        manifest = json.load(handle)

    package_name = manifest.get("name")
    if not isinstance(package_name, str) or not package_name.strip():
        fail("package manifest lacks a valid name")
    package_parts = [part for part in package_name.strip().split("/") if part]
    if not package_parts or any(part in {".", ".."} for part in package_parts):
        fail(f"unsupported package name: {package_name!r}")

    bins = manifest.get("bin")
    if isinstance(bins, str) and bins.strip():
        bins = {package_parts[-1]: bins}
    if not isinstance(bins, dict) or not bins:
        fail("package manifest lacks a bin mapping")
    return package_parts, bins


def strip_dev_dependencies(source_dir):
    """Drop development-only entries that npm still resolves from the registry."""
    manifest_path = os.path.join(source_dir, "package.json")
    with open(manifest_path, encoding="utf-8") as handle:
        manifest = json.load(handle)
    if "devDependencies" not in manifest:
        return
    del manifest["devDependencies"]
    with open(manifest_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2)
        handle.write("\n")


def unpack_bundled_tools(source_dir, os_name, cpu):
    """Unpack the bundled tools for the target platform."""
    platform_dir = f"{cpu}-{os_name}"
    archives = os.path.join(source_dir, "tools", "archives")
    unpacked = os.path.join(source_dir, "tools", "unpacked")
    os.makedirs(unpacked, exist_ok=True)
    names = [f"difftastic-{platform_dir}.tar.gz", f"ripgrep-{platform_dir}.tar.gz"]
    if os_name == "darwin":
        names.append(f"happy-capability-{platform_dir}.tar.gz")
    for name in names:
        archive = os.path.join(archives, name)
        if not os.path.isfile(archive):
            fail(f"bundled tool archive not found: {name}")
        with tarfile.open(archive, "r:gz") as handle:
            handle.extractall(unpacked, filter="data")
    if os_name != "win32":
        for entry in Path(unpacked).iterdir():
            if entry.is_file() and entry.suffix != ".node":
                entry.chmod(entry.stat().st_mode | 0o755)
    if os.path.isdir(archives):
        # Only the unpacked runtime is needed; keeping every platform's archives
        # would make the package an order of magnitude larger.
        shutil.rmtree(archives)


def install_dependencies(source_dir, os_name, cpu):
    """Run npm install for the target os/cpu without lifecycle scripts."""
    npm = shutil.which("npm")
    if not npm:
        fail("npm was not found on PATH")
    subprocess.run(
        [npm, *NPM_INSTALL_ARGS, f"--os={os_name}", f"--cpu={cpu}"],
        cwd=source_dir,
        check=True,
    )


def prune_non_runtime_files(root_dir):
    """Remove static sourcemap and declaration files and directories they empty."""
    pruned_dirs = set()
    for dirpath, dirnames, filenames in os.walk(root_dir, topdown=False, followlinks=False):
        removed = any(os.path.join(dirpath, name) in pruned_dirs for name in dirnames)
        for filename in filenames:
            if filename.endswith(PRUNABLE_SUFFIXES):
                path = os.path.join(dirpath, filename)
                if not os.path.islink(path):
                    os.unlink(path)
                    removed = True
        if removed and dirpath != root_dir and not os.listdir(dirpath):
            os.rmdir(dirpath)
            pruned_dirs.add(dirpath)


def remove_symlinks(root_dir):
    """Remove symlinks from the copied tree for Windows targets."""
    for dirpath, dirnames, filenames in os.walk(root_dir, topdown=False, followlinks=False):
        for name in filenames + dirnames:
            path = os.path.join(dirpath, name)
            if os.path.islink(path):
                os.unlink(path)


def copy_package_tree(source_dir, target_dir):
    """Install unpacked package and node_modules into the prefix, pruning non-runtime files."""
    src_node_modules = os.path.join(source_dir, "node_modules")
    if not os.path.isdir(src_node_modules):
        fail("npm install did not produce node_modules inside the package")

    source_root = os.path.abspath(source_dir)
    os.makedirs(os.path.dirname(target_dir), exist_ok=True)
    # Keep LICENSE and top-level metadata in source_dir for rattler-build's license_file check.
    shutil.copytree(
        source_dir,
        target_dir,
        dirs_exist_ok=True,
        ignore=lambda current, names: {
            name
            for name in names
            if name in RATTLER_SCAFFOLD
            or (os.path.abspath(current) == source_root and name == "node_modules")
        },
    )
    dst_node_modules = os.path.join(target_dir, "node_modules")
    if os.path.exists(dst_node_modules):
        shutil.rmtree(dst_node_modules)
    # Move node_modules as a single directory instead of copying ~60k small files.
    shutil.move(src_node_modules, dst_node_modules)
    prune_non_runtime_files(target_dir)


def write_bin_shim(os_name, prefix, package_parts, name, relative, target_dir):
    """Create a relocatable wrapper script pointing into the installed package tree."""
    if not isinstance(name, str) or not name or "/" in name or "\\" in name:
        fail(f"unsupported bin command name: {name!r}")
    if not isinstance(relative, str) or not relative:
        fail(f"unsupported bin entry for {name!r}")
    normalized = relative.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    if not normalized or normalized.startswith(("/", "../")):
        fail(f"unsupported bin target for {name!r}: {relative!r}")

    target_root = Path(target_dir).resolve()
    target_path = (target_root / Path(*normalized.split("/"))).resolve()
    if not target_path.is_relative_to(target_root) or not target_path.is_file():
        fail(f"declared bin target is missing or escapes package root: {normalized}")
    rel_inside_pkg = target_path.relative_to(target_root).as_posix()

    if os_name == "win32":
        scripts_dir = os.path.join(prefix, "Scripts")
        os.makedirs(scripts_dir, exist_ok=True)
        package_subpath = "\\".join(package_parts)
        backslash = rel_inside_pkg.replace("/", "\\")
        shim = os.path.join(scripts_dir, f"{name}.cmd")
        with open(shim, "w", encoding="ascii", newline="") as handle:
            handle.write("@ECHO off\r\n")
            handle.write(
                f'node "%~dp0..\\node_modules\\{package_subpath}\\{backslash}" %*\r\n'
            )
        return

    bin_dir = os.path.join(prefix, "bin")
    os.makedirs(bin_dir, exist_ok=True)
    dest = os.path.join(bin_dir, name)
    relative_target = os.path.relpath(
        os.path.join(target_dir, *rel_inside_pkg.split("/")), bin_dir
    ).replace(os.sep, "/")
    with open(dest, "w", encoding="ascii", newline="\n") as handle:
        handle.write("#!/bin/sh\n")
        handle.write(f'exec node "$(dirname "$0")/{relative_target}" "$@"\n')
    os.chmod(dest, 0o755)


def main():
    """Install happy and its relocatable command shims into PREFIX."""
    os_name, cpu = parse_target_args(sys.argv)
    prefix = os.environ.get("PREFIX")
    if not prefix:
        fail("PREFIX environment variable is not set")

    source_dir = os.getcwd()
    package_parts, bins = load_manifest(source_dir)
    strip_dev_dependencies(source_dir)
    install_dependencies(source_dir, os_name, cpu)
    unpack_bundled_tools(source_dir, os_name, cpu)

    if os_name == "win32":
        target_dir = os.path.join(prefix, "node_modules", *package_parts)
    else:
        target_dir = os.path.join(prefix, "lib", "node_modules", *package_parts)
    copy_package_tree(source_dir, target_dir)
    if os_name == "win32":
        remove_symlinks(target_dir)

    for name, relative in bins.items():
        write_bin_shim(os_name, prefix, package_parts, name, relative, target_dir)


if __name__ == "__main__":
    main()
