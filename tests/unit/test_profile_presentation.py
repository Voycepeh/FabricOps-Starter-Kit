"""Automatic profiles reuse current aggregates and cannot break operations."""
# ruff: noqa: D103, F811
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock

import IPython
import pytest

from fabricops_kit import orchestrate_read, orchestrate_write, profile_table, setup_pipeline
from fabricops_kit.pipeline import shared as presentation
from fabricops_kit.pipeline import shared
from tests.unit.test_pipeline_session import runtime  # noqa: F401


@pytest.fixture
def compact_profile(spark_session):
    return spark_session.createDataFrame(
        [('amount', 'double', 1234, 1200, 34, 2.755, 100, 8.104, 12.3456, 1.2345, '1', 2., 3., 4., '9')],
        shared.PROFILE_DATAFRAME_COLUMNS,
    )


def test_fallback_formats_canonical_metrics_without_changing_values(compact_profile, monkeypatch, capsys):
    import IPython.display
    html_display = Mock()
    monkeypatch.setattr(IPython.display, 'display', html_display)
    monkeypatch.setattr(IPython, 'get_ipython', lambda: None)
    preview = presentation.capture_profile_presentation(compact_profile, scope={'profile_scope': 'full_table'})
    presentation.display_profile_presentations([preview])
    html_display.assert_called_once()
    html = html_display.call_args.args[0].data
    assert 'Complete table' in capsys.readouterr().out
    assert 'amount' in html and '1,234' in html and '2.75%' in html and '12.35' in html
    assert 'Distinct % (all rows)' in html
    assert 'overflow-x:auto' in html
    assert compact_profile.first().MEAN == 12.3456


@pytest.mark.parametrize('fails', [False, True])
def test_native_display_uses_detached_rows_and_falls_back(compact_profile, monkeypatch, capsys, fails):
    display = Mock(side_effect=RuntimeError('renderer unavailable') if fails else None)
    monkeypatch.setattr(IPython, 'get_ipython', lambda: SimpleNamespace(kernel=object(), user_ns={'display': display}))
    preview = presentation.capture_profile_presentation(compact_profile, scope={'profile_scope': 'full_table'})
    presentation.display_profile_presentations([preview])
    display.assert_called_once()
    rendered = display.call_args.args[0]
    assert rendered is not compact_profile
    assert rendered.first()['Rows'] == '1,234'
    output = capsys.readouterr().out
    assert 'Statistical profile' in output
    assert 'Statistical profile display unavailable' not in output


def test_preview_has_row_and_cell_bounds(compact_profile):
    from pyspark.sql import functions as F
    wide = compact_profile.crossJoin(compact_profile.sparkSession.range(110)).drop('id')
    wide = wide.withColumn('MIN_VALUE', F.lit('x' * 10000))
    preview = presentation.capture_profile_presentation(wide, scope={'profile_scope': 'bounded_selection', 'profiling_max_rows': 50}, dry_run=True)
    assert len(preview['rows']) == 100
    assert max(len(cell) for row in preview['rows'] for cell in row) == 120
    assert 'First 100 columns' in preview['title']
    assert 'at most 50 rows' in preview['title'] and 'not the entire table' in preview['title']
    assert 'Dry Run (not persisted)' in preview['title']


def test_capture_and_output_errors_are_nonfatal(monkeypatch):
    broken = Mock()
    broken.columns = []
    broken.select.side_effect = RuntimeError('collect unavailable')
    assert presentation.capture_profile_presentation(broken, scope={'profile_scope': 'full_table'}) is None
    monkeypatch.setattr('builtins.print', Mock(side_effect=OSError('closed output')))
    presentation.display_profile_presentations([None, {'title': 'profile'}])


def test_standalone_automatically_presents_once_at_verbose_false(spark_session, monkeypatch, capsys):
    source = spark_session.createDataFrame([(1,), (2,)], ['id'])
    calculate = Mock(wraps=shared.build_profile_dataframe)
    monkeypatch.setattr(shared, 'build_profile_dataframe', calculate)
    result = profile_table(dataframe=source, verbose=False)
    assert set(result) == {'profile', 'frequency_profile', 'row_count'}
    assert result['frequency_profile'] is None
    calculate.assert_called_once_with(source)
    output = capsys.readouterr().out
    assert output.count('Statistical profile ' + chr(183)) == 1
    assert 'Supplied DataFrame' in output
    assert 'Dry Run' not in output
    assert result['profile'].first().ROW_COUNT == 2


@pytest.mark.parametrize('mode', ['Dry Run', 'Ungoverned'])
@pytest.mark.parametrize('operation', ['read', 'write'])
def test_public_orchestration_summary_includes_current_profile_rendering(runtime, compact_profile, monkeypatch, capsys, mode, operation):
    setup_pipeline(pipeline_mode=mode)
    for owner in (runtime.read, runtime.write):
        monkeypatch.setattr(owner, 'schedule_table_profiling', shared.schedule_table_profiling)
    monkeypatch.setattr(shared, 'profiling_completion_history', lambda *a, **kw: {})
    monkeypatch.setattr(shared, 'resolve_catalogue_table_identity', lambda *a, **kw: {
        'table_id': 'orders', 'asset_workspace_id': 'dev', 'store_kind': 'lakehouse', 'store': 'Bronze', 'schema': 'demo', 'table_name': 'orders'})
    monkeypatch.setattr(shared, 'get_spark_session', lambda *a, **kw: compact_profile.sparkSession)
    monkeypatch.setattr(shared, 'read_lakehouse_table', lambda *a, **kw: runtime.frame)
    calculate = Mock(return_value=compact_profile)
    monkeypatch.setattr(shared, 'build_profile_dataframe', calculate)
    persisted = Mock(return_value={'profile': compact_profile.cache(), 'frequency_profile': None, 'row_count': 1234})
    monkeypatch.setattr(shared, '_persist_profile_observation', persisted)
    runtime.publication.return_value = {'published': True, 'table_id': 'orders', 'status': 'passed'}
    capsys.readouterr()
    if operation == 'read':
        result = orchestrate_read(store='Bronze', schema='demo', table_name='orders')
    else:
        result = orchestrate_write(runtime.frame, store='Bronze', schema='demo', table_name='orders', write_mode='overwrite')
    output = capsys.readouterr().out
    assert output.index(f'FabricOps {operation.upper()} Summary') > output.index('Statistical profile')
    assert output.count('Statistical profile') == 1
    assert ('Dry Run (not persisted)' in output) is (mode == 'Dry Run')
    assert ('Complete table' in output) is (mode != 'Dry Run' or operation == 'read')
    calculate.assert_called_once()
    assert persisted.call_count == (mode == 'Ungoverned')
    assert result['profile_result']['activities']['grain']['status'] == 'skipped'
    assert result['profile_result']['activities']['frequency']['status'] == 'skipped'
    if mode == 'Ungoverned':
        assert not compact_profile.is_cached


@pytest.mark.parametrize('mode', ['Dry Run', 'Ungoverned'])
@pytest.mark.parametrize('disabled', [False, True])
def test_skipped_profiles_have_no_calculation_or_presentation(runtime, monkeypatch, capsys, mode, disabled):
    session = setup_pipeline(pipeline_mode=mode, profiling_enabled=not disabled)
    monkeypatch.setattr(runtime.read, 'schedule_table_profiling', shared.schedule_table_profiling)
    monkeypatch.setattr(shared, 'profiling_completion_history', lambda *a, **kw: {'standard': {'last_success': datetime.now(UTC).isoformat()}})
    calculate = Mock(side_effect=AssertionError('no physical calculation permitted'))
    monkeypatch.setattr(shared, 'execute_table_profile', calculate)
    result = orchestrate_read(store='Bronze', schema='demo', table_name='orders')
    assert result['profile_result']['activities']['standard']['status'] == 'skipped'
    assert session.plan.evidence['profiling']
    calculate.assert_not_called()
    assert 'Statistical profile' not in capsys.readouterr().out


def test_presentation_reuses_materialized_profile_without_source_scan(spark_session):
    accumulator = spark_session.sparkContext.accumulator(0)
    def record(value):
        accumulator.add(1)
        return (value,)
    source = spark_session.createDataFrame(spark_session.sparkContext.parallelize([1, 2, 3], 1).map(record), 'id long')
    profile = shared.build_profile_dataframe(source).cache()
    try:
        profile.count()  # Existing profiling/persistence action, before presentation.
        calculated = accumulator.value
        assert calculated > 0
        preview = presentation.capture_profile_presentation(profile, scope={'profile_scope': 'full_table'})
        presentation.display_profile_presentations([preview])
        assert accumulator.value == calculated
    finally:
        profile.unpersist()


def test_persisted_profile_uses_existing_canonical_metric_names(compact_profile):
    renamed = compact_profile
    for raw, persisted, _, _ in presentation._METRICS:
        renamed = renamed.withColumnRenamed(raw, persisted)
    preview = presentation.capture_profile_presentation(renamed, scope={'profile_scope': 'full_table'})
    assert preview['rows'][0][0:3] == ('amount', 'double', '1,234')
    assert preview['rows'][0][8] == '12.35'


def test_bounded_standalone_labels_only_selected_rows(spark_session, capsys):
    source = spark_session.createDataFrame([(1,), (2,), (3,)], ['id'])
    result = profile_table(dataframe=source, verbose=False, context={
        '_profile_scope': {'profile_scope': 'bounded_selection', 'profiling_max_rows': 1}})
    assert result['profile'].first().ROW_COUNT == 1
    output = capsys.readouterr().out
    assert 'Bounded selection (at most 1 rows); not the entire table' in output
    assert 'Complete table' not in output


@pytest.mark.parametrize('profiling_fails', [False, True])
def test_display_failure_preserves_committed_write_and_profiling_failures(runtime, compact_profile, monkeypatch, capsys, profiling_fails):
    setup_pipeline(pipeline_mode='Ungoverned')
    monkeypatch.setattr(runtime.write, 'schedule_table_profiling', shared.schedule_table_profiling)
    monkeypatch.setattr(shared, 'profiling_completion_history', lambda *a, **kw: {})
    monkeypatch.setattr(shared, 'resolve_catalogue_table_identity', lambda *a, **kw: {
        'table_id': 'orders', 'asset_workspace_id': 'dev', 'store_kind': 'lakehouse', 'store': 'Bronze', 'schema': 'demo', 'table_name': 'orders'})
    monkeypatch.setattr(shared, 'read_lakehouse_table', lambda *a, **kw: runtime.frame)
    monkeypatch.setattr(shared, 'build_profile_dataframe', Mock(return_value=compact_profile))
    monkeypatch.setattr(shared, 'get_spark_session', lambda *a, **kw: compact_profile.sparkSession)
    monkeypatch.setattr(shared, 'capture_profile_presentation', Mock(return_value=None))
    persist = Mock(side_effect=RuntimeError('profiling unavailable') if profiling_fails else None,
                   return_value={'profile': compact_profile, 'frequency_profile': None, 'row_count': 1234})
    monkeypatch.setattr(shared, '_persist_profile_observation', persist)
    runtime.publication.return_value = {'published': True, 'table_id': 'orders', 'status': 'passed'}
    if profiling_fails:
        with pytest.raises(RuntimeError, match='profiling unavailable') as error:
            orchestrate_write(runtime.frame, store='Bronze', schema='demo', table_name='orders', write_mode='overwrite')
        assert error.value.published is True
    else:
        result = orchestrate_write(runtime.frame, store='Bronze', schema='demo', table_name='orders', write_mode='overwrite')
        assert result['published'] is True
        assert result['profile_result']['activities']['standard']['status'] == 'passed'
    persist.assert_called_once()
    assert 'Statistical profile' not in capsys.readouterr().out


def test_generic_ipython_display_uses_html_fallback(compact_profile, monkeypatch, capsys):
    import IPython.display
    generic_display = Mock()
    monkeypatch.setattr(IPython.display, 'display', generic_display)
    monkeypatch.setattr(IPython, 'get_ipython', lambda: SimpleNamespace(kernel=object(), user_ns={'display': generic_display}))
    preview = presentation.capture_profile_presentation(compact_profile, scope={'profile_scope': 'full_table'})
    presentation.display_profile_presentations([preview])
    generic_display.assert_called_once()
    html = generic_display.call_args.args[0].data
    assert 'amount' in html and '1,234' in html
    assert 'DataFrame[' not in html
    assert 'overflow-x:auto' in html


def test_fabric_display_wrapped_in_ipython_module_is_used(compact_profile, monkeypatch, capsys):
    display = Mock()
    display.__module__ = "IPython.fabric_renderer"
    monkeypatch.setattr(IPython, 'get_ipython', lambda: SimpleNamespace(user_ns={'display': display}))
    preview = presentation.capture_profile_presentation(compact_profile, scope={'profile_scope': 'full_table'})
    presentation.display_profile_presentations([preview])
    display.assert_called_once()
    assert display.call_args.args[0].first()['Rows'] == '1,234'
    assert 'amount' not in capsys.readouterr().out


def test_native_display_from_builtins_without_notebook_kernel(compact_profile, monkeypatch, capsys):
    import builtins
    display = Mock()
    monkeypatch.setattr(builtins, 'display', display, raising=False)
    monkeypatch.setattr(IPython, 'get_ipython', lambda: None)
    preview = presentation.capture_profile_presentation(compact_profile, scope={'profile_scope': 'full_table'})
    presentation.display_profile_presentations([preview])
    display.assert_called_once()
    assert 'amount' not in capsys.readouterr().out


def test_orchestrated_assessment_and_statistics_render_separately(compact_profile, monkeypatch):
    """Fabric keeps its statistical table while AI reasons render once in full HTML."""
    import builtins
    import IPython.display

    native = Mock()
    html_display = Mock()
    monkeypatch.setattr(builtins, 'display', native, raising=False)
    monkeypatch.setattr(IPython.display, 'display', html_display)
    monkeypatch.setattr(IPython, 'get_ipython', lambda: None)
    preview = presentation.capture_profile_presentation(compact_profile, scope={'profile_scope': 'full_table'})
    reason = 'Confirm the business purpose. ' * 40 + 'FINAL_REASON_SENTINEL'
    preview['sensitivity_assessment'] = {
        'classification': 'Confidential', 'human_review_required': True,
        'columns': [{'column_name': 'amount', 'classification': 'Restricted', 'rationale': reason}]}
    presentation.display_profile_presentations([preview])
    native.assert_called_once()
    html_display.assert_called_once()
    html = html_display.call_args.args[0].data
    assert reason in html and 'AI Suggested Sensitivity Assessment' in html
    assert '<details' not in html
    statistics = native.call_args.args[0]
    assert 'Suggested classification' not in statistics.columns
    assert statistics.first()['Rows'] == '1,234'


def test_skipped_profile_shows_confirmed_snapshot_in_audit_timezone(spark_session, monkeypatch, capsys):
    from fabricops_kit.pipeline import shared
    persisted = spark_session.createDataFrame(
        [("workspace-1", "orders", "snapshot-1", "amount", "double", 2, 2, 0,
          0.0, 2, 100.0, 1.5, 0.5, "1", 1.25, 1.5, 1.75, "2")],
        ["workspace_id", "table_id", "profile_snapshot_id", "column_name", "data_type",
         "row_count", "non_null_count", "null_count", "null_percent", "distinct_count",
         "distinct_percent", "mean_value", "stddev_value", "min_value",
         "percentile_25_value", "median_value", "percentile_75_value", "max_value"],
    )
    monkeypatch.setattr(shared, 'read_lakehouse_table', lambda *a, **kw: persisted)
    output = []
    shared._show_previous_table_profile(
        "orders",
        {"last_success": "2026-11-13T01:30:00+00:00", "profile_snapshot_id": "snapshot-1"},
        context={"config": {"audit_timezone": "Asia/Singapore"}, "scope_workspace_id": "workspace-1"},
        spark_session=spark_session, presentations=output,
    )
    assert len(output) == 1
    assert "Profiling skipped; showing previous state as of 2026-11-13 09:30:00" in output[0]["title"]
    assert "[Asia/Singapore]" in output[0]["title"]
    assert output[0]["rows"][0][0] == "amount"


def test_no_previous_snapshot_means_no_reused_profile(spark_session, monkeypatch):
    from fabricops_kit.pipeline import shared
    read = Mock(side_effect=AssertionError("no metadata read expected"))
    monkeypatch.setattr(shared, 'read_lakehouse_table', read)
    output = []
    shared._show_previous_table_profile(
        "orders", {"last_success": "2026-11-13T01:30:00+00:00"},
        context={"config": {"audit_timezone": "Asia/Singapore"}, "scope_workspace_id": "workspace-1"},
        spark_session=spark_session, presentations=output,
    )
    assert output == []
    read.assert_not_called()


@pytest.mark.parametrize('mode', ['Dry Run', 'Ungoverned'])
@pytest.mark.parametrize('operation', ['read', 'write'])
def test_skipped_table_profile_reuses_snapshot_in_all_execution_modes(runtime, monkeypatch, mode, operation):
    setup_pipeline(pipeline_mode=mode)
    for owner in (runtime.read, runtime.write):
        monkeypatch.setattr(owner, 'schedule_table_profiling', shared.schedule_table_profiling)
    previous = {'standard': {'last_success': datetime.now(UTC).isoformat(),
                             'profile_snapshot_id': 'previous-snapshot', 'profile_scope': 'full_table'}}
    monkeypatch.setattr(shared, 'profiling_completion_history', lambda *a, **kw: previous)
    show_previous = Mock(return_value=None)
    monkeypatch.setattr(shared, '_show_previous_table_profile', show_previous)
    calculate = Mock(side_effect=AssertionError('no profile calculation expected'))
    monkeypatch.setattr(shared, 'execute_table_profile', calculate)
    if operation == 'read':
        result = orchestrate_read(store='Bronze', schema='demo', table_name='orders')
    else:
        runtime.publication.return_value = {'published': True, 'table_id': 'orders', 'status': 'passed'}
        result = orchestrate_write(runtime.frame, store='Bronze', schema='demo', table_name='orders', write_mode='overwrite')
    assert result['profile_result']['activities']['standard']['status'] == 'skipped'
    show_previous.assert_called_once()
    assert show_previous.call_args.args[1]['profile_snapshot_id'] == 'previous-snapshot'
    calculate.assert_not_called()


@pytest.mark.parametrize('preview_failure', [False, True])
def test_retained_assessment_uses_exact_metadata_asset_and_snapshot(spark_session, monkeypatch, preview_failure):
    from fabricops_kit.data_contract import shared as engine

    rows = [('data', 'orders', 'TABLE', 'saved', 'amount', 'double', 12, 'original', 'source', 'full_table'),
            ('other', 'orders', 'TABLE', 'saved', 'wrong_workspace', 'double', 99, 'other', 'source', 'full_table'),
            ('data', 'orders', 'TABLE', 'another', 'wrong_snapshot', 'double', 99, 'other', 'source', 'full_table')]
    frame = spark_session.createDataFrame(rows, ['asset_workspace_id', 'table_id', 'asset_type',
        'profile_snapshot_id', 'column_name', 'data_type', 'row_count', 'run_id', 'pipeline_role', 'profile_scope'])
    read = Mock(return_value=frame)
    monkeypatch.setattr(shared, 'read_lakehouse_table', read)
    monkeypatch.setattr(shared, 'profiling_context_key', lambda *a, **kw: ('key', {
        'asset_workspace_id': 'data', 'asset_type': 'TABLE'}))
    if preview_failure:
        monkeypatch.setattr(shared, 'capture_profile_presentation', Mock(side_effect=RuntimeError('renderer failed')))
    context = {'config': {}, 'scope_workspace_id': 'metadata', 'execution_plan': SimpleNamespace(evidence={})}
    saved = shared._show_previous_table_profile('orders', {
        'last_success': '2026-12-01T00:00:00+00:00', 'profile_snapshot_id': 'saved',
        'profile_scope': 'full_table', 'delta_version': 4}, context=context,
        spark_session=spark_session, presentations=[], reuse_for_assessment=True)
    saved['assessment_reference'] = {'asset_workspace_id': 'data', 'table_id': 'orders', 'asset_type': 'TABLE'}
    profile, scope, asset, _, limitations = engine.assessment_profile_evidence(saved, context)
    assert list(profile) == ['amount'] and profile['amount']['row_count'] == 12
    assert scope['profile_snapshot_id'] == 'saved' and scope['run_id'] == 'original'
    assert scope['delta_version'] == 4 and 'historical_profile' in limitations
    assert asset == saved['assessment_reference']
    read.assert_called_once()
    assert read.call_args.args[0] == 'METADATA_DATA_PROFILED'
    assert read.call_args.kwargs['store'] == 'Metadata'
    assert read.call_args.kwargs['context']['scope_workspace_id'] == 'metadata'


@pytest.mark.parametrize('operation', ['read', 'write'])
def test_incremental_assessment_defaults_to_full_table_profiles(runtime, monkeypatch, operation):
    from fabricops_kit.data_contract import shared as engine

    session = setup_pipeline(pipeline_mode='Ungoverned', sensitivity_assessment_enabled=True)
    full_profile = {'profile': [{'COLUMN_NAME': 'id', 'DATA_TYPE': 'string', 'ROW_COUNT': 200}],
        'profile_scope': 'full_table', 'activities': {'standard': {'status': 'passed', 'profile_snapshot_id': 'full'}},
        'assessment_reference': {'asset_workspace_id': 'dev', 'table_id': 'orders', 'asset_type': 'TABLE'}}
    profiler = Mock(return_value=full_profile)
    assessor = Mock(return_value={'assessment_status': 'completed', 'ai_status': 'completed',
                                 'classification': 'Restricted', 'columns': []})
    monkeypatch.setattr(engine, 'assess_sensitivity_profile', assessor)
    owner = runtime.read if operation == 'read' else runtime.write
    monkeypatch.setattr(owner, 'schedule_table_profiling', profiler)
    if operation == 'read':
        result = orchestrate_read(store='Bronze', schema='demo', table_name='orders', read_mode='incremental',
            read_parameters={'watermark_column': 'modified_dt'},
            target_store='Silver', target_schema='demo', target_table_name='orders_clean')
    else:
        runtime.publication.return_value = {'published': True, 'table_id': 'orders', 'status': 'passed'}
        result = orchestrate_write(runtime.frame, store='Silver', schema='demo', table_name='orders', write_mode='append_all')
    profiler.assert_called_once()
    assert profiler.call_args.args[:2] == ('orders', operation)
    assert 'dataframe' not in profiler.call_args.kwargs
    assert session.plan.evidence['profiling_configuration']['profiling_max_rows'] is None
    assessor.assert_called_once()
    assert assessor.call_args.args[0] is full_profile
    assert assessor.call_args.args[0]['profile'][0]['ROW_COUNT'] == 200
    assert result['profile_result']['sensitivity_assessment']['assessment_status'] == 'completed'


@pytest.mark.parametrize('change', ['none', 'snapshot', 'workspace', 'scope', 'timezone'])
def test_retained_preview_cache_is_bounded_detached_and_scoped(compact_profile, monkeypatch, change):
    from pyspark.sql import functions as F
    frame = (compact_profile.withColumn('table_id', F.lit('orders'))
        .withColumn('profile_snapshot_id', F.lit('saved')).withColumn('asset_type', F.lit('TABLE'))
        .withColumn('asset_workspace_id', F.lit('data')))
    read = Mock(return_value=frame)
    capture = Mock(side_effect=lambda *a, **kw: {'title': 'Profile', 'headers': ['Column'], 'rows': [['amount']], 'spark_session': frame.sparkSession})
    descriptor = {'asset_workspace_id': 'data', 'asset_type': 'TABLE'}
    monkeypatch.setattr(shared, 'read_lakehouse_table', read)
    monkeypatch.setattr(shared, 'capture_profile_presentation', capture)
    monkeypatch.setattr(shared, 'profiling_context_key', lambda *a, **kw: ('key', descriptor))
    context = {'config': {}, 'execution_plan': SimpleNamespace(evidence={})}
    previous = {'last_success': '2026-12-01T00:00:00+00:00', 'profile_snapshot_id': 'saved'}
    output = []
    def show(assessment=False):
        return shared._show_previous_table_profile('orders', previous, context=context,
            spark_session=frame.sparkSession, presentations=output, reuse_for_assessment=assessment)
    show()
    output[0]['rows'][0][0] = 'changed by UI'
    if change == 'snapshot':
        previous['profile_snapshot_id'] = 'new'
    elif change == 'workspace':
        descriptor['asset_workspace_id'] = 'other'
    elif change == 'scope':
        previous.update(profile_scope='bounded_selection', profiling_max_rows=20)
    elif change == 'timezone':
        context['config']['audit_timezone'] = 'Asia/Singapore'
    show()
    assert read.call_count == capture.call_count == (1 if change == 'none' else 2)
    assert output[1]['rows'][0][0] == 'amount'
    cache = context['execution_plan'].evidence['_retained_profile_preview']
    assert set(cache) == {'key', 'preview'} and 'spark_session' not in cache['preview']
    # Assessment always receives a newly resolved frame, even on a preview hit.
    retained = show(assessment=True)
    assert retained['profile'] is not None
    assert read.call_count == (2 if change == 'none' else 3)
    assert capture.call_count == (1 if change == 'none' else 2)
    from IPython import display as ip
    displayed = Mock()
    monkeypatch.setattr(ip, 'display', displayed)
    shared.display_profile_presentations([cache['preview']])
    assert 'amount' in displayed.call_args.args[0].data


def test_detached_profile_preview_matches_spark_without_actions(compact_profile, monkeypatch):
    """Format already collected rows without Spark or loss of preview limits."""
    DataFrame = type(compact_profile)
    scope = {'profile_scope': 'bounded_selection', 'profiling_max_rows': 50}
    expected = shared.capture_profile_presentation(compact_profile, scope=scope, dry_run=True, table='Example')
    rows = compact_profile.collect()
    monkeypatch.setattr(DataFrame, 'collect', Mock(side_effect=AssertionError('extra Spark collect')))
    actual = shared.capture_profile_presentation(rows, scope=scope, dry_run=True, table='Example')
    assert actual == {key: value for key, value in expected.items() if key != 'spark_session'}
    assert 'spark_session' not in actual
    wide = [rows[0].asDict() for _ in range(101)]
    wide[0]['COLUMN_NAME'] = 'x' * 200
    preview = shared.capture_profile_presentation(wide, scope=scope)
    assert len(preview['rows']) == 100
    assert len(preview['rows'][0][0]) == 120
    assert preview['column_names'][0] == 'x' * 200
    assert 'First 100 columns' in preview['title']
    assert shared.capture_profile_presentation([], scope=scope)['rows'] == []


def test_profile_handoff_collects_once_and_preserves_complete_assessment(compact_profile, monkeypatch):
    """The bounded preview reuses full detached rows without truncating assessment data."""
    from pyspark.sql import functions as F
    DataFrame = type(compact_profile)
    wide = (compact_profile.crossJoin(compact_profile.sparkSession.range(110))
        .withColumn('COLUMN_NAME', F.concat(F.lit('column_'), F.col('id'))).drop('id'))
    monkeypatch.setattr(shared, 'build_profile_dataframe', Mock(return_value=wide))
    source = compact_profile.sparkSession.createDataFrame([(1,)], ['id'])
    collected, collect = [], DataFrame.collect
    def measured(frame):
        rows = collect(frame)
        collected.append(len(rows))
        return rows
    monkeypatch.setattr(DataFrame, 'collect', measured)
    displayed = Mock()
    from importlib import import_module
    monkeypatch.setattr(import_module('fabricops_kit.pipeline.profile_table'), 'display_profile_presentations', displayed)
    with shared.ExecutionTiming('READ') as timing:
        result = profile_table(dataframe=source, verbose=False)
    work = next(phase['workload'] for phase in timing.snapshot()['phases'] if phase['workload'])
    assert work['columns'] == 110 and work['rows'] == 1234
    assert collected == [110]
    assert result['profile'].count() == 110
    preview = displayed.call_args.args[0][0]
    assert len(preview['rows']) == 100
    assert 'First 100 columns' in preview['title']
    assert 'spark_session' not in preview
