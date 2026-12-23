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
    $backup = Join-Path $root 'output\bao-ve\catalog-demo.jsonl.gz'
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
    if (!$env:UTH_DEMO_PG) {
        # The demonstration keeps its own PostgreSQL 16 in Docker, reachable from this computer only.
        cmd /c 'docker info >nul 2>&1'
        if ($LASTEXITCODE -ne 0) {
            Write-Host 'Starting Docker Desktop...'
            cmd /c 'docker desktop start >nul 2>&1'
            if ($LASTEXITCODE -ne 0) { throw 'Open Docker Desktop, wait until it is running, then try again.' }
        }
        cmd /c 'docker start uth-demo-db >nul 2>&1'
        if ($LASTEXITCODE -ne 0) {
            docker run -d --name uth-demo-db -e POSTGRES_PASSWORD=demo -p 127.0.0.1:18093:5432 -v uth-demo-db:/var/lib/postgresql/data postgres:16-alpine | Out-Null
            if ($LASTEXITCODE -ne 0) { throw 'The demonstration database could not start.' }
        }
        foreach ($attempt in 1..60) {
            cmd /c 'docker exec uth-demo-db pg_isready -q -h 127.0.0.1 -U postgres >nul 2>&1'
            if ($LASTEXITCODE -eq 0) { break }
            if ($attempt -eq 60) { throw 'The demonstration database did not answer.' }
            Start-Sleep -Milliseconds 500
        }
    }
    & $python scripts/defense.py @options
    if ($LASTEXITCODE -ne 0) { throw 'Demo server stopped unexpectedly.' }
} finally {
    $env:TESSERACT_CMD = $previousOcr
    $env:TESSDATA_PREFIX = $previousData
    Pop-Location
}
