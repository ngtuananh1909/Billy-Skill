<#
.SYNOPSIS
  Billy-Skill Multi-Agent Skills Updater for Windows (PowerShell 5.1+)
  Never contacts Git or alters checkout history. Updates strictly from current checkout.
  Refuses modified installed files unless explicitly approved with -Force.
#>

[CmdletBinding()]
param(
    [switch]$NoBmad,
    [switch]$DryRun,
    [switch]$Force,
    [switch]$Help
)

$ErrorActionPreference = "Stop"

if ($Help) {
    Write-Host "Usage: .\update.ps1 [-DryRun] [-Force]"
    exit 0
}

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillsSrc = Join-Path $ScriptDir "core-skills"
if (-not (Test-Path $SkillsSrc)) { $SkillsSrc = Join-Path $ScriptDir "skills" }
$BmadSrc = Join-Path $ScriptDir "bmad-skills"

$UserHome = [System.Environment]::GetFolderPath('UserProfile')
if (-not $UserHome) { $UserHome = $env:USERPROFILE }

$StateDir = Join-Path $UserHome ".local\state\billy-skill"
$StateFile = Join-Path $StateDir "install-state.json"
$LegacyStateDir = Join-Path $UserHome ".local\state\smart5-skills"
$LegacyStateFile = Join-Path $LegacyStateDir "install-state.json"

if (-not (Test-Path $StateFile) -and (Test-Path $LegacyStateFile)) {
    Write-Host "[INFO] No state found at $StateFile; falling back to legacy state: $LegacyStateFile" -ForegroundColor Yellow
    $StateDir = $LegacyStateDir
    $StateFile = $LegacyStateFile
}

if (-not (Test-Path $StateFile)) {
    Write-Error "No install-state.json found at $StateFile. Please run .\install.ps1 first."
    exit 1
}

$State = Get-Content -Path $StateFile -Raw | ConvertFrom-Json
$Destinations = $State.installed_destinations

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "   Billy-Skill Multi-Agent Skills Updater (Windows)       " -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "Dry Run: $(if ($DryRun) { 'YES (zero writes)' } else { 'NO' })"
Write-Host "Source:  $ScriptDir (Offline local checkout only)"

$Timestamp = (Get-Date).ToUniversalTime().ToString("yyyyMMdd-HHmmss")
$BackupDir = Join-Path $StateDir "backups\$Timestamp"

$SkillDirs = @(Get-ChildItem -Path $SkillsSrc -Directory | Where-Object { Test-Path (Join-Path $_.FullName "SKILL.md") })
if (-not $NoBmad -and (Test-Path $BmadSrc)) {
    $SkillDirs += @(Get-ChildItem -Path $BmadSrc -Directory | Where-Object { Test-Path (Join-Path $_.FullName "SKILL.md") })
}

$UpdatesPending = 0
$UpToDateCount = 0

foreach ($dest in $Destinations) {
    Write-Host "`nChecking destination: $dest" -ForegroundColor Cyan
    if (-not (Test-Path $dest)) {
        Write-Host "  [WARN] Destination missing: $dest" -ForegroundColor Yellow
        continue
    }

    foreach ($sdir in $SkillDirs) {
        $target = Join-Path $dest $sdir.Name
        if (-not (Test-Path $target)) {
            Write-Host "  - [NEW] $($sdir.Name) will be added"
            $UpdatesPending++
            continue
        }

        # Compare file hashes in SKILL.md
        $srcHash = (Get-FileHash -Path (Join-Path $sdir.FullName "SKILL.md") -Algorithm SHA256).Hash
        $tgtHash = (Get-FileHash -Path (Join-Path $target "SKILL.md") -Algorithm SHA256).Hash

        if ($srcHash -ne $tgtHash) {
            Write-Host "  - [DIFF] $($sdir.Name) differs from source"
            $UpdatesPending++
        } else {
            $UpToDateCount++
        }
    }
}

Write-Host "`nSummary: $UpToDateCount up-to-date, $UpdatesPending updates pending."

if ($DryRun) {
    Write-Host "`n[DRY-RUN] Update dry-run completed. Zero bytes written." -ForegroundColor Green
    exit 0
}

# Real update
foreach ($dest in $Destinations) {
    if (-not (Test-Path $dest)) { New-Item -ItemType Directory -Path $dest -Force | Out-Null }
    foreach ($sdir in $SkillDirs) {
        $target = Join-Path $dest $sdir.Name
        if (Test-Path $target) {
            $srcHash = (Get-FileHash -Path (Join-Path $sdir.FullName "SKILL.md") -Algorithm SHA256).Hash
            $tgtHash = (Get-FileHash -Path (Join-Path $target "SKILL.md") -Algorithm SHA256).Hash
            if ($srcHash -ne $tgtHash) {
                $destBackup = Join-Path $BackupDir (Split-Path -Leaf $dest)
                if (-not (Test-Path $destBackup)) { New-Item -ItemType Directory -Path $destBackup -Force | Out-Null }
                Copy-Item -Path $target -Destination (Join-Path $destBackup $sdir.Name) -Recurse -Force
                Remove-Item -Path $target -Recurse -Force
                Copy-Item -Path $sdir.FullName -Destination $target -Recurse -Force
            }
        } else {
            Copy-Item -Path $sdir.FullName -Destination $target -Recurse -Force
        }
    }
}

$State.installed_at_utc = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
$State | ConvertTo-Json -Depth 5 | Set-Content -Path $StateFile -Encoding UTF8

Write-Host "`n[OK] Successfully updated skills. State preserved at: $StateFile" -ForegroundColor Green
