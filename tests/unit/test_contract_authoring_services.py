"""Focused tests for UI-independent Data Contract authoring services."""

from __future__ import annotations

import json

import pytest

from fabricops_kit.data_contract import shared as service


def test_exact_contract_version_is_global():
    """Rows are selected by global version; duplicate legacy workspace_id definitions stay visible."""
    rows = [
        {"contract_id": "c", "contract_version": 1, "workspace_id": "dev", "value": "one"},
        {"contract_id": "c", "contract_version": 2, "workspace_id": "dev", "value": "two"},
        {"contract_id": "c", "contract_version": 2, "workspace_id": "prod", "value": "prod"},
    ]
    assert service.contract_version_records(
        rows, contract_id="c", contract_version=2, workspace_id="dev"
    ) == [rows[1], rows[2]]


def test_create_draft_is_table_centric_and_reopens_one_version(monkeypatch):
    """Create one agreement-free table draft and reopen it without version churn."""
    catalogue = [{
        "table_id": "orders", "asset_workspace_id": "dev",
        "asset_type": "TABLE", "columns_json": [], "is_active": True,
    }]
    contracts: list[dict] = []
    writes = []

    def read(name, **_kwargs):
        return catalogue if name == "METADATA_DATA_CATALOGUE" else contracts

    monkeypatch.setattr(service, "read_lakehouse_table", read)
    monkeypatch.setattr(service, "metadata_table_physical_schema", lambda *_args: "governance")
    monkeypatch.setattr(service, "build_runtime_audit_fields", lambda **_kwargs: {})
    monkeypatch.setattr(service, "coerce_metadata_row_types", lambda _name, row: row)
    monkeypatch.setattr(service, "write_lakehouse_table", lambda frame, *_args, **_kwargs: writes.append(frame))
    spark = type("Spark", (), {"createDataFrame": lambda self, rows, schema=None: rows})()

    first = service.create_contract_draft(
        table_id="orders", config=object(), active_workspace_id="dev", spark_session=spark,
    )
    contracts.append(first)
    second = service.create_contract_draft(
        table_id="orders", config=object(), active_workspace_id="dev", spark_session=spark,
    )

    payload = json.loads(first["contract_payload_json"])
    assert first == second
    assert "agreement_id" not in first and "agreement_version" not in first
    assert first["contract_id"] == service.contract_lifecycle_id("orders")
    assert first["status"] == "draft"
    assert payload["contract"]["status"] == "draft"
    assert "processing" not in payload["table"]
    assert "processing_source" not in payload["table"]
    assert len(writes) == 1


def test_new_version_excludes_processing_from_scan_and_previous_contract(monkeypatch):
    """New drafts exclude processing while retaining immutable historical JSON."""
    lifecycle_id = service.contract_lifecycle_id("orders")
    previous_payload = {
        "contract": {"contract_id": lifecycle_id, "contract_version": 1, "status": "frozen"},
        "table": {
            "table_id": "orders",
            "processing": {"load_strategy": "scd1", "key_columns": ["id"]},
            "processing_source": "manual",
            "scheduled_refresh": {"status": "configured", "schedules": []},
            "columns": [],
        },
        "enrichment": {"table": [], "columns": []},
        "guardrails": [],
        "profiling": {"grain": {"frequency": "every", "trigger": "write"}},
    }
    frozen = {
        "contract_id": lifecycle_id, "contract_version": 1, "table_id": "orders",
        "workspace_id": "dev", "status": "frozen", "is_active": True,
        "contract_payload_json": json.dumps(previous_payload),
    }
    catalogue = [{
        "table_id": "orders", "asset_workspace_id": "dev", "asset_type": "TABLE", "columns_json": [],
        "load_strategy": None, "load_strategy_parameters_json": {}, "is_active": True,
    }]
    rows = [frozen]
    writes = []

    def read(name, **_kwargs):
        return catalogue if name == "METADATA_DATA_CATALOGUE" else rows

    monkeypatch.setattr(service, "read_lakehouse_table", read)
    monkeypatch.setattr(service, "metadata_table_physical_schema", lambda *_args: "governance")
    monkeypatch.setattr(service, "build_runtime_audit_fields", lambda **_kwargs: {})
    monkeypatch.setattr(service, "coerce_metadata_row_types", lambda _name, row: row)
    monkeypatch.setattr(service, "write_lakehouse_table", lambda frame, *_args, **_kwargs: writes.append(frame))
    spark = type("Spark", (), {"createDataFrame": lambda self, values, schema=None: values})()

    inherited = service.create_contract_draft(
        table_id="orders", config=object(), active_workspace_id="dev", spark_session=spark,
    )
    inherited_payload = json.loads(inherited["contract_payload_json"])
    assert "scheduled_refresh" not in inherited_payload["table"]
    assert "profiling" not in inherited_payload
    assert json.loads(frozen["contract_payload_json"]) == previous_payload
    assert inherited["contract_version"] == 2
    assert "processing" not in inherited_payload["table"]
    assert "processing_source" not in inherited_payload["table"]

    rows[:] = [frozen]
    catalogue[0]["load_strategy"] = "append_all"
    scanned = service.create_contract_draft(
        table_id="orders", config=object(), active_workspace_id="dev", spark_session=spark,
    )
    scanned_payload = json.loads(scanned["contract_payload_json"])
    assert "processing" not in scanned_payload["table"]
    assert "processing_source" not in scanned_payload["table"]


@pytest.mark.parametrize("contract_id,version", [("", 1), ("c", 0), ("c", "bad")])
def test_invalid_contract_identity_is_rejected(contract_id, version):
    """Missing and malformed contract identities fail clearly."""
    with pytest.raises(ValueError):
        service.validate_contract_identity(contract_id, version)


def test_enrichment_build_preserves_exact_owner_and_column(monkeypatch):
    """Enrichment preserves its exact contract and Catalogue ownership."""
    monkeypatch.setattr(service, "build_runtime_audit_fields", lambda **kwargs: {"_activity_id": "a"})
    monkeypatch.setattr(service, "read_lakehouse_table", lambda *args, **kwargs: [{
        "contract_id": "contract-orders", "contract_version": 3,
        "contract_payload_json": json.dumps({"table": {"table_id": "orders-id", "table_name": "orders", "columns": [{"column_id": "col-id", "column_name": "order_id"}]}}),
    }])
    rows = service.build_enrichment_records([{
        "contract_id": "contract-orders", "contract_version": 3,
        "workspace_id": "dev", "enrichment_level": "column",
        "column_id": "col-id", "enrichment_type": "Description", "value": "Identifier",
    }], active_workspace_id="dev")
    assert rows[0]["contract_id"] == "contract-orders"
    assert rows[0]["contract_version"] == 3
    assert rows[0]["column_id"] == "col-id"
    assert rows[0]["table_id"] == "orders-id"
    assert rows[0]["table_name"] == "orders"
    assert rows[0]["column_name"] == "order_id"
    with pytest.raises(ValueError, match="workspace_id"):
        service.build_enrichment_records([{**rows[0], "workspace_id": "prod"}], active_workspace_id="dev")


def test_authoring_state_resolves_contract_identity_in_requested_environment(monkeypatch):
    """The same contract identity in another workspace_id cannot leak into state."""
    contracts = [
        {
            "contract_id": "c", "contract_version": 2, "agreement_id": None,
            "agreement_version": None, "table_id": "dev-t", "workspace_id": "dev",
            "status": "draft", "contract_payload_json": json.dumps({
                "contract": {"contract_id": "c", "contract_version": 2, "status": "draft"},
                "table": {"table_id": "dev-t", "processing": {"load_strategy": "overwrite"}},
                "enrichment": {"table": [], "columns": []}, "guardrails": [],
            }),
        },
        {
            "contract_id": "c", "contract_version": 2, "agreement_id": None,
            "agreement_version": None, "table_id": "prod-t", "workspace_id": "prod",
            "status": "draft", "contract_payload_json": json.dumps({
                "contract": {"contract_id": "c", "contract_version": 2, "status": "draft"},
                "table": {"table_id": "prod-t", "processing": {"load_strategy": "overwrite"}},
                "enrichment": {"table": [], "columns": []}, "guardrails": [],
            }),
        },
    ]
    tables = {
        service.DATA_CONTRACT_TABLE: contracts,
        "METADATA_DATA_CATALOGUE": [
            {"table_id": "dev-t", "asset_workspace_id": "dev", "asset_type": "TABLE", "columns_json": []},
            {"table_id": "prod-t", "asset_workspace_id": "prod", "asset_type": "TABLE", "columns_json": []},
        ],
        "enrichment": [],
        "guardrails": [],
    }
    monkeypatch.setattr(service, "metadata_table_physical_schema", lambda *_args: "governance")
    monkeypatch.setattr(service, "read_lakehouse_table", lambda table, **_kwargs: tables[table])

    with pytest.raises(ValueError, match="duplicated"):
        service.get_contract_authoring_state(config=object(), active_workspace_id="dev", spark_session=object(), contract_id="c", contract_version=2)
    contracts.pop()  # Reconcile the conflicting old workspace_id-specific definition.
    state = service.get_contract_authoring_state(
        config=object(), active_workspace_id="dev", spark_session=object(),
        contract_id="c", contract_version=2,
    )

    assert state["contract"]["agreement_id"] is None
    assert state["table_id"] == "dev-t"


def test_table_grain_is_canonical_enrichment():
    """Grain is descriptive table metadata and must survive save/reload filtering."""
    rows = service.canonical_enrichment_state([
        {
            "enrichment_id": "grain-1",
            "contract_id": "contract-orders",
            "contract_version": 1,
            "workspace_id": "dev",
            "enrichment_level": "table",
            "column_id": "",
            "enrichment_type": "Grain",
            "value": "One row per order",
        }
    ])

    assert len(rows) == 1
    assert rows[0]["enrichment_type"] == "Grain"
    assert rows[0]["value"] == "One row per order"


def test_freeze_record_locks_saved_payload_without_version_churn():
    """Freezing changes lifecycle state on the already-saved draft JSON."""
    draft_payload = {
        "contract": {"contract_id": "c", "contract_version": 1, "status": "draft"},
        "table": {"table_id": "orders"},
        "enrichment": {"table": [], "columns": []},
        "guardrails": [],
    }
    frozen = service.freeze_contract_record(
        draft={
            "contract_id": "c", "contract_version": 1, "workspace_id": "dev",
            "status": "draft", "contract_payload_json": json.dumps(draft_payload),
        },
        audit={"_activity_id": "freeze"},
    )
    payload = json.loads(frozen["contract_payload_json"])
    assert frozen["status"] == "frozen"
    assert "is_active" not in frozen
    assert payload["contract"] == {
        "contract_id": "c", "contract_version": 1, "status": "frozen"
    }
    assert "processing" not in payload["table"]


def test_enrichment_model_is_descriptive_and_level_specific(monkeypatch):
    """Allow only the minimal table and column descriptive fields."""
    monkeypatch.setattr(service, "build_runtime_audit_fields", lambda **_kwargs: {})
    monkeypatch.setattr(service, "read_lakehouse_table", lambda *args, **kwargs: [{
        "contract_id": "c", "contract_version": 1,
        "contract_payload_json": json.dumps({"table": {"table_id": "t", "table_name": "orders", "columns": [{"column_id": "col", "column_name": "order_id"}]}}),
    }])
    common = {"contract_id": "c", "contract_version": 1, "workspace_id": "dev", "value": "value"}
    records = service.build_enrichment_records([
        {**common, "enrichment_level": "table", "enrichment_type": "Description"},
        {**common, "enrichment_level": "table", "enrichment_type": "Classification"},
        {**common, "enrichment_level": "column", "column_id": "col", "enrichment_type": "Classification"},
    ], active_workspace_id="dev")
    assert [row["enrichment_type"] for row in records] == ["Description", "Classification", "Classification"]
    with pytest.raises(ValueError, match="descriptive metadata only"):
        service.build_enrichment_records([{**common, "enrichment_level": "column", "column_id": "col", "enrichment_type": "Personal_identifier"}], active_workspace_id="dev")
    with pytest.raises(ValueError, match="Column enrichment_type"):
        service.build_enrichment_records([{**common, "enrichment_level": "column", "column_id": "col", "enrichment_type": "Sensitivity"}], active_workspace_id="dev")


def test_canonical_enrichment_state_removes_non_descriptive_rows():
    """Exclude old or unknown types from current authoring and frozen state."""
    rows = [
        {"enrichment_level": "column", "enrichment_type": "Description"},
        {"enrichment_level": "column", "enrichment_type": "Classification"},
        {"enrichment_level": "column", "enrichment_type": "Sensitivity"},
        {"enrichment_level": "column", "enrichment_type": "Personal_identifier"},
    ]
    assert [row["enrichment_type"] for row in service.canonical_enrichment_state(rows)] == ["Description", "Classification"]


@pytest.mark.parametrize("guardrail_type", ["schema", "freshness", "data_quality"])
@pytest.mark.parametrize("action", ["Warn", "Block"])
def test_guardrail_service_normalizes_all_supported_types_and_actions(
    monkeypatch, guardrail_type, action
):
    """All authoring subtypes use one exact-version Guardrail service contract."""
    monkeypatch.setattr(service, "build_runtime_audit_fields", lambda **_kwargs: {})
    monkeypatch.setattr(service, "read_lakehouse_table", lambda *args, **kwargs: [{
        "contract_id": "contract", "contract_version": 2,
        "contract_payload_json": json.dumps({"table": {"table_id": "orders-id", "table_name": "orders", "columns": []}}),
    }])
    row = service.canonical_guardrail_rule_record(
        {
            "guardrail_rule_id": "rule",
            "contract_id": "contract",
            "contract_version": 2,
            "workspace_id": "dev",
            "guardrail_type": guardrail_type,
            "rule_id": "rule",
            "rule_type": "specific_rule",
            "rule_parameters_json": '{"threshold":1}',
            "action": action,
        },
        config=None,
        active_workspace_id="dev",
    )

    assert row["guardrail_type"] == guardrail_type
    assert row["action"] == ("Block" if guardrail_type in {"schema", "sensitive_data"} else action)
    assert row["contract_id"] == "contract"
    assert row["contract_version"] == 2
    assert row["table_name"] == "orders"


@pytest.mark.parametrize("treatment,extra", [
    ("tokenize", {}),
    ("mask", {"preserve_start": 1, "preserve_end": 3, "mask_character": "*"}),
    ("bucket", {"bins": [0, 3000], "labels": ["<3k", "3k+"]}),
    ("remove", {}),
])
@pytest.mark.parametrize("action", ["Warn", "Block"])
def test_sensitive_data_guardrail_requires_column_scope_and_exact_contract(
    monkeypatch, treatment, extra, action
):
    """Sensitive Data uses the normalized exact-version authoring contract."""
    monkeypatch.setattr(service, "build_runtime_audit_fields", lambda **_kwargs: {})
    monkeypatch.setattr(service, "read_lakehouse_table", lambda *args, **kwargs: [{
        "contract_id": "contract", "contract_version": 2,
        "contract_payload_json": json.dumps({"table": {"table_id": "orders-id", "table_name": "orders", "columns": [{"column_id": "email-id", "column_name": "email"}]}}),
    }])
    row = service.canonical_guardrail_rule_record(
        {
            "guardrail_rule_id": "sensitive-email",
            "contract_id": "contract",
            "contract_version": 2,
            "column_id": "email-id",
            "workspace_id": "dev",
            "guardrail_type": "sensitive_data",
            "rule_id": "sensitive_data",
            "rule_type": treatment,
            "rule_parameters_json": json.dumps({
                "scope": "column", "treatment": treatment, **extra,
            }),
            "action": action,
        },
        config=None,
        active_workspace_id="dev",
    )
    assert (row["contract_id"], row["contract_version"]) == ("contract", 2)
    assert row["column_id"] == "email-id"
    assert row["action"] == "Block"


@pytest.mark.parametrize("parameters", [
    '{"scope":"table","treatment":"tokenize"}',
    '{"scope":"column","treatment":"mask"}',
    '{"scope":"column","treatment":"mask","preserve_start":-1,"preserve_end":0,"mask_character":"*"}',
    '{"scope":"column","treatment":"bucket","bins":[0,0],"labels":["a","b"]}',
    '{"scope":"column","treatment":"bucket","bins":[0,1],"labels":["a"]}',
    '{"scope":"column","treatment":"redact"}',
])
def test_sensitive_data_guardrail_rejects_invalid_scope_or_treatment(monkeypatch, parameters):
    """Malformed or unsupported treatment policies are rejected."""
    monkeypatch.setattr(service, "build_runtime_audit_fields", lambda **_kwargs: {})
    with pytest.raises(ValueError, match="Sensitive Data"):
        service.canonical_guardrail_rule_record(
            {
                "guardrail_rule_id": "sensitive-email", "contract_id": "contract",
                "contract_version": 2, "column_id": "email-id", "workspace_id": "dev",
                "guardrail_type": "sensitive_data", "rule_id": "sensitive_data",
                "rule_type": "tokenize", "rule_parameters_json": parameters, "action": "Block",
            }, config=None, active_workspace_id="dev",
        )


def test_contract_payload_and_freeze_exclude_historical_scheduled_refresh():
    """Assembly and freezing discard obsolete draft fields without changing saved inputs."""
    draft = {
        "contract_id": "contract-orders", "contract_version": 1,
        "table_id": "orders", "workspace_id": "dev", "status": "draft",
        "contract_payload_json": json.dumps({
            "contract": {"contract_id": "contract-orders", "contract_version": 1, "status": "draft"},
            "table": {
                "table_id": "orders",
                "processing": {"load_strategy": "append_all"},
                "processing_source": "catalogue",
            },
            "enrichment": {"table": [], "columns": []},
            "guardrails": [],
        }),
    }
    tables = {
        "METADATA_DATA_CATALOGUE": [{
            "table_id": "orders", "asset_workspace_id": "dev", "asset_type": "TABLE", "columns_json": [],
            "schema_name": "sales", "table_name": "orders", "load_strategy": "append_all",
            "load_strategy_parameters_json": {}, "is_active": True,
        }],
        "enrichment": [],
        "guardrails": [],
    }
    schedule = {
        "status": "configured",
        "schedules": [{
            "enabled": True, "frequency": "daily", "times": ["08:00"],
            "timezone": "Asia/Singapore",
        }],
    }

    original = json.loads(draft["contract_payload_json"])
    original["table"]["scheduled_refresh"] = schedule
    draft["contract_payload_json"] = json.dumps(original)
    tables["METADATA_DATA_CATALOGUE"][0]["scheduled_refresh_json"] = schedule

    payload, _warnings = service.assemble_contract_payload(
        draft=draft, catalogue_rows=tables["METADATA_DATA_CATALOGUE"], enrichment_rows=tables["enrichment"], guardrail_rows=tables["guardrails"], workspace_id="dev",
    )

    assert "processing" not in payload["table"]
    assert "scheduled_refresh" not in payload["table"]
    frozen = service.freeze_contract_record(draft=draft, audit={})
    assert "scheduled_refresh" not in json.loads(frozen["contract_payload_json"])["table"]
    assert json.loads(draft["contract_payload_json"]) == original
    assert tables["METADATA_DATA_CATALOGUE"][0]["scheduled_refresh_json"] == schedule
    with pytest.raises(ValueError, match="draft"):
        service.freeze_contract_record(draft={**draft, "status": "frozen"}, audit={})
    assert json.loads(draft["contract_payload_json"]) == original


def test_column_profile_context_uses_canonical_frequency_fields(monkeypatch):
    """Hydrate top values from the canonical profiled-frequency schema."""
    profiled = [{
        "profile_id": "profile-1", "profile_snapshot_id": "snapshot-1",
        "table_id": "orders", "column_id": "amount", "asset_workspace_id": "dev",
        "data_type": "double", "row_count": 120, "non_null_count": 120,
        "null_count": 0, "null_percent": 0.0, "distinct_count": 3,
        "distinct_percent": 2.5, "mean_value": 109.95, "stddev_value": 3.1,
        "min_value": "106.75", "percentile_25_value": 106.75,
        "median_value": 109.95, "percentile_75_value": 113.15, "max_value": "113.15",
        "_committed_at": "2026-09-25T10:00:00",
    }]
    frequency = [
        {
            "profile_id": "profile-1", "value": "109.95",
            "frequency_count": 50, "frequency_percent": 41.667, "frequency_rank": 1,
        },
        {
            "profile_id": "profile-1", "value": "106.75",
            "frequency_count": 40, "frequency_percent": 33.333, "frequency_rank": 2,
        },
        {
            "profile_id": "profile-1", "value": "113.15",
            "frequency_count": 30, "frequency_percent": 25.0, "frequency_rank": 3,
        },
    ]

    def read(name, **_kwargs):
        return {"METADATA_DATA_PROFILED_FREQUENCY": [
            {**row, "asset_workspace_id": "dev", "table_id": "orders", "column_id": "amount"} for row in frequency
        ], "METADATA_DATA_PROFILED": profiled, "METADATA_PIPELINE_RUN": []}[name]

    monkeypatch.setattr(service, "read_lakehouse_table", read)
    monkeypatch.setattr(service, "metadata_table_physical_schema", lambda *_args: "engineering")

    context = service.get_column_profile_context(
        config=object(), active_workspace_id="dev", spark_session=object(),
        table_id="orders", column_id="amount",
    )

    assert context["kind"] == "profile"
    assert context["profile"]["median_value"] == 109.95
    assert context["values"] == []  # Frequency values are not the shared dataset sample.
    assert context["sample"]["capture_status"] == "unavailable"


def test_table_runtime_context_uses_exact_physical_profile_and_participation(monkeypatch):
    """Use Run evidence for remote historical activity and exclude other physical assets."""
    profiled = [
        {
            "profile_id": "profile-dev", "profile_snapshot_id": "snapshot-dev",
            "table_id": "orders", "column_id": "amount", "asset_workspace_id": "DEV",
            "_notebook_name": "02_pipeline", "_committed_by": "dev@example.com",
            "_committed_at": "2026-09-26T01:00:00", "_activity_id": "dev-profile",
        },
        {
            "profile_id": "profile-prod", "profile_snapshot_id": "snapshot-prod",
            "table_id": "orders", "column_id": "amount", "legacy_workspace_id": "CONFIG",
            "row_count": 120, "null_count": 0, "null_percent": 0.0,
            "distinct_count": 8, "distinct_percent": 6.667,
            "min_value": "29.9", "max_value": "438.6", "example_value": "109.95",
            "_notebook_name": "02_pipeline", "_committed_by": "prod@example.com",
            "_committed_at": "2026-09-26T02:45:00", "_activity_id": "prod-profile",
        },
        {
            "profile_id": "profile-prod-customer", "profile_snapshot_id": "snapshot-prod",
            "table_id": "orders", "column_id": "customer_id", "legacy_workspace_id": "CONFIG",
            "row_count": 120, "null_count": 0, "null_percent": 0.0,
            "distinct_count": 120, "distinct_percent": 100.0,
            "_notebook_name": "02_pipeline", "_committed_by": "prod@example.com",
            "_committed_at": "2026-09-26T02:45:00", "_activity_id": "prod-profile",
        },
    ]
    participation = [
        {
            "lineage_id": "dev-writer-old", "table_id": "orders", "workspace_id": "DEV",
            "pipeline_role": "target", "_notebook_name": "02_pipeline",
            "_committed_at": "2026-09-25T10:00:00", "_activity_id": "1",
        },
        {
            "lineage_id": "dev-writer-new", "table_id": "orders", "workspace_id": "DEV", "_workspace_id": "DEV",
            "pipeline_role": "target", "_notebook_name": "02_pipeline",
            "_committed_at": "2026-09-26T03:00:00", "_activity_id": "2",
        },
        {
            "lineage_id": "prod-writer", "table_id": "orders", "workspace_id": "CONFIG",
            "pipeline_role": "target", "_notebook_name": "02_pipeline",
            "_committed_at": "2026-09-26T02:00:00", "_activity_id": "3",
        },
        {
            "lineage_id": "prod-reader", "table_id": "orders", "workspace_id": "CONFIG",
            "pipeline_role": "source", "_notebook_name": "04_reporting",
            "_committed_at": "2026-09-26T02:30:00", "_activity_id": "4",
        },
    ]

    frequency = [
        {
            "legacy_workspace_id": "CONFIG", "table_id": "orders", "profile_id": "profile-prod", "profile_snapshot_id": "snapshot-prod",
            "value": "109.95", "frequency_count": 50, "frequency_rank": 1,
        },
        {
            "legacy_workspace_id": "CONFIG", "table_id": "orders", "profile_id": "profile-prod-customer", "profile_snapshot_id": "snapshot-prod",
            "value": "C001", "frequency_count": 1, "frequency_rank": 1,
        },
    ]

    def read(name, **_kwargs):
        if name == "METADATA_DATA_PROFILED":
            return profiled
        if name == "METADATA_DATA_PROFILED_FREQUENCY":
            return frequency
        if name == "METADATA_PIPELINE_RUN":
            return [{"profiling": [{"table_id": "orders", "profile_snapshot_id": "snapshot-prod",
                                    "status": "passed", "results_persisted": True,
                                    "physical": {"workspace_id": "PROD"}}]}]
        raise AssertionError(name)

    for row in participation:
        row.update(execution_workspace_id=row["workspace_id"],
                   pipeline_id="reporting" if row["pipeline_role"] == "source" else "pipeline",
                   run_id=row["_activity_id"], operation_status="succeeded", run_status="succeeded",
                   operation_completed_at=row["_committed_at"])
    monkeypatch.setattr(service, "get_asset_pipeline_participation", lambda **kwargs: participation)
    monkeypatch.setattr(service, "read_lakehouse_table", read)
    monkeypatch.setattr(service, "metadata_table_physical_schema", lambda *_args: "engineering")

    context = service.get_asset_runtime_context(
        config=object(), active_workspace_id="PROD", spark_session=object(), table_id="orders"
    )

    assert context["latest_profile"] == {
        "profile_snapshot_id": "snapshot-prod",
        "asset_workspace_id": "PROD",
        "pipeline_name": "02_pipeline",
        "committed_by": "prod@example.com",
        "committed_at": "2026-09-26T02:45:00",
        "activity_id": "prod-profile", "notebook_id": "", "execution_workspace_name": "",
    }
    assert context["column_profiles"] == {
        "amount": {
            "row_count": 120, "null_count": 0, "null_percent": 0.0,
            "distinct_count": 8, "distinct_percent": 6.667,
            "min_value": "29.9", "max_value": "438.6",
            "example_values": [],
        },
        "customer_id": {
            "row_count": 120, "null_count": 0, "null_percent": 0.0,
            "distinct_count": 120, "distinct_percent": 100.0,
            "example_values": [],
        },
    }
    assert context["writer_count"] == 1
    assert context["reader_count"] == 1
    assert len(context["participation"]) == 3
    assert {
        (row["workspace_id"], row["relationship"], row["pipeline_name"], row["last_seen"])
        for row in context["participation"]
    } == {
        ("DEV", "Writer", "02_pipeline", "2026-09-26T03:00:00"),
        ("CONFIG", "Writer", "02_pipeline", "2026-09-26T02:00:00"),
        ("CONFIG", "Reader", "04_reporting", "2026-09-26T02:30:00"),
    }


@pytest.mark.parametrize("guardrail_type", ["schema", "sensitive_data"])
def test_saved_manifest_uses_block_for_mandatory_guardrails(guardrail_type):
    """Inherited Warn rows cannot reintroduce optional mandatory protections on save."""
    draft = {
        "contract_id": "contract", "contract_version": 1, "table_id": "orders",
        "workspace_id": "dev", "status": "draft",
        "contract_payload_json": json.dumps({"table": {"processing": {"load_strategy": "overwrite"}}}),
    }
    rule = {
        "guardrail_rule_id": "rule", "guardrail_version": 1,
        "contract_id": "contract", "contract_version": 1, "workspace_id": "dev",
        "guardrail_type": guardrail_type, "rule_type": "required_columns" if guardrail_type == "schema" else "tokenize",
        "rule_parameters_json": json.dumps({"required_columns": []} if guardrail_type == "schema" else {"scope": "column", "treatment": "tokenize"}),
        "action": "Warn", "is_active": True,
    }
    payload, _warnings = service.assemble_contract_payload(
        draft=draft, workspace_id="dev", catalogue_rows=[{"table_id": "orders", "asset_type": "TABLE", "columns_json": [], "asset_workspace_id": "dev", "is_active": True}], enrichment_rows=[], guardrail_rows=[rule],
    )
    assert payload["guardrails"][0]["action"] == "Block"
    assert rule["action"] == "Warn"


def test_new_freeze_omits_profiling_and_preserves_historical_record():
    """Historical profiling settings do not enter newly frozen governance definitions."""
    policy = {}
    policy['standard'] = {'frequency': 'interval', 'days': 7, 'trigger': 'write'}
    payload = {'contract': {'contract_id': 'c', 'contract_version': 2, 'status': 'draft'},
               'table': {'table_id': 'orders', 'processing': {'load_strategy': 'append_all'}, 'columns': []},
               'enrichment': {'table': [], 'columns': []}, 'guardrails': [], 'profiling': policy}
    draft = {'contract_id': 'c', 'contract_version': 2, 'table_id': 'orders', 'status': 'draft',
             'contract_payload_json': json.dumps(payload)}
    frozen = service.freeze_contract_record(draft=draft, audit={})
    saved = json.loads(frozen['contract_payload_json'])
    assert 'profiling' not in saved and saved['guardrails'] == []
    assert draft['status'] == 'draft' and json.loads(draft['contract_payload_json']) == payload
    with pytest.raises(ValueError, match='Only a draft'):
        service.save_contract_draft(draft=frozen, payload=payload, config={}, active_workspace_id='dev', spark_session=None)
    with pytest.raises(ValueError, match='Only a draft'):
        service.freeze_contract_record(draft=frozen, audit={})
    payload['profiling']['standard']['days'] = 0
    service.validate_contract_definitions(payload)
    assert json.loads(draft['contract_payload_json'])['profiling']['standard']['days'] == 7


def test_runtime_context_bulk_profiles_match_column_reads(monkeypatch):
    """A wide table needs one read per metadata table, including older column snapshots."""
    profiles = [{"profile_id": f"p-{index}", "profile_snapshot_id": f"s-{index}",
                 "table_id": "orders", "asset_workspace_id": "dev", "column_id": f"c-{index}",
                 "_committed_at": "2026-09-26T01:00:00Z", "row_count": 10}
                for index in range(60)]
    profiles.append({**profiles[0], "profile_id": "failed", "status": "failed",
                     "_committed_at": "2026-09-27T01:00:00Z"})
    frequency = [{"profile_id": f"p-{index}", "profile_snapshot_id": f"s-{index}",
                  "table_id": "orders", "asset_workspace_id": "dev", "column_id": f"c-{index}",
                  "value": f"v-{rank}", "frequency_count": 10 - rank,
                  "frequency_rank": rank, "frequency_percent": 10}
                 for index in range(60) for rank in (4, 2, 1, 3)]
    frequency.extend([{**frequency[0], "workspace_id": "other", "value": "foreign"},
                      {**frequency[0], "profile_id": "old", "profile_snapshot_id": "old", "value": "old"}])
    reads = []
    def read(name, **_kwargs):
        reads.append(name)
        return {"METADATA_DATA_PROFILED": profiles,
                "METADATA_DATA_PROFILED_FREQUENCY": frequency,
                "METADATA_PIPELINE_RUN": []}[name]
    monkeypatch.setattr(service, "read_lakehouse_table", read)
    monkeypatch.setattr(service, "metadata_table_physical_schema", lambda *_args: "engineering")
    monkeypatch.setattr(service, "get_asset_pipeline_participation", lambda **kwargs: read("METADATA_PIPELINE_RUN"))
    kwargs = dict(config=object(), active_workspace_id="dev", spark_session=object(), table_id="orders")
    bulk = service.get_asset_runtime_context(**kwargs)["profile_contexts"]
    assert len(reads) == 4
    assert "METADATA_DATA_PROFILED_FREQUENCY" not in reads
    assert len(bulk) == 60
    for column_id, context in bulk.items():
        single = service.get_column_profile_context(column_id=column_id, **kwargs)
        assert context["profile"] == single["profile"]
        assert context["values"] == single["values"] == []
        assert context["sample"]["capture_status"] == single["sample"]["capture_status"] == "unavailable"


def test_historical_source_drift_is_retained_but_not_inherited_or_authorable(monkeypatch):
    """Frozen bytes survive while new freezes omit retired Contract execution policy."""
    historical_rule = {'guardrail_type': 'source_drift', 'rule_parameters': {'partition_column': 'day'},
        'guardrail_rule_id': 'old', 'guardrail_version': 1, 'action': 'Block', 'is_active': True}
    payload = {'contract': {'contract_id': 'c', 'contract_version': 2, 'status': 'draft'},
        'table': {'table_id': 'orders', 'processing': {'load_strategy': 'append_all'}, 'columns': []},
        'enrichment': {'table': [], 'columns': []}, 'guardrails': [historical_rule]}
    original = json.dumps(payload)
    draft = {'contract_id': 'c', 'contract_version': 2, 'table_id': 'orders', 'status': 'draft',
        'contract_payload_json': original}
    service.validate_contract_definitions(payload)
    frozen = service.freeze_contract_record(draft=draft, audit={})
    assert json.loads(frozen['contract_payload_json'])['guardrails'] == []
    assert draft['contract_payload_json'] == original and payload['guardrails'] == [historical_rule]
    monkeypatch.setattr(service, 'build_runtime_audit_fields', lambda **kw: {})
    with pytest.raises(ValueError, match='guardrail_type must be'):
        service.canonical_guardrail_rule_record({'contract_id': 'c', 'contract_version': 2,
            'guardrail_type': 'source_drift'}, config={}, active_workspace_id='dev')


def test_save_confirmation_ignores_timestamp_representation(monkeypatch):
    """A Spark timezone round-trip is not a different contract revision."""
    from datetime import datetime, timezone

    expected = {
        "contract_id": "contract-orders", "contract_version": 1,
        "status": "draft", "contract_payload_json": '{"table":{}}',
        "_activity_id": "activity-123",
        "_committed_at": datetime(2026, 11, 12, 15, 0, tzinfo=timezone.utc),
    }
    persisted = {
        **expected,
        "_committed_at": datetime(2026, 11, 12, 15, 0),
    }
    monkeypatch.setattr(service, "read_lakehouse_table", lambda *_a, **_k: [persisted])
    monkeypatch.setattr(service, "metadata_table_physical_schema", lambda *_a: "governance")
    confirmed = service._confirm_contract_mutation(
        expected, config={}, active_workspace_id="dev",
        spark_session=None, context={}, store="Metadata", schema=None,
    )
    assert confirmed == persisted


@pytest.mark.parametrize("changed", [
    {"contract_payload_json": '{"table":{"changed":true}}'},
    {"_activity_id": "other-author"},
    {"status": "frozen"},
])
def test_save_confirmation_rejects_real_concurrent_changes(monkeypatch, changed):
    """Payload, activity and lifecycle changes remain protected."""
    expected = {
        "contract_id": "contract-orders", "contract_version": 1,
        "status": "draft", "contract_payload_json": '{"table":{}}',
        "_activity_id": "activity-123",
    }
    monkeypatch.setattr(service, "read_lakehouse_table", lambda *_a, **_k: [{**expected, **changed}])
    monkeypatch.setattr(service, "metadata_table_physical_schema", lambda *_a: "governance")
    with pytest.raises(RuntimeError, match="changed in another session"):
        service._confirm_contract_mutation(
            expected, config={}, active_workspace_id="dev",
            spark_session=None, context={}, store="Metadata", schema=None,
        )
