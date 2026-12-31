# Migrating an original-format System map

Read this only when converting an existing `RinDig/icm-architect` map whose object cards use `entity:` in frontmatter and prose `**Hits:**` / `**Does not hit:**` under `## If you change this`.

`map_check.py` fails by default on unmigrated legacy cards (pass `--allow-legacy` temporarily to downgrade legacy errors to warnings while converting). `impact.py` still parses legacy prose `**Hits:**` and marks missing `public:` as `gate: unknown` so unmigrated maps do not silently return `direct: 0` / `gate: internal`.

## Conversion steps

Because `depends_on:` reverses the arrow direction, convert carefully:

1. **Frontmatter:** rename `entity:` to `path:`; add YAML-quoted `anchor:`, explicit `public: true|false`, `depends_on: []`, `indirect_hits: []`, `does_not_hit: []`, `test_path: ""`, and `last_verified: YYYY-MM-DD`.
2. **Flip `Hits` to `depends_on`:** for each `Hits` entry `B` on card `A`, add `A`'s `path` to **`B`'s `depends_on`** (not `B` to `A`'s).
3. **Runtime or uncarded hits:** if `B` has no card, or the hit isn't a code dependency (events, DI, webhooks, config/env, DB migrations), put it in **`A`'s `indirect_hits`**.
4. **Decoys:** move `Does not hit` entries to **`A`'s `does_not_hit`**.
5. **Process cards:** move `## If you change this` entries on verb cards into `indirect_hits:` and `does_not_hit:` frontmatter alongside `consumes:` / `produces:`.
6. **Clean up & verify:** remove the legacy prose `## If you change this` / `## Depends on` sections, then run from the repository root:

```bash
python -I map/_tools/map_check.py
python -I map/_tools/links.py --graph map/graph.jsonl
```
