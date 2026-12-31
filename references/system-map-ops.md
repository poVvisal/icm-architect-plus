# System map — operational recipes (load when needed)

Read this only when bootstrapping a large repository, picking a stack-specific targeted check, or running ad-hoc frontmatter queries. All System Map commands run from the **repository root** (`python -I map/_tools/...`), matching `git diff`, `rg`, `pytest`, and repo-root-relative card `path:` fields.

## Per-stack smallest check

Cards store only `test_path:` in frontmatter. Pair it with the stack's fastest targeted command:

| Stack | Smallest check |
|---|---|
| pytest | `pytest <test_path>::<test_name> -q` |
| vitest / jest | `npx vitest run <test_path> -t "<name>"` |
| tsc | `npx tsc --noEmit -p tsconfig.json` |
| go | `go test ./pkg/... -run <TestName>` |
| cargo | `cargo test <module>::<test_name>` |
| ruff / eslint | `ruff check <path>` / `npx eslint <path>` |

Record the repo's real commands and known skipped/flaky baselines in `map/test-map.md` (starter: `assets/templates/test-map.md`, **Known Baselines & Gotchas**) so later agents don't chase pre-existing failures.

## Bootstrap mode (large repos)

For repos too large to map in one pass:
1. Walk directories top-down; skip generated, vendored, and migration files (reuse `keep-out.txt`).
2. Map load-bearing files first (entry points, public boundaries, >200-line modules).
3. Batch up to **N cards per pass** (default `N = 10`) or stop at the ~8,000-token step budget.
4. Log progress in `scratch/map-progress.md` (`done / pending / skipped` per directory). This is a **working log, not a catalog** — it may be gitignored.

## Frontmatter query cheat-sheet

Run from the repository root:

```bash
# Who depends on X (reverse lookup; rg misses multi-line YAML lists)
python -I map/_tools/impact.py <path>
# What X depends on (handles inline, multi-line, inline comments, and CRLF)
rg -U '^depends_on:.*(\n[ \t]*-[ \t].*)*' <card.md>
# Public surfaces
rg -l '^public: true' map/objects/ --glob '*.md'
# Unverified cards
rg --files-without-match '^last_verified:' map/objects/ --glob '*.md' --glob '!_index.md' --glob '!CONTEXT.md'
# Cards with tests
rg -l '^test_path: \x22?[^\x22 #]' map/objects/ --glob '*.md'
```

No Python? Reverse hits: `rg -n '<path>' map/objects/` (or `grep -rn`), then read the matching cards; verify an anchor by opening its `path:` and searching the quoted symbol.
