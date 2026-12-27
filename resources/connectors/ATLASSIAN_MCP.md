# Atlassian MCP Runtime Connector Instructions

**Version:** 1.0.0  
**Target Environments:** Claude Code, Cursor, Codex, Gemini CLI, Antigravity (with Atlassian MCP Server)

This document describes how `jira-sync` executes capability operations when the **Official Atlassian MCP** server is active in the agent environment.

---

## 1. Prerequisites and Discovery

1. The user must have authenticated the Atlassian MCP server via OAuth in their agent configuration.
2. The agent dynamically discovers MCP tools by inspecting the tool namespace. Common names:
   - `mcp__atlassian__jira_get_issue` / `atlassian:jira_get_issue`
   - `mcp__atlassian__jira_search_issues` / `atlassian:jira_search_issues`
   - `mcp__atlassian__jira_create_issue` / `atlassian:jira_create_issue`
   - `mcp__atlassian__jira_update_issue` / `atlassian:jira_update_issue`
   - `mcp__atlassian__jira_transition_issue` / `atlassian:jira_transition_issue`
3. If tool names differ, discover dynamically; do not hardcode rigid tool signatures.

---

## 2. Operation Mapping

### 2.1 Reading Issues (`jira.read`)
- **Query by task label**:
  `project = <PROJECT_KEY> AND labels = "source-task-<normalized-task-id>"`
- Fetch issue summary, status, assignee, planned owner, description, labels.

### 2.2 Proposing Creations (`jira.create`)
- Ensure issue type follows explicit docs hierarchy (Epic for `E<XX>`, Story or Sub-task for tasks).
- Attach labels: `project-task`, `source-task-<normalized-task-id>`, `epic-<epic-code>`.
- Set managed Description containing canonical task reference and evidence links.

### 2.3 Applying Updates & Transitions (`jira.update`, `jira.transition`)
- Permitted ONLY in `jira-sync apply <approved-run-id>` executed by the main agent.
- Transition issue using the target transition matching `config/docs-jira-status-map.json`.
- Execute immediate read-after-write verification.
- Stop on first failure; report partial execution state.

---

## 3. Fallback & Boundaries
- If MCP returns 401/403 or network error, stop `jira-sync` and report.
- Unavailability of MCP NEVER halts or degrades `pick-task`, `audit-task`, or other development workflows.
