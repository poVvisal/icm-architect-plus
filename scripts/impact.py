#!/usr/bin/env python3
"""Compute what a change to a file path or symbol hits by scanning `depends_on:` across all cards.

Usage:
    python -I _tools/impact.py <repo-relative-path | symbol> [--map MAP_DIR] [--root REPO_ROOT] [--diff FILE|-]

Single source of truth:
  - Cards store ONLY `depends_on:` (never a duplicate `hits:` list).
  - Reverse `direct` hits are computed live by finding every other card whose `depends_on:`
    references the target path.

Signature gate with `--diff <unified-diff-file | ->`:
  - Checks the full signature window (from the `anchor:` line through its closing `):` / `{` / `;`,
    up to 12 lines), so multi-line parameter changes trigger escalation.

Exit codes: 0 success (even with warnings), 2 usage/config error.
Standard library only.
"""
import argparse
import re
import sys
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


def main():
    parser = argparse.ArgumentParser(description="Show computed change impact for a file path or symbol.")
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

    # Pre-compute reverse lookup: target_path -> sorted unique list of dependent source paths
    reverse_deps = {}
    for card_path, fm, body in cards:
        src_path, _ = map_check.resolve_card_target(fm)
        if not src_path:
            continue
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
        target_path, _ = map_check.resolve_card_target(fm)
        anchor = str(fm.get("anchor", "")).strip()
        is_public = bool(fm.get("public", False))
        direct = sorted(reverse_deps.get(target_path, set()))
        indirect = [str(i) for i in (fm.get("indirect_hits") if isinstance(fm.get("indirect_hits"), list) else [])]
        does_not_hit = [str(x) for x in (fm.get("does_not_hit") if isinstance(fm.get("does_not_hit"), list) else [])]
        test_path = str(fm.get("test_path", "")).strip() or "none"

        if is_public:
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
        if len(matches) > 1:
            print("---")

    sys.exit(0)


if __name__ == "__main__":
    main()
