"""Persist per-environment, per-agent skill selections.

The selection file is tracked desired state: an entry lists exactly which
installed skills an agent should receive. A missing entry means "every skill",
so projects that never run ``manage`` keep the previous behaviour.
"""
import json
from pathlib import Path

SELECTION_FILE = '.longred-skills.json'
SELECTION_VERSION = 1


def selection_path(root: Path) -> Path:
    """Path of the tracked selection file for a workspace or global workspace."""
    return root / SELECTION_FILE


def read_selection(root: Path) -> dict:
    """Read the selection file; a missing file means no explicit selections."""
    path = selection_path(root)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f'cannot read {path}: {exc}') from exc
    if not isinstance(data, dict) or data.get('version') != SELECTION_VERSION:
        raise ValueError(f'{path}: unsupported selection format')
    environments = data.get('environments', {})
    if not isinstance(environments, dict):
        raise ValueError(f'{path}: environments must be a mapping')
    for environment, agents in environments.items():
        if not isinstance(agents, dict):
            raise ValueError(f'{path}: selection for {environment!r} must map agents to skill lists')
        for agent, names in agents.items():
            if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
                raise ValueError(f'{path}: selection for {environment!r}/{agent!r} must be a list of skill names')
    return environments


def selected_skills(environments: dict, environment: str, agent: str) -> set[str] | None:
    """The agent's explicit selection, or None when it should receive every skill."""
    names = environments.get(environment, {}).get(agent)
    return None if names is None else set(names)


def _write_environments(root: Path, environments: dict) -> None:
    path = selection_path(root)
    path.write_text(json.dumps({'version': SELECTION_VERSION, 'environments': environments},
                               indent=2, sort_keys=True) + '\n', encoding='utf-8')


def write_selection(root: Path, environment: str, agent: str, names: set[str]) -> None:
    """Replace one agent's selection, keeping an empty list explicit."""
    environments = read_selection(root)
    environments.setdefault(environment, {})[agent] = sorted(names)
    _write_environments(root, environments)


def update_selection(root: Path, environment: str, agent: str, *, add=(), remove=()) -> bool:
    """Update an existing selection; agents without one keep receiving every skill."""
    environments = read_selection(root)
    names = environments.get(environment, {}).get(agent)
    if names is None:
        return False
    updated = (set(names) | set(add)) - set(remove)
    if updated == set(names):
        return False
    environments[environment][agent] = sorted(updated)
    _write_environments(root, environments)
    return True
