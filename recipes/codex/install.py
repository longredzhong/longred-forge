import os
import shutil
from pathlib import Path

# The release ships the CLI as a complete package archive (codex-package.json,
# bin/, codex-path/, codex-resources/). The interactive TUI bootstraps its
# background app-server daemon by staging the running CLI's own package layout
# (install-context requires <root>/bin/<exe> plus <root>/codex-package.json),
# so the layout must survive on disk and bin/ must point at it.
prefix = Path(os.environ['PREFIX'])
target_platform = os.environ.get('target_platform')
windows = target_platform.startswith('win') if target_platform else os.name == 'nt'
work = Path('.')
manifest = work / 'codex-package.json'
if not manifest.is_file():
    raise RuntimeError('codex-package.json missing from the source archive')

layout = prefix / 'lib' / 'codex'
if layout.exists():
    shutil.rmtree(layout)
layout.mkdir(parents=True)
for name in ('bin', 'codex-path', 'codex-resources'):
    shutil.copytree(work / name, layout / name)
shutil.copy2(manifest, layout / 'codex-package.json')

entry = 'codex.exe' if windows else 'codex'
if not (layout / 'bin' / entry).is_file():
    raise RuntimeError(f'codex package is missing bin/{entry}')

bin_dir = prefix / ('Scripts' if windows else 'bin')
bin_dir.mkdir(parents=True, exist_ok=True)
link = bin_dir / entry
if link.is_symlink() or link.exists():
    link.unlink()
try:
    link.symlink_to(Path('..') / 'lib' / 'codex' / 'bin' / entry)
except OSError:
    # Native Windows without symlink privileges: a copy still runs the CLI,
    # only the daemon self-install detection degrades.
    shutil.copy2(layout / 'bin' / entry, link)
if not windows:
    executable = layout / 'bin' / entry
    executable.chmod(executable.stat().st_mode | 0o111)
