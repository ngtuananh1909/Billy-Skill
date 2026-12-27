---
name: code-review
version: "2.1.0"
description: "Read-only high-signal code review of ONE named repository or ALL repositories in the current workspace when no repository is specified. Consult each repository's knowledge-base and specs, review staged/unstaged/untracked changes plus branch diff against its verified base; also inspect all major source modules beyond any diff, using a coverage ledger. Finds correctness, regressions, security, contracts, performance, testing issues. Intent: /code-review [repo-name-or-path]."
---


# /code-review [repo] — changes + contract verification

**Portability:** This is an Agent Skills standard skill. Commands written as `/name ...` describe the intent; invocation syntax varies by agent. Resolve `<skill-root>` as the absolute directory containing this `SKILL.md`, and invoke bundled scripts by absolute path (not from an assumed workspace CWD). If the agent lacks a shell or repository access, report this limitation and do not claim an operation completed. Never invoke a vendor-specific tool unless it satisfies the documented task and safety gates.

**Arguments (use slash command on agents that support it, otherwise explicitly invoke skill by name):** `/code-review` = **all Git repositories discovered in the workspace**. `/code-review swt-cmn-web-app` = **exactly that repository**. Repo selector may be name/path. This skill is read-only and **does not submit review comments to GitHub** without a separate authorization.

## Modes, including empty scopes

- For each repo, prefer changed-code review: staged and unstaged changes, untracked source files, and commits on the current branch absent from its verified base (`main` when present, else verified remote default). Use the correct merge base (`git diff <base>...HEAD`), keeping working-tree changes separate.
- When an explicit PR/commit/range is supplied, review exactly that change range instead. Do not accidentally review another branch.
- **Even if no changes exist**, perform a **repository-wide implementation review**: inventory all major source modules from the knowledge-base and entry points; inspect each module in prioritized passes, trace critical execution paths, and record coverage gaps. Label mode `full-code review / no diff`. Do not silently skip clean repositories; do not claim complete coverage unless demonstrated.
- For multi-repo workspaces, review **all** discovered repositories (not merely changed ones) and report per-repo findings plus relevant cross-service issues. Review diffs first when present, then inspect unaffected modules for existing problems. Clean repos are never omitted.

## Step 0: Skill Version Gate (Mandatory)

Verify this skill matches `MANIFEST.json` (and `origin/main` when online):
```bash
python3 <smart5-skill-repo>/resources/scripts/check_skill_version.py --skill code-review --installed-skill-md <skill-root>/SKILL.md
```
On mismatch, **STOP** and ask the user in plain Vietnamese to run `./update.sh` (or `.\update.ps1` on Windows; `git pull && ./update.sh` when `origin/main` is newer). On `OFFLINE_WARNING` after Tier 1 passes, continue and disclose it.
- **Communication & Questions**: Follow [`resources/references/communication-and-questions.md`](../../resources/references/communication-and-questions.md) for plain-Vietnamese summaries and 3-option questions.

## Workflow

1. Resolve the workspace and exact Git roots using `python3 <skill-root>/scripts/repo_scope.py --workspace <root> [--repo <selector>]` (or manually if unavailable). Read `references/knowledge-base.md`.
2. For each repo identify HEAD SHA, branch, original requirements, local `AGENTS.md`/`GEMINI.md`, knowledge-base index, ADRs/API contracts/specs, and tests.
3. Determine comparison base safely, ideally `refs/remotes/origin/main` or verified default; use `git merge-base <base> HEAD` for branch-only changes. Separately inspect `git diff`, `git diff --cached`, `git status --short` and untracked files. If remote base is unavailable, say so and use only locally verifiable comparison; don't pretend an absent base was checked.
4. Read complete changed functions and their callers/consumers, route handlers, DTOs, migrations, tests, and service-to-service contracts. Then perform coverage-led review across all major source modules, prioritizing important paths from the knowledge-base. Maintain a review ledger listing modules actually examined, not just file counts.
5. Review **two separate axes**: (a) documented specification/conventions versus implementation; (b) runtime correctness/security/reliability of the code. If written spec is missing, say so rather than inventing one. Use `references/review-checklist.md`.
6. Verify possible failures with exact affected `repo:path:line` and triggering input/environment, standardized severity P0–P3 (`P0 Critical`, `P1 High`, `P2 Medium`, `P3 Low`), suggested minimum fix, and a relevant regression test. Evaluate against Developer Craftsmanship standards (naming, function design, layering, type safety). If uncertain, label as unverified and explain what would confirm it.
7. Produce findings-first report, repo comparison table (mode, branch/base, major modules reviewed, knowledge-base consulted, tests actually run, coverage gaps), cross-repo integration risks, any docs drift, and overall verdict per repository. Large workspaces: deliver partial, accurately labeled batches rather than falsely claim completion.

## Verdict

- `BLOCK`: confirmed P0/P1 bugs/security flaws; `CHANGES REQUESTED`: important actionable failures; `NO BLOCKING FINDINGS`: no verified blocker in the reviewed scope; `INSUFFICIENT EVIDENCE`: unavailable diff/spec/tests. Never claim a codebase is proven safe.
- Avoid style-only nitpicks unless a written project convention is violated. No minimum number of findings.
- Never edit code, run uncontrolled scripts, commit, push, comment, approve, or merge in this read-only review.


## v4 project intelligence and deeper discovery

- Consult `./smart5-kb/START_HERE.md` and `KNOWLEDGE_MAP.json` first for cross-repo conventions and contracts. When `.agent-context/` exists, treat it strictly as a secondary historical snapshot from 2026-11-13 and **do not assume it is current** or prioritize it over `smart5-kb/` or `smart5-docs/`.
- `repo_scope.py` now discovers independent Git repositories up to 12 directory levels by default and reports `discovery_warnings`. Increase `--depth` when necessary and transparently report any limit.
- For relevant project-specific checks, consult approved `.agents/skills/` instructions but **do not run their commands without inspecting actual side effects**. The global audit/review skill remains read-only; report optional validation separately.
- Evidence ledger should distinguish `DOCUMENTED`, `CODE_VERIFIED`, `TEST_EXECUTED`, `UNKNOWN` and `CONTRADICTED`; never conflate documentation intent with implementation.
