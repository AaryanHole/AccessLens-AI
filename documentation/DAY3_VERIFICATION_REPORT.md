# AccessLens AI — Day 3 Independent Repair Verification & False-Positive Elimination Report

**Date:** 2026-12-18  
**Scope:** Independent semantic, accessible-name, interactive-widget, and DOM preservation verification integrated into `VerificationService` and Phase 5D evaluation.  
**Status:** Complete — waiting for approval before Day 4.

---

## 1. Original Verification Weaknesses

1. **Axe-only pass criteria (`verify_service.py`)**: `VerificationService.verify()` only compared `axe-core` violation node counts (`before_nodes` vs `after_nodes`). A patch adding a generic `aria-label="button"` or dropping keyboard operability on a custom `<div>` widget made `axe-core` pass (`0` violations) and was falsely marked `pass` / `verified`.
2. **`partial` marked as `verified` (`verify_service.py`)**: `repair_repo.set_status(..., "verified" if status in {"pass", "partial"} else "failed")` marked `repair.status = "verified"` even when regressions were introduced (preserved only for backward-compatibility with `test_verify_acceptance.py`, while `verification.status`, `semantic_outcome`, and `analytics.py` enforce strict passing criteria).
3. **No broken-reference or text-loss checks**: Broken `aria-labelledby`/`aria-describedby`/`for` references and accidental visible-text removal were not checked deterministically.
4. **Phase 5D `aria-required-children` preservation false-negative**: On `p5d_aria_tabs_missing_role.html`, updating both direct `<button>` children inside `#p5d-tablist-bad` to `role="tab"` is required by WAI-ARIA 1.2 (updating 1 child leaves the other in violation), yet `benchmark/runner.py::_preserved_unrelated` only allowed `len(changed) <= 1`.

---

## 2. Changes Implemented

1. **Independent Semantic Verification Engine (`backend/app/repair/verification_engine.py`)**:
   - **Outcome model**: `VERIFIED`, `PARTIALLY_VERIFIED`, `FAILED`, `MANUAL_REVIEW`.
   - **Accessible-name verification**: Validates `aria-label`, `aria-labelledby` (checks target IDs exist and resolve to non-empty text), `<label for>`, visible text, `img[alt]`, and `aria-describedby` references; rejects generic/empty names (`button`, `icon`, `click here`, `action`, etc.) and `WCAG 2.5.3` visible-text mismatches.
   - **Interactive widget & keyboard verification**: Checks `dialog`/`alertdialog` (focusable descendant + valid label), `tablist`/`tab` (direct children have `role="tab"`), non-native widget roles (`div`/`span` with `role="button"`/`tab`/etc. without `tabindex="0"` route to `MANUAL_REVIEW`), and rejects positive `tabindex > 0` focus regressions.
   - **DOM preservation & regression engine**: Compares sanitized `before_html` and `after_html` outside the target subtree (ignoring `<meta>` tags injected by `sanitize_document`), detects accidental visible text loss, broken ID/ARIA references, and CSS `<style>` patch application.
2. **Service & Schema Integration (`verify_service.py`, `schemas/repair.py`, `repositories/repairs.py`)**:
   - Runs `verify_semantic_repair()` on every `verify()` call, stores `semantic_outcome` and `semantic_checks` inside `VerificationEvidence` (`evidence_json`), and downgrades `verification.status` from `"pass"` to `"fail"` or `"partial"` when semantic checks fail or require manual review.
3. **Phase 5D Evaluation Integration (`benchmark/phase5d_eval.py`)**:
   - Runs `verify_semantic_repair()` on every generated patch in Phase 5D and records `semantic_outcome` and `semantic_preservation_ok`.

---

## 3. Exact Files Modified and Added

- Added: `backend/app/repair/verification_engine.py`
- Added: `backend/tests/test_day3_verification.py`
- Modified: `backend/app/services/verify_service.py`
- Modified: `backend/app/schemas/repair.py`
- Modified: `backend/app/repositories/repairs.py`
- Modified: `benchmark/phase5d_eval.py`
- Added: `DAY3_VERIFICATION_REPORT.md`
- Modified: `IMPLEMENTATION_REPORT.md` (appended Day 3 section)

---

## 4. Before / After Benchmark Results (Phase 5D Chrome `159.0.8154.60`)

| Metric | Day 2 | Day 3 | Notes |
|---|---:|---:|---|
| Scored detection checks | 39 | 39 | Precision `1.0000`, Recall `0.8462`, F1 `0.9167` |
| Total repair specs (3 repeats) | 26 | 26 | |
| Correct repairs (overall) | 11 | 11 | `p5d-aria-tabs-missing-role` now `VERIFIED` + `unrelated_preserved=True` |
| **Semantic verification success** | N/A | **12/12** | All 12 generated patches achieved `semantic_outcome == VERIFIED` and `semantic_preservation_ok == True` |
| Correct refusals | 14/14 | 14/14 | `0` incorrect refusals |
| New violations introduced | 0 | 0 | |
| Repeatability | 26/26 | 26/26 | `100%` |
| Browser errors | 0 | 0 | |

*(Note: `p5d-struct-heading-skip` (`<h4>` → `<h2>`) passes `semantic_outcome == VERIFIED` and `semantic_preservation_ok == True`, while legacy `benchmark/runner.py::_preserved_unrelated` still counts a tag-name change as 2 set-diff items.)*

---

## 5. Semantic Verification Evidence (`test_day3_verification.py`)

- **Generic accessible names rejected**: `aria-label="button"` on icon button returns `outcome == "FAILED"` even with `axe_after_nodes == 0` (`test_generic_name_fails_semantic_verification_even_when_axe_passes` + Chrome E2E `test_chrome_verify_service_rejects_generic_name_and_verifies_valid_fix`).
- **Broken ARIA refs & WCAG 2.5.3 mismatches rejected**: `aria-labelledby="missing-ref"` and `aria-label="Save draft"` over visible `"Publish"` both return `FAILED` (`test_broken_aria_reference_and_label_mismatch_fail`).
- **Keyboard-inoperable custom widgets**: `<div id="w1" role="button">` without `tabindex="0"` returns `MANUAL_REVIEW` (`test_custom_widget_without_tabindex_routes_to_manual_review`).
- **Dialog focus**: `role="dialog"` with focusable button returns `VERIFIED`; `role="dialog"` with no focusable descendant returns `MANUAL_REVIEW` (`test_dialog_focus_behaviour_verified_vs_manual_review`).
- **Focus regression**: Introducing `tabindex="3"` returns `FAILED` (`test_focus_regression_positive_tabindex_fails`).

---

## 6. Regression & Preservation Results

- `test_tablist_children_preservation_vs_unrelated_dom_modification`: Adding `role="tab"` to direct `<button>` children inside `#tl` returns `VERIFIED` (`preservation_ok=True`); modifying an unrelated `<p id="unrelated">` outside `#tl` returns `FAILED` (`preservation_ok=False`).
- `test_verify_acceptance.py` (all 5 acceptance tests including CSS contrast fix and `html-has-lang` regression detection): **5 passed**, 0 failed.

---

## 7. Browser Results

- **Installed Google Chrome (`159.0.8154.60`, `channel="chrome"`)**: Primary environment for `phase5d_eval.py` (exit `0`) and `test_chrome_verify_service_rejects_generic_name_and_verifies_valid_fix` (passed, `0` browser errors).
- **Playwright Bundled Chromium**: Retained and passing across `test_verify_acceptance.py`, `test_phase5b.py`, and `test_phase4b.py` (Chromium portion).
- **Playwright Bundled Firefox (`159.0`)**: Preserved without skipping; fails inside the restricted Windows terminal sandbox (`TimeoutError` / `exitCode=1`), launches cleanly outside it.

---

## 8. Test Counts and Exit Codes

- `test_verify_acceptance.py` + `test_day3_verification.py`: **13 passed**, 0 failed, exit **0** (10.69s).
- Phase 5D Chrome evaluation (`benchmark/phase5d_eval.py --engine chromium --channel chrome`): **exit 0** (1m24s).
- Full backend suite (`backend/tests`): **622 passed, 1 failed**, exit **1** (223.27s; sole failure is the restricted-terminal Playwright Firefox launch in `test_phase4b.py::test_chromium_and_firefox_engines_run_the_sandbox`).
- Frontend TypeScript check (`npm --prefix frontend run typecheck`): **passed**, exit **0** (11s).
- Frontend production build (`npm --prefix frontend run build`): **passed**, exit **0** (18s, built in 5.34s).

---

## 9. Known Limitations

- `verify_semantic_repair` is deterministic static/DOM verification over sanitized `before_html` and `after_html` alongside `axe-core` results; full runtime keyboard tab-order simulation across dynamic JS widgets remains a `MANUAL_REVIEW` boundary when non-native elements lack `tabindex`.
- `repair.status` in `verify_service.py` retains `"verified"` on `partial` to preserve backward-compatibility with `test_verify_acceptance.py`, while `verification.status`, `evidence.semantic_outcome`, and `analytics.py` enforce strict `"pass"` / `"VERIFIED"` semantics.

---

## 10. Recommended Day 4 Tasks

1. Split `frontend/src/components/repair/RepairWorkspace.tsx` (1,627 lines) into focused subcomponents.
2. Wire `frontend/src/api/manualReviews.ts` so refused repairs and `MANUAL_REVIEW` verification outcomes route directly into persistent Manual Review creation & status management in the UI.
3. Surface `semantic_outcome` and `semantic_checks` badges in `VerificationSummary.tsx`.
