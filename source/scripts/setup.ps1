# AccessLens AI — local setup (Windows PowerShell)
# Creates the backend virtualenv, installs dependencies, installs Chromium for
# Playwright and installs the frontend packages. Safe to re-run.

$ErrorActionPreference = "Stop"

$root = Resolve-Path (Join-Path $PSScriptRoot "..")
Push-Location $root
try {
    Write-Host "AccessLens AI setup" -ForegroundColor Cyan
    Write-Host "Project root: $root"

    # -- backend ------------------------------------------------------------
    if (-not (Test-Path "backend/.venv")) {
        Write-Host "`nCreating backend virtualenv..." -ForegroundColor Yellow
        if (Get-Command py -ErrorAction SilentlyContinue) {
            & py -3 -m venv backend/.venv
        } else {
            & python -m venv backend/.venv
        }
    }

    $venvPython = Join-Path $root "backend/.venv/Scripts/python.exe"
    if (-not (Test-Path $venvPython)) {
        throw "Could not find $venvPython. Install Python 3.11+ and re-run."
    }

    Write-Host "`nInstalling backend dependencies..." -ForegroundColor Yellow
    & $venvPython -m pip install --upgrade pip
    & $venvPython -m pip install -r backend/requirements.txt -r backend/requirements-dev.txt

    # Windows Application Control can block SQLAlchemy's compiled _util_cy.pyd.
    # If the C extension cannot load, reinstall SQLAlchemy from source only.
    & $venvPython -c "import sqlalchemy" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "`nSQLAlchemy C extension is blocked on this machine." -ForegroundColor Yellow
        Write-Host "Reinstalling SQLAlchemy with DISABLE_SQLALCHEMY_CEXT=1 (pure Python)..."
        $env:DISABLE_SQLALCHEMY_CEXT = "1"
        & $venvPython -m pip install --no-binary sqlalchemy --force-reinstall --no-deps "sqlalchemy==2.1.10"
        Remove-Item Env:DISABLE_SQLALCHEMY_CEXT -ErrorAction SilentlyContinue
    }

    Write-Host "`nInstalling Chromium for Playwright (~130 MB)..." -ForegroundColor Yellow
    & $venvPython -m playwright install chromium

    # -- configuration ------------------------------------------------------
    if (-not (Test-Path ".env")) {
        Copy-Item ".env.example" ".env"
        Write-Host "`nCreated .env from .env.example." -ForegroundColor Green
    }

    # -- frontend -----------------------------------------------------------
    Push-Location frontend
    try {
        Write-Host "`nInstalling frontend packages..." -ForegroundColor Yellow
        if (Test-Path "package-lock.json") {
            & npm ci
        } else {
            & npm install
        }
    } finally {
        Pop-Location
    }

    Write-Host "`nSetup complete." -ForegroundColor Green
    Write-Host "Start both processes with:  powershell -ExecutionPolicy Bypass -File scripts/dev.ps1"
} finally {
    Pop-Location
}
