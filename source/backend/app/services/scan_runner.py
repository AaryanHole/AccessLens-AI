"""Async scan runner.

One worker drains a bounded queue; a semaphore limits concurrent scans; each scan
is wrapped in ``asyncio.wait_for(SCAN_TIMEOUT_S)`` so a hostile page cannot pin a
worker. Stage events are written as they happen, so the UI can show real progress
instead of a spinner.

Findings are persisted incrementally. If the time budget runs out after axe has
reported, the timeout path commits the page row, the issues and whatever evidence
exists (architecture §5.1: ``failed/TIMEOUT`` with partial results kept).
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import APP_VERSION, AXE_VERSION, Settings
from app.core.errors import AppError, ErrorCode
from app.core.logging import get_logger, redact
from app.models import Scan
from app.models.base import utc_now
from app.repositories import scans as repo
from app.scanner import browser as browser_module
from app.scanner.axe_runner import run_axe
from app.scanner.demo_registry import load_demo
from app.scanner.evidence import (
    capture_document,
    capture_node_evidence,
    capture_page_screenshot,
)
from app.scanner.deterministic_pipeline import (
    DeterministicScanResult,
    collect_deterministic_scan,
    deterministic_issue_drafts,
    manual_review_summary,
)
from app.scanner.interaction_pipeline import (
    InteractionScanResult,
    collect_interaction_scan_isolated,
    interaction_issue_drafts,
    interaction_manual_review_summary,
    visual_focus_issue_drafts,
    visual_focus_manual_review_summary,
)
from app.scanner.network_guard import NetworkGuard, block_everything
from app.scanner.normalizer import IssueDraft, normalize
from app.scanner.rules_meta import severity_rank
from app.scanner.page_capture import dismiss_dialogs, navigate, set_html
from app.scanner.scoring import ScoredIssue, score_issues
from app.scanner.url_guard import validate_target

logger = get_logger(__name__)

StageFn = Callable[[str, str], Awaitable[None]]

#: A stuck renderer must not hold the worker past the scan budget.
CONTEXT_CLOSE_TIMEOUT_S = 5.0


class ScanCancelled(Exception):
    """Raised at a stage boundary when cancellation was requested."""


@dataclass(slots=True)
class PartialScan:
    """What a scan has produced so far, kept outside the ORM for recovery."""

    page: repo.PageData | None = None
    drafts: list[IssueDraft] = field(default_factory=list)
    axe_version: str | None = None


class ScanRunner:
    def __init__(
        self,
        *,
        settings: Settings,
        browser: browser_module.BrowserManager,
        session_factory: async_sessionmaker[AsyncSession],
        evidence_root: Path,
    ) -> None:
        self.settings = settings
        self.browser = browser
        self.session_factory = session_factory
        self.evidence_root = evidence_root
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._semaphore = asyncio.Semaphore(settings.scan_concurrency)
        self._worker: asyncio.Task[None] | None = None
        self._pending = 0
        self._cancelled: set[str] = set()
        self._running: set[str] = set()

    # -- lifecycle ---------------------------------------------------------

    async def start(self) -> None:
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._loop(), name="accesslens-scan-runner")
            logger.info("scan_runner_started", extra={"event": "scan.runner_started"})

    async def shutdown(self) -> None:
        worker = self._worker
        self._worker = None
        if worker is not None:
            worker.cancel()
            try:
                await worker
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            logger.info("scan_runner_stopped", extra={"event": "scan.runner_stopped"})

    # -- queue -------------------------------------------------------------

    @property
    def has_capacity(self) -> bool:
        return self._pending < self.settings.scan_queue_max

    @property
    def pending(self) -> int:
        return self._pending

    async def enqueue(self, scan_id: str) -> None:
        if not self.has_capacity:
            raise AppError(
                ErrorCode.SCAN_BUSY,
                "The scan queue is full. Wait for a running scan to finish.",
                status_code=429,
                details={"queue_max": self.settings.scan_queue_max},
            )
        self._pending += 1
        await self._queue.put(scan_id)

    def request_cancel(self, scan_id: str) -> None:
        self._cancelled.add(scan_id)

    def is_running(self, scan_id: str) -> bool:
        return scan_id in self._running

    # -- worker ------------------------------------------------------------

    async def _loop(self) -> None:
        while True:
            scan_id = await self._queue.get()
            try:
                async with self._semaphore:
                    await self._process(scan_id)
            except asyncio.CancelledError:
                self._queue.task_done()
                raise
            except Exception:  # noqa: BLE001 - one bad scan must not kill the loop
                logger.exception("scan_worker_error", extra={"event": "scan.worker_error"})
            finally:
                self._pending = max(0, self._pending - 1)
                self._queue.task_done()

    async def _process(self, scan_id: str) -> None:
        async with self.session_factory() as session:
            scan = await repo.get_scan(session, scan_id)
            if scan is None or scan.status != "queued":
                self._cancelled.discard(scan_id)
                return

            started = time.monotonic()
            self._running.add(scan_id)
            partial = PartialScan()
            await repo.set_status(
                session, scan, status="running", started_at=utc_now()
            )

            async def stage(name: str, message: str) -> None:
                await repo.set_status(session, scan, status="running", stage=name)
                await repo.add_event(session, scan.id, stage=name, message=message)

            def check_cancel() -> None:
                if scan_id in self._cancelled:
                    raise ScanCancelled()

            try:
                await asyncio.wait_for(
                    self._scan(scan, session, stage, check_cancel, started, partial),
                    timeout=self.settings.scan_timeout_s,
                )
            except ScanCancelled:
                duration = int((time.monotonic() - started) * 1000)
                await repo.set_status(
                    session,
                    scan,
                    status="cancelled",
                    stage="cancelled",
                    finished_at=utc_now(),
                    duration_ms=duration,
                )
                await repo.add_event(
                    session, scan.id, stage="cancelled", message="Scan cancelled by the operator."
                )
            except (TimeoutError, asyncio.TimeoutError):
                await self._record_timeout(session, scan, partial, started)
            except AppError as exc:
                await self._fail(session, scan, exc.code, exc.message, started)
            except Exception as exc:  # noqa: BLE001
                logger.exception("scan_failed", extra={"event": "scan.failed"})
                await self._fail(
                    session,
                    scan,
                    ErrorCode.INTERNAL,
                    f"The scan failed unexpectedly ({type(exc).__name__}).",
                    started,
                )
            finally:
                self._cancelled.discard(scan_id)
                self._running.discard(scan_id)

    async def _record_timeout(
        self,
        session: AsyncSession,
        scan: Scan,
        partial: PartialScan,
        started: float,
    ) -> None:
        """Keep the captured findings, then record the timeout on the same row."""
        duration = int((time.monotonic() - started) * 1000)
        kept = len(partial.drafts)
        message = (
            f"The scan exceeded its {self.settings.scan_timeout_s} second budget and was stopped. "
            + (
                f"Partial results from {kept} issue(s) were kept."
                if kept
                else "No findings had been captured yet, so there is nothing to keep."
            )
        )

        try:
            # The cancelled task may have left the session mid-transaction.
            await session.rollback()
            scan = await session.merge(scan)
            await repo.record_timeout(
                session,
                scan,
                page=partial.page,
                drafts=partial.drafts,
                axe_version=partial.axe_version,
                error_code=ErrorCode.TIMEOUT.value,
                error_message=message,
                event_message=message,
                finished_at=utc_now(),
                duration_ms=duration,
            )
        except Exception:  # noqa: BLE001 - the timeout must still be visible
            logger.exception(
                "scan_timeout_record_failed",
                extra={"event": "scan.timeout_record_failed"},
            )
            await self._fail(session, scan, ErrorCode.TIMEOUT, message, started)

    async def _fail(
        self,
        session: AsyncSession,
        scan: Scan,
        code: ErrorCode,
        message: str,
        started: float,
    ) -> None:
        # A failed write leaves the session in a pending-rollback state; clear it
        # before recording the failure, or the status write fails too.
        try:
            await session.rollback()
            scan = await session.merge(scan)
        except Exception:  # noqa: BLE001 - the failure report is best effort
            logger.exception("scan_rollback_failed", extra={"event": "scan.rollback_failed"})
        await repo.set_status(
            session,
            scan,
            status="failed",
            stage="failed",
            error_code=code.value,
            error_message=redact(message),
            finished_at=utc_now(),
            duration_ms=int((time.monotonic() - started) * 1000),
        )
        await repo.add_event(
            session, scan.id, stage="failed", message=redact(message), level="error"
        )

    # -- pipeline ----------------------------------------------------------

    async def _scan(
        self,
        scan: Scan,
        session: AsyncSession,
        stage: StageFn,
        check_cancel: Callable[[], None],
        started: float,
        partial: PartialScan,
    ) -> None:
        viewport = self._viewport(scan)
        resolved = None
        demo = None

        await stage("resolving", "Validating the scan target.")
        if scan.target_type == "demo":
            demo = load_demo(scan.demo_slug or "")
            scan.final_url = demo.url
        else:
            resolved = await validate_target(
                scan.requested_url or "",
                allow_arbitrary=self.settings.arbitrary_url_scans_enabled,
            )
            scan.final_url = resolved.url

        check_cancel()

        if not self.browser.is_running:
            raise AppError(
                ErrorCode.INTERNAL,
                "Chromium is not running, so the page cannot be scanned. "
                "Run `playwright install chromium` and restart the API.",
                status_code=503,
            )

        context = await self.browser.new_context(viewport=viewport)
        page = await context.new_page()
        await dismiss_dialogs(page)
        try:
            if demo is not None:
                stats = await block_everything(page)
                await stage("navigating", "Rendering the bundled fixture with egress disabled.")
                capture = await set_html(page, demo.html, url=demo.url)
            else:
                assert resolved is not None
                guard = NetworkGuard()
                await guard.install(page)
                await stage("navigating", f"Loading {resolved.url}.")
                capture = await navigate(
                    page,
                    resolved.url,
                    timeout_ms=int(self.settings.scan_timeout_s * 700),
                )
                await guard.verify_final_url(page.url)
                stats = guard.stats
                scan.final_url = capture.final_url

            check_cancel()
            scan.final_url = capture.final_url
            scan.page_title = capture.title or None
            scan.http_status = capture.http_status

            await stage("settling", "Page settled; the document is ready.")
            check_cancel()
            document_html = await page.content()

            await stage("injecting_axe", f"Injecting axe-core {AXE_VERSION} from the local bundle.")
            result = await run_axe(page, scan.ruleset)
            await stage(
                "running_axe",
                f"axe found {len(result.violations)} failing rule(s) "
                f"across {sum(len(v.get('nodes') or []) for v in result.violations)} node(s).",
            )
            check_cancel()

            axe_for_dedupe: list[dict[str, Any]] = []
            for collection in (result.violations, result.incomplete):
                for violation in collection:
                    rule_id = violation.get("id")
                    for node in violation.get("nodes") or []:
                        target = node.get("target") or []
                        selector = next(
                            (item for item in target if isinstance(item, str)), ""
                        )
                        axe_for_dedupe.append(
                            {"rule_id": rule_id, "selector": selector}
                        )
            try:
                deterministic = await collect_deterministic_scan(
                    page, document_html, axe_findings=axe_for_dedupe
                )
            except Exception:  # noqa: BLE001 - deterministic checks must not kill a scan
                logger.warning(
                    "deterministic_checks_failed",
                    extra={"event": "scan.deterministic_failed"},
                    exc_info=True,
                )
                deterministic = DeterministicScanResult(
                    uncertainties=["Deterministic checks failed to run for this page."]
                )
            confirmed_count = len(deterministic.confirmed_findings)
            manual_count = len(deterministic.manual_review_findings)
            suppressed_count = len(deterministic.suppressed_duplicates)
            deterministic_message = (
                f"Deterministic checks: {confirmed_count} confirmed finding(s), "
                f"{manual_count} manual-review item(s) (not counted as confirmed failures), "
                f"{suppressed_count} axe duplicate(s) suppressed."
            )
            manual_lines = manual_review_summary(deterministic)
            if manual_lines:
                deterministic_message += " Manual review: " + "; ".join(manual_lines)
            await stage("running_deterministic", deterministic_message[:1000])
            check_cancel()

            try:
                interaction = await collect_interaction_scan_isolated(
                    self.browser,
                    document_html,
                    viewport=viewport,
                    axe_findings=axe_for_dedupe,
                )
            except Exception:  # noqa: BLE001 - interaction checks must not kill a scan
                logger.warning(
                    "interaction_checks_failed",
                    extra={"event": "scan.interaction_failed"},
                    exc_info=True,
                )
                interaction = InteractionScanResult(
                    uncertainties=["Playwright interaction checks failed to run for this page."]
                )
            interaction_confirmed = len(interaction.confirmed_findings)
            interaction_manual = len(interaction.manual_review_findings)
            interaction_suppressed = len(interaction.suppressed_duplicates)
            interaction_message = (
                f"Interaction checks: {interaction_confirmed} confirmed finding(s), "
                f"{interaction_manual} manual-review item(s) (not counted as confirmed failures), "
                f"{interaction_suppressed} axe duplicate(s) suppressed."
            )
            interaction_lines = interaction_manual_review_summary(interaction)
            if interaction_lines:
                interaction_message += " Manual review: " + "; ".join(interaction_lines)
            visual_confirmed = len(
                [f for f in interaction.visual_findings if f.confirmed_failure]
            )
            visual_manual_lines = visual_focus_manual_review_summary(interaction)
            if visual_confirmed or visual_manual_lines:
                interaction_message += (
                    f" Visual focus: {visual_confirmed} confirmed finding(s)"
                )
                if visual_manual_lines:
                    interaction_message += (
                        ", manual review: " + "; ".join(visual_manual_lines)
                    )
                interaction_message += "."
            for note in interaction.uncertainties + interaction.visual_uncertainties:
                interaction_message += f" Uncertainty: {note}"
            await stage("running_interactions", interaction_message[:1000])
            check_cancel()

            drafts = (
                normalize(result.violations)
                + deterministic_issue_drafts(deterministic)
                + interaction_issue_drafts(interaction)
                + visual_focus_issue_drafts(interaction)
            )
            drafts.sort(key=lambda draft: (severity_rank(draft.impact), draft.rule_id))
            partial.page = repo.PageData(
                url=capture.requested_url,
                final_url=capture.final_url,
                http_status=capture.http_status,
                title=capture.title or None,
                load_ms=capture.load_ms,
            )
            partial.drafts = drafts
            partial.axe_version = result.version

            await stage(
                "capturing_evidence",
                f"Recording {len(drafts)} issue(s); "
                f"{stats.blocked} request(s) blocked by the network guard.",
            )
            # Write before the slow part. If the budget runs out while evidence is
            # being captured, the page row and issues already exist and survive.
            await repo.save_findings(
                session,
                scan,
                page=partial.page,
                drafts=drafts,
                axe_version=result.version,
            )
            check_cancel()

            partial.page.screenshot_path = await capture_page_screenshot(
                page, self.evidence_root, scan.id
            )
            (
                partial.page.document_path,
                partial.page.document_bytes,
            ) = await capture_document(page, self.evidence_root, scan.id)
            await repo.save_findings(
                session,
                scan,
                page=partial.page,
                drafts=drafts,
                axe_version=result.version,
            )
            check_cancel()

            await capture_node_evidence(page, self.evidence_root, scan.id, drafts)
            await repo.save_findings(
                session,
                scan,
                page=partial.page,
                drafts=drafts,
                axe_version=result.version,
            )
            check_cancel()

            breakdown = score_issues(
                [
                    ScoredIssue(impact=draft.impact, node_count=max(1, draft.node_count))
                    for draft in drafts
                ]
            )
            await stage(
                "scoring",
                f"AccessLens Health Score {breakdown.score} from {len(drafts)} issue(s).",
            )

            await stage("persisting", "Finalising the scan record.")
            await repo.finalize_scan(
                session,
                scan,
                breakdown=breakdown,
                axe_version=result.version,
                finished_at=utc_now(),
                duration_ms=int((time.monotonic() - started) * 1000),
            )
            await repo.add_event(
                session,
                scan.id,
                stage="completed",
                message=f"Scan completed with {len(drafts)} issue(s).",
            )
        finally:
            await self._close_context(context)

    async def _close_context(self, context: Any) -> None:
        """Close the browser context, bounded.

        ``wait_for`` waits for the cancelled task to finish, so unbounded cleanup
        would turn a spent budget into a stuck worker instead of a timeout.
        """
        try:
            await asyncio.wait_for(context.close(), timeout=CONTEXT_CLOSE_TIMEOUT_S)
        except (asyncio.TimeoutError, TimeoutError):
            logger.warning(
                "context_close_timeout", extra={"event": "scan.context_close_timeout"}
            )
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            logger.info("context_close_failed", extra={"event": "scan.context_close_failed"})

    def _viewport(self, scan: Scan) -> dict[str, int]:
        try:
            payload: Any = json.loads(scan.viewport_json)
            return {
                "width": int(payload.get("width", self.settings.viewport_width)),
                "height": int(payload.get("height", self.settings.viewport_height)),
            }
        except (ValueError, TypeError, AttributeError):
            return {
                "width": self.settings.viewport_width,
                "height": self.settings.viewport_height,
            }


__all__ = ["PartialScan", "ScanCancelled", "ScanRunner"]
