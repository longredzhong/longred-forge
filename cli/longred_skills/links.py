"""Plan, create, prune, and clean managed skill symlinks."""
import os
import sys
from pathlib import Path

from .config import AGENT_ALIASES, CANONICAL_AGENTS, ensure_gitignore, get_agent_dir
from .selection import read_selection, selected_skills


def _strip_extended_prefix(raw: str) -> str:
    """Drop the Windows extended-length prefix from a link target.

    Windows returns ``\\\\?\\`` paths from ``readlink`` when a link was created
    with an absolute target, which would otherwise never compare equal to the
    ordinary workspace paths used everywhere else.
    """
    if raw.startswith('\\\\?\\UNC\\'):
        return '\\\\' + raw[8:]
    if raw.startswith('\\\\?\\'):
        return raw[4:]
    return raw


def link_target(link: Path) -> Path:
    """Return a symlink's destination as a normalized path."""
    return Path(os.path.normpath(link.parent / _strip_extended_prefix(os.readlink(link))))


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


def prune_dangling(target_root, root, environment, agents, allowed=None):
    """Safely prune symlinks in agent directories that point to deleted or stale skills in this Pixi environment.

    ``allowed`` additionally removes managed links that are no longer selected.
    """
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
                norm_dest = link_target(item)
            except OSError:
                continue

            # Only our exact name-to-name links are eligible; preserve user aliases.
            deselected = allowed is not None and item.name not in allowed
            if norm_dest == source / item.name and (not norm_dest.exists() or item.name not in valid_skills or deselected):
                item.unlink()
                pruned.append((agent, item.name))
                print(f'pruned: {item} (target removed)')
    return pruned


def _link_points_to(target: Path, source: Path) -> bool:
    """Whether ``target`` is a symlink that resolves to ``source``."""
    if not target.is_symlink():
        return False
    try:
        return link_target(target).resolve(strict=False) == source.resolve(strict=False)
    except OSError:
        return False


def plan_sync(root, environment, agent, selected=None, allow_empty=False, target_root=None, replaceable=None,
              allowed=None):
    """Check all destinations before any filesystem or Pixi changes.

    ``allowed`` restricts the projection to the agent's persisted selection.
    """
    from .discovery import NAME

    if not NAME.fullmatch(environment):
        raise ValueError('Invalid environment name')
    is_global = target_root is not None
    target = get_agent_dir(target_root or root, agent, is_global=is_global)
    source = root / '.pixi' / 'envs' / environment / 'share' / 'agent-skills'
    managed_link = _link_points_to(target, source)
    if not managed_link:
        if (target.parent.exists() or target.parent.is_symlink()) and not target.parent.is_dir():
            raise FileExistsError(f'Agent configuration directory conflicts: {target.parent}')
        if (target.exists() or target.is_symlink()) and not target.is_dir():
            raise FileExistsError(f'Agent skill directory conflicts: {target}')
    if not source.is_dir():
        if allow_empty:
            return [], []
        raise ValueError(f'No installed skills found in {source}')
    skills = sorted(p for p in source.iterdir() if p.is_dir() and (p / 'SKILL.md').is_file())
    if selected:
        skills = [p for p in skills if p.name == selected]
        if not skills:
            raise ValueError(f'Skill not found in environment: {selected}')
    if allowed is not None:
        skills = [p for p in skills if p.name in allowed]
    if not skills:
        if allow_empty:
            return [], []
        raise ValueError('No installed skills found')
    if managed_link:
        for skill in skills:
            if not NAME.fullmatch(skill.name):
                raise ValueError(f'Invalid skill name: {skill.name}')
        return skills, []
    actions = []
    for skill in skills:
        if not NAME.fullmatch(skill.name):
            raise ValueError(f'Invalid skill name: {skill.name}')
        dest = target / skill.name
        if dest.is_symlink():
            if replaceable is not None:
                try:
                    link_target(dest).relative_to(replaceable)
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


def sync(root, environment, agent_choice, selected=None, target_root=None, prune=True, gitignore=True):
    """Synchronize installed skills to one or more agent directories.

    ``gitignore`` is the project's configured value; it is applied on top of
    the per-project opt-out already honored by :func:`ensure_gitignore`.
    """
    agents = resolve_agents(agent_choice)
    effective_target_root = target_root or root
    is_global = target_root is not None
    environments = read_selection(root)
    allowed_by_agent = {}
    plans = []
    for agent in agents:
        allowed = None if selected is not None else selected_skills(environments, environment, agent)
        allowed_by_agent[agent] = allowed
        plans.append((agent, *plan_sync(root, environment, agent, selected, target_root=target_root,
                                        allow_empty=allowed is not None, allowed=allowed)))
    created = []
    try:
        for agent, skills, actions in plans:
            target = get_agent_dir(effective_target_root, agent, is_global=is_global)
            if not (target.is_symlink() and not actions):
                target.mkdir(parents=True, exist_ok=True)
            for skill, dest in actions:
                try:
                    dest.symlink_to(os.path.relpath(skill, dest.parent), target_is_directory=True)
                except OSError as exc:
                    if sys.platform == 'win32' and getattr(exc, 'winerror', None) == 1314:
                        raise OSError(
                            f'Failed to create symlink {dest}: Windows requires Developer Mode '
                            'or administrator privileges to create directory symlinks. '
                            'Please enable Developer Mode in Windows Settings.'
                        ) from exc
                    raise
                created.append(dest)
                print(f'linked: {dest} -> {skill}')
            print(f'{len(skills)} skill(s) available for {agent}')
    except BaseException:
        # All plans were preflighted, so a failure here is environmental: undo
        # this run's links instead of leaving a half-synchronized projection.
        for dest in reversed(created):
            try:
                dest.unlink()
            except OSError:
                pass
        raise

    if target_root is None and gitignore:
        ensure_gitignore(root)

    if prune and not selected:
        for agent in agents:
            prune_dangling(target_root, root, environment, [agent], allowed=allowed_by_agent[agent])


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
                norm_dest = link_target(item)
            except OSError:
                continue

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
    from .discovery import NAME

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
