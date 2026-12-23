# AccessLens Phase 5E Independent Evaluation Report

- **Generated:** 2026-12-21T17:40:10.815550+00:00
- **Browser:** engine=`chromium`, channel=`chrome`, version=`159.0.8154.110`
- **axe-core:** `4.14.1`
- **Dataset SHA-256:** `9f0fdf76bc0acd4258d4c7b86a5d9fa1754ec1d8bee52e4a688426bb20b0e43f` (30 fixtures, 31 checks, 19 repair specs)

## Detection Summary (Confirmed Labels Only)

| Scored | TP | FP | FN | TN | Precision | Recall | F1 | Recall 95% CI | Ambiguous | Incomplete |
|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| 30 | 18 | 0 | 1 | 11 | 1.0 | 0.9474 | 0.973 | {'proportion': 0.9474, 'lower': 0.7536, 'upper': 0.9906} | 0 | 1 |

## Detection by Category

| Category | TP | FP | FN | TN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| forms-labeling-edge | 3 | 0 | 0 | 4 | 1.0 | 1.0 | 1.0 |
| structural-semantics | 4 | 0 | 1 | 4 | 1.0 | 0.8 | 0.8889 |
| aria-widget-edge | 6 | 0 | 0 | 1 | 1.0 | 1.0 | 1.0 |
| keyboard-and-focus | 5 | 0 | 0 | 2 | 1.0 | 1.0 | 1.0 |

## Repair & Refusal Summary

- **Total specs:** 19 (3 repeats each)
- **Correct repairs:** 3
- **Incorrect repairs:** 2
- **Correct refusals (with manual-review guidance):** 14
- **Incorrect refusals / misclassifications:** 0
- **New violations introduced:** 0
- **Repeatable specs:** 19/19
