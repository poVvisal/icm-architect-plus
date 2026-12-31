#!/usr/bin/env python3
"""Verify system-map object cards: path existence, anchors, depends_on links, legacy cards, and staleness.

Usage (from the repository root):
    python -I map/_tools/map_check.py [MAP_DIR] [--root REPO_ROOT] [--allow-legacy] [--stale-days 90]
    python -I map/_tools/map_check.py --selftest

When installed under `map/_tools/`, MAP_DIR and --root default to the enclosing map/ and
repository root automatically, so running from inside `map/` also works.

Checks every object card (*.md with frontmatter `type: object`, skipping templates under
assets/templates/ and generated _index.md / check.md):
  1. Fails (exit 1) if no object cards are found (empty map never silently passes).
  2. Card's own `path:` (or legacy `entity:` with `--allow-legacy`) exists under REPO_ROOT.
  3. Card's `anchor:` resolves (>= 1 match) inside `path:` using `rg` (or Python fallback
     excluding node_modules, dist, build, .git, and lockfiles).
  4. Multiple cards may share one source file (e.g. two classes in one file); cards are
     keyed by card file path, never overwritten by source path.
  5. Every `depends_on:` entry resolves to a real file AND has at least one object card.
     Reverse `hits` are computed dynamically by `impact.py` — never duplicated in frontmatter.
  6. `last_verified:` older than `--stale-days` (default 90) emits a warning (not a fail).
  7. Unresolvable `test_path:` emits a warning (not a fail).
  8. Legacy cards (`entity:`, prose `## Depends on`, or prose `**Hits:**` / `**Does not hit:**`)
     FAIL by default until migrated to frontmatter. Pass `--allow-legacy` to downgrade legacy
     findings to warnings (`--strict` is retained as a backwards-compatible no-op alias).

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

SCRIPT_DIR = Path(__file__).resolve().parent
EXCLUDE_DIRS = {".git", "node_modules", "dist", "build", "__pycache__", ".venv", "venv"}
EXCLUDE_FILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "Cargo.lock", "poetry.lock"}
SKIP_NAMES = {"_index.md", "index.md", "check.md", "CONTEXT.md", "AGENTS.md", "CLAUDE.md", "GEMINI.md"}
LEGACY_EMPTY_VALUES = {"none", "n/a", "na", "-", "—", "nothing", "tbd"}
LEGACY_IGNORE_TOKENS = {"e.g.", "i.e.", "etc."}
LEGACY_FIELD_RE = re.compile(
    r"^(\s*)[-*]\s+"
    r"(?:"
    r"\*\*(?P<l1>indirect\s+hits|does\s+not\s+hit|hits)(?:\s*\([^)]*\))?:\*\*"
    r"|\*\*(?P<l2>indirect\s+hits|does\s+not\s+hit|hits)(?:\s*\([^)]*\))?\*\*\s*:"
    r"|(?P<l3>indirect\s+hits|does\s+not\s+hit|hits)(?:\s*\([^)]*\))?\s*:"
    r")\s*(?P<val>.*)$",
    re.I,
)
FILE_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_./-])"
    r"([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+|[A-Za-z0-9_-]+\.[A-Za-z][A-Za-z0-9]{0,7})"
    r"(?::\d+)?"
    r"(?![A-Za-z0-9_./-])"
)

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def default_paths():
    """Infer (map_dir, repo_root) when installed under `<repo>/map/_tools/`."""
    if SCRIPT_DIR.name == "_tools":
        map_dir = SCRIPT_DIR.parent
        repo_root = map_dir.parent
        return map_dir, repo_root
    return Path("map"), Path(".")


def strip_yaml_comment(raw: str) -> str:
    """Strip trailing unquoted `# ...` comment from a YAML value expression."""
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(raw):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or raw[idx - 1].isspace():
                return raw[:idx].strip()
    return raw.strip()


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
        key = m.group(1)
        rest = strip_yaml_comment(m.group(2))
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
                    item_raw = strip_yaml_comment(sm.group(1))
                    item_val = strip_quotes(item_raw)
                    if item_val:
                        items.append(item_val)
                    j += 1
                elif sub.strip() == "" or sub.strip().startswith("#"):
                    j += 1
                else:
                    break
            data[key] = items if items else ""
            i = j
        else:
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
    in_fence = False
    for line in body.splitlines():
        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        hm = re.match(r"^##\s+(.+)$", line.strip())
        if hm:
            section = "depends" if "depends on" in hm.group(1).lower() else None
            continue
        if section == "depends":
            for path in re.findall(r"`([^`\s]+)`", line):
                if "/" in path or "." in path:
                    depends.append(path)
    return depends


def _is_placeholder_or_empty(val: str) -> bool:
    s = val.strip()
    if not s:
        return True
    if s.startswith("{") and s.endswith("}"):
        return True
    return s.lower() in LEGACY_EMPTY_VALUES


def _split_legacy_clauses(text: str):
    """Split on top-level `,` or `;` while respecting backticks, brackets, and parentheses."""
    clauses = []
    buf = []
    in_tick = False
    paren_depth = 0
    bracket_depth = 0
    for ch in text:
        if ch == "`":
            in_tick = not in_tick
            buf.append(ch)
        elif not in_tick and ch == "(":
            paren_depth += 1
            buf.append(ch)
        elif not in_tick and ch == ")" and paren_depth > 0:
            paren_depth -= 1
            buf.append(ch)
        elif not in_tick and ch == "[":
            bracket_depth += 1
            buf.append(ch)
        elif not in_tick and ch == "]" and bracket_depth > 0:
            bracket_depth -= 1
            buf.append(ch)
        elif not in_tick and paren_depth == 0 and bracket_depth == 0 and ch in ",;":
            part = "".join(buf).strip()
            if part:
                clauses.append(part)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        clauses.append(tail)
    return clauses


def _extract_legacy_items(raw_val: str, card_path: Path = None, card_targets_by_path: dict = None):
    """Return `(targets, prose_extras)` from comma/semicolon clauses on a legacy prose line."""
    text = raw_val.strip()
    if _is_placeholder_or_empty(text):
        return [], []

    targets = []
    prose_extras = []
    seen_targets = set()
    seen_prose = set()

    def add_target(item: str):
        item = item.strip()
        if not item or _is_placeholder_or_empty(item):
            return
        if item not in seen_targets:
            seen_targets.add(item)
            targets.append(item)

    def add_prose(item: str):
        item = item.strip()
        if not item or _is_placeholder_or_empty(item):
            return
        if item not in seen_prose:
            seen_prose.add(item)
            prose_extras.append(item)

    for clause in _split_legacy_clauses(text):
        if _is_placeholder_or_empty(clause):
            continue
        clause_targets = []

        # 1. Markdown links [label](target) — resolve card links to their path/entity when possible
        rem = clause
        for lm in re.finditer(r"\[[^\]]*\]\((<[^>]+>|[^)\s]+)\)", clause):
            target = lm.group(1).strip("<>")
            if target.startswith(("http://", "https://", "#")):
                continue
            target_no_frag = target.split("#", 1)[0]
            if not target_no_frag:
                continue
            resolved_target = target_no_frag
            if card_path is not None and card_targets_by_path:
                try:
                    cand = (card_path.parent / target_no_frag).resolve()
                    if cand in card_targets_by_path:
                        resolved_target = card_targets_by_path[cand]
                except OSError:
                    pass
            clause_targets.append(resolved_target)
            rem = rem.replace(lm.group(0), " ")

        # 2. Backticked tokens (`order.py`, `src/order.py:42`)
        for bm in re.finditer(r"`([^`]+)`", rem):
            tok = bm.group(1).strip()
            tok = re.sub(r":\d+$", "", tok)
            if tok and not _is_placeholder_or_empty(tok):
                clause_targets.append(tok)
            rem = rem.replace(bm.group(0), " ")

        # 3. File-like tokens (e.g. order.py, src/billing.ts) from remaining text
        for fm_tok in FILE_TOKEN_RE.finditer(rem):
            tok = fm_tok.group(1)
            if tok.lower() in LEGACY_IGNORE_TOKENS:
                continue
            clause_targets.append(tok)

        if clause_targets:
            for t in clause_targets:
                add_target(t)
        else:
            add_prose(clause)

    return targets, prose_extras


def parse_legacy_impact(body: str, card_path: Path = None, card_targets_by_path: dict = None):
    """Parse original-format `**Hits:**`, `**Indirect hits:**`, and `**Does not hit:**` prose."""
    result = {"hits": [], "indirect_hits": [], "does_not_hit": [], "has_legacy_section": False}
    seen = {k: set() for k in ("hits", "indirect_hits", "does_not_hit")}

    def add_all(field: str, vals):
        for v in vals:
            if v not in seen[field]:
                seen[field].add(v)
                result[field].append(v)

    def add_extracted(field: str, raw_val: str):
        targets, prose_extras = _extract_legacy_items(raw_val, card_path, card_targets_by_path)
        add_all(field, targets)
        if prose_extras:
            prose_dest = "indirect_hits" if field == "hits" else field
            add_all(prose_dest, prose_extras)

    in_fence = False
    section_field = None
    active_field = None
    field_indent = -1

    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue

        hm = re.match(r"^##\s+(.+)$", stripped)
        if hm:
            heading = hm.group(1).strip().lower()
            active_field = None
            field_indent = -1
            if "does not hit" in heading:
                section_field = "does_not_hit"
            elif "indirect hits" in heading:
                section_field = "indirect_hits"
            elif heading == "hits" or heading.startswith("hits "):
                section_field = "hits"
            else:
                section_field = None
            continue

        lm = LEGACY_FIELD_RE.match(line)
        if lm:
            label = (lm.group("l1") or lm.group("l2") or lm.group("l3") or "").lower()
            if "indirect" in label:
                active_field = "indirect_hits"
            elif "does not hit" in label:
                active_field = "does_not_hit"
            else:
                active_field = "hits"
            field_indent = len(lm.group(1))
            add_extracted(active_field, lm.group("val"))
            continue

        sub_m = re.match(r"^(\s*)[-*]\s+(.*)$", line)
        if sub_m:
            indent = len(sub_m.group(1))
            if active_field is not None and indent > field_indent:
                add_extracted(active_field, sub_m.group(2))
                continue
            if section_field is not None:
                add_extracted(section_field, sub_m.group(2))
                continue
            active_field = None
            field_indent = -1
        elif stripped and not line.startswith((" ", "\t")):
            active_field = None
            field_indent = -1

    result["has_legacy_section"] = bool(
        result["hits"] or result["indirect_hits"] or result["does_not_hit"]
    )
    return result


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


def check_map(
    map_dir: Path,
    repo_root: Path,
    allow_legacy: bool = False,
    strict: bool = False,
    stale_days: int = 90,
    write_check: bool = True,
):
    errors = []
    warnings = []
    fail_on_legacy = not allow_legacy
    cards = find_cards(map_dir)
    if not cards:
        errors.append(f"No object cards found under {map_dir}")

    today = dt.date.today()
    # Map target_path -> list of card rel paths (allows multiple cards per source file)
    cards_by_target = {}
    card_targets_by_path = {}
    for card_path, fm, _ in cards:
        t, _ = resolve_card_target(fm)
        if t:
            card_targets_by_path[card_path.resolve()] = t

    parsed = []

    for card_path, fm, body in cards:
        rel_card = str(card_path.relative_to(map_dir)) if is_within_root(card_path, map_dir) else str(card_path)
        target_rel, is_legacy_entity = resolve_card_target(fm)
        if not target_rel:
            errors.append(f"{rel_card}: missing frontmatter `path:` (or legacy `entity:`)")
            continue

        if is_legacy_entity:
            msg = f"{rel_card}: uses legacy `entity:` field — migrate to `path:` (or pass --allow-legacy)"
            if fail_on_legacy:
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
                msg = f"{rel_card}: legacy prose `## Depends on` detected — migrate to frontmatter (or pass --allow-legacy)"
                if fail_on_legacy:
                    errors.append(msg)
                else:
                    warnings.append(msg)
                depends = leg_dep
            else:
                depends = []

        leg_imp = parse_legacy_impact(body, card_path=card_path, card_targets_by_path=card_targets_by_path)
        if leg_imp["has_legacy_section"]:
            msg = (
                f"{rel_card}: legacy prose `Hits:` / `Does not hit:` detected — "
                f"migrate to frontmatter (`depends_on` on callers, `indirect_hits`, `does_not_hit`)"
            )
            if fail_on_legacy:
                errors.append(msg)
            else:
                warnings.append(msg)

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
        (root / "map" / "_tools").mkdir(parents=True)
        shutil.copy2(Path(__file__).resolve(), root / "map" / "_tools" / "map_check.py")

        # 1. Empty map must FAIL
        errs0, _ = check_map(root / "map", root, write_check=True)
        assert errs0, "Expected empty map to fail"

        # 2. Two classes in ONE file + consumers with inline/multiline comments on depends_on
        (root / "src" / "shared.py").write_text("class Alpha:\n    pass\n\nclass Beta:\n    pass\n", encoding="utf-8")
        (root / "src" / "consumer.py").write_text("def run():\n    pass\n", encoding="utf-8")
        (root / "src" / "multi.py").write_text("def multi():\n    pass\n", encoding="utf-8")

        (root / "map" / "objects" / "alpha.md").write_text(
            '---\ntype: object\npath: src/shared.py\nanchor: "class Alpha:"\n'
            'public: true\ndepends_on: [] # single source of truth\ndoes_not_hit: [] # none\nlast_verified: 2026-12-31\n---\n\n# Alpha\n',
            encoding="utf-8",
        )
        (root / "map" / "objects" / "beta.md").write_text(
            '---\ntype: object\npath: src/shared.py\nanchor: "class Beta:"\n'
            'public: false\ndepends_on: []\ndoes_not_hit: []\nlast_verified: 2026-12-31\n---\n\n# Beta\n',
            encoding="utf-8",
        )
        (root / "map" / "objects" / "consumer.md").write_text(
            '---\ntype: object\npath: src/consumer.py\nanchor: "def run("\n'
            'public: true\ndepends_on: [src/shared.py] # inline comment\ndoes_not_hit: []\nlast_verified: 2026-12-31\n---\n\n# Consumer\n',
            encoding="utf-8",
        )
        (root / "map" / "objects" / "multi.md").write_text(
            '---\r\ntype: object\r\npath: src/multi.py\r\nanchor: "def multi("\r\n'
            'public: false\r\ndepends_on: # comment above multiline list\r\n  - src/shared.py # item comment\r\n'
            'does_not_hit: []\r\nlast_verified: 2026-12-31\r\n---\r\n\r\n# Multi\r\n',
            encoding="utf-8",
        )
        errs1, _ = check_map(root / "map", root, write_check=True)
        assert not errs1, f"Expected valid multi-card map to pass, got: {errs1}"

        # Verify real map/_tools/ layout from repo root AND from inside map/
        r_root = subprocess.run(
            [sys.executable, "-I", "map/_tools/map_check.py"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert r_root.returncode == 0, f"Expected map/_tools/map_check.py from repo root to pass: {r_root.stdout} {r_root.stderr}"
        r_map = subprocess.run(
            [sys.executable, "-I", "_tools/map_check.py"],
            cwd=root / "map",
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert r_map.returncode == 0, f"Expected _tools/map_check.py from map/ to pass: {r_map.stdout} {r_map.stderr}"

        # 3. Original-format legacy card must FAIL by default, PASS with warnings under --allow-legacy
        (root / "src" / "pay.py").write_text("def charge():\n    pass\n", encoding="utf-8")
        (root / "map" / "objects" / "pay.md").write_text(
            "---\ntype: object\ncluster: billing\nuniverse: live\nstatus: verified\nentity: src/pay.py\n---\n\n"
            "# Pay\n\n## If you change this\n\n- **Hits:** `src/consumer.py`\n- **Does not hit:** `src/multi.py`\n",
            encoding="utf-8",
        )
        errs_leg, _ = check_map(root / "map", root, allow_legacy=False, write_check=True)
        assert len(errs_leg) >= 2, f"Expected legacy entity + Hits errors by default, got: {errs_leg}"
        errs_allow, warns_allow = check_map(root / "map", root, allow_legacy=True, write_check=True)
        assert not errs_allow and len(warns_allow) >= 2, f"Expected --allow-legacy to pass with warnings, got errs={errs_allow}, warns={warns_allow}"
        (root / "map" / "objects" / "pay.md").unlink()

        # 4. Unresolvable anchor + missing depends_on must FAIL
        (root / "map" / "objects" / "beta.md").write_text(
            '---\ntype: object\npath: src/shared.py\nanchor: "class Missing:"\n'
            'public: false\ndepends_on: [src/nope.py]\nlast_verified: 2026-12-31\n---\n\n# Beta\n',
            encoding="utf-8",
        )
        errs2, _ = check_map(root / "map", root, write_check=True)
        assert len(errs2) >= 2, f"Expected anchor + missing depends_on errors, got: {errs2}"

    print("selftest: PASS (empty=fail, multi-card+comments=pass, map/_tools=pass, legacy=fail/allow, broken=fail)")
    return 0


def main():
    default_map, default_root = default_paths()
    parser = argparse.ArgumentParser(description="Validate system-map object cards.")
    parser.add_argument("map_dir", nargs="?", default=str(default_map), help=f"Path to map directory (default: {default_map})")
    parser.add_argument("--root", default=str(default_root), help=f"Repository root for resolving card paths (default: {default_root})")
    parser.add_argument(
        "--allow-legacy",
        action="store_true",
        help="Warn instead of failing on legacy entity:/prose Hits cards",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Deprecated no-op alias (failing on legacy cards is now the default)",
    )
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

    errors, warnings = check_map(
        map_dir,
        repo_root,
        allow_legacy=args.allow_legacy,
        strict=args.strict,
        stale_days=args.stale_days,
    )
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
