# No Connector Fallback Protocol (Offline Safe-Stop)

**Version:** 1.0.0  
**Trigger:** Neither Atlassian MCP nor Antigravity TWG CLI is operational, or Jira network access fails.

When no operational Jira connector is detected during a `jira-sync` invocation, adhere strictly to this protocol.

---

## 1. Safety Rules

1. **`jira-sync` stops cleanly**:
   - In dry-run mode (`jira-sync`, `jira-sync all`, `jira-sync <TASK-ID>`, `jira-sync reconcile`): report connector unavailable, explain missing capabilities, and exit cleanly without error or disk pollution.
   - In apply mode (`jira-sync apply <run-id>`): refuse to execute without a verified live connector; report `APPLY_HALTED_NO_CONNECTOR`.
2. **Normal development is NEVER blocked**:
   - `pick-task`, `audit-task`, `safe-git-pr`, `code-audit`, `code-review`, `project-orchestrator`, `project-init`, and `project-skill-creator` do NOT depend on Jira.
   - All development continues uninterrupted using `smart5-docs` as the single canonical source of truth.
3. **No synthetic Jira states**:
   - Never invent mock Jira issue keys, fake user accounts, or claim sync succeeded when offline.

---

## 2. Diagnostic Reporting

When `jira-sync` is executed without an active connector, emit:

```markdown
### [INFO] Jira Connector Offline / Unavailable
- Target Site: https://billy-workspace-123.atlassian.net (SMART5)
- Connector Status: Neither Atlassian MCP nor Antigravity TWG CLI detected.
- Effect: jira-sync dry-run / sync cannot inspect remote Jira state.
- Note: smart5-docs remains the single canonical source of truth. All local task workflows (pick-task, audit-task, safe-git-pr) remain fully operational.
```
