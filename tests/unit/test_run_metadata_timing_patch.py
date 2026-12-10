"""Patch regressions for metadata transactions and action-free presentation."""
from copy import deepcopy
from types import SimpleNamespace, ModuleType
import sys
from unittest.mock import Mock

import pytest

from fabricops_kit.pipeline import shared
from fabricops_kit.pipeline.shared import ExecutionTiming


@pytest.fixture
def delta_table(monkeypatch):
    """Stub the optional Delta transport while retaining real persistence logic."""
    package, tables = ModuleType('delta'), ModuleType('delta.tables')
    table = SimpleNamespace(forPath=Mock())
    tables.DeltaTable = table
    package.tables = tables
    monkeypatch.setitem(sys.modules, 'delta', package)
    monkeypatch.setitem(sys.modules, 'delta.tables', tables)
    return table


@pytest.mark.parametrize('seconds,expected', [(0, 'Under 1s'), (.9999, 'Under 1s'), (8, '8s'),
    (134, '2m 14s'), (3725, '1h 2m 5s'), (59.9, '1m')])
def test_human_duration(seconds, expected):
    """Duration boundaries retain human-readable units."""
    assert ExecutionTiming.format(seconds) == expected


def test_html_escape_disclosure_and_text_fallback(monkeypatch, capsys):
    """HTML escapes arbitrary values; failed work remains outside disclosure."""
    import IPython
    from IPython import display as ip
    displayed = []
    monkeypatch.setattr(IPython, 'get_ipython', lambda: SimpleNamespace(kernel=True))
    monkeypatch.setattr(ip, 'display', lambda value: displayed.append(value.data))
    with ExecutionTiming('READ') as root:
        root.fields = [('Source', '<script>alert(1)</script>')]
        with ExecutionTiming('Guardrails', parent=root) as child:
            child.status = 'failed'
        with ExecutionTiming('Profiling', parent=root) as child:
            child.status = 'not_due'
    snapshot = root.snapshot()
    ExecutionTiming.render_operation(root, snapshot, verbose=False)
    html = displayed[0]
    assert '<script>' not in html and '&lt;script&gt;' in html
    assert '<details>' in html and 'Guardrails: Failed' in html.split('<details>')[0]
    assert 'Profiling: Skipped' in html
    assert sum(snapshot['exclusive_groups'].values()) == pytest.approx(snapshot['duration_seconds'])
    monkeypatch.setattr(IPython, 'get_ipython', lambda: None)
    ExecutionTiming.render_operation(root, snapshot, verbose=False)
    assert 'Total duration:' in capsys.readouterr().out


@pytest.mark.parametrize('failed', [False, True])
@pytest.mark.parametrize('selected', [None, ('grain', 'frequency')])
def test_skipped_profiling_batches_one_durable_snapshot(monkeypatch, failed, selected):
    """All inactive decisions commit together; a failed batch rolls back its journal."""
    plan = SimpleNamespace(evidence={'profiling': [{'old': True}]}, plan_id='run')
    monkeypatch.setattr(shared, 'profiling_context_key', lambda *a, **kw: ('key', {}))
    monkeypatch.setattr(shared, '_table_assessment_reference', lambda *a: {})
    snapshots = []
    def persist(*args, **kwargs):
        snapshots.append(deepcopy(plan.evidence['profiling']))
        if failed:
            raise RuntimeError('unconfirmed')
    monkeypatch.setattr(shared, 'persist_pipeline_run', persist)
    if failed:
        with pytest.raises(RuntimeError):
            shared.skip_table_profiling('table', 'write', 'not_published', context={'execution_plan': plan}, selected_activities=selected)
        assert plan.evidence['profiling'] == [{'old': True}]
    else:
        shared.skip_table_profiling('table', 'write', 'not_published', context={'execution_plan': plan}, selected_activities=selected)
        assert len(plan.evidence['profiling']) == 1 + len(shared.PROFILING_ACTIVITIES if selected is None else selected)
    assert len(snapshots) == 1
    assert len(snapshots[0]) == 1 + len(shared.PROFILING_ACTIVITIES if selected is None else selected)


@pytest.mark.parametrize('changed,retry,stale', [(False, False, False), (True, False, False), (True, True, False), (False, False, True)])
def test_repeated_snapshot_avoids_only_unchanged_merge(monkeypatch, changed, retry, stale, delta_table):
    """A no-op avoids a Delta mutation but still checks the authoritative record."""
    DeltaTable = delta_table
    from pyspark.sql.types import StructType
    frame = Mock()
    frame.drop.return_value = frame
    spark = SimpleNamespace(createDataFrame=lambda *a, **kw: frame)
    old = {'run_id': 'run', 'status': 'incomplete', 'completed_at': None}
    row = {**old, 'status': 'failed'} if changed else old
    plan = SimpleNamespace(evidence={'persisted_run_row': old}, runtime_context={'config': {}}, plan_id='run')
    delta = Mock()
    delta.alias.return_value = delta
    delta.merge.return_value = delta
    delta.whenMatchedUpdate.return_value = delta
    monkeypatch.setattr(DeltaTable, 'forPath', lambda *a: delta)
    monkeypatch.setattr(shared, 'get_spark_session', lambda *a, **kw: spark)
    monkeypatch.setattr(shared, 'metadata_table_schema_registry', lambda: {'METADATA_PIPELINE_RUN': StructType([])})
    monkeypatch.setattr(shared, 'encode_metadata_row', lambda table, value: value)
    monkeypatch.setattr(shared, 'validate_pipeline_run', lambda value: value)
    monkeypatch.setattr(shared, 'metadata_table_physical_schema', lambda *a: 'engineering')
    monkeypatch.setattr(shared, 'resolve_configured_lakehouse_table', lambda *a, **kw: (None, None, None, 'configured'))
    if retry:
        from fabricops_kit.io import shared as io
        monkeypatch.setattr(io, 'sleep', lambda seconds: None)
        conflict = type('ConcurrentWriteException', (Exception,), {})
        delta.execute.side_effect = [conflict(), None]
    validation = Mock()
    read = Mock(return_value=[{**row, 'status': 'failed'} if stale else deepcopy(row)])
    monkeypatch.setattr(shared, 'validate_metadata_merge', validation)
    monkeypatch.setattr(shared, '_read_pipeline_run_rows', read)
    with ExecutionTiming('READ') as root:
        if stale:
            with pytest.raises(RuntimeError, match='not confirmed'):
                shared._merge_pipeline_run_row(plan, row)
        else:
            shared._merge_pipeline_run_row(plan, row)
    assert delta.execute.call_count == int(changed) + int(retry)
    assert validation.call_count == int(changed)
    assert read.call_count == 1
    report = root.snapshot()
    publication = report['phases'][1]
    assert publication['counts'].get('unchanged_writes_avoided', 0) == int(not changed)


@pytest.mark.parametrize('reason,expected', [('disabled', 'disabled'), ('interval_not_elapsed', 'not_due'), ('not_published', 'skipped')])
def test_inactive_reason_is_preserved(reason, expected):
    """Structured inactive outcomes retain their distinct reasons."""
    assert ExecutionTiming.status_for({'status': 'skipped', 'reason': reason}) == expected


def test_run_source_keys_validate_locally_and_stored_keys_still_validate(monkeypatch, delta_table):
    """A known Python row avoids two source Spark actions; stored checks remain."""
    DeltaTable = delta_table
    from fabricops_kit.io import shared as io
    validator = io.validate_metadata_primary_key
    stored = object()
    delta = Mock()
    delta.detail.return_value.select.return_value.first.return_value = {'properties': {'delta.isolationLevel': 'Serializable'}}
    monkeypatch.setattr(DeltaTable, 'forPath', lambda *a: delta)
    spark = Mock()
    spark.read.format.return_value.load.return_value = stored
    checked, actions = [], []
    def validate(table, rows, *, on_action=None):
        checked.append(rows)
        if rows is stored:
            on_action('invalid_or_duplicate_key_count')
        else:
            validator(table, rows, on_action=on_action)
    monkeypatch.setattr(io, 'validate_metadata_primary_key', validate)
    source = [{'run_id': 'run'}]
    io.validate_metadata_merge('METADATA_PIPELINE_RUN', source, 'configured', spark_session=spark, on_action=actions.append)
    assert checked == [source, stored]
    assert actions == ['properties_first', 'invalid_or_duplicate_key_count']
