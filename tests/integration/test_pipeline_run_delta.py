"""Pipeline Run atomic publication, conflict fencing and Test approval on real Delta."""
# ruff: noqa: F811
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime
from threading import Barrier
from types import SimpleNamespace
from uuid import uuid4

import pytest
import json

from fabricops_kit import finalize_pipeline
from fabricops_kit.activated_pipeline import shared as activation
from fabricops_kit.config.metadata_schemas import AUDIT_SCHEMA_FIELDS, coerce_metadata_row_types, metadata_table_schema_registry, encode_metadata_row, decode_metadata_row
from fabricops_kit.pipeline import shared

pytestmark = pytest.mark.spark


@pytest.fixture
def runs_delta(monkeypatch, spark_session, tmp_path):
    """Replace Fabric routing and notebook discovery; publish actual canonical Delta records."""
    pytest.importorskip('delta.tables')
    if 'DeltaSparkSessionExtension' not in spark_session.conf.get('spark.sql.extensions', ''):
        pytest.skip('requires Delta Spark extensions')
    tables = ('METADATA_DATA_LINEAGE', 'METADATA_PIPELINE_RUN', 'METADATA_GUARDRAIL_RESULTS', 'METADATA_DATA_CONTRACT', 'METADATA_DATA_AGREEMENT', 'METADATA_PIPELINE_REGISTRY')
    paths = {table: str(tmp_path / table) for table in tables}
    registry = metadata_table_schema_registry()
    for table in tables:
        initial = []
        spark_session.createDataFrame(initial, registry[table]).write.format('delta').option('delta.isolationLevel', 'Serializable').save(paths[table])
    audit = {name: datetime.now(UTC) if name == '_committed_at' else 'test-runtime' for name, *_ in AUDIT_SCHEMA_FIELDS}
    audit.update(_workspace_id='DEV', _notebook_id='notebook')
    context = {'config': {}, 'scope_workspace_id': 'DEV', 'workspace_id': 'DEV', 'notebook_id': 'notebook', 'user_id': 'executor'}
    # Explicit plans isolate Delta persistence from Fabric notebook initialization.
    monkeypatch.setattr(shared, 'get_default_fabric_context', lambda **kwargs: context)
    monkeypatch.setattr(activation, "verify_governed_plan", lambda *a, **kw: None)
    pipeline_id = '4c7ae400-85ab-4023-9427-e8fde20bd596'
    for module in (shared, activation):
        monkeypatch.setattr(module, 'resolve_fabric_context', lambda context=None: (context['config'], context['scope_workspace_id'], context))
        monkeypatch.setattr(module, 'build_runtime_audit_fields', lambda **kwargs: dict(audit))
        monkeypatch.setattr(module, 'resolve_configured_lakehouse_table',
            lambda store, table, schema, **kwargs: (store, table, 'engineering', paths[table]))
        monkeypatch.setattr(module, 'read_lakehouse_table', lambda table, **kwargs:
            ((kwargs.get('context') or {}).get('_spark_session') or spark_session).read.format('delta').load(paths[table]))
    def append(table, rows):
        spark_session.createDataFrame([encode_metadata_row(table, coerce_metadata_row_types(table, {**row, **audit})) for row in rows], registry[table]).write.format('delta').mode('append').save(paths[table])
    agreement = {'agreement_id': 'agreement', 'agreement_version': '1', 'start_date': '2020-01-01',
                 'expiry_date': '2099-01-01', 'agreement_name': 'Agreement'}
    # Agreement's non-null authored fields are irrelevant to exact date/version validation.
    for field in registry['METADATA_DATA_AGREEMENT']:
        if not field.nullable and field.name not in agreement and not field.name.startswith('_'):
            agreement[field.name] = 'test'
    append('METADATA_DATA_AGREEMENT', [agreement])
    retained = set()
    def make(roles=('source', 'target'), mode='governed', run_id=None):
        participants, contracts, bindings = {}, {}, {}
        for index, role in enumerate(roles):
            table = f'table{index}'
            participants[table] = {'table_id': table, 'store': 'Bound', 'table_name': table, 'logical_id': table, 'roles': [role]}
            payload = {'contract': {'contract_id': 'contract-' + table, 'contract_version': 1, 'status': 'frozen'},
                       'table': {'table_id': table, 'columns': [{'column_id': 'id-col', 'column_name': 'id', 'data_type': 'bigint'}]},
                       'guardrails': [{'guardrail_rule_id': 'schema-' + table, 'guardrail_version': 1,
                            'guardrail_type': 'schema', 'rule_type': 'required_columns',
                            'rule_parameters': {'required_columns': ['id-col']}, 'action': 'Block', 'is_active': True}]}
            contracts[table] = {'contract_id': 'contract-' + table, 'contract_version': 1, 'table_id': table,
                'status': 'frozen', 'asset_workspace_id': 'DEV', 'contract_payload_json': shared.canonical_pipeline_json(payload)}
            bindings[table] = {'asset_workspace_id': 'DEV', 'item_id': 'lakehouse', 'kind': 'lakehouse', 'schema': 'demo', 'table_name': table}
        for contract in contracts.values():
            key = (contract['contract_id'], contract['contract_version'])
            if key not in retained:
                append('METADATA_DATA_CONTRACT', [contract])
                retained.add(key)
        plan = shared.PipelineExecutionPlan(mode, 'DEV', 'notebook', run_id or str(uuid4()),
            shared.canonical_pipeline_json(participants), '{}', shared.canonical_pipeline_json(contracts),
            {**context, '_pipeline_bindings': bindings}, pipeline_id=pipeline_id, pipeline_version=1, governed_notebook_id='notebook',
            promotion_id='release' if mode == 'governed' else '')
        return plan
    def complete(plan):
        for key, operation in plan.evidence['operations'].items():
            operation.update(status='succeeded', read_mode='full' if key.startswith('source:') else None,
                write_mode='overwrite' if key.startswith('target:') else None, source_assets=sorted(
                    [{'table_id': table, 'asset_type': 'TABLE'} for table, item in json.loads(plan.participants_json).items() if 'source' in item['roles']], key=lambda ref: ref['table_id']) if key.startswith('target:') else [],
                stages=[{'stage': 'Read' if key.startswith('source:') else 'Processing', 'status': 'passed'},
                        {'stage': 'Schema', 'status': 'passed'}, {'stage': 'Profile', 'status': 'passed'}])
        plan.evidence['guardrail_history'] = [
            {'guardrail_result_id': str(uuid4()), 'guardrail_rule_id': 'schema-' + table, 'guardrail_version': 1,
             'table_id': table, 'table_name': table, 'contract_id': 'contract-' + table, 'contract_version': 1,
             'execution_type': plan.execution_mode, 'run_id': plan.plan_id, 'execution_workspace_id': 'DEV',
             'status': 'passed', 'can_continue': True, 'severity': 'blocking', 'result_payload_json': '{}'}
            for table in json.loads(plan.participants_json)]
        plan.evidence['boundary_completed'] = True
    def rows():
        frame = spark_session.read.format('delta').load(paths['METADATA_PIPELINE_RUN'])
        return [decode_metadata_row('METADATA_PIPELINE_RUN', row) for row in shared._collect_pipeline_metadata_rows(frame)]
    return SimpleNamespace(spark=spark_session, paths=paths, context=context, make=make, complete=complete,
                           rows=rows, append=append, audit=audit)


@pytest.mark.parametrize('roles', [('source',), ('source', 'target'), ('source', 'source', 'target', 'target')])
def test_finalized_run_preserves_all_typed_operations(runs_delta, roles):
    """Finalization publishes a complete verified operation snapshot."""
    r = runs_delta
    plan = r.make(roles)
    shared.persist_pipeline_run(plan, spark_session=r.spark)
    assert len(r.rows()) == 1 and r.rows()[0]['status'] == 'incomplete'
    r.complete(plan)
    finalize_pipeline(shared.PipelineSession(plan, r.spark))
    records = r.rows()
    assert len(records) == 1
    assert len(records[0]['operations']) == len(roles)
    assert shared.validate_pipeline_run(records[0])['status'] == 'succeeded'


def test_stale_writer_cannot_replace_a_newer_run_or_operation_array(runs_delta):
    """Whole-row CAS rejects stale configuration, stages and parent outcomes together."""
    r = runs_delta
    plan = r.make(mode='governed')
    shared.persist_pipeline_run(plan, spark_session=r.spark)
    stale = replace(plan, evidence=deepcopy(plan.evidence))
    r.complete(plan)
    shared.persist_pipeline_run(plan, spark_session=r.spark)
    before = r.rows()
    stale.evidence['failures'].append({'code': 'stale_writer_failure'})
    with pytest.raises(RuntimeError, match='persistence failed'):
        shared.persist_pipeline_run(stale, spark_session=r.spark)
    assert r.rows() == before


@pytest.mark.parametrize("replacement", [True, False])
def test_lost_acknowledgement_recovers_complete_snapshot_and_final_is_immutable(runs_delta, monkeypatch, replacement):
    """Physical commit followed by transport failure is confirmed without replay."""
    r = runs_delta
    plan = r.make(mode='governed')
    shared.persist_pipeline_run(plan, spark_session=r.spark)
    r.complete(plan)
    plan.evidence['profiling'] = [{'context_key': 'physical-profile', 'activity': 'standard', 'status': 'passed',
        'results_persisted': True, 'empty_result': False, 'profile_snapshot_id': 'snapshot',
        'completed_at': datetime.now(UTC).isoformat(), 'table_id': 'table0', 'workspace_id': 'DEV',
        'physical': plan.runtime_context['_pipeline_bindings']['table0'], 'row_count': None}]
    from delta.tables import DeltaMergeBuilder
    if not replacement:
        plan._run_files.clear()  # Exercise the normal MERGE path too.
    owner, name = (shared, "replace_confirmed_run_file") if replacement else (DeltaMergeBuilder, "execute")
    execute = getattr(owner, name)
    lost = []
    def lost_ack(*args, **kwargs):
        execute(*args, **kwargs)
        lost.append(True)
        raise OSError('acknowledgement lost after physical Delta commit')
    monkeypatch.setattr(owner, name, lost_ack)
    result = shared.finalize_pipeline_run(plan, spark_session=r.spark)
    assert lost == [True]
    assert not plan._run_files
    assert result['status'] == 'succeeded'
    assert r.rows()[0]['profiling'][0]['row_count'] is None
    assert shared.finalize_pipeline_run(plan, spark_session=r.spark) == result
    monkeypatch.setattr(owner, name, execute)
    with pytest.raises(RuntimeError, match='persistence failed'):
        shared.persist_pipeline_run(plan, spark_session=r.spark)
    assert shared.validate_pipeline_run(r.rows()[0])['status'] == 'succeeded'


def test_competing_first_publications_cannot_duplicate_a_run(runs_delta):
    """SetTransaction fences simultaneous first publication of the same run ID."""
    r = runs_delta
    plan = r.make(mode='governed')
    other = replace(plan, evidence=deepcopy(plan.evidence))
    ready = Barrier(2)
    def write(item):
        ready.wait(timeout=30)
        try:
            shared.persist_pipeline_run(item, spark_session=r.spark)
            return True
        except RuntimeError:
            return False
    with ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(write, (plan, other)))
    assert any(outcomes)
    assert len(r.rows()) == 1
    assert shared.validate_pipeline_run(r.rows()[0])['status'] == 'incomplete'



def test_simultaneous_updates_accept_one_complete_run(runs_delta):
    """Whole-row CAS rejects a stale writer when two attempts change the same run."""
    r = runs_delta
    plan = r.make(mode='governed')
    shared.persist_pipeline_run(plan, spark_session=r.spark)
    other = replace(plan, evidence=deepcopy(plan.evidence))
    plan.evidence.setdefault('warnings', []).append({'code': 'first_writer'})
    other.evidence['failures'].append({'code': 'competing_writer_failure'})
    ready = Barrier(2)
    def update(item):
        ready.wait(timeout=30)
        try:
            shared.persist_pipeline_run(item, spark_session=r.spark)
            return True
        except RuntimeError:
            return False
    with ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(update, (plan, other)))
    assert sum(outcomes) == 1
    assert len(r.rows()) == 1
    assert shared.validate_pipeline_run(r.rows()[0])['run_id'] == plan.plan_id


def test_independent_runs_update_concurrently_without_metadata_conflicts(runs_delta):
    """Unrelated runs sharing a data file both progress, without per-update DDL."""
    r = runs_delta
    plans = [r.make(mode='governed') for _ in range(2)]
    for plan in plans:
        shared.persist_pipeline_run(plan, spark_session=r.spark)
    # Force normal file-level contention so the bounded OCC retry is exercised.
    r.spark.createDataFrame([encode_metadata_row('METADATA_PIPELINE_RUN', row) for row in r.rows()], metadata_table_schema_registry()['METADATA_PIPELINE_RUN']).coalesce(1).write.format('delta').mode('overwrite').save(r.paths['METADATA_PIPELINE_RUN'])
    for iteration in range(3):
        ready = Barrier(2)
        for plan in plans:
            plan.evidence.setdefault('warnings', []).append({'iteration': iteration})
        def update(plan):
            ready.wait(timeout=30)
            return shared.persist_pipeline_run(plan, spark_session=r.spark)
        with ThreadPoolExecutor(2) as pool:
            outcomes = list(pool.map(update, plans))
        assert len(outcomes) == 2
        assert all(not plan.evidence['persistence_failed'] for plan in plans)
    rows = r.rows()
    assert {row['run_id'] for row in rows} == {plan.plan_id for plan in plans}
    from delta.tables import DeltaTable
    assert all(row['operation'] != 'SET TBLPROPERTIES' for row in
        DeltaTable.forPath(r.spark, r.paths['METADATA_PIPELINE_RUN']).history().select('operation').collect())


def test_spark_decodes_json_operation_and_stage_fields(runs_delta):
    """Decode authoritative JSON into typed Spark fields for status and Contract queries."""
    r = runs_delta
    plan = r.make()
    r.complete(plan)
    finalize_pipeline(shared.PipelineSession(plan, r.spark))
    from pyspark.sql import functions as F
    runs = shared.decode_metadata_dataframe('METADATA_PIPELINE_RUN', r.spark.read.format('delta').load(r.paths['METADATA_PIPELINE_RUN']))
    operations = runs.select(F.explode('operations').alias('op'))
    assert {row.table_id for row in operations.select('op.table_id').collect()} == {'table0', 'table1'}
    assert operations.filter(F.col('op.contract_version') == 1).count() == 2
    stages = operations.select(F.explode('op.stages').alias('stage'))
    assert stages.filter(F.col('stage.status') == 'passed').count() == 6


def test_failed_run_publication_never_reports_success(runs_delta, monkeypatch):
    """A failed durable final snapshot leaves prior Run data unchanged and no success result."""
    r = runs_delta
    existing = r.make(mode='ungoverned')
    shared.persist_pipeline_run(existing, spark_session=r.spark)
    before = r.rows()
    plan = r.make(mode='ungoverned')
    r.complete(plan)
    def unavailable(*args, **kwargs):
        raise OSError('Run transaction unavailable')
    monkeypatch.setattr(shared, '_merge_pipeline_run_row', unavailable)
    with pytest.raises(RuntimeError, match='persistence failed'):
        finalize_pipeline(shared.PipelineSession(plan, r.spark))
    assert r.rows() == before
    assert plan.evidence['persistence_failed'] and not plan.evidence.get('sealed')


def _lineage_plan(runtime):
    plan = runtime.make(mode='ungoverned')
    runtime.complete(plan)
    source = runtime.spark.createDataFrame([(1, 12)], 'id long, amount long')
    shared.register_read_lineage(plan, {'table_id': 'table0', 'dataframe': source})
    shared.capture_write_lineage(source.selectExpr('amount * 2 AS total'), context={'execution_plan': plan},
                                table_id='table1', write_mode='overwrite')
    plan.evidence['operations']['target:table1']['publication_status'] = 'published'
    return plan


def test_lineage_finalization_publishes_scalar_facts_and_retry_is_idempotent(runs_delta):
    """Power BI facts persist through real Delta; rebuilding from physical Run JSON is stable."""
    r = runs_delta
    plan = _lineage_plan(r)
    shared.finalize_pipeline_run(plan, spark_session=r.spark)
    table = r.spark.read.format('delta').load(r.paths['METADATA_DATA_LINEAGE'])
    rows = table.collect()
    assert rows and len({row.lineage_id for row in rows}) == len(rows)
    assert any(row.source_table_id == 'table0' and row.source_column_name == 'amount'
               and row.target_column_name == 'total' and row.dependency_type == 'VALUE' for row in rows)
    assert all(not hasattr(field.dataType, 'elementType') and field.dataType.typeName() != 'struct' for field in table.schema)
    assert all(row.run_id == plan.plan_id and row.lineage_version == 1 and row.publication_status == 'published' for row in rows)
    physical_run = shared._read_pipeline_run_rows(plan, spark_session=r.spark)[0]
    first = shared.publish_column_lineage(physical_run, context=r.context, spark_session=r.spark)
    second = shared.publish_column_lineage(physical_run, context=r.context, spark_session=r.spark)
    assert first == second and first['row_count'] == len(rows)
    assert r.spark.read.format('delta').load(r.paths['METADATA_DATA_LINEAGE']).count() == len(rows)


def test_lineage_failure_retries_projection_after_run_commit(runs_delta, monkeypatch):
    """Projection permission failure leaves a finalized Run and can recover without business IO."""
    r = runs_delta
    plan = _lineage_plan(r)
    write = shared.write_metadata_frame
    def deny(frame, path, table, **kwargs):
        if path == r.paths['METADATA_DATA_LINEAGE']:
            raise PermissionError('test denial')
        return write(frame, path, table, **kwargs)
    monkeypatch.setattr(shared, 'write_metadata_frame', deny)
    with pytest.raises(RuntimeError, match='Run .* is committed.*lineage projection failed') as caught:
        shared.finalize_pipeline_run(plan, spark_session=r.spark)
    assert caught.value.published is True and plan.evidence['sealed'] is True
    assert r.rows()[0]['status'] == 'ungoverned_completed'
    assert r.spark.read.format('delta').load(r.paths['METADATA_DATA_LINEAGE']).count() == 0
    monkeypatch.setattr(shared, 'write_metadata_frame', write)
    shared.finalize_pipeline_run(plan, spark_session=r.spark)
    assert plan.evidence['lineage_projection']['status'] == 'published'
    assert r.spark.read.format('delta').load(r.paths['METADATA_DATA_LINEAGE']).count() > 0


def test_lineage_lost_append_acknowledgement_is_confirmed(runs_delta, monkeypatch):
    """An acknowledged-by-read-back append never duplicates facts on retry."""
    r = runs_delta
    plan = _lineage_plan(r)
    write = shared.write_metadata_frame
    def lost_ack(frame, path, table, **kwargs):
        result = write(frame, path, table, **kwargs)
        if path == r.paths['METADATA_DATA_LINEAGE']:
            raise OSError('test lost acknowledgement')
        return result
    monkeypatch.setattr(shared, 'write_metadata_frame', lost_ack)
    shared.finalize_pipeline_run(plan, spark_session=r.spark)
    assert plan.evidence['lineage_projection']['status'] == 'published'
    monkeypatch.setattr(shared, 'write_metadata_frame', write)
    shared.publish_column_lineage(r.rows()[0], context=r.context, spark_session=r.spark)
    rows = r.spark.read.format('delta').load(r.paths['METADATA_DATA_LINEAGE']).collect()
    assert len(rows) == len({row.lineage_id for row in rows})


def test_lineage_unknown_multi_column_outputs_publish_and_retry(runs_delta):
    """Shared opaque boundaries still publish distinct output-column gap facts."""
    r = runs_delta
    plan = _lineage_plan(r)
    rebuilt = r.spark.createDataFrame([(1, 12)], 'id long, amount long')
    shared.capture_write_lineage(rebuilt, context={'execution_plan': plan}, table_id='table1', write_mode='overwrite')
    shared.finalize_pipeline_run(plan, spark_session=r.spark)
    shared.publish_column_lineage(r.rows()[0], context=r.context, spark_session=r.spark)
    rows = r.spark.read.format('delta').load(r.paths['METADATA_DATA_LINEAGE']).collect()
    assert {row.target_column_name for row in rows} == {'id', 'amount'}
    assert all(row.record_type == 'GAP' and row.coverage == 'unknown' for row in rows)
    assert all(row.source_column_id is None for row in rows)
    assert len({row.lineage_id for row in rows}) == len(rows) == 2


@pytest.mark.parametrize('process_zone', ['UTC', 'Asia/Singapore'])
def test_run_confirmation_with_offset_audit_and_nested_timestamps(runs_delta, monkeypatch, process_zone):
    """Compare every field after a real Delta commit, independent of driver timezone."""
    import os
    import time
    from zoneinfo import ZoneInfo

    r = runs_delta
    previous_zone = os.environ.get('TZ')
    os.environ['TZ'] = process_zone
    time.tzset()
    try:
        from fabricops_kit.config.audit import build_runtime_audit_fields
        r.audit.update(build_runtime_audit_fields(
            config={'audit_timezone': 'Asia/Singapore'}, metadata_lakehouse_name='test-metadata',
            runtime_context={**r.context, 'workspace_name': 'test-workspace', 'notebook_name': 'test-notebook',
                             'activity_id': 'test-activity'},
            committed_at=datetime(2026, 11, 23, 12, 34, 56, 123456, tzinfo=ZoneInfo('Asia/Singapore'))))
        plan = r.make(mode='ungoverned')
        plan.evidence['operations']['source:table0'].update(
            started_at='2026-11-23T12:34:56.123456+08:00', read_mode='full')
        wanted = shared.pipeline_run_row(plan, status='incomplete', durable=True)
        # Recover a successful physical append whose acknowledgement was lost.
        write = shared.write_metadata_frame
        def lost_ack(*args, **kwargs):
            write(*args, **kwargs)
            raise OSError('test lost acknowledgement')
        monkeypatch.setattr(shared, 'write_metadata_frame', lost_ack)
        error = None
        try:
            shared.persist_pipeline_run(plan, spark_session=r.spark)
        except RuntimeError as exc:
            error = exc
        observed = shared._read_pipeline_run_rows(plan, spark_session=r.spark)[0]
        expected = shared.pipeline_record_content(shared.validate_pipeline_run(wanted))
        actual = shared.pipeline_record_content(shared.validate_pipeline_run(observed))
        differences = {key: (expected.get(key), actual.get(key)) for key in expected.keys() | actual.keys()
                       if expected.get(key) != actual.get(key)}
        assert error is None, differences
        assert actual == expected
        monkeypatch.setattr(shared, 'write_metadata_frame', write)
        stale = replace(plan, evidence=deepcopy(plan.evidence))
        r.complete(plan)
        shared.persist_pipeline_run(plan, spark_session=r.spark)
        before = r.rows()
        stale.evidence.setdefault('warnings', []).append({'code': 'stale'})
        with pytest.raises(RuntimeError, match='persistence failed'):
            shared.persist_pipeline_run(stale, spark_session=r.spark)
        assert r.rows() == before
        final = shared.finalize_pipeline_run(plan, spark_session=r.spark)
        assert final['status'] == 'ungoverned_completed'
        assert len(r.rows()) == 1
        assert r.rows()[0]['run_id'] == plan.plan_id
        assert r.rows()[0]['completed_at'] is not None
    finally:
        if previous_zone is None:
            os.environ.pop('TZ', None)
        else:
            os.environ['TZ'] = previous_zone
        time.tzset()


@pytest.mark.parametrize('process_zone', ['UTC', 'Asia/Singapore', 'America/New_York'])
def test_run_readback_preserves_physical_instants_in_fresh_session(spark_session, monkeypatch, process_zone):
    """Exercise the timestamp boundary in ordinary Spark CI without optional Delta jars."""
    import os
    import time
    from pyspark.sql import functions as F

    previous_zone = os.environ.get('TZ')
    os.environ['TZ'] = process_zone
    time.tzset()
    try:
        # Both instants in New York's repeated DST hour must remain distinct.
        instants = [datetime.fromisoformat(value) for value in (
            '2026-11-01T01:30:00.123456-04:00', '2026-11-01T01:30:00.123456-05:00')]
        fresh = spark_session.newSession()
        fresh.conf.set('spark.sql.session.timeZone', 'Asia/Singapore')
        frame = fresh.createDataFrame([('run', instants[0], None, instants[1], '[{"started_at":"2026-11-01T05:30:00.123456"}]')],
            'run_id string, started_at timestamp, completed_at timestamp, _committed_at timestamp, operations string')
        monkeypatch.setattr(shared, 'read_lakehouse_table', lambda *a, **kw: frame)
        plan = SimpleNamespace(plan_id='run', runtime_context={'config': {}})
        result = shared._read_pipeline_run_rows(plan, spark_session=fresh)[0]
        assert result['started_at'] == instants[0]
        assert result['_committed_at'] == instants[1]
        assert result['completed_at'] is None
        assert result['operations'] == frame.first().operations
        # Recreating the CAS input must preserve the precise physical microseconds.
        restored = fresh.createDataFrame([result], frame.schema)
        assert restored.select(F.unix_micros('started_at'), F.unix_micros('_committed_at')).collect() == (
            frame.select(F.unix_micros('started_at'), F.unix_micros('_committed_at')).collect())
    finally:
        if previous_zone is None:
            os.environ.pop('TZ', None)
        else:
            os.environ['TZ'] = previous_zone
        time.tzset()


@pytest.mark.parametrize('field', ['_committed_by', 'warnings_json', 'operations', 'started_at'])
def test_canonical_readback_mismatch_still_fails_closed(runs_delta, monkeypatch, field):
    """Never accept altered audit, JSON, nested facts or physical timestamp instants."""
    from pyspark.sql import functions as F

    r = runs_delta
    retained = r.make(mode='ungoverned')
    shared.persist_pipeline_run(retained, spark_session=r.spark)
    before = r.rows()[0]
    plan = r.make(mode='ungoverned')
    row = shared.pipeline_run_row(plan, status='incomplete', durable=True)
    altered = deepcopy(row)
    altered['_committed_by'] = 'different-executor'
    altered['warnings_json'] = '["different"]'
    altered['operations'][0]['destination']['table_name'] = 'different-table'
    physical = encode_metadata_row('METADATA_PIPELINE_RUN', altered)
    # Alter the actual Spark input to both the single-file read and recovery lookup.
    collect = shared._collect_pipeline_metadata_rows
    def mismatch(frame):
        replacement = F.col(field) + F.expr('INTERVAL 1 MICROSECOND') if field == 'started_at' else F.lit(physical[field])
        return collect(frame.withColumn(field, replacement))
    with monkeypatch.context() as patch:
        patch.setattr(shared, '_collect_pipeline_metadata_rows', mismatch)
        with pytest.raises(RuntimeError, match='persistence failed') as caught:
            shared.persist_pipeline_run(plan, spark_session=r.spark)
    assert field in str(caught.value.__cause__)
    assert plan.evidence['persistence_failed']
    assert 'persisted_run_row' not in plan.evidence
    assert [item for item in r.rows() if item['run_id'] == retained.plan_id] == [before]
    with pytest.raises(RuntimeError, match='persistence failed'):
        shared.finalize_pipeline_run(plan, spark_session=r.spark)


@pytest.fixture
def retained_run_columns(runs_delta):
    """Retain historical governance columns and populated history in the physical table."""
    from pyspark.sql import functions as F

    r = runs_delta
    path = r.paths['METADATA_PIPELINE_RUN']
    r.spark.sql(f"ALTER TABLE delta.`{path}` ADD COLUMNS (approval_id STRING, activation_revision STRING)")
    retained = r.make(mode='ungoverned')
    row = shared.pipeline_run_row(retained, status='incomplete', durable=True)
    frame = r.spark.createDataFrame([encode_metadata_row('METADATA_PIPELINE_RUN', row)],
                                    metadata_table_schema_registry()['METADATA_PIPELINE_RUN'])
    frame.withColumn('approval_id', F.lit('retained-approval')).withColumn(
        'activation_revision', F.lit('retained-revision')).write.format('delta').mode('append').save(path)
    r.history = r.rows()[0]
    return r


def test_run_publication_with_retained_governance_columns(retained_run_columns):
    """Confirm/update/finalize a new Run without changing historical schema or values."""
    r = retained_run_columns
    plan = r.make(mode='ungoverned')
    shared.persist_pipeline_run(plan, spark_session=r.spark)
    saved = plan.evidence['persisted_run_row']
    assert saved['approval_id'] is None and saved['activation_revision'] is None
    stale = replace(plan, evidence=deepcopy(plan.evidence))
    r.complete(plan)
    shared.persist_pipeline_run(plan, spark_session=r.spark)
    before = r.rows()
    stale.evidence.setdefault('warnings', []).append({'code': 'stale'})
    with pytest.raises(RuntimeError, match='persistence failed'):
        shared.persist_pipeline_run(stale, spark_session=r.spark)
    assert r.rows() == before
    assert shared.finalize_pipeline_run(plan, spark_session=r.spark)['status'] == 'ungoverned_completed'
    rows = r.rows()
    assert len(rows) == 2
    assert [row for row in rows if row['run_id'] == r.history['run_id']] == [r.history]
    assert {'approval_id', 'activation_revision'} <= set(r.spark.read.format('delta').load(
        r.paths['METADATA_PIPELINE_RUN']).columns)


def test_retained_columns_lost_append_acknowledgement(retained_run_columns, monkeypatch):
    """Confirm a committed Run with NULL retired fields after its append acknowledgement is lost."""
    r = retained_run_columns
    plan = r.make(mode='ungoverned')
    write = shared.write_metadata_frame
    def lost_ack(*args, **kwargs):
        write(*args, **kwargs)
        raise OSError('test lost append acknowledgement')
    monkeypatch.setattr(shared, 'write_metadata_frame', lost_ack)
    assert shared.persist_pipeline_run(plan, spark_session=r.spark)['status'] == 'incomplete'
    assert plan.evidence['persisted_run_row']['approval_id'] is None
    assert not plan.evidence['persistence_failed']
    monkeypatch.setattr(shared, 'write_metadata_frame', write)
    r.complete(plan)
    assert shared.finalize_pipeline_run(plan, spark_session=r.spark)['status'] == 'ungoverned_completed'
    rows = r.rows()
    assert len(rows) == 2
    assert [row for row in rows if row['run_id'] == r.history['run_id']] == [r.history]


@pytest.mark.parametrize('column', ['approval_id', 'activation_revision'])
def test_retained_column_concurrent_mutation_is_fenced(retained_run_columns, column):
    """The whole-row CAS also fences NULL retired fields retained in the physical snapshot."""
    from delta.tables import DeltaTable
    from pyspark.sql import functions as F

    r = retained_run_columns
    plan = r.make(mode='ungoverned')
    shared.persist_pipeline_run(plan, spark_session=r.spark)
    DeltaTable.forPath(r.spark, r.paths['METADATA_PIPELINE_RUN']).update(
        condition=F.col('run_id') == plan.plan_id, set={column: F.lit('concurrent-value')})
    before = r.rows()
    plan.evidence.setdefault('warnings', []).append({'code': 'must_not_commit'})
    with pytest.raises(RuntimeError, match='persistence failed'):
        shared.persist_pipeline_run(plan, spark_session=r.spark)
    assert r.rows() == before
    assert plan.evidence['persistence_failed']
    with pytest.raises(RuntimeError, match='persistence failed'):
        shared.finalize_pipeline_run(plan, spark_session=r.spark)


def test_lineage_capture_gap_confirms_nullable_fields_and_retry(runs_delta, monkeypatch):
    """A bounded capture publishes its explicit gap row and can confirm it exactly."""
    r = runs_delta
    plan = _lineage_plan(r)
    monkeypatch.setattr(shared, '_LINEAGE_MAX_OUTPUTS', 1)
    rebuilt = r.spark.createDataFrame([(1, 12)], 'id long, amount long')
    shared.capture_write_lineage(rebuilt, context={'execution_plan': plan}, table_id='table1', write_mode='overwrite')
    shared.finalize_pipeline_run(plan, spark_session=r.spark)
    rows = r.spark.read.format('delta').load(r.paths['METADATA_DATA_LINEAGE']).collect()
    assert len(rows) == 2
    assert {row.record_type for row in rows} == {'GAP', 'CAPTURE_GAP'}
    gap = next(row for row in rows if row.record_type == 'CAPTURE_GAP')
    assert gap.source_column_id is None and gap.target_column_id is None
    first = shared.publish_column_lineage(r.rows()[0], context=r.context, spark_session=r.spark)
    second = shared.publish_column_lineage(r.rows()[0], context=r.context, spark_session=r.spark)
    assert first == second and first['row_count'] == 2
    from delta.tables import DeltaTable
    history = DeltaTable.forPath(r.spark, r.paths['METADATA_DATA_LINEAGE']).history()
    assert history.where("operation = 'WRITE'").count() == 2  # initial empty table plus one append


def test_first_run_combines_admission_checks_on_one_pinned_snapshot(runs_delta):
    """Reject conflicting IDs without an extra Spark lookup, join or detail call."""
    r = runs_delta
    table = "METADATA_PIPELINE_RUN"
    path = r.paths[table]
    first = r.make(mode="ungoverned")
    shared.persist_pipeline_run(first, spark_session=r.spark)
    plan = r.make(mode="ungoverned")
    with shared.ExecutionTiming("READ") as root:
        shared.persist_pipeline_run(plan, spark_session=r.spark)
    phases = root.snapshot()["phases"]
    assert sum(p["name"] == "Run read-back" for p in phases) == 1
    assert next(p["counts"] for p in phases if p["name"] == "Run read-back")["committed_file_reads"] == 1
    assert all(p["name"] != "Run Delta properties" for p in phases)
    counts = next(p["counts"] for p in phases if p["name"] == "Run Delta append")
    assert counts["invalid_or_duplicate_key_count"] == 1
    assert counts.get("existing_key_count", 0) == 0
    assert counts["acknowledged_commits"] == 1

    # A row inserted without a SetTransaction marker must still block admission.
    other = r.make(mode="ungoverned")
    row = shared.pipeline_run_row(other, status="incomplete", durable=True)
    physical = encode_metadata_row(table, row)
    schema = metadata_table_schema_registry()[table]
    r.spark.createDataFrame([physical], schema).write.format("delta").mode("append").save(path)
    options = {"txnAppId": "fabricops-pipeline-run:" + other.plan_id, "txnVersion": 0}
    with pytest.raises(ValueError, match="primary key"):
        shared.write_metadata_frame(physical, path, table, options=options, spark_session=r.spark)
    with pytest.raises(ValueError, match="transaction identity"):
        shared.write_metadata_frame({**physical, "run_id": "different"}, path, table,
                                    options=options, spark_session=r.spark)
    assert len(r.rows()) == 3


def test_confirmed_run_file_preserves_other_runs_and_checks_each_update(runs_delta):
    """A constrained Delta Run table can replace only the just-confirmed singleton."""
    from delta.tables import DeltaTable
    r = runs_delta
    path = r.paths["METADATA_PIPELINE_RUN"]
    r.spark.sql(f"ALTER TABLE delta.`{path}` ADD CONSTRAINT fabricops_primary_key_required "
                "CHECK (run_id IS NOT NULL AND length(trim(CAST(run_id AS STRING))) > 0)")
    other = r.make(mode="ungoverned")
    shared.persist_pipeline_run(other, spark_session=r.spark)
    retained = r.rows()[0]
    plan = r.make(mode="governed")
    shared.persist_pipeline_run(plan, spark_session=r.spark)
    assert not replace(plan)._run_files
    version = DeltaTable.forPath(r.spark, path).history(1).first()["version"]
    for step in range(2):
        plan.evidence.setdefault("warnings", []).append({"step": step})
        with shared.ExecutionTiming("READ") as root:
            shared.persist_pipeline_run(plan, spark_session=r.spark)
        phases = root.snapshot()["phases"]
        assert sum(p["name"] == "Run read-back" for p in phases) == 1
        assert next(p["counts"] for p in phases if p["name"] == "Run read-back")["committed_file_reads"] == 1
        assert not any(p["name"] in {"Run Delta merge", "Run merge validation"} for p in phases)
        counts = next(p["counts"] for p in phases if p["name"] == "Run Delta replacement")
        assert counts["acknowledged_commits"] == 1
    assert DeltaTable.forPath(r.spark, path).history(1).first()["version"] == version + 2
    rows = r.rows()
    assert len(rows) == 2
    assert retained in rows
    assert json.loads(next(row["warnings_json"] for row in rows if row["run_id"] == plan.plan_id)) == [{"step": 0}, {"step": 1}]


def test_intervening_duplicate_invalidates_run_file_and_rechecks_keys(runs_delta):
    """An invalid key anywhere in a newer snapshot blocks a different Run's update."""
    r = runs_delta
    plan = r.make(mode="ungoverned")
    other = r.make(mode="ungoverned")
    shared.persist_pipeline_run(plan, spark_session=r.spark)
    assert plan._run_files
    row = shared.pipeline_run_row(other, status="incomplete", durable=True)
    r.append("METADATA_PIPELINE_RUN", [row, row])
    plan.evidence.setdefault("warnings", []).append({"code": "must-not-commit"})
    with pytest.raises(RuntimeError, match="persistence failed") as error:
        shared.persist_pipeline_run(plan, spark_session=r.spark)
    assert "primary key" in str(error.value.__cause__)
    assert not plan._run_files
    assert next(row["warnings_json"] for row in r.rows() if row["run_id"] == plan.plan_id) == "[]"


def test_conflict_after_run_version_check_cannot_overwrite_winner(runs_delta, monkeypatch):
    """Force a genuine Delta conflict after the fast path has checked the prior version."""
    from delta.tables import DeltaTable
    from pyspark.sql import functions as F
    from fabricops_kit.io import shared as io

    r = runs_delta
    plan = r.make(mode="ungoverned")
    shared.persist_pipeline_run(plan, spark_session=r.spark)
    target = DeltaTable.forPath(r.spark, r.paths["METADATA_PIPELINE_RUN"])
    commit = io._commit_metadata_files
    attempts = []

    def race(*args, **kwargs):
        attempts.append(True)
        if len(attempts) == 1:
            target.update(condition=F.col("run_id") == plan.plan_id, set={"_committed_by": F.lit("winner")})
        return commit(*args, **kwargs)

    monkeypatch.setattr(io, "_commit_metadata_files", race)
    plan.evidence.setdefault("warnings", []).append({"code": "loser"})
    with pytest.raises(RuntimeError, match="persistence failed"):
        shared.persist_pipeline_run(plan, spark_session=r.spark)
    assert attempts == [True]
    stored, = r.rows()
    assert stored["_committed_by"] == "winner"
    assert stored["warnings_json"] == "[]"


def test_run_readback_rejects_stale_or_unpublished_file(runs_delta):
    """A real staged file is insufficient without the matching current log action."""
    from delta.tables import DeltaTable
    from pyspark.sql import functions as F

    r = runs_delta
    path = r.paths["METADATA_PIPELINE_RUN"]
    first, second = r.make(mode="ungoverned"), r.make(mode="ungoverned")
    shared.persist_pipeline_run(first, spark_session=r.spark)
    shared.persist_pipeline_run(second, spark_session=r.spark)
    old, current = first._run_files[path], second._run_files[path]
    assert shared.committed_run_frame(r.spark, replace(current, added=old.added)) is None
    assert shared.committed_run_frame(r.spark, replace(current, table_id="other")) is None
    DeltaTable.forPath(r.spark, path).update(
        condition=F.col("run_id") == second.plan_id, set={"_committed_by": F.lit("newer")})
    with shared.ExecutionTiming("READ") as root:
        stored, = shared._read_pipeline_run_rows(second, spark_session=r.spark, candidate=current)
    assert stored["_committed_by"] == "newer"
    assert root.snapshot()["phases"][1]["counts"]["table_lookups"] == 1


def test_run_admission_detects_competing_insert_without_transaction_marker(runs_delta, monkeypatch):
    """An external insert between the key scan and commit must invalidate the transaction."""
    from fabricops_kit.io import shared as io

    r = runs_delta
    plan = r.make(mode="ungoverned")
    row = shared.pipeline_run_row(plan, status="incomplete", durable=True)
    row["warnings_json"] = '["external"]'
    commit = io._commit_metadata_files
    calls = []

    def race(*args, **kwargs):
        if not calls:
            r.append("METADATA_PIPELINE_RUN", [row])
        calls.append(True)
        return commit(*args, **kwargs)

    monkeypatch.setattr(io, "_commit_metadata_files", race)
    with pytest.raises(RuntimeError, match="persistence failed") as error:
        shared.persist_pipeline_run(plan, spark_session=r.spark)
    assert "primary key" in str(error.value.__cause__)
    assert calls == [True]
    stored, = r.rows()
    assert stored["warnings_json"] == '["external"]'
