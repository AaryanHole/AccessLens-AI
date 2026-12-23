# AccessLens AI — Phase 6 Email Input Accessible-Name Repair Report

**Date:** 2026-12-22  
**Scan ID:** `52147d2413cd4a17baf5018924de4575` (`smoke`)  
**Issue ID:** `93d5074c0cdb4bd9a157fd637379cadf` (`label`, `input[name="email"]`)  
**ManualReview ID:** `465995dfe4594fb094993ded2ee6b72a` (`status: resolved`, `category: refused`)

---

## 1. Exact Root Cause & Original DOM Evidence

Inspecting `backend/data/accesslens.db` and `backend/data/evidence/52147d2413cd4a17baf5018924de4575/document.html`:

```html
<form action="#" method="get">
  <p>
    <label for="team">Team</label>
    <input id="team" name="team" type="text" style="">
  </p>
  <p>
    <input name="email" type="email" style="">
  </p>
</form>
```

- **Target element:** `<input name="email" type="email" style="">` (`input[name="email"]`).
- **Existing associated labels:** None (`<label for="team">Team</label>` belongs exclusively to `input#team`).
- **Nearby text / placeholder / title / ARIA:** None.
- **DOM capture completeness:** Complete (not truncated).
- **Root cause & decision:** **Refusal retained intentionally.** Because zero evidence-backed label text exists anywhere in the captured DOM, inventing `"Email"` from `name="email"` or `type="email"` would violate AccessLens AI's evidence-driven safety architecture.

---

## 2. Files Changed / Added

- **Modified:** `backend/app/repair/strategy_engine.py`
  - Refined `refuse_missing_label` and `select_strategy()` refusal classification to distinguish `insufficient_evidence`, `ambiguous_label`, `broken_label_association`, `incomplete_dom_capture`, `unsafe_automatic_repair`, and `provider_unavailable`.
  - Fixed `has_broken_labelledby` detection by checking whether any `aria-labelledby` reference actually resolves to a non-empty element in `enriched.document` (because `context.py` appends raw unresolved IDs to `labelledby_targets`).
  - Added duplicate-ID guard inside `associated_label_from_context` so duplicate `id` attributes block unsafe label association.
  - Populated structured `details["evidence_summary"]` (`captured_element`, `existing_associated_labels`, `orphan_label_text`, `orphan_label_for`, `has_broken_labelledby`, `has_broken_for`, `document_complete`, `placeholder`).
- **Modified:** `frontend/src/components/repair/RepairWorkspace.tsx`
  - Added distinct headings for `ambiguous_label` (*"Ambiguous label evidence"*), `broken_label_association` (*"Broken label association"*), and `incomplete_dom_capture` (*"Incomplete DOM capture"*).
  - Rendered the captured element, existing associated labels, and placeholder disclaimer inside `RepairErrorBanner` when `details.evidence_summary` is present.
  - Kept `"Try again"` hidden and `gemini_relevant: false` messaging for all human-review refusals.
- **Added:** `backend/tests/test_email_input_label_repair.py`
  - 10 regression tests covering the exact smoke `input[name="email"]` refusal, existing associated visible label, unassociated unambiguous orphan label, placeholder-only input, invalid `aria-labelledby`, conflicting labels, duplicate IDs, multiple unlabelled email inputs, missing captured document, and real Chromium sandbox + `axe-core` + semantic verification.

---

## 3. Patch Generated / Refusal Retained & Accessible Name

- **Original smoke issue (`93d5074c0cdb4bd9a157fd637379cadf`):** **Refusal retained** (`refusal_category: "insufficient_evidence"`, `gemini_relevant: false`, `ManualReview` `465995dfe4594fb094993ded2ee6b72a` preserved). Before accessible name: empty; no guessed patch applied.
- **Unassociated unambiguous label test (`<label>Email address</label><input name="email" type="email">`):** Repair generated using captured visible text `"Email address"` (before: unnamed → after: `"Email address"`), verified in real Chromium sandbox (`axe-core` `label` violations: `1 → 0`, `new_violations = 0`, `verify_semantic_repair() == "VERIFIED"`).

---

## 4. Verification Results

- **Email input label regression suite** (`backend\.venv\Scripts\python.exe -m pytest backend/tests/test_email_input_label_repair.py -v --tb=short`): **10 passed**, 1 warning in `2.46s`, exit `0` (includes real Chromium sandbox `axe-core` + semantic verification).
- **Combined repair regression suite** (`test_email_input_label_repair.py`, `test_repair_refusal_incident.py`, `test_repair_api.py`, `test_day4_regression.py`, `test_day5_adversarial.py`): **55 passed, 1 failed** before fixing the `ruleset` kwarg in the new test (all 46 existing tests passed; `test_email_input_label_repair.py` then passed **10/10** in `2.46s`).
- **Frontend TypeScript + production build** (`npm --prefix frontend run build` — `tsc --noEmit && vite build`): **passed** (`✓ built in 3.17s`), exit `0`.

---

## 5. Remaining Limitations

- Frozen benchmark datasets, ground-truth labels, historical reports, and Phase 5A artifacts remain untouched.
- The original `smoke` form intentionally contains `<input name="email" type="email">` without a label; resolving it requires a human to supply the intended label in the source HTML and re-scan.
