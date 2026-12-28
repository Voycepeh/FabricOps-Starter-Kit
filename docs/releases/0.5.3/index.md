<!-- Generated file. Edit docs/releases/manifests/0.5.3.yml or the authoritative source metadata and regenerate. -->

# FabricOps Starter Kit 0.5.3

- Package version: `0.5.3`
- Release status: <span class="fabricops-release-status fabricops-release-status--live">Live</span>
- Release date: `2026-12-10`

<a class="md-button md-button--primary" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/releases/tag/v0.5.3">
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
| [`METADATA_DATA_AGREEMENT`](metadata/metadata_data_agreement.md) | Supported FabricOps metadata table for data agreement. |
| [`METADATA_DATA_CATALOGUE`](metadata/metadata_data_catalogue.md) | Supported FabricOps metadata table for data catalogue. |
| [`METADATA_DATA_CONTRACT`](metadata/metadata_data_contract.md) | Supported FabricOps metadata table for data contract. |
| [`METADATA_DATA_CONTRACT_ACTIVATION`](metadata/metadata_data_contract_activation.md) | Supported FabricOps metadata table for data contract activation. |
| [`METADATA_DATA_LINEAGE`](metadata/metadata_data_lineage.md) | Supported FabricOps metadata table for data lineage. |
| [`METADATA_DATA_PROFILED`](metadata/metadata_data_profiled.md) | Supported FabricOps metadata table for data profiled. |
| [`METADATA_DATA_PROFILED_FREQUENCY`](metadata/metadata_data_profiled_frequency.md) | Supported FabricOps metadata table for data profiled frequency. |
| [`METADATA_DATA_STEWARD`](metadata/metadata_data_steward.md) | Supported FabricOps metadata table for data steward. |
| [`METADATA_GUARDRAIL_RESULTS`](metadata/metadata_guardrail_results.md) | Supported FabricOps metadata table for guardrail results. |
| [`METADATA_PIPELINE_ACTIVATION`](metadata/metadata_pipeline_activation.md) | Supported FabricOps metadata table for pipeline activation. |
| [`METADATA_PIPELINE_REGISTRY`](metadata/metadata_pipeline_registry.md) | Supported FabricOps metadata table for pipeline registry. |
| [`METADATA_PIPELINE_RUN`](metadata/metadata_pipeline_run.md) | Supported FabricOps metadata table for pipeline run. |

</details>

## Changelog

### Changed

- Reduce repeated orchestrator metadata work: coalesce inactive profiling decisions into the required operation outcome, skip unchanged Run mutations, share eligible profiling-history queries, and remove redundant Spark actions from metadata validation, profiling and Grain checks. Operation start/outcome confirmation, fresh profiling transitions and write/replay safeguards remain durable.
- Batch observational table Catalogue updates at pipeline finalization. A single Read mainly moves this work; repeated Reads can share one final Catalogue MERGE. Write dependencies and new profiling parent records remain immediate.
- Replace verbose timing output with compact notebook summaries showing executed actions, elapsed time and available row/column counts. Hide inactive actions and duplicate progress messages; retain precise timing, call and retry data in returned results, with a plaintext fallback outside rich notebooks.

### Fixed

- Confirm sparse column-lineage coverage-gap records against Spark's NULL-filled physical schema, avoiding false finalization failures after a successful lineage append. Keep exact missing, duplicate and changed-record checks and allow projection retries without replaying business Writes.
- Preserve primary operation errors and completed-write outcomes through cleanup failures. Use reliable write checkpoints when a shared Spark checkpoint directory is configured, and keep failure/recovery guidance visible.
- Suppress raw configuration JSON during direct `00_env_config` runs while retaining the child-notebook configuration handoff. Keep finalization examples assigned without printing the full Run dictionary.

### Upgrade instructions

- Install the 0.5.3 wheel and restart the Fabric session. When replacing an earlier 0.5.3 test wheel, force reinstall it.
- Import the matching `00_env_config.ipynb` and `02_pipeline.ipynb` release snapshots, or apply their cell changes to existing notebooks. Package installation does not edit notebook source. Keep `pipeline_result = finalize_pipeline(pipeline)` and remove any full-result print.
- Always finalize the pipeline, including failed runs, to flush pending Catalogue observations. A hard kernel loss before finalization can lose those queued observations; essential Run and write-publication records remain durable. Without a configured shared checkpoint directory, executor-local write snapshots can still be lost with their executor.
- If business Writes committed but a prior finalization failed during lineage confirmation, retry finalization with the retained session or rebuild lineage from the saved finalized Run as documented in the maintainer recovery guide. Do not replay business Writes to repair a projection.

### Validation limits

- Local regression tests cover native Delta confirmation, retry and batching behavior. Mocked timing benchmarks are diagnostic only; this release does not claim a measured end-to-end Microsoft Fabric speedup. Compare whole-pipeline time, including finalization, in your workspace.
