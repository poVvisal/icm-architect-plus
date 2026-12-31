# icm-architect-plus

A customized fork of [`RinDig/icm-architect`](https://github.com/RinDig/icm-architect) tuned for real-world codebases and token-efficient agentic workflows.

It builds and restructures **ICM (Interpretable Context Methodology)** workspaces—where folder structure handles orchestration, hierarchy scopes context, and plain Markdown files hold state—while adding **grep-first reading**, **machine-queryable frontmatter graphs**, and **automated impact/parity checks**.

It follows the open [Agent Skills](https://agentskills.io) format, so it works in Codex, Gemini CLI, Hermes Agent, Claude Code, Cursor, GitHub Copilot, and any agent that reads `SKILL.md`.

## What's improved in `icm-architect-plus`

- **Pure invariants + separate code-reading rules** (`SKILL.md`, `references/core.md`): keeps `SKILL.md` form-agnostic and the ten invariants clean, pointing to the 3-tier read rule in `references/core.md` (escape hatch for cohesive large files, `rg` defaults with lockfile excludes, and imports discovery).
- **Frontmatter graph on object & process cards** (`assets/templates/object.md`, `assets/templates/process.md`): object cards store `path`, YAML-quoted `anchor`, `public`, `depends_on`, `indirect_hits`, `does_not_hit`, `test_path`, and `last_verified` alongside `## Why this shape` and `## Shape & constraints` (reverse hits are computed live — no duplicated `hits:` list); process cards use `consumes`, `produces`, `indirect_hits`, and `does_not_hit` in frontmatter.
- **Automated validation (`scripts/map_check.py`)**: runs from the repo root as `python -I map/_tools/map_check.py --strict` (auto-detecting `map/` and repo root). Checks card `path:` existence, comment-stripped `anchor:` resolution, static imports vs `depends_on:` (resolving the nearest `tsconfig.json`/`jsconfig.json` with `extends` chains plus ancestor `package.json` files, failing on undeclared imports of carded files, warning on uncarded DTOs/helpers, and explicitly warning + summarizing what couldn't be verified such as unsupported extensions, unresolved non-relative JS/TS imports not in `package.json`, dynamic `import()`/`require()`, Python `importlib`, and Rust `super::`/`self::`; `--strict` fails on unverifiable cards), multi-card-per-file support, empty-map failure, default fail on unmigrated legacy `entity:` / prose `Hits:` cards (with `--allow-legacy` opt-in), `--stale-days 90`, `test_path` warnings, and `--selftest`. Writes `map/check.md` on disk.
- **Impact query (`scripts/impact.py`)**: runs from the repo root as `python -I map/_tools/impact.py <path>`. Computes direct reverse hits from `depends_on:`, flags undeclared card imports as `unverified` instead of a bare false `direct: 0`, parses legacy `**Hits:**` / `**Does not hit:**` with warnings (and `gate: unknown` when `public:` is omitted), escalates `--diff <unified-diff-file|->` on multi-line signature edits AND removed/renamed anchors or deleted files, and includes `--selftest`.
- **Graph parity (`scripts/links.py`)**: reads inline and multi-line `depends_on:` frontmatter edges and emits card-to-card edges in `--graph` so `viz.py` renders dependency graphs automatically.
- **Token budget estimator (`scripts/budget.py`)**: runs from the repo root as `python -I map/_tools/budget.py <CONTEXT.md>` (auto-detecting `--root` under `map/_tools/`) to estimate `CONTEXT.md` + `## Inputs` + `## References` with ROOT safety (`~N tokens (heuristic — code may run higher)`). Adds a real byte cap (`--max-bytes`, default 32768 / 32 KB to align with ~8,000 tokens; `--strict` exits 1) so packed single lines cannot game the heuristic, plus `--selftest`.
- **Workflow & rebase clarity** (`references/system-map.md`, `references/system-map-ops.md`, `references/migrate-legacy-map.md`, `assets/templates/stage-CONTEXT.md`, `FORK.md`): unified repo-root command convention, lazy-loaded `system-map-ops.md` (per-stack smallest-check table, Bootstrap mode, PowerShell/Linux-safe query cheat-sheet), `## Audit a change` recipe, standalone legacy migration guide, handoff stop gate, and upstream delta manifest.
- **Repo hygiene & test baselines** (`assets/templates/.rgignore`, `assets/templates/test-map.md`, `references/system-map.md`): starter `.rgignore` so default `rg` skips `_archive/`, `scratch/`, and generated/vendor noise; a `test-map.md` starter with **Known Baselines & Gotchas** (skipped/flaky tests, env flags); conflict-priority (live code > verified card > prose docs > archived notes) and top-to-bottom reconciliation rules.

## Install

### One-line install (recommended)

**Standard Agent Skills CLI** (Claude Code, Codex, Cursor, Gemini CLI, Copilot, etc.):
```bash
# Global (all projects)
npx skills add poVvisal/icm-architect-plus -g -y

# Project-local (.agents/skills/)
npx skills add poVvisal/icm-architect-plus -y
```

**Standalone zero-dependency `npx` installer** (copies only the clean skill payload; defaults to `~/.agents/skills/icm-architect-plus`):
```bash
# Global default (~/.agents/skills/icm-architect-plus)
npx github:poVvisal/icm-architect-plus

# Update/overwrite, project-local, or specific agents
npx github:poVvisal/icm-architect-plus --force
npx github:poVvisal/icm-architect-plus --local
npx github:poVvisal/icm-architect-plus --claude --gemini --all
npx github:poVvisal/icm-architect-plus --target /custom/skills/dir
```

**No Node.js required** (uses `git` if present, otherwise downloads the GitHub archive directly):
```bash
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/poVvisal/icm-architect-plus/main/install.sh | sh
# With flags (e.g. project-local or overwrite):
curl -fsSL https://raw.githubusercontent.com/poVvisal/icm-architect-plus/main/install.sh | sh -s -- --local --force
```

```powershell
# Windows PowerShell (default: ~/.agents/skills/icm-architect-plus)
irm https://raw.githubusercontent.com/poVvisal/icm-architect-plus/main/install.ps1 | iex
# With flags (e.g. project-local or overwrite):
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/poVvisal/icm-architect-plus/main/install.ps1))) -Local -Force
```

**Gemini CLI native / manual `git clone`:**
```bash
gemini skills install https://github.com/poVvisal/icm-architect-plus.git
# or plain git clone:
git clone --depth 1 https://github.com/poVvisal/icm-architect-plus.git ~/.agents/skills/icm-architect-plus
```

### Manual folder locations

Keep the folder named `icm-architect-plus` (a skill's `name` must match its folder).

| Agent | Put the `icm-architect-plus/` folder in |
|---|---|
| Codex | `~/.agents/skills/` (all projects) or `.agents/skills/` in a repo |
| Gemini CLI | `~/.gemini/skills/` or `~/.agents/skills/`, or install with `gemini skills install https://github.com/poVvisal/icm-architect-plus.git` |
| Hermes Agent | `~/.hermes/skills/`, or list `~/.agents/skills` under `skills.external_dirs` |
| Claude Code | `~/.claude/skills/` or `.claude/skills/` in a project |
| Claude apps | Zip the folder (folder itself as zip root) and upload under Customize → Skills |
| Cursor, GitHub Copilot, others | That client's skills folder |

## Stay alerted when upstream updates

`.github/workflows/upstream-watch.yml` checks [`https://github.com/RinDig/icm-architect.git`](https://github.com/RinDig/icm-architect.git) **every Monday at 02:00 UTC** (or on manual run). Whenever upstream moves past `.upstream-sha` (`8bc2f56`), it opens a GitHub Issue with the commits, diff stat, and a reminder to check [`FORK.md`](FORK.md) before cherry-picking.

To enable issue creation after pushing to GitHub: **Settings → Actions → General → Workflow permissions → Read and write permissions**.

## What's inside

- `SKILL.md`: core method, invariants, modes, and references.
- `references/`: `core.md`, `forms.md`, `system-map.md`, `system-map-ops.md`, `migrate-legacy-map.md`, `bundle-from-sources.md`.
- `assets/templates/`: starter templates copied into workspaces.
- `scripts/`: standard-library Python 3 (`index.py`, `links.py`, `quotes.py`, `viz.py`, `map_check.py`, `impact.py`, `budget.py`). An agent without a shell can skip them.
- `package.json`, `bin/install.mjs`, `install.sh`, `install.ps1`: zero-dependency one-line installers (`npx`, `curl | sh`, `irm | iex`).
- `FORK.md`: delta manifest with last synced upstream SHA.
- `.github/workflows/upstream-watch.yml` & `.upstream-sha`: weekly upstream commit watcher.

---

## Credits & License

This skill is built on top of [**`RinDig/icm-architect`**](https://github.com/RinDig/icm-architect) by **RinDig**, licensed under the [MIT License](LICENSE).

- **Original repository:** https://github.com/RinDig/icm-architect
- **Methodology paper:** *Interpretable Context Methodology: Folder Structure as Agent Architecture* — Van Clief & McDermott ([arXiv:2603.16021](https://arxiv.org/abs/2603.16021))
- **Community:** [Clief Notes](https://www.skool.com/cliefnotes)
- **Customizations & maintenance:** [poVvisal](https://github.com/poVvisal)

Distributed under the MIT License. See [`LICENSE`](LICENSE) for full terms.
