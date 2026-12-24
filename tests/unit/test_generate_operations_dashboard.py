"""Verify standalone Operations Dashboard publication at the configured Metadata boundary."""

import csv
import json
import re
from datetime import UTC, datetime, timedelta
from importlib import import_module
from zoneinfo import ZoneInfo

import pytest

from fabricops_kit import FabricStore, PathConfig, generate_operations_dashboard
from fabricops_kit.config.metadata_schemas import metadata_table_schema_registry

dashboard = import_module("fabricops_kit.operations.generate_operations_dashboard")


def _operation(workspace, role):
    return {
        "operation_key": role,
        "table_id": "orders",
        "asset_type": "TABLE",
        "asset_workspace_id": workspace,
        "pipeline_role": role,
        "status": "succeeded",
        "stages": [],
        "source_assets": [],
        "destination": {"item_id": "store", "kind": "Lakehouse", "table_name": "Orders"},
        "metrics": {
            "read_bytes" if role == "source" else "write_bytes": 20 if role == "source" else 0,
            "byte_measurement_scope": "selected_data_files",
            "byte_measurement_source": "fixture",
        },
    }


def _run(identity, workspace="north", asset="north"):
    now = datetime.now(UTC)
    return dict(
        workspace_id=workspace,
        pipeline_id="daily",
        run_id=identity,
        execution_mode="ungoverned",
        status="ungoverned_completed",
        boundary_completed=True,
        started_at=now,
        completed_at=now + timedelta(seconds=61),
        _committed_at=now + timedelta(seconds=65),
        _workspace_id=workspace or "publisher",
        _workspace_name=workspace or "Unassigned",
        _notebook_name="Orders",
        operations=json.dumps([_operation(asset, role) for role in ("source", "target")]),
        run_schema_version=4,
        profiling="[]",
        failures="[]",
    )


@pytest.mark.parametrize(
    "mapping,root",
    [
        (None, "exports"),
        ({}, "exports"),
        ({"": "one"}, "exports"),
        ({"w": ""}, "exports"),
        ({"a": "one", "b": "ONE"}, "exports"),
        ({"a": "one", "A": "two"}, "exports"),
        ({"w": "internal"}, "exports"),
        ({"w": "../x"}, "exports"),
        ({"w": "x/y"}, "exports"),
        ({"w": "x%2fy"}, "exports"),
        ({"w": "x"}, "/other"),
        ({"w": "x"}, "Files/../other"),
        ({"w": "x"}, "x/auDiences/north"),
        ({"w": "x"}, "abfss://target"),
        ({"w": "x"}, "exports//path"),
        ({"w": "x"}, r"exports\path"),
    ],
)
def test_reject_before_metadata_access(mapping, root, monkeypatch):
    """Refuse missing, ambiguous and escaping destinations before setup."""
    monkeypatch.setattr(dashboard, "resolve_fabric_context", lambda **kw: pytest.fail("read before validation"))
    result = generate_operations_dashboard(audiences=mapping, relative_path=root)
    assert result["errors"] and not result["outputs"]


def test_default_store_and_invalid_destinations(monkeypatch):
    """Resolve Files through configured Lakehouse keys and deny any implicit fallback."""
    context = {
        "config": PathConfig(
            {
                "publisher": {
                    "Metadata": FabricStore("private", "lake", "lakehouse"),
                    "Warehouse": FabricStore("other", "warehouse", "warehouse"),
                }
            }
        ),
        "scope_workspace_id": "publisher",
        "_spark_session": object(),
    }
    roots = []
    monkeypatch.setattr(dashboard, "_snapshot", lambda *args: [])

    def publish(spark, root, metadata, rows, audiences):
        roots.append(root)
        return {}

    monkeypatch.setattr(dashboard, "_publish", publish)
    args = {"audiences": {"north": "finance"}, "context": context}
    assert not generate_operations_dashboard(**args)["errors"]
    assert len(roots) == 1 and roots[0].endswith("/lake/Files/dashboards/operations")
    for key in ("", " ", None, "Unknown", "Warehouse"):
        assert generate_operations_dashboard(store=key, **args)["errors"]
    assert len(roots) == 1


@pytest.mark.parametrize("days", [0, True, 91])
def test_invalid_days_fail_before_access(days, monkeypatch):
    """Keep the reporting window bounded."""
    monkeypatch.setattr(dashboard, "resolve_fabric_context", lambda **kw: pytest.fail("read before validation"))
    assert generate_operations_dashboard(audiences={"north": "finance"}, days=days)["errors"]


def test_rerun_metrics_keep_missing_bytes_and_incomplete_outcomes():
    """Count a physical table once and include only measured bytes with provenance."""
    record = _run("incomplete")
    record.update(
        started_at=1,
        completed_at=None,
        _committed_at=5,
        foreign_results=0,
        guardrail_results=None,
        blocking_results=None,
        boundary_completed=False,
    )
    source, target = json.loads(record["operations"])
    target["metrics"] = {"output_bytes": 500}
    record["operations"] = json.dumps([source, dict(source, operation_key="other"), target])
    row = dashboard._project(record, ZoneInfo("UTC"))
    assert row["outcome"] == "Failing" and row["duration_seconds"] is None
    assert row["tables_read"] == 1 and row["read_bytes"] == 40 and row["write_bytes"] is None


def test_nested_ownership_and_measurement_gaps():
    """Keep mixed Runs internal even when a foreign operation never started."""
    record = _run("a")
    for key in ("started_at", "completed_at", "_committed_at"):
        record[key] = record[key].timestamp()
    record.update(foreign_results=0, guardrail_results=None, blocking_results=None)
    ops = json.loads(record["operations"])
    ops[1]["metrics"].pop("byte_measurement_scope")
    ops.append({**_operation("south", "source"), "status": "not_started"})
    record["operations"] = json.dumps(ops)
    row = dashboard._project(record, ZoneInfo("UTC"))
    assert not row["single_workspace"] and row["write_bytes"] is None
    assert len(row["operations"]) == 2 and row["tables_read"] == 1
    assert not dashboard._local_assets("north", [], [{"asset_workspace_id": "south"}])
    assert not dashboard._local_assets(
        "north", [{**ops[0], "lineage": {"nodes": [{"asset_workspace_id": "other"}]}}], []
    )
    assert not dashboard._local_assets(
        "north", [{**ops[1], "source_assets": [{"asset_type": "TABLE", "table_id": "missing"}]}], []
    )


def _check_bundle(folder, generation, expected):
    data = json.loads((folder / "data.json").read_text())
    html = (folder / "dashboard.html").read_text()
    embedded = re.search(r'<script type="application/json" id="snapshot">(.*?)</script>', html, re.S)
    assert json.loads(embedded[1]) == data
    assert data["generation_id"] == generation
    assert {r["run_id"] for r in data["rows"]} == expected
    assert len(data["rows"]) == len(expected)
    with (folder / "data.csv").open(newline="") as f:
        reader = csv.DictReader(f)
        assert "generation_id" in reader.fieldnames
        for row, flat in zip(data["rows"], reader, strict=True):
            assert flat["generation_id"] == generation and flat["generated_at"] == data["generated_at"]
            assert flat["run_id"] == row["run_id"] and flat["workspace_id"] == (row["workspace_id"] or "")
            assert json.loads(flat["operations"]) == row["operations"]
    return data["rows"]


@pytest.mark.spark
def test_generate_from_metadata_and_publish_once(spark_session, tmp_path, monkeypatch):
    """Join several results per Run once and inspect every file with real local Hadoop I/O."""
    from pyspark.sql.types import StructType

    schemas = metadata_table_schema_registry()
    records = [
        _run("local"),
        _run("mixed", asset="secret-other"),
        _run("secret-run", "secret-other", "secret-other"),
        _run("unmapped", "missing", "missing"),
        _run("foreign-rule"),
        dict(_run("other-audit"), _workspace_id="secret-other"),
        _run("no-workspace", None),
    ]
    records[0]["_notebook_name"] = "=Orders</script><script>alert(1)</script>"
    results = [
        dict(execution_workspace_id="north", asset_workspace_id="north", run_id="local", can_continue=flag)
        for flag in [True, False]
    ]
    results.extend(
        [
            dict(results[0], execution_workspace_id="secret-other"),
            dict(results[0], run_id="foreign-rule", asset_workspace_id=None),
        ]
    )
    reads = []

    def read(table, *, store, schema, context):
        assert store == "Metadata" and schema == "engineering_test"
        reads.append(table)
        values = records if table == dashboard._RUN else results
        fields = [field for field in schemas[table] if field.name in values[0]]
        for field in fields:
            if field.name == "workspace_id":
                field.nullable = True
        return spark_session.createDataFrame(values, StructType(fields))

    def resolve(store, relative_path, *, context):
        assert store == "PrivateReports" and relative_path == "reports/ops"
        return None, relative_path, tmp_path.as_uri()

    monkeypatch.setattr(dashboard, "read_lakehouse_table", read)
    monkeypatch.setattr(dashboard, "resolve_configured_file_path", resolve)
    result = generate_operations_dashboard(
        audiences={"north": "finance", "secret-other": "south", "absent": "empty"},
        store="PrivateReports",
        relative_path="reports/ops",
        context={
            "config": {
                "engineering_metadata_schema": "engineering_test",
                "governance_metadata_schema": "governance_test",
            },
            "scope_workspace_id": "publisher",
            "_spark_session": spark_session,
        },
    )
    assert not result["errors"], result
    assert reads == [dashboard._RUN, dashboard._RESULTS]
    generation = result["generation_id"]
    root = tmp_path / generation
    for folder, expected in {
        "internal": {r["run_id"] for r in records},
        "audiences/finance": {"local"},
        "audiences/south": {"secret-run"},
        "audiences/empty": set(),
    }.items():
        rows = _check_bundle(root / folder, generation, expected)
        output = result["outputs"][folder]
        assert output["row_count"] == len(expected)
        assert set(output["paths"]) == {"dashboard.html", "data.json", "data.csv"}
        assert output["paths"]["dashboard.html"].endswith(f"/{generation}/{folder}/dashboard.html")
        if folder == "audiences/finance":
            (row,) = rows
            assert (row["guardrail_results"], row["blocking_results"]) == (2, 1)
            assert (row["read_bytes"], row["write_bytes"], row["duration_seconds"]) == (20, 0, 61)
            for name in output["paths"]:
                text = (root / folder / name).read_text()
                assert "secret-other" not in text and "secret-run" not in text and "mixed" not in text
            assert "<script>alert" not in (root / folder / "dashboard.html").read_text()
            assert "'=Orders" in (root / folder / "data.csv").read_text()


@pytest.mark.spark
def test_empty_snapshot_collision_and_staging_failure(spark_session, tmp_path, monkeypatch):
    """Never overwrite a prior generation or expose a partly written new one."""
    metadata = {
        "generation_id": "first",
        "timezone": "UTC",
        "generated_at": "2026-01-01T00:00:00Z",
        "first_day": "2026-01-01",
        "last_day": "2026-01-01",
    }

    def publish():
        return dashboard._publish(spark_session, tmp_path.as_uri(), metadata, [], {"north": "north"})

    publish()
    _check_bundle(tmp_path / "first/internal", "first", set())
    with pytest.raises(FileExistsError):
        publish()
    write = dashboard._write_verified

    def fail(jvm, fs, path, content):
        if "audiences" in path.toString():
            raise OSError("simulated failure")
        write(jvm, fs, path, content)

    monkeypatch.setattr(dashboard, "_write_verified", fail)
    metadata["generation_id"] = "second"
    with pytest.raises(OSError, match="simulated failure"):
        publish()
    assert list(tmp_path.iterdir()) == [tmp_path / "first"]
    _check_bundle(tmp_path / "first/audiences/north", "first", set())
