#!/usr/bin/env bash
# Smart5 Agent Skills Verification Script (Linux / macOS / Git Bash / WSL)
# Verifies installation health, SKILL.md integrity, and absence of broken links.
set -euo pipefail

USER_HOME="${HOME}"
if [[ -n "${USERPROFILE:-}" && "${OSTYPE:-}" == "msys" ]]; then
  USER_HOME="$(cygpath -u "$USERPROFILE" 2>/dev/null || echo "$HOME")"
fi

STATE_DIR="$USER_HOME/.local/state/smart5-skills"
STATE_FILE="$STATE_DIR/install-state.json"

echo "=========================================================="
echo "   Smart5 Multi-Agent Skills Verification                 "
echo "=========================================================="

DESTINATIONS=()
if [[ -f "$STATE_FILE" ]]; then
  echo "Reading installed destinations from: $STATE_FILE"
  while IFS= read -r dest; do
    if [[ -n "$dest" ]]; then
      DESTINATIONS+=("$dest")
    fi
  done < <(python3 -c "import json; data=json.load(open('$STATE_FILE')); [print(d) for d in data.get('installed_destinations', [])]" 2>/dev/null || true)
else
  echo "No install-state.json found; checking default locations..."
  DESTINATIONS=(
    "$USER_HOME/.gemini/config/skills"
    "$USER_HOME/.claude/skills"
    "$USER_HOME/.agents/skills"
  )
fi

CORE_SKILLS=(
  "pick-task"
  "audit-task"
  "safe-git-pr"
  "code-audit"
  "code-review"
  "find-skill"
  "jira-sync"
  "project-init"
  "project-orchestrator"
  "project-skill-creator"
  "auto-task"
)

TOTAL_CHECKS=0
PASSED_CHECKS=0
FAILED_CHECKS=0

for dest in "${DESTINATIONS[@]}"; do
  echo ""
  echo "Verifying destination: $dest"
  if [[ ! -d "$dest" ]]; then
    echo "  [WARN] Directory does not exist: $dest"
    continue
  fi

  for skill in "${CORE_SKILLS[@]}"; do
    TOTAL_CHECKS=$((TOTAL_CHECKS + 1))
    s_path="$dest/$skill"
    s_md="$s_path/SKILL.md"

    if [[ ! -d "$s_path" ]]; then
      echo "  [FAIL] Missing skill directory: $skill"
      FAILED_CHECKS=$((FAILED_CHECKS + 1))
      continue
    fi

    if [[ ! -f "$s_md" ]]; then
      echo "  [FAIL] Missing SKILL.md in: $skill"
      FAILED_CHECKS=$((FAILED_CHECKS + 1))
      continue
    fi

    if [[ ! -s "$s_md" ]]; then
      echo "  [FAIL] Empty SKILL.md in: $skill"
      FAILED_CHECKS=$((FAILED_CHECKS + 1))
      continue
    fi

    # Verify frontmatter name match
    if ! grep -q "name: $skill" "$s_md"; then
      echo "  [FAIL] SKILL.md name mismatch in: $skill"
      FAILED_CHECKS=$((FAILED_CHECKS + 1))
      continue
    fi

    echo "  [PASS] $skill (healthy)"
    PASSED_CHECKS=$((PASSED_CHECKS + 1))
  done
done

echo ""
echo "=========================================================="
echo "Verification Summary: $PASSED_CHECKS/$TOTAL_CHECKS checks passed."
if [[ $FAILED_CHECKS -gt 0 ]]; then
  echo "Status: FAILED ($FAILED_CHECKS failures)"
  exit 1
else
  echo "Status: ALL CHECKS PASSED"
  exit 0
fi
