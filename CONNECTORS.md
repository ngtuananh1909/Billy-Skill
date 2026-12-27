# Atlassian Connectors & Integration Guide

Billy-Skill integrates with Atlassian Jira using a **capability-based abstraction** that eliminates third-party library dependencies, prevents credential leakage, and maintains strict docs-first boundaries.

---

## 1. Connector Priority Sequence

When `jira-sync` executes, it discovers connectors in the following priority:

```mermaid
flowchart TD
    Start["jira-sync Invocation"] --> CheckMCP{"Atlassian MCP Active?"}
    CheckMCP -- Yes --> UseMCP["Use Atlassian MCP Tools"]
    CheckMCP -- No --> CheckTWG{"Antigravity TWG CLI Installed?"}
    CheckTWG -- Yes --> UseTWG["Use TWG CLI Adapter"]
    CheckTWG -- No --> Fallback["NO_CONNECTOR_FALLBACK"]
```

1. **Official Atlassian MCP Tools**: Used when running in agent environments (Claude, Cursor, Antigravity) with an active Atlassian MCP server authenticated via user OAuth.
2. **Antigravity TWG CLI Adapter**: Used when running inside Antigravity with the Atlassian Teamwork Graph CLI (`twg doctor` authenticated).
3. **No Connector Fallback**: When offline or unauthenticated, `jira-sync` halts cleanly and reports diagnostic status. **Normal repository development skills are completely unaffected.**

---

## 2. Capabilities Contract

| Operation | Purpose | Write Guard |
| :--- | :--- | :--- |
| `jira.read` | Retrieve issue details or query JQL | Read-only |
| `jira.create` | Create new Story or Sub-task mirror | `jira-sync apply` only |
| `jira.update` | Update Planned Owner or fields | `jira-sync apply` only |
| `jira.transition` | Advance Jira Kanban status | `jira-sync apply` only |

---

## 3. Strict Security Boundaries

- **Zero Stored Credentials**: No OAuth tokens, client secrets, API tokens, or passwords are ever stored in `<skill-repo>`, `<docs-repo>`, or logs.
- **Read-After-Write Verification**: Every write operation is immediately read back from Jira to verify state before updating documentation indexes.
- **Stop on First Error**: On any failure, the apply process halts immediately without auto-rollback, recording partial progress in `audit.log`.
