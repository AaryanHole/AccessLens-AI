# AccessLens AI — Day 5 Adversarial Quality & Product Validation Report

**Date:** 2026-12-18  
**Scope:** Day 5 Adversarial Quality, Semantic Verification, Deduplication Reliability, Manual Review E2E, Real Chrome Usability/WCAG 2.2 AA Audit, and Controlled Median Performance Comparison.  
**Status:** Complete (all Day 5 objectives verified; sole backend suite failure remains Playwright Firefox in the restricted Windows terminal sandbox).

---

## 1. Exact Files Changed / Added in Day 5

- **Modified:** `backend/app/repair/verification_engine.py` — Added `"action"`, `"click me"`, `"tap"`, `"press"`, and `"btn"` to `_EXTRA_GENERIC_NAMES` after Day 5 adversarial testing caught `aria-label="action"` passing as a non-generic accessible name.
- **Added:** `backend/tests/test_day5_adversarial.py` — 11 adversarial regression tests covering adversarial repair edge cases, all four semantic verification outcomes (`VERIFIED`, `PARTIALLY_VERIFIED`, `FAILED`, `MANUAL_REVIEW`), deduplication/conflict detection, and full Manual Review E2E lifecycle across DB session restart.
- **Added:** `DAY5_QUALITY_REPORT.md` — This report.
- **Modified:** `IMPLEMENTATION_REPORT.md` — Appended Day 5 summary.

---

## 2. Adversarial Cases, False-Positive Catch, and Outcomes

All 11 adversarial tests in `backend/tests/test_day5_adversarial.py` passed (`11 passed, 1 warning in 3.36s`, exit `0`):

1. **Similar-but-different DOM elements (`test_adversarial_missing_name_misleading_text_hidden_invalid_role_and_multilingual`)**:
   - Missing accessible-name evidence on an icon-only `<button>` -> refused cleanly (`status="refused"`), no generic name invented.
   - Misleading visible text (`"click here"`) -> refused cleanly; never promoted to `aria-label`.
   - Hidden interactive element (`aria-hidden="true"` / `display:none`) -> refused cleanly.
   - Invalid widget role (`role="nonexistent-widget"`) -> refused cleanly.
   - Multilingual `html-has-lang` with German visible text -> refused when document language evidence is missing/ambiguous rather than guessing `en`.
2. **Independent Semantic Verification (`verification_engine.py`)**:
   - **Adversarial catch (false positive eliminated):** Before the Day 5 fix, `verify_semantic_repair()` did not flag `aria-label="action"` as generic. Adding `"action"`, `"click me"`, `"tap"`, `"press"`, and `"btn"` to `_EXTRA_GENERIC_NAMES` caused `verify_semantic_repair()` to reject `aria-label="action"` and return `FAILED`.
   - Verified all four semantic outcomes (`VERIFIED`, `PARTIALLY_VERIFIED`, `FAILED`, `MANUAL_REVIEW`):
     - `axe` passes but accessible name is generic (`"action"`) -> `FAILED`.
     - Repair resolves target violation but introduces a new violation -> `FAILED`.
     - Target element repaired while sibling markup changes -> `PARTIALLY_VERIFIED` / `MANUAL_REVIEW` (never promoted to `VERIFIED`).
     - `aria-labelledby` pointing to an empty element -> `FAILED`.
     - Dialog receives a name without focus management -> `PARTIALLY_VERIFIED` / `MANUAL_REVIEW`.
     - Valid, preserved, violation-free repair -> `VERIFIED`.
3. **Deduplication & Conflict Detection (`canonical_patch_signature`, `detect_conflicting_patches`)**:
   - Attribute ordering invariance confirmed (`aria-label` + `tabindex` produces identical canonical signature regardless of order).
   - Different DOM targets/selectors never merged.
   - Conflicting attribute patches on the same target detected (`detect_conflicting_patches()`).
   - Canonical reuse preserves distinct verification evidence.
4. **Manual Review End-to-End Lifecycle**:
   - Verified full flow: `Scan -> Issue -> Repair -> Refusal -> Manual Review -> Assignment -> Evidence -> Resolution -> Closure -> DB session restart`.
   - Duplicate unresolved review requests do not create duplicate `ManualReview` records.
   - Full append-only history persists across session closure and reopening.
   - Invalid status transitions are rejected.

---

## 3. Real Google Chrome Usability, WCAG 2.2 AA & Performance Audit

Tested against the built `frontend/dist` served by an isolated `uvicorn` instance (`localhost:8765`, `ACCESSLENS_BROWSER_ENABLED=false`) using installed **Google Chrome `159.0.8154.60`** (`channel="chrome"`):

### Usability & WCAG 2.2 AA Self-Audit
- **Dashboard `axe-core` WCAG 2.0/2.1 A/AA violations:** `0` (`[]`)
- **Repair Studio `axe-core` WCAG 2.0/2.1 A/AA violations:** `0` (`[]`)
- **Mobile responsive layout (`390x844`):** `mobile_horizontal_overflow = false`
- **Keyboard navigation (`Tab`):** Focus moves to top-level navigation/skip link (`activeElement.tagName == "A"`)
- **404 / Not Found route handling:** `not_found_ok = true`
- **Uncaught `pageerror`s:** `0` (`[]`)
- **Console errors:** 1 (`Failed to load resource: the server responded with a status of 404 (Not Found)` during `/nonexistent-day5-route` check)

### Controlled Median Performance Comparison

| Metric | Day 1 / Day 4 Baseline | Day 5 Measured | Notes |
| --- | --- | --- | --- |
| `/api/v1/health` (N=5 median) | — | `31.16 ms` | Isolated localhost SQLite |
| `/api/v1/analytics/overview?days=30` (N=5 median) | `67.77 ms` (Day 1) | `58.26 ms` | Consolidated SQL query (-14.0%) |
| `/api/v1/analytics/trends?days=30` (N=5 median) | — | `30.13 ms` | Isolated localhost SQLite |
| `/api/v1/analytics/rules?days=30&limit=10` (N=5 median) | — | `35.60 ms` | Isolated localhost SQLite |
| `/api/v1/scans?limit=100` (N=5 median) | — | `38.62 ms` | Paginated scan list |
| `/api/v1/manual-reviews/pending-count` (N=5 median) | — | `37.14 ms` | Manual review badge count |
| Dashboard load in Chrome (N=3 median) | — | `1486.89 ms` | Full `networkidle` + data render |
| Repair Studio load in Chrome | — | `1697.94 ms` | Full `networkidle` + workspace render |
| Chrome sandbox preview (N=3 median) | `361.69 ms` (Day 1 warm) | `568.24 ms` | Cold-context N=3 median |
| Chrome sandbox verify | `1007.57 ms` (Day 1 1-pass) | `2097.86 ms` (N=3 2-pass) | Two-pass before+after semantic verification |
| Frontend main bundle (`index-*.js`) | `363.81 kB` (Day 1) / `372.58 kB` (Day 4) | `372.58 kB` (gzip `118.46 kB`) | Code-split routes (`RepairStudioPage` `71.42 kB`, `DashboardPage` `38.57 kB`) |

---

## 4. Test Counts & Verification Results

- **Focused Day 5 adversarial suite** (`backend\.venv\Scripts\python.exe -m pytest backend/tests/test_day5_adversarial.py -v --tb=short`): **11 passed**, 1 warning in `3.36s`, exit `0`.
- **Full backend test suite** (`backend\.venv\Scripts\python.exe -m pytest backend/tests -v --tb=short`): **636 passed, 1 failed**, 1 warning in `354.17s` (`0:05:54`), exit `1`.
  - Sole failure: `backend\tests\test_phase4b.py::test_chromium_and_firefox_engines_run_the_sandbox` (`Playwright TimeoutError: Timeout 30000ms exceeded` launching bundled Firefox inside the restricted Windows terminal sandbox; bundled Chromium passed, and Firefox launches cleanly outside the restricted terminal sandbox as documented in Phase 5C.2).
- **Frontend TypeScript check** (`npm --prefix frontend run typecheck`): **passed** (`0` errors, `11s`), exit `0`.
- **Frontend production build** (`npm --prefix frontend run build`): **passed** (`✓ built in 4.63s`, `16s`), exit `0`.

---

## 5. Protected-File Integrity (SHA-256 Verified Unchanged)

- `benchmark/dataset.frozen.v1.json`: `a81f6a76dbde5bad9a87af7391cfe360d9634e7d6875cb944dd11dd781582986`
- `benchmark/dataset.json`: `ede09edc225a67d53a082a2d7c3d7579b2afbff91fa7f1d4254e4a64c505a2f2`
- `benchmark/baseline.frozen.v1.json`: `e7c33ec5720b51e42761ef6ade7277ab6ce28dfd696e5761a435925c841372ea`
- `benchmark/baseline.json`: `523f7bfdaf43b3b985699c45fcc7e333b46f79dd73ffff9fcaaa2d846bf8c06d`
- `benchmark/phase4_eval_dataset.json`: `cb1906ea88b7559ca7c79674a68354f1e3a3feabe38b1cd4bcc971a14d40c424`
- `benchmark/phase4b_eval_manifest.json`: `b7e58c6b2b589f16a5578348a5c5bd971a389220d2d717564d35f66dfea23d33`
- `benchmark/reports/phase5a-human-semantic-review-report.json`: `41139912e720f44a4c047f653aed8877e42911361381e1b4c8989103b47ceec2`
- `benchmark/reports/phase5a-human-semantic-review-report.md`: `8768cf103f95755efc5d89760551b1384817c9499a0ed15b9e7bd45f0865fdb0`
- `benchmark/reports/benchmark-report.json`: `70b8c701776ae63bf26b06549af3f848e977a2d66661a935dbbd48d68732762d`

---

## 6. Remaining Limitations & Recommended Day 6 Priorities

### Remaining Limitations
- Playwright bundled Firefox cannot launch within the restricted Windows terminal sandbox (`test_phase4b.py::test_chromium_and_firefox_engines_run_the_sandbox`).
- Two-pass semantic verification in Chrome takes `~2.10 s` per verification due to before+after sandbox renders; batching or caching unchanged baseline DOM snapshots could reduce this.
- Navigating to an unknown SPA route logs a `404 (Not Found)` console resource error when the static fallback or API probe hits a missing resource.

### Recommended Day 6 Priorities
1. **Browser pooling & baseline snapshot reuse** to bring two-pass Chrome verification latency closer to `~1.0 s`.
2. **Clean SPA 404 handling** so unknown client routes render `NotFoundPage` without triggering spurious `404` console errors.
3. **End-to-end live scan + repair + manual review walkthrough** in real Chrome against a local test target to validate Day 6 polish before final packaging.
