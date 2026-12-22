[CmdletBinding()]
param([switch]$Demo, [switch]$Reset, [switch]$Tunnel, [string]$Catalog, [switch]$Build, [string]$AdminEmail)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$previousOcr = $env:TESSERACT_CMD
$previousData = $env:TESSDATA_PREFIX
Push-Location $root
try {
    $python = Join-Path $root 'backend\.venv\Scripts\python.exe'
    if (!(Test-Path -LiteralPath $python)) { throw 'Missing backend virtual environment. Follow README.md first.' }
    if ($Build -or !(Test-Path -LiteralPath 'frontend\dist\index.html')) {
        npm.cmd --prefix frontend run build
        if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed' }
    }
    $options = @()
    $backup = Join-Path $root 'output\bao-ve\catalog-demo.sqlite3'
    if (!$Catalog -and (Test-Path -LiteralPath $backup -PathType Leaf)) { $Catalog = $backup }
    $ocr = Join-Path $root 'tmp\ocr-local\tess'
    if (!$env:TESSERACT_CMD -and (Test-Path -LiteralPath "$ocr\tesseract.exe" -PathType Leaf) -and
        (Test-Path -LiteralPath "$ocr\tessdata\vie.traineddata" -PathType Leaf)) {
        $env:TESSERACT_CMD = "$ocr\tesseract.exe"
        if (!$env:TESSDATA_PREFIX) { $env:TESSDATA_PREFIX = "$ocr\tessdata" }
    }
    if ($AdminEmail) { $options += @('--admin-email', $AdminEmail) }
    if ($Tunnel) { $options += '--tunnel' }
    if ($Demo) { $options += '--demo' }
    if ($Reset) { $options += '--reset' }
    if ($Catalog) { $options += @('--catalog', (Resolve-Path -LiteralPath $Catalog).Path) }
    & $python scripts/defense.py @options
    if ($LASTEXITCODE -ne 0) { throw 'Demo server stopped unexpectedly.' }
} finally {
    $env:TESSERACT_CMD = $previousOcr
    $env:TESSDATA_PREFIX = $previousData
    Pop-Location
}
