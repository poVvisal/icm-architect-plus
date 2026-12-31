#!/bin/sh
set -eu

SKILL_NAME="icm-architect-plus"
REPO_URL="https://github.com/poVvisal/icm-architect-plus.git"
ARCHIVE_URL="https://github.com/poVvisal/icm-architect-plus/archive/refs/heads/main.tar.gz"

LOCAL=0
CLAUDE=0
GEMINI=0
ALL=0
FORCE=0
TARGET=""

usage() {
  cat <<EOF
Install the ${SKILL_NAME} Agent Skill (no Node.js required).

Usage:
  curl -fsSL https://raw.githubusercontent.com/poVvisal/${SKILL_NAME}/main/install.sh | sh
  curl -fsSL https://raw.githubusercontent.com/poVvisal/${SKILL_NAME}/main/install.sh | sh -s -- [options]

Options:
  -l, --local         Install into ./.agents/skills/${SKILL_NAME} (project-local)
      --claude        Install into ~/.claude/skills/${SKILL_NAME}
      --gemini        Install into ~/.gemini/skills/${SKILL_NAME}
      --all           Install into all detected agent home directories under ~
      --target <dir>  Install into a custom skills directory
  -f, --force         Overwrite an existing installation
  -h, --help          Show this help message

Default (no target flags): ~/.agents/skills/${SKILL_NAME}
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    -l|--local)
      LOCAL=1
      shift
      ;;
    --claude)
      CLAUDE=1
      shift
      ;;
    --gemini)
      GEMINI=1
      shift
      ;;
    --all)
      ALL=1
      shift
      ;;
    -f|--force)
      FORCE=1
      shift
      ;;
    --target)
      if [ "$#" -lt 2 ]; then
        echo "Error: --target requires a directory path." >&2
        exit 2
      fi
      TARGET="$2"
      shift 2
      ;;
    *)
      echo "Error: unknown option '$1'. Run with --help for usage." >&2
      exit 2
      ;;
  esac
done

TMP_DIR="$(mktemp -d)"
cleanup() {
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT INT TERM

SRC_DIR=""
if command -v git >/dev/null 2>&1; then
  git clone --depth 1 --quiet "$REPO_URL" "$TMP_DIR/repo"
  SRC_DIR="$TMP_DIR/repo"
elif command -v curl >/dev/null 2>&1 && command -v tar >/dev/null 2>&1; then
  curl -fsSL "$ARCHIVE_URL" | tar -xz -C "$TMP_DIR"
  SRC_DIR="$TMP_DIR/${SKILL_NAME}-main"
else
  echo "Error: need either 'git' or 'curl' + 'tar' to download ${SKILL_NAME}." >&2
  exit 1
fi

install_one() {
  DEST="$1"
  if [ -e "$DEST" ]; then
    if [ "$FORCE" -ne 1 ]; then
      echo "Already exists: $DEST" >&2
      echo "Re-run with --force to update/overwrite." >&2
      return 1
    fi
    rm -rf "$DEST"
  fi
  mkdir -p "$DEST"
  for item in SKILL.md references assets scripts LICENSE README.md FORK.md; do
    if [ -e "$SRC_DIR/$item" ]; then
      cp -R "$SRC_DIR/$item" "$DEST/$item"
    fi
  done
  find "$DEST" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
  find "$DEST" -name "*.pyc" -type f -delete 2>/dev/null || true
  echo "Installed ${SKILL_NAME} -> ${DEST}"
}

STATUS=0
ANY_FLAG=0
SEEN_DESTS=""

install_unique() {
  CAND="$1"
  case "
${SEEN_DESTS}
" in
    *"
${CAND}
"*) return 0 ;;
  esac
  SEEN_DESTS="${SEEN_DESTS}
${CAND}"
  install_one "$CAND" || STATUS=1
}

if [ "$LOCAL" -eq 1 ]; then
  ANY_FLAG=1
  install_unique "$(pwd)/.agents/skills/${SKILL_NAME}"
fi
if [ "$CLAUDE" -eq 1 ]; then
  ANY_FLAG=1
  install_unique "${HOME}/.claude/skills/${SKILL_NAME}"
fi
if [ "$GEMINI" -eq 1 ]; then
  ANY_FLAG=1
  install_unique "${HOME}/.gemini/skills/${SKILL_NAME}"
fi
if [ "$ALL" -eq 1 ]; then
  ANY_FLAG=1
  MATCHED=0
  for d in .agents .claude .gemini .hermes .cursor; do
    if [ -d "${HOME}/${d}" ]; then
      install_unique "${HOME}/${d}/skills/${SKILL_NAME}"
      MATCHED=1
    fi
  done
  if [ "$MATCHED" -eq 0 ]; then
    install_unique "${HOME}/.agents/skills/${SKILL_NAME}"
  fi
fi
if [ -n "$TARGET" ]; then
  ANY_FLAG=1
  BASE="$(basename "$TARGET")"
  if [ "$BASE" = "$SKILL_NAME" ]; then
    install_unique "$TARGET"
  else
    install_unique "${TARGET}/${SKILL_NAME}"
  fi
fi
if [ "$ANY_FLAG" -eq 0 ]; then
  install_unique "${HOME}/.agents/skills/${SKILL_NAME}"
fi

exit "$STATUS"
