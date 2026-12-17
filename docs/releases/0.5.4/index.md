<!-- Generated file. Edit docs/releases/manifests/0.5.4.yml or the authoritative source metadata and regenerate. -->

# FabricOps Starter Kit 0.5.4

- Package version: `0.5.4`
- Release status: <span class="fabricops-release-status fabricops-release-status--live">Live</span>
- Release date: `2026-12-16`

<a class="md-button md-button--primary" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/releases/tag/v0.5.4">
  View GitHub Release
</a>

## Formal release scope

<details class="fabricops-release-inventory" markdown>
<summary>22 Live functions</summary>

| Function | Description |
| --- | --- |
| [`setup_environment_config`](functions/setup_environment_config.md) <span class="fabricops-release-asset-status fabricops-release-asset-status--new">NEW</span> | Validate and serve the deployment settings from 00_env_config. |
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

### Fixed

- Accept table names beginning with digits, such as `2530_module`, in the table routing used by Reads and Writes. Continue validating schema names and rejecting qualified names, paths, and unsupported characters.
- Clean up the staging output after a Lakehouse Files write has published, even if the previous output backup cannot be deleted. Report the retained backup so the write can be inspected without replaying publication.

### Changed

- Simplify `00_env_config` to a flat list of stores. Fabric supplies the caller workspace ID. Each store declares the workspace and item IDs of its physical Lakehouse or Warehouse.
- Move configuration validation and handoff into the Live `setup_environment_config()` helper. Run `00_env_config` directly with `INITIALIZE_METADATA = True` to create, validate, or upgrade the Metadata tables. When `02_pipeline` calls `setup_notebook()`, it only loads configuration. The direct run guard already existed in the 0.5.3 template and is now enforced by the package.
- Restore the default Read and Write outcome table in `finalize_pipeline()`. It appears above the timing table and uses recorded operation data without extra Spark jobs.

### Upgrade instructions

- Install the 0.5.4 wheel, restart the Fabric session, and import the matching `00_env_config.ipynb` snapshot if adopting the new settings format.
- Move the previous settings into `STORES` and supply the physical workspace ID for each store, including local stores. Run `00_env_config` directly for initial Metadata setup or after a Metadata upgrade. Routine pipeline runs can use the initialized tables.
