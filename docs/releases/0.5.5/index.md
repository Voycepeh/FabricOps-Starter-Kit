<!-- Generated file. Edit docs/releases/manifests/0.5.5.yml or the authoritative source metadata and regenerate. -->

# FabricOps Starter Kit 0.5.5

- Package version: `0.5.5`
- Release status: <span class="fabricops-release-status fabricops-release-status--live">Live</span>
- Release date: `2026-12-24`

<a class="md-button md-button--primary" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/releases/tag/v0.5.5">
  View GitHub Release
</a>

## Formal release scope

<details class="fabricops-release-inventory" markdown>
<summary>22 Live functions</summary>

| Function | Description |
| --- | --- |
| [`orchestrate_read`](functions/orchestrate_read.md) <span class="fabricops-release-asset-status fabricops-release-asset-status--updated">UPDATED</span> | Read a source using the active pipeline's contracts and runtime. |
| [`orchestrate_write`](functions/orchestrate_write.md) <span class="fabricops-release-asset-status fabricops-release-asset-status--updated">UPDATED</span> | Evaluate or publish a target using the active pipeline's runtime. |
| [`finalize_pipeline`](functions/finalize_pipeline.md) | Finalize execution or reopen persisted Engineering deployment/recovery controls. |
| [`orchestrate_demo_reset`](functions/orchestrate_demo_reset.md) | Preview or reset the Guided Demo data and its processing progress to Day 1. |
| [`profile_table`](functions/profile_table.md) | Profile a Spark DataFrame, a governed physical table, or Lakehouse files. |
| [`read_lakehouse_csv`](functions/read_lakehouse_csv.md) | Read CSV files from a configured Lakehouse Files location. |
| [`read_lakehouse_excel`](functions/read_lakehouse_excel.md) | Read an Excel workbook from a configured Fabric-resolved path. |
| [`read_lakehouse_json`](functions/read_lakehouse_json.md) | Read JSON data from a configured Lakehouse ``Files`` path through Spark. |
| [`read_lakehouse_parquet`](functions/read_lakehouse_parquet.md) | Read Parquet data from the configured Lakehouse ``Files`` area through Spark. |
| [`read_lakehouse_query`](functions/read_lakehouse_query.md) | Run read-only Spark SQL against a configured Lakehouse source. |
| [`read_lakehouse_table`](functions/read_lakehouse_table.md) | Read a configured Lakehouse Delta table as a lazy Spark DataFrame. |
| [`read_warehouse_query`](functions/read_warehouse_query.md) | Execute a read-only Warehouse SQL query and return the query result. |
| [`read_warehouse_table`](functions/read_warehouse_table.md) | Read every row and every column from a Microsoft Fabric Warehouse table. |
| [`setup_environment_config`](functions/setup_environment_config.md) | Validate and serve the deployment settings from 00_env_config. |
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
| [`METADATA_PIPELINE_RUN`](metadata/metadata_pipeline_run.md) <span class="fabricops-release-asset-status fabricops-release-asset-status--updated">UPDATED</span> | Supported FabricOps metadata table for pipeline run. |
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

</details>

## Changelog

### Added

- After verifying a full backfill into a populated target, set `initial_watermark` alongside `watermark_column` in `orchestrate_read(read_parameters=...)`. Incremental reads start strictly after 23:59:59 on that `YYYY-MM-DD` date. Use second-precision timestamps in the intended business clock. An accepted checkpoint takes precedence.
- In `orchestrate_write()`, use the optional keyword `partition_by` for physical Delta layout on Lakehouse table writes with `append_all`, `append_new_only` or `overwrite`. Existing layouts must match. For Spark repartitioning, `repartition_by` still accepts a positive count and now accepts column names, optionally preceded by a count such as `(64, "day")`. Pass both options directly to the function.
- Pipeline Run operations can record phase timing from acceptance until just before persistence, with complete or partial coverage. Measured bytes cover selected source files, published replacement files or new Delta data files where available. Missing measurements, including historical gaps, remain unknown.

### Fixed

- Empty incremental results skip physical publication and leave the checkpoint unchanged. Only successful nonempty publication advances it to the observed maximum.

### Preview

- Drill from workspace to pipeline, Run and table in `widget_operations_dashboard()` to inspect guardrails, classifications, profiles and available samples. The widget is outside the Live compatibility guarantee.
- Sensitivity review flags unresolved classifications for follow-up and identifies where to add context before reassessment.

### Documentation

- The Pipeline Builder skill and guides clarify backfills, partitioning and performance measurement. Sensitivity guidance distinguishes contact details from highly sensitive data. These resources evolve separately from the package contract.

### Upgrade instructions

- Install the 0.5.5 wheel and restart the Fabric session. Standard 0.5.4 `02_pipeline` calls need no edits. The new parameters, timing and metrics are optional fields in existing Run operations JSON. Keep existing metadata tables and Run history.
- The corrected registry and manifest record `setup_environment_config()` as Live since 0.5.4. Its calling convention is unchanged.

### Validation limits

- The maintainer reported a successful existing pipeline run in Fabric without specifying strategy coverage. Signed-in checks remain for Warehouse connector clocks and business-day boundaries, Delta layout and receipt recovery, and the Preview dashboard.
