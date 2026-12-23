"""Screenshots and captured documents on disk, with paths that stay in the store.

Every path is relative to the evidence root and validated on the way out, so a
crafted scan id or filename cannot escape the directory.
"""

from __future__ import annotations

from pathlib import Path

from app.core.logging import get_logger
from app.scanner.normalizer import IssueDraft

logger = get_logger(__name__)

DOCUMENT_LIMIT_BYTES = 2 * 1024 * 1024
MAX_NODE_SHOTS = 10


def scan_dir(root: Path, scan_id: str) -> Path:
    directory = (root / scan_id).resolve()
    root_resolved = root.resolve()
    if root_resolved not in directory.parents and directory != root_resolved:
        raise ValueError("scan id escapes the evidence directory")
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def safe_path(root: Path, scan_id: str, filename: str) -> Path:
    """Resolve an evidence file, refusing anything outside the scan's directory."""
    if "/" in filename or "\\" in filename or filename in {".", ".."}:
        raise ValueError("invalid evidence filename")
    base = (root / scan_id).resolve()
    candidate = (base / filename).resolve()
    if base not in candidate.parents:
        raise ValueError("evidence path escapes the scan directory")
    return candidate


async def capture_page_screenshot(page, root: Path, scan_id: str) -> str | None:  # type: ignore[no-untyped-def]
    try:
        directory = scan_dir(root, scan_id)
        path = directory / "page.png"
        await page.screenshot(path=str(path), full_page=True)
        return path.name
    except Exception:  # noqa: BLE001 - evidence is best effort, never fatal
        logger.warning("page_screenshot_failed", extra={"event": "evidence.page_failed"})
        return None


async def capture_document(page, root: Path, scan_id: str) -> tuple[str | None, int]:  # type: ignore[no-untyped-def]
    try:
        directory = scan_dir(root, scan_id)
        html = await page.content()
        encoded = html.encode("utf-8")
        truncated = len(encoded) > DOCUMENT_LIMIT_BYTES
        if truncated:
            encoded = encoded[:DOCUMENT_LIMIT_BYTES]
            html = encoded.decode("utf-8", errors="ignore") + "\n<!-- truncated by AccessLens -->"
        path = directory / "document.html"
        path.write_text(html, encoding="utf-8")
        return path.name, len(encoded)
    except Exception:  # noqa: BLE001
        logger.warning("document_capture_failed", extra={"event": "evidence.document_failed"})
        return None, 0


async def capture_node_evidence(
    page, root: Path, scan_id: str, drafts: list[IssueDraft]
) -> None:  # type: ignore[no-untyped-def]
    """Fill in bounding boxes and element screenshots for the first N nodes."""
    remaining = MAX_NODE_SHOTS
    directory = scan_dir(root, scan_id)
    index = 0

    for draft in drafts:
        for node in draft.nodes:
            if not node.target:
                continue
            selector = node.target[0]
            try:
                locator = page.locator(selector).first
                box = await locator.bounding_box(timeout=1_500)
            except Exception:  # noqa: BLE001 - selector may not survive axe
                continue

            if box is not None:
                node.bbox = {
                    "x": round(float(box["x"]), 2),
                    "y": round(float(box["y"]), 2),
                    "width": round(float(box["width"]), 2),
                    "height": round(float(box["height"]), 2),
                }
                node.is_hidden = bool(box["width"] <= 0 or box["height"] <= 0)

            if remaining <= 0 or node.is_hidden:
                continue

            index += 1
            filename = f"node-{index}.png"
            try:
                await locator.screenshot(path=str(directory / filename), timeout=2_500)
                node.screenshot_path = filename
                remaining -= 1
            except Exception:  # noqa: BLE001
                logger.info("node_screenshot_failed", extra={"event": "evidence.node_failed"})


__all__ = [
    "DOCUMENT_LIMIT_BYTES",
    "MAX_NODE_SHOTS",
    "capture_document",
    "capture_node_evidence",
    "capture_page_screenshot",
    "safe_path",
    "scan_dir",
]
