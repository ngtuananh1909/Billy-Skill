#!/usr/bin/env python3
"""Ledger merge guard: fail when a merge drops a `### DEC-AW-*` record of agent-work/DECISIONS.md.

A record runs from its `### DEC-AW-<n>` heading to the next heading of level 1 to 3, or to the end of the
file. It is compared after normalization: LF line ends, trailing spaces stripped, blank lines dropped and the
record's own id replaced by `DEC-AW-#`, so renumbering alone is no change. Records form a multiset, because
ids repeat (DEC-AW-030 exists twice).

For a merge M with parents P1..Pn and merge base B, every record of a parent Pi must survive in M, unless
another parent holds fewer copies of it than B (that parent edited or removed it on purpose). A required
record that M lacks is KEPT_WITH_ADDITIONS when a record of M holds all its lines in order, otherwise DROPPED.
In a range A..B, a DROPPED record that a record at B holds in full is RESTORED and passes.

Usage:
  ledger_merge_guard.py --repo PATH (--commit REV | --range A..B) [--file agent-work/DECISIONS.md]

Exit codes: 0 pass, 1 a record was dropped and not restored, 2 usage or git error.
Python 3.10+, standard library only. Byte-identical copies live in audit-task, pick-task and safe-git-pr,
and the docs repo may vendor one under .github/scripts/ for its CI.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import re
import subprocess
import sys

DEFAULT_FILE = "agent-work/DECISIONS.md"
DROPPED = "DROPPED"
KEPT_WITH_ADDITIONS = "KEPT_WITH_ADDITIONS"
RESTORED = "RESTORED"

_HEADING_RE = re.compile(r"^#{1,3}(?:\s|$)")
_RECORD_RE = re.compile(r"^###\s+(DEC-AW-(?:\d{8}-[0-9a-f]{4}|(?!\d{8}-[0-9a-f]{4})\d+))(?!\w)(.*)$")
_TITLE_SEPARATORS = " \t—–-:"


class LedgerGuardError(Exception):
    """A git command failed or an argument is unusable. The command line exits 2."""


@dataclass(frozen=True)
class Record:
    """One `### DEC-AW-*` record. `lines` are normalized; `digest` identifies the record in a multiset."""

    dec_id: str
    title: str
    lines: tuple[str, ...]

    @property
    def digest(self) -> str:
        return hashlib.sha256("\n".join(self.lines).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Finding:
    kind: str
    record: Record
    merge: str
    parent: str


@dataclass
class GuardReport:
    path: str
    findings: list[Finding] = field(default_factory=list)
    checked_merges: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def dropped(self) -> list[Finding]:
        return [finding for finding in self.findings if finding.kind == DROPPED]

    @property
    def ok(self) -> bool:
        return not self.dropped


# Records ------------------------------------------------------------------------------------


def _normalize(dec_id: str, raw_lines: list[str]) -> tuple[str, ...]:
    own_id = re.compile(rf"{re.escape(dec_id)}(?!\w)")
    kept: list[str] = []
    for line in raw_lines:
        stripped = line.rstrip()
        if stripped:
            kept.append(own_id.sub("DEC-AW-#", stripped))
    return tuple(kept)


def parse_records(text: str) -> list[Record]:
    """Every `### DEC-AW-*` record of a ledger text, in file order."""
    records: list[Record] = []
    current: tuple[str, str, list[str]] | None = None

    def close() -> None:
        if current is not None:
            dec_id, title, raw_lines = current
            records.append(Record(dec_id, title, _normalize(dec_id, raw_lines)))

    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if _HEADING_RE.match(line):
            close()
            current = None
            match = _RECORD_RE.match(line)
            if match:
                current = (match.group(1), match.group(2).strip(_TITLE_SEPARATORS), [line])
            continue
        if current is not None:
            current[2].append(line)
    close()
    return records


def holds(container: Record, record: Record) -> bool:
    """True when `container` holds every normalized line of `record`, in order (other lines may sit between)."""
    remaining = iter(container.lines)
    return all(any(line == candidate for candidate in remaining) for line in record.lines)


def removed_records(old: str, new: str) -> list[Record]:
    """Records of the `old` ledger text that the `new` one no longer holds unchanged (multiset difference).

    An empty list means the change only appended records (or touched text outside every record).
    """
    available = Counter(record.digest for record in parse_records(new))
    removed: list[Record] = []
    for record in parse_records(old):
        if available[record.digest] > 0:
            available[record.digest] -= 1
        else:
            removed.append(record)
    return removed


# Git ----------------------------------------------------------------------------------------


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=False)
    except OSError as error:
        raise LedgerGuardError(f"git could not be run ({type(error).__name__})") from error


def _git_out(repo: Path, *args: str) -> str:
    """Stdout of a git command that must succeed. Stderr is never echoed: it may hold a remote URL."""
    done = _git(repo, *args)
    if done.returncode != 0:
        raise LedgerGuardError(f"git {args[0]} failed (exit {done.returncode})")
    return done.stdout.decode("utf-8", "replace").strip()


def resolve_commit(repo: Path, rev: str) -> str:
    if not rev or rev.startswith("-"):
        raise LedgerGuardError(f"cannot resolve {rev!r} to a commit")
    done = _git(repo, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
    sha = done.stdout.decode("utf-8", "replace").strip()
    if done.returncode != 0 or not sha:
        raise LedgerGuardError(f"cannot resolve {rev!r} to a commit")
    return sha


def _blob_id(repo: Path, rev: str, path: str) -> str:
    """The blob id of `path` at `rev`, or '' when the file does not exist there."""
    done = _git(repo, "rev-parse", "--verify", "--quiet", f"{rev}:{path}")
    return done.stdout.decode("utf-8", "replace").strip() if done.returncode == 0 else ""


def ledger_exists(repo: Path, rev: str, path: str = DEFAULT_FILE) -> bool:
    return bool(_blob_id(repo, rev, path))


def _blob_text(repo: Path, blob: str) -> str:
    if not blob:
        return ""
    done = _git(repo, "cat-file", "blob", blob)
    if done.returncode != 0:
        raise LedgerGuardError(f"git cat-file blob {blob[:12]} failed (exit {done.returncode})")
    return done.stdout.decode("utf-8", "replace")


def read_ledger(repo: Path, rev: str, path: str = DEFAULT_FILE) -> str:
    """The ledger text at `rev`; a missing file reads as empty (no records)."""
    return _blob_text(repo, _blob_id(repo, rev, path))


def _merge_base(repo: Path, parents: list[str]) -> str:
    done = _git(repo, "merge-base", "--octopus", *parents)
    if done.returncode == 0:
        return done.stdout.decode("utf-8", "replace").strip()
    if done.returncode == 1:
        return ""  # unrelated histories: no merge base
    raise LedgerGuardError(f"git merge-base failed (exit {done.returncode})")


def _parents(repo: Path, commit: str) -> list[str]:
    return _git_out(repo, "rev-list", "--parents", "-n", "1", commit).split()[1:]


# Checks ---------------------------------------------------------------------------------------


class _Records:
    """Parsed records per blob id, so a blob shared by many commits is read once."""

    def __init__(self, repo: Path, path: str) -> None:
        self.repo, self.path = repo, path
        self._cache: dict[str, list[Record]] = {}

    def blob(self, rev: str) -> str:
        return _blob_id(self.repo, rev, self.path)

    def of_blob(self, blob: str) -> list[Record]:
        if blob not in self._cache:
            self._cache[blob] = parse_records(_blob_text(self.repo, blob))
        return self._cache[blob]


def _merge_findings(records: _Records, merge: str, parents: list[str]) -> list[Finding] | None:
    """Findings of one merge, or None when the merge leaves the ledger as every parent has it."""
    merge_blob = records.blob(merge)
    parent_blobs = [records.blob(parent) for parent in parents]
    if all(blob == merge_blob for blob in parent_blobs):
        return None
    base = _merge_base(records.repo, parents)
    base_counts = Counter(r.digest for r in records.of_blob(records.blob(base))) if base else Counter()
    parent_records = [records.of_blob(blob) for blob in parent_blobs]
    parent_counts = [Counter(r.digest for r in recs) for recs in parent_records]
    merge_records = records.of_blob(merge_blob)
    merge_counts = Counter(r.digest for r in merge_records)

    findings: list[Finding] = []
    seen: set[str] = set()
    for index, recs in enumerate(parent_records):
        for record in recs:
            if record.digest in seen:
                continue
            seen.add(record.digest)
            required, owner = 0, index
            for position, counts in enumerate(parent_counts):
                others = [c for other, c in enumerate(parent_counts) if other != position]
                if counts[record.digest] > required and not any(c[record.digest] < base_counts[record.digest] for c in others):
                    required, owner = counts[record.digest], position
            missing = required - merge_counts[record.digest]
            if missing <= 0:
                continue
            # Report the copy the owning parent holds: a renumbered twin has the same digest but another id.
            owned = next(r for r in parent_records[owner] if r.digest == record.digest)
            kind = KEPT_WITH_ADDITIONS if any(holds(kept, owned) for kept in merge_records) else DROPPED
            findings.extend(Finding(kind, owned, merge, parents[owner]) for _ in range(missing))
    return findings


def check_merge(repo: Path, commit: str, path: str = DEFAULT_FILE) -> GuardReport:
    """Check one merge commit, without restoration. A non-merge commit passes with a note."""
    report = GuardReport(path)
    sha = resolve_commit(repo, commit)
    parents = _parents(repo, sha)
    if len(parents) < 2:
        report.notes.append(f"not a merge commit: {sha[:12]}")
        return report
    findings = _merge_findings(_Records(repo, path), sha, parents)
    if findings is not None:
        report.checked_merges.append(sha)
        report.findings.extend(findings)
    return report


def check_range(repo: Path, base: str, head: str, path: str = DEFAULT_FILE) -> GuardReport:
    """Check every merge of `base..head` (all of `head`'s history when `base` is empty).

    No path filter is used: history simplification would hide a merge that kept one parent's file whole.
    A DROPPED record that a record at `head` holds in full counts as RESTORED.
    """
    report = GuardReport(path)
    head_sha = resolve_commit(repo, head)
    spec = f"{resolve_commit(repo, base)}..{head_sha}" if base else head_sha
    records = _Records(repo, path)
    for line in _git_out(repo, "rev-list", "--merges", "--parents", "--reverse", spec).splitlines():
        merge, *parents = line.split()
        findings = _merge_findings(records, merge, parents)
        if findings is None:
            continue
        report.checked_merges.append(merge)
        report.findings.extend(findings)
    if report.dropped:
        at_head = records.of_blob(records.blob(head_sha))
        report.findings = [
            Finding(RESTORED, f.record, f.merge, f.parent) if f.kind == DROPPED and any(holds(r, f.record) for r in at_head) else f
            for f in report.findings
        ]
    return report


# Command line -----------------------------------------------------------------------------------


def format_report(report: GuardReport) -> str:
    lines = list(report.notes)
    for finding in report.findings:
        lines.append(
            f"{finding.kind:<19} {finding.record.dec_id:<11} merge {finding.merge[:7]}  parent {finding.parent[:7]}  {finding.record.title}"
        )
    counts = Counter(finding.kind for finding in report.findings)
    lines.append(
        f"Checked {len(report.checked_merges)} merge(s) that change {report.path}: "
        f"{counts[DROPPED]} {DROPPED}, {counts[RESTORED]} {RESTORED}, {counts[KEPT_WITH_ADDITIONS]} {KEPT_WITH_ADDITIONS}"
    )
    if not report.ok:
        lines.append(
            "Restore each DROPPED record on main with an append-only commit (a new id, the original lines verbatim, "
            "notes as new lines) and tell the Project Lead."
        )
    lines.append(f"LEDGER_GUARD: {'PASS' if report.ok else 'FAIL'}")
    return "\n".join(lines)


def _split_range(value: str) -> tuple[str, str]:
    base, separator, head = value.partition("..")
    if not separator or not head or head.startswith("."):
        raise LedgerGuardError(f"--range must look like A..B, got {value!r}")
    return base, head


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", required=True, type=Path, help="Git repository to check")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--commit", help="Check one merge commit (no restoration)")
    target.add_argument("--range", dest="range_spec", metavar="A..B", help="Check every merge of A..B; A may be empty")
    parser.add_argument("--file", default=DEFAULT_FILE, help=f"Ledger path inside the repository (default {DEFAULT_FILE})")
    args = parser.parse_args(argv)
    try:
        repo = args.repo.resolve()
        if not repo.is_dir() or _git(repo, "rev-parse", "--git-dir").returncode != 0:
            raise LedgerGuardError(f"{args.repo} is not a git repository")
        if args.commit:
            report = check_merge(repo, args.commit, args.file)
        else:
            base, head = _split_range(args.range_spec)
            report = check_range(repo, base, head, args.file)
    except LedgerGuardError as error:
        print(f"ledger_merge_guard: error: {error}", file=sys.stderr)
        return 2
    print(format_report(report))
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
