<!-- Generated file. Edit docs/releases/manifests/0.5.2.yml or the authoritative source metadata and regenerate. -->

# FabricOps Starter Kit 0.5.2

- Package version: `0.5.2`
- Release status: <span class="fabricops-release-status fabricops-release-status--live">Live</span>
- Release date: `2026-12-10`

<a class="md-button md-button--primary" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/releases/tag/v0.5.2">
  View GitHub Release
</a>

## Formal release scope

<details class="fabricops-release-inventory" markdown>
<summary>21 Live functions</summary>

| Function | Description |
| --- | --- |
| [`finalize_pipeline`](functions/finalize_pipeline.md) | Finalize execution or reopen persisted Engineering deployment/recovery controls. |
| [`orchestrate_demo_reset`](functions/orchestrate_demo_reset.md) | Preview or reset the Guided Demo data and its processing progress to Day 1. |
| [`orchestrate_read`](functions/orchestrate_read.md) | Read a source using the active pipeline's contracts and runtime. |
| [`orchestrate_write`](functions/orchestrate_write.md) | Evaluate or publish a target using the active pipeline's runtime. |
| [`profile_table`](functions/profile_table.md) | Profile a Spark DataFrame, a governed physical table, or Lakehouse files. |
| [`read_lakehouse_csv`](functions/read_lakehouse_csv.md) | Read CSV files from a configured Lakehouse Files location. |
| [`read_lakehouse_excel`](functions/read_lakehouse_excel.md) | Read an Excel workbook from a configured Fabric-resolved path. |
| [`read_lakehouse_json`](functions/read_lakehouse_json.md) | Read JSON data from a configured Lakehouse ``Files`` path through Spark. |
| [`read_lakehouse_parquet`](functions/read_lakehouse_parquet.md) | Read Parquet data from the configured Lakehouse ``Files`` area through Spark. |
| [`read_lakehouse_query`](functions/read_lakehouse_query.md) | Run read-only Spark SQL against a configured Lakehouse source. |
| [`read_lakehouse_table`](functions/read_lakehouse_table.md) | Read a configured Lakehouse Delta table as a lazy Spark DataFrame. |
| [`read_warehouse_query`](functions/read_warehouse_query.md) | Execute a read-only Warehouse SQL query and return the query result. |
| [`read_warehouse_table`](functions/read_warehouse_table.md) | Read every row and every column from a Microsoft Fabric Warehouse table. |
| [`setup_metadata_tables`](functions/setup_metadata_tables.md) | Create, validate and safely evolve the canonical metadata tables. |
| [`setup_notebook`](functions/setup_notebook.md) | Validate notebook startup configuration and resolve required Fabric targets. |
| [`setup_pipeline`](functions/setup_pipeline.md) | Start a pipeline using the current Fabric notebook identity and one execution mode. |
| [`widget_data_agreement`](functions/widget_data_agreement.md) | Maintain multi-party sharing terms and dataset ownership decisions. |
| [`widget_data_steward`](functions/widget_data_steward.md) | Create stewardship groups with a derived display name and one Primary. |
| [`write_lakehouse_file`](functions/write_lakehouse_file.md) | Write CSV, Parquet or newline-delimited JSON beneath configured Files. |
| [`write_lakehouse_table`](functions/write_lakehouse_table.md) | Write a Spark DataFrame to a configured Fabric lakehouse Delta table. |
| [`write_warehouse_table`](functions/write_warehouse_table.md) | Write a Spark DataFrame to a configured Fabric Warehouse table. |

</details>

<details class="fabricops-release-inventory" markdown>
<summary>12 Live metadata tables</summary>

| Metadata table | Purpose |
| --- | --- |
| [`METADATA_DATA_AGREEMENT`](metadata/metadata_data_agreement.md) <span class="fabricops-release-asset-status fabricops-release-asset-status--updated">UPDATED</span> | Supported FabricOps metadata table for data agreement. |
| [`METADATA_DATA_STEWARD`](metadata/metadata_data_steward.md) <span class="fabricops-release-asset-status fabricops-release-asset-status--updated">UPDATED</span> | Supported FabricOps metadata table for data steward. |
| [`METADATA_DATA_CATALOGUE`](metadata/metadata_data_catalogue.md) | Supported FabricOps metadata table for data catalogue. |
| [`METADATA_DATA_CONTRACT`](metadata/metadata_data_contract.md) | Supported FabricOps metadata table for data contract. |
| [`METADATA_DATA_CONTRACT_ACTIVATION`](metadata/metadata_data_contract_activation.md) | Supported FabricOps metadata table for data contract activation. |
| [`METADATA_DATA_LINEAGE`](metadata/metadata_data_lineage.md) | Supported FabricOps metadata table for data lineage. |
| [`METADATA_DATA_PROFILED`](metadata/metadata_data_profiled.md) | Supported FabricOps metadata table for data profiled. |
| [`METADATA_DATA_PROFILED_FREQUENCY`](metadata/metadata_data_profiled_frequency.md) | Supported FabricOps metadata table for data profiled frequency. |
| [`METADATA_GUARDRAIL_RESULTS`](metadata/metadata_guardrail_results.md) | Supported FabricOps metadata table for guardrail results. |
| [`METADATA_PIPELINE_ACTIVATION`](metadata/metadata_pipeline_activation.md) | Supported FabricOps metadata table for pipeline activation. |
| [`METADATA_PIPELINE_REGISTRY`](metadata/metadata_pipeline_registry.md) | Supported FabricOps metadata table for pipeline registry. |
| [`METADATA_PIPELINE_RUN`](metadata/metadata_pipeline_run.md) | Supported FabricOps metadata table for pipeline run. |

</details>

## Changelog

### Fixed

- Fix HTTP 403 during cross-workspace Catalogue registration when the executing identity can access a Lakehouse or Warehouse but cannot read workspace details. Use the configured workspace name or physical workspace ID without calling the workspace-details REST API, and preserve an existing readable Catalogue workspace name when only the ID is available.

### Added

- Unify embedded Fabric AI and manual external AI assessment with a versioned response schema, assessment IDs, prompt download/copy and JSON validation. Both methods use one Data Contract review editor. Apply to draft stages provenance; Save draft and Freeze retain it alongside authoritative Enrichment. Retain all 58 teaching examples and document NUS Policy v4.0 as the design basis with organisation policy precedence.

- Add independent domain/dataset stewardship, published-lineage inheritance and multi-steward dataset agreements in Data Steward. Data Contract retains reviewed sensitivity assessment history in its versioned payload; reviewed steward prompt improvements publish as retained Governance settings revisions.

- Add Preview `assess_data_sensitivity(profile_result)` to reuse an existing profile and the canonical sensitivity skill. Results display a dataset summary and column recommendations with supplied statistics, AI/sample status and review flags; Assessment is AI-only and incomplete AI never invokes a heuristic fallback. The `ai_model`, `ai_reasoning_effort` and `ai_verbosity` options match Data Contract authoring. Approved matching Metadata samples are included automatically unless opted out. Assessment results and AI usage remain in-session without FabricOps Metadata writes; maintained 02 pipeline variants include optional review cells.
- Simplify the sensitivity guide and calculator, with eight selectable dataset stories and a portable AI prompt that excludes raw CSV rows and values. Preserve all 58 maintained assessment cases.

### Engineering changes

Configure the optional assessment and sample snapshots through `setup_pipeline()`.

| Previously | In 0.5.2 |
| --- | --- |
| Read/Write show the newly produced statistical profile. | They can also show a saved profile, labelled historical, when profiling is not due. |
| No orchestrator AI assessment opt-in. | `sensitivity_assessment_enabled=True` optionally assesses the profile after Read/Write. |
| No sample snapshot opt-in. | `data_sample_enabled=True` can create bounded sample snapshots in `METADATA_DATA_SAMPLE`. Sample capture remains separate from AI value-sharing permission. |
| Reported timings do not account clearly for all work inside the orchestrator. | Read/Write and finalization have a fuller timing breakdown and revised summaries. |

### Breaking changes

- Retire `METADATA_SENSITIVITY_FEEDBACK` from active setup, reads and writes. Existing physical historical data remains untouched and is not linked speculatively to Contract versions. Supplemental guidance now uses owned frozen Contract history. AI providers must return response schema version 1 and echo the current assessment ID; older response JSON must be regenerated.

- Remove the assessment `use_ai` switch and standalone `widget_sensitivity_settings`; manage reviewed sensitivity prompt guidance in Data Steward. Contract classification changes and freeze require resolved ownership and an authorised Governance reviewer. Existing sharing parties do not automatically establish dataset ownership.

- Remove `assess_sensitivity` and `sensitivity_options` from `profile_table()`. Replace combined calls with `profile = profile_table(...)` followed by `assessment = assess_data_sensitivity(profile)`.
- Automatic AI sensitivity assessment is separate from deterministic statistics and runs only when `setup_pipeline(sensitivity_assessment_enabled=True)` opts in. It does not approve Contracts or persist assessment payloads; AI failure leaves recommendations incomplete without failing I/O.
