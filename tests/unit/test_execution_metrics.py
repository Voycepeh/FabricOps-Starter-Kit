"""Execution metrics use commit evidence and existing aggregates, never counts."""
# ruff: noqa: D102, D103, D107
from contextlib import ExitStack
from importlib import import_module
import json
from types import SimpleNamespace
from tests.helpers import execution_plan_stub, execution_context_stub
PLAN = execution_plan_stub()
from unittest.mock import Mock, patch

import pytest

from fabricops_kit.io.shared import DeltaCommitMetrics
from fabricops_kit.pipeline.shared import ExecutionSummary
from tests.helpers import run_pipeline_operation


def _metadata_runtime(lines, *, latest_version=1, checkpoint_version=None, fail=False):
    """Emulate exact Hadoop path lookups without any directory enumeration."""
    reader = Mock()
    reader.readLine.side_effect = [*lines, None]
    fs = Mock()

    class Path:
        def __init__(self, value):
            self.value = value

        def getFileSystem(self, configuration):
            return fs

    def exists(path):
        if path.value.endswith("_last_checkpoint"):
            return checkpoint_version is not None
        return int(path.value.rsplit("/", 1)[-1].removesuffix(".json")) <= latest_version

    fs.exists.side_effect = OSError("metadata unavailable") if fail else exists
    jvm = Mock()
    jvm.org.apache.hadoop.fs.Path.side_effect = Path
    if checkpoint_version is None:
        jvm.java.io.BufferedReader.return_value = reader
    else:
        checkpoint_reader = Mock()
        checkpoint_reader.readLine.return_value = json.dumps({"version": checkpoint_version})
        jvm.java.io.BufferedReader.side_effect = [checkpoint_reader, reader]
    return SimpleNamespace(_jvm=jvm, _jsc=Mock(), fs=fs), reader


@pytest.mark.parametrize("rows", [0, 8, 9000000000])
def test_delta_metrics_read_exact_tagged_commit(rows):
    attempt = DeltaCommitMetrics()
    spark, reader = _metadata_runtime([json.dumps({"commitInfo": {
        "userMetadata": attempt.token, "operation": "WRITE",
        "operationMetrics": {"numOutputRows": str(rows)},
    }})])
    assert attempt.read(spark, "/table") == rows
    reader.close.assert_called_once()


@pytest.mark.parametrize("change", [
    {"userMetadata": "another-writer"}, {"operation": "MERGE"},
    {"operationMetrics": {}}, {"operationMetrics": {"numOutputRows": "-1"}},
    {"operationMetrics": {"numOutputRows": True}},
])
def test_unattributable_or_unsupported_delta_metrics_are_unavailable(change):
    attempt = DeltaCommitMetrics()
    info = {"userMetadata": attempt.token, "operation": "WRITE", "operationMetrics": {"numOutputRows": "8"}}
    spark, reader = _metadata_runtime([json.dumps({"commitInfo": {**info, **change}})])
    assert attempt.read(spark, "/table") is None
    reader.close.assert_called_once()


def test_delta_metrics_bound_metadata_io_and_ignore_lookup_errors():
    spark, reader = _metadata_runtime([], latest_version=1000000)
    assert DeltaCommitMetrics().read(spark, "/table") is None
    reader.readLine.assert_not_called()
    spark.fs.listStatusIterator.assert_not_called()
    assert spark.fs.exists.call_count <= 33
    spark, _ = _metadata_runtime([], fail=True)
    assert DeltaCommitMetrics().read(spark, "/table") is None


@pytest.mark.parametrize("mode,rows", [("overwrite", 8), ("append", 3), ("append", 0)])
def test_physical_writer_reports_committed_rows_without_counting(mode, rows):
    module = import_module("fabricops_kit.io.write_lakehouse_table")
    frame = SimpleNamespace(write=object(), sparkSession=SimpleNamespace(conf=Mock(get=Mock(side_effect=lambda key, default: default))))
    metrics = {}
    with patch.object(module, "resolve_configured_lakehouse_table", return_value=(None, "orders", "demo", "/table")), patch.object(module, "repartition_dataframe_for_write", return_value=frame), patch.object(module, "write_delta_path") as write, patch.object(DeltaCommitMetrics, "read", return_value=rows):
        result = module.write_lakehouse_table(frame, "orders", mode=mode, verbose=False, context={"_fabricops_write_metrics": metrics})
    assert result is None  # Live physical writer contract is unchanged.
    assert metrics["rows_committed"] == rows
    assert metrics["measurement_source"] == "delta_commit"
    assert write.call_args.kwargs["options"]["userMetadata"].startswith("fabricops-metrics:")
    if mode == "append":
        assert metrics["rows_inserted"] == rows


def test_failed_write_never_reads_or_reports_success_metrics():
    module = import_module("fabricops_kit.io.write_lakehouse_table")
    frame = SimpleNamespace(write=object())
    metrics = {}
    with patch.object(module, "resolve_configured_lakehouse_table", return_value=(None, "orders", None, "/table")), patch.object(module, "repartition_dataframe_for_write", return_value=frame), patch.object(module, "write_delta_path", side_effect=RuntimeError("failed commit")), patch.object(DeltaCommitMetrics, "read") as read:
        with pytest.raises(RuntimeError, match="failed commit"):
            module.write_lakehouse_table(frame, "orders", context={"_fabricops_write_metrics": metrics})
    assert metrics == {}
    read.assert_not_called()


def test_summary_duration_is_wall_clock_and_unknown_values_are_explicit(capsys):
    with patch("fabricops_kit.pipeline.shared.time.perf_counter", side_effect=[10, 98.554]):
        summary = ExecutionSummary("WRITE", verbose=True)
        assert summary.finish([("Rows committed", None), ("Rows inserted", 0)]) == 88.55
    output = capsys.readouterr().out
    assert "FabricOps WRITE Summary" in output
    assert "Rows committed  → Not captured" in output
    assert "Rows inserted   → 0" in output
    assert "Total duration  → 00:01:29" in output


@pytest.mark.parametrize("mode", ["overwrite", "append_all", "append_new_only", "scd1", "scd2"])
@pytest.mark.parametrize("profile_rows", [100, None, 0])
def test_write_summary_keeps_profile_total_separate_from_committed(mode, profile_rows, capsys, monkeypatch):
    module = import_module("fabricops_kit.pipeline.orchestrate_write")
    monkeypatch.setattr(module, "prepare_pipeline_execution", lambda *_args, **_kwargs: execution_context_stub({"target": None}))
    frame = SimpleNamespace(columns=["id", "value"])
    with ExitStack() as stack:
        for name in ("resolve_table_id", "check_schema", "evaluate_pipeline_source_drift", "check_dq"):
            stack.enter_context(patch.object(module, name, return_value="target" if name == "resolve_table_id" else {"status": "passed"}))
        stack.enter_context(patch.object(module, "check_sensitive_data", return_value={"dataframe": frame}))
        stack.enter_context(patch.object(module, "pipeline_write", return_value={"table_id": "target", "strategy": mode, "write_metrics": {"total_target_rows": 42, "rows_committed": 8 if mode in {"append_all", "append_new_only", "overwrite"} else None}}))
        stack.enter_context(patch.object(module, "schedule_table_profiling", return_value={"row_count": profile_rows}))
        result = run_pipeline_operation(module.orchestrate_write, frame, plan=PLAN, sources=[], store="Silver", schema="demo", table_name="orders", write_mode=mode)
    assert result["write_metrics"]["total_target_rows"] == (42 if profile_rows is None else profile_rows)
    assert result["write_metrics"]["input_rows"] is None
    assert result["write_metrics"]["input_columns"] == 2
    assert result["write_metrics"]["rows_committed"] == (8 if mode in {"append_all", "append_new_only", "overwrite"} else None)
    output = capsys.readouterr().out
    assert "FabricOps WRITE Summary" in output
    assert "Load status: Loaded" in output
    if mode == "scd1":
        assert "Rows updated: Not captured" in output
    if mode == "scd2":
        assert "Versions expired: Not captured" in output


@pytest.mark.parametrize(
    "publication_status,published,expected_label",
    [
        ("published", True, "Loaded"),
        ("already_applied", True, "Already loaded"),
        ("metadata_recovered", True, "Already loaded"),
        ("empty_incremental_scope", False, "Skipped — no new data"),
        ("no_unseen_hashes", False, "Skipped — no new data"),
    ],
)
def test_write_summary_uses_data_engineering_load_status(
    publication_status, published, expected_label, capsys, monkeypatch
):
    """Report user-facing load outcomes without exposing internal publication terms."""
    module = import_module("fabricops_kit.pipeline.orchestrate_write")
    monkeypatch.setattr(
        module, "prepare_pipeline_execution",
        lambda *_args, **_kwargs: execution_context_stub({"target": None}),
    )
    frame = SimpleNamespace(columns=["id"])
    write_result = {
        "table_id": "target",
        "strategy": "append_all",
        "published": published,
        "publication_status": publication_status,
        "write_metrics": {"rows_committed": 0},
    }
    with ExitStack() as stack:
        for name in ("resolve_table_id", "check_schema", "evaluate_pipeline_source_drift", "check_dq"):
            stack.enter_context(
                patch.object(
                    module, name,
                    return_value="target" if name == "resolve_table_id" else {"status": "passed"},
                )
            )
        stack.enter_context(
            patch.object(module, "check_sensitive_data", return_value={"dataframe": frame})
        )
        stack.enter_context(patch.object(module, "pipeline_write", return_value=write_result))
        stack.enter_context(
            patch.object(module, "schedule_table_profiling", return_value={"row_count": 0})
        )
        stack.enter_context(patch.object(module, "skip_table_profiling", return_value={"status": "skipped"}))
        run_pipeline_operation(
            module.orchestrate_write,
            frame,
            plan=PLAN,
            sources=[],
            store="Silver",
            schema="demo",
            table_name="orders",
            write_mode="append_all",
        )
    output = capsys.readouterr().out
    assert f"Load status: {expected_label}" in output
    assert "Publication" not in output
    assert "Published" not in output


@pytest.mark.parametrize("incremental,rows", [(False, 8), (True, 0), (True, None)])
@pytest.mark.parametrize("is_query", [False, True])
def test_read_summary_reuses_profile_only_for_full_scope(incremental, rows, is_query, capsys, monkeypatch):
    module = import_module("fabricops_kit.pipeline.orchestrate_read")
    monkeypatch.setattr(module, "resolve_table_id", lambda **kwargs: "source" if kwargs["store"] == "Gold" else "target")
    monkeypatch.setattr(module, "prepare_pipeline_execution", lambda *_args, **_kwargs: execution_context_stub({"source": None}))
    source = {"dataframe": SimpleNamespace(columns=["id"]), "table_id": "source", "is_query": is_query, "read_metrics": {"rows_read": rows if incremental else None}, "_reader_name": "read_warehouse_query"}
    with ExitStack() as stack:
        stack.enter_context(patch.object(module, "pipeline_read", return_value=source))
        for name in ("check_freshness", "check_schema", "check_dq"):
            stack.enter_context(patch.object(module, name, return_value={"status": "passed"}))
        profile = stack.enter_context(patch.object(module, "schedule_table_profiling", return_value={"row_count": 8}))
        result = run_pipeline_operation(module.orchestrate_read, plan=PLAN, store="Gold", schema="demo", table_name="orders", read_mode="incremental" if incremental else "full",
            **({"target_store": "Silver", "target_schema": "demo", "target_table_name": "orders_clean"} if incremental else {}))
    assert result["read_metrics"] == {
        "rows_read": None if is_query and not incremental else rows,
        "columns": 1,
        "measurement_source": ("skipped_to_avoid_extra_scan" if (is_query and not incremental) or rows is None
                               else None if incremental else "profile"),
    }
    output = capsys.readouterr().out
    assert "FabricOps READ Summary" in output
    assert ("Custom SQL: automatic table profiling skipped" in output) is is_query
    missing = result["read_metrics"]["rows_read"] is None
    assert ("Skipped to avoid an extra scan" in output) is missing
    assert profile.call_count == 1


@pytest.mark.parametrize("key", ["userMetadata", "USERMETADATA"])
def test_caller_commit_metadata_is_preserved_without_unattributable_lookup(key):
    module = import_module("fabricops_kit.io.write_lakehouse_table")
    frame = SimpleNamespace(write=object(), sparkSession=SimpleNamespace(
        conf=SimpleNamespace(get=lambda _key, default: default)))
    options = {key: "caller-provided"}
    metrics = {"rows_committed": None}
    with patch.object(module, "resolve_configured_lakehouse_table", return_value=(None, "orders", None, "/table")), patch.object(module, "repartition_dataframe_for_write", return_value=frame), patch.object(module, "write_delta_path") as write, patch.object(DeltaCommitMetrics, "read") as read:
        module.write_lakehouse_table(frame, "orders", options=options, verbose=False, context={"_fabricops_write_metrics": metrics})
    assert write.call_args.kwargs["options"] == options
    assert options == {key: "caller-provided"}
    assert metrics["rows_committed"] is None
    read.assert_not_called()


@pytest.mark.parametrize("configured", ["audit-run-123", ""])
def test_session_commit_metadata_disables_token_injection(configured):
    module = import_module("fabricops_kit.io.write_lakehouse_table")
    frame = SimpleNamespace(write=object(), sparkSession=SimpleNamespace(conf=Mock(get=Mock(return_value=configured))))
    metrics = {"rows_committed": None}
    with patch.object(module, "resolve_configured_lakehouse_table", return_value=(None, "orders", None, "/table")), patch.object(module, "repartition_dataframe_for_write", return_value=frame), patch.object(module, "write_delta_path") as write, patch.object(DeltaCommitMetrics, "read") as read:
        module.write_lakehouse_table(frame, "orders", verbose=False, context={"_fabricops_write_metrics": metrics})
    assert write.call_args.kwargs["options"] is None
    frame.sparkSession.conf.set.assert_not_called()
    read.assert_not_called()
    assert metrics["rows_committed"] is None


def test_unreadable_session_configuration_does_not_change_or_fail_write():
    module = import_module("fabricops_kit.io.write_lakehouse_table")
    frame = SimpleNamespace(write=object(), sparkSession=SimpleNamespace(conf=Mock(get=Mock(side_effect=RuntimeError("unavailable")))))
    with patch.object(module, "resolve_configured_lakehouse_table", return_value=(None, "orders", None, "/table")), patch.object(module, "repartition_dataframe_for_write", return_value=frame), patch.object(module, "write_delta_path") as write:
        module.write_lakehouse_table(frame, "orders", verbose=False, context={"_fabricops_write_metrics": {}})
    assert write.call_args.kwargs["options"] is None


@pytest.mark.parametrize("checkpoint,latest", [(None, 0), (None, 300), (1000000000, 1000000007)])
def test_exact_path_probes_find_latest_without_listing(checkpoint, latest):
    attempt = DeltaCommitMetrics()
    spark, reader = _metadata_runtime([json.dumps({"commitInfo": {
        "userMetadata": attempt.token, "operation": "WRITE",
        "operationMetrics": {"numOutputRows": "8"},
    }})], checkpoint_version=checkpoint, latest_version=latest)
    assert attempt.read(spark, "/table") == 8
    spark.fs.listStatusIterator.assert_not_called()
    spark.fs.listStatus.assert_not_called()
    assert spark.fs.exists.call_count <= 33  # checkpoint existence plus 32 probes
    assert spark.fs.open.call_args.args[0].value.endswith(f"/{latest:020d}.json")
    reader.close.assert_called_once()


def test_exact_publication_receipt_preserves_attributable_append_metrics():
    """The atomic batch receipt also identifies the native WRITE metric commit."""
    module = import_module('fabricops_kit.io.write_lakehouse_table')
    receipt = {'batch_id': 'batch', 'activity_id': 'activity', 'committed_at': '2026-10-20T00:00:00+00:00'}
    token = json.dumps(receipt, sort_keys=True)
    frame = SimpleNamespace(write=object(), sparkSession=SimpleNamespace(
        conf=SimpleNamespace(get=lambda _key, default: default)))
    metrics = {'rows_committed': None}
    options = {'userMetadata': token, 'txnAppId': 'batch', 'txnVersion': 0}
    context = {'_fabricops_publication_receipt': receipt, '_fabricops_write_metrics': metrics}
    with patch.object(module, 'resolve_configured_lakehouse_table', return_value=(None, 'orders', None, '/table')), patch.object(module, 'repartition_dataframe_for_write', return_value=frame), patch.object(module, 'write_delta_path') as write, patch.object(DeltaCommitMetrics, 'read', return_value=4):
        module.write_lakehouse_table(frame, 'orders', options=options, verbose=False, context=context)
    assert write.call_args.kwargs['options'] == options
    assert metrics['rows_committed'] == 4
    assert metrics['measurement_source'] == 'delta_commit'


def test_delta_merge_metrics_preserve_native_business_counts():
    attempt = DeltaCommitMetrics(token="exact-merge")
    spark, _reader = _metadata_runtime([json.dumps({"commitInfo": {
        "userMetadata": attempt.token,
        "operation": "MERGE",
        "operationMetrics": {
            "numSourceRows": "100",
            "numTargetRowsInserted": "15",
            "numTargetRowsUpdated": "70",
        },
    }})])
    assert attempt.read_metrics(spark, "/table", operation="MERGE") == {
        "numSourceRows": 100,
        "numTargetRowsInserted": 15,
        "numTargetRowsUpdated": 70,
    }


def test_checked_source_cache_is_lazy_and_owned(spark_session):
    from fabricops_kit.pipeline.shared import retain_checked_source

    plan = SimpleNamespace(evidence={})
    frame = spark_session.range(125).selectExpr("id", "rand() as value")
    context = {"execution_plan": plan}
    try:
        retain_checked_source(frame, context=context)
        retain_checked_source(frame, context=context)
        assert plan.evidence["source_observation_caches"] == [frame]
        assert frame.collect() == frame.collect()
    finally:
        frame.unpersist()
    other = spark_session.range(5).cache()
    try:
        retain_checked_source(other, context=context)
        assert plan.evidence["source_observation_caches"] == [frame]
    finally:
        other.unpersist()


@pytest.mark.parametrize(
    "store_kind,query,reader_name,rows",
    [
        ("lakehouse", None, "read_lakehouse_table", 11),
        ("warehouse", None, "read_warehouse_table", 12),
        ("warehouse", "SELECT id FROM demo.orders WHERE active = 1", "read_warehouse_query", 3),
    ],
)
def test_full_and_query_reads_leave_diagnostic_counts_unavailable(
    monkeypatch, store_kind, query, reader_name, rows
):
    module = import_module("fabricops_kit.pipeline.pipeline_read")
    frame = Mock(columns=["id"], is_cached=False)
    frame.count.return_value = rows
    identity = {
        "table_id": "source", "store_type": store_kind, "store": "Bronze",
        "schema": "demo", "table_name": "orders",
    }
    monkeypatch.setattr(module, "get_spark_session", lambda **_kwargs: object())
    monkeypatch.setattr(module, "resolve_physical_table_identity", lambda *_args, **_kwargs: identity)
    monkeypatch.setattr(module, "resolve_pipeline_data_contract", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(module, "observe_full_source", lambda *_args, **_kwargs: {"status": "skipped"})
    monkeypatch.setattr(module, reader_name, lambda *_args, **_kwargs: frame)

    observation, merge = Mock(return_value={"asset_type": "TABLE"}), Mock()
    monkeypatch.setattr(module, "table_catalogue_observation", observation)
    monkeypatch.setattr(module, "record_table_observation", merge)

    result = module.pipeline_read(
        store="Bronze", schema="demo", table_name="orders", query=query,
        context={"config": object(), "scope_workspace_id": "dev"}, verbose=False,
    )

    assert result["read_metrics"]["rows_read"] is None
    assert result["read_metrics"]["measurement_source"] is None
    assert observation.call_args.kwargs["dataframe"] is (frame if query is None else None)
    merge.assert_called_once()
    frame.count.assert_not_called()
    frame.persist.assert_not_called()


def test_incremental_read_never_reports_physical_source_observation_total(monkeypatch):
    module = import_module("fabricops_kit.pipeline.pipeline_read")
    batch = Mock(columns=["id", "modified_at"], is_cached=False)
    batch.count.return_value = 125
    identity = {
        "table_id": "source", "store_type": "warehouse", "store": "Bronze",
        "schema": "demo", "table_name": "orders",
    }
    monkeypatch.setattr(module, "get_spark_session", lambda **_kwargs: object())
    monkeypatch.setattr(module, "resolve_physical_table_identity", lambda *_args, **_kwargs: identity)
    monkeypatch.setattr(module, "resolve_pipeline_data_contract", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(module, "capture_source_observation", lambda **_kwargs: {"row_count": 10_000_000})
    monkeypatch.setattr(module, "resolve_incremental_source_scope", lambda **_kwargs: {
        "type": "watermark", "first_run": False, "has_data": True,
        "column": "modified_at", "after": "2026-11-01", "through": "2026-11-05",
    })
    monkeypatch.setattr(module, "read_warehouse_query", lambda *_args, **_kwargs: batch)
    monkeypatch.setattr(module, "observe_full_source", lambda *_args, **_kwargs: {"status": "skipped"})

    monkeypatch.setattr(module, "table_catalogue_observation", Mock(return_value={"asset_type": "TABLE"}))
    monkeypatch.setattr(module, "record_table_observation", Mock())

    result = module.pipeline_read(
        store="Bronze", schema="demo", table_name="orders",
        read_mode="incremental", read_parameters={"watermark_column": "modified_at"},
        target_table_id="target", context={"config": object(), "scope_workspace_id": "dev"},
        verbose=False,
    )

    assert result["read_metrics"]["rows_read"] is None
    batch.count.assert_not_called()
    assert result["read_metrics"]["rows_read"] != 10_000_000


@pytest.fixture(autouse=True)
def isolated_operation_journal(monkeypatch):
    """Stage unit tests isolate run storage; lifecycle tests exercise the real journal."""
    from contextlib import nullcontext
    from importlib import import_module
    from unittest.mock import Mock

    for name in ("orchestrate_read", "orchestrate_write"):
        monkeypatch.setattr(import_module(f"fabricops_kit.pipeline.{name}"), "PipelineOperation",
                            lambda _plan, _role, arguments: nullcontext(Mock(arguments=arguments)))


@pytest.mark.parametrize("verbose", [True, False])
def test_summary_groups_numeric_values_without_changing_fields(verbose, capsys):
    from decimal import Decimal

    fields = [("Rows loaded", 333298), ("Columns", 1234),
              ("Metric", Decimal("12345.670")), ("Change", -1234.5),
              ("Zero", 0), ("Missing", None), ("Target", "Table123456"),
              ("Flag", True)]
    with patch("fabricops_kit.pipeline.shared.time.perf_counter", side_effect=[0, 1]):
        summary = ExecutionSummary("WRITE", verbose=verbose)
        summary.details(fields)
        summary.finish(fields)
    output = capsys.readouterr().out
    for expected in ["333,298", "1,234", "12,345.670", "-1,234.5", "Not captured", "Table123456", "True"]:
        assert expected in output
    assert fields[0][1] == 333298
    assert "00:00:01" in output


def test_selected_input_bytes_are_bounded_metadata_without_spark_actions():
    """Use only selected file status receipts and stop on oversized selections."""
    from fabricops_kit.io.shared import measure_selected_file_bytes
    frame=Mock()
    frame._jdf.inputFiles.return_value=['one','two','one']
    stat=SimpleNamespace(isFile=lambda:True,getLen=lambda:12)
    fs=SimpleNamespace(getFileStatus=lambda path:stat)
    path=SimpleNamespace(getFileSystem=lambda config:fs)
    frame.sparkSession._jvm.org.apache.hadoop.fs.Path.return_value=path
    assert measure_selected_file_bytes(frame) == {}
    frame.sparkSession._jvm.org.apache.hadoop.fs.Path.assert_not_called()
    frame._jdf.inputFiles.return_value = ['one']
    assert measure_selected_file_bytes(frame)['read_bytes'] == 12
    frame.count.assert_not_called();frame.collect.assert_not_called()
    frame._jdf.inputFiles.return_value=list(range(1025))
    assert measure_selected_file_bytes(frame)=={}
    frame._jdf.inputFiles.side_effect=RuntimeError('unsupported reader')
    assert measure_selected_file_bytes(frame)=={}


def test_tagged_write_receipt_retains_bytes_without_second_commit_read():
    """Capture native byte metrics during the existing bounded receipt read."""
    from fabricops_kit.io.shared import DeltaCommitMetrics
    attempt=DeltaCommitMetrics('token')
    with patch.object(attempt,'read_metrics',return_value={'numOutputRows':4,'numOutputBytes':120}) as read:
        assert attempt.read(object(),'/target')==4
        assert attempt.native_metrics['numOutputBytes']==120
        assert read.call_count==1


@pytest.mark.spark
def test_lazy_read_preserves_parquet_projection(spark_session, tmp_path, monkeypatch):
    """The source stays unevaluated and the sink can request only one field."""
    module = import_module("fabricops_kit.pipeline.pipeline_read")
    path = str(tmp_path / "wide")
    spark_session.range(10).selectExpr("id", "repeat('x', 1024) as unused").write.parquet(path)
    frame = spark_session.read.parquet(path)
    identity = {"table_id": "source", "store_type": "lakehouse", "store": "Bronze",
                "schema": "demo", "table_name": "orders"}
    monkeypatch.setattr(module, "get_spark_session", lambda **kwargs: spark_session)
    monkeypatch.setattr(module, "resolve_physical_table_identity", lambda *args, **kwargs: identity)
    monkeypatch.setattr(module, "resolve_pipeline_data_contract", lambda *args, **kwargs: None)
    monkeypatch.setattr(module, "observe_full_source", lambda *args, **kwargs: {"status": "skipped"})
    monkeypatch.setattr(module, "read_lakehouse_table", lambda *args, **kwargs: frame)
    monkeypatch.setattr(module, "table_catalogue_observation", Mock(return_value={"asset_type": "TABLE"}))
    monkeypatch.setattr(module, "record_table_observation", Mock())
    sc = spark_session.sparkContext
    group = str(tmp_path)
    previous = sc.getLocalProperty("spark.jobGroup.id")
    sc.setLocalProperty("spark.jobGroup.id", group)
    try:
        result = module.pipeline_read(store="Bronze", schema="demo", table_name="orders",
            context={"config": object(), "scope_workspace_id": "dev"}, verbose=False)
        projected = result["dataframe"].select("id")
        assert not frame.is_cached
        assert not sc.statusTracker().getJobIdsForGroup(group)
        assert "ReadSchema: struct<id:bigint>" in projected._jdf.queryExecution().executedPlan().toString()
        assert sorted(row.id for row in projected.collect()) == list(range(10))
    finally:
        sc.setLocalProperty("spark.jobGroup.id", previous)
