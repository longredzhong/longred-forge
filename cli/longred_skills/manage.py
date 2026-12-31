"""Interactive skill selector."""
import os
import sys
from pathlib import Path

from .config import CANONICAL_AGENTS, ensure_gitignore, get_agent_dir
from .discovery import (dedupe_skill_records, default_skill_records, discover_global_skills,
                        discover_local_skills, is_skill_linked)
from .links import resolve_agents
from .selection import read_selection, selected_skills, write_selection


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
    if not target.is_symlink():
        target.mkdir(parents=True, exist_ok=True)
    # Write links into the real directory so relative targets resolve from
    # where they land, even when the agent directory is a symlink (Orca bot
    # homes point .agents/skills at the real skills/).
    target = target.resolve()
    explicit = selected_skills(read_selection(root), environment, agent)
    if explicit is None:
        preselected = {record['key'] for record in default_skill_records(records, target)}
    else:
        preselected = {record['key'] for record in records if record['name'] in explicit}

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
    write_selection(root, environment, agent, {record['name'] for record in selected})
    print(f"Updated skills for '{agent}': {len(selected)} enabled")
    if target_root is None:
        ensure_gitignore(root)
