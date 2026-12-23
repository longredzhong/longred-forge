"""Install the self-contained T3 Code runtime and a relocatable launcher.

The release archive holds one top-level directory (t3-<version>-<platform>-<arch>)
with the t3 executable and its runtime beside it. The whole tree is kept together
under libexec so the executable always finds its helpers; the command in bin only
execs the absolute path.
"""
import os
import shutil
from pathlib import Path

prefix = Path(os.environ['PREFIX'])
windows = os.name == 'nt'
bin_dir = prefix / ('Scripts' if windows else 'bin')
bin_dir.mkdir(parents=True, exist_ok=True)
runtime_dir = prefix / 'libexec' / 't3'

candidates = [path for path in Path('.').iterdir() if path.is_dir() and path.name.startswith('t3-')]
if len(candidates) != 1:
    raise RuntimeError(f'Expected one T3 runtime directory, found {candidates}')
shutil.copytree(candidates[0], runtime_dir, dirs_exist_ok=True)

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
