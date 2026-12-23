# Phase 7 — Test Results Summary

**Date:** 2026-12-22  
**Project:** `C:\SlayHacks_AccesslensAI`

---

## 1. Automated Test Execution Matrix

| Command | Result | Counts | Duration | Exit Code | Status |
|---|---|---|---:|---:|---|
| `backend\.venv\Scripts\python.exe -m pytest backend/tests -v --tb=short` | 2 failed, 723 passed, 1 warning | 725 collected | `288.20s` (`0:04:48`) | `1` | **FAIL** |
| `npm --prefix frontend run typecheck` | 0 errors | — | `<10s` | `0` | **PASS** |
| `npm --prefix frontend run build` | `✓ built in 6.58s` | 2301 modules | `13s` | `0` | **PASS** |
| `backend\.venv\Scripts\python.exe -m pytest backend/tests/test_email_input_label_repair.py -v --tb=short` | 10 passed, 1 warning | 10 collected | `2.46s` | `0` | **PASS** |
| `backend\.venv\Scripts\python.exe -m pytest backend/tests/test_manual_review_status_audit.py backend/tests/test_manual_review_api.py -v --tb=short` | 49 passed, 1 warning | 49 collected | `20.62s` | `0` | **PASS** |
| `capture_phase2_ui.py after` (Chrome `159.0.8154.110`, 9 routes, 4 viewports) | 0 axe violations, 0 overflow, 0 console/page errors | 9 routes | `55s` | `0` | **PASS** |

---

## 2. Backend Suite Failures (2 of 725)

1. **`backend\tests\test_phase3_repair_studio.py::test_adversarial_conflicting_labels_are_refused`** (`FAIL`)
   - Location: `backend/tests/test_phase3_repair_studio.py:381`
   - Assertion: `AssertionError: assert 'ambiguous_label' == 'unsafe_automatic_repair'`
   - Cause: Phase 6 email-label classification refinement updated duplicate/conflicting labels to report `ambiguous_label` instead of `unsafe_automatic_repair`.
2. **`backend\tests\test_phase4b.py::test_chromium_and_firefox_engines_run_the_sandbox`** (`BLOCKED`)
   - Error: `playwright._impl._errors.Error: BrowserType.launch: Failed to launch the browser process.` (`firefox-1572\firefox\firefox.exe`, `exitCode=1, signal=null`).
   - Cause: Known restricted Windows terminal sandbox limitation for Playwright bundled Firefox. Bundled Chromium and installed Google Chrome (`159.0.8154.110`) both passed.

---

## 3. Protected-File SHA-256 Verification (`PASS`)

| File | SHA-256 | Status |
|---|---|---|
| `benchmark/dataset.frozen.v1.json` | `a81f6a76dbde5bad9a87af7391cfe360d9634e7d6875cb944dd11dd781582986` | **PASS** |
| `benchmark/dataset.json` | `ede09edc225a67d53a082a2d7c3d7579b2afbff91fa7f1d4254e4a64c505a2f2` | **PASS** |
| `benchmark/baseline.frozen.v1.json` | `e7c33ec5720b51e42761ef6ade7277ab6ce28dfd696e5761a435925c841372ea` | **PASS** |
| `benchmark/baseline.json` | `523f7bfdaf43b3b985699c45fcc7e333b46f79dd73ffff9fcaaa2d846bf8c06d` | **PASS** |
| `benchmark/phase4_eval_dataset.json` | `cb1906ea88b7559ca7c79674a68354f1e3a3feabe38b1cd4bcc971a14d40c424` | **PASS** |
| `benchmark/phase4b_eval_manifest.json` | `b7e58c6b2b589f16a5578348a5c5bd971a389220d2d717564d35f66dfea23d33` | **PASS** |
| `benchmark/reports/phase5a-human-semantic-review-report.json` | `41139912e720f44a4c047f653aed8877e42911361381e1b4c8989103b47ceec2` | **PASS** |
| `benchmark/reports/phase5a-human-semantic-review-report.md` | `8768cf103f95755efc5d89760551b1384817c9499a0ed15b9e7bd45f0865fdb0` | **PASS** |
| `benchmark/reports/benchmark-report.json` | `70b8c701776ae63bf26b06549af3f848e977a2d66661a935dbbd48d68732762d` | **PASS** |
