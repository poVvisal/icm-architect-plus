# icm-architect-plus

A customized fork of [`RinDig/icm-architect`](https://github.com/RinDig/icm-architect) tuned for real-world codebases and token-efficient agentic workflows.

It builds and restructures **ICM (Interpretable Context Methodology)** workspaces—where folder structure handles orchestration, hierarchy scopes context, and plain Markdown files hold state—while adding **grep-first reading**, **machine-queryable frontmatter graphs**, and **automated impact/parity checks**.

It follows the open [Agent Skills](https://agentskills.io) format, so it works in Codex, Gemini CLI, Hermes Agent, Claude Code, Cursor, GitHub Copilot, and any agent that reads `SKILL.md`.

## What's improved in `icm-architect-plus`

- **Pure invariants + separate code-reading rules** (`SKILL.md`, `references/core.md`): keeps the ten invariants clean with a one-line pointer to the current 3-tier read rule in `references/core.md` (including an escape hatch for cohesive large files, `rg` defaults with safe excludes, and an imports discovery one-liner).
- **Frontmatter graph on object cards** (`assets/templates/object.md`): stores `path`, YAML-quoted `anchor`, `public`, `depends_on`, `indirect_hits`, `does_not_hit`, `test_path`, and `last_verified` (reverse hits are computed live — no duplicated `hits:` list) in YAML frontmatter (one home per fact; body prose is strictly for the *why*).
- **Automated validation (`scripts/map_check.py`)**: runs from the repo root as `python -I map/_tools/map_check.py` (auto-detecting `map/` and repo root). Checks card `path:` existence, `anchor:` resolution, edge resolution, multi-card-per-file support, empty-map failure, default fail on unmigrated legacy `entity:` / prose `Hits:` cards (with `--allow-legacy` opt-in), `--stale-days 90`, `test_path` warnings, and `--selftest`. Writes `map/check.md` on disk.
- **Impact query (`scripts/impact.py`)**: runs from the repo root as `python -I map/_tools/impact.py <path>`. Computes direct reverse hits from `depends_on:`, parses legacy `**Hits:**` / `**Does not hit:**` with warnings (and flags `gate: unknown` if `public:` is omitted), supports `--diff <unified-diff-file|->` multi-line signature escalation, `test_path`, and `--selftest`.
- **Token budget estimator (`scripts/budget.py`)**: runs as `python -I map/_tools/budget.py <CONTEXT.md>` to estimate `CONTEXT.md` + `## Inputs` + `## References` with ROOT safety (`~N tokens (heuristic — code may run higher)`).
- **Workflow & rebase clarity** (`references/system-map.md`, `assets/templates/stage-CONTEXT.md`, `FORK.md`): per-stack smallest-check table, Bootstrap mode, original-format migration guide, `## Audit a change` recipe, frontmatter query cheat-sheet, handoff stop gate, and upstream delta manifest.

## Install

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

- `SKILL.md`: core method, invariants, and `Audit a change` recipe.
- `references/`: `core.md`, `forms.md`, `system-map.md`, `bundle-from-sources.md`.
- `assets/templates/`: starter templates copied into workspaces.
- `scripts/`: standard-library Python 3 (`index.py`, `links.py`, `quotes.py`, `viz.py`, `map_check.py`, `impact.py`, `budget.py`).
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
