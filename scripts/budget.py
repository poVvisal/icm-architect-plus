#!/usr/bin/env python3
"""Estimate token load for a CONTEXT.md contract, its ## Inputs, and its ## References.

Usage (from the repository root):
    python -I map/_tools/budget.py <CONTEXT.md> [--root REPO_ROOT] [--limit 8000]

Path resolution (matching links.py):
  - Resolves every backticked path under `## Inputs` and `## References` relative to
    `CONTEXT.md`'s parent folder first (so `../` stage inputs resolve properly), then
    falls back to REPO_ROOT.
  - Strictly enforces ROOT safety: never follows symlinks or reads paths outside REPO_ROOT.

Heuristic:
  - Uses `word_count * 1.3`, labeled `~N tokens (heuristic — code may run higher)`.
  - Warns above `--limit` (default 8000) and always exits 0 on warnings.
  - Exit 2 on usage/config error.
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


def main():
    parser = argparse.ArgumentParser(description="Estimate token budget for a CONTEXT.md step.")
    parser.add_argument("context_file", help="Path to CONTEXT.md")
    parser.add_argument("--root", default=".", help="Repository root (default: .)")
    parser.add_argument("--limit", type=int, default=8000, help="Token budget warning threshold (default: 8000)")
    args = parser.parse_args()

    ctx_path = Path(args.context_file).resolve()
    repo_root = Path(args.root).resolve()
    if not ctx_path.is_file() or not repo_root.is_dir():
        print(f"usage error: context file ({ctx_path}) and --root ({repo_root}) must exist", file=sys.stderr)
        sys.exit(2)

    ctx_dir = ctx_path.parent
    ctx_text = ctx_path.read_text(encoding="utf-8", errors="ignore")
    total_tokens = estimate_tokens(ctx_text)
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

    for name, tok in breakdown:
        print(f"  {tok:>6}  {name}")
    print(f"~{total_tokens} tokens (heuristic — code may run higher) [budget {args.limit}]")
    for w in warnings:
        print(f"WARN: {w}")
    if total_tokens > args.limit:
        print(f"WARN: exceeds budget ({total_tokens} > {args.limit}); consider tightening Inputs or slicing with rg")
    sys.exit(0)


if __name__ == "__main__":
    main()
