"""Verify recipe install scripts make upstream binaries executable in the prefix."""
import gzip
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

RECIPES = Path(__file__).resolve().parents[1] / 'recipes'


def load_install_module(recipe):
    path = RECIPES / recipe / 'install.py'
    spec = importlib.util.spec_from_file_location(f'test_{recipe}_install', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class InstallScriptTests(unittest.TestCase):
    def assert_installed_executable(self, recipe, unix_names):
        is_windows = sys.platform == 'win32'
        binaries = [f'{name}.exe' if is_windows else name for name in unix_names]
        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp) / 'prefix'
            src = Path(tmp) / 'src'
            src.mkdir()
            for binary in binaries:
                # Simulate an upstream archive member that lacks the exec bit.
                (src / binary).write_bytes(b'#!/bin/sh\nexit 0\n')
                (src / binary).chmod(0o644)
            env = dict(os.environ, PREFIX=str(prefix))
            result = subprocess.run(
                [sys.executable, str(RECIPES / recipe / 'install.py')],
                cwd=src, env=env, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            bin_dir = prefix / ('Scripts' if is_windows else 'bin')
            for binary in binaries:
                installed = bin_dir / binary
                self.assertTrue(installed.is_file(), f'missing {installed}')
                if sys.platform != 'win32':
                    self.assertNotEqual(
                        os.stat(installed).st_mode & 0o111, 0,
                        f'no exec bit on {installed}; upstream archives may lack it',
                    )

    def test_obscura_installs_both_binaries_executable(self):
        self.assert_installed_executable('obscura', ['obscura', 'obscura-worker'])

    def test_opencode_installs_binary_executable(self):
        self.assert_installed_executable('opencode', ['opencode'])

    def test_deepseek_harness_installs_scoped_package_and_shims(self):
        module = load_install_module('deepseek-harness')
        for os_name, cpu in (('linux', 'x64'), ('win32', 'x64')):
            with self.subTest(os_name=os_name, cpu=cpu), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                src = root / 'src'
                prefix = root / 'prefix'
                (src / 'lib' / 'types').mkdir(parents=True)
                (src / 'lib' / 'bin.js').write_text('#!/usr/bin/env node\n', encoding='utf-8')
                (src / 'lib' / 'bin.js.map').write_text('{}', encoding='utf-8')
                (src / 'lib' / 'types' / 'bin.d.ts').write_text('export {};\n', encoding='utf-8')
                (src / 'package.json').write_text(json.dumps({
                    'name': '@deepseek-ai/dsh',
                    'bin': {'dsh': 'lib/bin.js'},
                }), encoding='utf-8')
                for scaffold in ('conda_build.sh', 'conda_build.bat', 'conda_build.log', 'build_env.sh', 'build_env.bat', '.source_info.json'):
                    (src / scaffold).write_text('scaffold', encoding='utf-8')

                def fake_npm_run(cmd, cwd=None, check=False):
                    self.assertIn(f'--os={os_name}', cmd)
                    self.assertIn(f'--cpu={cpu}', cmd)
                    self.assertIn('--ignore-scripts', cmd)
                    dep = Path(cwd) / 'node_modules' / 'dep'
                    dep.mkdir(parents=True)
                    (dep / 'index.js').write_text('export const ok = true;\n', encoding='utf-8')
                    (dep / 'index.js.map').write_text('{}', encoding='utf-8')
                    (dep / 'index.d.ts').write_text('export const ok: boolean;\n', encoding='utf-8')
                    (dep / 'index.d.cts').write_text('export const ok: boolean;\n', encoding='utf-8')
                    (dep / 'index.d.mts').write_text('export const ok: boolean;\n', encoding='utf-8')

                old_cwd = os.getcwd()
                try:
                    os.chdir(src)
                    with patch.dict(os.environ, {'PREFIX': str(prefix)}), \
                            patch.object(sys, 'argv', ['install.py', os_name, cpu]), \
                            patch.object(module.shutil, 'which', return_value='npm'), \
                            patch.object(module.subprocess, 'run', side_effect=fake_npm_run):
                        module.main()
                finally:
                    os.chdir(old_cwd)

                if os_name == 'win32':
                    pkg_dir = prefix / 'node_modules' / '@deepseek-ai' / 'dsh'
                    shim = prefix / 'Scripts' / 'dsh.cmd'
                    self.assertTrue(shim.is_file())
                    self.assertIn(r'%~dp0..\node_modules\@deepseek-ai\dsh\lib\bin.js', shim.read_text(encoding='ascii'))
                else:
                    pkg_dir = prefix / 'lib' / 'node_modules' / '@deepseek-ai' / 'dsh'
                    shim = prefix / 'bin' / 'dsh'
                    self.assertTrue(shim.is_file())
                    self.assertIn('../lib/node_modules/@deepseek-ai/dsh/lib/bin.js', shim.read_text(encoding='ascii'))
                    if sys.platform != 'win32':
                        self.assertNotEqual(os.stat(shim).st_mode & 0o111, 0)
                self.assertTrue((pkg_dir / 'node_modules' / 'dep' / 'index.js').is_file())
                for removed in (
                    pkg_dir / 'lib' / 'bin.js.map',
                    pkg_dir / 'lib' / 'types',
                    pkg_dir / 'node_modules' / 'dep' / 'index.js.map',
                    pkg_dir / 'node_modules' / 'dep' / 'index.d.ts',
                    pkg_dir / 'node_modules' / 'dep' / 'index.d.cts',
                    pkg_dir / 'node_modules' / 'dep' / 'index.d.mts',
                ):
                    self.assertFalse(removed.exists(), f'expected pruned path to be removed: {removed}')
                for scaffold in ('conda_build.sh', 'conda_build.bat', 'conda_build.log', 'build_env.sh', 'build_env.bat', '.source_info.json'):
                    self.assertFalse((pkg_dir / scaffold).exists())

    def test_deepseek_harness_rejects_escaping_bin_target(self):
        module = load_install_module('deepseek-harness')
        with tempfile.TemporaryDirectory() as tmp:
            target_dir = Path(tmp) / 'prefix' / 'lib' / 'node_modules' / '@deepseek-ai' / 'dsh'
            target_dir.mkdir(parents=True)
            (Path(tmp) / 'outside.js').write_text('evil', encoding='utf-8')
            with self.assertRaises(SystemExit):
                module.write_bin_shim('linux', str(Path(tmp) / 'prefix'), ['@deepseek-ai', 'dsh'], 'dsh', 'lib/../../outside.js', str(target_dir))


TARGETS = ('linux-64', 'linux-aarch64', 'osx-arm64', 'win-64')


def _flat(src, names):
    for name in names:
        path = src / name
        path.write_bytes(b'#!/bin/sh\nexit 0\n')


def _win_pair(target, name):
    return [name, f'{name}.exe'] if target == 'win-64' else [name]


MAGPIE_SOURCES = {
    'linux-64': 'magpie-cli-linux-amd64',
    'linux-aarch64': 'magpie-cli-linux-arm64',
    'osx-arm64': 'magpie-cli-darwin-arm64',
    'win-64': 'magpie-cli-windows-amd64.exe',
}


def _stage_magpie(src, target):
    _flat(src, [MAGPIE_SOURCES[target]])


FUNES_SOURCES = {
    'linux-64': 'funes-x86_64-linux',
    'linux-aarch64': 'funes-aarch64-linux',
    'osx-arm64': 'funes-arm64-apple-darwin',
    'win-64': 'funes-x86_64-windows.exe',
}


def _stage_funes(src, target):
    _flat(src, [FUNES_SOURCES[target]])


def _stage_mihomo(src, target):
    if target == 'win-64':
        _flat(src, ['mihomo.exe'])
    else:
        with gzip.GzipFile(fileobj=(src / 'mihomo.gz').open('wb'), mode='wb') as handle:
            handle.write(b'#!/bin/sh\nexit 0\n')


def _stage_codex(src, target):
    suffix = '.exe' if target == 'win-64' else ''
    for name in ('bin', 'codex-path', 'codex-resources'):
        (src / name).mkdir()
    for name in ('codex', 'codex-code-mode-host', 'codex-exec-server'):
        (src / 'bin' / f'{name}{suffix}').write_bytes(b'x')
    (src / 'codex-path' / f'rg{suffix}').write_bytes(b'x')
    (src / 'codex-resources' / f'bwrap{suffix}').write_bytes(b'x')
    (src / 'codex-package.json').write_text('{}', encoding='utf-8')


def _stage_t3(src, target):
    _flat(src, ['t3.exe' if target == 'win-64' else 't3'])


def _stage_obscura(src, target):
    names = []
    for binary in ('obscura', 'obscura-worker'):
        names.extend(_win_pair(target, binary))
    _flat(src, names)


def _stage_tern(src, target):
    if target == 'osx-arm64':
        executable = src / 'Tern.app' / 'Contents' / 'MacOS' / 'tern'
        executable.parent.mkdir(parents=True)
        executable.write_bytes(b'#!/bin/sh\nexit 0\n')
        executable.chmod(0o755)
    else:
        folder = src / 'tern'
        folder.mkdir()
        if target == 'win-64':
            for name in ('tern.exe', 'tern.com', 'conpty.dll', 'OpenConsole.exe'):
                (folder / name).write_bytes(b'x')
        else:
            executable = folder / 'tern'
            executable.write_bytes(b'#!/bin/sh\nexit 0\n')
            executable.chmod(0o755)


OS_CPU = {
    'linux-64': ['linux', 'x64'],
    'linux-aarch64': ['linux', 'arm64'],
    'osx-arm64': ['darwin', 'arm64'],
    'win-64': ['win32', 'x64'],
}

HAPPY_PLATFORM_DIRS = {
    'linux-64': 'x64-linux',
    'linux-aarch64': 'arm64-linux',
    'osx-arm64': 'arm64-darwin',
    'win-64': 'x64-win32',
}


def _stage_happy_tools(src, target):
    platform_dir = HAPPY_PLATFORM_DIRS[target]
    archives = src / 'tools' / 'archives'
    archives.mkdir(parents=True)
    names = [f'difftastic-{platform_dir}.tar.gz', f'ripgrep-{platform_dir}.tar.gz']
    if target == 'osx-arm64':
        names.append(f'happy-capability-{platform_dir}.tar.gz')
    for name in names:
        member = name.split('-')[0]
        with tarfile.open(archives / name, 'w:gz') as handle:
            data = b'#!/bin/sh\nexit 0\n'
            info = tarfile.TarInfo(member)
            info.size = len(data)
            handle.addfile(info, io.BytesIO(data))


# entry: unix entry-point names in bin/; win accepts <name>, <name>.exe or
# <name>.cmd. npm fixtures stage an unpacked package and fake `npm` on PATH.
LAYOUTS = {
    'browse': {'entries': ['browse', 'opencode-browser', 'opencode-browser-cli'], 'npm': ('@opencode/browse', {'browse': 'dist/cli.mjs', 'opencode-browser': 'dist/cli.mjs', 'opencode-browser-cli': 'dist/cli.mjs'}, ['dist/cli.mjs'])},
    'cf': {'entries': ['cf'], 'npm': ('@cloudflare/cf', {'cf': 'bin/cf.js'}, ['bin/cf.js'])},
    'claude-code': {'entries': ['claude'], 'stage': lambda src, t: _flat(src, ['claude.exe' if t == 'win-64' else 'claude'])},
    'claude-squad': {'entries': ['claude-squad'], 'stage': lambda src, t: _flat(src, ['claude-squad.exe' if t == 'win-64' else 'claude-squad'])},
    'codex': {'entries': ['codex'], 'stage': _stage_codex},
    'deepseek-harness': {'entries': ['dsh'], 'npm': ('@deepseek-ai/dsh', {'dsh': 'lib/bin.js'}, ['lib/bin.js', 'lib/types/bin.d.ts'])},
    'funes': {'entries': ['funes'], 'stage': _stage_funes},
    'happy': {'entries': ['happy'], 'npm': ('@happy-coder/happy', {'happy': 'lib/bin.js'}, ['lib/bin.js']), 'tools': _stage_happy_tools},
    'hatchet-cli': {'entries': ['hatchet'], 'stage': lambda src, t: _flat(src, _win_pair(t, 'hatchet'))},
    'magpie': {'entries': ['magpie'], 'stage': _stage_magpie},
    'mihomo': {'entries': ['mihomo'], 'stage': _stage_mihomo},
    'mimocode': {'entries': ['mimo'], 'stage': lambda src, t: _flat(src, _win_pair(t, 'mimo'))},
    'obscura': {'entries': ['obscura', 'obscura-worker'], 'stage': _stage_obscura},
    'oh-my-pi': {'entries': ['omp'], 'stage': lambda src, t: _flat(src, ['omp-linux-x64'])},
    'omnara': {'entries': ['omnara'], 'npm': ('@omnara/omnara', {'omnara': 'lib/bin.js'}, ['lib/bin.js'])},
    'opencode': {'entries': ['opencode'], 'stage': lambda src, t: _flat(src, _win_pair(t, 'opencode'))},
    'opencode2': {'entries': ['opencode2'], 'stage': lambda src, t: _flat(src, _win_pair(t, 'opencode'))},
    'pi': {'entries': ['pi'], 'stage': lambda src, t: _flat(src, _win_pair(t, 'pi'))},
    'radar': {'entries': ['kubectl-radar'], 'stage': lambda src, t: _flat(src, _win_pair(t, 'kubectl-radar'))},
    'shaka-packager': {'entries': ['packager'], 'stage': lambda src, t: _flat(src, _win_pair(t, 'packager'))},
    'sofka': {'entries': ['sofka'], 'stage': lambda src, t: _flat(src, _win_pair(t, 'sofka'))},
    't3': {'entries': ['t3'], 'stage': _stage_t3},
    'tern': {'entries': ['tern'], 'stage': _stage_tern},
    'vibe-kanban': {'entries': ['vibe-kanban'], 'stage': lambda src, t: _flat(src, ['vibe-kanban.exe' if t == 'win-64' else 'vibe-kanban'])},
}


class InstallLayoutTests(unittest.TestCase):
    """Run every recipe install script against a fake prefix for every target
    and assert the produced layout: entry points exist and run, symlinks
    resolve inside the prefix, and .cmd shims point at real package files."""

    def assert_cmd_target(self, shim, prefix):
        text = shim.read_text(encoding='ascii')
        match = re.search(r'%~dp0([^"]+)"', text)
        self.assertIsNotNone(match, f'{shim} has no %~dp0 target')
        resolved = os.path.normpath(shim.parent / match.group(1).replace('\\', '/'))
        self.assertTrue(Path(resolved).is_file(), f'{shim} -> {resolved} missing')
        self.assertTrue(Path(resolved).is_relative_to(prefix.resolve()), f'{shim} escapes the prefix')

    def test_layouts(self):
        for recipe, spec in sorted(LAYOUTS.items()):
            for target in TARGETS:
                with self.subTest(recipe=recipe, target=target), tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    src = root / 'src'
                    prefix = root / 'prefix'
                    src.mkdir()
                    env = dict(os.environ, PREFIX=str(prefix), target_platform=target)
                    if 'npm' in spec:
                        package, bins, files = spec['npm']
                        (src / 'package.json').write_text(json.dumps({'name': package, 'bin': bins}), encoding='utf-8')
                        for name in files:
                            path = src / name
                            path.parent.mkdir(parents=True, exist_ok=True)
                            path.write_bytes(b'#!/usr/bin/env node\n')
                        fake = root / 'fakebin'
                        fake.mkdir()
                        (fake / 'npm').write_text('#!/bin/sh\nmkdir -p node_modules\n', encoding='utf-8')
                        (fake / 'npm').chmod(0o755)
                        env['PATH'] = f'{fake}{os.pathsep}{env["PATH"]}'
                    if 'tools' in spec:
                        spec['tools'](src, target)
                    if 'stage' in spec:
                        spec['stage'](src, target)
                    command = [sys.executable, str(RECIPES / recipe / 'install.py')]
                    if 'npm' in spec:
                        command += OS_CPU[target]
                    result = subprocess.run(command, cwd=src, env=env, capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, f'{recipe} {target}: {result.stderr}')
                    bin_dir = prefix / ('bin' if spec.get('flat_bin') or target != 'win-64' else 'Scripts')
                    self.assertTrue(bin_dir.is_dir(), f'{recipe} {target}: no {bin_dir}')
                    for entry in spec['entries']:
                        if target == 'win-64':
                            found = [name for name in (entry, f'{entry}.exe', f'{entry}.cmd') if (bin_dir / name).exists()]
                            self.assertTrue(found, f'{recipe} {target}: no entry point for {entry}')
                            for name in found:
                                if name.endswith('.cmd'):
                                    self.assert_cmd_target(bin_dir / name, prefix)
                        else:
                            installed = bin_dir / entry
                            self.assertTrue(installed.exists() or installed.is_symlink(), f'{recipe} {target}: missing {entry}')
                            if not installed.is_symlink():
                                self.assertNotEqual(os.stat(installed).st_mode & 0o111, 0, f'{recipe} {target}: no exec bit on {entry}')
                    for path in bin_dir.iterdir():
                        if path.is_symlink():
                            resolved = path.resolve()
                            self.assertTrue(resolved.exists(), f'{recipe} {target}: dangling {path}')
                            self.assertTrue(resolved.is_relative_to(prefix.resolve()), f'{recipe} {target}: {path} escapes the prefix')
                    if 'npm' in spec:
                        rel = Path('node_modules') if target == 'win-64' else Path('lib') / 'node_modules'
                        module = prefix / rel / spec['npm'][0]
                        self.assertTrue(module.is_dir(), f'{recipe} {target}: missing {module}')


if __name__ == '__main__':
    unittest.main()
