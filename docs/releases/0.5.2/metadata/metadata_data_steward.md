<!-- Generated file. Edit docs/releases/manifests/0.5.2.yml or the authoritative source metadata and regenerate. -->

# `METADATA_DATA_STEWARD`

<span class="fabricops-release-status fabricops-release-status--live">Live</span>

Package version: `0.5.2`

Live since: `0.2.0`

Schema since: `0.5.2`

Schema fingerprint: `9011c5c273287e1b37457e385770948570469ed638b714a6196a52d6ac1f958f`

Source path: `src/fabricops_kit/config/metadata_schemas.py`

Frozen source ref: `v0.5.2`

[View frozen source](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/v0.5.2/src/fabricops_kit/config/metadata_schemas.py)

Managed by: `fabricops_kit.config.metadata_schemas.metadata_table_schema_registry`

Description: Supported FabricOps metadata table for data steward.

## Schema

| Column name | Data type | Nullable | Managed by | Description |
| --- | --- | --- | --- | --- |
| `steward_id` | `string` | No | FabricOps metadata schema registry | `steward_id` field in `METADATA_DATA_STEWARD`. |
| `steward_name` | `string` | Yes | FabricOps metadata schema registry | `steward_name` field in `METADATA_DATA_STEWARD`. |
| `group_code` | `string` | Yes | FabricOps metadata schema registry | `group_code` field in `METADATA_DATA_STEWARD`. |
| `description` | `string` | Yes | FabricOps metadata schema registry | `description` field in `METADATA_DATA_STEWARD`. |
| `members_json` | `string` | Yes | FabricOps metadata schema registry | `members_json` field in `METADATA_DATA_STEWARD`. |
| `sensitivity_rules_json` | `string` | Yes | FabricOps metadata schema registry | `sensitivity_rules_json` field in `METADATA_DATA_STEWARD`. |
| `contact` | `string` | Yes | FabricOps metadata schema registry | `contact` field in `METADATA_DATA_STEWARD`. |
| `is_active` | `boolean` | Yes | FabricOps metadata schema registry | `is_active` field in `METADATA_DATA_STEWARD`. |
| `custom_fields_json` | `string` | Yes | FabricOps metadata schema registry | `custom_fields_json` field in `METADATA_DATA_STEWARD`. |
| `_committed_by` | `string` | No | FabricOps metadata schema registry | `_committed_by` field in `METADATA_DATA_STEWARD`. |
| `_committed_at` | `timestamp` | No | FabricOps metadata schema registry | `_committed_at` field in `METADATA_DATA_STEWARD`. |
| `_workspace_id` | `string` | No | FabricOps metadata schema registry | `_workspace_id` field in `METADATA_DATA_STEWARD`. |
| `_workspace_name` | `string` | No | FabricOps metadata schema registry | `_workspace_name` field in `METADATA_DATA_STEWARD`. |
| `_notebook_id` | `string` | No | FabricOps metadata schema registry | `_notebook_id` field in `METADATA_DATA_STEWARD`. |
| `_notebook_name` | `string` | No | FabricOps metadata schema registry | `_notebook_name` field in `METADATA_DATA_STEWARD`. |
| `_metadata_lakehouse_name` | `string` | No | FabricOps metadata schema registry | `_metadata_lakehouse_name` field in `METADATA_DATA_STEWARD`. |
| `_activity_id` | `string` | No | FabricOps metadata schema registry | `_activity_id` field in `METADATA_DATA_STEWARD`. |

[Back to release overview](../index.md)
