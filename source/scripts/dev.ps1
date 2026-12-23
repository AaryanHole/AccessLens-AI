# AccessLens AI — start the API and the dev server in two windows.
# Both bind to 127.0.0.1 on purpose; see F7 in the architecture document.

$ErrorActionPreference = "Stop"

$root = Resolve-Path (Join-Path $PSScriptRoot "..")
$venvPython = Join-Path $root "backend/.venv/Scripts/python.exe"

if (-not (Test-Path $venvPython)) {
    throw "Backend virtualenv missing. Run scripts/setup.ps1 first."
}
if (-not (Test-Path (Join-Path $root ".env"))) {
    Copy-Item (Join-Path $root ".env.example") (Join-Path $root ".env")
    Write-Host "Created .env from .env.example." -ForegroundColor Yellow
}

$backendCommand = @"
Set-Location '$root'
& '$venvPython' -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
"@

$frontendCommand = @"
Set-Location '$(Join-Path $root "frontend")'
npm run dev
"@

Write-Host "Starting backend on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
Start-Process -FilePath "powershell.exe" -ArgumentList @("-NoExit", "-Command", $backendCommand)

Start-Sleep -Seconds 2

Write-Host "Starting frontend on http://127.0.0.1:5173 ..." -ForegroundColor Cyan
Start-Process -FilePath "powershell.exe" -ArgumentList @("-NoExit", "-Command", $frontendCommand)

Write-Host ""
Write-Host "  App        http://127.0.0.1:5173"
Write-Host "  API docs   http://127.0.0.1:8000/docs"
Write-Host "  Health     http://127.0.0.1:8000/api/v1/health"
Write-Host ""
Write-Host "Close the two new windows to stop the servers." -ForegroundColor DarkGray
