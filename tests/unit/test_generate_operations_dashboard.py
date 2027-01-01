"""Verify standalone FabricOps Engineering Dashboard publication at the configured Metadata boundary."""

import csv
import hashlib
from pathlib import Path
import json
import re
from datetime import UTC, datetime, timedelta
from importlib import import_module
from zoneinfo import ZoneInfo

import pytest

from fabricops_kit import FabricStore, PathConfig, generate_operations_dashboard
from fabricops_kit.config.metadata_schemas import metadata_table_schema_registry

from tests.unit.test_workspace_configuration import configuration_runtime  # noqa: F401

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
    "split_by,root",
    [
        ({}, "exports"),
        (["workspace_id", "pipeline_id"], "exports"),
        ("", "exports"),
        (False, "exports"),
        ("unknown", "exports"),
        ("operations", "exports"),
        ("source_drift", "exports"),
        ("_workspace_name", "exports"),
        ("workspace_id,pipeline_id", "exports"),
        ("workspace_id", "/other"),
        (None, "Files/../other"),
        (None, "x/ALL/north"),
        (None, "x/by"),
        (None, "abfss://target"),
        (None, "exports//path"),
        (None, r"exports\path"),
    ],
)
def test_reject_before_metadata_access(split_by, root, monkeypatch):
    """Reject nested, multiple and unknown split columns and invalid roots before setup."""
    monkeypatch.setattr(dashboard, "resolve_fabric_context", lambda **kw: pytest.fail("read before validation"))
    with pytest.raises(ValueError):
        generate_operations_dashboard(split_by=split_by, relative_path=root)


def test_group_values_are_safe_and_distinct():
    """Keep unsafe labels out of paths and do not let case collisions overwrite a split."""
    labels = ["Faculty A", "Faculty/A", "Faculty-A", "../other", "=SUM(1)", "南", "x" * 200, None, ""]
    rows = [{"workspace": label, "single_workspace": True} for label in labels]
    groups = dashboard._groups(rows, "workspace")
    assert len(groups) == len(labels) - 2
    for path, group in groups.items():
        assert re.fullmatch(r"workspace-[A-Za-z0-9_-]{1,128}", path)
        assert len(group) == 1
    with pytest.raises(ValueError, match="same folder"):
        dashboard._groups(
            [{"workspace": label, "single_workspace": True} for label in ("Finance", "finance")], "workspace"
        )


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

    def publish(spark, root, metadata, rows, split_by, export_csv, export_json):
        assert split_by is None and not export_csv and not export_json
        roots.append(root)
        return {}

    monkeypatch.setattr(dashboard, "_publish", publish)
    args = {"context": context}
    assert set(generate_operations_dashboard(**args)) == {"generation_id", "outputs"}
    assert len(roots) == 1 and roots[0].endswith("/lake/Files/dashboards")
    for key in ("", " ", None, "Unknown", "Warehouse"):
        with pytest.raises(ValueError):
            generate_operations_dashboard(store=key, **args)
    assert len(roots) == 1


@pytest.mark.parametrize("days", [0, True, 91])
def test_invalid_days_fail_before_access(days, monkeypatch):
    """Keep the reporting window bounded."""
    monkeypatch.setattr(dashboard, "resolve_fabric_context", lambda **kw: pytest.fail("read before validation"))
    with pytest.raises(ValueError):
        generate_operations_dashboard(days=days)


def test_rerun_metrics_keep_missing_bytes_and_incomplete_outcomes():
    """Count a physical table once and include only measured bytes with provenance."""
    record = _run("incomplete")
    record.update(
        started_at=1,
        completed_at=None,
        _committed_at=5,
        boundary_completed=False,
    )
    source, target = json.loads(record["operations"])
    target["metrics"] = {"output_bytes": 500}
    record["operations"] = json.dumps([source, dict(source, operation_key="other"), target])
    row = dashboard._project(record, ZoneInfo("UTC"))
    assert row["outcome"] == "Failing" and row["duration_seconds"] is None
    assert row["tables_read"] == 1 and row["read_bytes"] == 40 and row["write_bytes"] is None


def test_invalid_duration_is_not_a_success():
    """A reversed clock must not displace a valid success in the volume totals."""
    record = dict(_run("bad-clock"), started_at=20, completed_at=10, _committed_at=25)
    row = dashboard._project(record, ZoneInfo("UTC"))
    assert row["duration_seconds"] is None and row["outcome"] == "Failing"


def test_repeated_decode_reuses_schema_but_still_validates_each_run(monkeypatch):
    """Only schema definitions are shared across Runs, including failed decodes."""
    from unittest.mock import Mock

    from fabricops_kit.config import metadata_schemas

    metadata_schemas._decoder_fields.cache_clear()
    schema = Mock(wraps=metadata_schemas.metadata_json_schema)
    monkeypatch.setattr(metadata_schemas, "metadata_json_schema", schema)
    record = _run("valid")
    dashboard._decode(record)["operations"].clear()
    assert len(dashboard._decode(record)["operations"]) == 2
    with pytest.raises(ValueError):
        dashboard._decode(dict(record, operations="invalid"))
    schema.assert_called_once_with(dashboard._RUN)


def test_nested_ownership_and_measurement_gaps():
    """Keep mixed Runs internal even when a foreign operation never started."""
    record = _run("a")
    for key in ("started_at", "completed_at", "_committed_at"):
        record[key] = record[key].timestamp()
    ops = json.loads(record["operations"])
    ops[1]["metrics"].pop("byte_measurement_scope")
    ops.append({**_operation("south", "source"), "status": "not_started"})
    record["operations"] = json.dumps(ops)
    row = dashboard._project(record, ZoneInfo("UTC"))
    assert not row["single_workspace"] and row["write_bytes"] is None
    assert len(row["operations"]) == 2 and row["tables_read"] == 1
    assert not dashboard._local_assets("north", [{**ops[0], "lineage": {"nodes": [{"asset_workspace_id": "other"}]}}])
    assert not dashboard._local_assets(
        "north", [{**ops[1], "source_assets": [{"asset_type": "TABLE", "table_id": "missing"}]}]
    )


def _file(folder, name):
    _, ext = name.split(".")
    (file,) = folder.glob(f"fabricops_dashboard_*.{ext}")
    return file


def _check_bundle(folder, generation, expected):
    data = json.loads(_file(folder, "data.json").read_text())
    html = _file(folder, "dashboard.html").read_text()
    embedded = re.search(r'<script type="application/json" id="snapshot">(.*?)</script>', html, re.S)
    assert json.loads(embedded[1]) == data
    assert data["generation_id"] == generation
    assert {r["run_id"] for r in data["rows"]} == expected
    assert len(data["rows"]) == len(expected)
    with _file(folder, "data.csv").open(newline="") as f:
        reader = csv.DictReader(f)
        assert "generation_id" in reader.fieldnames
        for row, flat in zip(data["rows"], reader, strict=True):
            assert flat["generation_id"] == generation and flat["generated_at"] == data["generated_at"]
            assert flat["run_id"] == row["run_id"] and flat["workspace_id"] == (row["workspace_id"] or "")
            assert json.loads(flat["operations"]) == row["operations"]
    return data["rows"]


def _billing(run):
    asset = dict(asset_workspace_id="north", asset_type="TABLE", table_id="orders")
    version = dict(contract_id="billing-contract", contract_version=3)
    rule = dict(
        guardrail_rule_id="required_id", guardrail_version=2, rule_type="required", guardrail_type="data_quality"
    )
    payload = json.dumps(
        {
            "table": {**asset, "columns": [{"column_id": "id", "column_name": "invoice_id"}]},
            "enrichment": {
                "columns": [
                    {"column_id": "id", "enrichment_type": "classification", "value": "Confidential"},
                    {"column_id": "id", "enrichment_type": "description", "value": "private@example.invalid"},
                ]
            },
            "guardrails": [
                {**rule, "column_id": "id", "rule_parameters": {"redacted": "private-evidence-canary-1961"}},
                dict(rule, guardrail_rule_id="missing", rule_type="unique"),
            ],
        }
    )
    contract = {**asset, **version, "status": "frozen", "contract_payload_json": payload}
    source, target = json.loads(run["operations"])
    target.update(
        version,
        payload_sha256=hashlib.sha256(payload.encode()).hexdigest(),
        write_mode="scd1",
        status="failed",
        publication_status="published",
        stages=[{"stage": "profiling", "status": "failed"}],
    )
    target["destination"].update(schema="curated", table_name="billing")
    target["metrics"].update(
        input_rows=1500,
        input_columns=5,
        rows_committed=25,
        rows_updated=3,
        rows_inserted=22,
        measurement_source="delta_history",
    )
    run.update(operations=json.dumps([source, target]), status="failed", execution_mode="governed")
    event = dict(
        activity="standard",
        context_key="opaque",
        trigger="write",
        workspace_id="north",
        table_id="orders",
        pipeline_run_id=run["run_id"],
        physical=dict(
            asset_workspace_id="north", item_id="store", kind="Lakehouse", table_name="billing", schema="curated"
        ),
        status="passed",
        results_persisted=True,
        profile_snapshot_id="snap",
        profile_scope="bounded_selection",
        data_sample={"sample_id": "private-evidence-canary-1961", "capture_status": "saved"},
    )
    run["profiling"] = json.dumps([event])
    audit = dict(run_id=run["run_id"], _workspace_id="north", _committed_at=run["started_at"])
    profile = dict(
        asset,
        **audit,
        pipeline_role="target",
        profile_snapshot_id="snap",
        column_id="id",
        column_name="invoice_id",
        data_type="string",
        row_count=1500,
        null_count=22,
        null_percent=1.47,
        distinct_count=1444,
        profile_scope="bounded_selection",
        profiling_max_rows=2000,
        min_value="private-evidence-canary-1961",
    )
    result = dict(
        asset,
        **version,
        **rule,
        **audit,
        execution_workspace_id=None,
        execution_type="governed",
        guardrail_result_id="new",
        status="failed",
        action="Block",
        can_continue=False,
        result_payload_json=json.dumps(
            {
                "operation_key": "target",
                "failed_count": 22,
                "threshold_operator": "<=",
                "threshold_value": 0,
                "observed_metric": "failed_count",
                "observed_value": 22,
                "applicable_count": 1500,
                "description": "private-evidence-canary-1961",
            }
        ),
    )
    return contract, result, profile


def _legacy_profile_run(physical_workspace):
    legacy = _run("foreign-profile-binding")
    _billing(legacy)
    (event,) = json.loads(legacy["profiling"])
    event.update(asset_workspace_id="north", asset_type="TABLE")
    event["physical"].pop("asset_workspace_id")
    event["physical"]["workspace_id"] = physical_workspace
    legacy["profiling"] = json.dumps([event])
    return legacy


@pytest.mark.parametrize("physical_workspace, eligible", [("north", True), ("secret-other", False)])
def test_legacy_profile_binding(physical_workspace, eligible):
    """Match the nested physical workspace even with a local top-level asset."""
    record = _legacy_profile_run(physical_workspace)
    for key in ("started_at", "completed_at", "_committed_at"):
        record[key] = record[key].timestamp()
    assert dashboard._project(record, ZoneInfo("UTC"))["single_workspace"] is eligible


@pytest.mark.spark
def test_snapshot_window_and_commit_order(spark_session, monkeypatch):
    """Apply local midnight bounds before decoding, with null commits last and descending ties."""
    from pyspark.sql.types import StructType

    schemas = metadata_table_schema_registry()
    zone = ZoneInfo("America/New_York")
    start = datetime(2026, 3, 8, tzinfo=zone)
    stop = start + timedelta(days=1)  # The spring transition makes this a 23-hour day.
    tick = timedelta(microseconds=1)
    records = [
        dict(_run("before"), started_at=start - tick, operations="invalid"),
        dict(_run("a"), started_at=start, _committed_at=stop),
        dict(_run("no-commit"), started_at=start, _committed_at=None),
        dict(_run("latest"), started_at=start, _committed_at=stop + tick),
        dict(_run("z"), started_at=stop - tick, _committed_at=stop),
        dict(_run("after"), started_at=stop, operations="invalid"),
    ]

    def read(table, **kwargs):
        if table == dashboard._RESULTS:
            return spark_session.createDataFrame([], schemas[table])
        assert table == dashboard._RUN
        schema = StructType([field for field in schemas[table] if field.name in records[0]])
        schema["_committed_at"].nullable = True
        return spark_session.createDataFrame(records, schema)

    monkeypatch.setattr(dashboard, "read_lakehouse_table", read)
    rows = dashboard._snapshot({"config": {}}, start.date(), start.date(), zone)
    assert [row["run_id"] for row in rows] == ["latest", "z", "a", "no-commit"]
    assert {row["day"] for row in rows} == {"2026-03-08"}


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
    records[0]["_notebook_name"] = "=Orders"
    contract, result, profile = _billing(records[0])
    records.extend([_run("ambiguous"), _run("conflict"), _run("bad-profile")])
    _billing(records[-3])
    _billing(records[-2])
    _billing(records[-1])
    records.append(_legacy_profile_run("secret-other"))
    results = [
        result,
        dict(result, guardrail_result_id="a", can_continue=True, status="passed", execution_workspace_id="north"),
        dict(
            result,
            _committed_at=result["_committed_at"] - timedelta(seconds=1),
            guardrail_result_id="z",
            can_continue=True,
        ),
        dict(result, run_id="foreign-rule", asset_workspace_id="secret-other"),
        dict(result, run_id="ambiguous", result_payload_json="{}"),
        dict(result, run_id="conflict", _workspace_id="secret-other"),
        dict(result, run_id="excluded", result_payload_json="invalid"),
        dict(result, guardrail_version=9),
        dict(result, contract_version=1),
        dict(
            result,
            asset_workspace_id=None,
            execution_workspace_id="north",
            table_id="",
            contract_id="",
            contract_version=0,
            guardrail_type="source_drift",
            guardrail_rule_id="pipeline_source_drift_v2:pipeline_observation",
            rule_type="pipeline_observation",
            can_continue=True,
            status="warning",
            action="Warn",
            result_payload_json="{}",
        ),
    ]
    profiles = [
        profile,
        profile,
        dict(profile, run_id="bad-profile", _workspace_id="secret-other"),
        dict(profile, profile_snapshot_id="future", column_name="private-evidence-canary-1961"),
        dict(
            profile,
            _committed_at=profile["_committed_at"] + timedelta(days=2),
            column_name="private-evidence-canary-1961",
        ),
    ]
    reads = []

    def read(table, *, store, schema, context):
        assert store == "Metadata" and schema in {"engineering_test", "governance_test"}
        reads.append(table)
        values = {
            dashboard._RUN: records,
            dashboard._RESULTS: results,
            dashboard._CONTRACT: [contract],
            dashboard._PROFILE: profiles,
        }[table]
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
        split_by="workspace_id", export_csv=True, export_json=True,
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
    assert set(result) == {"generation_id", "outputs"}
    assert reads == [dashboard._RUN, dashboard._CONTRACT, dashboard._RESULTS, dashboard._PROFILE]
    generation = result["generation_id"]
    root = tmp_path
    expected_runs = {
        "all": {r["run_id"] for r in records},
        "workspace_id-north": {"local"},
        "workspace_id-secret-other": {"secret-run"},
        "workspace_id-missing": {"unmapped"},
    }
    assert result["outputs"].keys() == expected_runs.keys()
    for folder, expected in expected_runs.items():
        rows = _check_bundle(root if folder == "all" else root / folder, generation, expected)
        output = result["outputs"][folder]
        assert output["row_count"] == len(expected)
        assert set(output["paths"]) == {"dashboard.html", "data.json", "data.csv"}
        directory = root if folder == "all" else root / folder
        assert output["paths"]["dashboard.html"].endswith(str(_file(directory, "dashboard.html")))
        if folder == "workspace_id-north":
            (row,) = rows
            assert (row["guardrail_results"], row["blocking_results"]) == (2, 1)
            assert (row["read_bytes"], row["write_bytes"], row["duration_seconds"]) == (20, 0, 61)
            assert row["source_drift"]["status"] == "warning"
            source, target = row["operations"]
            assert not source["rules"] and not source["profile"]
            assert target["rules"][0]["failed_count"] == 22 and target["rules"][0]["can_continue"] is False
            assert "status" not in target["rules"][1]
            assert target["classification"][1]["classification"] == "Confidential"
            assert len(target["profile"]) == 1 and target["profile"][0]["null_count"] == 22
            assert target["sample_status"] == "saved"
            for name in output["paths"]:
                text = _file(root / folder, name).read_text()
                assert "private-evidence-canary-1961" not in text and "private@example" not in text
                assert "foreign-profile-binding" not in text
                assert "secret-other" not in text and "secret-run" not in text and "mixed" not in text
            assert "<script>alert" not in _file(root / folder, "dashboard.html").read_text()
            assert "'=Orders" in _file(root / folder, "data.csv").read_text()


@pytest.mark.spark
def test_single_column_splits_and_combined_only(spark_session, tmp_path, monkeypatch):
    """Five distinct faculties yield five independent bundles plus all, with no lookup table."""
    rows = []
    for index, faculty in enumerate(["A", "B", "C", "D", "E", "A", None]):
        workspace = f"workspace-{index}"
        record = _run(str(index), workspace, workspace)
        record["_workspace_name"] = f"Faculty {faculty}" if faculty else None
        for key in ("started_at", "completed_at", "_committed_at"):
            record[key] = record[key].timestamp()
        rows.append(dashboard._project(record, ZoneInfo("UTC")))
    rows.append(dict(rows[0], run_id="mixed", single_workspace=False))
    monkeypatch.setattr(dashboard, "_snapshot", lambda *args: rows)
    monkeypatch.setattr(
        dashboard, "resolve_configured_file_path", lambda *args, **kwargs: (None, None, tmp_path.as_uri())
    )
    context = {"config": {}, "scope_workspace_id": "publisher", "_spark_session": spark_session}
    for column in ("workspace", None):
        result = generate_operations_dashboard(split_by=column, context=context, export_csv=True, export_json=True)
        generation = result["generation_id"]
        root = tmp_path
        outputs = result["outputs"]
        _check_bundle(root, generation, {r["run_id"] for r in rows})
        assert outputs["all"]["split_value"] is None
        if column is None:
            assert set(outputs) == {"all"} and not (root / "by").exists()
            continue
        assert len(outputs) == 6
        assert {o["split_value"] for o in outputs.values()} == {None, *(f"Faculty {x}" for x in "ABCDE")}
        for path, info in outputs.items():
            if path == "all":
                continue
            value = info["split_value"]
            expected = {r["run_id"] for r in rows if r["workspace"] == value and r["single_workspace"]}
            _check_bundle(root / path, generation, expected)
            data = json.loads(_file(root / path, "data.json").read_text())
            assert data["split_by"] == column and data["split_value"] == value
            assert info["row_count"] == len(expected)


@pytest.mark.spark
def test_empty_snapshot_overwrite_and_staging_failure(spark_session, tmp_path, monkeypatch):
    """Only replace requested files after successful verification."""
    metadata = {
        "generation_id": "first",
        "timezone": "UTC",
        "generated_at": "2026-01-01T00:00:00Z",
        "first_day": "2026-01-01",
        "last_day": "2026-01-01",
    }

    def publish():
        return dashboard._publish(spark_session, tmp_path.as_uri(), metadata, [], "workspace_id", True, True)

    assert set(publish()) == {"all"}
    _check_bundle(tmp_path, "first", set())
    metadata["generation_id"] = "updated"
    publish()
    _check_bundle(tmp_path, "updated", set())
    assert (tmp_path / "fabricops_dashboard_2026-01-01_2026-01-01.html").exists()
    write = dashboard._write_verified

    def fail(jvm, fs, path, content):
        if path.toString().endswith(".csv"):
            raise OSError("simulated failure")
        write(jvm, fs, path, content)

    monkeypatch.setattr(dashboard, "_write_verified", fail)
    metadata["generation_id"] = "second"
    with pytest.raises(OSError, match="simulated failure"):
        publish()
    assert not list(tmp_path.glob(".staging-*"))
    _check_bundle(tmp_path, "updated", set())


@pytest.mark.usefixtures("configuration_runtime")
def test_governance_cells(monkeypatch):
    """Exercise the real registered runtime through both notebook cells."""
    from fabricops_kit.config.shared import NotebookSetupContext

    cells = [
        "".join(cell["source"])
        for cell in json.loads(Path("templates/notebooks/01_governance.ipynb").read_text())["cells"]
        if cell["cell_type"] == "code"
    ]
    env = {}
    exec(next(c for c in cells if "context = setup_notebook(" in c), env)
    assert isinstance(env["context"], NotebookSetupContext)
    export = next(c for c in cells if "generate_operations_dashboard(" in c)
    exec(export, env)
    assert "result" not in env
    export = export.replace("EXPORT_DASHBOARD = False", "EXPORT_DASHBOARD = True")
    monkeypatch.setattr(dashboard, "get_spark_session", lambda **_: object())
    windows = []

    def snapshot(runtime, first, last, zone):
        windows.append((last - first).days + 1)
        return []

    monkeypatch.setattr(dashboard, "_snapshot", snapshot)
    monkeypatch.setattr(dashboard, "_publish", lambda *args: {"all": {"paths": {"dashboard.html": "report"}}})
    exec(export, env)
    assert set(env["result"]) == {"generation_id", "outputs"}
    generate_operations_dashboard(days=7)
    assert windows == [90, 7]

    def deny(*args):
        raise PermissionError("abfss://sensitive")

    monkeypatch.setattr(dashboard, "_publish", deny)
    with pytest.raises(RuntimeError, match="publication") as failure:
        exec(export, env)
    assert "sensitive" not in str(failure.value)


def test_missing_setup_and_invalid_override(monkeypatch):
    """Keep runtime exceptions out of the notebook."""

    def fail(**kwargs):
        raise RuntimeError("private path")

    monkeypatch.setattr(dashboard, "resolve_fabric_context", fail)
    with pytest.raises(RuntimeError, match="setup") as error:
        generate_operations_dashboard()
    assert "private" not in str(error.value)
    with pytest.raises(ValueError):
        generate_operations_dashboard(context=object())


def test_timing_and_integrity():
    """Preserve parent self time, measured gaps, role and exact immutable evidence."""
    run = _run("run")
    contract, result, profile = _billing(run)
    for k in ("started_at", "completed_at", "_committed_at"):
        run[k] = run[k].timestamp()
    profile["_committed_at"] = run["started_at"]
    result["_committed_at"] = run["started_at"]
    ops = json.loads(run["operations"])
    phases = []
    for i, (label, seconds) in enumerate([("Operation", 0), ("Write", 24), ("Guardrails", 10), ("Profiling", 4)]):
        phases.append(
            dict(
                id=i,
                name=label,
                status="passed",
                parent_id=0 if i else None,
                inclusive_seconds=seconds if i else 40,
                exclusive_seconds=seconds,
                start_seconds=0,
                end_seconds=seconds if i else 40,
            )
        )
    ops[1]["timing"] = dict(
        version=1,
        boundary="accepted_operation_to_pre_persistence",
        duration_seconds=40,
        coverage="partial",
        phases=phases,
    )
    run.update(operations=json.dumps(ops), completed_at=run["started_at"] + 100)
    contracts = {("north", "orders", "TABLE", "billing-contract", 3): contract}
    row = dashboard._project(
        run,
        ZoneInfo("UTC"),
        contracts=contracts,
        results=[dict(result, execution_workspace_id="north")],
        profiles=[profile],
    )
    assert row["blocking_results"] == 1
    source, target = row["operations"]
    assert "parts" not in source["timing"]
    assert target["timing"]["parts"] == {"Main activity": 24, "Guardrails": 10, "Profiling": 4, "Unallocated": 2}
    assert target["timing"]["seconds"] / row["duration_seconds"] == 0.4
    assert row["outcome"] == "Failing" and target["publication_status"] == "published"
    ambiguous = dict(result, result_payload_json='{"operation_key":"source","operation_key":"target"}')
    with pytest.raises(ValueError, match="result_payload_json"):
        dashboard._project(run, ZoneInfo("UTC"), contracts=contracts, results=[ambiguous])
    contract["contract_payload_json"] += " "
    row = dashboard._project(run, ZoneInfo("UTC"), contracts=contracts, results=[result])
    assert row["guardrail_results"] == 0 and not row["operations"][1]["classification"]


def test_verification_and_cleanup_preserve_failure(monkeypatch):
    """Reject corrupt staged bytes and preserve the original error when cleanup is denied."""
    from unittest.mock import Mock

    jvm, fs = Mock(), Mock()
    jvm.org.apache.commons.codec.digest.DigestUtils.sha256Hex.return_value = "bad"
    fs.exists.return_value = False
    fs.delete.side_effect = PermissionError("denied cleanup")
    monkeypatch.setattr(
        dashboard, "lakehouse_file_filesystem", lambda *a, **kw: (fs, None, lambda base, part: base + "/" + part)
    )
    with pytest.raises(OSError, match="verification"):
        dashboard._publish(Mock(_jvm=jvm), "root", {"generation_id": "safe", "first_day": "a", "last_day": "b"}, [], None, False, False)
    fs.rename.assert_not_called()
    fs.delete.assert_called_once()


def test_midnight_and_hidden_values():
    """Preserve reporting dates independently of driver and browser timezone."""
    run = _run("day")
    zone = ZoneInfo("Asia/Singapore")
    for second, expected in [(-1, "2026-01-01"), (0, "2026-01-02")]:
        start = datetime(2026, 1, 1, 16, tzinfo=UTC).timestamp() + second
        run.update(started_at=start, completed_at=start + 40, _committed_at=None)
        row = dashboard._project(run, zone)
        assert row["day"] == expected and row["committed_at"] is None
    row["pipeline"] = "=</script><script>alert('unsafe')</script>"
    files = dashboard._artifacts("__SNAPSHOT__", {"scope": "all"}, [row], True, True)
    assert "<script>" not in files["dashboard.html"] and "'=</script>" in files["data.csv"]


@pytest.mark.spark
def test_dated_files_and_replacement_rollback(spark_session, tmp_path, monkeypatch):
    """Preserve prior files after a mid-publication failure and isolate other windows."""
    from unittest.mock import Mock

    runtime = {"config": {}, "scope_workspace_id": "publisher", "_spark_session": spark_session}
    monkeypatch.setattr(dashboard, "_snapshot", lambda *args: [])
    monkeypatch.setattr(
        dashboard, "resolve_configured_file_path", lambda *args, **kwargs: (None, None, tmp_path.as_uri())
    )
    first = generate_operations_dashboard(context=runtime)
    assert set(first["outputs"]) == {"all"}
    assert set(first["outputs"]["all"]["paths"]) == {"dashboard.html"}
    html = _file(tmp_path, "dashboard.html")
    assert re.fullmatch(r"fabricops_dashboard_\d{4}-\d{2}-\d{2}_\d{4}-\d{2}-\d{2}\.html", html.name)
    assert not list(tmp_path.glob("*.csv")) and not list(tmp_path.glob("*.json"))
    generate_operations_dashboard(context=runtime, export_csv=True)
    assert not list(tmp_path.glob("*.json"))
    generate_operations_dashboard(context=runtime, days=7, export_json=True)
    assert len(list(tmp_path.glob("*.html"))) == 2
    assert len(list(tmp_path.glob("*.json"))) == len(list(tmp_path.glob("*.csv"))) == 1
    before = {p: p.read_bytes() for p in tmp_path.glob("*.*") if not p.name.startswith(".")}

    fs, location, path = dashboard.lakehouse_file_filesystem(None, tmp_path.as_uri(), context=runtime)
    faulty = Mock(wraps=fs)

    def rename(source, target):
        if source.getName().endswith(".csv") and ".staging-" in source.toString():
            return False
        return fs.rename(source, target)

    faulty.rename.side_effect = rename
    monkeypatch.setattr(dashboard, "lakehouse_file_filesystem", lambda *args, **kw: (faulty, location, path))
    with pytest.raises(RuntimeError, match="publication"):
        generate_operations_dashboard(context=runtime, export_csv=True)
    assert {p: p.read_bytes() for p in tmp_path.glob("*.*") if not p.name.startswith(".")} == before
    assert not list(tmp_path.glob(".staging-*")) and not list(tmp_path.glob(".publishing-*"))


def test_exact_run_sample_is_masked_before_all_exports(monkeypatch):
    """Require exact Run evidence before releasing a protected preview."""
    from fabricops_kit.data_contract import shared as contracts

    run = _run("billing")
    _, result, profile = _billing(run)
    event = json.loads(run["profiling"])[0]
    event.update(asset_type="TABLE", asset_workspace_id="north",
                 data_sample={"sample_id": "sample", "capture_status": "captured"})
    run["profiling"] = json.dumps([event])
    for key in ("started_at", "completed_at", "_committed_at"):
        run[key] = run[key].timestamp()
    profile["_committed_at"] = run["started_at"]

    def load(**kwargs):
        assert kwargs["require_latest"] is False and kwargs["run_id"] == "billing"
        return dict(capture_status="captured", sample_id="sample", profile_snapshot_id="snap", run_id="billing",
                    columns=[dict(name="invoice_id", data_type="string")], rows=[{"invoice_id": "SAMPLE-RAW-CANARY"}])

    monkeypatch.setattr(contracts, "load_profile_sample", load)
    monkeypatch.setattr(contracts, "assessment_contract_evidence", lambda *a: {})
    monkeypatch.setattr(contracts, "assess_sensitivity_profile", lambda *a, **kw: dict(
        ai_status="completed", columns=[dict(column_name="invoice_id", ai_suggested_classification="Confidential")]))
    row = dashboard._project(run, ZoneInfo("UTC"), profiles=[profile], runtime={"config": {}})
    sample = row["operations"][1]["sample"]
    assert sample["rows"] == [["••••"]] and sample["columns"][0]["source"] == "AI suggestion"
    files = dashboard._artifacts("__SNAPSHOT__", {}, [row], True, True)
    assert all("SAMPLE-RAW-CANARY" not in content for content in files.values())
