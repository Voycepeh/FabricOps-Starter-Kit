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
    assert '<details' not in html and 'Guardrails: Failed' in html
    assert 'Profiling</th>' not in html and '>Skipped</td>' not in html
    assert sum(snapshot['exclusive_groups'].values()) == pytest.approx(snapshot['duration_seconds'])
    monkeypatch.setattr(IPython, 'get_ipython', lambda: None)
    ExecutionTiming.render_operation(root, snapshot, verbose=False)
    output = capsys.readouterr().out
    assert 'Total duration:' in output and 'Guardrails: Failed' in output
    assert 'Calls:' not in output
    ExecutionTiming.render_operation(root, snapshot, verbose=True)
    assert 'Calls:' not in capsys.readouterr().out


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


@pytest.mark.parametrize('operation', ['READ', 'WRITE', 'Finalization'])
@pytest.mark.parametrize('duration', [0, .001, 69])
def test_compact_html_hides_repeated_phases_and_counters(monkeypatch, operation, duration):
    """Default tables stay bounded as metadata calls grow; details remain available."""
    from html.parser import HTMLParser
    import IPython
    from IPython import display as ip

    class VisibleTable(HTMLParser):
        """Count rows outside native disclosures as a notebook would initially show them."""

        def __init__(self):
            super().__init__()
            self.depth = 0
            self.visible_rows = 0
            self.visible_text = []

        def handle_starttag(self, tag, attrs):
            if tag == 'details':
                assert 'open' not in dict(attrs)
                self.depth += 1
            if tag == 'tr' and self.depth == 0:
                self.visible_rows += 1

        def handle_endtag(self, tag):
            if tag == 'details':
                self.depth -= 1

        def handle_data(self, text):
            if self.depth == 0:
                self.visible_text.append(text)

    displayed = []
    monkeypatch.setattr(IPython, 'get_ipython', lambda: SimpleNamespace(kernel=True))
    monkeypatch.setattr(ip, 'display', lambda value: displayed.append(value.data))
    with ExecutionTiming(operation) as root:
        root.fields = [('Source', '<orders>'), ('Mode', 'Ungoverned')]
        for _ in range(30):
            with ExecutionTiming('Run metadata', parent=root) as metadata:
                with ExecutionTiming('Run read-back', parent=metadata) as child:
                    child.counts = {'spark_collect_actions': 1, '<unsafe>': '<value>', 'retries': 2}
        with ExecutionTiming('Guardrails', parent=root) as child:
            child.status = 'disabled'
    snapshot = root.snapshot()
    snapshot['duration_seconds'] = duration
    before = deepcopy(snapshot['phases'])
    ExecutionTiming.render_operation(root, snapshot, verbose=False)
    html = displayed[0]
    parsed = VisibleTable()
    parsed.feed(html)
    visible = ' '.join(parsed.visible_text)
    assert parsed.depth == 0
    assert parsed.visible_rows <= 6  # Only the relevant groups and the header.
    assert 'Run read-back' not in visible and 'spark_collect_actions' not in visible
    assert '<ul' not in html and '<script' not in html
    assert '<details' not in html and 'Run read-back' not in html
    assert 'spark_collect_actions' not in html and '<unsafe>' not in html
    assert '>Calls</th>' not in html and '>Retries</th>' not in html
    assert any(row.get('counts', {}).get('spark_collect_actions') == 1 for row in snapshot['phases'])
    assert 'Skipped' not in visible and 'Ungoverned' in visible and '<orders>' in visible
    assert ExecutionTiming.format(duration) in visible
    assert snapshot['phases'] == before


def test_stage_groups_use_plain_names_and_first_execution_order(monkeypatch):
    """Separate actual activities and repeated recording without a relative cost verdict."""
    import IPython
    from IPython import display as ip
    displayed = []
    monkeypatch.setattr(IPython, 'get_ipython', lambda: SimpleNamespace(kernel=True))
    monkeypatch.setattr(ip, 'display', lambda value: displayed.append(value.data))
    with ExecutionTiming('READ') as root:
        with ExecutionTiming('Admission', parent=root):
            pass
        # Real measurements use distinct increasing starts in this sequence.
        for name, action in [('Run metadata', 'Recording run and table details'), ('Read', 'Read'),
                             ('Data Quality', 'Data Quality'), ('Profile', 'Standard profiling'),
                             ('AI sensitivity assessment', 'Sensitivity assessment'),
                             ('Run metadata', 'Recording run and table details')]:
            with ExecutionTiming(name, parent=root, action=action):
                pass
    snapshot = root.snapshot()
    ExecutionTiming.render_operation(root, snapshot, verbose=False)
    groups = snapshot['exclusive_groups']
    assert list(groups) == ['Preparation and reporting', 'Recording run and table details', 'Read',
                            'Data Quality', 'Standard profiling', 'Sensitivity assessment']
    assert sum(groups.values()) == pytest.approx(snapshot['duration_seconds'])
    assert 'High cost' not in displayed[0]
    assert displayed[0].count('Recording run and table details</th>') == 1


def test_run_serialization_reports_helper_outcome_not_run_lifecycle():
    """A running or incomplete Run payload does not mean serialization failed."""
    @ExecutionTiming.activity('Run serialization')
    def serialize():
        return {'status': 'incomplete'}

    @ExecutionTiming.activity('Run serialization')
    def fail():
        raise ValueError('cannot serialize')

    with ExecutionTiming('READ') as root:
        assert serialize()['status'] == 'incomplete'
        with pytest.raises(ValueError, match='cannot serialize'):
            fail()
    assert [row.status for row in root.children] == ['completed', 'failed']


@pytest.mark.parametrize('name,expected', [
    ('Source Observation', 'Source Observation'), ('Source Drift observation', 'Source Drift'),
    ('Source Drift', 'Source Drift'), ('Schema', 'Schema'),
    ('Freshness', 'Freshness'), ('Data Quality', 'Data Quality'),
    ('Catalogue metadata', 'Recording run and table details'),
    ('Profile and AI rendering', 'Preparation and reporting'), ('Preparation', 'Preparation and reporting')])
def test_stage_labels_describe_work_without_calling_source_checks_data_quality(monkeypatch, name, expected):
    """Rule evaluation, source observations, catalogue writes and rendering stay distinct."""
    import IPython
    monkeypatch.setattr(IPython, 'get_ipython', lambda: None)
    with ExecutionTiming('READ') as root:
        with ExecutionTiming(name, parent=root, action=expected):
            pass
    snapshot = root.snapshot()
    before = deepcopy(snapshot['phases'])
    ExecutionTiming.render_operation(root, snapshot, verbose=True)
    assert expected in snapshot['exclusive_groups']
    assert ('Data Quality' in snapshot['exclusive_groups']) is (name == 'Data Quality')
    assert sum(snapshot['exclusive_groups'].values()) == pytest.approx(snapshot['duration_seconds'])
    assert snapshot['phases'] == before


def test_skipped_profiling_keeps_actual_history_work_visible(monkeypatch):
    """Inactive scan stages disappear without hiding time spent loading retained history."""
    import IPython
    from IPython import display as ip
    displayed = []
    monkeypatch.setattr(IPython, 'get_ipython', lambda: SimpleNamespace(kernel=True))
    monkeypatch.setattr(ip, 'display', lambda value: displayed.append(value.data))
    with ExecutionTiming('READ') as root:
        with ExecutionTiming('Profile', parent=root) as profile:
            profile.status = 'not_due'
            with ExecutionTiming('Profiling history', parent=profile, action='Checking profiling history'):
                pass
            with ExecutionTiming('Standard profiling', parent=profile) as scan:
                scan.status = 'not_due'
    snapshot = root.snapshot()
    ExecutionTiming.render_operation(root, snapshot, verbose=False)
    assert 'Checking profiling history</th>' in displayed[0]
    assert '>Skipped<' not in displayed[0] and '<details' not in displayed[0]
    assert snapshot['phases'][-1]['status'] == 'not_due'
    assert sum(snapshot['exclusive_groups'].values()) == pytest.approx(snapshot['duration_seconds'])


def test_new_jobs_and_contract_guardrails_appear_without_renderer_name_rules(monkeypatch):
    """Actual stage declarations, including future jobs, drive the high-level table."""
    import IPython
    from IPython import display as ip
    displayed = []
    monkeypatch.setattr(IPython, 'get_ipython', lambda: SimpleNamespace(kernel=True))
    monkeypatch.setattr(ip, 'display', lambda value: displayed.append(value.data))
    stages = ['Read', 'Freshness', 'Schema', 'Data Quality', 'Sensitive Data', 'Future business job']
    with ExecutionTiming('READ') as root:
        for index, stage in enumerate(stages):
            shared.run_orchestration_stage(operation='READ', name='table', stage=stage,
                index=index + 1, total=len(stages), function=lambda: {'status': 'passed'}, verbose=False)
        for action in ['Standard profiling', 'Frequency profiling', 'Grain discovery', 'Future <assessment>']:
            @ExecutionTiming.activity(action, action=True)
            def job():
                with ExecutionTiming('internal helper', parent=ExecutionTiming.current()):
                    pass
                return None
            job()
    snapshot = root.snapshot()
    ExecutionTiming.render_operation(root, snapshot, verbose=True)
    html = displayed[0]
    assert all(stage + '</th>' in html for stage in stages)
    assert 'Frequency profiling</th>' in html and 'Grain discovery</th>' in html
    assert 'Future &lt;assessment&gt;</th>' in html and '<assessment>' not in html
    assert 'internal helper' not in html and '<details' not in html
    assert sum(snapshot['exclusive_groups'].values()) == pytest.approx(snapshot['duration_seconds'])
