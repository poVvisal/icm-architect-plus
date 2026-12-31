# System map — audit a body of work so later agents can edit it

Read this when the repeating unit is **a folder someone will change**: a repo, a markdown vault, or a mix. The deliverable is not a run and not a company chart. It is a walkable graph: what the nouns are, how they move, and what else moves if you touch one.

Do not restate the invariants or the other forms. Those live in `SKILL.md` and `forms.md`.

## When to use it

The user wants to work on a tree they do not hold in their head: "map this repo," "audit this folder," "what would a change hit," "make this editable for the next agent." The tree may be code, markdown, or both.

Do **not** use this form when they want a repeating production line (Pipeline), a company or team graph (Context map), or a model of how someone thinks or the ideas behind the code laid out to teach from (Knowledge bundle).

If the tree is small enough that one `CONTEXT.md` plus an index answers "what is X" and "what else moves," stop there. Do not scaffold `objects/` / `processes/` / `effects/` for a dozen files.

## What the map is

A **record library of nouns** plus a short shelf of **verbs**, plus a **change-impact index**. The subject tree stays the source of truth. The map cites it. The map never becomes a second spec.

| Universe | Meaning |
|---|---|
| **live** | In force. Implement and cite against these. |
| **leftover** | Still present, no longer the main path. Touch only if that path is in scope. |
| **ghost** | Named or filed, not wired (stubs, dead types, docs of functions that do not exist). Do not implement against these. |

Product language and file/type names often disagree. State both once in the catalog ("Chat = `Incubator`").

## Where it lives

Propose before writing. Prefer a `map/` shelf next to existing orientation (`developer-docs/`, `docs/`, vault root) so the subject's entry file (`AGENTS.md`, `CLAUDE.md` or whatever it already uses) can add one routing row. Do not drop a map inside `src/` or scatter cards through the tree you are mapping. The map's entry file is `map/AGENTS.md`.

## Target tree (smallest that carries the work)

```
map/
├─ AGENTS.md              L0 catalog
├─ CONTEXT.md             how to walk; the universes; name collisions
├─ _meta/schema.md        closed node types
├─ _templates/            object.md, process.md, test-map.md
├─ _tools/                index.py, links.py, map_check.py, impact.py, budget.py
├─ test-map.md            domain → smallest check + known baselines (from _templates/test-map.md)
├─ objects/
│  ├─ CONTEXT.md
│  └─ <cluster>/          cards, plus a generated _index.md (one line per card, with its status)
├─ processes/             only after nouns exist; only real movements
└─ effects/CONTEXT.md     which cards to open before a change
```

Do not create `processes/` or `effects/` empty. Three verified noun clusters beat seven imagined shelves.

## Audit pipeline (checked slices)

This pipeline replaces Build mode steps 1 and 3 to 5; it never moves the subject's files. Stop after each slice. A person or a cold walk reads the output before the next slice starts.

### 0 — Inventory, do not write cards

List the tree. Classify each area: catalog / contract / factory / product / dead (Restructure mode). Infer nouns (types, durable files, note kinds) and verbs (movements that repeat). Mark universe. Present the proposed tree and cluster list. Get approval.

On a code-heavy tree, an AST graph tool (e.g. `graphify extract --code-only`: local, no model) can draft the inventory. Its EXTRACTED edges carry `file L<line>` and can seed citations and Hits; INFERRED edges are proposals that pass a check. Never paste its report into a card, or install its assistant hooks in the workspace. On private material add `--backend ollama` and set `GRAPHIFY_QUERY_LOG_DISABLE=1`.

### 1 — Catalog

Write `AGENTS.md`, `CONTEXT.md`, the schema, templates, and a stub card (frontmatter only, `status: stub`) for every noun you will not fill yet. Run `python -I map/_tools/index.py map/objects/<cluster>` from the repo root for each cluster. Wire one routing row from the subject's existing entry file. Walk: "where do I go to understand X?" lands in two hops.

### 2 — Nouns (objects)

One card per type, copied from `_templates/object.md`. Cluster by how an editor asks, not by folder layout.

**Which files earn a card**

Skip tiny helpers, trivial utilities, and plain DTOs. Map only **load-bearing classes, module boundaries, and tricky files**.

**Monorepo / path convention**

All card paths are **repo-root relative**. Frontmatter `path:` is the single source of truth; `anchor:` is relative to `path:` and must be YAML-quoted (e.g. `anchor: "def charge("`).

**Source of truth**

- Code: store `path`, `anchor`, `public`, `depends_on`, `indirect_hits`, `does_not_hit`, `test_path`, and `last_verified` in YAML frontmatter (see `assets/templates/object.md`). Multiple cards may share one source file.
- `public: true` means: **exported symbol, API route, shared type, or anything used outside the module's own tests.**
- **One home per fact:** store ONLY `depends_on:` in frontmatter; reverse `hits` are computed live by `impact.py`. Depending on an existing uncarded file (such as a DTO or helper) emits a warning, not a failure; omitting a static import of another carded file fails `map_check.py`. `indirect_hits` and `does_not_hit` capture runtime links and obvious-but-wrong neighbors.
- Markdown / mixed: the file that owns the fact. Cite path. If two notes disagree, pick one home and link.
- **Conflict priority:** live code > verified object card > prose docs > archived notes. When sources disagree (comments included), the higher one wins and the card says so.

`status: verified` only with `last_verified` (updated after editing the mapped unit), a branch or commit, and a resolving `anchor`. `stale` is allowed. A confident wrong date is not. After regenerating `_index.md`, run `python -I map/_tools/map_check.py` and `python -I map/_tools/links.py` from the repo root (writes `map/check.md`). Migrating an original-format map (`entity:` / prose `Hits:`)? See [references/migrate-legacy-map.md](migrate-legacy-map.md).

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

Re-verify load-bearing claims against source before calling the slice done. Do not paste an audit report into a card.

### 3 — Verbs (processes)

Only movements that actually run or are actually followed. Typical code set: auth, publish/push, hydrate/load, run/turn, promote/export. Typical vault set: ingest, revise, publish.

Each process card: Input → Movement → Output; numbered steps with anchor citations; `consumes` / `produces` links to object cards plus `indirect_hits` / `does_not_hit` in frontmatter.

### 4 — Change-impact index

`effects/CONTEXT.md` is a catalog: "if you are changing X, open these cards." It does not copy waterfalls. If the index and a card disagree, fix the card.

Then walk it backwards. The index answers "I am changing X, what inside the tree moves." It does not answer "what outside the tree points in." Ask the owner (configs, issue trackers, agents, scheduled jobs) for absolute paths into the subject, and record each one on the card it lands on. These consumers break silently: nothing in the tree references them, so no card names them until you go looking.

### 5 — Re-verify

After the first fill, check the load-bearing claims again (especially Hits / Does not hit). Wrong waterfalls are more expensive than missing cards.

## Audit a change (diff-scoped)

Given a PR or `git diff --name-only`, run from the repository root:
1. Run `python -I map/_tools/impact.py <path> --diff -` (piping `git diff` via stdin, or pass `--diff <unified-diff-file>`) for each changed path.
2. Read only the returned cards, changed slices, and imports (see `references/core.md`). Reverse hits cover carded files only — for a public change, also `rg` the path/symbol repo-wide to catch uncarded importers.
3. On rename, update `anchor`, `last_verified`, and every affected `depends_on` entry in the same change.
4. Run `python -I map/_tools/map_check.py` after updating cards and record `pass` or `fail: <reason>` in `map/check.md`.

## Reconcile top-to-bottom

After a change, rewrite every card statement the code now contradicts, or mark it `[RETIRED]` in place — never append footnotes under stale prose; the next reader must not have to reconcile two versions. When an update touches more than 4 cards, batch it into one pass and run `map_check.py` once for the batch.

## Object card (required sections)

1. Frontmatter: `path`, YAML-quoted `anchor`, `public`, `depends_on`, `indirect_hits`, `does_not_hit`, `test_path`, `last_verified`
2. One sentence: product name and code/file name if they differ
3. Why this shape: the load-bearing why, not a field tour
4. Shape & constraints: load-bearing invariants, key fields, or contracts an editor must not break
5. Connected to: owns / owned-by / joins / looks-like-but-is-not
6. Surfaces: who reads/writes (apps, agents, people, none)
7. See: the source file; at most one as-built page

## Walk test (this form)

A cold agent, no memory of the subject:

1. Open the subject's entry file. Is the map one hop away?
2. Open `map/AGENTS.md`. Can it say what the colliding names mean without opening a card?
3. Open one object card. Does it cite source, state the why, and give a first-order waterfall?
4. From `effects/CONTEXT.md`, can it name what a stated change hits and what it does not?
5. Follow one `See` link. Does it land on source, not another essay?
6. Does the entry file, a hub and one card stay under about 8,000 tokens?

If a step fails, split or move files. Do not add a "how to read this map" novel.

## Failure modes

- Mapping FeatureRequests / aspiration as live. Ghost it.
- Copying as-built behaviour into cards. Point at the file that owns it.
- Empty process/effects folders.
- Cards with no citations marked `verified`.
- Slurping the whole `objects/` folder in a later session: the catalog exists so you do not.
- An `effects/` index that only walks outward. What points INTO the tree from outside is invisible from inside it.
