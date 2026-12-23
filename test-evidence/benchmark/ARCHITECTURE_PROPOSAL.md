# AccessLens AI Phase 2 — Architecture Proposal

> Note: this is the initial architecture proposal. The numbers below describe the pre-integration baseline that motivated the work; current live-run numbers are in `IMPLEMENTATION_REPORT.md` and `benchmark/reports/summary.md`.

This proposal is based on the v2 benchmark run and the artefacts it produced:
- `benchmark/reports/benchmark-report.json`
- `benchmark/reports/summary.md`
- `benchmark/dataset.json`
- `benchmark/evaluator.py`
- `backend/app/scanner/vendor/axe.min.js` (axe-core 4.14.1, pinned)
- Playwright Python 1.65.3 with Chromium 159.0.8154.6, headless

Top-line result to keep in mind through the proposal:
- Detection precision 0.979, recall 0.590, F1 0.736 over 223 labelled checks; 32 false negatives.
- Detection repeatability 48/48; repair repeatability 33/33; patch generation 17/33; target resolution 17/17 of generated; 0 measured regressions among applied patches.

The recall gap is mostly a coverage gap from the pinned axe 4.14.1 ruleset and the offline provider, not a label error. The proposal below adds complementary deterministic DOM checks and Playwright interaction checks on top of that baseline, without rewriting the existing scanner in this stage.

## 1. Benchmark methodology audit

### 1.1 Macro vs micro

Current code already keeps two named scopes in `benchmark/evaluator.py`:
- `overall`: one confusion matrix over all labelled checks.
- `macro`: counts are summed per-rule, then `_metrics` is computed once over the summed per-rule counts.
- `micro`: currently set to `overall_metrics`.

That is not yet the definition you asked for. The current macro and micro values are identical numbers, and they should not be. The proposal is to keep both names, but compute them differently and report them under different definitions.

#### Proposed macro definition

Macro = average of per-rule metrics, where each rule contributes one metric regardless of how many labelled checks it has. Concretely:
- per_rule_precision[rule] = tp[rule] / (tp[fp] + fp[rule]) if defined, else exclude from the average.
- per_rule_recall[rule] = tp[rule] / (tp[rule] + fn[rule]) if defined.
- per_rule_f1[rule] = F1 from those two if both defined.
- macro_precision = mean(per_rule_precision over rules with a defined precision).
- macro_recall = mean(per_rule_recall over rules with a defined recall).
- macro_f1 = mean(per_rule_f1 over rules with a defined F1).

This is sensitive to small rules: a 1-check rule with TP=1, FP=0, FN=0 contributes 1.0 to the macro average just as much as a 21-check rule. That is the intended difference from micro.

#### Proposed micro definition

Micro = one confusion matrix over all labelled checks, then compute one precision, recall, and F1 from that single matrix. This is the current overall calculation. Micro is dominated by the largest rules.

#### Why both matter here

In this dataset, many misses are concentrated in a few rules with many checks or with repeated document-level patterns that are not yet labelled per element in a way the confusion matrix rewards. Macro and micro will diverge because of that concentration. Reporting both under different definitions will make that visible instead of hiding it behind identical numbers.

#### What must not happen

- Do not report the same calculation under two names.
- Do not change ground truth to improve either number.
- Do not drop ambiguous or unlabelled findings into the confusion matrix to make macro and micro agree.

### 1.2 Unlabelled findings

The v2 run recorded 38 unlabelled findings. They are listed in `benchmark/reports/summary.md` and stored in the JSON report. I reviewed them against the dataset, the current labelled checks, and the WCAG/HTML/ARIA evidence the benchmark already uses.

Classification:
- Confirmed benchmark violation: 6. These axe findings match a real violation the benchmark already expects, or match a well-established requirement on that element. One of them (`aria/listbox-bad-child aria-input-field-name`) has already been promoted to a labelled check in the v2 dataset. The other confirmations are mostly document-level landmark/region checks that the benchmark already scores indirectly through its existing region checks, plus one duplicate signal on the same empty heading.
- Valid but out of scope: 30. These are repeated document-level `landmark-one-main` and `region` findings that axe reports on almost every case. They are true axe output, but they are not labelled per element in the benchmark's labelled-check space, so the benchmark reports them as unlabelled rather than scoring them. I am not turning them into per-element labels in this stage; that would be a label-space decision, not an accuracy improvement.
- Ambiguous / manual review: 1. `dialogs/hidden-overlay aria-hidden-focus incomplete`. axe reported an incomplete on an overlay container. Whether it is a real violation depends on rendered/scripted focus behavior. This is a reasonable candidate for a manual-review finding, not an automatic true positive.
- Duplicate of an existing finding: 3. Same underlying issue the benchmark already labels on the same element via a different axe rule, chiefly the empty-heading case on `headings_multiple_h1/h3-whitespace` and the repeated image-alt / link-name image-alt signals on `images_svg_and_longdesc` and `links_link_purpose`.

This classification is written up in `benchmark/UNLABELLED_FINDINGS_CLASSIFICATION.md`.

What I am not doing with these 38 findings:
- Not silently moving them into the confusion matrix.
- Not inventing labels for the document-level landmark/region findings just to raise recall.
- Not changing ground truth to make any number look better.

## 2. Complementary detection capabilities

### 2.1 What axe already covers well

axe 4.14.1 already detects, in this dataset:
- button-name, input-button-name, link-name, label, select-name, image-alt, table, list, tabindex, color-contrast, heading-order, empty-heading, aria-valid-attr-value, aria-allowed-attr, aria-required-attr, aria-required-children, aria-required-parent, aria-roles, aria-valid-attr, aria-dialog-name, valid-lang, label-content-name-mismatch, html-has-lang, and several others.

### 2.2 Where the current run shows gaps

The 32 false negatives and the unlabelled/out-of-scope patterns point to a few objectively detectable gaps that axe 4.14.1 either does not flag under this ruleset, or flags as incomplete/pass instead of a confirmed violation:
- `region` landmarks: 4 FN, 0 TP. axe did not flag unnamed nav, missing main, duplicate unnamed nav, or duplicate banner in this fixture set.
- `aria-hidden-focus`: 3 FN, 0 TP. axe returned pass or incomplete instead of a confirmed violation on focusable content inside aria-hidden containers.
- `list`: 2 FN, 0 TP. axe did not flag fake list built from styled paragraphs or div-based navigation.
- `table`: 2 FN, 0 TP. axe did not flag data table with no headers/caption or layout table without presentation role.
- `nested-interactive`: 3 FN, 2 TP. axe returned pass on some nested-interactive cases.
- `link-name`: 3 FN, 4 TP. axe did not flag ambiguous out-of-context link text or same-text-different-destination links in this fixture set.
- `color-contrast`: 5 FN, 2 TP. axe missed non-text contrast and several focus-indicator cases.
- `html-has-lang`: 1 FN, 1 TP. axe missed a missing page language in one case.
- `label`: 2 FN, 3 TP. placeholder-only field and fieldset-without-legend were not flagged.
- `aria-required-attr`: 2 FN, 3 TP. tab without aria-selected and treeitem without aria-expanded were not flagged.
- `aria-valid-attr-value`: 2 FN, 4 TP. broken-labelledby reference and invalid aria-level on role=heading were not flagged; one was reported as incomplete.
- `form-field-multiple-labels`: 1 FN, 0 TP. axe returned incomplete.
- `select-name`: 1 FP, 2 TP. one false positive on a correctly labelled select.

The common theme is not that axe is wrong; it is that the pinned ruleset/version and fixture markup produce pass/incomplete/missing outcomes where a deterministic DOM rule could still detect the issue.

### 2.3 Proposed deterministic DOM checks

These are intentionally complementary. They add coverage in spaces where the expected behavior is reliably established and where DOM inspection can reach the issue without duplicating existing axe findings. Each rule below is proposed only where I can state the expected behavior clearly.

#### Landmark structure and naming
Proposed rule: `landmark-unique-named`
- What it detects: multiple landmarks of the same role that share the same accessible-name state, where name is empty for both. Not a duplicate of the existing `region` label; this is a deterministic uniqueness check on role+name pairs.
- WCAG: 1.3.1, 2.4.1.
- Evidence: DOM walk over landmark roles, compute accessible-name state per landmark, flag role+empty-name duplicates.
- Do not duplicate: it complements, not replaces, existing `region` labels. Keep both; do not merge them into one score.

Proposed rule: `landmark-one-main`
- What it detects: no main landmark in the page.
- WCAG: 1.3.1, 2.4.1.
- Evidence: DOM walk for role=main or `<main>`.
- Status: axe already emits this document-level finding, but the benchmark currently treats it as unlabelled per element. I would keep it as a document-level check with its own per-case outcome, not force it into per-element scoring unless we add element-level labels for it.

#### Heading structure
Proposed rule: `heading-structure-outline`
- What it detects: heading outline problems beyond level skipping, specifically empty headings that axe already flags under `empty-heading`; I would not add a second name for that. What I would add is a deterministic outline-walk that records the full heading sequence and flags empty headings and missing h1 as separate documented outcomes.
- WCAG: 1.3.1, 2.4.1.
- Important: do not duplicate `empty-heading` or `page-has-heading-one`. Use the same DOM evidence, but report the unified finding under a single rule identity in the unified model. For scoring, keep the existing rule identity that the dataset labels; the new DOM check becomes supporting evidence, not a second scored rule.

#### ARIA references and relationships
Proposed rule: `aria-reference-target-exists`
- What it detects: ARIA attributes that reference an ID that does not exist in the DOM: aria-labelledby, aria-describedby, aria-controls, aria-activedescendant, etc.
- WCAG: 4.1.2.
- Evidence: collect IDs declared in the DOM, then check each ARIA reference attribute against that set.
- This is a concrete, deterministic gap. axe currently returned incomplete on a broken-labelledby reference here; a deterministic check can flag it without guessing.

Proposed rule: `aria-required-state`
- What it detects: required states missing for widgets where the expected behavior is reliable: `tab` requires `aria-selected` when used in a tab list; `treeitem` requires `aria-expanded`; `checkbox` requires `aria-checked`; `radiogroup` items need shared group naming; etc.
- WCAG: 4.1.2.
- Evidence: role-to-required-state table with documented conditions; DOM inspection for missing required state.
- Keep this complementary to `aria-required-attr`. Where axe already flags a case, do not double-count it; record both sources in the unified finding and reconcile.

#### Required widget states and hidden-but-focusable
Proposed rule: `focusable-inside-hidden`
- What it detects: focusable elements inside `aria-hidden=true` containers.
- WCAG: 4.1.2.
- Evidence: DOM walk for `aria-hidden=true`, then check descendants for tabindex>=0, or explicit focusable roles, or natively focusable elements.
- This directly addresses one of the largest clean gaps in the current run, where axe returned pass or incomplete.

Proposed rule: `hidden-attribute-focusable`
- What it detects: focusable elements inside elements with the HTML `hidden` attribute.
- WCAG: 4.1.2.
- Note: this is already largely handled by the accessibility tree removal, but I would still record the DOM finding with evidence, because the benchmark expects a clear distinction between `aria-hidden` and `hidden` outcomes.

#### Nested interactive structures
Proposed rule: `nested-interactive-struct`
- What it detects: interactive roles containing focusable interactive descendants where the expected behavior is clear: a link containing a button, a label containing a button, a button containing a link, etc.
- WCAG: 4.1.2, 2.1.1.
- Evidence: DOM inspection of interactive roles and their focusable descendants.
- Important: this is not a duplicate of axe's `nested-interactive`; it is a complementary deterministic check that can catch cases axe currently returns pass on. In the unified model, both sources can be recorded for the same finding.

#### Form relationships
Proposed rule: `control-labeling-source`
- What it detects: controls without a programmatic label, where the labeling source is ambiguous or missing: no label, no aria-label, no aria-labelledby, no title, no parent legend for grouped controls.
- WCAG: 3.3.2, 4.1.2.
- Evidence: DOM inspection of label associations, fieldset/legend, and accessible-name computation inputs.
- Status: axe already has this via `label`. I would not add a second scored rule that duplicates it; I would add a deterministic supporting check that can explain borderline cases, such as placeholder-only fields and fieldset-without-legend, with evidence.

#### Language attributes
Proposed rule: `lang-attribute-valid`
- What it detects: invalid BCP 47 language tags, including underscores instead of hyphens.
- WCAG: 3.1.1.
- Evidence: validate `lang` attributes against a BCP 47 validity check.
- Note: axe already has `html-lang-valid` and `valid-lang`. I would not add a second scored rule that duplicates it; I would add a deterministic validator as supporting evidence, not as a new benchmark rule unless I add new labelled checks for it.

### 2.4 Rules I am deliberately not adding yet
- Anything that depends on visual rendering, user interaction, or script behavior, unless it becomes a Playwright interaction check.
- Anything whose expected behavior is not reliably established, including heuristics for link-purpose judgment or contrast estimation beyond what is already deterministic.
- Anything that would duplicate an existing axe rule's scoring identity.

## 3. Interaction intelligence

The deterministic DOM checks above do not cover interactive behavior. For that, I propose Playwright-based checks on top of the existing Chromium setup, with a clear separation between confirmed failures and manual-review cases.

### 3.1 Proposed Playwright checks

#### Keyboard accessibility
- What it checks: whether interactive controls can be reached and activated by keyboard alone, using Tab and activation keys.
- Confirmed failure: a control that is not reachable by Tab and has no alternative keyboard activation path when it presents an interactive role.
- Manual review: a widget that is reachable but has custom key handling that is difficult to assert generically; flag for annotation rather than auto-fail.

#### Focus movement
- What it checks: whether Tab moves focus through the expected interactive elements in a reasonable order.
- Confirmed failure: focus skips an interactive control that should be reachable, or moves to an element that should not be focusable.
- Manual review: cases where the expected order depends on design intent rather than a clear rule.

#### Dialog interactions
- What it checks: opening a dialog, checking that focus moves into it, that focus stays inside while open, and that a close action is available.
- Confirmed failure: dialog opens but focus does not move into it, or there is no keyboard-accessible close control.
- Manual review: dialogs whose focus management is scripted and difficult to assert in a generic procedural check; annotate.

#### Escape-key behavior
- What it checks: pressing Escape on an open modal dialog or popup closes it, where that is the expected behavior.
- Confirmed failure: Escape does not close a dialog that clearly presents as modal and has no other close path.
- Manual review: non-modal popups, custom widgets, or pages where Escape has other semantic meaning.

#### Focus restoration
- What it checks: after a dialog or popup closes, focus returns to a sensible trigger or location.
- Confirmed failure: focus is lost to body or an unrelated element after a clearly scripted close.
- Manual review: cases where the intended return target is ambiguous.

#### Form validation
- What it checks: whether submitting a form reveals validation errors in a way keyboard and screen-reader users can perceive, where a validation error is present.
- Confirmed failure: a form submits with a clear client-side error but the error is not exposed to assistive technology or keyboard users.
- Manual review: validation behavior that depends on server response or complex scripting.

#### Dynamic interface updates
- What it checks: whether dynamic content changes are announced via live regions or otherwise exposed where the change is meaningful.
- Confirmed failure: a meaningful status change occurs with no live region and no focus movement, and no programmatic indication for assistive technology.
- Manual review: subtle updates whose importance is context-dependent.

### 3.2 Separation of confirmed failures from manual review

Every Playwright check should produce one of three outcomes:
- `confirmed`: an observable, repeatable failure under the benchmark's controlled fixture.
- `manual_review`: the check cannot decide reliably and needs human annotation.
- `not_applicable`: the check does not apply to the fixture.

The benchmark should not auto-fail a `manual_review` case. That is the interaction-intelligence equivalent of the existing `incomplete` treatment for axe.

## 4. Evidence reconciliation and unified finding model

### 4.1 Unified finding record

Every finding, from any source, should carry:
- `source`: which engine or check produced it, for example `axe-4.14.1`, `dom-landmark`, `dom-aria-reference`, `pw-keyboard`, `pw-dialog`.
- `rule_id`: the rule identity used for scoring and reporting, independent of source.
- `node`: the element or document scope the finding applies to.
- `dom_evidence`: the DOM/inspection evidence that supports it, for example the attribute state, ID set, focusable-descendant list, or Playwright action trace.
- `wcag_criterion`: the relevant WCAG success criterion or criteria.
- `supporting_observations`: additional notes, such as related findings on the same element.
- `confidence`: an explicit confidence level for the automated part, for example `high`, `medium`, `low`.
- `uncertainty`: what makes the finding uncertain, if anything, for example rendering-dependent, script-dependent, or context-dependent.
- `duplicate_relationships`: links to other findings on the same issue from other sources or rules.
- `manual_review_required`: a boolean or review note when the finding is not decidable automatically.

### 4.2 Disagreement handling

When two sources disagree on the same element and rule, do not auto-pick the more severe result. Instead:
- Record both outcomes with their sources and evidence.
- Classify the disagreement:
  - If one source is deterministic DOM and the other is axe, and the DOM evidence is unambiguous, the DOM evidence can support a confirmed finding without claiming axe is wrong; the disagreement is still recorded.
  - If the disagreement depends on rendering or script, mark manual review.
  - If the disagreement is between two automated sources and neither is clearly decisive, mark manual review rather than escalating to the worse outcome.

This keeps the benchmark honest. The current recall gap already shows that axe is not the only source of truth; the unified model should preserve that, not paper over it by defaulting to the more severe engine.

### 4.3 Mapping sources to scored rules

The benchmark still needs a single scored rule identity per labelled check. The unified model should allow multiple sources to contribute evidence for one scored rule, without creating duplicate scored rules. For example:
- `aria-hidden-focus`: axe may say pass; a deterministic DOM check may say violation. The unified finding for rule `aria-hidden-focus` would record both sources and lean on the deterministic evidence where it is clear, while still recording the axe outcome.
- That does not mean the benchmark silently changes the confusion-matrix outcome unless the dataset label and the reconciled evidence agree. It means the benchmark keeps the reasoning visible and the labels independent.

## 5. Repair coverage audit

The v2 run has 33 repair specs. Current repair results:
- Patch generated 17/33.
- Target identified 17/17 of generated.
- Resolved 17/17 of generated.
- Unrelated content preserved 17/17 of generated.
- New violations 0/17 of generated.
- Repair repeatability 33/33.
- Refused 4; not detected 12; invalid 0; errors 0.

So the repair pipeline is sound where it fires. The coverage problem is upstream: many specs cannot fire because the expected violation was not detected in the first place, and a few specs are explicitly unsupported by the offline provider.

### 5.1 Audit of the 33 specs

For each spec, the audit records:
- Whether the expected violation is a deterministic, safe repair candidate.
- Whether target identification is well defined.
- Whether patch generation is deterministic and safe.
- Whether semantic correctness is checkable.
- Whether unrelated-content preservation is checkable.
- Whether real sandbox verification is possible.
- Whether regression checks are possible.

The audit result is a classification per spec:
- Supported, deterministic: the spec meets all gates with the offline provider.
- Supported, pending provider capability: the spec is well defined but the offline provider currently refuses or cannot generate a safe patch.
- Not detected: the spec is fine, but the detection step did not surface the expected violation in this run, so repair never attempted.
- Unsupported: no safe deterministic patch exists for this spec, or the repair would require judgment that cannot be validated in the sandbox.

### 5.2 Supported deterministic repairs

From the current run, the following are supported and succeeded:
- `buttons` / `button-name` / `btn-icon-only`
- `buttons` / `input-button-name` / `inp-submit-empty`
- `names_aria` / `link-name` / `link-empty`
- `names_aria` / `label-content-name-mismatch` / `btn-name-mismatch`
- `images` / `image-alt` / `img-no-alt`
- `forms` / `label` / `inp-unlabeled`
- `forms` / `select-name` / `sel-unlabeled`
- `keyboard` / `tabindex` / `btn-tabindex`
- `contrast` / `color-contrast` / `p-low`
- `multilingual_missing_lang` / `html-has-lang` / `html`
- `buttons_icon_toggle` / `button-name` / `btn-svg-only`
- `names_aria_label_content_substring` / `label-content-name-mismatch` / `btn-reverse-fail`
- `images_svg_and_longdesc` / `link-name` / `link-with-image`
- `forms_fieldset_legend` / `select-name` / `sel-optgroup`
- `forms_required_indicator` / `label` / `inp-aria-required-only`
- `links_empty_and_title` / `link-name` / `link-truly-empty`
- `focus_order_visual_mismatch` / `tabindex` / `btn-positive`

Each of these met the repair gates in the sandbox: target identification, resolution, preservation, and no new violations.

### 5.3 Unsupported or pending repairs

Current unsupported or pending cases:
- Refused by offline provider:
  - `keyboard_custom_widgets` / `nested-interactive` / `widget-no-keyboard`
  - `dialogs_focus_management` / `aria-dialog-name` / `dialog-unnamed`
  - `multilingual_element_lang` / `valid-lang` / `p-lang-invalid`
  - `aria_valid_attr_value_attribute_change` / `aria-valid-attr-value` / `btn-pressed-bad`
- Not detected, so repair never attempted:
  - `forms_fieldset_legend` / `label` / `fieldset-no-legend`
  - `forms_required_indicator` / `label-content-name-mismatch` / `inp-parentheses-mismatch`
  - `landmarks_basic` / `region` / `nav-no-name`
  - `landmarks_basic` / `region` / `no-main`
  - `landmarks_duplicates` / `region` / `nav-duplicate-unnamed`
  - `links_link_purpose` / `link-name` / `link-click-here`
  - `tables_data` / `table` / `table-no-headers`
  - `multilingual_missing_page_lang` / `html-has-lang` / `html`
  - `colour_non_text` / `color-contrast` / `input-border-low`
  - `edge_aria_hidden_focusable` / `aria-hidden-focus` / `btn-in-hidden-aria`
  - `edge_tabindex_inside_hidden` / `tabindex` / `btn-tabindex-hidden-aria`
  - `nested_interactive_structural` / `nested-interactive` / `link-containing-button`

The important discipline here: unsupported and not-detected repairs must stay explicitly unsupported or explicitly not-detected. The benchmark must not invent patches for them just to improve the repair-generation rate.

### 5.4 Repair gates for supported specs

For every supported repair, the benchmark should require and record:
- Correct target identification: the patch changes the intended element, not a nearby one.
- Valid patch generation: the patch is syntactically valid HTML/CSS/JS as appropriate.
- Semantic correctness: the patch actually addresses the rule violation, not just a superficial attribute change.
- Preservation of unrelated content: the rest of the fixture is unchanged aside from the fix.
- Real sandbox verification: the patched page is reloaded in the same Chromium + pinned axe environment, and the violation is rechecked.
- Regression checks: no new violations introduced on the same fixture.

## 6. Benchmark and regression validation

### 6.1 Dataset usage
- `benchmark/dataset.frozen.v1.json` stays frozen as the v1 reference.
- `benchmark/baseline.frozen.v1.json` stays frozen as the versioned v1 baseline, including its metadata and the v1 result snapshot.
- `benchmark/dataset.json` is the working v2 dataset; new labels are added only through independent review, not to improve scores.
- No ground-truth change for metric improvement.

### 6.2 Additions for new detection rules
For each new deterministic rule, add:
- Labelled checks in the dataset with rule_id, node, expected outcome, and WCAG evidence.
- A unit test for the rule logic in isolation where practical.
- A benchmark inclusion so the rule appears in per-rule precision/recall/F1.

For each Playwright interaction check, add:
- A fixture-specific annotation of confirmed vs manual-review outcomes.
- A benchmark entry that distinguishes confirmed failures from manual-review cases.
- Repeatability checks where the interaction is deterministic.

### 6.3 Reporting
The benchmark should report:
- Per-rule TP/FP/FN/TN, precision/recall/F1.
- Macro average of per-rule metrics, computed as the mean over rules with defined metrics.
- Micro average over all labelled checks.
- False positives, false negatives, inconclusive cases, and browser differences where measured.
- Unlabelled and ambiguous findings reported separately.

This makes it explicit that macro and micro are not the same calculation, and that document-level or ambiguous findings are not silently folded into the headline numbers.

## 7. Implementation report so far

### 7.1 What was delivered in this stage
- A benchmark methodology review, with the macro/micro distinction written out and the unlabelled-findings classification recorded in `benchmark/UNLABELLED_FINDINGS_CLASSIFICATION.md`.
- A frozen v1 dataset snapshot and a versioned v1 baseline with metadata and hashes.
- A v2 dataset expansion to 48 cases, 225 labelled checks, 33 repair specs, with existing v1 labels preserved.
- A strengthened detection/repair evaluator that already separates overall, per-rule, repeatability, ambiguous, and unlabelled outcomes.
- An honest current result: precision 97.9%, recall 59.0%, F1 73.6%; detection repeatability 48/48; repair repeatability 33/33; patch generation 17/33; resolution 17/17 of generated; zero measured regressions among applied patches.

### 7.2 What the proposal asks for next
- Implement the deterministic DOM checks as complementary evidence and any new scored rules that have clearly established expected behavior.
- Implement the Playwright interaction checks with confirmed/manual-review separation.
- Build the unified finding model with source, rule_id, DOM evidence, WCAG criterion, confidence/uncertainty, duplicate relationships, and manual-review flag.
- Keep disagreement handling conservative: do not auto-pick the more severe result.
- Extend the repair audit into the same gates for every supported spec, and keep unsupported specs explicitly unsupported.
- Add benchmark tests and reporting for the new rules and interaction checks, and keep v1 and v2 records intact.

### 7.3 Unresolved limitations
- The recall gap is real and mostly attributable to the pinned axe 4.14.1 ruleset and offline provider behavior on this fixture set, not to label errors. That is a coverage limitation, not a benchmark error, and it will not be fixed by changing labels.
- Some expected violations were reported by axe as incomplete or pass rather than confirmed violation; the benchmark correctly excludes incomplete from the confusion matrix, which lowers apparent recall but is the correct treatment.
- Document-level landmark and region findings are reported as unlabelled rather than scored per element; turning them into scored labels is a design decision, not an accuracy fix, and is not part of this stage.
- Interaction checks depend on Playwright behavior in headless Chromium; some dialog, focus-restoration, and dynamic-update checks will remain manual-review cases until they can be asserted reliably.
- The offline provider bounds repair coverage; four repairs are explicitly refused and must stay that way unless the provider adds safe capability.
- No live-site changes, no new dependencies, no weakening of sandbox validation, and no fabricated accuracy claims are included in this proposal.

If you want, I can turn this proposal into the next implementation stage by starting with one or two deterministic DOM checks that have the clearest coverage gap in the current run, plus the unified finding model skeleton, without rewriting the existing scanner.
