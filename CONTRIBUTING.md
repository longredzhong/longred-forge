# Contributing

When suggesting a package, include the upstream repository, the use case, and
the redistribution license. Prefer maintained upstream releases and support
each platform for which upstream provides suitable assets.

Report packaging problems here with the package version, operating system,
architecture, installation command, and error output. Report upstream defects
to the upstream project.

Run the checks before opening a pull request:

```sh
pixi run lint
pixi run test
pixi run validate
pixi run build --recipe-path recipes/your-package/recipe.yaml --no-upload
```

Keep feedback constructive and respect other contributors’ privacy.
Contributions are licensed under the repository’s MIT License.

## Repository development skill

The packaging workflows are also encoded as an agent skill at
`.agents/skills/forge-dev/SKILL.md` (mirrored into `.claude/skills` and
`.cursor/skills`). Read it before adding a binary recipe or an open-source
skill package, and keep it in the same change when commands or rules move.

## Keeping documentation lean

- Keep installation and examples in README.md, fork setup in CONFIGURATION.md,
  and skill manager usage in SKILLS-FORGE.md. Link to the existing section when
  a second document needs the same information.
- When a rule can be enforced, add or update a test, validation check, or CLI
  behavior in the same change. Keep the human-facing instructions needed to
  make a decision, such as confirming redistribution rights.
- Review the affected docs whenever a command, workflow, or supported target
  changes. Point readers to the checked configuration for lists and limits
  that change with the code.
- Keep project-wide agent instructions opt-in. Before adding any, compare the
  smallest useful instruction set with the proposed addition on a real task.
  Set the scoring criteria and minimum improvement before running the comparison.
