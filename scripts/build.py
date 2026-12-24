#!/usr/bin/env python3
"""Build recipes using rattler-build.

Usage examples:
  python scripts/build.py --target-platforms linux-64
  python scripts/build.py --recipe-path recipes/hatchet-cli/recipe.yaml --target-platforms linux-64 --no-upload

The script uses rattler-build's --skip-existing option to avoid rebuilding packages
that already exist in the target channel.
"""

import argparse
import os
import shlex
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, Optional

if __package__:
    from .forge.builder import build_recipe
    from .forge.planner import PLATFORMS, changed_recipes
    from .forge.reporting import write_report
else:
    from forge.builder import build_recipe
    from forge.planner import PLATFORMS, changed_recipes
    from forge.reporting import write_report

# Fix Windows encoding issue - ensure UTF-8 output
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")


def load_dotenv(path: Path):
    """Parse a minimal .env file: export prefixes, quoted values, inline comments."""
    if not path.exists():
        return {}
    env = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        value = value.strip()
        if value[:1] in ('"', "'"):
            quote = value[0]
            end = value.find(quote, 1)
            value = value[1:end] if end != -1 else value[1:]
        else:
            value = value.split(" #", 1)[0].strip()
        env[key] = value
    return env


def run(cmd: List[str], env=None, cwd: Optional[Path] = None, check=True):
    print("$ ", " ".join(shlex.quote(c) for c in cmd))
    res = subprocess.run(cmd, env=env, cwd=cwd)
    if check and res.returncode != 0:
        raise RuntimeError(f"Command failed: {' '.join(cmd)} (exit {res.returncode})")
    return res.returncode


def find_recipes(recipe_path: Optional[str]) -> List[Path]:
    """Find recipe.yaml files in the recipes directory.
    
    Only looks for recipe.yaml files directly inside recipe folders (recipes/*/recipe.yaml),
    excluding generated subdirectories to avoid duplicate builds.
    """
    if recipe_path:
        return [Path(recipe_path)]
    # Only match recipes/<recipe-name>/recipe.yaml, not generated subdirectories
    recipes = list(Path("recipes").glob("*/recipe.yaml"))
    return sorted(recipes)



def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--recipe-path", dest="recipe_path", help="Specific recipe to build")
    parser.add_argument("--channel", default="longred-forge")
    parser.add_argument("--target-platforms", nargs="*", choices=PLATFORMS, default=None)
    parser.add_argument("--changed-since", help="Build only recipes affected since this git ref")
    parser.add_argument("--report", help="Write machine-readable results")
    parser.add_argument("--no-upload", action="store_true")
    parser.add_argument("--no-build", dest="no_build", action="store_true")
    parser.add_argument(
        "--jobs", type=int, default=1, metavar="N",
        help="Process up to N recipe/platform tasks concurrently (default: 1)",
    )
    parser.add_argument(
        "--skip-existing",
        action="store_true",
        default=os.environ.get("SKIP_EXISTING", "0") == "1",
        help="Skip build if package version already exists on prefix.dev",
    )
    parser.add_argument(
        "--adopt-existing-receipts",
        dest="adopt_existing_receipts",
        action="store_true",
        help=(
            "One-time bootstrap: for published packages without a receipt, record the "
            "channel's digest for the current recipe fingerprint instead of rebuilding. "
            "Use deliberately (e.g. migrating to tracked receipts), never in routine CI."
        ),
    )
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be at least 1")

    # load .env if present
    env_vars = load_dotenv(Path(".env"))
    for key, value in env_vars.items():
        os.environ.setdefault(key, value)

    platforms = args.target_platforms or (["linux-64"])

    recipes = find_recipes(args.recipe_path)
    if args.changed_since and not args.recipe_path:
        recipes = changed_recipes(args.changed_since)
    def run_task(task):
        recipe, target = task
        try:
            result = build_recipe(
                recipe,
                target,
                args.channel,
                not args.no_upload,
                not args.no_build,
                args.skip_existing,
                adopt_existing=args.adopt_existing_receipts,
            )
            return recipe, target, result, None
        except Exception as exc:
            print(f"::error title={recipe}::{exc}")
            return recipe, target, None, str(exc)

    tasks = [(recipe, target) for recipe in recipes for target in platforms]
    if args.jobs == 1:
        outcomes = [run_task(task) for task in tasks]
    else:
        with ThreadPoolExecutor(max_workers=args.jobs) as executor:
            outcomes = list(executor.map(run_task, tasks))

    failures = []
    results = []
    for recipe, target, result, error in outcomes:
        if error is not None:
            failures.append((recipe, target, error))
            results.append({'recipe': str(recipe), 'platform': target, 'status': 'failed', 'error': error})
        elif isinstance(result, dict):
            results.append(result)

    write_report(args.report, results)
    if failures:
        summary = "\n".join(f"- `{recipe}` ({target}): **failed**" for recipe, target, _ in failures)
        print(f"Failed builds ({len(failures)}):\n{summary}")
        gha_summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if gha_summary:
            with open(gha_summary, "a", encoding="utf-8") as f:
                f.write(f"\n### Failed builds\n{summary}\n")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
