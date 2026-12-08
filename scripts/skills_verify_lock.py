#!/usr/bin/env python3
"""Check committed skill recipes against the catalog lock without network access."""
from pathlib import Path
import sys

import yaml


def source_entries(recipe):
    """Recipe sources may be a mapping, a list, or absent."""
    source = recipe.get('source')
    entries = source if isinstance(source, list) else [source]
    return [entry for entry in entries if isinstance(entry, dict)]


def verify(lock, recipes_dir):
    errors = []
    skills = lock.get('skills') if isinstance(lock, dict) else None
    if not isinstance(skills, dict):
        return ['invalid lock: missing skills mapping']
    recipes = {p.parent.name: p for p in recipes_dir.glob('*/recipe.yaml')}
    for name in sorted(set(skills) | set(recipes)):
        if name not in skills or name not in recipes:
            errors.append(f'{name}: missing lock entry or recipe')
            continue
        entry = skills[name]
        if not isinstance(entry, dict):
            errors.append(f'{name}: invalid lock entry')
            continue
        version, commit = entry.get('version'), entry.get('commit')
        if not isinstance(version, str) or not version:
            errors.append(f'{name}: lock entry has no version')
        if not isinstance(commit, str) or not commit:
            errors.append(f'{name}: lock entry has no commit')
        try:
            recipe = yaml.safe_load(recipes[name].read_text(encoding='utf-8'))
        except (OSError, yaml.YAMLError) as exc:
            errors.append(f'{name}: cannot read recipe: {exc}')
            continue
        if not isinstance(recipe, dict):
            errors.append(f'{name}: recipe is not a mapping')
            continue
        package = recipe.get('package')
        package = package if isinstance(package, dict) else {}
        if package.get('name') != name or str(package.get('version')) != str(version):
            errors.append(f'{name}: package name or version differs from lock')
        found = False
        if isinstance(commit, str) and commit:
            for source in source_entries(recipe):
                url = source.get('url')
                if source.get('rev') == commit or (isinstance(url, str) and url.endswith(f'/{commit}.tar.gz')):
                    found = True
                    break
        if not found:
            errors.append(f'{name}: source commit differs from lock')
    return errors


def main():
    try:
        lock = yaml.safe_load(Path('skill-lock.yaml').read_text(encoding='utf-8'))
    except (OSError, yaml.YAMLError) as exc:
        print(f'Cannot read skill-lock.yaml: {exc}', file=sys.stderr)
        return 1
    errors = verify(lock, Path('skill-recipes'))
    if errors:
        print('\n'.join(errors), file=sys.stderr)
        return 1
    print(f'Validated {len(lock["skills"])} skill recipes against lock')
    return 0


if __name__ == '__main__':
    sys.exit(main())
