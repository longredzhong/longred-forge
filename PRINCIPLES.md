# Longred Forge project principles

> **Draft for human approval.** These principles are mined from `AGENTS.md`,
> the recipe and skills pipelines, recent release work, and the current Pixi
> layout. They become project law only after review.

## P1 — Reuse the Pixi/conda ecosystem

When a new package, runtime, or Agent skill can be represented as a Pixi/conda
dependency, use the existing ecosystem instead of creating a parallel package
manager. This rejects a second resolver, lockfile, or cache because Pixi
already supplies those guarantees.

- Resolves: ecosystem integration vs. custom tooling
- Rejects: a new `longred.lock` or independent skill installer
- Evidence: `pixi.toml`, `pixi.lock`, and the skills channel workflow

## P2 — Repackage upstream artifacts; do not rebuild them unnecessarily

When upstream publishes a supported release artifact, repackage that artifact
for the target platform instead of compiling from source. This rejects a local
source build when the upstream release is available because the forge is a
portable distribution layer, not a second upstream build system.

- Resolves: reproducible distribution vs. unnecessary source compilation
- Rejects: adding a compiler toolchain solely to rebuild a released binary
- Evidence: `AGENTS.md` and the recipe install scripts

## P3 — Published state must be reproducible and attributable

When publishing or adopting an artifact, require a pinned source, checksum,
recipe identity, and receipt. A package without verifiable provenance is not a
successful release, even if it installs.

- Resolves: release speed vs. provenance
- Rejects: `--skip-existing` without a matching receipt or digest
- Evidence: `skill-lock.yaml`, `receipts/`, and publisher checks

## P4 — Verification is part of the change

When behavior, packaging, or workflow changes, run the narrowest checks that
cover the changed surface and every named edge case before declaring done.
Prefer evidence from tests, validation, package contents, and CI over reasoning
about what should work.

- Resolves: fast edits vs. verified delivery
- Rejects: shipping a recipe or workflow change after lint alone
- Evidence: Pixi tasks, recipe smoke tests, and GitHub Actions

## P5 — Keep project runtime and Agent tooling separate

When an Agent skill is needed by developers but not by the package runtime,
install it in the dedicated `agent` environment and project it through
`longred-skills`. This rejects putting Agent-only skills in the default runtime
environment because production and CI environments should not inherit them.

- Resolves: developer autonomy vs. runtime isolation
- Rejects: adding an Agent skill to `[dependencies]` when `[environments.agent]` can own it
- Evidence: `pixi.toml` and the Agent environment links

## P6 — Human approval is the boundary for project law

Agents may mine evidence and draft principles or goals, but they must not
silently change the canonical project rules to justify an implementation.
Changes to this file require human approval and a changelog entry.

- Resolves: autonomous execution vs. governance integrity
- Rejects: rewriting a principle after a failed implementation without review
- Evidence: this draft and the project-development skills workflow

## Changelog

- 2026-12-30: Initial draft mined from repository policy, release workflows, and Pixi architecture.
