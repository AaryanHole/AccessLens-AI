# Phase 4B independent detection validation

Generated: 2026-12-17T06:43:12.825375+00:00

- Dataset: `benchmark/phase4_eval_dataset.json` (`cb1906ea88b7559ca7c79674a68354f1e3a3feabe38b1cd4bcc971a14d40c424`)
- Manifest: `benchmark/phase4b_eval_manifest.json` — valid: True
- Labelled checks: 64 across 15 fixtures
- Categories: accessible-name, aria, contrast, dialogs, forms, headings, images, keyboard-navigation, landmarks, multilingual
- Expected outcomes: {'ambiguous': 1, 'incomplete': 1, 'pass': 41, 'violation': 21}
- Fixtures unseen against frozen v1 and interaction sets: True

## Detection accuracy by browser

| Browser | Version | Scored checks | TP | FP | FN | TN | Precision | Recall | F1 | Recall 95% CI | Incomplete excluded | Errors |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| chromium | 159.0.8154.6 | 62 | 19 | 0 | 2 | 41 | 1.000 | 0.905 | 0.950 | 0.711–0.973 | 1 | 0 |
| firefox | 159.0 | 62 | 19 | 0 | 2 | 41 | 1.000 | 0.905 | 0.950 | 0.711–0.973 | 1 | 0 |

Ambiguous and incomplete labels are kept in a separate bucket and are not counted as confirmed passes or violations.

## Ambiguous / incomplete labelled checks

| Browser | Total | Report incomplete | Report violation | Not reported |
|---|---:|---:|---:|---:|
| chromium | 2 | 1 | 0 | 1 |
| firefox | 2 | 1 | 0 | 1 |

## Browser differences

No differences in detected states between Chromium and Firefox.

## False negatives (Chromium)

| Case | Rule | Node | Expected | Actual | Evidence |
|---|---|---|---|---|---|
| `p4_dialogs` | `aria-hidden-focus` | `p4-hidden-region` | violation | incomplete | The aria-hidden region contains a focusable button, so keyboard users can reach hidden content (WCAG 4.1.2). |
| `p4-aria-forms` | `label` | `p4-placeholder-input` | violation | not_reported | placeholder='Email' is not a programmatic label and disappears on input (WCAG 3.3.2, 4.1.2). |

## ACT registry audit

- Total rules: 14; missing metadata: none
- Official W3C ACT rules: button-name, color-contrast, html-has-lang, image-alt, link-name
- Proposed W3C ACT rules: aria-allowed-attr, aria-required-attr, label, label-content-name-mismatch
- Internal AccessLens checks: aria-dialog-name, form-field-multiple-labels, nested-interactive, region, tabindex

## Limitations

- This validation runs the pinned axe bundle used by AccessLens on labelled checks; it does not run the full API scan pipeline or the Playwright interaction probes on every fixture.
- Ground truth is hand-authored from WCAG/ARIA expectations, not from an external human evaluation.
- The dataset is small (64 checks, 15 fixtures); confidence intervals are wide.
- Ambiguous and incomplete labels are reported separately and excluded from the confusion matrix.
- Firefox and Chromium use the same pinned axe version; browser differences in rendered output are reported, not hidden.
