#!/usr/bin/env python3
"""Delete stale package variants from a prefix.dev channel to reclaim storage.

Inventory comes from prefix.dev's GraphQL API (repodata.json redirects with 303
for this channel), so deletions are based on what is actually published.

Selection rules (a variant is deleted if ANY applies):
  * name is in --remove-name / --remove-names-file (retired packages)
  * --keep-per-name N: only the N newest versions per package name are kept
    (ties across platforms/builds are kept together)
  * --older-than DAYS: variants created before the cutoff are stale
  * --platform: restrict stale-version / older-than deletion to one subdir
    (explicit --remove-name is never platform-restricted)

Dry-run by default; pass --delete to remove variants. Requires PREFIX_API_KEY or
PREFIX_TOKEN with READ_WRITE_DELETE access to the channel.
"""

import argparse
import json
import os
import re
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

if __package__:
    from .build import load_dotenv
else:
    from build import load_dotenv

GRAPHQL_URL = 'https://prefix.dev/api/graphql'
DELETE_URL = 'https://prefix.dev/api/v1/delete'
SUBDIRS = ('linux-64', 'linux-aarch64', 'osx-arm64', 'win-64', 'osx-64', 'noarch')
VARIANT_SCALARS = 'filename platform version size createdAt hidden yankedReason'
_PAGE_QUERY = """
query ChannelPackages($channelName: String!, $page: Int!) {
  channel(name: $channelName) {
    size
    packages(limit: 50, page: $page) {
      totalCount
      pages
      page {
        name
        totalSize
        variants(limit: 50, page: 0) {
          totalCount
          pages
          page { %s }
        }
      }
    }
  }
}
""" % VARIANT_SCALARS
_VARIANTS_QUERY = """
query PackageVariants($channelName: String!, $packageName: String!, $page: Int!) {
  package(channelName: $channelName, name: $packageName) {
    variants(limit: 50, page: $page, includeHidden: true) { page { %s } }
  }
}
""" % VARIANT_SCALARS


def _redact(text: str) -> str:
    """Never echo credentials from error messages."""
    text = re.sub(r'//[^/\s@]+@', '//<redacted>@', text)
    return re.sub(r'(?i)(authorization\s*[:=]|bearer\s+\S+|(?:token|key|secret)\s*[=:]\s*\S)',
                  '<redacted>', text)


def _graphql(query: str, variables: dict, token: str | None = None, attempts: int = 3) -> dict:
    headers = {'User-Agent': 'longred-forge/clean-channel'}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    for attempt in range(attempts):
        try:
            response = httpx.post(GRAPHQL_URL, json={'query': query, 'variables': variables},
                                  headers=headers, timeout=60.0)
            response.raise_for_status()
            body = response.json()
            if not isinstance(body, dict):
                raise RuntimeError('Invalid response from prefix.dev GraphQL')
            errors = body.get('errors')
            if errors:
                if isinstance(errors, list) and errors and isinstance(errors[0], dict):
                    message = errors[0].get('message', 'unknown error')
                else:
                    message = json.dumps(errors)[:300]
                raise RuntimeError(f'prefix.dev GraphQL error: {message}')
            data = body.get('data')
            if not isinstance(data, dict):
                raise RuntimeError('Invalid data from prefix.dev GraphQL')
            return data
        except (httpx.HTTPError, ValueError, RuntimeError) as exc:
            if attempt == attempts - 1:
                raise RuntimeError(f'prefix.dev GraphQL failed: {_redact(str(exc))}') from exc
            time.sleep(2 ** attempt)
    raise RuntimeError('prefix.dev GraphQL request failed')


def _parse_date(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(timezone.utc)
    except ValueError:
        return None


def _version_key(version: str) -> tuple:
    """Sort numeric version components, with pre-releases below their release."""
    core, sep, pre = re.match(r'([^-+]*)([-+]?)(.*)', version).groups()
    parts = [(1, int(chunk), '') if chunk.isdigit() else (0, 0, chunk)
             for chunk in re.split(r'[.+-]', core) if chunk]
    return (parts, 0 if not sep else 1, pre, version)


def load_removed_names(path: Path | None, names: list[str]) -> set[str]:
    result = {name.strip() for name in names if name.strip()}
    if path:
        for line in path.read_text(encoding='utf-8').splitlines():
            line = line.split('#', 1)[0].strip()
            if line:
                result.add(line)
    return result


def fetch_variants(channel: str, token: str | None = None) -> tuple[list[dict], int | None]:
    """Return every variant visible in the channel, plus total channel size in bytes."""
    variants: list[dict] = []
    channel_size = None
    page = 0
    while True:
        data = _graphql(_PAGE_QUERY, {'channelName': channel, 'page': page}, token)
        info = data.get('channel')
        if not isinstance(info, dict):
            raise RuntimeError(f'Channel not found: {channel}')
        if channel_size is None:
            channel_size = info.get('size')
        packages = info.get('packages') or {}
        for pkg in packages.get('page') or []:
            name = pkg.get('name')
            if not isinstance(name, str):
                continue
            item = pkg.get('variants') or {}
            variants.extend(_fetch_package_variant_pages(channel, name, item, token))
        pages = packages.get('pages')
        if not isinstance(pages, int) or page + 1 >= pages:
            break
        page += 1
    return variants, channel_size


def _fetch_package_variant_pages(channel: str, name: str, first_page: dict, token: str | None) -> list[dict]:
    rows = list(first_page.get('page') or [])
    pages = first_page.get('pages')
    if isinstance(pages, int) and pages > 1:
        for page in range(1, pages):
            data = _graphql(_VARIANTS_QUERY, {'channelName': channel, 'packageName': name, 'page': page}, token)
            pkg = data.get('package') or {}
            rows.extend((pkg.get('variants') or {}).get('page') or [])
    for row in rows:
        if isinstance(row, dict) and isinstance(row.get('filename'), str):
            row['name'] = name
    return [row for row in rows if isinstance(row, dict) and isinstance(row.get('filename'), str)]


def select_stale(variants: list[dict], removed_names: set[str], keep_per_name: int | None,
                 older_than: datetime | None, platform: str | None,
                 protected_filenames: set[str] = frozenset()) -> list[dict]:
    """Return variants to delete, deduplicated by (subdir, filename)."""
    by_name: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for row in variants:
        by_name[row.get('name') or ''][row.get('version') or ''].append(row)
    keep_versions: dict[str, set[str]] = {
        name: set(sorted(versions, key=_version_key, reverse=True)[:keep_per_name])
        for name, versions in by_name.items()
    } if keep_per_name is not None else {}

    candidates: dict[tuple[str, str], dict] = {}

    def mark(row: dict) -> None:
        subdir = row.get('platform')
        filename = row.get('filename')
        if not isinstance(subdir, str) or not isinstance(filename, str):
            return
        if subdir not in SUBDIRS or not filename.endswith('.conda'):
            return
        if filename in protected_filenames:
            return
        candidates[(subdir, filename)] = row

    for row in variants:
        name = row.get('name') or ''
        subdir = row.get('platform')
        if name in removed_names:
            mark(row)
            continue
        if platform and subdir != platform:
            continue
        if keep_per_name is not None:
            if row.get('version') not in keep_versions.get(name, ()):
                mark(row)
        if older_than is not None:
            created = _parse_date(row.get('createdAt'))
            if created is not None and created < older_than:
                mark(row)

    # A version kept for one platform must stay for all of its platforms/builds.
    if keep_per_name is not None and not removed_names:
        for name, versions in keep_versions.items():
            for version in versions:
                for row in by_name[name][version]:
                    candidates.pop((row['platform'], row['filename']), None)

    return [candidates[key] for key in sorted(candidates)]


def delete_variants(entries: list[dict], channel: str, token: str, chunk_size: int = 50) -> tuple[int, list[str]]:
    """Delete exact (subdir, filename) rows via prefix.dev's REST endpoint."""
    deleted = 0
    failures: list[str] = []
    headers = {'Authorization': f'Bearer {token}', 'User-Agent': 'longred-forge/clean-channel'}
    with httpx.Client(headers=headers, timeout=60.0) as client:
        for start in range(0, len(entries), chunk_size):
            chunk = entries[start:start + chunk_size]
            for row in chunk:
                subdir, filename = row['platform'], row['filename']
                path = '/'.join(quote(part, safe='') for part in (channel, subdir, filename))
                url = f'{DELETE_URL}/{path}'
                try:
                    response = client.delete(url)
                    response.raise_for_status()
                    deleted += 1
                except (httpx.HTTPError, RuntimeError) as exc:
                    failures.append(f'{subdir}/{filename}: {_redact(str(exc))}')
    return deleted, failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--channel', default='longred-forge', help='prefix.dev channel name (default: longred-forge)')
    parser.add_argument('--remove-name', action='append', default=[], help='Delete every variant of this package name (repeatable)')
    parser.add_argument('--remove-names-file', type=Path, help='File with one retired package name per line (# comments allowed)')
    parser.add_argument('--keep-per-name', type=int, help='Keep only the N newest versions per package name')
    parser.add_argument('--older-than', type=int, metavar='DAYS', help='Delete variants created more than DAYS ago')
    parser.add_argument('--platform', help='Restrict --keep-per-name / --older-than to one subdir (e.g. osx-64)')
    parser.add_argument('--protect', action='append', default=[], help='Exact filename to never delete (repeatable)')
    parser.add_argument('--protect-file', type=Path, help='File with one protected filename per line')
    parser.add_argument('--delete', action='store_true', help='Actually delete (default is dry-run)')
    parser.add_argument('--json', action='store_true', help='Print the deletion plan as JSON')
    args = parser.parse_args(argv)

    if args.keep_per_name is not None and args.keep_per_name < 1:
        parser.error('--keep-per-name must be >= 1')
    if args.older_than is not None and args.older_than < 0:
        parser.error('--older-than must be >= 0')
    if args.platform and args.platform not in SUBDIRS:
        parser.error(f'--platform must be one of {", ".join(SUBDIRS)}')
    if not any([args.remove_name, args.remove_names_file, args.keep_per_name is not None, args.older_than is not None]):
        parser.error('specify at least one selection rule')

    removed_names = load_removed_names(args.remove_names_file, args.remove_name)
    protected = load_removed_names(args.protect_file, args.protect)
    for key, value in load_dotenv(Path('.env')).items():
        os.environ.setdefault(key, value)
    token = os.environ.get('PREFIX_API_KEY') or os.environ.get('PREFIX_TOKEN')
    if args.delete and not token:
        parser.error('PREFIX_API_KEY/PREFIX_TOKEN is required with --delete')

    variants, channel_size = fetch_variants(args.channel, token)
    cutoff = datetime.now(timezone.utc) - timedelta(days=args.older_than) if args.older_than is not None else None
    stale = select_stale(variants, removed_names, args.keep_per_name, cutoff, args.platform, protected)
    stale_bytes = sum(row.get('size') or 0 for row in stale)

    if args.json:
        print(json.dumps({
            'channel': args.channel,
            'channel_size_bytes': channel_size,
            'total_variants': len(variants),
            'delete_count': len(stale),
            'delete_bytes': stale_bytes,
            'variants': [{'name': r.get('name'), 'subdir': r['platform'],
                          'filename': r['filename'], 'size': r.get('size'),
                          'createdAt': r.get('createdAt')} for r in stale],
        }, indent=2))
    else:
        verb = 'DELETE' if args.delete else 'DRY-RUN'
        print(f'{verb} channel={args.channel} total_variants={len(variants)} '
              f'channel_size={_human(channel_size)} candidates={len(stale)} '
              f'reclaimable={_human(stale_bytes)}')
        for row in stale:
            print(f"  {row['platform']}/{row['filename']} ({_human(row.get('size'))})")

    if not args.delete:
        return 0
    if not stale:
        return 0
    deleted, failures = delete_variants(stale, args.channel, token or '')
    print(f'Deleted {deleted}/{len(stale)} variants ({_human(stale_bytes)})', file=sys.stderr)
    for failure in failures:
        print(f'FAILED {failure}', file=sys.stderr)
    return 1 if failures else 0


def _human(size: int | None) -> str:
    if not isinstance(size, (int, float)):
        return 'unknown'
    value = float(size)
    for unit in ('B', 'KiB', 'MiB', 'GiB', 'TiB'):
        if value < 1024 or unit == 'TiB':
            return f'{value:.1f} {unit}' if unit != 'B' else f'{int(value)} B'
        value /= 1024
    return f'{value:.1f} TiB'


if __name__ == '__main__':
    raise SystemExit(main())
