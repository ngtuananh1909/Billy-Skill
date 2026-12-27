# Antigravity TWG CLI Adapter Instructions

**Version:** 1.0.0  
**Target Environment:** Antigravity (App, IDE, CLI) with `atlassian-twg-cli`  
**Site:** `<YOUR_SITE>.atlassian.net`  
**Target Project:** `<PROJECT_KEY>`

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
  twg jira workitem query --jql "project = <PROJECT_KEY> AND labels = 'source-task-<normalized-task-id>'" -o json
  ```
- **Get specific issue**:
  ```bash
  twg jira workitem get <PROJECT_KEY>-101 -o json
  ```

### 2.2 Updating Issues (`jira.update`)
- Execute field update:
  ```bash
  twg jira workitem update --id <PROJECT_KEY>-101 --field "Planned Owner=<owner>"
  ```
- Read-after-write verification:
  ```bash
  twg jira workitem get <PROJECT_KEY>-101 -o json
  ```

### 2.3 Transitions (`jira.transition`)
- Discover transition ID:
  ```bash
  twg jira workitem transitions list --id <PROJECT_KEY>-101 -o json
  ```
- Execute transition:
  ```bash
  twg jira workitem transition --id <PROJECT_KEY>-101 --transition-id <ID>
  ```
- Verify status change:
  ```bash
  twg jira workitem get <PROJECT_KEY>-101 --agent-fields "status"
  ```

---

## 3. Strict Scope & Boundaries
- Only `jira-sync apply <approved-run-id>` run by the main agent may write.
- Subagents are strictly read-only.
- Other skills (`pick-task`, `audit-task`, `safe-git-pr`, etc.) never invoke `twg`.
