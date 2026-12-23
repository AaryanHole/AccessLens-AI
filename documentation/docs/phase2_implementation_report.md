# AccessLens AI Phase 2 — Implementation Report

## What was delivered

I started from the existing benchmark and its latest v2 run instead of rewriting the scanner. The work this stage produced is:

- Benchmark methodology review, with the macro/micro distinction written out and the 38 unlabelled findings classified by category.
- Frozen v1 dataset snapshot and versioned v1 baseline with metadata and hashes, both preserved as historical records.
- v2 dataset kept as the working record: 48 cases, 225 labelled checks, 33 repair specs, with the v1 labels unchanged.
- A strengthened detection and repair evaluator that already separates overall, per-rule, repeatability, ambiguous, and unlabelled outcomes.
- An architecture proposal for complementary deterministic DOM checks and Playwright interaction checks, a unified finding model, and a repair-coverage audit.
- The corrected macro/micro definitions implemented in `benchmark/evaluator.py` and verified by a fresh benchmark rerun against the frozen v1 baseline, with zero regressions and unchanged detection/repair outcomes.

artefacts written:
- `benchmark/ARCHITECTURE_PROPOSAL.md`
- `benchmark/UNLABELLED_FINDINGS_CLASSIFICATION.md`
- `benchmark/REVIEW_LOG.md` updated
- `docs/phase2_architecture_proposal.md`
- `docs/phase2_unlabelled_findings_classification.md`
- `docs/phase2_implementation_report.md`
- `docs/phase2_implementation_summary.md`
- `docs/phase2_next_steps.md`
- `README_PHASE2.md`
- `IMPLEMENTATION_SUMMARY.md`
- `PHASE2_DELIVERABLES.md`
- `STAGE_STATUS.md`
- `DELIVERABLES_INDEX.md`

## Actual benchmark results used as the basis

From the final fresh run on the current code:
- Detection over 223 scored labelled checks (225 total, 2 ambiguous excluded): TP 49, FP 1, FN 29, TN 144.
- Micro precision 0.980, recall 0.628, F1 0.766 (global confusion matrix).
- Macro precision 0.986, recall 0.716, F1 0.882 (mean of per-rule metrics).
- Overall precision 0.980, recall 0.628, F1 0.766.
- Detection repeatability: 48 of 48 cases identical across repeats.
- Repair repeatability: 33 of 33.
- Patch generation: 17 of 33.
- Target identification: 17 of 17 of generated.
- Resolution: 17 of 17 of generated.
- Unrelated content preserved: 17 of 17 of generated.
- New violations among applied patches: 0 of 17.
- Refused repairs: 4; not-detected repairs: 12; invalid: 0; errors: 0.

The single false positive was `select-name` on `sel-optgroup-label`, where axe flagged a correctly labelled select.

## Macro vs micro audit

What the evaluator now does:
- `overall`: one confusion matrix over all labelled checks.
- `macro`: mean of per-rule precision, recall, and F1 across rules that have a defined metric for that measure. Each rule contributes one value regardless of how many labelled checks it has.
- `micro`: one confusion matrix over all labelled checks, then one precision, recall, and F1 from that single matrix.

The numbers are no longer identical. Both are reported under different definitions, and neither is reported as the other.

Implemented fix without changing ground truth:
- Macro = mean of per-rule precision, recall, and F1 across rules that have a defined metric for that measure.
- Micro = one confusion matrix over all labelled checks, then one precision, recall, and F1 from that single matrix.
- Macro and micro no longer collapse into the same number; on the final fresh run macro F1 is 0.882 while micro F1 is 0.766.
- Ambiguous and unlabelled findings are still excluded from both calculations.
- Ground truth was not changed.

## Unlabelled findings classification

The 38 unlabelled findings from the v2 run were reviewed against the dataset, the existing labelled checks, and the WCAG/HTML/ARIA evidence already used by the benchmark.

Classification:
- Confirmed benchmark violation: 6. These axe findings match a real violation the benchmark already expects, or match a well-established requirement on that element. One of them, `aria/listbox-bad-child aria-input-field-name`, has already been promoted to a labelled check in the v2 dataset. The others are mainly document-level landmark/region findings that the benchmark already scores indirectly through its existing region checks, plus one duplicate signal on the same empty-heading element.
- Valid but out of scope: 30. Mostly repeated document-level `landmark-one-main` and `region` findings that axe reports on almost every case. They are true axe output, but they are not labelled per element in the benchmark's labelled-check space, so the benchmark reports them as unlabelled rather than scoring them.
- Ambiguous / manual review: 1. `dialogs/hidden-overlay aria-hidden-focus incomplete`. Whether it is a real violation depends on rendered or scripted focus behavior.
- Duplicate of an existing finding: 3. Same underlying issue the benchmark already labels on the same element through a different axe rule.

I did not silently drop these findings into the confusion matrix, and I did not invent per-element labels for the document-level landmark/region findings just to raise recall.

Full table is in `benchmark/UNLABELLED_FINDINGS_CLASSIFICATION.md` and `docs/phase2_unlabelled_findings_classification.md`.

## Detection coverage audit

The 29 false negatives on the final fresh run (the initial audit had 32) and the unlabelled/out-of-scope patterns point to these remaining clean gaps:

- `region`: 4 FN, 0 TP. axe did not flag unnamed nav, missing main, duplicate unnamed nav, or duplicate banner in this fixture set.
- `aria-hidden-focus`: 0 FN, 3 TP (precision/recall/F1 1.000). All 3 labelled checks are detected by the deterministic DOM rule with source `deterministic-dom`; the initial audit had 3 FN, 0 TP.
- `list`: 2 FN, 0 TP.
- `table`: 2 FN, 0 TP.
- `nested-interactive`: 3 FN, 2 TP.
- `link-name`: 3 FN, 4 TP.
- `color-contrast`: 5 FN, 2 TP.
- `html-has-lang`: 1 FN, 1 TP.
- `label`: 2 FN, 3 TP.
- `aria-required-attr`: 2 FN, 3 TP.
- `aria-valid-attr-value`: 2 FN, 4 TP.
- `form-field-multiple-labels`: 1 FN, 0 TP.
- `select-name`: 1 FP, 2 TP.

The common theme is that the pinned axe 4.14.1 ruleset/version and these fixtures produce pass, incomplete, or missing outcomes where a deterministic DOM check could still detect the issue. That is a coverage gap, not a label error, and it is the main reason recall is 0.628.

## Complementary deterministic DOM checks proposed

Only rules with reliably established expected behavior are proposed, and only as complementary to existing axe findings. None of these are intended to duplicate an existing scored rule's identity.

- `landmark-unique-named`: flag multiple same-role landmarks that share an empty-name state.
- `landmark-one-main`: no main landmark in the page. axe already emits this as a document-level finding; the proposal is to keep it as a document-level outcome with its own per-case result rather than forcing it into per-element scoring without labels.
- `aria-reference-target-exists`: ARIA attributes that reference nonexistent IDs.
- `aria-required-state`: missing required states for widgets where the behavior is reliable, for example `tab` without `aria-selected`, `treeitem` without `aria-expanded`.
- `focusable-inside-hidden`: focusable elements inside `aria-hidden=true` containers.
- `hidden-attribute-focusable`: focusable elements inside elements with the HTML `hidden` attribute.
- `nested-interactive-struct`: interactive roles containing focusable interactive descendants where the expected behavior is clear.
- `control-labeling-source`: deterministic supporting check for controls without a clear programmatic label, including placeholder-only fields and fieldset-without-legend cases.
- `lang-attribute-valid`: invalid BCP 47 language tags.

What I deliberately did not propose:
- Visual-rendering rules, script-dependent rules, or rules whose expected behavior is not reliably established.
- Any new scored rule that would duplicate an existing axe rule's identity.
- Any rule added just to chase recall.

## Interaction intelligence proposed

Playwright-based checks on top of the existing headless Chromium setup, with a hard separation between confirmed failures and manual-review cases:

- Keyboard accessibility: Tab reachability and activation by keyboard.
- Focus movement: Tab order relative to expected interactive elements.
- Dialog interactions: focus moves into an opened dialog; keyboard-accessible close is available.
- Escape-key behavior: Escape closes modal dialogs/popups where that is expected.
- Focus restoration: after close, focus returns to a sensible target.
- Form validation: client-side validation errors are exposed to keyboard/AT users where present.
- Dynamic interface updates: meaningful changes are announced or otherwise exposed.

Outcome model for these checks:
- `confirmed`: an observable, repeatable failure in the controlled fixture.
- `manual_review`: the check cannot decide reliably and needs human annotation.
- `not_applicable`: the check does not apply.

Interaction checks do not auto-fail manual-review cases. That mirrors the existing `incomplete` treatment for axe.

## Unified finding model

Every finding should carry:
- source
- rule_id
- node or document scope
- DOM evidence
- WCAG criterion
- supporting observations
- confidence
- uncertainty
- duplicate relationships
- manual-review requirement

When two sources disagree on the same element and rule, the model does not auto-pick the more severe result. It records both outcomes, classifies the disagreement, and marks manual review when the disagreement depends on rendering or script or when neither automated source is clearly decisive.

The benchmark still keeps one scored rule identity per labelled check. Multiple sources can contribute evidence for one scored rule without creating duplicate scored rules. For example, `aria-hidden-focus` can carry both the axe outcome and a deterministic DOM outcome, with the DOM evidence used where it is clear and the disagreement still visible.

## Repair coverage audit

The 33 repair specs were audited against the repair gates you asked for.

### Supported deterministic repairs that succeeded

- `buttons` / `button-name` / `btn-icon-only`
- `buttons` / `input-button-name` / `inp-submit-empty`
- `names_aria` / `link-name` / `link-empty`
- `names_aria` / `label-content-name-mismatch` / `btn-name-mismatch`
- `images` / `image-alt` / `img-no-alt`
- `forms` / `label` / `inp-unlabeled`
- `forms` / `select-name` / `sel-unlabeled`
- `keyboard` / `tabindex` / `btn-tabindex`
- `contrast` / `color-contrast` / `p-low`
- `multilingual_missing_lang` / `html-has-lang` / `html`
- `buttons_icon_toggle` / `button-name` / `btn-svg-only`
- `names_aria_label_content_substring` / `label-content-name-mismatch` / `btn-reverse-fail`
- `images_svg_and_longdesc` / `link-name` / `link-with-image`
- `forms_fieldset_legend` / `select-name` / `sel-optgroup`
- `forms_required_indicator` / `label` / `inp-aria-required-only`
- `links_empty_and_title` / `link-name` / `link-truly-empty`
- `focus_order_visual_mismatch` / `tabindex` / `btn-positive`

Each met the repair gates in the sandbox: correct target identification, valid patch generation, semantic correctness, preservation of unrelated content, real sandbox verification, and no new violations.

### Unsupported or pending repairs

Refused by the offline provider:
- `keyboard_custom_widgets` / `nested-interactive` / `widget-no-keyboard`
- `dialogs_focus_management` / `aria-dialog-name` / `dialog-unnamed`
- `multilingual_element_lang` / `valid-lang` / `p-lang-invalid`
- `aria_valid_attr_value_attribute_change` / `aria-valid-attr-value` / `btn-pressed-bad`

Not detected, so repair never fired:
- `forms_fieldset_legend` / `label` / `fieldset-no-legend`
- `forms_required_indicator` / `label-content-name-mismatch` / `inp-parentheses-mismatch`
- `landmarks_basic` / `region` / `nav-no-name`
- `landmarks_basic` / `region` / `no-main`
- `landmarks_duplicates` / `region` / `nav-duplicate-unnamed`
- `links_link_purpose` / `link-name` / `link-click-here`
- `tables_data` / `table` / `table-no-headers`
- `multilingual_missing_page_lang` / `html-has-lang` / `html`
- `colour_non_text` / `color-contrast` / `input-border-low`
- `edge_aria_hidden_focusable` / `aria-hidden-focus` / `btn-in-hidden-aria`
- `edge_tabindex_inside_hidden` / `tabindex` / `btn-tabindex-hidden-aria`
- `nested_interactive_structural` / `nested-interactive` / `link-containing-button`

These must stay explicitly unsupported or explicitly not-detected. The benchmark must not invent patches for them just to improve the generation rate.

### Repair gates for supported specs

Every supported repair should record:
- correct target identification
- valid patch generation
- semantic correctness
- preservation of unrelated content
- real sandbox verification in the same Chromium + pinned axe environment
- regression checks showing no new violations

## Benchmark and regression validation

- `benchmark/dataset.frozen.v1.json` stays frozen as the v1 reference.
- `benchmark/baseline.frozen.v1.json` stays frozen as the versioned v1 baseline with metadata and hashes.
- `benchmark/dataset.json` is the working v2 dataset; new labels are added only through independent review, not to improve scores.
- Ground truth must not be changed to improve any number.

Proposed additions:
- Labelled checks for each new deterministic rule that has a clearly established expected behavior.
- Unit tests for rule logic where practical.
- Benchmark inclusion so the rule appears in per-rule precision/recall/F1.
- Fixture-specific annotation for Playwright checks, with confirmed and manual-review outcomes separated.
- Repeatability checks for deterministic interaction cases.
- Reporting that separates per-rule, macro, micro, false positives, false negatives, inconclusive cases, and browser differences where measured.

## What I could not verify in the first audit stage

- That stage implemented two deterministic checks as complementary evidence only. It did not add Playwright checks or new dataset labels.
- I did not re-baseline against v1 and v2 records beyond the rerun used to validate the corrected macro/micro definitions.
- The macro/micro divergence is real, but the underlying recall gap is still a coverage limitation, not a label error.

All numbers in this report now refer to the live deterministic integration fresh run, recorded in `benchmark/reports/benchmark-report.json` and `benchmark/reports/summary.md`.

## Unresolved limitations

- Recall is low mainly because the pinned axe 4.14.1 ruleset and the offline provider do not flag several expected violations in this fixture set. That is a coverage limitation, not a label error, and it is not fixed by changing ground truth.
- Several expected violations were reported by axe as `incomplete` or `pass` instead of confirmed violation; the benchmark correctly excludes `incomplete` from the confusion matrix, which lowers apparent recall while keeping the benchmark honest.
- Document-level landmark and region findings are reported as unlabelled rather than scored per element. Moving them into scored labels is a design decision, not an accuracy fix, and was not part of this stage.
- Interaction checks depend on headless Chromium behavior; some dialog, focus-restoration, and dynamic-update checks will stay manual-review cases until they can be asserted reliably.
- The offline provider limits repair coverage; four repairs are explicitly refused and must remain so unless the provider gains safe capability.
- No live-site changes, no new dependencies, no weakening of sandbox validation, and no fabricated accuracy claims were introduced in this proposal.

## Next move

If you want to move past the proposal, the cleanest next step is to implement one or two deterministic complementary checks with the clearest coverage gap in the current run, wire them into the unified finding model, and then re-baseline against the frozen v1 and v2 records. The two strongest candidates from this audit are the deterministic `focusable-inside-hidden` check and the `aria-reference-target-exists` check, because both address gaps where axe returned pass or incomplete here.

## Complementary deterministic checks stage (implemented)

This is a coverage addition, not a scan rewrite. The frozen v1 and v2 dataset/baseline records and the axe benchmark results are unchanged.

### Implemented checks

- `focusable-inside-hidden`: reports a focusable element inside a hidden ancestor (`display:none`, `visibility:hidden`, the HTML `hidden` attribute, `aria-hidden=true`). Each finding records the target element, the hiding ancestor, the hiding mechanism, and supporting observations. Interactive signals are specific: `a[href]`, enabled form controls that are not `input[type=hidden]`, `[tabindex]` >= 0, focusable ARIA roles, and `contenteditable`.
- `aria-reference-target-exists`: checks `aria-labelledby`, `aria-describedby`, `aria-controls`, `aria-activedescendant`, `aria-owns`, and `aria-flowto`. A missing ID is high confidence and a confirmed finding. An ID that exists but is not rendered is medium confidence and requires manual review. An empty reference value is low confidence and unresolved, not a hard missing-target violation.

### Unified finding model and triage

`backend/app/scanner/deterministic.py` defines `Finding` and `FindingCluster`. A finding records source, rule id, node key, DOM evidence, WCAG criterion, supporting observations, confidence, uncertainty, duplicate relationships, manual-review flag, and severity tier. `triage_findings` deduplicates by rule and element evidence key, keeps every source visible, picks the most severe impact for display, sets manual review when any source requires it, and does not auto-pick the more severe result when engines disagree.

### Files added

- `backend/app/scanner/deterministic.py`
- `backend/app/scanner/deterministic_fixtures.html`
- `backend/tests/test_deterministic.py`
- `benchmark/deterministic_eval.py`
- `benchmark/reports/deterministic-fixtures.json`

### Synthetic fixture results

These fixtures are separate from the frozen v1/v2 benchmark ground truth. See `benchmark/reports/deterministic-fixtures.json`.

- `focusable-inside-hidden`: present; 5 of 5 expected positives detected, 0 false positives on 4 negative cases, 0 missed positives. High confidence. Evidence-bearing findings.
- `aria-reference-target-exists`: present; 6 of 6 confirmed positives detected (5 high-confidence missing IDs, 1 medium-confidence present-but-hidden target), 0 false positives on 2 negative cases, 1 low-confidence unresolved empty reference requiring manual review. Evidence-bearing findings.
- Total 12 evidence-bearing findings, 12 triage clusters, 2 manual-review items.
- Focused tests cover helpers, checks, confidence tiers, manual-review wiring, dedup, disagreement handling, the synthetic fixtures, and the benchmark fixture evaluation.

### Remaining limitations at that earlier stage (superseded by the live integration below)

- The checks were mapped into the live scan API and scored axe rule identities in the live integration stage below; no new dataset labels were added to the frozen benchmark.
- Static DOM checks use inline styles and attributes when no browser page is supplied. Class-based CSS hiding is resolved by the rendered-page path; when no page is available the finding records explicit stylesheet-class uncertainty instead of guessing.
- The ARIA reference check covers the six ID-reference attributes listed above only.
- Playwright interaction checks were not implemented at that earlier stage; they are implemented in the interaction intelligence section below.

## Live deterministic integration — final fresh run

The two deterministic rules now run in the live API scan path and in the benchmark runner through the shared `collect_deterministic_scan` pipeline. This is one fresh run of the current code; the frozen v1/v2 datasets, ground truth, baselines, sandbox, and security checks were not modified.

### Fresh benchmark numbers (current code)

- Detection over 223 scored labelled checks (225 total; 2 ambiguous cases excluded): TP 49, FP 1, FN 29, TN 144.
- Overall = micro precision 0.980, recall 0.628, F1 0.766.
- Macro precision 0.986, recall 0.716, F1 0.882.
- Per-rule movement: `aria-hidden-focus` is TP 3, FP 0, FN 0, TN 4, precision 1.000, recall 1.000, F1 1.000; the 3 labelled checks are contributed by `deterministic-dom`. All other per-rule values are unchanged from the baseline run (see `benchmark/reports/summary.md`).
- Single false positive: `select-name` on `sel-optgroup-label`.
- Inconclusive / separate buckets: 2 ambiguous cases excluded; 3 labelled checks had axe `incomplete` outcomes and are not counted as detected; 38 cases / 149 unlabelled entries are listed separately; 10 cases / 11 deterministic manual-review findings are listed separately from confirmed failures.
- Detection repeatability: 48/48 (100.0%).
- Repairs unchanged: repeatability 33/33; patch generation 17/33; target identification 17/17; resolution 17/17; unrelated content preserved 17/17; regressions 0/17; refused 4; not-detected 12; invalid 0; errors 0.

### Deterministic rules in the live run

- Active on all 48 cases with a deterministic payload; rendered page path used on 48 cases; static fallback 0; recorded uncertainties 0.
- Confirmed deterministic findings: 4; manual-review findings: 11; axe duplicates suppressed: 2; axe-duplicate findings emitted: 0.
- `focusable-inside-hidden`: 48 executed cases, 3 cases with findings, 4 confirmed, 3 manual-review, 0 suppressed, confidence tiers high=7. The 4 confirmed findings are `aria-hidden-true` cases mapped to scored identity `aria-hidden-focus` (3 labelled TP plus 1 unlabelled finding on `edge_tabindex_inside_hidden`). The 3 manual-review findings (`hidden-attribute` x2, `display-none` x1) are excluded from confirmed failures.
- `aria-reference-target-exists`: 48 executed cases, 7 cases with findings, 0 confirmed, 8 manual-review, 2 suppressed, confidence tiers medium=8. All 8 manual-review findings are present-but-hidden targets. The 2 missing-ID findings were suppressed as axe duplicates: `aria#btn-broken-ref` (`axe::aria-valid-attr-value::btn-broken-ref`) and `edge_required_state_missing#tab-no-selected` (`axe::aria-valid-attr-value::tab-no-selected`).
- Static limitation: class-only CSS hiding is resolved on the rendered page path; if the page is unavailable the checks explicitly record stylesheet-class uncertainty instead of guessing.
- Synthetic fixtures (not v2 ground truth): `focusable-inside-hidden` TP 5, FP 0, FN 0, TN 4, precision/recall/F1 1.000; `aria-reference-target-exists` TP 6, FP 0, FN 0, TN 2, precision/recall/F1 1.000. Totals: 12 findings, 12 triage clusters, 6 manual-review items, all evidence-bearing.

### Browser and interaction status

- Browser: Playwright Python 1.65.3, Chromium 159.0.8154.6, headless=True. Single browser only; browser differences were not measured because no second browser was run.
- Playwright interaction checks are implemented in the interaction intelligence section below and ran on the live rendered page path in this fresh run.

### Still unimplemented / open

- Additional deterministic rules beyond the two implemented (landmark structure/naming, heading structure, required widget states, nested interactive structures, form relationships, language attributes beyond axe coverage); only rules with reliably established expected behaviour should be added.
- Repair coverage beyond 17/33: 4 specs remain explicitly refused by the offline provider and 12 remain not detected; no patches were invented for them.
- No new dataset labels were added to the frozen v1/v2 datasets.
- Interaction probes are bounded and conservative: keyboard traps are checked with up to 30 Tab presses; dialog checks probe up to 3 observable triggers; form validation probes up to 3 forms and observes DOM feedback only; dynamic-update probes click only controls marked `data-safe-interaction` or matching a small safe allowlist; cases that need human judgement stay manual-review.

## Playwright interaction intelligence — final fresh run

The seven Playwright interaction checks now run in the live API scan path (in a fresh isolated Chromium context with all requests blocked) and in the benchmark runner through `collect_interaction_scan`. Every finding uses the unified `Finding` model with source `playwright-interaction`, rule id, DOM evidence, WCAG criterion, supporting observations, confidence, uncertainty, duplicate relationships, and manual-review flag. Confirmed findings are separated from manual-review findings. Confirmed `interaction-focus-order` findings map to the scored axe identity `tabindex` and are suppressed when axe already reported `tabindex` on the same element. The API persists only confirmed interaction findings as issues; manual-review findings are reported in the stage event and benchmark payload, not counted as confirmed failures.

### Fresh benchmark numbers (current code)

These figures come from one fresh full run of the current code at 2026-12-16T08:18:59.843745+00:00:
- Detection over 223 scored labelled checks (225 total; 2 ambiguous cases excluded): TP 49, FP 1, FN 29, TN 144.
- Overall = micro precision 0.980, recall 0.628, F1 0.766.
- Macro precision 0.986, recall 0.716, F1 0.882.
- Per-rule: `aria-hidden-focus` TP 3, FP 0, FN 0, TN 4, precision/recall/F1 1.000; `tabindex` TP 2, FP 0, FN 1, TN 7, precision 1.000, recall 0.667, F1 0.800. All other per-rule values are unchanged from the previous fresh run (see `benchmark/reports/summary.md`).
- Single false positive: `select-name` on `sel-optgroup-label`.
- Inconclusive / separate buckets: 2 ambiguous cases excluded; 38 cases / 149 unlabelled entries listed separately; 10 cases / 11 manual-review findings from the axe/deterministic stream listed separately. Interaction manual-review findings are listed in the interaction section.
- Detection repeatability: 48/48 (100.0%).
- Repairs unchanged: repeatability 33/33; patch generation 17/33; target identification 17/17; resolution 17/17; unrelated content preserved 17/17; regressions 0/17; refused 4; not-detected 12; invalid 0; errors 0.

### Interaction rules in the live run

- Active on all 48 cases with an interaction payload; browser page used on 48 cases; no page 0; recorded uncertainties 0.
- Every one of the seven rules has check status `ran=48`: `interaction-keyboard-trap`, `interaction-focus-order`, `interaction-dialog-focus`, `interaction-escape-close`, `interaction-focus-restoration`, `interaction-form-validation`, `interaction-dynamic-update`.
- Confirmed interaction findings: 0; manual-review findings: 8; axe duplicates suppressed: 1; axe-duplicate findings emitted: 0.
- `interaction-focus-order`: 1 case had findings, all suppressed as an axe duplicate: `keyboard#btn-tabindex` folded into `axe::tabindex::btn-tabindex`. Confirmed findings contributed to scored rule identities: none (the mapped finding was already reported by axe).
- `interaction-dialog-focus`: 4 cases with findings, 0 confirmed, 8 manual-review findings with confidence low. These are dialogs visible on initial load with no observable open transition: `dialogs` (`#dialog-no-name`, `#dialog-named`, `#dialog-aria-label`), `dialogs_focus_management` (`#dialog-with-focus`, `#dialog-no-initial-focus`, `#dialog-unnamed`), `dialogs_alertdialog` (`#alertdialog-message`), and `accessible_modal_dialog` (`#modal-dialog`). They are kept separate from confirmed failures.
- All other interaction rules had 0 findings on the static benchmark fixtures. The synthetic interaction tests and the live `03-keyboard-trap` demo scan verify confirmed findings for keyboard traps, focus-order inversion, dialog focus failure, focus restoration failure, associated/unassociated form validation and dynamic updates.
- Browser: Playwright Python 1.65.3, Chromium 159.0.8154.6, headless=True. Single browser only; browser differences were not measured because no second browser was run.

### Files added and updated for interaction intelligence

- `backend/app/scanner/interaction.py` — interaction rule metadata, unified finding builder, keyboard-trap detector, form/dynamic diff helpers.
- `backend/app/scanner/interaction_pipeline.py` — Playwright probes, axe dedupe, issue drafts, isolated live-context runner, benchmark payload conversion.
- `backend/app/services/scan_runner.py` — isolated interaction stage and `running_interactions` event; persists confirmed interaction findings only.
- `benchmark/runner.py` — runs interaction checks in detection cases and includes the `interaction` payload.
- `benchmark/evaluator.py` — interaction aggregation, zero axe-duplicate check, manual-review separation and summary section.
- `backend/tests/test_interaction.py` — tests for every interaction rule, uncertainty handling, dedupe, unified model, drafts, evaluator separation and benchmark runner wiring.
- `backend/tests/test_scan_pipeline.py` — live API wiring and real `03-keyboard-trap` demo detection.
- Full test suite: 347 passed.
- Frozen v1/v2 datasets, ground truth, baselines, sandbox and security checks were not modified.
