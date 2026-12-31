---
type: object
cluster: {cluster}
universe: live
status: stub
path: {repo/root/relative/path}
anchor: "{symbol_or_signature}" # always YAML-quote the rg pattern, e.g. "def charge("
public: false
depends_on: [] # single source of truth; reverse hits are computed by impact.py
indirect_hits: [] # prose only (events, DI, API routes, config/env, DB migrations)
does_not_hit: [] # obvious-looking neighbors that are NOT affected by changing this unit
test_path: "" # repo-root relative test file path; command recipe lives in references/system-map.md
last_verified: YYYY-MM-DD
---

# {Name}

{One sentence. If the product word and the file/type name differ, say both.}

## Why this shape

{The load-bearing why, not a field tour or edge list.}

## Shape & constraints

- {Load-bearing invariants, key fields, or contracts an editor must not break.}

## Connected to

- **owns:**
- **owned-by:**
- **joins:**
- **looks-like-but-is-not:**

## Surfaces

| Surface | Role |
|---|---|
| {who} | {reads / writes / none} |

## See

- Source: `{repo/root/relative/path}`
