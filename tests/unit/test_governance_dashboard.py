"""Exercise the private catalogue with multi-workspace metadata and offline Chromium."""

import hashlib
import json
import os
import shutil
from datetime import UTC, date, datetime, timedelta
from importlib import import_module
from pathlib import Path

import pytest

from fabricops_kit.config.metadata_schemas import metadata_table_schema_registry
from tests.unit.test_generate_operations_dashboard import _run

dashboard = import_module("fabricops_kit.operations.generate_governance_dashboard")
NOW = datetime(2026, 12, 11, 8, tzinfo=UTC)
SECRET = "restricted-canary-938271"


def _fixture():
    data = {
        name: []
        for name in (
            "CATALOGUE",
            "LINEAGE",
            "STEWARD",
            "SAMPLE",
            "PROFILED",
            "ACCESS",
            "CONTRACT",
            "CONTRACT_ACTIVATION",
            "AGREEMENT",
            "RUN",
        )
    }
    registry = {"assignments": {}, "_active_stewards": ["finance", "support"]}
    for team, code, domain, lead in [
        ("finance", "FIN", "Finance and billing", "Taylor Ellis"),
        ("support", "CX", "Customer experience", "Morgan Lee"),
    ]:
        data["STEWARD"].append(
            dict(
                steward_id=team,
                group_code=code,
                description=domain,
                is_active=True,
                members_json=json.dumps(
                    {
                        "primary_principal_id": "one",
                        "members": [
                            {"name": lead, "principal_id": "one"},
                            {"name": "Avery Chen", "principal_id": "two"},
                        ],
                    }
                ),
            )
        )
    for i, (workspace, name, team, level, description) in enumerate(
        [
            ("north", "Invoices", "finance", "Confidential", "Issued invoices and outstanding balances by customer."),
            ("west", "Exchange rates.csv", "finance", "Public", "Daily conversion rates used in settlement."),
            ("west", "Receipts", "finance", "Internal", "Receipts matched to invoices."),
            ("north", "Service cases", "support", "Restricted", "Customer support requests."),
            ("west", "Invoices", None, None, None),
        ]
    ):
        file = name.endswith(".csv")
        asset = dict(
            asset_workspace_id=workspace,
            table_id="file:rates" if file else "orders" if name == "Invoices" else name,
            asset_type="FILE" if file else "TABLE",
        )
        columns = [dict(column_id="id", column_name="currency" if file else "reference", data_type="string")]
        data["CATALOGUE"].append(
            dict(
                **asset,
                asset_workspace_name=workspace.title() + " Analytics",
                item_id="reporting",
                store_type="Lakehouse",
                layer=["Gold", "Bronze", "Silver", "Gold", None][i],
                table_name=None if file else name,
                schema_name=None if file else "curated",
                relative_path="settlement/" + name if file else None,
                file_format="csv" if file else None,
                columns_json=json.dumps(columns),
                last_observed_at=NOW,
                is_active=True,
            )
        )
        if not team:
            continue
        key = dashboard.stewardship_asset_key(asset)
        registry["assignments"][key] = dict(
            steward_id=team,
            lineage_fingerprint=dashboard.resolve_dataset_steward(asset, registry=registry, lineage=[])[
                "lineage_fingerprint"
            ],
        )
        payload = json.dumps(
            dict(
                table={**asset, "columns": columns},
                enrichment={
                    "table": [
                        {"enrichment_type": "classification", "value": level},
                        {"enrichment_type": "description", "value": description},
                    ],
                    "columns": [{"column_id": "id", "enrichment_type": "classification", "value": level}],
                },
                guardrails=[
                    dict(
                        column_id="id",
                        rule_type="required",
                        action="Block",
                        guardrail_type="data_quality",
                        rule_parameters=SECRET,
                    )
                ],
            )
        )
        identity = dict(**asset, contract_id=f"contract-{i}", contract_version=2)
        data["CONTRACT"].append(dict(**identity, contract_payload_json=payload, status="frozen"))
        data["CONTRACT_ACTIVATION"].append(
            dict(**identity, activated_at=NOW, payload_sha256=hashlib.sha256(payload.encode()).hexdigest())
        )
        data["PROFILED"].append(
            dict(
                **asset,
                **columns[0],
                profile_snapshot_id=f"snap-{i}",
                run_id=None,
                _committed_at=NOW,
                profiling_mode="standard",
                profile_scope="bounded_selection",
                profiling_max_rows=1000,
                row_count=0 if file else 938271,
                null_count=0,
                distinct_count=0,
                min_value=SECRET,
            )
        )
        data["SAMPLE"].append(
            dict(
                **asset,
                sample_id=f"sample-{i}",
                profile_snapshot_id=f"snap-{i}",
                captured_at=NOW,
                capture_status="captured",
                rows_json=SECRET,
            )
        )
        if i == 0:
            data["ACCESS"].append(
                dict(
                    **asset,
                    user_principal="Billing readers",
                    principal_object_id="group",
                    user_type="Group",
                    role_name="Reader",
                    permission_source="OneLake",
                    access_level="ONELAKE_PATH",
                    access_value="Read",
                    access_state="Allow",
                    access_snapshot_id="scan",
                    access_verification_status="Observed",
                    scope="Tables/curated",
                    permission_details_json=json.dumps(dict(permission_path="Tables/curated", private=SECRET)),
                    _committed_at=NOW,
                )
            )
            agreement = dict(
                agreement_id="settlement",
                agreement_version="1.0",
                agreement_name="Billing analysis",
                business_purpose="Reconcile monthly settlements.",
                approved_usage_json='["Financial reporting"]',
                start_date=date(2020, 1, 1),
                expiry_date=date(2099, 12, 31),
            )
            data["AGREEMENT"].append(agreement)
            data["CONTRACT_ACTIVATION"][0].update(
                agreement_id="settlement",
                agreement_version="1.0",
                agreement_sha256=dashboard.manifest_digest(dashboard.agreement_definition(agreement)),
            )
            for j in range(2):
                run = _run(f"run-{j}")
                start = NOW + timedelta(hours=j)
                ops = json.loads(run["operations"])
                ops[1].update(
                    publication_status="not_published" if j else "published",
                    status="failed" if j else "succeeded",
                    completed_at=(start + timedelta(seconds=50)).isoformat(),
                )
                run.update(
                    started_at=start,
                    completed_at=start + timedelta(minutes=1),
                    status="failed" if j else "succeeded",
                    operations=json.dumps(ops),
                )
                advisory = json.dumps(
                    dict(
                        classification="Internal",
                        ai_dataset_classification="Public",
                        minimum_handling_classification="Internal",
                        human_review_required=True,
                        scope={},
                        columns=[
                            dict(column_name="reference", ai_suggested_classification="Internal", rationale=SECRET)
                        ],
                    )
                )
                run["profiling"] = json.dumps(
                    [
                        dict(
                            **asset,
                            context_key="west-run",
                            activity="standard",
                            status="passed",
                            sensitivity_assessment=dict(
                                version=2,
                                status="assessed",
                                assessed_at=start.isoformat(),
                                source_run_id=run["run_id"],
                                evidence_hash="synthetic",
                                policy_fingerprint="fixture",
                                eligible_for_reuse=False,
                                result_json=advisory,
                                result_sha256=hashlib.sha256(advisory.encode()).hexdigest(),
                            ),
                        )
                    ]
                )
                data["RUN"].append(run)
    return data, registry


def test_projection_and_privacy():
    """Keep identity separate from membership, all restricted values out of the file and zero counts intact."""
    data, registry = _fixture()
    snapshot = dashboard._assemble(data, registry, {"snap-0", "snap-1"})
    first, file, *_, other = snapshot["datasets"]
    assert first["owner"] == file["owner"] == "finance" and other["owner"] is None
    assert first["published"].startswith("2026-12-11T08:00:50")
    assert first["publishedRun"] == "run-0" and first["run"] == "run-1" and first["outcome"] == "failed"
    assert first["suggestion"] == "Public" and first["classification"] == "Confidential"
    assert first["usage"] == ["Financial reporting"] and first["access"][0][0] == "Billing readers"
    assert file["rows"] == 0 and "rows" not in first
    html = dashboard._render(snapshot)
    assert SECRET not in html and "938271" not in html
    data["STEWARD"][0]["members_json"] = data["STEWARD"][0]["members_json"].replace("Taylor Ellis", "Casey Torres")
    data["AGREEMENT"][0]["approved_usage_json"] = '["Not approved"]'
    data["CATALOGUE"][1]["relative_path"] = "</script><script>bad()</script>"
    snapshot = dashboard._assemble(data, registry, set())
    assert snapshot["groups"][0]["lead"] == "Casey Torres" and snapshot["datasets"][0]["owner"] == "finance"
    assert "usage" not in snapshot["datasets"][0] and "rows" not in snapshot["datasets"][1]
    assert "<script>bad()" not in dashboard._render(snapshot)
    data["CONTRACT"][0]["contract_payload_json"] += " "
    assert "classification" not in dashboard._assemble(data, registry, set())["datasets"][0]


@pytest.mark.spark
def test_governance_export(spark_session, tmp_path, monkeypatch):
    """Run the real metadata projections and publish through the local Hadoop filesystem."""
    from pyspark.sql.types import StructType

    data, registry = _fixture()
    schemas = metadata_table_schema_registry()

    def read(table, *, store, schema, context):
        assert store == "Metadata" and context["scope_workspace_id"] == "central"
        rows = data["RUN" if table == "METADATA_PIPELINE_RUN" else table.removeprefix("METADATA_DATA_")]
        fields = [f for f in schemas[table] if not rows or f.name in rows[0]]
        return spark_session.createDataFrame(rows, StructType(fields))

    monkeypatch.setattr(dashboard, "resolve_configured_file_path", lambda *a, **k: (None, None, tmp_path.as_uri()))
    monkeypatch.setattr(dashboard, "stewardship_registry", lambda **kw: (registry, {}))
    monkeypatch.setattr(dashboard, "read_activations", lambda **kw: data["CONTRACT_ACTIVATION"])
    monkeypatch.setattr(dashboard, "read_lakehouse_table", read)
    path = dashboard.generate_governance_dashboard(
        context={
            "config": {"engineering_metadata_schema": "engineering", "governance_metadata_schema": "governance"},
            "scope_workspace_id": "publisher",
            "metadata_workspace_id": "central",
            "_spark_session": spark_session,
        }
    )
    output = next(tmp_path.glob("*.html"))
    assert path.endswith(output.name)
    html = output.read_text()
    assert "Exchange rates.csv" in html and "Billing readers" in html and SECRET not in html and "938271" not in html


def test_browser():
    """Review the actual offline HTML at desktop, tablet and phone widths."""
    pw = pytest.importorskip("playwright.sync_api")
    executable = shutil.which("chromium") or shutil.which("google-chrome")
    if not executable:
        pytest.skip("Chromium required")
    snapshot = dashboard._assemble(*_fixture(), {"snap-1"})
    snapshot["datasets"][0]["sample"] = {
        "notice": "Some columns lack an approved classification. AI suggestions are unapproved.",
        "columns": [
            dict(name="region", label="Unclassified", source="Approved", masked=False),
            dict(name="reference", label="Confidential", source="Approved", masked=True),
            dict(name="remarks", label="Confidential", source="AI suggestion", masked=True),
        ],
        "rows": [["North", "••••", "••••"], ["West", "••••", "••••"]],
    }
    snapshot["datasets"][-1].update(
        capture="captured",
        captured=NOW.isoformat(),
        sample={
            "notice": "No verified active Data Contract for this table. AI suggestions are unapproved.",
            "columns": [dict(name="reference", label="Confidential", source="AI suggestion", masked=True)],
            "rows": [["••••"]],
        },
    )
    with pw.sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=executable)
        for width in (1440, 1024, 768, 390, 320):
            p = browser.new_page(viewport={"width": width, "height": 900}, offline=True)
            p.set_default_timeout(3000)
            errors = []
            p.on("pageerror", lambda error: errors.append(str(error)))
            p.on("request", lambda request: errors.append(request.url))

            def check(label):
                assert not errors, errors
                assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                if os.environ.get("DASHBOARD_SCREENSHOTS"):
                    p.screenshot(path=f"/tmp/gov-{label}-{width}.png", full_page=True)

            def click(text):
                p.get_by_text(text, exact=True).first.click()

            p.set_content(dashboard._render(snapshot))
            check("overview")
            directory = p.locator(".directory tbody tr").first
            assert directory.locator("td").all_text_contents()[1:3] == ["2", "1"]
            assert "Confidential · 1" in directory.inner_text() and "Public" not in directory.inner_text()
            assert p.get_by_text("Invoices", exact=True).count() == 0
            p.get_by_label("Search").fill("Exchange rates")
            click("Exchange rates.csv")
            click("Back to overview")
            p.get_by_label("Search").fill("Taylor")
            click("FIN — Taylor Ellis")
            check("group")
            assert "Billing readers" in p.locator("body").inner_text()
            p.get_by_label("FabricStore", exact=True).select_option("Bronze")
            assert p.get_by_text("Invoices", exact=True).count() == 0
            p.get_by_label("Type", exact=True).select_option("FILE")
            click("Exchange rates.csv")
            assert "FabricStore · Bronze" in p.locator("body").inner_text()
            assert "Access is unknown" in p.locator("body").inner_text()
            click("Storage")
            click("Profile")
            check("file")
            assert "Rows profiled" in p.locator("body").inner_text()
            click("Back to steward")
            assert p.get_by_label("Type", exact=True).input_value() == "FILE"
            click("Clear")
            click("Invoices")
            check("dataset")
            click("Sample")
            assert "Confidential · Masked" in p.locator("body").inner_text()
            check("sample")
            click("Sample")
            assert "Allow Read" in p.locator(".access").inner_text()
            assert "Billing readers" in p.locator(".access").inner_text()
            for summary in p.locator("summary").all():
                summary.press("Enter")
            check("evidence")
            assert "Financial reporting" in p.locator("body").inner_text()
            click("Back to steward")
            click("Back to overview")
            assert p.get_by_label("Search").input_value() == "Taylor"
            click("Clear")
            click("Unassigned")
            click("Invoices")
            assert "FabricStore · —" in p.locator("body").inner_text()
            click("Sample")
            assert "No verified active Data Contract for this table" in p.locator("body").inner_text()
            assert "AI suggestion" in p.locator("body").inner_text()
            check("unavailable")
            assert "Access is unknown" in p.locator("body").inner_text()
            p.set_content(dashboard._render(dict(snapshot, groups=[], datasets=[])))
            check("empty")
            assert "No matching stewardship groups" in p.locator("body").inner_text()
            p.close()
        browser.close()


def test_ambiguous_and_stale_evidence():
    """Refuse ambiguous scans, overlapping profile identities and pending transfers."""
    data, registry = _fixture()
    key = dashboard.stewardship_asset_key(data["CATALOGUE"][0])
    registry["assignments"][key]["link_pending"] = True
    data["PROFILED"][0]["profile_snapshot_id"] = "snap-1"
    data["ACCESS"].append(dict(data["ACCESS"][0], access_snapshot_id="competing"))
    snapshot = dashboard._assemble(data, registry, {"snap-1"})
    first, file = snapshot["datasets"][:2]
    assert first["owner"] is None and first["reason"] == "ownership_link_pending"
    assert first["access"] == [] and "rows" not in file
    data["PROFILED"][0]["profile_snapshot_id"] = "snap-0"
    data["PROFILED"].append(dict(data["PROFILED"][1], profile_snapshot_id="new", _committed_at=NOW + timedelta(days=1)))
    assert "rows" not in dashboard._assemble(data, registry, {"snap-1"})["datasets"][1]


def test_file_sample_without_contract(monkeypatch):
    """Assess a validated file sample without promoting suggestions to approved counts."""
    from fabricops_kit.data_contract import shared as contracts

    data, registry = _fixture()
    data["CONTRACT_ACTIVATION"].pop(1)

    def load(**kwargs):
        if kwargs["table_id"] != "file:rates":
            return {"capture_status": "unavailable"}
        return dict(
            capture_status="captured",
            sample_id="sample-1",
            profile_snapshot_id="snap-1",
            run_id=None,
            columns=[dict(name="currency", data_type="string")],
            rows=[{"currency": SECRET}],
        )

    monkeypatch.setattr(contracts, "load_profile_sample", load)
    monkeypatch.setattr(contracts, "assessment_contract_evidence", lambda *a: {})
    monkeypatch.setattr(
        contracts,
        "assess_sensitivity_profile",
        lambda *a, **kw: dict(
            ai_status="completed", columns=[dict(column_name="currency", ai_suggested_classification="Confidential")]
        ),
    )
    snapshot = dashboard._assemble(data, registry, set(), runtime={"config": {}})
    file = snapshot["datasets"][1]
    assert "classification" not in file
    assert "No verified active Data Contract for this file" in file["sample"]["notice"]
    assert file["sample"]["rows"] == [["••••"]]
    assert SECRET not in dashboard._render(snapshot)
