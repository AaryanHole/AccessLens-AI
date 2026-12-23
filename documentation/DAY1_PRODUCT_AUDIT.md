# AccessLens AI — Phase 1 Deep Architecture Audit & Product Redesign Blueprint

**Date:** 2026-12-20  
**Project:** `C:\SlayHacks_AccesslensAI`  
**Audit Mode:** Read-only (zero backend/frontend code, database, or benchmark modifications).  
**Baseline State Audited:** Post-Day 5 & Phase 5C.2 Repair Incident runtime verification (`640 passed, 1 failed` backend — sole failure Playwright Firefox in restricted Windows terminal sandbox; frontend `typecheck` & `build` passing; live Google Chrome `159.0.8154.110` verified).

---

## 1. Executive Summary

AccessLens AI has a strong safety and evidence foundation: SSRF URL/network guards, an isolated `axe-core` `4.14.1` sandbox with nonce CSP (`default-src 'none'`), an offline-first `RepairStrategyEngine` (`NullProvider`) with optional `GeminiProvider`, a `ManualReview` persistence & append-only audit history workflow, and a semantic verification engine (`verification_engine.py`).

However, a deep read-only audit of the current codebase and live runtime behavior reveals **five high-impact reliability and UX defects** that must be resolved before AccessLens AI is competition-ready:

1. **High — Partial verification promotes `Repair.status` to `"verified"` (`backend/app/services/verify_service.py:579-583`):** `set_status(session, repair, "verified" if status in {"pass", "partial"} else "failed")` marks `partial` / `PARTIALLY_VERIFIED` / `MANUAL_REVIEW` outcomes as `"verified"` in the `repairs` table.
2. **High — `VerificationRead` / `GET /repairs/{id}/verifications` omits top-level `semantic` summary:** Live runtime verification (`task-906`) confirmed `VER_SEMANTIC: None` on `GET /api/v1/repairs/{id}/verifications` even when `evidence.semantic_outcome` is stored in `evidence_json`.
3. **High — `canonical_patch_signature()` omits `target_selector` and `repair_service.suggest()` deduplicates before context enrichment (`backend/app/repair/deduplication.py:16-26`, `backend/app/services/repair_service.py:298-305`):** Identical markup across distinct selectors hashes identically, and `find_identical()` keys on prompt text before `document.html` enrichment changes are accounted for.
4. **High — Monolithic `RepairWorkspace.tsx` (1,613 lines) & 10-stage UX gaps:** While refusal handling was recently improved, `RepairWorkspace.tsx` remains 1,613 lines, and the 10-stage Repair Studio workflow (Select → Problem → Evidence → Proposed Repair → Confidence/Risks → Sandbox Preview → Before/After → Explicit Apply Confirmation → Independent Verification → Manual Review) is split across long scrolling sections with no explicit confirmation gate before apply and no dedicated sidebar route for Manual Reviews.
5. **High — Dashboard client-side scan scoping & information hierarchy (`frontend/src/pages/DashboardPage.tsx:94,133-143`, `frontend/src/components/dashboard/InsightsPanel.tsx`):** `DashboardPage.tsx` fetches `fetchScans({ limit: 100 })` on every mount and filters by `days` and `severity` client-side (silently truncating once >100 scans exist), and `InsightsPanel.tsx` still uses static per-rule `RECOMMENDATIONS` strings instead of issue/evidence-grounded guidance.

---

## 2. Complete Architecture Map

### End-to-End Workflow Trace

`Scan → Detection → Issue → Evidence → Repair Strategy → AI/Offline Explanation → Preview → Sandbox → Apply → Verification → Manual Review`

1. **Scan & Detection (`api/routes/scans.py` → `services/scan_runner.py` → `scanner/url_guard.py`, `browser.py`, `axe_runner.py`):**
   - Validates target URL against SSRF (`url_guard.py`, `network_guard.py`), launches Playwright Chrome/Chromium (`browser.py`), captures DOM (`page_capture.py` → `evidence/<scan_id>/document.html`) and node screenshots (`evidence.py`), and runs pinned `axe-core` `4.14.1` (`axe_runner.py`) + deterministic/interaction pipelines (`deterministic*.py`, `interaction*.py`).
2. **Issue & Evidence (`models/issue.py`, `repositories/issues.py`, `services/issue_service.py`):**
   - Stores `Issue` + ordered `IssueNode`s (`target_selectors`, `html_snippet`, `failure_summary`, `bounds`, `screenshot_path`).
3. **Repair Strategy (`api/routes/repairs.py` → `services/repair_service.py` → `repair/context.py` → `repair/strategy_engine.py`):**
   - `build_repair_request()` loads up to `MAX_NODES = 8` nodes and completes truncated snippets from `document.html`.
   - `build_multi_node_context()` enriches target + sibling/parent/landmark/label context.
   - `NullProvider` delegates to `RepairStrategyEngine.generate_repair()` (or `GeminiProvider` optionally generates a draft, gated by `ai/validators.py::validate_repair()`).
   - **Refusal path:** `AIUnavailableError` triggers `_persist_refusal_manual_review()` using an isolated `AsyncSession` (`AsyncEngine(session.get_bind())`) so caller session state is not committed, then returns HTTP `503` with `refusal_category`, `gemini_relevant`, `missing_evidence`, and `manual_review.id`.
4. **AI / Offline Explanation (`services/explain_service.py`, `ai/providers/null_provider.py`):**
   - Produces evidence-grounded 7-part explanations (what was detected, affected element, why it matters, supporting evidence, uncertainty, next action, verification steps).
5. **Preview, Sandbox, Apply & Independent Verification (`services/verify_service.py`, `scanner/sandbox.py`, `repair/verification_engine.py`):**
   - `sandbox_preview()` sanitizes `document.html`, applies `SandboxPatch` in an isolated Playwright context (`set_content`, nonce CSP, network blocked), and returns before/after HTML.
   - `verify()` runs two `axe-core` passes (`before` + `after`), computes `regressions`, invokes `verify_semantic_repair()` (`VERIFIED` / `PARTIALLY_VERIFIED` / `FAILED` / `MANUAL_REVIEW`), and persists `Verification`.
6. **Manual Review (`api/routes/manual_reviews.py`, `services/manual_review_service.py`, `repositories/manual_review.py`, `ManualReviewPanel.tsx`):**
   - Persists `ManualReview` + append-only `ManualReviewHistory` with enforced state transitions (`pending` → `in_progress`/`closed`, `in_progress` → `awaiting_evidence`/`resolved`/`closed`, `resolved` → `closed`).

### Where Information Is Lost, Duplicated, or Misclassified

| Stage | Defect (Verified vs Hypothesis) | Severity | Exact Location |
|---|---|---|---|
| Verification status persistence | **Verified:** `Repair.status` is set to `"verified"` when `Verification.status == "partial"`. | **High** | `backend/app/services/verify_service.py:579-583` |
| Verification API response | **Verified:** `GET /repairs/{id}/verifications` returned `semantic: None` in live Chrome runtime probe (`task-906`). | **High** | `backend/app/repositories/repairs.py`, `backend/app/schemas/repair.py` |
| Patch deduplication | **Verified:** `canonical_patch_signature()` hashes `patch_kind|tag|attrs|text` without `target_selector`; `find_identical()` runs before `enriched_context` comparison. | **High** | `backend/app/repair/deduplication.py:16-26`, `backend/app/services/repair_service.py:298-305` |
| Dashboard scan scoping | **Verified:** `DashboardPage` calls `fetchScans({ limit: 100 })` and slices/filters by `days`/`severity` client-side. | **High** | `frontend/src/pages/DashboardPage.tsx:94,133-143` |
| Dashboard insights | **Verified:** `InsightsPanel` falls back to static `RECOMMENDATIONS[rule_id]` strings. | **Medium** | `frontend/src/components/dashboard/InsightsPanel.tsx:9-34` |
| Navigation & triage | **Verified:** `NAV_SECTIONS` has no Manual Reviews queue route/badge despite backend `pending-count` endpoint. | **Medium** | `frontend/src/lib/nav.ts:27-47` |
| SPA console 404 | **Verified:** Live Chrome navigation logged `Failed to load resource: 404 (Not Found)`. | **Low** | `frontend/index.html` / `backend/app/core/spa.py` (hypothesis: missing `/favicon.ico` or static asset) |

---

## 3. Repair Studio Root-Cause Analysis (12 Audit Questions)

1. **Why repairs fail or get refused:** Conservative `RepairStrategyEngine` (`HUMAN_REVIEW_STRATEGIES`) refuses when DOM evidence is missing (e.g., `<a href="#section-2"><span aria-hidden="true">→</span></a>` in `smoke` scan `52147d2413cd4a17baf5018924de4575` has no visible text or label) or automatic mutation risks breaking author intent (e.g., `refuse_landmark_context`, `refuse_multiple_labels`). Refusal-to-ManualReview persistence is now fixed via isolated `AsyncSession` in `repair_service.py`.
2. **Multi-node processing:** `build_repair_request()` passes `MAX_NODES = 8` nodes and `build_multi_node_context()` inspects all supplied nodes (`repair_service.py:294-296`). However, `verify_service.py:46,517` only passes `sorted(issue.nodes)[0]`'s selector to `apply_patch_to_document` and `verify_semantic_repair`, so multi-node patches cannot target distinct selectors independently during verification.
3. **Cross-element evidence mixing:** `build_multi_node_context()` separates target vs sibling nodes, but `canonical_patch_signature()` (`deduplication.py:16-26`) does not include `target_selector`, risking signature collision if two distinct elements on the same issue receive identical replacement HTML.
4. **Duplicate repair suggestions:** `repair_service.py:381-390` deduplicates via `canonical_patch_signature()` across `existing_repairs`. However, `find_identical()` (line 303) checks `prompt_fingerprint` *before* `enriched_context`, and `detect_conflicting_patches()` only appends a caveat string rather than blocking or surfacing a structured conflict badge.
5. **Conflicting patches reaching the user:** **Verified gap (Medium):** `detect_conflicting_patches()` (`repair_service.py:391-403`) appends `"Conflicts with stored repair ..."` to `draft.caveats`, which still creates and returns a `201` `Repair` row (`status="suggested"`). The UI does not highlight conflict warnings distinctly from normal caveats.
6. **Unnecessary retry of refused repairs:** **Fixed for evidence/safety refusals:** `RepairErrorBanner` (`RepairWorkspace.tsx`) now hides `"Try again"` when `refusal_category` is `"insufficient_evidence"` or `"unsafe_automatic_repair"`, and `_persist_refusal_manual_review()` reuses existing non-closed `ManualReview` records.
7. **Generic/repetitive AI explanations:** Fixed in `NullProvider.explain()` (7-part evidence-grounded structure), though `InsightsPanel.tsx` on the Dashboard still uses static per-rule templates.
8. **Gemini recommended on insufficient evidence:** **Fixed:** `strategy_engine.py` sets `gemini_relevant=False` on `HUMAN_REVIEW_STRATEGIES` refusals and `RepairErrorBanner` explicitly explains Gemini is not relevant.
9. **Semantic verification rejecting incomplete repairs:** `verification_engine.py` checks `VERIFIED`, `PARTIALLY_VERIFIED`, `FAILED`, and `MANUAL_REVIEW` (including generic names `"action"`, `"button"`, etc.). **Verified defect (High):** `verify_service.py:582` still sets `Repair.status = "verified"` when `Verification.status == "partial"`, and `to_verification_read()` does not expose top-level `semantic` cleanly in `GET /repairs/{id}/verifications`.
10. **Sandbox preserving unrelated DOM:** Enforced by `verification_engine.py` (`preservation_ok`) and `apply_patch_to_document()`.
11. **Failed repairs & verification regressions clarity:** `VerificationSummary.tsx` renders semantic outcome badges and regression tables, but `RepairWorkspace.tsx` (1,613 lines) mixes step navigation, generation, preview, apply, and verification in one component without an explicit confirmation step before applying or clear separation of the 10 stages.
12. **Manual Review connection to refusals:** **Fixed & verified in Chrome:** Refusals commit a `ManualReview` record via isolated `AsyncSession` and link to `#manual-review-panel`. Remaining gap: no global Manual Reviews queue page/sidebar badge.

---

## 4. Dashboard UX Assessment & Reconstruction Blueprint

### Current Weaknesses
- **Visual hierarchy & density:** `DashboardPage.tsx` stacks a system status bar, 5 uniform KPI cards, 5 charts, `InsightsPanel`, and `RecentScansCard` vertically without prioritizing actionable triage (unresolved critical/serious findings + pending Manual Reviews).
- **Client-side truncation:** `fetchScans({ limit: 100 })` (`DashboardPage.tsx:94`) silently drops older scans in 30/90-day windows once >100 scans exist.
- **Navigation gap:** `Sidebar.tsx` (`lib/nav.ts`) lacks a `Manual Reviews` queue link/badge despite `/api/v1/manual-reviews/pending-count` already existing.
- **Good foundations to reuse:** `KpiCard`, `ScoreTrendChart`, `SeverityBarChart`, `TopRulesChart`, `CategoryDonut`, `ResolutionBar`, `RecentScansCard`, `StatusDot`, `Skeleton`, `EmptyState`, `ErrorState`, and `a11y.css` focus/reduced-motion tokens.

### Proposed Dashboard Layout (SaaS-Grade, Evidence-Driven)
1. **Top Action & Health Strip:** Live API/DB/Browser (dynamic `health.browser.status` + engine, zero hardcoded browser names)/AI Provider status + primary `Start a scan` CTA + time-range selector (`7d / 30d / 90d`).
2. **Tier 1 KPI Row (4 high-signal cards):**
   - **Verified Repair Rate** (`verified_repair_rate` — strictly `status == "pass"` & `new_violations == 0`).
   - **Open Critical & Serious** (`open_critical_serious`).
   - **Pending Manual Reviews** (`pending_manual_reviews` — deep-links to Manual Review queue).
   - **Average Accessibility Score** (`avg_score` + `score_delta`).
3. **Tier 2 Triage & Trends Grid:**
   - Left (8 cols): **Accessibility Score & Issue Trend** (`ScoreTrendChart`) + **Top Failing Rules** (`TopRulesChart` with direct `"Open in Repair Studio"` action).
   - Right (4 cols): **Action Queue** (Pending Manual Reviews + Unverified Critical/Serious findings) + **Severity Distribution** (`SeverityBarChart`).
4. **Tier 3 Recent Scans Table:** Server-filtered/paginated `GET /api/v1/scans` (no client-side `limit=100` truncation).

---

## 5. Duplicate & False-Positive Analysis

| Risk | Current Safeguard | Remaining Gap | Severity | Measurable Acceptance Criterion |
|---|---|---|---|---|
| Duplicate repairs for identical patch | `canonical_patch_signature()` | Omits `target_selector`; `find_identical()` runs before context check | **High** | Including `target_selector` ensures 0 cross-element collisions and 1 canonical `Repair` per `(issue_id, target_selector, canonical_signature)`. |
| Conflicting patches stored silently | `detect_conflicting_patches()` adds caveat string | No structured `conflicts` field in `RepairRead`; UI doesn't warn clearly | **Medium** | `RepairRead.conflicts` exposes structured conflict IDs/attributes; UI shows explicit conflict alert. |
| Partial verification marked `"verified"` | `verify_semantic_repair()` returns `PARTIALLY_VERIFIED` | `verify_service.py:582` sets `Repair.status = "verified"` for `partial` | **High** | `Repair.status` becomes `"partial"` (or `"needs_review"`), never `"verified"`, unless `status == "pass"` and `semantic.outcome == "VERIFIED"`. |
| Generic accessible names | `_EXTRA_GENERIC_NAMES` in `verification_engine.py` | Must stay synced with `strategy_engine.py` `_usable_name()` | **Low** | Single shared `GENERIC_NAMES` constant used by both `strategy_engine.py` and `verification_engine.py`. |

---

## 6. Sandbox Reliability Assessment

- **Strengths:** `sandbox.py` enforces `sanitize_document()`, nonce CSP (`default-src 'none'; script-src 'nonce-...'`), `set_content()` with zero network requests, and `axe-core` `4.14.1` before/after comparison.
- **Weaknesses:**
  1. `verify_service.py:517` only targets `sorted(issue.nodes)[0]`'s selector; multi-node issues cannot verify sibling nodes independently.
  2. `apply_patch_to_document` runs once in `sandbox_preview` and again in `verify` (two-pass Chrome verification median `2097.86 ms` vs `568.24 ms` preview).
  3. Playwright bundled Firefox fails to launch in the restricted Windows terminal sandbox (`test_phase4b.py::test_chromium_and_firefox_engines_run_the_sandbox`), though Google Chrome `159.0.8154.110` and bundled Chromium pass.

---

## 7. Performance Bottleneck Analysis (Measured Day 1 vs Day 5)

| Metric | Day 1 Baseline | Day 5 Measured | Bottleneck / Recommendation |
|---|---|---|---|
| `GET /api/v1/analytics/overview?days=30` | `67.77 ms` | `58.26 ms` (N=5 median) | Consolidated `Scan` query helped (-14%); still runs separate queries for severity, rules, principles, resolved_issues, manual_reviews. |
| `GET /api/v1/scans?limit=100` (Dashboard) | `11.80 ms` | `38.62 ms` (N=5 median) | Dashboard fetches 100 rows client-side; replace with server-side `limit=10` + filter params. |
| Chrome two-pass verification | `1007.57 ms` (1-pass) | `2097.86 ms` (N=3 2-pass) | Reuse sanitized baseline `before` `SandboxScan` or skip redundant screenshot encoding when preview already ran, while keeping 2-pass `axe-core` rigor. |
| Frontend `index-*.js` bundle | `363.81 kB` | `372.63 kB` (`118.48 kB` gzip) | `RepairStudioPage` is `73.82 kB`; splitting `RepairWorkspace.tsx` (1,613 lines) into stage subcomponents improves maintainability and lazy-loading. |

---

## 8. Security Assessment

- **Preserved & Verified:**
  - SSRF Gates 1–2 (`url_guard.py`) block private/loopback/metadata/CGNAT/NAT64/6to4 IPs on resolved addresses.
  - `network_guard.py` aborts external requests in sandbox contexts.
  - `sandbox.py` strips `<script>`, `<iframe>`, `<object>`, `<embed>`, `<link>`, `on*` handlers, `srcdoc`, `javascript:` URLs, and enforces strict nonce CSP.
  - `middleware.py` sets `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, `frame-ancestors 'none'`, and optional `BearerAuthMiddleware`.
  - **No security relaxations** are proposed.

---

## 9. Exact Files & Functions Requiring Changes (Future Phases)

| File | Function / Component | Change Needed | Priority |
|---|---|---|---|
| `backend/app/services/verify_service.py` | `verify()` (lines 579-583) | Do not set `Repair.status = "verified"` when `status == "partial"`; expose `semantic` in `VerificationRead`. | **High** |
| `backend/app/repositories/repairs.py` | `to_verification_read()` | Populate `semantic` from `evidence_json["semantic_checks"]` / `semantic_outcome`. | **High** |
| `backend/app/repair/deduplication.py` | `canonical_patch_signature()`, `detect_conflicting_patches()` | Include `target_selector` in signature; return structured conflict details. | **High** |
| `backend/app/services/repair_service.py` | `suggest()` | Include `target_selector` in canonical deduplication and attach structured conflicts. | **High** |
| `backend/app/schemas/repair.py` | `RepairRead`, `VerificationRead` | Add `conflicts: list[str]` (or structured) and `semantic: SemanticVerificationRead | None`. | **High** |
| `frontend/src/components/repair/RepairWorkspace.tsx` | `RepairWorkspace` (1,613 lines) | Modularize into 10-stage components with explicit before/after review & apply confirmation gate. | **High** |
| `frontend/src/pages/DashboardPage.tsx` | `DashboardPage` | Server-scoped recent scans (`limit=10`), 4-card Tier 1 KPIs, Action Queue for Manual Reviews & Critical/Serious issues. | **High** |
| `frontend/src/components/dashboard/InsightsPanel.tsx` | `InsightsPanel` | Replace static `RECOMMENDATIONS` map with data-driven links to affected issues/Manual Reviews. | **Medium** |
| `frontend/src/lib/nav.ts` & `App.tsx` | `NAV_SECTIONS` | Add Manual Reviews queue route/badge using `/api/v1/manual-reviews/pending-count`. | **Medium** |

---

## 10. Prioritized Recommendations

1. **[High] Fix `Repair.status` partial promotion & `VerificationRead.semantic` serialization** (`verify_service.py`, `repositories/repairs.py`, `schemas/repair.py`).
2. **[High] Include `target_selector` in `canonical_patch_signature()` & surface structured patch conflicts** (`deduplication.py`, `repair_service.py`).
3. **[High] Modularize `RepairWorkspace.tsx` around the 10-stage workflow** with explicit confirmation before apply and clear 7-state outcome badges (`Verified`, `Partially verified`, `Failed semantic verification`, `Unsafe automatic repair`, `Insufficient evidence`, `AI provider unavailable`, `Manual review required`).
4. **[High] Reconstruct `DashboardPage.tsx` around actionable engineering triage** (remove `limit=100` client-side scan fetching, surface Pending Manual Reviews & Open Critical/Serious queue, add Manual Reviews nav badge).
5. **[Medium] Eliminate the `404` console error on static load & optimize `verify()` baseline reuse** without weakening 2-pass `axe-core` or sandbox CSP.

---

## 11. Proposed Frontend Component Architecture

- **`DashboardPage.tsx`**:
  - `SystemStatusStrip` (dynamic browser/API/DB/provider)
  - `DashboardKpiGrid` (Verified Repair Rate, Open Critical & Serious, Pending Manual Reviews, Avg Score)
  - `ActionQueueCard` (Pending Manual Reviews + Unverified Critical/Serious)
  - `ScoreTrendChart` + `TopRulesChart` + `SeverityBarChart`
  - `RecentScansCard` (server-paginated `limit=10`)
- **`RepairWorkspace.tsx` (decomposed into `components/repair/`)**:
  - `RepairStepRail.tsx` (10-stage progress & anchor rail)
  - `IssueEvidencePanel.tsx` (Stages 1–3: Scan/Issue selector, Problem summary, Captured DOM & node evidence)
  - `RepairStrategyPanel.tsx` (Stages 4–5: Strategy selection, Proposed patch, Confidence/Risks/Conflicts, or `RefusalPanel` for Insufficient Evidence / Unsafe Auto-Repair / Provider Unavailable)
  - `SandboxComparePanel.tsx` (Stages 6–8: Isolated Sandbox Preview, Before/After Diff & Visual Pane, Explicit Apply Confirmation)
  - `VerificationSummary.tsx` (Stage 9: 2-pass `axe-core` + Semantic Verification outcome)
  - `ManualReviewPanel.tsx` (Stage 10: Persistent Manual Review triage, notes, status transitions, audit history)

---

## 12. Measurable Acceptance Criteria

- `Repair.status` is `"verified"` **only** when `Verification.status == "pass"` and `semantic_outcome == "VERIFIED"` (`0` partial repairs marked `"verified"`).
- `GET /api/v1/repairs/{id}/verifications` returns populated `semantic` metadata whenever `evidence_json` contains `semantic_checks`.
- `canonical_patch_signature()` distinguishes patches across different `target_selector`s (`0` cross-element collisions).
- `DashboardPage` makes `0` `limit=100` client-side scan queries; all KPIs match backend SQL aggregates.
- `RepairWorkspace.tsx` is decomposed below `400` lines per component with `0` `axe-core` WCAG 2.1 AA violations in Google Chrome.
- All protected frozen datasets, baselines, manifests, and Phase 5A reports retain identical SHA-256 hashes.

---

## 13. Risks & Dependencies

- **Protected artifacts:** Never modify `dataset.frozen.v1.json`, `baseline.frozen.v1.json`, `phase4b_eval_manifest.json`, `phase5a-*`, or historical benchmark reports.
- **SQLite concurrency:** WAL mode + `busy_timeout=5000` is active; isolated `AsyncSession` for refusal `ManualReview` writes must remain brief to avoid write-lock contention.
- **Firefox in restricted Windows terminal:** Playwright Firefox remains blocked by the restricted terminal sandbox (`test_phase4b.py::test_chromium_and_firefox_engines_run_the_sandbox`); Google Chrome (`channel="chrome"`) and bundled Chromium remain primary verification targets.

---

## 14. Suggested Implementation Sequence (Awaiting Approval)

- **Phase 2 (Backend Integrity & Verification):** Fix `verify_service.py` partial-status promotion, `VerificationRead.semantic` serialization, `canonical_patch_signature()` selector scoping, and structured conflict exposure + regression tests.
- **Phase 3 (Repair Studio 10-Stage Modularization):** Decompose `RepairWorkspace.tsx` into stage components with explicit before/after confirmation and 7-state outcome clarity.
- **Phase 4 (Dashboard & Navigation Reconstruction):** Reconstruct `DashboardPage.tsx`, add Manual Reviews queue/nav badge, and replace `fetchScans({ limit: 100 })` with server-scoped queries.
- **Phase 5 (Chrome E2E, Performance & Protected Integrity Verification):** Full Google Chrome WCAG 2.1 AA + E2E verification, median latency comparison against Day 1/Day 5 baselines, and full regression suite.
