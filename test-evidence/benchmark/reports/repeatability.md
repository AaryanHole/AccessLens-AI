# Repeatability Benchmark Summary

**Total specs:** 23
**Repeats per spec:** 5
**Generated at:** 2026-12-16T16:01:59.252156+00:00

## Aggregate Results

- **Old pipeline patch-repeatable:** 17/23
- **Old pipeline semantic-repeatable:** 17/23

## Per-Spec Results

| Case | Rule | Node | Old Patch Repeat | Old Semantic Repeat | New Patch Repeat | New Semantic Repeat |
|------|------|------|-----------------|--------------------| ----------------|--------------------|
| buttons | button-name | btn-icon-only | True | True | True | True |
| buttons | input-button-name | inp-submit-empty | True | True | True | True |
| names_aria | link-name | link-empty | True | True | True | True |
| names_aria | label-content-name-mismatch | btn-name-mismatch | True | True | True | True |
| images | image-alt | img-no-alt | True | True | True | True |
| forms | label | inp-unlabeled | True | True | True | True |
| forms | select-name | sel-unlabeled | True | True | True | True |
| keyboard | tabindex | btn-tabindex | True | True | True | True |
| contrast | color-contrast | p-low | True | True | True | True |
| multilingual_missing_lang | html-has-lang | html | True | True | True | True |
| buttons_icon_toggle | button-name | btn-svg-only | True | True | True | True |
| names_aria_label_content_substring | label-content-name-mismatch | btn-reverse-fail | True | True | True | True |
| images_svg_and_longdesc | link-name | link-with-image | True | True | True | True |
| forms_fieldset_legend | label | fieldset-no-legend | None | None | None | None |
| forms_fieldset_legend | select-name | sel-optgroup | True | True | True | True |
| forms_required_indicator | label | inp-aria-required-only | True | True | True | True |
| forms_required_indicator | label-content-name-mismatch | inp-parentheses-mismatch | None | None | None | None |
| links_link_purpose | link-name | link-click-here | None | None | None | None |
| links_empty_and_title | link-name | link-truly-empty | True | True | True | True |
| focus_order_visual_mismatch | tabindex | btn-positive | True | True | True | True |
| multilingual_missing_page_lang | html-has-lang | html | None | None | None | None |
| colour_non_text | color-contrast | input-border-low | None | None | None | None |
| edge_tabindex_inside_hidden | tabindex | btn-tabindex-hidden-aria | None | None | None | None |

## Verdict Distributions

### buttons/button-name/btn-icon-only

**Old pipeline:**
- partially_acceptable: 3/3
**New pipeline:**
- partially_acceptable: 3/3

### buttons/input-button-name/inp-submit-empty

**Old pipeline:**
- no_rule_support: 3/3
**New pipeline:**
- no_rule_support: 3/3

### names_aria/link-name/link-empty

**Old pipeline:**
- no_rule_support: 3/3
**New pipeline:**
- no_rule_support: 3/3

### names_aria/label-content-name-mismatch/btn-name-mismatch

**Old pipeline:**
- unacceptable: 3/3
**New pipeline:**
- unacceptable: 3/3

### images/image-alt/img-no-alt

**Old pipeline:**
- acceptable_with_caveat: 3/3
**New pipeline:**
- acceptable_with_caveat: 3/3

### forms/label/inp-unlabeled

**Old pipeline:**
- acceptable_with_caveat: 3/3
**New pipeline:**
- partially_acceptable: 3/3

### forms/select-name/sel-unlabeled

**Old pipeline:**
- acceptable_with_caveat: 3/3
**New pipeline:**
- acceptable_with_caveat: 3/3

### keyboard/tabindex/btn-tabindex

**Old pipeline:**
- unacceptable: 3/3
**New pipeline:**
- unacceptable: 3/3

### contrast/color-contrast/p-low

**Old pipeline:**
- partially_acceptable: 3/3
**New pipeline:**
- partially_acceptable: 3/3

### multilingual_missing_lang/html-has-lang/html

**Old pipeline:**
- unacceptable: 3/3
**New pipeline:**
- unacceptable: 3/3

### buttons_icon_toggle/button-name/btn-svg-only

**Old pipeline:**
- partially_acceptable: 3/3
**New pipeline:**
- partially_acceptable: 3/3

### names_aria_label_content_substring/label-content-name-mismatch/btn-reverse-fail

**Old pipeline:**
- unacceptable: 3/3
**New pipeline:**
- unacceptable: 3/3

### images_svg_and_longdesc/link-name/link-with-image

**Old pipeline:**
- no_rule_support: 3/3
**New pipeline:**
- no_rule_support: 3/3

### forms_fieldset_legend/select-name/sel-optgroup

**Old pipeline:**
- acceptable_with_caveat: 3/3
**New pipeline:**
- acceptable_with_caveat: 3/3

### forms_required_indicator/label/inp-aria-required-only

**Old pipeline:**
- acceptable_with_caveat: 3/3
**New pipeline:**
- acceptable_with_caveat: 3/3

### links_empty_and_title/link-name/link-truly-empty

**Old pipeline:**
- no_rule_support: 3/3
**New pipeline:**
- no_rule_support: 3/3

### focus_order_visual_mismatch/tabindex/btn-positive

**Old pipeline:**
- unacceptable: 3/3
**New pipeline:**
- unacceptable: 3/3
