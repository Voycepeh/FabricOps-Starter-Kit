"""Stable Lead-led teams upgrade and mutate safely on real Delta tables."""
from datetime import datetime
import importlib
import json
from uuid import uuid4

import pytest

from fabricops_kit.config.metadata_schemas import metadata_table_schema_registry
from fabricops_kit.data_contract import shared as teams
from fabricops_kit.activated_pipeline import shared as metadata
from tests.helpers import framework_config

pytestmark = pytest.mark.spark
setup = importlib.import_module('fabricops_kit.config.setup_metadata_tables')
TABLE = 'METADATA_DATA_STEWARD'


def roster(support='central', delegate=False):
    """Create explicit identities without deriving authority from a role name."""
    return {'format_version': 1, 'lead': {'name': 'Department head', 'principal_id': 'lead-user'}, 'members': [
        {'name': 'Central support', 'principal_id': support, 'access_sharing_delegate': delegate}]}


@pytest.fixture
def team_delta(spark_session, tmp_path, monkeypatch):
    """Keep physical writes, transaction fences and roster validation real."""
    if 'DeltaSparkSessionExtension' not in spark_session.conf.get('spark.sql.extensions', ''):
        pytest.skip('requires Delta Spark extensions')
    from delta.tables import DeltaTable
    schema = metadata_table_schema_registry()[TABLE]
    path = str(tmp_path / 'team_directory')
    row = {field.name: datetime(2026, 1, 1) if field.dataType.typeName() == 'timestamp' else 'audit'
           for field in schema if field.name.startswith('_')}
    row.update(steward_id=str(uuid4()), steward_name='Reporting team', steward_role='Data Owner',
        contact='reporting@example.test', team_json=json.dumps(roster(delegate=True)), is_active=True, custom_fields_json=None)
    spark_session.createDataFrame([row], schema).write.format('delta').option('delta.isolationLevel', 'Serializable').save(path)
    def read():
        return spark_session.read.format('delta').load(path)
    registry = metadata_table_schema_registry()
    config = framework_config()
    runtime = {'config': config, 'scope_workspace_id': 'dev'}
    monkeypatch.setattr(teams, 'resolve_fabric_context', lambda **k: (config, 'dev', runtime))
    monkeypatch.setattr(metadata, 'resolve_fabric_context', lambda **k: (config, 'dev', runtime))
    monkeypatch.setattr(metadata, 'resolve_configured_lakehouse_table', lambda *a, **k: (None, None, None, path))
    monkeypatch.setattr(teams, 'read_governance_settings', lambda *a, **k: {'revision': 1,
        'settings': {'format_version': 2, 'administrators': ['governor'], 'guidance': {}}})
    monkeypatch.setattr(teams, 'read_lakehouse_table', lambda name, **k: read() if name == TABLE else spark_session.createDataFrame([], registry[name]))
    actor = {'id': 'lead-user'}
    monkeypatch.setattr(teams, 'stewardship_actor', lambda: actor['id'])
    return spark_session, row, read, DeltaTable.forPath(spark_session, path), actor, runtime


def test_lead_changes_supporting_staff_with_stale_edit_and_delegate_protection(team_delta):
    """Updating a roster preserves its ID and history, with current-Lead authorization."""
    spark, original, read, delta, actor, context = team_delta
    original = read().first().asDict()
    version = delta.history(1).first()['version']
    actor['id'] = 'central'
    escalated = {**original, 'team_json': json.dumps({**roster(), 'lead': {'name': 'Unauthorized', 'principal_id': 'central'}, 'members': []})}
    with pytest.raises(PermissionError, match='current Lead'):
        teams.save_steward_team(escalated, expected=original, context=context, spark_session=spark)
    assert delta.history(1).first()['version'] == version
    actor['id'] = 'lead-user'
    updated = {**original, 'team_json': json.dumps(roster(support='new-worker')), '_activity_id': 'updated-roster'}
    teams.save_steward_team(updated, expected=original, context=context, spark_session=spark)
    saved = read().first().asDict()
    assert saved['steward_id'] == original['steward_id'] and saved['steward_name'] == original['steward_name']
    assert json.loads(saved['team_json'])['members'][0]['principal_id'] == 'new-worker'
    assert spark.read.format('delta').option('versionAsOf', version).load(delta.detail().first()['location']).first().asDict() == original
    after_version = delta.history(1).first()['version']
    with pytest.raises(ValueError, match='changed'):
        teams.save_steward_team(updated, expected=original, context=context, spark_session=spark)
    assert delta.history(1).first()['version'] == after_version


def test_additive_team_column_preserves_legacy_rows_and_requires_explicit_lead(team_delta, monkeypatch):
    """Existing table links survive the nullable JSON addition without guessing approvers."""
    from fabricops_kit.io import shared as io
    spark, original, read, delta, actor, context = team_delta
    path = delta.detail().first()['location'] + '_legacy'
    expected = metadata_table_schema_registry()[TABLE]
    old_schema = expected.__class__([field for field in expected if field.name != 'team_json'])
    legacy = {key: value for key, value in original.items() if key != 'team_json'}
    spark.createDataFrame([legacy], old_schema).write.format('delta').save(path)
    monkeypatch.setattr(setup, 'resolve_configured_lakehouse_table', lambda *a, **k: (None, None, None, path))
    monkeypatch.setattr(io, 'resolve_configured_lakehouse_table', lambda *a, **k: (None, None, None, path))
    def frame():
        return spark.read.format('delta').load(path)
    for _ in range(2):
        missing = setup._validate_existing_metadata_schema(TABLE, frame().schema, expected, allow_missing=True)
        if missing:
            setup._add_missing_metadata_columns(spark=spark, table_name=TABLE, metadata_schema='governance', expected_schema=expected,
                missing_columns=missing, context=context)
    saved = frame().first().asDict()
    assert saved.pop('team_json') is None and saved == legacy
    assert not teams.steward_team_roster(saved)['lead']['principal_id']
    with pytest.raises(ValueError, match='accountable Lead'):
        teams.steward_team_roster(saved, require_lead=True)
