#!/usr/bin/env python3
"""Conservative project-local Agent Skill scaffold writer, post-approval only.

--approved records operator confirmation, NOT cryptographic proof of user consent.
No external skill installation and no commands executed.
"""
import argparse
import json
from pathlib import Path
import re
import sys

NAME = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')


def safe_text(val):
    return str(val).replace('\r', ' ').replace('\n', ' ').strip()


def create(repo, plan, name, approved, dry_run):
    if not approved:
        raise ValueError('Explicit approval gate required: --approved may only be used after a new user approval')
    root = repo.resolve()
    if not root.is_dir() or not (root / '.git').exists():
        raise ValueError('Select the exact Git repository root with a .git directory/file')
    if not NAME.fullmatch(name) or len(name) > 64:
        raise ValueError('Invalid portable skill name')
    if not isinstance(plan, dict) or plan.get('name') != name:
        raise ValueError('Approved plan must name the requested skill')
    if not isinstance(plan.get('purpose'), str) or not plan['purpose'].strip():
        raise ValueError('Approved plan requires a nonempty purpose')
    evidence = plan.get('evidence', [])
    if not isinstance(evidence, list) or not evidence or any(not isinstance(x, str) or not x for x in evidence):
        raise ValueError('Approved plan requires source evidence paths')
    # Evidence paths are references to existing repo files, not commands or network targets.
    for rel in evidence:
        p = root / rel
        if Path(rel).is_absolute() or '..' in Path(rel).parts or not p.exists() or not p.resolve().is_relative_to(root):
            raise ValueError(f'Unverifiable evidence path: {rel}')
    destroot = root / '.agents' / 'skills'
    dest = destroot / name
    if (root / '.agents').is_symlink() or destroot.is_symlink() or dest.is_symlink() or dest.exists():
        raise ValueError('Skill already exists, symlinked or conflicts. Refusing overwrite')
    risk = safe_text(plan.get('risk', 'unknown'))[:120]
    purpose = safe_text(plan['purpose'])[:450]
    steps = plan.get('steps') or []
    if not isinstance(steps, list):
        raise ValueError('steps must be a list')
    clean_steps = [safe_text(step) for step in steps if safe_text(step)]
    desc = f'{purpose}. Use only within this repository to run the approved repeatable workflow.'[:900]
    if ':' in desc:
        desc = desc.replace('"', "'")
    text = (f'---\nname: {name}\ndescription: {json.dumps(desc, ensure_ascii=False)}\n'
            '---\n\n'
            f'# {name}\n\n## Purpose\n{purpose}\n\n'
            '## Scope and evidence\n- Repository: current Git root only\n'
            + ''.join(f'- `{safe_text(x)}`\n' for x in evidence)
            + f'\n## Risk\n{risk}\n\n## Workflow\n'
            + (''.join(f'{i}. {x}\n' for i, x in enumerate(clean_steps, 1)) if clean_steps else
               '1. Inspect the referenced source and knowledge-base.\n2. Verify all commands and their side effects.\n3. Run only safe, approved steps.\n')
            + '\n## Boundaries\n- This skill was scaffolded from an approved proposal; verify and customize before use.\n'
              '- Never invent commands, secrets, test results, or environment credentials.\n'
              '- Local tests/build/lint may run only after checking actual scripts and side effects.\n'
              '- Ask for separate permission before **every deploy**, production access, external installation, or destructive action.\n'
              '- Never push protected branches or create PRs outside the safe-git-pr approval workflow.\n'
              '- Document exact results, limitations, rollback options and failure-handling.\n'
              '\n## Validation checklist\n- [ ] Source evidence inspected and paths verified\n'
              '- [ ] Positive/negative/failure test cases defined\n- [ ] Scripts and commands manually safety-reviewed\n'
              '- [ ] Tested on representative local fixtures or isolated test environment\n')
    if dry_run:
        return {'action': 'DRY_RUN', 'destination': str(dest), 'skill': text}
    destroot.mkdir(parents=True, exist_ok=True)
    dest.mkdir(exist_ok=False)
    (dest / 'SKILL.md').write_text(text, encoding='utf-8')
    return {'action': 'CREATED_UNVALIDATED_SCAFFOLD', 'destination': str(dest),
            'next': 'Review SKILL.md and run agent-skill validator and behavior tests before enabling'}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo', required=True)
    p.add_argument('--plan', required=True, help='Approved JSON plan file with name,purpose,evidence,steps,risk')
    p.add_argument('--name', required=True)
    p.add_argument('--approved', action='store_true')
    p.add_argument('--dry-run', action='store_true')
    a = p.parse_args(argv)
    try:
        approved_plan = json.loads(Path(a.plan).read_text(encoding='utf-8'))
        print(json.dumps(create(Path(a.repo), approved_plan, a.name, a.approved, a.dry_run),
                         ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, KeyError) as exc:
        print(f'CREATE_SKILL_BLOCKED: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
