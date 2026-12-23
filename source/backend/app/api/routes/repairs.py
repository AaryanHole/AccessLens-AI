"""REPAIR + VERIFY API.

Generation is idempotent for an identical prompt: the stored repair is returned
with 200 instead of inserting a duplicate. Verification always runs the sandbox;
nothing is cached as a "pass".
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_app_settings, get_browser, get_session
from app.core.config import Settings
from app.schemas.repair import (
    RepairOptions,
    RepairRead,
    SandboxPreviewRead,
    VerificationRead,
)
from app.scanner.browser import BrowserManager
from app.services import repair_service, verify_service

router = APIRouter(tags=["Repairs"])


@router.post(
    "/issues/{issue_id}/repairs",
    response_model=RepairRead,
    status_code=201,
    summary="Generate a validated repair patch for an issue",
)
async def create_repair(
    issue_id: str,
    response: Response,
    payload: RepairOptions | None = None,
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_session),
) -> RepairRead:
    repair, created = await repair_service.suggest(
        session, settings, issue_id, payload or RepairOptions()
    )
    if not created:
        response.status_code = 200
    return repair


@router.get(
    "/issues/{issue_id}/repairs",
    response_model=list[RepairRead],
    summary="Repair history for an issue, newest first",
)
async def list_repairs(
    issue_id: str,
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_session),
) -> list[RepairRead]:
    return await repair_service.list_for_issue(session, issue_id, settings)


@router.post(
    "/repairs/{repair_id}/sandbox-preview",
    response_model=SandboxPreviewRead,
    summary="Apply a validated patch to the isolated sandbox copy and return both pages",
)
async def preview_repair(
    repair_id: str,
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_session),
    browser: BrowserManager = Depends(get_browser),
) -> SandboxPreviewRead:
    return await verify_service.sandbox_preview(session, settings, browser, repair_id)


@router.post(
    "/repairs/{repair_id}/reject",
    response_model=RepairRead,
    summary="Reject a stored repair so it is not offered again",
)
async def reject_repair(
    repair_id: str,
    session: AsyncSession = Depends(get_session),
) -> RepairRead:
    return await repair_service.reject(session, repair_id)


@router.post(
    "/repairs/{repair_id}/verify",
    response_model=VerificationRead,
    status_code=201,
    summary="Trial a patch in the offline sandbox and report the real delta",
)
async def verify_repair(
    repair_id: str,
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_session),
    browser: BrowserManager = Depends(get_browser),
) -> VerificationRead:
    return await verify_service.verify(session, settings, browser, repair_id)


@router.get(
    "/repairs/{repair_id}/verifications",
    response_model=list[VerificationRead],
    summary="Verification history for a repair, newest first",
)
async def list_verifications(
    repair_id: str,
    session: AsyncSession = Depends(get_session),
) -> list[VerificationRead]:
    return await verify_service.list_verifications(session, repair_id)


__all__ = ["router"]
