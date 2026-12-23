# ACT rule registry audit — Phase 4B

Audit date: 2026-12-17. Format reference: W3C Accessibility Conformance Testing (ACT) Rules Format 1.1.

The audit covers all 14 entries in `backend/app/repair/act_rules.py`. Each entry is checked for identifier, name, description, applicability, expectations, examples, background, references, source, rule version and WCAG mapping. `audit_act_registry()` reports zero missing metadata fields.

## Official W3C ACT rules (approved)

These entries map to a verified official W3C ACT rule. The AccessLens rule identifier is not claimed to be the official ACT identifier; the official identifier is stored in `act_rule_id` with its source URL and version note.

| AccessLens id | Official ACT id | Rule name | WCAG mapping | Rule page / version | Notes |
|---|---|---|---|---|---|
| `button-name` | `97a4e1` | Button has non-empty accessible name | 4.1.2 | https://www.w3.org/WAI/standards-guidelines/act/rules/97a4e1/ | Approved; page accessed 2026-12-17 |
| `link-name` | `c487ae` | Link has non-empty accessible name | 4.1.2, 2.4.4, 2.4.9 | https://www.w3.org/WAI/standards-guidelines/act/rules/c487ae/ | Latest version 31 August 2023 |
| `image-alt` | `23a2a8` | Image has non-empty accessible name | 1.1.1 | https://www.w3.org/WAI/standards-guidelines/act/rules/23a2a8/ | Related descriptive-name rule `qt1vmo` |
| `html-has-lang` | `b5c3f8` | HTML page has lang attribute | 3.1.1 | https://www.w3.org/WAI/standards-guidelines/act/rules/b5c3f8/ | Latest 31 August 2023; AccessLens combines presence with validity rule `bf051a` (28 January 2022) |
| `color-contrast` | `afw4f7` | Text has minimum contrast | 1.4.3 | https://www.w3.org/WAI/standards-guidelines/act/rules/afw4f7/ | Medium precision; rendered text over images still needs review |

## Proposed W3C ACT rules

These entries map to a W3C ACT rule that is currently marked proposed on its rule page. They are kept separate from approved rules.

| AccessLens id | Official ACT id | Rule name | WCAG mapping | Rule page / version |
|---|---|---|---|---|
| `label` | `e086e5` | Form field has non-empty accessible name | 4.1.2 | https://www.w3.org/WAI/standards-guidelines/act/rules/e086e5/ |
| `label-content-name-mismatch` | `2ee8b8` | Visible label is part of accessible name (proposed) | 2.5.3 | https://www.w3.org/WAI/standards-guidelines/act/rules/2ee8b8/ |
| `aria-allowed-attr` | `5c01ea` | ARIA state or property is permitted (proposed) | 4.1.2 (ARIA) | https://www.w3.org/WAI/standards-guidelines/act/rules/5c01ea/ (updated 20 August 2026) |
| `aria-required-attr` | `4e8ab6` | Element with role attribute has required states and properties (proposed) | 4.1.2 (ARIA) | https://www.w3.org/WAI/standards-guidelines/act/rules/4e8ab6/ |

## Internal AccessLens checks

These entries are authored by AccessLens. They are aligned with WCAG or WAI-ARIA expectations but are **not** claimed to be official W3C ACT rules and carry no official ACT identifier.

| AccessLens id | Check | Basis |
|---|---|---|
| `tabindex` | Positive tabindex values are not used | WCAG 2.4.3; AccessLens deterministic check |
| `aria-dialog-name` | Dialogs have an accessible name | WCAG 4.1.2; WAI-ARIA dialog practice |
| `form-field-multiple-labels` | Form controls have one programmatic label | WCAG 3.3.2, 4.1.2 |
| `nested-interactive` | No nested interactive controls | WCAG 4.1.2, 2.1.1 |
| `region` | Content belongs to a landmark region | WCAG 1.3.1, 2.4.1 |

## Required metadata gaps found and closed

Before this audit the registry stored identifier, name, description, guidance, WCAG mapping, applicability targets, expectations, examples and references. It did not record whether an entry was an official W3C ACT rule, its official ACT identifier, rule status, rule version/date, source URL, structured applicability text or background. Phase 4B adds those fields to every entry, plus `audit_act_registry()` and tests. No missing required metadata remains.

## Scope disclaimer

Partial automated ACT checks never prove full WCAG conformance. Only a failed outcome for an applicable rule is a confirmed failure. Pass, incomplete, not-applicable and manual-review outcomes stay separate.
