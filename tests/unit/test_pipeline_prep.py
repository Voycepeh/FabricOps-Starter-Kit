"""Tests for governed pipeline read/write orchestration."""
# ruff: noqa: D103

from __future__ import annotations

from tests.helpers import call_with_spark

from importlib import import_module
from inspect import signature

import pytest

pytestmark = pytest.mark.unit

io_package = import_module("fabricops_kit.io")
io_shared = import_module("fabricops_kit.io.shared")
read_module = import_module("fabricops_kit.pipeline.pipeline_read")
freshness_module = import_module("fabricops_kit.pipeline.check_freshness")
shared_module = import_module("fabricops_kit.pipeline.shared")
write_module = import_module("fabricops_kit.pipeline.pipeline_write")
lakehouse_writer = import_module("fabricops_kit.io.write_lakehouse_table")
warehouse_writer = import_module("fabricops_kit.io.write_warehouse_table")


def _identity(table_id="warehouse:source:dbo:student_source", *, store_type="warehouse"):
    return {
        "table_id": table_id,
        "store_type": store_type,
        "store_kind": store_type,
        "store": "source" if ":source:" in table_id else "unified",
        "schema": "dbo",
        "table_name": table_id.rsplit(":", 1)[-1],
        "load_strategy": "overwrite",
        "load_strategy_parameters_json": {},
    }


def _audit():
    return {
        "_committed_at": "2026-08-22T00:00:00Z",
        "_committed_by": "engineer",
        "_activity_id": "activity",
        "_workspace_id": "workspace",
        "_notebook_id": "notebook",
        "_notebook_name": "02_pipeline",
    }


def _patch_read(monkeypatch, identity):
    context = {}
    monkeypatch.setattr(read_module, "resolve_fabric_context", lambda: ("config", "dev", context))
    monkeypatch.setattr(read_module, "resolve_catalogue_table_identity", lambda *_a, **_k: identity)
    monkeypatch.setattr(read_module, "resolve_pipeline_data_contract", lambda *_a, **_k: None)
    monkeypatch.setattr(read_module, "capture_source_observation", lambda **_k: "observation")
    return context


@pytest.mark.parametrize(
    ("store_type", "query", "reader_name"),
    [
        ("lakehouse", None, "read_lakehouse_table"),
        ("warehouse", None, "read_warehouse_table"),
        ("warehouse", "SELECT customer_id FROM dbo.orders", "read_warehouse_query"),
    ],
)
def test_pipeline_read_dispatches_source(monkeypatch, capsys, store_type, query, reader_name):
    identity = _identity(store_type=store_type)
    context = _patch_read(monkeypatch, identity)
    spark = object()
    calls = []
    for name in ("read_lakehouse_table", "read_warehouse_table", "read_warehouse_query"):
        monkeypatch.setattr(read_module, name, lambda *a, _name=name, **k: calls.append((_name, k)) or "frame")

    result = call_with_spark(spark, read_module.pipeline_read, table_id=identity["table_id"], query=query)

    assert result["table_id"] == identity["table_id"]
    assert [name for name, _kwargs in calls] == [reader_name]
    assert calls[0][1]["context"]["_spark_session"] is spark
    assert "_fabricops_active_profile_registration" not in context
    output = capsys.readouterr().out
    assert "FabricOps Read" in output
    assert (
        f"1. Source → Object: {store_type.title()} | Store: source | Schema: dbo | Table: student_source"
        in output
    )
    assert f"   Identity → {identity['table_id']}" in output
    assert "2. Data Contract → none" in output
    assert f"3. Physical read → {reader_name}" in output
    assert "4. Source Observation → skipped; no selected Data Contract" in output
    assert "checks, profiling, transformations, and writes remain explicit" in output


def test_pipeline_read_physical_lakehouse_bootstraps_before_catalogue(monkeypatch):
    context = {}
    identity = {
        "table_id": "lakehouse:Bronze:demo:orders",
        "store_type": "lakehouse",
        "store_kind": "lakehouse",
        "store": "Bronze",
        "schema": "demo",
        "table_name": "orders",
    }
    spark = object()
    calls = []
    monkeypatch.setattr(read_module, "resolve_fabric_context", lambda: ("config", "dev", context))
    monkeypatch.setattr(read_module, "resolve_physical_table_identity", lambda *_a, **_k: identity)
    monkeypatch.setattr(
        read_module,
        "resolve_catalogue_table_identity",
        lambda *_a, **_k: pytest.fail("first physical read must not require Catalogue"),
    )
    monkeypatch.setattr(read_module, "resolve_pipeline_data_contract", lambda *_a, **_k: None)
    monkeypatch.setattr(
        read_module,
        "read_lakehouse_table",
        lambda *a, **k: calls.append((a, k)) or "frame",
    )

    result = call_with_spark(spark, read_module.pipeline_read,
        store="Bronze",
        schema="demo",
        table_name="orders",
        verbose=False,
    )

    assert result["table_id"] == identity["table_id"]
    assert calls == [(("orders",), {
        "store": "Bronze",
        "schema": "demo",
        "context": {**context, "_pipeline_spark": spark, "_fabricops_suppress_io_log": True, "_spark_session": spark},
    })]


def test_freshness_baseline_skips_before_observation_or_catalogue(monkeypatch):
    monkeypatch.setattr(freshness_module, "resolve_fabric_context", lambda: ("config", "dev", {}))
    monkeypatch.setattr(freshness_module, "resolve_pipeline_data_contract", lambda *_a, **_k: None)
    monkeypatch.setattr(
        freshness_module,
        "get_current_freshness_evidence",
        lambda **_k: pytest.fail("baseline freshness must not require current-run evidence"),
    )
    monkeypatch.setattr(
        freshness_module,
        "resolve_catalogue_table_identity",
        lambda *_a, **_k: pytest.fail("baseline freshness must not require Catalogue"),
    )

    result = call_with_spark(object(), freshness_module.check_freshness, "source-id", verbose=False)

    assert result["status"] == "skipped"
    assert result["reason"] == "Explicit No Contract selected."




def test_pipeline_read_verbose_false_prints_nothing(monkeypatch, capsys):
    identity = _identity(store_type="lakehouse")
    _patch_read(monkeypatch, identity)
    monkeypatch.setattr(read_module, "read_lakehouse_table", lambda *a, **k: "frame")

    call_with_spark(object(), read_module.pipeline_read, table_id=identity["table_id"], verbose=False)

    assert capsys.readouterr().out == ""


def test_pipeline_read_captures_transient_observation_for_governed_source(monkeypatch):
    identity = _identity(store_type="lakehouse")
    _patch_read(monkeypatch, identity)
    monkeypatch.setattr(read_module, "resolve_pipeline_data_contract", lambda *_a, **_k: {"contract_id": "c"})
    monkeypatch.setattr(read_module, "read_lakehouse_table", lambda *a, **k: "frame")
    captured = []
    monkeypatch.setattr(read_module, "capture_source_observation", lambda **kwargs: captured.append(kwargs))
    call_with_spark(object(), read_module.pipeline_read, table_id=identity["table_id"], verbose=False)
    assert captured == [{"table_id": identity["table_id"], "dataframe": "frame",
                         "source_identity": identity, "context": {"_pipeline_spark": captured[0]["spark_session"]}, "spark_session": captured[0]["spark_session"]}]


@pytest.mark.parametrize("guardrail_type", ["schema", "freshness", "data_quality"])
def test_pipeline_read_does_not_require_source_drift(monkeypatch, guardrail_type):
    """A selected contract does not make Source Drift an implicit prerequisite."""
    identity = _identity(store_type="lakehouse")
    _patch_read(monkeypatch, identity)
    monkeypatch.setattr(
        read_module,
        "resolve_pipeline_data_contract",
        lambda *_a, **_k: {"guardrails": [{"guardrail_type": guardrail_type}]},
    )
    monkeypatch.setattr(read_module, "read_lakehouse_table", lambda *a, **k: "frame")
    monkeypatch.setattr(read_module, "capture_source_observation", lambda **_k: None)

    result = call_with_spark(object(), read_module.pipeline_read, table_id=identity["table_id"], verbose=False)

    assert result["dataframe"] == "frame"
    assert result["has_contract"] is True


def test_pipeline_read_rejects_identity_conflict():
    with pytest.raises(ValueError, match="Provide table_id or both store and table_name"):
        read_module.pipeline_read()
    with pytest.raises(ValueError, match="table_id cannot be combined"):
        read_module.pipeline_read(table_id="id", store="Bronze")


def test_resolve_physical_table_identity_preserves_configured_store_case(monkeypatch):
    calls = []

    class Store:
        workspace_id = "dev"
        kind = "lakehouse"
        schema_enabled = True
        schema = "demo"
        key = "Bronze"

    def get_store(_config, _env, store):
        calls.append(store)
        if store != "Bronze":
            raise ValueError("store key case changed before lookup")
        return Store()

    monkeypatch.setattr(shared_module, "get_store", get_store)
    monkeypatch.setattr(
        shared_module,
        "resolve_lakehouse_table_location",
        lambda _store, table_name, schema: (table_name, schema, "/table/path"),
    )

    identity = shared_module.resolve_physical_table_identity(
        object(),
        "dev",
        store="Bronze",
        schema="demo",
        table_name="orders",
    )

    assert calls == ["Bronze"]
    assert identity["store"] == "Bronze"


class BatchDouble:
    """Isolate routing tests from content identity and physical receipt reads."""

    applied = staticmethod(lambda **kwargs: False)

    def __init__(self, dataframe, **kwargs):
        """Retain routing arguments without reading a physical target."""
        self.finalization_recovery = False
        self.publication_snapshot = []
        self.input_rows = None
        self.snapshot_output_rows = None
        self.anti_first = False
        self.dataframe = dataframe
        self.audit = kwargs["audit"]
        self.receipt = {"batch_id": "batch", "activity_id": "activity", "committed_at": "2026-08-22T00:00:00Z"}
        self.already_applied = self.applied(**kwargs)

    def __enter__(self):
        """Return the isolated batch double."""
        return self

    def confirm(self):
        """Physical proof is exercised by persisted Delta regression tests."""

    def materialize_caller_snapshot(self, dataframe):
        """Keep non-Spark preparation tests focused on routing."""
        self.caller_snapshot = dataframe
        return dataframe

    def transfer_caller_snapshot(self):
        """Return the test double's prepared frame."""
        snapshot = self.caller_snapshot
        self.caller_snapshot = None
        return snapshot

    def __exit__(self, *_args):
        """Leave cleanup to the test fixture."""
        pass


def _patch_write(monkeypatch, *, store_type="lakehouse", strategy="append_all", context=None):
    from types import SimpleNamespace

    context = context if context is not None else {}
    spark = object()
    original_import = io_shared.import_module

    def import_session_module(name):
        if name == "pyspark.sql":
            return SimpleNamespace(SparkSession=SimpleNamespace(getActiveSession=lambda: spark))
        return original_import(name)

    monkeypatch.setattr(io_shared, "import_module", import_session_module)
    identity = _identity(f"{store_type}:unified:dbo:students", store_type=store_type)
    monkeypatch.setattr(write_module, "resolve_fabric_context", lambda: ("config", "dev", context))
    monkeypatch.setattr(
        write_module,
        "resolve_catalogue_table_identity",
        lambda _config, _env, table_id, **_k: {**identity, "table_id": table_id},
    )
    monkeypatch.setattr(write_module, "resolve_physical_table_identity", lambda *_a, **_k: identity)
    monkeypatch.setattr(
        write_module, "catalogue_authored_processing", lambda value: {"load_strategy": value["load_strategy"]}
    )
    monkeypatch.setattr(
        write_module, "validated_processing", lambda *_a, **_k: {"load_strategy": strategy}
    )
    monkeypatch.setattr(write_module, "resolve_target_audit_fields", lambda _context: _audit())
    monkeypatch.setattr(write_module, "incremental_publication_scopes", lambda **kwargs: {})
    monkeypatch.setattr(shared_module, "PublicationBatch", BatchDouble)
    monkeypatch.setattr(BatchDouble, "applied", staticmethod(lambda **kwargs: False))
    monkeypatch.setattr(shared_module, "stage_pipeline_write_observations", lambda value: [])
    monkeypatch.setattr(write_module, "add_target_audit_fields", lambda frame, _audit_values: frame)
    monkeypatch.setattr(write_module, "add_row_hash", lambda frame: frame)
    monkeypatch.setattr(write_module, "validate_target_row_hash", lambda *a, **kw: None)
    monkeypatch.setattr(
        write_module,
        "writer_scheduled_refresh",
        lambda **_kwargs: {"status": "not_configured", "schedules": []},
    )
    monkeypatch.setattr(write_module, "_persist_target_processing", lambda **_kwargs: None)
    monkeypatch.setattr(io_package, "read_lakehouse_table", lambda *_a, **_kw: None)
    monkeypatch.setattr(io_package, "read_warehouse_query", lambda *_a, **_kw: None)
    return identity, context


def test_lakehouse_incremental_bootstrap_probe_uses_quiet_io_context(monkeypatch):
    """Existing Lakehouse target checks must use a locally defined IO context."""
    identity = _identity("lakehouse:unified:demo:inventory_movements_incremental", store_type="lakehouse")
    identity.update({"store": "Silver", "schema": "demo"})
    calls = []

    class Frame:
        def limit(self, count):
            assert count == 1
            return self

        def count(self):
            return 1

    def read_table(table_name, **kwargs):
        calls.append((table_name, kwargs))
        return Frame()

    monkeypatch.setattr(io_package, "read_lakehouse_table", read_table)

    assert write_module._target_has_rows(
        identity=identity,
        context={"workspace_id": "Development"},
        spark_session="spark",
    ) is True
    assert calls == [(
        "inventory_movements_incremental",
        {
            "store": "Silver",
            "schema": "demo",
            "context": {
                "_spark_session": "spark",
                "workspace_id": "Development",
                "_fabricops_suppress_io_log": True,
            },
        },
    )]


def test_warehouse_first_write_treats_missing_target_as_not_applied(monkeypatch):
    """Missing Warehouse targets must not be queried before their first publication."""
    identity = _identity("warehouse:unified:demo:customer_summary", store_type="warehouse")
    identity["store"] = "Gold"
    identity["schema"] = "demo"
    identity["table_name"] = "customer_summary"
    queries = []

    class Frame:
        def collect(self):
            return [{"fabricops_target_exists": 0}]

    def read_query(query, **kwargs):
        queries.append((query, kwargs))
        return Frame()

    monkeypatch.setattr(io_package, "read_warehouse_query", read_query)

    result = write_module._target_has_rows(
        identity=identity, context={}, spark_session="spark",
    )

    assert result is False
    assert len(queries) == 1
    assert "INFORMATION_SCHEMA.TABLES" in queries[0][0]
    assert "demo" in queries[0][0]
    assert "customer_summary" in queries[0][0]
    assert queries[0][1]["store"] == "Gold"
    assert queries[0][1]["context"]["_spark_session"] == "spark"


@pytest.mark.parametrize(
    ("store_type", "strategy", "writer"),
    [
        ("lakehouse", "append_all", "lakehouse"),
        ("lakehouse", "overwrite", "lakehouse"),
        ("warehouse", "append_all", "warehouse"),
        ("warehouse", "overwrite", "warehouse"),
    ],
)
def test_pipeline_write_resolves_identity_dispatches_and_commits_after_success(
    monkeypatch, capsys, store_type, strategy, writer
):
    identity, context = _patch_write(monkeypatch, store_type=store_type, strategy=strategy)
    spark = object()
    persisted = []
    monkeypatch.setattr(write_module, "_persist_target_processing", lambda **kwargs: persisted.append(kwargs))
    events = []
    monkeypatch.setattr(io_package, "write_lakehouse_table", lambda *a, **k: events.append("lakehouse"))
    monkeypatch.setattr(io_package, "write_warehouse_table", lambda *a, **k: events.append("warehouse"))
    monkeypatch.setattr(
        shared_module, "commit_pipeline_write_success", lambda value: events.append(("metadata", value))
    )
    result = call_with_spark(spark, write_module.pipeline_write,
        object(),
        store="Silver",
        schema="dbo",
        table_name="students",
        source_table_ids=["source-a", "source-b"],

    )

    assert result["table_id"] == identity["table_id"]
    assert result["strategy"] == strategy
    assert result["write_metrics"]["rows_committed"] is None
    assert persisted[0]["spark_session"] is spark
    assert persisted[0]["scheduled_refresh"] == {"status": "not_configured", "schedules": []}
    assert events[0] == writer
    assert events[1][0] == "metadata"
    assert events[1][1]["source_table_ids"] == ["source-a", "source-b"]
    assert "_fabricops_active_profile_registration" not in context
    assert "store_type" not in signature(write_module.pipeline_write).parameters
    output = capsys.readouterr().out
    assert "FabricOps Write" in output
    assert (
        f"1. Target → Object: {store_type.title()} | Store: unified | Schema: dbo | Table: students"
        in output
    )
    assert f"   Identity → {identity['table_id']}" in output
    assert f"2. Processing → {strategy.upper()} from Engineering pipeline parameters" in output
    assert "3. Scope → full dataset" in output
    assert "4. Audit → runtime audit fields applied" in output
    assert f"5. Physical publication → write_{store_type}_table" in output
    assert "6. Catalogue → load strategy and Scheduled Refresh persisted" in output
    assert "7. Success metadata → publication receipt and accepted Source Observation state committed" in output


def test_pipeline_write_does_not_run_source_drift(monkeypatch):
    """Source Drift remains an explicit notebook check."""
    _patch_write(monkeypatch)
    monkeypatch.setattr(io_package, "write_lakehouse_table", lambda *args, **kwargs: None)
    monkeypatch.setattr(shared_module, "commit_pipeline_write_success", lambda value: None)

    call_with_spark(object(), write_module.pipeline_write, object(), table_id="target", source_table_ids=["source"])

    assert not hasattr(write_module, "check_source_drift_for_target")
    assert not hasattr(write_module, "check_source_drift")


def test_pipeline_write_rejects_incremental_whole_table_overwrite(monkeypatch):
    """A partial incremental source cannot destructively replace a whole target."""
    _patch_write(monkeypatch, strategy="overwrite")
    monkeypatch.setattr(
        write_module,
        "incremental_publication_scopes",
        lambda **kwargs: {"source-a": {"first_run": False}},
    )
    monkeypatch.setattr(
        io_package,
        "write_lakehouse_table",
        lambda *args, **kwargs: pytest.fail("unsafe write must be rejected before publication"),
    )

    with pytest.raises(ValueError, match="whole-table overwrite"):
        call_with_spark(object(), write_module.pipeline_write,
            object(), table_id="target", source_table_ids=["source-a"]
        )


@pytest.mark.parametrize("target_has_rows", [False, True])
def test_incremental_append_bootstrap_requires_new_or_empty_target(
    monkeypatch, target_has_rows
):
    """Append bootstrap fails safely when an existing target already has data."""
    _patch_write(monkeypatch, strategy="append_all")
    monkeypatch.setattr(
        write_module,
        "incremental_publication_scopes",
        lambda **kwargs: {"source-a": {"first_run": True, "type": "full"}},
    )
    monkeypatch.setattr(write_module, "_target_has_rows", lambda **kwargs: target_has_rows)
    writes = []
    monkeypatch.setattr(
        io_package, "write_lakehouse_table", lambda *args, **kwargs: writes.append(kwargs)
    )
    monkeypatch.setattr(shared_module, "commit_pipeline_write_success", lambda value: None)

    if target_has_rows:
        with pytest.raises(ValueError, match="requires a new or empty target"):
            call_with_spark(object(), write_module.pipeline_write,
                object(), table_id="target", source_table_ids=["source-a"]
            )
        assert writes == []
    else:
        call_with_spark(object(), write_module.pipeline_write,
            object(), table_id="target", source_table_ids=["source-a"], verbose=False
        )
        assert len(writes) == 1


@pytest.mark.parametrize("strategy", ["scd1", "scd2"])
def test_incremental_merge_bootstrap_uses_idempotent_processing(
    monkeypatch, spark_session, strategy
):
    """SCD bootstrap relies on the existing idempotent keyed merge semantics."""
    _patch_write(monkeypatch, strategy=strategy)
    processing = {"load_strategy": strategy, "key_columns": ["id"]}
    if strategy == "scd2":
        processing["effective_column"] = "effective_at"
    monkeypatch.setattr(
        write_module, "validated_processing", lambda *_args, **_kwargs: processing
    )
    monkeypatch.setattr(
        write_module,
        "incremental_publication_scopes",
        lambda **kwargs: {"source-a": {"first_run": True, "type": "full"}},
    )
    monkeypatch.setattr(
        write_module,
        "_target_has_rows",
        lambda **kwargs: pytest.fail("SCD bootstrap must use its keyed merge, not append safety"),
    )
    governed = []
    monkeypatch.setattr(
        shared_module,
        "execute_lakehouse_processing",
        lambda *args, **kwargs: governed.append(kwargs),
    )
    monkeypatch.setattr(shared_module, "commit_pipeline_write_success", lambda value: None)

    frame = spark_session.createDataFrame(
        [(1, "2026-09-19")], "id long, effective_at string"
    )

    write_module.pipeline_write(
        frame, table_id="target", source_table_ids=["source-a"], verbose=False
    )

    assert governed[0]["processing"] is processing


def test_pipeline_write_persists_resolved_target_processing(monkeypatch, spark_session):
    """Persist the resolved processing definition after the physical target succeeds."""
    identity, _context = _patch_write(monkeypatch, strategy="scd1")
    processing = {"load_strategy": "scd1", "key_columns": ["id"]}
    persisted = []
    monkeypatch.setattr(write_module, "validated_processing", lambda *_a, **_k: processing)
    monkeypatch.setattr(io_package, "write_lakehouse_table", lambda *a, **k: None)
    monkeypatch.setattr(shared_module, "execute_lakehouse_processing", lambda *a, **k: None)
    monkeypatch.setattr(shared_module, "commit_pipeline_write_success", lambda value: None)
    monkeypatch.setattr(write_module, "_persist_target_processing", lambda **kwargs: persisted.append(kwargs))
    dataframe = spark_session.createDataFrame([(1,)], ["id"])
    published = dataframe.withColumnRenamed("id", "persisted_id")
    monkeypatch.setattr(io_package, "read_lakehouse_table", lambda *_a, **_kw: published)

    write_module.pipeline_write(
        dataframe,
        table_id=identity["table_id"],
        source_table_ids=["source-a"],
    )

    assert persisted[0]["identity"] == identity
    assert persisted[0]["processing"] is processing
    assert persisted[0]["dataframe"] is published


@pytest.mark.parametrize("conflict", [None, "python", "jvm", "structured"])
def test_target_processing_catalogue_row_contains_strategy_and_parameters(monkeypatch, conflict):
    """Write only governed processing fields into the target's table-level Catalogue row."""
    import json
    import sys
    import types

    monkeypatch.setattr("fabricops_kit.pipeline.shared.validate_metadata_merge", lambda *a, **kw: None)
    rows = []
    attempts = []
    targets = []
    partitions = []
    monkeypatch.setattr("fabricops_kit.io.shared.sleep", lambda _: None)

    class FabricConflict(Exception):
        def getErrorClass(self):  # noqa: N802
            return "DELTA_CONCURRENT_APPEND.WITHOUT_HINT"

    error = type("ConcurrentAppendException", (Exception,), {})()
    if conflict == "jvm":
        error = Exception()
        error.java_exception = types.SimpleNamespace(
            getClass=lambda: types.SimpleNamespace(getSimpleName=lambda: "ConcurrentAppendException")
        )
    elif conflict == "structured":
        error = FabricConflict()

    class Source:
        def coalesce(self, count):
            partitions.append(count)
            return self

        def alias(self, _name):
            return self

    class Spark:
        def createDataFrame(self, values, *, schema):
            rows.extend(values)
            assert "columns_json" in schema.fieldNames()
            return Source()

    class DataFrame:
        sparkSession = Spark()

    class Merge:
        def alias(self, _name):
            return self

        def merge(self, *_args):
            return self

        def whenMatchedUpdate(self, **_kwargs):
            return self

        def whenNotMatchedInsert(self, *, values):
            return self

        def execute(self):
            attempts.append(self)
            if conflict and len(attempts) == 1:
                raise error
            return None

    def for_path(*_args):
        target = Merge()
        targets.append(target)
        return target

    tables_module = types.ModuleType("delta.tables")
    tables_module.DeltaTable = type("DeltaTable", (), {"forPath": staticmethod(for_path)})
    monkeypatch.setitem(sys.modules, "delta", types.ModuleType("delta"))
    monkeypatch.setitem(sys.modules, "delta.tables", tables_module)
    metadata_audit = {
        "_committed_by": "engineer",
        "_committed_at": "2026-08-22T00:00:00Z",
        "_workspace_id": "workspace",
        "_workspace_name": "Workspace",
        "_notebook_id": "notebook",
        "_notebook_name": "02_pipeline",
        "_metadata_lakehouse_name": "Metadata",
        "_activity_id": "activity",
    }
    monkeypatch.setattr(
        write_module,
        "build_runtime_audit_fields",
        lambda **_kwargs: metadata_audit,
    )
    monkeypatch.setattr(shared_module, "resolve_asset_workspace_name", lambda *args, **kwargs: "Physical Workspace")
    monkeypatch.setattr(shared_module, "get_store", lambda *args, **kwargs: types.SimpleNamespace(
        workspace_id="physical", item_id="physical-item"))
    monkeypatch.setattr(shared_module, "metadata_table_physical_schema", lambda *_args: None)
    monkeypatch.setattr(
        shared_module, "resolve_configured_lakehouse_table", lambda *_a, **_k: (None, None, None, "/metadata/catalogue")
    )

    write_module._persist_target_processing(
        identity=_identity("lakehouse:unified:dbo:students", store_type="lakehouse"),
        processing={
            "load_strategy": "scd2",
            "key_columns": ["id"],
            "effective_column": "effective_at",
            "watermark_column": "updated_at",
            "source": "data_contract",
            "contract_id": "contract-id",
        },
        scheduled_refresh={"status": "not_configured", "schedules": []},
        audit=_audit(),
        config={},
        active_workspace_id="dev",
        dataframe=DataFrame(),
        context={"workspace_name": "Workspace"},
    )

    assert rows[0]["asset_type"] == "TABLE" and rows[0]["asset_workspace_id"] == "physical"
    assert rows[0]["load_strategy"] == "scd2"
    assert rows[0]["_workspace_name"] == "Workspace"
    assert rows[0]["_metadata_lakehouse_name"] == "Metadata"
    assert json.loads(rows[0]["load_strategy_parameters_json"]) == {
        "effective_column": "effective_at",
        "key_columns": ["id"],
        "watermark_column": "updated_at",
        "tracked_columns": None,
    }

    assert len(attempts) == (2 if conflict else 1)
    assert len(targets) == len(attempts)
    assert len(rows) == 1
    assert partitions == [1]


@pytest.mark.parametrize(
    ("store_type", "expected_path"),
    [
        ("lakehouse", "execute_lakehouse_processing"),
        ("warehouse", "execute_warehouse_processing"),
    ],
)
def test_pipeline_write_reports_governed_scd_route(monkeypatch, capsys, store_type, expected_path):
    identity, _ = _patch_write(monkeypatch, store_type=store_type, strategy="scd1")
    processing = {"load_strategy": "scd1", "key_columns": ["id"]}
    monkeypatch.setattr(write_module, "validated_processing", lambda *_a, **_k: processing)
    monkeypatch.setattr(shared_module, "execute_lakehouse_processing", lambda *a, **k: None)
    monkeypatch.setattr(io_shared, "execute_warehouse_processing", lambda *a, **k: None)
    monkeypatch.setattr(shared_module, "commit_pipeline_write_success", lambda value: None)

    write_module.pipeline_write(object(), table_id=identity["table_id"], source_table_ids=["source-a"])

    output = capsys.readouterr().out
    assert "2. Processing → SCD1 from Engineering pipeline parameters" in output
    assert f"5. Physical publication → {expected_path}" in output


def test_pipeline_write_verbose_false_suppresses_output_and_low_level_lakehouse_verbose(monkeypatch, capsys):
    identity, _ = _patch_write(monkeypatch)
    writer_kwargs = []
    monkeypatch.setattr(io_package, "write_lakehouse_table", lambda *a, **k: writer_kwargs.append(k))
    monkeypatch.setattr(shared_module, "commit_pipeline_write_success", lambda value: None)

    write_module.pipeline_write(object(), table_id=identity["table_id"], source_table_ids=["source-a"], verbose=False)

    assert capsys.readouterr().out == ""
    assert writer_kwargs[0]["verbose"] is False


def test_pipeline_write_table_id_form_and_conflicting_forms(monkeypatch):
    identity, _ = _patch_write(monkeypatch)
    monkeypatch.setattr(io_package, "write_lakehouse_table", lambda *a, **k: None)
    monkeypatch.setattr(shared_module, "commit_pipeline_write_success", lambda value: None)
    result = write_module.pipeline_write(object(), table_id=identity["table_id"], source_table_ids=["source-a"])
    assert result["table_id"] == identity["table_id"]
    with pytest.raises(ValueError, match="table_id cannot be combined"):
        write_module.pipeline_write(object(), table_id="id", store="Silver")


@pytest.mark.parametrize("strategy", ["scd1", "scd2"])
def test_pipeline_write_routes_scd_to_governed_processing(monkeypatch, spark_session, strategy):
    identity, _ = _patch_write(monkeypatch, strategy=strategy)
    processing = {"load_strategy": strategy, "key_columns": ["id"]}
    if strategy == "scd2":
        processing["effective_column"] = "effective_at"
    monkeypatch.setattr(write_module, "validated_processing", lambda *_a, **_k: processing)
    physical = []
    governed = []
    monkeypatch.setattr(io_package, "write_lakehouse_table", lambda *a, **k: physical.append(1))
    monkeypatch.setattr(shared_module, "execute_lakehouse_processing", lambda *a, **k: governed.append(k))
    monkeypatch.setattr(shared_module, "commit_pipeline_write_success", lambda value: None)
    frame = spark_session.createDataFrame([(1, "2026-01-01")], ["id", "effective_at"])

    write_module.pipeline_write(frame, table_id=identity["table_id"], source_table_ids=["source-a"])

    assert not physical
    assert governed[0]["processing"] is processing


def test_pipeline_write_failure_does_not_commit_or_establish_profile(monkeypatch):
    _identity_value, context = _patch_write(monkeypatch)
    commits = []
    monkeypatch.setattr(
        io_package, "write_lakehouse_table", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("failed"))
    )
    monkeypatch.setattr(shared_module, "commit_pipeline_write_success", lambda value: commits.append(value))
    with pytest.raises(RuntimeError, match="failed"):
        write_module.pipeline_write(object(), table_id="id", source_table_ids=["source-a"])
    assert commits == []
    assert "_fabricops_active_profile_registration" not in context


@pytest.mark.parametrize("strategy", ["append_all", "overwrite", "scd1", "scd2"])
def test_pipeline_write_retry_uses_exact_batch_proof_and_replays_metadata(
    monkeypatch, spark_session, strategy
):
    """All verified exact retries skip mutation and finalize metadata safely."""
    identity, context = _patch_write(monkeypatch, strategy=strategy)
    processing = {"load_strategy": strategy}
    if strategy in {"scd1", "scd2"}:
        processing["key_columns"] = ["id"]
    if strategy == "scd2":
        processing["effective_column"] = "effective_at"
    monkeypatch.setattr(
        write_module, "validated_processing", lambda *_args, **_kwargs: processing
    )
    marker = {"present": False}
    physical = []
    finalizations = []
    catalogue = []
    monkeypatch.setattr(
        BatchDouble, "applied", staticmethod(lambda **_kwargs: marker["present"])
    )

    def publish(*_args, **_kwargs):
        physical.append(strategy)
        marker["present"] = True
        if strategy in {"append_all", "overwrite"}:
            _kwargs["context"]["_fabricops_write_metrics"].update(rows_committed=8, measurement_source="delta_commit")

    monkeypatch.setattr(io_package, "write_lakehouse_table", publish)
    monkeypatch.setattr(shared_module, "execute_lakehouse_processing", publish)
    monkeypatch.setattr(
        write_module, "_persist_target_processing", lambda **_kwargs: catalogue.append(strategy)
    )

    def finalize(_value):
        finalizations.append(strategy)
        if len(finalizations) == 1:
            raise RuntimeError("injected metadata failure")

    monkeypatch.setattr(shared_module, "commit_pipeline_write_success", finalize)
    frame = spark_session.createDataFrame([(1, "2026-01-01")], ["id", "effective_at"])

    with pytest.raises(RuntimeError, match="injected metadata failure"):
        write_module.pipeline_write(
            frame, table_id=identity["table_id"], source_table_ids=["source-a"], verbose=False
        )
    write_module.pipeline_write(
        frame, table_id=identity["table_id"], source_table_ids=["source-a"], verbose=False
    )
    retried = write_module.pipeline_write(
        frame, table_id=identity["table_id"], source_table_ids=["source-a"], verbose=False
    )
    assert retried["write_metrics"]["rows_committed"] == 0

    expected_merges = 1
    assert physical == [strategy] * expected_merges
    assert catalogue == [strategy, strategy, strategy]
    assert finalizations == [strategy, strategy, strategy]
    assert "_fabricops_active_profile_registration" not in context


@pytest.mark.parametrize("strategy", ["append_all", "overwrite", "scd1", "scd2"])
def test_no_marker_publication_can_be_safely_reevaluated(monkeypatch, spark_session, strategy):
    """Empty or no-op publications may repeat because they have no duplicate side effect."""
    identity, _context = _patch_write(monkeypatch, strategy=strategy)
    processing = {"load_strategy": strategy}
    if strategy in {"scd1", "scd2"}:
        processing["key_columns"] = ["id"]
    if strategy == "scd2":
        processing["effective_column"] = "effective_at"
    monkeypatch.setattr(
        write_module, "validated_processing", lambda *_args, **_kwargs: processing
    )
    monkeypatch.setattr(BatchDouble, "applied", staticmethod(lambda **_kwargs: False))
    physical = []
    monkeypatch.setattr(
        io_package, "write_lakehouse_table", lambda *_args, **_kwargs: physical.append(strategy)
    )
    monkeypatch.setattr(
        shared_module, "execute_lakehouse_processing", lambda *_args, **_kwargs: physical.append(strategy)
    )
    monkeypatch.setattr(shared_module, "commit_pipeline_write_success", lambda _value: None)
    frame = spark_session.createDataFrame([], "id long, effective_at string")

    write_module.pipeline_write(
        frame, table_id=identity["table_id"], source_table_ids=["source-a"], verbose=False
    )
    write_module.pipeline_write(
        frame, table_id=identity["table_id"], source_table_ids=["source-a"], verbose=False
    )

    assert physical == [strategy, strategy]


def test_failed_physical_publication_does_not_finalize_metadata(monkeypatch):
    _patch_write(monkeypatch, strategy="append_all")
    finalizations = []
    monkeypatch.setattr(
        io_package,
        "write_lakehouse_table",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("physical failure")),
    )
    monkeypatch.setattr(
        shared_module, "commit_pipeline_write_success", lambda value: finalizations.append(value)
    )

    with pytest.raises(RuntimeError, match="physical failure"):
        write_module.pipeline_write(object(), table_id="target", source_table_ids=["source-a"])

    assert finalizations == []

def test_pipeline_write_requires_explicit_sources(monkeypatch):
    _patch_write(monkeypatch)
    with pytest.raises(ValueError, match="source_table_ids must identify"):
        write_module.pipeline_write(object(), table_id="id")


def test_two_targets_commit_only_their_exact_source_subsets(monkeypatch):
    _identity_value, _context = _patch_write(monkeypatch)
    commits = []
    writes = []
    monkeypatch.setattr(
        BatchDouble,
        "applied",
        staticmethod(lambda **kwargs: kwargs["identity"]["table_id"] == "target-1"),
    )
    monkeypatch.setattr(io_package, "write_lakehouse_table", lambda *a, **k: writes.append(a))
    monkeypatch.setattr(shared_module, "commit_pipeline_write_success", lambda value: commits.append(value))

    write_module.pipeline_write(object(), table_id="target-1", source_table_ids=["source-a", "source-b"])
    write_module.pipeline_write(object(), table_id="target-2", source_table_ids=["source-b"])

    assert [value["source_table_ids"] for value in commits] == [["source-a", "source-b"], ["source-b"]]
    assert [value["target_table_id"] for value in commits] == ["target-1", "target-2"]
    assert len(writes) == 1


def test_repeated_writes_do_not_inherit_prior_sources(monkeypatch):
    _identity_value, _context = _patch_write(monkeypatch)
    commits = []
    monkeypatch.setattr(io_package, "write_lakehouse_table", lambda *a, **k: None)
    monkeypatch.setattr(shared_module, "commit_pipeline_write_success", lambda value: commits.append(value))

    write_module.pipeline_write(object(), table_id="target-1", source_table_ids=["source-a"])
    write_module.pipeline_write(object(), table_id="target-1", source_table_ids=["source-c"])

    assert [value["source_table_ids"] for value in commits] == [["source-a"], ["source-c"]]


def test_foundational_writers_exclude_governed_parameters():
    governed = {"load_strategy", "load_strategy_parameters", "processing_scope", "success_context"}
    assert governed.isdisjoint(signature(lakehouse_writer.write_lakehouse_table).parameters)
    assert governed.isdisjoint(signature(warehouse_writer.write_warehouse_table).parameters)
    assert not hasattr(lakehouse_writer, "commit_pipeline_write_success")
    assert not hasattr(warehouse_writer, "commit_pipeline_write_success")


def test_pipeline_write_does_not_own_visible_checks():
    for name in (
        "check_schema",
        "check_dq",
        "check_sensitive_data",
        "check_source_drift_for_target",
        "profile_table",
    ):
        assert not hasattr(write_module, name)


@pytest.mark.parametrize("verbose", [True, False])
def test_orchestration_failure_reports_root_cause_and_preserves_chain(capsys, verbose):
    """Read and Write stage failures should expose the true error without losing the cause."""
    def fail():
        try:
            raise NameError("name 'io_context' is not defined")
        except NameError as exc:
            raise ValueError("nested failure") from exc

    for operation in ("READ", "WRITE"):
        with pytest.raises(RuntimeError, match="Root cause: NameError: name 'io_context' is not defined") as error:
            shared_module.run_orchestration_stage(
                operation=operation,
                name="inventory_movements_incremental",
                index=1,
                total=5,
                stage="Read" if operation == "READ" else "Write",
                function=fail,
                verbose=verbose,
            )
        assert isinstance(error.value.__cause__, ValueError)
        assert isinstance(error.value.__cause__.__cause__, NameError)
        assert "in fail" in str(error.value)
    output = capsys.readouterr().out
    if verbose:
        assert output.count("Root cause → NameError") == 2
        assert "Later stages did not run" in output
    else:
        assert output == ""


def test_orchestration_success_stage_record_keeps_status_and_precise_duration(capsys, monkeypatch):
    clock = iter([10.0, 10.000004])
    monkeypatch.setattr(shared_module.time, "perf_counter", lambda: next(clock))
    result, record = shared_module.run_orchestration_stage(
        operation="READ",
        name="orders",
        index=1,
        total=5,
        stage="Read",
        function=lambda: {"status": "skipped"},
        verbose=False,
    )
    assert result == {"status": "skipped"}
    assert record["stage"] == "Read"
    assert record["status"] == "skipped"
    assert record["duration_seconds"] == pytest.approx(0.000004)
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("strategy", ["scd1", "scd2"])
def test_scd_reconciles_new_batch_even_when_activity_already_exists(monkeypatch, spark_session, strategy):
    """A reused interactive notebook activity cannot bypass keyed SCD change detection."""
    _patch_write(monkeypatch, strategy=strategy)
    processing = {"load_strategy": strategy, "key_columns": ["id"]}
    if strategy == "scd2":
        processing["effective_column"] = "effective_at"
    monkeypatch.setattr(
        write_module, "validated_processing", lambda *_args, **_kwargs: processing
    )
    monkeypatch.setattr(BatchDouble, "applied", staticmethod(lambda **_kwargs: False))
    monkeypatch.setattr(write_module, "_persist_target_processing", lambda **_kwargs: None)
    monkeypatch.setattr(shared_module, "commit_pipeline_write_success", lambda _value: None)
    events = []
    monkeypatch.setattr(
        shared_module, "execute_lakehouse_processing",
        lambda *_args, **kwargs: events.append(kwargs["processing"]["load_strategy"]),
    )

    class Frame:
        def __init__(self):
            self.schema = {"effective_at": type("Field", (), {"dataType": "timestamp"})()}

        def withColumn(self, *_args):
            return self

    result = write_module.pipeline_write(
        Frame(), table_id="target", source_table_ids=["source"], verbose=False
    )
    assert result["table_id"] == "target"
    assert result["write_metrics"]["rows_committed"] is None
    assert events == [strategy]


@pytest.mark.parametrize("strategy", ["append_all", "overwrite"])
def test_non_scd_retry_skips_verified_exact_batch(monkeypatch, strategy):
    """Non-keyed writes must retain their duplicate-publication protection."""
    _patch_write(monkeypatch, strategy=strategy)
    monkeypatch.setattr(BatchDouble, "applied", staticmethod(lambda **_kwargs: True))
    monkeypatch.setattr(
        io_package, "write_lakehouse_table",
        lambda *_args, **_kwargs: pytest.fail("already applied physical write repeated"),
    )
    monkeypatch.setattr(shared_module, "commit_pipeline_write_success", lambda _value: None)
    result = write_module.pipeline_write(
        object(), table_id="target", source_table_ids=["source"], verbose=False
    )
    assert result["table_id"] == "target"
    assert result["write_metrics"]["rows_committed"] == 0
    assert result["write_metrics"]["measurement_source"] == "already_applied"
    assert result["write_metrics"]["write_bytes"] == 0
    assert result["write_metrics"]["byte_measurement_scope"] == "no_physical_write"


@pytest.mark.parametrize("has_data,committed", [(True, 3), (False, 0)])
def test_incremental_append_preserves_physical_commit_metrics(monkeypatch, has_data, committed):
    """Incremental scopes never replace measured writer rows with source counts."""
    _patch_write(monkeypatch, strategy="append_all")
    monkeypatch.setattr(write_module, "incremental_publication_scopes", lambda **kwargs: {
        "source": {"first_run": False, "has_data": has_data, "row_count": 100},
    })
    monkeypatch.setattr(shared_module, "commit_pipeline_write_success", lambda value: None)

    def publish(*args, **kwargs):
        kwargs["context"]["_fabricops_write_metrics"].update(
            rows_committed=committed, rows_inserted=committed, measurement_source="delta_commit"
        )

    monkeypatch.setattr(io_package, "write_lakehouse_table", publish)
    result = write_module.pipeline_write(object(), table_id="target", source_table_ids=["source"], verbose=False)
    assert result["write_metrics"]["rows_committed"] == committed
    assert result["write_metrics"]["input_rows"] is None


@pytest.mark.parametrize('has_data', [True, False])
def test_proven_empty_incremental_scope_records_zero_bytes_without_writer(monkeypatch, has_data):
    _patch_write(monkeypatch, strategy='append_all')
    monkeypatch.setattr(write_module,'incremental_publication_scopes',lambda **kw:{'source':{'first_run':False,'has_data':has_data}})
    original=BatchDouble.__enter__
    def empty(batch):
        batch.input_rows=0
        return original(batch)
    monkeypatch.setattr(BatchDouble,'__enter__',empty)
    monkeypatch.setattr(io_package,'write_lakehouse_table',lambda *a,**k:pytest.fail('No physical write is permitted'))
    result=write_module.pipeline_write(object(),table_id='target',source_table_ids=['source'],verbose=False)
    assert result['published'] is False
    assert result['write_metrics']['write_bytes']==0
    assert result['write_metrics']['byte_measurement_source']=='execution_no_physical_write_v1'


def test_no_unseen_hashes_records_zero_bytes_without_writer(monkeypatch):
    _patch_write(monkeypatch,strategy='append_new_only')
    class Empty:
        def persist(self,*args):return self
        def count(self):return 0
    frame=Empty()
    monkeypatch.setattr(write_module,'filter_unpublished_rows',lambda *a,**k:frame)
    monkeypatch.setattr(io_package,'write_lakehouse_table',lambda *a,**k:pytest.fail('No physical write is permitted'))
    result=write_module.pipeline_write(frame,table_id='target',source_table_ids=[],verbose=False)
    assert result['publication_status']=='no_unseen_hashes'
    assert result['write_metrics']['write_bytes']==0
    assert result['write_metrics']['byte_measurement_scope']=='no_physical_write'


@pytest.mark.parametrize("strategy", ["scd1", "scd2"])
def test_scd_bootstrap_reports_only_measured_insertions(monkeypatch, spark_session, strategy):
    """New-target physical bootstrap metrics have no updates or expired versions."""
    _patch_write(monkeypatch, strategy=strategy)
    processing = {"load_strategy": strategy, "key_columns": ["id"], "effective_column": "effective_at"}
    monkeypatch.setattr(write_module, "validated_processing", lambda *args, **kwargs: processing)
    monkeypatch.setattr(shared_module, "commit_pipeline_write_success", lambda value: None)

    def bootstrap(*args, **kwargs):
        kwargs["context"]["_fabricops_write_metrics"].update(rows_committed=8, measurement_source="delta_commit")

    monkeypatch.setattr(shared_module, "execute_lakehouse_processing", bootstrap)

    class Frame:
        schema = {"effective_at": type("Field", (), {"dataType": "timestamp"})()}

        def withColumn(self, *args):
            return self

    result = write_module.pipeline_write(Frame(), table_id="target", source_table_ids=["source"], verbose=False)
    metrics = result["write_metrics"]
    assert metrics["rows_committed"] == 8
    assert metrics["rows_inserted" if strategy == "scd1" else "versions_inserted"] == 8
    assert metrics.get("write_bytes") is None  # Zero changed rows would not prove zero physical bytes either.
    assert metrics["rows_updated" if strategy == "scd1" else "versions_expired"] == 0
    assert metrics["rows_unchanged"] == 0


def test_publication_outcome_survives_metadata_finalization_failure(monkeypatch):
    """A cross-store finalization failure cannot imply that business publication rolled back."""
    _patch_write(monkeypatch, strategy="append_all")
    published = []
    monkeypatch.setattr(io_package, "write_lakehouse_table", lambda *args, **kwargs: published.append(True))
    def fail(**kwargs):
        raise ValueError("schedule lookup failed after publication")
    monkeypatch.setattr(write_module, "writer_scheduled_refresh", fail)
    with pytest.raises(ValueError, match="schedule lookup") as raised:
        write_module.pipeline_write(object(), store="Silver", schema="dbo", table_name="students", source_table_ids=[])
    assert published == [True]
    assert raised.value.published is True
    assert raised.value.persistence_status == "incomplete"
    assert raised.value.failed_stage == "Metadata finalization"


def test_testing_rejects_populated_incremental_bootstrap_without_writing(monkeypatch):
    """Testing evaluates bootstrap safety while keeping all durable boundaries read-only."""
    from types import SimpleNamespace
    context = {'execution_plan': SimpleNamespace(permits_persistence=False)}
    _patch_write(monkeypatch, strategy='append_all', context=context)
    monkeypatch.setattr(write_module, 'incremental_publication_scopes', lambda **kw: {'source': {'first_run': True}})
    monkeypatch.setattr(write_module, '_target_has_rows', lambda **kw: True)
    monkeypatch.setattr(io_package, 'write_lakehouse_table', lambda *a, **kw: pytest.fail('Testing wrote business rows'))
    monkeypatch.setattr(shared_module, 'commit_pipeline_write_success', lambda *a: pytest.fail('Testing committed metadata'))
    with pytest.raises(ValueError, match='bootstrap requires a new or empty target'):
        write_module.pipeline_write(object(), table_id='target', source_table_ids=['source'], verbose=False)


@pytest.mark.parametrize("strategy", ["overwrite", "append_all", "scd1"])
@pytest.mark.parametrize("already_applied", [False, True])
def test_warehouse_receipt_metrics_only_after_confirmation(monkeypatch, strategy, already_applied):
    """Confirmed append/overwrite counts never become inferred SCD change counts."""
    identity, _ = _patch_write(monkeypatch, store_type="warehouse", strategy=strategy)
    if strategy == "scd1":
        monkeypatch.setattr(write_module, "validated_processing",
                            lambda *a, **kw: {"load_strategy": strategy, "key_columns": ["id"]})
    monkeypatch.setattr(BatchDouble, "applied", staticmethod(lambda **kw: already_applied))
    original_enter = BatchDouble.__enter__
    def enter(batch):
        batch.input_rows = 4
        batch.receipt["input_rows"] = 4
        return original_enter(batch)
    monkeypatch.setattr(BatchDouble, "__enter__", enter)
    monkeypatch.setattr(io_package, "write_warehouse_table", lambda *a, **kw: None)
    monkeypatch.setattr(shared_module, "commit_pipeline_write_success", lambda *a: None)
    monkeypatch.setattr(io_shared, "execute_warehouse_processing", lambda *a, **kw: None)
    result = call_with_spark(object(), write_module.pipeline_write, object(),
                             table_id=identity["table_id"], source_table_ids=[])
    expected = 0 if already_applied else None if strategy in {"scd1", "scd2"} else 4
    assert result["write_metrics"]["rows_committed"] == expected
    assert result["write_metrics"]["input_rows"] == 4
    assert result['write_metrics'].get('write_bytes') == (0 if already_applied else None)


@pytest.mark.parametrize("partition", ["day", ["day"], ("day",)])
def test_delta_date_partition_forwarding(monkeypatch, spark_session, partition):
    from datetime import date
    from pyspark.sql.types import DateType

    _patch_write(monkeypatch)
    calls = []
    monkeypatch.setattr(write_module, "_check_delta_layout", lambda identity, columns, **kw: calls.append(columns))
    monkeypatch.setattr(io_package, "write_lakehouse_table", lambda df, *a, **kw: calls.append((df, kw)))
    monkeypatch.setattr(shared_module, "commit_pipeline_write_success", lambda context: None)
    frame = spark_session.createDataFrame([(1, date(2026, 1, 1))], ["id", "day"])
    write_module.pipeline_write(frame, table_id="target", source_table_ids=[], partition_by=partition,
                                repartition_by=(64, "day"), verbose=False)
    assert calls[0] == ["day"]
    df, kwargs = calls[1]
    assert isinstance(df.schema["day"].dataType, DateType)
    assert kwargs["partition_by"] == partition and kwargs["repartition_by"] == (64, "day")
    assert kwargs["options"]["txnVersion"] == 0


@pytest.mark.parametrize("kind,strategy,column", [
    ("warehouse", "append_all", "day"), ("lakehouse", "scd1", "day"),
    ("lakehouse", "scd2", "day"), ("lakehouse", "append_all", "missing"),
])
def test_invalid_physical_partition_fails_before_publication(monkeypatch, kind, strategy, column):
    from types import SimpleNamespace

    _patch_write(monkeypatch, store_type=kind, strategy=strategy)
    with pytest.raises(ValueError, match="partition_by"):
        write_module.pipeline_write(SimpleNamespace(columns=["day"]), table_id="target", source_table_ids=[],
                                    partition_by=column, verbose=False)


@pytest.mark.parametrize("layout", [[], ["month"], ["day", "id"]])
def test_existing_delta_layout_must_match(monkeypatch, layout):
    import sys
    from unittest.mock import MagicMock

    tables = MagicMock()
    monkeypatch.setitem(sys.modules, "delta.tables", tables)
    monkeypatch.setattr(io_shared, "resolve_configured_lakehouse_table", lambda *a, **kw: ("path",))
    tables.DeltaTable.forPath.return_value.detail.return_value.select.return_value.first.return_value = (layout,)
    with pytest.raises(ValueError, match="existing Delta layout"):
        write_module._check_delta_layout({"store": "Silver", "table_name": "orders"}, ["day"],
                                         context={}, spark_session=object())
