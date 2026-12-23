# PHASE 6 — Repair Preview Authenticity Audit

**Project:** `C:\SlayHacks_AccesslensAI`
**Scope:** AI Repair Studio → "Preview Repair" (`POST /api/v1/repairs/{id}/sandbox-preview`)
**Date:** 2026-12-22
**Verdict:** The preview is **genuine**. Before/After are two real Chromium renderings of the
stored local copy of the captured page, produced by one browser pass, with the stored patch
applied in between. The "identical Before/After" the screenshot showed is the **`html-has-lang`
attribute repair**, which changes only the `lang` attribute on `<html>` and therefore cannot move
a single pixel. The defect was not a fake preview — it was that the UI gave no way to see the real
DOM-level change. §3 (DOM comparison), §4 (provenance fields) and §6 (honest UX states) were
implemented, and one real internal inconsistency was found and fixed.

---

## §1 — Complete preview pipeline (exact functions and files)

| # | Step | File · function |
|---|------|-----------------|
| 1 | Frontend action | `frontend/src/components/repair/RepairWorkspace.tsx` → "Preview in sandbox" `Button` → `onPreview` |
| 2 | API client | `frontend/src/api/repairs.ts` → `previewRepairInSandbox(repairId)` → `POST /api/v1/repairs/{id}/sandbox-preview` |
| 3 | API route | `backend/app/api/routes/repairs.py` → `preview_repair()` → `verify_service.sandbox_preview()` |
| 4 | Repair record | `verify_service.repair_service_get()` (repo `app/repositories/repairs.py`) + `_stored_draft()` (re-validates the stored patch with `app/ai/validators.py::validate_repair`) |
| 5 | Captured HTML | `verify_service._load_document()` → `app/scanner/evidence.py::safe_path()` reads `evidence/{scan_id}/{page.document_path}`; falls back to `sandbox.build_fallback_document(snippet)` only when the file is absent |
| 6 | Chromium sandbox render | `app/scanner/sandbox.py::render_patch_pair()` → `sanitize_document()` → `browser.new_context()` → `context.route("**/*", _abort_non_local)` → `page.set_content()` (no navigation) → `page.content()` (**before**) → `page.evaluate(_apply_script())` → `page.content()` (**after**) |
| 7 | Patch application | `app/scanner/sandbox.py::_apply_script()` — `css` appends `<style>`; `attribute` sets root `<html>` attributes; `markup` replaces `document.querySelector(selector).outerHTML`; `structure` replaces the whole document |
| 8 | Diff | `app/repair/verification_engine.py::dom_diff()` (shares `_collect_dom`/`_is_sandbox_meta` with the semantic engine) |
| 9 | Response | `app/schemas/repair.py::SandboxPreviewRead` (`before_html`, `after_html`, hashes, ids, `dom_comparison`, …) |
| 10 | Frontend display | `RepairWorkspace.tsx` → two `components/verify/SandboxFrame.tsx` (`<iframe srcDoc sandbox="">`) + `DomComparisonPanel` + `PreviewEvidence` |

Security controls in the render path (unchanged, still enforced): `sanitize_document()` strips
scripts/frames/handlers/`<link>`/refresh metas and injects `<meta charset>` + a strict CSP; every
non-`data:`/`about:`/`blob:` request is aborted at context level; `set_content` never navigates.

---

## §2 — Proof the preview is genuine

| Requirement | Result | Evidence |
|---|---|---|
| Original HTML from actual scan evidence | ✅ | `_load_document()` reads the stored `document.html`. The fallback shell (text `AccessLens repair sandbox`) is used **only** when the file is missing, and is identical on both sides — it never fabricates a "fixed" page. |
| Patch from the actual repair record | ✅ | `_stored_draft()` re-validates `repair.code_after`; `patch_id = sha256("{kind}:{selector}:{code}")[:16]`. |
| Patch applied to a separate local copy | ✅ | `page.set_content()` in a fresh context; no navigation, no URL, network aborted. |
| Resulting DOM contains the actual change | ✅ | `dom_comparison` reports changed/added/removed nodes with before→after attribute values (tests assert `lang`, `aria-label`, viewport `content`, text, `<style>`). |
| Original captured document unchanged | ✅ | Preview writes nothing to evidence (only `verify()` writes screenshots). Tests assert the verification history length is unchanged after a preview. |
| Browser renders the modified document | ✅ | `after_html` is `page.content()` from Chromium. |
| No hardcoded demo HTML silently substituted | ✅ | Grep of `frontend/src` for `outerHTML` / `dangerouslySetInnerHTML` / `applyPatch` / `mockPreview` / `demoPreview` → **no matches**. No static preview fixture exists in the backend preview path. |
| No frontend-only visual simulation | ✅ | Both panels are rendered from `preview.before_html` / `preview.after_html` returned by the API; there is no client-side patch application. |

**Internal inconsistency found and fixed (this audit):** the response previously returned
`before_html = sanitize_document(document)` (the *pre-serialization source*) while `after_html` was
the *Chromium-serialized* patched DOM, so the two hashes were not comparable and a no-op patch
produced *different* hashes. `sandbox_preview()` now returns `render.before_html` and
`render.after_html`, i.e. **both sides from the same browser pass**:
[verify_service.py](file:///c:/SlayHacks_AccesslensAI/backend/app/services/verify_service.py#L431-L436).

---

## §3 — Actual DOM comparison (added)

- `verification_engine.dom_diff()` builds a stable node path (`/html[0]/body[0]/button[1]`) for both
  documents, drops sandbox-injected metas, and returns **changed / added / removed** nodes with
  `path`, `tag`, `attributes[{name, before, after}]`, `text_before`, `text_after`, `total_changes`
  and `truncated`.
- Wire shape: `DomComparisonRead` / `DomNodeChange` / `DomAttributeChange` in
  [schemas/repair.py](file:///c:/SlayHacks_AccesslensAI/backend/app/schemas/repair.py#L139-L169).
- UI: `DomComparisonPanel` in
  [RepairWorkspace.tsx](file:///c:/SlayHacks_AccesslensAI/frontend/src/components/repair/RepairWorkspace.tsx#L1736-L1836)
  renders each changed node with `attribute: before → after`, plus added/removed elements and a
  truncation note. The panel also carries the **target selector** and the **patch id** (provenance).
- The response already contains the **full original `before_html` and modified `after_html`**.
- **Attribute-only patches are explained, not hidden:** when the patch changes semantics without
  changing appearance, the UI shows an explicit notice: *"This patch changes accessibility semantics
  (an attribute or ARIA value) but not the rendered appearance, so the Before and After panels look
  identical on purpose. The exact change is in the DOM comparison below."*
  ([RepairWorkspace.tsx](file:///c:/SlayHacks_AccesslensAI/frontend/src/components/repair/RepairWorkspace.tsx#L1386-L1393))

---

## §4 — Trustworthy screenshots / provenance

The preview deliberately does **not** present screenshots — it renders live HTML into sandboxed
iframes, so there is no possibility of an "illustrative screenshot" masquerading as a result. The
only screenshots in the product are produced by **verification** (`verify_service.verify()` →
`render_and_scan(..., screenshot_path=...)`), stored under `evidence/{scan_id}/verify-{repair_id}-{side}.png`
and served by the evidence endpoint. The acceptance tests fetch them and assert `image/png` with
non-trivial size, so they are real browser captures, not fixtures.

For the preview, `SandboxPreviewRead` now carries the fields required to check the rendering rather
than trust it, and `PreviewEvidence` displays them:

| Field | Meaning |
|---|---|
| `scan_id` | which scan's captured page was used |
| `repair_id` | which repair record |
| `patch_id` | `sha256(kind:selector:code)[:16]` — changes if the patch text changes |
| `browser_version` | the **actual** browser build (`BrowserManager.version`) |
| `preview_at` | UTC timestamp of the render |
| `before_hash` / `after_hash` | SHA-256 of each returned document |
| `patch_applied` | whether `_apply_script` reported success |

The UI notes that re-running an unchanged patch reproduces the hashes, and a different hash means
the patch or the captured page changed.

---

## §5 — Adversarial test results

New module: [backend/tests/test_preview_authenticity.py](file:///c:/SlayHacks_AccesslensAI/backend/tests/test_preview_authenticity.py)
— real Chromium, real `POST /api/v1/repairs/{id}/sandbox-preview`, **12 tests, all passing**.

| Scenario | Test | Key assertions |
|---|---|---|
| Attribute-only (`lang`) | `test_attribute_only_lang_preview_changes_dom_but_not_pixels` | `document_changed=True`, `total_changes>0`, `visual_change_expected=False`, `lang` `None→"en"` |
| Hashes/identity derived, not faked | `test_hashes_and_patch_identity_are_derived_not_faked` | `before_hash == sha256(before_html)`, `after_hash == sha256(after_html)`, `patch_id` 16 hex, `browser_version` non-empty |
| Visible text change | `test_visible_text_change_is_flagged_as_visual` | text differs, `visual_change_expected=True` |
| ARIA-only change | `test_aria_only_change_touches_dom_without_pixels` | `total_changes>0`, `visual_change_expected=False`, `aria-label after="Save changes"` |
| Meta-viewport | `test_meta_viewport_preview_edits_the_meta_content` | `content` attr `…user-scalable=no → width=device-width` |
| Multi-element (CSS) | `test_css_multi_element_preview_adds_a_style_node` | `visual_change_expected=True`, `<style>` in `added_nodes` |
| Identical before/after | `test_identical_before_and_after_report_no_change` | `document_changed=False`, `total_changes==0`, `before_hash==after_hash` |
| Missing captured document | `test_missing_captured_document_falls_back_without_faking_a_change` | fallback shell used, real change still applied |
| Invalid stored patch | `test_an_invalid_stored_patch_is_refused` | `422`, code `AI_INVALID_OUTPUT`/`VERIFY_FAILED` |
| Missing patch target | `test_a_missing_patch_target_is_refused` | `422`, code `VERIFY_FAILED` |
| Rejected patch | `test_a_rejected_repair_still_previews_honestly` | reject → `status=rejected`; preview still reports the true DOM change |
| Sandbox failure (no Chromium) | `test_preview_without_chromium_is_unavailable` | `503`, code `VERIFY_FAILED` |

Notes: rejection is a workflow state, not a claim about the patch, so a rejected repair is still
previewable **honestly** (the sandbox re-validates the stored patch independently). A missing patch
target and an unsafe stored patch are hard refusals (422) rather than a green preview.

---

## §6 — UX states (deduplicated, honest)

The preview badge is gated on real response fields — it can never show a success state when the
patch was not applied or changed nothing
([RepairWorkspace.tsx](file:///c:/SlayHacks_AccesslensAI/frontend/src/components/repair/RepairWorkspace.tsx#L1284-L1294)):

| Condition | Badge | Body |
|---|---|---|
| `patch_applied == false` | `warn` "Patch not applied" | — |
| `total_changes > 0` | `ok` "Preview rendered · DOM change verified" | Before/After iframes + DOM panel + provenance |
| `total_changes == 0` | `warn` "Rendered · no DOM change detected" | DOM panel warns the preview is **inconclusive rather than a fix** |
| HTTP 422 / 503 | error card "The patch could not be previewed in the sandbox" + retry / regenerate | nothing changes anywhere |

The four states are distinct: real sandbox render, static-evidence display, failed patch
application, and inconclusive/no-change — none of them is presented as a verified fix.

---

## §7 — Constraints, validation, files

**Preservation:** no changes to Phase 5 code, the benchmark datasets, the verification rules, the
semantic engine's decision logic, or Manual Review. Changes are additive to the preview path plus
one consistency fix. No security or semantic check was weakened. No fake change was introduced to
make the preview look better.

**Validation performed**

| Check | Command (repo root unless noted) | Result |
|---|---|---|
| New adversarial module + targeted preview suites | `python -m pytest tests/test_preview_authenticity.py tests/test_verify_acceptance.py tests/test_lang_verify_acceptance.py tests/test_repair_api.py tests/test_sandbox_preview_confidence.py -q` (in `backend/`) | **56 passed** |
| Full backend suite | `PYTHONPATH=<root>;<backend> python -m pytest -q` (in `backend/`) | **711 passed, 2 failed** — both failures are cwd-only path assumptions (`benchmark/interaction_fixtures/...`); from the repo root `test_interaction.py` is **29 passed** |
| Installed Google Chrome validation | `test_meta_viewport_repair.py::test_installed_chrome_sandbox_removes_viewport_violation` + preview acceptance tests | **3 passed** (channel `chrome`) |
| Frontend typecheck | `npm run typecheck` | **OK** |
| Frontend production build | `npm run build` (`tsc --noEmit && vite build`) | **OK** — 2301 modules, built in 1.42s |
| Live server smoke (real HTTP) | `uvicorn app.main:app` then `GET /api/v1/health`, `GET /`, `POST /repairs/<unknown>/sandbox-preview` | health `browser=running, axe=4.14.1`; SPA `200`; preview route present (`404` for unknown id) |

Note: the full-suite invocation needs both the repo root (`benchmark`) and `backend` (`app`) on
`PYTHONPATH`; this is a pre-existing environment/path detail, unrelated to the changes here.

**Files changed**

- `backend/app/scanner/sandbox.py` — `PatchRender` + `render_patch_pair()`; `apply_patch_to_document()` delegates to it.
- `backend/app/services/verify_service.py` — preview uses `render_patch_pair`; both sides from one pass; emits `patch_id`, `scan_id`, hashes, `browser_version`, `preview_at`, `patch_applied`, `document_changed`, `visual_change_expected`, `dom_comparison`; new `_visual_change_expected()`.
- `backend/app/repair/verification_engine.py` — `dom_diff()` + helpers; exported.
- `backend/app/schemas/repair.py` — `DomAttributeChange`, `DomNodeChange`, `DomComparisonRead`; extended `SandboxPreviewRead`.
- `backend/app/scanner/browser.py` — `BrowserManager.version`.
- `frontend/src/api/types.ts` — mirrored types.
- `frontend/src/components/repair/RepairWorkspace.tsx` — gated badge, no-visual-difference notice, patch-application row, `DomComparisonPanel`, `PreviewEvidence`.
- `backend/tests/test_preview_authenticity.py` — **new** §5 adversarial module.
- `backend/tests/test_sandbox_preview_confidence.py`, `backend/tests/test_confidence_workflow.py` — constructors updated for the new required fields.

**Other observation (documented, not changed):** in `verify_service._preview_confidence()` the
`elif draft.patch_kind == "attribute": level = "verified"` branch is unreachable, because
`attribute` is already matched by the earlier `if draft.patch_kind in {"markup","attribute","structure"}`
set. The effective behaviour is the conservative one (attribute patches report `probable`, never
`verified`). It was left as-is deliberately: changing it would strengthen a confidence claim, which
is outside this audit's remit.

---

## Reproduce the audit

```powershell
# from the repo root, with the backend venv active
$env:PYTHONPATH="C:\SlayHacks_AccesslensAI;C:\SlayHacks_AccesslensAI\backend"

# adversarial preview suite (real Chromium)
C:\SlayHacks_AccesslensAI\backend\.venv\Scripts\python.exe -m pytest backend/tests/test_preview_authenticity.py -q

# frontend checks
cd frontend; npm run typecheck; npm run build
```
