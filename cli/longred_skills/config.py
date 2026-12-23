"""Workspace discovery, project configuration, and .gitignore maintenance."""
import os
import subprocess
import sys
import tomllib
from pathlib import Path


class AgentPath:
    def __init__(self, local: str, global_path: str):
        self.local = local
        self.global_path = global_path


CANONICAL_AGENTS = {
    'agents': AgentPath('.agents/skills', '.agents/skills'),
    'claude': AgentPath('.claude/skills', '.claude/skills'),
    'cursor': AgentPath('.cursor/skills', '.cursor/skills'),
    'windsurf': AgentPath('.windsurf/skills', '.codeium/windsurf/skills'),
    'copilot': AgentPath('.github/skills', '.github/skills'),
}

# Agents that conform to the standard .agents/skills specification alias to 'agents'
AGENT_ALIASES = {
    'codex': 'agents',
    'cline': 'agents',
    'gemini': 'agents',
    'opencode': 'agents',
}

# Backward compatibility map
AGENTS = {name: path.local for name, path in CANONICAL_AGENTS.items()}

# Project-local links are generated artifacts; keep them out of Git by default.
GITIGNORE_ENTRIES = (
    '.agents/skills/',
    '.claude/skills/',
    '.cursor/skills/',
    '.windsurf/skills/',
    '.github/skills/',
)
GITIGNORE_HEADER = '# Agent skills'


def _gitignore_patterns(text: str) -> set[str]:
    """Return exact patterns whose last equivalent rule is an ignore."""
    patterns = set()
    for line in text.splitlines():
        pattern = line.rstrip(' ')
        if not pattern or pattern.startswith('#'):
            continue
        if pattern.startswith('!'):
            patterns.discard(pattern[1:].lstrip('/').rstrip('/'))
        else:
            patterns.add(pattern.lstrip('/').rstrip('/'))
    return patterns


def ensure_gitignore(root: Path, config: dict | None = None) -> bool:
    """Ensure generated agent skill links are ignored by Git in a local workspace.

    Opt out with ``gitignore = false`` in the project's longred-skills config.
    Global scope never calls this: those links live in the home directory.
    Returns True when the file was changed.
    """
    if config is None:
        config = read_config(root)
    if config.get('gitignore', True) is False:
        return False

    gitignore = root / '.gitignore'
    try:
        existing = gitignore.read_text(encoding='utf-8') if gitignore.is_file() else ''
    except OSError as exc:
        print(f'warning: cannot read {gitignore}: {exc}', file=sys.stderr)
        return False

    present = _gitignore_patterns(existing)
    to_append = [entry for entry in GITIGNORE_ENTRIES if entry.rstrip('/') not in present]
    if not to_append:
        return False

    try:
        with gitignore.open('a', encoding='utf-8') as f:
            if existing and not existing.endswith('\n'):
                f.write('\n')
            if GITIGNORE_HEADER not in existing:
                f.write(f'{GITIGNORE_HEADER}\n')
            for entry in to_append:
                f.write(f'{entry}\n')
    except OSError as exc:
        print(f'warning: cannot update {gitignore}: {exc}', file=sys.stderr)
        return False
    print("Updated .gitignore with agent skills directory patterns")
    return True


def get_agent_dir(target_root: Path, agent_name: str, is_global: bool = False) -> Path:
    """Resolve the directory path for an agent based on local or global scope."""
    canonical = AGENT_ALIASES.get(agent_name, agent_name)
    if canonical not in CANONICAL_AGENTS:
        raise ValueError(f"Unknown agent: '{agent_name}'")
    agent_path = CANONICAL_AGENTS[canonical]
    subpath = agent_path.global_path if is_global else agent_path.local
    return target_root / subpath


def project_root(start: Path) -> Path:
    """Find the nearest Pixi workspace, supporting both pixi.toml and pyproject.toml."""
    for directory in (start, *start.parents):
        if (directory / 'pixi.toml').is_file():
            return directory
        manifest = directory / 'pyproject.toml'
        if manifest.is_file():
            try:
                with manifest.open('rb') as f:
                    data = tomllib.load(f)
                tools = data.get('tool', {})
                if isinstance(tools, dict) and 'pixi' in tools:
                    return directory
            except (OSError, tomllib.TOMLDecodeError) as exc:
                print(f'warning: cannot read {manifest}: {exc}', file=sys.stderr)
    return start


def get_manifest_path(root: Path) -> Path:
    """Return the active manifest path for this workspace (pixi.toml or pyproject.toml)."""
    if (root / 'pixi.toml').is_file():
        return root / 'pixi.toml'
    if (root / 'pyproject.toml').is_file():
        return root / 'pyproject.toml'
    return root / 'pixi.toml'


def read_config(root: Path) -> dict:
    """Read project-level longred-skills configuration from pixi.toml or pyproject.toml."""
    for manifest_name in ('pixi.toml', 'pyproject.toml'):
        manifest = root / manifest_name
        if not manifest.is_file():
            continue
        try:
            with manifest.open('rb') as f:
                data = tomllib.load(f)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            print(f'warning: cannot read {manifest}: {exc}', file=sys.stderr)
            continue
        tool = data.get('tool', {})
        cfg = tool.get('longred-skills') if isinstance(tool, dict) else None
        if isinstance(cfg, dict):
            return cfg
        # Support nested metadata in pyproject.toml: [tool.pixi.workspace.metadata.longred-skills]
        pixi_cfg = tool.get('pixi', {}) if isinstance(tool, dict) else {}
        if isinstance(pixi_cfg, dict):
            workspace = pixi_cfg.get('workspace', {})
            meta = workspace.get('metadata', {}).get('longred-skills') if isinstance(workspace, dict) else None
            if isinstance(meta, dict):
                return meta
            meta2 = pixi_cfg.get('metadata', {}).get('longred-skills')
            if isinstance(meta2, dict):
                return meta2
        # Support metadata in pixi.toml: [workspace.metadata.longred-skills]
        workspace = data.get('workspace', {})
        meta = workspace.get('metadata', {}).get('longred-skills') if isinstance(workspace, dict) else None
        if isinstance(meta, dict):
            return meta
    return {}


def _table_index(lines: list[str], header: str) -> int | None:
    """Index of an exact table header line, ignoring comments and inline values."""
    for index, line in enumerate(lines):
        if line.strip() == header:
            return index
    return None


def _add_tasks(lines: list[str], header: str, missing_tasks: dict[str, str]) -> None:
    index = _table_index(lines, header)
    if index is None:
        lines.extend(['', header] + [f'{key} = "{value}"' for key, value in missing_tasks.items()])
        return
    for key, value in reversed(list(missing_tasks.items())):
        lines.insert(index + 1, f'{key} = "{value}"')


def init_project(root: Path, fmt: str | None = None):
    """Initialize or update longred-skills configuration and Pixi tasks in pyproject.toml or pixi.toml."""
    # Stay consistent with read_config/project_root: pixi.toml wins when both exist.
    if fmt == 'pyproject':
        is_pyproject = True
    elif fmt == 'pixi':
        is_pyproject = False
    elif (root / 'pixi.toml').is_file():
        is_pyproject = False
    elif (root / 'pyproject.toml').is_file():
        is_pyproject = True
    else:
        is_pyproject = False
    manifest_path = root / ('pyproject.toml' if is_pyproject else 'pixi.toml')

    if not manifest_path.is_file():
        init_cmd = ['pixi', 'init', '--format', 'pyproject' if is_pyproject else 'pixi']
        subprocess.run(init_cmd, check=True, cwd=root)

    # newline='' keeps CRLF intact for detection; reading it translated would always look like LF.
    with manifest_path.open('r', encoding='utf-8', newline='') as handle:
        content = handle.read()
    data = tomllib.loads(content)

    modified = False
    # Preserve the manifest's existing line endings (Windows checkouts use CRLF).
    newline = '\r\n' if '\r\n' in content else '\n'
    lines = content.replace('\r\n', '\n').splitlines()

    # 1. Ensure [tool.longred-skills]
    tool = data.get('tool', {})
    has_config = isinstance(tool, dict) and 'longred-skills' in tool
    if not has_config:
        lines.extend([
            '',
            '[tool.longred-skills]',
            'agents = ["agents", "claude", "cursor"]',
            'environment = "default"',
            'prune = true',
        ])
        modified = True

    # 2. Ensure Pixi tasks
    tasks_to_add = {
        'setup': 'longred-skills install --locked',
        'skills-sync': 'longred-skills sync',
        'skills-clean': 'longred-skills clean',
        'skills-manage': 'longred-skills manage',
    }
    if is_pyproject:
        pixi = tool.get('pixi', {}) if isinstance(tool, dict) else {}
        existing_tasks = pixi.get('tasks', {}) if isinstance(pixi, dict) else {}
        header = '[tool.pixi.tasks]'
    else:
        existing_tasks = data.get('tasks', {})
        header = '[tasks]'
    existing_tasks = existing_tasks if isinstance(existing_tasks, dict) else {}
    missing_tasks = {key: value for key, value in tasks_to_add.items() if key not in existing_tasks}
    if missing_tasks:
        _add_tasks(lines, header, missing_tasks)
        modified = True

    if modified:
        with manifest_path.open('w', encoding='utf-8', newline='') as handle:
            handle.write(newline.join(lines) + newline)
        print(f"Updated {manifest_path.name} with longred-skills configuration and Pixi tasks")

    # 3. Keep generated agent skill links out of Git.
    ensure_gitignore(root)


def global_workspace_root(environment: str) -> tuple[Path, Path]:
    """Determine global target root (home) and workspace root following XDG / OS conventions."""
    target_root = Path.home()
    xdg = os.environ.get('XDG_DATA_HOME')
    real_home = Path(os.path.expanduser('~'))
    if xdg and target_root == real_home:
        base = Path(xdg)
    else:
        base = target_root / '.local' / 'share'
    workspace_root = base / 'longred-skills' / environment
    return target_root, workspace_root
