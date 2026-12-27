---
name: find-skill
version: "2.0.0"
description: "Discover, evaluate and recommend agent skills from verified catalogs using the 10-Point Candidate Gate. Enforces strict read-only discovery without automatic installation."
compatibility: "Cross-platform. Vendor-neutral."
---

# find-skill

**Portability:** Standard Agent Skills utility skill.  
`find-skill` enables coding agents to search for reusable skills in the open ecosystem while enforcing a strict **10-Point Candidate Gate** to prevent unvetted code execution or dependency injection.

## Step 0: Skill Version Gate (Mandatory)

Verify this skill matches `MANIFEST.json` (and `origin/main` when online):
```bash
python3 <smart5-skill-repo>/resources/scripts/check_skill_version.py --skill find-skill --installed-skill-md <skill-root>/SKILL.md
```
On mismatch, **STOP** and ask the user in plain Vietnamese to run `./update.sh` (or `.\update.ps1` on Windows; `git pull && ./update.sh` when `origin/main` is newer). On `OFFLINE_WARNING` after Tier 1 passes, continue and disclose it.
- **Communication & Questions**: Follow [`resources/references/communication-and-questions.md`](../../resources/references/communication-and-questions.md) for plain-Vietnamese trade-off summaries and 3-option questions.

## Invocation Contract

```text
find-skill <query> [--domain <domain>]
```

---

## Non-Negotiable Operational Invariants

1. **Discovery Only**: `find-skill` never automatically installs or downloads external packages, npm modules, or Python scripts.
2. **10-Point Candidate Gate**: Every candidate skill must be rigorously evaluated across 10 security and efficacy dimensions:
   1. **Identity**: Clear maintainer or verified organization.
   2. **Ownership**: Actively maintained repository with visible commits.
   3. **License**: Permissive open-source license compatible with project rules.
   4. **Contents**: Pure markdown instructions or reviewed portable scripts.
   5. **Permissions**: Minimum necessary tool access (prefers read-only).
   6. **Dependencies**: Zero hidden binary downloads or untracked package pulls.
   7. **Side Effects**: No destructive system mutations or telemetry.
   8. **Security Status**: Clean history, zero known vulnerability reports.
   9. **Compatibility**: Runs across target agent runtimes (Codex, Claude, Gemini, Antigravity).
   10. **Decision**: Explicit recommendation (`REUSE`, `ADAPT`, `CREATE`, or `REJECT`).
3. **Explicit User Approval Gate**: No discovered skill may be added to the project without a separate, explicit user approval message.

---

## Workflow

1. **Identify Requirement**: Determine whether the required capability is covered by bundled skills (`Smart5-Skill`).
2. **Search Catalogs**: Inspect official registries (e.g. Agent Marketplace or `skills.sh`) using read-only search tools.
3. **Apply 10-Point Gate**: Screen candidate skills against the 10 criteria.
4. **Report Findings**: Present candidate analysis in chat with clear trade-offs.
5. **Fallback**: If no candidate meets the 10-point gate, recommend implementing the workflow using native project skills or `project-skill-creator`.
