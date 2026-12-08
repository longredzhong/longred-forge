"""Shared helpers for the CLI commands."""
from pathlib import Path

from .config import get_manifest_path


def manifest_args(root: Path) -> list[str]:
    """pixi needs an explicit manifest path when the workspace uses pyproject.toml."""
    manifest_file = get_manifest_path(root)
    if manifest_file.name == 'pyproject.toml' and manifest_file.is_file():
        return ['--manifest-path', str(manifest_file)]
    return []


def prune_default(config: dict) -> bool:
    value = config.get('prune', True)
    return value is not False
