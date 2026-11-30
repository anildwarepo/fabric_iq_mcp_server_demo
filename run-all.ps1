#requires -Version 7.0
[CmdletBinding()]
param(
    [switch]$Install,
    [switch]$SmokeTest
)

$ErrorActionPreference = 'Stop'
$app = Join-Path $PSScriptRoot 'fabric_iq_agent'
$frontend = Join-Path $app 'frontend'
$python = Join-Path $app '.venv\Scripts\python.exe'
$vite = 'node_modules\vite\bin\vite.js'

foreach ($port in 8000, 5173) {
    if ($port -in [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port) {
        throw "Port $port is already in use. Stop the other listener before starting the app."
    }
}

$newVenv = -not (Test-Path $python)
if ($newVenv) {
    & python -m venv (Join-Path $app '.venv')
    if ($LASTEXITCODE) { throw 'Could not create the virtual environment. Use Python 3.12.' }
}
if ($newVenv -or $Install) {
    & $python -m pip install -r (Join-Path $app 'requirements.txt')
    if ($LASTEXITCODE) { throw 'Backend dependency installation failed.' }
}
if ($Install -or -not (Test-Path (Join-Path $frontend $vite))) {
    Push-Location $frontend
    try {
        & npm.cmd ci --registry=https://packagefeedproxy.microsoft.io/npm/
        if ($LASTEXITCODE) { throw 'Frontend dependency installation failed.' }
    } finally { Pop-Location }
}

$servers = @()
try {
    $servers += Start-Process $python -ArgumentList '-m','uvicorn','backend.main:app','--host','127.0.0.1','--port','8000' -WorkingDirectory $app -PassThru -NoNewWindow
    $servers += Start-Process node -ArgumentList $vite -WorkingDirectory $frontend -PassThru -NoNewWindow

    $deadline = [datetime]::UtcNow.AddSeconds(60)
    do {
        foreach ($server in $servers) {
            if ($server.HasExited) { throw "Server PID $($server.Id) exited with code $($server.ExitCode). See its output above." }
        }
        try {
            $schema = Invoke-RestMethod 'http://127.0.0.1:8000/openapi.json' -TimeoutSec 2
            $page = Invoke-WebRequest 'http://localhost:5173/' -TimeoutSec 2
            if ($schema.paths.'/api/chat'.post -and $page.StatusCode -eq 200) { break }
        } catch [System.Net.Http.HttpRequestException], [System.Threading.Tasks.TaskCanceledException] {
            # The processes may not be listening yet.
        }
        if ([datetime]::UtcNow -gt $deadline) { throw 'Timed out waiting for FastAPI and Vite.' }
        Start-Sleep -Milliseconds 500
    } while ($true)

    Write-Host 'Ready: http://localhost:5173/ (FastAPI: http://127.0.0.1:8000)'
    if ($SmokeTest) { return }
    Write-Host 'Press Ctrl+C to stop both servers.'
    while ($true) {
        foreach ($server in $servers) {
            if ($server.HasExited) { throw "Server PID $($server.Id) exited with code $($server.ExitCode)." }
        }
        Start-Sleep -Seconds 1
    }
} finally {
    foreach ($server in $servers) {
        if (-not $server.HasExited) { $server.Kill($true); $server.WaitForExit() }
        $server.Dispose()
    }
}
