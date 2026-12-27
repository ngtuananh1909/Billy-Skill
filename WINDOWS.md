# Windows Environment & PowerShell Guide

This guide details usage, installation, and troubleshooting of Billy-Skill Agent Skills on **Windows 10/11** using **PowerShell 5.1+**, **PowerShell 7+**, and **Git Bash**.

---

## 1. Prerequisites

1. **PowerShell 5.1 or newer** (built into Windows).
2. **Git for Windows** (optional, recommended for Git Bash users).
3. **Python 3.10+** (in PATH, for running helper validators).
4. Supported Agent IDEs: Antigravity IDE, Claude Code, Cursor, or Codex.

---

## 2. Execution Policy & Non-Elevated Execution

The installer **does not require Administrator privileges** and does not modify system execution policies.

If your PowerShell session restricts script execution, run:
```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```
Or for the current process:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

---

## 3. Installation & Update Commands

### Install
```powershell
# Dry run preview (zero writes)
.\install.ps1 -DryRun

# Standard installation into User scope
.\install.ps1

# Install only for Antigravity IDE / Gemini
.\install.ps1 -TargetAgent gemini

# Install without BMAD skills
.\install.ps1 -NoBmad
```

### Update
```powershell
# Preview updates from local checkout
.\update.ps1 -DryRun

# Apply update
.\update.ps1
```

### Verification & Health Check
```powershell
.\verify.ps1
```

### Safe Uninstall
```powershell
.\uninstall.ps1 -DryRun
.\uninstall.ps1
```

---

## 4. Path Handling & Spaces

- All PowerShell scripts use native .NET path resolution (`[System.IO.Path]::GetFullPath`) to support paths with spaces and Unicode characters (e.g. `C:\Users\Nguyễn Tuấn Anh\...`).
- Physical destinations are deduplicated automatically so identical directories are not touched multiple times.
- Symlinks are **never mandatory**; scripts use safe recursive copies with timestamped collision backups.
