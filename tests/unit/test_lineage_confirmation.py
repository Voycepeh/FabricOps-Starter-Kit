"""Exact lineage read-back handles SQL NULLs without accepting corrupt facts."""
# ruff: noqa: D103, F811
from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fabricops_kit.pipeline import shared
from tests.unit.test_run_metadata_timing_patch import delta_table  # noqa: F401


@pytest.fixture
def confirmation_runtime(spark_session, monkeypatch, delta_table):
    """Use real Spark rows and isolate the Delta transport and committed Run lookup."""
    from fabricops_kit.config.metadata_schemas import AUDIT_SCHEMA_FIELDS, metadata_table_schema_registry
    schema = metadata_table_schema_registry()['METADATA_DATA_LINEAGE']
    state = SimpleNamespace(mode='normal', frame=spark_session.createDataFrame([], schema), writes=0)
    fact = {**{name: 'test' for name, *_ in AUDIT_SCHEMA_FIELDS}, 'lineage_id': 'gap-fact', 'lineage_version': 1, 'record_type': 'CAPTURE_GAP',
        'run_id': 'run', 'coverage': 'unknown',
        '_committed_at': datetime(2026, 1, 1, tzinfo=timezone(timedelta(hours=8)))}
    run = {'run_id': 'run', 'completed_at': datetime(2026, 1, 1, tzinfo=UTC),
        'operations': [{'lineage': {'gaps': ['lineage_limit']}}]}
    spark = Mock()
    spark.createDataFrame.side_effect = spark_session.createDataFrame
    spark.read.format.return_value.load.side_effect = lambda path: state.frame
    delta_table.forPath.return_value.detail.return_value.select.return_value.first.return_value = {'properties': {}}
    monkeypatch.setattr(shared, 'persistence_permitted', lambda context: True)
    monkeypatch.setattr(shared, 'get_spark_session', lambda *a, **kw: spark)
    monkeypatch.setattr(shared, 'column_lineage_rows', lambda value: [dict(fact)])
    monkeypatch.setattr(shared, '_column_lineage_snapshot', lambda value: {'run_id': value['run_id']})
    monkeypatch.setattr(shared, 'read_lakehouse_table', lambda *a, **kw: spark_session.createDataFrame([('run',)], 'run_id string'))
    monkeypatch.setattr(shared, 'resolve_configured_lakehouse_table', lambda *a, **kw: (None, None, None, '/lineage'))
    def write(frame, *args, **kwargs):
        from pyspark.sql import functions as F
        state.writes += 1
        if state.mode == 'denied':
            raise PermissionError('publication denied')
        state.frame = frame
        if state.mode == 'missing':
            state.frame = frame.limit(0)
        elif state.mode == 'duplicate':
            state.frame = frame.unionByName(frame)
        elif state.mode == 'unexpected':
            state.frame = frame.unionByName(frame.withColumn('lineage_id', F.lit('unexpected')))
        elif state.mode == 'changed':
            state.frame = frame.withColumn('coverage', F.lit('sensitive-value'))
        elif state.mode == 'non_null_source':
            state.frame = frame.withColumn('source_column_id', F.lit('unexpected-source'))
        if state.mode == 'lost_ack':
            raise OSError('lost acknowledgement')
    monkeypatch.setattr(shared, 'write_metadata_frame', write)
    return state, run


@pytest.mark.parametrize('mode', ['normal', 'lost_ack'])
def test_sparse_gap_and_offset_timestamp_confirm_exactly(confirmation_runtime, mode):
    state, run = confirmation_runtime
    state.mode = mode
    result = shared.publish_column_lineage(run, context={'config': {}})
    assert result['status'] == 'published' and result['row_count'] == 1 and state.writes == 1
    assert state.frame.select('source_column_id', 'target_column_id').first().asDict() == {
        'source_column_id': None, 'target_column_id': None}


@pytest.mark.parametrize('mode,count', [('missing', 'missing_rows'), ('duplicate', 'duplicate_rows'),
    ('unexpected', 'unexpected_rows'), ('changed', 'mismatched_rows'), ('non_null_source', 'mismatched_rows')])
def test_confirmation_still_rejects_wrong_rows_without_exposing_values(confirmation_runtime, mode, count):
    state, run = confirmation_runtime
    state.mode = mode
    with pytest.raises(RuntimeError, match='Column lineage projection was not confirmed') as caught:
        shared.publish_column_lineage(run, context={'config': {}})
    assert caught.value.lineage_confirmation[count] == 1
    assert 'sensitive-value' not in str(caught.value)
    assert 'unexpected-source' not in str(caught.value)
    if mode == 'changed':
        assert caught.value.lineage_confirmation['differing_fields'] == ['coverage']
    if mode == 'non_null_source':
        assert caught.value.lineage_confirmation['differing_fields'] == ['source_column_id']


def test_projection_failure_retains_confirmation_diagnostics(confirmation_runtime):
    state, run = confirmation_runtime
    state.mode = 'changed'
    plan = SimpleNamespace(permits_persistence=True, runtime_context={'config': {}}, evidence={'final_result': run})
    with pytest.raises(RuntimeError, match='Run run is committed') as caught:
        shared.sync_pipeline_lineage(plan)
    assert plan.evidence['lineage_projection']['confirmation']['differing_fields'] == ['coverage']
    assert caught.value.__cause__.lineage_confirmation['mismatched_rows'] == 1


def test_storage_error_is_not_replaced_by_confirmation_message(confirmation_runtime):
    state, run = confirmation_runtime
    state.mode = 'denied'
    with pytest.raises(PermissionError, match='publication denied'):
        shared.publish_column_lineage(run, context={'config': {}})
