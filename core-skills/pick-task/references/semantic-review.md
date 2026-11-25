# Independent Semantic Review (HEAVY and CRITICAL tasks)

The scripted checks in `task_reviewer.py` find attribution, `Any`, bare `except`, layering and absolute API paths. They cannot find a lost update, a migration downgrade that deletes data, or an authorization gap. In 27 task-introduced P0-P2 findings the pre-commit review caught none at the right severity, so a task classified `HEAVY` or `CRITICAL` gets one more reviewer: a fresh, read-only context that has not seen the implementation.

`task_reviewer.py evaluate` refuses (exit 2) to approve a `HEAVY` or `CRITICAL` task without this review. `MEDIUM` and `LIGHT` tasks do not need it. The class is the higher of the plan header and `classify_change.py`.

## When it runs

After the quality gates pass and before the commit, on the uncommitted or committed task diff. Run it again after every remediation: a review is bound to the content it saw (`content_fingerprint`), and a changed file makes the review stale.

## Reviewer

- A fresh subagent or a separate session with read-only access. It never edits code, plans, the ledger or `smart5-kb`.
- Prefer a model different from the implementer's. When only the same or a weaker model is available, set `degraded: true` and `degraded_reason`; the review still counts, `audit_preflight.py` warns `DEGRADED_VERIFICATION`, and the report says so.

## Input pack (give it exactly this, nothing else)

1. The task diff: `python3 <skill-root>/scripts/task_reviewer.py --task-id <TASK-ID> --repos <repos> --action diff`.
2. The plan's acceptance criteria and `Review Focus` section.
3. `classify_change.py --paths ... --with-domains` output: the domains the diff touches and the risk signals.
4. The checklist line of each applicable domain from `audit-task/references/audit-domains.md`.
5. The KB invariants of the affected domain packs (`context_pack.py` lists the files).

## Method

For every applicable domain, read the changed code and its callers and ask: what input, ordering or concurrent action makes the behaviour wrong? Then write the smallest failing scenario. Report only defects introduced or exposed by this diff. Debt that existed before the task is reported with `"scope_classification": "PRE_EXISTING_OUT_OF_SCOPE"` and a `follow_up_task` or `NEEDS_BACKLOG`; it does not block.

## Output contract

One JSON object, passed as `--semantic-review-json`:

```json
{
  "reviewer": "fresh read-only subagent",
  "model": "<actual model name>",
  "degraded": false,
  "degraded_reason": "",
  "domains_reviewed": ["Authentication & Sessions", "Database & Migrations"],
  "content_fingerprint": "<the 'Content fingerprint' line printed by the diff action>",
  "summary": "one paragraph: what was read, what was not",
  "findings": [
    {
      "id": "SEM-001",
      "severity": "P1",
      "status": "OPEN",
      "domain": "Database & Migrations",
      "location": "smart5-backend:alembic/versions/0010_x.py:42",
      "description": "downgrade deletes organizations that existed before the migration",
      "scope_classification": "INTRODUCED_BY_TASK"
    }
  ]
}
```

- `reviewer`, `model`, `summary`, `degraded`, a non-empty `domains_reviewed` and `content_fingerprint` are required; the command exits 2 without them and writes nothing. `degraded_reason`, when present, is text; `findings` may be left out (no findings).
- Every finding needs `severity` (`P0` to `P3`) and `status` (`OPEN` or `RESOLVED`).
- Open task-related `P0`, `P1` and `P2` findings block the commit (`REMEDIATION_REQUIRED`).
- A `content_fingerprint` that does not match the current work tree makes the command exit 2 and names the current value: run the review again on the current code. `audit_preflight.py` also checks that the fingerprint equals the one the review sidecar records.

## Then

```bash
python3 <skill-root>/scripts/task_reviewer.py --task-id <TASK-ID> --repos <repos> --action evaluate \
  --classification-json classification.json --semantic-review-json semantic.json [--findings-json extra.json]
```

The command writes `review-attempt-NNN.md` and `review-attempt-NNN.json` under `smart5-docs/agent-work/reviews/<TASK-ID>/`. `audit-task` still performs its own independent audit afterwards.
