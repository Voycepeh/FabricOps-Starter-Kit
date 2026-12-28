"""Dry Run profiling never publishes prepared business aggregates."""
# ruff: noqa: F811
from unittest.mock import Mock

import pytest

from fabricops_kit import setup_pipeline, orchestrate_read, orchestrate_write, finalize_pipeline
from fabricops_kit.pipeline import shared
from tests.unit.test_pipeline_session import runtime  # noqa: F401


@pytest.mark.parametrize("max_rows", [None, 1])
@pytest.mark.parametrize("assessment_state", ["disabled", "completed", "failed"])
def test_read_and_prepared_write_profile_once_then_finalize_without_rescanning(runtime, spark_session, monkeypatch, max_rows, assessment_state):
    """Use real Full aggregates without optional distributions. Only runtime and metadata transport are mocked."""
    rendered = []
    monkeypatch.setattr("IPython.display.display", lambda view: rendered.append(view.data))
    from fabricops_kit.data_contract import shared as assessment
    def assess(value, **kwargs):
        assert kwargs["persist_ai_usage"] is False
        if assessment_state == "failed":
            raise RuntimeError("PRIVATE_SAMPLE")
        return {"assessment_mode": "ai_only", "assessment_status": "completed", "ai_status": "completed",
            "classification": "Restricted", "human_review_required": True,
            "columns": [{"column_name": "id", "classification": "Restricted", "rationale": "Review purpose."}],
            "scope": {"kind": value["profile_scope"]}}
    advisory = Mock(side_effect=assess if assessment_state != "disabled" else AssertionError("Default assessment must remain disabled"))
    monkeypatch.setattr(assessment, 'assess_sensitivity_profile', advisory)
    monkeypatch.setattr(assessment, 'invoke_assessment_ai', advisory)
    source = spark_session.createDataFrame([(1, 'private'), (2, 'private'), (3, 'private')], ['id', 'secret'])
    prepared = spark_session.createDataFrame([(10, 'masked'), (20, 'masked')], ['id', 'secret'])
    monkeypatch.setattr(shared, 'get_spark_session', lambda *a, **kw: spark_session)
    monkeypatch.setattr(runtime.read, 'pipeline_read', lambda **kw: {'dataframe': source, 'table_id': 'source'})
    for owner in (runtime.read, runtime.write):
        monkeypatch.setattr(owner, 'schedule_table_profiling', shared.schedule_table_profiling)
    monkeypatch.setattr(shared, 'profiling_completion_history', lambda *a, **kw: {})
    monkeypatch.setattr(shared, 'resolve_catalogue_table_identity', lambda config, env, table_id, **kw: {
        'table_id': table_id, 'asset_workspace_id': 'dev', 'store_kind': 'lakehouse', 'store': 'Bronze' if table_id == 'source' else 'Silver',
        'schema': 'demo', 'table_name': table_id})
    monkeypatch.setattr(runtime.write, 'pipeline_guardrail_types', lambda *a: {'sensitive_data'})
    monkeypatch.setattr(runtime.write, 'check_sensitive_data', lambda *a, **kw: {
        'status': 'passed', 'can_continue': True, 'dataframe': prepared, 'support_mapping': None})
    calculate = Mock(wraps=shared.execute_table_profile)
    monkeypatch.setattr(shared, 'execute_table_profile', calculate)
    published = []
    monkeypatch.setattr(shared, '_merge_pipeline_run_row', lambda plan, row, **kw: published.append(row))
    session = setup_pipeline(pipeline_mode="Dry Run", profiling_max_rows=max_rows, sensitivity_assessment_enabled=assessment_state != "disabled")
    read = orchestrate_read(store='Bronze', schema='demo', table_name='source')
    write = orchestrate_write(source, store='Silver', schema='demo', table_name='target', write_mode='overwrite')
    assert not write['published'] and write['dataframe'] is prepared
    assert calculate.call_count == 2
    assert calculate.call_args_list[0].kwargs['dataframe'] is source
    assert calculate.call_args_list[1].kwargs['dataframe'] is prepared
    assert all(call.kwargs['activities'] == {'standard'} for call in calculate.call_args_list)
    assert not published
    assert sum("aria-label='Column profile'" in view for view in rendered) == 2
    assert sum("fops-assessment-table'" in view for view in rendered) == (2 if assessment_state == "completed" else 0)
    assert sum("Dataset classification" in view for view in rendered) == (0 if assessment_state == "disabled" else 2)
    assert "PRIVATE_SAMPLE" not in "".join(rendered)
    for result, count in ((read, 3), (write, 2)):
        profile = result['profile_result']
        assert ('sensitivity_assessment' in profile) is (assessment_state != 'disabled')
        if assessment_state != 'disabled':
            assert profile['sensitivity_assessment']['assessment_status'] == ('completed' if assessment_state == 'completed' else 'incomplete')
        assert all('sensitivity_assessment' not in event for event in profile['activities'].values())
        assert {'profile', 'frequency_profile', 'activities', 'row_count'} <= profile.keys()
        assert profile['row_count'] == (count if max_rows is None else None)
        assert profile['profiled_row_count'] == (count if max_rows is None else 1)
        assert profile["profiling_mode"] == "full"
        assert profile["frequency_profile"] is None
        assert all(profile["activities"][name]["status"] == "skipped" for name in ("grain", "frequency"))
    stats = {row.COLUMN_NAME: row for row in write['profile_result']['profile'].collect()}
    assert stats['id'].MIN_VALUE == '10' and stats['id'].MAX_VALUE == ('20' if max_rows is None else '10')
    assert stats['secret'].MIN_VALUE == 'masked'
    assert stats["secret"].DISTINCT_COUNT == 1
    assert 'profile_observations' not in session.plan.evidence
    save = Mock(return_value={})
    monkeypatch.setattr(shared, '_persist_profile_observation', save)
    result = finalize_pipeline(session)
    assert result['status'] == 'dry_run_completed'
    if assessment_state == "disabled":
        advisory.assert_not_called()
    else:
        assert advisory.call_count == 2
        assert advisory.call_args_list[0].args[0] is read["profile_result"]
        assert advisory.call_args_list[1].args[0] is write["profile_result"]
    assert save.call_count == 0 and calculate.call_count == 2 and not published
    assert all(not event['results_persisted'] for event in result['profiling'])
    assert 'profile_observations' not in session.plan.evidence
    finalize_pipeline(session)
    assert save.call_count == 0 and calculate.call_count == 2 and not published


@pytest.mark.parametrize('failed', [False, True])
def test_failed_or_incomplete_close_discards_pending_observations(runtime, monkeypatch, failed):
    """An interrupted run cannot retain or publish pending value-bearing aggregates."""
    session = setup_pipeline(pipeline_mode="Dry Run")
    session.plan.evidence['profile_observations'] = [object()]
    save = Mock(side_effect=AssertionError('must not publish unsuccessful observations'))
    monkeypatch.setattr(shared, '_persist_profile_observation', save)
    monkeypatch.setattr(shared, '_merge_pipeline_run_row', Mock())
    session.close(failed=failed)
    result = finalize_pipeline(session)
    assert result['status'] == ('failed' if failed else 'incomplete')
    assert 'profile_observations' not in session.plan.evidence
    save.assert_not_called()


def test_dry_run_finalization_never_publishes_profile_observations(runtime, monkeypatch):
    """Dry Run profile observations remain session-only."""
    session = setup_pipeline(pipeline_mode="Dry Run")
    orchestrate_read(store='Bronze', schema='demo', table_name='source')
    session.plan.evidence['profile_observations'] = [{'profile_snapshot_id': 'stable-profile-id'}]
    save = Mock(side_effect=PermissionError('metadata unavailable'))
    monkeypatch.setattr(shared, '_persist_profile_observation', save)
    rows = []
    monkeypatch.setattr(shared, '_merge_pipeline_run_row', lambda plan, row, **kw: rows.append(row))
    from types import SimpleNamespace
    session.report = SimpleNamespace(value='')
    result = finalize_pipeline(session)
    assert result['status'] == 'dry_run_completed'
    assert not rows
    assert 'dry_run_completed' in session.report.value
    assert finalize_pipeline(session) == result
    save.assert_not_called()


@pytest.mark.parametrize('query', [None, 'SELECT id FROM demo.source'])
def test_test_read_reuses_only_the_unfiltered_source(runtime, monkeypatch, query):
    """A projected query defers complete physical table profiling."""
    setup_pipeline(pipeline_mode="Dry Run")
    profile = Mock(return_value={'row_count': 2})
    monkeypatch.setattr(runtime.read, 'schedule_table_profiling', profile)
    result = orchestrate_read(store='Bronze', schema='demo', table_name='source', query=query)
    if query is None:
        assert profile.call_args.kwargs['dataframe'] is result['dataframe']
    else:
        assert profile.call_args.kwargs['context']['_defer_profile']


def test_disabled_bounded_profiling_does_not_disable_or_sample_guardrails(runtime, monkeypatch):
    """Read boundary checks receive the original input even with a profiling bound."""
    setup_pipeline(pipeline_mode='Dry Run', profiling_mode=None, profiling_max_rows=1)
    monkeypatch.setattr(runtime.read, 'pipeline_guardrail_types', lambda *a: {'schema', 'grain', 'data_quality'})
    monkeypatch.setattr(runtime.read, 'schedule_table_profiling', shared.schedule_table_profiling)
    monkeypatch.setattr(shared, 'profiling_completion_history', lambda *a, **kw: {})
    calculate = Mock(side_effect=AssertionError('profiling disabled'))
    monkeypatch.setattr(shared, 'execute_table_profile', calculate)
    checks = []
    for name in ('check_schema', 'check_dq'):
        check = Mock(return_value={'status': 'passed', 'can_continue': True, 'checks': []})
        monkeypatch.setattr(runtime.read, name, check)
        checks.append(check)
    result = orchestrate_read(store='Bronze', schema='demo', table_name='source')
    assert result['dataframe'] is runtime.frame
    for check in checks:
        assert check.call_args.args[0] is runtime.frame
    calculate.assert_not_called()


def test_failed_standard_profile_never_reaches_assessment(runtime, monkeypatch):
    """Failed profiling remains an operation failure and cannot incur an AI request."""
    from fabricops_kit.data_contract import shared as engine
    session = setup_pipeline(pipeline_mode="Dry Run", sensitivity_assessment_enabled=True)
    provider = Mock()
    monkeypatch.setattr(engine, "assess_sensitivity_profile", provider)
    monkeypatch.setattr(runtime.read, "schedule_table_profiling", Mock(side_effect=RuntimeError("Profiling failed")))
    with pytest.raises(RuntimeError, match="Profiling failed"):
        orchestrate_read(store="Bronze", schema="demo", table_name="source")
    provider.assert_not_called()
    session.close(failed=True)


@pytest.mark.parametrize("mode,limit,rows,expected", [
    ("essential", None, 4, None), ("full", None, 4, 4), ("full", None, 0, 0), ("full", 2, 4, None),
    ("full", 8, 4, 4), (None, None, 4, None)])
def test_custom_sql_profiles_only_returned_rows(runtime, spark_session, monkeypatch, mode, limit, rows, expected):
    """The returned query count survives finalization without changing physical profile history."""
    frame = spark_session.range(10).where(f"id < {rows}").selectExpr("id as query_id")
    monkeypatch.setattr(runtime.read, "pipeline_read", lambda **kw: {
        "dataframe": frame, "is_query": True, "table_id": "orders"})
    monkeypatch.setattr(runtime.read, "schedule_table_profiling", shared.schedule_table_profiling)
    monkeypatch.setattr(shared, "execute_table_profile", Mock(side_effect=AssertionError("physical profile")))
    monkeypatch.setattr(shared, "profiling_completion_history", Mock(side_effect=AssertionError("physical history")))
    monkeypatch.setattr(frame, "count", Mock(side_effect=AssertionError("extra count")))
    previews = []
    monkeypatch.setattr(runtime.read, "display_profile_presentations", previews.extend)
    session = setup_pipeline(profiling_mode=mode, profiling_max_rows=limit)
    result = orchestrate_read(store="Bronze", schema="demo", table_name="orders",
        query=f"SELECT id AS query_id FROM demo.orders WHERE id < {rows}")
    assert result["dataframe"] is frame
    assert result["read_metrics"]["rows_read"] == expected
    if mode == "full":
        assert result["profile_result"]["profile_subject"] == "query_result"
        assert result["profile_result"]["profiled_row_count"] == (min(rows, limit) if limit else rows)
        assert result["profile_result"]["results_persisted"] is False
        assert "SQL query result" in previews[0]["title"]
        assert frame.is_cached == (limit is None)
    else:
        assert not previews and not frame.is_cached
    run = finalize_pipeline(session)
    assert not frame.is_cached
    read = next(op for op in run["operations"] if op["pipeline_role"] == "source")
    assert read["rows_read"] == expected
    assert read["metrics"]["measurement_source"] == ("query_profile" if expected is not None else "skipped_to_avoid_extra_scan")
    assert all(item["status"] == "skipped" for item in run["profiling"])


@pytest.mark.parametrize("name", ["READ", "WRITE"])
@pytest.mark.parametrize("settings,expected", [
    ({"profiling_mode": "essential"}, None), ({"profiling_mode": None}, None),
    ({"profiling_mode": "full", "preview_rows": 0}, None),
    ({"profiling_mode": "full"}, 1000), ({"profiling_mode": "full", "preview_rows": 37}, 37)])
def test_operation_preview_is_bounded_and_not_recorded(monkeypatch, name, settings, expected):
    """Only Full may pass a bounded DataFrame to the notebook renderer."""
    phase = shared.ExecutionTiming(name)
    phase.plan = Mock(evidence={"profiling_configuration": shared.validate_pipeline_profiling(settings)})
    frame = Mock(dtypes=[("id", "bigint")])
    frame.limit.return_value = "private value"
    renderer = Mock()
    monkeypatch.setattr(shared.ExecutionTiming, "notebook_display", lambda: True)
    monkeypatch.setattr(shared, "_native_notebook_display", lambda: renderer)
    shared._display_operation_dataframe(phase, frame)
    assert ("DataFrame schema", "id (bigint)") in phase.fields
    if expected:
        frame.limit.assert_called_once_with(expected)
        renderer.assert_called_once_with("private value")
    else:
        assert not frame.method_calls
        renderer.assert_not_called()
    assert "private value" not in str(phase.fields)


def test_preview_failure_does_not_retry_write_or_expose_values(monkeypatch):
    """A failed notebook renderer cannot invalidate a successful Write."""
    phase = shared.ExecutionTiming("WRITE")
    phase.plan = Mock(evidence={"profiling_configuration": {"profiling_mode": "full"}})
    frame = Mock(dtypes=[("id", "bigint")])
    renderer = Mock(side_effect=RuntimeError("private value"))
    monkeypatch.setattr(shared.ExecutionTiming, "notebook_display", lambda: True)
    monkeypatch.setattr(shared, "_native_notebook_display", lambda: renderer)
    shared._display_operation_dataframe(phase, frame)
    renderer.assert_called_once()
    frame.limit.return_value.collect.assert_not_called()
    assert ("DataFrame preview", "Unavailable") in phase.fields
    assert "private value" not in str(phase.fields)
