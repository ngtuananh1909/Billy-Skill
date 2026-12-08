# Smart5 Multi-Agent Skills

Standardized, portable agent skills toolkit for **Project Smart5** (NCKH-Ethostech), supporting Antigravity IDE, Claude Code, Cursor, Codex, and universal agent engines.

---

## 1. Architectural Philosophy: Docs-First Jira Mirror

Smart5 adopts a strict **Docs-First Architecture**:

1. **`smart5-docs` is the Single Canonical Source of Truth**:
   - Task ID, summary, explicit hierarchy (`E00`–`E17`), planned owner, lifecycle status, and evidence originate and reside in `smart5-docs`.
2. **Jira is a Downstream Synchronized Mirror**:
   - Synchronization direction is strictly `smart5-docs -> Jira`.
   - Jira edits are never imported into documentation.
3. **Skill Isolation & Non-Blocking Workflow**:
   - Only `jira-sync` interacts with Jira or Atlassian connectors.
   - Core development skills (`pick-task`, `audit-task`, `safe-git-pr`, etc.) operate completely independently of Jira. If Jira is offline or unconfigured, development continues uninterrupted.
4. **Dry-Run by Default**:
   - All standard `jira-sync` commands are dry-run only.
   - Live mutations require an exact, unexpired, explicitly approved Run ID (`jira-sync apply <approved-run-id>`).
5. **Main Agent Only Writer**:
   - Subagents are strictly read-only.
   - Only the primary agent applies Jira mutations, commits code, or requests human approval.

---

## 2. Core Skills Directory

| Skill | Semantic Intent | Role & Operational Invariants |
| :--- | :--- | :--- |
| `pick-task <TASK-ID>` | Claim and start task | Token-optimized scoped reading, atomic lock, SPEC and plan human approval gates, TDD implementation, local commit only. Never pushes. |
| `audit-task <TASK-ID>` | Audit exact local commit | Manual evidence-led audit of commit SHA across 22 domains. Classifies findings P0–P3, generates immutable report, returns PASS/FAIL. |
| `audit-epic <EPIC-ID>` | Audit entire Epic snapshot | Cross-repository, evidence-led audit of integrated snapshot on main. Verifies task ledger, AC traceability, cross-repo contracts, and craftsmanship before proposing EPIC_READY. |
| `safe-git-pr` | Two-phase Git publish | Scoped commit & feature branch push. Mandatory STOP turn. Pull Request created only after separate, explicit user approval. Never auto-merges. |
| `jira-sync` | Docs-first Jira mirror | Dry-run by default (`all`, `<TASK-ID>`, `reconcile`). Writes require approved run ID (`apply <run-id>`). Read-after-write verification, stop-on-first-error. |
| `find-skill` | Candidate skill discovery | Evaluates candidate skills via the 10-Point Candidate Gate. Strictly discovery only; no automatic installation. |
| `code-review` | Code quality review | High-signal read-only review against repository knowledge base and interface contracts. |
| `code-audit` | Comprehensive audit | Read-only repository audit across correctness, security, architecture, and tests. |
| `project-init` | Project context mapping | Analyzes workspace topology and creates persistent non-destructive context. |
| `project-orchestrator`| End-to-end goal runner | Coordinates multi-task workflows delegating to `pick-task` and `audit-task` without skipping gates. |
| `project-skill-creator`| Propose project skills | Discovers repetitive workflows and proposes project-specific skills after approval. |
| `auto-task`           | Member-scoped task loop | Scans `.agent/member.local.yaml` tasks with DONE dependencies and orchestrates `pick-task` -> `audit-task` -> `safe-git-pr` (supports `--auto`, `--dry-run`, `--epic`). |
| `ba-forge`            | Docs to BA, Tasks & UI | Ingests raw `docs/`, clarifies via `/grill-me` (scope, team, AI agents), outputs English PRD/FRD/SPEC/TASKS/DESIGN, verifies traceability, and generates Stitch UI via Stitch MCP. |

---

## 3. Cross-Platform Installation

The toolkit requires zero third-party dependencies and runs with native system shells.

### Linux / macOS / WSL / Git Bash
```bash
# Preview proposed actions (zero writes)
./install.sh --dry-run

# Install into user scope (all detected agents)
./install.sh

# Verify health
./verify.sh
```

### Windows (PowerShell 5.1+)
```powershell
# Preview proposed actions (zero writes)
.\install.ps1 -DryRun

# Install into user scope
.\install.ps1

# Verify health
.\verify.ps1
```

For advanced Windows configuration, see [WINDOWS.md](./WINDOWS.md).

---

## 4. Standard Development Cycle

1. **Claim and Plan**:
   ```text
   pick-task TASK-E00-006
   ```
   Agent reads scoped docs, proposes plan, and pauses for your approval.
2. **Implement & Test**:
   TDD implementation in local workspace. Local commit created upon completion.
3. **Audit**:
   ```text
   audit-task TASK-E00-006
   ```
   Agent verifies exact commit SHA across 22 domains. Must reach `PASS`.
4. **Publish**:
   ```text
   safe-git-pr
   ```
   Pushes feature branch, reports result, and pauses. Create PR only after you confirm.
5. **Mirror to Jira (Optional/Periodic)**:
   ```text
   jira-sync TASK-E00-006
   ```
   Generates dry-run plan. Apply after reviewing:
   ```text
   jira-sync apply <approved-run-id>
   ```

---

## 5. Security Invariants

- **Zero Secret Storage**: No OAuth tokens, API keys, or passwords stored in repository files or manifests.
- **Read-After-Write Verification**: Every Jira update is verified by immediate read-back before updating local mapping records.
- **Immutable Audit Trails**: Every audit and sync execution is logged append-only.
