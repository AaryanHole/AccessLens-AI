#!/usr/bin/env python3
"""Measure repair generation, sandbox preview and verification latency.

Generate ~= ``NullProvider().suggest_repair`` (deterministic offline provider).
Preview  ~= ``apply_patch_to_document`` (sanitize + render + patch + serialize).
Verify   ~= the two ``render_and_scan`` trials ``verify_service._run_trials``
           performs (before + after, with screenshots, no network).
Workflow ~= the per-iteration sum of Generate + Preview + Verify.

Usage:
    backend/.venv/Scripts/python.exe scripts/measure_sandbox_latency.py [--runs 25]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.ai.base import RepairNode, RepairRequest  # noqa: E402
from app.ai.providers.null_provider import NullProvider  # noqa: E402
from app.scanner.browser import BrowserManager  # noqa: E402
from app.scanner.sandbox import (  # noqa: E402
    SandboxPatch,
    apply_patch_to_document,
    render_and_scan,
)

DOCUMENT = (
    "<!doctype html><html lang=\"en\"><head><title>Latency fixture</title></head>"
    "<body><main>"
    + "".join(
        f'<section><h2>Section {i}</h2><p>Paragraph {i} with enough text to make the '
        "document realistic for parsing and axe evaluation.</p>"
        f'<button id="b{i}" type="button">Action {i}</button></section>'
        for i in range(12)
    )
    + '<img id="hero" src="data:image/png;base64,">'
    "</main></body></html>"
)

PATCH = SandboxPatch(
    kind="markup",
    selector="#hero",
    code='<img id="hero" src="data:image/png;base64," alt="Hero banner">',
)
RULESET = "wcag2a,wcag2aa,wcag21a,wcag21aa"
VIEWPORT = {"width": 1280, "height": 800}

REPAIR_REQUEST = RepairRequest(
    rule_id="image-alt",
    impact="serious",
    principle="perceivable",
    title="image-alt",
    description="Images must have alternate text",
    help_url="",
    wcag_tags=("wcag111",),
    node_count=1,
    nodes=(
        RepairNode(
            selectors=("#hero",),
            html_snippet='<img id="hero" src="data:image/png;base64,">',
            failure_summary="Image has no alt attribute",
        ),
    ),
    mode="minimal",
)


def _percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((pct / 100) * (len(ordered) - 1))))
    return ordered[index]


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=25)
    parser.add_argument("--channel", default="chrome")
    args = parser.parse_args()

    browser = BrowserManager(headless=True, engine="chromium", channel=args.channel)
    if not await browser.start():
        raise SystemExit(f"browser failed to start: {browser.last_error}")

    generate_ms: list[float] = []
    preview_ms: list[float] = []
    verify_ms: list[float] = []
    workflow_ms: list[float] = []
    provider = NullProvider()
    shot_dir = Path(tempfile.mkdtemp(prefix="accesslens-latency-"))

    try:
        for i in range(args.runs):
            cycle_start = time.perf_counter()

            t0 = time.perf_counter()
            await provider.suggest_repair(REPAIR_REQUEST)
            generate_ms.append((time.perf_counter() - t0) * 1000)

            t0 = time.perf_counter()
            await apply_patch_to_document(
                browser, document=DOCUMENT, patch=PATCH
            )
            preview_ms.append((time.perf_counter() - t0) * 1000)

            t0 = time.perf_counter()
            await render_and_scan(
                browser,
                document=DOCUMENT,
                ruleset=RULESET,
                viewport=VIEWPORT,
                screenshot_path=shot_dir / f"before-{i}.png",
            )
            await render_and_scan(
                browser,
                document=DOCUMENT,
                ruleset=RULESET,
                viewport=VIEWPORT,
                patch=PATCH,
                screenshot_path=shot_dir / f"after-{i}.png",
            )
            verify_ms.append((time.perf_counter() - t0) * 1000)

            workflow_ms.append((time.perf_counter() - cycle_start) * 1000)
    finally:
        await browser.stop()

    def _summary(values: list[float]) -> dict[str, float]:
        return {
            "p50": round(_percentile(values, 50), 1),
            "p95": round(_percentile(values, 95), 1),
            "min": round(min(values), 1),
            "max": round(max(values), 1),
            "mean": round(statistics.fmean(values), 1),
        }

    report = {
        "runs": args.runs,
        "browser": {"engine": "chromium", "channel": args.channel},
        "generate_ms": _summary(generate_ms),
        "preview_ms": _summary(preview_ms),
        "verify_ms": _summary(verify_ms),
        "workflow_ms": _summary(workflow_ms),
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
