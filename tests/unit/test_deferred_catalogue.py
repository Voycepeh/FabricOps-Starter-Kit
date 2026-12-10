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


def test_catalogue_batch_executes_once_and_fences_newer_observations(monkeypatch):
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
             '_committed_at': datetime(2026, 1, 1, tzinfo=UTC)} for i in range(3)]
    shared.merge_catalogue_assets(rows, context={'config': {}}, spark_session=spark, observations_only=True)
    assert spark.createDataFrame.call_count == 1
    assert len(spark.createDataFrame.call_args.args[0]) == 3
    assert len(validation.call_args.args[1]) == 3
    assert builder.execute.call_count == 1
    condition = builder.whenMatchedUpdate.call_args.kwargs['condition']
    assert 'source._committed_at >= target._committed_at' in condition
    assert 'source.item_id' in condition  # Identity conflicts still reach the guarded update.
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
