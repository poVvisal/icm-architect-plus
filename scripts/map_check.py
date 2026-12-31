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
  3. Card's `anchor:` resolves (>= 1 match) inside `path:` with comments stripped
     (so commented-out symbols never falsely satisfy an anchor check).
  4. Multiple cards may share one source file (e.g. two classes in one file); cards are
     keyed by card file path, never overwritten by source path.
  5. Every `depends_on:` entry resolves to a real file (error if missing); depending on an
     existing uncarded file (e.g. a DTO or helper) emits a warning, not a failure.
  6. Static imports in supported source files (.py, .js/.ts, .rs, .c/.cpp) that resolve to
     another carded file MUST appear in `depends_on:` (fails if omitted, preventing false
     `direct: 0` results). JS/TS resolves the nearest `tsconfig.json` / `jsconfig.json`
     (following `extends` chains) and ancestor `package.json` files; unsupported file
     extensions and unresolvable import styles (unresolved non-relative JS/TS imports not
     declared in `package.json`, dynamic `import()`/`require()`, Python `importlib`/
     `__import__` or syntax-error fallback, Rust `use super::`/`self::`) emit per-card
     warnings plus a one-line `unverified:` summary in stdout and `check.md`. Pass `--strict`
     to fail (exit 1) on any card with unverifiable imports.
  7. `last_verified:` older than `--stale-days` (default 90) and unresolvable `test_path:`
     emit warnings (not failures).
  8. Legacy cards (`entity:`, prose `## Depends on`, or prose `**Hits:**` / `**Does not hit:**`)
     FAIL by default until migrated to frontmatter. Pass `--allow-legacy` to downgrade legacy
     findings to warnings.
     Qualified prose lines (e.g. `` `refund.py` unless the currency changes ``) never lose their
     caveat: file targets stay direct hits and the raw line is preserved in `indirect_hits` /
     `does_not_hit`.

Writes `check.md` beside the map directory (`pass` or `fail: <reason>`).
Exit codes: 0 pass (including warnings), 1 fail, 2 usage/config error.
Standard library only.
"""
import argparse
import ast
import datetime as dt
import json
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
IMPORT_CHECK_EXTS = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".rs", ".c", ".h", ".cpp", ".hpp"}
JS_EXTS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")
JS_IMPORT_RE = re.compile(
    r"""(?:import|export)\s+(?:[^'"]*?\s+from\s+)?['"]([^'"]+)['"]|"""
    r"""(?:require|import)\s*\(\s*['"]([^'"]+)['"]\s*\)"""
)
JS_DYNAMIC_IMPORT_RE = re.compile(
    r"""(?<![.\w])(?:require|import)\s*\(\s*(?!['"\s]*\))(?!['"])"""
)
RUST_REL_USE_RE = re.compile(r"\buse\s+(?:super|self)::")
HASH_COMMENT_EXTS = {".py", ".sh", ".bash", ".zsh", ".rb", ".pl", ".r", ".yaml", ".yml", ".toml"}
SLASH_COMMENT_EXTS = {
    ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".rs", ".c", ".h", ".cpp", ".hpp",
    ".go", ".java", ".kt", ".cs", ".swift", ".php", ".css", ".scss",
}
HTML_COMMENT_EXTS = {".md", ".html", ".htm", ".xml", ".svg", ".vue", ".svelte"}
NODE_BUILTINS = {
    "assert", "async_hooks", "buffer", "child_process", "cluster", "console", "constants",
    "crypto", "dgram", "diagnostics_channel", "dns", "domain", "events", "fs", "http",
    "http2", "https", "inspector", "module", "net", "os", "path", "perf_hooks", "process",
    "punycode", "querystring", "readline", "repl", "stream", "string_decoder", "sys",
    "test", "timers", "tls", "trace_events", "tty", "url", "util", "v8", "vm", "wasi",
    "worker_threads", "zlib",
}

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


def _extract_legacy_items(raw_val: str, card_path: Path = None, card_targets_by_path: dict = None):
    """Extract targets from a legacy prose line (links, backticks, file paths, or fallback prose).

    Returns (items, has_extra_text). `has_extra_text` is True when the line says more than the
    targets found in it, so the caller can keep the original wording.
    """
    text = raw_val.strip()
    if _is_placeholder_or_empty(text):
        return [], False

    items = []
    seen = set()

    def add(item: str):
        item = item.strip()
        if not item or _is_placeholder_or_empty(item):
            return
        if item not in seen:
            seen.add(item)
            items.append(item)

    # 1. Markdown links [label](target) — resolve card links to their path/entity when possible
    rem = text
    for lm in re.finditer(r"\[[^\]]*\]\((<[^>]+>|[^)\s]+)\)", text):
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
        add(resolved_target)
        rem = rem.replace(lm.group(0), " ")

    # 2. Backticked tokens (`order.py`, `src/order.py:42`)
    for bm in re.finditer(r"`([^`]+)`", rem):
        tok = bm.group(1).strip()
        tok = re.sub(r":\d+$", "", tok)
        add(tok)
        rem = rem.replace(bm.group(0), " ")

    # 3. File-like tokens (e.g. order.py, src/billing.ts) from remaining text
    for fm_tok in FILE_TOKEN_RE.finditer(rem):
        tok = fm_tok.group(1)
        if tok.lower() in LEGACY_IGNORE_TOKENS:
            continue
        add(tok)

    # 4. Fallback to trimmed prose so non-file hits/decoys are never silently dropped
    if not items:
        parts = [p.strip() for p in re.split(r"\s*[;,]\s*", text) if p.strip()]
        for part in parts:
            add(part)
        return items, False

    leftover = FILE_TOKEN_RE.sub(" ", rem)
    leftover = re.sub(r":\d+|\b(?:and|or|plus|also)\b", " ", leftover, flags=re.I)
    return items, bool(re.search(r"\w", leftover))


def parse_legacy_impact(body: str, card_path: Path = None, card_targets_by_path: dict = None):
    """Parse original-format `**Hits:**`, `**Indirect hits:**`, and `**Does not hit:**` prose."""
    result = {"hits": [], "indirect_hits": [], "does_not_hit": [], "has_legacy_section": False}
    seen = {k: set() for k in ("hits", "indirect_hits", "does_not_hit")}

    def add_all(field: str, vals):
        for v in vals:
            if v not in seen[field]:
                seen[field].add(v)
                result[field].append(v)

    def add_line(field: str, raw: str):
        items, has_extra = _extract_legacy_items(raw, card_path, card_targets_by_path)
        if not has_extra:
            add_all(field, items)
        elif field == "hits":
            # Files stay direct hits; the full line is kept so nothing else it says is lost.
            add_all("hits", items)
            add_all("indirect_hits", [raw.strip()])
        else:
            add_all(field, [raw.strip()])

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
            val = lm.group("val")
            add_line(active_field, val)
            continue

        sub_m = re.match(r"^(\s*)[-*]\s+(.*)$", line)
        if sub_m:
            indent = len(sub_m.group(1))
            if active_field is not None and indent > field_indent:
                add_line(active_field, sub_m.group(2))
                continue
            if section_field is not None:
                add_line(section_field, sub_m.group(2))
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


def strip_comments(content: str, ext: str) -> str:
    """Strip comments while preserving string literals and newlines for comment-safe anchor matching."""
    ext = ext.lower()
    if ext in HTML_COMMENT_EXTS:
        return re.sub(r"<!--.*?-->", "", content, flags=re.S)
    if ext not in SLASH_COMMENT_EXTS and ext not in HASH_COMMENT_EXTS:
        return content

    out = []
    n = len(content)
    i = 0
    if ext in SLASH_COMMENT_EXTS:
        quote = None
        while i < n:
            ch = content[i]
            if quote:
                out.append(ch)
                if ch == "\\" and i + 1 < n:
                    out.append(content[i + 1])
                    i += 2
                    continue
                if ch == quote:
                    quote = None
                i += 1
            else:
                if ch in ('"', "'", "`"):
                    quote = ch
                    out.append(ch)
                    i += 1
                elif ch == "/" and i + 1 < n and content[i + 1] == "/":
                    i += 2
                    while i < n and content[i] != "\n":
                        i += 1
                elif ch == "/" and i + 1 < n and content[i + 1] == "*":
                    i += 2
                    while i + 1 < n and not (content[i] == "*" and content[i + 1] == "/"):
                        if content[i] == "\n":
                            out.append("\n")
                        i += 1
                    i = min(n, i + 2)
                else:
                    out.append(ch)
                    i += 1
        return "".join(out)

    # HASH_COMMENT_EXTS
    quote = None
    triple = False
    while i < n:
        ch = content[i]
        if quote:
            if triple:
                if content[i : i + 3] == quote * 3:
                    out.append(quote * 3)
                    quote = None
                    triple = False
                    i += 3
                    continue
                out.append(ch)
                if ch == "\\" and i + 1 < n:
                    out.append(content[i + 1])
                    i += 2
                    continue
                i += 1
            else:
                out.append(ch)
                if ch == "\\" and i + 1 < n:
                    out.append(content[i + 1])
                    i += 2
                    continue
                if ch == quote or ch == "\n":
                    quote = None
                i += 1
        else:
            if ch in ('"', "'"):
                if content[i : i + 3] == ch * 3:
                    quote = ch
                    triple = True
                    out.append(ch * 3)
                    i += 3
                else:
                    quote = ch
                    triple = False
                    out.append(ch)
                    i += 1
            elif ch == "#":
                while i < n and content[i] != "\n":
                    i += 1
            else:
                out.append(ch)
                i += 1
    return "".join(out)


def _parse_jsonc(text: str):
    cleaned = strip_comments(text, ".js")
    cleaned = re.sub(r",\s*([}\]])", r"\1", cleaned)
    return json.loads(cleaned)


def _find_nearest_file(start_dir: Path, names, stop_dir: Path):
    """Walk from `start_dir` up to `stop_dir` (inclusive) and return the first matching file."""
    cur = start_dir.resolve()
    stop = stop_dir.resolve()
    while True:
        for name in names:
            cand = cur / name
            if cand.is_file():
                return cand
        if cur == stop or cur.parent == cur:
            break
        cur = cur.parent
    return None


def _resolve_extends_path(raw_ext: str, cfg_dir: Path, root_res: Path):
    if not isinstance(raw_ext, str) or not raw_ext.strip():
        return None
    base = cfg_dir / raw_ext.strip()
    candidates = [base]
    if base.suffix.lower() != ".json":
        candidates.append(Path(str(base) + ".json"))
    candidates.append(base / "tsconfig.json")
    for cand in candidates:
        try:
            res = cand.resolve()
            res.relative_to(root_res)
        except (OSError, ValueError):
            continue
        if res.is_file():
            return res
    return None


def _load_tsconfig_chain(cfg_path: Path, root_res: Path, visited=None):
    """Return `(base_dir, paths_map)` where `paths_map[pattern] = (anchor_dir, [targets])`."""
    if visited is None:
        visited = set()
    try:
        res = cfg_path.resolve()
        res.relative_to(root_res)
    except (OSError, ValueError):
        return None, {}
    if res in visited or not res.is_file():
        return None, {}
    visited.add(res)

    try:
        cfg = _parse_jsonc(res.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        return None, {}
    if not isinstance(cfg, dict):
        return None, {}

    merged_base_dir = None
    merged_paths = {}

    extends = cfg.get("extends")
    ext_list = [extends] if isinstance(extends, str) else (extends if isinstance(extends, list) else [])
    for ext_spec in ext_list:
        parent_cfg = _resolve_extends_path(ext_spec, res.parent, root_res)
        if parent_cfg is not None:
            p_base, p_paths = _load_tsconfig_chain(parent_cfg, root_res, visited)
            if p_base is not None:
                merged_base_dir = p_base
            merged_paths.update(p_paths)

    comp = cfg.get("compilerOptions")
    if isinstance(comp, dict):
        bu = comp.get("baseUrl")
        own_base_dir = None
        if isinstance(bu, str) and bu.strip():
            own_base_dir = (res.parent / bu.strip()).resolve()
            merged_base_dir = own_base_dir
        pm = comp.get("paths")
        if isinstance(pm, dict):
            anchor_dirs = [own_base_dir] if own_base_dir is not None else [res.parent]
            if own_base_dir is None and merged_base_dir is not None and merged_base_dir not in anchor_dirs:
                anchor_dirs.append(merged_base_dir)
            for pat, targets in pm.items():
                if isinstance(pat, str) and isinstance(targets, list):
                    clean_targets = [t for t in targets if isinstance(t, str) and t.strip()]
                    if clean_targets:
                        merged_paths[pat] = (anchor_dirs, clean_targets)

    return merged_base_dir, merged_paths


def load_js_project_config(repo_root: Path, file_dir: Path = None):
    """Load `(base_dir, paths_map, declared_pkgs, has_pkg_json)` for `file_dir` (nearest tsconfig + ancestor package.json)."""
    root_res = repo_root.resolve()
    start_dir = file_dir.resolve() if file_dir is not None else root_res
    if not is_within_root(start_dir, root_res):
        start_dir = root_res

    cfg_path = _find_nearest_file(start_dir, ("tsconfig.json", "jsconfig.json"), root_res)
    if cfg_path is not None:
        base_dir, paths_map = _load_tsconfig_chain(cfg_path, root_res)
    else:
        base_dir, paths_map = None, {}

    declared_pkgs = set()
    has_pkg_json = False
    cur = start_dir
    while True:
        pkg_path = cur / "package.json"
        if pkg_path.is_file():
            try:
                pkg = json.loads(pkg_path.read_text(encoding="utf-8", errors="ignore"))
                if isinstance(pkg, dict):
                    has_pkg_json = True
                    for section in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
                        deps = pkg.get(section)
                        if isinstance(deps, dict):
                            declared_pkgs.update(deps.keys())
            except Exception:
                pass
        if cur == root_res or cur.parent == cur:
            break
        cur = cur.parent

    return base_dir, paths_map, declared_pkgs, has_pkg_json


def _resolve_tsconfig_candidates(spec: str, paths_map: dict):
    cands = []
    matched_pattern = False
    for pat, (anchor_dirs, targets) in paths_map.items():
        if "*" in pat:
            prefix, suffix = pat.split("*", 1)
            if spec.startswith(prefix) and spec.endswith(suffix) and len(spec) >= len(prefix) + len(suffix):
                matched_pattern = True
                wild = spec[len(prefix) : len(spec) - len(suffix) if suffix else len(spec)]
                for anchor_dir in anchor_dirs:
                    for t in targets:
                        cands.append(anchor_dir / t.replace("*", wild, 1))
        elif spec == pat:
            matched_pattern = True
            for anchor_dir in anchor_dirs:
                for t in targets:
                    cands.append(anchor_dir / t)
    return cands, matched_pattern


def _js_pkg_name(spec: str) -> str:
    if spec.startswith("@"):
        parts = spec.split("/")
        return "/".join(parts[:2]) if len(parts) >= 2 else spec
    return spec.split("/", 1)[0]


def inspect_imported_card_targets(
    target_abs: Path,
    target_rel: str,
    repo_root: Path,
    known_targets: set,
    js_config=None,
):
    """Return `(sorted_imported_targets, checked_bool, unverified_reasons)` for static imports."""
    if not target_abs.is_file():
        return [], False, []

    ext = target_abs.suffix.lower()
    if ext not in IMPORT_CHECK_EXTS:
        reason = f"unsupported extension '{ext}'" if ext else "no file extension"
        return [], False, [reason]

    root_res = repo_root.resolve()
    norm_to_key = {k.replace("\\", "/"): k for k in known_targets}
    norm_self = target_rel.replace("\\", "/")
    found = set()
    unverified = []

    def note_unverified(reason: str):
        if reason not in unverified:
            unverified.append(reason)

    def try_file(cand: Path):
        try:
            res = cand.resolve()
            rel = res.relative_to(root_res).as_posix()
        except (OSError, ValueError):
            return
        if rel != norm_self and rel in norm_to_key:
            found.add(norm_to_key[rel])

    try:
        source = target_abs.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return [], False, ["unreadable source file"]

    if ext == ".py":
        search_bases = [root_res, target_abs.parent.resolve()]
        src_dir = root_res / "src"
        if src_dir.is_dir():
            search_bases.append(src_dir.resolve())
        rel_parts = Path(norm_self).parts
        if len(rel_parts) > 1:
            top_dir = root_res / rel_parts[0]
            if top_dir.is_dir():
                search_bases.append(top_dir.resolve())
        # Deduplicate bases preserving order
        bases = list(dict.fromkeys(search_bases))

        def try_py_mod(base: Path, mod_parts):
            if not mod_parts:
                return
            p = base.joinpath(*mod_parts)
            try_file(p.with_suffix(".py"))
            try_file(p / "__init__.py")

        try:
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        parts = [x for x in alias.name.split(".") if x]
                        for b in bases:
                            try_py_mod(b, parts)
                elif isinstance(node, ast.ImportFrom):
                    mod_parts = [x for x in (node.module or "").split(".") if x]
                    if node.level and node.level > 0:
                        rel_base = target_abs.parent.resolve()
                        for _ in range(node.level - 1):
                            rel_base = rel_base.parent
                        cand_bases = [rel_base]
                    else:
                        cand_bases = bases
                    for b in cand_bases:
                        if mod_parts:
                            try_py_mod(b, mod_parts)
                        for alias in node.names:
                            if alias.name != "*":
                                try_py_mod(b, mod_parts + [alias.name])
                elif isinstance(node, ast.Call):
                    fn = node.func
                    if (isinstance(fn, ast.Name) and fn.id == "__import__") or (
                        isinstance(fn, ast.Attribute) and fn.attr == "import_module"
                    ):
                        note_unverified("dynamic import (importlib/__import__)")
        except SyntaxError:
            note_unverified("Python syntax error (regex import fallback)")
            for m in re.finditer(r"^\s*(?:from\s+([A-Za-z0-9_.]+)\s+import|import\s+([A-Za-z0-9_.]+))", source, re.M):
                raw = (m.group(1) or m.group(2) or "").lstrip(".")
                parts = [x for x in raw.split(".") if x]
                for b in bases:
                    try_py_mod(b, parts)

    elif ext in JS_EXTS:
        # Strip block and line comments before scanning imports
        cleaned = strip_comments(source, ext)
        base_dir, paths_map, declared_pkgs, has_pkg_json = (
            js_config if js_config is not None else load_js_project_config(repo_root, target_abs.parent)
        )

        def expand_js_specs(sp: str):
            out = [sp]
            for j_ext in (".js", ".jsx", ".mjs", ".cjs"):
                if sp.endswith(j_ext):
                    stem = sp[: -len(j_ext)]
                    out.extend([stem + ".ts", stem + ".tsx"])
            return out

        def try_js_candidate(p: Path) -> bool:
            resolved_any = False
            variants = [p]
            for e in JS_EXTS:
                variants.append(Path(str(p) + e))
                variants.append(p / f"index{e}")
            for cand in variants:
                try:
                    res = cand.resolve()
                    res.relative_to(root_res)
                except (OSError, ValueError):
                    continue
                if res.is_file():
                    resolved_any = True
                    try_file(res)
            return resolved_any

        unresolved_nonrel = []
        for m in JS_IMPORT_RE.finditer(cleaned):
            spec = m.group(1) or m.group(2) or ""
            if not spec:
                continue
            if spec.startswith("."):
                for sp in expand_js_specs(spec):
                    try_js_candidate(target_abs.parent / sp)
                continue

            # Non-relative import: try tsconfig/jsconfig paths, baseUrl, repo root, and src/
            resolved_local = False
            matched_alias = False
            if paths_map:
                ts_cands, matched_alias = _resolve_tsconfig_candidates(spec, paths_map)
                for cand in ts_cands:
                    for sp in expand_js_specs(str(cand)):
                        if try_js_candidate(Path(sp)):
                            resolved_local = True

            if not resolved_local:
                search_bases = []
                if base_dir is not None:
                    search_bases.append(base_dir)
                search_bases.extend([root_res, root_res / "src"])
                for b in list(dict.fromkeys(search_bases)):
                    for sp in expand_js_specs(spec):
                        if try_js_candidate(b / sp):
                            resolved_local = True

            if resolved_local:
                continue

            if spec.startswith("node:") or _js_pkg_name(spec) in NODE_BUILTINS:
                continue

            pkg_name = _js_pkg_name(spec)
            if has_pkg_json:
                if pkg_name not in declared_pkgs and spec not in unresolved_nonrel:
                    unresolved_nonrel.append(spec)
            elif (matched_alias or spec.startswith(("@/", "~/"))) and spec not in unresolved_nonrel:
                unresolved_nonrel.append(spec)

        if unresolved_nonrel:
            sample = ", ".join(unresolved_nonrel[:2])
            suffix = ", ..." if len(unresolved_nonrel) > 2 else ""
            note_unverified(f"unresolved non-relative JS/TS import ({sample}{suffix})")
        if JS_DYNAMIC_IMPORT_RE.search(cleaned):
            note_unverified("dynamic import()/require()")

    elif ext == ".rs":
        cleaned = re.sub(r"/\*.*?\*/", " ", source, flags=re.S)
        cleaned = re.sub(r"//[^\n]*", "", cleaned)
        for m in re.finditer(r"\bmod\s+([A-Za-z0-9_]+)\s*;", cleaned):
            name = m.group(1)
            try_file(target_abs.parent / f"{name}.rs")
            try_file(target_abs.parent / name / "mod.rs")
        for m in re.finditer(r"\buse\s+crate::([A-Za-z0-9_:]+)", cleaned):
            parts = [x for x in m.group(1).split("::") if x]
            for end in range(len(parts), 0, -1):
                p = (root_res / "src").joinpath(*parts[:end])
                try_file(p.with_suffix(".rs"))
                try_file(p / "mod.rs")
        if RUST_REL_USE_RE.search(cleaned):
            note_unverified("Rust relative use (super::/self::)")

    elif ext in {".c", ".h", ".cpp", ".hpp"}:
        for m in re.finditer(r'^\s*#include\s+"([^"]+)"', source, re.M):
            inc = m.group(1)
            try_file(target_abs.parent / inc)
            try_file(root_res / inc)

    return sorted(found), True, unverified


def find_imported_card_targets(target_abs: Path, target_rel: str, repo_root: Path, known_targets: set):
    """Return `(sorted_imported_targets, checked_bool)` for static imports matching carded files."""
    found, checked, _ = inspect_imported_card_targets(target_abs, target_rel, repo_root, known_targets)
    return found, checked


def anchor_matches_in_file(anchor: str, target_file: Path) -> bool:
    if not anchor:
        return False
    if target_file.name in EXCLUDE_FILES or any(p in EXCLUDE_DIRS for p in target_file.parts):
        return False
    try:
        content = target_file.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    stripped = strip_comments(content, target_file.suffix.lower())
    if anchor in stripped:
        return True
    try:
        return re.search(anchor, stripped, re.M) is not None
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
        status_val = str(fm.get("status", "")).strip().lower()
        parsed.append((rel_card, target_rel, target_abs, depends, status_val))

    # Resolve every `depends_on:` link and compare real imports against `depends_on:`
    known_targets = set(cards_by_target.keys())
    js_config_cache = {}
    unverified_cards = []
    for rel_card, target_rel, target_abs, depends, status_val in parsed:
        for dep in depends:
            dep_abs = repo_root / dep
            if not is_within_root(dep_abs, repo_root) or not dep_abs.is_file():
                errors.append(f"{rel_card}: depends_on target file missing ({dep})")
            elif dep not in cards_by_target:
                warnings.append(
                    f"{rel_card}: depends_on target has no object card ({dep}) — OK for uncarded DTOs/helpers"
                )

        if target_abs.is_file():
            dir_key = target_abs.parent.resolve()
            if dir_key not in js_config_cache:
                js_config_cache[dir_key] = load_js_project_config(repo_root, dir_key)
            imported_targets, _, unverified = inspect_imported_card_targets(
                target_abs, target_rel, repo_root, known_targets, js_config=js_config_cache[dir_key]
            )
            if unverified:
                reason_str = "; ".join(unverified)
                unverified_cards.append((rel_card, unverified))
                if strict:
                    if status_val == "verified":
                        errors.append(
                            f"{rel_card}: status: verified blocked under --strict — could not fully verify imports ({reason_str})"
                        )
                    else:
                        errors.append(f"{rel_card}: could not fully verify imports ({reason_str}) [--strict]")
                else:
                    warnings.append(f"{rel_card}: could not fully verify imports ({reason_str})")
            declared_norm = {d.replace("\\", "/") for d in depends}
            for imp in imported_targets:
                if imp.replace("\\", "/") not in declared_norm:
                    errors.append(f"{rel_card}: imports carded file '{imp}' not listed in depends_on")

    unverified_summary = ""
    if unverified_cards:
        reasons_seen = []
        for _, reasons in unverified_cards:
            for r in reasons:
                if r not in reasons_seen:
                    reasons_seen.append(r)
        unverified_summary = (
            f"unverified: {len(unverified_cards)} card(s) had unchecked imports "
            f"({'; '.join(reasons_seen)})"
        )

    if write_check and map_dir.is_dir():
        check_file = map_dir / "check.md"
        if errors:
            lines = [f"fail: {errors[0]}", ""]
            lines += [f"- ERROR: {e}" for e in errors]
            lines += [f"- WARN: {w}" for w in warnings]
            if unverified_summary:
                lines += ["", unverified_summary]
            check_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        else:
            lines = ["pass", ""]
            lines += [f"- WARN: {w}" for w in warnings]
            if unverified_summary:
                lines += ["", unverified_summary]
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

        # 4. Depending on an existing uncarded file (e.g. DTO) must PASS with a warning
        (root / "src" / "dto.py").write_text("class OrderDTO:\n    pass\n", encoding="utf-8")
        (root / "map" / "objects" / "consumer.md").write_text(
            '---\ntype: object\npath: src/consumer.py\nanchor: "def run("\n'
            'public: true\ndepends_on: [src/shared.py, src/dto.py]\ndoes_not_hit: []\nlast_verified: 2026-12-31\n---\n\n# Consumer\n',
            encoding="utf-8",
        )
        errs_dto, warns_dto = check_map(root / "map", root, write_check=True)
        assert not errs_dto, f"Expected uncarded DTO dependency to pass with warning, got: {errs_dto}"
        assert any("src/dto.py" in w and "no object card" in w for w in warns_dto), warns_dto

        # 5. Undeclared import of another carded file must FAIL
        (root / "src" / "importer.py").write_text("from src import shared\n\ndef call():\n    return shared\n", encoding="utf-8")
        (root / "map" / "objects" / "importer.md").write_text(
            '---\ntype: object\npath: src/importer.py\nanchor: "def call("\n'
            'public: false\ndepends_on: []\nlast_verified: 2026-12-31\n---\n\n# Importer\n',
            encoding="utf-8",
        )
        errs_imp, _ = check_map(root / "map", root, write_check=True)
        assert any("imports carded file 'src/shared.py'" in e for e in errs_imp), errs_imp
        (root / "map" / "objects" / "importer.md").unlink()

        # 6. Unresolvable anchor + missing depends_on must FAIL
        (root / "map" / "objects" / "beta.md").write_text(
            '---\ntype: object\npath: src/shared.py\nanchor: "class Missing:"\n'
            'public: false\ndepends_on: [src/nope.py]\nlast_verified: 2026-12-31\n---\n\n# Beta\n',
            encoding="utf-8",
        )
        errs2, _ = check_map(root / "map", root, write_check=True)
        assert len(errs2) >= 2, f"Expected anchor + missing depends_on errors, got: {errs2}"

        # 7. Qualified legacy prose keeps caveats; clean lists stay clean
        mixed = parse_legacy_impact(
            "## If you change this\n\n"
            "- **Hits:** `src/order.py`, the nightly ledger export\n"
            "  - `src/receipt.py` unless the currency changes\n"
            "- **Does not hit:** `src/multi.py` unless totals change\n"
        )
        assert mixed["hits"] == ["src/order.py", "src/receipt.py"], mixed
        assert "`src/order.py`, the nightly ledger export" in mixed["indirect_hits"], mixed
        assert "`src/receipt.py` unless the currency changes" in mixed["indirect_hits"], mixed
        assert mixed["does_not_hit"] == ["`src/multi.py` unless totals change"], mixed
        clean = parse_legacy_impact("## If you change this\n\n- **Hits:** `a.py`, `b.py:12` and c.py\n")
        assert clean["hits"] == ["a.py", "b.py", "c.py"] and not clean["indirect_hits"], clean

        # 8. Unverifiable imports (unsupported ext + JS/TS alias/dynamic + Python importlib) warn and summarize
        (root / "map" / "objects" / "beta.md").write_text(
            '---\ntype: object\npath: src/shared.py\nanchor: "class Beta:"\n'
            'public: false\ndepends_on: []\nlast_verified: 2026-12-31\n---\n\n# Beta\n',
            encoding="utf-8",
        )
        (root / "src" / "worker.go").write_text("package main\nfunc Run() {}\n", encoding="utf-8")
        (root / "map" / "objects" / "worker.md").write_text(
            '---\ntype: object\npath: src/worker.go\nanchor: "func Run()"\n'
            'public: true\ndepends_on: []\nlast_verified: 2026-12-31\n---\n\n# Worker\n',
            encoding="utf-8",
        )
        (root / "src" / "app.ts").write_text(
            'import { x } from "@/lib/x";\nexport function boot(name: string) { return import(name); }\n',
            encoding="utf-8",
        )
        (root / "map" / "objects" / "app.md").write_text(
            '---\ntype: object\npath: src/app.ts\nanchor: "export function boot("\n'
            'public: true\ndepends_on: []\nlast_verified: 2026-12-31\n---\n\n# App\n',
            encoding="utf-8",
        )
        (root / "src" / "dyn.py").write_text(
            "import importlib\ndef load(m):\n    return importlib.import_module(m)\n",
            encoding="utf-8",
        )
        (root / "map" / "objects" / "dyn.md").write_text(
            '---\ntype: object\npath: src/dyn.py\nanchor: "def load("\n'
            'public: false\ndepends_on: []\nlast_verified: 2026-12-31\n---\n\n# Dyn\n',
            encoding="utf-8",
        )
        errs_unv, warns_unv = check_map(root / "map", root, write_check=True)
        assert not errs_unv, f"Expected unverifiable imports to warn only by default, got: {errs_unv}"
        assert any("unsupported extension '.go'" in w for w in warns_unv), warns_unv
        assert any("unresolved non-relative JS/TS import (@/lib/x)" in w and "dynamic import()/require()" in w for w in warns_unv), warns_unv
        assert any("dynamic import (importlib/__import__)" in w for w in warns_unv), warns_unv
        check_md_text = (root / "map" / "check.md").read_text(encoding="utf-8")
        assert "unverified: 3 card(s) had unchecked imports" in check_md_text, check_md_text

        # --strict fails on unverified cards (and calls out status: verified)
        (root / "map" / "objects" / "worker.md").write_text(
            '---\ntype: object\nstatus: verified\npath: src/worker.go\nanchor: "func Run()"\n'
            'public: true\ndepends_on: []\nlast_verified: 2026-12-31\n---\n\n# Worker\n',
            encoding="utf-8",
        )
        errs_strict, _ = check_map(root / "map", root, strict=True, write_check=True)
        assert any("status: verified blocked under --strict" in e for e in errs_strict), errs_strict

        # 9. tsconfig.json paths resolve aliases to real carded files; undeclared non-relative imports warn when package.json exists
        (root / "tsconfig.json").write_text(
            '{\n  // JSONC comment\n  "compilerOptions": { "baseUrl": ".", "paths": { "@/*": ["src/*"] } }\n}\n',
            encoding="utf-8",
        )
        (root / "package.json").write_text('{"dependencies": {"zod": "^3.0.0"}}\n', encoding="utf-8")
        (root / "src" / "lib").mkdir()
        (root / "src" / "lib" / "x.ts").write_text("export const x = 1;\n", encoding="utf-8")
        (root / "map" / "objects" / "x.md").write_text(
            '---\ntype: object\npath: src/lib/x.ts\nanchor: "export const x"\n'
            'public: true\ndepends_on: []\nlast_verified: 2026-12-31\n---\n\n# X\n',
            encoding="utf-8",
        )
        (root / "src" / "app.ts").write_text(
            'import { x } from "@/lib/x";\nimport { z } from "zod";\nimport { ghost } from "undeclared-pkg";\n'
            'export function boot() { return [x, z, ghost]; }\n',
            encoding="utf-8",
        )
        errs_ts, warns_ts = check_map(root / "map", root, write_check=True)
        assert any("imports carded file 'src/lib/x.ts'" in e for e in errs_ts), errs_ts
        assert any("unresolved non-relative JS/TS import (undeclared-pkg)" in w for w in warns_ts), warns_ts
        assert not any("zod" in w for w in warns_ts), warns_ts

        # 10. Anchor matching ignores comments (commented-out symbol must FAIL)
        (root / "src" / "commented.py").write_text("# def ghost_fn():\npass\n", encoding="utf-8")
        (root / "map" / "objects" / "commented.md").write_text(
            '---\ntype: object\npath: src/commented.py\nanchor: "def ghost_fn("\n'
            'public: false\ndepends_on: []\nlast_verified: 2026-12-31\n---\n\n# Commented\n',
            encoding="utf-8",
        )
        errs_cmt, _ = check_map(root / "map", root, write_check=True)
        assert any("anchor unresolved in src/commented.py" in e for e in errs_cmt), errs_cmt
        (root / "map" / "objects" / "commented.md").unlink()

        # 11. Monorepo nested tsconfig.json with `extends` + nested package.json
        (root / "tsconfig.base.json").write_text(
            '{"compilerOptions": {"baseUrl": ".", "paths": {"@shared/*": ["packages/shared/src/*"]}}}\n',
            encoding="utf-8",
        )
        (root / "packages" / "shared" / "src").mkdir(parents=True)
        (root / "packages" / "shared" / "src" / "util.ts").write_text("export const u = 1;\n", encoding="utf-8")
        (root / "packages" / "web" / "src").mkdir(parents=True)
        (root / "packages" / "web" / "tsconfig.json").write_text(
            '{"extends": "../../tsconfig.base.json", "compilerOptions": {"paths": {"@web/*": ["src/*"]}}}\n',
            encoding="utf-8",
        )
        (root / "packages" / "web" / "package.json").write_text(
            '{"dependencies": {"react": "^19.0.0"}}\n', encoding="utf-8"
        )
        (root / "packages" / "web" / "src" / "btn.ts").write_text("export const Btn = 1;\n", encoding="utf-8")
        (root / "packages" / "web" / "src" / "page.ts").write_text(
            'import { u } from "@shared/util";\nimport { Btn } from "@web/btn";\nimport React from "react";\n'
            'export function Page() { return [u, Btn, React]; }\n',
            encoding="utf-8",
        )
        (root / "map" / "objects" / "shared_util.md").write_text(
            '---\ntype: object\npath: packages/shared/src/util.ts\nanchor: "export const u"\n'
            'public: true\ndepends_on: []\nlast_verified: 2026-12-31\n---\n\n# Shared Util\n',
            encoding="utf-8",
        )
        (root / "map" / "objects" / "web_btn.md").write_text(
            '---\ntype: object\npath: packages/web/src/btn.ts\nanchor: "export const Btn"\n'
            'public: true\ndepends_on: []\nlast_verified: 2026-12-31\n---\n\n# Btn\n',
            encoding="utf-8",
        )
        (root / "map" / "objects" / "web_page.md").write_text(
            '---\ntype: object\npath: packages/web/src/page.ts\nanchor: "export function Page("\n'
            'public: true\ndepends_on: []\nlast_verified: 2026-12-31\n---\n\n# Page\n',
            encoding="utf-8",
        )
        errs_mono, warns_mono = check_map(root / "map", root, write_check=True)
        assert any("imports carded file 'packages/shared/src/util.ts'" in e for e in errs_mono), errs_mono
        assert any("imports carded file 'packages/web/src/btn.ts'" in e for e in errs_mono), errs_mono
        assert not any("react" in w for w in warns_mono), warns_mono

    print("selftest: PASS (empty=fail, multi-card+comments=pass, map/_tools=pass, legacy=fail/allow, dto-warn=pass, undeclared-import=fail, broken=fail, qualified-prose=kept, unverified=warn/strict, tsconfig+extends+pkg=pass, comment-anchor=ignored)")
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
        help="Fail (exit 1) when any card has unverifiable imports (blocks status: verified)",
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
    unv_lines = [m for m in warnings + errors if "could not fully verify imports (" in m]
    if unv_lines:
        print(f"unverified: {len(unv_lines)} card(s) had unchecked imports (see lines above)")
    for e in errors:
        print(f"ERROR: {e}")
    if errors:
        print(f"map_check: FAIL ({len(errors)} error(s), {len(warnings)} warning(s)) -> {map_dir / 'check.md'}")
        sys.exit(1)
    print(f"map_check: PASS ({len(warnings)} warning(s)) -> {map_dir / 'check.md'}")
    sys.exit(0)


if __name__ == "__main__":
    main()
