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
def test_repeated_snapshot_avoids_only_unchanged_merge(monkeypatch, changed, retry, stale, delta_table, spark_session):
    """A no-op avoids a Delta mutation but still checks the authoritative record."""
    DeltaTable = delta_table
    from pyspark.sql.types import StructType
    frame = Mock()
    frame.drop.return_value = frame
    spark = SimpleNamespace(createDataFrame=lambda *a, **kw: frame)
    old = {'run_id': 'run', 'status': 'incomplete', 'completed_at': None}
    row = {**old, 'status': 'failed'} if changed else old
    plan = SimpleNamespace(_run_files={}, evidence={'persisted_run_row': old}, runtime_context={'config': {}}, plan_id='run')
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
    from fabricops_kit.io import shared as io
    validator = io.validate_metadata_primary_key
    stored = object()
    spark = Mock()
    log = spark._jvm.org.apache.spark.sql.delta.DeltaLog.forTable.return_value
    metadata = log.startTransaction.return_value.metadata.return_value
    metadata.json.return_value = '{"metaData":{"configuration":{"delta.isolationLevel":"Serializable"}}}'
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
    assert actions == ['metadata_reads', 'invalid_or_duplicate_key_count']
    metadata.json.return_value = '{"metaData":{"configuration":{}}}'
    with pytest.raises(ValueError, match="Serializable"):
        io.validate_metadata_merge('METADATA_PIPELINE_RUN', source, 'configured', spark_session=spark)
    assert log.startTransaction.call_count == 2
    delta_table.forPath.assert_not_called()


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


def test_workload_is_displayed_once_with_precise_counts_and_safe_labels(monkeypatch, capsys):
    """Show distinct input/profile scopes without summing nested workload counts."""
    import IPython
    from IPython import display as ip
    displayed = []
    monkeypatch.setattr(IPython, 'get_ipython', lambda: SimpleNamespace(kernel=True))
    monkeypatch.setattr(ip, 'display', lambda value: displayed.append(value.data))
    with ExecutionTiming('WRITE') as root:
        with ExecutionTiming('Write', parent=root, action=True) as job:
            job.workload = {'rows': 100_000, 'columns': 60, 'row_label': 'rows committed', 'column_label': 'input columns'}
            with ExecutionTiming('Nested helper', parent=job) as helper:
                helper.workload = dict(job.workload)
        with ExecutionTiming('Standard profiling', parent=root, action=True) as profile:
            profile.workload = {'rows': 250_000, 'columns': 58, 'scope': 'full_table'}
        with ExecutionTiming('<unsafe>', parent=root, action=True) as future:
            future.workload = {'rows': 2, 'row_label': '<script>rows</script>'}
    snapshot = root.snapshot()
    ExecutionTiming.render_operation(root, snapshot, verbose=False)
    html = displayed[0]
    assert 'Work done' in html
    assert html.count('100,000 rows committed') == 1 and '60 input columns' in html
    assert '250,000 rows' in html and '58 columns' in html and 'full table' in html
    assert '<script>' not in html and '&lt;script&gt;rows&lt;/script&gt;' in html
    assert snapshot['action_workloads']['Write']['rows'] == 100_000
    assert sum(snapshot['exclusive_groups'].values()) == pytest.approx(snapshot['duration_seconds'])
    monkeypatch.setattr(IPython, 'get_ipython', lambda: None)
    ExecutionTiming.render_operation(root, snapshot, verbose=False)
    assert '100,000 rows committed' in capsys.readouterr().out


@pytest.mark.parametrize('rich', [True, False])
def test_rich_summary_avoids_duplicate_progress_and_never_counts_data(monkeypatch, capsys, rich):
    """Rich reporting replaces routine text without hiding notices or reading data."""
    import IPython
    from IPython import display as ip
    displayed, verbose_values = [], []
    monkeypatch.setattr(IPython, 'get_ipython', lambda: SimpleNamespace(kernel=True) if rich else None)
    monkeypatch.setattr(ip, 'display', lambda value: displayed.append(value.data))
    frame = Mock()
    frame.count.side_effect = AssertionError('presentation must not count')
    frame.collect.side_effect = AssertionError('presentation must not collect')
    @ExecutionTiming.boundary('READ')
    def read(*, verbose=False):
        verbose_values.append(verbose)
        if verbose:
            print('Read ... running')
        ExecutionTiming.emit('Important notice remains visible')
        with ExecutionTiming('Read', parent=ExecutionTiming.current(), action=True):
            pass
        return {'dataframe': frame, 'read_metrics': {'rows_read': 100_000, 'columns': 60}}
    result = read(verbose=True)
    output = capsys.readouterr().out
    assert verbose_values == [not rich]
    assert ('Read ... running' in output) is (not rich)
    assert 'Important notice remains visible' in output
    assert result['execution_timing']['action_workloads']['Read']['columns'] == 60
    frame.count.assert_not_called()
    frame.collect.assert_not_called()
    assert len(displayed) == int(rich)


def test_unknown_workload_does_not_invent_zero_rows(monkeypatch, capsys):
    """Unavailable row measurements remain distinct from measured zero columns."""
    import IPython
    monkeypatch.setattr(IPython, 'get_ipython', lambda: None)
    with ExecutionTiming('READ') as root:
        with ExecutionTiming('Read', parent=root, action=True) as job:
            job.workload = {'rows': None, 'columns': 0}
    ExecutionTiming.render_operation(root, root.snapshot(), verbose=False)
    output = capsys.readouterr().out
    assert '0 columns' in output and '0 rows' not in output


def test_quiet_rich_report_keeps_aggregate_guardrail_warning_visible(monkeypatch, capsys):
    """Replacing progress text must preserve warnings from a list of source checks."""
    import IPython
    from IPython import display as ip
    shown = []
    monkeypatch.setattr(IPython, 'get_ipython', lambda: SimpleNamespace(kernel=True))
    monkeypatch.setattr(ip, 'display', lambda value: shown.append(value.data))
    @ExecutionTiming.boundary('WRITE')
    def write(*, verbose=False):
        _result, record = shared.run_orchestration_stage(operation='WRITE', name='orders',
            index=1, total=1, stage='Source checks',
            function=lambda: [{'status': 'passed'}, {'status': 'warning', 'can_continue': True}],
            verbose=verbose)
        return {'orchestration_stages': [record]}
    result = write(verbose=True)
    assert result['execution_timing']['status'] == 'completed'
    assert 'Source checks: Warning' in shown[0]
    assert '... running' not in capsys.readouterr().out


@pytest.mark.parametrize('committed', [0, 10])
def test_write_workload_distinguishes_input_from_committed_rows(monkeypatch, capsys, committed):
    """SCD, filtered append and replay must not imply all input rows were written."""
    import IPython
    monkeypatch.setattr(IPython, 'get_ipython', lambda: None)
    @ExecutionTiming.boundary('WRITE')
    def write():
        with ExecutionTiming('Write', parent=ExecutionTiming.current(), action=True):
            pass
        return {'write_metrics': {'input_rows': 100_000, 'rows_committed': committed, 'input_columns': 60}}
    write()
    output = capsys.readouterr().out
    assert '100,000 input rows' in output and f'{committed} rows committed' in output


def test_workload_text_fallback_survives_rich_display_failure(monkeypatch, capsys):
    """A failed notebook display still exposes workload and duration as text."""
    import IPython
    from IPython import display as ip
    monkeypatch.setattr(IPython, 'get_ipython', lambda: SimpleNamespace(kernel=True))
    monkeypatch.setattr(ip, 'display', Mock(side_effect=RuntimeError('display unavailable')))
    with ExecutionTiming('READ') as root:
        with ExecutionTiming('Read', parent=root, action=True) as job:
            job.workload = {'rows': 100_000, 'columns': 60}
    ExecutionTiming.render_operation(root, root.snapshot(), verbose=False)
    output = capsys.readouterr().out
    assert '100,000 rows' in output and '60 columns' in output and 'Total duration:' in output


def test_quiet_rich_report_preserves_original_write_exception(monkeypatch):
    """Removing routine logs cannot turn a post-publication exception into success."""
    import IPython
    from IPython import display as ip
    shown = []
    monkeypatch.setattr(IPython, 'get_ipython', lambda: SimpleNamespace(kernel=True))
    monkeypatch.setattr(ip, 'display', lambda value: shown.append(value.data))
    original = RuntimeError('profiling failed after publication')
    original.published = True
    @ExecutionTiming.boundary('WRITE')
    def write(*, verbose=False):
        assert verbose is False
        with ExecutionTiming('Standard profiling', parent=ExecutionTiming.current(), action=True):
            raise original
    with pytest.raises(RuntimeError) as caught:
        write(verbose=True)
    assert caught.value is original and caught.value.published
    assert 'WRITE · Failed' in shown[0] and 'Standard profiling: Failed' in shown[0]


@pytest.mark.parametrize("reason", ["version_gap", "multiple_files", "partitioned", "advanced_protocol",
                                    "no_stats", "multiple_rows", "unsupported_api"])
def test_run_file_requires_proven_singleton(reason):
    """Missing Delta evidence leaves the confirmed write eligible only for normal MERGE."""
    from fabricops_kit.io import shared as io

    txn, added = Mock(), Mock()
    txn.readVersion.return_value = 7
    txn.metadata().id.return_value = "identity"
    txn.metadata().partitionColumns().isEmpty.return_value = reason != "partitioned"
    txn.snapshot().protocol().minWriterVersion.return_value = 7 if reason == "advanced_protocol" else 3
    if reason == "unsupported_api":
        txn.snapshot.side_effect = AttributeError("unsupported")
    added.size.return_value = 2 if reason == "multiple_files" else 1
    added.apply(0).stats.return_value = {
        "no_stats": None, "multiple_rows": '{"numRecords":2}',
    }.get(reason, '{"numRecords":1}')
    assert io._run_file(txn, "path", 9 if reason == "version_gap" else 8, added, {}) is None


@pytest.mark.parametrize("reason", ["moved", "recreated", "new_version", "weaker_isolation", "append_only",
                                    "different_run", "changed_expected", "completed", "failed"])
def test_run_replacement_miss_never_stages_or_removes_files(reason):
    """All provenance and lifecycle fences apply before any file operation."""
    from fabricops_kit.io import shared as io

    spark = Mock()
    txn = spark._jvm.org.apache.spark.sql.delta.DeltaLog.forTable.return_value.startTransaction.return_value
    txn.metadata().id.return_value = "other" if reason == "recreated" else "identity"
    txn.readVersion.return_value = 12 if reason == "new_version" else 11
    config = {"delta.isolationLevel": "Serializable"}
    if reason == "weaker_isolation":
        config["delta.isolationLevel"] = "WriteSerializable"
    if reason == "append_only":
        config["delta.appendOnly"] = "true"
    import json
    txn.metadata().json.return_value = json.dumps({"metaData": {"configuration": config}})
    expected = dict(run_id="run", status="failed" if reason == "failed" else "incomplete",
                    completed_at=1 if reason == "completed" else None, operations="[]")
    previous = io._RunFile("path", "identity", 11, Mock(), dict(expected))
    if reason == "changed_expected":
        expected["operations"] = "[ ]"
    committed, candidate = io.replace_confirmed_run_file(
        spark, "new" if reason == "moved" else "path", previous, expected,
        dict(expected, run_id="other" if reason == "different_run" else "run"), None, Mock())
    assert not committed and candidate is None
    previous.added.remove.assert_not_called()
    txn.writeFiles.assert_not_called()
    txn.commit.assert_not_called()


@pytest.mark.parametrize("reason", ["unsupported", "missing_version", "wrong_version", "different_file", "two_adds"])
def test_run_confirmation_requires_the_unique_persisted_add(reason):
    """Missing or ambiguous committed-file evidence must trigger the table lookup."""
    from fabricops_kit.io import shared as io

    spark = Mock()
    log = spark._jvm.org.apache.spark.sql.delta.DeltaLog.forTable.return_value
    log.startTransaction().readVersion.return_value = 11
    log.startTransaction().metadata().id.return_value = "identity"
    getattr(log, "getChanges$default$2").return_value = False
    entry = log.getChanges.return_value.next.return_value
    entry._1.return_value = 12 if reason == "wrong_version" else 11
    if reason == "unsupported":
        log.getChanges.side_effect = AttributeError("unavailable")
    if reason == "missing_version":
        log.getChanges.return_value.next.side_effect = StopIteration
    file = Mock()
    file.getClass().getSimpleName.return_value = "AddFile"
    file.json.return_value = '{"add":{"path":"one"}}'
    other = Mock()
    other.getClass().getSimpleName.return_value = "AddFile"
    other.json.return_value = '{"add":{"path":"other"}}'
    actions = [file, other] if reason == "two_adds" else [other]
    entry._2().size.return_value = len(actions)
    entry._2().apply.side_effect = actions.__getitem__
    candidate = io._RunFile("path", "identity", 11, file, {"run_id": "run"})
    assert io.committed_run_frame(spark, candidate) is None
    log.createDataFrame.assert_not_called()


def test_run_confirmation_reads_authoritative_table_when_file_proof_expires(monkeypatch):
    """A version miss still collects the current record and reports the fallback."""
    plan = SimpleNamespace(runtime_context={"config": {}}, plan_id="run")
    monkeypatch.setattr(shared, "committed_run_frame", lambda *args: None)
    monkeypatch.setattr(shared, "metadata_table_physical_schema", lambda *args: "engineering")
    frame = Mock()
    monkeypatch.setattr(shared, "read_lakehouse_table", lambda *args, **kwargs: frame)
    rows = [{"run_id": "run", "status": "failed"}]
    collect = Mock(return_value=rows)
    monkeypatch.setattr(shared, "_collect_pipeline_metadata_rows", collect)
    with ExecutionTiming("READ") as root:
        assert shared._read_pipeline_run_rows(plan, candidate=object()) == rows
    collect.assert_called_once_with(frame.filter.return_value.limit.return_value)
    assert root.snapshot()["phases"][1]["counts"] == {"spark_collect_actions": 1, "table_lookups": 1}


def test_lineage_append_replay_keeps_whole_table_fence_without_file_listing(monkeypatch, delta_table):
    """Even replays check isolation and transaction identity without enumerating files."""
    from fabricops_kit.io import shared as io

    delta_table.isDeltaTable = Mock(return_value=True)
    frame = Mock(is_cached=True)
    transaction = frame.sparkSession._jvm.org.apache.spark.sql.delta.DeltaLog.forTable.return_value.startTransaction.return_value
    transaction.metadata.return_value.json.return_value = '{"metaData":{"configuration":{"delta.isolationLevel":"Serializable"}}}'
    transaction.txnVersion.return_value = 1
    monkeypatch.setattr(io, "validate_metadata_primary_key", Mock())
    io.write_metadata_frame(frame, "configured", "METADATA_DATA_LINEAGE",
                            options={"txnAppId": "lineage", "txnVersion": 1})
    transaction.readWholeTable.assert_called_once()
    transaction.txnVersion.assert_called_once_with("lineage")
    transaction.filterFiles.assert_not_called()


def test_write_summary_shows_existing_evidence_without_replaying_data(monkeypatch):
    """Surface load outcome, counts and protected diagnostics using recorded facts."""
    from IPython import display as ip
    displayed = []
    monkeypatch.setattr(ExecutionTiming, "notebook_display", lambda: True)
    monkeypatch.setattr(ip, "display", lambda value: displayed.append(value.data))

    @ExecutionTiming.boundary("WRITE")
    def write(**kwargs):
        root = ExecutionTiming.current()
        root.fields = [("Load status", "Skipped — no new data"), ("Rows inserted", 0)]
        with ExecutionTiming("Write", parent=root, action=True):
            pass
        return {"publication_status": "no_unseen_hashes", "dq_result": {"status": "passed"},
                "write_metrics": {"input_rows": 1000, "rows_committed": 0, "measurement_source": "no_unseen_hashes"},
                "profile_result": {"activities": {"standard": {"reason": "deferred_to_profile_table"}}}}

    write(write_mode="append_new_only", partition_by=["day", "<region>"])
    html = displayed[-1]
    for value in ("Append New Only", "Skipped — no new data", "1,000 input rows", "0 rows committed",
                  "day, &lt;region&gt;", "Operation details", "Rows inserted: 0", "Count source: no unseen hashes",
                  "Data Quality: passed", "Standard profiling: deferred to profile table"):
        assert value in html
