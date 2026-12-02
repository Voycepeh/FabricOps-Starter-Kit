"""Focused contracts for FabricOps metadata schemas."""

from __future__ import annotations

import pytest

from fabricops_kit.config.metadata_schemas import (
    CANONICAL_METADATA_TABLES,
    GOVERNANCE_METADATA_TABLES,
    ENGINEERING_METADATA_TABLES,
    audit_schema_fields,
    metadata_table_owner,
    metadata_table_physical_schema,
    metadata_table_schema_registry,
)

pytestmark = pytest.mark.unit


def test_canonical_tables_have_one_authoritative_writer_class():
    """Every canonical table belongs to exactly one ownership class."""
    expected_owners = {
        "METADATA_SENSITIVITY_FEEDBACK": "governance",
        "METADATA_DATA_STEWARD": "governance",
        "METADATA_DATA_AGREEMENT": "governance",
        "METADATA_DATA_OWNERSHIP": "governance",
        "METADATA_DATA_CONTRACT": "governance",
        "METADATA_DATA_CONTRACT_ACTIVATION": "governance",
        "METADATA_DATA_CATALOGUE": "engineering",
        "METADATA_DATA_SAMPLE": "engineering",
        "METADATA_DATA_PROFILED": "engineering",
        "METADATA_DATA_PROFILED_FREQUENCY": "engineering",
        "METADATA_DATA_ACCESS": "engineering",
        "METADATA_DATA_LINEAGE": "engineering",
        "METADATA_GUARDRAIL_RESULTS": "engineering",
        "METADATA_PIPELINE_RUN": "engineering",
        "METADATA_PIPELINE_REGISTRY": "engineering",
        "METADATA_PIPELINE_ACTIVATION": "governance",
    }
    assert set(GOVERNANCE_METADATA_TABLES).isdisjoint(ENGINEERING_METADATA_TABLES)
    assert set(GOVERNANCE_METADATA_TABLES) | set(ENGINEERING_METADATA_TABLES) == set(CANONICAL_METADATA_TABLES)
    assert {table: metadata_table_owner(table) for table in CANONICAL_METADATA_TABLES} == expected_owners


def test_physical_schema_resolution_uses_framework_ownership_config():
    """Callers resolve schemas by canonical table name rather than literals."""
    class Config:
        governance_metadata_schema = "approved"
        engineering_metadata_schema = "observed"

    assert metadata_table_physical_schema(Config(), "METADATA_DATA_CONTRACT") == "approved"
    assert metadata_table_physical_schema(Config(), "METADATA_PIPELINE_RUN") == "observed"


def test_data_contract_uses_versioned_table_or_file_schema():
    """Contract rows freeze a table or a file identity without artificial Table IDs."""
    registry = metadata_table_schema_registry()
    audit_names = [name for name, _kind, _nullable in audit_schema_fields()]
    schema = registry["METADATA_DATA_CONTRACT"]

    assert "METADATA_DATA_CONTRACT_SNAPSHOT" not in CANONICAL_METADATA_TABLES
    assert schema.fieldNames() == [
        "contract_id", "contract_version",
        "table_id", "asset_type", "table_name", "asset_workspace_id", "contract_payload_json", "status", *audit_names,
    ]
    assert "participants_json" in metadata_table_schema_registry()["METADATA_DATA_AGREEMENT"].fieldNames()
    assert "ownership_json" in metadata_table_schema_registry()["METADATA_DATA_AGREEMENT"].fieldNames()
    assert {"metadata_table_key", "schema_fingerprint", "approved_usage_json"}.isdisjoint(schema.fieldNames())
    assert [(field.name, type(field.dataType).__name__, field.nullable) for field in schema.fields[:8]] == [
        ("contract_id", "StringType", False), ("contract_version", "IntegerType", False),
        ("table_id", "StringType", True), ("asset_type", "StringType", True), ("table_name", "StringType", True),
        ("asset_workspace_id", "StringType", False),
        ("contract_payload_json", "StringType", True),
        ("status", "StringType", False),
    ]


def test_stage2_catalogue_schema_uses_environment_aware_asset_ids():
    """Catalogue owns the physical table/column identity for one workspace_id."""
    fields = metadata_table_schema_registry()["METADATA_DATA_CATALOGUE"].fieldNames()
    assert fields == [
        "asset_type", "item_id", "relative_path", "file_format",
        "first_observed_at", "last_observed_at",
        "table_id",
        "asset_workspace_id",
        "asset_workspace_name",
        "columns_json",
        "store_type",
        "layer",
        "schema_name",
        "table_name",
        "load_strategy",
        "load_strategy_parameters_json",
        "writer_workspace_id",
        "writer_notebook_id",
        "writer_notebook_name",
        "scheduled_refresh_json",
        "profile_key_candidates_json",
        "first_profiled_at",
        "last_profiled_at",
        "is_active",
        *[name for name, _kind, _nullable in audit_schema_fields()],
    ]
    assert {"metadata_id", "metadata_key", "metadata_table_key", "metadata_column_key"}.isdisjoint(fields)


def test_stage2_profile_schema_is_normalized():
    """Profile stores snapshot metrics and asset IDs without a duplicate event timestamp."""
    fields = metadata_table_schema_registry()["METADATA_DATA_PROFILED"].fieldNames()
    assert fields[:24] == [
        "asset_type", "run_id", "pipeline_role",
        "profile_id",
        "profile_snapshot_id",
        "table_id",
        "column_id",
        "asset_workspace_id",
        "data_type",
        "table_name",
        "column_name",
        "row_count",
        "non_null_count",
        "null_count",
        "null_percent",
        "distinct_count",
        "distinct_percent",
        "mean_value",
        "stddev_value",
        "min_value",
        "percentile_25_value",
        "median_value",
        "percentile_75_value",
        "max_value",
    ]
    assert {
        "profiled_at",
        "metadata_table_key",
        "metadata_column_key",
        "store_type",
        "layer",
        "schema_name",
        "schema_fingerprint",
    }.isdisjoint(fields)
    assert "_committed_at" in fields


def test_profiled_frequency_schema_is_flattened_detail_for_profile():
    """Frequency stores flattened distribution rows linked through profile_id."""
    registry = metadata_table_schema_registry()
    profiled_index = CANONICAL_METADATA_TABLES.index("METADATA_DATA_PROFILED")
    assert CANONICAL_METADATA_TABLES[profiled_index + 1] == "METADATA_DATA_PROFILED_FREQUENCY"
    assert "frequency_json" not in registry["METADATA_DATA_PROFILED"].fieldNames()
    fields = registry["METADATA_DATA_PROFILED_FREQUENCY"].fieldNames()
    assert fields == [
        "asset_type", "run_id", "pipeline_role",
        "frequency_id",
        "profile_id",
        "profile_snapshot_id",
        "table_id",
        "column_id",
        "table_name",
        "column_name",
        "data_type",
        "asset_workspace_id",
        "value",
        "frequency_count",
        "frequency_percent",
        "frequency_rank",
        "profiled_row_count",
        "profiled_non_null_count",
        "profile_scope",
        "profiling_max_rows",
        *[name for name, _kind, _nullable in audit_schema_fields()],
    ]
    assert {"metadata_column_key", "profiled_at"}.isdisjoint(fields)


def test_participation_is_nested_in_run_operations():
    """Participation has a Run ID through its existing operation records."""
    registry = metadata_table_schema_registry()
    assert "METADATA_DATA_LINEAGE" in registry
    assert {"run_id", "operations"} <= set(registry["METADATA_PIPELINE_RUN"].fieldNames())


def test_stage2_source_observation_schema_is_guardrail_independent():
    """Persist reusable source evidence with the standard commit timestamp only."""
    from fabricops_kit.pipeline.shared import processing_state_schema

    fields = processing_state_schema().fieldNames()
    assert fields == [
        "record_id",
        "record_type",
        "status",
        "observation_id",
        "run_id",
        "pipeline_id",
        "source_table_id",
        "source_table_name",
        "target_table_id",
        "target_table_name",
        "workspace_id",
        "observed_at",
        "accepted_at",
        "partition_column",
        "change_column",
        "watermark_type",
        "partition_value",
        "row_count",
        "min_change_value",
        "max_change_value",
        "content_fingerprint",
        "is_present",
        "publication_id",
        "publication_batch_id",
        "publication_activity_id",
        "publication_at",
        "publication_input_rows",
        "publication_strategy",
        "snapshot_payload_json",
        *[name for name, _kind, _nullable in audit_schema_fields()],
    ]
    assert {"metadata_table_key", "guardrail_rule_version_id", "publication_payload_json", "observation_status"}.isdisjoint(fields)


def test_source_consumption_is_not_a_separate_metadata_table():
    """Source Observation owns both observed and committed states."""
    assert "METADATA_SOURCE_CONSUMPTION" not in metadata_table_schema_registry()






def test_stage3_data_access_schema_records_observed_sql_permissions():
    """Data Access stores one observed SQL permission for a registered table snapshot."""
    schema = metadata_table_schema_registry()["METADATA_DATA_ACCESS"]
    fields = schema.fieldNames()
    assert fields == [
        "access_id",
        "user_principal",
        "table_id",
        "table_name",
        "asset_workspace_id",
        "asset_type",
        "access_level",
        "access_value",
        "access_state",
        "access_snapshot_id",
        "user_type",
        "role_name",
        "permission_source",
        "database_name",
        "schema_name",
        "object_name",
        "object_type",
        "principal_object_id",
        "access_verification_status",
        "permission_details_json",
        *[name for name, _kind, _nullable in audit_schema_fields()],
    ]
    field_by_name = {field.name: field for field in schema.fields}
    assert all(
        not field_by_name[name].nullable
        for name in {
            "access_id",
            "user_principal",
            "table_id",
            "access_level",
            "access_value",
            "access_state",
            "access_snapshot_id",
            "user_type",
            "permission_source",
            "database_name",
        }
    )
    assert all(field_by_name[name].nullable for name in {"asset_type", "role_name", "schema_name", "object_name", "object_type"})
    assert {
        "access_purpose",
        "approval_status",
        "access_scope",
        "metadata_table_key",
        "metadata_column_key",
        "granted_date",
        "expires_at",
        "approved_by",
        "approved_at",
        "notes",
    }.isdisjoint(fields)


def test_definition_tables_are_retired_but_results_remain():
    """Setup owns contract payloads and execution results, with no side definitions."""
    registry = metadata_table_schema_registry()
    for table in ("METADATA_ENRICHMENT", "METADATA_GUARDRAIL"):
        assert table not in registry
        assert table not in CANONICAL_METADATA_TABLES
        with pytest.raises(ValueError, match="Unknown canonical"):
            metadata_table_owner(table)
    results = registry["METADATA_GUARDRAIL_RESULTS"].fieldNames()
    assert results[:3] == ["guardrail_result_id", "guardrail_rule_id", "guardrail_version"]
    assert {"contract_id", "contract_version", "result_payload_json"} <= set(results)


def test_incompatible_processing_state_is_rejected_without_changing_progress():
    """Reject the legacy Preview layout at the Processing State boundary."""
    from pyspark.sql.types import StructType, StructField, StringType

    from fabricops_kit.pipeline.shared import processing_state_schema, validate_processing_state_schema

    legacy = StructType([StructField("observation_id", StringType()), StructField("observation_status", StringType())])
    with pytest.raises(RuntimeError, match="Incompatible.*Existing checkpoints"):
        validate_processing_state_schema(legacy)
    validate_processing_state_schema(processing_state_schema())


def test_incompatible_metadata_schema_reports_missing_and_unexpected_fields():
    """Report missing and unexpected fields while preserving incompatible metadata."""
    from importlib import import_module
    from pyspark.sql.types import StructField, StructType, StringType
    import pytest

    setup = import_module("fabricops_kit.config.setup_metadata_tables")
    registry = metadata_table_schema_registry()
    table = "METADATA_DATA_CONTRACT_ACTIVATION"
    expected = registry[table]
    existing = StructType([
        *expected.fields[1:],
        StructField("outdated_column", StringType()),
    ])
    with pytest.raises(ValueError) as error:
        setup._validate_existing_metadata_schema(table, existing, expected)
    message = str(error.value)
    assert f"Missing columns: {expected.fields[0].name}" in message
    assert "Unexpected columns: outdated_column" in message
    assert "preserved" in message


def test_incompatible_metadata_schema_reports_wrong_column_types():
    """Identify canonical type mismatches in incompatible metadata schemas."""
    from importlib import import_module
    from pyspark.sql.types import StructField, StructType, StringType, IntegerType
    import pytest

    setup = import_module("fabricops_kit.config.setup_metadata_tables")
    expected = metadata_table_schema_registry()["METADATA_DATA_CONTRACT_ACTIVATION"]
    existing = StructType([
        StructField(field.name, IntegerType() if field.name == "asset_workspace_id" else field.dataType)
        for field in expected.fields
    ])
    with pytest.raises(ValueError, match="asset_workspace_id: expected string, found integer"):
        setup._validate_existing_metadata_schema("METADATA_DATA_CONTRACT_ACTIVATION", existing, expected)


def test_processing_state_table_has_no_legacy_alias():
    """Neither legacy name is a canonical table."""
    registry = metadata_table_schema_registry()
    assert "METADATA_PROCESSING_STATE" not in registry
    assert "METADATA_SOURCE_OBSERVATION" not in registry


def test_pipeline_registry_has_no_profiling_coordination_collection():
    """The unreleased profiling claim collection is not part of Registry state."""
    registry = metadata_table_schema_registry()["METADATA_PIPELINE_REGISTRY"]
    assert "profiling_claims" not in registry.fieldNames()


def test_incompatible_run_schema_is_rejected_without_changing_history():
    """Unsupported Run facts cannot be invented by additive schema evolution."""
    import importlib
    import pytest
    from pyspark.sql.types import StructType, StructField, StringType
    setup = importlib.import_module('fabricops_kit.config.setup_metadata_tables')
    schema = metadata_table_schema_registry()['METADATA_PIPELINE_RUN']
    legacy = StructType([StructField('run_id', StringType()), StructField('operation_summary_json', StringType())])
    for allow_missing in (True, False):
        with pytest.raises(ValueError, match='Existing data has been preserved'):
            setup._validate_existing_metadata_schema('METADATA_PIPELINE_RUN', legacy, schema, allow_missing=allow_missing)
    assert setup._validate_existing_metadata_schema('METADATA_PIPELINE_RUN', schema, schema) == []


def test_nested_pipeline_run_schema_documentation_matches_without_pyspark():
    """Nested type descriptions stay deterministic in docs-only workspaces."""
    import builtins
    from pathlib import Path
    from fabricops_kit.config.metadata_schemas import metadata_table_schema_rows
    expected = {name: metadata_table_schema_rows(schema) for name, schema in metadata_table_schema_registry().items()}
    real_import = builtins.__import__
    def without_spark(name, *args, **kwargs):
        if name.startswith('pyspark'):
            raise ImportError('docs-only workspace_id')
        return real_import(name, *args, **kwargs)
    namespace = {'__builtins__': {**vars(builtins), '__import__': without_spark}}
    source = Path('src/fabricops_kit/config/metadata_schemas.py').read_text()
    exec(compile(source, 'metadata_schemas_without_spark.py', 'exec'), namespace)
    actual = {name: namespace['metadata_table_schema_rows'](schema)
              for name, schema in namespace['metadata_table_schema_registry']().items()}
    assert actual == expected


@pytest.mark.parametrize('table', ['METADATA_PIPELINE_REGISTRY', 'METADATA_PIPELINE_RUN'])
def test_incomplete_pipeline_identity_schema_is_rejected(table):
    """Incomplete required identity fields are unsafe to infer for existing pipeline metadata."""
    from importlib import import_module
    setup = import_module('fabricops_kit.config.setup_metadata_tables')
    expected = metadata_table_schema_registry()[table]
    for existing in (expected.__class__([]), expected.__class__(expected.fields[:-1])):
        with pytest.raises(ValueError, match='Existing data has been preserved'):
            setup._validate_existing_metadata_schema(table, existing, expected, allow_missing=True)


def test_explicit_column_retirements_exclude_live_audit_and_run_contracts():
    """Every removal has an explicit policy and cannot remove canonical Run content."""
    from fabricops_kit.config.metadata_schemas import RETIRED_METADATA_COLUMNS, AUDIT_SCHEMA_FIELDS
    registry = metadata_table_schema_registry()
    assert set(RETIRED_METADATA_COLUMNS) == set(registry)
    assert RETIRED_METADATA_COLUMNS['METADATA_PIPELINE_RUN'] == {'approval_id': None, 'activation_revision': None}
    audit = {name for name, _kind, _nullable in AUDIT_SCHEMA_FIELDS}
    for table, policies in RETIRED_METADATA_COLUMNS.items():
        canonical = set(registry[table].fieldNames())
        assert not (set(policies) & canonical)
        assert audit <= canonical
        for replacement in policies.values():
            assert replacement is None or replacement in canonical


@pytest.mark.parametrize('table,column', [
    ('METADATA_DATA_PROFILED', '_committed_at'),
    ('METADATA_PIPELINE_RUN', 'status'),
])
def test_setup_rejects_unsafe_retirement_declarations(monkeypatch, table, column):
    """A mistaken declaration cannot retire canonical fields or Run hash inputs."""
    import importlib
    from types import SimpleNamespace
    setup = importlib.import_module('fabricops_kit.config.setup_metadata_tables')
    schema = metadata_table_schema_registry()[table]
    monkeypatch.setitem(setup.RETIRED_METADATA_COLUMNS, table, {column: None})
    with pytest.raises(ValueError, match='Unsafe column retirement declaration'):
        setup._upgrade_metadata_table(spark=None, table=SimpleNamespace(schema=schema),
            table_name=table, expected_schema=schema, metadata_schema='engineering', context={})


def test_migration_declarations_start_at_frozen_050():
    """Retirements and workspace renames must name columns actually shipped in v0.5.0."""
    from tests.helpers import metadata_schema_050
    from fabricops_kit.config.metadata_schemas import RETIRED_METADATA_COLUMNS, PHYSICAL_WORKSPACE_COLUMNS, LEGACY_WORKSPACE_TABLES

    for table, columns in RETIRED_METADATA_COLUMNS.items():
        if not columns:  # New tables have no release-to-release retirement declarations.
            continue
        if table == "METADATA_SENSITIVITY_FEEDBACK":
            assert columns == {"domain": "review_json"}  # Explicit removal of the unreleased domain field.
            continue
        assert set(columns) <= set(metadata_schema_050(table).fieldNames())
    for table, aliases in PHYSICAL_WORKSPACE_COLUMNS.items():
        assert set(aliases) <= set(metadata_schema_050(table).fieldNames())
    for table in LEGACY_WORKSPACE_TABLES:
        assert 'workspace_id' in metadata_schema_050(table).fieldNames()
    from importlib import import_module
    setup = import_module('fabricops_kit.config.setup_metadata_tables')
    assert setup._LEGACY_CATALOGUE_FIELDS <= set(metadata_schema_050('METADATA_DATA_CATALOGUE').fieldNames())


def test_setup_does_not_upgrade_pre_050_run_provenance_layout():
    """v0.5.0 already shipped provenance fields; missing ones are not an additive upgrade."""
    import importlib
    from tests.helpers import metadata_schema_050
    setup = importlib.import_module('fabricops_kit.config.setup_metadata_tables')
    released = metadata_schema_050('METADATA_PIPELINE_RUN')
    partial = released.__class__([field for field in released if field.name != 'promotion_id'])
    with pytest.raises(ValueError, match='Incompatible METADATA_PIPELINE_RUN'):
        setup._validate_existing_metadata_schema('METADATA_PIPELINE_RUN', partial,
            metadata_table_schema_registry()['METADATA_PIPELINE_RUN'], allow_missing=True)


@pytest.mark.parametrize('table', [
    'METADATA_DATA_PROFILED', 'METADATA_DATA_PROFILED_FREQUENCY',
    'METADATA_DATA_ACCESS', 'METADATA_GUARDRAIL_RESULTS',
])
def test_fresh_asset_schemas_exclude_historical_workspace_extensions(table):
    """Fresh tables retain physical asset and audit scope without legacy placeholders."""
    fields = metadata_table_schema_registry()[table].fieldNames()
    assert 'legacy_workspace_id' not in fields
    assert {'asset_workspace_id', '_workspace_id'} <= set(fields)
