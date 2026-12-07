"""Individual Data Steward updates and retired team migration on Delta."""
from datetime import datetime
from importlib import import_module
import json
from uuid import uuid4

import pytest

from fabricops_kit.activated_pipeline import shared as metadata
from fabricops_kit.config.metadata_schemas import metadata_table_schema_registry
from fabricops_kit.data_contract import shared as stewards
from tests.helpers import framework_config

pytestmark = pytest.mark.spark
setup = import_module("fabricops_kit.config.setup_metadata_tables")
TABLE = "METADATA_DATA_STEWARD"


@pytest.fixture
def steward_delta(spark_session, tmp_path, monkeypatch):
    """Create a real Delta-backed individual Steward directory."""
    if "DeltaSparkSessionExtension" not in spark_session.conf.get("spark.sql.extensions", ""):
        pytest.skip("requires Delta Spark extensions")
    from delta.tables import DeltaTable

    schema = metadata_table_schema_registry()[TABLE]
    path = str(tmp_path / "steward_directory")
    row = {
        field.name: datetime(2026, 1, 1) if field.dataType.typeName() == "timestamp" else "audit"
        for field in schema if field.name.startswith("_")
    }
    row.update(
        steward_id=str(uuid4()), steward_name="Reporting Steward",
        steward_role="Data Owner", contact="steward@example.test",
        is_active=True, custom_fields_json=None,
    )
    spark_session.createDataFrame([row], schema).write.format("delta").option(
        "delta.isolationLevel", "Serializable",
    ).save(path)
    def read():
        return spark_session.read.format("delta").load(path)
    registry = metadata_table_schema_registry()
    config = framework_config()
    context = {"config": config, "scope_workspace_id": "dev"}
    monkeypatch.setattr(stewards, "resolve_fabric_context", lambda **k: (config, "dev", context))
    monkeypatch.setattr(metadata, "resolve_fabric_context", lambda **k: (config, "dev", context))
    monkeypatch.setattr(
        metadata, "resolve_configured_lakehouse_table", lambda *a, **k: (None, None, None, path),
    )
    monkeypatch.setattr(stewards, "read_governance_settings", lambda *a, **k: {
        "revision": 1,
        "settings": {"format_version": 2, "administrators": ["governor"], "guidance": {}},
    })
    monkeypatch.setattr(
        stewards, "read_lakehouse_table",
        lambda name, **k: read() if name == TABLE else spark_session.createDataFrame([], registry[name]),
    )
    actor = {"id": "steward@example.test"}
    monkeypatch.setattr(stewards, "stewardship_actor", lambda: actor["id"])
    return spark_session, row, read, DeltaTable.forPath(spark_session, path), actor, context


def test_steward_can_update_name_but_not_reassign_identity(steward_delta):
    """Protect identity and revisions under Delta writes."""
    spark, row, read, delta, actor, context = steward_delta
    original = read().first().asDict()
    version = delta.history(1).first()["version"]
    changed_identity = {**original, "contact": "other@example.test"}
    with pytest.raises(PermissionError, match="Governance"):
        stewards.save_steward_team(
            changed_identity, expected=original, context=context, spark_session=spark,
        )
    assert delta.history(1).first()["version"] == version

    updated = {**original, "steward_name": "Updated Steward", "_activity_id": "updated"}
    stewards.save_steward_team(updated, expected=original, context=context, spark_session=spark)
    saved = read().first().asDict()
    assert saved["steward_id"] == original["steward_id"]
    assert saved["steward_name"] == "Updated Steward"
    assert saved["contact"] == original["contact"]
    assert spark.read.format("delta").option("versionAsOf", version).load(
        delta.detail().first()["location"],
    ).first().asDict() == original
    after_version = delta.history(1).first()["version"]
    with pytest.raises(ValueError, match="changed"):
        stewards.save_steward_team(
            updated, expected=original, context=context, spark_session=spark,
        )
    assert delta.history(1).first()["version"] == after_version


def test_team_column_retirement_archives_data_with_stable_id(steward_delta, monkeypatch):
    """Archive retired roster fields within one Delta migration."""
    spark, original, read, delta, actor, context = steward_delta
    path = delta.detail().first()["location"] + "_team_retirement"
    expected = metadata_table_schema_registry()[TABLE]
    from pyspark.sql.types import StructField, StructType, StringType
    old_schema = StructType([
        *expected.fields[:4],
        StructField("team_json", StringType(), True),
        *expected.fields[4:],
    ])
    old_row = read().first().asDict()
    team = json.dumps({
        "format_version": 1,
        "lead": {"name": "Head of Reporting", "principal_id": "head@example.test"},
        "members": [{"name": "Manager", "principal_id": "manager@example.test",
                     "access_sharing_delegate": True}],
    })
    old_row["team_json"] = team
    spark.createDataFrame([old_row], old_schema).write.format("delta").option(
        "delta.isolationLevel", "Serializable",
    ).save(path)
    monkeypatch.setattr(
        setup, "resolve_configured_lakehouse_table", lambda *a, **k: (None, None, None, path),
    )
    table = spark.read.format("delta").load(path)
    result, upgrade = setup._upgrade_metadata_table(
        spark=spark, table=table, table_name=TABLE, expected_schema=expected,
        metadata_schema="governance", context=context,
    )
    assert upgrade is not None
    assert "team_json" not in result.columns
    migrated = result.first().asDict()
    assert migrated["steward_id"] == old_row["steward_id"]
    assert migrated["steward_name"] == "Head of Reporting"
    assert migrated["contact"] == "head@example.test"
    assert json.loads(migrated["custom_fields_json"])["_retired_steward_team"]["team_json"] == team
