"""In-memory elapsed intervals reconcile without touching data or persisted Run rows."""
# ruff: noqa: F811

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fabricops_kit.pipeline import shared
from fabricops_kit.pipeline.shared import ExecutionTiming
from tests.unit.test_pipeline_session import runtime  # noqa: F401


def test_nested_intervals_use_one_exclusive_owner_per_instant(monkeypatch):
    """A parent and its children never inflate the elapsed wall-clock total."""
    clock = [0.0]
    monkeypatch.setattr(shared.time, 'perf_counter', lambda: clock[0])
    with ExecutionTiming('WRITE') as root:
        clock[0] = 1
        with ExecutionTiming('Profile', parent=root) as profile:
            with ExecutionTiming('Standard', parent=profile):
                clock[0] = 41
            with ExecutionTiming('Frequency', parent=profile):
                clock[0] = 61
        clock[0] = 100
    report = root.snapshot()
    assert report['duration_seconds'] == 100
    assert report['phases'][1]['duration_seconds'] == 60
    assert sum(row['exclusive_seconds'] for row in report['phases']) == 100
    assert report['phases'][0]['exclusive_seconds'] == 40
    assert shared.ExecutionTiming.current() is None


def test_overlapping_children_and_pipeline_calls_are_not_summed(monkeypatch):
    """Explicit concurrency buckets use interval unions rather than summed durations."""
    breakdown = ExecutionTiming.partition(0, 40, [(0, 15, 'Read'), (5, 10, 'Read'), (10, 20, 'Write')])
    assert breakdown == {'Read': 10, 'Concurrent operations': 5, 'Write': 5,
                         'Time outside tracked FabricOps operations': 20}
    assert sum(breakdown.values()) == 40
    monkeypatch.setattr(shared.time, 'perf_counter', lambda: 0)
    root = ExecutionTiming('READ')
    child = ExecutionTiming('A', parent=root)
    child.started, child.ended = 0, 10
    child = ExecutionTiming('B', parent=root)
    child.started, child.ended = 5, 15
    root.ended = 20
    assert sum(p['exclusive_seconds'] for p in root.snapshot()['phases']) == 20


def test_subsecond_display_does_not_change_precise_measurements():
    """Subsecond labels remain compact while precise input measurements survive."""
    values = [0.0006, 0.0006, 0.0006]
    formatted = ExecutionTiming.display_durations(values)
    assert formatted == ['Under 1s', 'Under 1s', 'Under 1s']
    assert ExecutionTiming.format(sum(values)) == 'Under 1s'
    assert values == [0.0006, 0.0006, 0.0006]


def test_boundary_includes_late_metadata_and_rendering_and_keeps_precision(monkeypatch, capsys):
    """The outer public call clock continues after an early legacy summary finish."""
    clock = [0.0]
    monkeypatch.setattr(shared.time, 'perf_counter', lambda: clock[0])

    @ExecutionTiming.boundary('READ')
    def read():
        summary = shared.ExecutionSummary('READ', verbose=False)
        clock[0] += 0.000001
        shared.run_orchestration_stage(operation='READ', name='data', index=1, total=1,
            stage='Read', function=lambda: clock.__setitem__(0, clock[0] + 0.000001), verbose=False)
        summary.finish([('Rows read', 10)])
        clock[0] += 2  # Exit metadata and rendering, without any extra data actions.
        return {'total_duration_seconds': 0.0, 'read_metrics': {'rows_read': 10}}

    result = read()
    assert result['total_duration_seconds'] == pytest.approx(2.000002)
    report = result['execution_timing']
    assert sum(p['exclusive_seconds'] for p in report['phases']) == pytest.approx(report['duration_seconds'])
    assert report['phases'][1]['duration_seconds'] == pytest.approx(0.000001)
    assert capsys.readouterr().out.count('FabricOps READ Summary') == 1


def test_reporting_failure_preserves_success_and_original_exception(monkeypatch):
    """No stream or renderer error may change IO outcomes or replace its exception."""
    monkeypatch.setattr(ExecutionTiming, 'render_operation', Mock(side_effect=OSError('closed output')))
    success = ExecutionTiming.boundary('WRITE')(lambda: {'published': True, 'write_metrics': {'rows_committed': 7}})
    assert success()['published']
    error = ValueError('original failure')

    @ExecutionTiming.boundary('WRITE')
    def failed():
        raise error

    with pytest.raises(ValueError) as raised:
        failed()
    assert raised.value is error and ExecutionTiming.current() is None


@pytest.mark.parametrize('status', ['completed', 'incomplete'])
def test_ai_status_and_cache_reuse_are_reported_without_another_request(monkeypatch, status):
    """A non-raising provider failure remains incomplete; cached responses stay reused."""
    from fabricops_kit.data_contract import shared as engine
    plan = SimpleNamespace(evidence={'profiling_configuration': {'sensitivity_assessment_enabled': True}},
                           permits_persistence=False)
    profile = {'activities': {'standard': {'status': 'passed', 'profile_snapshot_id': 'snapshot'}},
               'profile': [{'COLUMN_NAME': 'value', 'DATA_TYPE': 'string'}]}
    result = {'assessment_status': status, 'ai_status': 'completed' if status == 'completed' else 'provider_error',
              'columns': [], 'human_review_required': True}
    provider = Mock(return_value=result)
    monkeypatch.setattr(engine, 'assess_sensitivity_profile', provider)
    with ExecutionTiming('READ') as root:
        root.plan = plan
        shared.assess_pipeline_profile(profile, context={'execution_plan': plan}, presentations=[])
        shared.assess_pipeline_profile(profile, context={'execution_plan': plan}, presentations=[])
    assert [child.status for child in root.children] == [status, 'reused']
    provider.assert_called_once()
    assert profile['sensitivity_assessment'] is result


def test_pipeline_clock_clips_setup_and_finalization_and_labels_notebook_gaps():
    """User-code gaps remain unattributed and post-completion publication stays excluded."""
    reports = [
        {'name': 'Setup', 'start': -5, 'end': 2}, {'name': 'READ', 'start': 4, 'end': 14},
        {'name': 'WRITE', 'start': 20, 'end': 30}, {'name': 'Finalization', 'start': 38, 'end': 50}]
    plan = SimpleNamespace(evidence={'_timing_started': 0, '_timing_completed': 40, '_execution_reports': reports})
    report = ExecutionTiming.pipeline_report(plan, {})
    assert report['duration_seconds'] == 40
    assert report['breakdown'] == {'Setup within Run clock': 2,
        'Time outside tracked FabricOps operations': 16, 'Read operations': 10,
        'Write operations': 10, 'Finalization within Run clock': 2}
    assert sum(report['breakdown'].values()) == report['duration_seconds']


def test_historical_audit_intervals_keep_unknown_time_unattributed():
    """Historical records need no new metadata fields and cannot invent phase attribution."""
    start = datetime(2026, 1, 1, tzinfo=UTC)
    result = {'started_at': start, 'completed_at': start + timedelta(seconds=100), 'operations': [
        {'pipeline_role': 'source', 'started_at': start, 'completed_at': start + timedelta(seconds=20)},
        {'pipeline_role': 'target', 'started_at': start + timedelta(seconds=10), 'completed_at': start + timedelta(seconds=30)}]}
    before = deepcopy(result)
    report = ExecutionTiming.pipeline_report(SimpleNamespace(evidence={}), result)
    assert report['clock'] == 'stored_audit_timestamps'
    assert report['breakdown']['Concurrent operations'] == 10
    assert report['breakdown']['Time outside tracked FabricOps operations'] == 70
    assert result == before


def test_finalization_retries_retain_run_clock_and_never_persist_reporting_fields(runtime, monkeypatch):
    """In-memory reports cannot change immutable Run contents or replay a business Write."""
    from fabricops_kit import setup_pipeline, orchestrate_read, finalize_pipeline
    committed = []
    monkeypatch.setattr(shared, '_merge_pipeline_run_row', lambda plan, row, **_: committed.append(deepcopy(row)))
    session = setup_pipeline()
    read = orchestrate_read(store='Bronze', schema='demo', table_name='orders')
    assert read['execution_timing']['duration_seconds'] == read['total_duration_seconds']
    first = finalize_pipeline(session)
    count = len(committed)
    second = finalize_pipeline(session)
    assert first == second and first['execution_timing']['duration_seconds'] >= 0
    assert sum(first['execution_timing']['breakdown'].values()) == pytest.approx(first['execution_timing']['duration_seconds'])
    assert len(committed) == count
    assert all('execution_timing' not in row and '_execution_reports' not in row for row in committed)
    assert all('duration_seconds' not in stage for op in committed[-1]['operations'] for stage in op.get('stages', []))


def test_disabled_and_not_due_profile_states_do_not_claim_a_scan():
    """Scheduling-only outcomes retain their distinct status and zero scan intervals."""
    with ExecutionTiming('READ') as root:
        shared.ExecutionTiming.profiling_states({'activities': {
            'standard': {'status': 'skipped', 'reason': 'interval_not_elapsed'},
            'grain': {'status': 'skipped', 'reason': 'disabled'},
            'frequency': {'status': 'skipped', 'reason': 'disabled'}}})
    assert [c.status for c in root.children] == ['not_due', 'disabled', 'disabled']
    assert all(c.ended == c.started for c in root.children)


def test_verbose_orchestration_survives_a_closed_notebook_output(runtime, monkeypatch):
    """Live progress, scope notes and the final summary cannot prevent physical IO."""
    from fabricops_kit import setup_pipeline, orchestrate_read
    session = setup_pipeline()
    monkeypatch.setattr('builtins.print', Mock(side_effect=OSError('closed output')))
    result = orchestrate_read(store='Bronze', schema='demo', table_name='orders', verbose=True)
    assert result['execution_timing']['status'] == 'completed'
    assert session.plan.evidence['operations']['source:Bronze/orders']['status'] == 'succeeded'


def test_not_due_profile_progress_never_claims_a_new_successful_scan(capsys):
    """Legacy controller records stay valid while live output describes skipped work."""
    with ExecutionTiming('READ') as root:
        shared.run_orchestration_stage(operation='READ', name='data', stage='Profile', index=1, total=1,
            function=lambda: {'status': 'passed', 'activities': {
                'standard': {'status': 'skipped', 'reason': 'interval_not_elapsed'}}}, verbose=True)
    output = capsys.readouterr().out
    assert 'Skipped' in output and 'Passed' not in output
    assert root.children[0].status == 'not_due'


def test_final_summary_consolidates_duplicate_detail_fields(capsys):
    """Live diagnostic details join the final result without repeating the same field."""
    @ExecutionTiming.boundary('READ')
    def read(*, verbose):
        summary = shared.ExecutionSummary('READ', verbose=verbose)
        summary.details([('Columns', 2), ('Physical reader', 'read_lakehouse_table')])
        summary.finish([('Columns', 2)])
        return {}

    read(verbose=True)
    output = capsys.readouterr().out
    assert output.count('Columns') == 1 and output.count('Physical reader') == 1
    assert output.index('Physical reader') > output.index('FabricOps READ Summary')


def test_pipeline_report_rendering_is_measured_outside_the_run_clock(monkeypatch, capsys):
    """A slow native summary renderer cannot disappear into the Run or inflate it."""
    clock = [0.0]
    monkeypatch.setattr(shared.time, 'perf_counter', lambda: clock[0])
    plan = SimpleNamespace(evidence={'_timing_started': 0.0, '_timing_completed': 1.0})
    session = SimpleNamespace(plan=plan)

    @ExecutionTiming.boundary('Finalization')
    def finalize(pipeline):
        ExecutionTiming.current().callbacks.append(lambda: clock.__setitem__(0, clock[0] + 3))
        clock[0] = 2.0
        return {'operations': []}

    result = finalize(session)
    timing = result['execution_timing']
    assert timing['duration_seconds'] == 1.0
    assert timing['activities'][0]['duration_seconds'] == 2.0
    assert timing['activities'][0]['reporting_duration_seconds'] == 3.0
    assert 'Pipeline report rendering' not in capsys.readouterr().out


def test_persisted_operation_uses_versioned_bounded_real_clock(monkeypatch):
    """Capture accepted-operation phases without parent/child double counting."""
    clock=[0.0]
    monkeypatch.setattr(shared.time,'perf_counter',lambda:clock[0])
    with ExecutionTiming('READ') as root:
        clock[0]=1
        with ExecutionTiming('Read',parent=root):clock[0]=11
        clock[0]=13
        with ExecutionTiming('Profile',parent=root):clock[0]=17
        clock[0]=20
        result=root.persisted_operation(1)
    assert result['version']==1 and result['duration_seconds']==19
    assert result['boundary']=='accepted_operation_to_pre_persistence'
    assert sum(p['exclusive_seconds'] for p in result['phases'])==19
    assert next(p for p in result['phases'] if p['name']=='Read')['inclusive_seconds']==10
    assert all(0<=p['start_seconds']<=p['end_seconds']<=19 for p in result['phases'])
    assert all('start' not in p and 'workload' not in p for p in result['phases'])


def test_over_budget_timing_keeps_total_without_misclassifying_omitted_children(monkeypatch):
    """An oversized tree omits its optional breakdown instead of inventing self time."""
    monkeypatch.setattr(shared.time,'perf_counter',lambda:0.0)
    root=ExecutionTiming('WRITE')
    root.ended=1.0
    for _ in range(256):
        child=ExecutionTiming('Profile calculation',parent=root)
        child.ended=1.0
    assert root.persisted_operation(0.0) is None
    assert root.snapshot()['duration_seconds']==1.0


def test_receipt_lookup_and_marker_timing_are_exclusive():
    """Receipt checks retain their own cost even when nested in recovery."""
    with ExecutionTiming("WRITE") as root:
        assert shared._find_applied_publication({"store_type": "warehouse"}, "id", context={}, spark_session=None) is None
        assert not shared._physical_target_has_publication({}, {}, context={})
        with pytest.raises(RuntimeError, match="Unsupported legacy"):
            shared._physical_target_has_publication({}, {"strategy": "invalid"}, context={})
    report = root.snapshot()
    checks = report["phases"][1:]
    assert [item["action"] for item in checks] == ["Publication verification"] * 3
    assert checks[-1]["status"] == "failed"
    assert sum(item["exclusive_seconds"] for item in report["phases"]) == pytest.approx(report["duration_seconds"])
    assert ExecutionTiming.current() is None
