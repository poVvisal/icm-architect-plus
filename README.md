# cm-architect-plus

A customized fork of [`RinDig/icm-architect`](https://github.com/RinDig/icm-architect) tuned for real-world codebases and token-efficient agentic workflows.

It builds and restructures **ICM (Interpretable Context Methodology)** workspaces—where folder structure handles orchestration, hierarchy scopes context, and plain Markdown files hold state—while adding **grep-first reading**, **symbol anchors**, and **class-to-class impact tracking**.

It follows the open [Agent Skills](https://agentskills.io) format, so it works in Codex, Gemini CLI, Hermes Agent, Claude Code, Cursor, GitHub Copilot, and any agent that reads `SKILL.md`.

## What's improved in `cm-architect-plus`

- **3-tier file read rule** (`SKILL.md`, `references/core.md`):
  - `< ~200 lines`: read directly.
  - `200–500 lines`: search by symbol with `rg` when you only need one method.
  - `500+ lines` (including 1,000+ monoliths): **grep-first mandatory**—locate by symbol, then read only the matching slice plus imports.
- **`rg` (ripgrep) default**: prefers `rg` over plain `grep` so searches automatically respect `.gitignore` and skip `node_modules/`, `dist/`, `build/`, and lockfiles (with `grep` fallback).
- **Grep-able symbol anchors** (`assets/templates/object.md`, `references/system-map.md`): replaces fragile `path:line` citations with `path -> rg "symbol_or_signature"` (optional `~L<line>` hint only).
- **Class-to-class impact tracking**: adds `Depends on`, `Indirect hits` (events, DI, API routes, config/env, DB migrations), reverse-edge parity, and a **public vs. private change gate**.
- **Smallest check after editing**: each code card records the fastest targeted test, typecheck, or lint command.
- **Load-bearing cards only**: skips trivial helpers and DTOs so the map stays small and easy to maintain.

## Install

Keep the folder named `cm-architect-plus` (a skill's `name` must match its folder).

| Agent | Put the `cm-architect-plus/` folder in |
|---|---|
| Codex | `~/.agents/skills/` (all projects) or `.agents/skills/` in a repo |
| Gemini CLI | `~/.gemini/skills/` or `~/.agents/skills/`, or install with `gemini skills install https://github.com/poVvisal/cm-architect-plus.git` |
| Hermes Agent | `~/.hermes/skills/`, or list `~/.agents/skills` under `skills.external_dirs` |
| Claude Code | `~/.claude/skills/` or `.claude/skills/` in a project |
| Claude apps | Zip the folder (folder itself as zip root) and upload under Customize → Skills |
| Cursor, GitHub Copilot, others | That client's skills folder |

Then ask your agent to `"ICM this"`, `"structure this for agents"`, or `"map this repo"`.

## Stay alerted when upstream updates

This repo includes a GitHub Actions workflow (`.github/workflows/upstream-watch.yml`) that checks [`https://github.com/RinDig/icm-architect.git`](https://github.com/RinDig/icm-architect.git) **every Monday at 02:00 UTC** (or whenever you trigger it manually from the **Actions** tab).

- It compares upstream `main` against `.upstream-sha` (currently seeded to `8bc2f56`).
- Whenever new commits appear, it automatically opens a **GitHub Issue** listing the commits and changed files so you can review and cherry-pick anything useful.
- To enable it after pushing to GitHub, go to **Settings → Actions → General → Workflow permissions** and select **Read and write permissions** (needed to open issues).

### Manual upstream check (local)

```bash
git remote add upstream https://github.com/RinDig/icm-architect.git
git fetch upstream
git log --oneline $(cat .upstream-sha)..upstream/main
```

After reviewing/merging useful changes, update `.upstream-sha`:

```bash
git rev-parse upstream/main > .upstream-sha
```

## What's inside

- `SKILL.md`: the method and invariants (load first).
- `references/`: detailed guides (`core.md`, `forms.md`, `system-map.md`, `bundle-from-sources.md`).
- `assets/templates/`: blank starters copied into new workspaces.
- `scripts/`: optional standard-library Python 3 utilities (`index.py`, `links.py`, `quotes.py`, `viz.py`).
- `.github/workflows/upstream-watch.yml`: weekly upstream commit watcher that opens a GitHub Issue.
- `.upstream-sha`: last synced commit hash from `RinDig/icm-architect`.

---

## Credits & License

This skill is built on top of [**`RinDig/icm-architect`**](https://github.com/RinDig/icm-architect) by **RinDig**, licensed under the [MIT License](LICENSE).

- **Original repository:** https://github.com/RinDig/icm-architect
- **Methodology paper:** *Interpretable Context Methodology: Folder Structure as Agent Architecture* — Van Clief & McDermott ([arXiv:2603.16021](https://arxiv.org/abs/2603.16021))
- **Community:** [Clief Notes](https://www.skool.com/cliefnotes)
- **Customizations & maintenance:** [poVvisal](https://github.com/poVvisal)

Distributed under the MIT License. See [`LICENSE`](LICENSE) for full terms.
