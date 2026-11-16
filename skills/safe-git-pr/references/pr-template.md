# PR title and body guidance

Title: concise, specific, normally Conventional Commit format when this follows repo practice. Do not falsely attribute authorship.

```markdown
## Summary
- User-visible and system change.

## Implementation
- Main components and contracts changed.
- Knowledge-base / ADR / spec references (when verified).

## Verification
- Tests and checks ACTUALLY RUN, with results; mark not run.

## Compatibility and risks
- Migration/rollback considerations, API/schema impact, known gaps.

## References
- Verified issues/docs only; no invented ticket IDs.
```

Compare actual remote diff, never leak secrets, and do not claim reviewers or CI approved before they have.
