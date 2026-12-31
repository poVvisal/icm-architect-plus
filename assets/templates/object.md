---
type: object
cluster: {cluster}
universe: live
status: stub
entity: {path to the owning file}
---

# {Name}

{One sentence. If the product word and the file/type name differ, say both.}

## Why this shape

{The load-bearing why, not a field tour.}

## Shape

- {keys, constraints, or owning files}

Anchor: `{path}` -> `rg "{symbol_or_signature}"` *(optional snapshot hint: `~L{line}`)*

## Depends on (reads / calls)

- `{ClassOrModule}` (`{path}` -> `{symbol}`) — {why it depends on it}

## Connected to

- **owns:**
- **owned-by:**
- **joins:**
- **looks-like-but-is-not:**

## If you change this

*(Trigger a full blast-radius read only when a public signature, return type, state shape, or side effect changes—not for private helpers.)*

- **Hits (direct callers / blast radius):**
- **Indirect hits (runtime / hidden):** {events, DI, API routes, config keys, env vars, DB schema/migrations, or `none`}
- **Does not hit:** {the decoy that looks related but is not}

## Grep check before editing

`rg -n "{ClassNameOrSymbol}" {src_dir}/`

## Smallest check after editing

`{fastest targeted test, typecheck, or lint command for this unit}`

## Surfaces

| Surface | Role |
|---|---|
| {who} | {reads / writes / none} |

## See

- Source: `{path}`
