# Meta Viewport Repair Incident Report

## Root cause

The `meta-viewport` rule had no strategy registration or patch generator in `RepairStrategyEngine`. The offline provider therefore returned the generic no-strategy refusal and incorrectly suggested configuring Gemini. The repair validator also rejected every `<meta>` fragment, so a narrow validator exception was needed for a standalone viewport meta element.

## Repair behavior

The engine reads `content` from the captured target element. It parses comma or semicolon separated directives case-insensitively, rejects malformed values and conflicting duplicate keys, removes `user-scalable=no`/`0` and numeric `maximum-scale` values below 2, and preserves every other directive and target attribute. Missing content, multiple viewport targets, or ambiguous affected-node evidence produces a structured refusal with `gemini_relevant=false` and Manual Review guidance.

Semantic verification checks that one viewport meta element remains, no restrictive directive remains, responsive directives retain their values, unrelated DOM/meta elements and page content remain unchanged, and the sandbox reports no new violations. A successful axe result alone cannot mark this rule verified.

The local `data/accesslens.db` and its saved evidence documents contained no current `meta-viewport` issue, so there was no historic captured content value to quote. The strategy uses the content value from each live captured target. Reproducible test/evaluation evidence includes:

| Captured viewport content | Proposed output |
| --- | --- |
| `width=device-width, user-scalable=no` | `width=device-width` |
| `width=device-width, maximum-scale=1` | `width=device-width` |
| `width=device-width, maximum-scale=1.5` | `width=device-width` |
| `width=device-width, user-scalable=no, maximum-scale=1` | `width=device-width` |

## Files changed

- `backend/app/repair/strategy_engine.py`
- `backend/app/repair/verification_engine.py`
- `backend/app/ai/validators.py`
- `backend/tests/test_meta_viewport_repair.py`
- `frontend/src/components/repair/RepairWorkspace.tsx`
- `benchmark/meta_viewport_eval.py`
- `benchmark/reports/meta-viewport-evaluation.json`
- `benchmark/reports/phase5d-chrome-incident-comparison.json`
- `META_VIEWPORT_REPAIR_INCIDENT_REPORT.md`
- `IMPLEMENTATION_REPORT.md`

## Verification

- `test_meta_viewport_repair.py`, `test_strategy_engine.py`, `test_repair_api.py`, and `test_manual_review_api.py`: **97 passed** (targeted run; 1 existing deprecation warning). The additional full API flow test passed separately.
- Full backend suite after the end-to-end Studio test: **662 passed** (1 existing Starlette/httpx deprecation warning; 309.46 seconds). This includes Day 2–5, Phase 5D, and the preserved Firefox test.
- Independent unseen viewport evaluation in installed Chrome **159.0.8154.110**: **4 correct repairs, 3 correct refusals, 0 incorrect repairs, 0 incorrect refusals, 0 new violations, 7/7 repeatable cases, and 4/4 semantic verifications passed**. Details are in `benchmark/reports/meta-viewport-evaluation.json`.
- Existing Phase 5D Chrome evaluation (separate output to preserve the historical report): 39 scored checks, precision 1.0, recall 0.8462, F1 0.9167; repair specs 11 correct repairs, 1 incorrect repair, 14 correct refusals, 0 incorrect refusals, 0 new violations, 26/26 repeatable. Full output is in `benchmark/reports/phase5d-chrome-incident-comparison.json`. This suite uses its existing dataset and does not include the new viewport cases.
- Frontend `npm run build` (includes TypeScript check): **passed**.
- Installed Chrome viewport sandbox test: **passed**. A first system-Python run was blocked because that interpreter lacked `aiosqlite`; the repository virtual environment was used for successful final runs.
- Repair Studio API flow with installed Chromium: **passed**. It generated without Gemini, reused the same repair on the repeated request, rendered before/after sandbox preview, and returned `pass` with semantic outcome `VERIFIED`. Its insufficient-evidence path returned structured refusal metadata with `gemini_relevant=false`; repeating the refusal left exactly one unresolved Manual Review record.
- Protected SHA-256 checks matched the established Day 5 values: frozen dataset v1 `a81f6a76dbde5bad9a87af7391cfe360d9634e7d6875cb944dd11dd781582986`; dataset `ede09edc225a67d53a082a2d7c3d7579b2afbff91fa7f1d4254e4a64c505a2f2`; frozen baseline `e7c33ec5720b51e42761ef6ade7277ab6ce28dfd696e5761a435925c841372ea`; baseline `523f7bfdaf43b3b985699c45fcc7e333b46f79dd73ffff9fcaaa2d846bf8c06d`; Phase 4 dataset `cb1906ea88b7559ca7c79674a68354f1e3a3feabe38b1cd4bcc971a14d40c424`; Phase 4B manifest `b7e58c6b2b589f16a5578348a5c5bd971a389220d2d717564d35f66dfea23d33`; Phase 5A JSON `41139912e720f44a4c047f653aed8877e42911361381e1b4c8989103b47ceec2`; Phase 5A Markdown `8768cf103f95755efc5d89760551b1384817c9499a0ed15b9e7bd45f0865fdb0`; historical benchmark report JSON `70b8c701776ae63bf26b06549af3f848e977a2d66661a935dbbd48d68732762d`.
- Frozen Phase 5D dataset SHA-256: `83e257f850c250efc638aa443725ef41c89364c10753e5a19c706c8612afdcad` (matches its manifest). Phase 5D manifest SHA-256: `65c8fb0dcf66c0a86598616b1c58a1a2527bf35701a2b07b3197d65ac10b0400`. Its historical report was not overwritten; new outputs are separate.
- The independent evaluation file does not alter the frozen dataset, manifest, or historical report.

## Protected data integrity

No frozen dataset or historical benchmark report was edited by this incident work. Hashes above match the dataset value in the existing manifest.

## Remaining limitations

The historic original page content is not present in the current local evidence database, so its exact prior directive could not be recovered. The implementation and evaluations use the actual content captured for each test case and require that evidence at runtime. Firefox passed as part of the full backend suite.
