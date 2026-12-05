#!/usr/bin/env python3
"""Install published skill packages with Pixi and expose them to project agents."""
import argparse
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import httpx
import yaml

CHANNEL = 'https://prefix.dev/longredzhong/longred-skills-forge'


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

NAME = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*\Z')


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
                if 'pixi' in tools:
                    return directory
            except Exception:
                pass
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
        if manifest.is_file():
            try:
                with manifest.open('rb') as f:
                    data = tomllib.load(f)
                cfg = data.get('tool', {}).get('longred-skills')
                if isinstance(cfg, dict):
                    return cfg
                # Support nested metadata in pyproject.toml: [tool.pixi.workspace.metadata.longred-skills]
                pixi_cfg = data.get('tool', {}).get('pixi', {})
                if isinstance(pixi_cfg, dict):
                    meta = pixi_cfg.get('workspace', {}).get('metadata', {}).get('longred-skills')
                    if isinstance(meta, dict):
                        return meta
                    meta2 = pixi_cfg.get('metadata', {}).get('longred-skills')
                    if isinstance(meta2, dict):
                        return meta2
                # Support metadata in pixi.toml: [workspace.metadata.longred-skills]
                meta = data.get('workspace', {}).get('metadata', {}).get('longred-skills')
                if isinstance(meta, dict):
                    return meta
            except Exception:
                pass
    return {}


def init_project(root: Path, fmt: str | None = None):
    """Initialize or update longred-skills configuration and Pixi tasks in pyproject.toml or pixi.toml."""
    if fmt == 'pyproject' or (root / 'pyproject.toml').is_file():
        manifest_path = root / 'pyproject.toml'
        is_pyproject = True
    elif (root / 'pixi.toml').is_file() or fmt == 'pixi':
        manifest_path = root / 'pixi.toml'
        is_pyproject = False
    else:
        is_pyproject = (fmt == 'pyproject')
        manifest_path = root / ('pyproject.toml' if is_pyproject else 'pixi.toml')

    if not manifest_path.is_file():
        init_cmd = ['pixi', 'init', '--format', 'pyproject' if is_pyproject else 'pixi']
        subprocess.run(init_cmd, check=True, cwd=root)

    content = manifest_path.read_text(encoding='utf-8')
    data = tomllib.loads(content)

    modified = False
    lines = content.splitlines()

    # 1. Ensure [tool.longred-skills]
    has_config = 'longred-skills' in data.get('tool', {})
    if not has_config:
        config_block = [
            '',
            '[tool.longred-skills]',
            'agents = ["agents", "claude", "cursor"]',
            'environment = "default"',
            'prune = true',
        ]
        lines.extend(config_block)
        modified = True

    # 2. Ensure Pixi tasks
    tasks_to_add = {
        'setup': 'longred-skills install --locked',
        'skills-sync': 'longred-skills sync',
        'skills-clean': 'longred-skills clean',
        'skills-manage': 'longred-skills manage',
    }

    if is_pyproject:
        existing_tasks = data.get('tool', {}).get('pixi', {}).get('tasks', {})
        missing_tasks = {k: v for k, v in tasks_to_add.items() if k not in existing_tasks}
        if missing_tasks:
            if '[tool.pixi.tasks]' in content:
                for i, line in enumerate(lines):
                    if line.strip() == '[tool.pixi.tasks]':
                        for task_k, task_v in reversed(list(missing_tasks.items())):
                            lines.insert(i + 1, f'{task_k} = "{task_v}"')
                        break
            else:
                lines.extend(['', '[tool.pixi.tasks]'] + [f'{k} = "{v}"' for k, v in missing_tasks.items()])
            modified = True
    else:
        existing_tasks = data.get('tasks', {})
        missing_tasks = {k: v for k, v in tasks_to_add.items() if k not in existing_tasks}
        if missing_tasks:
            if '[tasks]' in content:
                for i, line in enumerate(lines):
                    if line.strip() == '[tasks]':
                        for task_k, task_v in reversed(list(missing_tasks.items())):
                            lines.insert(i + 1, f'{task_k} = "{task_v}"')
                        break
            else:
                lines.extend(['', '[tasks]'] + [f'{k} = "{v}"' for k, v in missing_tasks.items()])
            modified = True

    if modified:
        manifest_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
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


def parse_skill_frontmatter(skill_dir: Path) -> dict:
    """Parse and validate a skill's SKILL.md YAML frontmatter.

    Raises ValueError with a concise reason when the skill cannot be presented
    to users; callers warn and skip such skills instead of failing the command.
    """
    if not NAME.fullmatch(skill_dir.name):
        raise ValueError(f'invalid skill directory name: {skill_dir.name!r}')
    skill_file = skill_dir / 'SKILL.md'
    try:
        content = skill_file.read_text(encoding='utf-8', errors='replace')
    except OSError as exc:
        raise ValueError(f'cannot read {skill_file}: {exc}') from exc
    if not content.startswith('---'):
        raise ValueError(f'{skill_file} has no YAML frontmatter')
    parts = content.split('---', 2)
    if len(parts) < 3:
        raise ValueError(f'{skill_file} has no closing frontmatter delimiter')
    try:
        metadata = yaml.safe_load(parts[1]) or {}
    except yaml.YAMLError as exc:
        raise ValueError(f'{skill_file} has malformed YAML frontmatter: {exc}') from exc
    if not isinstance(metadata, dict):
        raise ValueError(f'{skill_file} frontmatter is not a mapping')
    description = metadata.get('description')
    if not isinstance(description, str) or not description.strip():
        raise ValueError(f'{skill_file} has no non-empty description')
    if 'name' in metadata and not isinstance(metadata['name'], str):
        raise ValueError(f'{skill_file} has a non-string name')
    return metadata


def _discover_from(source: Path, label: str) -> list[dict]:
    """Collect valid skills under one share/agent-skills directory."""
    records = []
    if not source.is_dir():
        return records
    for skill in sorted(source.iterdir()):
        if not skill.is_dir() or not (skill / 'SKILL.md').is_file():
            continue
        try:
            metadata = parse_skill_frontmatter(skill)
        except ValueError as exc:
            print(f'warning: skipping invalid skill {skill}: {exc}', file=sys.stderr)
            continue
        records.append({'key': f'{label}:{skill.name}', 'name': skill.name,
                        'path': skill, 'label': label, 'metadata': metadata})
    return records


def _env_skill_source(env_root: Path, environment: str) -> Path:
    return env_root / '.pixi' / 'envs' / environment / 'share' / 'agent-skills'


def discover_local_skills(root: Path, environment: str) -> list[dict]:
    """Discover skills installed in the current Pixi workspace environment."""
    return _discover_from(_env_skill_source(root, environment), f'env:{environment}')


def pixi_global_envs_root() -> Path:
    """Root of Pixi's global environments (PIXI_HOME or ~/.pixi)."""
    pixi_home = os.environ.get('PIXI_HOME')
    return Path(pixi_home) / 'envs' if pixi_home else Path.home() / '.pixi' / 'envs'


def global_skill_sources() -> list[tuple[str, Path]]:
    """All globally discoverable skill trees, labelled by source environment."""
    sources = []
    workspaces = global_workspace_root('default')[1].parent
    if workspaces.is_dir():
        for env_dir in sorted(workspaces.iterdir()):
            if env_dir.is_dir() and NAME.fullmatch(env_dir.name):
                source = _env_skill_source(env_dir, env_dir.name)
                if source.is_dir():
                    sources.append((f'workspace:{env_dir.name}', source))
    envs_root = pixi_global_envs_root()
    if envs_root.is_dir():
        for env_dir in sorted(envs_root.iterdir()):
            if env_dir.is_dir() and NAME.fullmatch(env_dir.name):
                source = env_dir / 'share' / 'agent-skills'
                if source.is_dir():
                    sources.append((f'pixi:{env_dir.name}', source))
    return sources


def discover_global_skills() -> list[dict]:
    """Discover skills from the persistent workspace and all Pixi global envs."""
    records = []
    for label, source in global_skill_sources():
        records.extend(_discover_from(source, label))
    return records


def dedupe_skill_records(records: list[dict]) -> list[dict]:
    """Keep at most one source per skill name, preserving the first choice."""
    selected = []
    kept = {}
    for record in records:
        name = record['name']
        if name in kept:
            print(f'warning: multiple sources for {name}, keeping {kept[name]["label"]}',
                  file=sys.stderr)
            continue
        kept[name] = record
        selected.append(record)
    return selected


def is_skill_linked(record: dict, target: Path) -> bool:
    dest = target / record['name']
    if not dest.is_symlink():
        return False
    try:
        return dest.samefile(record['path']) or dest.resolve() == record['path'].resolve()
    except OSError:
        return False


def default_skill_records(records: list[dict], target: Path) -> list[dict]:
    """Preselect linked skills, or unambiguous skills when nothing is linked."""
    if any(is_skill_linked(record, target) for record in records):
        return [record for record in records if is_skill_linked(record, target)]
    counts = {}
    for record in records:
        counts[record['name']] = counts.get(record['name'], 0) + 1
    return [record for record in records if counts[record['name']] == 1]


def resolve_agents(agent_arg: str | list[str] | None, default_agents: list[str] | None = None) -> list[str]:
    """Resolve agent argument into a deduplicated list of canonical agent names."""
    if not agent_arg:
        if default_agents:
            return resolve_agents(default_agents)
        return ['agents']
    if isinstance(agent_arg, list):
        items = agent_arg
    elif agent_arg == 'all':
        return list(CANONICAL_AGENTS.keys())
    else:
        items = [a.strip() for a in agent_arg.split(',') if a.strip()]

    selected = []
    valid = sorted(list(CANONICAL_AGENTS.keys()) + list(AGENT_ALIASES.keys()) + ['all'])
    for agent in items:
        canonical = AGENT_ALIASES.get(agent, agent)
        if canonical not in CANONICAL_AGENTS:
            raise ValueError(f"Unknown agent: '{agent}'. Valid choices: {', '.join(valid)}")
        if canonical not in selected:
            selected.append(canonical)
    return selected or ['agents']


def prune_dangling(target_root, root, environment, agents):
    """Safely prune symlinks in agent directories that point to deleted or stale skills in this Pixi environment."""
    source = root / '.pixi' / 'envs' / environment / 'share' / 'agent-skills'
    valid_skills = set()
    if source.is_dir():
        valid_skills = {p.name for p in source.iterdir() if p.is_dir() and (p / 'SKILL.md').is_file()}
    pruned = []
    is_global = target_root is not None
    effective_target_root = target_root or root
    for agent in agents:
        target = get_agent_dir(effective_target_root, agent, is_global=is_global)
        if not target.is_dir():
            continue
        for item in list(target.iterdir()):
            if not item.is_symlink():
                continue
            try:
                raw_target = os.readlink(item)
            except OSError:
                continue

            norm_dest = Path(os.path.normpath(item.parent / raw_target))
            # Only our exact name-to-name links are eligible; preserve user aliases.
            if norm_dest == source / item.name and (not norm_dest.exists() or item.name not in valid_skills):
                item.unlink()
                pruned.append((agent, item.name))
                print(f'pruned: {item} (target removed)')
    return pruned


def plan_sync(root, environment, agent, selected=None, allow_empty=False, target_root=None, replaceable=None):
    """Check all destinations before any filesystem or Pixi changes."""
    if not NAME.fullmatch(environment):
        raise ValueError('Invalid environment name')
    is_global = target_root is not None
    target = get_agent_dir(target_root or root, agent, is_global=is_global)
    if (target.parent.exists() or target.parent.is_symlink()) and not target.parent.is_dir():
        raise FileExistsError(f'Agent configuration directory conflicts: {target.parent}')
    if (target.exists() or target.is_symlink()) and not target.is_dir():
        raise FileExistsError(f'Agent skill directory conflicts: {target}')
    source = root / '.pixi' / 'envs' / environment / 'share' / 'agent-skills'
    if not source.is_dir():
        if allow_empty:
            return [], []
        raise ValueError(f'No installed skills found in {source}')
    skills = sorted(p for p in source.iterdir() if p.is_dir() and (p / 'SKILL.md').is_file())
    if selected:
        skills = [p for p in skills if p.name == selected]
        if not skills:
            raise ValueError(f'Skill not found in environment: {selected}')
    if not skills:
        if allow_empty:
            return [], []
        raise ValueError('No installed skills found')
    actions = []
    for skill in skills:
        if not NAME.fullmatch(skill.name):
            raise ValueError(f'Invalid skill name: {skill.name}')
        dest = target / skill.name
        if dest.is_symlink():
            if replaceable is not None:
                try:
                    Path(os.path.normpath(dest.parent / os.readlink(dest))).relative_to(replaceable)
                    # A managed link the caller will replace (e.g. switch's clean step).
                    continue
                except (ValueError, OSError):
                    pass
            if dest.resolve() != skill.resolve():
                raise FileExistsError(f'Existing symlink conflicts: {dest}')
        elif dest.exists():
            raise FileExistsError(f'Existing path conflicts: {dest}')
        else:
            actions.append((skill, dest))
    return skills, actions


def sync(root, environment, agent_choice, selected=None, target_root=None, prune=True):
    """Synchronize installed skills to one or more agent directories."""
    agents = resolve_agents(agent_choice)
    effective_target_root = target_root or root
    is_global = target_root is not None
    plans = [(agent, *plan_sync(root, environment, agent, selected, target_root=target_root))
             for agent in agents]
    for agent, skills, actions in plans:
        target = get_agent_dir(effective_target_root, agent, is_global=is_global)
        target.mkdir(parents=True, exist_ok=True)
        for skill, dest in actions:
            try:
                dest.symlink_to(os.path.relpath(skill, dest.parent), target_is_directory=True)
                print(f'linked: {dest} -> {skill}')
            except OSError as exc:
                if sys.platform == 'win32' and getattr(exc, 'winerror', None) == 1314:
                    raise OSError(
                        f'Failed to create symlink {dest}: Windows requires Developer Mode '
                        'or administrator privileges to create directory symlinks. '
                        'Please enable Developer Mode in Windows Settings.'
                    ) from exc
                raise
        print(f'{len(skills)} skill(s) available for {agent}')

    if target_root is None:
        ensure_gitignore(root)

    if prune and not selected:
        prune_dangling(target_root, root, environment, agents)


def clean(root: Path, environment: str, agent_choice: str | None, all_envs: bool = False, target_root: Path | None = None):
    """Safely remove managed symlinks pointing to this Pixi environment (or all Pixi environments)."""
    agents = resolve_agents(agent_choice)
    effective_target_root = target_root or root
    is_global = target_root is not None
    envs_dir = root / '.pixi' / 'envs'

    cleaned = []
    for agent in agents:
        target = get_agent_dir(effective_target_root, agent, is_global=is_global)
        if not target.is_dir():
            continue
        for item in list(target.iterdir()):
            if not item.is_symlink():
                continue
            try:
                raw_target = os.readlink(item)
            except OSError:
                continue
            norm_dest = Path(os.path.normpath(item.parent / raw_target))

            should_clean = False
            if all_envs:
                try:
                    norm_dest.relative_to(envs_dir)
                    should_clean = True
                except ValueError:
                    try:
                        item.resolve().relative_to(envs_dir.resolve())
                        should_clean = True
                    except (ValueError, OSError):
                        pass
            else:
                source = envs_dir / environment / 'share' / 'agent-skills'
                try:
                    norm_dest.relative_to(source)
                    should_clean = True
                except ValueError:
                    try:
                        item.resolve().relative_to(source.resolve())
                        should_clean = True
                    except (ValueError, OSError):
                        pass

            if should_clean:
                item.unlink()
                cleaned.append((agent, item.name))
                print(f'cleaned: {item}')
    print(f'Cleaned {len(cleaned)} skill link(s)')
    return cleaned


def switch_environment(root: Path, target_env: str, agent_choice: str | None, target_root: Path | None = None):
    """Switch active skill links to target_env by cleaning old environment links and syncing target_env."""
    if not NAME.fullmatch(target_env):
        raise ValueError('Invalid environment name')
    print(f'Switching skills to environment: {target_env}')
    # Preflight every agent's plan for the target environment before removing any
    # links, so a missing environment or a conflicting path cannot leave the old
    # projection already deleted. Links pointing into this workspace's Pixi
    # environments are replaceable: the clean step removes them before syncing.
    envs_dir = root / '.pixi' / 'envs'
    for agent in resolve_agents(agent_choice):
        plan_sync(root, target_env, agent, target_root=target_root, replaceable=envs_dir)
    clean(root, target_env, agent_choice, all_envs=True, target_root=target_root)
    sync(root, target_env, agent_choice, target_root=target_root, prune=True)


def manage_interactive(root: Path, environment: str, agent_choice: str | None, target_root: Path | None = None):
    """Interactive TUI to select and toggle skills for target agent."""
    agents = resolve_agents(agent_choice)
    agent = agents[0]
    effective_target_root = target_root or root
    is_global = target_root is not None
    records = discover_global_skills() if is_global else discover_local_skills(root, environment)
    if not records:
        scope = 'all Pixi environments' if is_global else f'environment {environment}'
        print(f'No installed skills found in {scope}')
        return

    target = get_agent_dir(effective_target_root, agent, is_global=is_global)
    target.mkdir(parents=True, exist_ok=True)
    preselected = {record['key'] for record in default_skill_records(records, target)}

    selected_keys = set()
    use_questionary = False
    try:
        import questionary
        if sys.stdin.isatty():
            use_questionary = True
    except ImportError:
        pass

    def title_for(record):
        desc = record['metadata'].get('description', '')
        suffix = f" ({desc[:60]}...)" if len(desc) > 60 else f" ({desc})" if desc else ''
        return f"{record['name']} [{record['label']}]{suffix}"

    if use_questionary:
        choices = [questionary.Choice(title=title_for(record), value=record['key'],
                                      checked=record['key'] in preselected)
                   for record in records]
        answer = questionary.checkbox(
            f"Select skills to enable for '{agent}' ({target}):",
            choices=choices,
            instruction="(space: toggle, enter: confirm, a: toggle all)"
        ).ask()
        if answer is None:
            print("Cancelled.")
            return
        selected_keys = set(answer)
    else:
        print(f"\nManaging skills for '{agent}' in {target}:")
        if not sys.stdin.isatty():
            return
        current_state = {record['key']: record['key'] in preselected for record in records}
        print('\n'.join(f"  [{idx}] {'[x]' if record['key'] in preselected else '[ ]'} "
                        f"{title_for(record)}" for idx, record in enumerate(records, 1)))
        print("\nEnter skill numbers to toggle (e.g. '1, 2'), 'all', 'none', or 'c' to save/continue:")
        while True:
            try:
                line = input("> ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                print("\nCancelled.")
                return
            if line in ('c', 'save', 'exit', 'q', ''):
                break
            if line == 'all':
                current_state = {key: True for key in current_state}
            elif line == 'none':
                current_state = {key: False for key in current_state}
            else:
                for part in line.split(','):
                    part = part.strip()
                    if part.isdigit():
                        idx = int(part)
                        if 1 <= idx <= len(records):
                            key = records[idx - 1]['key']
                            current_state[key] = not current_state[key]
            print('\n'.join(f"  [{idx}] {'[x]' if current_state[record['key']] else '[ ]'} "
                            f"{title_for(record)}" for idx, record in enumerate(records, 1)))
            print("Toggle more or enter 'c' to save:")
        selected_keys = {key for key, enabled in current_state.items() if enabled}

    selected = dedupe_skill_records([record for record in records if record['key'] in selected_keys])
    selected_keys = {record['key'] for record in selected}
    to_link = [record for record in selected if not is_skill_linked(record, target)]
    to_unlink = [record for record in records
                 if record['key'] not in selected_keys and is_skill_linked(record, target)]
    for record in to_link:
        skill = record['path']
        dest = target / record['name']
        if dest.exists() and not dest.is_symlink():
            print(f'warning: skipping {dest}: existing non-managed path', file=sys.stderr)
            continue
        if dest.is_symlink():
            dest.unlink()
        dest.symlink_to(os.path.relpath(skill, dest.parent), target_is_directory=True)
        print(f'linked: {dest} -> {skill}')
    for record in to_unlink:
        dest = target / record['name']
        if dest.is_symlink():
            dest.unlink()
            print(f'unlinked: {dest}')
    print(f"Updated skills for '{agent}': {len(selected)} enabled")
    if target_root is None:
        ensure_gitignore(root)


def fetch_repodata():
    """Fetch remote repository metadata from the published channel."""
    with httpx.Client(trust_env=False, follow_redirects=True, timeout=30) as client:
        response = client.get(CHANNEL + '/noarch/repodata.json')
        response.raise_for_status()
        return response.json()


def resolve_package_name(input_name: str, repodata=None) -> str:
    """Resolve friendly names (e.g. 'find-skills') to canonical 'agent-skill-*' package names."""
    if NAME.fullmatch(input_name) and input_name.startswith('agent-skill-'):
        return input_name
    if repodata is None:
        try:
            repodata = fetch_repodata()
        except Exception:
            repodata = {}
    packages = repodata.get('packages.conda', {}) | repodata.get('packages', {})
    known_names = {p['name'] for p in packages.values() if p['name'].startswith('agent-skill-')}

    candidate = f'agent-skill-{input_name}'
    if candidate in known_names:
        return candidate

    suffix = f'-{input_name}'
    matches = sorted({name for name in known_names if name.endswith(suffix)})
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValueError(f"Ambiguous skill name '{input_name}'. Matching packages: {', '.join(matches)}")

    substring_matches = sorted({name for name in known_names if input_name.lower() in name.lower()})
    if len(substring_matches) == 1:
        return substring_matches[0]
    if len(substring_matches) > 1:
        raise ValueError(f"Ambiguous skill name '{input_name}'. Matching packages: {', '.join(substring_matches)}")

    raise ValueError(f"Expected an agent-skill-* package name or known skill name, got '{input_name}'")


def version_sort_key(version: str):
    """Order dot-separated versions numerically (0.0.10 above 0.0.9), with
    suffixed pre-release segments below their bare release (1.0rc1 < 1.0)."""
    key = []
    for segment in str(version or '0').split('.'):
        match = re.match(r'(\d+)(.*)', segment)
        if match:
            key.append((int(match.group(1)), 0 if match.group(2) else 1, match.group(2)))
        else:
            key.append((-1, 0, segment))
    return key


def find_skills(query: str):
    """Search published skills by package name and description/summary."""
    data = fetch_repodata()
    packages = data.get('packages.conda', {}) | data.get('packages', {})
    q = query.lower()
    matches = {}
    for p in packages.values():
        name = p.get('name', '')
        if not name.startswith('agent-skill-'):
            continue
        summary = p.get('summary', '') or p.get('about', {}).get('summary', '')
        if not q or q in name.lower() or q in summary.lower():
            version = p.get('version', '')
            if name not in matches or version_sort_key(version) > version_sort_key(matches[name][0]):
                matches[name] = (version, summary)

    if not matches:
        print('No matching skills')
        return

    max_len = max(len(name) for name in matches)
    for name in sorted(matches):
        version, summary = matches[name]
        ver_str = f'v{version}' if version else ''
        if summary:
            print(f'{name:<{max_len}}  {ver_str:<8}  {summary}')
        else:
            print(f'{name:<{max_len}}  {ver_str}')


def show_info(name: str, root: Path, environment: str, target_root: Path | None):
    """Show detailed metadata and agent link status for an installed skill or channel package."""
    effective_target_root = target_root or root
    is_global = target_root is not None
    records = discover_global_skills() if is_global else discover_local_skills(root, environment)
    match = next((record for record in records
                  if record['name'] == name or name.endswith(f"-{record['name']}")), None)
    if match:
        skill_dir = match['path']
        frontmatter = match['metadata']
        linked_agents = []
        for agent_key in CANONICAL_AGENTS.keys():
            agent_dir = get_agent_dir(effective_target_root, agent_key, is_global=is_global)
            agent_link = agent_dir / skill_dir.name
            try:
                if agent_link.is_symlink() and (agent_link.samefile(skill_dir) or agent_link.resolve() == skill_dir.resolve()):
                    linked_agents.append(agent_key)
            except OSError:
                pass

        print(f'Skill:        {skill_dir.name}')
        if frontmatter.get('name'):
            print(f'Display Name: {frontmatter.get("name")}')
        if frontmatter.get('description'):
            print(f'Description:  {frontmatter.get("description")}')
        print(f'Source:       {match["label"]}')
        print(f'Path:         {skill_dir}')
        print(f'Agents:       {", ".join(linked_agents) if linked_agents else "none"}')
        return

    resolved_package = resolve_package_name(name)
    data = fetch_repodata()
    packages = data.get('packages.conda', {}) | data.get('packages', {})
    found = [p for p in packages.values() if p.get('name') == resolved_package]
    if found:
        latest = max(found, key=lambda x: version_sort_key(x.get('version', '0')))
        print(f'Package:      {latest.get("name")}')
        print(f'Version:      {latest.get("version")}')
        print(f'Summary:      {latest.get("summary", "No summary provided")}')
        print(f'License:      {latest.get("license", "Unknown")}')
        deps = latest.get('depends', [])
        if deps:
            print(f'Dependencies: {", ".join(deps)}')
        print('Status:       Available in channel (not installed in current environment)')
    else:
        print(f"Skill or package '{name}' not found.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    find = sub.add_parser('find', help='Search published skill package names and summaries')
    find.add_argument('query', nargs='?', default='')

    init_cmd = sub.add_parser('init', help='Initialize longred-skills configuration and Pixi tasks in pyproject.toml or pixi.toml')
    init_cmd.add_argument('--format', choices=['pyproject', 'pixi'], default=None,
                          help='Manifest format to initialize (default: auto-detect existing or pyproject/pixi)')

    for command in ('add', 'remove', 'update', 'sync', 'list', 'info', 'clean', 'switch', 'manage'):
        p = sub.add_parser(command)
        if command in ('add', 'remove', 'info'):
            p.add_argument('package')
        elif command == 'switch':
            p.add_argument('target_environment')
        elif command == 'update':
            p.add_argument('package', nargs='?', default=None)
        elif command == 'sync':
            p.add_argument('--skill')
            p.add_argument('--prune', action='store_true', default=True,
                           help='Clean up stale symlinks pointing to deleted skills (default: true)')
        elif command == 'clean':
            p.add_argument('--all-envs', action='store_true', help='Clean skill symlinks across all Pixi environments')
        elif command == 'list':
            p.add_argument('-v', '--verbose', action='store_true', help='Show detailed agent link status')

        p.add_argument('-e', '--environment', default=None,
                       help='Target environment (default: configured in pixi.toml or "default")')
        p.add_argument('-g', '--global', dest='global_scope', action='store_true',
                       help='Use the persistent global skill workspace and home directory')
        if command not in ('find', 'info', 'list', 'switch'):
            p.add_argument('-a', '--agent', default=None,
                           help='Target agent(s): agents, claude, cursor, windsurf, copilot, or all (or aliases like codex, cline)')

    install = sub.add_parser('install', help='Install the configured Pixi environment and sync agent skills')
    install.add_argument('-e', '--environment', default=None, help='Environment to install and synchronize')
    install.add_argument('-a', '--agent', default=None, help='Agent(s) to synchronize')
    lock_options = install.add_mutually_exclusive_group()
    lock_options.add_argument('--locked', action='store_true', help='Require an up-to-date lockfile')
    lock_options.add_argument('--frozen', action='store_true', help='Install from the existing lockfile')
    install.add_argument('--offline', action='store_true', help='Install without network access')

    hook = sub.add_parser('hook', help='Explicit post-install integration commands')
    hook_sub = hook.add_subparsers(dest='hook_action', required=True)
    hook_install = hook_sub.add_parser('install', help='Quietly sync skills after pixi install')
    hook_install.add_argument('-e', '--environment', default=None)
    hook_install.add_argument('-a', '--agent', default=None)
    hook_install.add_argument('--prune', action='store_true', default=True)

    args = parser.parse_args()

    root = project_root(Path.cwd()) if args.command not in ('find', 'init') and not getattr(args, 'global_scope', False) else Path.cwd()
    target_root = None
    if args.command not in ('find', 'init') and getattr(args, 'global_scope', False):
        env_name = getattr(args, 'environment', None) or 'default'
        target_root, root = global_workspace_root(env_name)
        args.environment = 'default'

    config = read_config(root) if not getattr(args, 'global_scope', False) else {}

    # Resolve default agent from config if not passed via CLI
    if getattr(args, 'agent', None) is None:
        cfg_agents = config.get('agents') or config.get('default_agents')
        if cfg_agents:
            args.agent = ','.join(cfg_agents) if isinstance(cfg_agents, list) else str(cfg_agents)
        else:
            args.agent = 'agents'

    # Resolve default environment from config if not passed via CLI
    if getattr(args, 'environment', None) is None:
        args.environment = config.get('environment') or config.get('default_environment') or 'default'

    if args.command not in ('find', 'init') and not NAME.fullmatch(args.environment):
        raise ValueError('Invalid environment name')

    if args.command == 'find':
        find_skills(args.query)

    elif args.command == 'init':
        init_project(Path.cwd(), fmt=args.format)

    elif args.command == 'info':
        show_info(args.package, root, args.environment, target_root=target_root)

    elif args.command == 'add':
        pkg = resolve_package_name(args.package)
        agents = resolve_agents(args.agent)
        for agent in agents:
            plan_sync(root, args.environment, agent, allow_empty=True, target_root=target_root)
        if target_root is not None:
            root.mkdir(parents=True, exist_ok=True)
            manifest = root / 'pixi.toml'
            if not manifest.exists():
                subprocess.run(['pixi', 'init', '--format', 'pixi', '--channel',
                                'https://prefix.dev/conda-forge'], check=True, cwd=root)
        manifest_file = get_manifest_path(root)
        manifest_args = ['--manifest-path', str(manifest_file)] if manifest_file.name == 'pyproject.toml' and manifest_file.is_file() else []
        try:
            subprocess.run(['pixi', 'workspace', 'channel', 'add', *manifest_args, '-e', args.environment, CHANNEL], check=True, cwd=root)
            subprocess.run(['pixi', 'add', *manifest_args, '-e', args.environment, '--pinning-strategy', 'latest-up',
                            f'{CHANNEL}::{pkg}'], check=True, cwd=root)
        except subprocess.CalledProcessError as exc:
            raise RuntimeError('Pixi could not add the package; the project channel may already have changed. '
                               'Inspect pixi.toml and pixi.lock before retrying.') from exc
        try:
            sync(root, args.environment, args.agent, target_root=target_root)
        except (ValueError, OSError) as exc:
            raise RuntimeError(f'Pixi added {pkg}, but agent synchronization failed: {exc}. '
                               'The manifest, lockfile, and environment may have changed; resolve the conflict '
                               'and run longred-skills sync.') from exc

    elif args.command == 'remove':
        pkg = resolve_package_name(args.package)
        manifest_file = get_manifest_path(root)
        manifest_args = ['--manifest-path', str(manifest_file)] if manifest_file.name == 'pyproject.toml' and manifest_file.is_file() else []
        try:
            subprocess.run(['pixi', 'remove', *manifest_args, '-e', args.environment, pkg], check=True, cwd=root)
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(f'Pixi could not remove package {pkg}') from exc
        prune_agents = list(CANONICAL_AGENTS.keys()) if args.agent == 'agents' else resolve_agents(args.agent)
        prune_dangling(target_root or root, root, args.environment, prune_agents)
        print(f'Removed {pkg} and pruned associated agent links')

    elif args.command == 'update':
        manifest_file = get_manifest_path(root)
        manifest_args = ['--manifest-path', str(manifest_file)] if manifest_file.name == 'pyproject.toml' and manifest_file.is_file() else []
        cmd = ['pixi', 'update', *manifest_args, '-e', args.environment]
        if args.package:
            pkg = resolve_package_name(args.package)
            cmd.append(pkg)
        try:
            subprocess.run(cmd, check=True, cwd=root)
        except subprocess.CalledProcessError as exc:
            raise RuntimeError('Pixi update failed') from exc
        sync(root, args.environment, args.agent, target_root=target_root)

    elif args.command == 'sync':
        sync(root, args.environment, args.agent, args.skill, target_root=target_root, prune=args.prune)

    elif args.command == 'clean':
        clean(root, args.environment, args.agent, all_envs=args.all_envs, target_root=target_root)

    elif args.command == 'switch':
        switch_environment(root, args.target_environment, args.agent, target_root=target_root)

    elif args.command == 'manage':
        manage_interactive(root, args.environment, args.agent, target_root=target_root)

    elif args.command in ('install', 'hook'):
        if args.command == 'install':
            if not any((root / name).is_file() for name in ('pixi.toml', 'pyproject.toml')):
                raise ValueError('No Pixi workspace found')
            resolve_agents(args.agent)
            cmd = ['pixi', 'install', '--environment', args.environment]
            for flag in ('locked', 'frozen', 'offline'):
                if getattr(args, flag):
                    cmd.append(f'--{flag}')
            subprocess.run(cmd, check=True, cwd=root)
        source = root / '.pixi' / 'envs' / args.environment / 'share' / 'agent-skills'
        if source.is_dir() and any(p.is_dir() and (p / 'SKILL.md').is_file() for p in source.iterdir()):
            try:
                sync(root, args.environment, args.agent, target_root=target_root)
            except (ValueError, OSError) as exc:
                context = 'Pixi install completed, but ' if args.command == 'install' else ''
                raise RuntimeError(f'{context}skill synchronization failed: {exc}. '
                                   'Resolve the conflict and run longred-skills sync.') from exc
        elif args.command == 'install':
            prune_dangling(None, root, args.environment, resolve_agents(args.agent))
            print('No skills installed in the selected environment')

    else:  # list
        records = (discover_global_skills() if target_root is not None
                   else discover_local_skills(root, args.environment))
        effective_target_root = target_root or root
        is_global = target_root is not None
        for record in records:
            label = f' [{record["label"]}]' if is_global else ''
            if getattr(args, 'verbose', False):
                linked = []
                for agent_key in CANONICAL_AGENTS.keys():
                    agent_dir = get_agent_dir(effective_target_root, agent_key, is_global=is_global)
                    link = agent_dir / record['name']
                    try:
                        if link.is_symlink() and (link.samefile(record['path']) or link.resolve() == record['path'].resolve()):
                            linked.append(agent_key)
                    except OSError:
                        pass
                links_str = f" (linked: {', '.join(linked)})" if linked else " (not linked)"
                print(f'{record["name"]}{label}{links_str}')
            else:
                print(f'{record["name"]}{label}')


def run():
    try:
        main()
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError, httpx.HTTPError) as exc:
        print(f'longred-skills: {exc}', file=sys.stderr)
        raise SystemExit(1) from None
