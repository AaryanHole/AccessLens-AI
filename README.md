# AccessLens AI — Devpost Submission Package

Local-first web accessibility engineering platform: **Detect -> Understand -> Repair -> Verify -> Manual Review**.

> **Honesty & Conformance Notice**  
> Automated checks cover only part of WCAG 2.1/2.2 A/AA and do not prove conformance. The **AccessLens Health Score** is an internal tracking metric, not a WCAG certification or substitute for human accessibility testing.

---

## 1. Project Overview

AccessLens AI is a local-first, full-stack web accessibility engineering tool built for the Devpost submission (`C:\AccessLensAI_Devpost_Submission`). It scans web pages inside an isolated Playwright browser context with a vendored `axe-core 4.14.1` bundle, explains findings using an evidence-grounded deterministic offline rulebook (with optional Google Gemini support), generates validated HTML/CSS repairs, verifies repairs independently in a local sandbox, and routes ambiguous or unsafe findings to a persistent Manual Review workflow.

### Package Structure

- `source/` — Complete backend (`FastAPI`, `SQLAlchemy`, `Playwright`), frontend (`React`, `TypeScript`, `Vite`), tests, helper scripts, and safe `.env.example` templates.
- `documentation/` — Architecture specs, Day 1–7 engineering reports, and Phase 1–7A audit/remediation reports.
- `screenshots/` — UI captures across desktop (`1440px`, `1280px`), tablet (`768px`), and mobile (`390px`) viewports.
- `test-evidence/` — Phase 7 / Phase 7A test results, SHA-256 copy manifest (`COPIED_FILES_SHA256.json`), and `benchmark/` evaluation datasets, fixtures, and historical reports.
- `SUBMISSION_CONTENTS.md` — Inventory of packaged directories and files.
- `PACKAGING_REPORT.md` — Inclusion/exclusion summary, SHA-256 integrity, security checks, and ZIP validation results.

---

## 2. Problem Statement & Solution

### Problem
Web teams face three recurring accessibility gaps:
1. **Detection noise without grounded guidance:** Automated scanners report raw rule violations, often without actionable context or safe remediation paths.
2. **Unverified AI fixes:** Generic LLM code fixes can introduce semantic regressions, fabricate missing labels or alt text, or appear to pass `axe-core` while breaking real accessibility.
3. **No structured path for human judgment:** Automated tools cannot decide complex accessibility requirements (such as meaningful alt text, keyboard UX, or screen-reader flow), yet most tools lack a persistent workflow to track manual reviews.

### Solution
AccessLens AI closes the loop with a local-first, evidence-driven pipeline:
- **Detect** accessibility issues safely using a 4-gate SSRF-protected Playwright scanner with pinned `axe-core 4.14.1`.
- **Understand** findings via a deterministic offline rulebook grounded in captured DOM/ARIA evidence (optional Gemini enhancement is strictly additive and never required).
- **Repair** supported issues with validated, deduplicated, conflict-checked HTML/CSS patches.
- **Verify** every repair independently inside an isolated sandbox copy—checking both `axe-core` before/after results and deterministic semantic/DOM preservation invariants (`verified`, `partial`, `failed`, or `manual_review`).
- **Manual Review** persists ambiguous, low-evidence, or unsafe findings with audit history, notes, and enforced status transitions.

---

## 3. Features & Capabilities

- **SSRF-Protected Page Scanner:** Single-page scanning with 4-gate URL guard (syntax, DNS/IP canonicalization, per-request network guard, final URL validation), isolated Playwright contexts, and service workers blocked.
- **Built-in Demo Fixtures:** Local HTML demo fixtures (`source/backend/app/fixtures/demos/`) for safe testing without external network access (`01-low-contrast`, `02-unlabeled-form`, `03-keyboard-trap`, `04-heading-structure`, accessible counterparts, and `smoke.html`).
- **Deterministic Offline AI Rulebook (`NullProvider`):** Explains and generates repairs for supported rules with zero external AI API keys and zero external network calls (scanning externally hosted websites still requires network access to those websites; built-in demo fixtures work fully offline).
- **Optional Google Gemini Integration:** When explicitly configured, uses `gemini-2.5-flash` (configurable) with strict validators, timeouts, and daily call limits.
- **AI Repair Studio:** Deduplicated patch generation keyed by `target_selector`, attribute/subtree conflict detection, and safe refusal when DOM evidence is insufficient.
- **Independent Repair Sandbox:** Reconstructs captured pages locally, applies patches only to the sandbox copy, and verifies `axe-core` plus semantic/DOM preservation checks before reporting results.
- **Persistent Manual Review Workflow:** Tracks findings requiring human review with status transitions and audit history in SQLite.
- **Analytics, Simulator & Reports:** Dashboard health tracking, trend analytics, impact simulator, and exportable reports.
- **Loopback Security Guard:** Refuses to bind non-loopback addresses unless `ACCESSLENS_API_TOKEN` is set; enforces exact CORS allowlists and baseline security headers (`X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`, `Content-Security-Policy: frame-ancestors 'none'`).

---

## 4. Technology Stack

| Layer | Technologies & Pinned Versions |
|---|---|
| **Backend** | Python `>=3.11` (verified on `3.14.6`), FastAPI `0.165.2`, Uvicorn `0.55.0`, Pydantic `2.14.4`, `pydantic-settings` `2.16.4`, SQLAlchemy `2.1.10`, `aiosqlite` `0.22.1`, Playwright `1.65.3`, `httpx` `0.29.0` |
| **Scanner** | Playwright Chromium, vendored `axe-core 4.14.1` (`source/backend/app/scanner/vendor/axe.min.js`) |
| **Database** | SQLite (async via `aiosqlite`, WAL mode, foreign keys enabled) |
| **AI Providers** | Built-in offline deterministic `NullProvider` (default); optional Google Gemini (`gemini-2.5-flash`) |
| **Frontend** | React `19.3.1`, TypeScript `7.0.2`, Vite `8.4.1`, React Router `7.18.7`, Tailwind CSS `4.3.5`, `lucide-react` `1.88.0`, `clsx` `2.1.1`, `tailwind-merge` `3.7.3` |
| **Testing** | `pytest` `9.2.0`, `pytest-asyncio` `1.5.0`, TypeScript compiler (`tsc --noEmit`) |

---

## 5. Application Architecture

1. **API Layer (`source/backend/app/api/`)**  
   All REST endpoints are mounted under `/api/v1` via `api_router`:
   - `health`, `scans`, `issues`, `repairs`, `manual_reviews`, `analytics`, `demos`
   - FastAPI docs at `/docs`, ReDoc at `/redoc`, OpenAPI schema at `/api/v1/openapi.json`.
   - Middleware stack: `SecurityHeadersMiddleware`, `RequestContextMiddleware`, `CORSMiddleware`, and optional `BearerAuthMiddleware` (active when `ACCESSLENS_API_TOKEN` is set).
2. **Scanner (`source/backend/app/scanner/`)**  
   Manages the Playwright browser lifecycle, SSRF URL/network guards, page capture, vendored `axe-core 4.14.1`, deterministic rendered checks, interaction checks, scoring (`SCORING_VERSION = "1.0"`), and sandbox execution.
3. **AI & Repair Engine (`source/backend/app/ai/`, `source/backend/app/repair/`)**  
   Provides the offline deterministic `NullProvider`, optional `gemini` provider, prompt templates (`explain.system.md`, `repair.system.md`, `guardrails.md`), output validators, caching, confidence scoring, patch deduplication, strategy engine, and verification engine.
4. **Persistence (`source/backend/app/db/`, `source/backend/app/models/`, `source/backend/app/repositories/`)**  
   SQLAlchemy async engine with SQLite pragmas (`foreign_keys=ON`, `journal_mode=WAL`, `busy_timeout=5000`, `synchronous=NORMAL`). Models cover scans, issues, repairs, manual reviews and history, AI cache, knowledge, and metadata.
5. **Frontend (`source/frontend/src/`)**  
   Route-level code-split React SPA with `AppShell`, `Sidebar`, `TopBar`, `RouteErrorBoundary`, and `SystemStatusProvider`. In development, Vite proxies `/api`, `/docs`, and `/redoc` to `http://127.0.0.1:8000` so requests stay same-origin.
6. **Single-Process Production Serving (`source/backend/app/core/spa.py`)**  
   When `frontend/dist/index.html` exists (controlled by `ACCESSLENS_FRONTEND_DIST`), FastAPI serves the built SPA directly from the same origin as the API with identical security headers.

---

## 6. Prerequisites & Required Versions

- **Python `3.11+`** (pinned dependencies tested on Python `3.14.6` on `2026-12-05`)
- **Node.js `22.12+` or a supported newer LTS release, & `npm`** (consistent with Vite `8.4.1`, React `19.3.1`, TypeScript `7.0.2`)
- **Playwright Chromium** (~130 MB download via `playwright install chromium`)
- **Git** (optional, for version control)
- **No external database server required** (uses local SQLite)
- **No API key required** for default offline rulebook mode (network access is only needed to install dependencies, use optional Gemini, or scan externally hosted websites)

---

## 7. Backend Installation

All commands below assume your working directory is `source/` inside this submission folder (`C:\AccessLensAI_Devpost_Submission\source`).

### Automated Setup (Windows PowerShell)
The repository includes a safe, re-runnable setup script that sets up **both** the backend and frontend: it creates `backend/.venv`, upgrades `pip`, installs `backend/requirements.txt` and `backend/requirements-dev.txt` (including a pure-Python fallback if Windows Application Control blocks SQLAlchemy's C extension), installs Playwright Chromium, creates `.env` from `.env.example` if missing, and runs `npm ci` (or `npm install` if no lockfile exists) inside `frontend/`:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/setup.ps1
```

*(Note: `scripts/setup.ps1` does not copy `frontend/.env.example` to `frontend/.env`; that file is optional because `VITE_API_BASE_URL` defaults to `/api/v1`.)*

If you use `scripts/setup.ps1`, you can skip Sections 8 and 9 unless you want to customize `.env` or override `VITE_API_BASE_URL`.

### Manual Backend Setup

**Windows PowerShell:**
```powershell
python -m venv backend/.venv
.\backend\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r backend/requirements.txt -r backend/requirements-dev.txt
python -m playwright install chromium
```

**macOS / Linux:**
```bash
python3 -m venv backend/.venv
source backend/.venv/bin/activate
python -m pip install --upgrade pip
pip install -r backend/requirements.txt -r backend/requirements-dev.txt
python -m playwright install chromium
```

> **Note:** On Windows, if Application Control blocks SQLAlchemy's compiled `_util_cy.pyd`, reinstall pure-Python SQLAlchemy:
> ```powershell
> $env:DISABLE_SQLALCHEMY_CEXT = "1"
> pip install --no-binary sqlalchemy --force-reinstall --no-deps "sqlalchemy==2.1.10"
> Remove-Item Env:DISABLE_SQLALCHEMY_CEXT -ErrorAction SilentlyContinue
> ```

---

## 8. Frontend Installation

Skip this section if you already ran `scripts/setup.ps1`. Otherwise, from `source/frontend/`:

```bash
# Reproducible install using package-lock.json (matches scripts/setup.ps1)
npm ci

# Or standard install (only if package-lock.json is absent)
npm install
```

---

## 9. Environment Configuration

Copy the safe example templates from `source/`:

**Windows PowerShell:**
```powershell
Copy-Item .env.example .env
Copy-Item frontend/.env.example frontend/.env
```

**macOS / Linux:**
```bash
cp .env.example .env
cp frontend/.env.example frontend/.env
```

Never commit `.env` files or place secrets/API keys inside `VITE_*` variables (Vite inlines all `VITE_*` variables into the public frontend bundle).

### Backend Environment Variables (`source/.env.example`)

All backend settings use the `ACCESSLENS_` prefix to prevent ambient `HOST`/`PORT` variables from changing the bind address:

| Variable | Default | Purpose |
|---|---|---|
| `ACCESSLENS_ENV` | `development` | `development`, `test`, or `production` |
| `ACCESSLENS_HOST` | `127.0.0.1` | Bind address (non-loopback refused unless `ACCESSLENS_API_TOKEN` is set) |
| `ACCESSLENS_PORT` | `8000` | Backend HTTP port |
| `ACCESSLENS_API_TOKEN` | *(empty)* | Optional bearer token; empty = loopback-only unauthenticated dev mode |
| `ACCESSLENS_CORS_ORIGINS` | `http://127.0.0.1:5173,http://localhost:5173` | Exact CORS allowlist (comma-separated, no wildcards) |
| `ACCESSLENS_DATABASE_URL` | `sqlite+aiosqlite:///./data/accesslens.db` | Async SQLite URL (relative paths resolve against `backend/`) |
| `ACCESSLENS_EVIDENCE_DIR` | `./data/evidence` | Captured evidence directory (relative paths resolve against `backend/`) |
| `ACCESSLENS_FRONTEND_DIST` | *(commented)* `frontend/dist` | Built SPA directory for single-process production serving |
| `ACCESSLENS_SCAN_TIMEOUT_S` | `90` | Scan timeout in seconds (5–600) |
| `ACCESSLENS_SCAN_MAX_PAGES` | `3` | Max pages setting (1–10) |
| `ACCESSLENS_SCAN_CONCURRENCY` | `2` | Concurrent scans (1–8) |
| `ACCESSLENS_SCAN_QUEUE_MAX` | `20` | Max queued scans (1–200) |
| `ACCESSLENS_VIEWPORT_WIDTH` | `1280` | Default scan viewport width (px) |
| `ACCESSLENS_VIEWPORT_HEIGHT` | `800` | Default scan viewport height (px) |
| `ACCESSLENS_ALLOW_ARBITRARY_URL_SCANS` | *(unset)* | Unset = enabled only in `development`; set `false` when network isolation is unverified |
| `ACCESSLENS_AI_PROVIDER` | `null` | `null` (offline deterministic rulebook) or `gemini` |
| `ACCESSLENS_GEMINI_API_KEY` | *(empty)* | Optional Gemini API key (never commit) |
| `ACCESSLENS_GEMINI_MODEL` | `gemini-2.5-flash` | Optional Gemini model name |
| `ACCESSLENS_AI_TIMEOUT_S` | `30` | AI request timeout in seconds (5–120) |
| `ACCESSLENS_AI_DAILY_CALL_LIMIT` | `200` | Max AI calls per day |
| `ACCESSLENS_BROWSER_ENABLED` | `true` | Enable Playwright Chromium lifecycle |
| `ACCESSLENS_BROWSER_HEADLESS` | `true` | Run Chromium headless |
| `ACCESSLENS_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL` |

*(Additional code-level defaults in `config.py` include `verify_timeout_s=45` and `browser_launch_timeout_ms=30000`.)*

### Frontend Environment Variables (`source/frontend/.env.example`)

| Variable | Default | Purpose |
|---|---|---|
| `VITE_API_BASE_URL` | *(commented)* `/api/v1` | Optional override; defaults to same-origin `/api/v1` (proxied by Vite to `127.0.0.1:8000`) |

### AI Configuration (Offline vs. Optional Gemini)

- **Offline Deterministic Rulebook (Default):**  
  With `ACCESSLENS_AI_PROVIDER=null` (or when `ACCESSLENS_GEMINI_API_KEY` is empty), AccessLens AI runs its explanation and repair rulebook locally using `NullProvider`. No external AI API key or network connection is required for supported rules. However, **scanning externally hosted websites still requires network access to those target websites** (built-in local demo fixtures can be scanned completely offline).
- **Core Functionality Independence:**  
  Scanning, explaining supported findings, generating deterministic repairs, sandbox verification, and Manual Review do **not** depend on Gemini availability.
- **Optional Google Gemini:**  
  To optionally enable Gemini:
  1. Set `ACCESSLENS_AI_PROVIDER=gemini` in `source/.env`.
  2. Set `ACCESSLENS_GEMINI_API_KEY=<your-own-key>` in `source/.env` (never commit `.env`).
  3. Optionally adjust `ACCESSLENS_GEMINI_MODEL` (default `gemini-2.5-flash`) and `ACCESSLENS_AI_DAILY_CALL_LIMIT` (default `200`).
  4. If `ACCESSLENS_AI_PROVIDER=gemini` is set without a key, `Settings.active_ai_provider` automatically falls back to `"null"`.

---

## 10. Database Initialization

AccessLens AI uses **SQLite** with async SQLAlchemy (`sqlite+aiosqlite:///./data/accesslens.db`, resolving to `source/backend/data/accesslens.db`).

- **No manual migration or seed command is required.**
- On every backend startup, `create_lifespan()` (`source/backend/app/core/lifespan.py`) calls:
  1. `settings.ensure_directories()` — creates `backend/data/` and `backend/data/evidence/` if missing.
  2. `init_db(engine, session_factory)` (`source/backend/app/db/init_db.py`) — runs `Base.metadata.create_all` (idempotent) to create all tables (including `manual_reviews` and `manual_review_history`), and inserts default metadata rows (`schema_version=2`, `axe_version=4.14.1`, `scoring_version=1.0`, `app_version=0.1.0`).
  3. `reconcile_orphan_scans(session_factory)` — marks any scans left in `queued` or `running` state from a prior crash/restart as `failed` with `error_code = 'APP_RESTARTED'`.
- Connection pragmas applied automatically: `foreign_keys=ON`, `journal_mode=WAL`, `busy_timeout=5000`, `synchronous=NORMAL`.

---

## 11. Running the Application Locally

### Option A: Local Development (Two Processes — Recommended for Development)

**Quick launch on Windows PowerShell:**
```powershell
cd source
powershell -ExecutionPolicy Bypass -File scripts/dev.ps1
```

**Manual launch (cross-platform):**

Terminal 1 — FastAPI Backend (from `source/`):
```powershell
# Windows PowerShell
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```
```bash
# macOS / Linux
backend/.venv/bin/python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

Terminal 2 — React/Vite Frontend (from `source/frontend/`):
```bash
npm run dev
```

*(Note: `npm run dev` runs Vite with `host: "127.0.0.1"`, `port: 5173`, `strictPort: true`, and proxies `/api`, `/docs`, and `/redoc` to `http://127.0.0.1:8000`.)*

### Option B: Single-Process Production-Style Deployment

In production mode, FastAPI serves **both** the API and the built frontend (`frontend/dist`) from `http://127.0.0.1:8000`, and arbitrary URL scanning is **disabled by default** (`ACCESSLENS_ENV=production`) unless `ACCESSLENS_ALLOW_ARBITRARY_URL_SCANS=true` is explicitly set.

**Windows PowerShell (recommended):**
Use `scripts/start_prod.ps1`, which creates `.env` from `.env.example` if missing, builds `frontend/dist` if `index.html` is absent, sets `ACCESSLENS_ENV=production`, and starts Uvicorn:
```powershell
cd source
powershell -ExecutionPolicy Bypass -File scripts/start_prod.ps1
```

**macOS / Linux (Bash/Zsh):**
Build the frontend first (if `frontend/dist/index.html` is not yet built), then set `ACCESSLENS_ENV=production` inline when starting Uvicorn from `source/`:
```bash
cd source/frontend
npm run build
cd ..
ACCESSLENS_ENV=production backend/.venv/bin/python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```
*(Or export it for the shell session: `export ACCESSLENS_ENV=production` before running `uvicorn`.)*

For non-loopback hosting, `ACCESSLENS_API_TOKEN` **must** be set; otherwise the backend refuses to start by design.

---

## 12. Exact Localhost URLs & Ports

| Service | URL | Port | Mode |
|---|---|---:|---|
| **Frontend App (Vite dev server)** | `http://127.0.0.1:5173` | `5173` | Development |
| **Backend API Base** | `http://127.0.0.1:8000/api/v1` | `8000` | Dev & Prod |
| **Health Check** | `http://127.0.0.1:8000/api/v1/health` | `8000` | Dev & Prod |
| **Swagger UI (API Docs)** | `http://127.0.0.1:8000/docs` | `8000` | Dev & Prod |
| **ReDoc** | `http://127.0.0.1:8000/redoc` | `8000` | Dev & Prod |
| **OpenAPI JSON** | `http://127.0.0.1:8000/api/v1/openapi.json` | `8000` | Dev & Prod |
| **Single-Process App (Built SPA)** | `http://127.0.0.1:8000` | `8000` | Production-style |

In development, `/api`, `/docs`, and `/redoc` are also reachable via `http://127.0.0.1:5173` through the Vite proxy.

---

## 13. Application Routes (Dashboard, Analytics, Reports & AI Repair Studio)

All UI routes are defined in `source/frontend/src/router.tsx`. In development, prefix with `http://127.0.0.1:5173`; in single-process production mode, prefix with `http://127.0.0.1:8000`.

| Feature | Route | Dev URL |
|---|---|---|
| **Dashboard** | `/` | `http://127.0.0.1:5173/` |
| **Scanner** | `/scan` | `http://127.0.0.1:5173/scan` |
| **Scan History** | `/scans` | `http://127.0.0.1:5173/scans` |
| **Scan Detail** | `/scans/:scanId` | `http://127.0.0.1:5173/scans/<scanId>` |
| **Issues** | `/issues` | `http://127.0.0.1:5173/issues` |
| **Issue Detail** | `/issues/:issueId` | `http://127.0.0.1:5173/issues/<issueId>` |
| **AI Repair Studio** | `/repair` | `http://127.0.0.1:5173/repair` |
| **Repair Sandbox** | `/sandbox` | `http://127.0.0.1:5173/sandbox` |
| **Manual Reviews** | `/manual-reviews` | `http://127.0.0.1:5173/manual-reviews` |
| **Analytics** | `/analytics` | `http://127.0.0.1:5173/analytics` |
| **Impact Simulator** | `/simulator` | `http://127.0.0.1:5173/simulator` |
| **Reports** | `/reports` | `http://127.0.0.1:5173/reports` |
| **Settings** | `/settings` | `http://127.0.0.1:5173/settings` |

No login or demo account is required in loopback-only development mode.

---

## 14. Testing & Verification Commands

### Backend Tests (from `source/`)

```powershell
# Focused Phase 7A remediation tests
.\backend\.venv\Scripts\python.exe -m pytest backend/tests/test_phase7a_remediation.py -v

# Full backend test suite
.\backend\.venv\Scripts\python.exe -m pytest backend/tests -v --tb=short
```

### Frontend Typecheck & Production Build (from `source/frontend/`)

```bash
npm run typecheck
npm run build
```

### Recorded Historical Verification (`test-evidence/PHASE7A_TEST_RESULTS.md`)

- Unrestricted Firefox + Chromium sandbox test (`test_phase4b.py::test_chromium_and_firefox_engines_run_the_sandbox`): **1 passed** (`16.35s`, exit `0`)
- Focused Phase 7A remediation (`test_phase7a_remediation.py`): **7 passed** (`3.62s`, exit `0`)
- Post-fix acceptance + remediation + conflicting-label tests: **13 passed** (`16.06s`, exit `0`)
- Full backend suite (`732` collected): `730` passed, `2` failed in pre-fix/sandboxed run (both subsequently verified passing — see `test-evidence/PHASE7A_TEST_RESULTS.md`)
- Frontend `typecheck`: **0 errors**
- Frontend `build`: **`✓ built in 4.28s`** (2301 modules)

---

## 15. Troubleshooting

- **Port `5173` or `8000` already in use:** Stop the process occupying the port (Vite sets `strictPort: true` on `5173`). Or override the backend port with `ACCESSLENS_PORT` (and update `API_TARGET` in `source/frontend/vite.config.ts` if using the dev proxy).
- **SQLAlchemy C extension blocked on Windows:** Reinstall pure-Python SQLAlchemy using `DISABLE_SQLALCHEMY_CEXT=1` as shown in Section 7 (`scripts/setup.ps1` does this automatically).
- **Playwright Chromium missing or browser unavailable:** Run `python -m playwright install chromium` inside `backend/.venv`. To run API-only unit tests without Chromium, set `ACCESSLENS_BROWSER_ENABLED=false`.
- **Backend refuses to bind a non-loopback address:** By design (F7 guard), binding anything other than `127.0.0.1`, `::1`, or `localhost` requires setting `ACCESSLENS_API_TOKEN`.
- **Arbitrary URL scans rejected in production mode:** `ACCESSLENS_ENV=production` disables arbitrary URL scanning by default; built-in demo scans remain available. Set `ACCESSLENS_ALLOW_ARBITRARY_URL_SCANS=true` only when network isolation is verified.
- **Firefox fails inside restricted Windows sandboxes:** Playwright's bundled Firefox exits with code 1 inside restricted sandboxed terminals, while passing in an unrestricted Windows terminal. Google Chrome and Playwright Chromium work in both environments.
- **Database locked or stale `running` scans after a crash:** SQLite uses WAL mode with `busy_timeout=5000`, and restarting the backend automatically marks interrupted scans as `failed` (`APP_RESTARTED`).

---

## 16. Known Limitations & Responsible AI Design

- **Single-page scan scope:** Each scan analyzes one URL (no multi-page crawling).
- **Automated coverage boundary:** `axe-core 4.14.1` plus deterministic semantic checks cover only a subset of WCAG 2.1/2.2 A/AA criteria. Complex keyboard, screen-reader, and UX judgments require Manual Review.
- **Internal scoring metric:** The **AccessLens Health Score** is an internal progress metric, not a formal WCAG conformance statement or certification.
- **Responsible AI & evidence grounding:**
  - Default mode uses the local deterministic rulebook (`NullProvider`) with no external AI API or network connection required for supported rules; scanning externally hosted websites requires network access to those websites.
  - Optional Gemini calls are strictly bounded by timeout, daily call limit, and response validators.
  - AccessLens AI refuses to fabricate missing DOM evidence (such as inventing form labels or meaningful alt text) and routes ambiguous/unsafe findings to **Manual Review**.
- **Verification note for this submission package:** Because this submission folder (`C:\AccessLensAI_Devpost_Submission`) intentionally excludes `backend/.venv`, `frontend/node_modules`, and runtime databases to remain clean and portable, live installation and runtime startup testing have not been executed inside this clean folder; running the app or test suite from this folder requires first running `scripts/setup.ps1` (or the manual install steps in Sections 7–8).
