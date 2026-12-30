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
        ("Read", "wh_Bronze.dbo.orders", "Full", "125", "Succeeded", "12s"),
        ("Write", "Lakehouse_Silver.dbo.orders", "Scd2", "100 input · 170 committed", "Succeeded", "45s")]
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


def test_pipeline_summary_uses_python_rows_and_reconciled_totals(monkeypatch, capsys):
    """Display identities, counts and timing without a presentation Spark action."""
    from unittest.mock import Mock
    spark = SimpleNamespace(createDataFrame=Mock(side_effect=AssertionError('presentation Spark work')))
    finalize_module._print_pipeline_summary(_pipeline(spark), _result())
    output = capsys.readouterr().out
    assert "UNGOVERNED COMPLETED" in output and "Reads: 1 | Writes: 1" in output
    assert "Pipeline duration: 1m 33s" in output
    assert "Time outside tracked FabricOps operations" in output
    assert "Concurrent operations" in output
    assert "Pipeline ID: pipeline-456" in output
    assert "Read · wh_Bronze.dbo.orders · Full · 125 · Succeeded · 12s" in output
    assert "Write · Lakehouse_Silver.dbo.orders · Scd2 · 100 input · 170 committed · Succeeded · 45s" in output
    spark.createDataFrame.assert_not_called()


def test_finalization_displays_operation_table_before_timing(monkeypatch):
    """The notebook sees Read and Write outcomes before the timing table."""
    from IPython import display as ip

    result = _result()
    pipeline = _pipeline(None)
    identities = json.loads(pipeline.plan.participants_json)
    identities["source-id"]["table_name"] = "<orders>"
    pipeline.plan.participants_json = json.dumps(identities)
    rendered = []
    timing = finalize_module.ExecutionTiming
    monkeypatch.setattr(timing, "notebook_display", lambda: True)
    monkeypatch.setattr(ip, "display", lambda output: rendered.append(output.data))

    @timing.boundary("Finalization")
    def finalize():
        phase = timing.current()
        phase.callbacks.append(lambda: finalize_module._print_pipeline_summary(pipeline, result))
        return result

    assert finalize() is result
    operations, durations = rendered
    assert "Read and Write outcomes" in operations
    assert "wh_Bronze.dbo.&lt;orders&gt;" in operations and "<orders>" not in operations
    assert "Lakehouse_Silver.dbo.orders" in operations
    assert "125" in operations and "170" in operations and "Succeeded" in operations
    assert "Exclusive duration by stage" in durations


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
    assert finalize_module._operation_summary_rows(result, pipeline=pipeline)[1][-1] == "1m 20s"


def test_output_failure_leaves_finalized_result_unchanged(monkeypatch):
    """A closed output stream must not change a finalized Run or require replay."""
    from unittest.mock import Mock
    result = _result()
    before = deepcopy(result)
    pipeline = _pipeline(None)
    monkeypatch.setattr('builtins.print', Mock(side_effect=OSError('closed stream')))
    finalize_module._print_pipeline_summary(pipeline, result)
    assert result == before


def test_run_costs_separate_waits_concurrency_and_post_commit_work():
    """Clip setup, count simultaneous work once and include final publication."""
    def span(identity, parent, start, end, name):
        return dict(id=identity, parent_id=parent, start=start, end=end, name=name, action=None)
    timing = dict(clock="monotonic", start=0, duration_seconds=10, end_to_end_duration_seconds=12,
                  activities=[{"phases": [span(0, None, -4, 1, "Setup")]},
                              {"phases": [span(0, None, 3, 10, "WRITE"), span(1, 0, 4, 9, "Physical Write")]},
                              {"phases": [span(0, None, 7, 8, "READ")]},
                              {"phases": [span(0, None, 10, 16, "Lineage metadata")]}])
    assert finalize_module._run_costs(timing) == {
        "Setup": 1, "Time outside tracked FabricOps operations": 2, "Write orchestration": 2,
        "Physical Write": 4, "Concurrent work": 1, "Lineage metadata": 2}
    assert finalize_module._run_costs({"clock": "stored_audit_timestamps"}) == {}


def test_live_stage_display_is_replaceable_and_escapes_dataset(monkeypatch):
    """No polling or output accumulation, even for a failed sink."""
    ip = pytest.importorskip("IPython.display")
    timing = finalize_module.ExecutionTiming
    updates = []
    handle = SimpleNamespace(update=lambda message: updates.append(message.data))
    monkeypatch.setattr(timing, "notebook_display", lambda: True)
    monkeypatch.setattr(ip, "display", lambda message, **kwargs: handle)
    @timing.boundary("WRITE")
    def write(**kwargs):
        with timing("Physical Write", parent=timing.current(), action=True):
            raise ValueError("original error")
    with pytest.raises(ValueError, match="original error"):
        write(table_name="<orders>")
    assert len(updates) == 2
    assert "&lt;orders&gt;" in updates[0] and "Physical Write" in updates[0]
    assert "Failed" in updates[-1]


def test_custom_query_explains_missing_count_and_keeps_measured_zero():
    """Label custom queries while keeping an exact zero distinct from an unknown count."""
    pipeline = _pipeline(None)
    result = _result()
    source = result["operations"][0]
    pipeline.plan.evidence["_execution_reports"] = [
        {"operation_key": source["operation_key"], "name": "READ", "is_query": True, "duration_seconds": 12}]
    pipeline.plan.evidence["operations"][source["operation_key"]]["rows_read"] = None
    source["metrics"] = {"measurement_source": "skipped_to_avoid_extra_scan"}
    source.pop("rows_read")
    row = finalize_module._operation_summary_rows(result, pipeline=pipeline)[0]
    assert row[2:4] == ("Full (Custom Query)", "Skipped to avoid an extra scan")
    source["rows_read"] = 0
    assert finalize_module._operation_summary_rows(result, pipeline=pipeline)[0][3] == "0"
