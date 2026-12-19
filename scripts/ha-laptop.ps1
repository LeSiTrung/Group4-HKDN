param([switch]$Managed, [switch]$DirectPostgres)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$serviceDir = Join-Path $env:LOCALAPPDATA 'uth-library-ha'
if (-not $Managed) {
    $hasShared = -not [string]::IsNullOrWhiteSpace($env:UTH_DATABASE_URL)
    $hasPostgres = -not [string]::IsNullOrWhiteSpace($env:UTH_POSTGRES_URL)
    if ($DirectPostgres -and -not $hasPostgres) { throw 'Missing UTH_POSTGRES_URL for -DirectPostgres' }
    if ($hasShared -and $hasPostgres) { throw 'Set either UTH_DATABASE_URL or UTH_POSTGRES_URL, not both' }
    if (-not $hasShared -and -not $hasPostgres) { throw 'Missing UTH_DATABASE_URL or UTH_POSTGRES_URL' }
}
if (-not (Test-Path -LiteralPath "$root/frontend/dist/index.html")) { throw 'Build frontend first' }
$env:PYTHON_DOTENV_DISABLED = '1'
$env:UTH_NODE = 'laptop'
$env:UTH_DEFENSE_DEMO = '0'
$useDirectPostgres = $DirectPostgres -or (-not $Managed -and -not [string]::IsNullOrWhiteSpace($env:UTH_POSTGRES_URL))
$env:DATA_DIR = Join-Path $root $(if ($useDirectPostgres) { 'backend/runtime-pg-laptop' } else { 'backend/runtime-ha-laptop' })
if ($Managed) {
    $env:UTH_DATABASE_URL = ''
    $env:UTH_POSTGRES_URL = ''
    $env:DATA_DIR = Join-Path $serviceDir $(if ($DirectPostgres) { 'pg-laptop' } else { 'projection' })
    $env:TTS_MODEL_DIR = Join-Path $root 'backend/runtime/tts'
    $ocr = Join-Path $root 'tmp/ocr-local/tess'
    if (Test-Path -LiteralPath "$ocr/tesseract.exe") {
        $env:TESSERACT_CMD = "$ocr/tesseract.exe"
        $env:TESSDATA_PREFIX = "$ocr/tessdata"
    }
    $env:ENABLE_VECTORS = 'false'
    $env:QDRANT_URL = ''
    $env:EMBEDDING_EXPORT = ''
    $env:SMTP_HOST = ''
    $env:CRAWL_INTERVAL_HOURS = '0'
    $model = Join-Path $root 'training/runtime/uth-minilm-2026-11-26/onnx-int8-parity.json'
    if (Test-Path -LiteralPath $model) {
        $env:ENABLE_VECTORS = 'true'
        $env:EMBEDDING_EXPORT = $model
        $env:COMPACT_BOOK_CHUNKS = 'true'
        $env:RAG_FASTEMBED_THREADS = '2'
        $env:QDRANT_URL = 'http://127.0.0.1:16333'
        $env:QDRANT_API_KEY = ''
        try {
            & "$PSScriptRoot/ha-qdrant.ps1"
        } catch {
            # Keep the catalog and FAQ available without opening the old embedded store.
            Write-Warning "Laptop vector search disabled for this run: $($_.Exception.Message)"
            $env:ENABLE_VECTORS = 'false'
        }
    }
    $env:LLM_PROVIDER = 'none'
    $env:OLLAMA_URL = 'http://127.0.0.1:11434'
    $env:LLM_MODEL = 'qwen3:1.7b'
    $env:LLM_NUM_THREAD = '3'
    $env:LLM_NUM_CTX = '3072'
    $env:LLM_KEEP_ALIVE = '15m'
    $env:LLM_WARMUP = 'true'
    $ollama = Join-Path $env:LOCALAPPDATA 'Programs/Ollama/ollama.exe'
    if (Test-Path -LiteralPath $ollama) {
        for ($attempt = 0; $attempt -lt 15; $attempt++) {
            try {
                $models = Invoke-RestMethod "$env:OLLAMA_URL/api/tags" -TimeoutSec 2
                if ($models.models.name -contains $env:LLM_MODEL) { $env:LLM_PROVIDER = 'ollama' }
                break
            } catch {
                if ($attempt -eq 0) {
                    $env:OLLAMA_HOST = '127.0.0.1:11434'
                    Start-Process -FilePath $ollama -ArgumentList 'serve' -WindowStyle Hidden
                }
                Start-Sleep -Seconds 1
            }
        }
    }
    if ($DirectPostgres) {
        $pgSecretPath = Join-Path $serviceDir 'postgres.dpapi'
        if (-not (Test-Path -LiteralPath $pgSecretPath)) {
            throw "Missing DPAPI direct PostgreSQL DSN file: $pgSecretPath"
        }
        $encrypted = [IO.File]::ReadAllText($pgSecretPath).Trim()
        $secret = ConvertTo-SecureString $encrypted
        $env:UTH_POSTGRES_URL = [Net.NetworkCredential]::new('', $secret).Password
        if (-not $env:ENABLE_HYBRID_SEARCH) { $env:ENABLE_HYBRID_SEARCH = 'true' }
        if (-not $env:QDRANT_USE_ALIASES) { $env:QDRANT_USE_ALIASES = 'true' }
        # Laptop runs its own local Docker Qdrant; avoid stealing vector_outbox events from Instabox.
        $env:ENABLE_OUTBOX_WORKER = 'false'
    } else {
        $encrypted = [IO.File]::ReadAllText((Join-Path $serviceDir 'runtime.dpapi')).Trim()
        $secret = ConvertTo-SecureString $encrypted
        $password = [Net.NetworkCredential]::new('', $secret).Password
        $env:UTH_DATABASE_URL = 'postgresql://uth_runtime.guoqtesgczhxncptxwuk:' + [uri]::EscapeDataString($password) + '@aws-1-ap-southeast-1.pooler.supabase.com:5432/postgres?sslmode=verify-full'
    }
    $channelsPath = Join-Path $serviceDir 'channels.dpapi'
    if (Test-Path -LiteralPath $channelsPath) {
        $protected = @('UTH_DATABASE_URL', 'UTH_POSTGRES_URL', 'UTH_NODE', 'UTH_DEFENSE_DEMO', 'COOKIE_SECURE', 'ALLOWED_ORIGINS', 'DATA_DIR')
        $chEncrypted = [IO.File]::ReadAllText($channelsPath).Trim()
        $chJson = [Net.NetworkCredential]::new('', (ConvertTo-SecureString $chEncrypted)).Password
        foreach ($prop in (ConvertFrom-Json $chJson).PSObject.Properties) {
            if ($protected -contains $prop.Name) { continue }
            if ($null -ne $prop.Value -and [string]$prop.Value -ne '') {
                [Environment]::SetEnvironmentVariable($prop.Name, [string]$prop.Value, 'Process')
            }
        }
    }
} elseif ($useDirectPostgres) {
    # When pointing at a private loopback Qdrant on laptop in 2-node HA, disable outbox draining by default.
    if (-not $env:ENABLE_OUTBOX_WORKER -and (
        [string]::IsNullOrWhiteSpace($env:QDRANT_URL) -or
        $env:QDRANT_URL -match '^https?://(127\.0\.0\.1|localhost)(:|/|$)'
    )) {
        $env:ENABLE_OUTBOX_WORKER = 'false'
    }
}
$env:ALLOWED_ORIGINS = 'https://junndung.tech,https://uth.junndung.tech'
$env:COOKIE_SECURE = 'true'
if (-not $env:LLM_PROVIDER) { $env:LLM_PROVIDER = 'none' }
if (-not $env:ENABLE_VECTORS) { $env:ENABLE_VECTORS = 'false' }
Set-Location -LiteralPath $root
& "$root/backend/.venv/Scripts/python.exe" -m uvicorn app.main:app --app-dir "$root/backend" --host 127.0.0.1 --port 18092 --workers 1 --no-proxy-headers --no-access-log
exit $LASTEXITCODE
