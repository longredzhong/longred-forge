"""Copy the vibe-kanban server executable into the conda prefix."""
import os
import shutil
from pathlib import Path

prefix = Path(os.environ['PREFIX'])
target_platform = os.environ.get('target_platform')
windows = target_platform.startswith('win') if target_platform else os.name == 'nt'
bin_dir = prefix / ('Scripts' if windows else 'bin')
bin_dir.mkdir(parents=True, exist_ok=True)
name = 'vibe-kanban.exe' if windows else 'vibe-kanban'
candidates = [path for path in Path('.').rglob(name) if path.is_file()]
if len(candidates) != 1:
    raise RuntimeError(f'Expected one {name}, found {candidates}')
destination = bin_dir / name
shutil.copy2(candidates[0], destination)
if not windows:
    destination.chmod(destination.stat().st_mode | 0o111)
