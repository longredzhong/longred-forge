"""Install Tern for the target platform.

Every platform keeps the upstream package tree under libexec/tern/ and puts a
launcher in bin/ (Scripts/ on Windows) that execs it, so the executable always
finds the files it was packaged beside:

linux  the archive holds the tern/ folder (the binary and the license files);
       bin/tern execs libexec/tern/tern.
macos  the archive holds the signed Tern.app bundle (tray helper, launch
       agents); libexec/tern/Tern.app is kept intact and bin/tern execs the
       executable inside it.
win    the archive holds the tern/ folder: tern.exe with its console launcher
       tern.com, conpty.dll and OpenConsole.exe beside it. Scripts/tern.cmd
       execs libexec/tern/tern.com, the console launcher upstream puts on PATH
       (it runs the tern.exe beside it, waits for it and exits with its code).

rattler-build strips an archive's single top-level directory, but a plain
extraction keeps it; both layouts are accepted.
"""
import os
import shutil
import sys
from pathlib import Path

# rattler-build scaffolding shares the work directory with the unpacked source.
SCAFFOLD = {
    'conda_build.sh', 'conda_build.bat', 'conda_build.log',
    'build_env.sh', 'build_env.bat', '.source_info.json',
}

prefix = Path(os.environ['PREFIX'])
target_platform = os.environ.get('target_platform')
windows = target_platform.startswith('win') if target_platform else os.name == 'nt'
osx = target_platform.startswith('osx') if target_platform else sys.platform == 'darwin'
work = Path('.')
runtime_dir = prefix / 'libexec' / 'tern'


def copy_tree(source, target):
    target.mkdir(parents=True, exist_ok=True)
    if source == work:
        for entry in work.iterdir():
            if entry.name in SCAFFOLD:
                continue
            if entry.is_dir():
                shutil.copytree(entry, target / entry.name, dirs_exist_ok=True)
            else:
                shutil.copy2(entry, target / entry.name)
    else:
        shutil.copytree(source, target, dirs_exist_ok=True)


def top_level_dir(name):
    """The archive's top-level directory, or the work dir when it was stripped."""
    candidate = work / name
    if candidate.is_dir():
        return candidate
    return work


if windows:
    if not (top_level_dir('tern') / 'tern.com').is_file():
        raise RuntimeError('tern/ folder missing from the source archive')
    copy_tree(top_level_dir('tern'), runtime_dir)
    entry = runtime_dir / 'tern.com'
elif osx:
    bundle = work / 'Tern.app'
    if bundle.is_dir():
        source = bundle
    elif (work / 'Contents' / 'MacOS' / 'tern').is_file():
        source = work
    else:
        raise RuntimeError('Tern.app missing from the source archive')
    copy_tree(source, runtime_dir / 'Tern.app')
    entry = runtime_dir / 'Tern.app' / 'Contents' / 'MacOS' / 'tern'
else:
    if not (top_level_dir('tern') / 'tern').is_file():
        raise RuntimeError('tern executable missing from the source archive')
    copy_tree(top_level_dir('tern'), runtime_dir)
    entry = runtime_dir / 'tern'

if not entry.is_file():
    raise RuntimeError(f'Tern executable missing from the installed tree: {entry}')

if windows:
    bin_dir = prefix / 'Scripts'
    bin_dir.mkdir(parents=True, exist_ok=True)
    (bin_dir / 'tern.cmd').write_text(
        '@ECHO off\r\n"%~dp0..\\libexec\\tern\\tern.com" %*\r\n',
        encoding='ascii', newline='')
else:
    bin_dir = prefix / 'bin'
    bin_dir.mkdir(parents=True, exist_ok=True)
    launcher = bin_dir / 'tern'
    launcher.write_text(
        '#!/bin/sh\n'
        'here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)\n'
        f'exec "$here/../libexec/tern/{entry.relative_to(runtime_dir)}" "$@"\n',
        encoding='ascii', newline='\n')
    launcher.chmod(0o755)