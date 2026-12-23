"""Phase 7A focused regression tests for verification status integrity & deduplication."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, PropertyMock, patch

import pytest

from app.core.config import Settings
from app.db.init_db import init_db
from app.db.session import build_engine, build_session_factory
from app.models import Issue, IssueNode, Repair, Scan, ScanPage
from app.repair.deduplication import canonical_patch_signature
from app.scanner.browser import BrowserManager
from app.scanner.sandbox import SandboxScan
from app.services import verify_service


def test_canonical_patch_signature_distinguishes_target_selectors() -> None:
    sig_a = canonical_patch_signature(
        "markup",
        '<button aria-label="Save" type="button">Save</button>',
        target_selector="#save-primary",
    )
    sig_b = canonical_patch_signature(
        "markup",
        '<button aria-label="Save" type="button">Save</button>',
        target_selector="#save-secondary",
    )
    assert sig_a != sig_b

    # Same selector with reordered attributes and extra whitespace still deduplicates
    sig_a_reordered = canonical_patch_signature(
        "markup",
        '<button type="button"   aria-label="Save">  Save </button>',
        target_selector="  #save-primary ",
    )
    assert sig_a == sig_a_reordered


def test_canonical_patch_signature_backward_compatible_without_selector() -> None:
    sig_1 = canonical_patch_signature("markup", '<img src="a.png" alt="">')
    sig_2 = canonical_patch_signature("markup", '<img alt="" src="a.png">')
    assert sig_1 == sig_2


@pytest.mark.parametrize(
    ("before_nodes", "after_nodes", "new_violations", "expected_verif", "expected_repair"),
    [
        (1, 0, 0, "pass", "verified"),
        (1, 0, 1, "partial", "partial"),
        (2, 1, 0, "partial", "partial"),
        (1, 1, 0, "fail", "failed"),
        (0, 0, 0, "error", "failed"),
    ],
)
def test_verify_maps_every_outcome_without_promoting_partial_to_verified(
    tmp_path: Path,
    before_nodes: int,
    after_nodes: int,
    new_violations: int,
    expected_verif: str,
    expected_repair: str,
) -> None:
    doc = (
        '<!doctype html><html lang="en"><head><title>T</title></head>'
        '<body><main><img id="hero" src="hero.png"></main></body></html>'
    )
    after_doc = (
        '<!doctype html><html lang="en"><head><title>T</title></head>'
        '<body><main><img id="hero" src="hero.png" alt=""></main></body></html>'
    )
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / f'v_{expected_verif}_{new_violations}_{after_nodes}.db'}",
        evidence_dir=tmp_path / "evidence",
        browser_enabled=True,
    )

    def _scan_result(count: int, extra_rule: bool = False) -> SandboxScan:
        violations = []
        if count > 0:
            violations.append(
                {
                    "id": "image-alt",
                    "help": "Images must have alternate text",
                    "nodes": [{"target": ["#hero"]}] * count,
                }
            )
        if extra_rule:
            violations.append(
                {
                    "id": "region",
                    "help": "All page content should be contained by landmarks",
                    "nodes": [{"target": ["#hero"]}],
                }
            )
        return SandboxScan(version="4.14.1", violations=violations, incomplete=[], passes=1)

    async def run() -> None:
        engine = build_engine(settings.database_url)
        factory = build_session_factory(engine)
        await init_db(engine, factory)
        doc_path = settings.evidence_dir / "scan-v" / "document.html"
        doc_path.parent.mkdir(parents=True, exist_ok=True)
        doc_path.write_text(doc, encoding="utf-8")

        async with factory() as db:
            db.add(
                Scan(
                    id="scan-v",
                    status="completed",
                    target_type="demo",
                    target_input="smoke",
                    demo_slug="smoke",
                    page_title="T",
                    wcag_level="AA",
                    ruleset="wcag2a,wcag2aa,wcag21a,wcag21aa",
                    viewport_json='{"width":1280,"height":800}',
                    page_count=1,
                    total_issues=1,
                )
            )
            db.add(
                ScanPage(
                    id="page-v",
                    scan_id="scan-v",
                    url="https://example.invalid",
                    title="T",
                    document_path="document.html",
                )
            )
            db.add(
                Issue(
                    id="iss-v",
                    scan_id="scan-v",
                    page_id="page-v",
                    rule_id="image-alt",
                    impact="critical",
                    principle="perceivable",
                    title="Images must have alternate text",
                    description="desc",
                    wcag_tags='["wcag2a"]',
                    node_count=1,
                    health_cost=10,
                    fingerprint="sha1:v",
                )
            )
            db.add(
                IssueNode(
                    id="node-v",
                    issue_id="iss-v",
                    ordinal=1,
                    target_selectors='["#hero"]',
                    html_snippet='<img id="hero" src="hero.png">',
                    failure_summary="Missing alt",
                )
            )
            db.add(
                Repair(
                    id="rep-v",
                    issue_id="iss-v",
                    provider="null",
                    model="rulebook",
                    prompt_hash="hv",
                    patch_kind="markup",
                    code_before='<img id="hero" src="hero.png">',
                    code_after='<img id="hero" src="hero.png" alt="">',
                    language="html",
                    status="suggested",
                )
            )
            await db.commit()

            browser = BrowserManager(headless=True)
            with (
                patch.object(BrowserManager, "is_running", new_callable=PropertyMock, return_value=True),
                patch.object(
                    verify_service,
                    "render_and_scan",
                    new=AsyncMock(
                        side_effect=[
                            _scan_result(before_nodes),
                            _scan_result(after_nodes, extra_rule=new_violations > 0),
                        ]
                    ),
                ),
                patch.object(
                    verify_service,
                    "apply_patch_to_document",
                    new=AsyncMock(return_value=after_doc),
                ),
            ):
                ver = await verify_service.verify(db, settings, browser, "rep-v")
                assert ver.status == expected_verif
                refreshed = await db.get(Repair, "rep-v")
                assert refreshed is not None
                assert refreshed.status == expected_repair

        await engine.dispose()

    asyncio.run(run())
