"""Contract policy, shared scheduling, durable completion and concurrency."""
# ruff: noqa: D103
import copy
import importlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier, Lock
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fabricops_kit.pipeline import shared
from fabricops_kit.config.metadata_schemas import encode_metadata_row

REAL_HISTORY = shared.profiling_completion_history

NOW = datetime(2026, 10, 23, 9, tzinfo=UTC)


@pytest.fixture
def metadata(monkeypatch):
    lock = Lock()
    rows = {'METADATA_PIPELINE_RUN': {}, 'METADATA_DATA_PROFILED': [], 'METADATA_DATA_PROFILED_FREQUENCY': []}
    def context(run_id='A', **overrides):
        return {'config': {}, 'scope_workspace_id': 'dev', '_pipeline_identities': {
            'orders': {'table_id': 'orders', 'store': 'Bronze', 'schema': 'demo', 'table_name': 'orders'}},
            '_pipeline_contracts': {'orders': None},
            'execution_plan': SimpleNamespace(plan_id=run_id, permits_persistence=True, evidence={"profiling_configuration": {}}), **overrides}
    monkeypatch.setattr(shared, 'resolve_fabric_context', lambda context=None: (context['config'], context['scope_workspace_id'], context))
    monkeypatch.setattr(shared, 'pipeline_physical_bindings', lambda identities, config, workspace_id: {
        table_id: {'asset_workspace_id': config.get('workspace', 'workspace'), 'item_id': config.get('item', 'lakehouse'),
                   'kind': 'lakehouse', 'schema': identity['schema'], 'table_name': identity['table_name']}
        for table_id, identity in identities.items()})
    history_reads = []
    def history(table_id, *, context, activity=None, **kwargs):
        history_reads.append(activity)
        key, _descriptor = shared.profiling_context_key(table_id, context=context)
        result_ids = {kind: {row['profile_snapshot_id'] for row in rows[table]
                            if row['table_id'] == table_id and row['asset_workspace_id'] == context['scope_workspace_id']}
                      for kind, table in [('standard', 'METADATA_DATA_PROFILED'), ('frequency', 'METADATA_DATA_PROFILED_FREQUENCY')]}
        completed = {}
        for run in rows['METADATA_PIPELINE_RUN'].values():
            if run['workspace_id'] != context['scope_workspace_id']:
                continue
            for event in run.get('profiling', []):
                kind = event['activity']
                requested = shared.validate_pipeline_profiling(context['execution_plan'].evidence.get('profiling_configuration'))['profiling_max_rows']
                scope = event.get('profile_scope')
                if scope not in (None, 'full_table') and not (scope == 'bounded_selection' and requested is not None and event.get('profiling_max_rows', 0) >= requested):
                    continue
                if event.get('context_key') != key or event['status'] != 'passed' or not event.get('results_persisted'):
                    continue
                if activity is not None and kind not in ((activity,) if isinstance(activity, str) else activity):
                    continue
                if kind != 'grain' and not (kind == 'frequency' and event.get('empty_result')) and event.get('profile_snapshot_id') not in result_ids[kind]:
                    continue
                if event.get('completed_at', '') > completed.get(kind, {}).get('last_success', ''):
                    completed[kind] = {'last_success': event['completed_at']}
        return completed
    monkeypatch.setattr(shared, 'profiling_completion_history', history)
    def persist(plan, **kwargs):
        if plan.permits_persistence:
            with lock:
                rows['METADATA_PIPELINE_RUN'][plan.plan_id] = {
                    'run_id': plan.plan_id, 'execution_mode': getattr(plan, 'execution_mode', 'live'), 'workspace_id': next((outcome['workspace_id'] for outcome in plan.evidence.get('profiling', [])), 'dev'), 'profiling': copy.deepcopy(plan.evidence.get('profiling', []))}
    monkeypatch.setattr(shared, 'persist_pipeline_run', persist)
    def execute(*, table_id, context, activities, **kwargs):
        activity = next(iter(activities))
        if shared.persistence_permitted(context) and activity != 'grain':
            table = 'METADATA_DATA_PROFILED' if activity == 'standard' else 'METADATA_DATA_PROFILED_FREQUENCY'
            with lock:
                rows[table].append({'table_id': table_id, 'asset_workspace_id': context['scope_workspace_id'],
                                    'profile_snapshot_id': context['_profile_snapshot_id']})
        return {'row_count': 100}
    profiler = Mock(side_effect=execute)
    monkeypatch.setattr(shared, 'execute_table_profile', profiler)
    return SimpleNamespace(context=context(), make_context=context, rows=rows,
                           profiler=profiler, execute=execute, history_reads=history_reads)


def test_independent_defaults_and_validation():
    configuration = shared.validate_pipeline_profiling()
    assert configuration == {"profiling_mode": "full", "profiling_interval_days": 1,
        "profiling_max_rows": None, "preview_rows": 1000, "grain_discovery_enabled": False, "frequency_enabled": False,
        "data_sample_enabled": False, "sensitivity_assessment_enabled": False}
    for name in ('profiling_interval_days', 'profiling_max_rows'):
        for value in (0, -1, True, 1.2, '1'):
            with pytest.raises(ValueError, match='positive integer'):
                shared.validate_pipeline_profiling({name: value})
    for name in ('profiling_enabled',):
        for value in (0, 1, None, 'true'):
            with pytest.raises(ValueError, match='Invalid pipeline'):
                shared.validate_pipeline_profiling({name: value})


@pytest.mark.parametrize('frequency', ['every', 'first', 'interval'])
@pytest.mark.parametrize('trigger', ['read', 'write', 'read_or_write'])
def test_all_schedule_combinations(frequency, trigger):
    settings = {'frequency': frequency, 'trigger': trigger, **({'days': 2} if frequency == 'interval' else {})}
    for operation in ('read', 'write'):
        matching = trigger in (operation, 'read_or_write')
        assert shared.profiling_due(settings, {}, operation, NOW) is matching
        recent = {'last_success': (NOW - timedelta(days=1)).isoformat()}
        assert shared.profiling_due(settings, recent, operation, NOW) is (matching and frequency == 'every')
        older = {'last_success': (NOW - timedelta(days=2)).isoformat()}
        assert shared.profiling_due(settings, older, operation, NOW) is (matching and frequency != 'first')


def test_opt_in_activities_share_history_and_sample_only_standard(metadata):
    options = dict(grain_discovery_enabled=True, frequency_enabled=True, data_sample_enabled=True)
    for operation in ('read', 'write'):
        context = metadata.make_context(operation)
        context['execution_plan'].evidence['profiling_configuration'] = options
        shared.schedule_table_profiling('orders', operation, context=context)
    calls = metadata.profiler.call_args_list
    assert len(calls) == 3
    assert {next(iter(c.kwargs['activities'])): c.kwargs['data_sample_enabled'] for c in calls} == {
        'standard': True, 'grain': False, 'frequency': False}


def test_shared_history_survives_a_new_pipeline_and_process(metadata):
    shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    assert metadata.profiler.call_count == 1
    metadata.profiler.reset_mock()
    other = metadata.make_context('other-pipeline')
    result = shared.schedule_table_profiling('orders', 'write', context=other)
    metadata.profiler.assert_not_called()
    assert result['activities']['standard']['reason'] == 'interval_not_elapsed'
    assert result['activities']['grain']['reason'] == 'disabled'
    assert len(metadata.rows['METADATA_PIPELINE_RUN']) == 2


def test_profiling_never_reads_or_updates_pipeline_registry(metadata, monkeypatch):
    activation = importlib.import_module('fabricops_kit.activated_pipeline.shared')
    read = Mock(side_effect=AssertionError('profiling must not read the Registry'))
    commit = Mock(side_effect=AssertionError('profiling must not update the Registry'))
    monkeypatch.setattr(activation, 'read_registry', read)
    monkeypatch.setattr(activation, 'mutate_metadata', commit)
    result = shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    assert result['status'] == 'passed'
    read.assert_not_called()
    commit.assert_not_called()


def test_environment_and_physical_destinations_are_independent(metadata):
    shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    for index, overrides in enumerate(({'scope_workspace_id': 'prod'}, {'config': {'workspace': 'other'}}, {'config': {'item': 'other'}},
        {'_pipeline_identities': {'orders': {**metadata.context['_pipeline_identities']['orders'], 'schema': 'other'}}},
        {'_pipeline_identities': {'orders': {**metadata.context['_pipeline_identities']['orders'], 'table_name': 'other'}}})):
        shared.schedule_table_profiling('orders', 'read', context=metadata.make_context(str(index), **overrides))
    assert metadata.profiler.call_count == 6


def test_concurrent_due_runs_publish_isolated_consistent_snapshots(metadata):
    barriers = {activity: Barrier(2) for activity in shared.PROFILING_ACTIVITIES}
    def execute(**kwargs):
        activity = next(iter(kwargs['activities']))
        barriers[activity].wait(timeout=5)
        return metadata.execute(**kwargs)
    metadata.profiler.side_effect = execute
    contexts = [metadata.make_context(f'concurrent-{index}') for index in range(2)]
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(
            lambda context: shared.schedule_table_profiling('orders', 'read', context=context), contexts))
    assert all(result['status'] == 'passed' for result in results)
    summaries = metadata.rows['METADATA_DATA_PROFILED']
    frequencies = metadata.rows['METADATA_DATA_PROFILED_FREQUENCY']
    assert len(summaries) == 2 and not frequencies
    assert len({row['profile_snapshot_id'] for row in summaries}) == 2
    for context in contexts:
        passed = [event for event in context['execution_plan'].evidence['profiling'] if event['status'] == 'passed']
        assert len(passed) == 1 and all(event['completed_at'] for event in passed)
    retry = shared.schedule_table_profiling('orders', 'read', context=metadata.make_context('after-concurrency'))
    assert all(outcome['status'] == 'skipped' for outcome in retry['activities'].values())


def test_failure_after_results_persist_does_not_consume_interval(metadata):
    def fail(**kwargs):
        metadata.execute(**kwargs)
        raise RuntimeError('after persistence')
    metadata.profiler.side_effect = fail
    with pytest.raises(RuntimeError, match='after persistence'):
        shared.schedule_table_profiling('orders', 'write', context=metadata.context)
    assert metadata.rows['METADATA_DATA_PROFILED']
    assert shared.profiling_completion_history('orders', context=metadata.context) == {}
    assert metadata.context['execution_plan'].evidence['profiling'][-1]['status'] == 'failed'
    metadata.profiler.side_effect = metadata.execute
    retry = shared.schedule_table_profiling('orders', 'write', context=metadata.make_context('retry'))
    assert retry['activities']['standard']['status'] == 'passed'


def test_later_failure_preserves_earlier_success(metadata):
    shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    other = metadata.make_context('next', config={'item': 'changed'})
    metadata.profiler.side_effect = RuntimeError('profile failed')
    with pytest.raises(RuntimeError, match='profile failed'):
        shared.schedule_table_profiling('orders', 'read', context=other)
    assert set(shared.profiling_completion_history('orders', context=metadata.context)) == {'standard'}
    assert other['execution_plan'].evidence['profiling'][-1]['status'] == 'failed'


def test_result_rows_are_required_for_nonempty_completion(metadata):
    shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    metadata.rows['METADATA_DATA_PROFILED'].clear()
    metadata.rows['METADATA_DATA_PROFILED_FREQUENCY'].clear()
    assert not shared.profiling_completion_history('orders', context=metadata.context)


def test_deferred_scope_never_reads_history_or_source(metadata):
    result = shared.schedule_table_profiling('orders', 'read', context={**metadata.context, '_defer_profile': True})
    assert result['reason'] == 'deferred_to_profile_table'
    assert not metadata.history_reads
    metadata.profiler.assert_not_called()


def test_read_only_testing_does_not_consume_schedule(metadata):
    metadata.context['execution_plan'].permits_persistence = False
    result = shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    assert result['persistence_status'] == 'disabled' and result['row_count'] == 100
    assert not metadata.rows['METADATA_PIPELINE_RUN']
    metadata.profiler.assert_called_once()
    assert metadata.profiler.call_args.kwargs['activities'] == {'standard'}


@pytest.mark.parametrize(
    ('mode', 'permits_persistence', 'expected_persisted'),
    [('dry_run', False, False), ('ungoverned', True, True), ('governed', True, True)],
)
def test_profiling_execution_modes_compute_and_persist_as_required(
    metadata, mode, permits_persistence, expected_persisted
):
    context = metadata.make_context(mode)
    context['execution_plan'].permits_persistence = permits_persistence
    context['execution_plan'].execution_mode = mode
    if mode == 'governed':
        with pytest.raises(RuntimeError, match="signed-in Fabric"):
            shared.schedule_table_profiling('orders', 'read', context=context)
        metadata.profiler.assert_not_called()
        return
    result = shared.schedule_table_profiling('orders', 'read', context=context)
    assert result['status'] == 'passed'
    if mode == 'dry_run':
        metadata.profiler.assert_called_once()
        assert result['persistence_status'] == 'disabled'
        assert not metadata.rows['METADATA_PIPELINE_RUN']
    else:
        assert metadata.profiler.call_count == 1
        assert context['execution_plan'].plan_id in metadata.rows['METADATA_PIPELINE_RUN']
    assert bool(metadata.rows['METADATA_DATA_PROFILED']) is expected_persisted
    assert not metadata.rows['METADATA_DATA_PROFILED_FREQUENCY']


def test_contract_owned_policy_has_no_execution_authority(metadata):
    metadata.context['_pipeline_contracts']['orders'] = {'contract_payload_json': json.dumps({
        'profiling': {'standard': {'frequency': 'every', 'trigger': 'write'}}})}
    original = copy.deepcopy(metadata.context['_pipeline_contracts'])
    shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    assert metadata.profiler.call_count == 1
    shared.schedule_table_profiling('orders', 'write', context=metadata.context)
    assert metadata.profiler.call_count == 1
    assert metadata.context['_pipeline_contracts'] == original


def test_multiple_tables_keep_independent_outcomes_in_one_run(metadata):
    metadata.context['_pipeline_identities']['customers'] = {'table_id': 'customers', 'store': 'Bronze', 'schema': 'demo', 'table_name': 'customers'}
    shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    shared.schedule_table_profiling('customers', 'write', context=metadata.context)
    assert len(metadata.rows['METADATA_PIPELINE_RUN']) == 1
    saved = metadata.rows['METADATA_PIPELINE_RUN']['A']['profiling']
    passed = [outcome for outcome in saved if outcome['status'] == 'passed']
    assert len(passed) == 2 and {outcome['table_id'] for outcome in passed} == {'orders', 'customers'}
    assert all(outcome['physical']['table_name'] == outcome['table_id'] for outcome in passed)


@pytest.mark.parametrize('activity', ['standard','grain','frequency','grain_frequency'])
def test_real_profiler_activities_publish_independent_metadata(activity,spark_session,monkeypatch):
    """Calculate real Spark profiles while observing each physical mutation boundary."""
    module=importlib.import_module('fabricops_kit.pipeline.shared')
    frame=spark_session.createDataFrame([(1,'A'),(2,'A'),(3,'B')],['id','category'])
    identity={'table_id':'orders','store':'Bronze','schema':'demo','table_name':'orders','store_kind':'lakehouse'}
    monkeypatch.setattr(module,'resolve_catalogue_table_identity',lambda *args,**kwargs:dict(identity))
    reader=Mock(return_value=frame)
    monkeypatch.setattr(module,'read_lakehouse_table',reader)
    monkeypatch.setattr(module,'_profile_snapshot_id',lambda **kwargs:'claim-snapshot')
    # Keep aggregate/distribution/grain calculations real, replace metadata transport.
    monkeypatch.setattr(module,'_canonical_profiled_dataframe',lambda profile,**kwargs: profile.withColumnRenamed('ROW_COUNT','row_count'))
    monkeypatch.setattr(module,'_frequency_metadata_dataframe',lambda frequency,**kwargs:frequency)
    monkeypatch.setattr(module, 'table_catalogue_observation', lambda *a, **kw: {"_committed_at": None})
    monkeypatch.setattr(module, 'get_store', lambda *a, **kw: Mock(workspace_id="dev"))
    spies={}
    for name in ['_replace_snapshot_rows','_replace_frequency_rows','merge_catalogue_assets','_persist_grain_candidates','_stage_catalogue_profile_retry','_require_catalogue_assets']:
        spies[name]=Mock(return_value=False)
        monkeypatch.setattr(module,name,spies[name])
    result=module.execute_table_profile(table_id='orders',context={'config':{},'scope_workspace_id':'dev'},
        spark_session=spark_session,frequency_columns=['category'],activities={'grain', 'frequency'} if activity == 'grain_frequency' else {activity},verbose=False)
    assert reader.call_args.kwargs['table_id']=='orders' and result['row_count']==3
    assert spies['_replace_snapshot_rows'].called is (activity=='standard')
    assert spies['merge_catalogue_assets'].called is (activity=='standard')
    assert spies['_persist_grain_candidates'].called is (activity in {'grain', 'grain_frequency'})
    assert spies['_replace_frequency_rows'].called is (activity in {'frequency', 'grain_frequency'})
    if activity in {'frequency', 'grain_frequency'}:
        rows=spies['_replace_frequency_rows'].call_args.kwargs['frequency_df'].collect()
        assert rows and all(row.profile_id is None for row in rows)
    if result.get('profile') is not None:
        result['profile'].unpersist()




def test_run_commit_failure_does_not_leave_in_memory_success_as_durable_history(metadata, monkeypatch):
    def persist(plan, **kwargs):
        if any(event['status'] == 'passed' for event in plan.evidence.get('profiling', [])):
            plan.evidence['persistence_failed'] = True
            raise RuntimeError('run commit failed')
        metadata.rows['METADATA_PIPELINE_RUN'][plan.plan_id] = {
            'workspace_id': 'dev', 'profiling': copy.deepcopy(plan.evidence.get('profiling', []))}
    monkeypatch.setattr(shared, 'persist_pipeline_run', persist)
    with pytest.raises(RuntimeError, match='run commit failed'):
        shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    assert metadata.rows['METADATA_DATA_PROFILED']
    assert shared.profiling_completion_history('orders', context=metadata.context) == {}


def test_no_publication_records_all_skips_without_registry_updates(metadata):
    result = shared.skip_table_profiling('orders', 'write', 'No successful publication', context=metadata.context)
    assert len(result['activities']) == 3
    assert shared.profiling_completion_history('orders', context=metadata.context) == {}


def test_failed_completion_journal_releases_cached_output(metadata, monkeypatch):
    cached = Mock()
    def execute(**kwargs): return {**metadata.execute(**kwargs), 'profile': cached}
    metadata.profiler.side_effect = execute
    def fail_passed(plan, **kwargs):
        if plan.evidence.get('profiling', [{}])[-1].get('status') == 'passed':
            plan.evidence['persistence_failed'] = True
            raise RuntimeError('journal unavailable')
    monkeypatch.setattr(shared, 'persist_pipeline_run', fail_passed)
    with pytest.raises(RuntimeError, match='journal unavailable'):
        shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    cached.unpersist.assert_called_once_with()
    assert shared.profiling_completion_history('orders', context=metadata.context) == {}


def test_failed_journal_write_cannot_leak_into_a_later_snapshot(metadata, monkeypatch):
    persist = shared.persist_pipeline_run
    failed = []
    def fail_once(plan, **kwargs):
        if not failed and plan.evidence.get('profiling', [{}])[-1].get('status') == 'passed':
            failed.append(True)
            plan.evidence['persistence_failed'] = True
            raise RuntimeError('journal commit failed')
        return persist(plan, **kwargs)
    monkeypatch.setattr(shared, 'persist_pipeline_run', fail_once)
    with pytest.raises(RuntimeError, match='journal commit failed'):
        shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    shared.persist_pipeline_run(metadata.context['execution_plan'])
    assert shared.profiling_completion_history('orders', context=metadata.context) == {}
    assert not any(event['status'] == 'passed' for event in metadata.context['execution_plan'].evidence['profiling'])


def test_scheduler_checks_history_once_per_activity_and_not_for_mismatched_triggers(metadata):
    shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    assert metadata.history_reads == ['standard']
    metadata.history_reads.clear()
    metadata.context['execution_plan'].evidence['profiling_configuration']['profiling_mode'] = None
    shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    assert metadata.history_reads == []


@pytest.mark.parametrize('activity', [None, 'standard', 'grain', 'frequency', ('standard', 'frequency'), ('grain', 'frequency')])
def test_history_filters_and_aggregates_in_spark(metadata, spark_session, monkeypatch, activity):
    shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    completed = shared.profiling_completion_history('orders', context=metadata.context)
    metadata.rows['METADATA_PIPELINE_RUN']['unrelated'] = {
        'run_id': 'unrelated', 'execution_mode': 'live', 'workspace_id': 'dev', 'profiling': [
            {'context_key': 'other-destination', 'activity': 'standard', 'status': 'passed',
             'results_persisted': True, 'profile_snapshot_id': 'other-snapshot', 'completed_at': '2099-01-01T00:00:00+00:00'},
            {'context_key': shared.profiling_context_key('orders', context=metadata.context)[0],
             'activity': 'standard', 'status': 'passed', 'results_persisted': True,
             'profile_snapshot_id': 'missing-snapshot', 'completed_at': '2099-01-01T00:00:00+00:00'}]}
    metadata.rows['METADATA_PIPELINE_RUN']['test-observation'] = {
        'run_id': 'test-observation', 'execution_mode': 'testing', 'workspace_id': 'dev', 'profiling': [
            {**event, 'completed_at': '2099-01-01T00:00:00+00:00'}
            for event in metadata.rows['METADATA_PIPELINE_RUN']['A']['profiling'] if event['status'] == 'passed']}
    metadata.rows['METADATA_DATA_PROFILED'].append({'table_id': 'orders', 'asset_workspace_id': 'dev', 'profile_snapshot_id': 'other-snapshot'})
    tables = {table: spark_session.createDataFrame(
        [encode_metadata_row(table, row) for row in rows.values()] if isinstance(rows, dict) else rows,
        'run_id string, execution_mode string, workspace_id string, profiling string' if table == 'METADATA_PIPELINE_RUN'
        else 'table_id string, asset_workspace_id string, profile_snapshot_id string')
        for table, rows in metadata.rows.items()}
    reads = []
    def reader(table, **kwargs):
        reads.append(table)
        return tables[table]
    monkeypatch.setattr(shared, 'read_lakehouse_table', reader)
    monkeypatch.setattr(shared, 'metadata_table_physical_schema', lambda *args: 'engineering')
    DataFrame = type(spark_session.range(1))
    collect = DataFrame.collect
    plans = []
    def collect_plan(frame):
        plans.append(frame._jdf.queryExecution().optimizedPlan().toString())
        return collect(frame)
    monkeypatch.setattr(DataFrame, 'collect', collect_plan)
    actual = REAL_HISTORY('orders', context=metadata.context, spark_session=spark_session, activity=activity)
    assert len(plans) == 1
    assert sum('LogicalRDD [run_id' in line for line in plans[0].splitlines()) == 1
    expected = (completed if activity is None else {kind: completed[kind] for kind in ((activity,) if isinstance(activity, str) else activity) if kind in completed})
    assert {kind: {"last_success": row["last_success"]} for kind, row in actual.items()} == expected
    for kind, row in actual.items():
        assert row["profile_scope"] == "full_table"
        assert row["profiling_max_rows"] is None
        if kind == "grain":
            assert row["profile_snapshot_id"] is None
        else:
            assert row["profile_snapshot_id"]
    selected = shared.PROFILING_ACTIVITIES if activity is None else (activity,) if isinstance(activity, str) else activity
    assert len(reads) == 1 + int('standard' in selected) + int('frequency' in selected)


def test_test_activity_selection_and_supplied_frame_do_not_override_policy(metadata):
    """Combined Test work honors each frozen trigger and uses the prepared input."""
    metadata.context['execution_plan'].permits_persistence = False
    metadata.context['execution_plan'].evidence['profiling_configuration']['profiling_mode'] = None
    frame = object()
    result = shared.schedule_table_profiling('orders', 'write', dataframe=frame, context=metadata.context)
    metadata.profiler.assert_not_called()
    assert not metadata.history_reads
    assert result['activities']['standard']['status'] == 'skipped'


def test_persistent_full_read_reuses_supplied_source_frame(metadata):
    """Due persistent profiling must not reopen an already supplied complete source."""
    frame = object()
    shared.schedule_table_profiling('orders', 'read', dataframe=frame, context=metadata.context)
    assert metadata.profiler.call_count == 1
    assert all(call.kwargs['dataframe'] is frame for call in metadata.profiler.call_args_list)


def test_not_due_profiling_does_not_scan_source(metadata):
    """A repeated restricted read cannot consume scans when all activities are current."""
    shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    metadata.profiler.reset_mock()
    result = shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    metadata.profiler.assert_not_called()
    assert all(activity['status'] == 'skipped' for activity in result['activities'].values())


@pytest.mark.parametrize('mode', ['essential', 'full', None])
def test_pipeline_profiles_only_statistics(metadata, mode):
    metadata.context['execution_plan'].evidence['profiling_configuration'] = {'profiling_mode': mode}
    result = shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    expected = {'standard'} if mode == 'full' else set()
    assert {next(iter(call.kwargs['activities'])) for call in metadata.profiler.call_args_list} == expected
    assert {kind for kind, outcome in result['activities'].items() if outcome['status'] == 'passed'} == expected


def test_each_pipeline_applies_its_own_interval_to_shared_completion(metadata):
    shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    instant = (datetime.now(UTC) - timedelta(days=2)).isoformat()
    for event in metadata.rows['METADATA_PIPELINE_RUN']['A']['profiling']:
        if event['status'] == 'passed':
            event['completed_at'] = instant
    metadata.profiler.reset_mock()
    slow = metadata.make_context('weekly')
    slow['execution_plan'].evidence['profiling_configuration']['profiling_interval_days'] = 7
    shared.schedule_table_profiling('orders', 'read', context=slow)
    metadata.profiler.assert_not_called()
    daily = metadata.make_context('daily')
    shared.schedule_table_profiling('orders', 'write', context=daily)
    assert [call.kwargs['activities'] for call in metadata.profiler.call_args_list] == [{'standard'}]


@pytest.mark.parametrize('persistent', [True, False])
def test_bounded_counts_cannot_be_reported_as_physical_totals(metadata, persistent):
    plan = metadata.context['execution_plan']
    plan.permits_persistence = persistent
    plan.evidence['profiling_configuration']['profiling_max_rows'] = 100
    result = shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    assert result['row_count'] is None
    assert result['profiled_row_count'] == 100
    assert result['profile_scope'] == 'bounded_selection'
    for call in metadata.profiler.call_args_list:
        assert call.kwargs['context']['_profile_scope'] == {
            'profile_scope': 'bounded_selection', 'profiling_max_rows': 100, 'profiling_mode': 'full'}
    if persistent:
        passed = [event for event in metadata.rows['METADATA_PIPELINE_RUN']['A']['profiling'] if event['status'] == 'passed']
        assert all(event['profile_scope'] == 'bounded_selection' and event['profiling_max_rows'] == 100 for event in passed)
    else:
        assert not metadata.rows['METADATA_PIPELINE_RUN']


@pytest.mark.parametrize('kind', ['lakehouse', 'warehouse'])
def test_bounded_selection_limits_real_computation_and_labels_saved_metrics(kind, spark_session, monkeypatch):
    module = importlib.import_module('fabricops_kit.pipeline.shared')
    frame = spark_session.createDataFrame([(1, 'A'), (2, 'A'), (3, 'B'), (4, 'B')], ['id', 'category'])
    identity = {'table_id': 'orders', 'store': 'Bronze', 'schema': 'demo', 'table_name': 'orders', 'store_kind': kind}
    monkeypatch.setattr(module, 'resolve_catalogue_table_identity', lambda *a, **kw: dict(identity))
    monkeypatch.setattr(module, 'read_lakehouse_table', Mock(return_value=frame))
    warehouse = Mock(return_value=frame.limit(2))
    monkeypatch.setattr(module, 'read_warehouse_query', warehouse)
    monkeypatch.setattr(module, '_warehouse_profile_dataframes', Mock(side_effect=AssertionError('full-table pushdown is forbidden for bounded work')))
    def persist(observation, *, context, **kwargs):
        stats = observation['profile'].collect()
        assert all(row.ROW_COUNT == 2 for row in stats)
        assert {row.VALUE for row in observation['frequency_profile'].collect()} == {'A'}
        assert all(candidate['row_count'] == 2 for candidate in observation['grain_candidates'])
        canonical = module._canonical_profiled_dataframe(observation['profile'], config={}, active_workspace_id='dev',
            runtime_context={**context, 'table_name': 'orders'}, workspace_id='dev', table_id='orders', profile_snapshot_id='bounded')
        rows = canonical.collect()
        assert all(row.profile_scope == 'bounded_selection' and row.profiling_max_rows == 2 and row.row_count == 2 for row in rows)
        frequencies = module._frequency_metadata_dataframe(observation['frequency_profile'], profiled_df=canonical,
            table_id='orders', config={}, active_workspace_id='dev', runtime_context=context).collect()
        assert all(row.profile_scope == 'bounded_selection' and row.profiling_max_rows == 2 and row.profiled_row_count == 2 for row in frequencies)
        return {'row_count': 2}
    monkeypatch.setattr(module, '_persist_profile_observation', persist)
    monkeypatch.setattr(module, '_audit_literal_columns', lambda **kwargs: {name: __import__('pyspark.sql.functions', fromlist=['lit']).lit(None).cast('timestamp' if name == '_committed_at' else 'string') for name in module.PROFILED_COLUMNS if name.startswith('_')})
    result = module.execute_table_profile(table_id='orders', context={'config': {}, 'scope_workspace_id': 'dev',
        '_profile_scope': {'profile_scope': 'bounded_selection', 'profiling_max_rows': 2}},
        spark_session=spark_session, activities={'standard', 'grain', 'frequency'}, verbose=False)
    assert result['row_count'] == 2
    if kind == 'warehouse':
        assert warehouse.call_args.args[0] == 'SELECT TOP (2) * FROM [demo].[orders]'


@pytest.mark.parametrize('persistent', [True, False])
@pytest.mark.parametrize('verbose', [True, False])
@pytest.mark.parametrize('state', ['due', 'disabled', 'not_due'])
def test_scope_output_only_for_verbose_due_work(metadata, capsys, persistent, verbose, state):
    if state == 'not_due':
        shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    if state == 'disabled':
        metadata.context['execution_plan'].evidence['profiling_configuration'] = {
            'profiling_mode': None}
    metadata.context['execution_plan'].permits_persistence = persistent
    capsys.readouterr()
    shared.schedule_table_profiling('orders', 'read', context=metadata.context, verbose=verbose)
    output = capsys.readouterr().out
    assert output.count('Profiling scope') == (1 if state == 'due' and verbose else 0)


@pytest.mark.parametrize('first_limit,next_limit,expected_runs', [
    (100, None, 2), (100, 1000, 2), (100, 50, 1), (100, 100, 1), (None, 100, 1), (None, None, 1)])
def test_scope_switching_does_not_suppress_stronger_requests(metadata, first_limit, next_limit, expected_runs):
    metadata.context['execution_plan'].evidence['profiling_configuration']['profiling_max_rows'] = first_limit
    shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    other = metadata.make_context('second-pipeline')
    other['execution_plan'].evidence['profiling_configuration']['profiling_max_rows'] = next_limit
    shared.schedule_table_profiling('orders', 'write', context=other)
    assert metadata.profiler.call_count == expected_runs
    assert len(metadata.rows['METADATA_DATA_PROFILED']) == expected_runs
    assert not metadata.rows['METADATA_DATA_PROFILED_FREQUENCY']


@pytest.mark.parametrize('requested_limit,eligible', [(None, False), (101, False), (100, True), (50, True)])
@pytest.mark.parametrize('mode', ['essential', 'full'])
def test_real_history_filters_bounded_completion_scope_in_spark(metadata, spark_session, monkeypatch, requested_limit, eligible, mode):
    """Filter before MAX so a newer sample cannot hide an older complete snapshot."""
    metadata.context['execution_plan'].evidence['profiling_configuration'].update(profiling_max_rows=100, profiling_mode='full')
    shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    for event in metadata.rows['METADATA_PIPELINE_RUN']['A']['profiling']:
        event['profiling_mode'] = 'essential'  # Historical completion from an earlier pipeline.
    tables = {table: spark_session.createDataFrame(
        [encode_metadata_row(table, row) for row in rows.values()] if isinstance(rows, dict) else rows,
        'run_id string, execution_mode string, workspace_id string, profiling string' if table == 'METADATA_PIPELINE_RUN'
        else 'table_id string, asset_workspace_id string, profile_snapshot_id string')
        for table, rows in metadata.rows.items()}
    metadata.context['execution_plan'].evidence['profiling_configuration']['profiling_max_rows'] = requested_limit
    monkeypatch.setattr(shared, 'read_lakehouse_table', lambda table, **kwargs: tables[table])
    monkeypatch.setattr(shared, 'metadata_table_physical_schema', lambda *a: 'engineering')
    metadata.context['execution_plan'].evidence['profiling_configuration']['profiling_mode'] = mode
    history = REAL_HISTORY('orders', context=metadata.context, spark_session=spark_session, activity='standard')
    assert bool(history) is (eligible and mode == "essential")


def test_newer_sample_does_not_replace_latest_full_completion_for_history(metadata, spark_session, monkeypatch):
    shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    earlier = (datetime.now(UTC) - timedelta(days=2)).isoformat()
    sample_events = []
    for event in metadata.rows['METADATA_PIPELINE_RUN']['A']['profiling']:
        if event['status'] == 'passed':
            event['completed_at'] = earlier
            sample_events.append({**event, 'profile_scope': 'bounded_selection', 'profiling_max_rows': 100,
                'completed_at': datetime.now(UTC).isoformat(), 'profile_snapshot_id': 'sample-' + event['activity']})
            if event['activity'] != 'grain':
                table = 'METADATA_DATA_PROFILED' if event['activity'] == 'standard' else 'METADATA_DATA_PROFILED_FREQUENCY'
                metadata.rows[table].append({'table_id': 'orders', 'asset_workspace_id': 'dev',
                    'profile_snapshot_id': 'sample-' + event['activity']})
    metadata.rows['METADATA_PIPELINE_RUN']['sample'] = {
        'run_id': 'sample', 'workspace_id': 'dev', 'execution_mode': 'live', 'profiling': sample_events}
    tables = {table: spark_session.createDataFrame(
        [encode_metadata_row(table, row) for row in rows.values()] if isinstance(rows, dict) else rows,
        'run_id string, execution_mode string, workspace_id string, profiling string' if table == 'METADATA_PIPELINE_RUN'
        else 'table_id string, asset_workspace_id string, profile_snapshot_id string')
        for table, rows in metadata.rows.items()}
    monkeypatch.setattr(shared, 'read_lakehouse_table', lambda table, **kwargs: tables[table])
    monkeypatch.setattr(shared, 'metadata_table_physical_schema', lambda *a: 'engineering')
    history = REAL_HISTORY('orders', context=metadata.context, spark_session=spark_session)
    assert {value['last_success'] for value in history.values()} == {earlier}
    assert shared.profiling_due(shared.pipeline_profiling_policy(context=metadata.context)['standard'],
        history['standard'], 'read', datetime.now(UTC))


@pytest.mark.parametrize("operation,role", [("read", "source"), ("write", "target")])
def test_table_profile_passes_run_and_role_and_typed_asset_fields(metadata, operation, role):
    shared.schedule_table_profiling("orders", operation, context=metadata.context)
    for call in metadata.profiler.call_args_list:
        context = call.kwargs["context"]
        assert context["_profile_run_id"] == metadata.context["execution_plan"].plan_id
        assert context["_profile_role"] == role
    passed = [event for event in metadata.context["execution_plan"].evidence["profiling"]
              if event["status"] == "passed"]
    assert passed and all(event["asset_type"] == "TABLE" and event["asset_workspace_id"] == "workspace" for event in passed)


def test_opt_in_assessment_reuses_new_snapshot_and_skips_retained_history(metadata, monkeypatch):
    """The shared scheduler controls AI cadence; no new calculation or historical AI replay."""
    from fabricops_kit.data_contract import shared as engine
    metadata.context['execution_plan'].evidence['profiling_configuration'] = {'sensitivity_assessment_enabled': True}
    aggregates = [{'COLUMN_NAME': 'amount', 'ROW_COUNT': 100}]
    execute = metadata.profiler.side_effect
    metadata.profiler.side_effect = lambda **kwargs: {**execute(**kwargs), 'profile': aggregates}
    ai = Mock(return_value={'ai_status': 'completed', 'columns': [], 'human_review_required': True})
    monkeypatch.setattr(engine, 'assess_sensitivity_profile', ai)
    first = shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    shared.assess_pipeline_profile(first, context=metadata.context, presentations=[])
    second = shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    shared.assess_pipeline_profile(second, context=metadata.context, presentations=[])
    assert first['profile'] is aggregates
    assert first['activities']['standard']['status'] == 'passed'
    assert second['activities']['standard']['reason'] == 'interval_not_elapsed'
    metadata.profiler.assert_called_once()
    ai.assert_called_once()
    assert ai.call_args.args[0] is first
    assert all('sensitivity_assessment' not in event
               for event in metadata.context['execution_plan'].evidence['profiling'])


@pytest.mark.parametrize('persistent', [False, True])
@pytest.mark.parametrize('operation', ['read', 'write'])
@pytest.mark.parametrize('enabled', [False, True])
def test_skipped_profile_supplies_saved_aggregates_only_for_opt_in_assessment(metadata, monkeypatch, persistent, operation, enabled):
    context = metadata.context
    context['execution_plan'].permits_persistence = persistent
    context['execution_plan'].evidence['profiling_configuration'] = {'sensitivity_assessment_enabled': enabled}
    previous = {'standard': {'last_success': datetime.now(UTC).isoformat(),
                            'profile_snapshot_id': 'saved', 'profile_scope': 'full_table'}}
    monkeypatch.setattr(shared, 'profiling_completion_history', lambda *a, **kw: previous)
    saved = {'profile': [{'column_name': 'amount', 'row_count': 12}], 'profile_reused': True,
             'profile_scope': 'full_table', 'profile_snapshot_id': 'saved'}
    loader = Mock(side_effect=lambda *a, **kw: saved if kw['reuse_for_assessment'] else None)
    monkeypatch.setattr(shared, '_show_previous_table_profile', loader)
    result = shared.schedule_table_profiling('orders', operation, context=context, presentations=[])
    assert result['activities']['standard']['status'] == 'skipped'
    assert result.get('assessment_profile') == (saved if enabled else None)
    assert loader.call_args.kwargs['reuse_for_assessment'] is enabled
    metadata.profiler.assert_not_called()


def test_enabled_sampling_does_not_force_not_due_standard_profile(metadata, monkeypatch):
    """Sampling opt-in follows an exact new Standard snapshot rather than a separate scan."""
    metadata.context['execution_plan'].evidence['profiling_configuration'] = {
        'profiling_mode': 'full', 'data_sample_enabled': True}
    monkeypatch.setattr(shared, 'profiling_completion_history', lambda *a, **kw: {
        'standard': {'last_success': datetime.now(UTC).isoformat()}})
    capture, publish = Mock(), Mock()
    monkeypatch.setattr(shared, 'capture_data_sample', capture)
    monkeypatch.setattr(shared, 'publish_profile_sample', publish)
    with shared.ExecutionTiming('READ') as root:
        result = shared.schedule_table_profiling('orders', 'read', context=metadata.context)
    assert result['activities']['standard']['status'] == 'skipped'
    assert result['activities']['standard']['reason'] == 'interval_not_elapsed'
    metadata.profiler.assert_not_called()
    capture.assert_not_called()
    publish.assert_not_called()
    assert all(row['action'] != 'Data sampling' for row in root.snapshot()['phases'])


def test_independent_sample_snapshot_does_not_count_supplied_input(metadata):
    metadata.context['execution_plan'].evidence['profiling_configuration'] = {'data_sample_enabled': True}
    metadata.profiler.side_effect = None
    metadata.profiler.return_value = {'row_count': 123, 'delta_version': 7}
    result = shared.schedule_table_profiling('orders', 'read', context=metadata.context, dataframe=Mock())
    assert result['profiled_row_count'] == 123
    assert result['row_count'] is None


def test_dry_run_previews_opt_ins_without_sampling_or_consuming_history(metadata):
    plan = metadata.context["execution_plan"]
    plan.permits_persistence = False
    plan.evidence["profiling_configuration"] = dict(
        profiling_mode="full", grain_discovery_enabled=True, frequency_enabled=True, data_sample_enabled=True)
    shared.schedule_table_profiling("orders", "read", context=metadata.context)
    metadata.profiler.assert_called_once()
    assert metadata.profiler.call_args.kwargs["activities"] == {"standard", "grain", "frequency"}
    assert not metadata.profiler.call_args.kwargs.get("data_sample_enabled")
    assert not metadata.rows["METADATA_PIPELINE_RUN"]


@pytest.mark.parametrize("operation,deferred", [("write", True), ("read", True), ("read", False)])
def test_full_profiles_current_batch_separately_from_physical_history(metadata, spark_session, operation, deferred):
    shared.schedule_table_profiling("orders", "read", context=metadata.context)
    frame = spark_session.range(3)
    try:
        result = shared.schedule_table_profiling("orders", operation, dataframe=frame,
            context={**metadata.context, "_defer_profile": deferred})
        assert result["row_count"] == 3
        assert result["profile_subject"] == f"{operation}_dataframe"
        assert not result["results_persisted"]
        assert metadata.profiler.call_count == 1
    finally:
        frame.unpersist()
