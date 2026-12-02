# `widget_data_steward`

<p class="reference-catalogue-item-meta reference-catalogue-item-badges reference-lifecycle-badges">
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-live reference-lifecycle-chip-prominent">Live</span>
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-live reference-lifecycle-chip-prominent">Live since 0.2.0</span>
</p>

> This function is part of the supported FabricOps public contract. Changes to its signature, behaviour, public export, or Live-critical dependencies require Live-contract review.

Maintain stewardship teams with one Data Steward (Lead) and Members.

<p class="reference-catalogue-item-meta reference-catalogue-item-badges">
<span class="reference-chip">01_governance</span>
</p>

## Usage notes

Use in 01_governance to register a Lead-led team before assigning sources or preparing a data agreement.


## Example usage

<div class="reference-example-usage" markdown="1">

```python
state = widget_data_steward()
```

</div>

<details class="reference-signature-details" markdown="1">
<summary>Signature</summary>

## Signature

<div class="reference-api-definition" markdown="1">

```python
def widget_data_steward(*, context: dict[str, Any] | None=None) -> dict[str, Any]
```

</div>

</details>

## Parameters

Required describes the Python signature. An optional parameter may still be needed for the selected mode or identity form; see its description. `—` means no signature default.

<div class="reference-input-table" markdown="1">

| Parameter | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `context` | `dict[str, Any] \| None` | No | `None` | Fabric context, defaulting to the active notebook configuration. |

</div>

## Returns

dict[str, Any]
    Root, team/Lead controls, member rows and save/discard actions.

### Return interpretation

The widget itself is the user interface; saved steward values are available to downstream agreement workflows only after the user completes the widget action.

## Raises / Errors

RuntimeError
    If no active Spark session exists or metadata cannot be persisted.
ValueError
    If a team or identity is incomplete, duplicated or stale. Callbacks show
    validation failures in the form without changing stored data.
PermissionError
    If the signed-in user cannot maintain this team. Members cannot grant delegation or replace the Lead.

### Common failure causes

- ipywidgets is not available in the runtime.
- Required steward fields are left blank.
- Widget state is cleared by rerunning cells out of order.
- Metadata routing is unavailable when the widget tries to persist records.

## Behavior and scope

<div class="reference-docstring-intro" markdown="1">

Members prepare Contracts and reviews. The Data Steward (Lead) gives final
approval. Members act as Data Managers and may receive delegated access/sharing approval. The current Lead or
Governance administrators maintain the team roster and delegation. Existing
steward IDs retain all table links; historical individual records need an
explicit Lead identity before new approvals. Settings remain collapsed.

</div>

## See also

- [Templates](https://github.com/Voycepeh/FabricOps-Starter-Kit/tree/main/templates/notebooks)

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/widgets/widget_data_steward.py:22`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/widgets/widget_data_steward.py#L22-L219">View on GitHub</a>
</div>


<details class="reference-implementation-details" markdown="1">
<summary>Maintainer architecture details</summary>

## Contract impact

| Property | Value |
| --- | --- |
| Lifecycle | <span class="reference-chip reference-lifecycle-chip reference-lifecycle-live">Live</span> |
| Live since | 0.2.0 |
| Discontinued in | — |
| Contract classification | Live public function |
| Contract risk | Live |
| Live-critical dependencies | 119 |

### Release history

| Status | Version |
| --- | --- |
| Live | 0.5.0 |
| Live | 0.5.1 |

### Live-critical dependencies

<ul class="reference-compact-list">
<li><code>fabricops_kit.activated_pipeline.shared.activation_operations</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.manifest_digest</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.metadata_path</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.mutate_metadata</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.normalized_destination</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.replace_metadata_transaction</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.validate_activations</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.validate_registry</code></li>
<li><code>fabricops_kit.config.audit._audit_timestamp_value</code></li>
<li><code>fabricops_kit.config.audit._context_get</code></li>
<li><code>fabricops_kit.config.audit._require_audit_values</code></li>
<li><code>fabricops_kit.config.audit._valid_audit_value</code></li>
<li><code>fabricops_kit.config.audit.build_runtime_audit_fields</code></li>
<li><code>fabricops_kit.config.metadata_schemas._canonical_profiling_workspaces</code></li>
<li><code>fabricops_kit.config.metadata_schemas._coerce_metadata_field</code></li>
<li><code>fabricops_kit.config.metadata_schemas._coerce_metadata_value</code></li>
<li><code>fabricops_kit.config.metadata_schemas.audit_schema_fields</code></li>
<li><code>fabricops_kit.config.metadata_schemas.build_metadata_schema</code></li>
<li><code>fabricops_kit.config.metadata_schemas.coerce_metadata_row_types</code></li>
<li><code>fabricops_kit.config.metadata_schemas.coerce_schema_row_types</code></li>
<li><code>fabricops_kit.config.metadata_schemas.decode_metadata_row</code></li>
<li><code>fabricops_kit.config.metadata_schemas.has_retained_asset_workspaces</code></li>
<li><code>fabricops_kit.config.metadata_schemas.metadata_json_schema</code></li>
<li><code>fabricops_kit.config.metadata_schemas.metadata_schema_type_name</code></li>
<li><code>fabricops_kit.config.metadata_schemas.metadata_table_owner</code></li>
<li><code>fabricops_kit.config.metadata_schemas.metadata_table_physical_schema</code></li>
<li><code>fabricops_kit.config.metadata_schemas.metadata_table_schema_registry</code></li>
<li><code>fabricops_kit.config.metadata_schemas.migrate_asset_references</code></li>
<li><code>fabricops_kit.config.metadata_schemas.operation_physical_binding</code></li>
<li><code>fabricops_kit.config.metadata_schemas.parse_metadata_json</code></li>
<li><code>fabricops_kit.config.metadata_schemas.validate_metadata_value</code></li>
<li><code>fabricops_kit.config.shared._current_governance_settings</code></li>
<li><code>fabricops_kit.config.shared._get_fabric_runtime_context</code></li>
<li><code>fabricops_kit.config.shared._get_fabric_runtime_metadata</code></li>
<li><code>fabricops_kit.config.shared._governance_settings_path</code></li>
<li><code>fabricops_kit.config.shared._normalize_path_config</code></li>
<li><code>fabricops_kit.config.shared._validate_audit_timezone</code></li>
<li><code>fabricops_kit.config.shared.get_audit_timezone</code></li>
<li><code>fabricops_kit.config.shared.get_current_audit_timestamp</code></li>
<li><code>fabricops_kit.config.shared.get_default_fabric_context</code></li>
<li><code>fabricops_kit.config.shared.get_store</code></li>
<li><code>fabricops_kit.config.shared.metadata_timestamp_sort_key</code></li>
<li><code>fabricops_kit.config.shared.normalize_audit_datetime</code></li>
<li><code>fabricops_kit.config.shared.publish_governance_settings</code></li>
<li><code>fabricops_kit.config.shared.read_governance_settings</code></li>
<li><code>fabricops_kit.config.shared.resolve_fabric_context</code></li>
<li><code>fabricops_kit.config.shared.resolve_runtime_context</code></li>
<li><code>fabricops_kit.config.shared.resolve_sensitivity_policy</code></li>
<li><code>fabricops_kit.config.shared.sensitivity_policy_settings</code></li>
<li><code>fabricops_kit.data_contract.shared._latest</code></li>
<li><code>fabricops_kit.data_contract.shared.active_registered_stewards</code></li>
<li><code>fabricops_kit.data_contract.shared.commit_stewardship_record</code></li>
<li><code>fabricops_kit.data_contract.shared.current_catalogue_observations</code></li>
<li><code>fabricops_kit.data_contract.shared.file_source_identity</code></li>
<li><code>fabricops_kit.data_contract.shared.publish_stewardship_change</code></li>
<li><code>fabricops_kit.data_contract.shared.require_stewardship_permission</code></li>
<li><code>fabricops_kit.data_contract.shared.resolve_dataset_steward</code></li>
<li><code>fabricops_kit.data_contract.shared.row_dicts</code></li>
<li><code>fabricops_kit.data_contract.shared.save_steward_team</code></li>
<li><code>fabricops_kit.data_contract.shared.steward_table_name</code></li>
<li><code>fabricops_kit.data_contract.shared.steward_team_principals</code></li>
<li><code>fabricops_kit.data_contract.shared.steward_team_roster</code></li>
<li><code>fabricops_kit.data_contract.shared.stewardship_actor</code></li>
<li><code>fabricops_kit.data_contract.shared.stewardship_asset_key</code></li>
<li><code>fabricops_kit.data_contract.shared.stewardship_lineage</code></li>
<li><code>fabricops_kit.data_contract.shared.stewardship_registry</code></li>
<li><code>fabricops_kit.data_contract.shared.sync_dataset_steward_link</code></li>
<li><code>fabricops_kit.data_contract.shared.validate_contract_source</code></li>
<li><code>fabricops_kit.data_contract.shared.validate_ownership_decision</code></li>
<li><code>fabricops_kit.io.shared._join_lakehouse_area_path</code></li>
<li><code>fabricops_kit.io.shared._normalize_schema_name</code></li>
<li><code>fabricops_kit.io.shared._normalize_table_name</code></li>
<li><code>fabricops_kit.io.shared._resolve_lakehouse_schema</code></li>
<li><code>fabricops_kit.io.shared._resolve_lakehouse_table_path</code></li>
<li><code>fabricops_kit.io.shared._validate_lakehouse_store</code></li>
<li><code>fabricops_kit.io.shared._validate_warehouse_store</code></li>
<li><code>fabricops_kit.io.shared.get_spark_session</code></li>
<li><code>fabricops_kit.io.shared.resolve_configured_lakehouse_table</code></li>
<li><code>fabricops_kit.io.shared.resolve_lakehouse_table_location</code></li>
<li><code>fabricops_kit.io.shared.resolve_store</code></li>
<li><code>fabricops_kit.io.shared.retry_delta_metadata</code></li>
<li><code>fabricops_kit.io.shared.validate_metadata_primary_key</code></li>
<li><code>fabricops_kit.io.shared.write_delta_path</code></li>
<li><code>fabricops_kit.pipeline.shared.canonical_pipeline_json</code></li>
<li><code>fabricops_kit.pipeline.shared.file_binding_source</code></li>
<li><code>fabricops_kit.pipeline.shared.participant_id</code></li>
<li><code>fabricops_kit.pipeline.shared.pipeline_record_content</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_pipeline_id</code></li>
<li><code>fabricops_kit.pipeline.shared.validated_pipeline_processing</code></li>
<li><code>fabricops_kit.pipeline.shared.validated_processing</code></li>
<li><code>fabricops_kit.widgets.shared._coerce_row_dicts</code></li>
<li><code>fabricops_kit.widgets.shared._html_escape</code></li>
<li><code>fabricops_kit.widgets.shared._is_table_not_found_error</code></li>
<li><code>fabricops_kit.widgets.shared._latest_by_key</code></li>
<li><code>fabricops_kit.widgets.shared.action_row</code></li>
<li><code>fabricops_kit.widgets.shared.active_steward</code></li>
<li><code>fabricops_kit.widgets.shared.agreement_widget_settings</code></li>
<li><code>fabricops_kit.widgets.shared.collect_custom_fields</code></li>
<li><code>fabricops_kit.widgets.shared.config_value</code></li>
<li><code>fabricops_kit.widgets.shared.deserialize_custom_fields</code></li>
<li><code>fabricops_kit.widgets.shared.form_grid</code></li>
<li><code>fabricops_kit.widgets.shared.form_page</code></li>
<li><code>fabricops_kit.widgets.shared.form_section</code></li>
<li><code>fabricops_kit.widgets.shared.get_widget_visible_fields</code></li>
<li><code>fabricops_kit.widgets.shared.governance_settings_editor</code></li>
<li><code>fabricops_kit.widgets.shared.governance_settings_panel</code></li>
<li><code>fabricops_kit.widgets.shared.list_data_stewards</code></li>
<li><code>fabricops_kit.widgets.shared.render_custom_fields</code></li>
<li><code>fabricops_kit.widgets.shared.render_searchable_selector</code></li>
<li><code>fabricops_kit.widgets.shared.require_ipywidgets</code></li>
<li><code>fabricops_kit.widgets.shared.serialize_custom_fields</code></li>
<li><code>fabricops_kit.widgets.shared.standard_widget</code></li>
<li><code>fabricops_kit.widgets.shared.status_message</code></li>
<li><code>fabricops_kit.widgets.shared.to_bool</code></li>
<li><code>fabricops_kit.widgets.shared.to_iso_date</code></li>
<li><code>fabricops_kit.widgets.shared.widget_common</code></li>
<li><code>fabricops_kit.widgets.shared.write_widget_metadata_row</code></li>
<li><code>fabricops_kit.widgets.widget_data_steward._create_or_update_data_steward</code></li>
<li><code>fabricops_kit.widgets.widget_data_steward._generate_steward_id</code></li>
</ul>


</details>
