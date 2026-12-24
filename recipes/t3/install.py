"""Install the self-contained T3 Code runtime and a relocatable launcher.

The release archive holds one top-level directory (t3-<version>-<platform>-<arch>)
with the t3 executable and its runtime beside it. The whole tree is kept together
under libexec so the executable always finds its helpers; the command in bin only
execs the absolute path.
"""
import os
import shutil
from pathlib import Path

# rattler-build scaffolding shares the work directory with the unpacked source.
SCAFFOLD = {
    'conda_build.sh', 'conda_build.bat', 'conda_build.log',
    'build_env.sh', 'build_env.bat', '.source_info.json',
}

prefix = Path(os.environ['PREFIX'])
target_platform = os.environ.get('target_platform')
windows = target_platform.startswith('win') if target_platform else os.name == 'nt'
bin_dir = prefix / ('Scripts' if windows else 'bin')
bin_dir.mkdir(parents=True, exist_ok=True)
runtime_dir = prefix / 'libexec' / 't3'

# rattler strips the archive's single top-level directory, but a plain extraction
# keeps it; accept both layouts.
executable = 't3.exe' if windows else 't3'
candidates = [path for path in Path('.').iterdir() if path.is_dir() and path.name.startswith('t3-')]
if (Path('.') / executable).is_file():
    runtime_root = Path('.')
elif len(candidates) == 1:
    runtime_root = candidates[0]
else:
    raise RuntimeError(f'Expected one T3 runtime directory, found {candidates}')

runtime_dir.mkdir(parents=True, exist_ok=True)
if runtime_root == Path('.'):
    for entry in Path('.').iterdir():
        if entry.name in SCAFFOLD:
            continue
        if entry.is_dir():
            shutil.copytree(entry, runtime_dir / entry.name, dirs_exist_ok=True)
        else:
            shutil.copy2(entry, runtime_dir / entry.name)
else:
    shutil.copytree(runtime_root, runtime_dir, dirs_exist_ok=True)
if not (runtime_dir / executable).is_file():
    raise RuntimeError(f'T3 executable missing from runtime: {runtime_dir}')

if windows:
    launcher = bin_dir / 't3.cmd'
    launcher.write_text('@ECHO off\r\n"%~dp0..\\libexec\\t3\\t3.exe" %*\r\n',
                        encoding='ascii', newline='')
else:
    launcher = bin_dir / 't3'
    launcher.write_text(
        '#!/bin/sh\n'
        'here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)\n'
        'exec "$here/../libexec/t3/t3" "$@"\n',
        encoding='ascii', newline='\n')
    launcher.chmod(0o755)
