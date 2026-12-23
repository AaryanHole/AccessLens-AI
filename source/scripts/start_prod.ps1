# AccessLens AI — production-style start (single process, Windows PowerShell).
# FastAPI serves the API and the built SPA from http://127.0.0.1:8000, with the
# security headers applied by the backend middleware. Run setup.ps1 first.
# Stop the server with Ctrl+C in this window.

$ErrorActionPreference = "Stop"

$root = Resolve-Path (Join-Path $PSScriptRoot "..")
$venvPython = Join-Path $root "backend/.venv/Scripts/python.exe"

if (-not (Test-Path $venvPython)) {
    throw "Backend virtualenv missing. Run scripts/setup.ps1 first."
}

Push-Location $root
try {
    if (-not (Test-Path (Join-Path $root ".env"))) {
        Copy-Item (Join-Path $root ".env.example") (Join-Path $root ".env")
        Write-Host "Created .env from .env.example." -ForegroundColor Yellow
    }

    if (-not (Test-Path (Join-Path $root "frontend/dist/index.html"))) {
        Write-Host "Building the frontend..." -ForegroundColor Yellow
        Push-Location (Join-Path $root "frontend")
        try {
            if (Test-Path "package-lock.json") { & npm ci } else { & npm install }
            & npm run build
            if ($LASTEXITCODE -ne 0) { throw "Frontend build failed." }
        } finally {
            Pop-Location
        }
    }

    # Process environment wins over .env. Production disables arbitrary URL
    # scanning unless ACCESSLENS_ALLOW_ARBITRARY_URL_SCANS=true is set in .env.
    if (-not $env:ACCESSLENS_ENV) { $env:ACCESSLENS_ENV = "production" }

    Write-Host ""
    Write-Host "  App        http://127.0.0.1:8000"
    Write-Host "  API docs   http://127.0.0.1:8000/docs"
    Write-Host "  Health     http://127.0.0.1:8000/api/v1/health"
    Write-Host ""
    Write-Host "Press Ctrl+C to stop the server." -ForegroundColor DarkGray

    & $venvPython -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
} finally {
    Pop-Location
}
