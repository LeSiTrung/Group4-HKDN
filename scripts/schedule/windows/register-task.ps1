<#
.SYNOPSIS
    Register, preview, or remove the Windows Task Scheduler job for UTH DSpace incremental refresh.
.EXAMPLE
    # Preview rendered XML without registering:
    powershell -ExecutionPolicy Bypass -File scripts/schedule/windows/register-task.ps1 -RenderOnly
.EXAMPLE
    # Register daily off-hours task at 03:15 local time (default):
    powershell -ExecutionPolicy Bypass -File scripts/schedule/windows/register-task.ps1 -Time 03:15
.EXAMPLE
    # Remove the scheduled task:
    powershell -ExecutionPolicy Bypass -File scripts/schedule/windows/register-task.ps1 -Unregister
#>
[CmdletBinding()]
param(
    [string]$TaskName = 'UTH-Library-DSpace-Refresh',
    [ValidatePattern('^\d{2}:\d{2}(:\d{2})?$')]
    [string]$Time = '03:15',
    [string]$RepoRoot = '',
    [string]$ConfigPath = '',
    [switch]$RenderOnly,
    [switch]$Unregister
)

$ErrorActionPreference = 'Stop'

if (-not $RepoRoot) {
    $RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
}

if ($Unregister) {
    & schtasks.exe /Delete /TN $TaskName /F
    exit $LASTEXITCODE
}

$TemplatePath = Join-Path $PSScriptRoot 'dspace-refresh-task.xml'
if (-not (Test-Path -LiteralPath $TemplatePath)) {
    Write-Error "Task template not found at $TemplatePath"
    exit 2
}

$NormalizedTime = if ($Time.Length -eq 5) { "$Time`:00" } else { $Time }
$StartBoundary = "{0}T{1}" -f (Get-Date -Format 'yyyy-MM-dd'), $NormalizedTime

$LauncherPath = Join-Path $RepoRoot 'scripts\schedule\windows\run-dspace-refresh.ps1'
$ArgLine = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$LauncherPath`""
if ($ConfigPath) {
    $ArgLine += " -ConfigPath `"$ConfigPath`""
}

$XmlText = Get-Content -LiteralPath $TemplatePath -Raw -Encoding UTF8
$XmlText = $XmlText.Replace('<URI>\UTH-Library-DSpace-Refresh</URI>', "<URI>\$TaskName</URI>")
$XmlText = $XmlText.Replace('<StartBoundary>2026-12-03T03:15:00</StartBoundary>', "<StartBoundary>$StartBoundary</StartBoundary>")
$XmlText = $XmlText.Replace(
    '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "__REPO_ROOT__\scripts\schedule\windows\run-dspace-refresh.ps1"',
    [System.Security.SecurityElement]::Escape($ArgLine)
)
$XmlText = $XmlText.Replace('__REPO_ROOT__', [System.Security.SecurityElement]::Escape($RepoRoot))

# Validate XML well-formedness before registering or printing.
[void][xml]$XmlText

if ($RenderOnly) {
    Write-Output $XmlText
    exit 0
}

$TempXml = Join-Path ([System.IO.Path]::GetTempPath()) ("uth-dspace-task-{0}.xml" -f ([guid]::NewGuid().ToString('N')))
try {
    [System.IO.File]::WriteAllText($TempXml, $XmlText, [System.Text.Encoding]::Unicode)
    & schtasks.exe /Create /TN $TaskName /XML $TempXml /F
    exit $LASTEXITCODE
} finally {
    if (Test-Path -LiteralPath $TempXml) {
        Remove-Item -LiteralPath $TempXml -Force
    }
}
