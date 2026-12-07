"""Readable final pipeline summaries assembled from the finalized run snapshot."""

import json
from copy import deepcopy

import pytest
from datetime import UTC, datetime, timedelta
from importlib import import_module
from types import SimpleNamespace

finalize_module = import_module("fabricops_kit.pipeline.finalize_pipeline")


def _result():
    started = datetime(2026, 10, 31, 7, 0, tzinfo=UTC)
    completed = started + timedelta(seconds=93)
    return {
        "run_id": "run-123",
        "pipeline_id": "pipeline-456",
        "execution_mode": "ungoverned",
        "status": "ungoverned_completed",
        "started_at": started,
        "completed_at": completed,
        "operations": [
            {
                "pipeline_role": "source",
                "operation_key": "source:logical-orders",
                "read_mode": "full",
                "table_id": "source-id",
                "destination": {"schema": "dbo", "table_name": "orders"},
                "rows_read": 125,
                "metrics": {"rows_read": 125, "measurement_source": "returned_dataframe"},
                "status": "succeeded",
                "started_at": started,
                "completed_at": started + timedelta(seconds=12),
                "stages": [{"stage": "Read", "status": "passed"}],
            },
            {
                "pipeline_role": "target",
                "operation_key": "target:logical-orders",
                "write_mode": "scd2",
                "table_id": "target-id",
                "destination": {"schema": "dbo", "table_name": "orders"},
                "rows_written": 170,
                "metrics": {"input_rows": 100, "versions_inserted": 100,
                            "versions_expired": 70, "rows_unchanged": 0,
                            "rows_committed": 170},
                "status": "succeeded",
                "started_at": started,
                "completed_at": started + timedelta(seconds=45),
                "stages": [{"stage": "Write", "status": "passed"},
                           {"stage": "Profile", "status": "passed"}],
            },
        ],
        "failures": [],
    }


def _pipeline(spark):
    identities = {
        "source-id": {
            "store": "wh_Bronze", "schema": "dbo", "table_name": "orders",
            "logical_id": "logical-orders",
        },
        "target-id": {
            "store": "Lakehouse_Silver", "schema": "dbo", "table_name": "orders",
            "logical_id": "logical-orders",
        },
    }
    evidence = {
        "operations": {
            "source:logical-orders": {"rows_read": 25000},
            "target:logical-orders": {"rows_written": 24850},
        }
    }
    return SimpleNamespace(
        spark=spark,
        pipeline_id="fallback-pipeline",
        plan=SimpleNamespace(
            plan_id="fallback-run",
            participants_json=json.dumps(identities),
            evidence=evidence,
        ),
    )


def test_operation_summary_rows_use_native_operation_metadata():
    """The compact rows retain exact counts, identity and whole-operation durations."""
    result = _result()
    before = deepcopy(result)
    rows = finalize_module._operation_summary_rows(result, pipeline=_pipeline(None))
    assert rows == [
        ("Read", "wh_Bronze.dbo.orders", "Full", "125", "Succeeded", "00:00:12.000"),
        ("Write", "Lakehouse_Silver.dbo.orders", "Scd2", "170", "Succeeded", "00:00:45.000")]
    assert result == before
    assert result["operations"][1]["metrics"]["versions_expired"] == 70
    assert result["operations"][1]["stages"][0]["stage"] == "Write"


def test_missing_read_count_and_dry_run_write_are_not_reported_as_zero():
    """Read totals never fall back to target counts or processed Write rows."""
    result = _result()
    result["execution_mode"] = "dry_run"
    source, target = result["operations"]
    source.pop("rows_read")
    source.pop("metrics")
    target.pop("rows_written")
    pipeline = _pipeline(None)
    pipeline.plan.evidence["operations"]["source:logical-orders"]["rows_read"] = None
    rows = finalize_module._operation_summary_rows(result, pipeline=pipeline)
    assert rows[0][3] == "Not captured"
    assert rows[1][3] == "100 processed (not published)"


def test_pipeline_summary_displays_six_columns_and_reconciled_totals(monkeypatch, capsys):
    """The primary view needs no nested stage text or duplicated metrics columns."""
    captured = {}
    frame = object()

    class FakeSpark:
        def createDataFrame(self, rows, schema):
            captured.update(rows=rows, schema=schema)
            return frame

    monkeypatch.setattr(finalize_module, "display", lambda value: captured.update(displayed=value), raising=False)
    finalize_module._print_pipeline_summary(_pipeline(FakeSpark()), _result())
    output = capsys.readouterr().out
    assert "UNGOVERNED COMPLETED" in output and "Reads: 1 | Writes: 1" in output
    assert "Pipeline duration" in output and "00:01:33.000" in output
    assert "Time outside tracked FabricOps operations" in output
    assert "Concurrent operations" in output  # The stored example operations overlap.
    assert "Pipeline ID: pipeline-456" in output
    assert captured["displayed"] is frame
    assert captured["schema"] == ["Operation", "Dataset", "Mode", "Rows", "Status", "Duration"]
    assert len(captured["rows"]) == 2


def test_pipeline_summary_shows_sanitized_failures_and_missing_duration(capsys):
    """An unavailable clock stays unknown rather than inventing zero execution time."""
    result = _result()
    result.update(started_at=None, failures=[{"code": "project_execution_failed", "exception_type": "ValueError"}])
    pipeline = _pipeline(SimpleNamespace(createDataFrame=lambda *a, **kw: SimpleNamespace(show=lambda **kw: None)))
    finalize_module._print_pipeline_summary(pipeline, result)
    output = capsys.readouterr().out
    assert "Not captured" in output and "project_execution_failed (ValueError)" in output
    assert "password" not in output


@pytest.mark.parametrize("publication", ["published", "ignored", "not_published"])
def test_file_summary_retains_metrics_and_layout_in_returned_result(publication):
    """Files have a readable Dataset cell; detailed layout and metrics stay structured."""
    result = _result()
    source, target = result["operations"]
    for op in (source, target):
        op.update(source_type="file", source_id="file:" + op["table_id"], table_id=None,
                  destination={"source_type": "file", "relative_path": "demo/orders.csv", "file_format": "csv"})
    target.update(file_write_parameters_json=json.dumps({"single_file": True, "output_layout": "single_file"}),
                  publication_status=publication, rows_written=None,
                  metrics={"input_rows": 120, "file_count": 1, "output_bytes": 8192, "rows_committed": None})
    pipeline = _pipeline(None)
    pipeline.plan.participants_json = json.dumps({source["source_id"]: {"store": "Bronze", "source_type": "file"},
                                                 target["source_id"]: {"store": "Silver", "source_type": "file"}})
    pipeline.plan.evidence = {"operations": {}}
    before = deepcopy(result)
    rows = finalize_module._operation_summary_rows(result, pipeline=pipeline)
    assert rows[0][1] == "Bronze/Files/demo/orders.csv"
    assert rows[1][1] == "Silver/Files/demo/orders.csv"
    assert rows[1][3] == "120 processed; committed not captured"
    assert result == before
    assert result["operations"][1]["metrics"]["output_bytes"] == 8192
    assert result["operations"][1]["publication_status"] == publication


@pytest.mark.parametrize("parameters", [None, "invalid JSON", "null"])
def test_historical_file_layout_does_not_affect_compact_row_projection(parameters):
    """Display does not parse optional nested historical layout information."""
    result = _result()
    target = result["operations"][1]
    target.update(source_type="file", source_id="file:target", table_id=None,
                  destination={"source_type": "file", "relative_path": "exports/orders", "file_format": "parquet"},
                  file_write_parameters_json=parameters, rows_written=None, metrics={})
    row = finalize_module._operation_summary_rows(result)[1]
    assert row[1] == "Not captured/Files/exports/orders" and row[3] == "Not captured"


def test_same_run_monotonic_operation_duration_precedes_narrower_audit_interval():
    """AI and exit metadata remain visible even though persisted operation timestamps close earlier."""
    result = _result()
    pipeline = _pipeline(None)
    pipeline.plan.evidence["_execution_reports"] = [{"name": "WRITE", "operation_key": "target:logical-orders", "duration_seconds": 80.123456}]
    assert finalize_module._operation_summary_rows(result, pipeline=pipeline)[1][-1] == "00:01:20.123"


def test_render_failure_leaves_finalized_result_unchanged(monkeypatch, capsys):
    """A native renderer failure must not make users replay the completed pipeline."""
    result = _result()
    before = deepcopy(result)
    pipeline = _pipeline(SimpleNamespace(createDataFrame=lambda *a, **kw: object()))
    monkeypatch.setattr(finalize_module, "display", lambda _: (_ for _ in ()).throw(RuntimeError("renderer")), raising=False)
    finalize_module._print_pipeline_summary(pipeline, result)
    assert result == before and "the run was finalized" in capsys.readouterr().out
