# Start ClipStudio API server (127.0.0.1:8000) and background worker.
$ErrorActionPreference = "Stop"

$env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backend = Join-Path $root "backend"

Write-Host "Starting ClipStudio API server on http://127.0.0.1:8000 ..."
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "`$env:Path = [System.Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [System.Environment]::GetEnvironmentVariable('Path','User'); Set-Location '$backend'; uv run uvicorn app.main:app --host 127.0.0.1 --port 8000"
)

Write-Host "Starting ClipStudio background worker ..."
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "`$env:Path = [System.Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [System.Environment]::GetEnvironmentVariable('Path','User'); Set-Location '$backend'; uv run python -m app.worker"
)

Start-Sleep -Seconds 2
Start-Process "http://127.0.0.1:8000/docs"
Write-Host "ClipStudio started. Keep the server and worker windows open."
