# Longred Skills Forge

Skill packages are published to `https://prefix.dev/longredzhong/longred-skills-forge`.
The `longred-skills` manager is published separately to the main
`https://prefix.dev/longred-forge` channel.
Catalog package versions are packaging revisions. Consult the upstream release
tags or skill metadata for the upstream version.

Some packages need separate tools. The `agent-browser` package includes a
discovery stub. Install the matching upstream CLI for its browser runtime and
guides. The `library-skills` package includes the instructions for its CLI.
The `impeccable` launcher obtains its native engine separately. Presentation
and scientific skills may need the tools listed in their own guides.

Install the manager from the main channel.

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

# Initialize longred-skills config, Pixi tasks, agent environment, and .gitignore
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

### Agent environment and `pixi i -e agent`

`longred-skills init` creates a dedicated `agent` Pixi environment in
`pixi.toml` (or under `[tool.pixi.environments.agent]` in `pyproject.toml`)
with the skills channel configured as its source:

```toml
[environments.agent]
features = []
no-default-feature = true
channels = ["https://prefix.dev/longredzhong/longred-skills-forge"]

[environments.agent.dependencies]
agent-skill-example = "==0.0.4"
```

`no-default-feature = true` keeps the agent environment to skills only instead
of pulling in every default project dependency.

Existing `agent-skill-*` dependencies found in the default environment are
moved into `environments.agent.dependencies`. When `pixi.lock` or
`conda-meta` records a resolved version, the dependency is pinned with `==`.
Running plain Pixi installation for that environment installs the skills:

```sh
pixi i -e agent        # or: pixi install -e agent
```

`init` also points `.agents/skills` at
`.pixi/envs/agent/share/agent-skills` (a relative symlink) so those installed
skills appear in `.agents/skills` directly, without a post-install hook. A
pre-existing real `.agents/skills` directory containing custom skills is kept
as-is; the manager continues to synchronize individual links in that case.
The `.agents/skills` symlink itself is not ignored by `ensure_gitignore`, so
it can be committed to make clones work with `pixi i -e agent`; generated
individual links remain ignored.

### Declarative configuration in `pixi.toml`

Configure project defaults under `[tool.longred-skills]`:

```toml
[tool.longred-skills]
agents = ["agents", "claude", "cursor"]
environment = "agent"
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

### Persistent per-agent selection

`longred-skills manage` records the chosen set in `.longred-skills.json` at the workspace root
(for `--global`, in the global workspace). `sync`, `add`, `update`, `install`, `switch`, and
`hook install` honor it: an agent with an entry receives exactly the listed skills, an empty list
disables all skills for that agent, and an agent without an entry still receives every installed
skill. `longred-skills sync --skill NAME` overrides the selection for that run. Commit the file
with the manifest and lockfile; it is tracked desired state, unlike the generated agent links.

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
