$ErrorActionPreference = "Stop"

Set-Location -LiteralPath $PSScriptRoot

$uvCache = Join-Path $env:TEMP "hereshko-uv-cache"
$env:UV_CACHE_DIR = $uvCache

Write-Host "Checking Weaviate..." -ForegroundColor Cyan
try {
    $weaviateReady = (Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8080/v1/.well-known/ready -TimeoutSec 3).StatusCode -eq 200
} catch {
    $weaviateReady = $false
}
if (-not $weaviateReady) {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw "Weaviate is unavailable and Docker is not on PATH. Start Weaviate or add Docker to PATH, then run .\start.ps1 again."
    }
    docker info *> $null
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Desktop is not running. Open Docker Desktop, wait for it to start, then run .\start.ps1 again."
    }
}

Write-Host "Syncing Python dependencies..." -ForegroundColor Cyan
uv sync
if ($LASTEXITCODE -ne 0) {
    throw "Python dependency sync failed."
}

$sitePackages = Join-Path $PSScriptRoot ".venv\Lib\site-packages"
$cudaRuntimePaths = @(
    (Join-Path $sitePackages "nvidia\cudnn\bin"),
    (Join-Path $sitePackages "nvidia\cublas\bin"),
    (Join-Path $sitePackages "nvidia\cuda_runtime\bin"),
    (Join-Path $sitePackages "nvidia\cuda_nvrtc\bin")
) | Where-Object { Test-Path -LiteralPath $_ }

if ($cudaRuntimePaths.Count -gt 0) {
    $env:Path = (($cudaRuntimePaths + $env:Path) -join ";")
}

if (-not $weaviateReady) {
    Write-Host "Starting Weaviate..." -ForegroundColor Cyan
    docker compose up -d
    if ($LASTEXITCODE -ne 0) {
        throw "Weaviate failed to start."
    }
}

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

if (Test-Path -LiteralPath $venvPython) {
    $backendCommand = "& '$venvPython' -m uvicorn app.main:app --reload --reload-dir app --port 8000"
    $frontendCommand = "& '$venvPython' -m http.server 4173 --directory frontend"
} else {
    $backendCommand = "`$env:UV_CACHE_DIR = '$uvCache'; uv run --project . uvicorn app.main:app --reload --reload-dir app --port 8000"
    $frontendCommand = "`$env:UV_CACHE_DIR = '$uvCache'; uv run --project . python -m http.server 4173 --directory frontend"
}

Write-Host "Starting backend on http://localhost:8000..." -ForegroundColor Cyan
Start-Process powershell.exe `
    -WorkingDirectory $PSScriptRoot `
    -ArgumentList @("-NoExit", "-Command", $backendCommand)

Write-Host "Starting frontend on http://localhost:4173..." -ForegroundColor Cyan
Start-Process powershell.exe `
    -WorkingDirectory $PSScriptRoot `
    -ArgumentList @("-NoExit", "-Command", $frontendCommand)

Start-Sleep -Seconds 2
Start-Process "http://localhost:4173"

Write-Host "Hereshko is starting." -ForegroundColor Green
Write-Host "Frontend: http://localhost:4173"
Write-Host "API docs: http://localhost:8000/docs"
