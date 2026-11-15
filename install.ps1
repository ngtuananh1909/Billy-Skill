<#
.SYNOPSIS
  Smart5 Agent Skills Installer for Windows (PowerShell)
  Installs pick-task, audit-task, safe-git-pr, code-review, code-audit, project-orchestrator, project-init, project-skill-creator, and BMAD skills.
  Compatible with Antigravity IDE, Claude Code, Cursor, and universal agent engines.
#>

[CmdletBinding()]
param(
    [switch]$Force,
    [switch]$IncludeBmad = $true,
    [switch]$SkipNpx,
    [string]$TargetAgent = "all"
)

$ErrorActionPreference = "Stop"
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "   Smart5 Multi-Agent Skills Installer for Windows        " -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$UserHome = [System.Environment]::GetFolderPath('UserProfile')
if (-not $UserHome) { $UserHome = $env:USERPROFILE }

# Target directories on Windows
$Destinations = @{
    "Antigravity (Gemini)"  = Join-Path $UserHome ".gemini\config\skills"
    "Antigravity CLI"       = Join-Path $UserHome ".gemini\antigravity-cli\skills"
    "Universal (~/.agents)" = Join-Path $UserHome ".agents\skills"
    "Claude Code"           = Join-Path $UserHome ".claude\skills"
    "Cursor"                = Join-Path $UserHome ".cursor\skills"
}

# 1. Check Prerequisites
Write-Host "`n[1/5] Kiem tra moi truong he thong..." -ForegroundColor Yellow

# Git
try {
    $gitVer = & git --version 2>$null
    Write-Host "  [OK] Git: $gitVer" -ForegroundColor Green
} catch {
    Write-Host "  [CANH BAO] Khong tim thay Git trong PATH! Vui long cai dat Git for Windows." -ForegroundColor Red
}

# Python
$pythonCmd = $null
foreach ($cmd in @("python", "python3", "py")) {
    try {
        $ver = & $cmd --version 2>$null
        if ($ver) {
            $pythonCmd = $cmd
            Write-Host "  [OK] Python: $ver (su dung '$cmd')" -ForegroundColor Green
            break
        }
    } catch {}
}
if (-not $pythonCmd) {
    Write-Host "  [CANH BAO] Khong tim thay Python 3.10+ trong PATH. pick-task can Python de chay script kiem tra." -ForegroundColor Red
}

# Node.js / npx
$hasNpx = $false
try {
    $npxVer = & npx --version 2>$null
    if ($npxVer) {
        $hasNpx = $true
        Write-Host "  [OK] npx: v$npxVer" -ForegroundColor Green
    }
} catch {
    Write-Host "  [THONG TIN] Khong tim thay npx/Node.js. Bo qua buoc cai dat skill ngoai." -ForegroundColor DarkGray
}

# 2. Copy Core Skills
Write-Host "`n[2/5] Cai dat bo ky nang Core Smart5 vao cac Agent..." -ForegroundColor Yellow
$CoreSource = Join-Path $ScriptDir "core-skills"
if (-not (Test-Path $CoreSource)) {
    Write-Error "Khong tim thay thu muc core-skills tai: $CoreSource"
}

$CoreSkills = Get-ChildItem -Path $CoreSource -Directory
foreach ($destKey in $Destinations.Keys) {
    $destPath = $Destinations[$destKey]
    if (-not (Test-Path $destPath)) {
        New-Item -ItemType Directory -Path $destPath -Force | Out-Null
    }

    Write-Host "  -> Dang copy vao: $destKey ($destPath)" -ForegroundColor Cyan
    foreach ($skillDir in $CoreSkills) {
        $targetDir = Join-Path $destPath $skillDir.Name
        Copy-Item -Path $skillDir.FullName -Destination $targetDir -Recurse -Force
    }
}
Write-Host "  [OK] Da cai dat 8 core skills (pick-task, audit-task, safe-git-pr, ...) thanh cong!" -ForegroundColor Green

# 3. Copy BMAD Skills
if ($IncludeBmad) {
    Write-Host "`n[3/5] Cai dat bo ky nang BMAD..." -ForegroundColor Yellow
    $BmadSource = Join-Path $ScriptDir "bmad-skills"
    if (Test-Path $BmadSource) {
        $BmadSkills = Get-ChildItem -Path $BmadSource -Directory
        foreach ($destKey in $Destinations.Keys) {
            $destPath = $Destinations[$destKey]
            foreach ($skillDir in $BmadSkills) {
                $targetDir = Join-Path $destPath $skillDir.Name
                Copy-Item -Path $skillDir.FullName -Destination $targetDir -Recurse -Force
            }
        }
        Write-Host "  [OK] Da copy $($BmadSkills.Count) BMAD skills vao tat ca cac agent!" -ForegroundColor Green
    } else {
        Write-Host "  [BO QUA] Khong tim thay thu muc bmad-skills." -ForegroundColor DarkGray
    }
}

# 4. Install External Skills via npx (find-skills & security)
if ($hasNpx -and (-not $SkipNpx)) {
    Write-Host "`n[4/5] Cai dat external skills qua npx (find-skills, security-audit)..." -ForegroundColor Yellow
    try {
        Write-Host "  Dang cai dat find-skills (Vercel Labs)..." -ForegroundColor Cyan
        & npx -y skills add vercel-labs/skills --skill find-skills -g
        Write-Host "  [OK] Da cai dat find-skills thanh cong!" -ForegroundColor Green
    } catch {
        Write-Host "  [CANH BAO] Khong the tu dong cai find-skills qua npx. Ban co the chay thu cong: npx skills add vercel-labs/skills --skill find-skills -g" -ForegroundColor DarkYellow
    }
} else {
    Write-Host "`n[4/5] Bo qua buoc cai dat npx (khong co Node.js hoac duoc yeu cau bo qua)." -ForegroundColor DarkGray
}

# 5. Member Identity Setup (.agent/member.local.yaml)
Write-Host "`n[5/5] Cau hinh danh tinh thanh vien Smart5 (.agent/member.local.yaml)..." -ForegroundColor Yellow
$currentRepoAgentDir = Join-Path (Get-Location) ".agent"
$identityFile = Join-Path $currentRepoAgentDir "member.local.yaml"

if (Test-Path $identityFile) {
    Write-Host "  [OK] Da tim thay file danh tinh ton tai: $identityFile" -ForegroundColor Green
    Get-Content $identityFile | ForEach-Object { Write-Host "    $_" -ForegroundColor DarkCyan }
} else {
    Write-Host "Chon danh tinh cua ban trong doi Smart5:" -ForegroundColor Cyan
    Write-Host "  1) DuyTan  (AI Engineer - Phu trach E08, E11, E16, Model Evaluation & RAG)"
    Write-Host "  2) TanPhat (Frontend - Phu trach toan bo Frontend, UI Shell, Accessibility)"
    Write-Host "  3) Billy   (Tech Lead / Backend - Phu trach Backend, DB, Gateway, Review PR)"
    Write-Host "  4) Bo qua buoc nay (se hoi lai khi chay pick-task lan dau)"
    
    $choice = Read-Host "Nhap lua chon cua ban [1-4]"
    $memberData = $null

    switch ($choice) {
        "1" {
            $memberData = @"
member_id: duytan
display_name: DuyTan
role: AI Engineer
"@
        }
        "2" {
            $memberData = @"
member_id: tanphat
display_name: TanPhat
role: Frontend
"@
        }
        "3" {
            $memberData = @"
member_id: billy
display_name: Billy
role: Tech Lead
"@
        }
        default {
            Write-Host "  [BO QUA] Chua tao member.local.yaml." -ForegroundColor DarkGray
        }
    }

    if ($memberData) {
        if (-not (Test-Path $currentRepoAgentDir)) {
            New-Item -ItemType Directory -Path $currentRepoAgentDir -Force | Out-Null
        }
        Set-Content -Path $identityFile -Value $memberData -Encoding utf8
        Write-Host "  [OK] Da tao thanh cong file: $identityFile" -ForegroundColor Green
        Write-Host "  (Luu y: File nay khong bao gio duoc commit vao Git!)" -ForegroundColor DarkGray
    }
}

Write-Host "`n==========================================================" -ForegroundColor Green
Write-Host "  HOAN TAT CAI DAT SKILLS!                                " -ForegroundColor Green
Write-Host "==========================================================" -ForegroundColor Green
Write-Host "Cac ky nang da san sang su dung:"
Write-Host "  - pick-task <TASK-ID>  : Nhan va bat dau task (da toi uu doc Markdown tiet kiem token)"
Write-Host "  - audit-task <TASK-ID> : Kiem toan commit truoc khi publish"
Write-Host "  - safe-git-pr          : Day code an toan 2 pha"
Write-Host "  - code-review          : Review chat luong ma nguon"
Write-Host "`nChuc cac ban lam viec hieu qua cung Smart5 Team!" -ForegroundColor Cyan
