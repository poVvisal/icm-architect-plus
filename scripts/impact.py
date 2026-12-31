#!/usr/bin/env python3
"""Compute what a change to a file path or symbol hits by scanning `depends_on:` across all cards.

Usage (from the repository root):
    python -I map/_tools/impact.py <repo-relative-path | symbol> [--map MAP_DIR] [--root REPO_ROOT] [--diff FILE|-]
    python -I map/_tools/impact.py --selftest

When installed under `map/_tools/`, `--map` and `--root` default to the enclosing `map/` and
repository root automatically, so running from inside `map/` also works.

Single source of truth:
  - New cards store ONLY `depends_on:` (never a duplicate `hits:` list).
  - Reverse `direct` hits are computed live by finding every other card whose `depends_on:`
    references the target path.
  - Legacy original-format cards (`entity:`, prose `**Hits:**` / `**Does not hit:**`) are also
    parsed and merged with a `WARN:` so `impact.py` never falsely reports `direct: 0` or
    `gate: internal` on unmigrated maps.

Signature gate with `--diff <unified-diff-file | ->`:
  - Checks the full signature window (from the `anchor:` line through its closing `):` / `{` / `;`,
    up to 12 lines), so multi-line parameter changes trigger escalation.
  - If frontmatter omits `public:`, reports `gate: unknown (missing public: — check callers manually)`.

Exit codes: 0 success (even with warnings), 2 usage/config error.
Standard library only.
"""
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import map_check  # noqa: E402


def parse_unified_diff_lines(diff_text: str):
    changed = {}
    cur_file = None
    cur_line = None
    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            raw = line[4:].strip()
            if raw == "/dev/null":
                cur_file = None
            else:
                cur_file = raw[2:] if raw.startswith("b/") else raw
                changed.setdefault(cur_file, set())
            continue
        hm = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", line)
        if hm and cur_file is not None:
            cur_line = int(hm.group(1))
            continue
        if cur_file is None or cur_line is None:
            continue
        if line.startswith("+") and not line.startswith("+++"):
            changed[cur_file].add(cur_line)
            cur_line += 1
        elif line.startswith("-") and not line.startswith("---"):
            changed[cur_file].add(cur_line)
        else:
            cur_line += 1
    return changed


def signature_window_lines(anchor: str, file_path: Path, max_span: int = 12):
    """Return all line numbers covering a possibly multi-line declaration starting at `anchor`."""
    if not anchor or not file_path.is_file():
        return set()
    try:
        lines = file_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return set()

    window = set()
    for idx, text in enumerate(lines, 1):
        matched = anchor in text
        if not matched:
            try:
                matched = re.search(anchor, text) is not None
            except re.error:
                matched = False
        if not matched:
            continue

        # Expand through closing delimiter of signature if opened on this line or spanning lines
        paren_depth = text.count("(") - text.count(")")
        window.add(idx)
        for j in range(idx + 1, min(len(lines) + 1, idx + max_span)):
            if paren_depth <= 0 and (
                text.rstrip().endswith((":", "{", ";")) or "=>" in text
            ):
                break
            nxt = lines[j - 1]
            window.add(j)
            paren_depth += nxt.count("(") - nxt.count(")")
            if paren_depth <= 0 and nxt.rstrip().endswith((":", "{", ";")):
                break
            text = nxt
    return window


def format_list(items):
    return "[" + ", ".join(items) + "]" if items else "[]"


def merge_unique(primary, extra):
    merged = []
    seen = set()
    for item in list(primary) + list(extra):
        s = str(item).strip()
        if s and s not in seen:
            seen.add(s)
            merged.append(s)
    return merged


def run_selftest() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "src").mkdir()
        (root / "map" / "objects").mkdir(parents=True)
        (root / "map" / "_tools").mkdir(parents=True)
        shutil.copy2(Path(__file__).resolve(), root / "map" / "_tools" / "impact.py")
        shutil.copy2(Path(map_check.__file__).resolve(), root / "map" / "_tools" / "map_check.py")
        budget_src = SCRIPT_DIR / "budget.py"
        if budget_src.is_file():
            shutil.copy2(budget_src, root / "map" / "_tools" / "budget.py")

        # 1. Modern map: multi-line signature, inline & multi-line depends_on with comments
        (root / "src" / "pay.py").write_text(
            "def charge(\n    amount: int,\n    currency: str,\n):\n    total = amount * 100\n    return total\n",
            encoding="utf-8",
        )
        (root / "src" / "order.py").write_text("def checkout():\n    pass\n", encoding="utf-8")
        (root / "src" / "receipt.py").write_text("def render():\n    pass\n", encoding="utf-8")

        (root / "map" / "objects" / "pay.md").write_text(
            '---\ntype: object\npath: src/pay.py\nanchor: "def charge("\npublic: true\n'
            'depends_on: [] # root\nindirect_hits: []\ndoes_not_hit: [src/logger.py]\n'
            'test_path: "tests/test_pay.py"\nlast_verified: 2026-12-31\n---\n\n# Pay\n',
            encoding="utf-8",
        )
        (root / "map" / "objects" / "order.md").write_text(
            '---\ntype: object\npath: src/order.py\nanchor: "def checkout("\npublic: true\n'
            'depends_on: [src/pay.py] # inline comment\ndoes_not_hit: []\nlast_verified: 2026-12-31\n---\n\n# Order\n',
            encoding="utf-8",
        )
        (root / "map" / "objects" / "receipt.md").write_text(
            '---\r\ntype: object\r\npath: src/receipt.py\r\nanchor: "def render("\r\npublic: false\r\n'
            'depends_on: # multiline with comment\r\n  - src/pay.py\r\nlast_verified: 2026-12-31\r\n---\r\n\r\n# Receipt\r\n',
            encoding="utf-8",
        )
        (root / "map" / "CONTEXT.md").write_text(
            "# Map\n\n## Inputs\n- Working: `src/pay.py`\n",
            encoding="utf-8",
        )

        # Run from repo root using documented `python -I map/_tools/impact.py`
        r_root = subprocess.run(
            [sys.executable, "-I", "map/_tools/impact.py", "src/pay.py"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert r_root.returncode == 0, f"impact from repo root failed: {r_root.stderr}"
        assert "direct: 2 [src/order.py, src/receipt.py]" in r_root.stdout, r_root.stdout
        assert "does_not_hit: [src/logger.py]" in r_root.stdout, r_root.stdout

        # Run from inside map/ using `python -I _tools/impact.py`
        r_map = subprocess.run(
            [sys.executable, "-I", "_tools/impact.py", "src/pay.py"],
            cwd=root / "map",
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert r_map.returncode == 0 and "direct: 2 [src/order.py, src/receipt.py]" in r_map.stdout, r_map.stdout

        # Multi-line signature diff must escalate; body-only diff must NOT escalate
        sig_diff = (
            "--- a/src/pay.py\n+++ b/src/pay.py\n@@ -1,4 +1,4 @@\n def charge(\n     amount: int,\n"
            "-    currency: str,\n+    currency: str = 'USD',\n ):\n"
        )
        r_sig = subprocess.run(
            [sys.executable, "-I", "map/_tools/impact.py", "src/pay.py", "--diff", "-"],
            cwd=root,
            input=sig_diff,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert "gate: public signature changed -> full blast radius" in r_sig.stdout, r_sig.stdout

        body_diff = (
            "--- a/src/pay.py\n+++ b/src/pay.py\n@@ -4,3 +4,3 @@\n ):\n"
            "-    total = amount * 100\n+    total = amount * 1000\n     return total\n"
        )
        r_body = subprocess.run(
            [sys.executable, "-I", "map/_tools/impact.py", "src/pay.py", "--diff", "-"],
            cwd=root,
            input=body_diff,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert "gate: public — check signature/return/state/side effects in the diff" in r_body.stdout, r_body.stdout

        # Verify budget.py works in `map/_tools/` layout from repo root
        if (root / "map" / "_tools" / "budget.py").is_file():
            r_bud = subprocess.run(
                [sys.executable, "-I", "map/_tools/budget.py", "map/CONTEXT.md"],
                cwd=root,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            assert r_bud.returncode == 0 and "tokens (heuristic" in r_bud.stdout, r_bud.stdout + r_bud.stderr

        # 2. Original-format map (`entity:` + prose `**Hits:**` / `**Does not hit:**`, no `public:`)
        leg_map = root / "legacy_map"
        (leg_map / "objects").mkdir(parents=True)
        (leg_map / "objects" / "order.md").write_text(
            "---\ntype: object\nentity: order.py\n---\n\n# Order\n",
            encoding="utf-8",
        )
        (leg_map / "objects" / "pay.md").write_text(
            "---\ntype: object\ncluster: billing\nuniverse: live\nstatus: verified\nentity: pay.py\n---\n\n"
            "# Pay\n\n## If you change this\n\n"
            "- **Hits:** [Order](order.md)\n"
            "  - `invoice.py`\n"
            "- **Indirect hits (runtime / hidden):** payment webhook\n"
            "- **Does not hit:** logger.py\n",
            encoding="utf-8",
        )
        r_leg = subprocess.run(
            [sys.executable, "-I", "map/_tools/impact.py", "pay.py", "--map", str(leg_map), "--root", str(root)],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert r_leg.returncode == 0, r_leg.stderr
        assert "direct: 2 [invoice.py, order.py]" in r_leg.stdout, r_leg.stdout
        assert "indirect: 1 [payment webhook]" in r_leg.stdout, r_leg.stdout
        assert "does_not_hit: [logger.py]" in r_leg.stdout, r_leg.stdout
        assert "gate: unknown (missing public: — check callers manually)" in r_leg.stdout, r_leg.stdout
        assert "WARN:" in r_leg.stdout, r_leg.stdout

    # 3. Legacy lines mixing file names with prose keep the prose
    mixed = map_check.parse_legacy_impact(
        "## If you change this\n\n"
        "- **Hits:** `src/order.py`, the nightly ledger export\n"
        "- **Does not hit:** `refund.py` unless the currency changes\n"
    )
    assert mixed["hits"] == ["src/order.py"], mixed
    assert mixed["indirect_hits"] == ["`src/order.py`, the nightly ledger export"], mixed
    assert mixed["does_not_hit"] == ["`refund.py` unless the currency changes"], mixed
    plain = map_check.parse_legacy_impact(
        "## If you change this\n\n- **Hits:** `a.py`, `b.py:12` and c.py\n"
    )
    assert plain["hits"] == ["a.py", "b.py", "c.py"] and not plain["indirect_hits"], plain

    print("selftest: PASS (map/_tools layout, multiline+comments, diff-gate, legacy-hits+unknown-gate)")
    return 0


def main():
    default_map, default_root = map_check.default_paths()
    parser = argparse.ArgumentParser(description="Show computed change impact for a file path or symbol.")
    parser.add_argument("query", nargs="?", help="Repo-relative file path or symbol substring matching anchor:")
    parser.add_argument("--map", dest="map_dir", default=str(default_map), help=f"Path to map directory (default: {default_map})")
    parser.add_argument("--root", default=str(default_root), help=f"Repository root (default: {default_root})")
    parser.add_argument("--diff", dest="diff_src", default=None, help="Unified diff file path, or '-' for stdin")
    parser.add_argument("--selftest", action="store_true", help="Run built-in smoke test and exit")
    args = parser.parse_args()

    if args.selftest:
        sys.exit(run_selftest())

    if not args.query:
        parser.error("the following arguments are required: query")

    map_dir = Path(args.map_dir)
    repo_root = Path(args.root)
    if not map_dir.is_dir():
        print(f"usage error: map directory not found: {map_dir}", file=sys.stderr)
        sys.exit(2)

    cards = map_check.find_cards(map_dir)

    # Pre-compute card link lookup and reverse lookup: target_path -> dependent source paths
    card_targets_by_path = {}
    reverse_deps = {}
    for card_path, fm, body in cards:
        src_path, _ = map_check.resolve_card_target(fm)
        if not src_path:
            continue
        card_targets_by_path[card_path.resolve()] = src_path
        deps = fm.get("depends_on") if isinstance(fm.get("depends_on"), list) else map_check.parse_legacy_depends(body)
        for d in deps:
            d = str(d).strip()
            if d:
                reverse_deps.setdefault(d, set()).add(src_path)

    matches = [c for c in cards if map_check.resolve_card_target(c[1])[0] == args.query]
    if not matches:
        matches = [c for c in cards if args.query in str(c[1].get("anchor", ""))]

    if not matches:
        print(f"WARN: no card matched path or anchor for '{args.query}'")
        sys.exit(0)

    diff_lines_by_file = None
    if args.diff_src:
        if args.diff_src == "-":
            diff_text = sys.stdin.read()
        else:
            dp = Path(args.diff_src)
            if not dp.is_file():
                print(f"usage error: diff file not found: {dp}", file=sys.stderr)
                sys.exit(2)
            diff_text = dp.read_text(encoding="utf-8", errors="ignore")
        diff_lines_by_file = parse_unified_diff_lines(diff_text)

    for card_path, fm, body in matches:
        target_path, is_legacy_entity = map_check.resolve_card_target(fm)
        anchor = str(fm.get("anchor", "")).strip()
        legacy = map_check.parse_legacy_impact(
            body,
            card_path=card_path,
            card_targets_by_path=card_targets_by_path,
        )

        direct_set = set(reverse_deps.get(target_path, set()))
        direct_set.update(legacy["hits"])
        direct = sorted(direct_set)

        fm_indirect = fm.get("indirect_hits") if isinstance(fm.get("indirect_hits"), list) else []
        indirect = merge_unique(fm_indirect, legacy["indirect_hits"])

        fm_dnh = fm.get("does_not_hit") if isinstance(fm.get("does_not_hit"), list) else []
        does_not_hit = merge_unique(fm_dnh, legacy["does_not_hit"])

        test_path = str(fm.get("test_path", "")).strip() or "none"

        card_warnings = []
        if is_legacy_entity or legacy["has_legacy_section"]:
            card_warnings.append(
                "legacy card format (entity:/prose Hits) — migrate to frontmatter (see references/system-map.md)"
            )

        if "public" not in fm:
            gate = "unknown (missing public: — check callers manually)"
            card_warnings.append("missing frontmatter `public:` field — gate is unknown")
        elif bool(fm.get("public")):
            if diff_lines_by_file is not None:
                touched = diff_lines_by_file.get(target_path, set())
                sig_lines = signature_window_lines(anchor, repo_root / target_path)
                if touched and sig_lines and (touched & sig_lines):
                    gate = "public signature changed -> full blast radius"
                else:
                    gate = "public — check signature/return/state/side effects in the diff"
            else:
                gate = "public — check signature/return/state/side effects in the diff"
        else:
            gate = "internal"

        rel_card = str(card_path.relative_to(map_dir)) if map_check.is_within_root(card_path, map_dir) else str(card_path)
        print(f"card: {rel_card}")
        print(f"path: {target_path}")
        print(f"direct: {len(direct)} {format_list(direct)}")
        print(f"indirect: {len(indirect)} {format_list(indirect)}")
        print(f"does_not_hit: {format_list(does_not_hit)}")
        print(f"gate: {gate}")
        print(f"test_path: {test_path}")
        for w in card_warnings:
            print(f"WARN: {w}")
        if len(matches) > 1:
            print("---")

    sys.exit(0)


if __name__ == "__main__":
    main()
