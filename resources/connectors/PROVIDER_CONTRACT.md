# Jira Provider Capability Contract

**Version:** 1.0.0  
**Scope:** Smart5 Agent Skills — Docs-First Jira Mirror  
**Target Project:** `SMART5` (Software, Company-managed, Kanban)  
**Host Site:** `https://billy-workspace-123.atlassian.net`

This document defines the abstract instruction-level capability interface that coding agents fulfill when mirroring task state from `smart5-docs` to Jira. It contains **no hardcoded credentials, no OAuth tokens, and introduces no third-party Python Jira client dependencies**.

---

## 1. Core Architectural Invariants

1. **`smart5-docs` is the Authoritative Source of Truth**:
   - Task ID, summary, hierarchy, status, planned owner, and evidence originate exclusively in `smart5-docs`.
   - Direction is strictly `smart5-docs -> Jira`.
   - Jira edits are NEVER imported back into `smart5-docs`.
2. **Skill Isolation**:
   - Only `jira-sync` may interact with Jira or Atlassian connectors.
   - Core development skills (`pick-task`, `audit-task`, `safe-git-pr`, `code-audit`, `code-review`, `project-orchestrator`, `project-init`, `project-skill-creator`) MUST NOT call Jira.
   - Core development continues normally without interruption if Jira or the connector is unavailable.
3. **Main Agent Only Writer**:
   - Subagents are strictly read-only.
   - Only the main agent may apply a Jira plan, commit code, or request user approvals.
4. **Dry-Run by Default**:
   - All standard `jira-sync` invocations are dry-run only.
   - Jira writes require an exact, unexpired, previously generated and explicitly approved Run ID (`jira-sync apply <approved-run-id>`).

---

## 2. Connector Discovery Sequence

When `jira-sync` is invoked, the executing agent discovers capabilities in this exact priority order:

1. **Official Atlassian MCP Tools (Preferred)**:
   - Check for native Atlassian MCP tools in the agent runtime (`mcp__atlassian__*` or tools registered under an authenticated Atlassian MCP server).
   - If operational, follow `resources/connectors/ATLASSIAN_MCP.md`.
2. **Antigravity TWG CLI (Runtime-Specific Fallback Adapter)**:
   - If running inside Antigravity and the Atlassian Teamwork Graph CLI (`twg`) is installed and authenticated (`twg doctor` passes), follow `resources/connectors/ANTIGRAVITY_TWG.md`.
3. **No Connector Available (Safe Offline Fallback)**:
   - If neither connector is available:
     - Stop execution of `jira-sync`.
     - Output diagnostic report indicating connector absence.
     - Never fail other workspace development skills.
     - Follow `resources/connectors/NO_CONNECTOR_FALLBACK.md`.

---

## 3. Abstract Capabilities

Every connector adapter must fulfill these operations:

### 3.1 `jira.read`
- **Purpose**: Retrieve issue details or query issues via JQL.
- **Inputs**: Issue key or JQL query (e.g. `project = SMART5 AND labels = "source-task-e00-006"`).
- **Outputs**: Key, summary, issue type, status, planned owner, assignee, priority, labels, managed description, references.
- **Idempotency**: Strictly read-only.

### 3.2 `jira.create`
- **Purpose**: Create a new Epic, Story, or Sub-task mirror issue.
- **Pre-check**: Must verify mapping JSON, TRACEABILITY, stable source label `source-task-<id>`, and managed Description to prevent duplicate issues.
- **Inputs**: Project key, issue type, summary, managed description, custom fields, labels.
- **Constraint**: Allowed only during `jira-sync apply <approved-run-id>`.

### 3.3 `jira.update`
- **Purpose**: Update fields on an existing mirror issue.
- **Constraint**: Main agent only. Read-after-write verification is mandatory.

### 3.4 `jira.transition`
- **Purpose**: Transition an issue to match the mapped `smart5-docs` status per `config/smart5-docs-jira-status-map.json`.
- **Constraint**:
  - Main agent only.
  - Docs `DONE` maps to Jira `Done`. If evidence is incomplete, warn without substituting status or modifying docs.
  - Never auto-merge PRs or close without verified docs completion.

---

## 4. Safety & Verification Rules

1. **Zero Secret Storage**: Never log, commit, or persist tokens or passwords.
2. **Read-After-Write**: Immediately read back any created or updated issue to confirm Jira persistence.
3. **Stop on First Error**: On any write or verification failure, immediately halt, never auto-rollback, and report exact partial state.
4. **No Issue Deletion**: Never delete or purge Jira issues. Cancellation maps to `Cancelled`; deferral maps to `Paused`.
