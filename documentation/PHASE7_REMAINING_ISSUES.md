# Phase 7 — Remaining Issues & Prioritized Recommendations

**Date:** 2026-12-22  
**Project:** `C:\SlayHacks_AccesslensAI`

---

## Issue 1 — Stale assertion in `test_adversarial_conflicting_labels_are_refused`
- **Severity:** Low (test expectation drift; production behavior is more accurate)
- **Status:** **FAIL**
- **Reproducibility:** 100% reproducible via `backend\.venv\Scripts\python.exe -m pytest backend/tests/test_phase3_repair_studio.py::test_adversarial_conflicting_labels_are_refused`
- **Evidence:** `AssertionError: assert 'ambiguous_label' == 'unsafe_automatic_repair'`
- **Affected file:** `backend/tests/test_phase3_repair_studio.py:381`
- **Recommended fix:** Update the test assertion to expect `"ambiguous_label"` (matching Phase 6's refined refusal classification).

## Issue 2 — `Repair.status` promoted to `"verified"` on `partial` verification
- **Severity:** High
- **Status:** **FAIL** (verified in code inspection)
- **Reproducibility:** Code-level defect whenever `verify()` computes `status == "partial"`.
- **Evidence:** `backend/app/services/verify_service.py:641-645` calls `repair_repo.set_status(session, repair, "verified" if status in {"pass", "partial"} else "failed")`.
- **Affected file:** `backend/app/services/verify_service.py:641-645`
- **Recommended fix:** Map `pass → "verified"`, `partial → "partial"`, and `fail`/`error → "failed"`.

## Issue 3 — `canonical_patch_signature()` omits `target_selector`
- **Severity:** Medium
- **Status:** **FAIL** (verified in code inspection)
- **Reproducibility:** Two distinct selectors receiving identical replacement HTML under the same issue produce the same SHA-256 signature.
- **Evidence:** `backend/app/repair/deduplication.py:16-26` hashes `f"{patch_kind}|{elem.tag.lower()}|{attrs}|{text}"` without `target_selector`.
- **Affected file:** `backend/app/repair/deduplication.py:16-26`
- **Recommended fix:** Add optional `target_selector: str | None = None` to `canonical_patch_signature()` and pass it from `repair_service.py`.

## Issue 4 — Playwright bundled Firefox blocked in restricted Windows terminal sandbox
- **Severity:** Low (environmental limitation)
- **Status:** **BLOCKED**
- **Reproducibility:** 100% reproducible inside the restricted Windows terminal sandbox.
- **Evidence:** `firefox-1572\firefox\firefox.exe` exits with `exitCode=1, signal=null` during `test_phase4b.py::test_chromium_and_firefox_engines_run_the_sandbox`. Bundled Chromium and installed Google Chrome `159.0.8154.110` pass.
- **Affected file:** `backend/tests/test_phase4b.py:332` (test passes when Firefox launches outside the restricted sandbox)
- **Recommended fix:** Keep the test intact (do not skip/xfail) and document the restricted-terminal limitation; run Firefox verification outside the sandbox for final submission proof.

## Issue 5 — Unverified live-site accessibility claim disclaimer
- **Severity:** Low (documentation/UX)
- **Status:** **NOT TESTED** (human assistive-technology testing required)
- **Recommended fix:** Continue clearly stating that automated `axe-core` checks do not prove WCAG conformance and require human screen-reader verification.
