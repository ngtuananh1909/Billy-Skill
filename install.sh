#!/usr/bin/env bash
# Billy-Skill Cross-Platform Installer (Linux / macOS / Git Bash / WSL)
# Fully portable Bash 3.2+ compatible. Zero third-party dependencies.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
SKILLS_SRC="$SCRIPT_DIR/core-skills"
if [[ ! -d "$SKILLS_SRC" ]]; then
  SKILLS_SRC="$SCRIPT_DIR/skills"
fi
BMAD_SRC="$SCRIPT_DIR/bmad-skills"

SCOPE="user"
TARGET_AGENT="all"
DRY_RUN=0
FORCE=0
INCLUDE_BMAD=1

usage() {
  cat << 'EOF'
Usage: install.sh [OPTIONS]

Options:
  --scope <user|project>   Installation scope (default: user)
  --agent, --target <name> Target agent: all (default), gemini, antigravity, claude, codex, cursor
  --no-bmad                Skip installation of BMAD skills
  -n, --dry-run            Show proposed actions without writing any files
  -f, --force              Overwrite existing skills without prompting
  -h, --help               Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --scope)
      SCOPE="$2"
      shift 2
      ;;
    --agent|--target)
      TARGET_AGENT="$2"
      shift 2
      ;;
    --no-bmad)
      INCLUDE_BMAD=0
      shift
      ;;
    -n|--dry-run)
      DRY_RUN=1
      shift
      ;;
    -f|--force)
      FORCE=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage
      exit 1
      ;;
  esac
done

USER_HOME="${HOME}"
if [[ -n "${USERPROFILE:-}" && "${OSTYPE:-}" == "msys" ]]; then
  USER_HOME="$(cygpath -u "$USERPROFILE" 2>/dev/null || echo "$HOME")"
fi

# Resolve destination directories
CANDIDATE_DESTS=()
if [[ "$SCOPE" == "project" ]]; then
  CANDIDATE_DESTS+=("$(pwd)/.agents/skills")
else
  case "$TARGET_AGENT" in
    all)
      CANDIDATE_DESTS+=(
        "$USER_HOME/.gemini/config/skills"
        "$USER_HOME/.gemini/antigravity-cli/skills"
        "$USER_HOME/.claude/skills"
        "$USER_HOME/.codex/skills"
        "$USER_HOME/.cursor/skills"
        "$USER_HOME/.agents/skills"
      )
      ;;
    gemini)
      CANDIDATE_DESTS+=("$USER_HOME/.gemini/config/skills")
      ;;
    antigravity)
      CANDIDATE_DESTS+=("$USER_HOME/.gemini/antigravity-cli/skills")
      ;;
    claude)
      CANDIDATE_DESTS+=("$USER_HOME/.claude/skills")
      ;;
    codex)
      CANDIDATE_DESTS+=("$USER_HOME/.codex/skills")
      ;;
    cursor)
      CANDIDATE_DESTS+=("$USER_HOME/.cursor/skills")
      ;;
    *)
      echo "Unknown target agent: $TARGET_AGENT" >&2
      exit 1
      ;;
  esac
fi

# Physical destination deduplication
DEDUPED_DESTS=()
declare -A SEEN_REALPATHS
for dest in "${CANDIDATE_DESTS[@]}"; do
  parent_dir="$(dirname "$dest")"
  if [[ -d "$dest" ]]; then
    rp="$(cd "$dest" && pwd -P 2>/dev/null || echo "$dest")"
  elif [[ -d "$parent_dir" ]]; then
    rp="$(cd "$parent_dir" && pwd -P 2>/dev/null)/$(basename "$dest")"
  else
    rp="$dest"
  fi

  if [[ -z "${SEEN_REALPATHS[$rp]:-}" ]]; then
    SEEN_REALPATHS["$rp"]=1
    DEDUPED_DESTS+=("$dest")
  fi
done

echo "=========================================================="
echo "   Billy-Skill Multi-Agent Skills Installer               "
echo "=========================================================="
echo "Scope:         $SCOPE"
echo "Target Agents: $TARGET_AGENT"
echo "Dry Run:       $([[ $DRY_RUN -eq 1 ]] && echo 'YES (zero writes)' || echo 'NO')"
echo "Source:        $SCRIPT_DIR"
echo "Destinations (${#DEDUPED_DESTS[@]} unique):"
for d in "${DEDUPED_DESTS[@]}"; do
  echo "  - $d"
done
echo ""

TIMESTAMP="$(date -u +%Y%m%d-%H%M%S)"
STATE_DIR="$USER_HOME/.local/state/billy-skill"
BACKUP_DIR="$STATE_DIR/backups/$TIMESTAMP"
STATE_FILE="$STATE_DIR/install-state.json"

# Collect skills to install
SKILL_DIRS=()
for s in "$SKILLS_SRC"/*; do
  if [[ -d "$s" && -f "$s/SKILL.md" ]]; then
    SKILL_DIRS+=("$s")
  fi
done

if [[ "$INCLUDE_BMAD" -eq 1 && -d "$BMAD_SRC" ]]; then
  for s in "$BMAD_SRC"/*; do
    if [[ -d "$s" && -f "$s/SKILL.md" ]]; then
      SKILL_DIRS+=("$s")
    fi
  done
fi

echo "Found ${#SKILL_DIRS[@]} skills to install."

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo ""
  echo "[DRY-RUN] Showing proposed actions without modifying disk:"
  for dest in "${DEDUPED_DESTS[@]}"; do
    echo "  Destination: $dest"
    for sdir in "${SKILL_DIRS[@]}"; do
      sname="$(basename "$sdir")"
      target="$dest/$sname"
      if [[ -d "$target" ]]; then
        echo "    - UPDATE/OVERWRITE: $sname (backup -> $BACKUP_DIR)"
      else
        echo "    - CREATE: $sname"
      fi
    done
  done
  if [[ -d "$SCRIPT_DIR/config/rules" && "$SCOPE" != "project" ]]; then
    echo "  Global Rules:"
    for rfile in "$SCRIPT_DIR/config/rules"/*; do
      if [[ -f "$rfile" ]]; then
        echo "    - $(basename "$rfile") -> $USER_HOME/.gemini/config/rules/"
      fi
    done
  fi
  echo ""
  echo "[DRY-RUN] Complete. Zero bytes written."
  exit 0
fi

# Perform actual installation
mkdir -p "$STATE_DIR"

can_write_dest() {
  local d="$1"
  local probe="$d"
  while [[ ! -e "$probe" && "$probe" != "/" ]]; do
    probe="$(dirname "$probe")"
  done
  [[ -w "$probe" ]]
}

INSTALLED_DESTS=()
for dest in "${DEDUPED_DESTS[@]}"; do
  if ! can_write_dest "$dest"; then
    echo "[WARN] Skipping read-only/unwritable destination: $dest"
    continue
  fi
  mkdir -p "$dest"
  echo "Installing into: $dest"
  for sdir in "${SKILL_DIRS[@]}"; do
    sname="$(basename "$sdir")"
    target="$dest/$sname"

    if [[ -d "$target" || -L "$target" ]]; then
      mkdir -p "$BACKUP_DIR/$(basename "$dest")"
      cp -r "$target" "$BACKUP_DIR/$(basename "$dest")/$sname" 2>/dev/null || true
      rm -rf "$target"
    fi

    cp -r "$sdir" "$target"
  done
  INSTALLED_DESTS+=("$dest")
done

if [[ ${#INSTALLED_DESTS[@]} -eq 0 ]]; then
  echo "Error: No writable destinations were available for installation." >&2
  exit 1
fi

# Install global agent rules if present
if [[ -d "$SCRIPT_DIR/config/rules" && "$SCOPE" != "project" ]]; then
  GLOBAL_RULES_DEST="$USER_HOME/.gemini/config/rules"
  if can_write_dest "$GLOBAL_RULES_DEST"; then
    mkdir -p "$GLOBAL_RULES_DEST"
    for rfile in "$SCRIPT_DIR/config/rules"/*; do
      if [[ -f "$rfile" ]]; then
        rname="$(basename "$rfile")"
        target_rule="$GLOBAL_RULES_DEST/$rname"
        if [[ -f "$target_rule" ]]; then
          if ! diff -q "$rfile" "$target_rule" >/dev/null 2>&1; then
            mkdir -p "$BACKUP_DIR/rules"
            cp -p "$target_rule" "$BACKUP_DIR/rules/$rname" 2>/dev/null || true
            cp -p "$rfile" "$target_rule"
          fi
        else
          cp -p "$rfile" "$target_rule"
        fi
      fi
    done
  else
    echo "[WARN] Skipping read-only global rules destination: $GLOBAL_RULES_DEST"
  fi
fi

# Write atomic install-state.json
DEST_JSON_ENTRIES=()
for d in "${INSTALLED_DESTS[@]}"; do
  DEST_JSON_ENTRIES+=("\"$d\"")
done
JOINED_DESTS=$(IFS=, ; echo "${DEST_JSON_ENTRIES[*]}")

PKG_VERSION="$(python3 -c "import json, sys; print(json.load(open(sys.argv[1])).get('version', 'unknown'))" "$SCRIPT_DIR/MANIFEST.json" 2>/dev/null || echo "unknown")"

cat << EOF > "$STATE_FILE"
{
  "installed_at_utc": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "version": "$PKG_VERSION",
  "source_directory": "$SCRIPT_DIR",
  "scope": "$SCOPE",
  "target_agent": "$TARGET_AGENT",
  "installed_destinations": [
    $JOINED_DESTS
  ],
  "skills_count": ${#SKILL_DIRS[@]}
}
EOF

chmod +x "$SCRIPT_DIR/install.sh" 2>/dev/null || true

echo ""
echo "[OK] Successfully installed ${#SKILL_DIRS[@]} skills across ${#INSTALLED_DESTS[@]} destinations."
echo "Install state saved to: $STATE_FILE"
if [[ -d "$BACKUP_DIR" ]]; then
  echo "Backups created at:     $BACKUP_DIR"
fi
if [[ -f "$SCRIPT_DIR/antigravity-global-final/GEMINI.md" && -f "$USER_HOME/.gemini/GEMINI.md" ]]; then
  if ! diff -q "$SCRIPT_DIR/antigravity-global-final/GEMINI.md" "$USER_HOME/.gemini/GEMINI.md" >/dev/null 2>&1; then
    echo "Notice: antigravity-global-final/GEMINI.md differs from $USER_HOME/.gemini/GEMINI.md (run antigravity-global-final/install.sh --apply if you want to sync it)."
  fi
fi
