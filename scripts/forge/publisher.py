"""Publish exact planned artifacts and verify pre-upload checksum invariants."""

import hashlib
import os
import re
import subprocess
import time
from pathlib import Path

import httpx

from .http import HTTPClient
from .planner import Artifact


def _redact(text: str) -> str:
    """Strip credentials and query secrets from tool output before reporting it."""
    text = re.sub(r'//[^/\s@]+@', '//<redacted>@', text)
    return re.sub(r'(?i)([?&](?:token|key|secret|passw(?:or)?d|sig|signature)=)[^&\s]+',
                  r'\1<redacted>', text)


def channel_index(channel: str, platform: str, fresh: bool = False) -> dict:
    """Return the channel's ``packages.conda`` mapping for one platform.

    A missing platform repodata is an empty index, not an error.
    """
    url = f'https://repo.prefix.dev/{channel}/{platform}/repodata.json'
    if fresh:
        # Ordinary channel metadata is cached for 30 minutes; verify uploads against a fresh URL.
        url += f'?verify={time.time_ns()}'
    try:
        repodata = HTTPClient().json(url)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            return {}
        raise
    if not isinstance(repodata, dict):
        raise RuntimeError(f'Invalid repodata for {channel}/{platform}')
    packages = repodata.get('packages.conda', {})
    return packages if isinstance(packages, dict) else {}


def remote_digest(artifact: Artifact, channel: str) -> str | None:
    """Return the sha256 recorded for this artifact in the channel index, if any."""
    metadata = channel_index(channel, artifact.platform).get(artifact.filename)
    sha256 = metadata.get('sha256') if isinstance(metadata, dict) else None
    return sha256 if isinstance(sha256, str) and re.fullmatch(r'[a-f0-9]{64}', sha256) else None


def indexed(artifact: Artifact, channel: str, sha256: str | None = None) -> bool:
    """Whether the artifact is indexed, optionally requiring an exact checksum."""
    metadata = channel_index(channel, artifact.platform, fresh=bool(sha256)).get(artifact.filename)
    if metadata is None:
        return False
    if sha256 and metadata.get('sha256') != sha256:
        raise RuntimeError(f'Channel checksum differs for {artifact.filename}; increment build.number')
    return True


def publish(artifact: Artifact, path: Path, channel: str) -> str:
    """Upload an artifact unless its exact SHA-256 is already indexed."""
    token = os.environ.get('PREFIX_API_KEY') or os.environ.get('PREFIX_TOKEN')
    if not token:
        raise RuntimeError('PREFIX_API_KEY/PREFIX_TOKEN is required for publishing; use --no-upload for local builds')
    with path.open('rb') as handle:
        digest = hashlib.file_digest(handle, 'sha256').hexdigest()
    if indexed(artifact, channel, digest):
        return 'already_exists'
    env = dict(os.environ, PREFIX_API_KEY=token)
    last_error = ''
    for attempt in range(3):
        try:
            result = subprocess.run(
                ['rattler-build', 'upload', 'prefix', '-c', channel, '--skip-existing', str(path)],
                env=env, capture_output=True, text=True,
            )
        except FileNotFoundError as exc:
            raise RuntimeError('rattler-build is required for publishing but was not found') from exc
        if result.returncode == 0:
            return 'published'
        stderr = result.stderr if isinstance(result.stderr, str) else ''
        stdout = result.stdout if isinstance(result.stdout, str) else ''
        last_error = _redact((stderr or stdout).strip().splitlines()[-1] if (stderr or stdout).strip() else '')
        if attempt == 2:
            break
        time.sleep(2 ** attempt)
    detail = f': {last_error}' if last_error else ''
    raise RuntimeError(f'Upload failed: {artifact.filename}{detail}')
