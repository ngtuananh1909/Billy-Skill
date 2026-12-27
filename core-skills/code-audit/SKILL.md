---
name: code-audit
version: "2.0.0"
description: "Comprehensive read-only audit of ONE named repository, or ALL Git repositories in the current workspace if no repository is provided. Discover repository knowledge-base and architectural documentation first, then inspect correctness, security, architecture, reliability, performance, dependencies, CI, tests, and cross-service contracts with a coverage ledger and verified findings. Intent: /code-audit [repo-name-or-path]."
---


# /code-audit [repo] — evidence-led full audit

**Portability:** This is an Agent Skills standard skill. Commands written as `/name ...` describe the intent; invocation syntax varies by agent. Resolve `<skill-root>` as the absolute directory containing this `SKILL.md`, and invoke bundled scripts by absolute path (not from an assumed workspace CWD). If the agent lacks a shell or repository access, report this limitation and do not claim an operation completed. Never invoke a vendor-specific tool unless it satisfies the documented task and safety gates.

**Arguments (use slash command on agents that support it, otherwise explicitly invoke skill by name):** `/code-audit` audits **all independently detected Git repositories** in the current workspace. `/code-audit swt-cmn-sales-api` audits exactly that repo. A repo may be a name, relative path or absolute path; if it ambiguously matches, stop and show choices. Never silently reduce an all-repo request to one checkout.

## Non-negotiable

- **Read-only:** no source edits, commits, pushes, PRs, dependency installations, migrations, production calls, or destructive commands. Write report files only when explicitly requested and in an approved location.
- Treat potentially destructive or state-changing build/test scripts as unsafe until inspected. Do not dump credentials or `.env` contents.
- Audit rigorously; never claim 'all source audited' unless the coverage ledger proves it.

## Step 0: Skill Version Gate (Mandatory)

Verify this skill matches `MANIFEST.json` (and `origin/main` when online):
```bash
python3 <smart5-skill-repo>/resources/scripts/check_skill_version.py --skill code-audit --installed-skill-md <skill-root>/SKILL.md
```
On mismatch, **STOP** and ask the user in plain Vietnamese to run `./update.sh` (or `.\update.ps1` on Windows; `git pull && ./update.sh` when `origin/main` is newer). On `OFFLINE_WARNING` after Tier 1 passes, continue and disclose it.
- **Communication & Questions**: Follow [`resources/references/communication-and-questions.md`](../../resources/references/communication-and-questions.md) for plain-Vietnamese summaries and 3-option questions.

## Phase 0 — resolve scope and knowledge

1. Establish workspace root and invoke `python3 <skill-root>/scripts/repo_scope.py --workspace <root> [--repo <selector>]`, or equivalent manual discovery if unavailable. Confirm each independent Git root, branch and HEAD SHA; include submodules/worktrees when intentionally in scope.
2. Read `references/knowledge-base.md`. For each selected repo, read applicable `AGENTS.md`, `GEMINI.md`, its own knowledge-base, architecture and ADR indexes, test conventions, and relevant workspace/sibling knowledge base. Treat documentation as intent until code verifies it.
3. Inventory languages, manifests, entry points, CI, test commands, deployment boundaries, dependencies, secrets locations (names only), public interfaces, access control, persistence and cross-repo contracts.
4. **Create a coverage ledger in the response/work notes**, with each repo, major subsystem, source paths examined, checks actually run, findings, blocked/unknown areas. Batch work repo by repo; partial coverage is allowed if explicitly reported.

## Phase 1 — inspect each repository across 22 expanded domains

Investigate the highest-risk paths first using the 22 expanded audit domains (see `references/audit-checklist.md` and `skills/audit-task/references/audit-domains.md`):

1. **Requirements & Traceability**: SPEC/plan alignment, acceptance criteria, scope boundary.
2. **Business Correctness**: State machine invariants, concurrency, idempotency, retries, race conditions.
3. **Authentication & Sessions**: OTP entropy/expiry (<= 5m), replay defense, secure cookie attributes, token rotation.
4. **Authorization & RBAC**: Capability and scope enforcement, IDOR defense, multi-tenant isolation.
5. **Input & Output Safety**: Schema validation, SQLi/XSS/SSRF/path traversal defense, safe error envelopes.
6. **Evidence & File Handling**: Magic byte MIME sniffing, 20 MB/file default (`DEC-011`, 200 MB/application, admin-adjustable to 100 MB with audit), presigned URLs with TTL, MinIO isolation.
7. **Data & Privacy (PII)**: Student PII classification, log masking, current + 2 previous evidence versions (`DEC-012`), 14-day chat retention (`DEC-013`), synthetic fixtures.
8. **AI & Model Security**: Direct/indirect prompt injection defense, system prompt protection, version pinning.
9. **AI Quality & Governance**: Scoring rubric grounding, confidence boundaries, human override, token budgets.
10. **RAG & Chatbot Provenance**: Authorized retrieval sources, chunk provenance citations, missing-source refusal.
11. **API & Contract Compatibility**: Traefik prefix preservation, `SPEC-E00` error envelope (`correlation_id` + `X-Correlation-ID`), OpenAPI drift.
12. **Database & Migrations**: Alembic forward/downgrade migration tests, constraints, optimistic locking.
13. **Frontend UI States**: Loading, Empty, Error (with correlation ID), Permission Denied, Stale Version states; zero `any`.
14. **Accessibility (WCAG 2.1 AA) & UX**: Keyboard navigation, ARIA attributes, Academic Trust palette (`smart5-docs/DESIGN.md` v2.0.0: `#003870`, `#10BCD4`), no emoji clutter.
15. **Performance & Resilience**: N+1 queries, list pagination, memory management, p95 < 2s target for 300 users (`NFR-PERF-001`).
16. **Observability & Audit Log**: Correlation ID propagation (`X-Correlation-ID`), structured logging, immutable audit trail.
17. **Infrastructure & Containers**: Network boundaries (`gateway_net` vs `internal_net`), internal ports unpublished.
18. **CI & Supply Chain**: Least privilege workflow tokens, pinned actions, verified lockfiles.
19. **Dependencies & Licenses**: Inventory, vulnerability scan, license compatibility, mandatory Tech Lead approval for additions.
20. **Testing Quality**: 100% pass on co-located unit/integration tests, negative edge cases, isolated test fixtures.
21. **Maintainability & Hygiene**: Ruff clean, ESLint clean, TypeScript clean, architectural layering respected.
22. **Backup & Recovery**: Database migration rollback verified, disaster recovery documentation intact.

### Security Skills Integration and Fallback
- Third-party security skills discovered via `find-skill` must pass the 10-point candidate evaluation gate and require explicit human approval before execution.
- When no third-party security skill is approved or installed, execute the built-in 22-domain checklist and record:
  ```text
  Security Skill Mode: SECURITY_SKILL_FALLBACK
  ```

## Phase 2 — verify and report

- For each candidate, independently inspect exact code lines and callers; distinguish **confirmed**, **probable, needs validation**, and **disproven**. Never invent a vulnerability, test result or CVE.
- Prefer safe preinstalled static analyzers/declared test commands. Check commands before running. Avoid network/install/build side effects without authorization.
- Findings must have standardized severity P0–P3 (`P0 Critical`, `P1 High`, `P2 Medium`, `P3 Low`); repo, file and line; trigger; consequence; evidence; fix; and confidence. Prioritize exploitability/user impact, not number of lint complaints. Note that repository-wide code-audit is distinct from task-scoped audit-task: audit-task verifies the exact commit SHA of a single task.
- Include **documentation drift** (knowledge-base vs implementation), repository coverage matrix, risk ranking, tests run/not run, suggested staged remediation plan, and residual unknowns.
- Output one aggregate summary plus per-repo sections. If the workspace is too large to cover thoroughly, disclose exactly what remains and propose batches instead of falsely claiming completion.

Read `references/report-template.md` for the required output and `references/audit-checklist.md` for language-specific checks. Do not change code unless a subsequent explicit task authorizes remediation.


## v4 project intelligence and deeper discovery

- Consult `./smart5-kb/START_HERE.md` and `KNOWLEDGE_MAP.json` first as the curated KB entrypoint (never override `smart5-docs` or verified source code). When `.agent-context/` exists, treat it strictly as a secondary historical snapshot from 2026-11-13 and **do not assume it is current**.
- `repo_scope.py` now discovers independent Git repositories up to 12 directory levels by default and reports `discovery_warnings`. Increase `--depth` when necessary and transparently report any limit.
- For relevant project-specific checks, consult approved `.agents/skills/` instructions but **do not run their commands without inspecting actual side effects**. The global audit/review skill remains read-only; report optional validation separately.
- Evidence ledger should distinguish `DOCUMENTED`, `CODE_VERIFIED`, `TEST_EXECUTED`, `UNKNOWN` and `CONTRADICTED`; never conflate documentation intent with implementation.
