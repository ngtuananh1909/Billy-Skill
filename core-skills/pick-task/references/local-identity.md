# Local Identity & Project Context Specification (`.agent/member.local.yaml`)

## Overview

Each developer operating on a project workspace must maintain a local, uncommitted identity profile at `.agent/member.local.yaml`.
This profile defines **which project** the member is working on, **who** is claiming tasks and signing off on approvals, and **which AI agent** they use.

## File Location

```text
.agent/member.local.yaml
```

This file resides in the workspace root or repository root and **MUST NEVER BE COMMITTED TO GIT** (add `.agent/*.local.yaml` to `.gitignore`).
Shared team & project configuration lives in the committed `.agent/team.yaml` (created by `ba-forge` or Step 0 Scan-and-Ask).

## Schema

```yaml
project_name: "<Project Name>"
project_slug: "<project-slug>"
member_id: "<member_id>"
display_name: "<Display Name>"
role: "<Backend | Frontend | AI Engineer | Mobile | QA | DevOps | Tech Lead>"
ai_agent: "<antigravity | claude | codex | cursor | gemini>"
```

## Mandatory Scan-and-Ask Rule (Zero Silent Fallbacks)

1. **If `.agent/team.yaml` is missing:**
   - **NEVER silently fall back to hardcoded project defaults or assume repo/team names.**
   - Run `python3 <skill-root>/scripts/workspace_state.py --scan --workspace <workspace-root>` to inspect actual git repositories, docs directories, and frameworks on disk.
   - Ask the user to confirm `project_name`, `project_slug`, `docs_root`, `kb_root` (optional), `topology`, `repositories` (`name`, `path`, `role`, `gates`), and `members`, then write `.agent/team.yaml` immediately.
2. **If `.agent/member.local.yaml` is missing (or lacks `project_name` / `member_id`):**
   - Read `project_name`, `project_slug`, and `members` from `.agent/team.yaml`.
   - Ask the user once to select/confirm their member entry (or supply their details if not listed) and active `ai_agent`.
   - Write `.agent/member.local.yaml` immediately and proceed without repeating the prompt.

## Editing / Switching Identity or Project

To switch identity or project context, edit `.agent/member.local.yaml` or delete it to trigger the bootstrap prompt on the next `pick-task` / `auto-task` invocation.
