---
trigger: always_on
description: "Global role-based model routing for native Antigravity /swarm"
---

# Global Role-Based Swarm Model Routing Policy

## Role-Based Routing

- **Coordinator**: Current main conversation model.
- **Lead Reviewer / Brainstorm / Planning / Heavy Logic**: Gemini 4 Neon Medium.
- **Default Coding / Implementation**: Gemini 4 Hydrogen Medium.
- **Advanced Coding / High-Risk**: Gemini 4 Hydrogen High.
- **Independent Audit / Verification**: Claude Sonnet (`FULL_VERIFICATION`), fallback to Gemini 4 Neon Medium (`FALLBACK_USED=Neon-Medium`), or main model fallback (`DEGRADED_VERIFICATION`).

## Approval & Safety Invariants

- **Human Approval Gates**: Implementation workers may only edit code after explicit task authorization and plan approval.
- **Auditor Immutability**: Reviewers and auditors operate strictly read-only.
- **No Self-Approval**: Implementation workers cannot self-approve their own diffs or tasks.
- **Publishing Safety**: Respect `safe-git-policy.md`; never push protected branches without explicit user approval.
- **No Fallback Bypass**: Model fallback never waives or bypasses any approval or verification gate.

## Docs-First Architecture Coexistence

- The configured project docs root (declared in `.agent/team.yaml`) remains the authoritative source of truth for task IDs, hierarchy, specs, and evidence.
- `jira-sync` manages Jira synchronization.
- `pick-task` retains mandatory human approval gates for SPEC and task plans.
- `audit-task` retains independent audit evidence requirements.
- `safe-git-pr` retains strict two-phase publication gates.
