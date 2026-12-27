"""Executable canonical row hash contract on local Spark."""
# ruff: noqa: D103
from datetime import datetime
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
    receipt = {"batch": "synthetic"}
    frame.write.format("delta").mode("append").option("userMetadata", json.dumps(receipt, sort_keys=True)).save(path)
    shared.record_confirmed_hash_version(SimpleNamespace(
        context=context, identity=identity, dataframe=frame, receipt=receipt,
        processing={"load_strategy": "append_all"}, already_applied=False))
    assert list(verified.values()) == [1]
    assert shared.validate_target_row_hash(identity, context=context).count() == 8
    frame.withColumn("_row_hash", F.lit("malformed")).write.format("delta").mode("append").save(path)
    with pytest.raises(ValueError, match="invalid historical"):
        shared.validate_target_row_hash(identity, context=context)
