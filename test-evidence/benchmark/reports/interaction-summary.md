# AccessLens Phase 2B interaction fixture report

Generated: 2026-12-17T06:54:45.160522+00:00

- Fixtures: 30; labelled checks: 31.
- Labels are independent of scanner output and separate from the frozen v1/v2 axe benchmark.
- Browser `chromium`: status=ran, version=159.0.8154.6, error=None
- Browser `firefox`: status=ran, version=159.0, error=None

## Browser: chromium

Interaction-specific confirmed-failure scoring. Manual-review expectations count as non-confirmed negatives for precision/recall; routing is shown separately.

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

- Manual-review checks expected: 7; routed to manual review: 7; missed: 0; unexpected manual-review findings on pass checks: 0.
- Repeatability: 30 of 30 fixtures produced identical findings (100.0%).

### Check statuses

| Rule | Status counts |
|---|---|
| `interaction-dialog-focus` | ran=30 |
| `interaction-dynamic-update` | ran=30 |
| `interaction-escape-close` | ran=30 |
| `interaction-focus-order` | ran=30 |
| `interaction-focus-restoration` | ran=30 |
| `interaction-form-validation` | ran=30 |
| `interaction-keyboard-trap` | ran=30 |

### Uncertainties recorded

- interaction-form-validation observed no DOM feedback after a prevented submit; native, server-side or click-driven validation may not be observable.

### Per-fixture expected and observed

| Fixture | Rule | Element | Expected | Actual | Result | Expected behaviour | Actual observed behaviour | Review |
|---|---|---|---|---|---|---|---|---|
| `it-trap-cycle-buttons` | `interaction-keyboard-trap` | `trap-a` | confirmed | confirmed | tp | Tab must leave the two-button group and reach #outside. | Tab focus repeated inside this cycle: #trap-a, #trap-b. Tab never reached other tabbable element(s): #outside. | independently-labelled |
| `it-trap-normal-tab-order` | `interaction-keyboard-trap` | `a` | pass | none | tn | Tab must visit #a, #b and #c without a restricted cycle. | No finding observed for this rule and element. | independently-labelled |
| `it-trap-dialog-containment` | `interaction-keyboard-trap` | `cdlg-a` | pass | none | tn | The checker must not report modal focus containment inside an open dialog as a keyboard trap. | No finding observed for this rule and element. | independently-labelled |
| `it-focus-order-positive-inversion` | `interaction-focus-order` | `fo-positive` | confirmed | confirmed | tp | Focus order must follow document order; no positive tabindex should reorder it. | Element has tabindex=1, which moves it ahead of earlier focusable element(s) in document order. Observed Tab order reached #fo-positive before #fo-first. Earlier normal-order element(s): #fo-first. | independently-labelled |
| `it-focus-order-natural-negative` | `interaction-focus-order` | `fo-a` | pass | none | tn | Tab order must match DOM order with no finding. | No finding observed for this rule and element. | independently-labelled |
| `it-focus-order-visual-flex-mismatch` | `interaction-focus-order` | `fo-b` | manual_review | manual_review | tn | Visual/DOM order mismatch must not be reported as a confirmed WCAG failure without visual review. | Tab moved from #fo-a to #fo-b, while #fo-b is visually before #fo-a. Layout-driven visual reordering is not automatically a WCAG failure; manual review decides whether the reading order is confusing. | independently-labelled |
| `it-dialog-custom-no-focus` | `interaction-dialog-focus` | `dlg` | confirmed | confirmed | tp | Opening a dialog from a trigger must move focus inside the dialog. | Activating trigger #open made the dialog visible, but focus did not move inside the dialog. Focus stayed on: button #open. | independently-labelled |
| `it-dialog-native-nonmodal-no-focus` | `interaction-dialog-focus` | `nat-open` | confirmed | confirmed | tp | Opening a dialog from a trigger must move focus inside the dialog. | Activating trigger #open made the dialog visible, but focus did not move inside the dialog. Focus stayed on: button #open. | independently-labelled |
| `it-dialog-native-showmodal-negative` | `interaction-dialog-focus` | `natdlg` | pass | none | tn | No dialog-focus finding when focus moves inside the opened dialog. | No finding observed for this rule and element. | independently-labelled |
| `it-dialog-custom-focus-negative` | `interaction-dialog-focus` | `dlg` | pass | none | tn | No dialog-focus finding when focus enters the opened dialog. | No finding observed for this rule and element. | independently-labelled |
| `it-escape-custom-ignores-escape` | `interaction-escape-close` | `dlg` | manual_review | manual_review | tn | Escape not closing a custom dialog must be manual review, not a confirmed failure unless keyboard close is absent. | The dialog opened from a trigger, but pressing Escape left it open. A keyboard-focusable close control is present inside the dialog. | independently-labelled |
| `it-escape-native-dialog-negative` | `interaction-escape-close` | `natdlg` | pass | none | tn | No escape-close finding when Escape closes the dialog. | No finding observed for this rule and element. | independently-labelled |
| `it-escape-custom-handled-negative` | `interaction-escape-close` | `dlg` | pass | none | tn | No escape-close finding when Escape closes the dialog. | No finding observed for this rule and element. | independently-labelled |
| `it-escape-no-keyboard-close` | `interaction-escape-close` | `dlg` | confirmed | confirmed | tp | A dialog that ignores Escape and has no keyboard-operable close control is a confirmed keyboard failure. | The dialog opened from a trigger, but pressing Escape left it open. No keyboard-focusable close control was found inside the dialog. | independently-labelled |
| `it-restoration-escape-no-return` | `interaction-focus-restoration` | `open` | confirmed | confirmed | tp | Closing a dialog with Escape must return focus to the trigger. | The dialog closed by escape, but focus did not return to the trigger #open. Focus after close: body. | independently-labelled |
| `it-restoration-close-control-no-return` | `interaction-escape-close` | `dlg` | manual_review | manual_review | tn | Escape ignored by a custom dialog with a close button is manual review. | The dialog opened from a trigger, but pressing Escape left it open. A keyboard-focusable close control is present inside the dialog. | independently-labelled |
| `it-restoration-close-control-no-return` | `interaction-focus-restoration` | `open` | confirmed | confirmed | tp | Closing a dialog with a close control must return focus to the trigger. | The dialog closed by close-control, but focus did not return to the trigger #open. Focus after close: body. | independently-labelled |
| `it-restoration-negative-return` | `interaction-focus-restoration` | `open` | pass | none | tn | No restoration finding when focus returns to the trigger. | No finding observed for this rule and element. | independently-labelled |
| `it-restoration-native-dialog` | `interaction-focus-restoration` | `open` | pass | none | tn | No restoration finding when the browser returns focus to the trigger after native dialog close. | No finding observed for this rule and element. | independently-labelled |
| `it-form-visible-feedback-unassociated` | `interaction-form-validation` | `signup` | manual_review | manual_review | tn | Visible unassociated validation feedback must be manual review, not a confirmed failure on DOM evidence alone. | Submitting the form with validation suppressed changed visible feedback inside the page. No field exposed aria-invalid=true or aria-describedby/aria-errormessage that changed to the new feedback. | independently-labelled |
| `it-form-associated-aria-negative` | `interaction-form-validation` | `signup` | pass | none | tn | No form-validation finding when the field exposes aria-invalid and associated error text. | No finding observed for this rule and element. | independently-labelled |
| `it-form-native-required-negative` | `interaction-form-validation` | `nativeform` | pass | none | tn | Native constraint validation must not be reported as unassociated custom feedback. | No finding observed for this rule and element. | independently-labelled |
| `it-form-error-summary-focus-manual` | `interaction-form-validation` | `signup` | manual_review | manual_review | tn | An error summary without field association must be manual review. | Submitting the form with validation suppressed changed visible feedback inside the page. No field exposed aria-invalid=true or aria-describedby/aria-errormessage that changed to the new feedback. | independently-labelled |
| `it-dynamic-outside-live-manual` | `interaction-dynamic-update` | `refresh` | manual_review | manual_review | tn | Unannounced content update outside a live region must be manual review unless focus moves to it. | A safe interaction changed visible content outside a live region. Focus did not move to the changed content and no live region contained it. | independently-labelled |
| `it-dynamic-live-region-negative` | `interaction-dynamic-update` | `refresh2` | pass | none | tn | No dynamic-update finding when the changed content is inside a live region. | No finding observed for this rule and element. | independently-labelled |
| `it-dynamic-focus-move-negative` | `interaction-dynamic-update` | `refresh3` | pass | none | tn | No dynamic-update finding when focus moves to the changed content. | No finding observed for this rule and element. | independently-labelled |
| `it-dynamic-no-change-negative` | `interaction-dynamic-update` | `refresh4` | pass | none | tn | No dynamic-update finding when no content changes. | No finding observed for this rule and element. | independently-labelled |
| `it-visual-focus-obscured` | `interaction-focus-obscured` | `under` | confirmed | confirmed | tp | Focused element must not be obscured by fixed or sticky content. | Keyboard focus reached #under, but a fixed or sticky overlay covers at least half of its visible box. | independently-labelled |
| `it-visual-focus-offscreen` | `interaction-focus-offscreen` | `off` | confirmed | confirmed | tp | Keyboard focus must not move to an element outside the viewport. | Keyboard focus reached #off, but its bounding box lies completely outside the viewport. | independently-labelled |
| `it-visual-focus-indicator-removed` | `interaction-focus-indicator` | `nofocus` | manual_review | manual_review | tn | Missing computed focus indicator is manual review because pseudo-element indicators are not measured. | Computed outline, border, shadow, background and text decoration did not change when the element received focus. A pseudo-element or image indicator cannot be ruled out, so manual review is required. | independently-labelled |
| `it-visual-focus-indicator-clear` | `interaction-focus-indicator` | `clearfocus` | pass | none | tn | No indicator finding when a clear high-contrast outline appears on focus. | No finding observed for this rule and element. | independently-labelled |

## Browser: firefox

Interaction-specific confirmed-failure scoring. Manual-review expectations count as non-confirmed negatives for precision/recall; routing is shown separately.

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

- Manual-review checks expected: 7; routed to manual review: 7; missed: 0; unexpected manual-review findings on pass checks: 0.
- Repeatability: 30 of 30 fixtures produced identical findings (100.0%).

### Check statuses

| Rule | Status counts |
|---|---|
| `interaction-dialog-focus` | ran=30 |
| `interaction-dynamic-update` | ran=30 |
| `interaction-escape-close` | ran=30 |
| `interaction-focus-order` | ran=30 |
| `interaction-focus-restoration` | ran=30 |
| `interaction-form-validation` | ran=30 |
| `interaction-keyboard-trap` | ran=30 |

### Uncertainties recorded

- interaction-form-validation observed no DOM feedback after a prevented submit; native, server-side or click-driven validation may not be observable.

### Per-fixture expected and observed

| Fixture | Rule | Element | Expected | Actual | Result | Expected behaviour | Actual observed behaviour | Review |
|---|---|---|---|---|---|---|---|---|
| `it-trap-cycle-buttons` | `interaction-keyboard-trap` | `trap-a` | confirmed | confirmed | tp | Tab must leave the two-button group and reach #outside. | Tab focus repeated inside this cycle: #trap-a, #trap-b. Tab never reached other tabbable element(s): #outside. | independently-labelled |
| `it-trap-normal-tab-order` | `interaction-keyboard-trap` | `a` | pass | none | tn | Tab must visit #a, #b and #c without a restricted cycle. | No finding observed for this rule and element. | independently-labelled |
| `it-trap-dialog-containment` | `interaction-keyboard-trap` | `cdlg-a` | pass | none | tn | The checker must not report modal focus containment inside an open dialog as a keyboard trap. | No finding observed for this rule and element. | independently-labelled |
| `it-focus-order-positive-inversion` | `interaction-focus-order` | `fo-positive` | confirmed | confirmed | tp | Focus order must follow document order; no positive tabindex should reorder it. | Element has tabindex=1, which moves it ahead of earlier focusable element(s) in document order. Observed Tab order reached #fo-positive before #fo-first. Earlier normal-order element(s): #fo-first. | independently-labelled |
| `it-focus-order-natural-negative` | `interaction-focus-order` | `fo-a` | pass | none | tn | Tab order must match DOM order with no finding. | No finding observed for this rule and element. | independently-labelled |
| `it-focus-order-visual-flex-mismatch` | `interaction-focus-order` | `fo-b` | manual_review | manual_review | tn | Visual/DOM order mismatch must not be reported as a confirmed WCAG failure without visual review. | Tab moved from #fo-a to #fo-b, while #fo-b is visually before #fo-a. Layout-driven visual reordering is not automatically a WCAG failure; manual review decides whether the reading order is confusing. | independently-labelled |
| `it-dialog-custom-no-focus` | `interaction-dialog-focus` | `dlg` | confirmed | confirmed | tp | Opening a dialog from a trigger must move focus inside the dialog. | Activating trigger #open made the dialog visible, but focus did not move inside the dialog. Focus stayed on: button #open. | independently-labelled |
| `it-dialog-native-nonmodal-no-focus` | `interaction-dialog-focus` | `nat-open` | confirmed | confirmed | tp | Opening a dialog from a trigger must move focus inside the dialog. | Activating trigger #open made the dialog visible, but focus did not move inside the dialog. Focus stayed on: button #open. | independently-labelled |
| `it-dialog-native-showmodal-negative` | `interaction-dialog-focus` | `natdlg` | pass | none | tn | No dialog-focus finding when focus moves inside the opened dialog. | No finding observed for this rule and element. | independently-labelled |
| `it-dialog-custom-focus-negative` | `interaction-dialog-focus` | `dlg` | pass | none | tn | No dialog-focus finding when focus enters the opened dialog. | No finding observed for this rule and element. | independently-labelled |
| `it-escape-custom-ignores-escape` | `interaction-escape-close` | `dlg` | manual_review | manual_review | tn | Escape not closing a custom dialog must be manual review, not a confirmed failure unless keyboard close is absent. | The dialog opened from a trigger, but pressing Escape left it open. A keyboard-focusable close control is present inside the dialog. | independently-labelled |
| `it-escape-native-dialog-negative` | `interaction-escape-close` | `natdlg` | pass | none | tn | No escape-close finding when Escape closes the dialog. | No finding observed for this rule and element. | independently-labelled |
| `it-escape-custom-handled-negative` | `interaction-escape-close` | `dlg` | pass | none | tn | No escape-close finding when Escape closes the dialog. | No finding observed for this rule and element. | independently-labelled |
| `it-escape-no-keyboard-close` | `interaction-escape-close` | `dlg` | confirmed | confirmed | tp | A dialog that ignores Escape and has no keyboard-operable close control is a confirmed keyboard failure. | The dialog opened from a trigger, but pressing Escape left it open. No keyboard-focusable close control was found inside the dialog. | independently-labelled |
| `it-restoration-escape-no-return` | `interaction-focus-restoration` | `open` | confirmed | confirmed | tp | Closing a dialog with Escape must return focus to the trigger. | The dialog closed by escape, but focus did not return to the trigger #open. Focus after close: body. | independently-labelled |
| `it-restoration-close-control-no-return` | `interaction-escape-close` | `dlg` | manual_review | manual_review | tn | Escape ignored by a custom dialog with a close button is manual review. | The dialog opened from a trigger, but pressing Escape left it open. A keyboard-focusable close control is present inside the dialog. | independently-labelled |
| `it-restoration-close-control-no-return` | `interaction-focus-restoration` | `open` | confirmed | confirmed | tp | Closing a dialog with a close control must return focus to the trigger. | The dialog closed by close-control, but focus did not return to the trigger #open. Focus after close: body. | independently-labelled |
| `it-restoration-negative-return` | `interaction-focus-restoration` | `open` | pass | none | tn | No restoration finding when focus returns to the trigger. | No finding observed for this rule and element. | independently-labelled |
| `it-restoration-native-dialog` | `interaction-focus-restoration` | `open` | pass | none | tn | No restoration finding when the browser returns focus to the trigger after native dialog close. | No finding observed for this rule and element. | independently-labelled |
| `it-form-visible-feedback-unassociated` | `interaction-form-validation` | `signup` | manual_review | manual_review | tn | Visible unassociated validation feedback must be manual review, not a confirmed failure on DOM evidence alone. | Submitting the form with validation suppressed changed visible feedback inside the page. No field exposed aria-invalid=true or aria-describedby/aria-errormessage that changed to the new feedback. | independently-labelled |
| `it-form-associated-aria-negative` | `interaction-form-validation` | `signup` | pass | none | tn | No form-validation finding when the field exposes aria-invalid and associated error text. | No finding observed for this rule and element. | independently-labelled |
| `it-form-native-required-negative` | `interaction-form-validation` | `nativeform` | pass | none | tn | Native constraint validation must not be reported as unassociated custom feedback. | No finding observed for this rule and element. | independently-labelled |
| `it-form-error-summary-focus-manual` | `interaction-form-validation` | `signup` | manual_review | manual_review | tn | An error summary without field association must be manual review. | Submitting the form with validation suppressed changed visible feedback inside the page. No field exposed aria-invalid=true or aria-describedby/aria-errormessage that changed to the new feedback. | independently-labelled |
| `it-dynamic-outside-live-manual` | `interaction-dynamic-update` | `refresh` | manual_review | manual_review | tn | Unannounced content update outside a live region must be manual review unless focus moves to it. | A safe interaction changed visible content outside a live region. Focus did not move to the changed content and no live region contained it. | independently-labelled |
| `it-dynamic-live-region-negative` | `interaction-dynamic-update` | `refresh2` | pass | none | tn | No dynamic-update finding when the changed content is inside a live region. | No finding observed for this rule and element. | independently-labelled |
| `it-dynamic-focus-move-negative` | `interaction-dynamic-update` | `refresh3` | pass | none | tn | No dynamic-update finding when focus moves to the changed content. | No finding observed for this rule and element. | independently-labelled |
| `it-dynamic-no-change-negative` | `interaction-dynamic-update` | `refresh4` | pass | none | tn | No dynamic-update finding when no content changes. | No finding observed for this rule and element. | independently-labelled |
| `it-visual-focus-obscured` | `interaction-focus-obscured` | `under` | confirmed | confirmed | tp | Focused element must not be obscured by fixed or sticky content. | Keyboard focus reached #under, but a fixed or sticky overlay covers at least half of its visible box. | independently-labelled |
| `it-visual-focus-offscreen` | `interaction-focus-offscreen` | `off` | confirmed | confirmed | tp | Keyboard focus must not move to an element outside the viewport. | Keyboard focus reached #off, but its bounding box lies completely outside the viewport. | independently-labelled |
| `it-visual-focus-indicator-removed` | `interaction-focus-indicator` | `nofocus` | manual_review | manual_review | tn | Missing computed focus indicator is manual review because pseudo-element indicators are not measured. | Computed outline, border, shadow, background and text decoration did not change when the element received focus. A pseudo-element or image indicator cannot be ruled out, so manual review is required. | independently-labelled |
| `it-visual-focus-indicator-clear` | `interaction-focus-indicator` | `clearfocus` | pass | none | tn | No indicator finding when a clear high-contrast outline appears on focus. | No finding observed for this rule and element. | independently-labelled |

## Browser differences

No differences in findings or check outcomes between browsers.

## Limitations

- Visual focus indicator checks read computed styles only. Pseudo-element and background-image indicators, indicator thickness and adjacent-colour rules stay manual review.
- Form validation observation is DOM-only after a prevented submit; native, server-side and network-driven validation are recorded as uncertainty.
- Probes are bounded: up to 60 Tab presses, 3 dialog triggers, 3 forms, 3 safe controls and 25 visual-focus stops.
- Browser version differences can change native dialog focus and Escape behaviour; differences are reported per fixture, not assumed.
