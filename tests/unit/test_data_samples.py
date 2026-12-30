"""Bounded shared sample capture, publication and Metadata-only consumption."""
# ruff: noqa: D103
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fabricops_kit.pipeline import shared
from fabricops_kit.data_contract import shared as contracts
from fabricops_kit.config.metadata_schemas import metadata_table_schema_registry


def test_candidates_are_bounded_and_complete_with_nulls_and_sensitive_values(spark_session):
    rows = [(index, None if index % 2 else 'S0000000J', f'pair-{index}') for index in range(80)]
    frame = spark_session.createDataFrame(rows, 'id int, `sensitive.name` string, `related value` string')
    result = shared.capture_data_sample(frame)
    assert result['capture_status'] == 'captured'
    assert result['candidate_count'] == 32 and 1 <= result['sample_count'] <= 8
    captured = json.loads(result['rows_json'])
    for row in captured:
        assert row['related value'] == f"pair-{row['id']}"
        assert row['id'] < 32 and set(row) == set(frame.columns)
    assert any(row['sensitive.name'] is None for row in captured)
    assert any(row['sensitive.name'] == 'S0000000J' for row in captured)
    plan = frame.limit(32)._jdf.queryExecution().executedPlan().toString()
    assert 'Sort' not in plan and 'Window' not in plan


def test_local_diversity_keeps_intact_rows():
    rows = [{'a': 1, 'b': 'same'}] * 25 + [{'a': 2, 'b': None}, {'a': 3, 'b': 'different'}]
    assert {json.dumps(row, sort_keys=True) for row in shared.select_sample_rows(rows)} == {json.dumps(row, sort_keys=True) for row in rows}


@pytest.mark.parametrize('kind', ['wide', 'oversize', 'duplicates'])
def test_unsupported_capture_is_omitted_without_partial_rows(spark_session, kind):
    if kind == 'wide':
        frame = spark_session.range(1).selectExpr(*[f'id as c{i}' for i in range(257)])
    elif kind == 'oversize':
        frame = spark_session.createDataFrame([('x' * 20000,)], ['value'])
    else:
        frame = spark_session.range(1).selectExpr('id as a', 'id as A')
    sample = shared.capture_data_sample(frame)
    assert sample['capture_status'] == 'omitted'
    assert sample['rows_json'] is None and sample['sample_count'] == 0


def test_empty_sample_and_decimal_precision(spark_session):
    assert json.loads(shared.capture_data_sample(spark_session.range(0))['rows_json']) == []
    frame = spark_session.range(1).selectExpr("cast('12345678901234567890.123456789' as decimal(38,9)) as amount")
    assert '12345678901234567890.123456789' in shared.capture_data_sample(frame)['rows_json']


def test_capture_failure_contains_no_source_exception_text():
    class Frame:
        @property
        def schema(self):
            raise PermissionError('secret source value')
    result = shared.capture_data_sample(Frame())
    assert result['capture_status'] == 'failed'
    assert result['reason'] == 'capture_PermissionError'
    assert 'secret' not in repr(result)


@pytest.fixture
def sample_metadata(monkeypatch, spark_session):
    instant = datetime.now(UTC).replace(tzinfo=None)
    profiles = [{'asset_workspace_id': 'asset', 'asset_type': 'TABLE', 'table_id': 'orders',
                 'profile_snapshot_id': 'snapshot', 'run_id': 'run', 'column_name': name,
                 'data_type': kind, '_committed_at': instant} for name, kind in [('id', 'long'), ('value', 'string')]]
    sample = {'sample_id': 'sample', 'asset_workspace_id': 'asset', 'asset_type': 'TABLE', 'table_id': 'orders',
              'profile_snapshot_id': 'snapshot', 'run_id': 'run', 'captured_at': instant + timedelta(seconds=1),
              'capture_status': 'captured', 'reason': None, 'candidate_count': 2, 'sample_count': 2,
              'rows_json': '[{"id":1,"value":null},{"id":2,"value":"sensitive"}]',
              'columns_json': '[{"name":"id","data_type":"long"},{"name":"value","data_type":"string"}]',
              'sampling_method': 'bounded32_local_diversity8_v1', '_committed_at': instant,
              'snapshot_provenance_json': '{"profile_subject":"physical_table","delta_version":7,"delta_table_id":"delta-id"}'}
    events = [{'activity': 'standard', 'profile_snapshot_id': 'snapshot', 'table_id': 'orders',
               'asset_workspace_id': 'asset', 'asset_type': 'TABLE', 'status': 'passed', 'results_persisted': True,
               'data_sample': {'sample_id': 'sample', 'capture_status': 'captured', 'reason': None}}]
    requests = []
    def read(table, **kwargs):
        requests.append((table, kwargs))
        assert kwargs['store'] == 'Metadata'
        assert kwargs['context']['scope_workspace_id'] == 'metadata-route'
        if table == 'METADATA_PIPELINE_RUN':
            return spark_session.createDataFrame([('run', json.dumps(events))], 'run_id string, profiling string')
        schema = metadata_table_schema_registry()[table]
        records = profiles if table == 'METADATA_DATA_PROFILED' else [sample]
        records = [{**{field.name: 'fixture' for field in schema.fields if not field.nullable}, **row} for row in records]
        return spark_session.createDataFrame(records, schema)
    monkeypatch.setattr(contracts, 'read_lakehouse_table', read)
    monkeypatch.setattr(contracts, '_metadata_io_context', lambda config, route: {'scope_workspace_id': route})
    def load(**overrides):
        return contracts.load_profile_sample(config={}, active_workspace_id='asset', spark_session=spark_session,
            table_id='orders', profile_snapshot_id='snapshot', metadata_workspace_id='metadata-route', **overrides)
    return SimpleNamespace(load=load, profiles=profiles, sample=sample, requests=requests, events=events)


def test_governance_reads_only_matching_metadata_and_preserves_nulls(sample_metadata):
    result = sample_metadata.load()
    assert result['capture_status'] == 'captured'
    assert result['rows'] == [{'id': 1, 'value': None}, {'id': 2, 'value': 'sensitive'}]
    assert {name for name, _ in sample_metadata.requests} == {'METADATA_DATA_PROFILED', 'METADATA_DATA_SAMPLE', 'METADATA_PIPELINE_RUN'}


@pytest.mark.parametrize('change,reason', [
    ({'capture_status': 'failed'}, 'capture_incomplete'),
    ({'sample_count': 3}, 'invalid_payload'),
    ({'candidate_count': 33}, 'invalid_payload'),
    ({'run_id': 'other'}, 'run_mismatch'),
    ({'rows_json': '[{"id":1}]', 'sample_count': 1}, 'invalid_payload'),
    ({'columns_json': '[{"name":"renamed","data_type":"string"}]'}, 'invalid_payload'),
])
def test_invalid_partial_or_mismatched_sample_never_falls_back(sample_metadata, change, reason):
    sample_metadata.sample.update(change)
    result = sample_metadata.load()
    assert result['rows'] == [] and result['reason'] == reason


def test_profile_retry_invalidates_previously_captured_values(sample_metadata):
    for row in sample_metadata.profiles:
        row['_committed_at'] += timedelta(seconds=2)
    assert sample_metadata.load()['reason'] == 'sample_predates_profile_retry'


def test_newer_profile_cannot_reuse_older_sample(sample_metadata):
    for row in sample_metadata.profiles:
        row['profile_snapshot_id'] = 'new'
    assert sample_metadata.load()['reason'] == 'stale_profile_snapshot'


@pytest.mark.parametrize('failure,reason', [
    (None, None), ('retry','sample_predates_profile_retry'), ('schema','schema_changed'),
    ('run','run_mismatch'), ('confirmation','sample_not_confirmed_by_run'),
    ('provenance','snapshot_identity_unavailable'), ('payload','invalid_payload'),
    ('capture','capture_incomplete'), ('missing','profile_schema_unavailable'),
])
def test_historical_sample_keeps_exact_snapshot_validation(sample_metadata, failure, reason):
    """Newer snapshots do not hide saved history or weaken its integrity checks."""
    original=list(sample_metadata.profiles)
    sample_metadata.profiles.extend({**r,'profile_snapshot_id':'newer',
        'run_id':'newer-run','_committed_at':r['_committed_at']+timedelta(days=1)} for r in original)
    assert sample_metadata.load()['reason']=='stale_profile_snapshot'
    kwargs={'require_latest':False,'run_id':'run'}
    if failure=='retry':
        for row in original:row['_committed_at']+=timedelta(seconds=2)
    elif failure=='schema':kwargs['expected_columns']=['renamed']
    elif failure=='run':kwargs['run_id']='different-run'
    elif failure=='confirmation':sample_metadata.events[0]['status']='failed'
    elif failure=='provenance':sample_metadata.sample['snapshot_provenance_json']='{}'
    elif failure=='payload':sample_metadata.sample['sample_count']=3
    elif failure=='capture':sample_metadata.sample['capture_status']='failed'
    elif failure=='missing':sample_metadata.profiles[:]=sample_metadata.profiles[len(original):]
    result=sample_metadata.load(**kwargs)
    if reason:
        assert result['capture_status']=='unavailable' and result['reason']==reason and result['rows']==[]
    else:
        assert result['capture_status']=='captured' and result['profile_snapshot_id']=='snapshot'
        assert result['rows']==[{'id':1,'value':None},{'id':2,'value':'sensitive'}]


def test_current_authoring_schema_must_match(sample_metadata):
    assert sample_metadata.load(expected_columns=['renamed'])['reason'] == 'schema_changed'


def test_metadata_permission_failure_is_not_a_source_fallback(monkeypatch, spark_session):
    monkeypatch.setattr(contracts, '_assessment_frame', Mock(side_effect=PermissionError('secret')))
    result = contracts.load_profile_sample(config={}, active_workspace_id='asset', spark_session=spark_session,
        table_id='orders', profile_snapshot_id='snapshot')
    assert result['reason'] == 'metadata_PermissionError' and result['rows'] == []


def test_publication_failure_isolated_and_only_reference_is_returned(monkeypatch):
    monkeypatch.setattr(shared, 'resolve_fabric_context', Mock(side_effect=PermissionError('secret raw')))
    result = shared.publish_profile_sample(None, identity={'asset_workspace_id': 'asset', 'table_id': 'orders',
        'asset_type': 'TABLE'}, profile_snapshot_id='snapshot', context={}, provenance={},
        captured={'capture_status': 'captured', 'reason': None, 'rows_json': '["sensitive"]'})
    assert set(result) == {'sample_id', 'capture_status', 'reason'}
    assert result['capture_status'] == 'failed' and 'sensitive' not in repr(result)
    again = shared.publish_profile_sample(None, identity={'asset_workspace_id': 'asset', 'table_id': 'orders',
        'asset_type': 'TABLE'}, profile_snapshot_id='snapshot', context={}, provenance={},
        captured={'capture_status': 'failed', 'reason': 'capture_error'})
    assert result['sample_id'] == again['sample_id']


@pytest.mark.parametrize('operation', ['read', 'write', 'standalone'])
def test_pinned_table_profile_uses_exact_dataframe_and_snapshot(monkeypatch, spark_session, operation):
    import sys
    import types
    frame = spark_session.range(3)
    table = SimpleNamespace(history=lambda _: spark_session.createDataFrame([(7,)], ['version']),
                            detail=lambda: spark_session.createDataFrame([('delta-id',)], ['id']))
    monkeypatch.setitem(sys.modules, 'delta', types.ModuleType('delta'))
    delta = types.ModuleType('delta.tables')
    delta.DeltaTable = SimpleNamespace(forPath=lambda *_: table)
    monkeypatch.setitem(sys.modules, 'delta.tables', delta)
    identity = {'store': 'Gold', 'store_kind': 'lakehouse', 'schema': 'demo', 'table_name': 'orders', 'table_id': 'orders'}
    monkeypatch.setattr(shared, 'resolve_catalogue_table_identity', lambda *a, **k: identity)
    monkeypatch.setattr(shared, 'resolve_configured_lakehouse_table', lambda *a, **k: (None, None, None, '/snapshot'))
    monkeypatch.setattr(shared, 'get_store', lambda *a, **k: SimpleNamespace(workspace_id='asset'))
    read = Mock(return_value=frame)
    monkeypatch.setattr(shared, 'read_lakehouse_table', read)
    monkeypatch.setattr(shared, '_selected_frequency_columns', lambda *a, **k: [])
    monkeypatch.setattr(shared, '_persist_profile_observation', lambda observation, **k: {
        'profile': observation['profile'], 'profile_snapshot_id': 'exact-snapshot', 'row_count': 3})
    publisher = Mock(return_value={'sample_id': 'sample', 'capture_status': 'captured', 'reason': None})
    monkeypatch.setattr(shared, 'publish_profile_sample', publisher)
    plan = SimpleNamespace(plan_id='run', permits_persistence=True, evidence={
        'profiling_configuration': {}})
    context = {'config': {}, 'scope_workspace_id': 'execution', '_spark_session': spark_session,
               '_profile_role': 'source' if operation == 'read' else 'target',
               '_profile_scope': {'profile_scope': 'full_table', 'profiling_max_rows': None}}
    if operation != 'standalone':
        context['execution_plan'] = plan
    result = shared.execute_table_profile(table_id='orders', context=context, spark_session=spark_session,
        activities={'standard'} if operation != 'standalone' else None,
        dataframe=None if operation == 'standalone' else spark_session.range(8),
        data_sample_enabled=True, include_presentation=False, verbose=False)
    assert read.call_args.kwargs['versionAsOf'] == 7
    assert publisher.call_args.args[0] is frame
    assert publisher.call_args.kwargs['profile_snapshot_id'] == 'exact-snapshot'
    assert publisher.call_args.kwargs['provenance']['delta_version'] == 7
    assert publisher.call_args.kwargs['identity']['asset_workspace_id'] == 'asset'
    assert publisher.call_args.kwargs['omission_reason'] is None
    assert result['data_sample']['sample_id'] == 'sample'


@pytest.mark.parametrize('operation,mode,expected', [
    ('read', None, 'omitted'), ('write', 'append', 'omitted'), ('write', 'overwrite', 'captured')])
def test_file_sampling_obeys_publication_snapshot_boundary(monkeypatch, spark_session, operation, mode, expected):
    frame = spark_session.range(3)
    plan = SimpleNamespace(plan_id='run', workspace_id='execution', permits_persistence=True,
        runtime_context={}, evidence={'profiling_configuration': {'data_sample_enabled': True}})
    context = {'execution_plan': plan, 'config': {}, 'scope_workspace_id': 'execution',
               '_sample_file_write_mode': mode}
    monkeypatch.setattr(shared, 'pipeline_profiling_policy', lambda **k: {
        activity: {'enabled': activity == 'standard', 'trigger': 'read_or_write'}
        for activity in shared.PROFILING_ACTIVITIES})
    monkeypatch.setattr(shared, 'profiling_due', lambda settings, *a: settings['enabled'])
    monkeypatch.setattr(shared, 'capture_profile_presentation', lambda *a, **k: None)
    result = shared.schedule_file_profiling(frame, source_id='file:orders', operation=operation,
                                            context=context, presentations=[])
    sample = plan.evidence['pending_file_profiles'][('file:orders', operation)].get('data_sample')
    assert sample['capture_status'] == expected
    assert result['results_persisted'] is False
    assert all('rows_json' not in json.dumps(event) for event in plan.evidence['profiling'])


@pytest.mark.parametrize("mode", ["essential", "full"])
def test_skipped_file_profiling_has_no_sample_action(monkeypatch, mode):
    frame = Mock()
    settings = {"profiling_mode": mode, "data_sample_enabled": mode == "full"}
    plan = SimpleNamespace(plan_id='run', workspace_id='execution', permits_persistence=True,
        runtime_context={}, evidence={'profiling_configuration': settings})
    monkeypatch.setattr(shared, 'profiling_due', lambda *a: False)
    batch = Mock(return_value={"status": "passed", "results_persisted": False})
    monkeypatch.setattr(shared, "_profile_operation_dataframe", batch)
    capture = Mock(side_effect=AssertionError('sample must not run'))
    monkeypatch.setattr(shared, 'capture_data_sample', capture)
    result = shared.schedule_file_profiling(frame, source_id='file:orders', context={'execution_plan': plan}, presentations=[])
    if mode == "full":
        batch.assert_called_once()
        assert batch.call_args.args[0] is frame
        assert result is batch.return_value
    else:
        batch.assert_not_called()
        assert result["status"] == "disabled"
    capture.assert_not_called()
    frame.limit.assert_not_called()


def test_failed_retry_reference_invalidates_previously_valid_sample(sample_metadata):
    sample_metadata.events.append({**sample_metadata.events[0], 'status': 'passed',
        'data_sample': {'sample_id': 'sample', 'capture_status': 'failed', 'reason': 'metadata_PermissionError'}})
    result = sample_metadata.load()
    assert result['rows'] == [] and result['reason'] == 'sample_not_confirmed_by_run'


def test_skipped_table_standard_never_captures(monkeypatch):
    context = {'config': {}, 'scope_workspace_id': 'execution', 'execution_plan': SimpleNamespace(
        plan_id='run', permits_persistence=True, evidence={'profiling_configuration': {}})}
    descriptor = {'table_id': 'orders', 'asset_workspace_id': 'asset', 'asset_type': 'TABLE'}
    monkeypatch.setattr(shared, 'profiling_context_key', lambda *a, **k: ('key', descriptor))
    monkeypatch.setattr(shared, 'profiling_completion_history', lambda *a, **k: {})
    monkeypatch.setattr(shared, 'profiling_due', lambda *a, **k: False)
    monkeypatch.setattr(shared, '_show_previous_table_profile', lambda *a, **k: {})
    monkeypatch.setattr(shared, 'record_profiling_outcome', Mock())
    monkeypatch.setattr(shared, 'persist_pipeline_run', Mock())
    profiler = Mock(side_effect=AssertionError('profile must not run'))
    capture = Mock(side_effect=AssertionError('sample must not run'))
    monkeypatch.setattr(shared, 'execute_table_profile', profiler)
    monkeypatch.setattr(shared, 'capture_data_sample', capture)
    shared.schedule_table_profiling('orders', 'write', context=context)
    profiler.assert_not_called()
    capture.assert_not_called()


@pytest.mark.parametrize('permission_failure', [False, True])
def test_standalone_file_publishes_profile_or_isolates_optional_metadata_failure(monkeypatch, spark_session, permission_failure):
    frame = spark_session.range(2)
    identity = {'table_id': 'file:orders', 'asset_workspace_id': 'asset', 'asset_type': 'FILE', 'logical_id': 'orders.csv'}
    context = {'config': {}, 'scope_workspace_id': 'execution', '_spark_session': spark_session}
    monkeypatch.setattr(shared, 'resolve_fabric_context', lambda **k: ({}, 'execution', context))
    monkeypatch.setattr(shared, 'resolve_file_participant', lambda **k: identity)
    monkeypatch.setattr(shared, 'read_file_participant', lambda *a, **k: {'dataframe': frame})
    catalogue = Mock(side_effect=PermissionError('secret') if permission_failure else None)
    monkeypatch.setattr(shared, 'persist_file_catalogue', catalogue)
    monkeypatch.setattr(shared, '_canonical_profiled_dataframe', lambda profile, **k: profile)
    monkeypatch.setattr(shared, '_require_catalogue_assets', Mock())
    write = Mock()
    monkeypatch.setattr(shared, '_replace_snapshot_rows', write)
    publisher = Mock(return_value={'sample_id': 'sample', 'capture_status': 'omitted', 'reason': 'unversioned_file_selection'})
    monkeypatch.setattr(shared, 'publish_profile_sample', publisher)
    result = shared.execute_table_profile(store='Bronze', relative_path='orders.csv', file_format='csv',
        context=context, spark_session=spark_session, data_sample_enabled=True, include_presentation=False, verbose=False)
    if permission_failure:
        assert result['data_sample']['capture_status'] == 'failed'
        assert result['data_sample']['reason'] == 'file_profile_metadata_PermissionError'
        publisher.assert_not_called()
    else:
        assert result['data_sample']['reason'] == 'unversioned_file_selection'
        assert publisher.call_args.kwargs['profile_snapshot_id'] == result['profile_snapshot_id']
        assert write.call_args.kwargs['table_name'] == 'METADATA_DATA_PROFILED'


def test_file_governance_reuses_published_checkpoint_sample(sample_metadata, spark_session):
    for row in [*sample_metadata.profiles, sample_metadata.sample, *sample_metadata.events]:
        row.update(table_id='file:orders', asset_type='FILE')
    sample_metadata.sample['snapshot_provenance_json'] = '{"profile_subject":"published_write_batch"}'
    result = contracts.load_profile_sample(config={}, active_workspace_id='asset', spark_session=spark_session,
        table_id='file:orders', profile_snapshot_id='snapshot', metadata_workspace_id='metadata-route')
    assert result['capture_status'] == 'captured'
    assert result['rows'][0] == {'id': 1, 'value': None}
    assert all(arguments['store'] == 'Metadata' for _, arguments in sample_metadata.requests)


def test_sampling_has_its_own_action_without_exposing_values(monkeypatch, spark_session):
    """Enabled capture is visible and counted once even for a column named evidence."""
    import IPython
    from IPython import display as ip
    displayed = []
    monkeypatch.setattr(IPython, 'get_ipython', lambda: SimpleNamespace(kernel=True))
    monkeypatch.setattr(ip, 'display', lambda value: displayed.append(value.data))
    frame = spark_session.createDataFrame([(1, 'private-sample-value'), (2, 'another-value')],
                                          'id int, evidence string')
    with shared.ExecutionTiming('READ') as root:
        result = shared.capture_data_sample(frame)
    assert result['capture_status'] == 'captured'
    snapshot = root.snapshot()
    sampling = snapshot['phases'][1]
    assert sampling['action'] == 'Data sampling' and sampling['status'] == 'completed'
    assert sampling['counts']['spark_collect_invocations'] == 1
    assert sampling['counts']['candidate_rows'] == 2 and sampling['counts']['sample_rows'] == 2
    shared.ExecutionTiming.render_operation(root, snapshot, verbose=False)
    assert 'Data sampling</th>' in displayed[0] and '<details' not in displayed[0]
    assert 'private-sample-value' not in repr(snapshot) + displayed[0]
    assert 'rows_json' not in repr(snapshot)
    assert sum(snapshot['exclusive_groups'].values()) == pytest.approx(snapshot['duration_seconds'])


def test_omitted_capture_without_work_is_hidden(monkeypatch):
    """An unsupported empty schema does not pretend to have executed a sampling job."""
    import IPython
    from IPython import display as ip
    displayed = []
    monkeypatch.setattr(IPython, 'get_ipython', lambda: SimpleNamespace(kernel=True))
    monkeypatch.setattr(ip, 'display', lambda value: displayed.append(value.data))
    with shared.ExecutionTiming('READ') as root:
        result = shared.capture_data_sample(SimpleNamespace(schema=SimpleNamespace(fields=[])))
    snapshot = root.snapshot()
    shared.ExecutionTiming.render_operation(root, snapshot, verbose=False)
    assert result['capture_status'] == 'omitted'
    assert snapshot['phases'][1]['status'] == 'skipped'
    assert 'Data sampling</th>' not in displayed[0]


def test_sample_publication_failure_remains_visible_and_best_effort(monkeypatch):
    """A failed optional sample cannot fail the read or disappear from timing."""
    import IPython
    from IPython import display as ip
    displayed = []
    monkeypatch.setattr(IPython, 'get_ipython', lambda: SimpleNamespace(kernel=True))
    monkeypatch.setattr(ip, 'display', lambda value: displayed.append(value.data))
    monkeypatch.setattr(shared, 'resolve_fabric_context', Mock(side_effect=PermissionError('private data')))
    with shared.ExecutionTiming('READ') as root:
        result = shared.publish_profile_sample(None,
            identity={'asset_workspace_id': 'asset', 'table_id': 'orders', 'asset_type': 'TABLE'},
            profile_snapshot_id='snapshot', context={}, provenance={},
            captured={'capture_status': 'captured', 'reason': None, 'rows_json': 'private data'})
    snapshot = root.snapshot()
    shared.ExecutionTiming.render_operation(root, snapshot, verbose=False)
    assert result['capture_status'] == 'failed' and root.status == 'completed'
    assert snapshot['phases'][1]['status'] == 'failed'
    assert 'Sample publication: Failed' in displayed[0] and 'Data sampling</th>' in displayed[0]
    assert 'private data' not in displayed[0] + repr(snapshot)


def test_missing_sample_snapshot_does_not_create_visible_work(monkeypatch):
    """No published Standard snapshot means no sample publication action ran."""
    import IPython
    from IPython import display as ip
    displayed = []
    monkeypatch.setattr(IPython, 'get_ipython', lambda: SimpleNamespace(kernel=True))
    monkeypatch.setattr(ip, 'display', lambda value: displayed.append(value.data))
    with shared.ExecutionTiming('READ') as root:
        result = shared.publish_profile_sample(None, identity=None, profile_snapshot_id=None,
                                               context={}, provenance={})
    snapshot = root.snapshot()
    shared.ExecutionTiming.render_operation(root, snapshot, verbose=False)
    assert result['capture_status'] == 'omitted' and snapshot['phases'][1]['status'] == 'skipped'
    assert 'Data sampling</th>' not in displayed[0]


def test_capture_and_publication_share_one_sampling_duration(monkeypatch, spark_session):
    """Nested capture time is included once in the complete sampling action."""
    import IPython
    from IPython import display as ip
    displayed = []
    monkeypatch.setattr(IPython, 'get_ipython', lambda: SimpleNamespace(kernel=True))
    monkeypatch.setattr(ip, 'display', lambda value: displayed.append(value.data))
    monkeypatch.setattr(shared, 'resolve_fabric_context', lambda context: ({}, 'scope', context))
    monkeypatch.setattr(shared, 'build_pipeline_audit_fields', lambda **kw: {})
    monkeypatch.setattr(shared, 'get_spark_session', Mock(return_value=Mock()))
    monkeypatch.setattr(shared, '_require_catalogue_assets', Mock())
    publication = Mock()
    monkeypatch.setattr(shared, '_replace_snapshot_rows', publication)
    frame = spark_session.createDataFrame([(1,), (2,)], 'id int')
    with shared.ExecutionTiming('READ') as root:
        result = shared.publish_profile_sample(frame,
            identity={'asset_workspace_id': 'scope', 'table_id': 'orders', 'asset_type': 'TABLE'},
            profile_snapshot_id='snapshot', context={'_profile_run_id': 'run'}, provenance={})
    assert result['capture_status'] == 'captured' and publication.call_count == 1
    snapshot = root.snapshot()
    shared.ExecutionTiming.render_operation(root, snapshot, verbose=False)
    assert displayed[0].count('Data sampling</th>') == 1
    outer = next(row for row in snapshot['phases'] if row['name'] == 'Sample publication')
    assert snapshot['exclusive_groups']['Data sampling'] == pytest.approx(outer['duration_seconds'])
    assert outer['counts']['metadata_publication_invocations'] == 1
    assert sum(snapshot['exclusive_groups'].values()) == pytest.approx(snapshot['duration_seconds'])
