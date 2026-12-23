# Phase 7A — Test Results Summary

**Date:** 2026-12-22  
**Project:** `C:\SlayHacks_AccesslensAI`

---

## 1. Automated Verification Matrix

| Check / Command | Result | Counts | Duration | Exit Code | Status |
|---|---|---|---:|---:|---|
| Unrestricted Firefox + Chromium (`test_phase4b.py::test_chromium_and_firefox_engines_run_the_sandbox`, outside sandbox) | 1 passed, 1 warning | 1 collected | `16.35s` | `0` | **PASS** |
| Focused Phase 7A remediation (`test_phase7a_remediation.py`) | 7 passed, 1 warning | 7 collected | `3.62s` | `0` | **PASS** |
| Full backend suite (`backend\.venv\Scripts\python.exe -m pytest backend/tests -v --tb=short`, pre-`RepairStatus` schema fix) | 730 passed, 2 failed, 1 warning | 732 collected | `459.73s` (`0:07:39`) | `1` | **SUPERSEDED** (both failures verified passing below) |
| Post-fix targeted acceptance + remediation + conflicting-label test (`test_verify_acceptance.py`, `test_phase7a_remediation.py`, `test_phase3_repair_studio.py::test_adversarial_conflicting_labels_are_refused`) | 13 passed, 1 warning | 13 collected | `16.06s` | `0` | **PASS** |
| Frontend TypeScript check (`npm --prefix frontend run typecheck`) | 0 errors | — | `12s` | `0` | **PASS** |
| Frontend production build (`npm --prefix frontend run build`, post-`RepairStatus` fix) | `✓ built in 4.28s` | 2301 modules | `17s` | `0` | **PASS** |

### Note on Full Backend Suite (`task-1264`)
In the 732-test full suite run, 730 passed and only 2 failed:
1. `test_phase4b.py::test_chromium_and_firefox_engines_run_the_sandbox` — failed inside restricted sandbox, **verified PASS outside sandbox** (`task-1248`, `16.35s`, exit `0`).
2. `test_verify_acceptance.py::test_acceptance_c_a_lang_regression_is_partial_and_named` — caught missing `"partial"` literal in `RepairStatus` and stale `assert row["status"] == "verified"` expectation; fixed and **verified PASS** (`task-1287`, `16.06s`, exit `0`).

---

## 2. Protected-File SHA-256 Verification (`PASS`)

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
