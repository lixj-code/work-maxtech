#Requires -Version 5.1
<#
.SYNOPSIS
    Orca worktree setup hook: install backend/frontend dependencies in a worktree.
.DESCRIPTION
    Installs only the parts that exist in the target worktree (backend/, frontend/).
    Safe to run repeatedly. When .env is missing and .env.example exists, copies it.

    Hook command (cmd, single line):
        powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%ORCA_ROOT_PATH%\scripts\setup-worktree.ps1"

    Manual run:
        powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\setup-worktree.ps1 -WorktreePath <path>
#>
[CmdletBinding()]
param(
    [string]$WorktreePath = $env:ORCA_WORKTREE_PATH
)

$ErrorActionPreference = 'Stop'

function Write-Step([string]$Message) {
    Write-Host "[setup-worktree] $Message"
}

function Resolve-Tool {
    param([string]$Name, [string[]]$Candidates)
    foreach ($candidate in $Candidates) {
        $cmd = Get-Command $candidate -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($cmd) {
            return $cmd.Source
        }
    }
    throw "Required command not found in PATH: $Name"
}

function Invoke-Native {
    param([string]$FilePath, [string[]]$Arguments)
    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed (exit $LASTEXITCODE): $FilePath $($Arguments -join ' ')"
    }
}

function Copy-EnvIfMissing {
    param([string]$Dir)
    $example = Join-Path $Dir '.env.example'
    $target = Join-Path $Dir '.env'
    if ((Test-Path -LiteralPath $example -PathType Leaf) -and -not (Test-Path -LiteralPath $target)) {
        Copy-Item -LiteralPath $example -Destination $target
        Write-Step "created .env from .env.example in $Dir"
    }
}

if ([string]::IsNullOrWhiteSpace($WorktreePath)) {
    $WorktreePath = (Get-Location).Path
}
if (-not (Test-Path -LiteralPath $WorktreePath -PathType Container)) {
    throw "Worktree path does not exist: $WorktreePath"
}

$root = (Resolve-Path -LiteralPath $WorktreePath).Path
Write-Step "worktree: $root"

$backendDir = Join-Path $root 'backend'
$frontendDir = Join-Path $root 'frontend'
$hasBackend = Test-Path -LiteralPath (Join-Path $backendDir 'pyproject.toml') -PathType Leaf
$hasFrontend = Test-Path -LiteralPath (Join-Path $frontendDir 'package.json') -PathType Leaf

if (-not $hasBackend -and -not $hasFrontend) {
    Write-Step "no backend/pyproject.toml or frontend/package.json found; nothing to set up"
    exit 0
}

$uv = $null
$pnpm = $null
if ($hasBackend) {
    $uv = Resolve-Tool 'uv' @('uv', 'uv.exe')
}
if ($hasFrontend) {
    $pnpm = Resolve-Tool 'pnpm' @('pnpm.cmd', 'pnpm')
}

if ($hasBackend) {
    Write-Step "backend: uv sync"
    Push-Location -LiteralPath $backendDir
    try {
        Invoke-Native $uv @('sync')
        Copy-EnvIfMissing $backendDir
    } finally {
        Pop-Location
    }
}

if ($hasFrontend) {
    Write-Step "frontend: pnpm install"
    Push-Location -LiteralPath $frontendDir
    try {
        Invoke-Native $pnpm @('install')
        Copy-EnvIfMissing $frontendDir
    } finally {
        Pop-Location
    }
}

Write-Step "done"
exit 0
