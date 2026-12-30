# Longred Forge project goals

> **Draft for human approval.** Baselines were measured during the first
> project-development skills run on 2026-12-30.

## Project goals

### G1 — Keep every change verifiable

- Metric: repository regression tests passing
- Baseline: 242 tests passed on 2026-12-30
- Target: 100% pass rate on every merge to `main`
- Guardrail: no new test is allowed to hide an unrelated failure
- Method: `pixi run test`

### G2 — Publish reproducible packages

- Metric: skill recipes verified against their source lock
- Baseline: 54 skill recipes validated on 2026-12-30
- Target: every published skill recipe validates before the publish job
- Guardrail: every published artifact has a matching receipt and channel digest
- Method: `pixi run python scripts/skills_verify_lock.py` and `pixi run validate`

### G3 — Keep package and Agent environments portable

- Metric: supported target platforms rendered for changed recipes
- Baseline: the project supports 4 target platforms on 2026-12-30
- Target: every changed recipe renders for all 4 supported platforms, or documents its noarch/platform constraint
- Guardrail: no platform-specific installation logic may use the build host's `sys.platform`
- Method: `pixi run validate --recipe-path <recipe>` and the Build & Publish matrix

### G4 — Make Agent capabilities recoverable from project declarations

- Metric: Agent skills installed from `pixi.toml` and `pixi.lock`, not copied source files
- Baseline: project-development bundle installed in the dedicated `agent` environment on 2026-12-30
- Target: a fresh checkout can restore the Agent environment with `pixi install --locked` and expose skills with `pixi run skills-sync`
- Guardrail: default and production environments remain free of Agent-only packages
- Method: `pixi install --locked --environment agent`, `pixi run skills-sync`, and `pixi list -e default`

## Subsystem goals

### Skills Forge

Skills Forge supports G2 and G4. It must produce independently installable
skills as well as a tested full bundle, with source locks and receipts.

### Binary Forge

Binary recipes support G2 and G3. They must preserve upstream checksums,
target-platform selectors, install layout checks, and native smoke tests where
available.

## Review cadence

Review these goals at each release or monthly. Promote this draft to approved
project policy only after human review.
