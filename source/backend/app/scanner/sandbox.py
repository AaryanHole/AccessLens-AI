"""Offline repair sandbox: render local markup, run pinned axe, never touch a URL.

The sandbox is deliberately paranoid, because its input is model-generated:

1. markup is sanitised (scripts, frames, objects, event handlers and stylesheet
   links are removed) before it reaches Chromium;
2. a meta CSP allows only ``data:`` images, inline styles and one nonce for axe;
3. every non-``data:`` network request is aborted at the context level;
4. the page is built with ``set_content`` — there is no navigation, no URL and no
   connection to the original site.

The result is a real axe 4.14.1 run against a reconstructed local document, not a
claim about the live page (architecture §8.3).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from app.core.config import AXE_VERSION
from app.core.errors import AppError, ErrorCode
from app.core.logging import get_logger
from app.scanner.axe_runner import SANDBOX_SCRIPT_NONCE, run_axe_evaluated

logger = get_logger(__name__)

MAX_DOCUMENT_BYTES = 2 * 1024 * 1024
#: A patched document is sent to the browser as JSON for the preview step.
MAX_PREVIEW_BYTES = 1_500_000
RENDER_TIMEOUT_MS = 15_000
SCREENSHOT_TIMEOUT_MS = 10_000

CSP = (
    "default-src 'none'; "
    "style-src 'unsafe-inline'; "
    "img-src data: blob:; "
    "font-src data:; "
    f"script-src 'nonce-{SANDBOX_SCRIPT_NONCE}'; "
    "form-action 'none'; base-uri 'none'; frame-src 'none'"
)

_PAIRED = re.compile(
    r"<\s*(script|iframe|object|embed|noscript)\b[^>]*>.*?<\s*/\s*\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
_LEFTOVER_TAG = re.compile(
    r"<\s*/?\s*(script|iframe|object|embed|base|noscript)\b[^>]*>", re.IGNORECASE
)
_LINK_TAG = re.compile(r"<\s*link\b[^>]*>", re.IGNORECASE)
_REFRESH_META = re.compile(r"<\s*meta\b[^>]*http-equiv\s*=\s*[\"']?refresh[^>]*>", re.IGNORECASE)
_CSP_META = re.compile(
    r"<\s*meta\b[^>]*http-equiv\s*=\s*[\"']?content-security-policy[^>]*>",
    re.IGNORECASE,
)
_EVENT_ATTR = re.compile(r"\s+on[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.IGNORECASE)
_SRCDOC_ATTR = re.compile(r"\s+srcdoc\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.IGNORECASE)
_JAVASCRIPT_URL = re.compile(r"(\s(?:href|src|action|formaction)\s*=\s*[\"']?)\s*javascript:",
                             re.IGNORECASE)


@dataclass(slots=True, frozen=True)
class SandboxPatch:
    """A validated patch, reduced to the one operation the sandbox performs."""

    kind: str  # markup | css | structure
    code: str
    selector: str | None = None


@dataclass(slots=True)
class SandboxScan:
    version: str
    violations: list[dict]
    incomplete: list[dict]
    passes: int
    screenshot: str | None = None
    page_errors: tuple[str, ...] = ()


@dataclass(slots=True, frozen=True)
class PatchRender:
    """Both sides of one preview render, diffed from the same browser pass.

    ``before_html`` is the unpatched document exactly as Chromium serialised it
    inside the preview context; ``after_html`` is that same context after the
    patch. Comparing two documents the same browser produced keeps browser
    normalisation from masquerading as an author-authored change.
    """

    before_html: str
    after_html: str
    applied: bool


def _csp_meta() -> str:
    return (
        '<meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{CSP}">'
    )


def sanitize_document(html: str) -> str:
    """Remove executable markup, then install the sandbox CSP.

    This is a defence in depth, not the only one: the CSP and the request abort
    still stand if a pattern slips through.
    """
    if len(html.encode("utf-8")) > MAX_DOCUMENT_BYTES:
        raise AppError(
            ErrorCode.VERIFY_FAILED,
            "The captured document is too large for the sandbox.",
            status_code=422,
            details={"limit_bytes": MAX_DOCUMENT_BYTES},
        )

    cleaned = html
    for _ in range(4):
        updated = _PAIRED.sub("", cleaned)
        if updated == cleaned:
            break
        cleaned = updated
    cleaned = _LEFTOVER_TAG.sub("", cleaned)
    cleaned = _LINK_TAG.sub("", cleaned)
    cleaned = _REFRESH_META.sub("", cleaned)
    # The sandbox policy must be the one in force, not a site's stricter CSP that
    # would block the pinned axe injection.
    cleaned = _CSP_META.sub("", cleaned)
    cleaned = _SRCDOC_ATTR.sub("", cleaned)
    cleaned = _EVENT_ATTR.sub("", cleaned)
    cleaned = _JAVASCRIPT_URL.sub(r"\1#", cleaned)

    meta = _csp_meta()
    if re.search(r"<head\b[^>]*>", cleaned, re.IGNORECASE):
        cleaned = re.sub(
            r"(<head\b[^>]*>)",
            lambda match: match.group(1) + meta,
            cleaned,
            count=1,
            flags=re.IGNORECASE,
        )
    elif re.search(r"<html\b[^>]*>", cleaned, re.IGNORECASE):
        cleaned = re.sub(
            r"(<html\b[^>]*>)",
            lambda match: match.group(1) + f"<head>{meta}</head>",
            cleaned,
            count=1,
            flags=re.IGNORECASE,
        )
    else:
        cleaned = f"<!doctype html><html><head>{meta}</head><body>{cleaned}</body></html>"
    return cleaned


def build_fallback_document(snippet: str) -> str:
    """A minimal local document when a scan kept no captured HTML.

    No ``lang`` is invented: the sandbox must not hide a real language finding,
    and both sides of the comparison use the same shell.
    """
    return sanitize_document(
        "<!doctype html><html><head><title>AccessLens repair sandbox</title>"
        "<style>body{font-family:system-ui,sans-serif;margin:2rem;color:#111;background:#fff;}"
        "</style></head><body>"
        f"{snippet}"
        "</body></html>"
    )


async def _abort_non_local(route) -> None:  # type: ignore[no-untyped-def]
    url = route.request.url.lower()
    if url.startswith(("data:", "about:", "blob:")):
        await route.continue_()
        return
    logger.info("sandbox_request_blocked", extra={"event": "sandbox.request_blocked"})
    await route.abort()


def _apply_script() -> str:
    return """
    ({kind, code, selector}) => {
      if (kind === 'css') {
        const style = document.createElement('style');
        style.textContent = code;
        document.head.appendChild(style);
        return {ok: true};
      }
      if (kind === 'attribute') {
        // A root-tag attribute patch: set the captured attributes on the document
        // element only, so no content, child element or other attribute changes.
        let source;
        try {
          const parsed = new DOMParser().parseFromString(
            '<!doctype html>' + code + '<head></head><body></body></html>',
            'text/html',
          );
          source = parsed.documentElement;
        } catch (error) {
          return {ok: false, reason: 'invalid-root-tag'};
        }
        if (!source || source.tagName.toLowerCase() !== 'html') {
          return {ok: false, reason: 'invalid-root-tag'};
        }
        const root = document.documentElement;
        Array.from(source.attributes).forEach((attribute) => {
          root.setAttribute(attribute.name, attribute.value);
        });
        return {ok: true};
      }
      if (kind === 'markup') {
        let element;
        try {
          element = document.querySelector(selector);
        } catch (error) {
          return {ok: false, reason: 'invalid-selector'};
        }
        if (!element) return {ok: false, reason: 'selector-not-found'};
        element.outerHTML = code;
        return {ok: true};
      }
      return {ok: false, reason: 'unknown-kind'};
    }
    """


async def render_and_scan(
    browser,  # type: ignore[no-untyped-def]
    *,
    document: str,
    ruleset: str,
    viewport: dict[str, int],
    patch: SandboxPatch | None = None,
    screenshot_path: Path | None = None,
) -> SandboxScan:
    """Render one local document, optionally apply a patch, then run axe.

    The caller passes an already validated patch. This function never navigates,
    never starts a download and never writes outside ``screenshot_path``.
    """
    safe_html = sanitize_document(document)
    context = await browser.new_context(viewport=viewport)
    try:
        await context.route("**/*", _abort_non_local)
        page = await context.new_page()
        page_errors: list[str] = []
        page.on("pageerror", lambda exc: page_errors.append(str(exc)[:300]))
        await page.set_content(safe_html, wait_until="load", timeout=RENDER_TIMEOUT_MS)

        if patch is not None and patch.kind in {"markup", "css", "attribute"}:
            applied = await page.evaluate(
                _apply_script(),
                {
                    "kind": patch.kind,
                    "code": _sanitize_patch_fragment(patch.code),
                    "selector": patch.selector or "",
                },
            )
            if not isinstance(applied, dict) or not applied.get("ok"):
                reason = applied.get("reason") if isinstance(applied, dict) else "unknown"
                raise AppError(
                    ErrorCode.VERIFY_FAILED,
                    "The patch target could not be found in the captured document.",
                    status_code=422,
                    details={"reason": str(reason)},
                )

        result = await run_axe_evaluated(page, ruleset)

        screenshot: str | None = None
        if screenshot_path is not None:
            screenshot_path.parent.mkdir(parents=True, exist_ok=True)
            await page.screenshot(
                path=str(screenshot_path),
                full_page=True,
                timeout=SCREENSHOT_TIMEOUT_MS,
                animations="disabled",
            )
            screenshot = screenshot_path.name

        return SandboxScan(
            version=result.version or AXE_VERSION,
            violations=result.violations,
            incomplete=result.incomplete,
            passes=result.passes,
            screenshot=screenshot,
            page_errors=tuple(page_errors),
        )
    except AppError:
        raise
    except Exception as exc:  # noqa: BLE001 - mapped to a stored error, never a pass
        logger.warning(
            "sandbox_render_failed",
            extra={"event": "sandbox.render_failed"},
            exc_info=True,
        )
        raise AppError(
            ErrorCode.VERIFY_FAILED,
            "The sandbox could not render the patched document.",
            status_code=502,
            details={"error": type(exc).__name__},
        ) from exc
    finally:
        try:
            await context.close()
        except Exception:  # noqa: BLE001 - cleanup is best effort
            logger.info("sandbox_close_failed", extra={"event": "sandbox.close_failed"})


async def render_patch_pair(
    browser,  # type: ignore[no-untyped-def]
    *,
    document: str,
    patch: SandboxPatch,
) -> PatchRender:
    """Render the captured document once and return both serialized DOMs.

    This is the trustworthy source for the preview's DOM diff: the unpatched and
    patched documents are serialised by the *same* Chromium context, so any
    difference is authored by the patch and never by browser normalisation. The
    same sanitising and network blocking as a verification run applies, and the
    live site is never contacted.
    """
    safe_html = sanitize_document(document)
    if patch.kind == "structure":
        return PatchRender(
            before_html=safe_html,
            after_html=sanitize_document(patch.code),
            applied=True,
        )
    if patch.kind not in {"markup", "css", "attribute"}:
        raise AppError(
            ErrorCode.VERIFY_FAILED,
            "The stored patch has an unknown kind, so the sandbox cannot preview it.",
            status_code=422,
            details={"kind": patch.kind},
        )

    context = await browser.new_context(viewport={"width": 1280, "height": 800})
    try:
        await context.route("**/*", _abort_non_local)
        page = await context.new_page()
        await page.set_content(safe_html, wait_until="load", timeout=RENDER_TIMEOUT_MS)
        before_serialized = await page.content()
        applied = await page.evaluate(
            _apply_script(),
            {
                "kind": patch.kind,
                "code": _sanitize_patch_fragment(patch.code),
                "selector": patch.selector or "",
            },
        )
        if not isinstance(applied, dict) or not applied.get("ok"):
            reason = applied.get("reason") if isinstance(applied, dict) else "unknown"
            raise AppError(
                ErrorCode.VERIFY_FAILED,
                "The patch target could not be found in the captured document, so the sandbox preview would be misleading. Try a re-scan or a hand-written patch.",
                status_code=422,
                details={"reason": str(reason), "selector": patch.selector or ""},
            )

        after_serialized = await page.content()
        if len(after_serialized.encode("utf-8")) > MAX_PREVIEW_BYTES:
            raise AppError(
                ErrorCode.VERIFY_FAILED,
                "The patched document is too large to send to the browser preview. Run verification instead, which returns screenshots.",
                status_code=422,
                details={"limit_bytes": MAX_PREVIEW_BYTES},
            )
        return PatchRender(
            before_html=sanitize_document(before_serialized),
            after_html=sanitize_document(after_serialized),
            applied=True,
        )
    except AppError:
        raise
    except Exception as exc:  # noqa: BLE001 - an unexpected failure is never a preview
        logger.warning(
            "sandbox_preview_failed",
            extra={"event": "sandbox.preview_failed"},
            exc_info=True,
        )
        raise AppError(
            ErrorCode.VERIFY_FAILED,
            "The sandbox could not render the patched document for preview.",
            status_code=502,
            details={"error": type(exc).__name__},
        ) from exc
    finally:
        try:
            await context.close()
        except Exception:  # noqa: BLE001 - cleanup is best effort
            logger.info("sandbox_close_failed", extra={"event": "sandbox.close_failed"})


async def apply_patch_to_document(
    browser,  # type: ignore[no-untyped-def]
    *,
    document: str,
    patch: SandboxPatch,
) -> str:
    """Return the patched document exactly as the sandbox renders it.

    This powers the Preview/Apply steps of the Repair Studio. It performs the same
    sanitising and network blocking as a verification run, then serialises the DOM
    so the browser can show the real patched page. Nothing is stored and the live
    site is never contacted. A structural patch replaces the whole document.
    """
    render = await render_patch_pair(browser, document=document, patch=patch)
    return render.after_html


def _sanitize_patch_fragment(code: str) -> str:
    """Second, local scrub of the fragment. Validation already rejected these."""
    cleaned = _PAIRED.sub("", code)
    cleaned = _LEFTOVER_TAG.sub("", cleaned)
    cleaned = _EVENT_ATTR.sub("", cleaned)
    return cleaned


__all__ = [
    "CSP",
    "MAX_DOCUMENT_BYTES",
    "MAX_PREVIEW_BYTES",
    "PatchRender",
    "SandboxPatch",
    "SandboxScan",
    "apply_patch_to_document",
    "build_fallback_document",
    "render_and_scan",
    "render_patch_pair",
    "sanitize_document",
]
