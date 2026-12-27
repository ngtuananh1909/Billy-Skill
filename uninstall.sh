#!/usr/bin/env bash
# Billy-Skill Cross-Platform Uninstaller (Linux / macOS / Git Bash / WSL)
# Removes only manifest-owned skills installed by this package. Preserves unrelated skills.
set -euo pipefail

USER_HOME="${HOME}"
if [[ -n "${USERPROFILE:-}" && "${OSTYPE:-}" == "msys" ]]; then
  USER_HOME="$(cygpath -u "$USERPROFILE" 2>/dev/null || echo "$HOME")"
fi

STATE_DIR="$USER_HOME/.local/state/billy-skill"
STATE_FILE="$STATE_DIR/install-state.json"
LEGACY_STATE_DIR="$USER_HOME/.local/state/smart5-skills"
LEGACY_STATE_FILE="$LEGACY_STATE_DIR/install-state.json"

DRY_RUN=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    -n|--dry-run)
      DRY_RUN=1
      shift
      ;;
    -h|--help)
      echo "Usage: uninstall.sh [-n|--dry-run]"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

if [[ ! -f "$STATE_FILE" && -f "$LEGACY_STATE_FILE" ]]; then
  echo "[INFO] No state found at $STATE_FILE; falling back to legacy state: $LEGACY_STATE_FILE" >&2
  STATE_DIR="$LEGACY_STATE_DIR"
  STATE_FILE="$LEGACY_STATE_FILE"
fi

if [[ ! -f "$STATE_FILE" ]]; then
  echo "Error: No install-state.json found at $STATE_FILE." >&2
  echo "Nothing to uninstall."
  exit 0
fi

echo "=========================================================="
echo "   Billy-Skill Multi-Agent Skills Uninstaller             "
echo "=========================================================="
echo "Dry Run: $([[ $DRY_RUN -eq 1 ]] && echo 'YES (zero writes)' || echo 'NO')"

DESTINATIONS=()
while IFS= read -r dest; do
  if [[ -n "$dest" ]]; then
    DESTINATIONS+=("$dest")
  fi
done < <(python3 -c "import json; data=json.load(open('$STATE_FILE')); [print(d) for d in data.get('installed_destinations', [])]" 2>/dev/null || true)

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
SKILLS_SRC="$SCRIPT_DIR/core-skills"
if [[ ! -d "$SKILLS_SRC" ]]; then SKILLS_SRC="$SCRIPT_DIR/skills"; fi
BMAD_SRC="$SCRIPT_DIR/bmad-skills"

OWNED_SKILLS=()
for s in "$SKILLS_SRC"/*; do
  if [[ -d "$s" ]]; then OWNED_SKILLS+=("$(basename "$s")"); fi
done
if [[ -d "$BMAD_SRC" ]]; then
  for s in "$BMAD_SRC"/*; do
    if [[ -d "$s" ]]; then OWNED_SKILLS+=("$(basename "$s")"); fi
  done
fi

echo "Removing ${#OWNED_SKILLS[@]} manifest-owned skills from ${#DESTINATIONS[@]} destinations..."

for dest in "${DESTINATIONS[@]}"; do
  echo "Processing destination: $dest"
  if [[ ! -d "$dest" ]]; then continue; fi

  for skill in "${OWNED_SKILLS[@]}"; do
    target="$dest/$skill"
    if [[ -d "$target" || -L "$target" ]]; then
      if [[ "$DRY_RUN" -eq 1 ]]; then
        echo "  - [DRY-RUN] Would remove: $target"
      else
        rm -rf "$target"
        echo "  - Removed: $skill"
      fi
    fi
  done
done

if [[ "$DRY_RUN" -eq 0 ]]; then
  rm -f "$STATE_FILE"
  echo ""
  echo "[OK] Successfully uninstalled Billy-Skill skills and cleaned state file."
else
  echo ""
  echo "[DRY-RUN] Complete. Zero files deleted."
fi
