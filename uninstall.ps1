<#
.SYNOPSIS
  Billy-Skill Multi-Agent Skills Uninstaller for Windows (PowerShell 5.1+)
  Removes only manifest-owned skills installed by this package. Preserves unrelated skills.
#>

[CmdletBinding()]
param(
    [switch]$DryRun,
    [switch]$Help
)

$ErrorActionPreference = "Stop"

if ($Help) {
    Write-Host "Usage: .\uninstall.ps1 [-DryRun]"
    exit 0
}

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
    Write-Host "No install-state.json found at $StateFile. Nothing to uninstall."
    exit 0
}

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillsSrc = Join-Path $ScriptDir "core-skills"
if (-not (Test-Path $SkillsSrc)) { $SkillsSrc = Join-Path $ScriptDir "skills" }
$BmadSrc = Join-Path $ScriptDir "bmad-skills"

$OwnedSkills = @(Get-ChildItem -Path $SkillsSrc -Directory | Select-Object -ExpandProperty Name)
if (Test-Path $BmadSrc) {
    $OwnedSkills += @(Get-ChildItem -Path $BmadSrc -Directory | Select-Object -ExpandProperty Name)
}

$State = Get-Content -Path $StateFile -Raw | ConvertFrom-Json
$Destinations = $State.installed_destinations

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "   Billy-Skill Multi-Agent Skills Uninstaller (Windows)   " -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "Dry Run: $(if ($DryRun) { 'YES (zero writes)' } else { 'NO' })"

foreach ($dest in $Destinations) {
    Write-Host "`nProcessing destination: $dest" -ForegroundColor Cyan
    if (-not (Test-Path $dest)) { continue }

    foreach ($skill in $OwnedSkills) {
        $target = Join-Path $dest $skill
        if (Test-Path $target) {
            if ($DryRun) {
                Write-Host "  - [DRY-RUN] Would remove: $target"
            } else {
                Remove-Item -Path $target -Recurse -Force
                Write-Host "  - Removed: $skill" -ForegroundColor Green
            }
        }
    }
}

if (-not $DryRun) {
    Remove-Item -Path $StateFile -Force
    Write-Host "`n[OK] Successfully uninstalled Billy-Skill skills and cleaned state file." -ForegroundColor Green
} else {
    Write-Host "`n[DRY-RUN] Complete. Zero files deleted." -ForegroundColor Green
}
