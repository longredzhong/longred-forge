# Longred Skills Forge

Skill packages are published to `https://prefix.dev/longredzhong/longred-skills-forge`.
The `longred-skills` manager is published separately to the main
`https://prefix.dev/longred-forge` channel.
The initial catalog contains `find-skills` from `vercel-labs/skills` plus five
skills from `github/awesome-copilot`, distributed under their upstream MIT
licenses. The lock records the exact Git commit, skill subtree, license blob,
and package version for each skill.

`agent-skill-litestar-org-litestar-skills` contains the 20 Litestar skills as a
single package: their documentation links to other skills in the same group.
`agent-skill-tiangolo-library-skills` contains the `library-skills` instructions;
the separate upstream CLI referenced by those instructions is not installed by
the skill package. Turnpike's Cloudflare and TypeScript clean-code skills are
fixed to commits that match its original `skills-lock.json` contents. Their
source lock hashes are recorded and verified against the complete upstream
skill directories using the `npx skills` hashing algorithm. Node.js supplies
the same `localeCompare` ordering and is installed by the Pixi environment.
`design-taste-frontend` follows the upstream main branch. Its previously pinned
Turnpike snapshot has been replaced by the current skill; existing consumers
that need the old behavior should retain their previous lock. Its mixed-license
notices remain in the package. `impeccable` packages upstream's `.agents` build,
including its references, launcher and third-party notice; its native engine is
obtained separately by the upstream launcher. The upstream Claude-specific
build has different instructions and is not provided by this package.
`simplify-codebase` is a repository-root skill, packaged from a commit archive.

Package versions such as `0.0.2` are monotonic catalog revisions, not upstream
release versions. The lock records the exact source commit and skill tree. A
skill tree, license or packaging identity change increments the package revision;
a repository commit that leaves those unchanged does not. Inspect upstream
release tags and skill metadata separately when reporting upstream versions.
Additional domain packages include Addy Osmani's frontend UI guidance,
Wshobson's Python development skill bundle, K-Dense's exploratory analysis
and scientific visualization skills, and the presentation-agent-skills bundle.
The presentation bundle includes upstream third-party notices. PPTX creation,
rendering and visual QA require the separately installed tools documented by
the skills; scientific tools may require optional Python dependencies.

Popular skills are selected from the skills.sh all-time leaderboard and locked
at reviewed upstream commits. Matt Pocock's interview and architecture commands
install their referenced sibling skills as dependencies. `agent-browser` is an
upstream discovery stub: its separately installed, version-matched CLI supplies
the actual guides and browser runtime. Anthropic's frontend-design license is
stored inside its skill directory. The Supabase Postgres skill includes its rules.
Minimum-version skill dependencies accept newer package revisions; exact-version
dependencies continue to require the specified revision.

The `cloudflare` skill package declares its `durable-objects` and
`nextjs-on-cloudflare` sibling skills as exact runtime dependencies, so relative
references resolve inside the same Pixi environment.
`agent-skill-openserv-labs-openserv-skills` bundles the five interdependent
OpenServ skills from `openserv-labs/skills` and uses upstream `README.md` as its
`license_file`, matching the repository's MIT declaration where no standalone
`LICENSE` file exists.

Once version 0.4.0 or later of the manager is indexed in the main channel, install it with:

```sh
pixi global install -c https://prefix.dev/longred-forge -c conda-forge \
  --expose longred-skills --expose pixi-longred-skills 'longred-skills>=0.4.0'
```

Pixi discovers the `pixi-longred-skills` executable as an extension, so both
`longred-skills` and `pixi longred-skills` invoke the same manager. The name is
intentionally distinct from the separate `pixi skills` extension.

In a project that already has a Pixi workspace:

```sh
longred-skills find find-skills
# Direct or friendly short name resolution:
longred-skills add find-skills
longred-skills info find-skills
longred-skills list -v
longred-skills sync --agent all

# Initialize longred-skills config, Pixi tasks, and .gitignore in pixi.toml or pyproject.toml
longred-skills init

# Declarative management and hooks
longred-skills clean
longred-skills switch dev
longred-skills manage

# Update skills and re-sync
longred-skills update

# Remove package and automatically prune agent symlinks
longred-skills remove find-skills
```

`add` adds the channel and package to the selected Pixi environment, resolves
the lockfile, and creates relative symlinks under `.agents/skills` by default.
Any local operation that creates links (`add`, `sync`, `update`, `install`,
`hook install`, `switch`, `manage`) also maintains the project's `.gitignore`
so generated agent skill links are not committed by accident. Global scope
(`--global`) links into the home directory and never edits a `.gitignore`.
Pass `--agent all` or comma-separated agents (e.g. `--agent claude,cursor`)
to link into multiple canonical agent targets simultaneously (`agents`, `claude`, `cursor`,
`windsurf`, `copilot`). Standard-conforming agents (`codex`, `cline`, `gemini`, `opencode`)
alias directly to `.agents/skills` to minimize project root pollution.
Commands locate the nearest Pixi workspace when run from a
subdirectory, including workspaces configured in `pyproject.toml`.

### Declarative configuration in `pixi.toml`

Configure project defaults under `[tool.longred-skills]`:

```toml
[tool.longred-skills]
agents = ["agents", "claude", "cursor"]
environment = "default"
prune = true
gitignore = true
```

When configured, running `longred-skills sync`, `add`, or `clean` automatically uses the declared
agents and environment unless explicitly overridden on the command line.
Set `gitignore = false` to opt out of automatic `.gitignore` updates when the
project tracks its agent skill directories deliberately; matching patterns
that already exist (including leading `/` spellings) are never duplicated.

### Interactive TUI (`manage`)

Run `longred-skills manage` to launch an interactive multi-select checkbox selector (powered by
`questionary` with terminal fallback) to toggle skills on or off for a chosen agent.
Skills are discovered from `SKILL.md` YAML frontmatter; entries with malformed frontmatter or
without a non-empty `description` are warned about and skipped. The selector preselects skills
that are already linked for the target agent, or all unambiguous skills when nothing is linked.
With `--global`, discovery covers both the persistent longred-skills workspaces and every Pixi
global environment (`$PIXI_HOME/envs`, defaulting to `~/.pixi/envs`); each source is labelled by
environment in `list`/`manage`/`info`, and at most one source per skill name can be selected.

### Multi-Environment Switching & Clean

- `longred-skills clean`: Safely removes managed Pixi skill symlinks while preserving non-Pixi custom skills.
- `longred-skills switch <env>`: Switches active skills between environments (e.g. `dev`, `prod`), cleaning stale links and projecting the new environment.
- `longred-skills hook install`: Quiet post-install hook for Pixi tasks or environment activation.

To bootstrap a clone or a new Git worktree, run from anywhere inside it:

```sh
pixi longred-skills install          # install the configured environment, then link skills
pixi longred-skills install --locked # require an up-to-date pixi.lock
# Optional: --environment dev, --agent claude,cursor, --frozen, or --offline
```

Commit the Pixi manifest and lockfile after adding skill packages with
`longred-skills add`; each worktree installs those dependencies into its own
`.pixi` environment and receives its own relative agent symlinks. Rerunning the
command is safe; existing user-owned paths are not overwritten. If installation
fails, synchronization is not attempted. If synchronization fails after installation,
resolve the reported conflict and run `pixi longred-skills sync`.

Bare `pixi i` / `pixi install` does **not** invoke this extension: Pixi has no
project post-install task hook. Use the explicit command above (or the existing
`pixi run setup` task where configured). No shell wrapper or insecure post-link
scripts are required. This integration currently expects the default workspace-local
`.pixi/envs` layout; detached Pixi environments are not supported.

## Maintaining the catalog

See [Skills catalog maintenance](docs/skills-maintenance.md) for source review, versioning, CI and publication procedures.
