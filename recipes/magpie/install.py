"""Install the self-contained magpie CLI for the target platform."""
import os
import shutil
import stat
import sys

SOURCE_BY_PLATFORM = {
    "linux-64": "magpie-cli-linux-amd64",
    "linux-aarch64": "magpie-cli-linux-arm64",
    "osx-arm64": "magpie-cli-darwin-arm64",
    "win-64": "magpie-cli-windows-amd64.exe",
}


def main():
    prefix = os.environ.get("PREFIX")
    if not prefix:
        sys.exit("PREFIX environment variable is not set")
    target_platform = os.environ.get("target_platform")
    source_name = SOURCE_BY_PLATFORM.get(target_platform)
    if not source_name:
        sys.exit(f"Unsupported target platform: {target_platform}")

    source_file = next(
        (
            path
            for path in (source_name, f"./{source_name}", os.path.join(".", source_name))
            if os.path.isfile(path)
        ),
        None,
    )
    if not source_file:
        sys.exit(f"Missing upstream executable: {source_name}")

    is_windows = target_platform.startswith("win")
    bin_dir = os.path.join(prefix, "Scripts" if is_windows else "bin")
    os.makedirs(bin_dir, exist_ok=True)
    dest_file = os.path.join(bin_dir, "magpie.exe" if is_windows else "magpie")
    shutil.copy2(source_file, dest_file)
    if not is_windows:
        os.chmod(
            dest_file,
            os.stat(dest_file).st_mode
            | stat.S_IEXEC
            | stat.S_IXUSR
            | stat.S_IXGRP
            | stat.S_IXOTH,
        )


if __name__ == "__main__":
    main()
