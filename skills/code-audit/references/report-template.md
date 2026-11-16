# Audit report template

## Executive summary
- Workspace / selected repositories; branch + SHA; overall risk; basis for confidence.
- Executive findings: P0, P1, P2, P3 counts. Counts include **verified/probable** clearly separated.

## Knowledge-base and documented intent
- Per repo: `AGENTS.md` / `GEMINI.md`, knowledge-base documents and ADRs read.
- Documented architecture and expected contract; confirmed drift (with doc + source paths).

## Coverage matrix
| Repo | Subsystem/paths inspected | Verification performed | Not inspected / blocked | Confidence |
| --- | --- | --- | --- | --- |

## Ranked findings
| ID | Severity | Status (confirmed/probable) | Repo:file:line | Risk | Fix |
| --- | --- | --- | --- | --- | --- |

### Per-finding detail
- Trigger and affected users/data, evidence chain + source locations, safe reproduction or reasoning, fix, appropriate regression test.

## Cross-service dependencies and contract drift
- Producer -> gateway/client/consumer; observed mismatch; impact.

## Tests/tools actually run
- Exact commands + outcomes; explicitly name unrun tests, unavailable tools and unverified dependency advisories.

## Recommended roadmap
- Immediate P0/P1, near-term P2, deferred P3 / architectural investments; effort, dependencies and verification.

## Unknowns and coverage gaps
- Honest statement when audit is partial, especially in large multi-repo workspaces.
