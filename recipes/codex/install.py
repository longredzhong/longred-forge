import os
import shutil
from pathlib import Path

prefix = Path(os.environ['PREFIX'])
target_platform = os.environ.get('target_platform')
windows = target_platform.startswith('win') if target_platform else os.name == 'nt'
bin_dir = prefix / ('Scripts' if windows else 'bin')
bin_dir.mkdir(parents=True, exist_ok=True)
suffix = '.exe' if windows else ''
pattern = 'codex-*-pc-windows-msvc.exe' if windows else 'codex-*'
candidates = [p for p in Path('.').glob(pattern) if p.is_file() and (windows or '.' not in p.name)]
if len(candidates) != 1:
    raise RuntimeError(f'Expected one Codex executable, found {candidates}')
destination = bin_dir / ('codex' + suffix)
shutil.copy2(candidates[0], destination)
if windows:
    for resource in Path('.').iterdir():
        if resource == candidates[0]:
            continue
        if resource.is_dir() and resource.name in ('bin', 'codex-resources'):
            shutil.copytree(resource, bin_dir / resource.name, dirs_exist_ok=True)
        elif resource.is_file() and resource.suffix.lower() in ('.exe', '.dll'):
            shutil.copy2(resource, bin_dir / resource.name)
if not windows:
    destination.chmod(destination.stat().st_mode | 0o111)
