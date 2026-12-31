# Longred Skills Forge

Skill packages are ordinary `agent-skill-*` conda packages published to the
same `https://prefix.dev/longred-forge` channel as the binary packages.
`pixi.toml` and `pixi.lock` remain the only project dependency declaration and
lockfile. `longred-skills` is an optional Pixi-to-Agent directory adapter, not a
second package manager. Catalog package versions are packaging revisions;
consult the upstream release tags or skill metadata for the upstream version.

Some packages need separate tools. The `agent-browser` package includes a
discovery stub. Install the matching upstream CLI for its browser runtime and
guides. The `library-skills` package includes the instructions for its CLI.
The `impeccable` launcher obtains its native engine separately. Presentation
and scientific skills may need the tools listed in their own guides.

Install the optional adapter from the same channel.

```sh
pixi global install -c https://prefix.dev/longred-forge -c conda-forge \
  --expose longred-skills --expose pixi-longred-skills 'longred-skills>=0.5.5'
```

Pixi discovers the `pixi-longred-skills` executable as an extension, so both
`longred-skills` and `pixi longred-skills` invoke the same adapter. The name is
intentionally distinct from the separate `pixi skills` extension.

In a project that already has a Pixi workspace, add skills through Pixi:

```sh
pixi project channel add https://prefix.dev/longred-forge
pixi add agent-skill-litestar-org-litestar-skills
pixi install
```

### Project-development skill packages

The `longred-agent-skills` source publishes independent packages and a full
bundle. Install only the capability a project needs:

```sh
pixi add agent-skill-longredzhong-design-principles
pixi add agent-skill-longredzhong-project-goals
pixi add agent-skill-longredzhong-empirical-research
pixi add agent-skill-longredzhong-elemental-tools
```

Or install the complete loop:

```sh
pixi add agent-skill-longredzhong-project-development
```

The independent packages and the bundle are ordinary noarch conda packages.
`longred-skills` does not resolve or update them; Pixi owns `pixi.toml` and
`pixi.lock`.

### Low-level and CUDA sources

The forge imports a selected, individually installable subset of
`mohitmishra786/low-level-dev-skills` under MIT and three CUDA/inference
workflow skills from `NVlabs/kda` under Apache-2.0. The selection covers CMake,
Ninja, build acceleration, C/C++ standards and ABI, debuggers, sanitizers,
concurrency, CPU profiling and cache analysis, dynamic linking, CUDA
programming/profiling/debugging, and kernel profiling.

These are Agent guidance packages, not compiler, profiler, CUDA, or Nsight
binary packages. Projects should install them in an Agent-only Pixi
environment and add the actual toolchain explicitly when needed. The forge
intentionally does not import `cuda-xray`, `ZJtoast/kernel-profiler-skill`, or
other candidates whose license, native tooling, or scope has not passed the
same review.

### UI/UX design sources

The forge also imports individually installable design skills:

- `vercel-labs/agent-skills` (MIT, declared in the repository README):
  `web-design-guidelines` for interface compliance audits and
  `vercel-composition-patterns` for React component architecture.
- `arvindrk/extract-design-system` (MIT): extract tokens and design
  primitives from an existing codebase or public site.
- `nextlevelbuilder/ui-ux-pro-max-skill` (MIT): searchable UI/UX styles,
  palettes, font pairings, UX guidelines, and stack-specific implementation
  guidance. The package ships the upstream `scripts/`, `data/`, and
  `references/` directories with the skill.
- `pbakaus/impeccable` (Apache-2.0) and `anthropics/skills`
  (`frontend-design`, Apache-2.0) are already imported; the Impeccable skill
  carries the `distill`, `quieter`, `critique`, and `polish` commands.

Use the optional adapter only when an Agent client needs project-local links:

```sh
longred-skills init
longred-skills sync --agent all
longred-skills info litestar
longred-skills list -v
longred-skills clean
longred-skills switch dev
longred-skills manage

# Optional catalog convenience; dependency changes still belong to Pixi.
longred-skills find litestar
```

The legacy `add`, `remove`, and `update` commands are compatibility wrappers
around Pixi. New project documentation should use `pixi add`, `pixi remove`,
and `pixi update`; the adapter only owns Agent-directory projection.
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

### GitHub Actions responsibilities

- `main.yaml` validates and publishes binary recipes to `longred-forge`.
- `skills-forge.yml` checks upstream skill repositories on its schedule,
  generates and verifies skill recipes, then publishes the resulting noarch
  packages to the same `longred-forge` channel.
- `examples.yaml` exercises the consumer contract with the Litestar backend
  example. It installs the example environment and runs its tests; it does not
  copy skills into Git.

The workflows remain separate because upstream skill discovery is scheduled and
can commit source-lock updates, while binary package builds are driven by recipe
changes. They share the `forge-publish-${{ github.ref }}` concurrency group so
receipt commits cannot race. A future consolidation may merge the build jobs,
but it must preserve these boundaries: source refresh, package publication, and
consumer verification are different responsibilities.

### Agent environment and `pixi i -e agent`

`longred-skills init` can create a dedicated `agent` Pixi environment in
`pixi.toml` (or under `[tool.pixi.environments.agent]` in `pyproject.toml`).
The environment uses the workspace channels; it does not introduce a separate
skills package manager or registry:

```toml
[environments.agent]
features = []
no-default-feature = true
channels = ["https://prefix.dev/longred-forge"]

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

Agent skill directories may themselves be symlinks to a real skills directory:
an Orca bot home (`bot.json` at the root) keeps a real `skills/` directory and
points `.agents/skills` and `.claude/skills` at it. `sync` resolves the agent
directory and writes each skill link into that real directory with targets
relative to it, so the links stay valid; agents sharing one real directory no
longer conflict with each other. `clean`, `prune`, and `switch` recognize
managed links written either way, and `init` leaves the bot home's existing
`.agents/skills` symlink alone without warning and skips `.gitignore`
maintenance (a bot home is not a Git repository).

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
`pixi add`; each worktree installs those dependencies into its own
`.pixi` environment and receives its own relative agent symlinks. Rerunning the
command is safe; existing user-owned paths are not overwritten. If installation
fails, synchronization is not attempted. If synchronization fails after installation,
resolve the reported conflict and run `pixi longred-skills sync`.

Bare `pixi i` / `pixi install` installs the packages but does not invoke this
adapter: Pixi has no project post-install task hook. Use `longred-skills sync`
(or an explicit Pixi task) when an Agent needs links. No shell wrapper or
insecure post-link scripts are required. This integration currently expects the
default workspace-local `.pixi/envs` layout; detached Pixi environments are not
supported.
