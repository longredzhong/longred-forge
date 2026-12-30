# Litestar backend demo

A small Python backend that demonstrates the recommended project shape:

- Pixi owns the runtime, Python dependencies, environments, and `pixi.lock`.
- `agent-skill-litestar-org-litestar-skills` is an ordinary conda dependency in
the optional `agent` environment.
- `longred-skills` is only an optional adapter for projecting installed skills
into Agent-specific directories.

## Run the backend

```bash
pixi install
pixi run dev
```

Open <http://127.0.0.1:8000/> or check <http://127.0.0.1:8000/health>.

## Test

```bash
pixi run test
```

## Install and expose the Agent skills

```bash
pixi install --environment agent
pixi run skills-sync
```

The skill package is installed by Pixi under the Agent environment. The
adapter creates links only when a local Agent client needs `.agents/skills`,
`.claude/skills`, or `.cursor/skills`. The generated links are ignored by Git.

The example commits `pixi.lock` and CI installs it with `pixi install --locked`.
All skill packages now resolve from the primary `longred-forge` channel.
