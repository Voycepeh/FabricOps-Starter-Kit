"""Exact output and materialization checks for focused Spark action reductions."""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fabricops_kit.pipeline import shared


def test_auto_frequency_selection_uses_schema_and_one_collect(spark_session, monkeypatch):
    """Exclude complex/binary columns and preserve threshold and explicit selection."""
    DataFrame = type(spark_session.range(1))
    source = spark_session.createDataFrame([], 'id long, label string, blob binary, values array<int>')
    profile = spark_session.createDataFrame([
        ('id', 100, 100), ('label', 100, 10), ('blob', 100, 1), ('values', 100, 1),
        ('missing', 100, 1)], 'COLUMN_NAME string, NON_NULL_COUNT long, DISTINCT_COUNT long')
    calls, collect = [], DataFrame.collect
    def measured(frame):
        calls.append(1)
        return collect(frame)
    monkeypatch.setattr(DataFrame, 'collect', measured)
    assert shared._selected_frequency_columns(source, profile, None, 50) == ['label']
    assert calls == [1]
    assert shared._selected_frequency_columns(source, profile, [], 50) == []
    assert shared._selected_frequency_columns(source, profile, ['id'], 50) == ['id']
    assert calls == [1]


@pytest.mark.parametrize('strategy', ['scd1', 'scd2'])
@pytest.mark.parametrize('keys,error', [([], None), ([(1, 1), (1, 2)], None),
    ([(1, 1), (1, 1)], 'duplicate business keys'), ([(None, 1)], 'null business keys'),
    ([(None, 1), (2, 2), (2, 2)], 'null business keys')])
def test_scd_validation_preserves_error_priority_in_one_action(spark_session, monkeypatch, strategy, keys, error):
    """Composite keys, empty input and null-first errors remain exact."""
    DataFrame = type(spark_session.range(1))
    frame = spark_session.createDataFrame([(a, b, 'value', datetime(2026, 1, 1)) for a, b in keys],
        'id long, part long, payload string, effective_at timestamp')
    processing = {'load_strategy': strategy, 'key_columns': ['id', 'part']}
    if strategy == 'scd2':
        processing['effective_column'] = 'effective_at'
    actions, first = [], DataFrame.first
    def measured(df):
        actions.append(1)
        return first(df)
    monkeypatch.setattr(DataFrame, 'first', measured)
    if error:
        with pytest.raises(ValueError, match=error):
            shared.validate_processing_input(frame, processing)
    else:
        shared.validate_processing_input(frame, processing)
    assert actions == [1]


@pytest.mark.parametrize('size,known', [(12, False), (0, False), (12, True)])
def test_profile_materialization_fills_all_partitions_in_one_action(spark_session, monkeypatch, size, known):
    """Read row count while freezing every cached partition and generated ID."""
    from pyspark.sql import functions as F
    DataFrame = type(spark_session.range(1))
    frame = (spark_session.range(size, numPartitions=4).withColumn('row_count', F.lit(42))
        .withColumn('profile_id', F.expr('uuid()')))
    monkeypatch.setattr(shared, 'get_store', lambda *a, **kw: SimpleNamespace(workspace_id='dev'))
    monkeypatch.setattr(shared, '_profile_snapshot_id', lambda **kw: 'snapshot')
    monkeypatch.setattr(shared, '_canonical_profiled_dataframe', lambda *a, **kw: frame)
    monkeypatch.setattr(shared, 'table_catalogue_observation', lambda *a, **kw: {'_committed_at': '2026-01-01'})
    monkeypatch.setattr(shared, '_stage_catalogue_profile_retry', lambda **kw: False)
    monkeypatch.setattr(shared, 'merge_catalogue_assets', Mock())
    cached_before = {info.id() for info in spark_session.sparkContext._jsc.sc().getRDDStorageInfo()}
    actions, count, first = [], DataFrame.count, DataFrame.first
    def measured_count(df):
        actions.append('count')
        return count(df)
    def measured_first(df):
        actions.append('first')
        return first(df)
    monkeypatch.setattr(DataFrame, 'count', measured_count)
    monkeypatch.setattr(DataFrame, 'first', measured_first)
    def publish(**kwargs):
        assert kwargs['materialized_snapshot'] == ('snapshot', size)
        assert actions == ['count' if known else 'first']
        stored = spark_session.sparkContext._jsc.sc().getRDDStorageInfo()
        owned = [info for info in stored if info.id() not in cached_before]
        if size:
            assert owned
        assert all(info.numCachedPartitions() == info.numPartitions() for info in owned)
        rows = kwargs['dataframe'].orderBy('id').collect()
        assert len(rows) == size
        assert rows == kwargs['dataframe'].orderBy('id').collect()
    monkeypatch.setattr(shared, '_replace_snapshot_rows', publish)
    observation = {'identity': {'store': 'Metadata', 'table_id': 'table'}, 'profile': frame,
        'frequency_profile': None, 'grain_candidates': [], 'row_count': 42 if known else None,
        'activities': {'standard'}, 'grain_discovery_max_columns': 2, 'source_df': None,
        'source_fields': [], 'replace_frequency': False}
    try:
        result = shared._persist_profile_observation(observation, context={'config': {}, 'scope_workspace_id': 'dev'},
            spark_session=spark_session, emit=Mock())
        assert result['row_count'] == (42 if known or size else 0)
        # Successful publication hands the cached profile to its caller, which
        # detaches rows before releasing it; failures release it in the helper.
        assert frame.is_cached
    finally:
        frame.unpersist()


@pytest.mark.parametrize('case,maximum_actions', [('exhaustive', 1), ('early', 2)])
def test_grain_batches_preserve_early_exit_and_bound_exhaustive_actions(spark_session, monkeypatch, case, maximum_actions):
    """Use exact full-data checks while avoiding an action per late candidate."""
    DataFrame = type(spark_session.range(1))
    if case == 'exhaustive':
        frame = spark_session.range(4096).selectExpr(*[f'cast(floor(id / {2 ** i}) % 2 as long) as c{i}' for i in range(6)])
    else:
        frame = spark_session.range(4096).selectExpr('id % 64 as a', 'cast(floor(id / 64) as long) as b',
            'id % 2 as c', 'id % 3 as d', 'id % 5 as e', 'id % 7 as f')
    actions, first, count = [], DataFrame.first, DataFrame.count
    def measured_first(df):
        actions.append(1)
        return first(df)
    def measured_count(df):
        actions.append(1)
        return count(df)
    monkeypatch.setattr(DataFrame, 'first', measured_first)
    monkeypatch.setattr(DataFrame, 'count', measured_count)
    result = shared._spark_profile_key_candidates(frame, None, max_columns=3, max_candidates=1)
    assert [row['columns'] for row in result] == ([] if case == 'exhaustive' else [['a', 'b']])
    assert len(actions) <= maximum_actions


@pytest.mark.parametrize('limit', [1, 2, 8])
def test_late_grain_batch_preserves_order_limits_and_null_exclusion(spark_session, limit):
    """Late matches keep combination order and never admit nullable columns."""
    frame = spark_session.range(6).selectExpr('id % 3 as a', 'id % 3 as b',
        'id % 2 as c', 'id % 2 as d', 'id % 2 as e', 'id % 2 as f',
        'case when id = 0 then cast(null as long) else id end as nullable')
    with shared.ExecutionTiming('test') as timing:
        result = shared._spark_profile_key_candidates(frame, None, max_columns=3, max_candidates=limit)
    expected = [[a, b] for a in ['a', 'b'] for b in ['c', 'd', 'e', 'f']]
    assert [row['columns'] for row in result] == expected[:limit]
    counts = timing.snapshot()['phases'][1]['counts']
    assert counts['statistical_aggregate_actions'] == 1
    assert counts['candidate_sets_checked'] >= len(result)
    assert counts['candidate_check_actions'] <= 3


def test_grain_first_candidate_uses_literal_dotted_and_backtick_names(spark_session):
    """The early-exit branch resolves identifiers exactly as the batched branch."""
    frame = spark_session.createDataFrame([(0, 0), (0, 1), (1, 0), (1, 1)], ['a.b', 'c`d'])
    result = shared._spark_profile_key_candidates(frame, None, max_columns=2, max_candidates=1)
    assert len(result) == 1
    assert result[0]['columns'] == ['a.b', 'c`d']


def test_essential_estimation_is_detached_and_full_remains_exact(spark_session):
    """One source pass supports subsequent preview, reuse and exact null statistics."""
    calls = spark_session.sparkContext.accumulator(0)

    def item(i):
        calls.add(1)
        return i, "fixed", None, {"id": i}

    frame = spark_session.createDataFrame(spark_session.sparkContext.parallelize(range(101), 2).map(item),
        "id int, label string, absent int, nested map<string,int>")
    profile = shared.build_profile_dataframe(frame, profiling_mode="essential")
    rows = {r.COLUMN_NAME: r for r in profile.collect()}
    assert calls.value == 101
    assert rows["id"].DISTINCT_COUNT is None and rows["id"].DISTINCT_PERCENT is None
    assert rows["id"].DISTINCT_RANGE and rows["id"].DISTINCT_METHOD.startswith("spark_hll")
    assert rows["label"].DISTINCT_COUNT == 1 and rows["absent"].DISTINCT_COUNT == 0
    assert rows["absent"].NULL_PERCENT == 100 and rows["nested"].DISTINCT_METHOD == "unsupported_type"
    assert profile.count() == 4 and calls.value == 101
    full = {r.COLUMN_NAME: r for r in shared.build_profile_dataframe(frame).collect()}
    assert full["id"].DISTINCT_COUNT == 101 and full["id"].DISTINCT_PERCENT == 100
    assert full["id"].MEAN == rows["id"].MEAN == 50
    assert calls.value == 202
    empty = shared.build_profile_dataframe(frame.limit(0)).first()
    assert empty.DISTINCT_COUNT == empty.NULL_COUNT == empty.ROW_COUNT == 0


def test_estimates_widen_across_boundaries_and_respect_feasible_counts():
    """Never infer a singleton from a sketch."""
    assert shared._distinct_band(100, 2345, different=True) == "51–1,000"
    assert shared._distinct_band(100, 101, different=True) == "51–101"
    assert shared._distinct_band(1, 100, different=False) == "1–5"
    assert shared._distinct_band(1, 3, different=True) == "2–3"


def test_full_wide_groups_freeze_one_input(spark_session):
    """Multiple groups share one evaluation and release their own checkpoint."""
    seen = spark_session.sparkContext.accumulator(0)

    def item(i):
        seen.add(1)
        return (i,)

    source = spark_session.createDataFrame(spark_session.sparkContext.parallelize(range(12), 2).map(item), "id int")
    frame = source.selectExpr(*[f"id % {n} as c{n}" for n in range(1, 7)])
    profile = shared.build_profile_dataframe(frame, profiling_mode="full")
    assert {row.COLUMN_NAME: row.DISTINCT_COUNT for row in profile.collect()} == {f"c{n}": n for n in range(1, 7)}
    assert seen.value == 12 and not frame.is_cached


@pytest.mark.parametrize("mode", ["essential", "full"])
def test_compact_profile_reuse(spark_session, mode):
    """Compare local selection and pinned counts with the distributed equivalents."""
    frame = spark_session.range(12).selectExpr(
        "id % 3 as a", "cast(floor(id / 3) as decimal(8,2)) as b",
        "if(id % 2 = 0, null, date '2020-01-01') as d", "1 as constant")
    metrics = {"compact_rows": None}
    profile = shared.build_profile_dataframe(frame, profiling_mode=mode, metrics=metrics)
    rows = metrics["compact_rows"]
    assert rows == tuple(row.asDict() for row in profile.collect())
    for threshold in (None, 25.0):
        assert shared._selected_frequency_columns(frame, rows, None, threshold) == (
            shared._selected_frequency_columns(frame, profile, None, threshold))
    for limit in (None, 1):
        def frequencies(known):
            return shared.build_frequency_distribution_dataframe(
                frame, columns=["b", "d"], top_n=limit, pinned_rows=known)
        native, reused = frequencies(None), frequencies(rows)
        assert native.schema == reused.schema
        assert native.collect() == reused.collect()
        assert "Join" not in reused._jdf.queryExecution().optimizedPlan().toString()
    with shared.ExecutionTiming("test") as timing:
        result = shared._spark_profile_key_candidates(frame, profile, pinned_rows=rows)
    assert [key["columns"] for key in result] == [["b", "a"]]
    counts = timing.snapshot()["phases"][1]["counts"]
    assert counts.get("statistical_aggregate_actions", 0) == int(mode == "essential")
    assert shared._spark_profile_key_candidates(frame.limit(0), profile) == []


def test_grain_only_needs_no_standard_profile(spark_session, monkeypatch):
    """Persist just the candidates and exact total, even with many constants."""
    frame = spark_session.range(4).selectExpr("id", *[f"1 as k{i}" for i in range(12)])
    monkeypatch.setattr(shared, "resolve_catalogue_table_identity", lambda *a, **kw:
        {"table_id": "t", "store": "s", "store_kind": "lakehouse", "table_name": "t"})
    monkeypatch.setattr(shared, "build_profile_dataframe", Mock(side_effect=AssertionError))
    save = Mock()
    monkeypatch.setattr(shared, "_persist_grain_candidates", save)
    result = shared.execute_table_profile(dataframe=frame, table_id="t", activities={"grain"},
        context={"config": {}, "scope_workspace_id": "dev"}, spark_session=spark_session, verbose=False)
    assert result["row_count"] == 4
    assert result["grain_candidates"][0]["columns"] == ["id"]
    save.assert_called_once()


@pytest.mark.parametrize("statuses", [[], [False], [True, True], [True, False], [True], [None], ["false"]])
def test_single_profile_requires_current_unique_parent(spark_session, monkeypatch, statuses):
    """Verify active, absent, inactive, legacy null and conflicting parents."""
    from fabricops_kit.config import metadata_schemas as schemas

    key = ("dev", "t", "TABLE")
    refs = spark_session.createDataFrame([key], ["asset_workspace_id", "table_id", "asset_type"])
    parents = spark_session.createDataFrame([("other", "t", "TABLE", True), *[(*key, v) for v in statuses]],
        "asset_workspace_id string, table_id string, asset_type string, is_active " +
        ("string" if statuses == ["false"] else "boolean"))
    read = Mock(return_value=parents)
    from importlib import import_module
    monkeypatch.setattr(import_module("fabricops_kit.io.read_lakehouse_table"), "read_lakehouse_table", read)
    monkeypatch.setattr(schemas, "metadata_table_physical_schema", lambda *a: "engineering")
    options = {"table_name": "test", "context": {"config": {}}}
    schemas._require_catalogue_assets(refs.limit(0), **options)
    read.assert_not_called()
    if statuses in ([True], [None]):
        schemas._require_catalogue_assets(refs, single_asset=key, **options)
    else:
        with pytest.raises(ValueError, match="exactly one active"):
            schemas._require_catalogue_assets(refs, single_asset=key, **options)
