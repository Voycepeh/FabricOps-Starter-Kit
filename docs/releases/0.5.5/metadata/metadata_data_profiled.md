<!-- Generated file. Edit docs/releases/manifests/0.5.5.yml or the authoritative source metadata and regenerate. -->

# `METADATA_DATA_PROFILED`

<span class="fabricops-release-status fabricops-release-status--live">Live</span>

Package version: `0.5.5`

Live since: `0.2.0`

Schema since: `0.5.5`

Schema fingerprint: `fa84ca36f92ba2303f08d77a2b549612ff8e08c35e646a8bc5644c81f9b2e7c3`

Source path: `src/fabricops_kit/config/metadata_schemas.py`

Frozen source ref: `v0.5.5`

[View frozen source](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/v0.5.5/src/fabricops_kit/config/metadata_schemas.py)

Managed by: `fabricops_kit.config.metadata_schemas.metadata_table_schema_registry`

Description: Supported FabricOps metadata table for data profiled.

## Schema

| Column name | Data type | Nullable | Managed by | Description |
| --- | --- | --- | --- | --- |
| `asset_type` | `string` | Yes | FabricOps metadata schema registry | `asset_type` field in `METADATA_DATA_PROFILED`. |
| `run_id` | `string` | Yes | FabricOps metadata schema registry | `run_id` field in `METADATA_DATA_PROFILED`. |
| `pipeline_role` | `string` | Yes | FabricOps metadata schema registry | `pipeline_role` field in `METADATA_DATA_PROFILED`. |
| `profile_id` | `string` | Yes | FabricOps metadata schema registry | `profile_id` field in `METADATA_DATA_PROFILED`. |
| `profile_snapshot_id` | `string` | Yes | FabricOps metadata schema registry | `profile_snapshot_id` field in `METADATA_DATA_PROFILED`. |
| `table_id` | `string` | Yes | FabricOps metadata schema registry | `table_id` field in `METADATA_DATA_PROFILED`. |
| `column_id` | `string` | Yes | FabricOps metadata schema registry | `column_id` field in `METADATA_DATA_PROFILED`. |
| `asset_workspace_id` | `string` | Yes | FabricOps metadata schema registry | `asset_workspace_id` field in `METADATA_DATA_PROFILED`. |
| `data_type` | `string` | Yes | FabricOps metadata schema registry | `data_type` field in `METADATA_DATA_PROFILED`. |
| `table_name` | `string` | Yes | FabricOps metadata schema registry | `table_name` field in `METADATA_DATA_PROFILED`. |
| `column_name` | `string` | Yes | FabricOps metadata schema registry | `column_name` field in `METADATA_DATA_PROFILED`. |
| `row_count` | `long` | Yes | FabricOps metadata schema registry | `row_count` field in `METADATA_DATA_PROFILED`. |
| `non_null_count` | `long` | Yes | FabricOps metadata schema registry | `non_null_count` field in `METADATA_DATA_PROFILED`. |
| `null_count` | `long` | Yes | FabricOps metadata schema registry | `null_count` field in `METADATA_DATA_PROFILED`. |
| `null_percent` | `double` | Yes | FabricOps metadata schema registry | `null_percent` field in `METADATA_DATA_PROFILED`. |
| `profiling_mode` | `string` | Yes | FabricOps metadata schema registry | `profiling_mode` field in `METADATA_DATA_PROFILED`. |
| `distinct_method` | `string` | Yes | FabricOps metadata schema registry | `distinct_method` field in `METADATA_DATA_PROFILED`. |
| `distinct_range` | `string` | Yes | FabricOps metadata schema registry | `distinct_range` field in `METADATA_DATA_PROFILED`. |
| `distinct_count` | `long` | Yes | FabricOps metadata schema registry | `distinct_count` field in `METADATA_DATA_PROFILED`. |
| `distinct_percent` | `double` | Yes | FabricOps metadata schema registry | `distinct_percent` field in `METADATA_DATA_PROFILED`. |
| `mean_value` | `double` | Yes | FabricOps metadata schema registry | `mean_value` field in `METADATA_DATA_PROFILED`. |
| `stddev_value` | `double` | Yes | FabricOps metadata schema registry | `stddev_value` field in `METADATA_DATA_PROFILED`. |
| `min_value` | `string` | Yes | FabricOps metadata schema registry | `min_value` field in `METADATA_DATA_PROFILED`. |
| `percentile_25_value` | `double` | Yes | FabricOps metadata schema registry | `percentile_25_value` field in `METADATA_DATA_PROFILED`. |
| `median_value` | `double` | Yes | FabricOps metadata schema registry | `median_value` field in `METADATA_DATA_PROFILED`. |
| `percentile_75_value` | `double` | Yes | FabricOps metadata schema registry | `percentile_75_value` field in `METADATA_DATA_PROFILED`. |
| `max_value` | `string` | Yes | FabricOps metadata schema registry | `max_value` field in `METADATA_DATA_PROFILED`. |
| `profile_scope` | `string` | Yes | FabricOps metadata schema registry | `profile_scope` field in `METADATA_DATA_PROFILED`. |
| `profiling_max_rows` | `long` | Yes | FabricOps metadata schema registry | `profiling_max_rows` field in `METADATA_DATA_PROFILED`. |
| `_committed_by` | `string` | No | FabricOps metadata schema registry | `_committed_by` field in `METADATA_DATA_PROFILED`. |
| `_committed_at` | `timestamp` | No | FabricOps metadata schema registry | `_committed_at` field in `METADATA_DATA_PROFILED`. |
| `_workspace_id` | `string` | No | FabricOps metadata schema registry | `_workspace_id` field in `METADATA_DATA_PROFILED`. |
| `_workspace_name` | `string` | No | FabricOps metadata schema registry | `_workspace_name` field in `METADATA_DATA_PROFILED`. |
| `_notebook_id` | `string` | No | FabricOps metadata schema registry | `_notebook_id` field in `METADATA_DATA_PROFILED`. |
| `_notebook_name` | `string` | No | FabricOps metadata schema registry | `_notebook_name` field in `METADATA_DATA_PROFILED`. |
| `_metadata_lakehouse_name` | `string` | No | FabricOps metadata schema registry | `_metadata_lakehouse_name` field in `METADATA_DATA_PROFILED`. |
| `_activity_id` | `string` | No | FabricOps metadata schema registry | `_activity_id` field in `METADATA_DATA_PROFILED`. |

[Back to release overview](../index.md)
