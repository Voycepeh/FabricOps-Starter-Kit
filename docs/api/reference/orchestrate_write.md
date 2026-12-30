# `orchestrate_write`

<p class="reference-catalogue-item-meta reference-catalogue-item-badges reference-lifecycle-badges">
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-live reference-lifecycle-chip-prominent">Live</span>
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-live reference-lifecycle-chip-prominent">Live since 0.2.5</span>
</p>

> This function is part of the supported FabricOps public contract. Changes to its signature, behaviour, public export, or Live-critical dependencies require Live-contract review.

Run the observable standard governed target lifecycle.

<p class="reference-catalogue-item-meta reference-catalogue-item-badges">
<span class="reference-chip">02_pipeline</span>
<span class="reference-chip">02A_full_refresh_demo</span>
<span class="reference-chip">02B_incremental_append_demo</span>
<span class="reference-chip">02C_scd_demo</span>
</p>

## Usage notes

Use for the normal governed publication path after project PySpark transformation.


## Example usage

<div class="reference-example-usage" markdown="1">

```python
result = orchestrate_write(transformed_df, store="Silver", schema="demo", table_name="orders", write_mode="overwrite")
```

</div>


<details class="reference-signature-details" markdown="1">
<summary>Signature</summary>

## Signature

<div class="reference-api-definition" markdown="1">

```python
def orchestrate_write(
    dataframe: Any,
    *,
    store: str,
    schema: str | None=None,
    table_name: str | None=None,
    write_mode: str,
    write_parameters: dict[str, Any] | None=None,
    partition_by: str | list[str] | tuple[str, ...] | None=None,
    repartition_by: int | str | list[int | str] | tuple[int | str, ...] | None=None,
    existing_mapping=None,
    verbose: bool=False,
    dq_diagnostics: str='sample',
    relative_path: str | None=None,
    file_format: str | None=None,
    write_options: dict[str, Any] | None=None,
) -> dict[str, Any]:
```

</div>

</details>

## Parameters

Required describes the Python signature. An optional parameter may still be needed for the selected mode or identity form; see its description. `—` means no signature default.

<div class="reference-input-table" markdown="1">

| Parameter | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `dataframe` | `Any` | Yes | `—` | Transformed Spark DataFrame; Sensitive Data treatment prepares the input. |
| `store` | `str` | Yes | `—` | Configured target store key. |
| `schema` | `str \| None` | No | `None` | Explicit physical table schema; pass None for a schemaless store or omit for files. |
| `table_name` | `str \| None` | No | `None` | Physical target table name; omit for file destinations. |
| `write_mode` | `str` | Yes | `—` | Table strategies: overwrite, append_all, append_new_only, scd1, scd2, captured exactly by Pipeline Activation. File modes: overwrite, append_all. |
| `write_parameters` | `dict[str, Any] \| None` | No | `None` | Strategy parameters including SCD key_columns and SCD2 effective_column. |
| `partition_by` | `str \| list[str] \| tuple[str, ...] \| None` | No | `None` | Physical Delta columns for Lakehouse overwrite, append_all or append_new_only. Names must exist and match the existing layout in order. Files, Warehouse and SCD writes reject this option. DATE columns retain their type. For append_new_only, FabricOps limits hash comparison to up to 64 incoming partition combinations when managed Delta history proves the partition keys are covered by the hash. Otherwise it compares against all hashes. |
| `repartition_by` | `int \| str \| list[int \| str] \| tuple[int \| str, ...] \| None` | No | `None` | Spark shuffle count or columns for simple table writes. A leading count is optional, for example (64, "event_date"). File exports accept a positive integer count only and apply this before staging: small output coalesces to one file; distributed overflow and append_all preserve the requested partition count. |
| `existing_mapping` | `object` | No | `None` | Caller-managed Sensitive Data mapping; incompatible with a configured vault. Existing assignments are reused. The returned sensitive_result.support_mapping remains caller-owned; persist it only in persistent workflows, then unpersist() its cache after consumption. A configured restricted mapping store is read-only during Dry Run and reused/updated during persistent writes. Failures release the cache. |
| `verbose` | `bool` | No | `False` | Print concise stages outside rich notebooks when True; rich output avoids duplicate console progress. |
| `dq_diagnostics` | `str` | No | `'sample'` | Exact metrics with bounded samples, no samples or lazy full violations. |
| `relative_path` | `str \| None` | No | `None` | Exact destination beneath the configured Lakehouse Files area. |
| `file_format` | `str \| None` | No | `None` | Required with relative_path. JSON is newline-delimited. |
| `write_options` | `dict[str, Any] \| None` | No | `None` | Spark file writer options. Cannot override destination, mode or layout. |

</div>

## Advanced examples

<div class="reference-example-usage" markdown="1">

```python
result = orchestrate_write(dataframe=final_df, store="Silver",
    relative_path="Exports/orders.parquet", file_format="parquet", write_mode="overwrite")
result = orchestrate_write(summary_df, store="Gold", schema="demo",
    table_name="customer_summary", write_mode="overwrite")
```

</div>

## Returns

dict
    Final prepared Write input under ``dataframe``, selected contract, execution identity, validation results,
    write metrics, publication state and profiling outcome. File writes report
    the full profiled input count as rows committed after successful publication;
    bounded or unavailable profiles leave it unknown. Successful file writes
    register their write mode, writer notebook and discovered schedule in
    METADATA_DATA_CATALOGUE. Per-source
    Source Drift results remain under ``source_drift_results``; the independent
    pipeline decision is under ``source_drift_decision``. Dry Run returns
    processing diagnostics without publication; persistent modes return the
    actual publication outcome. The DataFrame includes Sensitive Data treatment,
    row hash and target audit columns, plus SCD2 lifecycle columns where applicable.
    Append New Only returns only rows submitted for insertion. SCD previews
    represent processing input, not the reconstructed post-merge destination.
    Persistent modes return an eagerly materialized, caller-owned snapshot of
    the exact physical writer input. It remains inspectable after publication;
    call ``result["dataframe"].unpersist()`` when inspection is complete.
    A configured Spark checkpoint directory enables a recoverable snapshot;
    use shared storage with business-data permissions and appropriate retention.
    Without that configuration the snapshot is local to Spark executors and
    cannot recover from lost checkpoint blocks. Re-read a committed target
    for later inspection rather than repeating its Write.
    Persistent file results likewise return the frozen writer input; Dry Run
    returns the supplied DataFrame without table preparation. File results
    include table_id, asset_type=FILE, resolved_path and filesystem write_metrics.
    File output_layout, overflow_occurred and overflow_reason describe the actual
    publication and are retained in file_write_parameters_json on the operation.
    Dry Run leaves actual layout and overflow unknown (None) and returns a
    publication_status=not_published because it does not stage or publish output.
    ``rows_committed`` measures this attempt; ``total_target_rows`` is the
    destination total where profiling provides it.

Raises RuntimeError when no pipeline is active or a persistent stage fails, and
ValueError for an invalid operation or inconsistent approved configuration.

## Raises / Errors

Not documented yet

## Behavior and scope

<div class="reference-docstring-intro" markdown="1">

Define the dataframe, destination, write_mode and processing parameters.
Select either store/schema/table_name for tables or store/relative_path/file_format
for Lakehouse Files. File modes are overwrite and append_all;
Append New Only and SCD strategies are table-only.
Files support Dry Run and Ungoverned; Governed file targets fail closed because
current Pipeline Promotion authorizes only file Reads. Files reuse their existing identity as the common metadata table_id;
asset_type=FILE distinguishes them from tables. Table Contracts do not apply. Protected file destinations and overlapping
folders remain blocked in Ungoverned mode. Incremental checkpoint publication
is table-only; file writes require Full Read sources.

File profiling uses the supplied DataFrame and setup_pipeline settings.
Successful publication persists typed file snapshots in
METADATA_DATA_PROFILED and METADATA_DATA_PROFILED_FREQUENCY, using common
Table IDs and deterministic Column IDs; Dry Run stays in memory. File overwrite profiles
its supplied input before publication so lazy reads of the target remain valid.
A bounded profile cannot
establish complete row counts.
File overwrite attempts one physical file and automatically overflows above
internal limits of 1,000,000 rows or 100,000,000 encoded bytes (100 MB), keeping
every row at the exact requested path. append_all always uses a dataset folder.
These are internal safety limits, not Microsoft OneLake limits. CSV/JSON
overwrite exports are uncompressed; Parquet retains internal compression.
Stable, deterministic input is required across count, staging and fallback
actions. Size checks never bound executor memory; unrelated failures propagate.
See write_lakehouse_file for nontransactional publication and recovery caveats.
File options, physical location, publication status and available filesystem
metrics are retained in METADATA_PIPELINE_RUN operations. File targets do not
receive table audit columns, row hashes or SCD processing. Successful file Writes register FILE target
participation in METADATA_PIPELINE_RUN.operations and the selector in METADATA_DATA_CATALOGUE.
A successful file Write leaves the pipeline open for finalize_pipeline().
All reads registered in this execution are associated with this target as
pipeline participants, not proven transformation dependencies. File participation
is returned in source_assets as typed table_id/asset_type references and retained
in the same form in Run operations with the execution Run ID. Each prepared Write
also captures a bounded Catalyst dependency graph in operations[].lineage, with
source-column identities, expression/operator steps and per-output coverage.
This graph describes the Write input; retained append/SCD target rows are outside
its scope. Opaque Python/pandas boundaries and unsupported plans are explicit
gaps. Introspection failure never blocks publication. Dry Run evaluates
processing and applicable Guardrails without publishing or committing metadata.
Ungoverned writes without contract checks but cannot target an already governed
table. Governed requires activated contracts, ownership and a pinned revision.
Advanced repartitioning, Sensitive Data mapping and DQ diagnostics remain
available. The result includes publication metrics and Guardrail diagnostics.
Every attempted Write is recorded in METADATA_PIPELINE_RUN.operations;
known table publication status survives later operation or notebook failure.
A successful Write does not imply successful completion of the notebook.

In Full mode Dry Run profiles the prepared DataFrame without publishing the target.
For Data Sensitivity Assessment, profile_result identifies the coverage and subject.
Fresh Overwrite can profile the frozen writer input. Append, SCD and
recovery defer physical-table profiling to an explicit profile_table call.
Statistics on eligible inputs are
bounded only by setup_pipeline(profiling_max_rows=...).
Pipeline-owned settings apply independently of selected Contracts; Dry Run observations
do not consume persisted schedules. Guardrail checks run regardless
of profiling eligibility.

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

</div>

## See also

No related guides documented.

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/pipeline/orchestrate_write.py:45`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/pipeline/orchestrate_write.py#L45-L438">View on GitHub</a>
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
| Live-critical dependencies | 388 |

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
<li><code>fabricops_kit.io.shared._drop_warehouse_stage_best_effort</code></li>
<li><code>fabricops_kit.io.shared._join_lakehouse_area_path</code></li>
<li><code>fabricops_kit.io.shared._normalize_schema_name</code></li>
<li><code>fabricops_kit.io.shared._normalize_table_name</code></li>
<li><code>fabricops_kit.io.shared._quoted_warehouse_identifier</code></li>
<li><code>fabricops_kit.io.shared._require_fabric_connector</code></li>
<li><code>fabricops_kit.io.shared._resolve_lakehouse_schema</code></li>
<li><code>fabricops_kit.io.shared._resolve_lakehouse_table_path</code></li>
<li><code>fabricops_kit.io.shared._run_file</code></li>
<li><code>fabricops_kit.io.shared._validate_lakehouse_store</code></li>
<li><code>fabricops_kit.io.shared._validate_relative_path</code></li>
<li><code>fabricops_kit.io.shared._validate_warehouse_store</code></li>
<li><code>fabricops_kit.io.shared._warehouse_column_list</code></li>
<li><code>fabricops_kit.io.shared._warehouse_null_safe_difference</code></li>
<li><code>fabricops_kit.io.shared.committed_run_frame</code></li>
<li><code>fabricops_kit.io.shared.execute_warehouse_processing</code></li>
<li><code>fabricops_kit.io.shared.execute_warehouse_sql</code></li>
<li><code>fabricops_kit.io.shared.get_spark_session</code></li>
<li><code>fabricops_kit.io.shared.lakehouse_file_filesystem</code></li>
<li><code>fabricops_kit.io.shared.measure_selected_file_bytes</code></li>
<li><code>fabricops_kit.io.shared.read_delta_path</code></li>
<li><code>fabricops_kit.io.shared.read_warehouse_synapsesql</code></li>
<li><code>fabricops_kit.io.shared.repartition_dataframe_for_write</code></li>
<li><code>fabricops_kit.io.shared.replace_confirmed_run_file</code></li>
<li><code>fabricops_kit.io.shared.resolve_configured_file_path</code></li>
<li><code>fabricops_kit.io.shared.resolve_configured_lakehouse_table</code></li>
<li><code>fabricops_kit.io.shared.resolve_configured_warehouse_table</code></li>
<li><code>fabricops_kit.io.shared.resolve_lakehouse_file_location</code></li>
<li><code>fabricops_kit.io.shared.resolve_lakehouse_file_path</code></li>
<li><code>fabricops_kit.io.shared.resolve_lakehouse_table_location</code></li>
<li><code>fabricops_kit.io.shared.resolve_store</code></li>
<li><code>fabricops_kit.io.shared.resolve_warehouse_name</code></li>
<li><code>fabricops_kit.io.shared.resolve_warehouse_table_location</code></li>
<li><code>fabricops_kit.io.shared.retry_delta_metadata</code></li>
<li><code>fabricops_kit.io.shared.split_repartition</code></li>
<li><code>fabricops_kit.io.shared.validate_dataframe_writer</code></li>
<li><code>fabricops_kit.io.shared.validate_file_write</code></li>
<li><code>fabricops_kit.io.shared.validate_metadata_merge</code></li>
<li><code>fabricops_kit.io.shared.validate_metadata_primary_key</code></li>
<li><code>fabricops_kit.io.shared.write_delta_path</code></li>
<li><code>fabricops_kit.io.shared.write_metadata_frame</code></li>
<li><code>fabricops_kit.io.shared.write_warehouse_synapsesql</code></li>
<li><code>fabricops_kit.io.write_lakehouse_file._publish_staged</code></li>
<li><code>fabricops_kit.io.write_lakehouse_file._result</code></li>
<li><code>fabricops_kit.pipeline.check_dq.check_dq</code></li>
<li><code>fabricops_kit.pipeline.check_schema.check_schema</code></li>
<li><code>fabricops_kit.pipeline.check_sensitive_data.check_sensitive_data</code></li>
<li><code>fabricops_kit.pipeline.orchestrate_write._publication_handoff</code></li>
<li><code>fabricops_kit.pipeline.orchestrate_write._write_file</code></li>
<li><code>fabricops_kit.pipeline.orchestrate_write._write_metrics</code></li>
<li><code>fabricops_kit.pipeline.pipeline_write._check_delta_layout</code></li>
<li><code>fabricops_kit.pipeline.pipeline_write._persist_target_processing</code></li>
<li><code>fabricops_kit.pipeline.pipeline_write._record_recovered_metrics</code></li>
<li><code>fabricops_kit.pipeline.pipeline_write._source_table_ids</code></li>
<li><code>fabricops_kit.pipeline.pipeline_write._target_has_rows</code></li>
<li><code>fabricops_kit.pipeline.pipeline_write._warehouse_target_exists</code></li>
<li><code>fabricops_kit.pipeline.pipeline_write._write_scope</code></li>
<li><code>fabricops_kit.pipeline.pipeline_write.pipeline_write</code></li>
<li><code>fabricops_kit.pipeline.resolve_table_id.resolve_table_id</code></li>
<li><code>fabricops_kit.pipeline.shared._actual_schema</code></li>
<li><code>fabricops_kit.pipeline.shared._apply_bypass_post_review_warning</code></li>
<li><code>fabricops_kit.pipeline.shared._apply_token_mapping</code></li>
<li><code>fabricops_kit.pipeline.shared._audit_literal_columns</code></li>
<li><code>fabricops_kit.pipeline.shared._automatic_frequency_columns</code></li>
<li><code>fabricops_kit.pipeline.shared._bucket_column</code></li>
<li><code>fabricops_kit.pipeline.shared._build_token_mapping</code></li>
<li><code>fabricops_kit.pipeline.shared._canonical_dq_rule_type</code></li>
<li><code>fabricops_kit.pipeline.shared._canonical_profiled_dataframe</code></li>
<li><code>fabricops_kit.pipeline.shared._catalogue_columns</code></li>
<li><code>fabricops_kit.pipeline.shared._catalogue_value</code></li>
<li><code>fabricops_kit.pipeline.shared._collect_pipeline_metadata_rows</code></li>
<li><code>fabricops_kit.pipeline.shared._compact_profile</code></li>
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
<li><code>fabricops_kit.pipeline.shared._evaluate_dq_rules</code></li>
<li><code>fabricops_kit.pipeline.shared._file_assessment_reference</code></li>
<li><code>fabricops_kit.pipeline.shared._file_profiling_event</code></li>
<li><code>fabricops_kit.pipeline.shared._format_value</code></li>
<li><code>fabricops_kit.pipeline.shared._frequency_metadata_dataframe</code></li>
<li><code>fabricops_kit.pipeline.shared._guardrail_schema_check_base</code></li>
<li><code>fabricops_kit.pipeline.shared._guardrail_workspace_fields</code></li>
<li><code>fabricops_kit.pipeline.shared._has_committed_hash_validation</code></li>
<li><code>fabricops_kit.pipeline.shared._hash_validation_payload</code></li>
<li><code>fabricops_kit.pipeline.shared._is_active_guardrail_rule</code></li>
<li><code>fabricops_kit.pipeline.shared._key_candidate_evidence</code></li>
<li><code>fabricops_kit.pipeline.shared._key_candidate_payload</code></li>
<li><code>fabricops_kit.pipeline.shared._lineage_ancestors</code></li>
<li><code>fabricops_kit.pipeline.shared._lineage_graph</code></li>
<li><code>fabricops_kit.pipeline.shared._lineage_tracker</code></li>
<li><code>fabricops_kit.pipeline.shared._load_active_dq_rules</code></li>
<li><code>fabricops_kit.pipeline.shared._managed_write_head</code></li>
<li><code>fabricops_kit.pipeline.shared._mask_column</code></li>
<li><code>fabricops_kit.pipeline.shared._merge_pipeline_run_row</code></li>
<li><code>fabricops_kit.pipeline.shared._merge_source_observation_records</code></li>
<li><code>fabricops_kit.pipeline.shared._metadata_hash</code></li>
<li><code>fabricops_kit.pipeline.shared._native_notebook_display</code></li>
<li><code>fabricops_kit.pipeline.shared._normalize_datatype</code></li>
<li><code>fabricops_kit.pipeline.shared._normalize_dq_severity</code></li>
<li><code>fabricops_kit.pipeline.shared._orchestration_status</code></li>
<li><code>fabricops_kit.pipeline.shared._parameters</code></li>
<li><code>fabricops_kit.pipeline.shared._parse_parameters</code></li>
<li><code>fabricops_kit.pipeline.shared._parse_rule_parameters</code></li>
<li><code>fabricops_kit.pipeline.shared._partition_hashes</code></li>
<li><code>fabricops_kit.pipeline.shared._persist_grain_candidates</code></li>
<li><code>fabricops_kit.pipeline.shared._persist_profile_observation</code></li>
<li><code>fabricops_kit.pipeline.shared._pipeline_run_publication_content</code></li>
<li><code>fabricops_kit.pipeline.shared._pipeline_write_state_records</code></li>
<li><code>fabricops_kit.pipeline.shared._possible_grain_keys</code></li>
<li><code>fabricops_kit.pipeline.shared._processing_state_id</code></li>
<li><code>fabricops_kit.pipeline.shared._processing_state_rows</code></li>
<li><code>fabricops_kit.pipeline.shared._profile_column_expr</code></li>
<li><code>fabricops_kit.pipeline.shared._profile_operation_dataframe</code></li>
<li><code>fabricops_kit.pipeline.shared._profile_snapshot_id</code></li>
<li><code>fabricops_kit.pipeline.shared._publication_receipt</code></li>
<li><code>fabricops_kit.pipeline.shared._publication_value</code></li>
<li><code>fabricops_kit.pipeline.shared._read_pipeline_run_rows</code></li>
<li><code>fabricops_kit.pipeline.shared._record_source_drift_result</code></li>
<li><code>fabricops_kit.pipeline.shared._replace_frequency_rows</code></li>
<li><code>fabricops_kit.pipeline.shared._replace_snapshot_rows</code></li>
<li><code>fabricops_kit.pipeline.shared._row_to_dict</code></li>
<li><code>fabricops_kit.pipeline.shared._rule_review_status</code></li>
<li><code>fabricops_kit.pipeline.shared._scalar_frequency_columns</code></li>
<li><code>fabricops_kit.pipeline.shared._select_rule</code></li>
<li><code>fabricops_kit.pipeline.shared._select_table_guardrail_rule</code></li>
<li><code>fabricops_kit.pipeline.shared._selected_frequency_columns</code></li>
<li><code>fabricops_kit.pipeline.shared._sensitivity_reasons</code></li>
<li><code>fabricops_kit.pipeline.shared._show_previous_table_profile</code></li>
<li><code>fabricops_kit.pipeline.shared._spark_profile_key_candidates</code></li>
<li><code>fabricops_kit.pipeline.shared._spark_sql_helpers</code></li>
<li><code>fabricops_kit.pipeline.shared._sql_identifier</code></li>
<li><code>fabricops_kit.pipeline.shared._sql_string</code></li>
<li><code>fabricops_kit.pipeline.shared._stage_catalogue_profile_retry</code></li>
<li><code>fabricops_kit.pipeline.shared._string_value</code></li>
<li><code>fabricops_kit.pipeline.shared._summarize_dq_guardrail</code></li>
<li><code>fabricops_kit.pipeline.shared._table_assessment_reference</code></li>
<li><code>fabricops_kit.pipeline.shared._target_hash_version</code></li>
<li><code>fabricops_kit.pipeline.shared._validate_dq_rules</code></li>
<li><code>fabricops_kit.pipeline.shared._validate_observation_records</code></li>
<li><code>fabricops_kit.pipeline.shared._validate_processing_state_schema</code></li>
<li><code>fabricops_kit.pipeline.shared._validate_token_mapping</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_columns</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_frequency_query</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_profile_dataframes</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_profile_key_candidates</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_statistical_query</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_type_name</code></li>
<li><code>fabricops_kit.pipeline.shared._watermark_timestamp</code></li>
<li><code>fabricops_kit.pipeline.shared.add_row_hash</code></li>
<li><code>fabricops_kit.pipeline.shared.add_target_audit_fields</code></li>
<li><code>fabricops_kit.pipeline.shared.annotate_profile_sensitivity</code></li>
<li><code>fabricops_kit.pipeline.shared.assess_pipeline_profile</code></li>
<li><code>fabricops_kit.pipeline.shared.bridge_write_snapshot</code></li>
<li><code>fabricops_kit.pipeline.shared.build_frequency_distribution_dataframe</code></li>
<li><code>fabricops_kit.pipeline.shared.build_pipeline_audit_fields</code></li>
<li><code>fabricops_kit.pipeline.shared.build_profile_dataframe</code></li>
<li><code>fabricops_kit.pipeline.shared.build_profile_presentation_rows</code></li>
<li><code>fabricops_kit.pipeline.shared.canonical_pipeline_json</code></li>
<li><code>fabricops_kit.pipeline.shared.capture_data_sample</code></li>
<li><code>fabricops_kit.pipeline.shared.capture_profile_presentation</code></li>
<li><code>fabricops_kit.pipeline.shared.capture_write_lineage</code></li>
<li><code>fabricops_kit.pipeline.shared.catalogue_authored_processing</code></li>
<li><code>fabricops_kit.pipeline.shared.check_dq_runtime</code></li>
<li><code>fabricops_kit.pipeline.shared.check_sensitive_data_rules</code></li>
<li><code>fabricops_kit.pipeline.shared.commit_pipeline_write_success</code></li>
<li><code>fabricops_kit.pipeline.shared.contract_guardrail_rows</code></li>
<li><code>fabricops_kit.pipeline.shared.current_pipeline_session</code></li>
<li><code>fabricops_kit.pipeline.shared.display_profile_presentations</code></li>
<li><code>fabricops_kit.pipeline.shared.display_table_identity</code></li>
<li><code>fabricops_kit.pipeline.shared.dq_tolerance_parameter</code></li>
<li><code>fabricops_kit.pipeline.shared.evaluate_pipeline_source_drift</code></li>
<li><code>fabricops_kit.pipeline.shared.execute_lakehouse_processing</code></li>
<li><code>fabricops_kit.pipeline.shared.execute_table_profile</code></li>
<li><code>fabricops_kit.pipeline.shared.execution_result</code></li>
<li><code>fabricops_kit.pipeline.shared.file_binding_source</code></li>
<li><code>fabricops_kit.pipeline.shared.file_participant_source</code></li>
<li><code>fabricops_kit.pipeline.shared.filter_unpublished_rows</code></li>
<li><code>fabricops_kit.pipeline.shared.incremental_publication_scopes</code></li>
<li><code>fabricops_kit.pipeline.shared.load_table_guardrail_rules</code></li>
<li><code>fabricops_kit.pipeline.shared.materialize_pipeline_write_snapshot</code></li>
<li><code>fabricops_kit.pipeline.shared.merge_catalogue_assets</code></li>
<li><code>fabricops_kit.pipeline.shared.observation_rows</code></li>
<li><code>fabricops_kit.pipeline.shared.participant_id</code></li>
<li><code>fabricops_kit.pipeline.shared.partition_hash_signature</code></li>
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
<li><code>fabricops_kit.pipeline.shared.record_pipeline_publication</code></li>
<li><code>fabricops_kit.pipeline.shared.record_profiling_outcome</code></li>
<li><code>fabricops_kit.pipeline.shared.resolve_catalogue_table_identity</code></li>
<li><code>fabricops_kit.pipeline.shared.resolve_file_participant</code></li>
<li><code>fabricops_kit.pipeline.shared.resolve_file_write_participant</code></li>
<li><code>fabricops_kit.pipeline.shared.resolve_physical_table_identity</code></li>
<li><code>fabricops_kit.pipeline.shared.resolve_pipeline_data_contract</code></li>
<li><code>fabricops_kit.pipeline.shared.resolve_profiled_columns</code></li>
<li><code>fabricops_kit.pipeline.shared.resolve_scd1_business_columns</code></li>
<li><code>fabricops_kit.pipeline.shared.resolve_scd2_tracked_columns</code></li>
<li><code>fabricops_kit.pipeline.shared.resolve_target_audit_fields</code></li>
<li><code>fabricops_kit.pipeline.shared.retain_checked_source</code></li>
<li><code>fabricops_kit.pipeline.shared.row_hash_expression</code></li>
<li><code>fabricops_kit.pipeline.shared.run_orchestration_stage</code></li>
<li><code>fabricops_kit.pipeline.shared.schedule_file_profiling</code></li>
<li><code>fabricops_kit.pipeline.shared.schedule_table_profiling</code></li>
<li><code>fabricops_kit.pipeline.shared.schema_check_core</code></li>
<li><code>fabricops_kit.pipeline.shared.select_sample_rows</code></li>
<li><code>fabricops_kit.pipeline.shared.select_table_guardrail_rule</code></li>
<li><code>fabricops_kit.pipeline.shared.sensitivity_presentation</code></li>
<li><code>fabricops_kit.pipeline.shared.skip_table_profiling</code></li>
<li><code>fabricops_kit.pipeline.shared.snapshot_pipeline_write_observations</code></li>
<li><code>fabricops_kit.pipeline.shared.source_drift_requires_intervention</code></li>
<li><code>fabricops_kit.pipeline.shared.source_guardrail_results</code></li>
<li><code>fabricops_kit.pipeline.shared.source_observation_run_id</code></li>
<li><code>fabricops_kit.pipeline.shared.stage_pipeline_write_observations</code></li>
<li><code>fabricops_kit.pipeline.shared.table_catalogue_observation</code></li>
<li><code>fabricops_kit.pipeline.shared.tested_contract_identities</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_freshness_parameters</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_grain_parameters</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_pipeline_id</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_pipeline_profiling</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_pipeline_run</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_processing_input</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_source_drift_configuration</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_target_row_hash</code></li>
<li><code>fabricops_kit.pipeline.shared.validated_pipeline_processing</code></li>
<li><code>fabricops_kit.pipeline.shared.validated_processing</code></li>
<li><code>fabricops_kit.pipeline.shared.write_guardrail_result_row</code></li>
<li><code>fabricops_kit.pipeline.shared.writer_scheduled_refresh</code></li>
</ul>


</details>
