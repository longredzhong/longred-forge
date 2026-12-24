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
- `main.yaml` rebuilds only changed recipes, and its publish job commits generated
  `receipts/` back to `main` so `--skip-existing` can verify channel digests instead
  of rebuilding published versions non-reproducibly.
