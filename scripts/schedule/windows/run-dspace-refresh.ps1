<#
.SYNOPSIS
    Non-interactive Windows Task Scheduler launcher for scheduled DSpace incremental refresh.
.DESCRIPTION
    Resolves the repository root, loads an optional local JSON config (defaulting to
    backend/runtime/dspace-refresh.config.json if present, else scripts/schedule/dspace-refresh.config.example.json),
    runs scripts/scheduled_dspace_refresh.py via backend/.venv, and propagates its exit code.
#>
[CmdletBinding()]
param(
    [string]$RepoRoot = '',
    [string]$PythonPath = '',
    [string]$ConfigPath = '',
    [switch]$DryRunOnly,
    [string[]]$ExtraArgs = @()
)

$ErrorActionPreference = 'Stop'

if (-not $RepoRoot) {
    $RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
}

if (-not $PythonPath) {
    $PythonPath = Join-Path $RepoRoot 'backend\.venv\Scripts\python.exe'
}
if (-not (Test-Path -LiteralPath $PythonPath)) {
    Write-Error "Python interpreter not found at $PythonPath"
    exit 2
}

$ScriptPath = Join-Path $RepoRoot 'scripts\scheduled_dspace_refresh.py'
if (-not (Test-Path -LiteralPath $ScriptPath)) {
    Write-Error "Refresh wrapper script not found at $ScriptPath"
    exit 2
}

if (-not $ConfigPath) {
    $LocalConfig = Join-Path $RepoRoot 'backend\runtime\dspace-refresh.config.json'
    if (Test-Path -LiteralPath $LocalConfig) {
        $ConfigPath = $LocalConfig
    } else {
        $ConfigPath = Join-Path $RepoRoot 'scripts\schedule\dspace-refresh.config.example.json'
    }
}

$Arguments = @($ScriptPath, '--config', $ConfigPath)
if ($DryRunOnly) {
    $Arguments += '--dry-run-only'
}
if ($ExtraArgs) {
    $Arguments += $ExtraArgs
}

Push-Location $RepoRoot
try {
    & $PythonPath @Arguments
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
