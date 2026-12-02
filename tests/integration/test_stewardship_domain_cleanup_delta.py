"""Remove obsolete domain columns without invalidating retained agreements."""
from datetime import date, datetime
import importlib
import json

import pytest

from fabricops_kit.activated_pipeline.shared import agreement_definition, manifest_digest
from fabricops_kit.config.metadata_schemas import metadata_table_schema_registry

pytestmark = pytest.mark.spark
setup = importlib.import_module('fabricops_kit.config.setup_metadata_tables')


@pytest.mark.parametrize('table', ['METADATA_DATA_AGREEMENT', 'METADATA_SENSITIVITY_FEEDBACK'])
@pytest.mark.parametrize('conflict', [False, True])
def test_domain_cleanup_preserves_rows_history_hashes_and_repeatability(spark_session, monkeypatch, tmp_path, table, conflict):
    """One atomic Delta migration archives values and preserves the recovery version."""
    from pyspark.sql.types import StructField, StructType, StringType
    from fabricops_kit.io import shared as io
    if 'DeltaSparkSessionExtension' not in spark_session.conf.get('spark.sql.extensions', ''):
        pytest.skip('requires Delta Spark extensions')
    from delta.tables import DeltaTable
    current_schema = metadata_table_schema_registry()[table]
    old_schema = StructType([*current_schema.fields, StructField('domain', StringType(), True)])
    values = {}
    for field in current_schema.fields:
        kind = field.dataType.typeName()
        values[field.name] = (datetime(2026, 1, 1) if kind == 'timestamp' else date(2026, 1, 1) if kind == 'date'
            else 1 if kind in {'long', 'bigint'} else 'retained') if not field.nullable else None
    archive_field = 'custom_fields_json' if table == 'METADATA_DATA_AGREEMENT' else 'review_json'
    values.update(domain='Finance')
    original_json = '{ "_retired_domain": "conflicting" }' if conflict else '{ "note": "Keep exact history" }'
    values[archive_field] = original_json
    if table == 'METADATA_DATA_AGREEMENT':
        values.update(agreement_id='retained-agreement', agreement_version='1.0.0',
            participants_json='[{"steward_id":"one","role":"provider"},{"steward_id":"two","role":"recipient"}]',
            approved_usage_json='[ "internal cross domain" ]')
    path = str(tmp_path / table)
    spark_session.createDataFrame([values], old_schema).write.format('delta').save(path)
    spark_session.sql(f"ALTER TABLE delta.`{path}` SET TBLPROPERTIES ('owner_note'='retain')")
    delta = DeltaTable.forPath(spark_session, path)
    monkeypatch.setattr(io, 'resolve_configured_lakehouse_table', lambda *a, **k: ('Metadata', table, 'governance', path))
    def read(version=None):
        reader = spark_session.read.format('delta')
        return (reader.option('versionAsOf', version) if version is not None else reader).load(path)
    def upgrade():
        return setup._upgrade_metadata_table(spark=spark_session, table=read(), table_name=table,
            expected_schema=current_schema, metadata_schema='governance', context={})
    before = read().first().asDict()
    version = delta.history(1).first()['version']
    details = delta.detail().first().asDict()
    if conflict:
        with pytest.raises(ValueError, match='archive conflicts'):
            upgrade()
        assert delta.history(1).first()['version'] == version
        assert read().first().asDict() == before
        return
    migrated, info = upgrade()
    assert info['removed_columns'] == ['domain']
    assert info['pre_upgrade_version'] == version
    row = migrated.first().asDict()
    assert 'domain' not in row
    assert json.loads(row[archive_field])['_retired_domain'] == 'Finance'
    assert {key: value for key, value in row.items() if key != archive_field} == {
        key: value for key, value in before.items() if key not in {'domain', archive_field}}
    if table == 'METADATA_DATA_AGREEMENT':
        assert manifest_digest(agreement_definition(row)) == manifest_digest(agreement_definition(before))
    assert read(version).first().asDict() == before
    after = delta.detail().first().asDict()
    assert after['id'] == details['id'] and after['properties'] == details['properties']
    upgraded_version = delta.history(1).first()['version']
    assert upgrade()[1] is None
    assert delta.history(1).first()['version'] == upgraded_version
