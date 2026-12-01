# Project skill evaluation gates

## Mandatory evidence
- Fits a repeatable workflow that cannot be replaced by one transparent existing project command alone.
- Explicit scope, triggering conditions, inputs, outputs, preconditions, non-goals and user approval boundaries.
- Project-specific evidence for exact commands, requirements and expected results.
- Minimal tools, no embedded secrets/credentials, no arbitrary broad network access.
- Reuse candidate licenses and risk review documented.
- Positive test, negative/unsafe test, failure handling, expected artifacts, rollback/cleanup and idempotency where relevant.

## Evaluation sequence
1. Validate `SKILL.md` frontmatter per https://agentskills.io/specification; use `skills-ref validate <skill-dir>` when available.
2. Dry-run or use fixture tests for scripts; capture exact exit statuses and environment.
3. Validate that unsafe deployment/production operations stop for approval.
4. Compare agent behavior with and without this skill on at least two representative tasks; document benefits and failures.
5. Re-read generated content for hallucinated paths, obsolete commands and violations of repository conventions.
6. Only then register for actual project use. If a phase cannot be tested, label it UNVERIFIED.

Suggested report: `name | repo | positive result | negative result | safety gate result | tool access | recommendation`.
