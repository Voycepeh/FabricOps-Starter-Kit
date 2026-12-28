# `widget_data_agreement`

<p class="reference-catalogue-item-meta reference-catalogue-item-badges reference-lifecycle-badges">
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-live reference-lifecycle-chip-prominent">Live</span>
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-live reference-lifecycle-chip-prominent">Live since 0.2.0</span>
</p>

> This function is part of the supported FabricOps public contract. Changes to its signature, behaviour, public export, or Live-critical dependencies require Live-contract review.

Render the standalone data-agreement intake widget.

<p class="reference-catalogue-item-meta reference-catalogue-item-badges">
<span class="reference-chip">01_governance</span>
</p>

## Usage notes

Use in 01_governance after steward context exists to establish the parent governance agreement before technical Data Contracts are registered.


## Example usage

<div class="reference-example-usage" markdown="1">

```python
state = widget_data_agreement()
```

</div>

<details class="reference-signature-details" markdown="1">
<summary>Signature</summary>

## Signature

<div class="reference-api-definition" markdown="1">

```python
def widget_data_agreement(*, context: dict[str, Any] | None=None) -> dict[str, Any]
```

</div>

</details>

## Parameters

Required describes the Python signature. An optional parameter may still be needed for the selected mode or identity form; see its description. `—` means no signature default.

<div class="reference-input-table" markdown="1">

| Parameter | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `context` | `dict[str, Any] \| None` | No | `None` | Advanced override for the active Fabric context. When omitted, the helper uses ``FABRIC_CONTEXT`` initialized by ``00_env_config``. |

</div>

## Returns

dict[str, Any]
    Stable root, section, field, document, steward, and save controls.

### Return interpretation

The rendered widget collects agreement input; downstream helpers can only use the agreement after the user saves valid values.

## Raises / Errors

ValueError
    If required authored fields are invalid. Complete the highlighted fields
    before saving. Widget callbacks display validation failures.
RuntimeError
    If configured metadata routing or persistence fails; check the Metadata
    store configuration and write permissions.

### Common failure causes

- ipywidgets is not available in the runtime.
- Required agreement fields are missing.
- Agreement identifiers conflict with existing metadata.
- The metadata target cannot be written.

## Behavior and scope

<div class="reference-docstring-intro" markdown="1">

The top-right Settings control opens the settings editor. Defaults apply
until explicitly customized; saved settings show their publisher and time.

Spark is resolved automatically from the existing execution session.
No session is created; Spark-dependent work raises
``RuntimeError`` when no session is available.

The editor caches active data stewards, keeps one in-memory draft, and
appends one complete agreement row only after final validation.

</div>

## See also

- [Templates](https://github.com/Voycepeh/FabricOps-Starter-Kit/tree/main/templates/notebooks)

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/widgets/widget_data_agreement.py:49`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/widgets/widget_data_agreement.py#L49-L471">View on GitHub</a>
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
| Live-critical dependencies | 136 |

### Release history

| Status | Version |
| --- | --- |
| Live | 0.5.0 |
| Live | 0.5.1 |
| Live | 0.5.2 |
| Live | 0.5.3 |
| Live | 0.5.4 |
| Live | 0.5.5 |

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
<li><code>fabricops_kit.config.metadata_schemas._decoder_fields</code></li>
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
<li><code>fabricops_kit.widgets.shared._audit_date</code></li>
<li><code>fabricops_kit.widgets.shared._coerce_row_dicts</code></li>
<li><code>fabricops_kit.widgets.shared._html_escape</code></li>
<li><code>fabricops_kit.widgets.shared._is_table_not_found_error</code></li>
<li><code>fabricops_kit.widgets.shared._latest_by_key</code></li>
<li><code>fabricops_kit.widgets.shared._parse_agreement_version</code></li>
<li><code>fabricops_kit.widgets.shared.action_row</code></li>
<li><code>fabricops_kit.widgets.shared.active_steward</code></li>
<li><code>fabricops_kit.widgets.shared.agreement_widget_settings</code></li>
<li><code>fabricops_kit.widgets.shared.checkbox_group</code></li>
<li><code>fabricops_kit.widgets.shared.collect_custom_fields</code></li>
<li><code>fabricops_kit.widgets.shared.config_value</code></li>
<li><code>fabricops_kit.widgets.shared.deserialize_custom_fields</code></li>
<li><code>fabricops_kit.widgets.shared.form_grid</code></li>
<li><code>fabricops_kit.widgets.shared.form_page</code></li>
<li><code>fabricops_kit.widgets.shared.form_section</code></li>
<li><code>fabricops_kit.widgets.shared.get_widget_visible_fields</code></li>
<li><code>fabricops_kit.widgets.shared.governance_settings_editor</code></li>
<li><code>fabricops_kit.widgets.shared.governance_settings_panel</code></li>
<li><code>fabricops_kit.widgets.shared.latest_agreement_versions</code></li>
<li><code>fabricops_kit.widgets.shared.list_all_data_agreement_rows</code></li>
<li><code>fabricops_kit.widgets.shared.list_data_agreements</code></li>
<li><code>fabricops_kit.widgets.shared.list_data_stewards</code></li>
<li><code>fabricops_kit.widgets.shared.parse_iso_date</code></li>
<li><code>fabricops_kit.widgets.shared.render_custom_fields</code></li>
<li><code>fabricops_kit.widgets.shared.render_searchable_selector</code></li>
<li><code>fabricops_kit.widgets.shared.require_ipywidgets</code></li>
<li><code>fabricops_kit.widgets.shared.serialize_custom_fields</code></li>
<li><code>fabricops_kit.widgets.shared.standard_widget</code></li>
<li><code>fabricops_kit.widgets.shared.status_message</code></li>
<li><code>fabricops_kit.widgets.shared.stewardship_editor</code></li>
<li><code>fabricops_kit.widgets.shared.to_bool</code></li>
<li><code>fabricops_kit.widgets.shared.to_iso_date</code></li>
<li><code>fabricops_kit.widgets.shared.widget_common</code></li>
<li><code>fabricops_kit.widgets.shared.write_widget_metadata_row</code></li>
<li><code>fabricops_kit.widgets.widget_data_agreement._business_agreement_snapshot</code></li>
<li><code>fabricops_kit.widgets.widget_data_agreement._create_or_update_data_agreement</code></li>
<li><code>fabricops_kit.widgets.widget_data_agreement._deserialize_approved_usage</code></li>
<li><code>fabricops_kit.widgets.widget_data_agreement._deserialize_supporting_documents</code></li>
<li><code>fabricops_kit.widgets.widget_data_agreement._generate_agreement_id</code></li>
<li><code>fabricops_kit.widgets.widget_data_agreement._next_minor_version</code></li>
<li><code>fabricops_kit.widgets.widget_data_agreement._parse_agreement_version</code></li>
<li><code>fabricops_kit.widgets.widget_data_agreement._serialize_approved_usage</code></li>
<li><code>fabricops_kit.widgets.widget_data_agreement._serialize_supporting_documents</code></li>
<li><code>fabricops_kit.widgets.widget_data_agreement._steward_label</code></li>
</ul>


</details>
