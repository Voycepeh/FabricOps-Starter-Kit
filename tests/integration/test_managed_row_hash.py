"""Executable canonical row hash contract on local Spark."""
# ruff: noqa: D103
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pyspark.sql import functions as F

from fabricops_kit.pipeline.shared import add_row_hash

pytestmark = pytest.mark.spark


def test_hash_canonicalizes_order_nulls_nested_types_and_generated_fields(spark_session):
    frame = spark_session.createDataFrame(
        [(1, None, {'b': 2, 'a': 1}, [1, None], Decimal('1.20'), datetime(2026, 1, 1, 0, 0, 0, 123456))],
        'id long, value string, labels map<string,int>, items array<int>, price decimal(8,2), event_time timestamp')
    original = add_row_hash(frame).first()._row_hash
    assert len(original) == 64
    assert add_row_hash(frame.select(*reversed(frame.columns))).first()._row_hash == original
    assert add_row_hash(frame.withColumn('_activity_id', F.lit('another-run'))
                        .withColumn('_row_hash', F.lit('untrusted'))).first()._row_hash == original
    assert add_row_hash(frame.withColumn('value', F.lit(''))).first()._row_hash != original
    assert add_row_hash(frame.withColumn('id', F.col('id').cast('string'))).first()._row_hash != original
    assert add_row_hash(frame.withColumn('event_time', F.col('event_time') + F.expr('INTERVAL 1 MICROSECOND'))).first()._row_hash != original
    assert add_row_hash(frame.limit(0)).count() == 0
    assert add_row_hash(frame.unionByName(frame)).select('_row_hash').distinct().count() == 1


def test_source_supplied_jobs_and_timestamps_are_hashed(spark_session):
    frame = spark_session.createDataFrame([(1, 'job-1', '2026-01-01')], 'id int, pipeline_run_id string, ingested_at_utc string')
    original = add_row_hash(frame).first()._row_hash
    for name in ('pipeline_run_id', 'ingested_at_utc'):
        assert add_row_hash(frame.withColumn(name, F.lit('changed'))).first()._row_hash != original


def test_struct_order_and_session_timezone_do_not_change_hash(spark_session):
    frame = spark_session.sql("SELECT named_struct('b', 2, 'a', 1) nested, timestamp'2026-01-01 00:00:00' ts")
    original = add_row_hash(frame).first()._row_hash
    reordered = frame.select(F.struct('nested.a', 'nested.b').alias('nested'), 'ts')
    assert add_row_hash(reordered).first()._row_hash == original
    previous = spark_session.conf.get('spark.sql.session.timeZone')
    try:
        spark_session.conf.set('spark.sql.session.timeZone', 'Asia/Singapore')
        assert add_row_hash(frame).first()._row_hash == original
    finally:
        spark_session.conf.set('spark.sql.session.timeZone', previous)


def test_existing_targets_require_valid_hashes(spark_session, monkeypatch):
    from fabricops_kit.pipeline import shared
    identity = {'store_type': 'lakehouse', 'store': 'Silver', 'table_name': 'target'}
    frame = spark_session.createDataFrame([(1,)], 'id int')
    monkeypatch.setattr(shared, 'read_lakehouse_table', lambda *a, **kw: frame)
    with pytest.raises(ValueError, match='no _row_hash'):
        shared.validate_target_row_hash(identity, context={})
    frame = frame.withColumn('_row_hash', F.lit(None).cast('string'))
    with pytest.raises(ValueError, match='invalid historical'):
        shared.validate_target_row_hash(identity, context={})
    frame = frame.withColumn("_row_hash", F.encode(F.lit("a" * 64), "UTF-8"))
    with pytest.raises(ValueError, match="string type"):
        shared.validate_target_row_hash(identity, context={})
    frame = add_row_hash(frame)
    shared.validate_target_row_hash(identity, context={})


def test_hash_v1_golden_serialization_and_final_treated_values(spark_session):
    import hashlib
    frame = spark_session.createDataFrame([(1, None)], 'x int, v string')
    expected = hashlib.sha256(b'{"version":1,"columns":[["v","string"],["x","int"]]}\n{"v":null,"x":1}').hexdigest()
    assert add_row_hash(frame).first()._row_hash == expected
    treated = add_row_hash(frame).withColumn('v', F.lit('tokenized-value'))
    actual = add_row_hash(treated).first()._row_hash
    assert actual != expected
    assert actual == add_row_hash(treated.drop('_row_hash')).first()._row_hash


def test_hash_validation_reuse_requires_exact_delta_identity_and_version(spark_session, monkeypatch):
    from types import SimpleNamespace
    from fabricops_kit.pipeline import shared

    identity = {"table_name": "target", "store_type": "lakehouse", "store": "Silver"}
    context = {"execution_plan": SimpleNamespace(evidence={})}
    frame = add_row_hash(spark_session.range(5))
    version = (("/path", "table"), 7)
    monkeypatch.setattr(shared, "_target_hash_version", lambda *_: version)
    calls = []

    def read(*args, **kwargs):
        calls.append(kwargs.get("versionAsOf"))
        return frame

    monkeypatch.setattr(shared, "read_lakehouse_table", read)
    actions, count = [], type(frame).count

    def measure(df):
        actions.append(1)
        return count(df)

    monkeypatch.setattr(type(frame), "count", measure)
    shared.validate_target_row_hash(identity, context=context)
    shared.validate_target_row_hash(identity, context=context)
    assert calls == [7, 7] and len(actions) == 1
    version = (("/path", "table"), 9)
    shared.validate_target_row_hash(identity, context=context)
    assert len(actions) == 2
    version = (("/path", "recreated"), 9)
    frame = frame.withColumn("_row_hash", F.lit("malformed"))
    with pytest.raises(ValueError, match="invalid historical"):
        shared.validate_target_row_hash(identity, context=context)
    version = None
    with pytest.raises(ValueError, match="invalid historical"):
        shared.validate_target_row_hash(identity, context=context)
    assert len(actions) == 4


def test_confirmed_delta_append_advances_validation_then_external_change_invalidates(spark_session, tmp_path, monkeypatch):
    import json
    from types import SimpleNamespace

    from fabricops_kit.pipeline import shared

    pytest.importorskip("delta.tables")
    if "DeltaSparkSessionExtension" not in spark_session.conf.get("spark.sql.extensions", ""):
        pytest.skip("requires Delta Spark extensions")
    path = str(tmp_path / "managed")
    identity = {"table_name": "target", "store_type": "lakehouse", "store": "Silver"}
    context = {"execution_plan": SimpleNamespace(evidence={}), "_spark_session": spark_session}

    def resolve(*args, **kwargs):
        return None, "target", None, path

    monkeypatch.setattr(shared, "resolve_configured_lakehouse_table", resolve)
    monkeypatch.setitem(shared.read_lakehouse_table.__globals__, "resolve_configured_lakehouse_table", resolve)
    frame = add_row_hash(spark_session.range(4))
    frame.write.format("delta").save(path)
    shared.validate_target_row_hash(identity, context=context)
    verified = context["execution_plan"].evidence["_verified_hash_versions"]
    assert list(verified.values()) == [0]
    receipt = dict(batch_id="synthetic", activity_id="activity", committed_at="2026-12-01T00:00:00+00:00",
                   strategy="append_all", input_rows=4, run_id="run")
    frame.write.format("delta").mode("append").option("userMetadata", json.dumps(receipt, sort_keys=True)).save(path)
    proof = shared.record_confirmed_hash_version(SimpleNamespace(
        context=context, identity=identity, dataframe=frame, receipt=receipt,
        processing={"load_strategy": "append_all"}, already_applied=False))
    assert proof and list(verified.values()) == [1]
    assert shared.validate_target_row_hash(identity, context=context).count() == 8
    identity["table_id"] = "target"
    context.update(scope_workspace_id="dev", execution_plan=SimpleNamespace(evidence={}))
    success = dict(target_table_id="target", publication=receipt, hash_validation=proof)
    records = shared._pipeline_write_state_records(success, audit=_publication_audit(), active_workspace_id="dev",
                                                    status="committed")
    state_path = str(tmp_path / "state")
    spark_session.createDataFrame(records, shared.processing_state_schema()).write.format("delta").save(state_path)
    monkeypatch.setattr(shared, "processing_state_path", lambda context: state_path)
    current = shared._target_hash_version(identity, context)
    assert shared._has_committed_hash_validation(identity, context, current, spark_session)
    frame.withColumn("_row_hash", F.lit("malformed")).write.format("delta").mode("append").save(path)
    with pytest.raises(ValueError, match="invalid historical"):
        shared.validate_target_row_hash(identity, context=context)


@pytest.mark.parametrize("strategy", ["overwrite", "append_all"])
def test_next_run_reuses_only_a_committed_proof_for_the_exact_write(spark_session, monkeypatch, strategy):
    import json
    from types import SimpleNamespace
    from fabricops_kit.pipeline import shared

    identity = dict(table_id="target", table_name="target", store_type="lakehouse", store="Silver")
    receipt = dict(batch_id="batch", activity_id="activity", committed_at="2026-12-01T00:00:00+00:00",
                   strategy=strategy, input_rows=2, run_id="run")
    version = (("/path", "table"), 0)
    def context():
        return dict(scope_workspace_id="dev", execution_plan=SimpleNamespace(evidence={}))
    target = add_row_hash(spark_session.range(2))
    monkeypatch.setattr(shared, "read_lakehouse_table", lambda *a, **kw: target)
    monkeypatch.setattr(shared, "_target_hash_version", lambda *_: version)
    monkeypatch.setattr(shared, "_managed_write_head", lambda *_: json.dumps(receipt, sort_keys=True))
    batch = SimpleNamespace(context=context(), identity=identity, dataframe=target, receipt=receipt,
                            processing={"load_strategy": strategy}, already_applied=False, complete_overwrite=False)
    if strategy == "overwrite":
        assert shared.record_confirmed_hash_version(batch) is None
        batch.complete_overwrite = True
    proof = shared.record_confirmed_hash_version(batch)
    assert proof
    success = dict(target_table_id="target", publication=receipt, hash_validation=proof)
    audit = _publication_audit()
    def records(status):
        return shared._pipeline_write_state_records(success, audit=audit, active_workspace_id="dev", status=status)
    assert records("staged")[0]["snapshot_payload_json"] is None
    committed = records("committed")[0]
    state = spark_session.createDataFrame([committed], shared.processing_state_schema())
    monkeypatch.setattr(shared, "read_processing_state", lambda **kw: state)
    actions, count = [], type(target).count
    def measure(df):
        actions.append(1)
        return count(df)
    monkeypatch.setattr(type(target), "count", measure)
    hashes = shared.validate_target_row_hash(identity, context=context(), cache_hashes=True)
    assert not actions
    unseen = shared.filter_unpublished_rows(add_row_hash(spark_session.range(3)), identity,
                                            context=context(), target_hashes=hashes)
    assert [row.id for row in unseen.collect()] == [2]
    version = (("/path", "table"), 1)
    shared.validate_target_row_hash(identity, context=context())
    assert len(actions) == 1
    version = (("/path", "replacement"), 0)
    shared.validate_target_row_hash(identity, context=context())
    assert len(actions) == 2
    version = (("/path", "table"), 0)
    state = state.withColumn("status", F.lit("staged"))
    target = target.withColumn("_row_hash", F.lit("invalid"))
    with pytest.raises(ValueError, match="invalid historical"):
        shared.validate_target_row_hash(identity, context=context())
    assert len(actions) == 3


def _publication_audit():
    return {"_committed_at": datetime.now(UTC), "_committed_by": "tester", "_workspace_id": "dev",
            "_workspace_name": "dev", "_notebook_id": "id", "_notebook_name": "notebook",
            "_activity_id": "activity", "_metadata_lakehouse_name": "Metadata"}


def test_partition_hash_pruning_on_pinned_delta_snapshot(spark_session, tmp_path, monkeypatch):
    import json
    from types import SimpleNamespace
    from fabricops_kit.pipeline import shared

    if "DeltaSparkSessionExtension" not in spark_session.conf.get("spark.sql.extensions", ""):
        pytest.skip("requires Delta Spark extensions")
    spark = spark_session
    path = str(tmp_path / "partitioned")
    identity = dict(table_id="target", table_name="target", store_type="lakehouse", store="Silver")
    def context():
        return dict(scope_workspace_id="dev", execution_plan=SimpleNamespace(evidence={}), _spark_session=spark)
    def resolve(*args, **kwargs):
        return None, "target", None, path
    monkeypatch.setattr(shared, "resolve_configured_lakehouse_table", resolve)
    monkeypatch.setitem(shared.read_lakehouse_table.__globals__, "resolve_configured_lakehouse_table", resolve)
    receipt = dict(batch_id="batch", activity_id="activity", committed_at="2026-12-01T00:00:00+00:00",
                   strategy="append_all", input_rows=4, run_id="run")
    def frame(rows):
        return add_row_hash(spark.createDataFrame(rows, "id int, day string, region int")
                            .withColumn("day", F.to_date("day")))
    a, b = "2026-01-01", "2026-01-02"
    target = frame([(1, a, 1), (2, a, 2), (3, b, 1), (4, None, 2)])
    target.write.format("delta").mode("append").partitionBy("day", "region").option(
        "userMetadata", json.dumps(receipt, sort_keys=True)).save(path)
    incoming = frame([(1, a, 1), (5, a, 1), (5, a, 1), (4, None, 2)])
    partitions = shared.partition_hash_signature(incoming, ["day", "region"])
    batch = SimpleNamespace(context=context(), identity=identity, dataframe=target, receipt=receipt,
                            processing={"load_strategy": "append_all"}, already_applied=False,
                            hash_partitions=partitions)
    proof = shared.record_confirmed_hash_version(batch)
    assert "partition_hash_v1" in json.loads(proof)
    success = dict(target_table_id="target", publication=receipt, hash_validation=proof)
    committed = shared._pipeline_write_state_records(success, audit=_publication_audit(),
        active_workspace_id="dev", status="committed")[0]
    state = spark.createDataFrame([committed], shared.processing_state_schema())
    monkeypatch.setattr(shared, "read_processing_state", lambda **kw: state)
    hashes = shared.validate_target_row_hash(identity, context=context(), partitions=partitions, incoming=incoming)
    assert hashes.count() == 2
    plan = hashes._jdf.queryExecution().executedPlan().toString()
    assert "PartitionFilters: [" in plan and "PartitionFilters: []" not in plan
    result = shared.filter_unpublished_rows(incoming, identity, context={}, target_hashes=hashes)
    assert [r.id for r in result.collect()] == [5]
    # A format-only receipt must never authorize pruning.
    committed["snapshot_payload_json"] = shared._hash_validation_payload(
        shared._target_hash_version(identity, context()), receipt)
    state = spark.createDataFrame([committed], shared.processing_state_schema())
    full = shared.validate_target_row_hash(identity, context=context(), partitions=partitions, incoming=incoming)
    assert full.count() == 4
    assert shared.filter_unpublished_rows(incoming, identity, context={}, target_hashes=full).collect() == result.collect()
    # A valid-looking hash moved by an external writer must still block a duplicate.
    incoming.where("id = 5").limit(1).withColumn("region", F.lit(3)).write.format("delta").mode("append").save(path)
    hashes = shared.validate_target_row_hash(identity, context=context(), partitions=partitions, incoming=incoming)
    assert shared.filter_unpublished_rows(incoming, identity, context={}, target_hashes=hashes).count() == 0


def test_partition_hash_fallbacks(spark_session):
    from fabricops_kit.pipeline import shared

    target = add_row_hash(spark_session.range(70))
    signature = shared.partition_hash_signature(target, ["id"])
    assert not shared.partition_hash_signature(target, ["_row_hash"])
    assert not shared.partition_hash_signature(target.withColumn("event", F.current_timestamp()), ["event"])
    assert not shared.partition_hash_signature(target.withColumn("_activity_id", F.lit(1)), ["_activity_id"])
    assert shared._partition_hashes(target, target.limit(65), signature).count() == 70
    assert shared._partition_hashes(target, target.limit(1), (("id", "int"),)).count() == 70
    strings = target.withColumn("name", F.col("id").cast("string"))
    signature = shared.partition_hash_signature(strings, ["name"])
    assert shared._partition_hashes(strings, strings.withColumn("name", F.lit("")), signature).count() == 70


def test_partition_proof_requires_unbroken_managed_history(monkeypatch):
    import json
    from types import SimpleNamespace
    from fabricops_kit.pipeline import shared

    key = ("/path", "table")
    signature = (("day", "date"),)
    evidence = {"_verified_hash_versions": {key: 3}}
    batch = SimpleNamespace(context={"execution_plan": SimpleNamespace(evidence=evidence)}, identity={},
                            dataframe=SimpleNamespace(sparkSession=None), receipt={"batch_id": "batch"},
                            processing={"load_strategy": "append_new_only"}, already_applied=False,
                            hash_partitions=signature)
    monkeypatch.setattr(shared, "_managed_write_head", lambda *_: json.dumps(batch.receipt))
    monkeypatch.setattr(shared, "_target_hash_version", lambda *_: (key, 4))
    assert "partition_hash_v1" not in json.loads(shared.record_confirmed_hash_version(batch))
    evidence["_verified_hash_versions"][key] = 3
    evidence["_partition_hash_versions"][(key, 3)] = signature
    assert "partition_hash_v1" in json.loads(shared.record_confirmed_hash_version(batch))
    monkeypatch.setattr(shared, "_target_hash_version", lambda *_: (key, 5))
    batch.hash_partitions = (("other", "date"),)
    assert "partition_hash_v1" not in json.loads(shared.record_confirmed_hash_version(batch))
