# Comprehensive code review checklist

## Two independent lenses
- **Specification & knowledge-base:** Does implementation match ADR, business invariants, security model, API/schema contracts, migration plan and tests? Identify stale docs separately.
- **Runtime safety:** Will this code work correctly for real caller inputs, failures, concurrency, existing data and cross-service clients?

## Specific checks
- Input validation, nil/null/empty, error handling, invariants, retries/idempotency, race conditions, deadlocks, transaction boundaries.
- AuthN/AuthZ, ownership/IDOR, injection, SSRF, XSS, CSRF, deserialization, insecure redirects, secret leaks, dangerous shell/API usage.
- API contracts, backward-compatible DTOs/events, DB migrations and rollback, pagination, timezone/locale, caching, dependencies.
- N+1 queries, unbounded work, latency, stream/file cleanup, resource leaks, memory growth, frontend lifecycle state and mobile offline behavior.
- Appropriate automated tests (unit/integration/E2E), missing negative cases, CI assumptions, flaky cases and deployment safety.
- Inspection warnings (not automatic hard-fails): functions `> 40` lines, nesting `> 3` levels, `> 4` parameters, PRs `> ~400` changed lines (excluding generated files), and missing trailing `[AI]` on AI-generated commit/PR titles (`KB-CORE-010`).
- Evidence: accurate `repo:path:line`, reproduction condition, expected vs actual, consumer impact, minimal fix and regression test. Note whether test was actually run.

## Report template
1. **Finding P0–P3** — `repo:path:line`, scenario, impact, evidence, suggested correction, confidence.
2. Per-repo comparison basis: branch/merge base/working tree, number of files and known limitations.
3. Knowledge-base references and any documented-intent mismatches.
4. Tests executed and results; missing validation.
5. Verdict (BLOCK / CHANGES REQUESTED / NO BLOCKING FINDINGS / INSUFFICIENT EVIDENCE).

Don't manufacture findings; don't comment on GitHub without a separate user request.
