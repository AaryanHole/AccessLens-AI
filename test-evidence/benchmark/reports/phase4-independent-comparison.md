# Phase 4 four-pipeline comparison

Generated: 2026-12-17T06:47:35.824295+00:00

- Dataset: `benchmark/phase4_eval_dataset.json` (`cb1906ea88b7559ca7c79674a68354f1e3a3feabe38b1cd4bcc971a14d40c424`)
- Dataset name: AccessLens Phase 4B independent unseen evaluation set
- Ground-truth source: Hand-authored from WCAG 2.1, HTML and WAI-ARIA expectations before any pipeline scoring; labels are not derived from scanner, axe, or pipeline output.
- Fixture independence: 15 fixtures in `phase4_eval_fixtures`; unseen against frozen v1 and interaction fixtures: True
- Axe version: 4.14.1
- Browser: Chromium 159.0.8154.6
- Repeats per spec per pipeline: 5
- Provider: `null` (offline deterministic), mode: minimal
- Pipelines: original (no context), context-aware (Phase 3B), Phase 3C (strategy engine), Phase 4 (strategy engine + confidence/semantic outcome)

## Pipeline summary

| Pipeline | Generated | Coverage | Verified fix | 95% CI (verified) | Resolved | Preserved | New violations | Repeatable | Refused | Invalid | Errors |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| original | 9/11 | 9/11 | 9/11 | 0.523–0.949 | 9/9 | 9/9 | 0/9 | 11/11 | 2 | 0 | 0 |
| context_aware | 9/11 | 9/11 | 9/11 | 0.523–0.949 | 9/9 | 9/9 | 0/9 | 11/11 | 2 | 0 | 0 |
| phase3c | 8/11 | 8/11 | 8/11 | 0.434–0.903 | 8/8 | 8/8 | 0/8 | 11/11 | 3 | 0 | 0 |
| phase4 | 8/11 | 8/11 | 8/11 | 0.434–0.903 | 8/8 | 8/8 | 0/8 | 11/11 | 3 | 0 | 0 |

## Ground-truth metrics (independent handling labels)

A repair is correct when it resolves the target, preserves unrelated markup, introduces no new violations, and meets the labelled semantic expectation. A refusal-expected spec is false only when a patch is generated.

| Pipeline | Correct repairs | Precision | Recall | F1 | 95% CI (recall) | Coverage | Correct handling | Correct refusals | False repairs |
|---|---:|---:|---:|---:|---|---:|---:|---:|---:|
| original | 8/8 | 0.889 | 1.000 | 0.941 | 0.676–1.000 | 8/8 | 10/11 | 2/3 | 1 |
| context_aware | 8/8 | 0.889 | 1.000 | 0.941 | 0.676–1.000 | 8/8 | 10/11 | 2/3 | 1 |
| phase3c | 8/8 | 1.000 | 1.000 | 1.000 | 0.676–1.000 | 8/8 | 11/11 | 3/3 | 0 |
| phase4 | 8/8 | 1.000 | 1.000 | 1.000 | 0.676–1.000 | 8/8 | 11/11 | 3/3 | 0 |

## Semantic acceptability (generated patches)

| Pipeline | acceptable | acceptable_with_caveat | partially_acceptable | unacceptable |
|---|---:|---:|---:|---:|---:|
| original | 6 | 2 | 1 | 0 |
| context_aware | 6 | 2 | 1 | 0 |
| phase3c | 6 | 2 | 0 | 0 |
| phase4 | 6 | 2 | 0 | 0 |

## Patch equivalence

- Original vs context-aware identical patches: 8
- Original vs Phase 3C identical patches: 7
- Original vs Phase 4 identical patches: 7
- Phase 3C vs Phase 4 identical patches: 8

## Phase 4 confidence and manual review

- Confidence levels: `none`=3, `probable`=5, `verified`=3
- Specs routed to manual review: 0

## Manual-review guidance coverage

- Refused or ambiguous entries: 10; with complete guidance: 10; missing guidance: 0

| Case | Rule | Node | Pipeline | Kind | Reason | Recommended action |
|---|---|---|---|---|---|---|
| `p4-icon-action` | `button-name` | `p4-search-icon` | phase3c | refusal | No applicable repair strategy was found from the captured evidence. | Give the button a short accessible name that describes its action. Prefer visible text; use aria-label only when the visible icon or symbol needs a text alternative. Do not add a generic label such as 'Button'. |
| `p4-icon-action` | `button-name` | `p4-search-icon` | phase4 | refusal | No applicable repair strategy was found from the captured evidence. | Give the button a short accessible name that describes its action. Prefer visible text; use aria-label only when the visible icon or symbol needs a text alternative. Do not add a generic label such as 'Button'. |
| `p4-nested-control` | `nested-interactive` | `p4-nested-widget` | original | refusal | The offline provider has no safe repair for the 'nested-interactive' rule. Configure Gemini for a generated patch, or fix it by hand. | Remove the nested interactive control by flattening the markup or changing the outer element to a non-interactive container. Keep one interactive control per gesture. |
| `p4-nested-control` | `nested-interactive` | `p4-nested-widget` | context_aware | refusal | The offline provider has no safe repair for the 'nested-interactive' rule. Configure Gemini for a generated patch, or fix it by hand. | Remove the nested interactive control by flattening the markup or changing the outer element to a non-interactive container. Keep one interactive control per gesture. |
| `p4-nested-control` | `nested-interactive` | `p4-nested-widget` | phase3c | refusal | Refusing: refuse without human review requires human review. | Remove the nested interactive control by flattening the markup or changing the outer element to a non-interactive container. Keep one interactive control per gesture. |
| `p4-nested-control` | `nested-interactive` | `p4-nested-widget` | phase4 | refusal | Refusing: refuse without human review requires human review. | Remove the nested interactive control by flattening the markup or changing the outer element to a non-interactive container. Keep one interactive control per gesture. |
| `p4_dialogs` | `aria-dialog-name` | `p4-unnamed-dialog` | original | refusal | The offline provider has no safe repair for the 'aria-dialog-name' rule. Configure Gemini for a generated patch, or fix it by hand. | Give the dialog an accessible name with aria-labelledby pointing to its visible heading, or an aria-label that describes the dialog's purpose. |
| `p4_dialogs` | `aria-dialog-name` | `p4-unnamed-dialog` | context_aware | refusal | The offline provider has no safe repair for the 'aria-dialog-name' rule. Configure Gemini for a generated patch, or fix it by hand. | Give the dialog an accessible name with aria-labelledby pointing to its visible heading, or an aria-label that describes the dialog's purpose. |
| `p4_dialogs` | `aria-dialog-name` | `p4-unnamed-dialog` | phase3c | refusal | Refusing: refuse without human review requires human review. | Give the dialog an accessible name with aria-labelledby pointing to its visible heading, or an aria-label that describes the dialog's purpose. |
| `p4_dialogs` | `aria-dialog-name` | `p4-unnamed-dialog` | phase4 | refusal | Refusing: refuse without human review requires human review. | Give the dialog an accessible name with aria-labelledby pointing to its visible heading, or an aria-label that describes the dialog's purpose. |

## Browser verification

- Engine: Chromium 159.0.8154.6
- Verified patches with before/after screenshot hashes: 34
- Verified patches with page errors: 0
- Browser-level errors: []

## Per-spec results

| Case | Rule | Node | Expected | Original | Context-aware | Phase 3C | Phase 4 | Phase 4 confidence | Phase 4 semantic |
|---|---|---|---|---|---|---|---|---|---|
| `p4-icon-action` | `button-name` | `p4-search-icon` | refusal | ok (6b2ad33c) | ok (6b2ad33c) | refused (-) | refused (-) | n/a | n/a |
| `p4-nested-control` | `nested-interactive` | `p4-nested-widget` | refusal | refused (-) | refused (-) | refused (-) | refused (-) | n/a | n/a |
| `p4-delete-label` | `label-content-name-mismatch` | `p4-delete-item` | repair | ok (8920d07b) | ok (8920d07b) | ok (8920d07b) | ok (8920d07b) | probable | acceptable |
| `p4-install-link` | `link-name` | `p4-install-link` | repair | ok (9d0732ef) | ok (9d0732ef) | ok (9d0732ef) | ok (9d0732ef) | probable | acceptable |
| `p4-contact-fields` | `label` | `p4-email-input` | repair | ok (a0a529e4) | ok (160917ec) | ok (160917ec) | ok (160917ec) | probable | acceptable |
| `p4-contact-fields` | `select-name` | `p4-country-select` | repair | ok (cade9626) | ok (cade9626) | ok (cade9626) | ok (cade9626) | probable | acceptable |
| `p4-revenue-image` | `image-alt` | `p4-revenue-chart` | repair | ok (2fd7b27d) | ok (2fd7b27d) | ok (2fd7b27d) | ok (2fd7b27d) | probable | acceptable_with_caveat |
| `p4-step-order` | `tabindex` | `p4-second-step` | repair | ok (9a080998) | ok (9a080998) | ok (9a080998) | ok (9a080998) | verified | acceptable |
| `p4-low-contrast-notice` | `color-contrast` | `p4-low-contrast` | repair | ok (3cb45487) | ok (3cb45487) | ok (3cb45487) | ok (3cb45487) | verified | acceptable_with_caveat |
| `p4-missing-page-language` | `html-has-lang` | `html` | repair | ok (74cd5c90) | ok (74cd5c90) | ok (74cd5c90) | ok (74cd5c90) | verified | acceptable |
| `p4_dialogs` | `aria-dialog-name` | `p4-unnamed-dialog` | refusal | refused (-) | refused (-) | refused (-) | refused (-) | n/a | n/a |

## Limitations

- Patches are verified in headless Chromium with the pinned axe bundle only; the other engine is run separately for cross-browser comparison.
- Phase 4 uses the same deterministic strategy-engine patch text as Phase 3C for these specs; its measured difference is the added confidence, semantic quality and manual-review metadata.
- Ground truth for semantic acceptability is a deterministic rubric over generated names and verification results, not an external human review.
- Gemini evaluation is pending: no API key is configured.
- Handling labels and semantic expectations were hand-authored from WCAG 2.1 / ARIA expectations before any pipeline ran; they were not tuned to pipeline output.
- A repair counts as correct only when the patch resolves the target, preserves unrelated markup, introduces no new violations, and meets the labelled semantic expectation. A refusal-expected spec is correct only when the pipeline refuses consistently.
- The independent set is small (11 repair specs on 15 fixtures); confidence intervals are wide.
