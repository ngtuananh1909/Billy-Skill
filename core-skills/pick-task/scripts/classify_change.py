#!/usr/bin/env python3
"""Classify a change as LIGHT, MEDIUM, HEAVY or CRITICAL and derive the audit depth.

The classification is computed from the changed paths and the changed lines, never chosen by
hand. It can only be raised: `effective_classification(declared, computed)` returns the higher
of the plan's declared class and the computed one. Rules live in risk_rules.json next to this
script. Python 3.10+, standard library only. Byte-identical copies live in audit-task and pick-task.

Usage:
  classify_change.py --paths backend:alembic/versions/0010_x.py docs:README.md
  classify_change.py --workspace . --repos <backend-repo> <frontend-repo> [--base SHA] [--head SHA] [--include-worktree]
Exit codes: 0 printed a classification, 2 usage error.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from workspace_state import Change, committed_changes, load_project_config, merge_base, worktree_changes  # noqa: E402


def _role_map_from_workspace(workspace: Path | None) -> dict[str, str]:
    if workspace is None:
        return {}
    cfg = load_project_config(workspace)
    return {r.name: r.role.lower() for r in cfg.repositories if r.name and r.role}


def _repo_matches(rule_repo: str | None, change_repo: str, role_map: dict[str, str] | None = None) -> bool:
    if rule_repo in (change_repo, "*"):
        return True
    if not rule_repo:
        return False
    role = (role_map or {}).get(change_repo, change_repo).lower()
    return rule_repo.lower() == role

RULES_PATH = Path(__file__).resolve().parent / "risk_rules.json"
CLASS_ORDER = ["LIGHT", "MEDIUM", "HEAVY", "CRITICAL"]
MAX_UNTRACKED_LINES = 5000
_TEST_FILE = re.compile(r"(^|/)(tests?|__tests__)/|(^|/)test_[^/]*$|\.(test|spec)\.[A-Za-z0-9]+$")


def load_rules(path: Path | None = None) -> dict:
    return json.loads((path or RULES_PATH).read_text(encoding="utf-8"))


def audit_depth_for(classification: str, rules: dict | None = None) -> str:
    return (rules or load_rules())["audit_depth"][classification]


PLAN_BUDGET_BYTES = {"LIGHT": 3 * 1024, "MEDIUM": 8 * 1024, "HEAVY": 15 * 1024, "CRITICAL": 15 * 1024}


def plan_template_for(classification: str) -> tuple[str, int]:
    """(template file, size budget in bytes) of a plan for this class. Over budget is a warning, not a failure."""
    cls = (classification or "").upper()
    if cls not in PLAN_BUDGET_BYTES:
        cls = "MEDIUM"
    return ("plan-template-light.md" if cls == "LIGHT" else "plan-template.md"), PLAN_BUDGET_BYTES[cls]


def effective_classification(declared: str | None, computed: str) -> str:
    """The higher of the declared and the computed class. Unknown or empty declared values are ignored."""
    candidates = [value.upper() for value in (declared, computed) if value and value.upper() in CLASS_ORDER]
    return max(candidates, key=CLASS_ORDER.index) if candidates else "MEDIUM"


# Glob matching -----------------------------------------------------------------------

_GLOB_CACHE: dict[str, re.Pattern[str]] = {}


def _compile_glob(pattern: str) -> re.Pattern[str]:
    cached = _GLOB_CACHE.get(pattern)
    if cached:
        return cached
    out, index = [], 0
    while index < len(pattern):
        if pattern.startswith("**/", index):
            out.append("(?:.*/)?")
            index += 3
        elif pattern.startswith("**", index):
            out.append(".*")
            index += 2
        elif pattern[index] == "*":
            out.append("[^/]*")
            index += 1
        elif pattern[index] == "?":
            out.append("[^/]")
            index += 1
        else:
            out.append(re.escape(pattern[index]))
            index += 1
    compiled = re.compile("".join(out))
    _GLOB_CACHE[pattern] = compiled
    return compiled


def glob_match(pattern: str, path: str) -> bool:
    """`**` crosses directories (and matches zero of them before a slash), `*` stays in one segment."""
    return _compile_glob(pattern).fullmatch(path) is not None


def _matches_any(patterns: list[str], path: str) -> bool:
    return any(glob_match(pattern, path) for pattern in patterns)


def _rule_matches_path(rule: dict, repo: str, path: str, role_map: dict[str, str] | None = None) -> bool:
    if not _repo_matches(rule.get("repo"), repo, role_map):
        return False
    if not _matches_any(rule["patterns"], path):
        return False
    return not _matches_any(rule.get("except", []), path)


# Classification ----------------------------------------------------------------------


@dataclass
class ClassificationResult:
    classification: str
    audit_depth: str
    requires_pg_evidence: bool
    risk_signals: list[dict] = field(default_factory=list)
    code_repos: list[str] = field(default_factory=list)
    changed_files: int = 0

    def to_dict(self) -> dict:
        return {
            "classification": self.classification,
            "audit_depth": self.audit_depth,
            "requires_pg_evidence": self.requires_pg_evidence,
            "risk_signals": self.risk_signals,
            "code_repos": self.code_repos,
            "changed_files": self.changed_files,
        }


def _signal(rule_id: str, change_repo: str, path: str, reason: str, line: str = "") -> dict:
    signal = {"id": rule_id, "repo": change_repo, "path": path, "reason": reason}
    if line:
        signal["line"] = line.strip()[:120]
    return signal


def _is_code(path: str, rules: dict) -> bool:
    return not any(path.lower().endswith(ext) for ext in rules["non_code_extensions"])


def _is_light(change: Change, rules: dict, role_map: dict[str, str] | None = None) -> bool:
    paths = [change.path] + ([change.old_path] if change.old_path else [])
    return all(any(_rule_matches_path(rule, change.repo, p, role_map) for rule in rules["light"]) for p in paths)


def _path_signals(section: str, changes: list[Change], rules: dict, role_map: dict[str, str] | None = None) -> list[dict]:
    signals = []
    for change in changes:
        for rule in rules[section]:
            for candidate in [change.path] + ([change.old_path] if change.old_path else []):
                if _rule_matches_path(rule, change.repo, candidate, role_map):
                    signals.append(_signal(rule["id"], change.repo, candidate, rule["reason"]))
                    break
    return signals


def _line_signals(section: str, changes: list[Change], lines: dict, rules: dict, role_map: dict[str, str] | None = None) -> list[dict]:
    signals = []
    for change in changes:
        file_lines = lines.get((change.repo, change.path), [])
        if not file_lines:
            continue
        for rule in rules[section]:
            if not _repo_matches(rule["repo"], change.repo, role_map) or not _matches_any(rule["paths"], change.path):
                continue
            pattern = re.compile(rule["regex"])
            hit = next((text for text in file_lines if pattern.search(text)), None)
            if hit is not None:
                signals.append(_signal(rule["id"], change.repo, change.path, rule["reason"], hit))
    return signals


def classify(
    changes: list[Change],
    changed_lines: dict | None = None,
    rules: dict | None = None,
    role_map: dict[str, str] | None = None,
) -> ClassificationResult:
    """Classify a change set. `changed_lines` maps (repo, path) to its added and removed lines."""
    rules = rules or load_rules()
    lines = changed_lines or {}
    if not changes:
        return ClassificationResult(
            "LIGHT", audit_depth_for("LIGHT", rules), False, [_signal("NO_CHANGES", "", "", "no changed files")]
        )

    critical = _path_signals("critical_paths", changes, rules, role_map) + _line_signals("critical_lines", changes, lines, rules, role_map)
    pg = _path_signals("pg_paths", changes, rules, role_map) + _line_signals("pg_lines", changes, lines, rules, role_map)

    heavy_rules = rules["heavy"]
    heavy: list[dict] = []
    gate = heavy_rules["gate_tooling"]
    for change in changes:
        for candidate in [change.path] + ([change.old_path] if change.old_path else []):
            if _rule_matches_path(gate, change.repo, candidate, role_map):
                heavy.append(_signal(gate["id"], change.repo, candidate, gate["reason"]))
                break
    app_repos = {r.lower() for r in rules["application_repos"]}
    code_repos = sorted(
        {
            c.repo
            for c in changes
            if _is_code(c.path, rules)
            and (c.repo.lower() in app_repos or (role_map or {}).get(c.repo, "").lower() in app_repos)
        }
    )
    multi = heavy_rules["multi_repo"]
    if len(code_repos) >= multi["min_repos"]:
        heavy.append(_signal(multi["id"], "*", "", f"{multi['reason']}: {', '.join(code_repos)}"))
    code_lines = sum(len(text) for (repo, path), text in lines.items() if _is_code(path, rules))
    large = heavy_rules["large_change"]
    if code_lines > large["max_code_lines"]:
        heavy.append(_signal(large["id"], "*", "", f"{large['reason']} ({code_lines})"))

    if critical:
        classification = "CRITICAL"
    elif pg or heavy:
        classification = "HEAVY"
    elif all(_is_light(change, rules, role_map) for change in changes):
        classification = "LIGHT"
    else:
        classification = "MEDIUM"

    return ClassificationResult(
        classification=classification,
        audit_depth=audit_depth_for(classification, rules),
        requires_pg_evidence=bool(pg),
        risk_signals=critical + pg + heavy,
        code_repos=code_repos,
        changed_files=len(changes),
    )


# Domain applicability -------------------------------------------------------------------


def _is_code_file(path: str, rules: dict) -> bool:
    return any(path.lower().endswith(ext) for ext in rules["code_extensions"])


def domain_applicability(
    changes: list[Change],
    changed_lines: dict | None = None,
    rules: dict | None = None,
    related: list[Change] | None = None,
    role_map: dict[str, str] | None = None,
) -> list[dict]:
    """For each of the 22 audit domains: does the change touch it, and why (or why not).

    Domains that do not apply carry an `AUTO: <reason> [<rule id>]` justification that the audit can
    record as a not-applicable entry. Names and order equal validate_audit_evidence.ALL_22_DOMAINS.
    `related` lists files that import a changed file (the dependency cone): a domain whose path rule
    matches one of them applies too, because the change reaches that code.
    """
    rules = rules or load_rules()
    lines = changed_lines or {}
    result = []
    for entry in rules["domains"]:
        trigger = ""
        if entry["always"]:
            trigger = "applies to every change"
        if not trigger and entry["any_code"]:
            code = next((c for c in changes if _is_code_file(c.path, rules)), None)
            if code:
                trigger = f"{code.repo}:{code.path} is a code or test file"
        if not trigger:
            for change in changes:
                for candidate in [change.path] + ([change.old_path] if change.old_path else []):
                    for path_rule in entry["paths"]:
                        if _repo_matches(path_rule["repo"], change.repo, role_map) and _matches_any(path_rule["patterns"], candidate):
                            trigger = f"{change.repo}:{candidate} matches"
                            break
                    if trigger:
                        break
                if trigger:
                    break
        if not trigger:
            for neighbour in related or []:
                for path_rule in entry["paths"]:
                    if _repo_matches(path_rule["repo"], neighbour.repo, role_map) and _matches_any(path_rule["patterns"], neighbour.path):
                        trigger = f"{neighbour.repo}:{neighbour.path} imports a changed file and matches"
                        break
                if trigger:
                    break
        if not trigger:
            for change in changes:
                for line_rule in entry["lines"]:
                    if not _repo_matches(line_rule["repo"], change.repo, role_map) or not _matches_any(line_rule["paths"], change.path):
                        continue
                    pattern = re.compile(line_rule["regex"])
                    if any(pattern.search(text) for text in lines.get((change.repo, change.path), [])):
                        trigger = f"changed lines in {change.repo}:{change.path} match"
                        break
                if trigger:
                    break
        if trigger:
            result.append({"domain": entry["domain"], "id": entry["id"], "applies": True, "rule_id": entry["id"], "reason": f"{trigger} [{entry['id']}]"})
        else:
            result.append({"domain": entry["domain"], "id": entry["id"], "applies": False, "rule_id": entry["id"], "reason": f"AUTO: {entry['na_reason']} [{entry['id']}]"})
    return result


# Dependency cone ---------------------------------------------------------------------------

_PY_IMPORT_RE = re.compile(r"^\s*(?:from\s+([\w.]+)\s+import\s+([\w, *()]+)|import\s+([\w., ]+))", re.MULTILINE)
_TS_IMPORT_RE = re.compile(r"""(?:from|import)\s+['"]([^'"]+)['"]|require\(\s*['"]([^'"]+)['"]\s*\)""")
_SOURCE_EXTENSIONS = (".py", ".ts", ".tsx", ".js", ".jsx", ".mjs")
_CONTRACT_PATTERNS = {
    "backend": ["app/api/**", "app/modules/*/schemas.py", "contracts/**"],
    "ai": ["app/api/**", "app/contracts/**", "contracts/**"],
    "frontend": ["src/**/api*.ts", "src/**/*-api.ts", "src/types/**", "src/lib/api-client.ts"],
    "tooling": ["core-skills/audit-task/scripts/**", "core-skills/audit-epic/scripts/**"],
}
_SKIP_DIRECTORIES = {".git", "node_modules", ".venv", "__pycache__", "dist", "build", ".mypy_cache", ".ruff_cache"}


def _module_name(path: str) -> str:
    """Dotted Python module of a path: app/modules/users/service.py -> app.modules.users.service."""
    parts = path[: -len(".py")].split("/")
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _python_imports(source: str, importer: str) -> set[str]:
    """Absolute dotted names a Python file imports, with relative imports resolved against its package."""
    found: set[str] = set()
    package = importer.split("/")[:-1]
    for match in _PY_IMPORT_RE.finditer(source):
        if match.group(3):
            for name in match.group(3).split(","):
                found.add(name.strip().split(" as ")[0].strip())
            continue
        base, names = match.group(1), match.group(2)
        if base.startswith("."):
            depth = len(base) - len(base.lstrip("."))
            anchor = package[: len(package) - (depth - 1)] if depth - 1 <= len(package) else []
            tail = base.lstrip(".")
            base = ".".join(anchor + ([tail] if tail else []))
        found.add(base)
        for name in re.split(r"[,\s()]+", names):
            if name and name != "*":
                found.add(f"{base}.{name}" if base else name)
    return found


def _ts_targets(source: str, importer: str) -> set[str]:
    """Repo-relative stems (no extension) of the relative modules a TypeScript or JavaScript file imports."""
    targets: set[str] = set()
    folder = importer.split("/")[:-1]
    for match in _TS_IMPORT_RE.finditer(source):
        spec = match.group(1) or match.group(2) or ""
        if not spec.startswith("."):
            continue
        stack = list(folder)
        for part in spec.split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                if stack:
                    stack.pop()
            else:
                stack.append(part)
        targets.add("/".join(stack))
    return targets


def _strip_extension(path: str) -> str:
    for extension in _SOURCE_EXTENSIONS:
        if path.endswith(extension):
            return path[: -len(extension)]
    return path


def dependency_cone(workspace: Path, changes: list[Change], rules: dict | None = None) -> dict:
    """Files around the change: importers (consumers), tests, schemas, migrations and API contracts.

    One level of reverse imports, found by scanning each affected repository. `callers` is kept for the
    manifest contract and stays empty: resolving call sites needs a type-aware tool this script avoids.
    """
    rules = rules or load_rules()
    cone: dict[str, list[str]] = {key: [] for key in ("callers", "consumers", "schemas", "migrations", "tests", "contracts")}
    seen: dict[str, set[str]] = {key: set() for key in cone}

    def add(key: str, repo: str, path: str) -> None:
        label = f"{repo}:{path}"
        if label not in seen[key]:
            seen[key].add(label)
            cone[key].append(label)

    role_map = _role_map_from_workspace(workspace)
    targets: dict[str, dict[str, set[str]]] = {}
    for change in changes:
        for candidate in [change.path] + ([change.old_path] if change.old_path else []):
            if _TEST_FILE.search(candidate) and change.path == candidate:
                add("tests", change.repo, candidate)
            if candidate.endswith("/schemas.py"):
                add("schemas", change.repo, candidate)
            if candidate.startswith("alembic/versions/") and change.path == candidate:
                add("migrations", change.repo, candidate)
            if _matches_any(_CONTRACT_PATTERNS.get(role_map.get(change.repo, change.repo), []), candidate) and change.path == candidate:
                add("contracts", change.repo, candidate)
            bucket = targets.setdefault(change.repo, {"py": set(), "ts": set(), "paths": set()})
            bucket["paths"].add(candidate)
            if candidate.endswith(".py"):
                bucket["py"].add(_module_name(candidate))
            elif candidate.endswith(_SOURCE_EXTENSIONS):
                bucket["ts"].add(_strip_extension(candidate))

    for repo, wanted in targets.items():
        root = workspace / repo
        if not root.is_dir():
            continue
        for current, directories, files in os.walk(root):
            directories[:] = sorted(d for d in directories if d not in _SKIP_DIRECTORIES)
            for name in sorted(files):
                if not name.endswith(_SOURCE_EXTENSIONS):
                    continue
                full = Path(current) / name
                rel = full.relative_to(root).as_posix()
                if rel in wanted["paths"]:
                    continue
                try:
                    source = full.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                hit = False
                if name.endswith(".py") and wanted["py"]:
                    imported = _python_imports(source, rel)
                    hit = any(module in imported for module in wanted["py"])
                elif not name.endswith(".py") and wanted["ts"]:
                    hit = bool(_ts_targets(source, rel) & wanted["ts"])
                if hit:
                    add("tests" if _TEST_FILE.search(rel) else "consumers", repo, rel)
    for key in cone:
        cone[key].sort()
    return cone


# Changed lines ------------------------------------------------------------------------


def _parse_unified_zero(diff_text: str) -> dict[str, list[str]]:
    """Added and removed lines per file from `git diff -U0` (no context, no rename detection)."""
    files: dict[str, list[str]] = {}
    old_name = ""
    path = ""
    in_hunk = False
    for line in diff_text.split("\n"):
        if line.startswith("diff --git "):
            in_hunk = False
            old_name = path = ""
        elif not in_hunk and line.startswith("--- "):
            old_name = line[4:].rstrip("\t")  # git appends a TAB after names that contain spaces
        elif not in_hunk and line.startswith("+++ "):
            new_name = line[4:].rstrip("\t")
            source = new_name if new_name != "/dev/null" else old_name
            path = source[2:] if source.startswith(("a/", "b/")) else source
            files.setdefault(path, [])
        elif line.startswith("@@"):
            in_hunk = True
        elif in_hunk and path and line[:1] in {"+", "-"}:
            files[path].append(line[1:])
    return files


def _diff_lines(repo: Path, *args: str) -> dict[str, list[str]]:
    result = subprocess.run(
        ["git", "-c", "core.quotepath=false", "-C", str(repo), "diff", "-U0", "--no-color", "--no-renames", *args],
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        return {}
    return _parse_unified_zero(result.stdout.decode("utf-8", "replace"))


def committed_changed_lines(repo: Path, base: str, head: str) -> dict[str, list[str]]:
    return _diff_lines(repo, base, head)


def worktree_changed_lines(repo: Path) -> dict[str, list[str]]:
    """Tracked edits (staged or not) against HEAD, plus the content of untracked files as added lines."""
    lines = _diff_lines(repo, "HEAD")
    for change in worktree_changes(repo):
        if change.path in lines or change.change_type != "A":
            continue
        file = repo / change.path
        try:
            text = file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        lines[change.path] = text.splitlines()[:MAX_UNTRACKED_LINES]
    return lines


def collect_changes(
    workspace: Path,
    repo_names: list[str],
    base: str | None = None,
    include_worktree: bool = False,
    head: str | None = None,
) -> tuple[list[Change], dict, list[str]]:
    """Changed files and lines of the named repositories, plus any warnings about unreadable ones."""
    merged: dict[tuple[str, str], Change] = {}
    lines: dict[tuple[str, str], list[str]] = {}
    warnings: list[str] = []
    for given in repo_names:
        name = Path(given).name or given  # "backend/" and "./backend" are the same repository
        repo = workspace / given
        if not (repo / ".git").exists():
            warnings.append(f"{name}: repository not found at {repo}")
            continue
        resolved_base = base or merge_base(repo, "origin/main", "main")
        resolved_head = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"{head or 'HEAD'}^{{commit}}"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
        if not resolved_head:
            warnings.append(f"{name}: cannot resolve head '{head or 'HEAD'}'; committed changes were not read")
        elif resolved_base:
            for change in committed_changes(repo, resolved_base, resolved_head):
                merged[(name, change.path)] = change
            for path, text in committed_changed_lines(repo, resolved_base, resolved_head).items():
                lines[(name, path)] = list(text)
        else:
            warnings.append(f"{name}: no merge base with origin/main or main; committed changes were not read")
        if include_worktree:
            for change in worktree_changes(repo):
                earlier = merged.get((name, change.path))
                if earlier and earlier.old_path and not change.old_path:
                    # A committed move followed by an uncommitted edit is still the moved file.
                    change = Change(change.repo, change.path, earlier.change_type, earlier.old_path)
                merged[(name, change.path)] = change
            for path, text in worktree_changed_lines(repo).items():
                lines.setdefault((name, path), []).extend(text)
    return list(merged.values()), lines, warnings


# Command line -------------------------------------------------------------------------


def _parse_path_argument(value: str) -> Change:
    repo, separator, rest = value.partition(":")
    if not separator or not repo or not rest:
        raise ValueError(f"expected repo:path[:A|M|D], got {value!r}")
    change_type = "M"
    head, _sep, tail = rest.rpartition(":")
    if head and tail in {"A", "M", "D"}:
        rest, change_type = head, tail
    return Change(repo, rest, change_type)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--paths", nargs="+", metavar="REPO:PATH[:A|M|D]", help="Classify an explicit file list")
    parser.add_argument("--workspace", type=Path, default=Path("."), help="Workspace root for git mode")
    parser.add_argument("--repos", nargs="+", help="Repository directories to read in git mode")
    parser.add_argument("--base", default=None, help="Base commit (default: merge base with origin/main or main)")
    parser.add_argument("--head", default=None, help="Head commit (default: HEAD); use with --base to classify an older range")
    parser.add_argument("--include-worktree", action="store_true", help="Also read uncommitted and untracked changes")
    parser.add_argument("--with-domains", action="store_true", help="Also print which of the 22 audit domains the change touches")
    parser.add_argument("--declared", default="", help="Class declared in the plan header; the result never goes below it")
    args = parser.parse_args()

    declared = args.declared.strip().upper()
    if declared and declared not in CLASS_ORDER:
        print(f"error: --declared must be one of {', '.join(CLASS_ORDER)}, got {args.declared!r}", file=sys.stderr)
        return 2

    lines: dict = {}
    warnings: list[str] = []
    if args.paths:
        try:
            changes = [_parse_path_argument(value) for value in args.paths]
        except ValueError as error:
            print(f"error: {error}", file=sys.stderr)
            return 2
    elif args.repos:
        changes, lines, warnings = collect_changes(
            args.workspace.resolve(), args.repos, args.base, args.include_worktree, args.head
        )
    else:
        print("error: give --paths, or --repos for git mode", file=sys.stderr)
        return 2

    rules = load_rules()
    role_map = _role_map_from_workspace(args.workspace.resolve()) if args.repos else {}
    result = classify(changes, lines, rules, role_map=role_map)
    computed = result.classification
    effective = effective_classification(declared, computed)
    payload = result.to_dict()
    payload.update(
        {
            "classification_declared": declared,
            "classification_computed": computed,
            "classification": effective,
            "audit_depth": audit_depth_for(effective, rules),
            "plan_template": plan_template_for(effective)[0],
            "plan_budget_bytes": plan_template_for(effective)[1],
            "warnings": warnings,
        }
    )
    if args.with_domains:
        related: list[Change] = []
        if args.repos:
            consumers = dependency_cone(args.workspace.resolve(), changes, rules)["consumers"]
            related = [Change(*label.split(":", 1), "M") for label in consumers]
        payload["domains"] = domain_applicability(changes, lines, rules, related=related, role_map=role_map)
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
