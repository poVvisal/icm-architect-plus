#!/usr/bin/env python3
"""Query what a change to a file path or symbol would hit from object-card frontmatter.

Usage:
    python -I _tools/impact.py <repo-relative-path | symbol> [--map MAP_DIR] [--diff FILE|-]

Lookup rules:
  - Path match: matches card frontmatter `path:` exactly.
  - Symbol lookup: if no exact `path:` matches, scans card `anchor:` fields (case-sensitive
    substring match) and selects matching card(s).

Output format (fixed, parseable):
    card: <card_path>
    path: <target_path>
    direct: <count> [<path1>, <path2>, ...]
    indirect: <count> [<item1>, ...]
    gate: public — check signature/return/state/side effects in the diff   (or internal)
    test_path: <test_path or none>

With `--diff <unified-diff-file>` (or `--diff -` for stdin):
  - Parses unified diff hunks (`@@ ... +start,count @@`) for the target path.
  - If a changed hunk overlaps the card's `anchor:` line inside `--root`, prints:
      gate: public signature changed -> full blast radius

Exit codes: 0 success (even with warnings), 2 usage/config error.
Standard library only.
"""
import argparse
import os
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# Reuse frontmatter & card discovery helpers from sibling map_check.py
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import map_check  # noqa: E402


def parse_unified_diff_lines(diff_text: str):
    """Return dict mapping repo-relative file path -> set of changed new-file line numbers."""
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


def anchor_line_numbers(anchor: str, file_path: Path):
    if not anchor or not file_path.is_file():
        return set()
    hits = set()
    try:
        lines = file_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return set()
    for idx, text in enumerate(lines, 1):
        if anchor in text:
            hits.add(idx)
        else:
            try:
                if re.search(anchor, text):
                    hits.add(idx)
            except re.error:
                pass
    return hits


def format_list(items):
    return "[" + ", ".join(items) + "]" if items else "[]"


def main():
    parser = argparse.ArgumentParser(description="Show change impact for a file path or symbol.")
    parser.add_argument("query", help="Repo-relative file path or symbol substring matching anchor:")
    parser.add_argument("--map", dest="map_dir", default="map", help="Path to map directory (default: map)")
    parser.add_argument("--root", default=".", help="Repository root (default: .)")
    parser.add_argument("--diff", dest="diff_src", default=None, help="Unified diff file path, or '-' for stdin")
    args = parser.parse_args()

    map_dir = Path(args.map_dir)
    repo_root = Path(args.root)
    if not map_dir.is_dir():
        print(f"usage error: map directory not found: {map_dir}", file=sys.stderr)
        sys.exit(2)

    cards = map_check.find_cards(map_dir)
    matches = [c for c in cards if str(c[1].get("path", "")).strip() == args.query]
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
        target_path = str(fm.get("path", "")).strip()
        anchor = str(fm.get("anchor", "")).strip()
        is_public = bool(fm.get("public", False))
        hits = fm.get("hits") if isinstance(fm.get("hits"), list) else []
        indirect = fm.get("indirect_hits") if isinstance(fm.get("indirect_hits"), list) else []
        test_path = str(fm.get("test_path", "")).strip() or "none"

        if not isinstance(fm.get("hits"), list):
            _, leg_hits = map_check.parse_legacy_edges(body)
            if leg_hits:
                hits = leg_hits

        if is_public:
            if diff_lines_by_file is not None:
                touched = diff_lines_by_file.get(target_path, set())
                a_lines = anchor_line_numbers(anchor, repo_root / target_path)
                if touched and a_lines and (touched & a_lines):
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
        print(f"direct: {len(hits)} {format_list([str(h) for h in hits])}")
        print(f"indirect: {len(indirect)} {format_list([str(i) for i in indirect])}")
        print(f"gate: {gate}")
        print(f"test_path: {test_path}")
        if len(matches) > 1:
            print("---")

    sys.exit(0)


if __name__ == "__main__":
    main()
