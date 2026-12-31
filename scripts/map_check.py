#!/usr/bin/env python3
"""Verify system-map object cards: path existence, anchors, parity, and staleness.

Usage:
    python -I _tools/map_check.py [MAP_DIR] [--root REPO_ROOT] [--strict] [--stale-days 90]
    python -I _tools/map_check.py --selftest

Checks every object card (*.md with frontmatter `type: object`, skipping templates under
assets/templates/ and generated _index.md / check.md):
  1. Card's own `path:` exists under REPO_ROOT.
  2. Card's `anchor:` resolves (>= 1 match) inside `path:` using `rg` (or Python/grep
     fallback excluding node_modules, dist, build, .git, and lockfiles).
  3. Every `depends_on:` and `hits:` entry resolves to a real file AND has a card with
     frontmatter whose `path:` matches.
  4. Reverse-edge parity holds strictly for `depends_on` <-> `hits` (`indirect_hits` is
     human-readable prose and is NOT parity-checked).
  5. `last_verified:` older than `--stale-days` (default 90) emits a warning (not a fail).
  6. Missing `test_path:` emits a warning (not a fail).
  7. Legacy compat mode: cards lacking frontmatter edges fall back to parsing legacy
     prose headings (`## Depends on` / `## If you change this`) and warn "migrate to
     frontmatter". With `--strict`, any legacy card fails.

Writes `check.md` beside the map directory (`pass` or `fail: <reason>`).
Exit codes: 0 pass (including warnings), 1 fail, 2 usage/config error.
Standard library only.
"""
import argparse
import datetime as dt
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

EXCLUDE_DIRS = {".git", "node_modules", "dist", "build", "__pycache__", ".venv", "venv"}
EXCLUDE_FILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "Cargo.lock", "poetry.lock"}
SKIP_NAMES = {"_index.md", "index.md", "check.md", "CONTEXT.md", "AGENTS.md", "CLAUDE.md", "GEMINI.md"}

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def strip_quotes(val: str) -> str:
    val = val.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        inner = val[1:-1]
        if val[0] == '"':
            inner = inner.replace('\\"', '"').replace("\\\\", "\\")
        return inner
    return val


def parse_frontmatter(text: str):
    if not text.startswith("---"):
        return {}, text, False
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text, False
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        return {}, text, False

    fm_lines = lines[1:end_idx]
    body = "\n".join(lines[end_idx + 1 :])
    data = {}
    i = 0
    while i < len(fm_lines):
        raw = fm_lines[i]
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", raw)
        if not m:
            i += 1
            continue
        key, rest = m.group(1), m.group(2).strip()
        if rest.startswith("[") and rest.endswith("]"):
            inner = rest[1:-1].strip()
            if not inner:
                data[key] = []
            else:
                parts = re.findall(r'"(?:\\.|[^"])*"|\'[^\']*\'|[^,]+', inner)
                data[key] = [strip_quotes(p) for p in parts if p.strip()]
            i += 1
        elif rest == "":
            items = []
            j = i + 1
            while j < len(fm_lines):
                sub = fm_lines[j]
                sm = re.match(r"^\s*-\s+(.*)$", sub)
                if sm:
                    items.append(strip_quotes(sm.group(1)))
                    j += 1
                elif sub.strip() == "" or sub.strip().startswith("#"):
                    j += 1
                else:
                    break
            data[key] = items if items else ""
            i = j
        else:
            # Strip trailing inline comment only if unquoted
            if rest[0] not in ('"', "'"):
                rest = re.split(r"\s+#", rest, maxsplit=1)[0].strip()
            val = strip_quotes(rest)
            if val.lower() == "true":
                data[key] = True
            elif val.lower() == "false":
                data[key] = False
            else:
                data[key] = val
            i += 1
    return data, body, True


def parse_legacy_edges(body: str):
    """Compat parser for pre-frontmatter cards using `## Depends on` / `Hits:` prose."""
    depends, hits = [], []
    section = None
    for line in body.splitlines():
        hm = re.match(r"^##\s+(.+)$", line.strip())
        if hm:
            title = hm.group(1).lower()
            if "depends on" in title:
                section = "depends"
            elif "if you change this" in title:
                section = "change"
            else:
                section = None
            continue
        if section == "depends":
            for path in re.findall(r"`([^`\s]+)`", line):
                if "/" in path or "." in path:
                    depends.append(path)
        elif section == "change" and "**hits" in line.lower():
            for path in re.findall(r"`([^`\s]+)`", line):
                if "/" in path or "." in path:
                    hits.append(path)
    return depends, hits


def is_within_root(target: Path, root: Path) -> bool:
    try:
        target.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def anchor_matches_in_file(anchor: str, target_file: Path) -> bool:
    """Resolve `anchor` inside `target_file` using `rg` if available, else Python fallback."""
    if not anchor:
        return False
    if shutil.which("rg"):
        res = subprocess.run(
            ["rg", "-q", "-F", "--", anchor, str(target_file)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if res.returncode == 0:
            return True
        # Retry as regex pattern if fixed-string didn't match
        res_re = subprocess.run(
            ["rg", "-q", "--", anchor, str(target_file)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return res_re.returncode == 0
    # Python fallback (never walks excluded dirs/files)
    if target_file.name in EXCLUDE_FILES or any(p in EXCLUDE_DIRS for p in target_file.parts):
        return False
    try:
        content = target_file.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    if anchor in content:
        return True
    try:
        return re.search(anchor, content, re.M) is not None
    except re.error:
        return False


def should_skip_card(md_path: Path) -> bool:
    parts = set(md_path.parts)
    if md_path.name in SKIP_NAMES:
        return True
    if "templates" in parts and "assets" in parts:
        return True
    if "_templates" in parts or "node_modules" in parts or ".git" in parts:
        return True
    return False


def find_cards(map_dir: Path):
    cards = []
    for dirpath, dirnames, filenames in os.walk(map_dir):
        dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDE_DIRS and d != "_templates")
        for fn in sorted(filenames):
            if not fn.endswith(".md"):
                continue
            p = Path(dirpath) / fn
            if should_skip_card(p):
                continue
            text = p.read_text(encoding="utf-8", errors="ignore")
            fm, body, has_fm = parse_frontmatter(text)
            if not has_fm:
                continue
            if fm.get("type") == "object" or "path" in fm:
                # Skip unfilled template placeholders like {path}
                raw_path = str(fm.get("path", "")).strip()
                if raw_path.startswith("{") and raw_path.endswith("}"):
                    continue
                cards.append((p, fm, body))
    return cards


def check_map(map_dir: Path, repo_root: Path, strict: bool = False, stale_days: int = 90, write_check: bool = True):
    errors = []
    warnings = []
    cards = find_cards(map_dir)
    if not cards:
        warnings.append(f"No object cards found under {map_dir}")

    today = dt.date.today()
    by_path = {}
    parsed = []

    for card_path, fm, body in cards:
        rel_card = str(card_path.relative_to(map_dir)) if is_within_root(card_path, map_dir) else str(card_path)
        target_rel = str(fm.get("path", "")).strip()
        if not target_rel:
            errors.append(f"{rel_card}: missing frontmatter `path:`")
            continue

        target_abs = repo_root / target_rel
        if not is_within_root(target_abs, repo_root):
            errors.append(f"{rel_card}: `path:` escapes repo root ({target_rel})")
            continue
        if not target_abs.is_file():
            errors.append(f"{rel_card}: `path:` does not exist ({target_rel})")
        else:
            anchor = str(fm.get("anchor", "")).strip()
            if not anchor:
                warnings.append(f"{rel_card}: missing frontmatter `anchor:`")
            elif anchor.startswith("{") and anchor.endswith("}"):
                warnings.append(f"{rel_card}: placeholder `anchor:` skipped")
            elif not anchor_matches_in_file(anchor, target_abs):
                errors.append(f"{rel_card}: anchor unresolved in {target_rel} ({anchor!r})")

        # test_path existence warning (not a fail)
        test_path = str(fm.get("test_path", "")).strip()
        if test_path and not (test_path.startswith("{") and test_path.endswith("}")):
            test_abs = repo_root / test_path
            if not is_within_root(test_abs, repo_root) or not test_abs.exists():
                warnings.append(f"{rel_card}: test_path not found ({test_path})")

        # staleness warning (not a fail)
        lv = str(fm.get("last_verified", "")).strip()
        if lv and not lv.startswith("{"):
            try:
                lv_date = dt.date.fromisoformat(lv)
                age = (today - lv_date).days
                if age > stale_days:
                    warnings.append(f"{rel_card}: stale ({age}d > {stale_days}d since {lv})")
            except ValueError:
                warnings.append(f"{rel_card}: invalid last_verified date ({lv})")
        else:
            warnings.append(f"{rel_card}: missing last_verified date")

        has_modern_edges = isinstance(fm.get("depends_on"), list) or isinstance(fm.get("hits"), list)
        if has_modern_edges:
            depends = [str(x).strip() for x in (fm.get("depends_on") or []) if str(x).strip()]
            hits = [str(x).strip() for x in (fm.get("hits") or []) if str(x).strip()]
        else:
            leg_dep, leg_hits = parse_legacy_edges(body)
            if leg_dep or leg_hits:
                msg = f"{rel_card}: legacy prose edges detected — migrate to frontmatter"
                if strict:
                    errors.append(msg)
                else:
                    warnings.append(msg)
                depends, hits = leg_dep, leg_hits
            else:
                depends, hits = [], []

        by_path[target_rel] = (rel_card, depends, hits)
        parsed.append((rel_card, target_rel, depends, hits))

    # Edge resolution + reverse-edge parity (`depends_on` <-> `hits` only)
    for rel_card, src_path, depends, hits in parsed:
        for dep in depends:
            dep_abs = repo_root / dep
            if not is_within_root(dep_abs, repo_root) or not dep_abs.is_file():
                errors.append(f"{rel_card}: depends_on target file missing ({dep})")
            elif dep not in by_path:
                errors.append(f"{rel_card}: depends_on target has no object card ({dep})")
            else:
                dep_card, _, dep_hits = by_path[dep]
                if src_path not in dep_hits:
                    errors.append(
                        f"parity mismatch: {src_path} depends_on {dep}, but {dep_card} does not list {src_path} in hits"
                    )
        for hit in hits:
            hit_abs = repo_root / hit
            if not is_within_root(hit_abs, repo_root) or not hit_abs.is_file():
                errors.append(f"{rel_card}: hits target file missing ({hit})")
            elif hit not in by_path:
                errors.append(f"{rel_card}: hits target has no object card ({hit})")
            else:
                hit_card, hit_depends, _ = by_path[hit]
                if src_path not in hit_depends:
                    errors.append(
                        f"parity mismatch: {src_path} lists {hit} in hits, but {hit_card} does not list {src_path} in depends_on"
                    )

    if write_check and map_dir.is_dir():
        check_file = map_dir / "check.md"
        if errors:
            body_lines = [f"fail: {errors[0]}", ""]
            body_lines += [f"- ERROR: {e}" for e in errors]
            body_lines += [f"- WARN: {w}" for w in warnings]
            check_file.write_text("\n".join(body_lines) + "\n", encoding="utf-8")
        else:
            body_lines = ["pass", ""]
            body_lines += [f"- WARN: {w}" for w in warnings]
            check_file.write_text("\n".join(body_lines) + "\n", encoding="utf-8")

    return errors, warnings


def run_selftest() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "src").mkdir()
        (root / "map" / "objects").mkdir(parents=True)
        (root / "src" / "a.py").write_text("class ServiceA:\n    pass\n", encoding="utf-8")
        (root / "src" / "b.py").write_text("class RepoB:\n    pass\n", encoding="utf-8")

        # Case 1: symmetric valid edges -> must exit 0
        (root / "map" / "objects" / "service-a.md").write_text(
            '---\ntype: object\npath: src/a.py\nanchor: "class ServiceA:"\n'
            'public: true\ndepends_on: [src/b.py]\nhits: []\nlast_verified: 2026-12-31\n---\n\n# ServiceA\n',
            encoding="utf-8",
        )
        (root / "map" / "objects" / "repo-b.md").write_text(
            '---\ntype: object\npath: src/b.py\nanchor: "class RepoB:"\n'
            'public: false\ndepends_on: []\nhits: [src/a.py]\nlast_verified: 2026-12-31\n---\n\n# RepoB\n',
            encoding="utf-8",
        )
        errs, _ = check_map(root / "map", root, strict=True, write_check=True)
        assert not errs, f"Expected pass on valid symmetric map, got: {errs}"
        assert (root / "map" / "check.md").read_text(encoding="utf-8").startswith("pass")

        # Case 2: broken parity + unresolvable anchor -> must fail
        (root / "map" / "objects" / "repo-b.md").write_text(
            '---\ntype: object\npath: src/b.py\nanchor: "class DoesNotExist:"\n'
            'public: false\ndepends_on: []\nhits: []\nlast_verified: 2026-12-31\n---\n\n# RepoB\n',
            encoding="utf-8",
        )
        errs2, _ = check_map(root / "map", root, strict=True, write_check=True)
        assert len(errs2) >= 2, f"Expected anchor + parity failures, got: {errs2}"
        assert (root / "map" / "check.md").read_text(encoding="utf-8").startswith("fail:")
    print("selftest: PASS (symmetric=0, broken+anchor=fail)")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Validate system-map object cards.")
    parser.add_argument("map_dir", nargs="?", default="map", help="Path to map directory (default: map)")
    parser.add_argument("--root", default=".", help="Repository root for resolving card paths (default: .)")
    parser.add_argument("--strict", action="store_true", help="Fail on legacy prose-edge cards")
    parser.add_argument("--stale-days", type=int, default=90, help="Warn if last_verified is older than N days")
    parser.add_argument("--selftest", action="store_true", help="Run built-in smoke test and exit")
    args = parser.parse_args()

    if args.selftest:
        sys.exit(run_selftest())

    map_dir = Path(args.map_dir)
    repo_root = Path(args.root)
    if not map_dir.is_dir() or not repo_root.is_dir():
        print(f"usage error: map_dir ({map_dir}) and --root ({repo_root}) must be directories", file=sys.stderr)
        sys.exit(2)

    errors, warnings = check_map(map_dir, repo_root, strict=args.strict, stale_days=args.stale_days)
    for w in warnings:
        print(f"WARN: {w}")
    for e in errors:
        print(f"ERROR: {e}")
    if errors:
        print(f"map_check: FAIL ({len(errors)} error(s), {len(warnings)} warning(s)) -> {map_dir / 'check.md'}")
        sys.exit(1)
    print(f"map_check: PASS ({len(warnings)} warning(s)) -> {map_dir / 'check.md'}")
    sys.exit(0)


if __name__ == "__main__":
    main()
