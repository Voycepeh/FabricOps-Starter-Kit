# `profile_table`

<p class="reference-catalogue-item-meta reference-catalogue-item-badges reference-lifecycle-badges">
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-live reference-lifecycle-chip-prominent">Live</span>
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-live reference-lifecycle-chip-prominent">Live since 0.2.0</span>
</p>

> This function is part of the supported FabricOps public contract. Changes to its signature, behaviour, public export, or Live-critical dependencies require Live-contract review.

Profile a Spark DataFrame, governed table, or Lakehouse file selection.


## Usage notes

Use for in-memory DataFrame or file profiling, or to persist a governed table profile.


## Example usage

<div class="reference-example-usage" markdown="1">

```python
result = profile_table(dataframe=orders_df)
statistical_profile = result["profile"]
```

</div>


<details class="reference-signature-details" markdown="1">
<summary>Signature</summary>

## Signature

<div class="reference-api-definition" markdown="1">

```python
def profile_table(
    *,
    dataframe=None,
    store: str | None=None,
    schema: str | None=None,
    table_name: str | None=None,
    table_id: str | None=None,
    relative_path: str | None=None,
    file_format: str | None=None,
    read_options: dict[str, Any] | None=None,
    grain_discovery_enabled: bool=False,
    grain_discovery_max_columns: int=3,
    grain_discovery_max_candidates: int=8,
    frequency_columns=None,
    data_sample_enabled: bool=False,
    frequency_enabled: bool=False,
    frequency_top_n: int | None=5,
    frequency_max_distinct_percent: float | None=80.0,
    assess_sensitivity: bool=False,
    sensitivity_options: dict[str, Any] | None=None,
    context=None,
    verbose: bool=True,
):
```

</div>

</details>

## Parameters

Required describes the Python signature. An optional parameter may still be needed for the selected mode or identity form; see its description. `—` means no signature default.

<div class="reference-input-table" markdown="1">

| Parameter | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `dataframe` | `pyspark.sql.DataFrame` | No | `None` | Supply a Spark DataFrame, a physical table identity, or a file selection. A DataFrame supplied with a table identity replaces the physical table read. |
| `store` | `str \| None` | No | `None` | Configured physical store key. Supply with ``table_name`` and optional ``schema``, or with ``relative_path`` and ``file_format`` for Lakehouse files. |
| `schema` | `str \| None` | No | `None` | Physical schema when the configured store uses schemas. |
| `table_name` | `str \| None` | No | `None` | Physical table name. Required with ``store`` when ``table_id`` is omitted. |
| `table_id` | `str \| None` | No | `None` | Canonical governed table identity, mutually exclusive with physical coordinates. |
| `relative_path` | `str \| None` | No | `None` | File, folder, or wildcard selector beneath the configured Lakehouse Files root. File inputs are mutually exclusive with a DataFrame or table identity. |
| `file_format` | `str \| None` | No | `None` | Required with ``relative_path``. Uses the corresponding Lakehouse reader. |
| `read_options` | `dict[str, Any] \| None` | No | `None` | Format-specific reader options. The configured file location and context cannot be overridden. |
| `grain_discovery_enabled` | `bool` | No | `False` | Whether to discover candidate Grain keys for a governed table. False skips discovery queries and preserves saved Catalogue candidates. The caller controls when to enable discovery; no scheduling is applied. This option does not disable contract Grain checks. DataFrame-only profiling does not discover or persist candidates. |
| `grain_discovery_max_columns` | `int` | No | `3` | Maximum columns in a candidate key. 1 checks single columns only; 2 also checks pairs. Must be a positive integer. Wider searches can be costly. |
| `grain_discovery_max_candidates` | `int` | No | `8` | Maximum candidate keys to retain at the smallest valid key width. Must be a positive integer. Discovery stops after enough keys are found; this limit does not cap work when no valid key exists. |
| `frequency_columns` | `sequence of str` | No | `None` | Columns to frequency profile. ``None`` automatically selects eligible scalar columns; an empty sequence skips frequency profiling. |
| `data_sample_enabled` | `bool` | No | `False` | Publish a bounded eight-row Metadata sample with a successful Standard profile when snapshot identity is safe. Disabled pending workload verification. Unsupported paths record an omission; no sample-size setting is exposed. Raw sensitive values may be retained in METADATA_DATA_SAMPLE. Configure scoped sample-table access before opting in. Capture failures are isolated. |
| `frequency_enabled` | `bool` | No | `False` | Whether to calculate frequency distributions for this call. False skips all frequency columns. The caller controls when to enable frequency profiling. |
| `frequency_top_n` | `int \| None` | No | `5` | Ranked values to retain per frequency column. ``None`` retains all. |
| `frequency_max_distinct_percent` | `float \| None` | No | `80.0` | Maximum distinct-per-non-null percentage for automatically selected columns. ``None`` disables the cardinality filter. |
| `assess_sensitivity` | `bool` | No | `False` | Include advisory column and dataset classifications, PII findings, minimum handling and any review flags. Uses the profile from this call. |
| `sensitivity_options` | `dict[str, Any] \| None` | No | `None` | Optional assessment settings. Supported keys are ``description``, ``column_definitions``, ``target_classification``, ``sensitive_linkage``, ``show_policy``, ``use_ai``, ``scan_values``, and ``ai_sample_values``. Column definitions map names to descriptions or objects with a description and category. Categories describe meaning; only explicit Governance mappings assign protection. Without authority or AI, unfamiliar meanings remain unresolved. ``scan_values=True`` uses a supplied DataFrame for extra local checks. ``use_ai=True`` applies the versioned assessment skill and requires an approved and configured endpoint. Teaching examples are not classification rules. ``ai_sample_values=True`` requires explicit Governance permission for the AI endpoint and value use. It reads the exact matching Metadata sample; it never collects source rows for AI. Never enabled by default. |
| `context` | `dict` | No | `None` | Explicit pipeline context; Dry Run returns profiles without persistence. |
| `verbose` | `bool` | No | `True` | Expand the PROFILE execution summary when True. Statistical results display automatically even when False. With sensitivity assessment enabled, show the dataset classification and its reasons first, then add classifications, minimum handling and assessment reasons to the statistical table. |

</div>

## Advanced examples

<div class="reference-example-usage" markdown="1">

Profile an arbitrary DataFrame without persistence:

```python
result = profile_table(dataframe=raw_df)
statistical_profile = result["profile"]
frequencies = result["frequency_profile"]
```

Profile a governed complete physical table without knowing its store kind:

```python
result = profile_table(store="Bronze", schema="dbo", table_name="orders")
```

Profile a CSV selection without writing profiling metadata:

```python
result = profile_table(store="Bronze", relative_path="incoming/orders.csv", file_format="csv")
```

Profile and assess a table in the same call:

```python
result = profile_table(store="Bronze", schema="dbo", table_name="orders", assess_sensitivity=True)
assessment = result["sensitivity_assessment"]
```

Profile a transformed DataFrame against an explicit governed identity:

```python
result = profile_table(dataframe=transformed_df, table_id=target_table_id)
```

Limit discovery to single columns and pairs, retaining up to two candidates:

```python
result = profile_table(
    table_id=target_table_id,
    grain_discovery_enabled=True,
    grain_discovery_max_columns=2, grain_discovery_max_candidates=2,
)
```

Refresh statistics while retaining saved key candidates and skipping frequency:

```python
result = profile_table(
    table_id=target_table_id,
    grain_discovery_enabled=False, frequency_enabled=False,
)
```

</div>

## Returns

dict
    ``profile`` contains the canonical statistical Spark DataFrame and
    ``frequency_profile`` contains the applicable canonical frequency
    Spark DataFrame, or ``None`` when no columns were selected. Governed
    ``profile`` rows additionally contain persisted snapshot identities
    and audit fields. When a table identity or file selector is supplied, ``profile_scope``,
    ``profiling_max_rows`` and ``assessment_reference`` identify the coverage,
    limit and subject for Data Sensitivity Assessment. When a physical
    Lakehouse read can be pinned, ``delta_version`` identifies the version
used to calculate the profile. ``delta_table_id`` additionally identifies
the Delta table when available, distinguishing a recreated table from its
predecessor even when version numbers match.
    ``sensitivity_assessment`` is present when requested.
    With sample publication enabled, ``data_sample`` contains only its Metadata
    reference, status and omission/failure reason; raw rows are stored separately.

### Return interpretation

Use result["profile"] for statistical rows and result["frequency_profile"] for selected frequency distributions. Governed table rows include snapshot identities and audit fields. Direct file profiles include the FILE asset reference and selection scope.

## Raises / Errors

ValueError
    If identity inputs conflict or are incomplete, neither a DataFrame nor
    identity is supplied, frequency settings or discovery limits are invalid, or the resolved
    store is unsupported.
RuntimeError
    If a governed metadata write requires unavailable Delta support.

### Common failure causes

- Supply a DataFrame, complete table identity, or complete file selection. File and table selectors are mutually exclusive.
- Selected frequency columns must exist. frequency_top_n limits retained values, not grouping cost.
- Governed profiling requires configured metadata routing, write permission, and Delta support.

## Notes

<div class="reference-docstring-notes" markdown="1">

Statistical results display automatically using native Fabric notebook display
when available, with an HTML table fallback. Sensitivity assessment adds
column classifications to the statistical preview after an advisory summary;
no manual display call is needed. The preview contains at most 100
column rows and 120 characters per text cell; returned DataFrames are complete.
Coverage is labelled as a complete table, supplied DataFrame, or bounded
selection, with Dry Run identified separately. Display failures do not fail
successful profiling. Grain discovery and frequency remain opt-in.

The result also includes ``row_count``, reused from an existing aggregate
when available (None otherwise). No additional Spark job is run for this
metric. It describes the profiled dataset, not rows committed by a writer.

</div>

## Behavior and scope

<div class="reference-docstring-intro" markdown="1">

Spark is resolved automatically from the existing execution session (or the
supplied DataFrame). No session is created; Spark-dependent work raises
``RuntimeError`` when no session is available.

FabricOps calculates the canonical statistical profile and, when enabled,
frequency distribution close to the data. Supplied DataFrames and physical
Lakehouse tables use PySpark; physical Warehouse tables use SQL pushdown for
the calculations while normalizing reported ``DATA_TYPE`` values to the
canonical PySpark schema vocabulary used by downstream schema and Guardrail
checks. An identity may be supplied as a
canonical ``table_id`` or as ``store``, optional ``schema``, and
``table_name``. When an identity is present, FabricOps associates the
result with that governed table and persists Catalogue, profile, and
frequency metadata. A Lakehouse file selection uses the configured Files
root and returns the file asset identity without writing Catalogue or profile
metadata. A DataFrame supplied on its own is profiled without metadata writes.
Enable sensitivity assessment to evaluate the same profile using the current
policy and applicable Data Contract evidence. The assessment is advisory.

</div>

## See also

- [Pipeline Execution](../../guided-demo/02-build-and-run-etl.md)

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/pipeline/profile_table.py:13`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/pipeline/profile_table.py#L13-L310">View on GitHub</a>
</div>


<details class="reference-implementation-details" markdown="1">
<summary>Maintainer architecture details</summary>

The orchestration performs these mechanical steps:

1. Validate and resolve the optional canonical governed identity.
2. Use the supplied DataFrame exactly, read a physical Lakehouse table into
   Spark, or keep physical Warehouse aggregation in Warehouse SQL.
3. Calculate canonical statistical metrics with the selected backend.
4. Select eligible frequency columns and calculate exact grouped counts,
   including null as a frequency value.
5. When governed, create stable table and column identities, replace rows
   in ``METADATA_DATA_PROFILED`` and
   ``METADATA_DATA_PROFILED_FREQUENCY`` idempotently for the current
   Fabric activity, then update
   ``METADATA_DATA_CATALOGUE``.
6. Return both profiling outputs. DataFrame-only mode performs no metadata
   writes and never invents a ``table_id``.

A retry in the same Fabric activity reuses the snapshot and row identities
and replaces that snapshot rather than appending duplicates. Catalogue is
updated only after both profile components succeed; its table-level
``_activity_id`` and non-null ``last_profiled_at`` identify the completed
snapshot for readers. A same-activity retry first clears that completion
marker. If a later stage fails, snapshot removal is best-effort hygiene:
Catalogue remains authoritative even if cleanup also fails, and the
original profiling error is preserved. A later activity receives a
distinct snapshot identity.

## Contract impact

| Property | Value |
| --- | --- |
| Lifecycle | <span class="reference-chip reference-lifecycle-chip reference-lifecycle-live">Live</span> |
| Live since | 0.2.0 |
| Discontinued in | — |
| Contract classification | Live public function |
| Contract risk | Live |
| Live-critical dependencies | 207 |

### Release history

| Status | Version |
| --- | --- |
| Live | 0.2.0 |
| Live | 0.2.5 |
| Live | 0.3.0 |
| Live | 0.3.1 |
| Live | 0.4.0 |
| Live | 0.4.1 |
| Live | 0.5.0 |
| Live | 0.5.1 |

### Live-critical dependencies

<ul class="reference-compact-list">
<li><code>fabricops_kit.access_scanner.shared.fabric_access_token</code></li>
<li><code>fabricops_kit.access_scanner.shared.request_fabric_json</code></li>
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
<li><code>fabricops_kit.activated_pipeline.shared.resolve_activation_contract</code></li>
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
<li><code>fabricops_kit.config.metadata_schemas._require_catalogue_assets</code></li>
<li><code>fabricops_kit.config.metadata_schemas.audit_schema_fields</code></li>
<li><code>fabricops_kit.config.metadata_schemas.build_metadata_schema</code></li>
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
<li><code>fabricops_kit.config.shared.metadata_timestamp_sort_key</code></li>
<li><code>fabricops_kit.config.shared.normalize_audit_datetime</code></li>
<li><code>fabricops_kit.config.shared.normalize_sensitivity_name</code></li>
<li><code>fabricops_kit.config.shared.read_governance_settings</code></li>
<li><code>fabricops_kit.config.shared.resolve_asset_workspace_name</code></li>
<li><code>fabricops_kit.config.shared.resolve_fabric_context</code></li>
<li><code>fabricops_kit.config.shared.resolve_runtime_context</code></li>
<li><code>fabricops_kit.config.shared.resolve_sensitivity_policy</code></li>
<li><code>fabricops_kit.config.shared.sensitivity_name_matches</code></li>
<li><code>fabricops_kit.config.shared.sensitivity_policy_guide</code></li>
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
<li><code>fabricops_kit.data_contract.shared._metadata_io_context</code></li>
<li><code>fabricops_kit.data_contract.shared._persist_ai_usage</code></li>
<li><code>fabricops_kit.data_contract.shared._scan_sensitivity_values</code></li>
<li><code>fabricops_kit.data_contract.shared._spark_detector</code></li>
<li><code>fabricops_kit.data_contract.shared.assess_dataset_disclosure_risk</code></li>
<li><code>fabricops_kit.data_contract.shared.assess_lineage_protection</code></li>
<li><code>fabricops_kit.data_contract.shared.assess_sensitivity_profile</code></li>
<li><code>fabricops_kit.data_contract.shared.assessment_contract_evidence</code></li>
<li><code>fabricops_kit.data_contract.shared.assessment_profile_evidence</code></li>
<li><code>fabricops_kit.data_contract.shared.assessment_value_signals</code></li>
<li><code>fabricops_kit.data_contract.shared.file_source_identity</code></li>
<li><code>fabricops_kit.data_contract.shared.highest_sensitivity_classification</code></li>
<li><code>fabricops_kit.data_contract.shared.invoke_assessment_ai</code></li>
<li><code>fabricops_kit.data_contract.shared.invoke_fabric_ai</code></li>
<li><code>fabricops_kit.data_contract.shared.load_profile_sample</code></li>
<li><code>fabricops_kit.data_contract.shared.load_sensitivity_assessment_skill</code></li>
<li><code>fabricops_kit.data_contract.shared.normalize_guardrail_action</code></li>
<li><code>fabricops_kit.data_contract.shared.parse_ai_json</code></li>
<li><code>fabricops_kit.data_contract.shared.row_dicts</code></li>
<li><code>fabricops_kit.data_contract.shared.sensitive_data_treatments_for_type</code></li>
<li><code>fabricops_kit.data_contract.shared.sensitivity_policy_fingerprint</code></li>
<li><code>fabricops_kit.data_contract.shared.validate_contract_definitions</code></li>
<li><code>fabricops_kit.data_contract.shared.validate_contract_source</code></li>
<li><code>fabricops_kit.data_contract.shared.validate_grain_contract</code></li>
<li><code>fabricops_kit.data_contract.shared.validate_sensitive_data_parameters</code></li>
<li><code>fabricops_kit.io.shared._build_warehouse_object_name</code></li>
<li><code>fabricops_kit.io.shared._join_lakehouse_area_path</code></li>
<li><code>fabricops_kit.io.shared._normalize_schema_name</code></li>
<li><code>fabricops_kit.io.shared._normalize_table_name</code></li>
<li><code>fabricops_kit.io.shared._resolve_lakehouse_schema</code></li>
<li><code>fabricops_kit.io.shared._resolve_lakehouse_table_path</code></li>
<li><code>fabricops_kit.io.shared._validate_lakehouse_store</code></li>
<li><code>fabricops_kit.io.shared._validate_relative_path</code></li>
<li><code>fabricops_kit.io.shared._validate_warehouse_store</code></li>
<li><code>fabricops_kit.io.shared.get_spark_session</code></li>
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
<li><code>fabricops_kit.pipeline.shared._audit_literal_columns</code></li>
<li><code>fabricops_kit.pipeline.shared._automatic_frequency_columns</code></li>
<li><code>fabricops_kit.pipeline.shared._canonical_profiled_dataframe</code></li>
<li><code>fabricops_kit.pipeline.shared._catalogue_columns</code></li>
<li><code>fabricops_kit.pipeline.shared._delete_profile_snapshot</code></li>
<li><code>fabricops_kit.pipeline.shared._format_value</code></li>
<li><code>fabricops_kit.pipeline.shared._frequency_metadata_dataframe</code></li>
<li><code>fabricops_kit.pipeline.shared._key_candidate_evidence</code></li>
<li><code>fabricops_kit.pipeline.shared._key_candidate_payload</code></li>
<li><code>fabricops_kit.pipeline.shared._metadata_hash</code></li>
<li><code>fabricops_kit.pipeline.shared._persist_grain_candidates</code></li>
<li><code>fabricops_kit.pipeline.shared._persist_profile_observation</code></li>
<li><code>fabricops_kit.pipeline.shared._previous_sensitivity_assessment</code></li>
<li><code>fabricops_kit.pipeline.shared._profile_column_expr</code></li>
<li><code>fabricops_kit.pipeline.shared._profile_percent_expr</code></li>
<li><code>fabricops_kit.pipeline.shared._profile_snapshot_id</code></li>
<li><code>fabricops_kit.pipeline.shared._replace_frequency_rows</code></li>
<li><code>fabricops_kit.pipeline.shared._replace_snapshot_rows</code></li>
<li><code>fabricops_kit.pipeline.shared._row_to_dict</code></li>
<li><code>fabricops_kit.pipeline.shared._scalar_frequency_columns</code></li>
<li><code>fabricops_kit.pipeline.shared._selected_frequency_columns</code></li>
<li><code>fabricops_kit.pipeline.shared._sensitivity_evidence_hash</code></li>
<li><code>fabricops_kit.pipeline.shared._sensitivity_reasons</code></li>
<li><code>fabricops_kit.pipeline.shared._spark_profile_key_candidates</code></li>
<li><code>fabricops_kit.pipeline.shared._sql_identifier</code></li>
<li><code>fabricops_kit.pipeline.shared._sql_string</code></li>
<li><code>fabricops_kit.pipeline.shared._stage_catalogue_profile_retry</code></li>
<li><code>fabricops_kit.pipeline.shared._table_assessment_reference</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_columns</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_frequency_query</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_percentile_query</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_profile_dataframes</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_profile_key_candidates</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_statistical_dataframe</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_statistical_query</code></li>
<li><code>fabricops_kit.pipeline.shared._warehouse_type_name</code></li>
<li><code>fabricops_kit.pipeline.shared.annotate_profile_sensitivity</code></li>
<li><code>fabricops_kit.pipeline.shared.assess_pipeline_profile</code></li>
<li><code>fabricops_kit.pipeline.shared.build_frequency_distribution_dataframe</code></li>
<li><code>fabricops_kit.pipeline.shared.build_pipeline_audit_fields</code></li>
<li><code>fabricops_kit.pipeline.shared.build_profile_dataframe</code></li>
<li><code>fabricops_kit.pipeline.shared.build_profile_presentation_rows</code></li>
<li><code>fabricops_kit.pipeline.shared.canonical_pipeline_json</code></li>
<li><code>fabricops_kit.pipeline.shared.capture_data_sample</code></li>
<li><code>fabricops_kit.pipeline.shared.capture_profile_presentation</code></li>
<li><code>fabricops_kit.pipeline.shared.display_profile_presentations</code></li>
<li><code>fabricops_kit.pipeline.shared.display_sensitivity_assessment</code></li>
<li><code>fabricops_kit.pipeline.shared.execute_table_profile</code></li>
<li><code>fabricops_kit.pipeline.shared.file_binding_source</code></li>
<li><code>fabricops_kit.pipeline.shared.file_participant_source</code></li>
<li><code>fabricops_kit.pipeline.shared.merge_catalogue_asset</code></li>
<li><code>fabricops_kit.pipeline.shared.participant_id</code></li>
<li><code>fabricops_kit.pipeline.shared.persist_file_catalogue</code></li>
<li><code>fabricops_kit.pipeline.shared.persistence_permitted</code></li>
<li><code>fabricops_kit.pipeline.shared.pipeline_physical_bindings</code></li>
<li><code>fabricops_kit.pipeline.shared.pipeline_record_content</code></li>
<li><code>fabricops_kit.pipeline.shared.publish_profile_sample</code></li>
<li><code>fabricops_kit.pipeline.shared.read_file_participant</code></li>
<li><code>fabricops_kit.pipeline.shared.resolve_catalogue_table_identity</code></li>
<li><code>fabricops_kit.pipeline.shared.resolve_file_participant</code></li>
<li><code>fabricops_kit.pipeline.shared.resolve_physical_table_identity</code></li>
<li><code>fabricops_kit.pipeline.shared.resolve_profiled_columns</code></li>
<li><code>fabricops_kit.pipeline.shared.select_sample_rows</code></li>
<li><code>fabricops_kit.pipeline.shared.sensitivity_presentation</code></li>
<li><code>fabricops_kit.pipeline.shared.source_observation_run_id</code></li>
<li><code>fabricops_kit.pipeline.shared.table_catalogue_observation</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_freshness_parameters</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_grain_parameters</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_pipeline_id</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_pipeline_profiling</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_pipeline_run</code></li>
<li><code>fabricops_kit.pipeline.shared.validate_source_drift_configuration</code></li>
<li><code>fabricops_kit.pipeline.shared.validated_pipeline_processing</code></li>
<li><code>fabricops_kit.pipeline.shared.validated_processing</code></li>
<li><code>fabricops_kit.pipeline.shared.writer_scheduled_refresh</code></li>
</ul>


</details>
