"""Query the published skill channel (prefix.dev repodata)."""
import re

import httpx

CHANNEL = 'https://prefix.dev/longredzhong/longred-skills-forge'

NAME = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*\Z')


def fetch_repodata():
    """Fetch remote repository metadata from the published channel.

    Honors HTTP(S)_PROXY / NO_PROXY from the environment so the CLI works
    behind the same local proxies as Pixi downloads.
    """
    with httpx.Client(follow_redirects=True, timeout=30) as client:
        response = client.get(CHANNEL + '/noarch/repodata.json')
        response.raise_for_status()
        return response.json()


def resolve_package_name(input_name: str, repodata: dict) -> str:
    """Resolve friendly names (e.g. 'find-skills') to canonical 'agent-skill-*' package names."""
    if NAME.fullmatch(input_name) and input_name.startswith('agent-skill-'):
        return input_name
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


def find_skills(query: str, repodata: dict):
    """Search published skills by package name and description/summary."""
    packages = repodata.get('packages.conda', {}) | repodata.get('packages', {})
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
