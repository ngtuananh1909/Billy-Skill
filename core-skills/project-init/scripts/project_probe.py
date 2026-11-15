#!/usr/bin/env python3
"""Portable, read-only workspace inventory. No project code execution or network.

Output is evidence for a coding agent, NOT proof that source has been fully understood.
"""
import argparse
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

SKIP_DIRS = {'.git', 'node_modules', '.venv', 'venv', 'vendor', 'dist', 'build', 'out',
             'coverage', '__pycache__', 'target', '.next', '.nuxt', '.turbo', '.cache',
             'bin', 'obj', '.idea', '.gradle', '.terraform', '.pnpm-store'}
DOC_DIRS = {'knowledge-base', 'knowledge_base', 'knowledgebase', 'docs', 'documentation',
            'wiki', 'adr', 'adrs', 'architecture', '.knowledge-base', 'specs', 'design'}
DOC_FILES = {'agents.md', 'gemini.md', 'claude.md', 'readme.md', 'contributing.md',
             'architecture.md', 'design.md', 'requirements.md', 'api.md', 'makefile',
             'taskfile.yml', 'justfile', 'workspace.yaml', 'workspace.yml'}
MANIFESTS = {'package.json', 'pnpm-workspace.yaml', 'cargo.toml', 'go.mod', 'pyproject.toml',
             'requirements.txt', 'pom.xml', 'build.gradle', 'build.gradle.kts',
             'composer.json', 'docker-compose.yml', 'compose.yml', 'dockerfile',
             'global.json', 'directory.build.props', 'makefile', 'taskfile.yml',
             'justfile', '.gitlab-ci.yml', 'azure-pipelines.yml', 'nuget.config'}
EXTENSIONS = {'.sln': 'dotnet', '.slnx': 'dotnet', '.csproj': 'dotnet',
              '.fsproj': 'dotnet', '.ts': 'typescript', '.tsx': 'typescript',
              '.js': 'javascript', '.jsx': 'javascript', '.py': 'python',
              '.rs': 'rust', '.go': 'go', '.java': 'java', '.kt': 'kotlin',
              '.php': 'php', '.rb': 'ruby', '.swift': 'swift', '.dart': 'dart'}


def run_git(folder, *args, timeout=25):
    try:
        proc = subprocess.run(['git', '-C', str(folder), *args], capture_output=True,
                              timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return proc.stdout if proc.returncode == 0 else None


def git_root(folder):
    out = run_git(folder, 'rev-parse', '--show-toplevel')
    if out is None:
        return None
    return Path(os.fsdecode(out).strip()).resolve()


def discover(workspace, max_depth=12, max_dirs=30000):
    """Detect independent Git worktrees including those with .git FILE markers."""
    repos, warnings, visited = set(), [], 0
    current = git_root(workspace)
    if current and current == workspace:
        repos.add(current)
    stack = [(workspace, 0)]
    while stack:
        folder, depth = stack.pop()
        visited += 1
        if visited > max_dirs:
            warnings.append(f'directory_limit_exceeded:{max_dirs}')
            break
        try:
            children = sorted(folder.iterdir(), key=lambda p: p.name)
        except (PermissionError, OSError):
            warnings.append(f'unreadable_directory:{folder.relative_to(workspace)}')
            continue
        for child in children:
            if child.is_symlink() or not child.is_dir() or child.name.lower() in SKIP_DIRS:
                continue
            if (child / '.git').exists():
                root = git_root(child)
                if root == child.resolve():
                    repos.add(root)
            if depth < max_depth:
                stack.append((child, depth + 1))
            else:
                warnings.append(f'depth_limit:{child.relative_to(workspace)}')
    if current and current != workspace and not repos:
        repos.add(current)
        warnings.append('workspace_inside_existing_git_checkout')
    return sorted(repos, key=str), sorted(set(warnings)), visited


def root_docs(root):
    found = []
    try:
        for p in root.iterdir():
            if p.is_symlink():
                continue
            if p.is_dir() and p.name.lower() in DOC_DIRS:
                found.append(p.name + '/')
            elif p.is_file() and p.name.lower() in DOC_FILES:
                found.append(p.name)
    except (PermissionError, OSError):
        pass
    return sorted(found)


def tracked_paths(root):
    raw = run_git(root, 'ls-files', '-z', '--cached', '--', timeout=45)
    if raw is None:
        return []
    return [os.fsdecode(x) for x in raw.split(b'\0') if x]


def file_inventory(root, paths):
    manifests, languages, ci, source_areas, docs = [], {}, [], set(), []
    for name in paths:
        parts = Path(name).parts
        if not parts or any(p in SKIP_DIRS for p in parts):
            continue
        low = Path(name).name.lower()
        if low in MANIFESTS or low.endswith(('.sln', '.slnx', '.csproj', '.fsproj')):
            manifests.append(name)
        ext = Path(name).suffix.lower()
        if ext in EXTENSIONS:
            tag = EXTENSIONS[ext]
            languages[tag] = languages.get(tag, 0) + 1
            if len(parts) > 1:
                source_areas.add(parts[0])
            else:
                source_areas.add('.')
        if '.github/workflows/' in name or name.startswith(('.gitlab-ci', '.circleci/', '.buildkite/')):
            ci.append(name)
        if len(parts) > 1 and parts[0].lower() in DOC_DIRS and low.endswith(('.md', '.mdx', '.rst')):
            docs.append(name)
    return {'tracked_files': len(paths), 'language_file_counts': dict(sorted(languages.items())),
            'manifests': sorted(manifests)[:160], 'ci_files': sorted(ci)[:80],
            'source_areas': sorted(source_areas)[:120], 'knowledge_doc_examples': sorted(docs)[:80],
            'inventory_truncated': bool(len(manifests) > 160 or len(source_areas) > 120 or len(docs) > 80)}


def fingerprint(root):
    """HEAD and filesystem metadata of changed source files; never read file contents.

    Generated .agent-context files and AGENTS.md are excluded from the worktree
    digest so init does not invalidate itself immediately.
    """
    sha_raw = run_git(root, 'rev-parse', '--verify', 'HEAD')
    sha = os.fsdecode(sha_raw).strip() if sha_raw else None
    status = run_git(root, 'status', '--porcelain=v1', '-z', '--untracked-files=normal')
    dirty = status is None or bool(status)
    changed = run_git(root, 'diff', 'HEAD', '--name-only', '-z')
    untracked = run_git(root, 'ls-files', '--others', '--exclude-standard', '-z')
    paths = set()
    if changed is not None and untracked is not None:
        for entry in changed.split(b'\0') + untracked.split(b'\0'):
            if not entry:
                continue
            rel = os.fsdecode(entry)
            if rel == 'AGENTS.md' or rel.startswith('.agent-context/'):
                continue
            paths.add(rel)
        fingerprints = []
        for rel in sorted(paths):
            try:
                p = root / rel
                if p.is_symlink():
                    fingerprints.append((rel, 'SYMLINK'))
                elif p.is_file():
                    stat = p.stat()
                    fingerprints.append((rel, stat.st_size, stat.st_mtime_ns))
                else:
                    fingerprints.append((rel, 'MISSING_OR_NOT_FILE'))
            except OSError:
                fingerprints.append((rel, 'UNREADABLE'))
        digest = hashlib.sha256(json.dumps(fingerprints, ensure_ascii=False).encode()).hexdigest()
    else:
        digest = None
    return {'head_sha': sha, 'worktree_dirty': dirty,
            'source_worktree_fingerprint': digest}


def select_repositories(repos, workspace, selected):
    if not selected:
        return repos
    out = []
    for term in selected:
        path = (workspace / term).resolve() if not Path(term).is_absolute() else Path(term).resolve()
        options = [r for r in repos if r.name == term or r == path]
        if len(options) != 1:
            raise ValueError(f'Unknown/ambiguous repository {term!r}; candidates: {[str(r) for r in repos]}')
        if options[0] not in out:
            out.append(options[0])
    return out


def find_workspace_manifest(workspace, repos):
    for candidate in [workspace / 'workspace.yaml', workspace / 'workspace.yml']:
        if candidate.is_file():
            return candidate
    for r in repos:
        for candidate in [r / 'workspace.yaml', r / 'workspace.yml']:
            if candidate.is_file():
                return candidate
    return None


def parse_workspace_manifest(manifest_path):
    if not manifest_path or not manifest_path.is_file():
        return None
    try:
        content = manifest_path.read_text(encoding='utf-8')
        try:
            import yaml
            data = yaml.safe_load(content)
            if isinstance(data, dict):
                return data
        except ImportError:
            pass

        data = {}
        current_section = None
        for line in content.splitlines():
            raw_line = line
            stripped = line.strip()
            if not stripped or stripped.startswith('#') or ':' not in stripped:
                continue
            k, v = stripped.split(':', 1)
            k, v = k.strip(), v.strip()
            # If not indented, top-level key
            if not raw_line.startswith((' ', '\t')):
                if not v:
                    data[k] = {}
                    current_section = k
                else:
                    data[k] = v
                    current_section = None
            else:
                # Indented key under section
                if current_section and isinstance(data.get(current_section), dict):
                    data[current_section][k] = v
                else:
                    data[k] = v
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def inventory(workspace, repos, selected, warnings, visited):
    results = []
    for root in selected:
        files = tracked_paths(root)
        branch_raw = run_git(root, 'symbolic-ref', '-q', '--short', 'HEAD')
        branch = os.fsdecode(branch_raw).strip() if branch_raw else None
        results.append({'name': root.name, 'path': str(root),
                        'relative_path': os.path.relpath(root, workspace),
                        'branch': branch, **fingerprint(root),
                        'documentation_entrypoints': root_docs(root),
                        'source_inventory': file_inventory(root, files)})
    manifest_file = find_workspace_manifest(workspace, repos)
    manifest_data = parse_workspace_manifest(manifest_file)
    canonical_docs = None
    if manifest_data:
        doc_sec = manifest_data.get('documentation')
        if isinstance(doc_sec, dict):
            canonical_docs = doc_sec.get('canonical_repo')
        elif isinstance(doc_sec, str):
            canonical_docs = doc_sec
        else:
            canonical_docs = manifest_data.get('canonical_repo') or manifest_data.get('documentation_repo')
    manifest_rel = None
    if manifest_file:
        try:
            manifest_rel = str(manifest_file.relative_to(workspace))
        except ValueError:
            manifest_rel = str(manifest_file)
    return {'schema_version': 1, 'workspace': str(workspace), 'workspace_documents': root_docs(workspace),
            'workspace_manifest': manifest_rel, 'canonical_docs_repo': canonical_docs,
            'repository_count_discovered': len(repos), 'repository_count_selected': len(selected),
            'all_repository_paths': [str(p) for p in repos], 'directories_traversed': visited,
            'discovery_warnings': warnings, 'repositories': results,
            'analysis_level': 'machine_inventory_only',
            'caveat': 'File list + Git state only. Architecture, behavior, test safety and documentation claims require human/agent source verification.'}


def cli(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--workspace', default='.')
    p.add_argument('--repo', action='append', default=[], help='Repeat to select one or more repositories; no --repo = all')
    p.add_argument('--max-depth', type=int, default=12)
    p.add_argument('--max-dirs', type=int, default=30000)
    p.add_argument('--output', help='Optional JSON output path; no source changes otherwise')
    args = p.parse_args(argv)
    workspace = Path(args.workspace).expanduser().resolve()
    if not workspace.is_dir() or args.max_depth < 1 or args.max_depth > 40 or args.max_dirs < 1:
        p.error('Invalid workspace or scan limits')
    repos, warnings, visited = discover(workspace, args.max_depth, args.max_dirs)
    try:
        selected = select_repositories(repos, workspace, args.repo)
    except ValueError as exc:
        p.error(str(exc))
    result = inventory(workspace, repos, selected, warnings, visited)
    payload = json.dumps(result, indent=2, ensure_ascii=False) + '\n'
    if args.output:
        output = Path(args.output).expanduser().resolve()
        if output.exists():
            p.error('Refusing to overwrite existing --output file')
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(payload, encoding='utf-8')
        print(f'INVENTORY_WRITTEN={output}')
    else:
        print(payload, end='')
    return 0 if repos else 3


if __name__ == '__main__':
    sys.exit(cli())
