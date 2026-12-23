# AccessLens independent accuracy benchmark

Generated: 2026-12-17T06:54:45.160989+00:00

- Axe version: 4.14.1 (vendored bundle)
- Browser: Playwright Python 1.65.3 (Chromium 159.0.8154.6, headless=True)
- Detection repeats per case: 2; repair repeats per case: 5
- Offline repair provider: null (mode: minimal)
- Ruleset tags: `wcag2a,wcag2aa,wcag21a,wcag21aa,best-practice`
- Ground truth source: hand-labelled WCAG 2.1 / HTML / ARIA expectations in `benchmark/dataset.json`; it is not derived from scanner output.
- Complementary deterministic checks: `focusable-inside-hidden` and `aria-reference-target-exists` run on the live rendered page path in this run.
- Playwright interaction checks: seven keyboard, focus, dialog, form and dynamic-update probes run on the live rendered page path in this run.

## Dataset composition

- Cases: 12
- Labelled checks: 94
- Repair specifications: 10
- Expected outcomes: violation=33, pass=59, ambiguous=2
- Categories: accessible-name=1, aria=1, buttons=1, colour-contrast=1, components=1, dialogs=1, forms=1, headings=1, images=1, keyboard=1, multilingual=2
- Case identifiers: `buttons`, `names_aria`, `images`, `forms`, `headings`, `keyboard`, `contrast`, `aria`, `dialogs`, `multilingual`, `multilingual_missing_lang`, `components`

| Rule | Labelled checks |
|---|---|
| `aria-allowed-attr` | 3 |
| `aria-allowed-role` | 1 |
| `aria-dialog-name` | 3 |
| `aria-hidden-focus` | 2 |
| `aria-required-attr` | 2 |
| `aria-required-children` | 4 |
| `aria-required-parent` | 4 |
| `aria-roles` | 1 |
| `aria-valid-attr` | 1 |
| `aria-valid-attr-value` | 5 |
| `button-name` | 10 |
| `color-contrast` | 5 |
| `empty-heading` | 5 |
| `form-field-multiple-labels` | 1 |
| `heading-order` | 8 |
| `html-has-lang` | 2 |
| `html-lang-valid` | 1 |
| `image-alt` | 5 |
| `input-button-name` | 3 |
| `label` | 6 |
| `label-content-name-mismatch` | 4 |
| `link-name` | 6 |
| `nested-interactive` | 1 |
| `page-has-heading-one` | 1 |
| `select-name` | 2 |
| `tabindex` | 4 |
| `valid-lang` | 4 |

## Detection accuracy

Counts are over labelled (rule, element) pairs. Ambiguous ground-truth cases are reported separately and excluded from the confusion matrix. Findings on elements without a label are listed as unlabelled and are not scored.

| Scope | TP | FP | FN | TN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Overall** | 29 | 0 | 4 | 59 | 1.000 | 0.879 | 0.935 |
| **Macro** (mean of per-rule metrics) | 29 | 0 | 4 | 59 | 1.000 | 0.893 | 0.983 |
| **Micro** (global confusion matrix) | 29 | 0 | 4 | 59 | 1.000 | 0.879 | 0.935 |
| `aria-allowed-attr` | 1 | 0 | 0 | 2 | 1.000 | 1.000 | 1.000 |
| `aria-allowed-role` | 1 | 0 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| `aria-dialog-name` | 1 | 0 | 0 | 2 | 1.000 | 1.000 | 1.000 |
| `aria-hidden-focus` | 1 | 0 | 0 | 1 | 1.000 | 1.000 | 1.000 |
| `aria-required-attr` | 1 | 0 | 0 | 1 | 1.000 | 1.000 | 1.000 |
| `aria-required-children` | 2 | 0 | 0 | 2 | 1.000 | 1.000 | 1.000 |
| `aria-required-parent` | 2 | 0 | 0 | 2 | 1.000 | 1.000 | 1.000 |
| `aria-roles` | 1 | 0 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| `aria-valid-attr` | 1 | 0 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| `aria-valid-attr-value` | 2 | 0 | 1 | 2 | 1.000 | 0.667 | 0.800 |
| `button-name` | 2 | 0 | 0 | 8 | 1.000 | 1.000 | 1.000 |
| `color-contrast` | 2 | 0 | 0 | 2 | 1.000 | 1.000 | 1.000 |
| `empty-heading` | 1 | 0 | 0 | 4 | 1.000 | 1.000 | 1.000 |
| `form-field-multiple-labels` | 0 | 0 | 1 | 0 | n/a | 0.000 | n/a |
| `heading-order` | 1 | 0 | 0 | 7 | 1.000 | 1.000 | 1.000 |
| `html-has-lang` | 1 | 0 | 0 | 1 | 1.000 | 1.000 | 1.000 |
| `html-lang-valid` | 0 | 0 | 0 | 1 | n/a | n/a | n/a |
| `image-alt` | 1 | 0 | 0 | 3 | 1.000 | 1.000 | 1.000 |
| `input-button-name` | 1 | 0 | 0 | 2 | 1.000 | 1.000 | 1.000 |
| `label` | 2 | 0 | 1 | 3 | 1.000 | 0.667 | 0.800 |
| `label-content-name-mismatch` | 1 | 0 | 0 | 3 | 1.000 | 1.000 | 1.000 |
| `link-name` | 1 | 0 | 0 | 5 | 1.000 | 1.000 | 1.000 |
| `nested-interactive` | 0 | 0 | 1 | 0 | n/a | 0.000 | n/a |
| `page-has-heading-one` | 0 | 0 | 0 | 1 | n/a | n/a | n/a |
| `select-name` | 1 | 0 | 0 | 1 | 1.000 | 1.000 | 1.000 |
| `tabindex` | 1 | 0 | 0 | 3 | 1.000 | 1.000 | 1.000 |
| `valid-lang` | 1 | 0 | 0 | 3 | 1.000 | 1.000 | 1.000 |

### Repeatability

- Identical findings across repeats: 12 of 12 cases (100.0%).

| Rule | Repeatable cases | Compared | Rate |
|---|---:|---:|---:|
| `aria-allowed-attr` | 2 | 2 | 100.0% |
| `aria-allowed-role` | 1 | 1 | 100.0% |
| `aria-dialog-name` | 1 | 1 | 100.0% |
| `aria-hidden-focus` | 1 | 1 | 100.0% |
| `aria-input-field-name` | 1 | 1 | 100.0% |
| `aria-reference-target-exists` | 1 | 1 | 100.0% |
| `aria-required-attr` | 1 | 1 | 100.0% |
| `aria-required-children` | 2 | 2 | 100.0% |
| `aria-required-parent` | 2 | 2 | 100.0% |
| `aria-roles` | 1 | 1 | 100.0% |
| `aria-valid-attr` | 1 | 1 | 100.0% |
| `aria-valid-attr-value` | 3 | 3 | 100.0% |
| `button-name` | 4 | 4 | 100.0% |
| `color-contrast` | 1 | 1 | 100.0% |
| `empty-heading` | 1 | 1 | 100.0% |
| `focusable-inside-hidden` | 1 | 1 | 100.0% |
| `form-field-multiple-labels` | 1 | 1 | 100.0% |
| `heading-order` | 2 | 2 | 100.0% |
| `html-has-lang` | 2 | 2 | 100.0% |
| `html-lang-valid` | 1 | 1 | 100.0% |
| `image-alt` | 1 | 1 | 100.0% |
| `input-button-name` | 1 | 1 | 100.0% |
| `label` | 1 | 1 | 100.0% |
| `label-content-name-mismatch` | 1 | 1 | 100.0% |
| `link-name` | 2 | 2 | 100.0% |
| `nested-interactive` | 1 | 1 | 100.0% |
| `page-has-heading-one` | 1 | 1 | 100.0% |
| `select-name` | 1 | 1 | 100.0% |
| `tabindex` | 2 | 2 | 100.0% |
| `valid-lang` | 2 | 2 | 100.0% |

## Complementary deterministic rules (live scan path)

These rules run on the rendered DOM in both the API scan path and this runner. Confirmed findings map to their equivalent scored axe rule identity where one exists (for example `focusable-inside-hidden` -> `aria-hidden-focus` and `aria-reference-target-exists` -> `aria-valid-attr-value`) and are emitted only when axe did not already report that rule on the same element. Confirmed findings with no mapped identity and all manual-review findings stay outside the scored confusion matrix; manual-review findings are kept separate from confirmed failures.

- Active on this run: yes (12 cases with a deterministic payload).
- Rendered page path used: 12 cases; static fallback: 0 cases.
- Confirmed deterministic findings: 1; manual-review findings: 3; axe duplicates suppressed: 1; axe-duplicate findings emitted: 0.
- Confirmed findings contributed to scored rule identities: `aria-hidden-focus`=1.

| Rule | Executed cases | Cases with findings | Confirmed findings | Manual-review findings | Axe duplicates suppressed | Confidence tiers |
|---|---:|---:|---:|---:|---:|---|
| `aria-reference-target-exists` | 12 | 1 | 0 | 2 | 1 | medium=2 |
| `focusable-inside-hidden` | 12 | 1 | 1 | 1 | 0 | high=2 |

### Deterministic findings folded into axe duplicates

| Case | Rule | Element | Duplicate of |
|---|---|---|---|
| `aria` | `aria-reference-target-exists` | `btn-broken-ref` | axe::aria-valid-attr-value::btn-broken-ref |

## Playwright interaction intelligence (live scan path)

These Playwright checks observe keyboard, focus, dialog, form and dynamic-update behaviour in Chromium. Confirmed findings use high confidence and are kept apart from manual-review findings. A confirmed `interaction-focus-order` finding maps to the scored axe identity `tabindex` and is suppressed when axe already reported `tabindex` on the same element. Manual-review interaction findings are never counted as confirmed failures. Only one browser (Chromium) was measured; no cross-browser comparison was made.

- Active on this run: yes (12 cases with an interaction payload).
- Browser page used: 12 cases; no page: 0 cases.
- Confirmed interaction findings: 0; manual-review findings: 3; axe duplicates suppressed: 1; axe-duplicate findings emitted: 0.

| Rule | Executed cases | Cases with findings | Confirmed findings | Manual-review findings | Axe duplicates suppressed | Confidence tiers | Check status |
|---|---:|---:|---:|---:|---:|---|---|
| `interaction-dialog-focus` | 12 | 1 | 0 | 3 | 0 | low=3 | ran=12 |
| `interaction-dynamic-update` | 12 | 0 | 0 | 0 | 0 | none | ran=12 |
| `interaction-escape-close` | 12 | 0 | 0 | 0 | 0 | none | ran=12 |
| `interaction-focus-order` | 12 | 0 | 0 | 0 | 1 | none | ran=12 |
| `interaction-focus-restoration` | 12 | 0 | 0 | 0 | 0 | none | ran=12 |
| `interaction-form-validation` | 12 | 0 | 0 | 0 | 0 | none | ran=12 |
| `interaction-keyboard-trap` | 12 | 0 | 0 | 0 | 0 | none | ran=12 |

### Manual-review interaction findings (not counted as confirmed failures)

| Case | Rule | Element | Confidence | Uncertainty | Evidence |
|---|---|---|---|---|---|
| `dialogs` | `interaction-dialog-focus` | `#dialog-no-name` | low | Dialog is visible on initial load with no observable open transition; initial focus management could not be confirmed. | Dialog is visible when the document loads; no trigger opened it during the probe. |
| `dialogs` | `interaction-dialog-focus` | `#dialog-named` | low | Dialog is visible on initial load with no observable open transition; initial focus management could not be confirmed. | Dialog is visible when the document loads; no trigger opened it during the probe. |
| `dialogs` | `interaction-dialog-focus` | `#dialog-aria-label` | low | Dialog is visible on initial load with no observable open transition; initial focus management could not be confirmed. | Dialog is visible when the document loads; no trigger opened it during the probe. |

### Interaction findings folded into axe duplicates

| Case | Rule | Element | Duplicate of |
|---|---|---|---|
| `keyboard` | `interaction-focus-order` | `#btn-tabindex` | axe::tabindex::btn-tabindex |

### Synthetic fixture results (separate from v2 ground truth)

| Rule | TP | FP | FN | TN | Precision | Recall | F1 | Manual-review findings |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `focusable-inside-hidden` | 5 | 0 | 0 | 4 | 1.000 | 1.000 | 1.000 | 4 |
| `aria-reference-target-exists` | 6 | 0 | 0 | 2 | 1.000 | 1.000 | 1.000 | 2 |

These synthetic fixtures are a deterministic check harness. They are not part of the frozen v1/v2 dataset and do not change ground truth.

## Interaction fixture benchmark (Phase 2B, separate from axe)

These fixtures are independently labelled and are not part of the frozen v1/v2 dataset. Interaction accuracy is reported per browser and per rule and is never merged into the axe confusion matrix.

- Interaction fixtures: 30; labelled checks: 31.
- Browser `chromium`: status=ran, version=159.0.8154.6, error=None
- Browser `firefox`: status=ran, version=159.0, error=None

### Interaction fixtures — chromium

| Scope | TP | FP | FN | TN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Overall** | 9 | 0 | 0 | 22 | 1.000 | 1.000 | 1.000 |
| **Macro** | 9 | 0 | 0 | 22 | 1.000 | 1.000 | 1.000 |
| `interaction-keyboard-trap` | 1 | 0 | 0 | 2 | 1.000 | 1.000 | 1.000 |
| `interaction-focus-order` | 1 | 0 | 0 | 2 | 1.000 | 1.000 | 1.000 |
| `interaction-dialog-focus` | 2 | 0 | 0 | 2 | 1.000 | 1.000 | 1.000 |
| `interaction-escape-close` | 1 | 0 | 0 | 4 | 1.000 | 1.000 | 1.000 |
| `interaction-focus-restoration` | 2 | 0 | 0 | 2 | 1.000 | 1.000 | 1.000 |
| `interaction-form-validation` | 0 | 0 | 0 | 4 | n/a | n/a | n/a |
| `interaction-dynamic-update` | 0 | 0 | 0 | 4 | n/a | n/a | n/a |
| `interaction-focus-indicator` | 0 | 0 | 0 | 2 | n/a | n/a | n/a |
| `interaction-focus-obscured` | 1 | 0 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| `interaction-focus-offscreen` | 1 | 0 | 0 | 0 | 1.000 | 1.000 | 1.000 |

- Repeatability: 30 of 30 fixtures (100.0%).
- Manual-review checks expected: 7; routed: 7; missed: 0; unexpected manual-review findings: 0.

### Interaction fixtures — firefox

| Scope | TP | FP | FN | TN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Overall** | 9 | 0 | 0 | 22 | 1.000 | 1.000 | 1.000 |
| **Macro** | 9 | 0 | 0 | 22 | 1.000 | 1.000 | 1.000 |
| `interaction-keyboard-trap` | 1 | 0 | 0 | 2 | 1.000 | 1.000 | 1.000 |
| `interaction-focus-order` | 1 | 0 | 0 | 2 | 1.000 | 1.000 | 1.000 |
| `interaction-dialog-focus` | 2 | 0 | 0 | 2 | 1.000 | 1.000 | 1.000 |
| `interaction-escape-close` | 1 | 0 | 0 | 4 | 1.000 | 1.000 | 1.000 |
| `interaction-focus-restoration` | 2 | 0 | 0 | 2 | 1.000 | 1.000 | 1.000 |
| `interaction-form-validation` | 0 | 0 | 0 | 4 | n/a | n/a | n/a |
| `interaction-dynamic-update` | 0 | 0 | 0 | 4 | n/a | n/a | n/a |
| `interaction-focus-indicator` | 0 | 0 | 0 | 2 | n/a | n/a | n/a |
| `interaction-focus-obscured` | 1 | 0 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| `interaction-focus-offscreen` | 1 | 0 | 0 | 0 | 1.000 | 1.000 | 1.000 |

- Repeatability: 30 of 30 fixtures (100.0%).
- Manual-review checks expected: 7; routed: 7; missed: 0; unexpected manual-review findings: 0.

- Browser differences recorded: 0.

Full per-fixture observed behaviour is in `interaction-summary.md` and `interaction-report.json`.

## Failed detection checks

### Case `forms` — detection_mismatch

2 labelled check(s) did not match the expected outcome.

| Rule | Element | Expected | Actual | Result | Evidence | Explanation |
|---|---|---|---|---|---|---|
| `label` | `inp-placeholder` | violation | None | fn | placeholder='Search' is not a programmatic label (WCAG 3.3.2, 4.1.2). | No violation was reported for this labelled element. |
| `form-field-multiple-labels` | `inp-two-labels` | violation | None | fn | Two different label elements ('Nickname' and 'Handle') point at the same control (WCAG 3.3.2). | The rule returned 'incomplete' (needs manual review) instead of a confirmed violation, so the benchmark does not count it as detected. |

### Case `keyboard` — detection_mismatch

1 labelled check(s) did not match the expected outcome.

| Rule | Element | Expected | Actual | Result | Evidence | Explanation |
|---|---|---|---|---|---|---|
| `nested-interactive` | `link-nested-button` | violation | None | fn | The link has an interactive role and contains a focusable button descendant. | No violation was reported for this labelled element. |

### Case `aria` — detection_mismatch

1 labelled check(s) did not match the expected outcome.

| Rule | Element | Expected | Actual | Result | Evidence | Explanation |
|---|---|---|---|---|---|---|
| `aria-valid-attr-value` | `btn-broken-ref` | violation | None | fn | aria-labelledby references id 'no-such-id', which does not exist. | The rule returned 'incomplete' (needs manual review) instead of a confirmed violation, so the benchmark does not count it as detected. |

## Ambiguous cases (not scored)

| Case | Rule | Element | Scanner outcome | Evidence |
|---|---|---|---|---|
| `images` | `image-alt` | `img-aria-label` | violations=0, incomplete=0 | role='img' with aria-label gives an accessible name, but the HTML alt attribute is still missing. Automated tools may report either a violation or a pass; manual review decides. |
| `contrast` | `color-contrast` | `p-over-image` | violations=0, incomplete=1 | The text sits over a background image; the contrast depends on the image pixels and cannot be computed from CSS alone. A tool may report incomplete or a violation; a manual check is required. |

## Unlabelled findings (not scored)

These findings are on elements or rules that the dataset did not label. They are shown so nothing is silently dropped; they are not counted as confirmed findings or as false positives. Manual-review findings are listed separately below.

| Case | Rule | Element | Kind | Source | Help text |
|---|---|---|---|---|---|
| `aria` | `aria-input-field-name` | `listbox-bad-child` | violation | axe | ARIA input fields must have an accessible name |
| `dialogs` | `aria-hidden-focus` | `hidden-overlay` | incomplete | axe | ARIA hidden element must not be focusable or contain focusable elements |

## Manual-review findings (not counted as confirmed failures)

These findings need human judgement. They are kept separate from confirmed violations and false positives in the confusion matrix.

| Case | Rule | Element | Confidence | Uncertainty | Evidence |
|---|---|---|---|---|---|
| `dialogs` | `focusable-inside-hidden` | `btn-in-hidden-attr` | high | The hiding mechanism hidden-attribute removes the element from the tab order or accessibility tree in browsers; this evidence is recorded for manual review and is not counted as a confirmed failure. | Hidden mechanism: hidden-attribute. Computed from the rendered page DOM. Uncertainty: The hiding mechanism hidden-attribute removes the element from the tab order or accessibility tree in browsers; this evidence is recorded for manual review and is not counted as a confirmed failure. |
| `components` | `aria-reference-target-exists` | `tab-2` | medium | Referenced element exists in the DOM but is not rendered; the referencing ARIA relationship may still be usable by assistive technology depending on context. | Referencing element: button#tab-2. Attribute: aria-controls. An element with id='panel-2' exists in the document but is not rendered. Uncertainty: Referenced element exists in the DOM but is not rendered; the referencing ARIA relationship may still be usable by assistive technology depending on context. |
| `components` | `aria-reference-target-exists` | `accordion-btn` | medium | Referenced element exists in the DOM but is not rendered; the referencing ARIA relationship may still be usable by assistive technology depending on context. | Referencing element: button#accordion-btn. Attribute: aria-controls. An element with id='acc-panel' exists in the document but is not rendered. Uncertainty: Referenced element exists in the DOM but is not rendered; the referencing ARIA relationship may still be usable by assistive technology depending on context. |

## Repair accuracy

Patch generation is counted separately from real improvement. Resolution, target identification and preservation are measured in the same offline sandbox used by the product (real Chromium + pinned axe), before and after the patch. New violations are any (rule, element) pair that failed after the patch and did not fail before.

| Metric | Count | Total | Rate |
|---|---:|---:|---:|
| Patch generated | 10 | 10 | 100.0% |
| Correct target identified (of generated) | 10 | 10 | 100.0% |
| Target violation resolved (of generated) | 10 | 10 | 100.0% |
| Target violation resolved (of all specs) | 10 | 10 | 100.0% |
| Unrelated HTML/CSS preserved (of generated) | 10 | 10 | 100.0% |
| Patches with new violations (of generated) | 0 | 10 | 0.0% |
| Repair outcome repeatable | 10 | 10 | 100.0% |

- Refused: 0; invalid: 0; not detected: 0; errors: 0.

| Case | Rule | Element | Status | Generated | Target | Resolved | New violations | Preserved | Repeatable |
|---|---|---|---|---|---|---|---:|---|---|
| `buttons` | `button-name` | `btn-icon-only` | ok | True | True | True | 0 | True | True |
| `buttons` | `input-button-name` | `inp-submit-empty` | ok | True | True | True | 0 | True | True |
| `names_aria` | `link-name` | `link-empty` | ok | True | True | True | 0 | True | True |
| `names_aria` | `label-content-name-mismatch` | `btn-name-mismatch` | ok | True | True | True | 0 | True | True |
| `images` | `image-alt` | `img-no-alt` | ok | True | True | True | 0 | True | True |
| `forms` | `label` | `inp-unlabeled` | ok | True | True | True | 0 | True | True |
| `forms` | `select-name` | `sel-unlabeled` | ok | True | True | True | 0 | True | True |
| `keyboard` | `tabindex` | `btn-tabindex` | ok | True | True | True | 0 | True | True |
| `contrast` | `color-contrast` | `p-low` | ok | True | True | True | 0 | True | True |
| `multilingual_missing_lang` | `html-has-lang` | `html` | ok | True | True | True | 0 | True | True |

## Regression check against baseline

No regressions against the recorded baseline.

## Per-case expected and actual outcomes

### `buttons` — Accessible and inaccessible buttons (buttons)

| Rule | Element | Expected | Actual | Result |
|---|---|---|---|---|
| `button-name` | `btn-text` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `button-name` | `btn-aria-label` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `button-name` | `btn-icon-only` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `button-name` | `btn-empty` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `button-name` | `btn-title` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `button-name` | `btn-aria-labelledby` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `input-button-name` | `inp-submit-empty` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `input-button-name` | `inp-button-aria` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `input-button-name` | `inp-submit-value` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |

### `names_aria` — Accessible-name computation and name-in-label (accessible-name)

| Rule | Element | Expected | Actual | Result |
|---|---|---|---|---|
| `link-name` | `link-text` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `link-name` | `link-empty` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `link-name` | `link-aria` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `link-name` | `link-aria-labelledby` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `link-name` | `link-lang-es` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `valid-lang` | `link-lang-es` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `label-content-name-mismatch` | `btn-name-mismatch` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `button-name` | `btn-name-mismatch` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `label-content-name-mismatch` | `btn-name-match` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `label-content-name-mismatch` | `btn-name-contains` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `label-content-name-mismatch` | `link-lang-es` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |

### `images` — Image alternative text (images)

| Rule | Element | Expected | Actual | Result |
|---|---|---|---|---|
| `image-alt` | `img-alt` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `image-alt` | `img-no-alt` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `image-alt` | `img-decorative` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `image-alt` | `img-presentation` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `image-alt` | `img-aria-label` | ambiguous | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | ambiguous |

### `forms` — Form labels and validation (forms)

| Rule | Element | Expected | Actual | Result |
|---|---|---|---|---|
| `label` | `inp-email` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `label` | `inp-unlabeled` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `label` | `inp-placeholder` | violation | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | fn |
| `label` | `inp-aria-label` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `label` | `ta-unlabeled` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `label` | `inp-two-labels` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `select-name` | `sel-unlabeled` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `select-name` | `sel-labeled` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `aria-valid-attr-value` | `inp-invalid-aria` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `form-field-multiple-labels` | `inp-two-labels` | violation | {'violations': 0, 'incomplete': 1, 'manual_review': 0, 'pass': 0} | fn |

### `headings` — Heading hierarchy (headings)

| Rule | Element | Expected | Actual | Result |
|---|---|---|---|---|
| `heading-order` | `h1` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `heading-order` | `h2` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `heading-order` | `h4-skip` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `heading-order` | `h3-fixes` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `heading-order` | `h2-empty` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `heading-order` | `role-heading` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `heading-order` | `h3-details` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `empty-heading` | `h2-empty` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `empty-heading` | `h1` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `empty-heading` | `h4-skip` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `empty-heading` | `h3-fixes` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `empty-heading` | `role-heading` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `page-has-heading-one` | `html` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |

### `keyboard` — Keyboard navigation and focus management (keyboard)

| Rule | Element | Expected | Actual | Result |
|---|---|---|---|---|
| `tabindex` | `btn-tabindex` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `tabindex` | `btn-tabindex-zero` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `tabindex` | `btn-tabindex-neg` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `nested-interactive` | `link-nested-button` | violation | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | fn |
| `button-name` | `btn-in-link` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `link-name` | `link-nested-button` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |

### `contrast` — Colour contrast thresholds (colour-contrast)

| Rule | Element | Expected | Actual | Result |
|---|---|---|---|---|
| `color-contrast` | `p-low` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `color-contrast` | `p-pass` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `color-contrast` | `p-large-pass` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `color-contrast` | `p-small-fail` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `color-contrast` | `p-over-image` | ambiguous | {'violations': 0, 'incomplete': 1, 'manual_review': 0, 'pass': 0} | ambiguous |

### `aria` — ARIA attributes, values and relationships (aria)

| Rule | Element | Expected | Actual | Result |
|---|---|---|---|---|
| `aria-required-attr` | `cb-no-checked` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `aria-required-attr` | `cb-valid` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `aria-allowed-attr` | `cb-valid` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `aria-allowed-attr` | `btn-bad-aria` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `aria-valid-attr-value` | `btn-bad-value` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `aria-valid-attr-value` | `btn-broken-ref` | violation | {'violations': 0, 'incomplete': 1, 'manual_review': 0, 'pass': 0} | fn |
| `button-name` | `btn-broken-ref` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `aria-roles` | `bad-role` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `aria-required-children` | `listbox-bad-child` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `aria-required-parent` | `option-orphan` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `aria-valid-attr` | `btn-typo-aria` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `button-name` | `btn-typo-aria` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |

Unlabelled findings on this case (not scored):

- `aria-input-field-name` on `listbox-bad-child` (violation)

### `dialogs` — Dialogs and dynamic content (dialogs)

| Rule | Element | Expected | Actual | Result |
|---|---|---|---|---|
| `aria-dialog-name` | `dialog-no-name` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `aria-dialog-name` | `dialog-named` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `aria-dialog-name` | `dialog-aria-label` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `aria-hidden-focus` | `btn-in-hidden` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `aria-hidden-focus` | `btn-in-hidden-attr` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `aria-allowed-attr` | `live-region` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |

Unlabelled findings on this case (not scored):

- `aria-hidden-focus` on `hidden-overlay` (incomplete)

### `multilingual` — Multilingual pages (multilingual)

| Rule | Element | Expected | Actual | Result |
|---|---|---|---|---|
| `html-has-lang` | `html` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `html-lang-valid` | `html` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `valid-lang` | `p-lang-fr` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `valid-lang` | `p-lang-zh` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `valid-lang` | `p-lang-invalid` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |

### `multilingual_missing_lang` — Page without a language declaration (multilingual)

| Rule | Element | Expected | Actual | Result |
|---|---|---|---|---|
| `html-has-lang` | `html` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |

### `components` — Complex interactive components (components)

| Rule | Element | Expected | Actual | Result |
|---|---|---|---|---|
| `aria-required-children` | `tablist-ok` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `aria-required-parent` | `tab-1` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `aria-required-parent` | `tab-2` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `aria-valid-attr-value` | `tab-1` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `aria-valid-attr-value` | `tab-2` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `aria-required-children` | `menu` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `aria-required-children` | `tablist-bad` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `aria-required-parent` | `tab-orphan` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `aria-allowed-role` | `heading-role-button` | violation | {'violations': 1, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tp |
| `tabindex` | `heading-role-button` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
| `heading-order` | `heading-role-button` | pass | {'violations': 0, 'incomplete': 0, 'manual_review': 0, 'pass': 0} | tn |
