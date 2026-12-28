"""Install published skill packages with Pixi and expose them to project agents.

The implementation lives in focused modules and is re-exported here so the
package keeps a single public surface:
  config.py     workspace discovery, project config, .gitignore
  discovery.py  installed-skill discovery and SKILL.md validation
  links.py      symlink planning, sync, prune, clean, switch
  selection.py  persisted per-agent skill selections
  channel.py    prefix.dev repodata queries
  manage.py     interactive selector
  commands.py   shared command helpers
"""
import argparse
import subprocess
import sys
from pathlib import Path

import httpx

from .channel import (CHANNEL, NAME, fetch_repodata, find_skills as _find_skills,
                      resolve_package_name as _resolve_package_name, version_sort_key)
from .commands import manifest_args as manifest_args_for, prune_default
from .config import (AGENT_ALIASES, AGENT_ENVIRONMENT, AGENTS, CANONICAL_AGENTS,
                     GITIGNORE_ENTRIES, AgentPath, ensure_agent_skills_symlink,
                     ensure_gitignore, get_agent_dir, get_manifest_path,
                     global_workspace_root, init_project, is_linked_skill,
                     project_root, read_config)
from .discovery import (NAME, _discover_from, dedupe_skill_records, default_skill_records,
                        discover_global_skills, discover_local_skills, parse_skill_frontmatter)
from .links import (clean, plan_sync, prune_dangling, resolve_agents, switch_environment, sync)
from .manage import manage_interactive
from .selection import read_selection, selected_skills, selection_path, update_selection, write_selection

__all__ = [
    'AGENTS', 'AGENT_ALIASES', 'AGENT_ENVIRONMENT', 'CANONICAL_AGENTS', 'GITIGNORE_ENTRIES', 'AgentPath',
    'clean', 'dedupe_skill_records', 'default_skill_records', 'discover_global_skills',
    'discover_local_skills', 'ensure_agent_skills_symlink', 'ensure_gitignore', 'find_skills',
    'get_agent_dir', 'get_manifest_path', 'global_workspace_root', 'init_project',
    'manage_interactive', 'parse_skill_frontmatter', 'plan_sync', 'project_root',
    'prune_dangling', 'read_config', 'read_selection', 'resolve_agents',
    'resolve_package_name', 'run', 'selected_skills', 'selection_path', 'sync',
    'switch_environment', 'update_selection', 'version_sort_key', 'write_selection',
]


def resolve_package_name(input_name: str, repodata: dict | None = None) -> str:
    """Resolve a friendly skill name against the channel catalog.

    The catalog is fetched only when the caller does not already have one; a
    network failure propagates instead of reading as an unknown package.
    Canonical names never touch the network.
    """
    if NAME.fullmatch(input_name) and input_name.startswith('agent-skill-'):
        return input_name
    return _resolve_package_name(input_name, repodata if repodata is not None else fetch_repodata())


def find_skills(query: str, repodata: dict | None = None):
    """Search the published channel, fetching its catalog unless one is given."""
    return _find_skills(query, repodata if repodata is not None else fetch_repodata())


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
            if is_linked_skill(agent_dir / skill_dir.name, skill_dir):
                linked_agents.append(agent_key)

        print(f'Skill:        {skill_dir.name}')
        if frontmatter.get('name'):
            print(f'Display Name: {frontmatter.get("name")}')
        if frontmatter.get('description'):
            print(f'Description:  {frontmatter.get("description")}')
        print(f'Source:       {match["label"]}')
        print(f'Path:         {skill_dir}')
        print(f'Agents:       {", ".join(linked_agents) if linked_agents else "none"}')
        return

    data = fetch_repodata()
    resolved_package = resolve_package_name(name, repodata=data)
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


def _command_add(args, root, target_root, config):
    pkg = resolve_package_name(args.package)
    agents = resolve_agents(args.agent)
    environments = read_selection(root)
    for agent in agents:
        plan_sync(root, args.environment, agent, allow_empty=True, target_root=target_root,
                  allowed=selected_skills(environments, args.environment, agent))
    before = {record['name'] for record in discover_local_skills(root, args.environment)}
    if target_root is not None:
        root.mkdir(parents=True, exist_ok=True)
        manifest = root / 'pixi.toml'
        if not manifest.exists():
            subprocess.run(['pixi', 'init', '--format', 'pixi', '--channel',
                            'https://prefix.dev/conda-forge'], check=True, cwd=root)
    manifest_args = manifest_args_for(root)
    try:
        subprocess.run(['pixi', 'workspace', 'channel', 'add', *manifest_args, '-e', args.environment, CHANNEL], check=True, cwd=root)
        subprocess.run(['pixi', 'add', *manifest_args, '-e', args.environment, '--pinning-strategy', 'latest-up',
                        f'{CHANNEL}::{pkg}'], check=True, cwd=root)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError('Pixi could not add the package; the project channel may already have changed. '
                           'Inspect pixi.toml and pixi.lock before retrying.') from exc
    added = {record['name'] for record in discover_local_skills(root, args.environment)} - before
    source = root / '.pixi' / 'envs' / args.environment / 'share' / 'agent-skills'
    if not added and not source.is_dir():
        # `pixi add` updates the manifest and lockfile but may leave a named
        # environment uninstalled (notably a fresh `agent` environment).
        try:
            subprocess.run(['pixi', 'install', *manifest_args, '--environment', args.environment],
                           check=True, cwd=root)
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(f'Pixi added {pkg}, but environment {args.environment} could not be installed') from exc
        added = {record['name'] for record in discover_local_skills(root, args.environment)} - before
    for agent in agents:
        update_selection(root, args.environment, agent, add=added)
    try:
        sync(root, args.environment, args.agent, target_root=target_root, prune=prune_default(config))
    except (ValueError, OSError) as exc:
        raise RuntimeError(f'Pixi added {pkg}, but agent synchronization failed: {exc}. '
                           'The manifest, lockfile, and environment may have changed; resolve the conflict '
                           'and run longred-skills sync.') from exc


def _command_remove(args, root, target_root):
    pkg = resolve_package_name(args.package)
    manifest_args = manifest_args_for(root)
    try:
        subprocess.run(['pixi', 'remove', *manifest_args, '-e', args.environment, pkg], check=True, cwd=root)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f'Pixi could not remove package {pkg}') from exc
    prune_agents = list(CANONICAL_AGENTS.keys()) if args.agent == 'agents' else resolve_agents(args.agent)
    prune_dangling(target_root or root, root, args.environment, prune_agents)
    print(f'Removed {pkg} and pruned associated agent links')


def _command_update(args, root, target_root, config):
    cmd = ['pixi', 'update', *manifest_args_for(root), '-e', args.environment]
    if args.package:
        cmd.append(resolve_package_name(args.package))
    try:
        subprocess.run(cmd, check=True, cwd=root)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError('Pixi update failed') from exc
    sync(root, args.environment, args.agent, target_root=target_root, prune=prune_default(config))


def _command_install(args, root, target_root, config):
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
            sync(root, args.environment, args.agent, target_root=target_root, prune=prune_default(config))
        except (ValueError, OSError) as exc:
            context = 'Pixi install completed, but ' if args.command == 'install' else ''
            raise RuntimeError(f'{context}skill synchronization failed: {exc}. '
                               'Resolve the conflict and run longred-skills sync.') from exc
    elif args.command == 'install':
        prune_dangling(None, root, args.environment, resolve_agents(args.agent))
        print('No skills installed in the selected environment')


def _command_list(args, root, target_root):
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
                if is_linked_skill(agent_dir / record['name'], record['path']):
                    linked.append(agent_key)
            links_str = f" (linked: {', '.join(linked)})" if linked else " (not linked)"
            print(f'{record["name"]}{label}{links_str}')
        else:
            print(f'{record["name"]}{label}')


def _build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    find = sub.add_parser('find', help='Search published skill package names and summaries')
    find.add_argument('query', nargs='?', default='')

    init_cmd = sub.add_parser('init', help='Initialize longred-skills configuration, Pixi tasks, and the agent environment in pyproject.toml or pixi.toml')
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
            p.add_argument('--prune', action=argparse.BooleanOptionalAction, default=None,
                           help='Clean up stale symlinks pointing to deleted skills (default: from project config, else true)')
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
    hook_install.add_argument('--prune', action=argparse.BooleanOptionalAction, default=None)
    return parser


def main():
    args = _build_parser().parse_args()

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
        _command_add(args, root, target_root, config)
    elif args.command == 'remove':
        _command_remove(args, root, target_root)
    elif args.command == 'update':
        _command_update(args, root, target_root, config)
    elif args.command == 'sync':
        prune = args.prune if args.prune is not None else prune_default(config)
        sync(root, args.environment, args.agent, args.skill, target_root=target_root, prune=prune)
    elif args.command == 'clean':
        clean(root, args.environment, args.agent, all_envs=args.all_envs, target_root=target_root)
    elif args.command == 'switch':
        switch_environment(root, args.target_environment, args.agent, target_root=target_root)
    elif args.command == 'manage':
        manage_interactive(root, args.environment, args.agent, target_root=target_root)
    elif args.command in ('install', 'hook'):
        _command_install(args, root, target_root, config)
    else:  # list
        _command_list(args, root, target_root)


def run():
    try:
        main()
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError, httpx.HTTPError) as exc:
        print(f'longred-skills: {exc}', file=sys.stderr)
        raise SystemExit(1) from None
