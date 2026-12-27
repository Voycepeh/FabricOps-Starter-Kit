"""Distributed exact hashes and multiplicities for pipeline-owned Source Drift."""
# ruff: noqa: D103
import pytest
from fabricops_kit.pipeline import shared


@pytest.mark.parametrize('keys,expected', [(['id'], (1, 1, 1)), ([], (2, None, 2))])
def test_added_removed_modified_are_only_paired_with_reliable_keys(spark_session, keys, expected):
    old = spark_session.createDataFrame([(1, 'a'), (2, 'b'), (3, 'c')], 'id int, value string')
    new = spark_session.createDataFrame([(1, 'a'), (2, 'changed'), (4, 'd')], old.schema)
    previous, _ = shared.source_snapshot_projection(old, keys)
    current, _ = shared.source_snapshot_projection(new, keys)
    result = shared.compare_source_snapshot_evidence(current, previous, keyed=bool(keys))
    assert (result['added_count'], result['modified_count'], result['removed_count']) == expected
    assert all(len(rows) <= 10 for rows in result['samples'].values())
    assert 'value' not in str(result['samples'])


def test_duplicate_multiplicities_are_preserved_without_arbitrary_pairing(spark_session):
    old = spark_session.createDataFrame([(1, 'a'), (1, 'a'), (2, 'b')], 'id int, value string')
    new = spark_session.createDataFrame([(1, 'a'), (2, 'b'), (2, 'b'), (3, 'c')], old.schema)
    previous, old_meta = shared.source_snapshot_projection(old, ['id'])
    current, new_meta = shared.source_snapshot_projection(new, ['id'])
    assert old_meta['keys'] == new_meta['keys'] == []
    result = shared.compare_source_snapshot_evidence(current, previous, keyed=False)
    assert (result['added_count'], result['removed_count'], result['modified_count']) == (2, 1, None)
    assert result['ambiguous_count'] == 1 and result['ambiguous_count_overlaps_removed']


@pytest.mark.parametrize('keys,rows', [(['absent'], [(1, 'a')]), (['id', 'id'], [(1, 'a')]),
    (['id'], [(None, 'a')]), (['id'], [(1, 'a'), (1, 'b')])])
def test_missing_null_or_ambiguous_authored_keys_fall_back_to_content(spark_session, keys, rows):
    frame = spark_session.createDataFrame(rows, 'id int, value string')
    evidence, metadata = shared.source_snapshot_projection(frame, keys)
    assert metadata['keys'] == []
    assert shared._source_evidence_totals(evidence)['rows'] == len(rows)


def test_typed_content_hash_includes_business_ingestion_fields(spark_session):
    original = spark_session.createDataFrame([(1, 'run-a', 'value')], 'id int, JobId string, payload string')
    changed = spark_session.createDataFrame([(1, 'run-b', 'value')], original.schema)
    previous, _ = shared.source_snapshot_projection(original, ['id'])
    current, _ = shared.source_snapshot_projection(changed, ['id'])
    assert shared.compare_source_snapshot_evidence(current, previous, keyed=True)['modified_count'] == 1


def test_hash_diagnostics_are_bounded_while_aggregate_counts_cover_all_rows(spark_session):
    old = spark_session.createDataFrame([(n, 'before') for n in range(25)], 'id int, value string')
    new = spark_session.createDataFrame([(n, 'after') for n in range(25)], old.schema)
    previous, _ = shared.source_snapshot_projection(old, ['id'])
    current, _ = shared.source_snapshot_projection(new, ['id'])
    result = shared.compare_source_snapshot_evidence(current, previous, keyed=True)
    assert result['modified_count'] == 25 and len(result['samples']['modified']) == 10
    assert 'before' not in str(result['samples']) and 'after' not in str(result['samples'])


@pytest.mark.parametrize('authored,expected', [(False, []), (True, ['id'])])
def test_sampled_discovery_never_supplies_source_drift_identity(authored, expected):
    import json
    from types import SimpleNamespace
    payload = {'table': {'columns': [{'column_id': 'id-column', 'column_name': 'id'}]},
        'guardrails': [{'guardrail_type': 'grain', 'is_active': True, 'rule_parameters': {'columns': ['id-column']}}] if authored else []}
    plan = SimpleNamespace(contracts_json=json.dumps({'source': {'contract_payload': payload}}))
    identity = {'table_id': 'source', 'load_strategy_parameters_json': {},
        'grain_candidates_json': {'profile_scope': 'bounded_sample', 'candidates': [{'columns': ['id']}]}}
    assert shared._source_snapshot_keys(identity, {'execution_plan': plan}) == expected


def test_snapshot_filter_keeps_invalid_legacy_rows_for_fail_closed_validation(spark_session):
    from pyspark.sql.types import StructField, StructType
    schema = StructType([StructField(field.name, field.dataType, True)
        for field in shared.processing_state_schema()])
    legacy = {'workspace_id': 'dev', 'record_id': 'checkpoint', 'record_type': 'incremental_checkpoint', 'status': 'committed'}
    snapshot = {'workspace_id': 'dev', 'record_id': 'hash', 'record_type': 'source_row_evidence', 'status': 'observed'}
    corrupt = {'workspace_id': 'dev', 'record_id': 'invalid', 'record_type': None, 'status': 'committed'}
    valid = spark_session.createDataFrame([legacy, snapshot], schema)
    assert [row['record_id'] for row in shared._processing_state_rows(valid)] == ['checkpoint']
    with pytest.raises(RuntimeError, match='invalid Processing State'):
        shared._processing_state_rows(spark_session.createDataFrame([legacy, snapshot, corrupt], schema))


@pytest.mark.parametrize("rows", [[], [(1, "a"), (2, "b")]])
def test_unchanged_snapshot_has_one_action_per_step_and_stable_fingerprint(spark_session, monkeypatch, rows):
    """Reuse the hash aggregate and avoid sample queries for absent changes."""
    import hashlib
    import json
    from pyspark.sql import functions as F

    frame = spark_session.createDataFrame(rows, "count int, value string")
    cls = type(frame)
    actions = []
    count, first, collect = cls.count, cls.first, cls.collect
    def measured_count(df):
        actions.append("count")
        return count(df)
    def measured_first(df):
        actions.append("first")
        return first(df)
    monkeypatch.setattr(cls, "count", measured_count)
    monkeypatch.setattr(cls, "first", measured_first)
    evidence, metadata = shared.source_snapshot_projection(frame, ["count"])
    assert metadata["keys"] == ["count"] and actions == ["count"]
    totals = shared._source_evidence_totals(evidence)
    assert actions == ["count", "first"]
    hashes = evidence.withColumn("_row_hash", F.sha2(F.to_json(F.struct(
        "partition_value", "content_fingerprint", "row_count")), 256))
    original = shared.row_hash_totals(hashes)
    assert totals == {"rows": len(rows), "groups": len(rows),
        "fingerprint": hashlib.sha256(json.dumps(original, sort_keys=True, default=str).encode()).hexdigest()}
    def measured_collect(df):
        actions.append("collect")
        return collect(df)
    monkeypatch.setattr(cls, "collect", measured_collect)
    actions.clear()
    result = shared.compare_source_snapshot_evidence(evidence, evidence, keyed=True)
    assert actions.count("first") == 1 and actions.count("collect") <= 1
    assert result["samples"] == {"added": [], "removed": [], "modified": []}
    assert all(result[name + "_count"] == 0 for name in result["samples"])


def test_integrity_check_keeps_fingerprint_and_rejects_invalid_groups(spark_session):
    schema = "partition_value string, content_fingerprint string, row_count long"
    for rows in ([], [("a" * 64, "b" * 64, 2)]):
        evidence = spark_session.createDataFrame(rows, schema)
        assert shared._source_evidence_totals(evidence, validate=True) == shared._source_evidence_totals(evidence)
    for row in [(None, "b" * 64, 1), ("a" * 64, "broken", 1), ("a" * 64, "b" * 64, 0)]:
        with pytest.raises(RuntimeError, match="corrupt or incomplete"):
            shared._source_evidence_totals(spark_session.createDataFrame([row], schema), validate=True)


def test_drift_releases_comparison_on_failed_sampling(spark_session, monkeypatch):
    frame = spark_session.createDataFrame([("k", "v", 1)], "partition_value string, content_fingerprint string, row_count long")
    cached = []
    cls = type(frame)
    persist = cls.persist
    def capture(df, *args, **kwargs):
        cached.append(df)
        return persist(df, *args, **kwargs)
    def fail(df, *args, **kwargs):
        raise RuntimeError("sample interrupted")
    monkeypatch.setattr(cls, "persist", capture)
    monkeypatch.setattr(cls, "orderBy", fail)
    with pytest.raises(RuntimeError, match="sample interrupted"):
        shared.compare_source_snapshot_evidence(frame, frame.limit(0), keyed=True)
    assert len(cached) == 1 and not cached[0].is_cached
