#!/usr/bin/env python3
"""Verify system-map object cards: path/entity existence, anchors, depends_on links, and staleness.

Usage:
    python -I _tools/map_check.py [MAP_DIR] [--root REPO_ROOT] [--strict] [--stale-days 90]
    python -I _tools/map_check.py --selftest

Checks every object card (*.md with frontmatter `type: object`, skipping templates under
assets/templates/ and generated _index.md / check.md):
  1. Fails (exit 1) if no object cards are found (empty map never silently passes).
  2. Card's own `path:` (or legacy `entity:` in compat mode) exists under REPO_ROOT.
  3. Card's `anchor:` resolves (>= 1 match) inside `path:` using `rg` (or Python/grep
     fallback excluding node_modules, dist, build, .git, and lockfiles).
  4. Multiple cards may share one source file (e.g. two classes in one file); cards are
     keyed by card file path, never overwritten by source path.
  5. Every `depends_on:` entry resolves to a real file AND has at least one object card.
     Reverse `hits` are computed dynamically by `impact.py` — never duplicated in frontmatter.
  6. `last_verified:` older than `--stale-days` (default 90) emits a warning (not a fail).
  7. Missing `test_path:` emits a warning (not a fail).
  8. Legacy compat mode: cards using `entity:` or prose `## Depends on` headings warn
     "migrate to frontmatter". With `--strict`, any legacy card fails.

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


def parse_legacy_depends(body: str):
    """Compat parser for pre-frontmatter cards using `## Depends on` prose."""
    depends = []
    section = None
    for line in body.splitlines():
        hm = re.match(r"^##\s+(.+)$", line.strip())
        if hm:
            section = "depends" if "depends on" in hm.group(1).lower() else None
            continue
        if section == "depends":
            for path in re.findall(r"`([^`\s]+)`", line):
                if "/" in path or "." in path:
                    depends.append(path)
    return depends


def is_within_root(target: Path, root: Path) -> bool:
    try:
        target.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def anchor_matches_in_file(anchor: str, target_file: Path) -> bool:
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
        res_re = subprocess.run(
            ["rg", "-q", "--", anchor, str(target_file)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return res_re.returncode == 0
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
            if fm.get("type") == "object" or "path" in fm or "entity" in fm:
                raw_path = str(fm.get("path") or fm.get("entity") or "").strip()
                if raw_path.startswith("{") and raw_path.endswith("}"):
                    continue
                cards.append((p, fm, body))
    return cards


def resolve_card_target(fm: dict):
    """Return (target_path, is_legacy_entity)."""
    p = str(fm.get("path", "")).strip()
    if p:
        return p, False
    ent = str(fm.get("entity", "")).strip()
    if ent:
        return ent, True
    return "", False


def check_map(map_dir: Path, repo_root: Path, strict: bool = False, stale_days: int = 90, write_check: bool = True):
    errors = []
    warnings = []
    cards = find_cards(map_dir)
    if not cards:
        errors.append(f"No object cards found under {map_dir}")

    today = dt.date.today()
    # Map target_path -> list of card rel paths (allows multiple cards per source file)
    cards_by_target = {}
    parsed = []

    for card_path, fm, body in cards:
        rel_card = str(card_path.relative_to(map_dir)) if is_within_root(card_path, map_dir) else str(card_path)
        target_rel, is_legacy_entity = resolve_card_target(fm)
        if not target_rel:
            errors.append(f"{rel_card}: missing frontmatter `path:` (or legacy `entity:`)")
            continue

        if is_legacy_entity:
            msg = f"{rel_card}: uses legacy `entity:` field — migrate to `path:`"
            if strict:
                errors.append(msg)
            else:
                warnings.append(msg)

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

        test_path = str(fm.get("test_path", "")).strip()
        if test_path and not (test_path.startswith("{") and test_path.endswith("}")):
            test_abs = repo_root / test_path
            if not is_within_root(test_abs, repo_root) or not test_abs.exists():
                warnings.append(f"{rel_card}: test_path not found ({test_path})")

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

        if isinstance(fm.get("depends_on"), list):
            depends = [str(x).strip() for x in fm["depends_on"] if str(x).strip()]
        else:
            leg_dep = parse_legacy_depends(body)
            if leg_dep:
                msg = f"{rel_card}: legacy prose `## Depends on` detected — migrate to frontmatter"
                if strict:
                    errors.append(msg)
                else:
                    warnings.append(msg)
                depends = leg_dep
            else:
                depends = []

        cards_by_target.setdefault(target_rel, []).append(rel_card)
        parsed.append((rel_card, target_rel, depends))

    # Resolve every `depends_on:` link (single source of truth; reverse hits derived by impact.py)
    for rel_card, _, depends in parsed:
        for dep in depends:
            dep_abs = repo_root / dep
            if not is_within_root(dep_abs, repo_root) or not dep_abs.is_file():
                errors.append(f"{rel_card}: depends_on target file missing ({dep})")
            elif dep not in cards_by_target:
                errors.append(f"{rel_card}: depends_on target has no object card ({dep})")

    if write_check and map_dir.is_dir():
        check_file = map_dir / "check.md"
        if errors:
            lines = [f"fail: {errors[0]}", ""]
            lines += [f"- ERROR: {e}" for e in errors]
            lines += [f"- WARN: {w}" for w in warnings]
            check_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        else:
            lines = ["pass", ""]
            lines += [f"- WARN: {w}" for w in warnings]
            check_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return errors, warnings


def run_selftest() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "src").mkdir()
        (root / "map" / "objects").mkdir(parents=True)
        # Empty map must FAIL
        errs0, _ = check_map(root / "map", root, strict=True, write_check=True)
        assert errs0, "Expected empty map to fail"

        # Two classes in ONE file + another file depending on it
        (root / "src" / "shared.py").write_text("class Alpha:\n    pass\n\nclass Beta:\n    pass\n", encoding="utf-8")
        (root / "src" / "consumer.py").write_text("def run():\n    pass\n", encoding="utf-8")

        (root / "map" / "objects" / "alpha.md").write_text(
            '---\ntype: object\npath: src/shared.py\nanchor: "class Alpha:"\n'
            'public: true\ndepends_on: []\ndoes_not_hit: []\nlast_verified: 2026-12-31\n---\n\n# Alpha\n',
            encoding="utf-8",
        )
        (root / "map" / "objects" / "beta.md").write_text(
            '---\ntype: object\npath: src/shared.py\nanchor: "class Beta:"\n'
            'public: false\ndepends_on: []\ndoes_not_hit: []\nlast_verified: 2026-12-31\n---\n\n# Beta\n',
            encoding="utf-8",
        )
        (root / "map" / "objects" / "consumer.md").write_text(
            '---\ntype: object\npath: src/consumer.py\nanchor: "def run("\n'
            'public: true\ndepends_on: [src/shared.py]\ndoes_not_hit: []\nlast_verified: 2026-12-31\n---\n\n# Consumer\n',
            encoding="utf-8",
        )
        errs1, _ = check_map(root / "map", root, strict=True, write_check=True)
        assert not errs1, f"Expected valid multi-card map to pass, got: {errs1}"

        # Unresolvable anchor + missing depends_on must FAIL
        (root / "map" / "objects" / "beta.md").write_text(
            '---\ntype: object\npath: src/shared.py\nanchor: "class Missing:"\n'
            'public: false\ndepends_on: [src/nope.py]\nlast_verified: 2026-12-31\n---\n\n# Beta\n',
            encoding="utf-8",
        )
        errs2, _ = check_map(root / "map", root, strict=True, write_check=True)
        assert len(errs2) >= 2, f"Expected anchor + missing depends_on errors, got: {errs2}"

    print("selftest: PASS (empty=fail, multi-card=pass, broken=fail)")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Validate system-map object cards.")
    parser.add_argument("map_dir", nargs="?", default="map", help="Path to map directory (default: map)")
    parser.add_argument("--root", default=".", help="Repository root for resolving card paths (default: .)")
    parser.add_argument("--strict", action="store_true", help="Fail on legacy entity:/prose cards")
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
