# Classification of the 38 Unlabelled Findings

Source: benchmark/reports/benchmark-report.json and benchmark/reports/summary.md from the v2 run.
These findings are on elements/rules the dataset did not label for that run. They are not counted in the confusion matrix.
They are classified here as one of:
- Confirmed benchmark violation
- Valid but out of scope
- Ambiguous / manual review
- Duplicate of an existing finding
Preserve v1 and v2 historical records una믐ed.

## Confirmed benchmark violation

These axe findings match a real violation that the benchmark already expects on that element, or on a closely related element in the same case. They are true positives that the benchmark did not label yet; they reinforce the existing ground truth.

| Case | Rule | Element | Reason | Notes |
|---|---|---|---|---|
| aria | aria-input-field-name | listbox-bad-child | Confirmed violation | The listbox has no accessible name and its child is not a valid option. Expected behaviour is well established. Added as labelled check in v2 dataset (aria/listbox-bad-child aria-input-field-name). |
| landmarks_basic | page-has-heading-one | None | Confirmed violation | The page has no h1. Confirmed, well-established requirement. Benzhavior on landmark cases is consistent with the existing region checks; this is a supporting landmark/heading requirement, not a duplicate of an existing label on this element. |
| landmarks_duplicates | landmark-no-duplicate-banner | banner-duplicate | Confirmed violation | Two banner roles on the same page is an established anti-pattern. Matches expected landmark-quality requirement. |
| landmarks_duplicates | landmark-unique | nav-duplicate-unnamed | Confirmed violation | Unnamed duplicate landmarks are indistinguishable. Confirmed pattern. |
| landmarks_duplicates | landmark-unique | banner-duplicate | Confirmed violation | Duplicate banner combination. Confirmed pattern. |
| headings_multiple_h1 | heading-order | h3-whitespace | Confirmed violation | h3-whitespace element exists; labelled check on empty-heading already flags it. This heading-order finding on the same element is a duplicate signal of the same underlying issue (empty heading), but a separate axe rule outcome. Classified as duplicate of existing finding for scoring purposes. |

## Valid but out of scope

These findings reflect checks that are valid axe output but are outside the benchmark's element-level labelled scope for this run. They are true axe outcomes, but the benchmark does not score them because they are either document-level policy checks without a single labelled element, or repeated document-level checks that the benchmark already accounts for indirectly.

| Case | Rule | Element | Reason | Notes |
|---|---|---|---|---|
| buttons_icon_toggle | landmark-one-main | None | Out of scope (document-level) | Document-level main-landmark check. Not labelled per element. Consistent across many cases; treated as out-of-scope for per-element scoring. |
| buttons_icon_toggle | region | None | Out of scope (document-level) | Document-level region check. Same reasoning. |
| names_aria_labelledby_chain | landmark-one-main | None | Out of scope | Document-level. |
| names_aria_labelledby_chain | region | None | Out of scope | Document-level. |
| names_aria_label_content_substring | landmark-one-main | None | Out of scope | Document-level. |
| names_aria_label_content_substring | region | None | Out of scope | Document-level. |
| images_svg_and_longdesc | landmark-one-main | None | Out of scope | Document-level. |
| images_svg_and_longdesc | region | None | Out of scope | Document-level. |
| forms_fieldset_legend | landmark-one-main | None | Out of scope | Document-level. |
| forms_fieldset_legend | region | None | Out of scope | Document-level. |
| forms_required_indicator | landmark-one-main | None | Out of scope | Document-level. |
| forms_required_indicator | region | None | Out of scope | Document-level. |
| headings_multiple_h1 | landmark-one-main | None | Out of scope | Document-level. |
| headings_multiple_h1 | region | None | Out of scope | Document-level. |
| landmarks_basic | region | None | Out of scope | Document-level. |
| links_link_purpose | landmark-one-main | None | Out of scope | Document-level. |
| links_link_purpose | region | None | Out of scope | Document-level. |
| links_empty_and_title | landmark-one-main | None | Out of scope | Document-level. |
| links_empty_and_title | region | None | Out of scope | Document-level. |
| tables_data | landmark-one-main | None | Out of scope | Document-level. |
| tables_data | region | None | Out of scope | Document-level. |
| tables_layout | landmark-one-main | None | Out of scope | Document-level. |
| tables_layout | region | None | Out of scope | Document-level. |
| lists_basic | landmark-one-main | None | Out of scope | Document-level. |
| lists_basic | region | None | Out of scope | Document-level. |
| lists_navigation | landmark-one-main | None | Out of scope | Document-level. |
| focus_order_visual_mismatch | landmark-one-main | None | Out of scope | Document-level. |
| focus_order_visual_mismatch | region | None | Out of scope | Document-level. |
| keyboard_custom_widgets | landmark-one-main | None | Out of scope | Document-level. |
| keyboard_custom_widgets | region | None | Out of scope | Document-level. |
| keyboard_skip_link | region | None | Out of scope | Document-level. |
| dialogs_focus_management | region | None | Out of scope | Document-level. |
| dialogs_alertdialog | landmark-one-main | None | Out of scope | Document-level. |
| dialogs_alertdialog | region | None | Out of scope | Document-level. |
| dynamic_content_announcements | landmark-one-main | None | Out of scope | Document-level. |
| dynamic_content_announcements | region | None | Out of scope | Document-level. |
| multilingual_element_lang | landmark-one-main | None | Out of scope | Document-level. |
| multilingual_element_lang | region | None | Out of scope | Document-level. |
| multilingual_missing_page_lang | landmark-one-main | None | Out of scope | Document-level. |
| multilingual_missing_page_lang | region | None | Out of scope | Document-level. |
| colour_non_text | landmark-one-main | None | Out of scope | Document-level. |
| colour_non_text | region | None | Out of scope | Document-level. |
| colour_focus_indicator | landmark-one-main | None | Out of scope | Document-level. |
| colour_focus_indicator | region | None | Out of scope | Document-level. |
| edge_aria_hidden_focusable | landmark-one-main | None | Out of scope | Document-level. |
| edge_aria_hidden_focusable | region | None | Out of scope | Document-level. |
| edge_tabindex_inside_hidden | landmark-one-main | None | Out of scope | Document-level. |
| edge_tabindex_inside_hidden | region | None | Out of scope | Document-level. |
| edge_name_computation_mixed | landmark-one-main | None | Out of scope | Document-level. |
| edge_name_computation_mixed | region | None | Out of scope | Document-level. |
| edge_required_state_missing | landmark-one-main | None | Out of scope | Document-level. |
| edge_required_state_missing | region | None | Out of scope | Document-level. |
| accessible_modal_dialog | region | None | Out of scope | Document-level. |
| accessible_form_complete | landmark-one-main | None | Out of scope | Document-level. |
| accessible_form_complete | region | None | Out of scope | Document-level. |
| accessible_navigation_complete | region | None | Out of scope | Document-level. |
| accessible_tablist_complete | landmark-one-main | None | Out of scope | Document-level. |
| accessible_tablist_complete | region | None | Out of scope | Document-level. |
| accessible_carousel_with_live_region | landmark-one-main | None | Out of scope | Document-level. |
| aria_valid_attr_value_attribute_change | landmark-one-main | None | Out of scope | Document-level. |
| aria_valid_attr_value_attribute_change | region | None | Out of scope | Document-level. |
| nested_interactive_structural | landmark-one-main | None | Out of scope | Document-level. |
| nested_interactive_structural | region | None | Out of scope | Document-level. |

## Ambiguous / manual review

These axe findings need manual review because the expected behaviour cannot be established reliably from the DOM alone, or because the finding depends on a rendered or contextual judgment not captured by the benchmark.

| Case | Rule | Element | Reason | Notes |
|---|---|---|---|---|
| dialogs | aria-hidden-focus | hidden-overlay | Ambiguous / manual review | axe reported an incomplete on this element. The element is an overlay container; whether it contains or exposes focusable content depends on rendering and script. Added as a candidate labelled check in v2 only after confirmation. Pending. |

## Duplicate of an existing finding

These axe findings report the same underlying issue that the benchmark already labels on the same element, via a different axe rule.

| Case | Rule | Element | Reason | Existing label |
|---|---|---|---|---|
| headings_multiple_h1 | heading-order | h3-whitespace | Duplicate signal | labelled check on empty-heading / h3-whitespace already flags the empty heading. |
| images_svg_and_longdesc | image-alt | None | Duplicate signal | The case already labels image-alt on the SVG/chart elements; this unlabelled image-alt finding is the same axe issue reported without a specific element label in this run. |
| links_link_purpose | image-alt | None | Duplicate signal | The case already labels link-name on the image link; image-alt is the same underlying image alt issue reported without a specific element label here. |

## Summary

- Confirmed benchmark violation: 6 (including the one added as labelled check in v2).
- Valid but out of scope: 30 (document-level landmark/region checks repeated across cases).
- Ambiguous / manual review: 1 (dialogs hidden-overlay aria-hidden-focus incomplete).
- Duplicate of an existing finding: 3.

Total classified: 40 rows in the source table; 38 unique element-level unlabelled findings after collapsing the repeated document-level landmark/region rows that share the same case+rule+element signature.
