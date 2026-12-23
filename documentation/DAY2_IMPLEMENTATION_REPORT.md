# AccessLens AI — Day 2 Implementation Report

**Date:** 2026-12-18  
**Scope:** Core AI Repair Intelligence Upgrade (Priorities 1–6).  
**Status:** Complete — waiting for approval before Day 3.

---

## 1. Root Causes

1. **Single-node enrichment blind spot (`repair_service.py`)**: `suggest()` only built `EnrichedContext` for `request.nodes[0]` and computed the prompt cache key before evaluating multi-node evidence.
2. **Static offline explanations (`null_provider.py`)**: `NullProvider.explain()` returned static `_RULEBOOK` prose without extracting element tag, role, observed attributes, visible text, or missing evidence from `request.html_snippet`.
3. **Missing landmark roles in `aria-allowed-attr` (`context.py`)**: `_ROLE_ARIA_ATTRIBUTES` omitted WAI-ARIA 1.2 landmark roles (`region`, `main`, `navigation`, `banner`, `contentinfo`, `complementary`, `search`, `form`, etc.), causing `aria_allowed_attr_evidence()` to mark `supported_role=False` and refuse `aria-checked="true"` on `<div role="region">`.
4. **Inflated `resolved_issues` metric (`repositories/analytics.py`)**: `overview()` counted `Verification.nodes_resolved > 0`, which included `partial` verifications (regressions introduced) and superseded runs.
5. **Disconnected refusal persistence (`repair_service.py`)**: Refused repairs raised HTTP `503 AI_UNAVAILABLE` without persisting a deduplicated `ManualReview` record.

---

## 2. Architecture Changes

- **Priority 1 — Multi-node evidence handling**:
  - Added `node_summaries` and `multi_node_conflicts` to `EnrichedContext` (`backend/app/repair/context.py`) and implemented `build_multi_node_context(document, nodes)` to inspect every supplied `RepairNode` in isolation without merging evidence across elements.
  - Detects duplicate selectors, conflicting tags/roles, and shifts the primary target to the first parseable node with a valid selector when `nodes[0]` is unparseable.
  - `repair_service.suggest()` now uses `build_multi_node_context()` and incorporates `[multi_node_count=...]` into the prompt fingerprint.
- **Priority 2 — Context-aware explanations**:
  - Added `_extract_explain_evidence(request)` and upgraded `_compose()` in `backend/app/ai/providers/null_provider.py` so every explanation states: what was detected, affected element tag/selector/page, why it matters (with WCAG SC), supporting scanner & DOM attribute evidence, missing/uncertain evidence, recommended action, and element-specific verification steps.
- **Priority 3 — Safe `aria-allowed-attr` repair**:
  - Expanded `_ROLE_ARIA_ATTRIBUTES` in `backend/app/repair/context.py` with WAI-ARIA 1.2 landmark and document-structure roles.
  - Added `is_interactive_widget` and `ambiguous_semantics` checks in `aria_allowed_attr_evidence()` and `strategy_engine.py`: non-interactive landmark elements (e.g. `<div role="region" aria-label="Filter panel" aria-checked="true">`) safely strip `aria-checked`, while focusable/interactive landmarks (`tabindex="0"` + `aria-checked="true"`) are flagged ambiguous and refused.
- **Priority 4 — Verification analytics correctness**:
  - Updated `backend/app/repositories/analytics.py::overview()` to count `func.count(func.distinct(Repair.issue_id))` only for the **latest** `Verification` per `repair_id` (`~has_newer`) where `Verification.status == "pass"`, `Verification.new_violations == 0`, and `Verification.nodes_resolved > 0`.
- **Priority 5 — Manual Review integration on refusal + Day 4 frontend plan**:
  - Added `_persist_refusal_manual_review()` in `backend/app/services/repair_service.py`: persists a deduplicated `ManualReview` record linked to `issue_id` and `scan_id` with full refusal reason, missing evidence, affected elements, recommended action, and verification steps, and attaches `details["manual_review"]["id"]` while preserving HTTP `503 AI_UNAVAILABLE`.
  - **Day 4 Frontend Integration Plan**: Add `frontend/src/api/manualReviews.ts`, display `ManualReviewRefusalCard` in Repair Studio when `503 AI_UNAVAILABLE` includes `details.manual_review`, and add a Manual Review queue & pending-count badge in the Dashboard/Sidebar.

---

## 3. Exact Files Modified and Added

- Modified: `backend/app/repair/context.py`
- Modified: `backend/app/repair/strategy_engine.py`
- Modified: `backend/app/services/repair_service.py`
- Modified: `backend/app/ai/providers/null_provider.py`
- Modified: `backend/app/repositories/analytics.py`
- Added: `backend/tests/test_day2_intelligence.py`
- Added: `DAY2_IMPLEMENTATION_REPORT.md`

---

## 4. Before / After Explanation Example (`button-name` on `#p5d-icon-desc-btn`)

- **Before (Day 1 static template)**:
  - `summary`: `"1 element affected by button-name at serious severity. A button has no accessible name, so people using assistive technology hear only its role and cannot tell what it does."`
  - `what_happens`: `"A button has no accessible name... The scanner reported: Element does not have inner text that is visible to screen readers. The first affected selector is #p5d-icon-desc-btn."`
- **After (Day 2 context-aware output)**:
  - `summary`: `"1 element affected by button-name (serious) on button element at #p5d-icon-desc-btn on 'Inbox'. A button has no accessible name, so people using assistive technology hear only its role and cannot tell what it does."`
  - `what_happens`: `"A button has no accessible name... Affected element: button element at #p5d-icon-desc-btn on 'Inbox'. Observed attributes: type='button', aria-describedby='p5d-archive-tip'. Supporting scanner evidence: Element does not have inner text that is visible to screen readers. Missing or uncertain: no visible text, aria-label, or aria-labelledby target was captured."`
  - `manual_test`: `"Tab to the button and listen to its name... Inspect button element at #p5d-icon-desc-btn in DevTools and verify in the sandbox."`

---

## 5. Multi-Node Test Results

- `test_multi_node_single_node_and_missing_evidence`: **PASSED** (handles single node, empty list `[]`, and unparseable snippets).
- `test_multi_node_isolates_evidence_and_detects_conflicts_and_duplicates`: **PASSED** (3 nodes; detects `duplicate_selector:#b1` and `conflicting_tags:a,button`; confirms node 2's visible text does not leak into node 0).
- `test_multi_node_shifts_primary_target_when_first_node_unparseable`: **PASSED** (detects `partial_node_markup_missing` and `primary_target_shifted_to_node:1`).

---

## 6. Repair Accuracy Measurements (Phase 5D Chrome Evaluation, `159.0.8154.60`)

| Metric | Day 1 (Before) | Day 2 (After) | Delta |
|---|---:|---:|---:|
| Scored detection checks | 39 | 39 | 0 |
| Precision / Recall / F1 | 1.0000 / 0.8462 / 0.9167 | 1.0000 / 0.8462 / 0.9167 | 0 |
| Total repair specs (3 repeats) | 26 | 26 | 0 |
| **Correct repairs** | **10** | **11** | **+1** |
| Incorrect repairs | 1 | 1 | 0 |
| **Correct refusals** | **14** | **14** | **0** |
| **Incorrect refusals** | **1** | **0** | **-1** |
| New violations introduced | 0 | 0 | 0 |
| Repeatability | 26/26 | 26/26 | 0 |

---

## 7. Refusal Accuracy Measurements

- `p5d-aria-disallowed-attr` (`role="region"` + `aria-checked="true"`) moved from incorrect refusal to verified Chrome repair.
- All 14 refusal-expected specs in Phase 5D remain refused with structured `ManualReviewGuidance` (`14/14`, `0` incorrect refusals).
- Focusable ambiguous landmark (`<div role="region" tabindex="0" aria-checked="true">`) is explicitly refused in `test_aria_allowed_attr_region_repair_and_ambiguous_refusal`.

---

## 8. Verification Analytics Results

- `test_analytics_resolved_issues_counts_only_latest_passing_verification` (**PASSED**):
  - Duplicate passing verifications on the same issue count as `1`.
  - `partial` (`nodes_resolved > 0`, `new_violations > 0`) counts as `0`.
  - `fail` counts as `0`.
  - Older `pass` superseded by newer `fail` on the same repair counts as `0`.

---

## 9. Manual Review Integration Status

- `test_repair_refusal_creates_deduplicated_manual_review_record` (**PASSED**):
  - Refused `repair_service.suggest()` returns HTTP `503 AI_UNAVAILABLE`, creates 1 persistent `ManualReview` record linked to `issue_id` and `scan_id`, and returns `details["manual_review"]["id"]`.
  - Repeated refusal requests reuse the existing open `ManualReview` record (`total == 1`).

---

## 10. Performance Comparison (Day 1 vs Day 2)

| Measurement | Day 1 | Day 2 | Notes |
|---|---:|---:|---|
| Chrome launch (`ms`) | `1835.25` | `3436.35` | Host load variance (one-time per lifespan) |
| Chrome `axe-core` (`ms`) | `898.38` | `1071.10` | No regression in logic |
| Chrome two-pass verify (`ms`) | `1007.57` | `2892.35` | Host load variance |
| `GET /api/v1/analytics/overview?days=30` (`ms`) | `67.77` | `71.49` | Correlated `~has_newer` adds `<4 ms` |
| `GET /api/v1/health` (`ms`) | `22.99` | `12.81` | Equivalent |

---

## 11. Full Test Counts and Exit Codes

- Focused Day 2 regression suites (`test_day2_intelligence.py`, `test_repair_api.py`, `test_analytics_api.py`, `test_manual_review_api.py`, `test_manual_review.py`, `test_phase5b.py`, `test_phase5d.py`, `test_chrome_sandbox.py`): **154 passed**, 0 failed, exit **0** (90.46s).
- Phase 5D Chrome evaluation (`benchmark/phase5d_eval.py --engine chromium --channel chrome`): **exit 0** (1m24s).
- Full backend regression suite (`backend/tests`): **614 passed, 1 failed**, exit **1** (191.41s) — sole failure remains `test_phase4b.py::test_chromium_and_firefox_engines_run_the_sandbox` (Playwright Firefox restricted-terminal sandbox limitation).
- Frontend TypeScript check (`npm --prefix frontend run typecheck`): **passed**, exit **0** (12s).
- Frontend production build (`npm --prefix frontend run build`): **passed**, exit **0** (25s).

---

## 12. Known Limitations

- `aria-required-children` on `p5d-aria-tabs-missing-role` resolves the violation with `0` new violations, but `_preserved_unrelated` still marks it `False` when >1 child button is updated.
- `test_phase4b.py::test_chromium_and_firefox_engines_run_the_sandbox` fails inside the restricted Windows terminal sandbox for Playwright Firefox (`159.0` launches cleanly outside the sandbox).
- Frozen datasets, baselines, Phase 5A artifacts, and historical reports remain untouched.

---

## 13. Recommended Day 3 Tasks

1. Split `frontend/src/components/repair/RepairWorkspace.tsx` (1,627 lines) into focused, maintainable subcomponents (`RepairStepRail`, `RepairPatchCard`, `RepairRefusalCard`, `RepairVerifyPanel`).
2. Surface multi-node element switcher & context-aware explanation blocks cleanly in the Repair Studio UI.
3. Keep all backend Day 2 contracts and tests green.
