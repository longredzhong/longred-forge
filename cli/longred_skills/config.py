"""Workspace discovery, project configuration, and .gitignore maintenance."""
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

from .channel import CHANNEL, version_sort_key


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
AGENT_ENVIRONMENT = 'agent'
SKILL_PACKAGE_PREFIX = 'agent-skill-'
BARE_TOML_KEY = re.compile(r'[A-Za-z0-9_-]+\Z')


def is_orca_bot_home(root: Path) -> bool:
    """Whether ``root`` is an Orca bot home: ``bot.json`` plus a real ``skills/`` directory.

    Orca projects agent skills through ``.agents/skills`` and ``.claude/skills``
    symlinks that point at this real directory, so the agent skill directories
    resolve there instead of being independent real directories.
    """
    skills = root / 'skills'
    return (root / 'bot.json').is_file() and skills.is_dir() and not skills.is_symlink()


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
    An Orca bot home is not a Git repository, so it is skipped as well. Global
    scope never calls this: those links live in the home directory.
    Returns True when the file was changed.
    """
    if config is None:
        config = read_config(root)
    if config.get('gitignore', True) is False:
        return False
    if is_orca_bot_home(root):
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


def is_linked_skill(link: Path, skill_dir: Path) -> bool:
    """Whether ``link`` resolves to the installed skill directory."""
    try:
        if not (link.exists() or link.is_symlink()):
            return False
        return link.samefile(skill_dir) or link.resolve() == skill_dir.resolve()
    except OSError:
        return False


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


def _toml_key(name: str) -> str:
    return name if BARE_TOML_KEY.fullmatch(name) else json.dumps(name)


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, tuple)):
        return '[' + ', '.join(_toml_value(item) for item in value) + ']'
    if isinstance(value, dict):
        return '{ ' + ', '.join(f'{_toml_key(key)} = {_toml_value(item)}' for key, item in value.items()) + ' }'
    return json.dumps(str(value))


def _table_span(lines: list[str], header: str) -> tuple[int, int] | None:
    """Start and end line indexes for an exact table header."""
    start = _table_index(lines, header)
    if start is None:
        return None
    end = len(lines)
    for index in range(start + 1, len(lines)):
        stripped = lines[index].strip()
        if stripped.startswith('[') and stripped.endswith(']'):
            end = index
            break
    return start, end


def _remove_key_in_table(lines: list[str], header: str, key: str) -> bool:
    span = _table_span(lines, header)
    if span is None:
        return False
    start, end = span
    pattern = re.compile(rf'^\s*(?:{re.escape(json.dumps(key))}|{re.escape(key)})\s*=')
    removed = False
    for index in range(end - 1, start, -1):
        if pattern.match(lines[index]):
            del lines[index]
            removed = True
    return removed


def _remove_section_tables(lines: list[str], prefix: str) -> bool:
    """Remove ``[prefix...]`` tables and one adjoining blank line."""
    changed = False
    index = 0
    while index < len(lines):
        stripped = lines[index].strip()
        is_header = stripped.startswith('[') and stripped.endswith(']')
        if is_header:
            header = stripped[1:-1].strip()
            if header == prefix or header.startswith(prefix + '.'):
                start = index
                if start > 0 and not lines[start - 1].strip():
                    start -= 1
                index += 1
                while index < len(lines):
                    candidate = lines[index].strip()
                    if candidate.startswith('[') and candidate.endswith(']'):
                        break
                    index += 1
                del lines[start:index]
                index = start
                changed = True
                continue
        index += 1
    return changed


def _lock_skill_versions(root: Path) -> dict[str, str]:
    """Resolved conda package versions from pixi.lock, if present and readable."""
    lock = root / 'pixi.lock'
    if not lock.is_file():
        return {}
    try:
        import yaml
        data = yaml.safe_load(lock.read_text(encoding='utf-8'))
    except (OSError, ValueError, ImportError):
        return {}
    if not isinstance(data, dict):
        return {}
    versions: dict[str, str] = {}
    package_pattern = re.compile(r'(?P<name>.+)-(?P<version>[^-/]+)-(?P<build>[^-/]+)\.(?:conda|tar\.bz2)\Z')
    for package in data.get('packages', []) or []:
        if not isinstance(package, dict):
            continue
        name = package.get('name') if isinstance(package.get('name'), str) else None
        version = package.get('version') if isinstance(package.get('version'), str) else None
        if not (name and version):
            url = package.get('conda')
            if not isinstance(url, str):
                continue
            match = package_pattern.search(url.rsplit('/', 1)[-1])
            if not match:
                continue
            name, version = match.group('name'), match.group('version')
        if not name.startswith(SKILL_PACKAGE_PREFIX):
            continue
        current = versions.get(name)
        if current is None or version_sort_key(version) > version_sort_key(current):
            versions[name] = version
    return versions


def _installed_skill_versions(root: Path, environments: tuple[str, ...]) -> dict[str, str]:
    """Versions recorded in conda-meta for already installed skill packages."""
    versions: dict[str, str] = {}
    for environment in environments:
        conda_meta = root / '.pixi' / 'envs' / environment / 'conda-meta'
        if not conda_meta.is_dir():
            continue
        for meta in conda_meta.glob('*.json'):
            try:
                record = json.loads(meta.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            if not isinstance(record, dict):
                continue
            name, version = record.get('name'), record.get('version')
            if isinstance(name, str) and isinstance(version, str) and name.startswith(SKILL_PACKAGE_PREFIX):
                current = versions.get(name)
                if current is None or version_sort_key(version) > version_sort_key(current):
                    versions[name] = version
    return versions


def _exact_skill_spec(name: str, spec, versions: dict[str, str]) -> str:
    if isinstance(spec, str) and re.fullmatch(r'==\S+', spec.strip()):
        return spec.strip()
    if name in versions:
        return f'=={versions[name]}'
    return spec if isinstance(spec, str) else '*'


def _pixi_table(data: dict, is_pyproject: bool) -> dict:
    if not is_pyproject:
        return data
    tool = data.get('tool', {})
    pixi = tool.get('pixi', {}) if isinstance(tool, dict) else {}
    return pixi if isinstance(pixi, dict) else {}


def _manifest_tool_config(data: dict) -> dict | None:
    tool = data.get('tool', {})
    if isinstance(tool, dict) and isinstance(tool.get('longred-skills'), dict):
        return tool['longred-skills']
    return None


def _skill_dependencies(table: dict) -> dict[str, object]:
    deps = table.get('dependencies') if isinstance(table, dict) else None
    if not isinstance(deps, dict):
        return {}
    return {name: spec for name, spec in deps.items()
            if isinstance(name, str) and name.startswith(SKILL_PACKAGE_PREFIX)}


def _manifest_skill_sources(data: dict, is_pyproject: bool, environment: str) -> tuple[dict[str, object], list[tuple[str, str]]]:
    """Collect existing skill dependencies and the tables they are declared in."""
    pixi = _pixi_table(data, is_pyproject)
    prefix = 'tool.pixi.' if is_pyproject else ''
    skills: dict[str, object] = {}
    headers: list[tuple[str, str]] = []

    def collect(table_header: str, mapping):
        for name, spec in _skill_dependencies(mapping).items():
            skills.setdefault(name, spec)
            headers.append((table_header, name))

    collect(f'[{prefix}dependencies]', pixi)
    features = pixi.get('feature', {})
    if isinstance(features, dict) and isinstance(features.get('default'), dict):
        collect(f'[{prefix}feature.default.dependencies]', features['default'])
    environments = pixi.get('environments', {})
    if isinstance(environments, dict):
        collect(f'[{prefix}environments.{environment}.dependencies]', environments.get(environment))
        default_env = environments.get('default')
        if isinstance(default_env, dict):
            collect(f'[{prefix}environments.default.dependencies]', default_env)
    return skills, headers


def _table_for_features(pixi: dict, is_pyproject: bool) -> dict:
    features = pixi.get('feature', {})
    return features if isinstance(features, dict) else {}


def _feature_skill_dependencies(pixi: dict) -> set[str]:
    names: set[str] = set()
    for feature in _table_for_features(pixi, False).values():
        names.update(_skill_dependencies(feature).keys())
    return names


def _agent_environment_parts(environments: dict, environment: str) -> tuple[list[str], list[str], dict, dict]:
    """Read the existing shape of a named Pixi environment from parsed TOML."""
    value = environments.get(environment)
    features: list[str] = []
    channels: list[str] = []
    deps: dict[str, object] = {}
    extra: dict[str, object] = {}
    if isinstance(value, list):
        features = [item for item in value if isinstance(item, str)]
    elif isinstance(value, dict):
        raw_features = value.get('features', [])
        if isinstance(raw_features, list):
            features = [item for item in raw_features if isinstance(item, str)]
        raw_channels = value.get('channels', [])
        if isinstance(raw_channels, list):
            channels = [item for item in raw_channels if isinstance(item, str)]
        if isinstance(value.get('dependencies'), dict):
            deps.update(value['dependencies'])
        for key, item in value.items():
            if key not in ('features', 'channels', 'dependencies'):
                extra[key] = item
    return features, channels, deps, extra


def ensure_agent_skills_symlink(root: Path, environment: str = AGENT_ENVIRONMENT) -> bool:
    """Expose the agent environment's skill directory at ``.agents/skills``.

    Creating ``.agents/skills -> .pixi/envs/<environment>/share/agent-skills``
    lets plain ``pixi install -e <environment>`` populate agent skills without
    a post-install hook. Existing user-managed skill directories are preserved.
    """
    target = root / '.agents' / 'skills'
    source = root / '.pixi' / 'envs' / environment / 'share' / 'agent-skills'
    if target.is_symlink():
        try:
            current = (target.parent / os.readlink(target)).resolve(strict=False)
        except OSError:
            current = None
        if current == source.resolve(strict=False):
            return False
        if current is not None:
            skills_dir = root / 'skills'
            if is_orca_bot_home(root) and current == skills_dir.resolve(strict=False):
                # Orca bot home: .agents/skills already points at the real
                # skills/ directory Orca projects agent skills through; keep it
                # and write per-skill links there instead.
                return False
            try:
                current.relative_to((root / '.pixi' / 'envs').resolve(strict=False))
            except ValueError:
                print(f'warning: leaving {target} alone; it points outside Pixi environments', file=sys.stderr)
                return False
        target.unlink()
    elif target.exists():
        if not target.is_dir():
            print(f'warning: leaving {target} alone; it is not a directory', file=sys.stderr)
            return False
        entries = list(target.iterdir())
        for entry in entries:
            if not entry.is_symlink():
                return False
            try:
                dest = (entry.parent / os.readlink(entry)).resolve(strict=False)
                dest.relative_to((root / '.pixi' / 'envs').resolve(strict=False))
            except (OSError, ValueError):
                return False
        for entry in entries:
            entry.unlink()
        target.rmdir()

    parent = target.parent
    if parent.exists() and not parent.is_dir():
        print(f'warning: leaving {target} unlinked; {parent} is not a directory', file=sys.stderr)
        return False
    parent.mkdir(parents=True, exist_ok=True)
    relative = os.path.relpath(source, parent)
    try:
        target.symlink_to(relative, target_is_directory=True)
    except OSError as exc:
        print(f'warning: cannot link {target} to {source}: {exc}', file=sys.stderr)
        return False
    print(f'Linked {target} -> {relative}')
    return True


def init_project(root: Path, fmt: str | None = None):
    """Initialize or update longred-skills configuration and Pixi tasks in pyproject.toml or pixi.toml.

    Also prepares the dedicated ``agent`` Pixi environment using the workspace
    channels,
    pins any existing skill dependencies into it, and links ``.agents/skills`` to
    the environment's ``share/agent-skills`` directory so ``pixi i -e agent``
    exposes installed skills directly.
    """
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
            f'environment = "{AGENT_ENVIRONMENT}"',
            'prune = true',
        ])
    else:
        config = _manifest_tool_config(data) or {}
        if config.get('environment') in (None, 'default'):
            span = _table_span(lines, '[tool.longred-skills]')
            if span is not None:
                start, end = span
                for index in range(start + 1, end):
                    if re.match(r'^\s*environment\s*=', lines[index]):
                        lines[index] = f'environment = "{AGENT_ENVIRONMENT}"'
                        break
                else:
                    lines.insert(start + 1, f'environment = "{AGENT_ENVIRONMENT}"')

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
        pixi = data
        existing_tasks = data.get('tasks', {})
        header = '[tasks]'
    pixi = pixi if isinstance(pixi, dict) else {}
    existing_tasks = existing_tasks if isinstance(existing_tasks, dict) else {}
    missing_tasks = {key: value for key, value in tasks_to_add.items() if key not in existing_tasks}
    if missing_tasks:
        _add_tasks(lines, header, missing_tasks)

    # 3. Configure the dedicated agent environment with workspace channels and pinned skill deps.
    prefix = 'tool.pixi.' if is_pyproject else ''
    skill_sources, skill_headers = _manifest_skill_sources(data, is_pyproject, AGENT_ENVIRONMENT)
    versions = _lock_skill_versions(root)
    for name, version in _installed_skill_versions(root, ('default', AGENT_ENVIRONMENT)).items():
        versions.setdefault(name, version)

    environments = pixi.get('environments', {})
    environments = environments if isinstance(environments, dict) else {}
    features, channels, existing_deps, extra = _agent_environment_parts(environments, AGENT_ENVIRONMENT)
    # The dedicated agent environment only carries skills, not every project dependency.
    extra.setdefault('no-default-feature', True)
    if CHANNEL not in channels:
        channels.append(CHANNEL)

    # Skill dependencies already declared on an included feature are not duplicated.
    included_features = set(features)
    feature_skills = set()
    for feature_name in included_features:
        feature = _table_for_features(pixi, is_pyproject).get(feature_name)
        feature_skills.update(_skill_dependencies(feature).keys())

    agent_deps: dict[str, object] = {}
    for name, spec in existing_deps.items():
        if isinstance(name, str) and name.startswith(SKILL_PACKAGE_PREFIX):
            agent_deps[name] = _exact_skill_spec(name, spec, versions)
        else:
            agent_deps[name] = spec
    for name, spec in skill_sources.items():
        if name not in feature_skills:
            agent_deps[name] = _exact_skill_spec(name, spec, versions)

    # Remove migrated skill dependencies from the default environment tables.
    for table_header, name in skill_headers:
        _remove_key_in_table(lines, table_header, name)

    # Rewrite the agent environment definition in a canonical, idempotent form.
    agent_table_prefix = f'{prefix}environments.{AGENT_ENVIRONMENT}'
    _remove_section_tables(lines, agent_table_prefix)
    _remove_key_in_table(lines, f'[{prefix}environments]', AGENT_ENVIRONMENT)

    lines.extend(['', f'[{agent_table_prefix}]'])
    if features:
        lines.append(f'features = {_toml_value(features)}')
    else:
        lines.append('features = []')
    for key, value in extra.items():
        lines.append(f'{_toml_key(key)} = {_toml_value(value)}')
    lines.append(f'channels = {_toml_value(channels)}')
    if agent_deps:
        lines.extend(['', f'[{agent_table_prefix}.dependencies]'])
        for name in sorted(agent_deps):
            lines.append(f'{_toml_key(name)} = {_toml_value(agent_deps[name])}')

    # Collapse trailing/excess blank lines created by table replacement so reruns are stable.
    while len(lines) > 1 and not lines[-1].strip() and not lines[-2].strip():
        lines.pop()
    candidate = newline.join(lines) + newline
    if candidate != content:
        with manifest_path.open('w', encoding='utf-8', newline='') as handle:
            handle.write(candidate)
        print(f"Updated {manifest_path.name} with longred-skills configuration, Pixi tasks, and agent environment")

    # 4. Expose the agent environment's skills at .agents/skills and ignore generated links.
    ensure_agent_skills_symlink(root)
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
