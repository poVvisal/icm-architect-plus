# Fork Delta Manifest (`icm-architect-plus`)

Tracks every file customized from [`RinDig/icm-architect`](https://github.com/RinDig/icm-architect) so upstream rebases stay auditable.

| File | Fork change | Why | Last synced upstream SHA |
| :--- | :--- | :--- | :--- |
| `SKILL.md` | Renamed to `icm-architect-plus`; added one-line pointer in Invariant #7, edge-path rule in Invariant #8, and `## Audit a change` recipe (`map/_tools/` commands) | Keeps invariants pure while pointing agents to code rules and diff-scoped audits | `8bc2f56` |
| `references/core.md` | Added `## Reading code files (3-tier rule)`, escape hatch, `rg` default + excludes, imports one-liner, and symbol anchors | Separates tooling defaults from invariants and saves tokens on large files | `8bc2f56` |
| `references/system-map.md` | Added load-bearing bar, monorepo path rule, `public` definition, derived reverse hits + `does_not_hit`, original-format migration guide, per-stack smallest-check table, Bootstrap mode, and PowerShell/Linux-safe query cheat-sheet | Turns prose guidance into queryable, checkable repository workflows | `8bc2f56` |
| `assets/templates/object.md` | Moved graph edges & metadata to YAML frontmatter (`path`, quoted `anchor`, `public`, `depends_on`, `indirect_hits`, `does_not_hit`, `test_path`, `last_verified`); removed duplicate prose edge headings | Single home per fact; machine-queryable per Invariant #8 | `8bc2f56` |
| `assets/templates/stage-CONTEXT.md` | Added `check.md` fail stop gate, optional handoff budget, and `Exclude:` line | Closes handoff accumulation gap and enforces Invariant #6 | `8bc2f56` |
| `scripts/map_check.py` | New stdlib script (path/anchor check, empty-map fail, multi-card-per-file, YAML inline-comment parsing, default fail on legacy `entity:`/prose `Hits:` with `--allow-legacy`, `map/_tools/` auto-detect, `--stale-days`, `--selftest`, `check.md` writer) | Enforces map accuracy and prevents silent false negatives on legacy maps | `8bc2f56` (new) |
| `scripts/impact.py` | New stdlib script (path/symbol lookup, computed reverse hits + legacy `Hits:`/`Does not hit:` fallback with warnings, `unknown` gate when `public:` omitted, `--diff <file\|->` multi-line signature gate, `map/_tools/` auto-detect, `--selftest`) | Makes "what would a change hit" a single reliable command | `8bc2f56` (new) |
| `scripts/budget.py` | New stdlib script (`CONTEXT.md` + `## Inputs` + `## References` heuristic token check with ROOT safety) | Makes the ~8,000-token step budget measurable | `8bc2f56` (new) |
| `README.md` | Rebranded, documented improvements, install table, upstream watch, and bottom MIT credits | Clear onboarding and proper attribution | `8bc2f56` |
| `.upstream-sha` | Pinned upstream commit hash | Baseline for automated upstream alerts | `8bc2f56` (new) |
| `.github/workflows/upstream-watch.yml` | Weekly GitHub Action opening an issue on new upstream commits | Alerts on useful upstream updates without blind auto-merges | `8bc2f56` (new) |
| `FORK.md` | This manifest | Auditable rebases | `8bc2f56` (new) |

> **Maintenance note:** Once all your existing original-format maps are migrated to frontmatter, consider deleting the legacy `entity:` / prose `Hits:` compatibility parser in `scripts/map_check.py` (and its hooks in `scripts/impact.py`) to keep the scripts lean.
