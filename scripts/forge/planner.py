"""Let rattler-build resolve selectors and exact package identities."""

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

PLATFORMS = ('linux-64', 'linux-aarch64', 'osx-arm64', 'win-64')


@dataclass(frozen=True)
class Artifact:
    name: str
    version: str
    build: str
    platform: str

    @property
    def filename(self) -> str:
        return f'{self.name}-{self.version}-{self.build}.conda'

    def path(self, output: Path) -> Path:
        return output / self.platform / self.filename


def render(recipe: Path, target: str) -> list[Artifact]:
    result = subprocess.run(
        ['rattler-build', 'build', '-r', str(recipe), '--target-platform', target, '--render-only'],
        check=True, capture_output=True, text=True, encoding='utf-8',
    )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f'rattler-build emitted invalid JSON for {recipe} ({target}): {exc}') from exc
    if not isinstance(payload, list):
        raise RuntimeError(f'rattler-build emitted an unexpected render payload for {recipe} ({target})')
    artifacts = []
    for item in payload:
        try:
            doc = item['recipe']
            package = doc['package']
            artifacts.append(Artifact(
                package['name'], str(package['version']), doc['build']['string'],
                item['build_configuration']['target_platform'],
            ))
        except (KeyError, TypeError) as exc:
            raise RuntimeError(f'Unexpected render output for {recipe} ({target}): missing {exc}') from exc
    return artifacts


def changed_recipes(base: str, head: str = 'HEAD') -> list[Path]:
    result = subprocess.run(
        ['git', 'diff', '--name-only', base, head], check=True, capture_output=True, text=True,
    )
    paths = [Path(line) for line in result.stdout.splitlines()]
    # Test-only changes cannot alter build outputs; only build tooling and
    # environment changes invalidate every recipe.
    if any(p.parts[0] in ('scripts', '.github') or p.name in ('pixi.toml', 'pixi.lock') for p in paths):
        return sorted(Path('recipes').glob('*/recipe.yaml'))
    names = {p.parts[1] for p in paths if len(p.parts) >= 3 and p.parts[0] == 'recipes'}
    if any(p.parts[0] == 'cli' for p in paths):
        names.add('longred-skills')
    return sorted(p for name in names if (p := Path('recipes') / name / 'recipe.yaml').is_file())
