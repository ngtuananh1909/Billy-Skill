# Antigravity TWG CLI Adapter Instructions

**Version:** 1.0.0  
**Target Environment:** Antigravity (App, IDE, CLI) with `atlassian-twg-cli`  
**Site:** `billy-workspace-123.atlassian.net`  
**Target Project:** `SMART5`

This document specifies how `jira-sync` maps capability operations through the **Atlassian Teamwork Graph CLI (`twg`)** in Antigravity when native MCP tools are not registered.

---

## 1. Prerequisites and Discovery

1. Check if `twg` binary is available in `PATH` or `~/.local/bin/twg`.
2. Verify authentication with `twg doctor`.
3. Use `-o json` for deterministic machine-readable output.

---

## 2. Command Mappings

### 2.1 Reading Issues (`jira.read`)
- **Query task by source label**:
  ```bash
  twg jira workitem query --jql "project = SMART5 AND labels = 'source-task-<normalized-task-id>'" -o json
  ```
- **Get specific issue**:
  ```bash
  twg jira workitem get SMART5-101 -o json
  ```

### 2.2 Updating Issues (`jira.update`)
- Execute field update:
  ```bash
  twg jira workitem update --id SMART5-101 --field "Planned Owner=Billy"
  ```
- Read-after-write verification:
  ```bash
  twg jira workitem get SMART5-101 -o json
  ```

### 2.3 Transitions (`jira.transition`)
- Discover transition ID:
  ```bash
  twg jira workitem transitions list --id SMART5-101 -o json
  ```
- Execute transition:
  ```bash
  twg jira workitem transition --id SMART5-101 --transition-id <ID>
  ```
- Verify status change:
  ```bash
  twg jira workitem get SMART5-101 --agent-fields "status"
  ```

---

## 3. Strict Scope & Boundaries
- Only `jira-sync apply <approved-run-id>` run by the main agent may write.
- Subagents are strictly read-only.
- Other skills (`pick-task`, `audit-task`, `safe-git-pr`, etc.) never invoke `twg`.
