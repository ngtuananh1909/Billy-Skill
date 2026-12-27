---
name: create-task
version: "2.0.0"
description: "Create a collision-free ad-hoc task (bug, hotfix, backlog, or chore) in agent-work/TASKS.md under the Ad-hoc Backlog / Hotfix / Bugs section with 18-column schema. Dry-run by default; requires user confirmation before --apply."
compatibility: "Requires Python 3.10+ and a project task ledger configured in .agent/team.yaml."
---

# create-task — Collision-Free Ad-hoc Task Creator

**Portability:** Standard Agent Skills workflow skill. Resolve `<skill-root>` as the absolute directory containing this `SKILL.md`, and run `<skill-root>/scripts/new_id.py` by absolute path.

Use `create-task` whenever a bug, urgent hotfix, unplanned backlog item, or chore appears mid-sprint so teammates never collide on sequential task numbers.

---

## Step 0: Skill Version Gate (Mandatory)

Before executing any task-ledger action, verify this skill matches the local `MANIFEST.json` and (when online) `origin/main`:

```bash
python3 <skill-root>/../../resources/scripts/check_skill_version.py \
  --skill create-task \
  --installed-skill-md <skill-root>/SKILL.md
```

- If Tier 1 or Tier 2 reports a mismatch, **STOP** and instruct the user in plain Vietnamese to run `./update.sh` (Linux/macOS) or `.\update.ps1` (Windows) — or `git pull && ./update.sh` when `origin/main` is newer.
- If the network check emits `OFFLINE_WARNING` and Tier 1 passed, continue and mention the warning in chat.

---

## Shared References

- **Communication & 3-option questions:** [`resources/references/communication-and-questions.md`](../../resources/references/communication-and-questions.md) — technical artifacts stay in English; chat updates use **Đã chốt gì?** / **Sắp làm gì tiếp theo?** / **Cần bạn duyệt / Rủi ro?**.
- **Selective BMAD pairing:** [`resources/references/bmad-pairing.md`](../../resources/references/bmad-pairing.md) — pair with `bmad-correct-course` (impact assessment) and `bmad-sprint-planning` (readiness/tracking) only when the new ad-hoc item changes sprint scope or dependencies.

---

## Supported Ad-hoc Task Types

| `--type` | Generated ID Format | When to use |
|---|---|---|
| `bug` | `TASK-BUG-YYYYMMDD-<hex4>` | Defect found in testing, UAT, or review. |
| `hotfix` | `TASK-HF-YYYYMMDD-<hex4>` | Urgent production or blocking regression fix. |
| `backlog` | `TASK-AD-YYYYMMDD-<hex4>` | New feature/improvement deferred or added mid-sprint. |
| `chore` | `TASK-CH-YYYYMMDD-<hex4>` | Maintenance, refactor, docs, or tooling cleanup. |

IDs use 4 random lowercase hex digits checked against every existing `TASK-...` ID in `TASKS.md`, so parallel branches rarely collide and retries prevent duplicates.

---

## Workflow

### 1. Clarify Scope (If Needed)
- Check `<workspace-root>/.agent/team.yaml` to locate `<docs_root>/agent-work/TASKS.md`.
- If type, target repo, sprint impact, or dependencies are ambiguous, ask the user in plain Vietnamese using **Vấn đề → 3 hướng giải quyết (A/B/C) → Đề xuất** before running `--apply`.
- If the task affects current sprint commitments, optionally read `bmad-skills/bmad-correct-course/SKILL.md` (and `bmad-sprint-planning/SKILL.md` if re-balancing sprint load). Record `FALLBACK_USED` if unavailable.

### 2. Dry-Run Preview (Default)
Run without `--apply` first:

```bash
python3 <skill-root>/scripts/new_id.py \
  --type <bug|hotfix|backlog|chore> \
  --tasks-file <docs_root>/agent-work/TASKS.md \
  --repo <Repo> \
  --title "<Concise English description>" \
  --desc-vi "<Short Vietnamese detail & expected output>" \
  --depends-on "<TASK-... or None>" \
  --assignee "<member_id or —>" \
  --sprint "<S1..S8 or Ad-hoc>" \
  --manual-test "<1-2 actionable Vietnamese verification steps>" \
  --json
```

### 3. Human Confirmation Gate
Present the generated ID, proposed 18-column row, target section (`## Ad-hoc Backlog / Hotfix / Bugs`), and sprint impact in plain Vietnamese using the 3-part format (**Đã chốt gì?** / **Sắp làm gì tiếp theo?** / **Cần bạn duyệt / Rủi ro?**). **STOP** until the user confirms.

### 4. Apply Entry
After explicit user approval, re-run the command with `--apply`. The script:
- Appends the 18-column row strictly under `## Ad-hoc Backlog / Hotfix / Bugs`.
- Creates that section and the 18-column table header automatically if absent.
- Never edits or deletes existing Epic rows or `DONE` records.

### 5. Hand-off
Report the created `TASK-...` ID and note that it can be picked up with `pick-task <TASK-ID>` (or discovered via `auto-task --epic ADHOC`). Do **not** commit or push automatically.
