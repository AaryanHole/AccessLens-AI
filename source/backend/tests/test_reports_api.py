"""Phase 5 exit gate, part 2: reports and exports are built from stored rows.

A real demo scan is persisted, then the JSON and printable HTML exports are
fetched through the API and checked against the database-backed endpoints. The
HTML must be self-contained (embedded screenshots), carry the disclaimers and the
print rules, and include a real repair verification when one is generated.
"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

SLUG = "01-low-contrast"


@pytest.fixture(scope="module")
def report_scan(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    directory = tmp_path_factory.mktemp("phase5-reports")
    settings = Settings(
        _env_file=None,
        env="test",
        database_url=f"sqlite+aiosqlite:///{(directory / 'reports.db').as_posix()}",
        evidence_dir=directory / "evidence",
        browser_enabled=True,
        allow_arbitrary_url_scans=False,
        scan_timeout_s=90,
        verify_timeout_s=60,
        log_level="WARNING",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        health = client.get("/api/v1/health").json()
        if health["browser"]["status"] != "running":
            pytest.skip(f"Chromium unavailable: {health['browser']['error']}")

        accepted = client.post(f"/api/v1/demos/{SLUG}/scan", json={"variant": "broken"})
        assert accepted.status_code == 202, accepted.text
        scan_id = accepted.json()["id"]

        deadline = time.monotonic() + 120
        scan: dict = {}
        while time.monotonic() < deadline:
            scan = client.get(f"/api/v1/scans/{scan_id}").json()
            if scan.get("status") in {"completed", "failed", "cancelled"}:
                break
            time.sleep(0.25)
        assert scan.get("status") == "completed", scan

        yield client, scan


def test_json_report_matches_the_stored_scan(report_scan) -> None:  # type: ignore[no-untyped-def]
    client, scan = report_scan
    response = client.get(f"/api/v1/scans/{scan['id']}/report", params={"format": "json"})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert "attachment" in response.headers["content-disposition"]
    assert f"accesslens-{scan['id']}.json" in response.headers["content-disposition"]

    report = response.json()
    assert report["report_version"] == "1.0"
    assert report["generated_at"]
    assert report["scan"]["id"] == scan["id"]
    assert report["scan"]["score"] == scan["score"]
    assert report["scan"]["axe_version"] == "4.14.1"
    assert report["summary"]["issues"] == scan["counts"]["total"]

    issues = client.get(f"/api/v1/scans/{scan['id']}/issues").json()
    report_rules = {issue["rule_id"] for issue in report["issues"]}
    api_rules = {issue["rule_id"] for issue in issues["items"]}
    assert report_rules == api_rules == {"color-contrast"}

    issue = report["issues"][0]
    assert issue["node_count"] >= 3
    assert len(issue["nodes"]) == issue["node_count"]
    assert all(node["target_selectors"] for node in issue["nodes"])
    assert any(node["screenshot_path"] for node in issue["nodes"])

    coverage = report["coverage"]
    assert coverage["axe_version"] == "4.14.1"
    assert coverage["wcag_level"] == "AA"
    assert "wcag2a" in coverage["ruleset"]
    assert "not a substitute for manual" in coverage["disclaimer"]
    assert "30–50%" in coverage["automated_coverage"]
    assert "captured" in coverage["methodology"]

    assert report["page"]["screenshot"] == "page.png"
    assert report["page"]["document"] == "document.html"
    assert report["page"]["document_bytes"] > 0


def test_printable_html_is_self_contained_and_disclaimed(report_scan) -> None:  # type: ignore[no-untyped-def]
    client, scan = report_scan
    response = client.get(f"/api/v1/scans/{scan['id']}/report", params={"format": "html"})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "inline" in response.headers["content-disposition"]
    assert "default-src 'none'" in response.headers["content-security-policy"]

    document = response.text
    assert document.startswith("<!doctype html>")
    assert "data:image/png;base64," in document
    assert "color-contrast" in document
    assert "AccessLens Health Score" in document
    assert "not a substitute for manual" in document
    assert "@media print" in document
    assert "axe-core 4.14.1" in document
    assert scan["id"] in document
    # No external subresource can be required to print the report.
    assert "<script" not in document.lower()
    assert 'src="http' not in document


def test_report_for_an_unknown_scan_is_a_404(client: TestClient) -> None:
    response = client.get("/api/v1/scans/does-not-exist/report")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "SCAN_NOT_FOUND"


def test_report_includes_a_real_repair_and_verification(report_scan) -> None:  # type: ignore[no-untyped-def]
    client, scan = report_scan
    issues = client.get(f"/api/v1/scans/{scan['id']}/issues").json()["items"]
    issue_id = issues[0]["id"]

    created = client.post(f"/api/v1/issues/{issue_id}/repairs", json={"mode": "minimal"})
    assert created.status_code == 201, created.text
    repair = created.json()

    verified = client.post(f"/api/v1/repairs/{repair['id']}/verify")
    assert verified.status_code == 201, verified.text
    verification = verified.json()
    assert verification["status"] == "pass", verification

    report = client.get(f"/api/v1/scans/{scan['id']}/report", params={"format": "json"}).json()
    assert report["summary"]["repairs"] >= 1
    assert report["summary"]["passed_verifications"] >= 1

    issue = next(item for item in report["issues"] if item["id"] == issue_id)
    stored = next(item for item in issue["repairs"] if item["id"] == repair["id"])
    assert stored["status"] == "verified"
    assert stored["verifications"][0]["id"] == verification["id"]
    assert stored["verifications"][0]["status"] == "pass"
    assert stored["verifications"][0]["nodes_resolved"] == 3
    assert stored["verifications"][0]["new_violations"] == 0

    html = client.get(f"/api/v1/scans/{scan['id']}/report", params={"format": "html"}).text
    assert "Repairs and verification" in html
    assert "Verification:" in html
    assert "pass" in html
    assert "3 of 3 node(s) resolved" in html
