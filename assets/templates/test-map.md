# Test map

Smallest focused check per domain/module, run from the repo root. Copy to `map/test-map.md`.
Cards keep `test_path:`; this file keeps the command recipe and the baselines. When tests move, update both in the same change.

| Domain / module | Smallest focused check | Notes |
|---|---|---|
| {billing} | `pytest tests/test_billing.py -q` | {fast; no external services} |
| {web api} | `npx vitest run src/api/__tests__/routes.test.ts -t "{name}"` | {needs `NODE_ENV=test`} |
| {types} | `npx tsc --noEmit -p tsconfig.json` | {whole-repo gate; run before handoff} |

## Known Baselines & Gotchas

Pre-existing failures and environment quirks. Do not chase these as if your change caused them; record new ones here when discovered.

- {`tests/legacy/test_export.py::test_pdf` — skipped since YYYY-MM-DD (missing font fixture); owner: {team}}
- {`test_timezone` flakes near midnight UTC on CI; rerun once before investigating}
- Required env: {`DATABASE_URL`, `NODE_ENV=test`} — without them {suite X fails at collection}
- Full suite: {~N min; run only at {gate}} — prefer the focused rows above
