# Local Identity Specification (`.agent/member.local.yaml`)

## Overview

Each developer operating on a clone of the Smart5 repositories must maintain a local, uncommitted identity profile.
This profile defines who is claiming tasks, signing off on specification and plan approvals, and submitting code for audit.

## File Location

```text
.agent/member.local.yaml
```

This file must reside in the workspace root or repository root and **MUST NEVER BE COMMITTED TO GIT**.
Every repository (`smart5-backend`, `smart5-frontend`, `smart5-gateway`, `smart5-AI`, `smart5-docs`) includes `.agent/*.local.yaml` in its `.gitignore`.

## Schema

```yaml
member_id: <billy | duytan | tanphat>
display_name: <Billy | DuyTan | TanPhat>
role: <Backend | AI Engineer | Frontend>
```

### Team Members Reference

| member_id | display_name | role | project_role | primary responsibilities |
|---|---|---|---|---|
| `billy` | Billy | Backend | Tech Lead | Epic SPECs, All/UAT tasks, non-AI backend, database, gateway, platform security, PR approvals, dependency sign-off |
| `duytan` | DuyTan | AI Engineer | Member | E08 (AI Evaluation), E11 (Chatbot/RAG), E16 (Research Eval), OCR & LLM integration |
| `tanphat` | TanPhat | Frontend | Member | Frontend UI, React 19, TypeScript, TanStack Query, accessibility (WCAG 2.1 AA), browser E2E |

## First-time Bootstrap

When `pick-task <TASK-ID>` is invoked and `.agent/member.local.yaml` is absent, the agent must ask **exactly one short question**:

> "Chưa tìm thấy cấu hình danh tính cục bộ `.agent/member.local.yaml`. Bạn là ai trong team Smart5? (1: Billy - Backend/Tech Lead, 2: DuyTan - AI Engineer, 3: TanPhat - Frontend)"

Upon member selection, the agent generates `.agent/member.local.yaml` immediately and proceeds with the task workflow without repeating the prompt.

## Editing / Switching Identity

To switch identity (e.g. testing different member workflows or switching workstations), simply edit the uncommitted `.agent/member.local.yaml` file or delete it to trigger the bootstrap prompt on the next `pick-task` call.
