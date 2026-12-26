# `setup_environment_config`

<p class="reference-catalogue-item-meta reference-catalogue-item-badges reference-lifecycle-badges">
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-live reference-lifecycle-chip-prominent">Live</span>
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-live reference-lifecycle-chip-prominent">Live since 0.5.4</span>
</p>

> This function is part of the supported FabricOps public contract. Changes to its signature, behaviour, public export, or Live-critical dependencies require Live-contract review.

Validate and serve deployment settings declared in 00_env_config.

<p class="reference-catalogue-item-meta reference-catalogue-item-badges">
<span class="reference-chip">00_env_config</span>
</p>

## Usage notes

Call from 00_env_config after declaring deployment settings.


## Example usage

Example usage not documented yet.

<details class="reference-signature-details" markdown="1">
<summary>Signature</summary>

## Signature

<div class="reference-api-definition" markdown="1">

```python
def setup_environment_config(
    *,
    governance_workspace_id: str,
    governance_metadata_lakehouse_id: str,
    governance_metadata_lakehouse_name: str,
    stores: Mapping[str, Mapping[str, Any]],
    caller_workspace_id: str='',
    audit_timezone: str=DEFAULT_AUDIT_TIMEZONE,
    initialize_metadata: bool=True,
) -> FrameworkConfig:
```

</div>

</details>

## Parameters

Required describes the Python signature. An optional parameter may still be needed for the selected mode or identity form; see its description. `—` means no signature default.

<div class="reference-input-table" markdown="1">

| Parameter | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `governance_workspace_id` | `str` | Yes | `—` | Physical workspace containing the central Metadata Lakehouse. |
| `governance_metadata_lakehouse_id` | `str` | Yes | `—` | Item ID of the central Metadata Lakehouse. |
| `governance_metadata_lakehouse_name` | `str` | Yes | `—` | Physical name of the central Metadata Lakehouse. |
| `stores` | `Mapping[str, Mapping[str, Any]]` | Yes | `—` | Store aliases mapped to physical Lakehouse or Warehouse settings. |
| `caller_workspace_id` | `str` | No | `''` | Fabric notebook parameter supplied by setup_notebook. |
| `audit_timezone` | `str` | No | `DEFAULT_AUDIT_TIMEZONE` | IANA timezone used for audit timestamps. |
| `initialize_metadata` | `bool` | No | `True` | Initialize Metadata tables on direct execution when enabled. |

</div>

## Returns

FrameworkConfig
    The compiled configuration for a direct run.

## Raises / Errors

ValueError for missing store IDs, unfilled placeholders, or a missing caller workspace ID.

## Behavior and scope

<div class="reference-docstring-intro" markdown="1">

Each Engineering business store requires its physical workspace ID and
item ID, plus its physical name and kind. Fabric supplies the caller
workspace ID. The Governance workspace resolves only its Metadata store.

When setup_notebook calls this notebook, return the configuration through
Fabric's notebook exit payload for the caller workspace. A direct run can
initialize Metadata tables and returns its configuration to the notebook.

</div>

## See also

No related guides documented.

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/config/setup_environment_config.py:18`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/config/setup_environment_config.py#L18-L102">View on GitHub</a>
</div>


<details class="reference-implementation-details" markdown="1">
<summary>Maintainer architecture details</summary>

## Contract impact

| Property | Value |
| --- | --- |
| Lifecycle | <span class="reference-chip reference-lifecycle-chip reference-lifecycle-live">Live</span> |
| Live since | 0.5.4 |
| Discontinued in | — |
| Contract classification | Live public function |
| Contract risk | Live |
| Live-critical dependencies | 72 |

### Release history

| Status | Version |
| --- | --- |
| Live | 0.5.4 |
| Live | 0.5.5 |

### Live-critical dependencies

<ul class="reference-compact-list">
<li><code>fabricops_kit.access_scanner.shared.fabric_access_token</code></li>
<li><code>fabricops_kit.access_scanner.shared.request_fabric_json</code></li>
<li><code>fabricops_kit.config.metadata_schemas._canonical_profiling_workspaces</code></li>
<li><code>fabricops_kit.config.metadata_schemas._decoder_fields</code></li>
<li><code>fabricops_kit.config.metadata_schemas.audit_schema_fields</code></li>
<li><code>fabricops_kit.config.metadata_schemas.build_metadata_schema</code></li>
<li><code>fabricops_kit.config.metadata_schemas.decode_metadata_row</code></li>
<li><code>fabricops_kit.config.metadata_schemas.encode_metadata_row</code></li>
<li><code>fabricops_kit.config.metadata_schemas.has_retained_asset_workspaces</code></li>
<li><code>fabricops_kit.config.metadata_schemas.metadata_json_schema</code></li>
<li><code>fabricops_kit.config.metadata_schemas.metadata_schema_type_name</code></li>
<li><code>fabricops_kit.config.metadata_schemas.metadata_table_field_names</code></li>
<li><code>fabricops_kit.config.metadata_schemas.metadata_table_owner</code></li>
<li><code>fabricops_kit.config.metadata_schemas.metadata_table_physical_schema</code></li>
<li><code>fabricops_kit.config.metadata_schemas.metadata_table_schema_registry</code></li>
<li><code>fabricops_kit.config.metadata_schemas.migrate_agreement_participants</code></li>
<li><code>fabricops_kit.config.metadata_schemas.migrate_asset_references</code></li>
<li><code>fabricops_kit.config.metadata_schemas.operation_physical_binding</code></li>
<li><code>fabricops_kit.config.metadata_schemas.parse_metadata_json</code></li>
<li><code>fabricops_kit.config.metadata_schemas.validate_metadata_value</code></li>
<li><code>fabricops_kit.config.setup_environment_config._required_value</code></li>
<li><code>fabricops_kit.config.setup_metadata_tables._active_steward_presence</code></li>
<li><code>fabricops_kit.config.setup_metadata_tables._add_missing_metadata_columns</code></li>
<li><code>fabricops_kit.config.setup_metadata_tables._archive_retired_domain</code></li>
<li><code>fabricops_kit.config.setup_metadata_tables._enforce_metadata_primary_key</code></li>
<li><code>fabricops_kit.config.setup_metadata_tables._historical_table_warnings</code></li>
<li><code>fabricops_kit.config.setup_metadata_tables._migrate_catalogue_rows</code></li>
<li><code>fabricops_kit.config.setup_metadata_tables._print_setup_summary</code></li>
<li><code>fabricops_kit.config.setup_metadata_tables._result</code></li>
<li><code>fabricops_kit.config.setup_metadata_tables._retired_preview_warnings</code></li>
<li><code>fabricops_kit.config.setup_metadata_tables._retired_table_is_missing</code></li>
<li><code>fabricops_kit.config.setup_metadata_tables._schema_fields_by_name</code></li>
<li><code>fabricops_kit.config.setup_metadata_tables._setup_processing_state</code></li>
<li><code>fabricops_kit.config.setup_metadata_tables._table_column_names</code></li>
<li><code>fabricops_kit.config.setup_metadata_tables._upgrade_metadata_table</code></li>
<li><code>fabricops_kit.config.setup_metadata_tables._validate_existing_metadata_schema</code></li>
<li><code>fabricops_kit.config.shared._get_fabric_runtime_context</code></li>
<li><code>fabricops_kit.config.shared._get_fabric_runtime_metadata</code></li>
<li><code>fabricops_kit.config.shared._normalize_path_config</code></li>
<li><code>fabricops_kit.config.shared._validate_audit_timezone</code></li>
<li><code>fabricops_kit.config.shared.build_table_id</code></li>
<li><code>fabricops_kit.config.shared.get_default_fabric_context</code></li>
<li><code>fabricops_kit.config.shared.get_store</code></li>
<li><code>fabricops_kit.config.shared.is_table_not_found_error</code></li>
<li><code>fabricops_kit.config.shared.resolve_asset_workspace_name</code></li>
<li><code>fabricops_kit.config.shared.resolve_fabric_context</code></li>
<li><code>fabricops_kit.config.shared.stable_metadata_id</code></li>
<li><code>fabricops_kit.config.shared.validate_framework_config</code></li>
<li><code>fabricops_kit.data_contract.shared.file_source_identity</code></li>
<li><code>fabricops_kit.data_contract.shared.validate_contract_source</code></li>
<li><code>fabricops_kit.io.shared._join_lakehouse_area_path</code></li>
<li><code>fabricops_kit.io.shared._normalize_schema_name</code></li>
<li><code>fabricops_kit.io.shared._normalize_table_name</code></li>
<li><code>fabricops_kit.io.shared._resolve_lakehouse_schema</code></li>
<li><code>fabricops_kit.io.shared._resolve_lakehouse_table_path</code></li>
<li><code>fabricops_kit.io.shared._validate_lakehouse_store</code></li>
<li><code>fabricops_kit.io.shared._validate_warehouse_store</code></li>
<li><code>fabricops_kit.io.shared.get_spark_session</code></li>
<li><code>fabricops_kit.io.shared.read_delta_path</code></li>
<li><code>fabricops_kit.io.shared.resolve_configured_lakehouse_table</code></li>
<li><code>fabricops_kit.io.shared.resolve_lakehouse_table_location</code></li>
<li><code>fabricops_kit.io.shared.resolve_store</code></li>
<li><code>fabricops_kit.io.shared.retry_delta_metadata</code></li>
<li><code>fabricops_kit.io.shared.validate_metadata_primary_key</code></li>
<li><code>fabricops_kit.io.shared.write_delta_path</code></li>
<li><code>fabricops_kit.pipeline.shared.file_binding_source</code></li>
<li><code>fabricops_kit.pipeline.shared.participant_id</code></li>
<li><code>fabricops_kit.pipeline.shared.processing_state_path</code></li>
<li><code>fabricops_kit.pipeline.shared.processing_state_schema</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_pipeline_run</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_processing_state_isolation</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_processing_state_schema</code></li>
</ul>


</details>
