# Configuration Guide

## Setting Up Your Own Fork

If you want to create your own personal forge based on this project, follow these steps:

### 1. Create a Channel on prefix.dev

1. Go to [prefix.dev](https://prefix.dev) and sign in with your GitHub account
2. Navigate to "Channels" and create a new channel (e.g., `your-username-forge`)
3. Note your channel name for later use

### 2. Configure Publishing Authentication

Create a prefix.dev API token with write access to your channel and save it as the GitHub Actions repository secret `PREFIX_TOKEN`. For local publishing, use `PREFIX_API_KEY`.

### 3. Update Workflow Configuration

The build workflow is [main.yaml](.github/workflows/main.yaml). Set your channel using `--channel your-channel` in its build command (the default is `longred-forge`).

### 4. Test the Workflow

1. Push changes to the `main` branch or manually trigger the workflow
2. Check the Actions tab to see the build progress
3. After publishing, confirm that a fresh Pixi search resolves the exact package from your channel.

## Local Development

### Prerequisites

Install [pixi](https://pixi.sh/):
```bash
curl -fsSL https://pixi.sh/install.sh | bash
```

### Building Locally

```bash
# Build without publishing
pixi run build --recipe-path recipes/hatchet-cli/recipe.yaml --no-upload

# Run regression tests and maintenance checks
pixi run test
pixi run validate
pixi run lint

# Preview upstream updates
pixi run update --dry-run
```

### Cleaning Up Channel Storage

Free prefix.dev channels have limited storage; every published version and build
stays on the channel until deleted. `scripts/clean_channel.py` reads the live
channel inventory from prefix.dev's GraphQL API and prints a dry-run plan by
default. Deletion is permanent, so review the plan first and keep pinned
filenames protected when needed. A `PREFIX_API_KEY` (or `PREFIX_TOKEN`) with
**Read/write/delete** access to the channel is required only for `--delete`.

```bash
# See how much space older versions and retired packages occupy
pixi run clean-channel --keep-per-name 2
pixi run clean-channel --remove-name deepseek-tui

# Delete stale variants older than 30 days, keeping the latest version per name
pixi run clean-channel --keep-per-name 1 --older-than 30 --delete

# Remove obsolete macOS x86 builds only, or protect specific filenames
pixi run clean-channel --older-than 60 --platform osx-64 --delete
pixi run clean-channel --keep-per-name 1 --protect tool-1.0-h0_0.conda --delete

# Machine-readable plan for scripting
pixi run clean-channel --keep-per-name 1 --json
```

`--remove-name` (or `--remove-names-file`) deletes every variant of a retired
package on all platforms, while `--keep-per-name` and `--older-than` keep all
platforms/builds of a selected version together unless `--platform` narrows the
selection to one subdir.

### Incremental Builds and Reports

```bash
# Build recipes affected by committed changes between REF and HEAD, without publishing
pixi run build --changed-since REF --no-upload --report output/build-results.json

# Publish previously built exact artifacts and write a separate results manifest
pixi run build --recipe-path recipes/hatchet-cli/recipe.yaml --no-build --report output/publish-results.json
```

## NixOS Hosts

Conda packages ship binaries built against generic Linux glibc. NixOS links
only the store paths it built, so on a NixOS host those executables fail with
`Could not start dynamically linked executable` (the `/lib64` stub loader)
until `programs.nix-ld.enable = true` provides the nix-ld loader. Bun
single-file executables and conda-forge `nodejs` are affected too, as are
runtime downloads such as magpie's bundled bun. Personal NixOS machines should
enable the module once; see `nixos-configuration/modules/system/nix-ld.nix`.

## Adding New Packages

### 1. Create Recipe

Create a new directory under `recipes/` with a `recipe.yaml` file:

```yaml
context:
  version: "1.0.0"

package:
  name: my-package
  version: ${{ version }}

source:
  url: https://example.com/package-${{ version }}.tar.gz
  # Replace with the verified 64-character SHA256 checksum of the source
  sha256: <verified-sha256>

build:
  number: 0
  script:
    - if: win
      then: python "%RECIPE_DIR%/install.py"
      else: python "$RECIPE_DIR/install.py"

requirements:
  build:
    - python
  run:
    - dependency1
    - dependency2

tests:
  - script:
      - my-package --version

about:
  homepage: https://example.com
  license: MIT
  summary: Short description
  repository: https://github.com/owner/repo
```

For a binary package, start from an existing recipe such as
[hatchet-cli](recipes/hatchet-cli/recipe.yaml).

## Workflow Features

### Manual Triggering

You can manually trigger a build:
1. Go to the Actions tab in your repository
2. Select the workflow
3. Configure the manual inputs and click "Run workflow":
   - `recipe`: recipe directory name, such as `hatchet-cli`; empty selects all recipes.
   - `publish`: whether to publish built artifacts (default `true`). Publishing is restricted to
     non-pull-request runs on `main`, and credentials are provided only to the publishing step.
   - `force_rebuild`: rebuild even when a package already exists (default `false`). Intended for use
     with `publish=false` to test rebuilding; it does not authorize overwriting published packages.

### Build Receipts

`receipts/<platform>/<artifact>.json` records the recipe fingerprint and published SHA-256 for each package. After a successful publish, the workflow commits the generated receipts back to `main`, so `--skip-existing` can verify an already-published artifact instead of rebuilding it. When channel repodata lags behind an upload, verification falls back to prefix.dev's GraphQL API for the live variant digest. All target platforms are packaged on `linux-64`; cross-builds skip recipe smoke tests (`--test native`), so recipe changes should verify the target package layout as well. Conda builds are not bit-reproducible: if a package with the same version and build number is rebuilt or re-uploaded, its channel checksum changes and CI fails with `Channel checksum differs ...; increment build.number`. Bump `build.number` instead of overwriting the existing package.

Local builds run with `--no-upload` write no receipts: receipts record published
channel state, so only publishing builds and CI build jobs (which hand their
receipts to the publish job as artifacts) create them.

## Independent Major-Version Lines

Recipes can set `extra.update.major` to a positive integer to select the highest stable numeric `vMAJOR.MINOR.PATCH` release within that major. The updater paginates GitHub releases, excludes draft/prerelease/component tags, and refuses downgrades. Without this setting, the existing GitHub latest-release behavior is retained.

```yaml
extra:
  update:
    major: 2
```

`opencode` tracks major 1; `opencode2` tracks major 2 and installs only the `opencode2` command. Separate command names do not imply isolated application state. GitHub release scans should use `GITHUB_TOKEN` to avoid anonymous API rate limits.

## npm Registry Packages

Tools distributed as npm packages instead of GitHub release assets can track the npm registry with `extra.update.npm`. The updater resolves the package's `latest` dist-tag, downloads the tarball once, verifies it against the registry's sha512 integrity, and records its SHA256. A semver-aware downgrade guard protects the channel even though dist-tags can move backwards.

```yaml
extra:
  update:
    npm: cf
```

The `latest` dist-tag may publish prereleases by design: `cf` uses this provider and Cloudflare publishes release candidates to it, so the recipe updates (and rebuilds) on every candidate, including breaking command renames between candidates. Its build resolves the package's runtime dependencies with `npm install` at build time, so only the top-level tarball is checksum-pinned; `--ignore-scripts` keeps transitive install scripts from running during the build.

## Troubleshooting

### Build Failures

If upstream assets change without a new version, explicitly refresh checksums after reviewing the release assets:

```bash
pixi run update --recipe recipes/obscura/recipe.yaml --refresh-checksums --dry-run
pixi run update --recipe recipes/obscura/recipe.yaml --refresh-checksums --apply
```

1. Check the Actions logs for specific errors
2. Verify the source URL is accessible
3. Check that dependencies are available in conda-forge
4. Test the build locally with `pixi run build --recipe-path recipes/hatchet-cli/recipe.yaml --no-upload`

### Publishing Failures

1. Verify your prefix.dev credentials are configured correctly
2. Check that the channel name matches in the workflow
3. Ensure you have write permissions to the channel
4. Verify `PREFIX_TOKEN` (or locally `PREFIX_API_KEY`) is present and has channel write access

### Version Detection Issues

If the workflow doesn't detect new versions:
1. Check the upstream release API endpoint
2. Verify the version parsing in the workflow
3. Manually trigger the workflow to force a build
4. The standard line refuses downgrades when the latest release is older than
   the recipe (npm and major/tag lines always refuse); `--allow-downgrade`
   overrides the standard-line guard.

## Resources

- [rattler-build Documentation](https://rattler-build.prefix.dev/)
- [prefix.dev Documentation](https://prefix.dev/docs)
- [pixi Documentation](https://pixi.sh/latest/)
- [GitHub Actions Documentation](https://docs.github.com/en/actions)

### Nonstandard release tags

`extra.update.tag_prefix: rust-v` selects stable numeric releases such as `rust-v0.166.0` for Codex, excluding unrelated components and prereleases. Recipe versions omit the prefix, while download URLs preserve it. Normal recipes continue using upstream latest releases.
