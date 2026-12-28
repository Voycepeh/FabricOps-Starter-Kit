# `orchestrate_read`

<p class="reference-catalogue-item-meta reference-catalogue-item-badges reference-lifecycle-badges">
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-live reference-lifecycle-chip-prominent">Live</span>
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-live reference-lifecycle-chip-prominent">Live since 0.2.5</span>
</p>

> This function is part of the supported FabricOps public contract. Changes to its signature, behaviour, public export, or Live-critical dependencies require Live-contract review.

Run the observable standard governed source lifecycle.

<p class="reference-catalogue-item-meta reference-catalogue-item-badges">
<span class="reference-chip">02_pipeline</span>
<span class="reference-chip">02A_full_refresh_demo</span>
<span class="reference-chip">02B_incremental_append_demo</span>
<span class="reference-chip">02C_scd_demo</span>
</p>

## Usage notes

Use for the normal governed Read path before project PySpark transformation.


## Example usage

<div class="reference-example-usage" markdown="1">

```python
source = orchestrate_read(store="Bronze", schema="demo", table_name="orders")
```

</div>


<details class="reference-signature-details" markdown="1">
<summary>Signature</summary>

## Signature

<div class="reference-api-definition" markdown="1">

```python
def orchestrate_read(
    *,
    store: str,
    schema: str | None=None,
    table_name: str | None=None,
    read_mode: str='full',
    query: str | None=None,
    read_parameters: dict[str, Any] | None=None,
    target_store: str | None=None,
    target_schema: str | None=None,
    target_table_name: str | None=None,
    verbose: bool=False,
    dq_diagnostics: str='sample',
    relative_path: str | None=None,
    file_format: str | None=None,
    read_options: dict[str, Any] | None=None,
) -> dict[str, Any]:
```

</div>

</details>

## Parameters

Required describes the Python signature. An optional parameter may still be needed for the selected mode or identity form; see its description. `—` means no signature default.

<div class="reference-input-table" markdown="1">

| Parameter | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `store` | `str` | Yes | `—` | Configured source store key. |
| `schema` | `str \| None` | No | `None` | Explicit physical schema; pass None for a schemaless store. |
| `table_name` | `str \| None` | No | `None` | Physical source table name. |
| `read_mode` | `str` | No | `'full'` | Full reads profile the source; incremental reads retain checkpoint bounds. |
| `query` | `str \| None` | No | `None` | Read-only Spark SQL on a Lakehouse or T-SQL on a Warehouse, for full reads only. Lakehouse SQL binds the declared source through configured OneLake routing. Simple integer TOP projections can convert to LIMIT; complex T-SQL requires native Spark SQL and otherwise raises ValueError. |
| `read_parameters` | `dict[str, Any] \| None` | No | `None` | Required for incremental reads; supply watermark_column. After a verified manual backfill, optional initial_watermark="2025-12-31" starts strictly after 23:59:59 on that business date for second-precision timestamps. Use a Singapore wall-clock column for Singapore days. A missing or empty target fails. Accepted checkpoints take precedence. Only a successful nonempty publication advances progress to the observed maximum. |
| `target_store` | `str \| None` | No | `None` | Configured target store key; required for incremental reads. |
| `target_schema` | `str \| None` | No | `None` | Physical target schema; omit for a schemaless store or configured default. |
| `target_table_name` | `str \| None` | No | `None` | Physical target table name; required for incremental reads. The resolved target must be an authorized target participant in the active plan. Source and target stores may route to different workspaces. |
| `verbose` | `bool` | No | `False` | Print concise stage outcomes outside rich notebooks; rich output avoids duplicate console progress. |
| `dq_diagnostics` | `str` | No | `'sample'` | Rule metrics plus bounded examples, no examples, or lazy full failures. |
| `relative_path` | `str \| None` | No | `None` | File, folder or wildcard selector beneath the configured Lakehouse Files root. Brace expansion is unsupported because alternatives can escape that root. Mutually exclusive with table_name, schema, query and target coordinates. |
| `file_format` | `str \| None` | No | `None` | Required for file reads. Uses the corresponding foundational reader. |
| `read_options` | `dict[str, Any] \| None` | No | `None` | Format-specific reader keyword settings, retained exactly for approval. Options cannot override the source location or execution context. |

</div>

## Advanced examples

<div class="reference-example-usage" markdown="1">

```python
orders = orchestrate_read(store="Bronze", schema="demo", table_name="orders")
changes = orchestrate_read(
    store="Bronze", schema="demo", table_name="orders", read_mode="incremental",
    read_parameters={"watermark_column": "modified_at"},
    target_store="Silver", target_schema="demo", target_table_name="orders_clean",
)
```

</div>

## Returns

dict
    Governed source dataframe, execution identity, Guardrail outcomes, read_metrics, profile_result and orchestration_stages.
    For Data Sensitivity Assessment, profile_result identifies the profiled
    physical source or file selection, which may differ from the Read output.
    ``read_metrics.rows_read`` and the notebook summary describe the exact
    returned scope. For incremental reads this is the target-specific batch,
    never the complete physical Source Observation count. The value is
    None with measurement_source="skipped_to_avoid_extra_scan" when no
    existing action measured the complete result. A fresh bounded profile
    below its limit covers the entire returned input. Lazy evaluation can
    defer connector errors until a downstream action. No diagnostic count
    or cache warm-up is performed.

Raises RuntimeError when no pipeline is active or a persistent stage fails, and
ValueError for an invalid operation or inconsistent approved configuration.

## Raises / Errors

Not documented yet

## Behavior and scope

<div class="reference-docstring-intro" markdown="1">

Define store, schema, table_name and any full/incremental/query options.
Alternatively select a Lakehouse file, folder or wildcard using relative_path,
file_format and read_options. Files support full reads only and retain their
stable identity in table_id with asset_type=FILE in the response and shared metadata. Foundational readers remain independent.
Persistent reads register their physical asset and observed schema in
METADATA_DATA_CATALOGUE independently of profiling. Both asset types keep
observed schemas in columns_json; new file Reads do not duplicate them in Run
operations. Query projections
leave the registered table schema intact. Run operations record participation
and its physical asset workspace. Successful Reads also register trusted plan
boundaries for automatic per-Write column lineage; this performs no row action. File profiles
and frequency results use that common Table ID and stable Column IDs in
METADATA_DATA_PROFILED and METADATA_DATA_PROFILED_FREQUENCY; Dry Run stays
in memory. Profiling uses the pipeline row limit and records selection scope.
A replaced file can be read again in a new execution; no exactly-once or
immutable-file guarantee is provided.
Spark, execution authority and reporting come from setup_pipeline. The result
retains its dataframe, common asset Table ID and asset type and Guardrail diagnostics. Reads
record their own participation in METADATA_PIPELINE_RUN.operations and
register pipeline-level participation for subsequent Writes; this is not
exact DataFrame lineage. Governed blocks failed contract checks; Dry Run never commits.
FabricOps resolves source and target Table IDs through configured workspace routing.
dq_diagnostics accepts sample, none or full for explicit debugging.

Full table Reads profile the returned source when due. Query and incremental
Reads defer physical-table profiling to an explicit profile_table call.
In Full mode each custom SQL Read profiles its returned rows
before downstream transformations. The query profile stays in the session
and never replaces a physical table snapshot. Its complete row count is
recorded in the Run. A configured row limit bounds the statistics and can
leave the total unknown. Unbounded profiling caches the input for reuse.
A restricted query never replaces full-source observations or profile snapshots.
Essential skips optional profiling and previews. Configured
Source Observation, Freshness and Source Drift checks retain their physical scope. Successful
Dry Run retains calculated observations only in the session without consuming
persisted schedules. Guardrail
checks run regardless of profiling eligibility.

Standard profiling remains deterministic. With
setup_pipeline(sensitivity_assessment_enabled=True), assess each newly completed
Standard profile or reuse the confirmed saved snapshot when profiling is not due.
Saved profiles are labelled as historical; missing profiles leave assessment
incomplete without triggering a new profiling scan.
Statistics appear alongside a separate AI recommendation table;
runtime/provider failure leaves assessment incomplete without failing IO.
No additional profiling scan, assessment persistence or Contract approval is
performed. Sample-value sharing still requires organisation permission.
assess_data_sensitivity(profile_result) remains available for manual reassessment.

Full profiles the returned DataFrame even between scheduled table profiles.
It shows up to preview_rows actual rows in notebooks (default 1000, zero hides values).
The separate statistical preview has an HTML fallback and shows at most 100
columns and 120 characters per text cell. Display failures do not fail a
successful operation. Returned profile_result identifies the profile scope
and retained snapshot for optional explicit assessment.

Execution timing is in-memory only. ``execution_timing`` retains precise
monotonic phase intervals, statuses and exclusive durations. The full call
clock includes preparation, profiling, AI assessment, rendering and exit
metadata. ``total_duration_seconds`` uses that clock. The final summary is
emitted after exit metadata. Rich notebooks show one compact report with
available workload counts; routine console progress is suppressed. Outside
rich notebooks, live stage progress follows ``verbose``. No extra Spark
action is performed to measure rows or columns for presentation.
Profiling children and concurrent work are counted once in the exclusive
breakdown. Persisted operation timestamps retain their existing boundaries.
Table Catalogue observations are batched by ``finalize_pipeline``; a hard
kernel loss before finalization can lose these observational updates.
Essential Run outcomes and fresh profiling evidence remain durable before
return. Deferred Catalogue work is included in finalization timing.

</div>

## See also

No related guides documented.

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/pipeline/orchestrate_read.py:33`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/pipeline/orchestrate_read.py#L33-L319">View on GitHub</a>
</div>


<details class="reference-implementation-details" markdown="1">
<summary>Maintainer architecture details</summary>

## Contract impact

| Property | Value |
| --- | --- |
| Lifecycle | <span class="reference-chip reference-lifecycle-chip reference-lifecycle-live">Live</span> |
| Live since | 0.2.5 |
| Discontinued in | — |
| Contract classification | Live public function |
| Contract risk | Live |
| Live-critical dependencies | 368 |

### Release history

| Status | Version |
| --- | --- |
| Live | 0.2.5 |
| Live | 0.3.0 |
| Live | 0.3.1 |
| Live | 0.4.0 |
| Live | 0.4.1 |
| Live | 0.5.0 |
| Live | 0.5.1 |
| Live | 0.5.2 |
| Live | 0.5.3 |
| Live | 0.5.4 |
| Live | 0.5.5 |

### Live-critical dependencies

<ul class="reference-compact-list">
<li><code>fabricops_kit.access_scanner.shared.fabric_access_token</code></li>
<li><code>fabricops_kit.access_scanner.shared.request_fabric_json</code></li>
<li><code>fabricops_kit.activated_pipeline.shared._contract_from_rows</code></li>
<li><code>fabricops_kit.activated_pipeline.shared._strict_package_json</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.activation_operations</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.agreement_definition</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.authoritative_approval</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.check_contract_agreement</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.exact_record</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.manifest_digest</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.metadata_records</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.normalized_destination</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.notebook_executable_digest</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.promoted_notebook</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.read_approvals</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.read_registry</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.resolve_promoted_operations</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.snapshot_file</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.validate_activation_contract_payload</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.validate_agreement</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.validate_approvals</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.validate_file_execution_authorizations</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.validate_registry</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.validate_submission</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.verify_governed_plan</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.verify_promotion_integrity</code></li>
<li><code>fabricops_kit.activated_pipeline.shared.verify_registry_approval</code></li>
<li><code>fabricops_kit.config.audit._audit_timestamp_value</code></li>
<li><code>fabricops_kit.config.audit._context_get</code></li>
<li><code>fabricops_kit.config.audit._require_audit_values</code></li>
<li><code>fabricops_kit.config.audit._valid_audit_value</code></li>
<li><code>fabricops_kit.config.audit.build_runtime_audit_fields</code></li>
<li><code>fabricops_kit.config.metadata_schemas._canonical_profiling_workspaces</code></li>
<li><code>fabricops_kit.config.metadata_schemas._coerce_metadata_field</code></li>
<li><code>fabricops_kit.config.metadata_schemas._coerce_metadata_value</code></li>
<li><code>fabricops_kit.config.metadata_schemas._decoder_fields</code></li>
<li><code>fabricops_kit.config.metadata_schemas._require_catalogue_assets</code></li>
<li><code>fabricops_kit.config.metadata_schemas.audit_schema_fields</code></li>
<li><code>fabricops_kit.config.metadata_schemas.build_metadata_schema</code></li>
<li><code>fabricops_kit.config.metadata_schemas.coerce_metadata_row_types</code></li>
<li><code>fabricops_kit.config.metadata_schemas.coerce_schema_row_types</code></li>
<li><code>fabricops_kit.config.metadata_schemas.decode_metadata_dataframe</code></li>
<li><code>fabricops_kit.config.metadata_schemas.decode_metadata_row</code></li>
<li><code>fabricops_kit.config.metadata_schemas.encode_metadata_row</code></li>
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
<li><code>fabricops_kit.config.shared.build_column_id</code></li>
<li><code>fabricops_kit.config.shared.build_table_id</code></li>
<li><code>fabricops_kit.config.shared.get_audit_timezone</code></li>
<li><code>fabricops_kit.config.shared.get_current_audit_timestamp</code></li>
<li><code>fabricops_kit.config.shared.get_default_fabric_context</code></li>
<li><code>fabricops_kit.config.shared.get_store</code></li>
<li><code>fabricops_kit.config.shared.is_table_not_found_error</code></li>
<li><code>fabricops_kit.config.shared.metadata_timestamp_sort_key</code></li>
<li><code>fabricops_kit.config.shared.normalize_audit_datetime</code></li>
<li><code>fabricops_kit.config.shared.read_governance_settings</code></li>
<li><code>fabricops_kit.config.shared.resolve_asset_workspace_name</code></li>
<li><code>fabricops_kit.config.shared.resolve_fabric_context</code></li>
<li><code>fabricops_kit.config.shared.resolve_runtime_context</code></li>
<li><code>fabricops_kit.config.shared.resolve_sensitivity_policy</code></li>
<li><code>fabricops_kit.config.shared.sensitivity_policy_settings</code></li>
<li><code>fabricops_kit.config.shared.stable_metadata_id</code></li>
<li><code>fabricops_kit.config.shared.validate_ai_enrichment</code></li>
<li><code>fabricops_kit.data_contract.scheduled_refresh._fabric_schedules_json</code></li>
<li><code>fabricops_kit.data_contract.scheduled_refresh._time_value</code></li>
<li><code>fabricops_kit.data_contract.scheduled_refresh.canonical_scheduled_refresh</code></li>
<li><code>fabricops_kit.data_contract.scheduled_refresh.discover_scheduled_refresh</code></li>
<li><code>fabricops_kit.data_contract.scheduled_refresh.normalize_scheduled_refresh</code></li>
<li><code>fabricops_kit.data_contract.shared._ai_usage_schema</code></li>
<li><code>fabricops_kit.data_contract.shared._assessment_asset_filter</code></li>
<li><code>fabricops_kit.data_contract.shared._assessment_contract_payload</code></li>
<li><code>fabricops_kit.data_contract.shared._assessment_contracts</code></li>
<li><code>fabricops_kit.data_contract.shared._assessment_frame</code></li>
<li><code>fabricops_kit.data_contract.shared._assessment_key</code></li>
<li><code>fabricops_kit.data_contract.shared._assessment_snapshot</code></li>
<li><code>fabricops_kit.data_contract.shared._latest</code></li>
<li><code>fabricops_kit.data_contract.shared._metadata_io_context</code></li>
<li><code>fabricops_kit.data_contract.shared._persist_ai_usage</code></li>
<li><code>fabricops_kit.data_contract.shared._validate_assessment_shape</code></li>
<li><code>fabricops_kit.data_contract.shared.active_registered_stewards</code></li>
<li><code>fabricops_kit.data_contract.shared.apply_assessment_response</code></li>
<li><code>fabricops_kit.data_contract.shared.assess_lineage_protection</code></li>
<li><code>fabricops_kit.data_contract.shared.assess_sensitivity_profile</code></li>
<li><code>fabricops_kit.data_contract.shared.assessment_contract_evidence</code></li>
<li><code>fabricops_kit.data_contract.shared.assessment_profile_evidence</code></li>
<li><code>fabricops_kit.data_contract.shared.assessment_response_schema</code></li>
<li><code>fabricops_kit.data_contract.shared.assessment_review_memory</code></li>
<li><code>fabricops_kit.data_contract.shared.build_assessment_request</code></li>
<li><code>fabricops_kit.data_contract.shared.dataset_stewardship</code></li>
<li><code>fabricops_kit.data_contract.shared.file_source_identity</code></li>
<li><code>fabricops_kit.data_contract.shared.highest_sensitivity_classification</code></li>
<li><code>fabricops_kit.data_contract.shared.invoke_assessment_ai</code></li>
<li><code>fabricops_kit.data_contract.shared.invoke_fabric_ai</code></li>
<li><code>fabricops_kit.data_contract.shared.load_profile_sample</code></li>
<li><code>fabricops_kit.data_contract.shared.load_sensitivity_assessment_skill</code></li>
<li><code>fabricops_kit.data_contract.shared.normalize_guardrail_action</code></li>
<li><code>fabricops_kit.data_contract.shared.parse_ai_json</code></li>
<li><code>fabricops_kit.data_contract.shared.require_dataset_steward</code></li>
<li><code>fabricops_kit.data_contract.shared.require_stewardship_permission</code></li>
<li><code>fabricops_kit.data_contract.shared.resolve_dataset_steward</code></li>
<li><code>fabricops_kit.data_contract.shared.row_dicts</code></li>
<li><code>fabricops_kit.data_contract.shared.sensitive_data_treatments_for_type</code></li>
<li><code>fabricops_kit.data_contract.shared.sensitivity_policy_fingerprint</code></li>
<li><code>fabricops_kit.data_contract.shared.steward_table_name</code></li>
<li><code>fabricops_kit.data_contract.shared.steward_team_principals</code></li>
<li><code>fabricops_kit.data_contract.shared.steward_team_roster</code></li>
<li><code>fabricops_kit.data_contract.shared.stewardship_actor</code></li>
<li><code>fabricops_kit.data_contract.shared.stewardship_asset_key</code></li>
<li><code>fabricops_kit.data_contract.shared.stewardship_lineage</code></li>
<li><code>fabricops_kit.data_contract.shared.stewardship_registry</code></li>
<li><code>fabricops_kit.data_contract.shared.validate_assessment_response</code></li>
<li><code>fabricops_kit.data_contract.shared.validate_contract_assessment</code></li>
<li><code>fabricops_kit.data_contract.shared.validate_contract_definitions</code></li>
<li><code>fabricops_kit.data_contract.shared.validate_contract_source</code></li>
<li><code>fabricops_kit.data_contract.shared.validate_grain_contract</code></li>
<li><code>fabricops_kit.data_contract.shared.validate_sensitive_data_parameters</code></li>
<li><code>fabricops_kit.io.shared._build_warehouse_object_name</code></li>
<li><code>fabricops_kit.io.shared._commit_metadata_files</code></li>
<li><code>fabricops_kit.io.shared._join_lakehouse_area_path</code></li>
<li><code>fabricops_kit.io.shared._normalize_schema_name</code></li>
<li><code>fabricops_kit.io.shared._normalize_table_name</code></li>
<li><code>fabricops_kit.io.shared._resolve_lakehouse_schema</code></li>
<li><code>fabricops_kit.io.shared._resolve_lakehouse_table_path</code></li>
<li><code>fabricops_kit.io.shared._run_file</code></li>
<li><code>fabricops_kit.io.shared._validate_lakehouse_store</code></li>
<li><code>fabricops_kit.io.shared._validate_relative_path</code></li>
<li><code>fabricops_kit.io.shared._validate_warehouse_store</code></li>
<li><code>fabricops_kit.io.shared.committed_run_frame</code></li>
<li><code>fabricops_kit.io.shared.get_spark_session</code></li>
<li><code>fabricops_kit.io.shared.measure_selected_file_bytes</code></li>
<li><code>fabricops_kit.io.shared.read_delta_path</code></li>
<li><code>fabricops_kit.io.shared.replace_confirmed_run_file</code></li>
<li><code>fabricops_kit.io.shared.resolve_configured_file_path</code></li>
<li><code>fabricops_kit.io.shared.resolve_configured_lakehouse_table</code></li>
<li><code>fabricops_kit.io.shared.resolve_lakehouse_file_location</code></li>
<li><code>fabricops_kit.io.shared.resolve_lakehouse_file_path</code></li>
<li><code>fabricops_kit.io.shared.resolve_lakehouse_table_location</code></li>
<li><code>fabricops_kit.io.shared.resolve_store</code></li>
<li><code>fabricops_kit.io.shared.resolve_warehouse_name</code></li>
<li><code>fabricops_kit.io.shared.resolve_warehouse_table_location</code></li>
<li><code>fabricops_kit.io.shared.retry_delta_metadata</code></li>
<li><code>fabricops_kit.io.shared.validate_metadata_merge</code></li>
<li><code>fabricops_kit.io.shared.validate_metadata_primary_key</code></li>
<li><code>fabricops_kit.io.shared.validate_select_query</code></li>
<li><code>fabricops_kit.io.shared.write_delta_path</code></li>
<li><code>fabricops_kit.io.shared.write_metadata_frame</code></li>
<li><code>fabricops_kit.pipeline.check_dq.check_dq</code></li>
<li><code>fabricops_kit.pipeline.check_freshness.check_freshness</code></li>
<li><code>fabricops_kit.pipeline.check_schema.check_schema</code></li>
<li><code>fabricops_kit.pipeline.pipeline_read._filter_lakehouse_incremental</code></li>
<li><code>fabricops_kit.pipeline.pipeline_read._lakehouse_query</code></li>
<li><code>fabricops_kit.pipeline.pipeline_read._resolve_requested_incremental_columns</code></li>
<li><code>fabricops_kit.pipeline.pipeline_read._warehouse_incremental_query</code></li>
<li><code>fabricops_kit.pipeline.pipeline_read._warehouse_watermark_literal</code></li>
<li><code>fabricops_kit.pipeline.pipeline_read.pipeline_read</code></li>
<li><code>fabricops_kit.pipeline.pipeline_write._target_has_rows</code></li>
<li><code>fabricops_kit.pipeline.pipeline_write._warehouse_target_exists</code></li>
<li><code>fabricops_kit.pipeline.resolve_table_id.resolve_table_id</code></li>
<li><code>fabricops_kit.pipeline.shared._actual_schema</code></li>
<li><code>fabricops_kit.pipeline.shared._apply_bypass_post_review_warning</code></li>
<li><code>fabricops_kit.pipeline.shared._audit_literal_columns</code></li>
<li><code>fabricops_kit.pipeline.shared._automatic_frequency_columns</code></li>
<li><code>fabricops_kit.pipeline.shared._canonical_dq_rule_type</code></li>
<li><code>fabricops_kit.pipeline.shared._canonical_profiled_dataframe</code></li>
<li><code>fabricops_kit.pipeline.shared._catalogue_columns</code></li>
<li><code>fabricops_kit.pipeline.shared._catalogue_value</code></li>
<li><code>fabricops_kit.pipeline.shared._coerce_date</code></li>
<li><code>fabricops_kit.pipeline.shared._coerce_datetime</code></li>
<li><code>fabricops_kit.pipeline.shared._collect_pipeline_metadata_rows</code></li>
<li><code>fabricops_kit.pipeline.shared._compact_profile</code></li>
<li><code>fabricops_kit.pipeline.shared._compact_rows</code></li>
<li><code>fabricops_kit.pipeline.shared._compact_value</code></li>
<li><code>fabricops_kit.pipeline.shared._contract_payload</code></li>
<li><code>fabricops_kit.pipeline.shared._custom_expression_column</code></li>
<li><code>fabricops_kit.pipeline.shared._custom_expression_columns</code></li>
<li><code>fabricops_kit.pipeline.shared._custom_expression_tree</code></li>
<li><code>fabricops_kit.pipeline.shared._delete_profile_snapshot</code></li>
<li><code>fabricops_kit.pipeline.shared._distinct_band</code></li>
<li><code>fabricops_kit.pipeline.shared._dq_applicable_expression</code></li>
<li><code>fabricops_kit.pipeline.shared._dq_checks_from_counts</code></li>
<li><code>fabricops_kit.pipeline.shared._dq_empty_failed_values</code></li>
<li><code>fabricops_kit.pipeline.shared._dq_failed_expression</code></li>
<li><code>fabricops_kit.pipeline.shared._dq_failed_value_schema</code></li>
<li><code>fabricops_kit.pipeline.shared._dq_failed_values_dataframe</code></li>
<li><code>fabricops_kit.pipeline.shared._dq_sample_failed_values</code></li>
<li><code>fabricops_kit.pipeline.shared._dq_sample_record</code></li>
<li><code>fabricops_kit.pipeline.shared._dq_tagged_dataframe</code></li>
<li><code>fabricops_kit.pipeline.shared._ensure_unambiguous_source_observation</code></li>
<li><code>fabricops_kit.pipeline.shared._evaluate_dq_rules</code></li>
<li><code>fabricops_kit.pipeline.shared._file_assessment_reference</code></li>
<li><code>fabricops_kit.pipeline.shared._file_profiling_event</code></li>
<li><code>fabricops_kit.pipeline.shared._format_value</code></li>
<li><code>fabricops_kit.pipeline.shared._frequency_metadata_dataframe</code></li>
<li><code>fabricops_kit.pipeline.shared._freshness_timestamp</code></li>
<li><code>fabricops_kit.pipeline.shared._guardrail_schema_check_base</code></li>
<li><code>fabricops_kit.pipeline.shared._guardrail_workspace_fields</code></li>
<li><code>fabricops_kit.pipeline.shared._identifier</code></li>
<li><code>fabricops_kit.pipeline.shared._is_active_guardrail_rule</code></li>
<li><code>fabricops_kit.pipeline.shared._iso_date_value</code></li>
<li><code>fabricops_kit.pipeline.shared._key_candidate_evidence</code></li>
<li><code>fabricops_kit.pipeline.shared._key_candidate_payload</code></li>
<li><code>fabricops_kit.pipeline.shared._latest_source_target_observation</code></li>
<li><code>fabricops_kit.pipeline.shared._load_active_dq_rules</code></li>
<li><code>fabricops_kit.pipeline.shared._max_column_value</code></li>
<li><code>fabricops_kit.pipeline.shared._merge_pipeline_run_row</code></li>
<li><code>fabricops_kit.pipeline.shared._merge_source_observation_records</code></li>
<li><code>fabricops_kit.pipeline.shared._metadata_hash</code></li>
<li><code>fabricops_kit.pipeline.shared._native_notebook_display</code></li>
<li><code>fabricops_kit.pipeline.shared._normalize_datatype</code></li>
<li><code>fabricops_kit.pipeline.shared._normalize_dq_severity</code></li>
<li><code>fabricops_kit.pipeline.shared._observe_dataframe</code></li>
<li><code>fabricops_kit.pipeline.shared._observe_lakehouse</code></li>
<li><code>fabricops_kit.pipeline.shared._observe_partition_dataframe</code></li>
<li><code>fabricops_kit.pipeline.shared._orchestration_status</code></li>
<li><code>fabricops_kit.pipeline.shared._parse_parameters</code></li>
<li><code>fabricops_kit.pipeline.shared._parse_rule_parameters</code></li>
<li><code>fabricops_kit.pipeline.shared._persist_grain_candidates</code></li>
<li><code>fabricops_kit.pipeline.shared._persist_profile_observation</code></li>
<li><code>fabricops_kit.pipeline.shared._persist_source_snapshot</code></li>
<li><code>fabricops_kit.pipeline.shared._physical_target_has_publication</code></li>
<li><code>fabricops_kit.pipeline.shared._pipeline_run_publication_content</code></li>
<li><code>fabricops_kit.pipeline.shared._possible_grain_keys</code></li>
<li><code>fabricops_kit.pipeline.shared._processing_state_id</code></li>
<li><code>fabricops_kit.pipeline.shared._processing_state_rows</code></li>
<li><code>fabricops_kit.pipeline.shared._profile_column_expr</code></li>
<li><code>fabricops_kit.pipeline.shared._profile_operation_dataframe</code></li>
<li><code>fabricops_kit.pipeline.shared._profile_snapshot_id</code></li>
<li><code>fabricops_kit.pipeline.shared._progress_key</code></li>
<li><code>fabricops_kit.pipeline.shared._publication_receipt</code></li>
<li><code>fabricops_kit.pipeline.shared._publication_value</code></li>
<li><code>fabricops_kit.pipeline.shared._read_pipeline_run_rows</code></li>
<li><code>fabricops_kit.pipeline.shared._record_source_drift_result</code></li>
<li><code>fabricops_kit.pipeline.shared._recover_completed_source_observations</code></li>
<li><code>fabricops_kit.pipeline.shared._replace_frequency_rows</code></li>
<li><code>fabricops_kit.pipeline.shared._replace_snapshot_rows</code></li>
<li><code>fabricops_kit.pipeline.shared._row_hash_aggregates</code></li>
<li><code>fabricops_kit.pipeline.shared._row_to_dict</code></li>
<li><code>fabricops_kit.pipeline.shared._rule_review_status</code></li>
<li><code>fabricops_kit.pipeline.shared._scalar_frequency_columns</code></li>
<li><code>fabricops_kit.pipeline.shared._select_rule</code></li>
<li><code>fabricops_kit.pipeline.shared._select_table_guardrail_rule</code></li>
<li><code>fabricops_kit.pipeline.shared._selected_frequency_columns</code></li>
<li><code>fabricops_kit.pipeline.shared._sensitivity_reasons</code></li>
<li><code>fabricops_kit.pipeline.shared._show_previous_table_profile</code></li>
<li><code>fabricops_kit.pipeline.shared._source_evidence_totals</code></li>
<li><code>fabricops_kit.pipeline.shared._source_observation_signature</code></li>
<li><code>fabricops_kit.pipeline.shared._source_snapshot_keys</code></li>
<li><code>fabricops_kit.pipeline.shared._source_snapshot_state</code></li>
<li><code>fabricops_kit.pipeline.shared._spark_profile_key_candidates</code></li>
<li><code>fabricops_kit.pipeline.shared._spark_sql_helpers</code></li>
<li><code>fabricops_kit.pipeline.shared._sql_identifier</code></li>
<li><code>fabricops_kit.pipeline.shared._sql_string</code></li>
<li><code>fabricops_kit.pipeline.shared._stage_catalogue_profile_retry</code></li>
<li><code>fabricops_kit.pipeline.shared._string_value</code></li>
<li><code>fabricops_kit.pipeline.shared._summarize_dq_guardrail</code></li>
<li><code>fabricops_kit.pipeline.shared._table_assessment_reference</code></li>
<li><code>fabricops_kit.pipeline.shared._validate_dq_rules</code></li>
<li><code>fabricops_kit.pipeline.shared._validate_observation_records</code></li>
<li><code>fabricops_kit.pipeline.shared._validate_processing_state_schema</code></li>
<li><code>fabricops_kit.pipeline.shared._validated_observation_identity</code></li>
<li><code>fabricops_kit.pipeline.shared._validated_source_snapshot</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_columns</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_frequency_query</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_observation_query</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_profile_dataframes</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_profile_key_candidates</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_statistical_query</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_type_name</code></li>
<li><code>fabricops_kit.pipeline.shared._watermark_timestamp</code></li>
<li><code>fabricops_kit.pipeline.shared.annotate_profile_sensitivity</code></li>
<li><code>fabricops_kit.pipeline.shared.assess_pipeline_profile</code></li>
<li><code>fabricops_kit.pipeline.shared.build_frequency_distribution_dataframe</code></li>
<li><code>fabricops_kit.pipeline.shared.build_pipeline_audit_fields</code></li>
<li><code>fabricops_kit.pipeline.shared.build_profile_dataframe</code></li>
<li><code>fabricops_kit.pipeline.shared.build_profile_presentation_rows</code></li>
<li><code>fabricops_kit.pipeline.shared.canonical_pipeline_json</code></li>
<li><code>fabricops_kit.pipeline.shared.capture_data_sample</code></li>
<li><code>fabricops_kit.pipeline.shared.capture_profile_presentation</code></li>
<li><code>fabricops_kit.pipeline.shared.capture_source_observation</code></li>
<li><code>fabricops_kit.pipeline.shared.check_dq_runtime</code></li>
<li><code>fabricops_kit.pipeline.shared.collect_freshness_evidence</code></li>
<li><code>fabricops_kit.pipeline.shared.compare_source_snapshot_evidence</code></li>
<li><code>fabricops_kit.pipeline.shared.contract_guardrail_rows</code></li>
<li><code>fabricops_kit.pipeline.shared.current_pipeline_session</code></li>
<li><code>fabricops_kit.pipeline.shared.display_profile_presentations</code></li>
<li><code>fabricops_kit.pipeline.shared.display_table_identity</code></li>
<li><code>fabricops_kit.pipeline.shared.dq_tolerance_parameter</code></li>
<li><code>fabricops_kit.pipeline.shared.evaluate_freshness_evidence</code></li>
<li><code>fabricops_kit.pipeline.shared.execute_table_profile</code></li>
<li><code>fabricops_kit.pipeline.shared.execution_result</code></li>
<li><code>fabricops_kit.pipeline.shared.file_binding_source</code></li>
<li><code>fabricops_kit.pipeline.shared.file_participant_source</code></li>
<li><code>fabricops_kit.pipeline.shared.freshness_check_core</code></li>
<li><code>fabricops_kit.pipeline.shared.get_current_freshness_evidence</code></li>
<li><code>fabricops_kit.pipeline.shared.load_table_guardrail_rules</code></li>
<li><code>fabricops_kit.pipeline.shared.merge_catalogue_assets</code></li>
<li><code>fabricops_kit.pipeline.shared.observation_rows</code></li>
<li><code>fabricops_kit.pipeline.shared.observe_full_source</code></li>
<li><code>fabricops_kit.pipeline.shared.participant_id</code></li>
<li><code>fabricops_kit.pipeline.shared.persist_file_catalogue</code></li>
<li><code>fabricops_kit.pipeline.shared.persist_pipeline_run</code></li>
<li><code>fabricops_kit.pipeline.shared.persistence_permitted</code></li>
<li><code>fabricops_kit.pipeline.shared.pipeline_guardrail_types</code></li>
<li><code>fabricops_kit.pipeline.shared.pipeline_physical_bindings</code></li>
<li><code>fabricops_kit.pipeline.shared.pipeline_profiling_policy</code></li>
<li><code>fabricops_kit.pipeline.shared.pipeline_record_content</code></li>
<li><code>fabricops_kit.pipeline.shared.pipeline_run_row</code></li>
<li><code>fabricops_kit.pipeline.shared.prepare_pipeline_execution</code></li>
<li><code>fabricops_kit.pipeline.shared.print_guardrail_result</code></li>
<li><code>fabricops_kit.pipeline.shared.print_pipeline_contract</code></li>
<li><code>fabricops_kit.pipeline.shared.processing_state_path</code></li>
<li><code>fabricops_kit.pipeline.shared.processing_state_schema</code></li>
<li><code>fabricops_kit.pipeline.shared.profile_presentation_html</code></li>
<li><code>fabricops_kit.pipeline.shared.profiling_completion_history</code></li>
<li><code>fabricops_kit.pipeline.shared.profiling_context_key</code></li>
<li><code>fabricops_kit.pipeline.shared.profiling_due</code></li>
<li><code>fabricops_kit.pipeline.shared.publish_profile_sample</code></li>
<li><code>fabricops_kit.pipeline.shared.read_file_participant</code></li>
<li><code>fabricops_kit.pipeline.shared.read_processing_state</code></li>
<li><code>fabricops_kit.pipeline.shared.record_profiling_outcome</code></li>
<li><code>fabricops_kit.pipeline.shared.record_table_observation</code></li>
<li><code>fabricops_kit.pipeline.shared.resolve_catalogue_table_identity</code></li>
<li><code>fabricops_kit.pipeline.shared.resolve_file_participant</code></li>
<li><code>fabricops_kit.pipeline.shared.resolve_incremental_source_scope</code></li>
<li><code>fabricops_kit.pipeline.shared.resolve_physical_table_identity</code></li>
<li><code>fabricops_kit.pipeline.shared.resolve_pipeline_data_contract</code></li>
<li><code>fabricops_kit.pipeline.shared.resolve_profiled_columns</code></li>
<li><code>fabricops_kit.pipeline.shared.retain_checked_source</code></li>
<li><code>fabricops_kit.pipeline.shared.row_hash_expression</code></li>
<li><code>fabricops_kit.pipeline.shared.row_hash_totals</code></li>
<li><code>fabricops_kit.pipeline.shared.run_orchestration_stage</code></li>
<li><code>fabricops_kit.pipeline.shared.schedule_file_profiling</code></li>
<li><code>fabricops_kit.pipeline.shared.schedule_table_profiling</code></li>
<li><code>fabricops_kit.pipeline.shared.schema_check_core</code></li>
<li><code>fabricops_kit.pipeline.shared.select_sample_rows</code></li>
<li><code>fabricops_kit.pipeline.shared.select_table_guardrail_rule</code></li>
<li><code>fabricops_kit.pipeline.shared.sensitivity_presentation</code></li>
<li><code>fabricops_kit.pipeline.shared.skip_table_profiling</code></li>
<li><code>fabricops_kit.pipeline.shared.source_drift_investigation_query</code></li>
<li><code>fabricops_kit.pipeline.shared.source_drift_requires_intervention</code></li>
<li><code>fabricops_kit.pipeline.shared.source_observation_run_id</code></li>
<li><code>fabricops_kit.pipeline.shared.source_snapshot_context</code></li>
<li><code>fabricops_kit.pipeline.shared.source_snapshot_projection</code></li>
<li><code>fabricops_kit.pipeline.shared.table_catalogue_observation</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_freshness_parameters</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_grain_parameters</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_pipeline_id</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_pipeline_profiling</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_pipeline_run</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_source_drift_configuration</code></li>
<li><code>fabricops_kit.pipeline.shared.validated_pipeline_processing</code></li>
<li><code>fabricops_kit.pipeline.shared.validated_processing</code></li>
<li><code>fabricops_kit.pipeline.shared.write_guardrail_result_row</code></li>
<li><code>fabricops_kit.pipeline.shared.writer_scheduled_refresh</code></li>
</ul>


</details>
