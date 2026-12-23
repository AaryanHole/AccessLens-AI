"""Demo catalogue use cases: list fixtures, serve a preview, enqueue a demo scan.

Nothing here fabricates a finding. A demo scan goes through the same
``scan_service`` path as any other target and persists its own issues, evidence
and score; the manifest's ``expected_rules`` exists so a test can check the
scanner against itself.
"""

from __future__ import annotations

from app.core.config import AXE_VERSION, Settings
from app.core.errors import AppError, ErrorCode
from app.models import Scan
from app.schemas.demo import (
    DemoCatalogRead,
    DemoKeyboardRead,
    DemoRead,
    DemoScanOptionsRead,
    DemoScanRequest,
)
from app.schemas.scan import ScanCreate
from app.scanner.demo_registry import (
    DemoVariant,
    get_fixture,
    list_demos,
    load_demo,
    scan_slug_for,
)
from app.services import scan_service

#: Exactly the architecture's preview policy: no network, inline CSS and scripts.
PREVIEW_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'"
)

CATALOG_NOTE = (
    "Every demo is scanned with real Chromium and the vendored axe-core bundle, and "
    "the result is persisted like any other scan. The accessible variant is a second "
    "document, so switching to it produces a new scan with its own findings."
)


def catalog() -> DemoCatalogRead:
    entries = [
        DemoRead(
            slug=item["slug"],
            title=item["title"],
            summary=item["summary"],
            lesson=item["lesson"],
            rule=item["rule"],
            difficulty=item["difficulty"],
            order=item["order"],
            expected_rules=item["expected_rules"],
            accessible_slug=item["accessible_slug"],
            accessible_expected_rules=item["accessible_expected_rules"],
            manual_only=item["manual_only"],
            keyboard=DemoKeyboardRead(**item["keyboard"]),
            scan_options=DemoScanOptionsRead(**item["scan_options"]),
        )
        for item in list_demos()
    ]
    return DemoCatalogRead(
        items=entries,
        total=len(entries),
        axe_version=AXE_VERSION,
        note=CATALOG_NOTE,
    )


def preview(slug: str) -> tuple[str, str]:
    """The fixture HTML and its title, ready to serve with ``PREVIEW_CSP``."""
    target = load_demo(slug)
    return target.html, target.title


async def create_demo_scan(
    session,  # type: ignore[no-untyped-def]
    runner,  # type: ignore[no-untyped-def]
    settings: Settings,
    slug: str,
    options: DemoScanRequest,
) -> Scan:
    resolved = get_fixture(slug)
    if resolved is None:
        raise AppError(
            ErrorCode.NOT_FOUND,
            f"No demo fixture is registered under {slug!r}.",
            status_code=404,
            details={"slug": slug},
        )

    fixture, inferred = resolved
    variant: DemoVariant = options.variant or inferred
    if inferred == "accessible" and variant == "broken":
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "That slug names the accessible variant; it cannot be scanned as the broken one.",
            status_code=400,
            details={"slug": slug, "variant": variant},
        )

    payload = ScanCreate(
        demo_slug=scan_slug_for(fixture, variant),
        wcag_level=options.wcag_level,
        include_best_practices=fixture.include_best_practices,
    )
    return await scan_service.create_scan(session, runner, settings, payload)


__all__ = ["CATALOG_NOTE", "PREVIEW_CSP", "catalog", "create_demo_scan", "preview"]
