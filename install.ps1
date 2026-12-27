<#
.SYNOPSIS
  Billy-Skill Multi-Agent Skills Cross-Platform Installer for Windows (PowerShell 5.1+)
  Zero third-party dependencies. No execution-policy modification or Administrator requirement.
#>

[CmdletBinding()]
param(
    [ValidateSet("user", "project")]
    [string]$Scope = "user",
    [string]$TargetAgent = "all",
    [switch]$NoBmad,
    [switch]$DryRun,
    [switch]$Force,
    [switch]$Help
)

$ErrorActionPreference = "Stop"

if ($Help) {
    Write-Host "Usage: .\install.ps1 [-Scope <user|project>] [-TargetAgent <all|gemini|antigravity|claude|codex|cursor>] [-NoBmad] [-DryRun] [-Force]"
    exit 0
}

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillsSrc = Join-Path $ScriptDir "core-skills"
if (-not (Test-Path $SkillsSrc)) {
    $SkillsSrc = Join-Path $ScriptDir "skills"
}
$BmadSrc = Join-Path $ScriptDir "bmad-skills"

$UserHome = [System.Environment]::GetFolderPath('UserProfile')
if (-not $UserHome) { $UserHome = $env:USERPROFILE }

$CandidateDests = @()
if ($Scope -eq "project") {
    $CandidateDests += (Join-Path (Get-Location).Path ".agents\skills")
} else {
    switch ($TargetAgent.ToLower()) {
        "all" {
            $CandidateDests += (Join-Path $UserHome ".gemini\config\skills")
            $CandidateDests += (Join-Path $UserHome ".gemini\antigravity-cli\skills")
            $CandidateDests += (Join-Path $UserHome ".claude\skills")
            $CandidateDests += (Join-Path $UserHome ".codex\skills")
            $CandidateDests += (Join-Path $UserHome ".cursor\skills")
            $CandidateDests += (Join-Path $UserHome ".agents\skills")
        }
        "gemini" { $CandidateDests += (Join-Path $UserHome ".gemini\config\skills") }
        "antigravity" { $CandidateDests += (Join-Path $UserHome ".gemini\antigravity-cli\skills") }
        "claude" { $CandidateDests += (Join-Path $UserHome ".claude\skills") }
        "codex" { $CandidateDests += (Join-Path $UserHome ".codex\skills") }
        "cursor" { $CandidateDests += (Join-Path $UserHome ".cursor\skills") }
        default {
            Write-Error "Unknown target agent: $TargetAgent"
            exit 1
        }
    }
}

# Physical destination deduplication
$DedupedDests = @()
$SeenPaths = @{}
foreach ($d in $CandidateDests) {
    $normalized = [System.IO.Path]::GetFullPath($d).ToLowerInvariant()
    if (-not $SeenPaths.ContainsKey($normalized)) {
        $SeenPaths[$normalized] = $true
        $DedupedDests += $d
    }
}

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "   Billy-Skill Multi-Agent Skills Installer (Windows)     " -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "Scope:         $Scope"
Write-Host "Target Agents: $TargetAgent"
Write-Host "Dry Run:       $(if ($DryRun) { 'YES (zero writes)' } else { 'NO' })"
Write-Host "Source:        $ScriptDir"
Write-Host "Destinations ($($DedupedDests.Count) unique):"
foreach ($d in $DedupedDests) { Write-Host "  - $d" }

$Timestamp = (Get-Date).ToUniversalTime().ToString("yyyyMMdd-HHmmss")
$StateDir = Join-Path $UserHome ".local\state\billy-skill"
$BackupDir = Join-Path $StateDir "backups\$Timestamp"
$StateFile = Join-Path $StateDir "install-state.json"

$SkillDirs = @(Get-ChildItem -Path $SkillsSrc -Directory | Where-Object { Test-Path (Join-Path $_.FullName "SKILL.md") })
if (-not $NoBmad -and (Test-Path $BmadSrc)) {
    $SkillDirs += @(Get-ChildItem -Path $BmadSrc -Directory | Where-Object { Test-Path (Join-Path $_.FullName "SKILL.md") })
}

Write-Host "`nFound $($SkillDirs.Count) skills to install."

if ($DryRun) {
    Write-Host "`n[DRY-RUN] Showing proposed actions without modifying disk:" -ForegroundColor Yellow
    foreach ($dest in $DedupedDests) {
        Write-Host "  Destination: $dest"
        foreach ($sdir in $SkillDirs) {
            $target = Join-Path $dest $sdir.Name
            if (Test-Path $target) {
                Write-Host "    - UPDATE/OVERWRITE: $($sdir.Name) (backup -> $BackupDir)"
            } else {
                Write-Host "    - CREATE: $($sdir.Name)"
            }
        }
    }
    Write-Host "`n[DRY-RUN] Complete. Zero bytes written." -ForegroundColor Green
    exit 0
}

# Real install
if (-not (Test-Path $StateDir)) {
    New-Item -ItemType Directory -Path $StateDir -Force | Out-Null
}

foreach ($dest in $DedupedDests) {
    if (-not (Test-Path $dest)) {
        New-Item -ItemType Directory -Path $dest -Force | Out-Null
    }
    Write-Host "Installing into: $dest" -ForegroundColor Cyan
    foreach ($sdir in $SkillDirs) {
        $target = Join-Path $dest $sdir.Name
        if (Test-Path $target) {
            $destBackup = Join-Path $BackupDir (Split-Path -Leaf $dest)
            if (-not (Test-Path $destBackup)) { New-Item -ItemType Directory -Path $destBackup -Force | Out-Null }
            Copy-Item -Path $target -Destination (Join-Path $destBackup $sdir.Name) -Recurse -Force
            Remove-Item -Path $target -Recurse -Force
        }
        Copy-Item -Path $sdir.FullName -Destination $target -Recurse -Force
    }
}

# Write install-state.json
$PkgVersion = "unknown"
$ManifestPath = Join-Path $ScriptDir "MANIFEST.json"
if (Test-Path $ManifestPath) {
    try {
        $ManifestObj = Get-Content -Path $ManifestPath -Raw | ConvertFrom-Json
        if ($ManifestObj.version) { $PkgVersion = $ManifestObj.version }
    } catch { }
}
$StateObj = @{
    installed_at_utc = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    version = $PkgVersion
    source_directory = $ScriptDir
    scope = $Scope
    target_agent = $TargetAgent
    installed_destinations = $DedupedDests
    skills_count = $SkillDirs.Count
}
$StateObj | ConvertTo-Json -Depth 5 | Set-Content -Path $StateFile -Encoding UTF8

Write-Host "`n[OK] Successfully installed $($SkillDirs.Count) skills across $($DedupedDests.Count) destinations." -ForegroundColor Green
Write-Host "Install state saved to: $StateFile"
