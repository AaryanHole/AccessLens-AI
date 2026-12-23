"""Run the vendored axe-core build inside the captured page.

The bundle is read from disk and injected with ``add_script_tag(path=...)``.
Nothing is fetched from a CDN, so the version that runs is exactly the version
recorded in the scan row.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.core.config import AXE_VERSION
from app.core.errors import AppError, ErrorCode
from app.core.logging import get_logger

logger = get_logger(__name__)

VENDOR_DIR = Path(__file__).resolve().parent / "vendor"
AXE_BUNDLE = VENDOR_DIR / "axe.min.js"

DEFAULT_RULESET = "wcag2a,wcag2aa,wcag21a,wcag21aa"
BEST_PRACTICE_TAG = "best-practice"

RUN_AXE_SCRIPT = """
async (options) => {
  const result = await window.axe.run(document, options);
  return {
    version: window.axe.version,
    violations: result.violations,
    incomplete: result.incomplete,
    passes: result.passes.length,
  };
}
"""


@dataclass(slots=True)
class AxeResult:
    version: str
    violations: list[dict]
    incomplete: list[dict]
    passes: int


def axe_available() -> bool:
    return AXE_BUNDLE.is_file()


def build_ruleset(wcag_level: str, include_best_practices: bool) -> str:
    """Compose the tag list from the requested WCAG level."""
    tags = ["wcag2a"]
    if wcag_level in {"AA", "AAA"}:
        tags.append("wcag2aa")
    tags.extend(["wcag21a"])
    if wcag_level in {"AA", "AAA"}:
        tags.append("wcag21aa")
    if wcag_level == "AAA":
        tags.extend(["wcag2aaa", "wcag21aaa"])
    if include_best_practices:
        tags.append(BEST_PRACTICE_TAG)
    return ",".join(tags)


async def run_axe(page, ruleset: str = DEFAULT_RULESET) -> AxeResult:  # type: ignore[no-untyped-def]
    if not axe_available():
        raise AppError(
            ErrorCode.INTERNAL,
            "The vendored axe-core bundle is missing from the installation.",
            status_code=500,
            details={"expected": str(AXE_BUNDLE)},
        )

    try:
        await page.add_script_tag(path=str(AXE_BUNDLE))
        payload = await page.evaluate(
            RUN_AXE_SCRIPT,
            {
                "runOnly": {"type": "tag", "values": [tag for tag in ruleset.split(",") if tag]},
                "resultTypes": ["violations", "incomplete"],
                "reporter": "v2",
            },
        )
    except AppError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise AppError(
            ErrorCode.NAVIGATION_FAILED,
            "axe-core could not run on this page. The document may have replaced itself during the scan.",
            status_code=502,
            details={"error": type(exc).__name__},
        ) from exc

    return _from_payload(payload)


async def run_axe_evaluated(page, ruleset: str = DEFAULT_RULESET) -> AxeResult:  # type: ignore[no-untyped-def]
    """Run the bundle in a page whose CSP blocks script tags.

    The sandbox injects axe as a nonce-carrying script element, and executes the
    runner through ``page.evaluate`` (which is not subject to the page CSP). This
    keeps the same pinned bundle and result shape as a live scan.
    """
    if not axe_available():
        raise AppError(
            ErrorCode.INTERNAL,
            "The vendored axe-core bundle is missing from the installation.",
            status_code=500,
            details={"expected": str(AXE_BUNDLE)},
        )
    source = AXE_BUNDLE.read_text(encoding="utf-8")
    try:
        injected = await page.evaluate(
            """({source, nonce}) => {
              const element = document.createElement('script');
              element.nonce = nonce;
              element.textContent = source;
              document.head.appendChild(element);
              return typeof window.axe !== 'undefined';
            }""",
            {"source": source, "nonce": SANDBOX_SCRIPT_NONCE},
        )
        if not injected:
            raise AppError(
                ErrorCode.VERIFY_FAILED,
                "axe-core could not be injected into the sandbox.",
                status_code=502,
            )
        payload = await page.evaluate(
            RUN_AXE_SCRIPT,
            {
                "runOnly": {"type": "tag", "values": [tag for tag in ruleset.split(",") if tag]},
                "resultTypes": ["violations", "incomplete"],
                "reporter": "v2",
            },
        )
    except AppError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise AppError(
            ErrorCode.VERIFY_FAILED,
            "axe-core could not run in the sandbox.",
            status_code=502,
            details={"error": type(exc).__name__},
        ) from exc
    return _from_payload(payload)


#: Shared with ``scanner.sandbox``; the CSP allows exactly this nonce.
SANDBOX_SCRIPT_NONCE = "accesslens-sandbox"


def _from_payload(payload: dict) -> AxeResult:
    version = str(payload.get("version") or "")
    if version and version != AXE_VERSION:
        logger.warning(
            "axe_version_mismatch",
            extra={"event": "axe.version_mismatch"},
        )

    return AxeResult(
        version=version or AXE_VERSION,
        violations=list(payload.get("violations") or []),
        incomplete=list(payload.get("incomplete") or []),
        passes=int(payload.get("passes") or 0),
    )


__all__ = [
    "AXE_BUNDLE",
    "DEFAULT_RULESET",
    "RUN_AXE_SCRIPT",
    "SANDBOX_SCRIPT_NONCE",
    "AxeResult",
    "axe_available",
    "build_ruleset",
    "run_axe",
    "run_axe_evaluated",
]
