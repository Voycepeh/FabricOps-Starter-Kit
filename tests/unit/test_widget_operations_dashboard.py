"""Operational dashboard metrics, metadata drilldown and read-only interactions."""
import copy
import json
from datetime import UTC, datetime, timedelta
from importlib import import_module

import pytest

m = import_module("fabricops_kit.widgets.widget_operations_dashboard")
NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)
FILTERS = dict(start=NOW - timedelta(days=7), end=NOW + timedelta(seconds=1), workspace_id='', pipeline_id='',
               status='', timezone_name='UTC')


def _operation(role='source', *, count=120, kind='TABLE', status='succeeded'):
    return {'operation_key': role + ':orders', 'table_id': 'file:orders' if kind == 'FILE' else 'orders', 'asset_type': kind,
            'asset_workspace_id': 'asset-space', 'pipeline_role': role, 'status': status,
            'destination': {'item_id': 'lakehouse', 'kind': 'Lakehouse', 'schema': 'demo', 'table_name': 'orders'},
            'source_assets': [], 'stages': [], 'read_mode': 'full' if role == 'source' else None,
            'write_mode': 'scd1' if role == 'target' else None,
            'started_at': (NOW - timedelta(seconds=10)).isoformat(), 'completed_at': NOW.isoformat(),
            'metrics': {'rows_read': count} if role == 'source' else {'input_rows': count, 'rows_committed': 0},
            'contract_id': 'contract-orders', 'contract_version': 2, 'payload_sha256': 'abc'}


def _snapshot(filters=None):
    return {'totals': {'pipelines': 1, 'workspaces': 1, 'runs': 4, 'completed': 2, 'failed': 1, 'incomplete': 1,
                       'percentiles': [0.0, 24.0]},
            'workspaces': [], 'series': [], 'pipelines': {'rows': [], 'truncated': False}, 'filters': filters or FILTERS,
            'generated_at': NOW, 'page': 0, 'health': {'pipelines': 2, 'passing': 1, 'failing': 1}, 'workload': [], 'today': {'pipelines': 2, 'passing': 1, 'failing': 1, 'date': '2026-12-10'}}


def test_html_escaping_zero_and_finalize_row_semantics():
    """Escape stored content and distinguish zero commits from missing measurements."""
    op = _operation('target')
    assert m._row_measure(op) == '0 committed'
    op['metrics'].pop('rows_committed')
    assert m._row_measure(op) == '120 processed; committed not captured'
    op['metrics'] = {}
    assert m._row_measure(op) == 'Not captured'
    assert m._operation_duration(op) == 10
    data = _snapshot()
    data['pipelines']['rows'] = [{'_notebook_name': '<img src=x onerror=alert(1)>', 'pipeline_id': 'p', '_workspace_name': None,
                                'workspace_id': 'w', 'runs': 1, 'failed': 0, 'total_seconds': 0,
                                'percentiles': [0, 0], 'tables_read': 1, 'tables_written': 1, 'outcome': 'Passing'}]
    html = m._render_overview(data) + m._text(m._pipeline_name(data['pipelines']['rows'][0])) + m._render_pipeline_values(data['pipelines']['rows'][0])
    assert '<img' not in html and '&lt;img' in html
    assert m._duration(0) == 'Under 1 second'
    assert 'Total duration' not in html and 'Total minutes' not in html
    assert '50%' in html
    points = [(NOW.timestamp(), [0]), (NOW.timestamp() + 1, [None]), (NOW.timestamp() + 2, [3])]
    chart = m._chart('Duration', points, unit='Minutes', series_labels=('Duration',))
    assert chart.count('<polyline') == 2  # Missing values break lines.
    assert 'role="img"' in chart and 'aria-labelledby' in chart
    assert 'nan' not in chart and 'inf' not in chart


@pytest.mark.parametrize('kwargs', [{'days': 0}, {'days': 7.0}, {'days': True}, {'row_limit': 0},
                                     {'row_limit': 101}, {'row_limit': True}, {'workspace_id': 12}])
def test_invalid_parameters_fail_before_notebook_io(kwargs):
    """Reject invalid arguments without Spark or notebook output."""
    with pytest.raises(ValueError):
        m.widget_operations_dashboard(**kwargs)


def test_journal_rejects_malformed_json_and_counts_physical_tables_once():
    """A failed or unavailable journal cannot masquerade as an empty operation set."""
    op = _operation()
    ops = [op, copy.deepcopy(op), _operation('target'), _operation(kind='FILE'), _operation(status='not_started')]
    counts = m._operation_counts(m._operations({'operations': json.dumps(ops), 'run_schema_version': 4}))
    assert counts == {'tables_read': 1, 'tables_written': 1, 'files_read': 1, 'files_written': 0}
    for bad in ('[', None, '[{"bad":1}]'):
        with pytest.raises((ValueError, TypeError)):
            m._operations({'operations': bad, 'run_schema_version': 4})


def test_widget_drilldown_and_samples_are_explicit_and_refresh_clears_them(monkeypatch):
    """Native controls navigate metadata; samples do not load until requested."""
    from IPython import display as ip
    from fabricops_kit import widget_operations_dashboard
    import ipywidgets as widgets

    monkeypatch.setattr(ip, 'display', lambda *a, **k: None)
    monkeypatch.setattr(m, 'resolve_fabric_context', lambda **k: ({}, 'governance', {}))
    summary = {'_notebook_name': 'Orders', 'pipeline_id': 'p', '_workspace_name': 'Engineering', 'workspace_id': 'w',
               'execution_mode': 'ungoverned', 'outcome': 'Passing', 'runs': 1, 'failed': 0, 'total_seconds': 0,
               'percentiles': [0, 0], 'tables_read': 1, 'tables_written': 0}
    def overview(context, filters, limit, page=0, **kwargs):
        data = _snapshot(filters)
        data['pipelines']['rows'] = [summary]
        data['workspaces'] = [{**summary, 'pipelines': 1, 'failing': 0}]
        return data
    monkeypatch.setattr(m, '_load_overview', overview)
    monkeypatch.setattr(m, '_load_names', lambda ctx: [{**summary, 'started_at': NOW.timestamp()}])
    run = {'run_id': 'r', 'status': 'ungoverned_completed', 'execution_mode': 'ungoverned', 'started_at': NOW.timestamp(),
           'operations': [_operation()], 'failures': [], 'pipeline_version': None}
    monkeypatch.setattr(m, '_load_run', lambda *a: run)
    monkeypatch.setattr(m, '_load_pipeline', lambda ctx, filters, w, p, limit, page=0: {
        'filters': {**filters, 'workspace_id': w, 'pipeline_id': p}, 'series': [],
        'runs': {'rows': [{**run, 'outcome': 'Passing'}], 'truncated': False}})
    profile = {'profile_snapshot_id': 's', 'run_id': 'r', 'column_name': 'id', 'data_type': 'int', 'row_count': 120,
               'null_percent': 0, 'distinct_count': 120, 'mean_value': None, 'min_value': '1', 'max_value': '120',
               'profile_scope': 'full_table', '_committed_at': NOW.timestamp()}
    calls = []
    monkeypatch.setattr(m, '_load_asset', lambda ctx, asset, **kwargs: {'asset': asset, 'unavailable': [], 'profile': {'rows': [profile], 'truncated': False}})
    monkeypatch.setattr(m, 'get_spark_session', lambda **k: object())
    def sample(**kwargs):
        calls.append(kwargs)
        return {'capture_status': 'captured', 'columns': [{'name': 'id'}], 'rows': [{'id': '<script>bad</script>'}],
                'profile_snapshot_id': 's', 'captured_at': NOW}
    monkeypatch.setattr(m, 'load_profile_sample', sample)
    ui = widget_operations_dashboard()
    assert not calls and ui['state']['run'] is None
    assert 'mode' not in ui['controls'] and 'granularity' not in ui['controls']
    assert ui['controls']['workspace']['search'].options == ('All workspaces', 'Engineering')
    assert 'Orders · Engineering' in ui['controls']['pipeline']['search'].options
    def descendants(root):
        yield root
        for child in getattr(root, 'children', ()):
            yield from descendants(child)
    button = next(x for x in descendants(ui['widget']) if isinstance(x, widgets.Button) and x.description == 'Orders')
    button.click()
    assert ui['state']['run'] is run
    assert ui['controls']['tabs'].selected_index == 1
    ui['controls']['open_asset'].click()
    assert not calls and ui['controls']['tabs'].selected_index == 2
    ui['controls']['sample'].click()
    assert calls[0]['active_workspace_id'] == 'asset-space'
    assert calls[0]['profile_snapshot_id'] == 's' and calls[0]['run_id'] == 'r'
    saved_filters = dict(ui['state']['filters'])
    ui['controls']['back_overview'].click()
    assert ui['controls']['tabs'].selected_index == 0 and ui['state']['filters'] == saved_filters
    ui['controls']['back_pipeline'].click()
    assert ui['controls']['tabs'].selected_index == 1 and ui['state']['run'] is run
    rendered = ''.join(x.value for x in descendants(ui['widget']) if isinstance(x, widgets.HTML))
    assert '&lt;script&gt;' in rendered and '<script>bad' not in rendered
    ui['refresh']()
    assert ui['state']['asset'] is None and ui['state']['run'] is None
    def fail(*a, **kwargs):
        raise RuntimeError('private storage path')
    monkeypatch.setattr(m, '_load_overview', fail)
    with pytest.raises(RuntimeError):
        ui['refresh']()
    assert ui['state']['snapshot'] is None
    rendered = ''.join(x.value for x in descendants(ui['widget']) if isinstance(x, widgets.HTML))
    assert 'private storage path' not in rendered and 'Metadata unavailable' in rendered
    assert 'Saved sample' not in rendered


@pytest.fixture
def metadata_frames(spark_session, monkeypatch):
    """Use current physical schemas and in-memory data at the public read boundary."""
    from pyspark.sql.types import StructType
    from fabricops_kit.config.metadata_schemas import metadata_table_schema_registry
    spark = spark_session
    schemas = metadata_table_schema_registry()
    frames = {}
    def make(table, records, columns):
        selected = StructType([f for f in schemas[table].fields if f.name in columns])
        frames[table] = spark.createDataFrame(records, selected)
        return frames[table]
    def read(table, **kwargs):
        assert kwargs['store'] == 'Metadata'
        assert kwargs['schema'] in {'custom_engineering', 'custom_governance'}
        return frames[table]
    monkeypatch.setattr(m, 'read_lakehouse_table', read)
    return make, frames


@pytest.mark.spark
def test_spark_timeframe_pagination_operations_and_volume(metadata_frames, spark_session):
    """Aggregate all Runs, keep execution/asset scopes separate and compare matching operations."""
    make, frames = metadata_frames
    records = []
    def run(run_id, pipeline, workspace, age, status, duration, ops=None, version=None):
        start = NOW - timedelta(days=age)
        records.append({'run_id': run_id, 'pipeline_id': pipeline, 'workspace_id': workspace, 'started_at': start,
                        'completed_at': start + timedelta(seconds=duration) if duration is not None else None,
                        'status': status, 'boundary_completed': status != 'incomplete', 'execution_mode': 'ungoverned',
                        'pipeline_version': version, 'run_schema_version': 4, '_notebook_name': pipeline, '_workspace_name': workspace,
                        'operations': json.dumps(ops if ops is not None else [_operation(), _operation('target')]), 'failures': '[]'})
    run('old', 'p', 'w1', 10, 'failed', 1)
    run('r1', 'p', 'w1', 2, 'failed', 60)
    run('r2', 'p', 'w1', 1, 'ungoverned_completed', 0)
    run('r3', 'q', 'w1', 0, 'incomplete', None)
    run('w2', 'p', 'w2', 0, 'failed', -1)
    run('versioned', 'p', 'w1', 3, 'ungoverned_completed', 30, version=2)
    make('METADATA_PIPELINE_RUN', records, (*m._RUN_COLUMNS, 'operations', 'failures'))
    ctx = {'config': {'engineering_metadata_schema': 'custom_engineering', 'governance_metadata_schema': 'custom_governance'}}
    original = spark_session.conf.get('spark.sql.session.timeZone')
    spark_session.conf.set('spark.sql.session.timeZone', 'Pacific/Honolulu')
    try:
        data = m._load_overview(ctx, FILTERS, 1)
        assert data['totals']['pipelines'] == 3
        assert data['totals']['runs'] == 5
        assert 'total_seconds' not in data['totals']
        assert data['totals']['timed_runs'] == 3
        assert data['pipelines']['truncated']
        row = data['pipelines']['rows'][0]
        assert row['tables_read'] == 1 and row['tables_written'] == 1
        assert 'operations' not in row
        assert sum(r['runs'] for r in data['series']) == 5
        assert data['series'][-1]['bucket'] == int(NOW.timestamp() // 86400) * 86400
        page2 = m._load_overview(ctx, FILTERS, 1, 1)
        assert (page2['pipelines']['rows'][0]['workspace_id'], page2['pipelines']['rows'][0]['pipeline_id']) != (row['workspace_id'], row['pipeline_id'])
        details = m._load_pipeline(ctx, FILTERS, 'w1', 'p', 1)
        assert details['runs']['rows'][0]['run_id'] == 'r2'
        assert details['runs']['truncated']
        loaded = m._load_run(ctx, 'r2', 'w1')
        assert m._row_measure(loaded['operations'][1]) == '0 committed'
        assert m._operation_counts(loaded['operations'])['tables_read'] == 1
        compare = m._load_operation_history(ctx, {**FILTERS, 'workspace_id': 'w1', 'pipeline_id': 'p', 'version': None}, _operation())
        assert {r['run_id'] for r in compare['rows']} == {'r1', 'r2'}
        assert all(r['rows'] == 120 and r['duration_seconds'] == 10 for r in compare['rows'])
        # Same Run changes in place: fresh reads must show its final state once.
        from pyspark.sql import functions as F
        frames['METADATA_PIPELINE_RUN'] = frames['METADATA_PIPELINE_RUN'].withColumn('status', F.when(F.col('run_id') == 'r3', 'failed').otherwise(F.col('status')))
        updated = m._load_overview(ctx, {**FILTERS, 'workspace_id': 'w1', 'pipeline_id': 'q'}, 25)
        assert updated['totals']['runs'] == 1 and updated['pipelines']['rows'][0]['outcome'] == 'Failing'
        empty = m._load_overview(ctx, {**FILTERS, 'workspace_id': 'absent'}, 25)
        assert empty['totals']['runs'] == 0 and empty['today']['pipelines'] == 0
        assert all(r['runs'] == 0 for r in empty['series'])
    finally:
        spark_session.conf.set('spark.sql.session.timeZone', original)


@pytest.mark.spark
def test_asset_drilldown_uses_exact_keys_latest_snapshot_and_activation_revision(metadata_frames):
    """Never mix namesakes, profile columns across snapshots or an old active revision."""
    make, frames = metadata_frames
    asset = dict(asset_workspace_id='asset-space', table_id='orders', asset_type='TABLE')
    other = {**asset, 'asset_workspace_id': 'other-space'}
    catalogue_columns = (*m._ASSET_KEY, 'table_name', 'schema_name', 'asset_workspace_name', 'item_id', 'store_type', 'layer',
                         'relative_path', 'file_format', 'is_active', 'columns_json', 'load_strategy')
    make('METADATA_DATA_CATALOGUE', [{**asset, 'table_name': 'orders', 'columns_json': '[{"column_id":"id","column_name":"id","data_type":"int"}]'},
                                     {**other, 'table_name': 'foreign'}], catalogue_columns)
    make('METADATA_DATA_CONTRACT', [{**asset, 'contract_id': 'c', 'contract_version': 1, 'status': 'frozen'},
                                    {**other, 'contract_id': 'foreign', 'contract_version': 2, 'status': 'draft'}],
         (*m._ASSET_KEY, 'contract_id', 'contract_version', 'status'))
    make('METADATA_DATA_CONTRACT_ACTIVATION', [{**asset, 'contract_id': 'c', 'contract_version': 1, 'revision': 1, 'status': 'active', 'activated_at': NOW},
                                               {**asset, 'contract_id': 'c', 'contract_version': 1, 'revision': 2, 'status': 'revoked', 'activated_at': NOW}],
         (*m._ASSET_KEY, 'contract_id', 'contract_version', 'revision', 'status', 'activated_at'))
    cols = (*m._ASSET_KEY, 'profile_snapshot_id', 'run_id', 'column_name', 'data_type', 'row_count', 'null_percent', 'distinct_count',
            'mean_value', 'min_value', 'max_value', 'profile_scope', 'profiling_max_rows', '_committed_at')
    make('METADATA_DATA_PROFILED', [
        {**asset, 'profile_snapshot_id': 'old', 'run_id': 'r1', 'column_name': 'id', '_committed_at': NOW - timedelta(days=1), 'row_count': 500},
        {**asset, 'profile_snapshot_id': 'latest', 'run_id': 'r2', 'column_name': 'id', '_committed_at': NOW, 'row_count': 120},
        {**asset, 'profile_snapshot_id': 'latest', 'run_id': 'r2', 'column_name': 'name', '_committed_at': NOW, 'row_count': 120},
        {**other, 'profile_snapshot_id': 'foreign', 'column_name': 'id', '_committed_at': NOW, 'row_count': 999},
    ], cols)
    ctx = {'config': {'engineering_metadata_schema': 'custom_engineering', 'governance_metadata_schema': 'custom_governance'}}
    preferred = m._load_asset(ctx, asset, selected_run_id='r1')
    assert preferred['profile']['rows'][0]['profile_snapshot_id'] == 'old'
    data = m._load_asset(ctx, asset)
    assert data['unavailable'] == []
    assert data['catalogue']['rows'][0]['table_name'] == 'orders'
    assert len(data['profile']['rows']) == 2
    assert {r['profile_snapshot_id'] for r in data['profile']['rows']} == {'latest'}
    assert data['activations']['rows'][0]['status'] == 'revoked'
    assert data['contracts']['rows'][0]['contract_id'] == 'c'
    del frames['METADATA_DATA_CONTRACT']
    del frames['METADATA_DATA_PROFILED']
    unavailable = m._load_asset(ctx, asset)
    assert set(unavailable['unavailable']) == {'contracts', 'profile'}
    assert 'contracts' not in unavailable and 'profile' not in unavailable


@pytest.mark.spark
def test_latest_status_recovery_incomplete_and_today_kpi(metadata_frames):
    """Nine failures then a pass is one passing pipeline; incomplete is failing."""
    make, _ = metadata_frames
    from zoneinfo import ZoneInfo
    zone = ZoneInfo('Asia/Singapore')
    rows = []
    def add(identity, pipeline, workspace, when, status, mode='ungoverned'):
        rows.append({'run_id': identity, 'pipeline_id': pipeline, 'workspace_id': workspace, 'started_at': when,
                     'completed_at': when + timedelta(seconds=30) if status != 'incomplete' else None,
                     'status': status, 'boundary_completed': status in {'succeeded', 'ungoverned_completed'}, 'execution_mode': mode,
                     'pipeline_version': None, 'run_schema_version': 4, '_notebook_name': 'Orders', '_workspace_name': workspace,
                     'operations': json.dumps([_operation()]), 'failures': '[]'})
    for i in range(9):
        add(f'failure-{i}', 'recovered', 'w1', NOW - timedelta(hours=3, minutes=10-i), 'failed', 'governed')
    add('latest-pass', 'recovered', 'w1', NOW - timedelta(minutes=1), 'ungoverned_completed')
    add('unfinished', 'unfinished', 'w1', NOW - timedelta(minutes=5), 'incomplete', 'governed')
    add('other-workspace', 'recovered', 'w2', NOW - timedelta(hours=1), 'failed')
    add('yesterday-only', 'old', 'w1', NOW - timedelta(days=1), 'succeeded', 'governed')
    make('METADATA_PIPELINE_RUN', rows, (*m._RUN_COLUMNS, 'operations', 'failures'))
    ctx = {'config': {'engineering_metadata_schema': 'custom_engineering', 'audit_timezone': 'Asia/Singapore'}}
    filters = {**FILTERS, 'timezone_name': 'Asia/Singapore', 'start': datetime(2026,12,9,tzinfo=zone), 'end': datetime(2026,12,11,tzinfo=zone)}
    data = m._load_overview(ctx, filters, 25, now=NOW)
    assert data['today'] == {'pipelines': 3, 'passing': 1, 'failing': 2, 'date': '2026-12-10'}
    recovered = next(r for r in data['pipelines']['rows'] if r['pipeline_id'] == 'recovered' and r['workspace_id'] == 'w1')
    assert recovered['runs'] == 10 and recovered['outcome'] == 'Passing'
    failing = m._load_overview(ctx, {**filters, 'status': 'Failing'}, 25, now=NOW)
    assert {(r['workspace_id'],r['pipeline_id']) for r in failing['pipelines']['rows']} == {('w1','unfinished'),('w2','recovered')}
    assert sum(r['count'] for r in data['workload']) == 4
    assert sum(r['count'] for r in failing['workload']) == 2
    assert data['health'] == {'pipelines': 4, 'passing': 2, 'failing': 2}
    assert failing['today'] == data['today']  # Toggle must not turn the KPI denominator into failing-only.
    passing = m._load_overview(ctx, {**filters, 'status': 'Passing'}, 25, now=NOW)
    assert passing['totals']['runs'] == 11  # Includes recovered failures; filters apply after selecting latest status.
    today_modes = {r['execution_mode']: r['pipelines'] for r in data['series'] if datetime.fromtimestamp(r['bucket'],zone).date() == NOW.astimezone(zone).date()}
    assert today_modes == {'governed': 1, 'ungoverned': 2}
    assert '33%' in m._render_overview(data)
    assert 'Total duration' not in m._render_overview(data)


@pytest.mark.spark
def test_local_midnight_and_dst_buckets_ignore_spark_session_zone(metadata_frames, spark_session):
    """Local calendar days and a 23-hour DST day preserve exact UTC instants."""
    from zoneinfo import ZoneInfo
    make, _ = metadata_frames
    singapore = ZoneInfo('Asia/Singapore')
    boundary = datetime(2026,12,10,tzinfo=singapore)
    rows = []
    for i, when in enumerate((boundary-timedelta(seconds=1), boundary)):
        rows.append({'run_id': str(i), 'pipeline_id': 'p', 'workspace_id': 'w', 'started_at': when,
                     'completed_at': when+timedelta(seconds=1), 'status': 'ungoverned_completed', 'boundary_completed': True,
                     'execution_mode': 'ungoverned', 'run_schema_version': 4, '_notebook_name': 'Orders', '_workspace_name': 'Engineering',
                     'operations': json.dumps([_operation()]), 'failures': '[]'})
    make('METADATA_PIPELINE_RUN', rows, (*m._RUN_COLUMNS,'operations','failures'))
    ctx={'config':{'engineering_metadata_schema':'custom_engineering','audit_timezone':'Asia/Singapore'}}
    filters={**FILTERS,'start':boundary-timedelta(days=1),'end':boundary+timedelta(days=1),'timezone_name':'Asia/Singapore'}
    previous=spark_session.conf.get('spark.sql.session.timeZone')
    spark_session.conf.set('spark.sql.session.timeZone','Pacific/Honolulu')
    try:
        data=m._load_overview(ctx,filters,25,now=boundary+timedelta(hours=1))
        assert data['today']['pipelines']==1 and data['today']['passing']==1
        assert [(datetime.fromtimestamp(r['bucket'],singapore).date().isoformat(),r['runs']) for r in data['series'] if r['execution_mode']=='ungoverned'] == [('2026-12-09',1),('2026-12-10',1)]
        ny=ZoneInfo('America/New_York')
        empty=m._runs(ctx,**{**filters,'workspace_id':'absent'})
        series=m._series(empty,datetime(2026,3,7,tzinfo=ny),datetime(2026,3,10,tzinfo=ny),'America/New_York')
        buckets=sorted({r['bucket'] for r in series})
        assert [b-a for a,b in zip(buckets,buckets[1:])]==[86400,82800]
        assert '20:00' in m._time(NOW,'Asia/Singapore')
        assert spark_session.conf.get('spark.sql.session.timeZone')=='Pacific/Honolulu'
    finally:
        spark_session.conf.set('spark.sql.session.timeZone',previous)


def test_name_selectors_and_dynamic_configured_timezone(monkeypatch):
    """Names select stable identities and Today advances in the configured zone."""
    from IPython import display as ip
    config={'audit_timezone':'Asia/Singapore'}
    class Clock(datetime):
        @classmethod
        def now(cls,tz=None):
            return datetime(2026,12,10,23,30,tzinfo=UTC).astimezone(tz or UTC)
    monkeypatch.setattr(m,'datetime',Clock)
    monkeypatch.setattr(ip,'display',lambda *a,**k:None)
    monkeypatch.setattr(m,'resolve_fabric_context',lambda **kw:(config,'g',{}))
    names=[{'workspace_id':w,'pipeline_id':'p','_workspace_name':'Engineering','_notebook_name':'Orders','started_at':NOW.timestamp()} for w in ('w1','w2')]
    monkeypatch.setattr(m,'_load_names',lambda ctx:names)
    seen=[]
    def load(ctx,filters,limit,page=0,**kwargs):
        seen.append(filters)
        return _snapshot(filters)
    monkeypatch.setattr(m,'_load_overview',load)
    ui=m.widget_operations_dashboard()
    controls=ui['controls']
    assert controls['start'].value.isoformat()=='2026-12-11'
    assert controls['workspace']['search'].options==('All workspaces','Engineering','Engineering · 2')
    controls['workspace']['search'].value='Engineering · 2'
    controls['pipeline']['search'].value='Orders · Engineering'
    ui['refresh']()
    assert seen[-1]['workspace_id']=='w2' and seen[-1]['pipeline_id']=='p'
    assert 'w2' not in controls['workspace']['search'].value
    controls['outcome'].value='Failing'
    assert seen[-1]['status']=='Failing'
    controls['start'].value=controls['start'].value-timedelta(days=10)
    assert controls['period'].value==0
    config['audit_timezone']='America/New_York'
    controls['failing_today'].click()
    assert seen[-1]['start'].date().isoformat()=='2026-12-10'
    assert seen[-1]['timezone_name']=='America/New_York'
    assert seen[-1]['status']=='Failing'


def test_workload_bands_are_recorded_work_and_never_substitute_profile_counts():
    """Use Read rows plus Write inputs; incomplete measurement is Unknown."""
    assert m._workload_bands(json.dumps([_operation(),_operation('target')]),4)==('1–10k','1–2')
    assert m._workload_bands(json.dumps([_operation(count=0),_operation('target',count=0)]),4)==('0','1–2')
    assert m._workload_bands(json.dumps([_operation(count=None),_operation('target')]),4)==('Unknown','1–2')
    assert m._workload_bands('[',4)==('Unknown','Unknown')
    assert m._workload_bands('[]',4)==('0','0')
    chart=m._render_workload([{'duration_band':'1–5 min','rows':'1–10k','datasets':'1–2','count':3}])
    assert '>3</td>' in chart
    assert 'Read rows + Write input rows' in chart
    missing=m._render_workload([{'duration_band':'Unknown','rows':'Unknown','datasets':'1–2','count':1}])
    assert '<th scope="col">Unknown</th>' in missing
    assert '<th scope="row">Unknown</th>' in missing


def test_recorded_quantities_are_separate_and_unknown_is_not_zero():
    """Separate returned, input, committed and physical-byte quantities."""
    read, write = _operation(count=100), _operation('target', count=80)
    result = m._operation_summary(json.dumps([read, write]), 4)
    assert result['read_rows'] == 100 and result['write_input_rows'] == 80
    assert result['committed_rows'] == 0 and result['output_bytes'] is None
    write['metrics']['output_bytes'] = 2048
    assert m._operation_summary(json.dumps([read, write]), 4)['output_bytes'] == 2048
    read['metrics']['rows_read'] = None
    assert m._operation_summary(json.dumps([read, write]), 4)['read_rows'] is None
    assert m._operation_summary(None, 4)['tables_read'] is None


def test_shared_timeline_uses_overlap_union_and_never_invents_stage_durations():
    """Overlapping intervals leave only actual uncovered time as untracked."""
    start = NOW.timestamp()
    first, second = _operation(), _operation('target')
    first.update(started_at=NOW.isoformat(), completed_at=(NOW + timedelta(seconds=60)).isoformat())
    second.update(started_at=(NOW + timedelta(seconds=30)).isoformat(), completed_at=(NOW + timedelta(seconds=90)).isoformat())
    run = {'started_at': start, 'completed_at': start+120, 'operations': [first, second]}
    html = m._timeline(run, 'Asia/Singapore')
    assert 'Other / untracked time: 30 sec' in html
    assert 'left:25.0000%' in html and 'width:50.0000%' in html
    second['completed_at'] = None
    assert 'some operation timings are missing' in m._timeline(run, 'UTC')
    assert 'Other / untracked time: 30 sec' not in m._timeline(run, 'UTC')
    first['stages'] = [{'stage': 'profile', 'status': 'failed'}]
    html = m._render_operation_checks(first)
    assert '<details open>' in html and 'Stage durations are not retained' in html
    assert m._duration(3898) == '1 hr 4 min 58 sec'
    assert m._duration(0.17) == 'Under 1 second'


@pytest.mark.spark
def test_workspace_totals_and_prior_success_baseline_cover_all_pages(metadata_frames):
    """Compare prior successes of one version and aggregate beyond the page."""
    make, frames = metadata_frames
    records = []
    for i, (pipeline, status, duration, version) in enumerate([
        ('p', 'succeeded', 60, 1), ('p', 'succeeded', 60, 1),
        ('p', 'failed', 9000, 1), ('p', 'succeeded', 999, 2),
        ('p', 'succeeded', 120, 1), ('q', 'incomplete', None, 1)]):
        start = NOW-timedelta(hours=8-i)
        records.append({'run_id': f'r{i}', 'pipeline_id': pipeline, 'workspace_id': 'w', 'started_at': start,
                        'completed_at': start+timedelta(seconds=duration) if duration is not None else None,
                        'status': status, 'boundary_completed': status == 'succeeded', 'execution_mode': 'governed',
                        'pipeline_version': version, 'run_schema_version': 4, '_notebook_name': pipeline,
                        '_workspace_name': 'Engineering', 'operations': json.dumps([_operation(), _operation('target')])})
    make('METADATA_PIPELINE_RUN', records, (*m._RUN_COLUMNS, 'operations'))
    ctx = {'config': {'engineering_metadata_schema': 'custom_engineering', 'governance_metadata_schema': 'custom_governance'}}
    data = m._load_overview(ctx, FILTERS, 1, now=NOW, sort='duration')
    row = data['pipelines']['rows'][0]
    assert row['pipeline_id'] == 'p' and row['usual_seconds'] == 60
    assert row['baseline_runs'] == 2 and row['duration_ratio'] == 2
    pipeline = m._load_pipeline(ctx, FILTERS, 'w', 'p', 1)
    assert pipeline['runs']['rows'][0]['usual_seconds'] == 60
    assert pipeline['runs']['rows'][0]['baseline_runs'] == 2
    assert data['pipelines']['truncated']
    workspace = data['workspaces'][0]
    assert workspace['pipelines'] == 2 and workspace['failing'] == 1
    assert workspace['read_rows'] == 240 and workspace['write_input_rows'] == 240
    assert workspace['output_bytes'] is None and 'total_seconds' not in workspace
