# One-command local launcher for CleanVault Observatory (FastAPI + React/Vite)
param(
    [switch]$Prod
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "=== CleanVault Observatory Launcher ===" -ForegroundColor Cyan

if ($Prod) {
    Write-Host "[1/2] Building frontend production bundle..." -ForegroundColor Yellow
    Push-Location "web\frontend"
    npm run build
    Pop-Location
    Write-Host "[2/2] Starting unified FastAPI server at http://127.0.0.1:8000" -ForegroundColor Green
    & ".\.venv\python.exe" -m uvicorn web.backend.app:app --host 0.0.0.0 --port 8000
} else {
    Write-Host "[1/2] Starting FastAPI backend on http://127.0.0.1:8000 ..." -ForegroundColor Green
    $backend = Start-Process -FilePath "$Root\.venv\python.exe" -ArgumentList @("-m", "uvicorn", "web.backend.app:app", "--host", "127.0.0.1", "--port", "8000", "--reload") -WorkingDirectory $Root -PassThru
    try {
        Write-Host "[2/2] Starting Vite frontend dev server on http://127.0.0.1:5173 ..." -ForegroundColor Green
        Push-Location "web\frontend"
        npm run dev
    } finally {
        Pop-Location
        if ($backend -and !$backend.HasExited) {
            Stop-Process -Id $backend.Id -Force -ErrorAction SilentlyContinue
        }
    }
}
