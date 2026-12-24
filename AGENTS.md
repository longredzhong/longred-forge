# AGENTS.md

## Network access

For downloads and uploads (GitHub release assets, pixi/conda packages, prefix.dev),
enable the local HTTP proxy before running network commands:

```bash
set_proxy
```

`set_proxy` is defined in `~/.bashrc` and defaults to `http://127.0.0.1:7890`.
In non-interactive shells where the function is unavailable, export:

```bash
export http_proxy=http://127.0.0.1:7890 https_proxy=http://127.0.0.1:7890
export HTTP_PROXY=http://127.0.0.1:7890 HTTPS_PROXY=http://127.0.0.1:7890
```

Use this proxy in every project; it makes downloads and uploads much faster and more reliable.

## Building

- Recipes package prebuilt upstream release artifacts (for example
  `recipes/opencode/recipe.yaml` downloads the upstream release archive and
  `install.py` copies the binary). Prefer repackaging those existing artifacts over
  compiling from source.
- `osx-arm64` packages are cross-packaged on `ubuntu-latest`; a native macOS runner
  is not required for repackaging and is too often unavailable. rattler-build skips
  the recipe smoke tests on cross-builds (`--test native`), so verify package
  contents/checksums when changing a macOS recipe.
- `main.yaml` rebuilds only changed recipes, and its publish job commits generated
  `receipts/` back to `main` so `--skip-existing` can verify channel digests instead
  of rebuilding published versions non-reproducibly.
- The publish job runs `scripts/build.py --no-build --jobs 4` so artifact uploads
  proceed concurrently; results and the publish report remain in recipe/platform order.
- prefix.dev repodata can lag an upload; `scripts/forge/publisher.py` falls back to
  the live prefix.dev GraphQL variant digest when repodata does not list a package.
  Keep receipts matching the live channel digest before committing them.
