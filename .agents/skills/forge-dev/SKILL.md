---
name: forge-dev
description: Add or maintain packages in the longred-forge conda repository. Use when adding a binary package recipe under recipes/ that repackages an open-source project's release assets (version, checksums, install.py, README), or adding an open-source agent skill package via skill-sources.yaml, or bumping versions/checksums and debugging the build/publish pipelines.
---

# longred-forge development

Two publish pipelines, one repo:

| Pipeline | Source | Channel | Workflow |
|---|---|---|---|
| Binary packages | `recipes/<pkg>/recipe.yaml` | `longred-forge` | `.github/workflows/main.yaml` |
| Skill packages | `skill-sources.yaml` → `skill-recipes/<pkg>/recipe.yaml` | `longred-forge` | `.github/workflows/skills-forge.yml` |

Both run on `ubuntu-latest` (all four targets cross-packaged on linux-64) and
commit generated `receipts/` back to `main` after publishing, so `--skip-existing`
verifies channel digests instead of rebuilding non-reproducibly.

Pixi tasks: `build`, `update`, `test`, `validate`, `lint`, `skills-check`
(dry run), `skills-update` (`--apply`), `skills` (manager CLI shim).

Downloads (GitHub releases, assets) go through the local proxy:

```bash
set_proxy   # or: export http_proxy=http://127.0.0.1:7890 https_proxy=http://127.0.0.1:7890
```

## Adding a binary package

### 1. Survey upstream

- Find the release feed the updater will query later: `about.repository`
  (`owner/repo` is parsed from it) → GitHub latest release; or
  `extra.update.major: N` (highest stable release in a major line),
  `extra.update.tag_prefix: X-` (e.g. `rust-v`), `extra.update.npm: <pkg>`
  (registry `latest` dist-tag, sha512-verified tarball), `extra.update.manual: true`
  (updater skips the recipe).
- Supported targets are exactly `linux-64`, `linux-aarch64`, `osx-arm64`, `win-64`
  (no osx-x64). Pick one asset per target.
- Redistribution license: record `about.license`; note the license file if needed.
- Version seeding: the standard (non-major, non-prefix) line has **no downgrade
  guard** in `scripts/update.py`, so seed `context.version` at exactly what the
  updater resolves to today (latest release tag minus the `v`), otherwise the next
  auto-update run overwrites it with an older release.

### 2. Recipe `recipes/<pkg>/recipe.yaml`

Copy the shape of an existing single-binary recipe (e.g. `recipes/magpie/`,
`recipes/pi/`):

```yaml
# yaml-language-server: $schema=https://raw.githubusercontent.com/prefix-dev/recipe-format/main/schema.json
context:
  version: <upstream-version>
package:
  name: <pkg>
  version: ${{ version }}
source:
- if: linux and x86_64
  then:
  - url: https://github.com/<owner>/<repo>/releases/download/v${{ version }}/<asset>
    sha256: <64-hex>
# ... one conditional block per target: linux and aarch64 / osx and arm64 / win and x86_64
build:
  number: 0
  dynamic_linking:            # static/self-contained binaries only
    binary_relocation: false
    rpath_allowlist:
    - '**/*'
  script:
  - if: build_platform == "win-64"
    then: python "%RECIPE_DIR%/install.py"
    else: python "$RECIPE_DIR/install.py"
requirements:
  build:
  - python                    # required when install.py exists (policy test)
  run: null                   # self-contained binaries
tests:
- script:
  - <cmd> --version           # policy test requires a smoke test
about:
  homepage: <url>             # policy test requires it for URL sources
  license: <spdx>
  summary: <one line>
  repository: https://github.com/<owner>/<repo>
  documentation: <url>
extra:
  recipe-maintainers:
  - longredzhong
```

Rules the CI policy test enforces (`tests/test_repository_policy.py`): every URL
source has a 64-hex `sha256`; `about.license`, `about.summary`, `about.homepage`,
non-empty `tests`; `python` in build requirements when `install.py` exists.
The updater matches release assets by the URL basename
(`magpie-cli-linux-amd64` etc.), so the asset name must equal that basename.

Some CLIs bootstrap background servers by staging their own on-disk package
layout (Codex's app-server daemon reads `<root>/codex-package.json` +
`<root>/bin/<exe>` from the running executable). A bare-binary recipe leaves
`package_layout` empty and the TUI dies with "this CLI has no complete local
package". Ship the upstream package archive (`codex-package-<target>.tar.gz`)
under `<prefix>/lib/<pkg>/` and symlink `bin/<exe>` at it; see
`recipes/codex/install.py`.

Windows packages must not place symlinks in `Scripts/`: rattler-build rejects
them, and daemon detection wants the real executable's directory. Ship a
`.cmd` shim that execs `lib/<pkg>/bin/<pkg>.exe` instead.

NixOS hosts need `programs.nix-ld.enable` for every dynamic glibc binary a
package ships; without the compatibility loader the stub loader kills them at
exec time (omp, opencode2, conda node, magpie's bundled bun).

### 3. `install.py`

Read the `target_platform` env var — never `sys.platform`/`os.name` — because
win-64 packages are cross-built on linux:

```python
SOURCE_BY_PLATFORM = {
    "linux-64": "<asset-name>",
    "linux-aarch64": "<asset-name>",
    "osx-arm64": "<asset-name>",
    "win-64": "<asset-name>.exe",
}
```

Copy the source file (found next to the script's cwd) into
`$PREFIX/bin/<cmd>` or `$PREFIX/Scripts/<cmd>.exe`, `chmod +x` on unix, exit on
unknown platform or missing source. The build script passes `$RECIPE_DIR`
(linux/mac/win cross) or `%RECIPE_DIR%` (native win) per the recipe selector.

### 4. README

Add a `### <pkg>` section under "Available Packages" (upstream link, one-paragraph
purpose) and append `<pkg>` to the four install command blocks (`pixi global
install`, `pixi add`, `mamba install`, `conda install`).

### 5. Verify, commit

```bash
pixi run python scripts/validate.py --recipe-path recipes/<pkg>/recipe.yaml   # renders 4 targets
pixi run update --recipe recipes/<pkg>/recipe.yaml --dry-run                  # then --apply to seed
pixi run lint && pixi run test
pixi run build --recipe-path recipes/<pkg>/recipe.yaml --target-platforms linux-64 --no-upload
```

- Cross-builds skip recipe smoke tests (`--test native`): prove the other targets
  via `validate` rendering plus an install.py layout simulation.
- A local build writes `receipts/<platform>/<pkg>-*.json`; **delete it before
  committing** — receipts are committed by CI at publish time only.
- Push to `main`: the build job builds all four targets, the publish job uploads
  concurrently (`--jobs 4`) and commits receipts. prefix.dev repodata may lag an
  upload; `scripts/forge/publisher.py` falls back to the live GraphQL digest.

Same-version asset changes: `pixi run update --recipe ... --refresh-checksums --apply`
after reviewing the release assets.

## Adding an open-source skill

### 1. Preconditions

- Upstream GitHub repo; the skill directory contains `SKILL.md` whose frontmatter
  `name` equals the entry `name` and `description` is 1–1024 chars
  (validated over the GitHub API during `skills_update.check`).
- `license` + `license_file` required unless `license: UNLICENSED`.
- Package naming: `agent-skill-<owner>-<name>`, e.g.
  `agent-skill-vercel-labs-find-skills`; skill names `[a-z0-9-]+`, ≤64 chars;
  package names unique across the whole config.

### 2. `skill-sources.yaml`

Repository entry:

```yaml
- repository: <owner>/<repo>
  branch: main
  commit: <40-hex>        # optional pin; omit to follow the branch head
  archive: true           # tarball source (+sha256) instead of git source (+rev)
  license: MIT
  license_file: LICENSE
  skills:
  - path: skills/<skill>  # repo-relative dir; "." = whole-repo root bundle (archive only)
    name: <skill>
    package: agent-skill-<owner>-<name>
    bundle: true          # optional: package every direct child skill with SKILL.md
    dependencies: []      # optional: "agent-skill-X >=0.0.N", resolved inside the lock
    runtime_dependencies: []   # optional: conda run deps added to the recipe
    lock_hash: <64-hex>   # optional: npx skills-compatible hash pinning the source
```

`additional_license_files` (per skill) copies extra notices from
`skill-recipes/<pkg>/` and folds them into the release identity.

### 3. Resolve and render

```bash
pixi run skills-check        # dry: per-package updated/unchanged/verified lines
pixi run skills-update       # --apply writes skill-lock.yaml + skill-recipes/<pkg>/recipe.yaml
```

- Package version is a packaging revision `0.0.<revision+1>`; the lock records
  identity, commit, tree SHA, license blob, revision.
- A changed license blob aborts with `output/license-review.md`; verify the new
  upstream license, then rerun with `--accept-license-change`.
- Removing an entry aborts ("removed packages require an explicit migration") —
  migrate deliberately, don't delete casually.
- `lock_hash` entries re-verify the exact source content each run; a tree change
  under a lock hash fails until you verify and update the hash.
- `GH_TOKEN`/`GITHUB_TOKEN` avoids anonymous rate limits during resolution.

### 4. Build and publish

- CI (`skills-forge.yml`): push touching `skill-sources.yaml`, `skill-lock.yaml`,
  `skill-recipes/**`, `scripts/skills_*.py` → lint+test+`skills_verify_lock.py`,
  build every `skill-recipes/*/recipe.yaml` (`noarch`, linux-64, `--skip-existing`,
  channel `longred-forge`), commit lock/recipe drift, then publish via
  `scripts/skills_publish.py` and commit receipts. The workflow stays separate
  only so scheduled upstream source refreshes remain independent from binary
  package builds; both workflows serialize receipt commits.
- Locally:

```bash
pixi run python scripts/build.py --recipe-path skill-recipes/<pkg>/recipe.yaml \
  --channel longred-forge --target-platforms linux-64 \
  --skip-existing --no-upload
pixi run python scripts/skills_publish.py   # needs PREFIX_API_KEY + matching local receipt
```

`skills_publish.py` refuses to upload when the channel already indexes a
different digest for the same filename (bump the revision instead) and when a
published package lacks its local receipt.

Consumers install skill packages with `pixi add <package>`; `longred-skills` is optional for Agent-directory projection. See `SKILLS-FORGE.md`.

### 5. Checks

`pixi run lint && pixi run test` (both workflows run them; skills-forge also runs
`scripts/skills_verify_lock.py`).

## Wiring an agent VM

End-to-end bring-up for a new machine (verified on longred-vm, a NixOS 26.05
KVM guest) with the agent CLIs behind magpie:

1. Host prerequisites: NixOS needs `programs.nix-ld.enable` (see
   CONFIGURATION.md); a GitHub-blocked network needs a proxy for release
   downloads. A VM without its own route can point magpie's proxy at the
   source machine (`http://<tailscale-ip>:7890` in settings.json `proxies`).
2. Install into pixi global (one env per package):
   `pixi global install -c https://prefix.dev/longred-forge -c https://prefix.dev/conda-forge magpie codex oh-my-pi opencode2 deepseek-harness nodejs`
   `nodejs` matters: the magpie daemon's PATH needs it for plugins/MCP. Keep
   `~/.pixi/bin` on PATH from the shell rc.
3. Providers: on the source machine `magpie backup <file>` (sealed, keys
   included; `--sign-ins` only when token-rotation collisions are acceptable)
   or reuse `~/.config/magpie/auto-backups/*.json` (plaintext, keys stripped).
   scp to the VM and `magpie restore <file>`. A VM without a GitHub route
   stalls the bundled bun runtime restore: pre-copy
   `~/.config/magpie/runtimes` from the source machine first.
   Sync then becomes the steady state: `gh repo create <name> --private` and
   `magpie github on github://<owner>/<name> keys=yes agents=yes library=yes`
   on both machines (asks for a GitHub token and an encryption passphrase;
   auto-sync every 3 minutes). Sync carries providers with keys, settings,
   profiles, agents' models, library and memory; sign-ins stay out unless
   `sign-ins=yes`, which avoids refresh-token rotation collisions. Per-machine
   agent picks are conflict-tracked — re-pick on one machine and it stays that
   machine's; replaced copies land in `~/.config/magpie/sync` and
   `magpie github undo-sync` rolls back.
4. Daemon: `magpie daemon install --web` (gateway 3425, web 3430 with a stable
   key), then `sudo loginctl enable-linger <user>`.
5. Wire the agents: `magpie codex <provider/model>` and the same for `omp`,
   `opencode`, `dsh`; `magpie ls` shows rows, models and config paths.
6. dsh extras: copy `~/.dsh/.credentials.yaml` for the web-search plugin key;
   keep `~/.dsh/no-deepseek-search.yml` (`- id: llm-deepseek` /
   `disable: true`) and run headless as
   `dsh --profile headless --patch ~/.dsh/profiles/web/cordis.patch.yml --patch ~/.dsh/no-deepseek-search.yml "task"`.
7. Verify: each CLI `--version`, one one-shot prompt through the gateway, and
   the codex TUI under a pty: `sleep 90 | TERM=xterm-256color script -qec codex /dev/null`.
   `script` exits on stdin EOF (a closed stdin kills the TUI instantly) and a
   heredoc stdin leaks the rest of the script into the TUI; hold stdin open
   with a sleep pipe and check `~/.codex/packages/app-server-daemon/releases`.

### pixi global channel freeze

An env's `channels` in `~/.pixi/manifests/pixi-global.toml` are frozen at env
creation: a later `pixi global install -c <channel> pkg` does not add the
channel to an existing env, so one env can silently resolve another channel's
build (longred-vm took conda-forge codex 0.179 while longred-forge had 0.180).
Check the `conda-meta` build string after install; fix by editing the env's
`channels` list, then `pixi global update <env-name>`.

## This repo's own skills

- Tracked source of truth: `.agents/skills/<name>/SKILL.md` (the standard
  directory; codex/cline/gemini/opencode read it directly). Committed real
  directories survive `longred-skills sync/clean` because pruning only removes
  symlinks that point into the Pixi environment.
- `.claude/skills/<name>` and `.cursor/skills/<name>` are committed relative
  symlinks for clients that only read their own directory.
- Ignore rules: the root `.gitignore` "# Agent skills" section ignores generated
  per-agent links and re-includes tracked names; `.agents/.gitignore` ignores
  `.agents/skills/*` except tracked names. A new tracked skill needs a negation
  pair in both files plus the two symlinks.
- Frontmatter `name` must equal the directory name with a non-empty
  `description` (enforced by `tests/test_repository_policy.py`).
