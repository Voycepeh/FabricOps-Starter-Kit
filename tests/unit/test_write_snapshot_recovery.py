"""Write snapshots retain exact inputs across executor-cache loss when configured."""
# ruff: noqa: D103
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fabricops_kit.pipeline.shared import materialize_pipeline_write_snapshot


def test_configured_checkpoint_uses_reliable_storage():
    frame = Mock()
    frame.sparkSession.sparkContext.getCheckpointDir.return_value = 'abfss://example/checkpoints'
    assert materialize_pipeline_write_snapshot(frame) is frame.checkpoint.return_value
    frame.checkpoint.assert_called_once_with(eager=True)
    frame.localCheckpoint.assert_not_called()


def test_unconfigured_checkpoint_retains_explicit_caller_cleanup():
    frame = Mock()
    frame.sparkSession.sparkContext.getCheckpointDir.return_value = None
    snapshot = materialize_pipeline_write_snapshot(frame)
    snapshot.unpersist(True)
    frame.localCheckpoint.assert_called_once_with(eager=True)
    frame.checkpoint.assert_not_called()
    snapshot._jdf.logicalPlan().rdd().unpersist.assert_called_once_with(True)


def test_reliable_snapshot_survives_cache_release_and_source_overwrite(spark_session, tmp_path):
    spark = spark_session
    sc = spark.sparkContext
    previous = sc.getCheckpointDir()
    try:
        sc.setCheckpointDir(str(tmp_path / 'checkpoints'))
        path = str(tmp_path / 'input')
        spark.range(3).write.parquet(path)
        snapshot = materialize_pipeline_write_snapshot(spark.read.parquet(path))
        spark.range(7, 9).write.mode('overwrite').parquet(path)
        # Release executor-cached data, retaining only the filesystem checkpoint.
        snapshot.unpersist(blocking=True)
        snapshot._jdf.logicalPlan().rdd().unpersist(True)
        assert sorted(row.id for row in snapshot.collect()) == [0, 1, 2]
    finally:
        if previous:
            sc.setCheckpointDir(previous)
        else:
            getattr(sc._jsc.sc(), 'checkpointDir_$eq')(sc._jvm.scala.Option.empty())


def test_publication_cleanup_continues_without_changing_outcome(capsys):
    from fabricops_kit.pipeline.shared import PublicationBatch
    batch = object.__new__(PublicationBatch)
    bad, good, transferred = Mock(), Mock(), Mock()
    bad.unpersist.side_effect = RuntimeError('executor lost')
    batch.target_hashes = bad
    batch._pending_caller_snapshot = good
    batch._active_sources = {}
    batch._owns_cache = False
    batch.dataframe = transferred
    batch.__exit__(None, None, None)
    good.unpersist.assert_called_once()
    transferred.unpersist.assert_not_called()
    assert 'publication outcome is unchanged' in capsys.readouterr().out


def test_publication_cleanup_attaches_secondary_error_to_original():
    from fabricops_kit.pipeline.shared import PublicationBatch
    batch = object.__new__(PublicationBatch)
    frame = Mock()
    frame.unpersist.side_effect = RuntimeError('cache failed')
    batch.target_hashes = None
    batch._pending_caller_snapshot = frame
    batch._active_sources = {}
    batch._owns_cache = False
    original = ValueError('publication failed')
    batch.__exit__(type(original), original, None)
    assert 'Write cache cleanup also failed' in original.__notes__[0]


def test_local_checkpoint_cleanup_runs_after_sql_cache_failure():
    frame = Mock()
    frame.sparkSession.sparkContext.getCheckpointDir.return_value = None
    native_unpersist = frame.localCheckpoint.return_value.unpersist
    original = RuntimeError('SQL cache unavailable')
    native_unpersist.side_effect = original
    snapshot = materialize_pipeline_write_snapshot(frame)
    checkpoint = snapshot._jdf.logicalPlan().rdd()
    checkpoint.unpersist.side_effect = ValueError('checkpoint unavailable')
    import pytest
    with pytest.raises(RuntimeError) as caught:
        snapshot.unpersist(True)
    checkpoint.unpersist.assert_called_once_with(True)
    assert caught.value is original and 'Checkpoint cleanup also failed' in original.__notes__[0]


def test_hash_validation_advances_only_one_confirmed_managed_commit(monkeypatch):
    import json
    import sys
    from fabricops_kit.pipeline import shared

    key = ("/target", "id")
    versions = {key: 7}
    plan = SimpleNamespace(evidence={"_verified_hash_versions": versions})
    batch = SimpleNamespace(context={"execution_plan": plan}, dataframe=Mock(), identity={},
        already_applied=False, receipt={"batch_id": "managed"}, processing={"load_strategy": "append_all"})
    head = {"version": 8, "operation": "WRITE", "operationParameters": {"mode": "Append"}, "userMetadata": "external"}
    delta = Mock()
    delta.forPath.return_value.history.return_value.select.return_value.first.return_value = head
    monkeypatch.setitem(sys.modules, "delta.tables", SimpleNamespace(DeltaTable=delta))
    monkeypatch.setattr(shared, "_target_hash_version", lambda *_: (key, head["version"]))
    shared.record_confirmed_hash_version(batch)
    assert versions[key] == 7
    head.update(userMetadata=json.dumps(batch.receipt, sort_keys=True))
    shared.record_confirmed_hash_version(batch)
    assert versions[key] == 8
    head.update(version=10)
    shared.record_confirmed_hash_version(batch)
    assert versions[key] == 8


def test_just_verified_receipt_still_checks_current_head(monkeypatch):
    from fabricops_kit.pipeline import shared

    frame = Mock(columns=["id"], schema={"id": Mock()})
    frame.schema["id"].dataType.jsonValue.return_value = "long"
    monkeypatch.setattr(shared, "add_row_hash", lambda df: df)
    monkeypatch.setattr(shared, "row_hash_totals", lambda df: {"rows": 1})
    monkeypatch.setattr(shared, "read_processing_state", lambda **kwargs: [])
    monkeypatch.setattr(shared, "source_observation_run_id", lambda context: "run")
    receipt = {"activity_id": "original", "committed_at": "2026-12-27T01:02:03+00:00"}
    def lookup(identity, batch_id, **kwargs):
        return {**receipt, "batch_id": batch_id}
    monkeypatch.setattr(shared, "_find_applied_publication", lookup)
    marker = Mock(return_value=True)
    current = Mock(side_effect=[True, False])
    monkeypatch.setattr(shared, "_physical_target_has_publication", marker)
    monkeypatch.setattr(shared, "_publication_is_current", current)
    for expected in (True, False):
        with shared.PublicationBatch(frame, identity={"table_id": "target"}, processing={"load_strategy": "scd1"},
                source_table_ids=[], audit={"_activity_id": "attempt"}, context={"scope_workspace_id": "dev"}) as batch:
            assert batch.already_applied is expected
    marker.assert_not_called()
    assert current.call_count == 2


@pytest.mark.parametrize("strategy", ["append_all", "overwrite"])
def test_checkpoint_collects_exact_receipt_without_second_scan(spark_session, monkeypatch, tmp_path, strategy):
    from fabricops_kit.pipeline import shared

    sc = spark_session.sparkContext
    previous = sc.getCheckpointDir()
    monkeypatch.setattr(shared, "read_processing_state", lambda **kwargs: [])
    monkeypatch.setattr(shared, "_find_applied_publication", lambda *args, **kwargs: None)
    aggregate = shared.row_hash_totals
    try:
        for reliable in (False, True):
            if reliable:
                sc.setCheckpointDir(str(tmp_path / "checkpoints"))
            else:
                getattr(sc._jsc.sc(), "checkpointDir_$eq")(sc._jvm.scala.Option.empty())
            for size in (0, 13):
                frame = spark_session.range(size, numPartitions=3).selectExpr("id % 3 AS value", "cast(null as string) as label")
                audit = dict.fromkeys(shared._TARGET_AUDIT_COLUMNS, "attempt")
                def publication():
                    return shared.PublicationBatch(frame, identity={"table_id": "target"},
                        processing={"load_strategy": strategy}, source_table_ids=[],
                        audit=audit, context={"scope_workspace_id": "dev"})
                scan = Mock(wraps=aggregate)
                monkeypatch.setattr(shared, "row_hash_totals", scan)
                with publication() as batch:
                    scan.assert_not_called()
                    assert batch.input_rows == size
                    expected = batch.receipt["batch_id"]
                    assert batch.materialize_caller_snapshot(batch.dataframe) is batch.dataframe
                with monkeypatch.context() as patch:
                    patch.setattr(shared, "_checkpoint_hash_totals", lambda df, name: None)
                    with publication() as batch:
                        scan.assert_called_once_with(batch.dataframe)
                        assert batch.receipt["batch_id"] == expected
    finally:
        if previous:
            sc.setCheckpointDir(previous)
        else:
            getattr(sc._jsc.sc(), "checkpointDir_$eq")(sc._jvm.scala.Option.empty())


def test_checkpoint_metrics_must_be_complete_before_use():
    from decimal import Decimal
    from fabricops_kit.pipeline.shared import _checkpoint_hash_totals

    frame = Mock()
    metrics = frame._jdf.queryExecution().observedMetrics().apply.return_value
    values = {"rows": 1, **dict.fromkeys(("h1", "h17", "h33", "h49"), Decimal(1))}
    metrics.getAs.side_effect = values.__getitem__
    assert _checkpoint_hash_totals(frame, "test") == values
    values["h1"] = None
    assert _checkpoint_hash_totals(frame, "test") is None
    del values["h1"]
    assert _checkpoint_hash_totals(frame, "test") is None
    frame._jdf.queryExecution.side_effect = RuntimeError("unavailable")
    assert _checkpoint_hash_totals(frame, "test") is None


@pytest.mark.parametrize("value", [None, -1, False, "0", 1.25])
def test_invalid_checkpoint_output_count_requires_frozen_scan(value):
    from fabricops_kit.pipeline import shared

    frame = Mock()
    frame._jdf.queryExecution().observedMetrics().apply.return_value.getAs.return_value = value
    assert shared._checkpoint_output_rows(frame, "filtered") is None
