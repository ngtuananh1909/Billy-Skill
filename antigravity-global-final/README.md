# Antigravity Global Rules — Consolidated Workflow

This export reconciles the user-uploaded `GEMINI(3).md`, `AGENTS(2).md`, and `swarm-model-routing.md` without deleting their originals. The `backups/user-uploaded-originals/` directory contains byte-for-byte copies of the three uploaded files. **These are not backups of the user's live home directory**; the install script backs up live files on the user's machine when run with `--apply`.

## Main decisions

- Coordinator = **current selected main model**. Hydrogen High is **not required**; Hydrogen Medium suits frequent routine coordination; High remains an option for complex orchestration.
- Code: Flash 3.8 High (LIGHT), Hydrogen Medium (default), Hydrogen High (HEAVY/CRITICAL).
- Conditional Argon High for architecture, plans, sensitive contract changes or deviations; no mandatory Argon review of every task.
- Independent `/audit-task`: Sonnet primary. Audit LOW/MEDIUM/HIGH by task risk/depth, and request matching reasoning level only if runtime supports it. Neon High is conditional fallback with observable quota capacity; unknown quota => `AUDIT_PENDING` by default.
- If Sonnet + Neon cannot audit, Coordinator **proposes** Codex `/audit-task` and **waits for user permission**. An adequately independent, evidence-backed Codex audit may satisfy CRITICAL gate (unless project-specific policy is stricter). Main model self/fallback reviews are `DEGRADED_VERIFICATION`, never independent PASS.
- Independent `/audit-epic` belongs to Codex by default.
- Maximum **four simultaneously active worker/subagent sessions**, including coder, reviewer and auditor, not counting parent Coordinator.
- Preserve specification/plan approvals, publishing restrictions and Personal-Context Bootstrap verbatim.

## Install on your Linux workstation

1. Extract this bundle. Inspect `GEMINI.md`, `AGENTS.md`, `config/rules/swarm-model-routing.md`.
2. Run `bash install.sh --check` to preview targets and any other rules.
3. Run `bash install.sh --apply` only when ready. It first backs up existing files into `~/.gemini/backups/antigravity-rules-<timestamp>-<random>/`, then copies the three new files.
4. Review *other* loaded rules, e.g. `~/.gemini/config/rules/safe-git-policy.md`, any project `AGENTS.md` / `GEMINI.md` and `~/.gemini/AGENTS.override.md` if present; this bundle never modifies them.
5. Open a **new Antigravity session** and confirm the actual global rules have loaded.

The bundle does **not** modify your actual `~/.gemini` in this execution environment.

## Read-only smoke test prompt

> Read the active global rules and all task-specific project rules. Do not edit files or spawn implementation workers. Report which loaded file owns each policy, the selected Coordinator's actual model, requested Developer/Reviewer/Auditor model family and available efforts. Check for conflicting global rules. Propose three *read-only* independent native `/swarm` assignments (model selection visible in roster) and stop for my approval before launching. Do not claim anything ran without roster/board evidence.

## Later approved execution test

In a throwaway repo with two disjoint file scopes, use native `/swarm` to assign two coding workers after approval. Inspect actual model IDs, file diffs and tests; audit a stable snapshot with a read-only Sonnet worker at an appropriate level. Repeat a simulated no-Sonnet fallback policy test (clearly labeled simulation). Confirm the worker count never exceeds four and no Git publishing action occurs without approval.

## Notes

Antigravity rules are cumulative, not replacement-based. The canonical routing rule may coexist with other global and workspace rules only when they are consistent. A Markdown rule guides model selection but cannot force the model picker to switch an active parent model or guarantee worker availability/remaining quota.
