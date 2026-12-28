"""Distributed content comparison and execution-scoped publication identities."""
# ruff: noqa: D103
from types import SimpleNamespace
from datetime import UTC, datetime

import pytest
from fabricops_kit.pipeline import shared

pytestmark = pytest.mark.spark


@pytest.mark.parametrize('store_type', ['lakehouse', 'warehouse'])
@pytest.mark.parametrize('anti_first', [False, True])
def test_append_new_only_is_distributed_and_preserves_changed_rows(spark_session, monkeypatch, store_type, anti_first):
    import fabricops_kit.io as io
    incoming = shared.add_row_hash(spark_session.createDataFrame([(1, 'old'), (1, 'old'), (1, 'new'), (2, 'new'), (2, 'new')], 'id int, value string'))
    target = incoming.where("value = 'old'").limit(1)
    monkeypatch.setattr(shared, 'read_lakehouse_table', lambda *a, **kw: target)
    monkeypatch.setattr(io, 'read_warehouse_table', lambda *a, **kw: target)
    identity = dict(store_type=store_type, store='Silver', schema='dbo', table_name='target')
    result = shared.filter_unpublished_rows(incoming, identity, context={}, anti_first=anti_first)
    assert sorted((r.id, r.value) for r in result.collect()) == [(1, 'new'), (2, 'new')]
    assert result.columns == incoming.columns
    # Catalyst can push a broadcastable anti join below an aggregate. Check the requested order.
    plan = result._jdf.queryExecution().analyzed().toString()
    assert (plan.index("Deduplicate") < plan.index("LeftAnti")) is anti_first
    snapshot = shared.validate_target_row_hash(identity, context={}, cache_hashes=True)
    try:
        assert snapshot.is_cached
        assert shared.filter_unpublished_rows(incoming, identity, context={}, anti_first=anti_first, target_hashes=snapshot).count() == 2
    finally:
        snapshot.unpersist()
    target = incoming.limit(0)
    assert shared.filter_unpublished_rows(incoming, identity, context={}, anti_first=anti_first).count() == 3
    target = incoming
    assert shared.filter_unpublished_rows(incoming, identity, context={}, anti_first=anti_first).count() == 0


@pytest.mark.parametrize('strategy', ['overwrite', 'append_all', 'append_new_only', 'scd1', 'scd2'])
def test_publication_identity_distinguishes_new_executions(spark_session, monkeypatch, strategy):
    incoming = spark_session.createDataFrame([(1,), (1,)], 'id int')
    monkeypatch.setattr(shared, 'read_processing_state', lambda **kw: [])
    monkeypatch.setattr(shared, '_find_applied_publication', lambda *a, **kw: None)
    ids = []
    for run_id in ('first', 'second', 'first'):
        context = dict(config=object(), scope_workspace_id='dev', execution_plan=SimpleNamespace(plan_id=run_id))
        with shared.PublicationBatch(incoming, identity={'table_id': 'target'}, processing={'load_strategy': strategy},
                                     source_table_ids=[], audit={**dict.fromkeys(shared._TARGET_AUDIT_COLUMNS, 'test'), '_activity_id': 'activity', '_committed_at': datetime.now(UTC)}, context=context) as batch:
            assert batch.input_rows == 2
            ids.append(batch.receipt['batch_id'])
    assert ids[0] == ids[2]
    assert (ids[0] != ids[1]) == (strategy in {'overwrite', 'append_all'})


def test_old_append_is_rejected():
    with pytest.raises(ValueError, match='invalid load_strategy'):
        shared.validated_processing({'load_strategy': 'append'})


def test_02b_notebook_runs_independent_incremental_and_full_paths(spark_session, monkeypatch):
    """Execute both 02B paths with real CSVs, incremental scopes, transforms, and hash filtering."""
    import inspect
    import json
    from pathlib import Path
    from pyspark.sql import functions as F
    from fabricops_kit import orchestrate_read, orchestrate_write
    from fabricops_kit import setup_pipeline as public_setup_pipeline, read_lakehouse_table as public_read_table

    root = Path(__file__).resolve().parents[2]
    data = root / 'templates/DemoData'
    notebook = json.loads((data / '02B_incremental_append_demo.ipynb').read_text())
    cells = {cell['id']: ''.join(cell['source']) for cell in notebook['cells']}
    bronze = spark_session.read.csv(str(data / 'inventory_day1.csv'), header=True, inferSchema=True)
    targets, submitted, reads, finalized = {}, [], [], []
    checkpoint = None
    pending_checkpoint = None

    def read_csv(path, **kwargs):
        return spark_session.read.csv(str(data / Path(path).name), header=True, inferSchema=True)

    def read_table(**kwargs):
        bound = inspect.signature(public_read_table).bind(**kwargs)
        bound.apply_defaults()
        table_name, store, schema = (bound.arguments[key] for key in ('table_name', 'store', 'schema'))
        if (store, schema, table_name) == ('Bronze', 'demo', 'inventory_movements'):
            return bronze
        assert store == 'Silver' and schema == 'demo' and table_name in targets
        return targets[table_name]

    def stage(frame, *, table_name, store, schema, mode):
        nonlocal bronze
        assert (store, schema, table_name, mode) == ('Bronze', 'demo', 'inventory_movements', 'overwrite')
        bronze = frame

    def read(**kwargs):
        nonlocal pending_checkpoint
        bound = inspect.signature(orchestrate_read).bind(**kwargs)
        bound.apply_defaults()
        read_mode = bound.arguments['read_mode']
        assert (kwargs['store'], kwargs['schema'], kwargs['table_name']) == ('Bronze', 'demo', 'inventory_movements')
        if read_mode == 'incremental':
            assert kwargs['read_parameters'] == {'watermark_column': 'modified_datetime'}
            assert kwargs['target_store'] == 'Silver'
            assert kwargs['target_schema'] == 'demo'
            assert kwargs['target_table_name'] == 'inventory_movements_append_all'
            assert 'target_table_id' not in kwargs
            frame = bronze if checkpoint is None else bronze.where(F.col('modified_datetime') > F.lit(checkpoint))
            values = [row.modified_datetime for row in frame.select('modified_datetime').collect()]
            pending_checkpoint = max(values) if values else checkpoint
        else:
            assert read_mode == 'full'
            assert 'target_table_id' not in kwargs and 'read_parameters' not in kwargs
            frame = bronze
        reads.append((read_mode, frame))
        return {'dataframe': frame}

    def write(frame, **kwargs):
        nonlocal checkpoint
        inspect.signature(orchestrate_write).bind(frame, **kwargs)
        assert kwargs['store'] == 'Silver' and kwargs['schema'] == 'demo'
        submitted.append(frame)
        name = kwargs['table_name']
        incoming = shared.add_row_hash(frame)
        if kwargs['write_mode'] == 'append_new_only':
            identity = dict(store_type='lakehouse', store='Silver', schema='demo', table_name=name)
            existing = targets.get(name, incoming.limit(0))
            monkeypatch.setattr(shared, 'read_lakehouse_table', lambda *a, **kw: existing)
            incoming = shared.filter_unpublished_rows(incoming, identity, context={})
            commit_checkpoint = False
        else:
            assert kwargs['write_mode'] == 'append_all'
            commit_checkpoint = True
        has_rows = bool(incoming.limit(1).count())
        if has_rows:
            targets[name] = targets[name].unionByName(incoming) if name in targets else incoming
        if commit_checkpoint:
            checkpoint = pending_checkpoint
        return {'dataframe': frame, 'published': has_rows}

    def setup_pipeline(**kwargs):
        bound = inspect.signature(public_setup_pipeline).bind(**kwargs)
        bound.apply_defaults()
        assert bound.arguments == {
            'pipeline_mode': 'Ungoverned',
            'profiling_mode': 'full', 'profiling_interval_days': 1, 'profiling_max_rows': None, 'preview_rows': 1000,
            'grain_discovery_enabled': False, 'frequency_enabled': False, 'data_sample_enabled': False,
            'sensitivity_assessment_enabled': True,
            'source_drift_enabled': False, 'source_drift_interval_days': 1, 'source_drift_block': True,
        }
        return object()

    def finalize_pipeline(pipeline):
        finalized.append(pipeline)
        return {'execution_mode': 'ungoverned', 'status': 'ungoverned_completed'}

    namespace = dict(F=F, PIPELINE_MODE='Ungoverned', pipelines={}, pipeline_results={}, sources={}, writes={},
                     read_lakehouse_csv=read_csv, read_lakehouse_table=read_table,
                     write_lakehouse_table=stage, orchestrate_read=read, orchestrate_write=write,
                     setup_pipeline=setup_pipeline, finalize_pipeline=finalize_pipeline,
                     display=lambda frame: None)
    for day, incremental_count, full_count in ((1, 8, 8), (2, 4, 12), (3, 0, 12)):
        namespace['DEMO_DAY'] = day
        for cell_id in (
            'read-csv', 'read-setup', 'read-1', 'transform', 'write-setup', 'write-1',
            'finalize-incremental', 'setup-full', 'read-2', 'transform-full', 'write-2', 'finalize-full',
        ):
            exec(compile(cells[cell_id], f'02B:{cell_id}', 'exec'), namespace)
        assert reads[-2][0] == 'incremental' and reads[-2][1].count() == incremental_count
        assert reads[-1][0] == 'full' and reads[-1][1].count() == full_count
        assert submitted[-2] is namespace['incremental_append_all_df']
        assert submitted[-1] is namespace['full_append_new_only_df']
        assert submitted[-2] is not submitted[-1]
        expected_total = 8 if day == 1 else 12
        assert targets['inventory_movements_append_all'].count() == expected_total
        assert targets['inventory_movements_append_new_only'].count() == expected_total
    assert len(reads) == 6 and len(submitted) == 6 and len(finalized) == 6


def test_append_cost_estimate_does_not_change_retry_identity(spark_session, monkeypatch):
    monkeypatch.setattr(shared, "read_processing_state", lambda **kw: [])
    monkeypatch.setattr(shared, "_find_applied_publication", lambda *a, **kw: None)
    incoming = spark_session.range(1000)
    def prepare(frame):
        with shared.PublicationBatch(frame, identity={"table_id": "target"},
                processing={"load_strategy": "append_new_only"}, source_table_ids=[],
                audit={"_activity_id": "activity"}, context={"scope_workspace_id": "dev"}) as batch:
            return batch.anti_first, batch.receipt["batch_id"], batch.input_rows

    fast, identity, count = prepare(incoming)
    assert fast and count == 1000
    assert not prepare(incoming.selectExpr("id % 10 AS id"))[0]
    assert not prepare(incoming.limit(0))[0]
    aggregate = shared.row_hash_totals
    calls = []
    def underestimate(frame, *extras):
        calls.append(len(extras))
        return {**aggregate(frame), "estimated_keys": 1}
    monkeypatch.setattr(shared, "row_hash_totals", underestimate)
    assert prepare(incoming) == (False, identity, count)
    assert calls == [1]
