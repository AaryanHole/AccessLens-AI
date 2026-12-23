# AccessLens AI Phase 2 — Next Steps

> Status note: steps 1-4 (corrected macro/micro evaluator, unified finding model, the two deterministic checks wired into live scans, and the seven Playwright interaction checks wired into live scans and the benchmark runner) are implemented and verified by the fresh run at 2026-12-16T08:18:59.843745+00:00. Step 4 now also includes Phase 2B interaction improvements and the three visual-focus experiment rules. Remaining step 5 repair-coverage work, additional deterministic rules, and expanded interaction coverage are still open. Current figures are in `IMPLEMENTATION_REPORT.md`; the fresh interaction results are active on all 48 cases with 0 confirmed findings, 8 manual-review findings, 1 axe duplicate suppressed and 0 axe-duplicate findings emitted; full test suite 356 passed.

## Immediate next steps

1. Adopt the corrected macro definition in `benchmark/evaluator.py` without changing ground truth.
   - Macro = mean of per-rule precision, recall, and F1 over rules that have a defined metric.
   - Micro = global confusion-matrix aggregate over all labelled checks.
   - Report both under different definitions in JSON and summary.
   - Keep ambiguous and unlabelled findings out of both.

2. Add the unified finding model skeleton.
   - One shared finding record with source, rule_id, node, DOM evidence, WCAG criterion, supporting observations, confidence, uncertainty, duplicate relationships, manual-review flag.
   - A reconciliation layer that records disagreements without auto-picking the more severe result.

3. Implement one or two deterministic complementary checks.
   - Strongest candidates from this audit: `focusable-inside-hidden` and `aria-reference-target-exists`.
   - These address gaps where axe returned pass or incomplete in the current run.
   - Add labelled checks only where the expected behavior is reliably established.

4. Add Playwright interaction checks with confirmed/manual-review separation.
   - Implemented: `interaction-keyboard-trap`, `interaction-focus-order`, `interaction-dialog-focus`, `interaction-escape-close`, `interaction-focus-restoration`, `interaction-form-validation`, `interaction-dynamic-update`.
   - Confirmed and manual-review findings are separated; confirmed findings flow through the unified `Finding` model and are deduplicated against axe.
   - Bounded probes and manual-review gaps remain documented in `IMPLEMENTATION_REPORT.md`.

5. Finish the repair audit as a per-spec gate checklist.
   - Mark each of the 33 specs as supported, pending provider capability, not detected, or unsupported.
   - Keep unsupported and not-detected specs explicit.

## Re-baseline plan

- Keep `benchmark/dataset.frozen.v1.json` and `benchmark/baseline.frozen.v1.json` frozen.
- Keep `benchmark/dataset.json` as the working v2 record.
- Re-run after the new checks are wired in, against the frozen v1 baseline.
- Report per-rule, macro, micro, FP, FN, inconclusive, and browser differences where measured.
- Do not change labels to make any number look better.

## Boundaries for this stage

- No live-site changes.
- No new dependencies unless a specific need is established.
- No weakening of sandbox validation.
- No fabricated accuracy claims.
- No invented patches for unsupported or not-detected repairs.
