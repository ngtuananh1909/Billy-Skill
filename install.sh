#!/usr/bin/env bash
set -euo pipefail

# Smart5 Multi-Agent Skills Installer (Git Bash / WSL / Linux / macOS)
# Installs pick-task, audit-task, safe-git-pr, code-review, code-audit, project-orchestrator, project-init, project-skill-creator, and BMAD skills.

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"

echo "=========================================================="
echo "   Smart5 Multi-Agent Skills Installer                    "
echo "=========================================================="

# Resolve target home directory across Unix and Git Bash on Windows
USER_HOME="${HOME}"
if [[ -n "${USERPROFILE:-}" && "${OSTYPE:-}" == "msys" ]]; then
  # On Git Bash, convert C:\Users\... to /c/Users/...
  USER_HOME="$(cygpath -u "$USERPROFILE" 2>/dev/null || echo "$HOME")"
fi

DESTINATIONS=(
  "$USER_HOME/.gemini/config/skills"
  "$USER_HOME/.gemini/antigravity-cli/skills"
  "$USER_HOME/.agents/skills"
  "$USER_HOME/.claude/skills"
  "$USER_HOME/.cursor/skills"
)

# 1. Check Prerequisites
echo ""
echo "[1/5] Kiem tra moi truong he thong..."

if command -v git >/dev/null 2>&1; then
  echo "  [OK] Git: $(git --version)"
else
  echo "  [CANH BAO] Khong tim thay Git!" >&2
fi

PYTHON_BIN=""
for bin in python3 python py; do
  if command -v "$bin" >/dev/null 2>&1; then
    ver="$("$bin" --version 2>&1)"
    if echo "$ver" | grep -qiE "python 3\.(1[0-9]|[2-9][0-9])"; then
      PYTHON_BIN="$bin"
      echo "  [OK] Python: $ver (su dung '$bin')"
      break
    fi
  fi
done

if [[ -z "$PYTHON_BIN" ]]; then
  echo "  [CANH BAO] Khong tim thay Python 3.10+ trong PATH. pick-task can Python 3.10+ de chay validator." >&2
fi

HAS_NPX=0
if command -v npx >/dev/null 2>&1; then
  HAS_NPX=1
  echo "  [OK] npx: v$(npx --version)"
else
  echo "  [THONG TIN] Khong tim thay npx/Node.js. Bo qua buoc cai dat skill ngoai."
fi

# 2. Copy Core Skills
echo ""
echo "[2/5] Cai dat bo ky nang Core Smart5 vao cac Agent..."
CORE_SOURCE="$SRC/core-skills"
if [[ ! -d "$CORE_SOURCE" ]]; then
  echo "Khong tim thay thu muc core-skills tai: $CORE_SOURCE" >&2
  exit 1
fi

for dest in "${DESTINATIONS[@]}"; do
  mkdir -p "$dest"
  echo "  -> Dang copy vao: $dest"
  for skill_dir in "$CORE_SOURCE"/*; do
    if [[ -d "$skill_dir" ]]; then
      skill_name="$(basename "$skill_dir")"
      target="$dest/$skill_name"
      rm -rf "$target"
      cp -r "$skill_dir" "$target"
    fi
  done
done
echo "  [OK] Da cai dat 8 core skills (pick-task, audit-task, safe-git-pr, ...) thanh cong!"

# 3. Copy BMAD Skills
echo ""
echo "[3/5] Cai dat bo ky nang BMAD..."
BMAD_SOURCE="$SRC/bmad-skills"
if [[ -d "$BMAD_SOURCE" ]]; then
  for dest in "${DESTINATIONS[@]}"; do
    mkdir -p "$dest"
    for skill_dir in "$BMAD_SOURCE"/*; do
      if [[ -d "$skill_dir" ]]; then
        skill_name="$(basename "$skill_dir")"
        target="$dest/$skill_name"
        rm -rf "$target"
        cp -r "$skill_dir" "$target"
      fi
    done
  done
  echo "  [OK] Da copy toan bo BMAD skills vao tat ca cac agent!"
else
  echo "  [BO QUA] Khong tim thay thu muc bmad-skills."
fi

# 4. Install External Skills via npx
echo ""
echo "[4/5] Cai dat external skills qua npx..."
if [[ "$HAS_NPX" -eq 1 ]]; then
  echo "  Dang cai dat find-skills (Vercel Labs)..."
  npx -y skills add vercel-labs/skills --skill find-skills -g || {
    echo "  [CANH BAO] Cai dat npx skills that bai hoac bi chan mang. Co the bo qua hoac thu lai sau."
  }
else
  echo "  [BO QUA] Khong co npx/Node.js."
fi

# 5. Member Identity Setup
echo ""
echo "[5/5] Cau hinh danh tinh thanh vien Smart5 (.agent/member.local.yaml)..."
CURRENT_REPO_AGENT_DIR="$(pwd)/.agent"
IDENTITY_FILE="$CURRENT_REPO_AGENT_DIR/member.local.yaml"

if [[ -f "$IDENTITY_FILE" ]]; then
  echo "  [OK] Da tim thay file danh tinh ton tai: $IDENTITY_FILE"
  cat "$IDENTITY_FILE"
else
  echo "Chon danh tinh cua ban trong doi Smart5:"
  echo "  1) DuyTan  (AI Engineer - Phu trach E08, E11, E16, Model Evaluation & RAG)"
  echo "  2) TanPhat (Frontend - Phu trach toan bo Frontend, UI Shell, Accessibility)"
  echo "  3) Billy   (Tech Lead / Backend - Phu trach Backend, DB, Gateway, Review PR)"
  echo "  4) Bo qua buoc nay"
  read -r -p "Nhap lua chon cua ban [1-4]: " choice || choice="4"

  member_content=""
  case "$choice" in
    1)
      member_content="member_id: duytan
display_name: DuyTan
role: AI Engineer"
      ;;
    2)
      member_content="member_id: tanphat
display_name: TanPhat
role: Frontend"
      ;;
    3)
      member_content="member_id: billy
display_name: Billy
role: Tech Lead"
      ;;
    *)
      echo "  [BO QUA] Chua tao member.local.yaml."
      ;;
  esac

  if [[ -n "$member_content" ]]; then
    mkdir -p "$CURRENT_REPO_AGENT_DIR"
    echo "$member_content" > "$IDENTITY_FILE"
    echo "  [OK] Da tao thanh cong: $IDENTITY_FILE"
    echo "  (Luu y: File nay khong bao gio duoc commit vao Git!)"
  fi
fi

echo ""
echo "=========================================================="
echo "  HOAN TAT CAI DAT SKILLS!                                "
echo "=========================================================="
echo "Cac ky nang da san sang su dung:"
echo "  - pick-task <TASK-ID>  : Nhan va bat dau task"
echo "  - audit-task <TASK-ID> : Kiem toan commit truoc khi publish"
echo "  - safe-git-pr          : Day code an toan 2 pha"
echo "  - code-review          : Review chat luong ma nguon"
echo ""
