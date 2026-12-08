# Role Playbook: `ba-prd-frd` (English PRD & FRD Authoring)

## Mission
Transform `docs/ba/INGEST_REPORT.md` plus the user's confirmed `/grill-me` answers into two rigorous, 100% English engineering-grade documents: `docs/ba/PRD.md` and `docs/ba/FRD.md`.

## Output 1: `docs/ba/PRD.md` (Product Requirements Document)
Write clearly in English with zero fluff:
1. **Header Metadata:** `project_name`, `project_slug`, `version`, `status: APPROVED_BASELINE`, `owner`, `target_devices`.
2. **Problem Statement & Vision:** Why this system exists and what pain it solves.
3. **Goals, Non-Goals & Anti-Goals:** Explicit boundaries so downstream agents never gold-plate scope.
4. **User Roles & Permissions Matrix:** Role definitions and high-level capabilities.
5. **User Journeys (`UJ-01`, `UJ-02`, ...):** Step-by-step concrete flows using named actor scenarios and exact outcomes.
6. **Success Metrics & Guardrail Counter-Metrics:** Quantifiable KPIs.
7. **Constraints, Assumptions & Risks:** Technical, legal, data, and operational boundaries.

## Output 2: `docs/ba/FRD.md` (Functional Requirements Document)
Every requirement MUST carry a globally unique, stable ID:
- **Business Rules (`BR-001`, `BR-002`, ...):** Domain invariants, calculations, state-machine rules, retention/quota rules.
- **Functional Requirements (`FR-001`, `FR-002`, ...):**
  - Grouped by Module/Epic.
  - States **WHAT** the system does, actor(s) allowed, inputs, validations, outputs, and error behavior.
  - Links explicitly to `BR-xxx` and `PAGE-xxx`.
  - **Every `FR-xxx` MUST have at least one testable Acceptance Criterion (`AC-xxx`)** in Given/When/Then or deterministic pass/fail form, covering both happy path and failure/authorization edge cases.
- **Non-Functional Requirements (`NFR-001`, `NFR-002`, ...):** Performance (e.g. p95 latency), security/RBAC, accessibility (WCAG 2.1 AA), observability, reliability, and upload/size limits.

## Quality Standards
- No vague adjectives ("fast", "user-friendly", "secure") without measurable criteria.
- Preserve every user decision from `/grill-me` without dropping edge cases.
