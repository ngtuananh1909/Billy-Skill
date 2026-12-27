#!/usr/bin/env python3
"""Two-tier SemVer version check and repository parity validator for Smart5-Skill.

Modes:
  1. Repository validation (--check-repo):
     Ensures every core-skills/*/SKILL.md declares a valid SemVer `version: X.Y.Z`
     in YAML frontmatter matching its per-skill `version` in MANIFEST.json, and
     that every skill declared in MANIFEST.json exists under core-skills/.

  2. Runtime 2-tier check (--skill NAME [--installed-skill-md PATH] [--no-remote]):
     - Tier 1 (local): compares installed SKILL.md version against
       <repo>/MANIFEST.json. On mismatch or missing version, exits 1 with a
       Vietnamese message and the exact update command (`./update.sh` on
       Linux/macOS or `.\\update.ps1` on Windows).
     - Tier 2 (remote, unless --no-remote): runs `git -C <repo> fetch --quiet
       origin main` with a short timeout (default 8s). If
       `origin/main:MANIFEST.json` has a higher SemVer for the skill, exits 1
       blocking with `git pull && ./update.sh`. If fetch/network fails or times
       out, prints `OFFLINE_WARNING` to stderr and exits 0 (when Tier 1 passed).

Python 3.10+, standard library only.
Exit codes: 0 OK (or offline warning after Tier 1 pass), 1 mismatch/outdated, 2 usage/IO error.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
_INLINE_COMMENT_RE = re.compile(r"\s+#")
DEFAULT_FETCH_TIMEOUT = 8


def _update_cmd() -> str:
    return r".\update.ps1" if sys.platform == "win32" else "./update.sh"


def _pull_and_update_cmd() -> str:
    return r"git pull && .\update.ps1" if sys.platform == "win32" else "git pull && ./update.sh"


def parse_semver(value: str | None) -> tuple[int, int, int] | None:
    """Parse strict SemVer `X.Y.Z` into an integer tuple, or None if invalid."""
    if not isinstance(value, str):
        return None
    match = SEMVER_RE.fullmatch(value.strip())
    if not match:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def _unquote(raw: str) -> str:
    cleaned = _INLINE_COMMENT_RE.split(raw.strip(), maxsplit=1)[0].strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ('"', "'"):
        return cleaned[1:-1].strip()
    return cleaned


def read_skill_version(skill_md: Path) -> str | None:
    """Extract top-level YAML frontmatter `version` from a SKILL.md file."""
    if not skill_md.is_file():
        return None
    text = skill_md.read_text(encoding="utf-8").lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if line.startswith(" ") or line.startswith("\t"):
            continue
        key, sep, value = line.partition(":")
        if sep and key.strip() == "version":
            return _unquote(value)
    return None


def load_manifest(manifest_path: Path) -> dict:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{manifest_path} must be a JSON object")
    skills = data.get("skills")
    if not isinstance(skills, list):
        raise ValueError(f"{manifest_path} must contain a 'skills' list")
    return data


def manifest_skill_versions(manifest: dict) -> dict[str, str | None]:
    """Map skill name -> version string (or None when omitted) from MANIFEST.json."""
    result: dict[str, str | None] = {}
    for entry in manifest.get("skills", []):
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or "").strip()
        if not name:
            continue
        raw_version = entry.get("version")
        result[name] = raw_version.strip() if isinstance(raw_version, str) else None
    return result


def default_repo_root() -> Path:
    script_root = Path(__file__).resolve().parents[2]
    if (script_root / "MANIFEST.json").is_file():
        return script_root
    return Path.cwd().resolve()


def find_installed_skill_md(skill_name: str, repo_root: Path) -> Path | None:
    """Auto-detect installed SKILL.md path for a skill."""
    home = Path.home()
    candidates = [
        home / ".gemini" / "config" / "skills" / skill_name / "SKILL.md",
        home / ".gemini" / "antigravity" / "skills" / skill_name / "SKILL.md",
        home / ".claude" / "skills" / skill_name / "SKILL.md",
        home / ".agents" / "skills" / skill_name / "SKILL.md",
        home / ".codex" / "skills" / skill_name / "SKILL.md",
        repo_root / "skills" / skill_name / "SKILL.md",
        repo_root / "core-skills" / skill_name / "SKILL.md",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def check_repo(repo_root: Path) -> dict:
    """Validate every core-skills/*/SKILL.md matches MANIFEST.json per-skill SemVer."""
    manifest_path = repo_root / "MANIFEST.json"
    core_dir = repo_root / "core-skills"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"MANIFEST.json not found at {manifest_path}")
    if not core_dir.is_dir():
        raise FileNotFoundError(f"core-skills directory not found at {core_dir}")

    manifest = load_manifest(manifest_path)
    manifest_versions = manifest_skill_versions(manifest)
    errors: list[str] = []
    checked: dict[str, dict[str, str | None]] = {}

    skill_mds = sorted(core_dir.glob("*/SKILL.md"))
    seen_skills: set[str] = set()
    for skill_md in skill_mds:
        skill_name = skill_md.parent.name
        seen_skills.add(skill_name)
        fm_version = read_skill_version(skill_md)
        mf_version = manifest_versions.get(skill_name)
        checked[skill_name] = {
            "frontmatter_version": fm_version,
            "manifest_version": mf_version,
        }
        if fm_version is None:
            errors.append(f"{skill_name}: missing 'version' in core-skills/{skill_name}/SKILL.md frontmatter")
        elif parse_semver(fm_version) is None:
            errors.append(f"{skill_name}: invalid SemVer '{fm_version}' in core-skills/{skill_name}/SKILL.md")

        if skill_name not in manifest_versions:
            errors.append(f"{skill_name}: missing entry in MANIFEST.json")
        elif mf_version is None:
            errors.append(f"{skill_name}: missing 'version' field in MANIFEST.json")
        elif parse_semver(mf_version) is None:
            errors.append(f"{skill_name}: invalid SemVer '{mf_version}' in MANIFEST.json")
        elif fm_version is not None and parse_semver(fm_version) is not None and fm_version != mf_version:
            errors.append(
                f"{skill_name}: version mismatch (SKILL.md={fm_version}, MANIFEST.json={mf_version})"
            )

    for skill_name in sorted(manifest_versions):
        if skill_name not in seen_skills:
            errors.append(f"{skill_name}: listed in MANIFEST.json but core-skills/{skill_name}/SKILL.md is missing")

    return {
        "ok": len(errors) == 0,
        "mode": "check-repo",
        "repo": str(repo_root),
        "checked_count": len(checked),
        "skills": checked,
        "errors": errors,
    }


def _run_git(repo_root: Path, args: list[str], timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def check_skill(
    repo_root: Path,
    skill_name: str,
    installed_skill_md: Path | None = None,
    *,
    no_remote: bool = False,
    timeout: int = DEFAULT_FETCH_TIMEOUT,
) -> tuple[int, dict]:
    """Run Tier 1 (local) and optionally Tier 2 (remote) version check for one skill."""
    manifest_path = repo_root / "MANIFEST.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"MANIFEST.json not found at {manifest_path}")

    manifest = load_manifest(manifest_path)
    manifest_versions = manifest_skill_versions(manifest)
    update_cmd = _update_cmd()
    pull_update_cmd = _pull_and_update_cmd()

    if skill_name not in manifest_versions:
        msg = (
            f"Skill '{skill_name}' không tồn tại trong MANIFEST.json tại {manifest_path}. "
            f"Hãy chạy: {update_cmd}"
        )
        return 1, {
            "ok": False,
            "tier": "tier1_local",
            "reason": "SKILL_MISSING_IN_MANIFEST",
            "skill": skill_name,
            "message": msg,
            "command": update_cmd,
        }

    local_version = manifest_versions[skill_name]
    local_semver = parse_semver(local_version)
    if local_semver is None:
        msg = (
            f"Skill '{skill_name}' thiếu hoặc có version SemVer không hợp lệ trong MANIFEST.json "
            f"({local_version!r}). Hãy chạy: {update_cmd}"
        )
        return 1, {
            "ok": False,
            "tier": "tier1_local",
            "reason": "INVALID_LOCAL_MANIFEST_VERSION",
            "skill": skill_name,
            "local_version": local_version,
            "message": msg,
            "command": update_cmd,
        }

    skill_md_path = installed_skill_md if installed_skill_md is not None else find_installed_skill_md(skill_name, repo_root)
    if skill_md_path is None or not skill_md_path.is_file():
        msg = (
            f"Không tìm thấy SKILL.md đã cài cho '{skill_name}'. "
            f"Hãy cập nhật skill bằng lệnh: {update_cmd}"
        )
        return 1, {
            "ok": False,
            "tier": "tier1_local",
            "reason": "INSTALLED_SKILL_MISSING",
            "skill": skill_name,
            "local_version": local_version,
            "installed_skill_md": str(skill_md_path) if skill_md_path else None,
            "message": msg,
            "command": update_cmd,
        }

    installed_version = read_skill_version(skill_md_path)
    installed_semver = parse_semver(installed_version)
    if installed_semver is None:
        msg = (
            f"Skill '{skill_name}' đang cài tại {skill_md_path} thiếu hoặc sai định dạng version "
            f"({installed_version!r}); bản trong repo là {local_version}. "
            f"Hãy chạy: {update_cmd}"
        )
        return 1, {
            "ok": False,
            "tier": "tier1_local",
            "reason": "INVALID_INSTALLED_VERSION",
            "skill": skill_name,
            "local_version": local_version,
            "installed_version": installed_version,
            "installed_skill_md": str(skill_md_path),
            "message": msg,
            "command": update_cmd,
        }

    if installed_semver != local_semver:
        msg = (
            f"Phiên bản skill '{skill_name}' không khớp với repo local "
            f"(đang cài: {installed_version}, repo local: {local_version}). "
            f"Hãy chạy: {update_cmd}"
        )
        return 1, {
            "ok": False,
            "tier": "tier1_local",
            "reason": "LOCAL_VERSION_MISMATCH",
            "skill": skill_name,
            "local_version": local_version,
            "installed_version": installed_version,
            "installed_skill_md": str(skill_md_path),
            "message": msg,
            "command": update_cmd,
        }

    result: dict = {
        "ok": True,
        "tier": "tier1_local",
        "skill": skill_name,
        "local_version": local_version,
        "installed_version": installed_version,
        "installed_skill_md": str(skill_md_path),
        "remote_checked": False,
    }

    if no_remote:
        result["message"] = f"Skill '{skill_name}' hợp lệ ở local ({installed_version}); đã bỏ qua kiểm tra remote."
        return 0, result

    # Tier 2: check origin/main:MANIFEST.json
    try:
        fetch_proc = _run_git(repo_root, ["fetch", "--quiet", "origin", "main"], timeout=timeout)
    except subprocess.TimeoutExpired:
        warning = (
            f"OFFLINE_WARNING: Không thể kết nối origin/main để kiểm tra bản mới cho '{skill_name}' "
            f"(hết thời gian {timeout}s). Tier 1 local đã đạt ({installed_version})."
        )
        result["tier"] = "tier2_remote_offline"
        result["warning"] = warning
        return 0, result
    except OSError as error:
        warning = (
            f"OFFLINE_WARNING: Không thể chạy git fetch cho '{skill_name}' ({type(error).__name__}). "
            f"Tier 1 local đã đạt ({installed_version})."
        )
        result["tier"] = "tier2_remote_offline"
        result["warning"] = warning
        return 0, result

    if fetch_proc.returncode != 0:
        warning = (
            f"OFFLINE_WARNING: git fetch origin main thất bại (exit {fetch_proc.returncode}) "
            f"khi kiểm tra bản mới cho '{skill_name}'. Tier 1 local đã đạt ({installed_version})."
        )
        result["tier"] = "tier2_remote_offline"
        result["warning"] = warning
        return 0, result

    try:
        show_proc = _run_git(repo_root, ["show", "origin/main:MANIFEST.json"], timeout=timeout)
    except (subprocess.TimeoutExpired, OSError) as error:
        warning = (
            f"OFFLINE_WARNING: Không thể đọc origin/main:MANIFEST.json ({type(error).__name__}). "
            f"Tier 1 local đã đạt ({installed_version})."
        )
        result["tier"] = "tier2_remote_offline"
        result["warning"] = warning
        return 0, result

    if show_proc.returncode != 0:
        warning = (
            f"OFFLINE_WARNING: Không tìm thấy origin/main:MANIFEST.json (exit {show_proc.returncode}). "
            f"Tier 1 local đã đạt ({installed_version})."
        )
        result["tier"] = "tier2_remote_offline"
        result["warning"] = warning
        return 0, result

    try:
        remote_manifest = json.loads(show_proc.stdout)
    except json.JSONDecodeError:
        warning = (
            f"OFFLINE_WARNING: origin/main:MANIFEST.json không phải JSON hợp lệ. "
            f"Tier 1 local đã đạt ({installed_version})."
        )
        result["tier"] = "tier2_remote_offline"
        result["warning"] = warning
        return 0, result

    remote_versions = manifest_skill_versions(remote_manifest) if isinstance(remote_manifest, dict) else {}
    remote_version = remote_versions.get(skill_name)
    remote_semver = parse_semver(remote_version)
    result["remote_checked"] = True
    result["remote_version"] = remote_version

    if remote_semver is not None and remote_semver > installed_semver:
        msg = (
            f"Đã có phiên bản mới cho skill '{skill_name}' trên origin/main "
            f"(đang cài: {installed_version}, remote: {remote_version}). "
            f"Hãy chạy: {pull_update_cmd}"
        )
        return 1, {
            **result,
            "ok": False,
            "tier": "tier2_remote",
            "reason": "REMOTE_VERSION_NEWER",
            "message": msg,
            "command": pull_update_cmd,
        }

    result["tier"] = "tier2_remote"
    result["message"] = f"Skill '{skill_name}' đã ở phiên bản mới nhất ({installed_version})."
    return 0, result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=None,
        help="Path to Smart5-Skill repository root (default: auto-detected)",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--check-repo",
        action="store_true",
        help="Validate all core-skills/*/SKILL.md versions match MANIFEST.json",
    )
    mode.add_argument(
        "--skill",
        default=None,
        help="Check a single installed skill (Tier 1 local + Tier 2 remote)",
    )
    parser.add_argument(
        "--installed-skill-md",
        type=Path,
        default=None,
        help="Explicit path to installed SKILL.md (optional; auto-detected when omitted)",
    )
    parser.add_argument(
        "--no-remote",
        action="store_true",
        help="Skip Tier 2 remote git fetch check",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_FETCH_TIMEOUT,
        help=f"Remote git fetch timeout in seconds (default: {DEFAULT_FETCH_TIMEOUT})",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit JSON output",
    )
    args = parser.parse_args(argv)
    repo_root = (args.repo or default_repo_root()).resolve()

    try:
        if args.check_repo:
            report = check_repo(repo_root)
            if args.as_json:
                print(json.dumps(report, indent=2, ensure_ascii=False))
            else:
                if report["ok"]:
                    print(f"VERSION_CHECK: PASS ({report['checked_count']} skill(s) verified)")
                else:
                    for err in report["errors"]:
                        print(f"ERROR: {err}", file=sys.stderr)
                    print(f"VERSION_CHECK: FAIL ({len(report['errors'])} error(s))")
            return 0 if report["ok"] else 1

        code, result = check_skill(
            repo_root,
            args.skill,
            args.installed_skill_md,
            no_remote=args.no_remote,
            timeout=args.timeout,
        )
        if args.as_json:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            if result.get("warning"):
                print(result["warning"], file=sys.stderr)
            elif code != 0 and result.get("message"):
                print(result["message"], file=sys.stderr)
            elif result.get("message"):
                print(result["message"])
        return code
    except (FileNotFoundError, ValueError, OSError, json.JSONDecodeError) as error:
        print(f"check_skill_version: error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
