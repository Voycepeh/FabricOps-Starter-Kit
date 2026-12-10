"""Observational Catalogue batching at finalization preserves essential Run durability."""
# ruff: noqa: F811
from datetime import UTC, datetime
from unittest.mock import Mock

import pytest

from fabricops_kit.pipeline import shared
from tests.unit.test_pipeline_run_evidence import runtime  # noqa: F401


@pytest.mark.parametrize('mode', ['ungoverned', 'governed'])
def test_read_observations_wait_for_one_finalization_batch(runtime, monkeypatch, mode):
    """Reads retain durable outcomes while observation writes move off their path."""
    make, _operation, saved, writes, _failure = runtime
    plan = make(mode=mode, roles=('source', 'source'))
    merge = Mock()
    monkeypatch.setattr(shared, 'merge_catalogue_assets', merge)
    for index in range(2):
        with shared.PipelineOperation(plan, 'source', {'store': 'Bronze', 'schema': 'physical',
                'table_name': f'table{index}', 'read_mode': 'full'}) as operation:
            shared.record_table_observation({'asset_workspace_id': 'workspace', 'table_id': f'table{index}',
                'asset_type': 'TABLE', '_committed_at': datetime.now(UTC)},
                context={'execution_plan': plan}, spark_session=None)
            operation.complete([{'stage': 'Read', 'status': 'passed'}])
        assert saved[plan.plan_id]['operations'][index]['status'] == 'succeeded'
        assert not merge.called
    plan.evidence['boundary_completed'] = True
    result = shared.finalize_pipeline_run(plan)
    assert result['status'] == ('succeeded' if mode == 'governed' else 'ungoverned_completed')
    assert len(merge.call_args.args[0]) == 2 and merge.call_count == 1
    assert merge.call_args.kwargs['observations_only'] is True
    assert not plan.evidence['pending_table_observations']
    count = len(writes)
    assert shared.finalize_pipeline_run(plan) == result
    assert len(writes) == count and merge.call_count == 1


def test_failed_catalogue_finalization_retries_without_republishing_run(runtime, monkeypatch):
    """An interrupted projection retains its queue and cannot replay completed business IO."""
    make, operation, saved, writes, _failure = runtime
    plan = make(mode='ungoverned', roles=('source',))
    operation(plan, 0)
    plan.evidence['pending_table_observations'] = {('workspace', 'table0', 'TABLE'):
        {'asset_workspace_id': 'workspace', 'table_id': 'table0', 'asset_type': 'TABLE'}}
    merge = Mock(side_effect=[OSError('acknowledgement lost'), None])
    monkeypatch.setattr(shared, 'merge_catalogue_assets', merge)
    plan.evidence['boundary_completed'] = True
    with pytest.raises(RuntimeError, match='Retry finalize_pipeline') as error:
        shared.finalize_pipeline_run(plan)
    assert error.value.failed_stage == 'Catalogue finalization'
    assert saved[plan.plan_id]['status'] == 'ungoverned_completed'
    assert plan.evidence['sealed'] and plan.evidence['pending_table_observations']
    count = len(writes)
    result = shared.finalize_pipeline_run(plan)
    assert result == saved[plan.plan_id] and len(writes) == count
    assert merge.call_count == 2 and not plan.evidence['pending_table_observations']
    assert plan.evidence['catalogue_projection'] == {'status': 'published', 'row_count': 1}


def test_standalone_observation_is_published_immediately(monkeypatch):
    """Calls without an admitted operation have no future finalization boundary."""
    merge = Mock()
    monkeypatch.setattr(shared, 'merge_catalogue_assets', merge)
    row = {'asset_workspace_id': 'workspace', 'table_id': 'orders', 'asset_type': 'TABLE'}
    shared.record_table_observation(row, context={}, spark_session=None)
    merge.assert_called_once_with([row], context={}, spark_session=None)


def test_catalogue_batch_executes_once_and_fences_newer_observations(monkeypatch, spark_session):
    """Several sources use one native MERGE and cannot overwrite newer catalogue state."""
    import sys
    from types import ModuleType
    package, tables = ModuleType('delta'), ModuleType('delta.tables')
    builder = Mock()
    for name in ['alias', 'merge', 'whenMatchedUpdate', 'whenNotMatchedInsert']:
        getattr(builder, name).return_value = builder
    tables.DeltaTable = Mock()
    tables.DeltaTable.forPath.return_value = builder
    monkeypatch.setitem(sys.modules, 'delta', package)
    monkeypatch.setitem(sys.modules, 'delta.tables', tables)
    monkeypatch.setattr(shared, 'resolve_configured_lakehouse_table', lambda *a, **kw: (None, None, None, '/catalogue'))
    validation = Mock()
    monkeypatch.setattr(shared, 'validate_metadata_merge', validation)
    spark = Mock()
    rows = [{'asset_workspace_id': 'workspace', 'table_id': f'table{i}', 'asset_type': 'TABLE',
             '_committed_at': datetime(2026, 1, 1, tzinfo=UTC),
             'columns_json': [], 'last_observed_at': datetime(2026, 1, 1, tzinfo=UTC),
             'item_id': 'lakehouse', 'is_active': True} for i in range(3)]
    shared.merge_catalogue_assets(rows, context={'config': {}}, spark_session=spark, observations_only=True)
    assert spark.createDataFrame.call_count == 1
    assert len(spark.createDataFrame.call_args.args[0]) == 3
    assert len(validation.call_args.args[1]) == 3
    assert builder.execute.call_count == 1
    updates = builder.whenMatchedUpdate.call_args.kwargs['set']
    assert 'source._committed_at >= target._committed_at' in updates['_committed_at']
    assert 'source.last_observed_at >= target.last_observed_at' in updates['columns_json']
    assert 'raise_error' in updates['item_id']
    assert 'source._committed_at >= target._committed_at' in updates['is_active']
    assert '_committed_at' not in updates['columns_json']  # Newer profile audit is not a newer schema observation.
    # Execute the actual generated update expressions in Spark (no Delta runtime).
    from pyspark.sql import functions as F, types as T
    shape = T.StructType([T.StructField('_committed_at', T.TimestampType()),
        T.StructField('last_observed_at', T.TimestampType()), T.StructField('columns_json', T.StringType()),
        T.StructField('item_id', T.StringType()), T.StructField('is_active', T.BooleanType())])
    d1, d2, d3 = [datetime(2026, 1, day, tzinfo=UTC) for day in (1, 2, 3)]
    source = {'_committed_at': d2, 'last_observed_at': d2, 'columns_json': 'new',
              'item_id': 'lakehouse', 'is_active': True}
    target = {'_committed_at': d3, 'last_observed_at': d1, 'columns_json': 'old',
              'item_id': 'lakehouse', 'is_active': False}
    expression_frame = spark_session.createDataFrame([{'source': source, 'target': target}],
        T.StructType([T.StructField('source', shape), T.StructField('target', shape)]))
    observed = expression_frame.select(*[(F.unix_micros(F.expr(updates[key]))
        if key == '_committed_at' else F.expr(updates[key])).alias(key)
        for key in ('columns_json', '_committed_at', 'is_active')]).first()
    assert observed['columns_json'] == 'new'  # Later profile/audit did not observe a newer schema.
    assert observed['_committed_at'] == int(d3.timestamp() * 1_000_000)
    assert observed['is_active'] is False  # A newer administrative change is preserved.
    target['last_observed_at'] = d3
    target['columns_json'] = 'newest'
    expression_frame = spark_session.createDataFrame([{'source': source, 'target': target}],
        T.StructType([T.StructField('source', shape), T.StructField('target', shape)]))
    assert expression_frame.select(F.expr(updates['columns_json'])).first()[0] == 'newest'
    from types import SimpleNamespace
    earlier, later = datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 1, 2, tzinfo=UTC)
    old = {**rows[0], 'first_observed_at': earlier}
    key = ('workspace', 'table0', 'TABLE')
    plan = SimpleNamespace(evidence={'pending_table_observations': {key: old}})
    shared.merge_catalogue_assets([{**old, '_committed_at': later, 'first_observed_at': later}],
        context={'config': {}, 'execution_plan': plan}, spark_session=spark)
    assert not plan.evidence['pending_table_observations']
    assert spark.createDataFrame.call_args.args[0][0]['first_observed_at'] == earlier


def test_closed_public_session_retries_catalogue_only(runtime, monkeypatch):
    """The supported finalize_pipeline(session) API recovers a failed deferred flush."""
    from fabricops_kit import finalize_pipeline
    make, operation, saved, writes, _failure = runtime
    plan = make(mode='ungoverned', roles=('source',))
    operation(plan, 0)
    plan.evidence['boundary_completed'] = True
    shared.finalize_pipeline_run(plan)
    plan.evidence['pending_table_observations'] = {('workspace', 'table0', 'TABLE'):
        {'asset_workspace_id': 'workspace', 'table_id': 'table0', 'asset_type': 'TABLE'}}
    session = shared.PipelineSession(plan, None)
    session.closed = True
    merge = Mock()
    monkeypatch.setattr(shared, 'merge_catalogue_assets', merge)
    before = len(writes)
    result = finalize_pipeline(session)
    assert result['run_id'] == saved[plan.plan_id]['run_id']
    assert result['catalogue_projection']['status'] == 'published'
    assert len(writes) == before and merge.call_count == 1


def test_wall_clock_includes_metadata_finalization_without_changing_run_clock():
    """Moving work cannot make the displayed end-to-end pipeline time disappear."""
    from types import SimpleNamespace
    plan = SimpleNamespace(evidence={'_timing_started': 0, '_timing_completed': 10,
                                    '_timing_finalized': 17, '_execution_reports': []})
    report = shared.ExecutionTiming.pipeline_report(plan, {})
    assert report['duration_seconds'] == 10
    assert report['end_to_end_duration_seconds'] == 17
    assert sum(report['breakdown'].values()) == 10


def test_dry_run_has_no_catalogue_finalization_action():
    """A disabled publication does not appear as work performed in Dry Run."""
    from types import SimpleNamespace
    plan = SimpleNamespace(evidence={}, permits_persistence=False)
    with shared.ExecutionTiming('Finalization') as root:
        shared.sync_pipeline_catalogue(plan)
    assert root.children[0].status == 'disabled'


def test_deferred_failure_preserves_authoritative_write_publication_flag(runtime, monkeypatch):
    """Projection failure cannot suggest that an already published target may be replayed."""
    make, operation, saved, _writes, _failure = runtime
    plan = make(mode='ungoverned', roles=('target',))
    plan.evidence['publication_outcomes'] = {'table0': {'status': 'published'}}
    operation(plan, 0)
    plan.evidence['boundary_completed'] = True
    plan.evidence['pending_table_observations'] = {('workspace', 'table0', 'TABLE'):
        {'asset_workspace_id': 'workspace', 'table_id': 'table0', 'asset_type': 'TABLE'}}
    monkeypatch.setattr(shared, 'merge_catalogue_assets', Mock(side_effect=OSError('unavailable')))
    with pytest.raises(RuntimeError, match='do not replay') as error:
        shared.finalize_pipeline_run(plan)
    assert saved[plan.plan_id]['operations'][0]['publication_status'] == 'published'
    assert error.value.published is True and error.value.run_id == plan.plan_id


def test_cell_failure_flush_retry_keeps_failed_run_and_never_replays_writes(runtime, monkeypatch, capsys):
    """Automatic close seals failure before a retryable observational flush."""
    from types import SimpleNamespace
    from fabricops_kit import finalize_pipeline
    make, operation, saved, writes, _failure = runtime
    plan = make(mode='ungoverned', roles=('source',))
    operation(plan, 0)
    plan.evidence['pending_table_observations'] = {('workspace', 'table0', 'TABLE'):
        {'asset_workspace_id': 'workspace', 'table_id': 'table0', 'asset_type': 'TABLE'}}
    session = shared.PipelineSession(plan, None)
    merge = Mock(side_effect=[RuntimeError('temporary conflict'), None])
    monkeypatch.setattr(shared, 'merge_catalogue_assets', merge)
    original = ValueError('display failed')
    session.cell_completed(SimpleNamespace(error_in_exec=original))
    assert session.closed and plan.evidence['sealed']
    assert saved[plan.plan_id]['status'] == 'failed'
    assert plan.evidence['pending_table_observations']
    assert 'finalize_pipeline(pipeline, failed=True)' in capsys.readouterr().out
    before = len(writes)
    result = finalize_pipeline(session, failed=True)
    assert result['status'] == 'failed' and len(writes) == before
    assert not plan.evidence['pending_table_observations'] and merge.call_count == 2


@pytest.mark.parametrize('second_first', [None, datetime(2026, 1, 2, tzinfo=UTC)])
def test_repeated_reads_keep_first_observation_and_latest_schema(second_first):
    """Coalescing a physical asset preserves its earliest captured timestamp."""
    from types import SimpleNamespace
    plan = SimpleNamespace(evidence={})
    first = datetime(2026, 1, 1, tzinfo=UTC)
    later = datetime(2026, 1, 2, tzinfo=UTC)
    row = {'asset_workspace_id': 'workspace', 'table_id': 'table', 'asset_type': 'TABLE',
        'item_id': 'ITEM', 'first_observed_at': first, 'last_observed_at': first,
        'columns_json': [{'name': 'before'}]}
    token = shared._PIPELINE_OPERATION.set(plan)
    try:
        shared.record_table_observation(row, context={'execution_plan': plan}, spark_session=None)
        shared.record_table_observation({**row, 'item_id': 'item', 'first_observed_at': second_first,
            'last_observed_at': later, 'columns_json': [{'name': 'after'}]},
            context={'execution_plan': plan}, spark_session=None)
        row['columns_json'][0]['name'] = 'caller mutation'
        pending = next(iter(plan.evidence['pending_table_observations'].values()))
        assert pending['first_observed_at'] == first
        assert pending['last_observed_at'] == later
        assert pending['columns_json'] == [{'name': 'after'}]
        assert len(plan.evidence['pending_table_observations']) == 1
    finally:
        shared._PIPELINE_OPERATION.reset(token)


def test_deferred_reads_reject_conflicting_item_without_discarding_previous():
    """Batching cannot hide an earlier conflicting physical Fabric item."""
    from types import SimpleNamespace
    plan = SimpleNamespace(evidence={})
    row = {'asset_workspace_id': 'workspace', 'table_id': 'table', 'asset_type': 'TABLE', 'item_id': 'first'}
    token = shared._PIPELINE_OPERATION.set(plan)
    try:
        shared.record_table_observation(row, context={'execution_plan': plan}, spark_session=None)
        with pytest.raises(ValueError, match='different Fabric item'):
            shared.record_table_observation({**row, 'item_id': 'second'},
                context={'execution_plan': plan}, spark_session=None)
        assert next(iter(plan.evidence['pending_table_observations'].values())) == row
    finally:
        shared._PIPELINE_OPERATION.reset(token)


def test_immediate_profile_cannot_discard_pending_conflicting_item():
    """A stronger immediate observation must validate the queued asset binding."""
    from types import SimpleNamespace
    first = {'asset_workspace_id': 'workspace', 'table_id': 'table', 'asset_type': 'TABLE', 'item_id': 'first'}
    pending = {('workspace', 'table', 'TABLE'): first}
    plan = SimpleNamespace(evidence={'pending_table_observations': pending})
    spark = Mock()
    with pytest.raises(ValueError, match='different Fabric item'):
        shared.merge_catalogue_assets([{**first, 'item_id': 'second'}],
            context={'execution_plan': plan, 'config': {}}, spark_session=spark)
    spark.createDataFrame.assert_not_called()
    assert pending == {('workspace', 'table', 'TABLE'): first}


@pytest.mark.parametrize('new_observed', [None, datetime(2026, 1, 1, tzinfo=UTC)])
def test_query_or_older_observation_cannot_discard_pending_physical_schema(new_observed):
    """A query lacks authoritative schema; delayed observations keep the latest one."""
    from types import SimpleNamespace
    plan = SimpleNamespace(evidence={})
    latest = datetime(2026, 1, 2, tzinfo=UTC)
    row = {'asset_workspace_id': 'workspace', 'table_id': 'table', 'asset_type': 'TABLE',
        'columns_json': '[{"name":"physical"}]', 'last_observed_at': latest}
    token = shared._PIPELINE_OPERATION.set(plan)
    try:
        shared.record_table_observation(row, context={'execution_plan': plan}, spark_session=None)
        shared.record_table_observation({**row, 'columns_json': None if new_observed is None else '[{"name":"older"}]',
            'last_observed_at': new_observed}, context={'execution_plan': plan}, spark_session=None)
        pending = next(iter(plan.evidence['pending_table_observations'].values()))
        assert pending['columns_json'] == row['columns_json']
        assert pending['last_observed_at'] == latest
    finally:
        shared._PIPELINE_OPERATION.reset(token)
