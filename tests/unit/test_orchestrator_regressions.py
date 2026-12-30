"""Regression coverage for governed Read and Write boundary failures."""

from importlib import import_module
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fabricops_kit.pipeline import shared
from tests.helpers import execution_plan_stub, execution_context_stub
from tests.helpers import run_pipeline_operation
PLAN = execution_plan_stub()

read = import_module("fabricops_kit.pipeline.orchestrate_read")
write = import_module("fabricops_kit.pipeline.orchestrate_write")


@pytest.fixture
def read_runtime(monkeypatch):
    """Keep stage planning real while isolating physical source access."""
    context = execution_context_stub({"source": None}, {"source": [{"guardrail_type": "data_quality"}]})
    monkeypatch.setattr(read, "resolve_table_id", Mock(side_effect=lambda **kw: "source" if kw["store"] == "Bronze" else "target"))
    monkeypatch.setattr(read, "prepare_pipeline_execution", Mock(return_value=context))
    frame = SimpleNamespace(columns=["id"])
    reader = Mock(side_effect=lambda **kwargs: {
        "table_id": "source", "dataframe": frame, "read_mode": kwargs["read_mode"],
        "is_query": kwargs["query"] is not None,
    })
    grain = Mock(return_value={"status": "passed", "can_continue": True})
    profile = Mock(return_value={"row_count": 3})
    monkeypatch.setattr(read, "pipeline_read", reader)
    monkeypatch.setattr(read, "check_dq", grain)
    monkeypatch.setattr(read, "schedule_table_profiling", profile)
    return reader, grain, profile


@pytest.mark.parametrize("mode", ["full", "FULL", " Full ", "\tFuLl\n"])
def test_full_mode_normalized_for_reader_grain_profile_and_summary(read_runtime, mode):
    """Every accepted spelling executes the same full lifecycle and reports its count."""
    reader, grain, profile = read_runtime
    result = run_pipeline_operation(read.orchestrate_read, plan=PLAN, store="Bronze", schema="demo", table_name="orders", read_mode=mode, verbose=False)
    assert result["read_mode"] == "full"
    assert reader.call_args.kwargs["read_mode"] == "full"
    grain.assert_called_once()
    profile.assert_called_once()
    assert result["orchestration_stages"][-1]["stage"] == "Profile"
    assert result["read_metrics"]["rows_read"] == 3


@pytest.mark.parametrize("mode", ["incremental", "INCREMENTAL", " Incremental "])
def test_incremental_mode_normalized_for_reader_parameters_and_grain(read_runtime, mode):
    """Incremental spellings preserve parameters, use batch Grain, and schedule full-table profiling."""
    reader, grain, profile = read_runtime
    parameters = {"watermark_column": "modified_at"}
    run_pipeline_operation(read.orchestrate_read, plan=PLAN, store="Bronze", schema="demo", table_name="orders", read_mode=mode,
                                   read_parameters=parameters, target_store="Silver", target_schema="demo", target_table_name="orders_clean", verbose=False)
    assert reader.call_args.kwargs["read_mode"] == "incremental"
    assert reader.call_args.kwargs["read_parameters"] is parameters
    grain.assert_called_once()
    profile.assert_called_once()
    assert profile.call_args.args[:2] == ("source", "read")


def test_incremental_read_accepts_planned_target_on_first_run(read_runtime, monkeypatch):
    """A fresh target is included by coordinate planning before its first Read."""
    reader, _grain, profile = read_runtime
    context = execution_context_stub({"source": None}, {"source": [{"guardrail_type": "data_quality"}]})
    monkeypatch.setattr(read, "prepare_pipeline_execution", Mock(return_value=context))

    result = run_pipeline_operation(
        read.orchestrate_read,
        plan=PLAN,
        store="Bronze",
        schema="demo",
        table_name="orders",
        read_mode="incremental",
        read_parameters={"watermark_column": "modified_at"},
        target_store="Silver",
        target_table_name="new-target",
        verbose=False,
    )

    assert result["table_id"] == "source"
    assert reader.call_args.kwargs["target_table_id"] == "target"
    profile.assert_called_once()


@pytest.mark.parametrize("mode", [None, "", " ", "delta", 7])
def test_invalid_read_mode_rejected_before_metadata_or_physical_read(read_runtime, mode):
    """Invalid modes cannot resolve contracts, read data, or run stages."""
    with pytest.raises(ValueError, match="read_mode"):
        run_pipeline_operation(read.orchestrate_read, plan=PLAN, store="Bronze", schema="demo", table_name="orders", read_mode=mode)
    read.resolve_table_id.assert_not_called()
    read.prepare_pipeline_execution.assert_not_called()
    read_runtime[0].assert_not_called()


def test_internal_reader_normalizes_before_incremental_parameter_checks(monkeypatch):
    """Parameter validation sees the same canonical mode as the public orchestrator."""
    module = import_module("fabricops_kit.pipeline.pipeline_read")
    resolve = Mock(side_effect=RuntimeError("reached identity resolution"))
    monkeypatch.setattr(module, "resolve_physical_table_identity", resolve)
    with pytest.raises(RuntimeError, match="reached identity resolution"):
        module.pipeline_read(store="Bronze", table_name="orders", read_mode=" INCREMENTAL ",
                             read_parameters={"watermark_column": "modified_at"}, target_table_id="target",
                             context={"config": object(), "scope_workspace_id": "dev", "_spark_session": object()})
    resolve.assert_called_once()


@pytest.mark.parametrize("query", ["SELECT id FROM demo.orders", "SELECT COUNT(*) AS n FROM demo.orders"])
def test_query_profile_does_not_receive_physical_table_identity(read_runtime, query):
    """Derived schema and statistics cannot be saved as the physical source snapshot."""
    reader, _grain, profile = read_runtime
    result = run_pipeline_operation(read.orchestrate_read, plan=PLAN, store="Gold", schema="demo", table_name="orders", query=query, verbose=False)
    assert result["is_query"] is True
    assert result["table_id"] == "source"
    assert profile.call_args.args[:2] == ("source", "read")
    assert "dataframe" not in profile.call_args.kwargs
    assert profile.call_args.kwargs["query_result"] is result["dataframe"]
    assert reader.call_args.kwargs["query"] == query


def test_query_passes_projected_frame_separately_from_physical_table(read_runtime):
    """A filtered or aggregated query remains separate from persisted-table profiling."""
    reader, _grain, profile = read_runtime
    result = run_pipeline_operation(read.orchestrate_read, plan=PLAN, store="Gold", schema="demo",
        table_name="orders", query="SELECT COUNT(*) FROM demo.orders", verbose=False)
    assert result["is_query"]
    assert profile.call_args.args[:2] == ("source", "read")
    assert "dataframe" not in profile.call_args.kwargs
    assert profile.call_args.kwargs["query_result"] is result["dataframe"]












def test_profile_failure_exposes_completed_publication_and_original_cause(monkeypatch, capsys):
    """Post-commit failure preserves diagnostics without suggesting the write rolled back."""
    context = execution_context_stub({"target": None})
    monkeypatch.setattr(write, "evaluate_pipeline_source_drift", lambda *a, **kw: {"status": "disabled", "can_continue": True})
    monkeypatch.setattr(write, "resolve_table_id", lambda **_kwargs: "target")
    monkeypatch.setattr(write, "prepare_pipeline_execution", lambda *_args, **_kwargs: context)
    snapshot = Mock()
    publish = Mock(return_value={"table_id": "target", "published": True, "dataframe": snapshot,
                                 "strategy": "append_all", "write_metrics": {"rows_committed": 4}})
    monkeypatch.setattr(write, "pipeline_write", publish)
    cause = ValueError("profile service unavailable")
    monkeypatch.setattr(write, "schedule_table_profiling", Mock(side_effect=cause))
    with pytest.raises(RuntimeError, match="publication and checkpoint finalization already succeeded") as raised:
        run_pipeline_operation(write.orchestrate_write, SimpleNamespace(columns=["id"]), plan=PLAN, sources=[], store="Silver", schema="demo",
                                table_name="orders", write_mode="append_all")
    assert raised.value.published is True
    assert raised.value.table_id == "target"
    assert raised.value.write_metrics["rows_committed"] == 4
    assert raised.value.failed_stage == "Profile"
    assert raised.value.__cause__ is cause
    publish.assert_called_once()
    snapshot.unpersist.assert_called_once()
    assert "already succeeded" in capsys.readouterr().out


@pytest.fixture(autouse=True)
def isolated_operation_journal(monkeypatch):
    """Stage unit tests isolate run storage; lifecycle tests exercise the real journal."""
    from contextlib import nullcontext
    from importlib import import_module
    from unittest.mock import Mock

    for name in ("orchestrate_read", "orchestrate_write"):
        monkeypatch.setattr(import_module(f"fabricops_kit.pipeline.{name}"), "PipelineOperation",
                            lambda _plan, _role, arguments: nullcontext(Mock(arguments=arguments)))


@pytest.mark.parametrize("mode", ["governed", "dry_run"])
def test_write_preserves_final_preparation_after_sensitive_data(monkeypatch, mode):
    """Return the writer's enriched frame rather than the earlier masked input."""
    from tests.helpers import execution_context_stub, execution_plan_stub

    context = execution_context_stub({"target": None}, {"target": [{"guardrail_type": "sensitive_data"}]}, mode=mode)
    original = SimpleNamespace(columns=["secret"])
    masked = SimpleNamespace(columns=["secret"])
    final = SimpleNamespace(columns=["secret", "_row_hash", "_committed_at"])
    monkeypatch.setattr(write, "prepare_pipeline_execution", lambda *a, **kw: context)
    monkeypatch.setattr(write, "evaluate_pipeline_source_drift", lambda *a, **kw: {"status": "disabled", "can_continue": True})
    monkeypatch.setattr(write, "resolve_table_id", lambda **kw: "target")
    sensitive = Mock(return_value={"dataframe": masked, "status": "passed", "can_continue": True})
    publish = Mock(return_value={"table_id": "target", "dataframe": final, "published": mode != "dry_run"})
    monkeypatch.setattr(write, "check_sensitive_data", sensitive)
    monkeypatch.setattr(write, "pipeline_write", publish)
    monkeypatch.setattr(write, "schedule_table_profiling", lambda *a, **kw: {})
    result = run_pipeline_operation(write.orchestrate_write, original, plan=execution_plan_stub(mode),
                                    store="Silver", schema="demo", table_name="target", write_mode="overwrite")
    assert result["dataframe"] is final
    assert publish.call_args.args[0] is masked
    sensitive.assert_called_once()
    assert result["published"] == (mode != "dry_run")


@pytest.mark.parametrize("roles", [None, ["source"]])
def test_incremental_target_must_be_authorized_in_active_plan(read_runtime, monkeypatch, roles):
    """A resolved ID alone cannot authorize incremental target participation."""
    context = execution_context_stub({"source": None})
    if roles is None:
        context["_pipeline_identities"].pop("target")
    else:
        context["_pipeline_identities"]["target"] = {"roles": roles}
    monkeypatch.setattr(read, "prepare_pipeline_execution", Mock(return_value=context))
    with pytest.raises(ValueError, match="explicit target participant"):
        run_pipeline_operation(read.orchestrate_read, plan=PLAN,
            store="Bronze", schema="demo", table_name="orders", read_mode="incremental",
            target_store="Silver", target_schema="demo", target_table_name="orders_clean")
    read_runtime[0].assert_not_called()


def test_orchestrate_read_rejects_removed_target_id_argument():
    """The breaking interface has no legacy ID keyword or compatibility shim."""
    with pytest.raises(TypeError, match="unexpected keyword argument 'target_table_id'"):
        read.orchestrate_read(store="Bronze", schema=None, table_name="orders", target_table_id="target")

def test_run_exit_failure_releases_snapshot_without_masking_error():
    """Keep confirmed publication when both Run exit and cleanup fail."""
    from contextlib import contextmanager

    snapshot = Mock()
    snapshot.unpersist.side_effect = RuntimeError("cleanup failed")
    primary = RuntimeError("Run exit failed")

    @contextmanager
    def operation():
        yield
        raise primary

    with pytest.raises(RuntimeError) as caught:
        with write._publication_handoff() as pending, operation():
            pending.append({"dataframe": snapshot, "published": True, "table_id": "orders"})
    assert caught.value is primary and primary.published and primary.table_id == "orders"
    assert "cleanup" in primary.__notes__[0]
    snapshot.unpersist.assert_called_once()
