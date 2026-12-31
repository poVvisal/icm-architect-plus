# Fork Delta Manifest (`icm-architect-plus`)

Tracks every file customized from [`RinDig/icm-architect`](https://github.com/RinDig/icm-architect) so upstream rebases stay auditable.

| File | Fork change | Why | Last synced upstream SHA |
| :--- | :--- | :--- | :--- |
| `SKILL.md` | Renamed to `icm-architect-plus`; added one-line pointer in Invariant #7, edge-path rule in Invariant #8, and updated script/reference summaries (kept form-agnostic; diff-scoped audit lives in `references/system-map.md`) | Keeps invariants pure and avoids loading code-only workflows on non-code workspaces | `8bc2f56` |
| `references/core.md` | Added `## Reading code files (3-tier rule)`, escape hatch, `rg` default + lockfile excludes, imports one-liner, and symbol anchors | Separates tooling defaults from invariants and saves tokens on large files | `8bc2f56` |
| `references/system-map.md` | Added load-bearing bar, monorepo path rule, `public` definition, derived reverse hits + uncarded-DTO warning + static import check, `## Audit a change`, per-stack smallest-check table, Bootstrap mode, and PowerShell/Linux-safe query cheat-sheet | Turns prose guidance into queryable, checkable repository workflows without bloating it with legacy migration steps | `8bc2f56` |
| `references/migrate-legacy-map.md` | Standalone original-format migration guide (`entity:` / prose `Hits:` → frontmatter `depends_on:` / `indirect_hits:` / `does_not_hit:`) | Keeps `system-map.md` lean for new maps | `8bc2f56` (new) |
| `assets/templates/object.md` | Moved graph edges & metadata to YAML frontmatter (`path`, quoted `anchor`, `public`, `depends_on`, `indirect_hits`, `does_not_hit`, `test_path`, `last_verified`); kept `## Shape & constraints` for load-bearing invariants | Single home per fact while preserving behavioral constraints | `8bc2f56` |
| `assets/templates/process.md` | Moved `indirect_hits` and `does_not_hit` into frontmatter alongside `consumes`/`produces`; updated step citations to anchor syntax | Aligns verb cards with object cards and removes legacy prose `Hits:` | `8bc2f56` |
| `assets/templates/stage-CONTEXT.md` | Added `check.md` fail stop gate, optional handoff budget, and `Exclude:` line | Closes handoff accumulation gap and enforces Invariant #6 | `8bc2f56` |
| `scripts/links.py` | Added inline & multi-line `depends_on:` frontmatter parsing and card-to-card edge emission in `--graph` | Ensures `depends_on` edges appear in `graph.jsonl` and `viz.py` | `8bc2f56` |
| `scripts/map_check.py` | New stdlib script (path/anchor check, static import vs `depends_on:` check, uncarded-DTO warning, empty-map fail, multi-card-per-file, YAML inline-comment parsing, default fail on legacy cards with `--allow-legacy`, `map/_tools/` auto-detect, `--stale-days`, `--selftest`, `check.md` writer) | Enforces map accuracy and prevents silent false negatives | `8bc2f56` (new) |
| `scripts/impact.py` | New stdlib script (path/symbol lookup, computed reverse hits + undeclared-import `unverified` guard, legacy `Hits:`/`Does not hit:` fallback with warnings, `unknown` gate when `public:` omitted, `--diff <file\|->` multi-line signature + rename/delete escalation, `map/_tools/` auto-detect, `--selftest`) | Makes "what would a change hit" a single reliable command | `8bc2f56` (new) |
| `scripts/budget.py` | New stdlib script (`CONTEXT.md` + `## Inputs` + `## References` heuristic token check with ROOT safety) | Makes the ~8,000-token step budget measurable | `8bc2f56` (new) |
| `README.md` | Rebranded, documented improvements, one-line installers (`npx skills`, `npx github:`, `curl \| sh`, `irm \| iex`), upstream watch, and bottom MIT credits | Clear onboarding and proper attribution | `8bc2f56` |
| `package.json`, `bin/install.mjs` | Zero-dependency Node CLI installer (`npx github:poVvisal/icm-architect-plus` / npm-publish-ready `npx icm-architect-plus`) copying only clean skill payload | Cross-platform one-line install with `--local`, `--claude`, `--gemini`, `--all`, `--target`, `--force` | `8bc2f56` (new) |
| `install.sh`, `install.ps1` | Zero-Node POSIX shell (`curl \| sh`) and PowerShell (`irm \| iex`) installers with `git` + archive fallback | One-line install on machines without Node.js or Git | `8bc2f56` (new) |
| `.upstream-sha` | Pinned upstream commit hash | Baseline for automated upstream alerts | `8bc2f56` (new) |
| `.github/workflows/upstream-watch.yml` | Weekly GitHub Action opening an issue on new upstream commits | Alerts on useful upstream updates without blind auto-merges | `8bc2f56` (new) |
| `FORK.md` | This manifest | Auditable rebases | `8bc2f56` (new) |

> **Maintenance note:** Once all your existing original-format maps are migrated to frontmatter, consider deleting the legacy `entity:` / prose `Hits:` compatibility parser in `scripts/map_check.py` (and its hooks in `scripts/impact.py`) to keep the scripts lean.
