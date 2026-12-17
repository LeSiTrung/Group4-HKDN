# Dedicated to the managed laptop. Keep the HTTP port off the LAN.
$ErrorActionPreference = 'Stop'
$name = 'uth-laptop-qdrant'
$url = 'http://127.0.0.1:16333'
$docker = (Get-Command docker.exe -ErrorAction Stop).Source

function Test-LaptopDocker {
    # Windows PowerShell wraps native stderr as errors when Docker is still starting.
    $ErrorActionPreference = 'Continue'
    & $docker info --format '{{.OSType}}' 2>$null | Out-Null
    return $LASTEXITCODE -eq 0
}

if (-not (Test-LaptopDocker)) {
    & $docker desktop start --detach
    if ($LASTEXITCODE) { throw 'Could not start Docker Desktop' }
    for ($i = 0; $i -lt 45; $i++) {
        Start-Sleep -Seconds 2
        if (Test-LaptopDocker) { break }
    }
}
$existing = & $docker ps -a --filter "name=^/$name$" --format '{{.Names}}'
if ($LASTEXITCODE) { throw 'Docker engine unavailable' }
if ($existing -eq $name) {
    & $docker start $name | Out-Null
} else {
    & $docker run -d --name $name --restart unless-stopped -p 127.0.0.1:16333:6333 `
        -v uth-laptop-qdrant-data:/qdrant/storage -e QDRANT__TELEMETRY_DISABLED=true `
        qdrant/qdrant:v1.20.0 | Out-Null
}
if ($LASTEXITCODE) { throw 'Could not start laptop Qdrant' }
$bindings = @(& $docker port $name 6333/tcp)
if ($bindings.Count -ne 1 -or $bindings[0] -ne '127.0.0.1:16333') { throw 'Unexpected Qdrant binding' }
for ($i = 0; $i -lt 30; $i++) {
    try {
        Invoke-RestMethod "$url/readyz" -TimeoutSec 2 | Out-Null
        return
    } catch { Start-Sleep -Seconds 1 }
}
throw 'Qdrant did not become ready'
