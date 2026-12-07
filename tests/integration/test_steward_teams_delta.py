"""Stewardship group succession and stale-edit protection on Delta."""
import json
from datetime import datetime
from uuid import uuid4

import pytest

from fabricops_kit.activated_pipeline import shared as metadata
from fabricops_kit.config.metadata_schemas import metadata_table_schema_registry
from fabricops_kit.data_contract import shared as stewards
from tests.helpers import framework_config

pytestmark = pytest.mark.spark
TABLE = "METADATA_DATA_STEWARD"


@pytest.fixture
def steward_delta(spark_session, tmp_path, monkeypatch):
    """Create a real Delta-backed stewardship group directory."""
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
        steward_id=str(uuid4()), steward_name="Reporting — Steward",
        group_code="Reporting", description="", sensitivity_rules_json="[]",
        members_json=json.dumps({"primary_principal_id": "steward@example.test",
            "members": [{"name": "Steward", "principal_id": "steward@example.test"},
                        {"name": "Next", "principal_id": "next@example.test"}]}),
        contact="steward@example.test",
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


def test_primary_succession_preserves_group_identity_and_retained_versions(steward_delta):
    """Protect identity and revisions under Delta writes."""
    spark, row, read, delta, actor, context = steward_delta
    original = read().first().asDict()
    version = delta.history(1).first()["version"]
    updated = {**original, "steward_name": "Reporting — Next",
        "contact": "next@example.test", "_activity_id": "updated",
        "members_json": json.dumps({**json.loads(original["members_json"]),
            "primary_principal_id": "next@example.test"})}
    actor["id"] = "stranger"
    with pytest.raises(PermissionError, match="Primary"):
        stewards.save_steward_team(
            updated, expected=original, context=context, spark_session=spark,
        )
    assert delta.history(1).first()["version"] == version

    actor["id"] = "steward@example.test"
    stewards.save_steward_team(updated, expected=original, context=context, spark_session=spark)
    saved = read().first().asDict()
    assert saved["steward_id"] == original["steward_id"]
    assert saved["steward_name"] == "Reporting — Next"
    assert saved["contact"] == "next@example.test"
    assert spark.read.format("delta").option("versionAsOf", version).load(
        delta.detail().first()["location"],
    ).first().asDict() == original
    after_version = delta.history(1).first()["version"]
    with pytest.raises(ValueError, match="changed"):
        stewards.save_steward_team(
            updated, expected=original, context=context, spark_session=spark,
        )
    assert delta.history(1).first()["version"] == after_version


