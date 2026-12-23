# Phase 3 — Intelligent Repair and Remediation Engine: Architecture and Gap Analysis

This document is the Phase 3 starting point. It audits the current repair architecture, classifies the 33 existing repair specs, and identifies the gaps before any implementation. It does not change behavior yet.

## 1. Current repair architecture (audit)

### 1.1 request and draft models

- `RepairRequest` (`backend/app/ai/base.py`): carries `rule_id`, `impact`, `principle`, `title`, `description`, `help_url`, `wcag_tags`, `node_count`, `nodes` (each node has `selectors`, `html_snippet`, `failure_summary`), `mode`, `page_title`, optional `document_root_tag`, optional `language_tag`.
- `RepairDraft` (`backend/app/ai/base.py`): carries `code_before`, `code_after`, `language`, `patch_kind`, `rationale`, `caveats`, `wcag_refs`.
- `RepairOptions` and `RepairRead` (`backend/app/schemas/repair.py`): API input and output. `RepairRead` exposes `patch_kind`, `language`, `code_before`, `code_after`, `diff`, `rationale`, `caveats`, `wcag_refs`, `status`, timestamps.
- `Repair` and `Verification` models (`backend/app/models/repair.py`): persist suggested repairs and their verification runs, with `prompt_hash`, `patch_kind`, `language`, `code_before`, `code_after`, `diff`, `rationale`, `caveats`, `wcag_refs`, `status`, and per-verification `violations_before`, `violations_after`, `new_violations`, `nodes_total`, `nodes_resolved`, `evidence_json`, `notes`, `duration_ms`.

### 1.2 providers

- `NullProvider` (`backend/app/ai/providers/null_provider.py`): deterministic, offline, model name `rulebook-v1`. Currently has safe repairs for:
  - `image-alt`
  - `label`
  - `link-name`
  - `button-name`
  - `select-name`
  - `input-button-name`
  - `color-contrast`
  - `label-content-name-mismatch`
  - `tabindex`
  - `html-has-lang`
- `GeminiProvider` (`backend/app/ai/providers/gemini.py`): optional cloud provider. When configured, it can generate patches for rules the offline provider does not cover, but only after the same `validate_repair` gate.
- `resolve_provider` (`backend/app/ai/registry.py`): the only place provider names are mapped. Offline provider is always available; Gemini requires a key.

### 1.3 context extraction

- `build_repair_request` (`backend/app/services/repair_service.py`) reduces the stored issue to the facts a provider may see.
- It reads the captured document when nodes are incomplete or the rule needs the root element.
- It rebuilds a snippet via `complete_markup` when the stored snippet is shortened.
- It limits nodes to 8 and snippets to 4000 characters.
- It passes `document_root_tag` only for `html-has-lang`.

Current context available to a patch generator:
- axe node snippet (possibly enriched from the captured document)
- first selectors
- axe failure summary
- rule metadata, impact, principle, WCAG tags
- mode
- page title
- for `html-has-lang`: the captured `<html ...>` start tag and the user-confirmed language tag

Current context **not** available in a structured form:
- parent element and its attributes
- sibling order and nearby elements
- existing ARIA attributes on the target element, parsed individually
- accessible-name computation inputs (the element's visible text, `aria-label`, `aria-labelledby` target, `title`, and the labels/references around it)
- relevant CSS that actually applies to the target (only inline styles are inferable from the snippet; classes are not resolved)
- nearby form structure: fieldset, legend, label elements, submission context
- interaction context for the target: whether it is in a dialog, whether it is focusable, whether keyboard activation reaches it

### 1.4 patch validation

- `validate_repair` (`backend/app/ai/validators.py`): schema validation, length caps, forbidden token scan, JSON-only retry, HTML well-formedness check, external reference check, CSS safety check, event handler and `javascript:` URL rejection, root-attribute patch restriction to `lang` only.
- This gate is applied to both offline and cloud drafts, and again to stored patches before the sandbox sees them.

### 1.5 repair generation and storage

- `suggest` (`backend/app/services/repair_service.py`):
  - loads issue, scan, page
  - confirms language tag for `html-has-lang`
  - reads captured document when needed
  - builds request and prompt
  - fingerprints the prompt and returns an identical existing repair instead of a duplicate
  - resolves the provider
  - calls `validate_repair` on the draft
  - stores the repair with diff, provider, model, prompt hash, status `suggested`
- For cloud providers, results are cached in SQLite and charged to the daily cap.

### 1.6 sandbox application and verification

- `SandboxPatch` and `SandboxScan` (`backend/app/scanner/sandbox.py`): the sandbox applies one patch (markup, css, attribute) or renders a structural patch, runs pinned axe 4.14.1, takes a screenshot, and returns violations, incomplete, passes, screenshot.
- `verify_service.sandbox_preview` (`backend/app/services/verify_service.py`): applies one stored patch inside Chromium and returns both before/after HTML for the Preview/Apply steps. This is not a verification result.
- `verify_service.verify` (`backend/app/services/verify_service.py`):
  - re-validates the stored patch before the sandbox sees it
  - loads the captured document or a minimal fallback shell
  - runs axe before and after in the same Chromium + pinned ruleset environment
  - derives status from `before_nodes`, `after_nodes`, `new_violations`:
    - `error` when `before_nodes == 0`
    - `pass` when `after_nodes == 0` and `new_violations == 0`
    - `fail` when `new_violations == 0` and `after_nodes >= before_nodes`
    - `partial` otherwise
  - records regressions as rules that fail now and did not fail before, excluding the target rule
  - stores the verification and updates repair status to `verified` or `failed`

### 1.7 existing benchmark specification

The benchmark currently measures per repair spec:
- status: generated, target_identified, resolved, preserved, regressions, refused, not_detected, invalid, error
- generation rate: 17/33
- target identification: 17/17 of generated
- resolution: 17/17 of generated
- preservation: 17/17 of generated
- regressions: 0/17 of generated
- repeatability: 33/33
- refused: 4
- not detected: 12
- invalid: 0
- errors: 0

The 33 specs and their current classification are recorded in `benchmark/ARCHITECTURE_PROPOSAL.md` §5.1–§5.3.

## 2. Gap analysis

### 2.1 Repair intelligence gap

The provider currently sees a snippet and a failure summary. For many rules that is enough to generate a minimal patch, but it is not enough to generate a contextually aware patch or to decide between multiple safe strategies.

Missing context today:
- parent and child relationships around the target
- the target's existing ARIA attributes, parsed individually
- accessible-name computation inputs: visible text, `aria-label`, `title`, `aria-labelledby` target text, and nearby label elements
- relevant CSS that applies to the target, beyond inline styles
- nearby form structure: fieldset/legend, associated labels, submission context
- interaction context: dialog membership, focusability, keyboard reachability

This matters for:
- rules where the correct fix depends on whether a visible label already exists
- rules where the accessible name must match visible text
- rules where the right patch is a structural change, not an attribute
- rules where CSS context determines whether a contrast fix is safe
- rules where the repair must preserve nearby relationships

### 2.2 Repair coverage gap

Today 17 of 33 specs generate a patch. The current classification from the v2 run:

Supported and succeeded (17):
- `button-name` / `btn-icon-only`
- `input-button-name` / `inp-submit-empty`
- `link-name` / `link-empty`
- `label-content-name-mismatch` / `btn-name-mismatch`
- `image-alt` / `img-no-alt`
- `label` / `inp-unlabeled`
- `select-name` / `sel-unlabeled`
- `tabindex` / `btn-tabindex`
- `color-contrast` / `p-low`
- `html-has-lang` / `html`
- `button-name` / `btn-svg-only`
- `label-content-name-mismatch` / `btn-reverse-fail`
- `link-name` / `link-with-image`
- `select-name` / `sel-optgroup`
- `label` / `inp-aria-required-only`
- `link-name` / `link-truly-empty`
- `tabindex` / `btn-positive`

Refused by offline provider (4):
- `nested-interactive` / `widget-no-keyboard`
- `aria-dialog-name` / `dialog-unnamed`
- `valid-lang` / `p-lang-invalid`
- `aria-valid-attr-value` / `btn-pressed-bad`

Not detected, so repair never attempted (12):
- `label` / `fieldset-no-legend`
- `label-content-name-mismatch` / `inp-parentheses-mismatch`
- `region` / `nav-no-name`
- `region` / `no-main`
- `region` / `nav-duplicate-unnamed`
- `link-name` / `link-click-here`
- `table` / `table-no-headers`
- `html-has-lang` / `html` (multilingual_missing_page_lang)
- `color-contrast` / `input-border-low`
- `aria-hidden-focus` / `btn-in-hidden-aria`
- `tabindex` / `btn-tabindex-hidden-aria`
- `nested-interactive` / `link-containing-button`

Gap: the repair pipeline is sound where it fires, but coverage is limited by both detection and by the absence of safe deterministic repairs for several well-defined specs. Phase 3 should classify each spec explicitly and add deterministic repairs only where the evidence supports them.

### 2.3 Semantic verification gap

Today verification is:
- axe before vs after on the target rule
- new-violation detection on other rules
- screenshot capture

Today verification is **not**:
- accessible-name correctness (does the name now match what a user reads or expects?)
- role or state correctness (is the role now valid, are required states present?)
- preservation of unrelated content at a semantic level, not just "no new axe violations"
- keyboard and interaction regression checking
- post-reload validity

The prompt wants verification beyond patch application. That means adding checkable semantic assertions where they can be validated in the sandbox, and explicitly recording what cannot be validated automatically.

### 2.4 Interaction regression gap

Today the interaction pipeline and the repair verification pipeline are separate. Repair verification does not rerun Playwright interaction checks for dialog, focus, keyboard, or form repairs.

This matters because:
- a dialog repair can fix the name but break focus movement or Escape behavior
- a keyboard/focus repair can fix one element but change the Tab sequence
- a form repair can fix the label but change validation feedback or submission behavior

Phase 3 should connect relevant interaction checks to repair verification where they are relevant and deterministic, and should not run irrelevant checks.

### 2.5 Multiple strategy gap

Today the provider emits one patch per request. The schema supports `minimal` and `recommended` modes, and the null provider uses mode to vary output for some rules, but there is no explicit multi-strategy offer with comparison.

The prompt wants, where appropriate, minimal and alternative corrections with an explanation of the difference, so a developer can review before applying. Every patch must still pass the existing validator and sandbox.

### 2.6 Cross-page remediation gap

Today findings are stored per scan. There is no grouping across scans by evidence-backed root cause.

The prompt wants an exploration layer that suggests whether one shared component correction could resolve several instances, without automatically modifying shared components. This should be evidence-backed, not merely "same rule_id".

### 2.7 Benchmark gap

Today the benchmark measures generation, target identification, resolution, preservation, regressions, and repeatability. It does not measure:
- semantic correctness of the patch
- interaction regression rate
- verification repeatability
- manual-review routing for repairs
- separate static vs interaction accuracy for the repair stage

Phase 3 should expand the repair benchmark with independently labelled cases and the new metrics, while keeping static and interaction accuracy separate.

## 3. Proposed Phase 3 architecture

### 3.1 Enriched repair context (internal, not a breaking schema change)

Add an internal context object that the repair service builds from the issue, scan, page, and captured document. This object is used by deterministic providers and by verification; it is not exposed as a new public API field unless a later stage justifies it.

The context should include, when available:
- target element parsed from the snippet, when the snippet is complete
- parent element and its tag/attributes, when available
- sibling list around the target, when available
- existing ARIA attributes on the target, as a parsed map
- accessible-name inputs: visible text, `aria-label`, `title`, `aria-labelledby` references that are resolvable from the captured document, nearby label/legend elements
- relevant CSS that can be determined from inline styles and from classes that resolve in the captured document
- nearby form structure: fieldset, legend, associated labels
- interaction context: whether the target is inside a detected dialog, whether it is focusable, whether keyboard activation can reach it

This context must be built from evidence only. If a fact is not in the captured document, it is recorded as absent, not guessed.

### 3.2 Deterministic repair expansion

Add deterministic repairs only for specs where the evidence supports a safe, checkable patch. Each new deterministic repair must:
- use only evidence from the enriched context
- not invent content or guess user intent
- be gated by explicit preconditions (for example, "visible text is present", "parent element is available", "no interactive nesting")
- pass the existing `validate_repair` gate
- pass the sandbox before it is considered supported

Likely starting candidates from the current "not detected" and "refused" lists, if detection and context allow:
- `fieldset-no-legend` when the fieldset and its form context are captured
- `nav-no-name` / `no-main` when landmark context is captured
- `table-no-headers` when the table structure is captured
- `link-click-here` when visible text is captured
- `inp-parentheses-mismatch` when visible text and name are captured
- `btn-in-hidden-aria` and `btn-tabindex-hidden-aria` when the hidden-ancestor context is captured
- `link-containing-button` when the nesting structure is captured
- `p-lang-invalid` when the root element is captured and the correct tag is confirmable
- `dialog-unnamed` when the dialog element and its name sources are captured
- `btn-pressed-bad` when the affected attribute and valid values are known

This list is a candidate list for audit, not a commitment to implement all of them.

### 3.3 Semantic verification

Extend verification with checkable semantic assertions that can be validated in the sandbox, in addition to axe before/after. Each assertion should be one of:
- checkable automatically
- checkable with a bounded probe
- not checkable automatically, recorded as manual review

Examples of checkable semantic assertions:
- for name repairs: the patched element's accessible name now contains the visible text that was present before, when that text is captured
- for label repairs: the patched control now has an associated label when a label element or `for` association is part of the patch
- for dialog repairs: the patched dialog now has a name source that is present in the patched document
- for structure repairs: the patched document still contains the expected surrounding content markers that were present before

Examples of bounded probes:
- re-render the patched document and read the target element's computed accessible name from the browser, when the sandbox can do that reliably
- re-run a relevant interaction check on the patched document when it is relevant and deterministic

Examples of things that remain manual review:
- whether the new label wording is correct for the page's purpose
- whether the chosen alternative text is accurate for the image
- whether the repaired dialog behaves correctly in the real application flow

### 3.4 Interaction regression wiring

Add a bounded interaction regression step for repairs where it is relevant. This step should:
- rerun only the relevant Playwright interaction checks for the patched document
- be skipped when the check is not relevant to the rule
- be skipped when the check is not deterministic in the sandbox
- record interaction regression separately from axe regression

Relevant mappings:
- `aria-dialog-name`, `dialog-unnamed`, and other dialog repairs: rerun dialog focus and Escape-close checks where deterministic
- `tabindex`, `focus-order` related repairs: rerun focus-order checks where deterministic
- focus-restoration and visibility-related repairs: rerun focus restoration and visual focus checks where deterministic
- form label/required-state repairs: rerun form-validation checks where deterministic

This is a verification-time addition, not a change to the live scan pipeline.

### 3.5 Multiple repair strategies

Where a rule has more than one safe correction, the provider should be able to emit multiple candidate patches for review, each passing `validate_repair`. The service layer should:
- keep candidates separate
- record the difference between them in plain language
- not auto-apply an uncertain candidate
- still store at most one "suggested" candidate for the normal flow, with alternatives available for review

This should start only for rules where multiple safe strategies genuinely exist and the difference is explainable from evidence.

### 3.6 Cross-page remediation suggestion

Add an exploration/suggestion layer that groups findings across scans by evidence-backed root cause. This layer should:
- group by shared evidence, such as shared selector patterns, shared component markup, or shared failure reasons that are present in the captured documents
- not group merely by `rule_id`
- not modify shared components automatically
- suggest that one shared correction may resolve several instances, with the evidence behind the suggestion
- stay read-only and review-only

This is a suggestion feature, not an automatic remediation feature.

### 3.7 Expanded benchmark

Extend the repair benchmark with independently labelled cases and the new metrics:
- generation rate
- semantic correctness rate, where checkable
- target resolution rate
- preservation rate
- regression rate
- interaction regression rate, where relevant
- verification repeatability
- manual-review routing for repairs
- separate reporting for static repair accuracy and interaction regression accuracy

The benchmark must not invent patches for unsupported or not-detected specs to improve the generation rate.

## 4. Implementation order

1. Audit and gap analysis: this document.
2. Enriched repair context: add the internal context builder behind `build_repair_request`, without changing the public request schema.
3. Deterministic repair expansion: add one or two safe deterministic repairs with explicit preconditions and sandbox verification, starting from the current "not detected" or "refused" lists where evidence supports them.
4. Semantic verification: add checkable semantic assertions to verification, and record what remains manual review.
5. Interaction regression wiring: add bounded interaction regression for relevant repairs.
6. Multiple strategies: add multi-candidate support only for rules that genuinely have multiple safe corrections.
7. Cross-page remediation suggestion: add a read-only grouping/suggestion layer.
8. Expanded benchmark: add labelled repair cases and the new metrics, keeping static and interaction accuracy separate.
9. Tests and full benchmark: keep all existing tests passing, add tests for new behavior, run the full benchmark, report actual numbers.

## 5. Preserved functionality

The following stay intact during Phase 3:
- the existing `RepairRequest`/`RepairDraft` contracts
- the existing `validate_repair` gate
- the existing sandbox and verification flow
- the existing cache, daily cap, identical-prompt dedup, and provider registry
- the existing security restrictions: no executable markup, no external references, no automatic application of uncertain fixes
- the existing benchmark datasets and baselines
- the existing tests

## 6. Strict constraints

- No fabricated accuracy improvements.
- No live website modification.
- No weakening of sandbox validation.
- No automatic application of uncertain fixes.
- Preserve historical benchmark datasets and baselines.
- Preserve existing security protections.
- No unnecessary dependencies.
- Keep all existing tests passing.
- Keep static and interaction accuracy separate.
