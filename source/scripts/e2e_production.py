#!/usr/bin/env python3
"""Production regression checks for AccessLens AI (Playwright + axe-core).

Runs against a single-origin deployment where FastAPI serves the API, the docs
and the built SPA, for example:

    backend/.venv/Scripts/python.exe scripts/e2e_production.py \
        --base-url http://127.0.0.1:8100

The script reads stored scans and creates a few real demo scans through the
public API for the repair and delete flows. It deletes exactly the scans it
created when it finishes. Results are written to
``%TEMP%/accesslens-audit/production-results.json``.

Chromium is always tested. Firefox is tested when its Playwright browser is
installed (``python -m playwright install firefox``).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
AXE = (ROOT / "backend" / "app" / "scanner" / "vendor" / "axe.min.js").read_text(
    encoding="utf-8"
)
OUT = Path(os.environ.get("TEMP", "/tmp")) / "accesslens-audit"
OUT.mkdir(parents=True, exist_ok=True)

BASE = "http://127.0.0.1:8100"
API = BASE + "/api/v1"


# --------------------------------------------------------------------------- #
# HTTP and API helpers
# --------------------------------------------------------------------------- #


def http_get(url: str) -> tuple[int, dict[str, str], bytes]:
    request = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return (
                response.status,
                {k.lower(): v for k, v in response.headers.items()},
                response.read(),
            )
    except urllib.error.HTTPError as exc:
        return exc.code, {k.lower(): v for k, v in exc.headers.items()}, exc.read()


def api(method: str, path: str, payload=None):  # type: ignore[no-untyped-def]
    headers = {"Accept": "application/json"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(API + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            body = response.read()
            return response.status, (json.loads(body) if body else None)
    except urllib.error.HTTPError as exc:
        body = exc.read()
        return exc.code, (json.loads(body) if body else None)


def wait_scan(scan_id: str, timeout_s: float = 120.0) -> dict:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        _, current = api("GET", f"/scans/{scan_id}")
        if current["status"] in {"completed", "failed", "cancelled"}:
            return current
        time.sleep(0.3)
    raise AssertionError(f"scan {scan_id} did not finish")


def create_demo_scan(slug: str) -> dict:
    status, scan = api("POST", f"/demos/{slug}/scan", {"variant": "broken"})
    assert status == 202, (status, scan)
    finished = wait_scan(scan["id"])
    assert finished["status"] == "completed", finished
    return finished


def find_existing_targets() -> dict:
    _, completed = api("GET", "/scans?status=completed&limit=30")
    for item in completed["items"]:
        _, issues = api("GET", f"/scans/{item['id']}/issues")
        if issues["items"]:
            break
    else:  # pragma: no cover - the live data always has one
        raise AssertionError("no completed scan with issues was found")
    _, failed = api("GET", "/scans?status=failed&limit=1")
    return {
        "existing_scan": item,
        "existing_issue": issues["items"][0],
        "existing_failed": failed["items"][0] if failed["items"] else None,
    }


# --------------------------------------------------------------------------- #
# Browser helpers
# --------------------------------------------------------------------------- #


class PageWatch:
    def __init__(self, page, base_url: str | None = None) -> None:  # type: ignore[no-untyped-def]
        self.console: list[str] = []
        self.errors: list[str] = []
        self.bad: list[str] = []
        self.external: list[str] = []
        page.on(
            "console",
            lambda msg: self.console.append(msg.text[:300])
            if msg.type == "error"
            else None,
        )
        page.on("pageerror", lambda exc: self.errors.append(str(exc)[:300]))
        page.on(
            "response",
            lambda resp: self.bad.append(
                f"{resp.status} {resp.request.method} {resp.url[:160]}"
            )
            if resp.status >= 400
            else None,
        )
        if base_url:
            page.on(
                "request",
                lambda req: self.external.append(req.url[:160])
                if not req.url.startswith((base_url, "data:", "blob:", "about:"))
                else None,
            )

    def assert_clean(self, name: str, allow_bad: bool = False) -> None:
        assert not self.console, f"{name}: console errors {self.console}"
        assert not self.errors, f"{name}: page errors {self.errors}"
        if not allow_bad:
            assert not self.bad, f"{name}: failed responses {self.bad}"


def axe_violations(page) -> list[dict]:  # type: ignore[no-untyped-def]
    page.add_script_tag(content=AXE)
    return page.evaluate(
        """async () => {
          const r = await axe.run(document, { runOnly: { type: 'tag',
            values: ['wcag2a','wcag2aa','wcag21a','wcag21aa'] } });
          return r.violations.map(v => ({ id: v.id, impact: v.impact,
            nodes: v.nodes.slice(0, 3).map(n => ({ target: n.target.join(' '),
              summary: (n.failureSummary || '').replace(/\\n/g, ' ').slice(0, 200) })) }));
        }"""
    )


def page_query(page) -> dict[str, str]:  # type: ignore[no-untyped-def]
    return {
        key: values[0]
        for key, values in urllib.parse.parse_qs(
            urllib.parse.urlparse(page.url).query, keep_blank_values=True
        ).items()
    }


def expect_query(page, expected: dict[str, str], timeout: int = 12000) -> None:  # type: ignore[no-untyped-def]
    """Wait until the URL query has exactly the expected keys and values."""
    page.wait_for_function(
        """expected => {
          const p = new URLSearchParams(location.search);
          const keys = [...p.keys()].sort();
          const want = Object.keys(expected).sort();
          return JSON.stringify(keys) === JSON.stringify(want)
            && want.every(k => p.get(k) === expected[k]);
        }""",
        arg=expected,
        timeout=timeout,
    )


def open_delete_dialog(page, row):  # type: ignore[no-untyped-def]
    button = row.get_by_role("button", name=re.compile(r"^Delete the scan of "))
    label = button.get_attribute("aria-label")
    button.click()
    dialog = page.get_by_role("alertdialog")
    expect(dialog).to_be_visible(timeout=5000)
    expect(dialog.get_by_role("heading", name="Delete this scan?")).to_be_visible()
    return dialog, label


def overflow_px(page) -> int:  # type: ignore[no-untyped-def]
    return page.evaluate(
        "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
    )


# --------------------------------------------------------------------------- #
# Suites
# --------------------------------------------------------------------------- #


def test_hosting_headers(browser, state):  # type: ignore[no-untyped-def]
    status, headers, body = http_get(BASE + "/")
    assert status == 200
    assert headers["content-type"].startswith("text/html")
    assert headers["cache-control"] == "no-cache"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"
    assert headers["x-frame-options"] == "DENY"
    assert headers["content-security-policy"] == "frame-ancestors 'none'"
    shell = body.decode("utf-8")
    script = re.search(r'src="(/assets/index-[^"]+\.js)"', shell)
    style = re.search(r'href="(/assets/index-[^"]+\.css)"', shell)
    assert script and style, shell

    status, headers, _ = http_get(BASE + script.group(1))
    assert status == 200 and headers["content-type"].startswith("text/javascript")
    assert "immutable" in headers["cache-control"]
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"

    status, headers, _ = http_get(BASE + style.group(1))
    assert status == 200 and headers["content-type"].startswith("text/css")
    assert headers["content-security-policy"] == "frame-ancestors 'none'"

    # A client-side route returns the same shell with the same headers.
    status, headers, body = http_get(BASE + "/reports?page=2&status=completed")
    assert status == 200 and headers["content-type"].startswith("text/html")
    assert script.group(1) in body.decode("utf-8")
    assert headers["x-frame-options"] == "DENY"
    assert headers["content-security-policy"] == "frame-ancestors 'none'"

    # The API runs in production mode on this instance.
    status, headers, body = http_get(API + "/health")
    health = json.loads(body)
    assert status == 200
    assert health["environment"] == "production", health["environment"]
    assert health["arbitrary_url_scans"] is False
    assert health["db"] == "ok"
    assert health["browser"]["status"] == "running", health["browser"]
    assert health["axe_vendored"] is True
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["content-security-policy"] == "frame-ancestors 'none'"

    # Docs stay reachable under the framing policy.
    for path in ("/docs", "/redoc"):
        status, headers, _ = http_get(BASE + path)
        assert status == 200, path
        assert headers["x-frame-options"] == "DENY"
        assert headers["x-content-type-options"] == "nosniff"
        csp = headers["content-security-policy"]
        assert csp == "frame-ancestors 'none'", (path, csp)
    status, headers, body = http_get(BASE + "/api/v1/openapi.json")
    assert status == 200 and "/api/v1/scans" in json.loads(body)["paths"]
    assert headers["x-frame-options"] == "DENY"

    # Unknown API stays JSON; a missing asset is not rewritten to the shell.
    status, headers, body = http_get(BASE + "/api/v1/does-not-exist")
    assert status == 404
    assert headers["content-type"].startswith("application/json")
    assert json.loads(body)["error"]["code"] == "NOT_FOUND"
    assert headers["x-frame-options"] == "DENY"
    status, headers, body = http_get(BASE + "/assets/does-not-exist.js")
    assert status == 404 and b'<div id="root">' not in body

    # Route-specific CSPs are kept and extended with frame-ancestors.
    status, headers, _ = http_get(API + "/demos/01-low-contrast/preview")
    csp = headers["content-security-policy"]
    assert status == 200
    assert "default-src 'none'" in csp and "script-src 'unsafe-inline'" in csp
    assert csp.endswith("frame-ancestors 'none'")

    scan_id = state["existing_scan"]["id"]
    status, headers, _ = http_get(API + f"/scans/{scan_id}/report?format=html")
    csp = headers["content-security-policy"]
    assert status == 200
    assert "default-src 'none'" in csp and csp.endswith("frame-ancestors 'none'")
    status, headers, _ = http_get(API + f"/scans/{scan_id}/report?format=json")
    assert status == 200 and "attachment" in headers.get("content-disposition", "")

    state["headers"] = {
        "frontend": {
            "x-content-type-options": "nosniff",
            "referrer-policy": "no-referrer",
            "x-frame-options": "DENY",
            "content-security-policy": "frame-ancestors 'none'",
        },
        "environment": health["environment"],
        "arbitrary_url_scans": health["arbitrary_url_scans"],
    }
    return {"asset": script.group(1), "environment": health["environment"]}


def test_docs_link(browser, state):  # type: ignore[no-untyped-def]
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    page = context.new_page()
    watch = PageWatch(page)
    page.goto(BASE + "/", wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="Accessibility overview", level=1)).to_be_visible(
        timeout=20000
    )
    link = page.get_by_role("link", name="API docs")
    expect(link).to_be_visible()
    href = link.get_attribute("href")
    assert href == "/docs", href
    assert link.get_attribute("target") == "_blank"
    assert link.get_attribute("rel") == "noreferrer"

    page.goto(BASE + "/docs", wait_until="domcontentloaded")
    expect(page.locator(".swagger-ui")).to_be_visible(timeout=25000)
    expect(page.locator(".swagger-ui .opblock").first).to_be_visible(timeout=25000)
    assert "AccessLens AI API" in page.title()
    watch.assert_clean("api docs")
    context.close()
    state["docs_link"] = href
    return {"href": href, "swagger": "rendered"}


def picker_browsing(browser, state, engine: str):  # type: ignore[no-untyped-def]
    """Search and paging in the Repair Studio selector, without touching deep links."""
    _, listing = api("GET", "/scans?status=completed&limit=6")
    total = listing["total"]
    assert total > 6, f"need more than one picker page, found {total}"

    context = browser.new_context(viewport={"width": 1440, "height": 1000})
    page = context.new_page()
    watch = PageWatch(page)
    page.goto(BASE + "/repair", wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="AI Repair Studio", level=1)).to_be_visible(
        timeout=20000
    )
    picker = page.locator("#repair-step-select")
    summary = picker.locator("p[aria-live='polite']").first
    nav = page.get_by_role("navigation", name="Completed scans pagination")
    search_box = page.get_by_role("searchbox", name="Search completed scans")
    search_button = page.get_by_role("button", name="Search completed scans")

    # The old single-select capped at 100 rows is gone.
    expect(page.locator("select#repair-scan")).to_have_count(0)
    expect(search_box).to_be_visible()
    expect(search_button).to_be_visible()
    expect(summary).to_contain_text(f"Showing 1–6 of {total} completed scans")
    expect(picker.get_by_text(f"{total} completed", exact=True)).to_be_visible()
    expect(nav.get_by_role("button", name="Previous page")).to_be_disabled()

    # Next page loads the next six completed scans from the API.
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url
        and "status=completed" in r.url
        and "limit=6" in r.url
        and "offset=6" in r.url
        and r.status == 200
    ):
        nav.get_by_role("button", name="Next page").click()
    expect(summary).to_contain_text("Showing 7–12")
    expect(nav.get_by_role("button", name="Page 2")).to_have_attribute("aria-current", "page")
    assert page_query(page) == {}, "browsing the picker must not change the URL"

    # A numbered page loads the matching real rows.
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url and "offset=12" in r.url and r.status == 200
    ):
        nav.get_by_role("button", name="Page 3").click()
    expect(summary).to_contain_text("Showing 13–18")
    _, api_page = api("GET", "/scans?status=completed&limit=6&offset=12")
    first = api_page["items"][0]
    expect(picker.locator("ul button").first).to_contain_text(first["target_input"])

    # Picking a scan fills scanId; findings load for that scan.
    with page.expect_response(
        lambda r: f"/api/v1/scans/{first['id']}/issues" in r.url and r.status == 200
    ):
        picker.locator("ul button").first.click()
    expect_query(page, {"scanId": first["id"]})
    expect(picker.locator("ul button").first).to_have_attribute("aria-pressed", "true")

    # Search hits the API, shows the real count and keeps the selection.
    page.goto(BASE + "/repair", wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="AI Repair Studio", level=1)).to_be_visible(
        timeout=20000
    )
    picker = page.locator("#repair-step-select")
    summary = picker.locator("p[aria-live='polite']").first
    search_box = page.get_by_role("searchbox", name="Search completed scans")
    search_button = page.get_by_role("button", name="Search completed scans")
    search_box.fill("smoke")
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url
        and "q=smoke" in r.url
        and "status=completed" in r.url
        and "offset=0" in r.url
        and r.status == 200
    ):
        search_button.click()
    _, smoke_api = api("GET", "/scans?q=smoke&status=completed&limit=6")
    smoke_total = smoke_api["total"]
    expect(picker.get_by_text(f"{smoke_total} matching", exact=True)).to_be_visible(timeout=10000)
    plural = "match" if smoke_total == 1 else "matches"
    expect(
        picker.get_by_text(f"{smoke_total} {plural} for “smoke”", exact=True)
    ).to_be_visible(timeout=10000)
    if smoke_total > 0:
        expect(summary).to_contain_text(f"of {smoke_total} completed scan")
        expect(picker.locator("ul button")).to_have_count(len(smoke_api["items"]))
        # Choose the smoke scan through the picker.
        with page.expect_response(
            lambda r: f"/api/v1/scans/{smoke_api['items'][0]['id']}/issues" in r.url
            and r.status == 200
        ):
            picker.locator("ul button").first.click()
        expect_query(page, {"scanId": smoke_api["items"][0]["id"]})
        selected_id = smoke_api["items"][0]["id"]
    else:
        selected_id = None

    # A search with no matches keeps the selected scan summary visible.
    search_box = picker.get_by_role("searchbox", name="Search completed scans")
    search_box.fill("zzz-no-such-scan")
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url and "q=zzz-no-such-scan" in r.url and r.status == 200
    ):
        picker.get_by_role("button", name="Search completed scans").click()
    expect(picker.get_by_text("No completed scans match", exact=False)).to_be_visible(
        timeout=10000
    )
    if selected_id:
        expect(picker.get_by_role("link", name="Open scan detail")).to_be_visible()
        expect_query(page, {"scanId": selected_id})

    # Clearing restores the unfiltered first page; the selection stays.
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url
        and "status=completed" in r.url
        and "q=" not in r.url
        and "offset=0" in r.url
        and r.status == 200
    ):
        picker.get_by_role("button", name="Clear search").click()
    expect(summary).to_contain_text(f"Showing 1–6 of {total} completed scans")
    if selected_id:
        expect_query(page, {"scanId": selected_id})
        expect(picker.get_by_role("link", name="Open scan detail")).to_be_visible()

    watch.assert_clean(f"{engine} picker")
    context.close()
    return {"completed_total": total, "picker_pages": -(-total // 6), "smoke_total": smoke_total}


def test_history_url_state(browser, state):  # type: ignore[no-untyped-def]
    _, all_list = api("GET", "/scans?limit=1")
    total_all = all_list["total"]
    _, completed_list = api("GET", "/scans?status=completed&limit=1")
    completed_total = completed_list["total"]
    _, smoke = api("GET", "/scans?q=smoke&status=completed&limit=1")
    smoke_total = smoke["total"]
    _, demo = api("GET", "/scans?q=demo&status=completed&limit=20&offset=0")
    demo_total = demo["total"]
    assert total_all > 20, f"expected more than one page, found {total_all}"
    state["totals"] = {"all": total_all, "completed": completed_total}

    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()
    watch = PageWatch(page)
    page.goto(BASE + "/scans", wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="Scan History", level=1)).to_be_visible(
        timeout=20000
    )
    page.locator("#history-results table").wait_for(state="visible", timeout=20000)
    summary = page.locator("#history-results p[aria-live='polite']").first
    expect(summary).to_contain_text(f"Showing 1–20 of {total_all} scans")
    expect_query(page, {})
    first_p1 = page.locator("#history-results tbody a").first.get_attribute("href")

    # Next page is a history entry: URL, reload, Back and Forward all work.
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url and "offset=20" in r.url and r.status == 200
    ):
        page.get_by_role("button", name="Next page").click()
    expect_query(page, {"page": "2"})
    expect(summary).to_contain_text("Showing 21–40")
    expect(page.get_by_role("button", name="Page 2")).to_have_attribute("aria-current", "page")
    first_p2 = page.locator("#history-results tbody a").first.get_attribute("href")
    assert first_p2 != first_p1

    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url and "offset=20" in r.url and r.status == 200
    ):
        page.reload(wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="Scan History", level=1)).to_be_visible(
        timeout=20000
    )
    expect_query(page, {"page": "2"})
    expect(summary).to_contain_text("Showing 21–40")
    assert page.locator("#history-results tbody a").first.get_attribute("href") == first_p2

    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url and "offset=0" in r.url and r.status == 200
    ):
        page.go_back()
    expect_query(page, {})
    expect(summary).to_contain_text(f"Showing 1–20 of {total_all} scans")
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url and "offset=20" in r.url and r.status == 200
    ):
        page.go_forward()
    expect_query(page, {"page": "2"})
    expect(summary).to_contain_text("Showing 21–40")

    # Keyboard activation of Previous returns to page 1.
    previous = page.get_by_role("button", name="Previous page")
    previous.focus()
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url and "offset=0" in r.url and r.status == 200
    ):
        page.keyboard.press("Enter")
    expect_query(page, {})

    # Status filter resets to page 1 and stays in the URL across pages.
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url
        and "status=completed" in r.url
        and "offset=0" in r.url
        and r.status == 200
    ):
        page.locator("#history-status").select_option("completed")
    expect_query(page, {"status": "completed"})
    expect(summary).to_contain_text(f"of {completed_total} scans")
    expect(page.get_by_role("button", name="Page 1")).to_have_attribute("aria-current", "page")
    if completed_total > 20:
        with page.expect_response(
            lambda r: "/api/v1/scans?" in r.url and "offset=20" in r.url and r.status == 200
        ):
            page.get_by_role("button", name="Next page").click()
        expect_query(page, {"status": "completed", "page": "2"})

    # Search resets to page 1, keeps the status filter and lands in the URL.
    page.locator("#history-q").fill("smoke")
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url
        and "q=smoke" in r.url
        and "status=completed" in r.url
        and "offset=0" in r.url
        and r.status == 200
    ):
        page.get_by_role("button", name="Apply").click()
    expect_query(page, {"q": "smoke", "status": "completed"})
    if smoke_total > 0:
        expect(summary).to_contain_text(
            f"of {smoke_total} scan" + ("" if smoke_total == 1 else "s")
        )

    # Refresh restores the search box, filter and rows from the URL.
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url and "q=smoke" in r.url and r.status == 200
    ):
        page.reload(wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="Scan History", level=1)).to_be_visible(
        timeout=20000
    )
    expect_query(page, {"q": "smoke", "status": "completed"})
    assert page.locator("#history-q").input_value() == "smoke"
    assert page.locator("#history-status").input_value() == "completed"

    # Back to the filtered page 2 (empty search box), Forward to the search.
    if completed_total > 20:
        with page.expect_response(
            lambda r: "/api/v1/scans?" in r.url
            and "status=completed" in r.url
            and "offset=20" in r.url
            and "q=" not in r.url
            and r.status == 200
        ):
            page.go_back()
        expect_query(page, {"status": "completed", "page": "2"})
        expect(summary).to_contain_text("Showing 21–40")
        assert page.locator("#history-q").input_value() == ""
    else:
        with page.expect_response(
            lambda r: "/api/v1/scans?" in r.url
            and "status=completed" in r.url
            and "offset=0" in r.url
            and "q=" not in r.url
            and r.status == 200
        ):
            page.go_back()
        expect_query(page, {"status": "completed"})
        assert page.locator("#history-q").input_value() == ""
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url and "q=smoke" in r.url and r.status == 200
    ):
        page.go_forward()
    expect_query(page, {"q": "smoke", "status": "completed"})
    assert page.locator("#history-q").input_value() == "smoke"
    watch.assert_clean("history url state")
    context.close()

    # Deep links open with the URL's page, search and filter.
    deep = context_page = None
    deep_context = browser.new_context(viewport={"width": 1440, "height": 900})
    deep = deep_context.new_page()
    deep_watch = PageWatch(deep)
    demo_pages = max(1, -(-demo_total // 20))
    params = {"q": "demo", "status": "completed"}
    if demo_pages >= 2 and demo_total > 0:
        params["page"] = "2"
    deep.goto(BASE + "/scans?" + urllib.parse.urlencode(params), wait_until="domcontentloaded")
    expect(deep.get_by_role("heading", name="Scan History", level=1)).to_be_visible(timeout=20000)
    deep_summary = deep.locator("#history-results p[aria-live='polite']").first
    if demo_total > 0:
        expect(deep_summary).to_contain_text(f"of {demo_total} scans")
        if params.get("page") == "2":
            expect(deep_summary).to_contain_text("Showing 21–40")
            expect(deep.get_by_role("button", name="Page 2")).to_have_attribute(
                "aria-current", "page"
            )
    assert deep.locator("#history-q").input_value() == "demo"
    assert deep.locator("#history-status").input_value() == "completed"
    expect_query(deep, params)

    last_page = max(1, -(-total_all // 20))
    deep.goto(BASE + "/scans?page=999", wait_until="domcontentloaded")
    expect(deep.get_by_role("heading", name="Scan History", level=1)).to_be_visible(timeout=20000)
    expect_query(deep, {"page": str(last_page)} if last_page > 1 else {})
    start = (last_page - 1) * 20 + 1
    expect(deep_summary).to_contain_text(f"Showing {start}–{total_all} of {total_all} scans")

    deep.goto(BASE + "/scans?status=bogus&page=abc", wait_until="domcontentloaded")
    expect(deep.get_by_role("heading", name="Scan History", level=1)).to_be_visible(timeout=20000)
    expect_query(deep, {})
    assert deep.locator("#history-status").input_value() == ""
    assert deep.locator("#history-q").input_value() == ""
    deep_watch.assert_clean("history deep links")
    deep_context.close()
    return {"all": total_all, "completed": completed_total, "smoke": smoke_total, "demo": demo_total}


def test_reports_url_state_and_delete(browser, state):  # type: ignore[no-untyped-def]
    scan_a = state["scan_a"]
    scan_b = state["scan_b"]
    label_a = scan_a.get("page_title") or scan_a["target_input"]
    label_b = scan_b.get("page_title") or scan_b["target_input"]
    _, all_list = api("GET", "/scans?limit=1")
    total_all = all_list["total"]

    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()
    watch = PageWatch(page)
    page.goto(BASE + "/reports", wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="Reports", level=1)).to_be_visible(timeout=20000)
    page.locator("table").first.wait_for(state="visible", timeout=20000)
    summary = page.locator("p[aria-live='polite']").first
    expect(summary).to_contain_text(f"Showing 1–20 of {total_all} scans")
    expect_query(page, {})

    # Page number survives refresh and Back/Forward.
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url and "offset=20" in r.url and r.status == 200
    ):
        page.get_by_role("button", name="Next page").click()
    expect_query(page, {"page": "2"})
    expect(summary).to_contain_text("Showing 21–40")
    first_p2 = page.locator("tbody tr a").first.get_attribute("href")
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url and "offset=20" in r.url and r.status == 200
    ):
        page.reload(wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="Reports", level=1)).to_be_visible(timeout=20000)
    expect_query(page, {"page": "2"})
    assert page.locator("tbody tr a").first.get_attribute("href") == first_p2
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url and "offset=0" in r.url and r.status == 200
    ):
        page.go_back()
    expect_query(page, {})
    expect(summary).to_contain_text(f"Showing 1–20 of {total_all} scans")
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url and "offset=20" in r.url and r.status == 200
    ):
        page.go_forward()
    expect_query(page, {"page": "2"})

    # Filter and search are stored in the URL together.
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url
        and "status=completed" in r.url
        and "offset=0" in r.url
        and r.status == 200
    ):
        page.locator("#reports-status").select_option("completed")
    expect_query(page, {"status": "completed"})
    page.locator("#reports-q").fill(scan_a["target_input"])
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url
        and "q=" in r.url
        and "status=completed" in r.url
        and r.status == 200
    ):
        page.get_by_role("button", name="Apply").click()
    expect_query(page, {"q": scan_a["target_input"], "status": "completed"})
    row = page.locator(f'tr:has(a[href="/scans/{scan_a["id"]}"])')
    expect(row).to_be_visible(timeout=15000)

    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url and "q=" in r.url and r.status == 200
    ):
        page.reload(wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="Reports", level=1)).to_be_visible(timeout=20000)
    assert page.locator("#reports-q").input_value() == scan_a["target_input"]
    assert page.locator("#reports-status").input_value() == "completed"
    expect(row).to_be_visible(timeout=15000)

    # Delete dialog: Cancel focused first, Tab/Shift+Tab trapped, axe clean.
    dialog, label = open_delete_dialog(page, row)
    assert label == f"Delete the scan of {label_a}", (label, label_a)
    assert "cannot be undone" in dialog.inner_text().lower()
    active = page.evaluate("() => document.activeElement?.textContent?.trim()")
    assert active == "Cancel", f"initial focus is {active!r}"
    page.keyboard.press("Tab")
    active = page.evaluate("() => document.activeElement?.textContent?.trim()")
    assert active == "Delete scan", f"after Tab focus is {active!r}"
    page.keyboard.press("Shift+Tab")
    active = page.evaluate("() => document.activeElement?.textContent?.trim()")
    assert active == "Cancel", f"after Shift+Tab focus is {active!r}"
    violations = axe_violations(page)
    assert not violations, f"dialog axe violations: {violations}"
    assert (
        page.evaluate(
            "() => document.querySelector('dialog[role=alertdialog]')?.getAttribute('aria-modal')"
        )
        == "true"
    )

    # Escape cancels without deleting and returns focus to the trigger.
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden(timeout=5000)
    expect(row).to_be_visible()
    restored = page.evaluate("() => document.activeElement?.getAttribute('aria-label')")
    assert restored == label, (restored, label)
    expect_query(page, {"q": scan_a["target_input"], "status": "completed"})

    # A failed delete keeps the dialog open and reports the API error.
    dialog, _ = open_delete_dialog(page, row)

    def fail_delete(route):  # type: ignore[no-untyped-def]
        if route.request.method == "DELETE":
            route.fulfill(
                status=500,
                content_type="application/json",
                body=json.dumps(
                    {
                        "error": {
                            "code": "INTERNAL",
                            "message": "Simulated delete failure.",
                            "details": {},
                            "request_id": "req-test-delete",
                        }
                    }
                ),
            )
        else:
            route.continue_()

    pattern = f"**/api/v1/scans/{scan_a['id']}"
    page.route(pattern, fail_delete)
    dialog.get_by_role("button", name="Delete scan").click()
    alert = dialog.get_by_role("alert")
    expect(alert).to_be_visible(timeout=5000)
    expect(alert).to_contain_text("Simulated delete failure.")
    expect(alert).to_contain_text("req-test-delete")
    expect(dialog).to_be_visible()
    expect(row).to_be_visible()
    page.unroute(pattern, fail_delete)
    watch.console.clear()
    watch.bad.clear()

    # Confirming removes the real row and shows focused status feedback.
    with page.expect_response(
        lambda r: r.request.method == "DELETE"
        and f"/api/v1/scans/{scan_a['id']}" in r.url
        and r.status == 204
    ):
        dialog.get_by_role("button", name="Delete scan").click()
    expect(dialog).to_be_hidden(timeout=10000)
    expect(row).to_have_count(0, timeout=15000)
    notice = page.get_by_role("status").filter(has_text="Deleted the scan of")
    expect(notice).to_be_visible(timeout=5000)
    expect(notice).to_contain_text(label_a)
    assert page.evaluate("() => document.activeElement?.getAttribute('role')") == "status"
    expect_query(page, {"q": scan_a["target_input"], "status": "completed"})
    deleted_status, _ = api("GET", f"/scans/{scan_a['id']}")
    assert deleted_status == 404, deleted_status

    # A page number past the real total is replaced with the last valid page.
    probe = context.new_page()
    probe_watch = PageWatch(probe)
    query = urllib.parse.urlencode({"q": scan_b["target_input"], "page": "2"})
    probe.goto(BASE + "/reports?" + query, wait_until="domcontentloaded")
    expect(probe.get_by_role("heading", name="Reports", level=1)).to_be_visible(timeout=20000)
    expect_query(probe, {"q": scan_b["target_input"]})
    row_b = probe.locator(f'tr:has(a[href="/scans/{scan_b["id"]}"])')
    expect(row_b).to_be_visible(timeout=15000)
    probe_watch.assert_clean("reports clamp")
    probe.close()

    # Scan detail delete: Escape cancels, confirm deletes and returns to History.
    page.goto(BASE + f"/scans/{scan_b['id']}", wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name=label_b, level=1)).to_be_visible(timeout=20000)
    delete_button = page.get_by_role("button", name="Delete", exact=True)
    expect(delete_button).to_be_visible(timeout=15000)
    delete_button.click()
    dialog = page.get_by_role("alertdialog")
    expect(dialog).to_be_visible(timeout=5000)
    expect(dialog).to_contain_text(label_b)
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden(timeout=5000)
    assert page.url.endswith(f"/scans/{scan_b['id']}")
    delete_button.click()
    expect(dialog).to_be_visible(timeout=5000)
    with page.expect_response(
        lambda r: r.request.method == "DELETE"
        and f"/api/v1/scans/{scan_b['id']}" in r.url
        and r.status == 204
    ):
        dialog.get_by_role("button", name="Delete scan").click()
    page.wait_for_url(re.compile(r"/scans$"), timeout=15000)
    expect(page.get_by_role("heading", name="Scan History", level=1)).to_be_visible(timeout=20000)
    notice = page.get_by_role("status").filter(has_text="Deleted the scan of")
    expect(notice).to_be_visible(timeout=10000)
    expect(notice).to_contain_text(label_b)
    expect_query(page, {})
    expect(page.locator(f'tr:has(a[href="/scans/{scan_b["id"]}"])')).to_have_count(0)
    watch.assert_clean("reports + scan detail delete")
    context.close()
    return {"deleted": [scan_a["id"], scan_b["id"]], "total_before": total_all}


def repair_flow(browser, state, engine: str):  # type: ignore[no-untyped-def]
    """Deep link, picker isolation, and generate/preview/apply/verify in the Studio."""
    scan_c = create_demo_scan("01-low-contrast")
    state["created"].append(scan_c["id"])
    _, issues = api("GET", f"/scans/{scan_c['id']}/issues")
    assert issues["items"], "contrast demo scan has no findings"
    issue_c = next(
        (item for item in issues["items"] if item["rule_id"] == "color-contrast"),
        issues["items"][0],
    )
    _, listing = api("GET", "/scans?status=completed&limit=6")
    total_completed = listing["total"]

    context = browser.new_context(viewport={"width": 1440, "height": 1000})
    page = context.new_page()
    watch = PageWatch(page, base_url=BASE)
    deep_query = {"scanId": scan_c["id"], "issueId": issue_c["id"]}
    page.goto(BASE + "/repair?" + urllib.parse.urlencode(deep_query), wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="AI Repair Studio", level=1)).to_be_visible(
        timeout=20000
    )
    expect(page.get_by_role("button", name="Repair this issue")).to_be_visible(timeout=25000)
    expect_query(page, deep_query)

    picker = page.locator("#repair-step-select")
    summary = picker.locator("p[aria-live='polite']").first
    nav = page.get_by_role("navigation", name="Completed scans pagination")
    # The picker starts fresh even on a deep link, and the selected scan is shown.
    expect(summary).to_contain_text(f"Showing 1–6 of {total_completed} completed scans")
    expect(picker.get_by_role("link", name="Open scan detail")).to_be_visible()

    # Browsing and searching the picker never rewrites the deep link.
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url and "status=completed" in r.url and "offset=6" in r.url
    ):
        nav.get_by_role("button", name="Next page").click()
    expect(summary).to_contain_text("Showing 7–12")
    expect_query(page, deep_query)
    search_box = picker.get_by_role("searchbox", name="Search completed scans")
    search_box.fill("smoke")
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url and "q=smoke" in r.url and r.status == 200
    ):
        picker.get_by_role("button", name="Search completed scans").click()
    expect_query(page, deep_query)
    expect(page.get_by_role("button", name="Repair this issue")).to_be_visible(timeout=15000)
    with page.expect_response(
        lambda r: "/api/v1/scans?" in r.url
        and "status=completed" in r.url
        and "q=" not in r.url
        and "offset=0" in r.url
        and r.status == 200
    ):
        picker.get_by_role("button", name="Clear search").click()
    expect_query(page, deep_query)
    expect(summary).to_contain_text(f"Showing 1–6 of {total_completed} completed scans")

    # Generate.
    with page.expect_response(
        lambda r: f"/api/v1/issues/{issue_c['id']}/repairs" in r.url
        and r.request.method == "POST",
        timeout=30000,
    ) as generated:
        page.get_by_role("button", name="Repair this issue").click()
    assert generated.value.status in {200, 201}, generated.value.status
    expect(page.get_by_role("button", name="Preview in sandbox")).to_be_visible(timeout=15000)

    # Preview in the isolated sandbox.
    with page.expect_response(
        lambda r: "/sandbox-preview" in r.url and r.request.method == "POST",
        timeout=40000,
    ) as preview:
        page.get_by_role("button", name="Preview in sandbox").click()
    assert preview.value.status == 200, preview.value.status
    frames = page.locator("iframe")
    expect(frames).to_have_count(2, timeout=15000)
    for index in range(frames.count()):
        frame = frames.nth(index)
        assert frame.get_attribute("sandbox") == "", "preview iframe lost its sandbox"
        srcdoc = frame.get_attribute("srcdoc") or ""
        assert "default-src 'none'" in srcdoc, "preview CSP missing"
        assert "script-src 'none'" in srcdoc, "preview scripts not blocked"

    # Apply the validated patch to a fresh sandbox copy.
    with page.expect_response(
        lambda r: "/sandbox-preview" in r.url and r.request.method == "POST",
        timeout=40000,
    ) as applied:
        page.get_by_role("button", name="Apply patch in sandbox").click()
    assert applied.value.status == 200, applied.value.status
    expect(page.get_by_text("Patch applied in the sandbox copy")).to_be_visible(timeout=15000)

    # Verify with real before/after axe runs.
    with page.expect_response(
        lambda r: r.url.endswith("/verify") and r.request.method == "POST",
        timeout=90000,
    ) as verified:
        page.get_by_role("button", name="Run accessibility checks").click()
    assert verified.value.status == 201, verified.value.status
    result = verified.value.json()
    assert result["status"] == "pass", result
    assert result["nodes_resolved"] == result["nodes_total"] > 0, result
    assert result["new_violations"] == 0, result
    expect(
        page.get_by_text(
            re.compile(rf"{result['nodes_resolved']} of {result['nodes_total']} resolved")
        ).first
    ).to_be_visible(timeout=15000)
    expect(page.get_by_text("Pass", exact=True).first).to_be_visible(timeout=15000)

    assert not watch.external, f"external requests during repair: {watch.external[:5]}"
    watch.assert_clean(f"{engine} repair studio")
    context.close()

    _, repairs = api("GET", f"/issues/{issue_c['id']}/repairs")
    assert repairs and any(row["status"] == "verified" for row in repairs)
    return {
        "scan_id": scan_c["id"],
        "issue_id": issue_c["id"],
        "rule": issue_c["rule_id"],
        "verification": {
            "status": result["status"],
            "resolved": result["nodes_resolved"],
            "total": result["nodes_total"],
            "new_violations": result["new_violations"],
        },
    }


def test_simulator_csp_iframe(browser, state, engine: str):  # type: ignore[no-untyped-def]
    """Inline demo script inside the sandboxed srcdoc frame still runs under the app CSP."""
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()
    watch = PageWatch(page)
    page.goto(BASE + "/simulator", wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="Experience Simulator", level=1)).to_be_visible(
        timeout=20000
    )
    frame_el = page.locator('iframe[title$="live preview"]').first
    frame_el.wait_for(state="visible", timeout=20000)
    page.wait_for_timeout(1000)
    assert frame_el.get_attribute("sandbox") == "allow-scripts"
    handle = frame_el.element_handle()
    frame = handle.content_frame()
    assert frame is not None
    page.evaluate(
        """() => {
          window.__alMsgs = [];
          window.addEventListener('message', (event) => {
            if (event.data && event.data.type === 'accesslens:focus') window.__alMsgs.push(event.data);
          });
        }"""
    )
    focused = frame.evaluate(
        """() => {
          const el = document.querySelector('a, button, input, select, textarea');
          if (!el) return null;
          el.focus();
          return document.activeElement === el;
        }"""
    )
    assert focused is True, "no focusable element in the demo frame"
    page.wait_for_function("() => (window.__alMsgs || []).length > 0", timeout=5000)
    messages = page.evaluate("() => window.__alMsgs")
    assert messages and messages[0].get("tag"), messages
    watch.assert_clean(f"{engine} simulator iframe")
    context.close()
    return {"focus_messages": len(messages), "tag": messages[0]["tag"]}


def test_mobile_navigation(browser, state):  # type: ignore[no-untyped-def]
    context = browser.new_context(viewport={"width": 390, "height": 844})
    page = context.new_page()
    watch = PageWatch(page)
    page.goto(BASE + "/", wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="Accessibility overview", level=1)).to_be_visible(
        timeout=20000
    )
    toggle = page.get_by_role("button", name="Toggle navigation")
    expect(toggle).to_have_attribute("aria-expanded", "false")
    toggle.click()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    nav = page.locator("#mobile-nav")
    expect(nav).to_be_visible()
    nav.get_by_role("link", name="Reports", exact=True).click()
    page.wait_for_url(re.compile(r"/reports$"), timeout=15000)
    expect(page.get_by_role("heading", name="Reports", level=1)).to_be_visible(timeout=20000)
    expect(nav).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    assert overflow_px(page) <= 0, f"reports mobile overflow {overflow_px(page)}"
    watch.assert_clean("mobile navigation")
    context.close()
    return {"viewport": "390x844", "overflow": 0}


def route_list(state: dict) -> list[tuple[str, str]]:
    existing_scan = state["existing_scan"]["id"]
    existing_issue = state["existing_issue"]["id"]
    routes = [
        ("dashboard", "/"),
        ("scanner", "/scan"),
        ("history", "/scans"),
        ("reports", "/reports"),
        ("settings", "/settings"),
        ("simulator", "/simulator"),
        ("scan", f"/scans/{existing_scan}"),
        ("issue", f"/issues/{existing_issue}"),
        ("repair-empty", "/repair"),
        ("repair-deep", f"/repair?scanId={existing_scan}&issueId={existing_issue}"),
        ("not-found", "/definitely-missing"),
    ]
    failed = state.get("existing_failed")
    if failed:
        routes.insert(7, ("scan-failed", f"/scans/{failed['id']}"))
    return routes


def test_routes_axe_responsive(browser, state):  # type: ignore[no-untyped-def]
    routes = route_list(state)
    route_log = []
    for width, height, tag in [(1440, 900, "desktop"), (768, 1024, "tablet"), (390, 844, "mobile")]:
        context = browser.new_context(viewport={"width": width, "height": height})
        for name, path in routes:
            page = context.new_page()
            watch = PageWatch(page)
            page.goto(BASE + path, wait_until="domcontentloaded")
            expect(page.locator("h1").first).to_be_visible(timeout=20000)
            page.wait_for_timeout(700)
            overflow = overflow_px(page)
            if overflow > 0:
                raise AssertionError(f"{tag} {name}: horizontal overflow {overflow}px")
            watch.assert_clean(f"{tag} {name}")
            route_log.append({"viewport": tag, "route": name, "overflow": overflow})
            page.close()
        context.close()

    existing_scan = state["existing_scan"]["id"]
    existing_issue = state["existing_issue"]["id"]
    axe_routes = [
        ("dashboard", "/"),
        ("scanner", "/scan"),
        ("history", "/scans"),
        ("reports", "/reports"),
        ("settings", "/settings"),
        ("simulator", "/simulator"),
        ("scan", f"/scans/{existing_scan}"),
        ("issue", f"/issues/{existing_issue}"),
        ("repair", f"/repair?scanId={existing_scan}&issueId={existing_issue}"),
    ]
    axe_log = []
    for width, tag in [(1440, "desktop"), (390, "mobile")]:
        context = browser.new_context(viewport={"width": width, "height": 900})
        page = context.new_page()
        for name, path in axe_routes:
            page.goto(BASE + path, wait_until="domcontentloaded")
            expect(page.locator("h1").first).to_be_visible(timeout=20000)
            page.wait_for_timeout(1200)
            violations = axe_violations(page)
            axe_log.append({"viewport": tag, "route": name, "violations": violations})
            if violations:
                raise AssertionError(f"axe {tag} {name}: {violations}")

        # History page 2 and mobile navigation open.
        page.goto(BASE + "/scans?page=2", wait_until="domcontentloaded")
        expect(page.locator("h1").first).to_be_visible(timeout=20000)
        page.locator("#history-results table").wait_for(state="visible", timeout=15000)
        page.wait_for_timeout(500)
        violations = axe_violations(page)
        axe_log.append({"viewport": tag, "route": "history-page-2", "violations": violations})
        assert not violations, f"axe {tag} history page 2: {violations}"
        if tag == "mobile":
            page.get_by_role("button", name="Toggle navigation").click()
            expect(page.locator("#mobile-nav")).to_be_visible()
            page.wait_for_timeout(300)
            violations = axe_violations(page)
            axe_log.append({"viewport": tag, "route": "mobile-nav-open", "violations": violations})
            assert not violations, f"axe {tag} mobile nav: {violations}"
        context.close()

    # Delete dialog open, desktop and mobile.
    for width, tag in [(1440, "desktop"), (390, "mobile")]:
        context = browser.new_context(viewport={"width": width, "height": 900})
        page = context.new_page()
        page.goto(BASE + "/reports", wait_until="domcontentloaded")
        expect(page.get_by_role("heading", name="Reports", level=1)).to_be_visible(timeout=20000)
        page.locator("table").first.wait_for(state="visible", timeout=20000)
        row = page.locator("tbody tr").first
        dialog, _ = open_delete_dialog(page, row)
        violations = axe_violations(page)
        axe_log.append({"viewport": tag, "route": "delete-dialog", "violations": violations})
        assert not violations, f"axe {tag} delete dialog: {violations}"
        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden(timeout=5000)
        context.close()

    state["routes"] = route_log
    state["axe"] = axe_log
    return {"route_checks": len(route_log), "axe_runs": len(axe_log)}


def test_keyboard_and_aria(browser, state):  # type: ignore[no-untyped-def]
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()
    watch = PageWatch(page)
    page.goto(BASE + "/", wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="Accessibility overview", level=1)).to_be_visible(
        timeout=20000
    )
    page.evaluate("() => { if (document.activeElement instanceof HTMLElement) document.activeElement.blur(); }")
    page.keyboard.press("Tab")
    active = page.evaluate(
        "() => ({ cls: document.activeElement?.className || '', text: document.activeElement?.textContent?.trim() })"
    )
    assert "skip-link" in active["cls"] or active["text"] == "Skip to main content", active
    page.keyboard.press("Enter")
    assert page.evaluate("() => document.activeElement?.id") == "main"

    snapshot_supported = hasattr(page.locator("body"), "aria_snapshot")
    snapshot_checks = {}
    if snapshot_supported:
        snap = page.locator("body").aria_snapshot()
        assert 'navigation "Primary"' in snap, "primary navigation landmark missing"
        assert 'heading "Accessibility overview"' in snap, "page heading missing"
        snapshot_checks["dashboard"] = True

        page.goto(BASE + "/scans", wait_until="domcontentloaded")
        expect(page.get_by_role("heading", name="Scan History", level=1)).to_be_visible(
            timeout=20000
        )
        page.locator("#history-results table").wait_for(state="visible", timeout=20000)
        history_snap = page.locator("#history-results").aria_snapshot()
        assert 'navigation "Scan history pagination"' in history_snap
        assert 'button "Next page"' in history_snap
        assert 'button "Previous page"' in history_snap
        assert re.search(r'button "Page 2"', history_snap) is not None
        snapshot_checks["history"] = True
    watch.assert_clean("keyboard + aria tree")
    context.close()

    # Mobile aria tree names the navigation toggle and its state.
    mobile_context = browser.new_context(viewport={"width": 390, "height": 844})
    mobile = mobile_context.new_page()
    mobile.goto(BASE + "/", wait_until="domcontentloaded")
    expect(mobile.get_by_role("heading", name="Accessibility overview", level=1)).to_be_visible(
        timeout=20000
    )
    if snapshot_supported:
        mobile_snap = mobile.locator("header").first.aria_snapshot()
        assert 'button "Toggle navigation"' in mobile_snap, mobile_snap
    mobile_context.close()
    return {"skip_link": True, "aria_snapshots": snapshot_checks}


def firefox_suite(playwright, state):  # type: ignore[no-untyped-def]
    try:
        firefox = playwright.firefox.launch(timeout=45000)
    except Exception as exc:  # noqa: BLE001
        # Installed but blocked by host policy (for example Smart App Control),
        # or not installed: report as skipped, never as passed.
        return {"engine": "firefox", "status": "unavailable", "error": str(exc)[:300]}

    detail: dict = {"engine": "firefox", "status": "pass"}
    try:
        # 1. Routes at three viewports, no errors, no horizontal overflow.
        routes = route_list(state)
        route_log = []
        for width, height, tag in [(1440, 900, "desktop"), (768, 1024, "tablet"), (390, 844, "mobile")]:
            context = firefox.new_context(viewport={"width": width, "height": height})
            for name, path in routes:
                page = context.new_page()
                watch = PageWatch(page)
                page.goto(BASE + path, wait_until="domcontentloaded")
                expect(page.locator("h1").first).to_be_visible(timeout=25000)
                page.wait_for_timeout(700)
                overflow = overflow_px(page)
                if overflow > 0:
                    raise AssertionError(f"firefox {tag} {name}: overflow {overflow}px")
                watch.assert_clean(f"firefox {tag} {name}")
                route_log.append({"viewport": tag, "route": name, "overflow": overflow})
                page.close()
            context.close()
        detail["route_checks"] = len(route_log)

        # 2. URL pagination, search and Back/Forward.
        _, all_list = api("GET", "/scans?limit=1")
        total_all = all_list["total"]
        context = firefox.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        watch = PageWatch(page)
        page.goto(BASE + "/scans", wait_until="domcontentloaded")
        expect(page.get_by_role("heading", name="Scan History", level=1)).to_be_visible(
            timeout=25000
        )
        page.locator("#history-results table").wait_for(state="visible", timeout=25000)
        summary = page.locator("#history-results p[aria-live='polite']").first
        expect(summary).to_contain_text(f"Showing 1–20 of {total_all} scans")
        with page.expect_response(
            lambda r: "/api/v1/scans?" in r.url and "offset=20" in r.url and r.status == 200
        ):
            page.get_by_role("button", name="Next page").click()
        expect_query(page, {"page": "2"})
        expect(summary).to_contain_text("Showing 21–40")
        with page.expect_response(
            lambda r: "/api/v1/scans?" in r.url and "offset=20" in r.url and r.status == 200
        ):
            page.reload(wait_until="domcontentloaded")
        expect(page.get_by_role("heading", name="Scan History", level=1)).to_be_visible(
            timeout=25000
        )
        expect_query(page, {"page": "2"})
        expect(summary).to_contain_text("Showing 21–40")
        with page.expect_response(
            lambda r: "/api/v1/scans?" in r.url and "offset=0" in r.url and r.status == 200
        ):
            page.go_back()
        expect_query(page, {})
        with page.expect_response(
            lambda r: "/api/v1/scans?" in r.url and "offset=20" in r.url and r.status == 200
        ):
            page.go_forward()
        expect_query(page, {"page": "2"})
        page.locator("#history-q").fill("smoke")
        with page.expect_response(
            lambda r: "/api/v1/scans?" in r.url and "q=smoke" in r.url and r.status == 200
        ):
            page.get_by_role("button", name="Apply").click()
        expect_query(page, {"q": "smoke"})
        with page.expect_response(
            lambda r: "/api/v1/scans?" in r.url and "q=smoke" in r.url and r.status == 200
        ):
            page.reload(wait_until="domcontentloaded")
        expect(page.get_by_role("heading", name="Scan History", level=1)).to_be_visible(
            timeout=25000
        )
        assert page.locator("#history-q").input_value() == "smoke"
        expect_query(page, {"q": "smoke"})
        watch.assert_clean("firefox history url state")
        context.close()
        detail["history_url_state"] = True

        # 3. API docs link and Swagger UI.
        context = firefox.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()
        page.goto(BASE + "/", wait_until="domcontentloaded")
        expect(page.get_by_role("heading", name="Accessibility overview", level=1)).to_be_visible(
            timeout=25000
        )
        href = page.get_by_role("link", name="API docs").get_attribute("href")
        assert href == "/docs", href
        page.goto(BASE + "/docs", wait_until="domcontentloaded")
        expect(page.locator(".swagger-ui")).to_be_visible(timeout=30000)
        assert "AccessLens AI API" in page.title()
        context.close()
        detail["docs_link"] = href

        # 4. Sandbox iframe inline script under the app CSP.
        detail["simulator_iframe"] = test_simulator_csp_iframe(firefox, state, "firefox")

        # 5. Repair Studio picker + full repair flow.
        detail["picker"] = picker_browsing(firefox, state, "firefox")
        detail["repair"] = repair_flow(firefox, state, "firefox")

        # 6. Delete dialog keyboard, axe and real delete.
        scan_d = create_demo_scan("03-keyboard-trap")
        state["created"].append(scan_d["id"])
        label_d = scan_d.get("page_title") or scan_d["target_input"]
        context = firefox.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()
        watch = PageWatch(page)
        page.goto(
            BASE + "/reports?" + urllib.parse.urlencode({"q": scan_d["target_input"]}),
            wait_until="domcontentloaded",
        )
        expect(page.get_by_role("heading", name="Reports", level=1)).to_be_visible(timeout=25000)
        row = page.locator(f'tr:has(a[href="/scans/{scan_d["id"]}"])')
        expect(row).to_be_visible(timeout=25000)
        dialog, label = open_delete_dialog(page, row)
        assert label == f"Delete the scan of {label_d}"
        active = page.evaluate("() => document.activeElement?.textContent?.trim()")
        assert active == "Cancel", f"firefox initial focus is {active!r}"
        page.keyboard.press("Tab")
        active = page.evaluate("() => document.activeElement?.textContent?.trim()")
        assert active == "Delete scan", f"firefox after Tab focus is {active!r}"
        violations = axe_violations(page)
        assert not violations, f"firefox dialog axe violations: {violations}"
        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden(timeout=5000)
        restored = page.evaluate("() => document.activeElement?.getAttribute('aria-label')")
        assert restored == label, (restored, label)
        expect(row).to_be_visible()
        with page.expect_response(
            lambda r: r.request.method == "DELETE"
            and f"/api/v1/scans/{scan_d['id']}" in r.url
            and r.status == 204
        ):
            row.get_by_role("button", name=re.compile(r"^Delete the scan of ")).click()
            dialog = page.get_by_role("alertdialog")
            expect(dialog).to_be_visible(timeout=5000)
            dialog.get_by_role("button", name="Delete scan").click()
        expect(dialog).to_be_hidden(timeout=10000)
        expect(row).to_have_count(0, timeout=15000)
        notice = page.get_by_role("status").filter(has_text="Deleted the scan of")
        expect(notice).to_be_visible(timeout=5000)
        expect(notice).to_contain_text(label_d)
        watch.assert_clean("firefox delete dialog")
        context.close()
        detail["delete_dialog"] = True

        # 7. axe-core in Firefox on key routes, desktop and mobile.
        existing_scan = state["existing_scan"]["id"]
        existing_issue = state["existing_issue"]["id"]
        axe_routes = [
            ("dashboard", "/"),
            ("history", "/scans"),
            ("reports", "/reports"),
            ("simulator", "/simulator"),
            ("issue", f"/issues/{existing_issue}"),
            ("repair", f"/repair?scanId={existing_scan}&issueId={existing_issue}"),
        ]
        axe_log = []
        for width, tag in [(1440, "desktop"), (390, "mobile")]:
            context = firefox.new_context(viewport={"width": width, "height": 900})
            page = context.new_page()
            for name, path in axe_routes:
                page.goto(BASE + path, wait_until="domcontentloaded")
                expect(page.locator("h1").first).to_be_visible(timeout=25000)
                page.wait_for_timeout(1200)
                violations = axe_violations(page)
                axe_log.append({"viewport": tag, "route": name, "violations": violations})
                if violations:
                    raise AssertionError(f"firefox axe {tag} {name}: {violations}")
            context.close()
        detail["axe_runs"] = len(axe_log)

        # 8. Keyboard skip link + accessibility tree in Firefox.
        context = firefox.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.goto(BASE + "/", wait_until="domcontentloaded")
        expect(page.get_by_role("heading", name="Accessibility overview", level=1)).to_be_visible(
            timeout=25000
        )
        page.evaluate("() => { if (document.activeElement instanceof HTMLElement) document.activeElement.blur(); }")
        page.keyboard.press("Tab")
        active = page.evaluate(
            "() => ({ cls: document.activeElement?.className || '', text: document.activeElement?.textContent?.trim() })"
        )
        assert "skip-link" in active["cls"] or active["text"] == "Skip to main content", active
        page.keyboard.press("Enter")
        assert page.evaluate("() => document.activeElement?.id") == "main"
        if hasattr(page.locator("body"), "aria_snapshot"):
            snap = page.locator("body").aria_snapshot()
            assert 'navigation "Primary"' in snap
            assert 'heading "Accessibility overview"' in snap
            detail["aria_snapshot"] = True
        context.close()
        detail["keyboard"] = True
    finally:
        firefox.close()
    return detail


# --------------------------------------------------------------------------- #
# Runner
# --------------------------------------------------------------------------- #


def main() -> int:
    global BASE, API
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", default=BASE)
    parser.add_argument("--skip-firefox", action="store_true")
    args = parser.parse_args()
    BASE = args.base_url.rstrip("/")
    API = BASE + "/api/v1"

    state: dict = {"created": []}
    state.update(find_existing_targets())
    results: list[dict] = []

    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch()

        def run(name: str, fn) -> None:  # type: ignore[no-untyped-def]
            started = time.time()
            try:
                detail = fn()
                skipped = isinstance(detail, dict) and detail.get("status") == "unavailable"
                results.append(
                    {
                        "test": name,
                        "status": "skip" if skipped else "pass",
                        "seconds": round(time.time() - started, 2),
                        **({"detail": detail} if detail is not None else {}),
                    }
                )
                label = "SKIP" if skipped else "PASS"
                print(f"{label} {name} ({time.time() - started:.1f}s)")
                if skipped:
                    print("    browser could not start:", (detail or {}).get("error"))
                if detail is not None:
                    print("   ", json.dumps(detail, ensure_ascii=False)[:700])
            except Exception as exc:  # noqa: BLE001
                results.append(
                    {
                        "test": name,
                        "status": "fail",
                        "error": f"{type(exc).__name__}: {exc}"[:1000],
                        "seconds": round(time.time() - started, 2),
                    }
                )
                print(f"FAIL {name}: {type(exc).__name__}: {exc}")

        try:
            run("hosting + security headers + CSP", lambda: test_hosting_headers(chromium, state))
            run("api docs link + Swagger UI", lambda: test_docs_link(chromium, state))

            try:
                state["scan_a"] = create_demo_scan("01-low-contrast")
                state["created"].append(state["scan_a"]["id"])
                state["scan_b"] = create_demo_scan("03-keyboard-trap")
                state["created"].append(state["scan_b"]["id"])
                print("Created real demo scans:", state["scan_a"]["id"], state["scan_b"]["id"])
            except Exception as exc:  # noqa: BLE001
                results.append(
                    {
                        "test": "create real demo scans",
                        "status": "fail",
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )
                print("FAIL create demo scans:", exc)

            run("history URL pagination/search/filter", lambda: test_history_url_state(chromium, state))
            if "scan_a" in state and "scan_b" in state:
                run(
                    "reports URL state + delete dialog",
                    lambda: test_reports_url_state_and_delete(chromium, state),
                )
            run("repair studio picker", lambda: picker_browsing(chromium, state, "chromium"))
            run("repair generate/preview/apply/verify", lambda: repair_flow(chromium, state, "chromium"))
            run(
                "simulator sandbox iframe + CSP",
                lambda: test_simulator_csp_iframe(chromium, state, "chromium"),
            )
            run("mobile navigation", lambda: test_mobile_navigation(chromium, state))
            run(
                "routes + responsive + axe-core",
                lambda: test_routes_axe_responsive(chromium, state),
            )
            run("keyboard + accessibility tree", lambda: test_keyboard_and_aria(chromium, state))

            if not args.skip_firefox:
                run("firefox compatibility suite", lambda: firefox_suite(playwright, state))
        finally:
            chromium.close()
            cleaned = []
            for scan_id in state.get("created", []):
                status, _ = api("DELETE", f"/scans/{scan_id}")
                cleaned.append({"scan": scan_id, "delete_status": status})
            state["cleanup"] = cleaned
            leftover = []
            for scan_id in state.get("created", []):
                status, _ = api("GET", f"/scans/{scan_id}")
                if status != 404:
                    leftover.append(scan_id)
            state["leftover_created_scans"] = leftover

    failures = [row for row in results if row["status"] == "fail"]
    skipped = [row for row in results if row["status"] == "skip"]
    passed = [row for row in results if row["status"] == "pass"]
    payload = {
        "base_url": BASE,
        "results": results,
        "failures": failures,
        "skipped": skipped,
        "state": state,
    }
    (OUT / "production-results.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(
        f"\nTOTAL: {len(passed)} passed, {len(failures)} failed, {len(skipped)} skipped"
    )
    print("Leftover created scans:", state.get("leftover_created_scans"))
    print("Saved:", OUT / "production-results.json")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
