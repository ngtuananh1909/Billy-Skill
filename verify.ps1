<#
.SYNOPSIS
  Billy-Skill Multi-Agent Skills Verification for Windows (PowerShell 5.1+)
#>

param(
    [switch]$CheckVersion
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$VersionCheckScript = Join-Path $ScriptDir "resources\scripts\check_skill_version.py"

function Invoke-RepoVersionCheck {
    if (-not (Test-Path $VersionCheckScript)) {
        Write-Host "  [FAIL] Missing version checker script: $VersionCheckScript" -ForegroundColor Red
        return $false
    }
    Write-Host "Checking repo skill versions against MANIFEST.json..." -ForegroundColor Cyan
    & python3 $VersionCheckScript --check-repo
    if ($LASTEXITCODE -ne 0) {
        Write-Host "  [FAIL] Repo skill version check failed" -ForegroundColor Red
        return $false
    }
    Write-Host "  [PASS] Repo skill versions match MANIFEST.json" -ForegroundColor Green
    return $true
}

if ($CheckVersion) {
    if (Invoke-RepoVersionCheck) { exit 0 } else { exit 1 }
}

$UserHome = [System.Environment]::GetFolderPath('UserProfile')
if (-not $UserHome) { $UserHome = $env:USERPROFILE }

$StateDir = Join-Path $UserHome ".local\state\billy-skill"
$StateFile = Join-Path $StateDir "install-state.json"

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "   Billy-Skill Multi-Agent Skills Verification (Windows)  " -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

$Destinations = @()
if (Test-Path $StateFile) {
    Write-Host "Reading installed destinations from: $StateFile"
    $State = Get-Content -Path $StateFile -Raw | ConvertFrom-Json
    $Destinations = $State.installed_destinations
} else {
    Write-Host "No install-state.json found; checking default locations..."
    $Destinations = @(
        (Join-Path $UserHome ".gemini\config\skills"),
        (Join-Path $UserHome ".claude\skills"),
        (Join-Path $UserHome ".agents\skills")
    )
}

$CoreSkills = @(
    "pick-task",
    "audit-task",
    "audit-epic",
    "safe-git-pr",
    "code-audit",
    "code-review",
    "find-skill",
    "jira-sync",
    "project-init",
    "project-orchestrator",
    "project-skill-creator",
    "auto-task",
    "ba-forge",
    "create-task",
    "review-pr"
)

$TotalChecks = 0
$PassedChecks = 0
$FailedChecks = 0

$TotalChecks++
if (Invoke-RepoVersionCheck) {
    $PassedChecks++
} else {
    $FailedChecks++
}

foreach ($dest in $Destinations) {
    Write-Host "`nVerifying destination: $dest" -ForegroundColor Cyan
    if (-not (Test-Path $dest)) {
        Write-Host "  [WARN] Directory does not exist: $dest" -ForegroundColor Yellow
        continue
    }

    foreach ($skill in $CoreSkills) {
        $TotalChecks++
        $sPath = Join-Path $dest $skill
        $sMd = Join-Path $sPath "SKILL.md"

        if (-not (Test-Path $sPath)) {
            Write-Host "  [FAIL] Missing skill directory: $skill" -ForegroundColor Red
            $FailedChecks++
            continue
        }

        if (-not (Test-Path $sMd)) {
            Write-Host "  [FAIL] Missing SKILL.md in: $skill" -ForegroundColor Red
            $FailedChecks++
            continue
        }

        $content = Get-Content -Path $sMd -Raw
        if ([string]::IsNullOrWhiteSpace($content)) {
            Write-Host "  [FAIL] Empty SKILL.md in: $skill" -ForegroundColor Red
            $FailedChecks++
            continue
        }

        if ($content -notmatch "name:\s+$skill") {
            Write-Host "  [FAIL] SKILL.md name mismatch in: $skill" -ForegroundColor Red
            $FailedChecks++
            continue
        }

        Write-Host "  [PASS] $skill (healthy)" -ForegroundColor Green
        $PassedChecks++
    }
}

Write-Host "`n==========================================================" -ForegroundColor Cyan
Write-Host "Verification Summary: $PassedChecks/$TotalChecks checks passed."
if ($FailedChecks -gt 0) {
    Write-Host "Status: FAILED ($FailedChecks failures)" -ForegroundColor Red
    exit 1
} else {
    Write-Host "Status: ALL CHECKS PASSED" -ForegroundColor Green
    exit 0
}
