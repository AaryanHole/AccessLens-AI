"""Demo API: the catalogue, a preview document and a demo scan launcher."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_app_settings, get_runner, get_session
from app.core.config import Settings
from app.schemas.demo import DemoCatalogRead, DemoScanRequest
from app.schemas.scan import ScanRead
from app.services import demo_service, scan_service
from app.services.scan_runner import ScanRunner

router = APIRouter(prefix="/demos", tags=["Demos"])


@router.get("", response_model=DemoCatalogRead, summary="The bundled teaching demos")
async def list_demos() -> DemoCatalogRead:
    return demo_service.catalog()


@router.get(
    "/{slug}/preview",
    response_class=HTMLResponse,
    summary="Serve a fixture document for the sandboxed preview",
)
async def preview_demo(slug: str) -> HTMLResponse:
    html, _title = demo_service.preview(slug)
    return HTMLResponse(
        content=html,
        headers={
            "Content-Security-Policy": demo_service.PREVIEW_CSP,
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/{slug}/scan",
    response_model=ScanRead,
    status_code=202,
    summary="Scan a bundled demo (broken or accessible variant)",
)
async def scan_demo(
    slug: str,
    payload: DemoScanRequest | None = None,
    session: AsyncSession = Depends(get_session),
    runner: ScanRunner = Depends(get_runner),
    settings: Settings = Depends(get_app_settings),
) -> ScanRead:
    scan = await demo_service.create_demo_scan(
        session, runner, settings, slug, payload or DemoScanRequest()
    )
    return scan_service.to_read(scan)


__all__ = ["router"]
