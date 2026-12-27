#!/usr/bin/env bash
# Smart5 Agent Skills Verification Script (Linux / macOS / Git Bash / WSL)
# Verifies installation health, SKILL.md integrity, rule sync, and multi-agent readiness.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
VERSION_CHECK_SCRIPT="$SCRIPT_DIR/resources/scripts/check_skill_version.py"
CHECK_VERSION_ONLY=0

for arg in "$@"; do
  case "$arg" in
    --check-version)
      CHECK_VERSION_ONLY=1
      ;;
    *)
      echo "Unknown option: $arg" >&2
      echo "Usage: $0 [--check-version]" >&2
      exit 2
      ;;
  esac
done

run_repo_version_check() {
  if [[ -f "$VERSION_CHECK_SCRIPT" ]]; then
    echo "Checking repo skill versions against MANIFEST.json..."
    if ! python3 "$VERSION_CHECK_SCRIPT" --check-repo; then
      echo "  [FAIL] Repo skill version check failed"
      return 1
    fi
    echo "  [PASS] Repo skill versions match MANIFEST.json"
  else
    echo "  [FAIL] Missing version checker script: $VERSION_CHECK_SCRIPT"
    return 1
  fi
  return 0
}

if [[ "$CHECK_VERSION_ONLY" -eq 1 ]]; then
  run_repo_version_check
  exit $?
fi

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

CORE_SKILLS=()
MANIFEST_PATH="$SCRIPT_DIR/MANIFEST.json"
if [[ -f "$MANIFEST_PATH" ]]; then
  while IFS= read -r sname; do
    if [[ -n "$sname" ]]; then
      CORE_SKILLS+=("$sname")
    fi
  done < <(python3 -c "import json; data=json.load(open('$MANIFEST_PATH')); [print(s['name']) for s in data.get('skills', []) if s.get('name')]" 2>/dev/null || true)
fi

if [[ ${#CORE_SKILLS[@]} -eq 0 ]]; then
  CORE_SKILLS=(
    "pick-task"
    "audit-task"
    "audit-epic"
    "safe-git-pr"
    "code-audit"
    "code-review"
    "find-skill"
    "jira-sync"
    "project-init"
    "project-orchestrator"
    "project-skill-creator"
    "auto-task"
    "ba-forge"
    "create-task"
    "review-pr"
  )
fi

TOTAL_CHECKS=0
PASSED_CHECKS=0
FAILED_CHECKS=0
SKIPPED_DESTS=0

# Repo-level SemVer check (core-skills/*/SKILL.md vs MANIFEST.json)
TOTAL_CHECKS=$((TOTAL_CHECKS + 1))
if run_repo_version_check; then
  PASSED_CHECKS=$((PASSED_CHECKS + 1))
else
  FAILED_CHECKS=$((FAILED_CHECKS + 1))
fi

for dest in "${DESTINATIONS[@]}"; do
  echo ""
  echo "Verifying destination: $dest"
  if [[ ! -d "$dest" ]]; then
    echo "  [SKIP] Directory does not exist: $dest (agent not installed or skipped)"
    SKIPPED_DESTS=$((SKIPPED_DESTS + 1))
    continue
  fi

  # Detect read-only sandbox mount containing no core skills from this package
  if [[ ! -w "$dest" ]]; then
    any_present=0
    for skill in "${CORE_SKILLS[@]}"; do
      if [[ -d "$dest/$skill" ]]; then
        any_present=1
        break
      fi
    done
    if [[ $any_present -eq 0 ]]; then
      echo "  [WARN] Destination is read-only in this environment and contains no package skills: $dest (verify directly on host shell)"
      SKIPPED_DESTS=$((SKIPPED_DESTS + 1))
      continue
    fi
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
    if ! grep -Eq "^name:[[:space:]]*$skill([[:space:]]|$)" "$s_md"; then
      echo "  [FAIL] SKILL.md name mismatch in: $skill"
      FAILED_CHECKS=$((FAILED_CHECKS + 1))
      continue
    fi

    echo "  [PASS] $skill (healthy)"
    PASSED_CHECKS=$((PASSED_CHECKS + 1))
  done
done

# Informational check for global Antigravity swarm rule sync
REPO_RULE="$SCRIPT_DIR/config/rules/swarm-model-routing.md"
INSTALLED_RULE="$USER_HOME/.gemini/config/rules/swarm-model-routing.md"
if [[ -f "$REPO_RULE" && -f "$INSTALLED_RULE" ]]; then
  echo ""
  if diff -q "$REPO_RULE" "$INSTALLED_RULE" >/dev/null 2>&1; then
    echo "Global rule sync: [PASS] swarm-model-routing.md matches repo"
  else
    echo "Global rule sync: [WARN] $INSTALLED_RULE differs from $REPO_RULE (re-run ./install.sh or ./update.sh)"
  fi
fi

# Informational CLI presence check
echo ""
echo "Detected Agent CLIs on PATH:"
for cli in gemini cursor claude codex; do
  if command -v "$cli" >/dev/null 2>&1; then
    echo "  - $cli: $(command -v "$cli")"
  else
    echo "  - $cli: not installed"
  fi
done

echo ""
echo "=========================================================="
echo "Verification Summary: $PASSED_CHECKS/$TOTAL_CHECKS checks passed ($SKIPPED_DESTS destinations skipped/read-only)."
if [[ $FAILED_CHECKS -gt 0 ]]; then
  echo "Status: FAILED ($FAILED_CHECKS failures)"
  exit 1
elif [[ $TOTAL_CHECKS -eq 0 ]]; then
  echo "Status: FAILED (0 skill checks ran)"
  exit 1
else
  echo "Status: ALL CHECKS PASSED"
  exit 0
fi
