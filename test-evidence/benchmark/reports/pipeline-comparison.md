# Pipeline Comparison Summary

**Total comparisons:** 66
**Generated at:** 2026-12-16T15:46:34.348465+00:00

## Settings

- **repair_repeats:** 3
- **repair_provider:** null
- **repair_mode:** minimal
- **context_aware_provider:** null

## Aggregate Results

- **Old pipeline patched:** 34/66
- **New pipeline patched:** 34/66
- **Patches equivalent:** 30/66
- **Old pipeline repeatable:** 0/66
- **New pipeline repeatable:** 0/66

## Per-Case Breakdown

| Case ID | Rule ID | Node | Old | New | Equivalent |
|---------|---------|------|-----|-----|------------|
| buttons | button-name | btn-icon-only | yes | yes | yes |
| buttons | button-name | btn-icon-only | yes | yes | yes |
| buttons | input-button-name | inp-submit-empty | yes | yes | yes |
| buttons | input-button-name | inp-submit-empty | yes | yes | yes |
| names_aria | link-name | link-empty | yes | yes | yes |
| names_aria | link-name | link-empty | yes | yes | yes |
| names_aria | label-content-name-mismatch | btn-name-mismatch | yes | yes | yes |
| names_aria | label-content-name-mismatch | btn-name-mismatch | yes | yes | yes |
| images | image-alt | img-no-alt | yes | yes | yes |
| images | image-alt | img-no-alt | yes | yes | yes |
| forms | label | inp-unlabeled | yes | yes | no |
| forms | label | inp-unlabeled | yes | yes | no |
| forms | select-name | sel-unlabeled | yes | yes | yes |
| forms | select-name | sel-unlabeled | yes | yes | yes |
| keyboard | tabindex | btn-tabindex | yes | yes | yes |
| keyboard | tabindex | btn-tabindex | yes | yes | yes |
| contrast | color-contrast | p-low | yes | yes | yes |
| contrast | color-contrast | p-low | yes | yes | yes |
| multilingual_missing_lang | html-has-lang | html | yes | yes | yes |
| multilingual_missing_lang | html-has-lang | html | yes | yes | yes |
| buttons_icon_toggle | button-name | btn-svg-only | yes | yes | yes |
| buttons_icon_toggle | button-name | btn-svg-only | yes | yes | yes |
| names_aria_label_content_substring | label-content-name-mismatch | btn-reverse-fail | yes | yes | yes |
| names_aria_label_content_substring | label-content-name-mismatch | btn-reverse-fail | yes | yes | yes |
| images_svg_and_longdesc | link-name | link-with-image | yes | yes | yes |
| images_svg_and_longdesc | link-name | link-with-image | yes | yes | yes |
| forms_fieldset_legend | label | fieldset-no-legend | no | no | no |
| forms_fieldset_legend | label | fieldset-no-legend | no | no | no |
| forms_fieldset_legend | select-name | sel-optgroup | yes | yes | yes |
| forms_fieldset_legend | select-name | sel-optgroup | yes | yes | yes |
| forms_required_indicator | label | inp-aria-required-only | yes | yes | no |
| forms_required_indicator | label | inp-aria-required-only | yes | yes | no |
| forms_required_indicator | label-content-name-mismatch | inp-parentheses-mismatch | no | no | no |
| forms_required_indicator | label-content-name-mismatch | inp-parentheses-mismatch | no | no | no |
| landmarks_basic | region | nav-no-name | no | no | no |
| landmarks_basic | region | nav-no-name | no | no | no |
| landmarks_basic | region | no-main | no | no | no |
| landmarks_basic | region | no-main | no | no | no |
| landmarks_duplicates | region | nav-duplicate-unnamed | no | no | no |
| landmarks_duplicates | region | nav-duplicate-unnamed | no | no | no |
| links_link_purpose | link-name | link-click-here | no | no | no |
| links_link_purpose | link-name | link-click-here | no | no | no |
| links_empty_and_title | link-name | link-truly-empty | yes | yes | yes |
| links_empty_and_title | link-name | link-truly-empty | yes | yes | yes |
| tables_data | table | table-no-headers | no | no | no |
| tables_data | table | table-no-headers | no | no | no |
| focus_order_visual_mismatch | tabindex | btn-positive | yes | yes | yes |
| focus_order_visual_mismatch | tabindex | btn-positive | yes | yes | yes |
| keyboard_custom_widgets | nested-interactive | widget-no-keyboard | no | no | no |
| keyboard_custom_widgets | nested-interactive | widget-no-keyboard | no | no | no |
| dialogs_focus_management | aria-dialog-name | dialog-unnamed | no | no | no |
| dialogs_focus_management | aria-dialog-name | dialog-unnamed | no | no | no |
| multilingual_element_lang | valid-lang | p-lang-invalid | no | no | no |
| multilingual_element_lang | valid-lang | p-lang-invalid | no | no | no |
| multilingual_missing_page_lang | html-has-lang | html | no | no | no |
| multilingual_missing_page_lang | html-has-lang | html | no | no | no |
| colour_non_text | color-contrast | input-border-low | no | no | no |
| colour_non_text | color-contrast | input-border-low | no | no | no |
| edge_aria_hidden_focusable | aria-hidden-focus | btn-in-hidden-aria | no | no | no |
| edge_aria_hidden_focusable | aria-hidden-focus | btn-in-hidden-aria | no | no | no |
| edge_tabindex_inside_hidden | tabindex | btn-tabindex-hidden-aria | no | no | no |
| edge_tabindex_inside_hidden | tabindex | btn-tabindex-hidden-aria | no | no | no |
| aria_valid_attr_value_attribute_change | aria-valid-attr-value | btn-pressed-bad | no | no | no |
| aria_valid_attr_value_attribute_change | aria-valid-attr-value | btn-pressed-bad | no | no | no |
| nested_interactive_structural | nested-interactive | link-containing-button | no | no | no |
| nested_interactive_structural | nested-interactive | link-containing-button | no | no | no |

## Non-Equivalent Cases

### forms - label (inp-unlabeled)

**Old pipeline:**
- Patch generated: yes
- Patch kind: markup
- Repeatable: False
  - Repeat 1: <input type="email" name="backup_email" id="inp-unlabeled" aria-label="Backup email">...

**New pipeline:**
- Patch generated: yes
- Patch kind: markup
- Repeatable: False

---

### forms - label (inp-unlabeled)

**Old pipeline:**
- Patch generated: yes
- Patch kind: markup
- Repeatable: False
  - Repeat 1: <input type="email" name="backup_email" id="inp-unlabeled" aria-label="Backup email">...

**New pipeline:**
- Patch generated: yes
- Patch kind: markup
- Repeatable: False

---

### forms_fieldset_legend - label (fieldset-no-legend)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### forms_fieldset_legend - label (fieldset-no-legend)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### forms_required_indicator - label (inp-aria-required-only)

**Old pipeline:**
- Patch generated: yes
- Patch kind: markup
- Repeatable: False
  - Repeat 1: <input id="inp-aria-required-only" type="text" aria-required="true" aria-label="Inp aria required only">...

**New pipeline:**
- Patch generated: yes
- Patch kind: markup
- Repeatable: False

---

### forms_required_indicator - label (inp-aria-required-only)

**Old pipeline:**
- Patch generated: yes
- Patch kind: markup
- Repeatable: False
  - Repeat 1: <input id="inp-aria-required-only" type="text" aria-required="true" aria-label="Inp aria required only">...

**New pipeline:**
- Patch generated: yes
- Patch kind: markup
- Repeatable: False

---

### forms_required_indicator - label-content-name-mismatch (inp-parentheses-mismatch)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### forms_required_indicator - label-content-name-mismatch (inp-parentheses-mismatch)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### landmarks_basic - region (nav-no-name)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### landmarks_basic - region (nav-no-name)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### landmarks_basic - region (no-main)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### landmarks_basic - region (no-main)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### landmarks_duplicates - region (nav-duplicate-unnamed)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### landmarks_duplicates - region (nav-duplicate-unnamed)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### links_link_purpose - link-name (link-click-here)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### links_link_purpose - link-name (link-click-here)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### tables_data - table (table-no-headers)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### tables_data - table (table-no-headers)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### keyboard_custom_widgets - nested-interactive (widget-no-keyboard)

**Old pipeline:**
- Patch generated: no
  - Repeat 1: ERROR: The offline provider has no safe repair for the 'nested-interactive' rule. Configure Gemini for a generated patch, or fix it by hand.

**New pipeline:**
- Patch generated: no

---

### keyboard_custom_widgets - nested-interactive (widget-no-keyboard)

**Old pipeline:**
- Patch generated: no
  - Repeat 1: ERROR: The offline provider has no safe repair for the 'nested-interactive' rule. Configure Gemini for a generated patch, or fix it by hand.

**New pipeline:**
- Patch generated: no

---

### dialogs_focus_management - aria-dialog-name (dialog-unnamed)

**Old pipeline:**
- Patch generated: no
  - Repeat 1: ERROR: The offline provider has no safe repair for the 'aria-dialog-name' rule. Configure Gemini for a generated patch, or fix it by hand.

**New pipeline:**
- Patch generated: no

---

### dialogs_focus_management - aria-dialog-name (dialog-unnamed)

**Old pipeline:**
- Patch generated: no
  - Repeat 1: ERROR: The offline provider has no safe repair for the 'aria-dialog-name' rule. Configure Gemini for a generated patch, or fix it by hand.

**New pipeline:**
- Patch generated: no

---

### multilingual_element_lang - valid-lang (p-lang-invalid)

**Old pipeline:**
- Patch generated: no
  - Repeat 1: ERROR: The offline provider has no safe repair for the 'valid-lang' rule. Configure Gemini for a generated patch, or fix it by hand.

**New pipeline:**
- Patch generated: no

---

### multilingual_element_lang - valid-lang (p-lang-invalid)

**Old pipeline:**
- Patch generated: no
  - Repeat 1: ERROR: The offline provider has no safe repair for the 'valid-lang' rule. Configure Gemini for a generated patch, or fix it by hand.

**New pipeline:**
- Patch generated: no

---

### multilingual_missing_page_lang - html-has-lang (html)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### multilingual_missing_page_lang - html-has-lang (html)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### colour_non_text - color-contrast (input-border-low)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### colour_non_text - color-contrast (input-border-low)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### edge_aria_hidden_focusable - aria-hidden-focus (btn-in-hidden-aria)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### edge_aria_hidden_focusable - aria-hidden-focus (btn-in-hidden-aria)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### edge_tabindex_inside_hidden - tabindex (btn-tabindex-hidden-aria)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### edge_tabindex_inside_hidden - tabindex (btn-tabindex-hidden-aria)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### aria_valid_attr_value_attribute_change - aria-valid-attr-value (btn-pressed-bad)

**Old pipeline:**
- Patch generated: no
  - Repeat 1: ERROR: The offline provider has no safe repair for the 'aria-valid-attr-value' rule. Configure Gemini for a generated patch, or fix it by hand.

**New pipeline:**
- Patch generated: no

---

### aria_valid_attr_value_attribute_change - aria-valid-attr-value (btn-pressed-bad)

**Old pipeline:**
- Patch generated: no
  - Repeat 1: ERROR: The offline provider has no safe repair for the 'aria-valid-attr-value' rule. Configure Gemini for a generated patch, or fix it by hand.

**New pipeline:**
- Patch generated: no

---

### nested_interactive_structural - nested-interactive (link-containing-button)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---

### nested_interactive_structural - nested-interactive (link-containing-button)

**Old pipeline:**
- Patch generated: no

**New pipeline:**
- Patch generated: no

---
