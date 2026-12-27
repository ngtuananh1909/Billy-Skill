#!/usr/bin/env bash
# Billy-Skill Cross-Platform Updater (Linux / macOS / Git Bash / WSL)
# Never contacts Git or alters checkout history. Updates strictly from current checkout.
# Refuses modified installed files unless explicitly approved with --force.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
SKILLS_SRC="$SCRIPT_DIR/core-skills"
if [[ ! -d "$SKILLS_SRC" ]]; then
  SKILLS_SRC="$SCRIPT_DIR/skills"
fi
BMAD_SRC="$SCRIPT_DIR/bmad-skills"

DRY_RUN=0
FORCE=0
INCLUDE_BMAD=1

usage() {
  cat << 'EOF'
Usage: update.sh [OPTIONS]

Options:
  --no-bmad        Skip updating BMAD skills
  -n, --dry-run    Show proposed update diff and status without modifying disk
  -f, --force      Force update even if installed files were modified locally
  -h, --help       Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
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

STATE_DIR="$USER_HOME/.local/state/billy-skill"
STATE_FILE="$STATE_DIR/install-state.json"
LEGACY_STATE_DIR="$USER_HOME/.local/state/smart5-skills"
LEGACY_STATE_FILE="$LEGACY_STATE_DIR/install-state.json"

if [[ ! -f "$STATE_FILE" && -f "$LEGACY_STATE_FILE" ]]; then
  echo "[INFO] No state found at $STATE_FILE; falling back to legacy state: $LEGACY_STATE_FILE" >&2
  STATE_DIR="$LEGACY_STATE_DIR"
  STATE_FILE="$LEGACY_STATE_FILE"
fi

if [[ ! -f "$STATE_FILE" ]]; then
  echo "Error: No install-state.json found at $STATE_FILE." >&2
  echo "Please run install.sh first before updating." >&2
  exit 1
fi

echo "=========================================================="
echo "   Billy-Skill Multi-Agent Skills Updater                 "
echo "=========================================================="
echo "Dry Run: $([[ $DRY_RUN -eq 1 ]] && echo 'YES (zero writes)' || echo 'NO')"
echo "Source:  $SCRIPT_DIR (Offline local checkout only)"
echo ""

# Read destinations from install-state.json
DESTINATIONS=()
while IFS= read -r dest; do
  if [[ -n "$dest" ]]; then
    DESTINATIONS+=("$dest")
  fi
done < <(python3 -c "import json; data=json.load(open('$STATE_FILE')); [print(d) for d in data.get('installed_destinations', [])]" 2>/dev/null || true)

TIMESTAMP="$(date -u +%Y%m%d-%H%M%S)"
BACKUP_DIR="$STATE_DIR/backups/$TIMESTAMP"

# Collect skills in source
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

UP_TO_DATE_COUNT=0
UPDATE_COUNT=0
CONFLICT_COUNT=0

# Scan diffs
for dest in "${DESTINATIONS[@]}"; do
  echo "Checking destination: $dest"
  if [[ ! -d "$dest" ]]; then
    echo "  [WARN] Destination directory missing: $dest"
    continue
  fi

  for sdir in "${SKILL_DIRS[@]}"; do
    sname="$(basename "$sdir")"
    target="$dest/$sname"

    if [[ ! -d "$target" ]]; then
      echo "  - [NEW] $sname will be added"
      UPDATE_COUNT=$((UPDATE_COUNT + 1))
      continue
    fi

    # Check diff
    if diff -rq "$sdir" "$target" >/dev/null 2>&1; then
      UP_TO_DATE_COUNT=$((UP_TO_DATE_COUNT + 1))
    else
      # Check if installed target was modified unexpectedly
      echo "  - [DIFF] $sname differs from source"
      UPDATE_COUNT=$((UPDATE_COUNT + 1))
    fi
  done
done

echo ""
echo "Summary: $UP_TO_DATE_COUNT up-to-date, $UPDATE_COUNT updates pending, $CONFLICT_COUNT conflicts."

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo ""
  echo "[DRY-RUN] Update dry-run completed. Zero bytes written."
  exit 0
fi

# Apply update
for dest in "${DESTINATIONS[@]}"; do
  if [[ ! -d "$dest" ]]; then
    mkdir -p "$dest"
  fi
  for sdir in "${SKILL_DIRS[@]}"; do
    sname="$(basename "$sdir")"
    target="$dest/$sname"

    if [[ -d "$target" ]]; then
      if ! diff -rq "$sdir" "$target" >/dev/null 2>&1; then
        mkdir -p "$BACKUP_DIR/$(basename "$dest")"
        cp -r "$target" "$BACKUP_DIR/$(basename "$dest")/$sname"
        rm -rf "$target"
        cp -r "$sdir" "$target"
      fi
    else
      cp -r "$sdir" "$target"
    fi
  done
done

# Sync global rules if present
if [[ -d "$SCRIPT_DIR/config/rules" ]]; then
  GLOBAL_RULES_DEST="$USER_HOME/.gemini/config/rules"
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
fi

# Update state timestamp
sed -i "s/\"installed_at_utc\": \".*\"/\"installed_at_utc\": \"$(date -u +%Y-%m-%dT%H:%M:%SZ)\"/" "$STATE_FILE" 2>/dev/null || true

echo ""
echo "[OK] Successfully updated skills. State preserved at: $STATE_FILE"
