# Phase 6 — Manual Review Status & Resolution Audit

**Date:** 2026-12-22  
**Project:** `C:\SlayHacks_AccesslensAI`  
**Target Record:** `465995dfe4594fb094993ded2ee6b72a` (Issue `93d5074c0cdb4bd9a157fd637379cadf`, `label`, `input[name="email"]`)

---

## 1. Actual Database Record State

Inspected directly in `backend/data/accesslens.db`:

| Field | Value |
|---|---|
| `id` | `465995dfe4594fb094993ded2ee6b72a` |
| `issue_id` | `93d5074c0cdb4bd9a157fd637379cadf` |
| `status` | `resolved` |
| `category` | `refused` |
| `reviewer_id` | `None` |
| `review_notes` | `None` |
| `resolution` | `None` |
| `closed_reason` | `None` |
| `created_at` | `2026-12-20T16:09:00.231745+00:00` |
| `updated_at` | `2026-12-20T16:19:53.555952+00:00` |
| `resolved_at` | `2026-12-20T16:19:53.556233+00:00` |

### Audit History (`manual_review_history`)
1. `None → pending` (`created`, `system:repair_service`, `2026-12-20T16:09:00.241988+00:00`) — `"Manual review record created."`
2. `pending → in_progress` (`status_change:in_progress`, `actor_id=None`, `note=None`, `2026-12-20T16:19:52.077830+00:00`)
3. `in_progress → resolved` (`status_change:resolved`, `actor_id=None`, `note=None`, `2026-12-20T16:19:53.556059+00:00`)

The record was **not** modified or auto-resolved during this audit; the underlying `input[name="email"]` finding remains open/unrepaired.

---

## 2. Root Cause of `"RefusedResolved"` & Transition Gap

1. **Concatenated badge text (`ManualReviewPanel.tsx:160-165`):** The card header rendered `<Badge>Refused</Badge>` (from `selected.category`) immediately adjacent to `<Badge>Resolved</Badge>` (from `selected.status`) with no field prefix or separator, causing screen readers and plain-text rendering to read `"RefusedResolved"`.
2. **Unqualified status labels:** `STATUS_META` displayed `"Pending review"`, `"Resolved"`, and `"Closed"` without clarifying that a Manual Review workflow status does **not** verify that the underlying accessibility issue is fixed.
3. **Unchecked `resolved`/`closed` transitions:** Clicking `Move to Resolved` or `Move to Closed` did not require a resolution summary or reviewer note, did not persist unsaved `resolution`/`reviewer_id`/`review_notes` changes before calling `/status`, and did not pass `closedReason` when closing.
4. **Missing save feedback:** Clicking `Save notes` displayed no inline confirmation message.

---

## 3. Exact Files Changed / Added

- **Modified:** `frontend/src/components/repair/ManualReviewPanel.tsx`
  - Explicitly separated and labeled header badges: `Repair: Refused · Review: Resolved — remediation recorded` (eliminating `"RefusedResolved"`).
  - Updated `STATUS_META` using only existing database states (`pending` → `"Open — awaiting review"`, `in_progress` → `"In progress — reviewer working"`, `awaiting_evidence` → `"Awaiting evidence"`, `resolved` → `"Resolved — remediation recorded"`, `closed` → `"Closed — review completed"`).
  - Added an honest inline notice when `status` is `resolved` or `closed` stating that closing/resolving the review does **not** automatically mark the underlying accessibility finding as fixed until re-scanned.
  - Added validation requiring a resolution summary or reviewer note before transitioning to `resolved` or `closed`; persisted unsaved edits first and passed `closedReason` on close.
  - Added inline `"Notes saved."` / status-change confirmation banner (`role="status"`).
- **Added:** `backend/tests/test_manual_review_status_audit.py`
  - Verifies repeated `PATCH` saves persist across restart without duplicates and preserve existing notes.
  - Verifies `POST /status?new_status=closed` preserves `refusal_reason`, `category`, `closed_reason`, and history, rejects further transitions from terminal `closed` (`400`), and leaves the underlying issue unrepaired.

---

## 4. Test & Build Results

- **Backend tests** (`backend\.venv\Scripts\python.exe -m pytest backend/tests/test_manual_review_status_audit.py backend/tests/test_manual_review_api.py -v --tb=short`): **49 passed**, 1 warning in `20.62s`, exit `0`.
- **Frontend TypeScript + production build** (`npm --prefix frontend run build` — `tsc --noEmit && vite build`): **passed** (`✓ built in 3.55s`), exit `0`.
