"""Raw axe payload to domain issue drafts, using the shape axe 4.14 emits."""

from __future__ import annotations

from app.scanner.normalizer import SNIPPET_LIMIT, normalize

AXE_PAYLOAD = [
    {
        "id": "image-alt",
        "impact": "critical",
        "tags": ["wcag2a", "wcag111"],
        "help": "Images must have alternate text",
        "description": "Ensures every img element has an alternate text attribute.",
        "helpUrl": "https://dequeuniversity.com/rules/axe/4.14/image-alt?application=axeAPI",
        "nodes": [
            {
                "target": ["main > img:nth-child(2)"],
                "html": '<img src="chart.png">',
                "failureSummary": "Fix any of the following: Element does not have an alt attribute",
            }
        ],
    },
    {
        "id": "color-contrast",
        "impact": "serious",
        "tags": ["wcag2aa", "wcag143"],
        "help": "Elements must meet minimum color contrast ratio thresholds",
        "description": "Ensures the contrast between foreground and background colors meets WCAG 2 AA.",
        "helpUrl": "https://dequeuniversity.com/rules/axe/4.14/color-contrast",
        "nodes": [
            {
                "target": ["header > p.muted"],
                "html": '<p class="muted">Prepared for review</p>',
                "failureSummary": "Fix any of the following: Contrast 2.1:1",
            },
            {
                "target": ["section > p.muted"],
                "html": '<p class="muted">Too low</p>',
                "any": [{"message": "Contrast 1.9:1"}],
            },
        ],
    },
]


def test_normalize_orders_by_severity_and_keeps_nodes() -> None:
    drafts = normalize(AXE_PAYLOAD)
    assert [draft.rule_id for draft in drafts] == ["image-alt", "color-contrast"]
    assert drafts[0].impact == "critical"
    assert drafts[0].principle == "perceivable"
    assert drafts[1].node_count == 2
    assert drafts[1].nodes[0].target == ["header > p.muted"]


def test_normalize_derives_principle_from_wcag_tag() -> None:
    drafts = normalize(AXE_PAYLOAD)
    # wcag143 -> perceivable, wcag111 -> perceivable
    assert {draft.principle for draft in drafts} == {"perceivable"}


def test_failure_summary_falls_back_to_check_messages() -> None:
    drafts = normalize(AXE_PAYLOAD)
    second_node = drafts[1].nodes[1]
    assert "1.9:1" in second_node.failure_summary


def test_html_is_truncated_and_fingerprint_is_stable() -> None:
    payload = [
        {
            "id": "label",
            "impact": None,
            "tags": ["wcag2a", "wcag412"],
            "help": "Form elements must have labels",
            "description": "Ensures every form element has a label.",
            "helpUrl": "",
            "nodes": [{"target": ["#email"], "html": "x" * (SNIPPET_LIMIT + 50)}],
        }
    ]
    first = normalize(payload)[0]
    second = normalize(payload)[0]
    assert first.impact == "minor"  # axe impact can be null
    assert len(first.nodes[0].html_snippet) == SNIPPET_LIMIT
    assert first.fingerprint == second.fingerprint
    assert first.fingerprint.startswith("sha1:")


def test_violation_without_usable_nodes_is_still_recorded() -> None:
    drafts = normalize(
        [
            {
                "id": "html-has-lang",
                "impact": "serious",
                "tags": ["wcag2a"],
                "help": "html element must have a lang attribute",
                "description": "",
                "helpUrl": "",
                "nodes": [],
            }
        ]
    )
    assert len(drafts) == 1
    assert drafts[0].node_count == 1
