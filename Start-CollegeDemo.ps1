param(
    [switch]$Stop
)

$ErrorActionPreference = 'Stop'

function Test-LocalPort {
    param([int]$Port)
    try {
        $c = [System.Net.Sockets.TcpClient]::new()
        $ar = $c.BeginConnect('127.0.0.1', $Port, $null, $null)
        $ok = $ar.AsyncWaitHandle.WaitOne(250, $false)
        if ($ok) { $c.EndConnect($ar); $c.Close(); return $true }
        $c.Close()
        return $false
    } catch {
        return $false
    }
}

if ($Stop) {
    foreach ($p in @(5173, 18442, 8000, 18441)) {
        Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue |
            Select-Object -ExpandProperty OwningProcess -Unique |
            ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }
    }
    Write-Output 'Stopped Digital Twin demo services on ports 5173, 18442, 8000, 18441.'
    exit 0
}

$envFile = Join-Path $PSScriptRoot '.env'
if (!(Test-Path $envFile)) {
    throw '.env file not found. Copy .env.example to .env and configure DIGITAL_TWIN_DATABASE_URL (non-test DB).'
}

# 1. Ensure PostgreSQL on 127.0.0.1:5432 is accepting connections (keep WSL2 VM awake while running)
if (!(Test-LocalPort 5432)) {
    if (Get-Command wsl.exe -ErrorAction SilentlyContinue) {
        Start-Process -WindowStyle Hidden -FilePath 'wsl.exe' -ArgumentList '-u','root','sh','-c','service postgresql start >/dev/null 2>&1; while true; do sleep 30; done'
    }
    for ($i = 0; $i -lt 30; $i++) {
        if (Test-LocalPort 5432) { break }
        Start-Sleep -Milliseconds 500
    }
}
if (!(Test-LocalPort 5432)) {
    throw 'PostgreSQL is not reachable on 127.0.0.1:5432. Start PostgreSQL before launching the durable demo.'
}

# 1b. Ensure local Mosquitto MQTT broker on 127.0.0.1:1883 is accepting connections
if (!(Test-LocalPort 1883) -and (Get-Command wsl.exe -ErrorAction SilentlyContinue)) {
    Start-Process -WindowStyle Hidden -FilePath 'wsl.exe' -ArgumentList '-u','root','sh','-c','mosquitto -d -p 1883 >/dev/null 2>&1 || true'
    for ($i = 0; $i -lt 10; $i++) {
        if (Test-LocalPort 1883) { break }
        Start-Sleep -Milliseconds 300
    }
}

# 2. Verify local Qwen runtime
$runtimeDir = Join-Path $env:LOCALAPPDATA 'FactoryDemoAI'
$modelServer = Join-Path $runtimeDir 'b13171/llama-server.exe'
$pythonExe = (Get-Command python).Source
$webDir = Join-Path $PSScriptRoot 'web'
$env:PYTHONPATH = Join-Path $PSScriptRoot 'backend/src'

if (!(Test-Path $modelServer) -or !(Test-Path (Join-Path $runtimeDir 'model.gguf'))) {
    throw 'Local model runtime not found in %LOCALAPPDATA%\FactoryDemoAI. Re-download runtime before launching.'
}
if (!(Test-LocalPort 18441)) {
    Start-Process -WindowStyle Hidden -WorkingDirectory $runtimeDir -FilePath $modelServer -ArgumentList '-m','model.gguf','--alias','qwen-college','--host','127.0.0.1','--port','18441','-c','3072','-np','1','-t','4'
}

# 3. Start durable PostgreSQL-backed backend (:8000), simulation bridge (:18442), and Vite UI (:5173)
if (!(Test-LocalPort 8000)) {
    Start-Process -WindowStyle Hidden -WorkingDirectory $PSScriptRoot -FilePath $pythonExe -ArgumentList '-m','digital_twin.run_local_server','--postgres','--mqtt'
}
if (!(Test-LocalPort 18442)) {
    Start-Process -WindowStyle Hidden -WorkingDirectory $PSScriptRoot -FilePath $pythonExe -ArgumentList '-m','digital_twin.classroom_server'
}
if (!(Test-LocalPort 5173)) {
    Start-Process -WindowStyle Hidden -WorkingDirectory $webDir -FilePath (Get-Command node).Source -ArgumentList 'node_modules/vite/bin/vite.js','--host','127.0.0.1'
}

$ready = $false
for ($i = 0; $i -lt 60; $i++) {
    try {
        $models = Invoke-RestMethod 'http://127.0.0.1:18441/v1/models' -TimeoutSec 2
        $apiOk = $false
        if (Test-LocalPort 8000) {
            try {
                $mResp = Invoke-RestMethod 'http://127.0.0.1:8000/v1/machines' -Headers @{ Authorization = 'Bearer token-admin-motorcorp' } -TimeoutSec 2
                if ($mResp.machines) { $apiOk = $true }
            } catch {}
        }
        if ('qwen-college' -in $models.data.id -and $apiOk -and (Test-LocalPort 18442) -and (Test-LocalPort 5173)) {
            $ready = $true
            break
        }
    } catch {}
    Start-Sleep -Seconds 1
}
if (!$ready) {
    throw 'The demo services did not become ready. Check PostgreSQL (5432), backend (8000), Qwen model (18441), bridge (18442), and Vite (5173).'
}
Write-Output 'College demo ready at http://127.0.0.1:5173/ (PostgreSQL durable storage enabled; existing data preserved).'
