"""Exercise the portable FabricOps Engineering Dashboard in offline Chromium."""

import csv
import json
import os
import shutil
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from time import perf_counter
from zoneinfo import ZoneInfo

import pytest

from tests.unit.test_generate_operations_dashboard import dashboard, _billing, _run


def _fixture():
    """Create 100 attempts, several modes and one committed target followed by failure."""
    run = _run("billing")
    contract, result, profile = _billing(run)
    zone = ZoneInfo("Asia/Singapore")
    end = datetime(2026, 12, 11, 8, 15, tzinfo=zone)
    run.update(
        started_at=end.timestamp(),
        completed_at=end.timestamp() + 100,
        _committed_at=end.timestamp() + 101,
        _workspace_name="Reporting",
        _notebook_name="Billing merge",
    )
    profile["_committed_at"] = result["_committed_at"] = run["started_at"]
    row = dashboard._project(
        run,
        zone,
        contracts={("north", "orders", "TABLE", "billing-contract", 3): contract},
        results=[result],
        profiles=[profile],
    )
    source, target = row["operations"]
    source.update(name="source.invoices", mode="incremental", rows_read=1500, columns=4, bytes=100000000)
    target.update(
        timing={
            "seconds": 40,
            "parts": {"Main activity": 24, "Guardrails": 10, "Profiling": 4, "Unallocated": 2},
            "coverage": "partial",
            "overlap": 0,
        }
    )
    target["rules"][0].update(observed_metric="missing_percent", observed_value=1.47)
    row["operations"] = [
        source,
        dict(source, name="source.rates", table_id="rates", mode="full", bytes=0),
        target,
        dict(
            target,
            name="archive.billing",
            table_id="archive",
            mode="append",
            publication_status="empty_incremental_scope",
            status="succeeded",
            stages=[],
            rows_committed=0,
            rules=[],
            profile=[],
        ),
    ]
    rows = []
    for i in range(100):
        r = deepcopy(row)
        start = end - timedelta(minutes=i * 24)
        r.update(
            run_id="billing-" + str(i),
            day=start.date().isoformat(),
            started_at=start.isoformat(),
            committed_at=(start + timedelta(seconds=101)).isoformat(),
            read_bytes=100000000,
            write_bytes=0,
        )
        if i:
            r.update(outcome="Passing", status="succeeded", duration_seconds=60 + i)
            op = r["operations"][2]
            op.update(status="succeeded", stages=[], publication_status="metadata_recovered" if i == 1 else "published")
            op["rules"][0].update(status="passed", can_continue=True, failed_count=0, observed_value=0)
            if i == 1:
                op["timing"] = {"seconds": 40}
            if i == 99:
                r["operations"][1].update(name="yesterday-only.csv", kind="FILE", table_id="file:retained")
        rows.append(r)

    def other(i, n):
        return dict(
            rows[1],
            run_id="other-" + str(i),
            pipeline_id="p" + str(i),
            pipeline="Orders " + str(i),
            read_bytes=n,
            operations=[],
        )

    return [
        other(1, 0),
        *rows,
        other(2, 10**9),
        other(3, 10**10),
        other(4, None),
        dict(other(4, 10), run_id="previous"),
        dict(
            other(5, 0), workspace_id="south", workspace="Engineering", pipeline_id="daily", pipeline="Other workspace"
        ),
    ]


def _bundle(rows, split_by=None, value=None):
    template = Path("src/fabricops_kit/operations/dashboard.html").read_text()
    meta = dict(
        generation_id="test",
        scope=f"{split_by}-{value}" if split_by else "all",
        split_by=split_by,
        split_value=value,
        first_day="2026-12-05",
        last_day="2026-12-11",
        generated_at="2026-12-11T10:00:00Z",
        timezone="Asia/Singapore",
    )
    return dashboard._artifacts(template, meta, rows, False, False)


def test_dashboard_offline():
    """Verify selection, actual metrics, evidence and navigation across three viewport widths."""
    playwright = pytest.importorskip("playwright.sync_api")
    executable = shutil.which("chromium") or shutil.which("google-chrome")
    if not executable:
        pytest.skip("Chromium required")
    rows = _fixture()
    start = perf_counter()
    files = _bundle(rows)
    print(
        "Serialization (ms)",
        round((perf_counter() - start) * 1000),
        "bytes",
        {k: len(v.encode()) for k, v in files.items()},
    )
    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=executable)
        for width in [1440, 1024, 768, 390, 320]:
            page = browser.new_page(viewport={"width": width, "height": 768}, offline=True)
            page.set_default_timeout(3000)
            issues = []
            page.on("pageerror", lambda error: issues.append(str(error)))
            page.on("request", lambda request: issues.append(request.url))

            def check(label):
                assert not issues, issues
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                if os.environ.get("DASHBOARD_SCREENSHOTS"):
                    page.screenshot(path=f"/tmp/ops-{label}-{width}.png")

            def click(label):
                page.get_by_text(label, exact=True).first.click()

            start = perf_counter()
            page.set_content(files["dashboard.html"])
            print(width, "load (ms)", round((perf_counter() - start) * 1000))
            check("home")
            assert page.locator(".stats b").all_text_contents() == ["6", "11.1 GB", "0 B"]
            assert page.locator(".daily tbody tr").first.locator("td").all_text_contents()[1:] == [
                "2",
                "1",
                "1",
                "1",
                "5",
            ]
            page.get_by_label("Workspace", exact=True).select_option(label="Reporting")
            assert page.locator(".stats b").first.inner_text() == "5"
            page.get_by_label("Timeframe").select_option(label="Custom")
            page.get_by_label("From", exact=True).fill("2026-12-11")
            assert page.locator(".daily tbody tr").count() == 1
            page.get_by_label("Timeframe").select_option(label="Today")
            search = page.get_by_label("Quick jump")
            for query in ["yesterday-only", "Other workspace"]:
                search.fill(query)
                assert "No matching" in page.locator(".matches").inner_text()
            search.press("Escape")
            page.get_by_label("Timeframe").select_option(label="Last 7 days")
            click("10 Dec")
            assert "10 Dec 2026" in page.locator("h2").last.inner_text()
            click("11 Dec")
            first = page.locator("details tbody .link").first
            assert first.inner_text() == "Orders 1"
            click("1 fail")
            assert first.inner_text() == "Billing merge"
            assert page.locator("details tbody tr").count() == 5
            click("1 fail")
            assert first.inner_text() == "Orders 1"
            search.fill("Billing merge")
            search.press("ArrowDown")
            start = perf_counter()
            page.keyboard.press("Enter")
            page.locator(".history").wait_for()
            print(width, "investigate (ms)", round((perf_counter() - start) * 1000))
            check("pipeline")
            assert not page.locator(".chart").is_visible()
            click("Run performance")
            check("expanded")
            assert page.locator(".history tbody tr").count() == 100
            assert "Publication published" in page.locator(".notice").inner_text()
            assert "40%" in page.locator(".elapsed").nth(2).inner_text()
            elapsed = page.locator(".elapsed").nth(2)
            elapsed.focus()
            assert "Unallocated" in page.locator("#popup").inner_text()
            elapsed.press("Enter")
            assert page.locator("#popup button").is_visible()
            page.keyboard.press("Escape")
            assert page.locator("#popup").is_hidden()
            elapsed.click()
            check("timing")
            click("Close")
            click("source.invoices")
            check("read")
            click("Operation evidence")
            check("read-expanded")
            click("Operation evidence")
            click("Back to pipeline")
            page.locator("#attempt-0").scroll_into_view_if_needed()
            page.locator("#operation-2").scroll_into_view_if_needed()
            scroll = page.evaluate("scrollY")
            click("curated.billing")
            check("table")
            proof = page.locator(".evidence").inner_text()
            assert all(t in proof for t in ["invoice_id", "22 violations", "<= 0", "Blocked"])
            click("Classification")
            assert "Confidential" in page.locator("section").inner_text()
            click("Data profile")
            assert "1,500" in page.locator("section").inner_text()
            click("Sample")
            assert "withheld" in page.locator("section").inner_text()
            check("unavailable")
            click("Back to pipeline")
            assert page.locator("#attempt-0").get_attribute("aria-pressed") == "true"
            assert abs(page.evaluate("scrollY") - scroll) < 3
            assert "earlier successful runs" not in page.locator("body").inner_text()
            page.locator("#attempt-89").click()
            check("historical")
            assert "3 s shorter · Median 2 min 32 s across 5 earlier successful runs" in page.locator("body").inner_text()
            for chart in ["Volume", "Stage time", "Duration"]:
                click(chart)
                check(chart.split()[0])
                assert page.locator("#attempt-89").get_attribute("aria-pressed") == "true"
                assert page.locator("#history").evaluate("e=>e.scrollTop>0")
                if chart == "Volume":
                    page.get_by_label("Operation and mode").select_option(index=2)
                    assert "Rows updated" in page.locator(".chart").inner_text()
                if chart == "Stage time":
                    assert "Stage timing not recorded" in page.locator(".stages").inner_text()
                    page.locator(".stages tbody tr").nth(89).locator("button").last.click()
            page.locator(".point").first.press("Enter")
            assert "No earlier matching successful run" in page.locator("body").inner_text()
            assert page.locator("#attempt-99").get_attribute("aria-pressed") == "true"
            click("curated.billing")
            click("Back to pipeline")
            assert "No earlier matching successful run" in page.locator("body").inner_text()
            assert page.locator("#attempt-99").get_attribute("aria-pressed") == "true"
            page.locator(".primary").click()
            assert page.locator("#attempt-0").get_attribute("aria-pressed") == "true"
            click("Workspace overview")
            search.fill("file:retained")
            search.press("Enter")
            assert page.locator("h1").inner_text() == "yesterday-only.csv"
            page.set_content(_bundle(rows, "execution_mode", "governed")["dashboard.html"])
            assert page.locator("h1").inner_text() == "Across your workspaces"
            assert "execution mode = governed" in page.locator("section").inner_text()
            page.get_by_label("Workspace", exact=True).select_option(label="Reporting")
            assert page.locator(".stats b").first.inner_text() == "5"
            page.set_content(_bundle(rows[:1], "workspace_id", "north")["dashboard.html"])
            assert page.locator("h1").inner_text() == "Reporting"
            assert page.get_by_label("Workspace", exact=True).count() == 0
            assert "Latest eligible run in this snapshot" in page.locator("section").inner_text()
            many = [dict(rows[0], pipeline_id=str(i), pipeline=f"Orders {i}") for i in range(40)]
            page.set_content(_bundle(many)["dashboard.html"])
            search = page.get_by_label("Quick jump")
            search.fill("Orders")
            assert page.locator(".matches button").count() == 30
            assert "First 30" in page.locator(".matches").inner_text()
            search.fill("Orders 39")
            search.press("Enter")
            assert page.locator("h1").inner_text() == "Orders 39"
            assert page.locator(".history tbody tr").count() == 1
            page.set_content(_bundle([])["dashboard.html"])
            check("empty")
            assert "No eligible runs" in page.locator("section").inner_text()
            page.close()
        browser.close()

def test_offline_downloads_and_partial_bytes():
    """Download both formats from standalone HTML and show independently measured bytes."""
    playwright = pytest.importorskip("playwright.sync_api")
    executable = shutil.which("chromium") or shutil.which("google-chrome")
    if not executable:
        pytest.skip("Chromium required")
    run = dict(_fixture()[0], pipeline='=SUM(1,2)', read_bytes=None, write_bytes=12500)
    files = _bundle([run])
    assert list(files) == ["dashboard.html"]
    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=executable)
        page = browser.new_page(offline=True)
        page.set_content(files["dashboard.html"])
        assert page.title() == "FabricOps Engineering Dashboard · FabricOps Starter Kit"
        assert page.locator(".brand").inner_text() == "FabricOps Engineering Dashboard"
        assert page.locator(".stats b").all_text_contents() == ["1", "Unavailable", "12.5 KB"]
        for ext in ("csv", "json"):
            with page.expect_download(timeout=5000) as event:
                page.get_by_role("button", name="Download " + ext.upper()).click()
            download = event.value
            assert download.suggested_filename == f"fabricops_dashboard_2026-12-05_2026-12-11.{ext}"
            with download.path().open(newline="") as stream:
                if ext == "csv":
                    (row,) = csv.DictReader(stream)
                    assert row["pipeline"] == "'=SUM(1,2)"
                    assert row["read_bytes"] == "" and row["write_bytes"] == "12500"
                else:
                    assert json.load(stream)["rows"] == [run]
        browser.close()


def test_daily_recovery_is_scoped_to_comparable_attempts():
    """Recovery annotates a pass without changing the exported Run outcome."""
    playwright = pytest.importorskip("playwright.sync_api")
    executable = shutil.which("chromium") or shutil.which("google-chrome")
    if not executable:
        pytest.skip("Chromium required")
    latest = _fixture()[0]
    failed = dict(latest, run_id="earlier", status="failed", outcome="Failing", committed_at="2026-12-11T06:00:00+08:00")
    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=executable)
        for prior, expected in [
            ([failed], 1),
            ([], 0),
            ([dict(failed, day="2026-12-10")], 0),
            ([dict(failed, workspace_id="south")], 0),
            ([dict(failed, pipeline_id="other")], 0),
            ([dict(failed, execution_mode="other")], 0),
            ([dict(failed, status="incomplete")], 0),
            ([dict(failed, committed_at=latest["committed_at"])], 0),
            ([dict(failed, status="succeeded", outcome="Passing"), dict(failed, run_id="older", committed_at="2026-12-11T05:00:00+08:00")], 0),
        ]:
            page = browser.new_page(offline=True)
            page.set_content(_bundle([latest, *prior])["dashboard.html"])
            assert page.locator("details tbody tr").count() >= 1
            assert page.get_by_text("Recovered", exact=True).count() == expected, prior
            page.close()
        browser.close()
