"""Test FabricOps behavior and reference contracts."""

from __future__ import annotations

from pathlib import Path
from dataclasses import replace

import pytest

import fabricops_kit
import fabricops_kit.widgets.shared as agreement
import fabricops_kit.widgets.widget_data_steward as steward_widget
from fabricops_kit.config import audit as audit_helpers
from fabricops_kit.config import shared as config_shared
from fabricops_kit.config import metadata_keys
from fabricops_kit.config.metadata_schemas import (
    CANONICAL_METADATA_TABLES,
    coerce_metadata_row_types,
    decode_metadata_row,
    encode_metadata_row,
    metadata_table_schema_registry,
)
from tests.helpers import FakeSpark, framework_config, steward_row

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("table", CANONICAL_METADATA_TABLES)
def test_all_metadata_tables_retain_physical_name_in_new_rows(table, fake_notebookutils):
    """Every canonical schema/codec keeps the shared builder's physical name."""
    config = framework_config()
    metadata = config_shared.get_store(config, "dev", "Metadata")
    assert metadata.key == "Metadata"
    assert metadata.workspace_id == "dev-workspace"  # Metadata is outside the caller workspace.
    assert metadata.item_id == "dev-lakehouse-item"
    assert metadata.name == "GovernanceMetadata"
    # A runtime/default Lakehouse or another workspace mapping must not win.
    config.path_config.paths["dev-workspace"] = {
        "Metadata": replace(metadata, name="OtherMetadata", item_id="other-item"),
    }
    audit = audit_helpers.build_runtime_audit_fields(
        config=config, active_workspace_id="dev",
        runtime_context={"workspace_id": "dev-workspace", "defaultLakehouseName": "AttachedLakehouse"},
    )
    row = coerce_metadata_row_types(table, audit)
    persisted = encode_metadata_row(table, row)
    assert persisted["_metadata_lakehouse_name"] == "GovernanceMetadata"
    assert decode_metadata_row(table, persisted)["_metadata_lakehouse_name"] == "GovernanceMetadata"
    assert "_metadata_lakehouse_name" in metadata_table_schema_registry()[table].fieldNames()


@pytest.mark.parametrize("name", [None, "unknown", "None", "unknown_notebook"])
def test_metadata_audit_requires_configured_physical_name(name, fake_notebookutils):
    """A logical key and complete Fabric runtime cannot hide a missing physical name."""
    config = framework_config()
    configured = config.path_config.paths["dev"]["Metadata"]
    config.path_config.paths["dev"]["Metadata"] = replace(configured, name=name)
    with pytest.raises(ValueError, match="_metadata_lakehouse_name requires a physical Lakehouse name") as exc:
        audit_helpers.build_runtime_audit_fields(config=config, active_workspace_id="dev")
    assert "FabricStore.name" in str(exc.value)
    assert "00_env_config" in str(exc.value)
    assert configured.workspace_id in str(exc.value)
    assert configured.item_id in str(exc.value)


def test_metadata_audit_preserves_explicit_name_override(fake_notebookutils):
    """Controlled writers can still supply a deterministic physical name."""
    audit = audit_helpers.build_runtime_audit_fields(
        config=framework_config(), active_workspace_id="dev", metadata_lakehouse_name="LocalMetadata",
    )
    assert audit["_metadata_lakehouse_name"] == "LocalMetadata"


def test_runtime_audit_fields_resolve_fabric_context_and_allow_overrides(fake_notebookutils):
    """Verify runtime audit fields resolve fabric context and allow overrides."""
    audit = audit_helpers.build_runtime_audit_fields(
        config=framework_config(),
        active_workspace_id="dev",
        runtime_context={"activityId": "manual-activity"},
    )

    assert audit["_workspace_name"] == "FabricOps Test Workspace"
    assert audit["_committed_by"] == "fabricops.test@example.com"
    assert audit["_metadata_lakehouse_name"] == "GovernanceMetadata"
    assert audit["_activity_id"] == "manual-activity"


def test_runtime_audit_fields_preserve_configured_timezone(monkeypatch, fake_notebookutils):
    """Configured audit timezone must preserve local wall-clock value and offset."""
    monkeypatch.setattr(
        audit_helpers,
        "get_current_audit_timestamp",
        lambda **_kwargs: "2026-09-21T15:34:44.879518+08:00",
    )

    audit = audit_helpers.build_runtime_audit_fields(
        config=framework_config(),
        active_workspace_id="dev",
    )

    assert audit["_committed_at"].isoformat() == "2026-09-21T15:34:44.879518+08:00"
    assert audit["_committed_at"].utcoffset().total_seconds() == 8 * 60 * 60


def test_data_steward_widget_save_preserves_configured_timezone(monkeypatch, fake_notebookutils):
    """Widget save must carry the configured timezone through to the metadata row."""
    writes = []

    monkeypatch.setattr(
        audit_helpers,
        "get_current_audit_timestamp",
        lambda **_kwargs: "2026-09-22T17:17:00.123456+08:00",
    )

    def write_table(df, table, **kwargs):
        writes.append((table, df.rows, kwargs))

    from fabricops_kit.data_contract import shared as contracts
    def persist_team(row, *, expected, context, spark_session):
        assert expected is None
        write_table(spark_session.createDataFrame([row], schema=metadata_table_schema_registry()["METADATA_DATA_STEWARD"]),
            "METADATA_DATA_STEWARD", store="Metadata", context=context)
    monkeypatch.setattr(contracts, "save_steward_team", persist_team)
    monkeypatch.setattr(agreement, "write_lakehouse_table", write_table)
    monkeypatch.setattr(agreement, "write_metadata_frame", lambda df, path, table, **kw: write_table(
        df, table, store="Metadata", context={"config": framework_config(), "scope_workspace_id": "dev"}, **kw))

    row = steward_widget._create_or_update_data_steward(
        spark=FakeSpark(),
        config=config_shared.FrameworkConfig(
            **{**framework_config().__dict__, "audit_timezone": "Asia/Singapore"}
        ),
        active_workspace_id="dev",
        values={
            "group_code": "Timezone",
            "members_json": '{"primary_principal_id":"timezone@example.com","members":[{"name":"Steward","principal_id":"timezone@example.com"}]}',
            "effective_from": "2026-09-22",
            "is_active": "true",
        },
        runtime_context={
            "currentWorkspaceId": "workspace-id",
            "currentWorkspaceName": "Workspace",
            "currentNotebookId": "notebook-id",
            "currentNotebookName": "01_governance",
            "activityId": "activity-id",
            "userName": "timezone@example.com",
        },
    )

    assert row["_committed_at"].isoformat() == "2026-09-22T17:17:00.123456+08:00"
    assert row["_committed_at"].utcoffset().total_seconds() == 8 * 60 * 60
    assert writes[0][1][0]["_committed_at"].isoformat() == "2026-09-22T17:17:00.123456+08:00"


def test_metadata_key_builders_are_stable_for_governance_and_dq_rules():
    """Verify metadata key builders are stable for governance and dq rules."""
    table_key = config_shared.build_table_id(" Lakehouse ", "Silver", "dbo", "Orders")
    column_key = config_shared.build_column_id(table_key, "Order_ID")
    dq_key = metadata_keys._build_dq_rule_key("dev", "sales", "orders", "order_id_required")

    assert table_key == config_shared.build_table_id("lakehouse", "Silver", "DBO", "orders")
    assert column_key == config_shared.build_column_id(table_key, " order_id ")
    assert table_key == "8aaef3ca85884ac51f0e3467eff843c88367e3cd5d59c8ba16c196570189fbed"
    assert column_key == "0b9d37afaaf22424e6e3697d005a31bee42f3333a7ef6c4bd0d28448e9ad2842"
    assert dq_key == metadata_keys._build_dq_rule_key("DEV", "SALES", "ORDERS", " order_id_required ")
    assert len({table_key, column_key, dq_key}) == 3
    assert all(len(value) == 64 for value in (table_key, column_key, dq_key))


def test_data_agreement_metadata_write_and_read_use_configured_metadata_route(monkeypatch):
    """Verify data agreement metadata write and read use configured metadata route."""
    writes = []
    steward_rows = []

    def write_table(df, table, *, store, context, **kwargs):
        assert context["scope_workspace_id"] == "dev"
        assert store == "Metadata"
        target = config_shared.get_store(context["config"], context["scope_workspace_id"], store)
        assert (target.workspace_id, target.item_id) == ("dev-workspace", "dev-lakehouse-item")
        assert df.rows[0]["_metadata_lakehouse_name"] == target.name == "GovernanceMetadata"
        writes.append((table, df.rows, context["scope_workspace_id"], store, kwargs))
        if table == agreement.DATA_STEWARD_TABLE:
            steward_rows.extend(df.rows)

    def read_table(table, *, store, context, **kwargs):
        assert (context["scope_workspace_id"], store) == ("dev", "Metadata")
        if table == agreement.DATA_STEWARD_TABLE:
            return steward_rows
        return []

    from fabricops_kit.data_contract import shared as contracts
    def persist_team(row, *, expected, context, spark_session):
        assert expected is None
        write_table(spark_session.createDataFrame([row], schema=metadata_table_schema_registry()["METADATA_DATA_STEWARD"]),
            "METADATA_DATA_STEWARD", store="Metadata", context=context)
    monkeypatch.setattr(contracts, "save_steward_team", persist_team)
    monkeypatch.setattr(agreement, "write_lakehouse_table", write_table)
    monkeypatch.setattr(agreement, "write_metadata_frame", lambda df, path, table, **kw: write_table(
        df, table, store="Metadata", context={"config": framework_config(), "scope_workspace_id": "dev"}, **kw))
    monkeypatch.setattr(agreement, "read_lakehouse_table", read_table)

    steward = steward_widget._create_or_update_data_steward(
        spark=FakeSpark(),
        config=framework_config(),
        active_workspace_id="dev",
        values={
            "group_code": "Ops",
            "members_json": '{"primary_principal_id":"ops@example.com","members":[{"name":"Steward","principal_id":"ops@example.com"}]}',
            "effective_from": "2026-01-01",
            "is_active": "true",
        },
        committed_by="reviewer@example.com",
        committed_at="2026-01-02T00:00:00+00:00",
        runtime_context={
            "currentWorkspaceId": "workspace-id",
            "currentWorkspaceName": "Workspace",
            "currentNotebookId": "notebook-id",
            "currentNotebookName": "01_governance",
            "activityId": "activity-id",
        },
    )

    read_back = agreement.list_data_stewards(framework_config(), "dev", spark_session=FakeSpark())

    assert steward["steward_id"]
    assert read_back == [steward]
    assert writes[0][0] == agreement.DATA_STEWARD_TABLE
    assert writes[0][2:4] == ("dev", "Metadata")


def test_deleted_metadata_helpers_are_not_referenced_by_active_modules():
    """Verify deleted metadata helpers are not referenced by active modules."""
    deleted_helpers = (
        "_get" + "_notebook_registry_schema",
        "_notebook_registry_base_schema",
        "_default_evidence_types",
        "_build_evidence_row",
        "_extract_columns_from_profile",
        "_normalise_records_by_column",
        "_write_metadata_rows",
        "_write_metadata_rows" + "_leg" + "acy",
        "_write_column_business_context",
        "_write_column_governance_context",
        "_latest_registration_events",
    )
    root = Path(__file__).parents[2] / "src" / "fabricops_kit"
    offenders = []
    for path in root.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        for helper in deleted_helpers:
            if helper in text:
                offenders.append(f"{path.name}:{helper}")

    assert offenders == []


def test_public_callable_list_uses_compact_contract_authoring_surface():
    """Verify public callable list includes guardrail authoring helpers."""
    expected_public_callables = [
        'scan_onelake_role_members',
        'FabricStore',
        'PathConfig',
        'GovernanceConfig',
        'DataAgreementConfig',
        'FrameworkConfig',
        'ConfigSmokeCheckResult',
        'NotebookSetupContext',
        'setup_environment_config',
        'setup_notebook',
        'setup_metadata_tables',
        'orchestrate_demo_reset',
        'create_data_agent',
        'read_lakehouse_table',
        'read_lakehouse_query',
        'write_lakehouse_file',
        'write_lakehouse_table',
        'read_lakehouse_csv',
        'read_lakehouse_json',
        'read_lakehouse_parquet',
        'read_lakehouse_excel',
        'read_warehouse_table',
        'read_warehouse_query',
        'write_warehouse_table',
        'generate_operations_dashboard',
        'generate_governance_dashboard',
        'finalize_pipeline',
        'setup_pipeline',
        'profile_table',
        'assess_data_sensitivity',
        'orchestrate_read',
        'orchestrate_write',
        'widget_data_contract',
        'widget_activate_pipeline',
        'widget_activate_data_contract',
        'widget_data_steward',
        'widget_data_agreement',
    ]
    assert fabricops_kit.__all__ == expected_public_callables
    assert len(fabricops_kit.__all__) == len(expected_public_callables)
    assert "widget_pipeline_bootstrap" not in fabricops_kit.__all__
    assert "get_selected_agreement" not in fabricops_kit.__all__


def test_runtime_audit_fields_support_explicit_non_fabric_context():
    """Verify injected runtime context supports local audit resolution."""
    audit = audit_helpers.build_runtime_audit_fields(
        committed_by="test.user@example.com",
        committed_at="2026-07-08T12:00:00+08:00",
        metadata_lakehouse_name="test_metadata",
        runtime_context={
            "currentWorkspaceId": "workspace-id",
            "currentWorkspaceName": "test-workspace",
            "currentNotebookId": "notebook-id",
            "currentNotebookName": "02_pipeline_test",
            "activityId": "activity-id",
        },
    )

    assert list(audit) == [
        "_committed_by",
        "_committed_at",
        "_workspace_id",
        "_workspace_name",
        "_notebook_id",
        "_notebook_name",
        "_metadata_lakehouse_name",
        "_activity_id",
    ]
    assert audit["_committed_at"].isoformat() == "2026-07-08T04:00:00+00:00"
    assert audit["_committed_at"].utcoffset().total_seconds() == 0
    assert audit["_metadata_lakehouse_name"] == "test_metadata"


def test_runtime_audit_fields_support_legacy_runtime_aliases():
    """Verify runtime alias fields resolve workspace and notebook identity."""
    audit = audit_helpers.build_runtime_audit_fields(
        committed_by="user@example.com",
        committed_at="2026-07-08T12:00:00+00:00",
        metadata_lakehouse_name="Metadata",
        runtime_context={
            "workspaceId": "workspace-id",
            "workspaceName": "workspace-name",
            "notebookId": "notebook-id",
            "notebookName": "notebook-name",
            "activityId": "activity-id",
        },
    )

    assert audit["_workspace_id"] == "workspace-id"
    assert audit["_workspace_name"] == "workspace-name"
    assert audit["_notebook_id"] == "notebook-id"
    assert audit["_notebook_name"] == "notebook-name"


def test_runtime_audit_fields_report_all_missing_and_reject_unknown():
    """Verify invalid audit placeholders fail with one complete error."""
    with pytest.raises(ValueError) as exc:
        audit_helpers.build_runtime_audit_fields(
            committed_by="unknown",
            metadata_lakehouse_name=" ",
            runtime_context={"currentWorkspaceId": "None", "currentNotebookName": "unknown_notebook"},
        )

    message = str(exc.value)
    for field in [
        "_committed_by",
        "_workspace_id",
        "_workspace_name",
        "_notebook_id",
        "_notebook_name",
        "_metadata_lakehouse_name",
        "_activity_id",
    ]:
        assert field in message


def test_guardrail_result_write_fails_before_persistence_when_audit_missing(monkeypatch):
    """Verify metadata result writes fail before persistence when audit cannot resolve."""
    from fabricops_kit.pipeline import shared as guardrails_shared

    monkeypatch.setattr(
        guardrails_shared,
        "write_lakehouse_table",
        lambda *_args, **_kwargs: pytest.fail("metadata write should not run without audit fields"),
    )

    with pytest.raises(ValueError, match="Cannot build metadata audit fields"):
        guardrails_shared.write_guardrail_result_row(
            spark_session=FakeSpark(),
            config=framework_config(),
            active_workspace_id="dev",
            run_id="run-1",
            dataset_name="sales",
            table_name="orders",
            store_type="lakehouse",
            layer="raw",
            schema_name=None,
            guardrail_type="schema",
            rule_type="schema",
            result={"guardrail_rule_id": "schema-rule", "guardrail_version": 1, "status": "failed"},
        )


def test_guardrail_result_fallback_uses_catalogue_logical_key(monkeypatch, fake_notebookutils):
    """Verify guardrail evidence and catalogue registration share one key helper."""
    from fabricops_kit.pipeline import shared as guardrails_shared

    writes = []
    monkeypatch.setattr(guardrails_shared, "write_lakehouse_table", lambda frame, *_args, **_kwargs: writes.append(frame))
    spark = FakeSpark()
    config = framework_config()
    config.path_config.paths["prod"] = config.path_config.paths["dev"]
    for active_workspace_id in ("dev", "prod"):
        guardrails_shared.write_guardrail_result_row(
            spark_session=spark,
            config=config,
            active_workspace_id=active_workspace_id,
            run_id="run-1",
            dataset_name="sales",
            table_name="orders",
            store_type="lakehouse",
            layer="raw",
            schema_name=None,
            guardrail_type="schema",
            rule_type="strict",
            result={"guardrail_rule_id": "schema-rule", "guardrail_version": 1, "status": "passed"},
        )

    assert [frame.rows[0]["guardrail_rule_id"] for frame in writes] == ["schema-rule", "schema-rule"]
    assert [frame.rows[0]["execution_workspace_id"] for frame in writes] == ["dev", "prod"]


def test_persistent_checkpoint_tables_are_not_registered():
    """Metadata setup has no persistent source-checkpoint entities."""
    from fabricops_kit.config.metadata_schemas import CANONICAL_METADATA_TABLES, metadata_table_schema_registry

    registry = metadata_table_schema_registry()
    assert "METADATA_PROCESSING_STATE" not in CANONICAL_METADATA_TABLES
    assert "METADATA_PROCESSING_STATE" not in registry
    assert "METADATA_SOURCE_CONSUMPTION" not in CANONICAL_METADATA_TABLES
    assert all("CHECKPOINT" not in table_name for table_name in CANONICAL_METADATA_TABLES)
    assert all("CHECKPOINT" not in table_name for table_name in registry)
