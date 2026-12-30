# Research: install project-development skills only in the Agent environment

- Date: 2026-12-30
- Claim: Installing `agent-skill-longredzhong-project-development` only in the
  dedicated Pixi `agent` environment provides the project-development loop
  without contaminating the default package-building environment.
- Principles: P1, P4, P5
- Goals: G2, G4
- Threshold: adopt if the locked Agent environment exposes all four bundled
  skill directories, the default environment exposes no Agent-only package,
  and the checker passes.
- Method:
  - `pixi install --locked --environment agent`
  - `pixi list -e default`
  - `pixi list -e agent`
  - `find .pixi/envs/agent/share/agent-skills -mindepth 1 -maxdepth 1 -type d`
  - `python .pixi/envs/agent/share/agent-skills/elemental-tools/elemental.py check .`

## Evidence

### Observations

- The default environment listed no `agent-skill-*` or `longred-skills` package.
- The Agent environment installed `agent-skill-longredzhong-project-development`
  version `0.0.1` and the existing `agent-skill-vercel-labs-find-skills` package.
- The Agent environment exposed `design-principles`, `project-goals`,
  `empirical-research`, and `elemental-tools`.
- The checker returned `OK: elemental project loop is structurally valid`.

### Guardrails

- Default environment isolation held: no Agent-only package was installed in
  the default environment.
- The package and environment were restored from the committed Pixi lockfile.

### Interpretation

The dedicated Agent environment meets the pre-registered threshold without
changing the package-builder runtime. The setup is recoverable from the project
manifest and lockfile, and Agent-directory projection remains an explicit
operation.

**Verdict:** adopt
