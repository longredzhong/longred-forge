"""Find installed skills and validate their SKILL.md frontmatter."""
import os
import re
import sys
from pathlib import Path

import yaml

from .config import global_workspace_root

NAME = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*\Z')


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
