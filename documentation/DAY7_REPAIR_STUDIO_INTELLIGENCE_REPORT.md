# AccessLens AI — Day 7 / Phase 3: Repair Studio Intelligence Report

**Scope:** audit the existing repair pipeline, then improve evidence-backed repair
generation, verification honesty, manual review, adversarial coverage, performance,
and reporting. No Phase 4 work was started.

---

## 1. Audit findings (what already worked vs. what was actually broken)

The audit confirmed most of the pipeline was already implemented and correct:

- `RepairStrategyEngine` produces deterministic, rule-specific patches and refuses
  ambiguous or unsafe cases with structured `manual_review` guidance.
- `RepairContext` / `build_multi_node_context` keep per-node evidence isolated.
- `VerificationEngine` returns `VERIFIED`, `PARTIALLY_VERIFIED`, `FAILED`,
  `MANUAL_REVIEW` and never promotes partial results.
- Canonical patch deduplication and conflict detection existed.
- Sandbox preview/verify, CSP/SSRF boundaries, `NullProvider`, optional
  `GeminiProvider`, and the Manual Review service/panel all existed.

Actual weaknesses found and fixed in this phase:

1. **Import bug:** `backend/app/schemas/repair.py` used `backend.app.*` imports
   while the application uses `app.*`, breaking schema imports on some paths.
2. **Invisible intelligence:** the backend computed confidence and semantic
   name-quality reads, but `RepairRead.semantic` was never populated on stored
   repairs, so history, issue detail, and the repair list showed none of it.
3. **Cloud-provider refusals were second-class:** a `GeminiProvider`
   `AIUnavailableError` carrying manual-review guidance was mapped to a generic
   error without persisting a `ManualReview` record; unexpected provider
   exceptions could escape as unhandled 500s.
4. **Rejected patches could be re-offered:** `find_identical` returned rejected
   rows, so re-requesting the same prompt silently resurrected a patch the user
   had rolled back.
5. **No rollback action:** there was no reject endpoint or UI control.
6. **UI opacity:** safety, confidence, and the five independent verification
   dimensions were not surfaced; refusal errors did not show missing evidence,
   affected elements, or the recorded Manual Review id.

---

## 2. Root causes addressed

| Root cause | Fix |
|---|---|
| `backend.app` vs `app` import mismatch | Corrected imports in `backend/app/schemas/repair.py` |
| Semantic/confidence data dropped on read paths | `repair_service.list_for_issue` and `issue_service.get_detail` now accept `settings` and recompute the semantic read for stored repairs; routes pass `settings` through |
| Provider refusals not persisted | `_persist_refusal_manual_review` is now invoked for cloud providers too, and unexpected provider exceptions map to a structured `AI_UNAVAILABLE` (503) instead of an unhandled error |
| Rejected repairs treated as duplicates | `suggest()` skips `status == "rejected"` rows in `find_identical`, so a rolled-back patch is never re-offered; canonical dedup already excluded rejected/failed rows from conflict checks |
| No reject/rollback path | New `POST /api/v1/repairs/{repair_id}/reject` + `rejectRepair()` client + "Reject this patch" action; rejected patches block preview/apply/verify in the UI |
| Unexplained confidence | New `SafetyConfidenceCard` renders the five independent dimensions (evidence completeness, strategy applicability, patch safety, semantic verification, browser verification) with per-dimension notes — never a combined "AI score" |
| Partial verification risk | `VerificationSummary` now lists each semantic check individually; `PARTIALLY_VERIFIED` keeps its own badge and is never rendered as success |
| Refusal errors lacked actionable detail | `GenerateNotice` parses `refusal_category`, `missing_evidence`, `affected_elements`, `recommended_action`, and `manual_review.id`, and links to the Manual Review panel |

---

## 3. Exact files changed (Phase 3)

**Backend**
- `backend/app/schemas/repair.py` — fixed `backend.app` imports; added
  `RepairAssessmentRead` and `assessment` on `RepairSemanticRead`.
- `backend/app/repair/confidence_integration.py` — populates the five
  assessment dimensions on `RepairSemanticRead`.
- `backend/app/services/repair_service.py` — `list_for_issue(..., settings)`
  recomputes semantic reads; `suggest()` skips rejected rows in
  `find_identical`; cloud-provider `AIUnavailableError` persists Manual Review;
  unexpected provider exceptions map to `AI_UNAVAILABLE` 503.
- `backend/app/services/issue_service.py` — `get_detail(..., settings)` applies
  the same semantic-read recomputation for issue-detail repairs.
- `backend/app/api/routes/repairs.py` — passes `settings` to
  `list_for_issue`; new `POST /repairs/{repair_id}/reject` route.
- `backend/app/api/routes/issues.py` — passes `settings` to `get_detail`.
- `backend/tests/test_phase3_repair_studio.py` — **new**, 13 tests.

**Frontend**
- `frontend/src/api/types.ts` — `RepairSemantic`, `RepairAssessment`,
  `SemanticNameRead`, `ManualReviewGuidance`, `semantic` on `Repair`,
  `semantic_outcome`/`semantic_checks` on `VerificationEvidence`.
- `frontend/src/api/repairs.ts` — `rejectRepair()`.
- `frontend/src/components/repair/SafetyConfidenceCard.tsx` — **new**.
- `frontend/src/components/repair/RepairStepRail.tsx` — extracted step rail;
  added the `safety` step (8 steps total).
- `frontend/src/components/repair/RepairWorkspace.tsx` — safety section,
  reject handler, refusal-detail notice, meta-viewport evidence panel,
  Manual Review panel wiring, renumbered steps.
- `frontend/src/components/verify/VerificationSummary.tsx` — semantic-check
  breakdown and outcome badge.
- `frontend/src/components/repair/ManualReviewPanel.tsx` — `refreshToken` prop
  so refusals refresh the visible review history.

---

## 4. Real test results

| Suite | Result |
|---|---|
| `backend/tests` (full) | **675 passed, 1 warning in 557.07s**, exit `0` |
| `test_phase3_repair_studio.py` (new) | **13 passed** in ~4s |
| Targeted repair/manual-review/meta-viewport set | **146 passed** in 88.23s |
| `benchmark/phase5d_eval.py --engine chromium --channel chrome` | exit `0`; Chrome `159.0.8154.110`, axe `4.14.1` |
| Frontend `tsc --noEmit` | passed, exit `0` |
| Frontend `npm run build` | passed, `✓ built in 5.41s`, exit `0` |

Notes:

- The full suite now passes **675/675**. Earlier phases recorded one
  environmental failure (`test_phase4b.py` Firefox launch in the restricted
  terminal); it did not recur in this run. The Firefox limitation is preserved
  as an environmental caveat, not a code defect.
- No existing test was weakened or removed.

---

## 5. False-positive / false-refusal measurements

**Phase 5D independent evaluation (real Chrome, 32 unseen fixtures, 41 labelled
checks, 26 repair specs × 3 repeats):**

- Detection: precision **1.0**, recall **0.8462**, F1 **0.9167**
  (TP 22, FP 0, FN 4, TN 13; recall 95% CI 0.6647–0.9385).
- Repair intelligence: **11 correct repairs, 1 incorrect repair,
  14 correct refusals, 0 incorrect refusals, 0 new violations,
  26/26 repeatable.**
- Refusal rate and false-positive rate are therefore measured separately:
  false positives = 0; incorrect refusals = 0; the single incorrect repair is
  reported honestly rather than smoothed over.

**New adversarial coverage (`test_phase3_repair_studio.py`, 13 tests):**
generic `aria-label` flagged for review, truncated markup refused,
conflicting labels refused (`unsafe_automatic_repair`), broken
`aria-labelledby` never borrows other nodes' evidence, hidden elements do not
leak visible text, already-correct elements are not re-patched, multi-node
evidence isolation, reject idempotency, rejected-patch non-resurrection,
assessment dimensions on generate + history reads, cloud-provider refusal
persistence, and provider-error mapping.

---

## 6. Deduplication results

- Identical prompt → stored repair returned (`created=False`), verified by
  existing API tests and re-verified after the rejected-row fix.
- Rejected repairs are excluded from `find_identical` resurrection **and** from
  canonical conflict signatures; a new attempt after rejection creates a fresh
  row (asserted: `repairs` count = 2 after reject + regenerate).
- Canonical signature comparison is attribute-order-insensitive and
  target-sensitive (existing `test_day5_adversarial.py` coverage, still green).

---

## 7. Performance measurements

Measured on the seeded Phase 3 fixture (SQLite, `NullProvider`, warm path;
20–50 iterations, Windows dev machine):

| Operation | Result |
|---|---|
| Repair generation (`suggest`, incl. context build, strategy, dedup, semantic read) | min 28.7 ms, median 37.5 ms, max 61.0 ms |
| `list_for_issue` (with semantic recompute) | ~37.0 ms avg over 50 reads |
| `issue_service.get_detail` (with semantic recompute) | ~31.4 ms avg over 20 reads |

No optimization was applied: these latencies are already small, the semantic
recompute is O(nodes) per repair, and no measurement justified a cache or
query change. Duplicate API calls were already prevented by prompt-hash
deduplication and the frontend's single-flight generate handler.

---

## 8. Before / after screenshots

Not captured in this phase. The Repair Studio changes are structural (new
Safety & Confidence section, refusal detail, reject action, semantic-check
breakdown); no pixel-level visual regression was measured. The production
build and typecheck pass, and the sandbox preview path is unchanged. Manual
UI captures should be taken in a follow-up if required for sign-off.

---

## 9. Known limitations

- Semantic/confidence recomputation on read paths adds ~30–37 ms per issue
  detail/list call; acceptable at current scale, revisit if repair lists grow.
- The single Phase 5D "incorrect repair" and 4 detection FN are unchanged
  dataset characteristics, not regressions introduced here.
- Firefox sandbox verification retains its environmental limitation in
  restricted terminals (historical note; the full suite passed this run).
- `semantic.assessment` is `null` for repairs stored before this phase until
  the read-path recompute runs — the UI shows an explicit "no assessment"
  fallback rather than inventing values.
- Gemini remains optional; deterministic repairs are never sent to it, and
  refusal guidance sets `gemini_relevant` so the UI does not recommend it
  when the captured DOM itself lacks evidence.

---

## 10. Protected-file SHA-256 verification

Frozen datasets and evaluation manifests are unchanged. Verified hashes
(Phase 3 run, 2026-12-21):

| File | SHA-256 |
|---|---|
| `benchmark/baseline.frozen.v1.json` | `e7c33ec5720b51e42761ef6ade7277ab6ce28dfd696e5761a435925c841372ea` |
| `benchmark/dataset.frozen.v1.json` | `a81f6a76dbde5bad9a87af7391cfe360d9634e7d6875cb944dd11dd781582986` |
| `benchmark/baseline.json` | `523f7bfdaf43b3b985699c45fcc7e333b46f79dd73ffff9fcaaa2d846bf8c06d` |
| `benchmark/dataset.json` | `ede09edc225a67d53a082a2d7c3d7579b2afbff91fa7f1d4254e4a64c505a2f2` |
| `benchmark/interaction_dataset.json` | `fa847ca57388b272af489254d164a263f1db8bbcd1b49252292dedba4f5a5095` |
| `benchmark/phase4_eval_dataset.json` | `cb1906ea88b7559ca7c79674a68354f1e3a3feabe38b1cd4bcc971a14d40c424` |
| `benchmark/phase5d_eval_dataset.json` | `83e257f850c250efc638aa443725ef41c89364c10753e5a19c706c8612afdcad` |
| `benchmark/phase4b_eval_manifest.json` | `b7e58c6b2b589f16a5578348a5c5bd971a389220d2d717564d35f66dfea23d33` |

`phase4_eval_dataset.json` and `phase5d_eval_dataset.json` match the hashes
recorded in `IMPLEMENTATION_REPORT.md`. Fixture directories intact:
`benchmark/fixtures` (48 files), `benchmark/interaction_fixtures` (30),
`benchmark/phase4_eval_fixtures` (15), `benchmark/phase5d_eval_fixtures` (32).
No frozen dataset, ground-truth label, Phase 5A artifact, CSP, SSRF, or sandbox
boundary was modified.

---

**STOP — Phase 3 complete. Phase 4 was not started.**
