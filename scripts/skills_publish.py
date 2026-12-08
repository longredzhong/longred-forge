#!/usr/bin/env python3
"""Upload a batch of locally receipted skills after pre-upload checksum checks."""
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

if __package__:
    from .build import load_dotenv
    from .forge.builder import existing_receipt_digest, recipe_fingerprint, receipt_path
    from .forge.planner import render
    from .forge.publisher import channel_index
else:
    from build import load_dotenv
    from forge.builder import existing_receipt_digest, recipe_fingerprint, receipt_path
    from forge.planner import render
    from forge.publisher import channel_index

CHANNEL = 'longredzhong/longred-skills-forge'


def channel_records(fresh=False):
    return channel_index(CHANNEL, 'noarch', fresh=fresh)


def main():
    for key, value in load_dotenv(Path('.env')).items():
        os.environ.setdefault(key, value)
    token = os.environ.get('PREFIX_API_KEY') or os.environ.get('PREFIX_TOKEN')
    if not token:
        raise RuntimeError('PREFIX_API_KEY/PREFIX_TOKEN is required')
    pending = []
    records = channel_records()
    recipes = sorted(Path('skill-recipes').glob('*/recipe.yaml'))
    for recipe in recipes:
        for artifact in render(recipe, 'linux-64'):
            if artifact.filename in records:
                receipt = receipt_path(artifact, Path('output'))
                digest = existing_receipt_digest(recipe, artifact, artifact.path(Path('output')), receipt)
                if not digest:
                    raise RuntimeError(f'Build receipt missing for published package: {artifact.filename}; rebuild or adopt receipts deliberately')
                if records[artifact.filename].get('sha256') != digest:
                    raise RuntimeError(f'Channel checksum differs for {artifact.filename}; increment build.number')
                print(f'already indexed: {artifact.filename}', flush=True)
                continue
            path = artifact.path(Path('output'))
            receipt = receipt_path(artifact, Path('output'))
            if not path.is_file() or not receipt.is_file():
                raise RuntimeError(f'Missing package or receipt: {receipt}')
            with path.open('rb') as handle:
                digest = hashlib.file_digest(handle, 'sha256').hexdigest()
            expected = {'filename': artifact.filename, 'sha256': digest, 'recipe_sha256': recipe_fingerprint(recipe)}
            try:
                receipt_data = json.loads(receipt.read_text(encoding='utf-8'))
            except (OSError, ValueError) as exc:
                raise RuntimeError(f'Build receipt unreadable: {receipt}') from exc
            if receipt_data != expected:
                raise RuntimeError(f'Build receipt mismatch: {path}')
            pending.append((artifact, path, digest))
    if not pending:
        print('No packages to publish')
        return
    env = dict(os.environ, PREFIX_API_KEY=token)
    cmd = ['rattler-build', 'upload', 'prefix', '--channel', CHANNEL, '--skip-existing'] + [str(path) for _, path, _ in pending]
    for attempt in range(3):
        try:
            result = subprocess.run(cmd, env=env, capture_output=True, text=True)
        except FileNotFoundError as exc:
            raise RuntimeError('rattler-build is required for publishing but was not found') from exc
        if result.returncode == 0:
            print(f'Uploaded {len(pending)} package(s)')
            return
        if attempt == 2:
            stderr = result.stderr if isinstance(result.stderr, str) else ''
            detail = f': {stderr.strip().splitlines()[-1]}' if stderr.strip() else ''
            raise RuntimeError(f'Batch upload failed{detail}')
        time.sleep(2 ** attempt)


if __name__ == '__main__':
    main()
