# longred-forge

Personal conda package repository built with [rattler-build](https://github.com/prefix-dev/rattler-build), inspired by [brad-jones/brads-forge](https://github.com/brad-jones/brads-forge).

This repository automatically builds and publishes conda packages to [prefix.dev](https://prefix.dev/channels/longred-forge), making them easily installable via conda/mamba.

## 🚀 Quick Start

To install packages from the `longred-forge` channel, use the following command:

```bash
conda install -c https://prefix.dev/longred-forge <package-name>
mamba install -c https://prefix.dev/longred-forge <package-name>
# pixi add takes no channel flag; register the channel once per project
pixi project channel add https://prefix.dev/longred-forge
pixi add <package-name>
```

On NixOS hosts, enable `programs.nix-ld` first: package binaries are built
against generic Linux glibc and the stub loader refuses them without the
compatibility loader.

**Want to create your own forge?** See the [Configuration Guide](CONFIGURATION.md) to set up your own channel.

### Example project

[`examples/litestar-backend`](examples/litestar-backend) is a small Litestar backend that demonstrates the recommended layout: Pixi owns the Python environment and lockfile, while the Litestar Agent skills are ordinary conda dependencies in an optional `agent` environment. The example has its own CI workflow and does not require copying skill files into Git.

## 📦 Available Packages

### Project development skills

`longred-agent-skills` provides three independently installable project skills
and a full bundle:

```bash
pixi project channel add https://prefix.dev/longred-forge
pixi add agent-skill-longredzhong-design-principles
pixi add agent-skill-longredzhong-project-goals
pixi add agent-skill-longredzhong-empirical-research
```

Install the complete bundle instead when the project needs the whole loop:

```bash
pixi add agent-skill-longredzhong-project-development
```

The bundle includes the three skills and the `elemental-tools` checker. Pixi
owns the dependency and lockfile; `longred-skills` remains the optional
Pixi-to-Agent directory adapter.

### Low-level C/C++ and CUDA skills

The forge also publishes a reviewed subset of third-party low-level skills for
C/C++ build systems, debugging, profiling, binary layout, and CUDA work. They
are sourced from [mohitmishra786/low-level-dev-skills](https://github.com/mohitmishra786/low-level-dev-skills)
(MIT) and [NVlabs/kda](https://github.com/NVlabs/kda) (Apache-2.0).

Install only the capabilities needed by the project:

```bash
pixi add agent-skill-mohitmishra786-cmake
pixi add agent-skill-mohitmishra786-static-analysis
pixi add agent-skill-mohitmishra786-sanitizers
pixi add agent-skill-mohitmishra786-linux-perf
pixi add agent-skill-mohitmishra786-cuda-profiling
pixi add agent-skill-nvlabs-kernel-profiling
```

The selected packages remain ordinary Pixi dependencies. The forge does not
install profiler binaries or CUDA toolchains as a side effect; these packages
provide Agent guidance and scripts from the upstream skill directories. The
KDA engine skills are optional and specialized for GPU inference-engine work.

### UI/UX design skills

A reviewed set of third-party design skills covers interface review, design
extraction, and component architecture:

| Package | Source | Purpose |
|---|---|---|
| `agent-skill-vercel-labs-web-design-guidelines` | [vercel-labs/agent-skills](https://github.com/vercel-labs/agent-skills) | Web Interface Guidelines audit: spacing, typography, interaction, accessibility, per-file:line findings |
| `agent-skill-pbakaus-impeccable` | [pbakaus/impeccable](https://github.com/pbakaus/impeccable) | Design commands including `distill`, `quieter`, `critique`, and `polish` |
| `agent-skill-anthropics-frontend-design` | [anthropics/skills](https://github.com/anthropics/skills) | Design-studio aesthetic direction for new or reshaped UI |
| `agent-skill-arvindrk-extract-design-system` | [arvindrk/extract-design-system](https://github.com/arvindrk/extract-design-system) | Extract tokens and design primitives from an existing codebase or site |
| `agent-skill-vercel-labs-vercel-composition-patterns` | [vercel-labs/agent-skills](https://github.com/vercel-labs/agent-skills) | React composition patterns and component API design |
| `agent-skill-nextlevelbuilder-ui-ux-pro-max` | [nextlevelbuilder/ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) | Advanced UI/UX patterns, styles, palettes, and search |

A typical backend admin workflow is:

```bash
pixi add agent-skill-arvindrk-extract-design-system   # extract tokens first
pixi add agent-skill-pbakaus-impeccable               # critique existing UI
pixi add agent-skill-vercel-labs-web-design-guidelines  # correctness baseline
pixi add agent-skill-anthropics-frontend-design       # aesthetic direction
```

### longred-skills

Optional Pixi-to-Agent adapter. Skill packages are ordinary `agent-skill-*` conda packages installed by Pixi; `longred-skills` only projects installed files from `$CONDA_PREFIX/share/agent-skills` into `.agents/skills`, `.claude/skills`, or other Agent directories.

Install the adapter from this channel when a client needs a project-local skill directory:

```bash
pixi global install -c https://prefix.dev/longred-forge -c conda-forge longred-skills
```

Project dependencies and versions remain owned by `pixi.toml` and `pixi.lock`. See [Longred Skills Forge](SKILLS-FORGE.md) for the adapter workflow.

### magpie

Pool your Claude, ChatGPT, Copilot, Gemini and Grok plans behind one local gateway so any supported agent can use any of them. Installs the terminal CLI build (`magpie`, `magpie tui`, `magpie web`) without desktop WebKitGTK dependencies.

**Upstream:** [yetone/magpie](https://github.com/yetone/magpie)

### browse

Let AI agents drive your real browser: a native MCP server plus a Chromium extension (Firefox beta) for OpenCode, Claude Code, Codex, Cursor and any other MCP client. Agents open tabs in the background, read pages, click, type, take screenshots and capture network traffic; when it is your turn (a login, a 2FA prompt, a payment) they hand the tab back and continue once you click Continue.

**Upstream:** [anomalyco/browse](https://github.com/anomalyco/browse)

Packaged from the npm `@opencode/browse` launcher with the platform-native binary resolved at build time; the browser extension itself ships in the release zips.

### tern

Tern is a multiplexing terminal for the AI era — a native Rust workspace terminal with a GPU-rendered UI, no web view behind the interface, sessions that outlive the window and a command line that scripts them (`tern ls`, `tern open`, `tern send`). Built by Stencil Labs, the team behind omp.

**Upstream:** [stencil-hq/tern](https://github.com/stencil-hq/tern)

### t3

T3 Code CLI (`t3`) - one control plane for the coding agents on a machine, across desktop, web and mobile, with headless serving and remote access.

**Upstream:** [pingdotgg/t3code](https://github.com/pingdotgg/t3code)

### funes

Durable, searchable memory of your past agent sessions: `funes` indexes your sessions across all of your coding agents and lets any agent recall past decisions, rationale and findings mid-task. The memory is a Hugging Face dataset you can publish and share, so any machine, teammate or agent can recall from it.

**Upstream:** [huggingface/funes](https://github.com/huggingface/funes)

### happy

Mobile and web control for Claude Code and Codex sessions (`happy`, plus the `happy-mcp` bridge).

**Upstream:** [slopus/happy](https://github.com/slopus/happy)

### omnara

Omnara's CLI for launching and managing agents, organizations, integrations and MCP servers from a terminal or the hosted service.

**Upstream:** [omnara-ai/omnara](https://github.com/omnara-ai/omnara)

### vibe-kanban

A local web board that runs coding agents on tasks, with a preview proxy and orchestration server in one executable.

**Upstream:** [BloopAI/vibe-kanban](https://github.com/BloopAI/vibe-kanban)

### claude-squad

Runs Claude Code, Aider, Codex, Amp and other terminal agents side by side, each in its own tmux session and git workspace.

**Upstream:** [smtg-ai/claude-squad](https://github.com/smtg-ai/claude-squad)

### hatchet-cli

The Hatchet CLI for managing workflows and background tasks. Hatchet is an open-source platform for running background tasks and durable workflows at scale.

**Upstream:** [hatchet-dev/hatchet](https://github.com/hatchet-dev/hatchet)

### opencode

OpenCode is an open-source AI coding agent that helps you write, edit, and debug code directly from your terminal.

**Upstream:** [anomalyco/opencode](https://github.com/anomalyco/opencode)

### opencode2

OpenCode second generation, maintained separately from the incompatible v1 line. Install the `opencode2` package and run `opencode2`; the existing `opencode` package and command remain on v1. Both packages can coexist without overwriting executable files. This does not guarantee compatible configuration, plugins, or session data; use separate environments and back up existing data before migration.

```bash
pixi global install -c https://prefix.dev/longred-forge opencode2
opencode2 --version
```

**Upstream:** [anomalyco/opencode](https://github.com/anomalyco/opencode)

### radar

Modern Kubernetes visibility - Local-first, no account, no cloud dependency. Provides topology, event timeline, service traffic, resource browsing, Helm management, and GitOps support.

**Upstream:** [skyhook-io/radar](https://github.com/skyhook-io/radar)

### shaka-packager

A media packaging and development framework for VOD and Live DASH and HLS applications. Supports Common Encryption for Widevine and other DRM systems.

**Upstream:** [shaka-project/shaka-packager](https://github.com/shaka-project/shaka-packager)

### codex

OpenAI Codex CLI, installed as `codex`.

**Upstream:** [openai/codex](https://github.com/openai/codex)

### oh-my-pi

Oh My Pi coding agent, installed as `omp`. Maintained separately from the `pi` package.

**Upstream:** [can1357/oh-my-pi](https://github.com/can1357/oh-my-pi)

### claude-code

Claude Code is an agentic coding tool that lives in your terminal, helping you write, edit, and debug code with AI assistance.

**Upstream:** [anthropics/claude-code](https://github.com/anthropics/claude-code)

### mimocode

MiMo-Code is an AI-powered coding agent that helps you write, review, and debug code directly from your terminal.

**Upstream:** [XiaomiMiMo/MiMo-Code](https://github.com/XiaomiMiMo/MiMo-Code)

### obscura

A lightweight Rust headless browser for web scraping and automation. ~70 MB binary, ~30 MB RAM at runtime, with a Chrome DevTools Protocol port that Puppeteer and Playwright connect to unchanged.

**Upstream:** [h4ckf0r0day/obscura](https://github.com/h4ckf0r0day/obscura)

### pi

Pi is an open-source AI coding agent that lives in your terminal. It helps you write, edit, and debug code through natural language commands, providing intelligent code assistance.

**Upstream:** [earendil-works/pi](https://github.com/earendil-works/pi)

### sofka

A Kubernetes TUI, reimagined in Rust - built on kube-rs and ratatui, async-first from the ground up.

**Upstream:** [nklmilojevic/sofka](https://github.com/nklmilojevic/sofka)

### mihomo

Mihomo (formerly Clash.Meta) is a rule-based tunnel written in Go. It supports a wide range of proxy
protocols, rule-based routing with GEOIP/GEOSITE databases, a RESTful external controller, transparent
proxy, TUN mode and DNS-based traffic splitting.

**Upstream:** [MetaCubeX/mihomo](https://github.com/MetaCubeX/mihomo)

> The amd64 builds are upstream's `compatible` variants (GOAMD64=v1), so they run on every x86-64 CPU
> instead of requiring AVX2.

### deepseek-harness

DeepSeek Harness (`dsh`) is an open-source agent harness developed by DeepSeek AI, built on an everything-is-a-plugin architecture powered by Cordis. Packaged from the npm `@deepseek-ai/dsh` `latest` dist-tag and includes `pnpm` for `dsh plugin` management.

**Upstream:** [deepseek-ai/deepseek-harness](https://github.com/deepseek-ai/deepseek-harness)

**Installation:**

```bash
# Use the pixi CLI to install globally
pixi global install -c https://prefix.dev/longred-forge hatchet-cli opencode radar shaka-packager codex oh-my-pi claude-code mimocode obscura pi sofka mihomo deepseek-harness t3 happy omnara vibe-kanban claude-squad magpie browse tern funes

# Or add to a pixi project (pixi add takes no channel flag)
pixi project channel add https://prefix.dev/longred-forge
pixi add hatchet-cli opencode radar shaka-packager codex oh-my-pi claude-code mimocode obscura pi sofka mihomo deepseek-harness t3 happy omnara vibe-kanban claude-squad magpie browse tern funes

# Using mamba/conda
mamba install -c https://prefix.dev/longred-forge hatchet-cli opencode radar shaka-packager codex oh-my-pi claude-code mimocode obscura pi sofka mihomo deepseek-harness t3 happy omnara vibe-kanban claude-squad magpie browse tern funes
conda install -c https://prefix.dev/longred-forge hatchet-cli opencode radar shaka-packager codex oh-my-pi claude-code mimocode obscura pi sofka mihomo deepseek-harness t3 happy omnara vibe-kanban claude-squad magpie browse tern funes
```

## Local Development

```bash
pixi install
pixi run test
pixi run validate
pixi run lint
pixi run build --recipe-path recipes/opencode/recipe.yaml --no-upload
pixi run update --dry-run
```

## 📝 License

This repository is licensed under the MIT License. Individual packages may have their own licenses.

## 🙏 Acknowledgments

- Inspired by [brad-jones/brads-forge](https://github.com/brad-jones/brads-forge)
- Built with [rattler-build](https://github.com/prefix-dev/rattler-build) by [prefix.dev](https://prefix.dev)
- Packages from upstream projects maintain their original licenses and authorship

## Retired packages

`deepseek-tui` (CodeWhale) is no longer built, updated, or recommended by this repository. Previously published artifacts are retained for reproducibility; existing installations are not automatically removed. Codex (`codex`) and Oh My Pi (`omp`) are independent alternatives, not drop-in migrations of CodeWhale data.
