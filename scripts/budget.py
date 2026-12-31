#!/usr/bin/env python3
"""Estimate token load for a CONTEXT.md contract, its ## Inputs, and its ## References.

Usage (from the repository root):
    python -I map/_tools/budget.py <CONTEXT.md> [--root REPO_ROOT] [--limit 8000]
                                   [--max-bytes 32768] [--strict]
    python -I map/_tools/budget.py --selftest

When installed under `map/_tools/`, `--root` defaults to the enclosing repository root
automatically (and under `_tools/` in a non-map workspace, to that workspace root).

Path resolution (matching links.py):
  - Resolves every backticked path under `## Inputs` and `## References` relative to
    `CONTEXT.md`'s parent folder first (so `../` stage inputs resolve properly), then
    falls back to REPO_ROOT.
  - Strictly enforces ROOT safety: never follows symlinks or reads paths outside REPO_ROOT.

Heuristic + hard byte cap:
  - Tokens: `word_count * 1.3`, labeled `~N tokens (heuristic — code may run higher)`.
  - Bytes: real on-disk size of the contract plus every resolved input/reference, checked
    against `--max-bytes` (default 32768 = 32 KB, ~8,000 tokens at ~4 bytes/token). Long
    single lines can hide tokens from the heuristic; bytes cannot be gamed.
  - Warns above `--limit` (default 8000) or `--max-bytes`; exits 0 on warnings by default.
  - `--strict` exits 1 when either cap is exceeded (use it as a stage check).
  - Exit 2 on usage/config error.
Standard library only.
"""
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def default_root() -> Path:
    """Infer repo root when installed under `<repo>/map/_tools/`, or workspace root under `_tools/`."""
    if SCRIPT_DIR.name == "_tools":
        parent = SCRIPT_DIR.parent
        return parent.parent if parent.name == "map" else parent
    return Path(".")


def extract_section_paths(text: str, heading_names):
    paths = []
    in_section = False
    target_headings = {h.lower() for h in heading_names}
    for line in text.splitlines():
        hm = re.match(r"^##\s+(.*?)\s*$", line)
        if hm:
            in_section = hm.group(1).strip().lower() in target_headings
            continue
        if in_section and re.match(r"^\s*[-*]\s+", line):
            for match in re.findall(r"`([^`\s]+)`", line):
                if "{" in match or "}" in match:
                    continue
                if match.startswith(("http://", "https://")):
                    continue
                paths.append(match)
    return paths


def estimate_tokens(text: str) -> int:
    return int(round(len(text.split()) * 1.3))


def safe_resolve(rel_path: str, ctx_dir: Path, root: Path):
    """Try ctx_dir/rel_path first (supporting ../), then root/rel_path, staying strictly inside root."""
    root_resolved = root.resolve()
    candidates = [ctx_dir / rel_path, root_resolved / rel_path]
    saw_escape = False
    saw_symlink = False

    for cand in candidates:
        if cand.is_symlink():
            saw_symlink = True
            continue
        try:
            resolved = cand.resolve()
            resolved.relative_to(root_resolved)
        except ValueError:
            saw_escape = True
            continue
        if resolved.is_file():
            return resolved, None

    if saw_symlink:
        return None, "symlink skipped (ROOT safety)"
    if saw_escape:
        return None, "path escapes ROOT (skipped)"
    return None, "not found"


def run_selftest() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "src").mkdir()
        (root / "map" / "_tools").mkdir(parents=True)
        shutil.copy2(Path(__file__).resolve(), root / "map" / "_tools" / "budget.py")
        (root / "src" / "small.py").write_text("def f():\n    return 1\n", encoding="utf-8")
        (root / "map" / "CONTEXT.md").write_text(
            "# Step\n\n## Inputs\n- Working: `../src/small.py`\n", encoding="utf-8"
        )

        def run(*extra, cwd=root):
            return subprocess.run(
                [sys.executable, "-I", "map/_tools/budget.py", "map/CONTEXT.md", *extra],
                cwd=cwd,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )

        # 1. Small step: heuristic + real bytes reported, no warnings, exit 0
        r_ok = run()
        assert r_ok.returncode == 0, r_ok.stderr
        assert "tokens (heuristic" in r_ok.stdout and "bytes (real)" in r_ok.stdout, r_ok.stdout
        assert "WARN" not in r_ok.stdout, r_ok.stdout

        # 2. Packed single line: ~1 token but >32 KB -> byte-cap WARN; --strict exits 1
        (root / "src" / "packed.py").write_text('DATA = "' + "x" * 35000 + '"\n', encoding="utf-8")
        (root / "map" / "CONTEXT.md").write_text(
            "# Step\n\n## Inputs\n- Working: `../src/packed.py`\n", encoding="utf-8"
        )
        r_pack = run()
        assert r_pack.returncode == 0 and "exceeds byte cap" in r_pack.stdout, r_pack.stdout
        r_strict = run("--strict")
        assert r_strict.returncode == 1, r_strict.stdout + r_strict.stderr

        # 3. Token cap still fires independently (byte cap raised out of the way)
        (root / "src" / "wordy.md").write_text("word " * 9000, encoding="utf-8")
        (root / "map" / "CONTEXT.md").write_text(
            "# Step\n\n## Inputs\n- Working: `../src/wordy.md`\n", encoding="utf-8"
        )
        r_tok = run("--limit", "100", "--max-bytes", "999999", "--strict")
        assert r_tok.returncode == 1 and "exceeds budget" in r_tok.stdout, r_tok.stdout

        # 4. ROOT safety: an input escaping --root is skipped with a warning, never read
        (root / "outside.txt").write_text("secret\n", encoding="utf-8")
        inner = root / "repo"
        (inner / "map" / "_tools").mkdir(parents=True)
        shutil.copy2(Path(__file__).resolve(), inner / "map" / "_tools" / "budget.py")
        (inner / "map" / "CONTEXT.md").write_text(
            "# Step\n\n## Inputs\n- Working: `../../outside.txt`\n", encoding="utf-8"
        )
        r_esc = run(cwd=inner)
        assert r_esc.returncode == 0 and "escapes ROOT" in r_esc.stdout, r_esc.stdout

    print("selftest: PASS (heuristic+bytes, packed-line byte cap, strict exit, token cap, root safety)")
    return 0


def main():
    inferred_root = default_root()
    parser = argparse.ArgumentParser(description="Estimate token and byte budget for a CONTEXT.md step.")
    parser.add_argument("context_file", nargs="?", help="Path to CONTEXT.md")
    parser.add_argument("--root", default=str(inferred_root), help=f"Repository root (default: {inferred_root})")
    parser.add_argument("--limit", type=int, default=8000, help="Token budget warning threshold (default: 8000)")
    parser.add_argument("--max-bytes", type=int, default=32768, help="Hard byte cap for the step load (default: 32768 = 32 KB)")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when the token or byte cap is exceeded")
    parser.add_argument("--selftest", action="store_true", help="Run built-in smoke test and exit")
    args = parser.parse_args()

    if args.selftest:
        sys.exit(run_selftest())
    if not args.context_file:
        parser.error("the following arguments are required: context_file")

    ctx_path = Path(args.context_file).resolve()
    repo_root = Path(args.root).resolve()
    if not ctx_path.is_file() or not repo_root.is_dir():
        print(f"usage error: context file ({ctx_path}) and --root ({repo_root}) must exist", file=sys.stderr)
        sys.exit(2)

    ctx_dir = ctx_path.parent
    ctx_text = ctx_path.read_text(encoding="utf-8", errors="ignore")
    total_tokens = estimate_tokens(ctx_text)
    total_bytes = ctx_path.stat().st_size
    breakdown = [(str(ctx_path), total_tokens)]
    warnings = []

    seen = set()
    for rel in extract_section_paths(ctx_text, ("Inputs", "References")):
        if rel in seen:
            continue
        seen.add(rel)
        resolved, err = safe_resolve(rel, ctx_dir, repo_root)
        if err:
            warnings.append(f"{rel}: {err}")
            continue
        tok = estimate_tokens(resolved.read_text(encoding="utf-8", errors="ignore"))
        breakdown.append((rel, tok))
        total_tokens += tok
        total_bytes += resolved.stat().st_size

    for name, tok in breakdown:
        print(f"  {tok:>6}  {name}")
    print(f"~{total_tokens} tokens (heuristic — code may run higher) [budget {args.limit}]")
    print(f"{total_bytes} bytes (real) [cap {args.max_bytes}]")
    for w in warnings:
        print(f"WARN: {w}")
    violated = False
    if total_tokens > args.limit:
        print(f"WARN: exceeds budget ({total_tokens} > {args.limit}); consider tightening Inputs or slicing with rg")
        violated = True
    if total_bytes > args.max_bytes:
        print(f"WARN: exceeds byte cap ({total_bytes} > {args.max_bytes}); long single lines can hide tokens — split the file or tighten Inputs")
        violated = True
    sys.exit(1 if args.strict and violated else 0)


if __name__ == "__main__":
    main()
