"""Focused verification of installed Google Chrome via Playwright channel='chrome'."""

from __future__ import annotations

import asyncio
from pathlib import Path

from app.scanner.browser import BrowserManager
from app.scanner.sandbox import SandboxPatch, apply_patch_to_document, render_and_scan

CHROME_EXE = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")


def test_google_chrome_sandbox_interaction_repair_and_screenshot(tmp_path: Path) -> None:
    """Verify installed Google Chrome runs sandbox scanning, interaction, repair verification, and screenshots."""
    assert CHROME_EXE.exists(), f"Expected Google Chrome at {CHROME_EXE}"

    async def _check() -> None:
        browser = BrowserManager(headless=True, engine="chromium", channel="chrome")
        assert await browser.start(), f"Google Chrome failed to start: {browser.last_error}"
        try:
            assert browser._browser is not None
            assert browser._browser.version  # e.g. 159.0.8154.60

            # 1. Isolated context interaction & error collection
            ctx = await browser.new_context(viewport={"width": 1280, "height": 800})
            page = await ctx.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda err: errors.append(str(err)))
            await page.set_content(
                '<!doctype html><html lang="en"><head><title>Chrome Check</title></head>'
                '<body><main><button id="btn" type="button">Activate</button></main></body></html>'
            )
            await page.click("#btn")
            assert errors == []
            await ctx.close()

            # 2. Sandbox scan with violation + screenshot capture
            broken_doc = (
                '<!doctype html><html lang="en"><head><title>Broken</title></head>'
                '<body><main><img id="hero" src="data:image/png;base64,"></main></body></html>'
            )
            before_shot = tmp_path / "chrome-before.png"
            before = await render_and_scan(
                browser,
                document=broken_doc,
                ruleset="wcag2a,wcag2aa,wcag21a,wcag21aa",
                viewport={"width": 1280, "height": 800},
                screenshot_path=before_shot,
            )
            assert any(v.get("id") == "image-alt" for v in before.violations)
            assert before_shot.exists() and before_shot.stat().st_size > 0
            assert before.page_errors == ()

            # 3. Repair application & verification in Google Chrome
            patched_doc = await apply_patch_to_document(
                browser,
                document=broken_doc,
                patch=SandboxPatch(
                    kind="markup",
                    selector="#hero",
                    code='<img id="hero" src="data:image/png;base64," alt="Hero banner">',
                ),
            )
            after_shot = tmp_path / "chrome-after.png"
            after = await render_and_scan(
                browser,
                document=patched_doc,
                ruleset="wcag2a,wcag2aa,wcag21a,wcag21aa",
                viewport={"width": 1280, "height": 800},
                screenshot_path=after_shot,
            )
            assert after.violations == []
            assert after_shot.exists() and after_shot.stat().st_size > 0
            assert after.page_errors == ()
        finally:
            await browser.stop()

    asyncio.run(_check())
