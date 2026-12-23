# Submission Contents Inventory

Root directory: `AccessLensAI_Devpost_Submission/`

## Top-Level Files
- `README.md` — Project overview, architecture, offline/Gemini setup, run instructions, and known limitations.
- `SUBMISSION_CONTENTS.md` — This directory and file inventory.
- `PACKAGING_REPORT.md` — Detailed packaging, exclusion, SHA-256 integrity, secret-scan, and ZIP validation report.

## `source/` (280 files)
- `.editorconfig`, `.gitignore`, `.env.example` — Root configuration and safe environment template.
- `backend/pyproject.toml`, `backend/requirements.txt`, `backend/requirements-dev.txt` — Python package metadata and pinned runtime/dev dependencies.
- `backend/app/` (114 files) — FastAPI application, SQLAlchemy models/repositories, SSRF-guarded Playwright scanner, vendored `axe-core 4.14.1`, repair strategy engine, offline `NullProvider` & optional Gemini provider, semantic verification engine, and Manual Review service/routes.
- `backend/tests/` (58 files) — Unit, integration, adversarial, browser sandbox, Manual Review, and Phase 1–7A regression test suites.
- `frontend/` — `package.json`, `package-lock.json`, `tsconfig.json`, `vite.config.ts`, `index.html`, `.env.example`, and `frontend/src/` (89 files) containing the React/TypeScript UI (Dashboard, Scans, Issues, AI Repair Studio, Repair Sandbox, Manual Reviews, Analytics, Reports, Settings).
- `scripts/` (7 files) — Utility scripts for development and verification.

## `documentation/` (22 files)
- `IMPLEMENTATION_REPORT.md` — Cumulative project implementation report.
- `DAY1_PRODUCT_AUDIT.md` through `DAY7_REPAIR_STUDIO_INTELLIGENCE_REPORT.md` — 7-day product, verification, UX, and intelligence engineering reports.
- `PHASE6_EMAIL_INPUT_REPAIR_REPORT.md`, `PHASE6_PREVIEW_AUTHENTICITY_REPORT.md`, `MANUAL_REVIEW_STATUS_AUDIT.md`, `META_VIEWPORT_REPAIR_INCIDENT_REPORT.md` — Targeted incident and status audits.
- `PHASE7_FINAL_PRODUCT_AUDIT.md`, `PHASE7_REMAINING_ISSUES.md`, `PHASE7A_REMEDIATION_REPORT.md` — Final quality audit and remediation documentation.
- `docs/*.md` (7 files) — Phase 2 and Phase 3 architecture proposals and gap analyses.

## `screenshots/` (12 files)
- `after_dashboard_1440.png`, `after_dashboard_1280.png`, `after_dashboard_768.png`, `after_dashboard_390.png` — Responsive Dashboard captures.
- `after_scans_1440.png`, `after_issues_1440.png`, `after_repair_1440.png`, `after_sandbox_1440.png`, `after_manual_reviews_1440.png`, `after_analytics_1440.png`, `after_reports_1440.png`, `after_settings_1440.png` — Full application route captures.

## `test-evidence/` (227 files including manifest)
- `PHASE7_TEST_RESULTS.md`, `PHASE7A_TEST_RESULTS.md` — Measured test counts, durations, exit codes, and protected-file SHA-256 hashes.
- `COPIED_FILES_SHA256.json` — Per-file SHA-256 verification manifest for all 540 copied files.
- `benchmark/` (224 files) — Frozen v1/v2 datasets, Phase 4B and Phase 5D evaluation datasets/fixtures/manifests, and historical benchmark reports.
