# Phase 4 four-pipeline comparison

Generated: 2026-12-17T06:07:29.695350+00:00

- Dataset: `benchmark/dataset.frozen.v1.json` (`a81f6a76dbde5bad9a87af7391cfe360d9634e7d6875cb944dd11dd781582986`)
- Dataset name: AccessLens independent accuracy benchmark
- Fixture independence: 12 fixtures in `fixtures`; unseen against frozen v1 and interaction fixtures: False
- Axe version: 4.14.1
- Repeats per spec per pipeline: 5
- Provider: `null` (offline deterministic), mode: minimal
- Pipelines: original (no context), context-aware (Phase 3B), Phase 3C (strategy engine), Phase 4 (strategy engine + confidence/semantic outcome)

## Pipeline summary

| Pipeline | Generated | Coverage | Verified fix | 95% CI (verified) | Resolved | Preserved | New violations | Repeatable | Refused | Invalid | Errors |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| original | 10/10 | 10/10 | 10/10 | 0.722–1.000 | 10/10 | 10/10 | 0/10 | 10/10 | 0 | 0 | 0 |
| context_aware | 10/10 | 10/10 | 10/10 | 0.722–1.000 | 10/10 | 10/10 | 0/10 | 10/10 | 0 | 0 | 0 |
| phase3c | 8/10 | 8/10 | 8/10 | 0.490–0.943 | 8/8 | 8/8 | 0/8 | 10/10 | 2 | 0 | 0 |
| phase4 | 8/10 | 8/10 | 8/10 | 0.490–0.943 | 8/8 | 8/8 | 0/8 | 10/10 | 2 | 0 | 0 |

## Semantic acceptability (generated patches)

| Pipeline | acceptable | acceptable_with_caveat | partially_acceptable | unacceptable |
|---|---:|---:|---:|---:|---:|
| original | 6 | 2 | 2 | 0 |
| context_aware | 6 | 2 | 2 | 0 |
| phase3c | 6 | 2 | 0 | 0 |
| phase4 | 6 | 2 | 0 | 0 |

## Patch equivalence

- Original vs context-aware identical patches: 9
- Original vs Phase 3C identical patches: 7
- Original vs Phase 4 identical patches: 7
- Phase 3C vs Phase 4 identical patches: 8

## Phase 4 confidence and manual review

- Confidence levels: `none`=2, `probable`=5, `verified`=3
- Specs routed to manual review: 0

## Per-spec results

| Case | Rule | Node | Expected | Original | Context-aware | Phase 3C | Phase 4 | Phase 4 confidence | Phase 4 semantic |
|---|---|---|---|---|---|---|---|---|---|
| `buttons` | `button-name` | `btn-icon-only` | n/a | ok (5b67c63e) | ok (5b67c63e) | refused (-) | refused (-) | n/a | n/a |
| `buttons` | `input-button-name` | `inp-submit-empty` | n/a | ok (1c2a0ece) | ok (1c2a0ece) | refused (-) | refused (-) | n/a | n/a |
| `names_aria` | `link-name` | `link-empty` | n/a | ok (d0d246e0) | ok (d0d246e0) | ok (d0d246e0) | ok (d0d246e0) | probable | acceptable |
| `names_aria` | `label-content-name-mismatch` | `btn-name-mismatch` | n/a | ok (f4949617) | ok (f4949617) | ok (f4949617) | ok (f4949617) | probable | acceptable |
| `images` | `image-alt` | `img-no-alt` | n/a | ok (e2e97d7c) | ok (e2e97d7c) | ok (e2e97d7c) | ok (e2e97d7c) | probable | acceptable_with_caveat |
| `forms` | `label` | `inp-unlabeled` | n/a | ok (7efc219c) | ok (aab92bba) | ok (aab92bba) | ok (aab92bba) | probable | acceptable |
| `forms` | `select-name` | `sel-unlabeled` | n/a | ok (6992c829) | ok (6992c829) | ok (6992c829) | ok (6992c829) | probable | acceptable |
| `keyboard` | `tabindex` | `btn-tabindex` | n/a | ok (e78d2fcf) | ok (e78d2fcf) | ok (e78d2fcf) | ok (e78d2fcf) | verified | acceptable |
| `contrast` | `color-contrast` | `p-low` | n/a | ok (66ecfb7e) | ok (66ecfb7e) | ok (66ecfb7e) | ok (66ecfb7e) | verified | acceptable_with_caveat |
| `multilingual_missing_lang` | `html-has-lang` | `html` | n/a | ok (5fe539dd) | ok (5fe539dd) | ok (5fe539dd) | ok (5fe539dd) | verified | acceptable |

## Limitations

- Patches are verified in headless Chromium with the pinned axe bundle only; Firefox sandbox verification is not part of this comparison.
- Phase 4 uses the same deterministic strategy-engine patch text as Phase 3C for these specs; its measured difference is the added confidence, semantic quality and manual-review metadata.
- Ground truth for semantic acceptability is a deterministic rubric over generated names and verification results, not an external human review.
- Gemini evaluation is pending: no API key is configured.
