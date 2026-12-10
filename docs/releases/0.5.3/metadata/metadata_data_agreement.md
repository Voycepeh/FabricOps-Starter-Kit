<!-- Generated file. Edit docs/releases/manifests/0.5.3.yml or the authoritative source metadata and regenerate. -->

# `METADATA_DATA_AGREEMENT`

<span class="fabricops-release-status fabricops-release-status--live">Live</span>

Package version: `0.5.3`

Live since: `0.2.0`

Schema since: `0.5.2`

Schema fingerprint: `5ec45c9ab6b939c14e56984c44a5b433df7b42b9c5ac3386a9722cdda95bc128`

Source path: `src/fabricops_kit/config/metadata_schemas.py`

Frozen source ref: `v0.5.3`

[View frozen source](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/v0.5.3/src/fabricops_kit/config/metadata_schemas.py)

Managed by: `fabricops_kit.config.metadata_schemas.metadata_table_schema_registry`

Description: Supported FabricOps metadata table for data agreement.

## Schema

| Column name | Data type | Nullable | Managed by | Description |
| --- | --- | --- | --- | --- |
| `agreement_id` | `string` | No | FabricOps metadata schema registry | `agreement_id` field in `METADATA_DATA_AGREEMENT`. |
| `agreement_version` | `string` | No | FabricOps metadata schema registry | `agreement_version` field in `METADATA_DATA_AGREEMENT`. |
| `agreement_name` | `string` | No | FabricOps metadata schema registry | `agreement_name` field in `METADATA_DATA_AGREEMENT`. |
| `participants_json` | `string` | No | FabricOps metadata schema registry | `participants_json` field in `METADATA_DATA_AGREEMENT`. |
| `ownership_json` | `string` | Yes | FabricOps metadata schema registry | `ownership_json` field in `METADATA_DATA_AGREEMENT`. |
| `start_date` | `date` | No | FabricOps metadata schema registry | `start_date` field in `METADATA_DATA_AGREEMENT`. |
| `expiry_date` | `date` | No | FabricOps metadata schema registry | `expiry_date` field in `METADATA_DATA_AGREEMENT`. |
| `business_purpose` | `string` | No | FabricOps metadata schema registry | `business_purpose` field in `METADATA_DATA_AGREEMENT`. |
| `supporting_documents_json` | `string` | Yes | FabricOps metadata schema registry | `supporting_documents_json` field in `METADATA_DATA_AGREEMENT`. |
| `approved_usage_json` | `string` | No | FabricOps metadata schema registry | `approved_usage_json` field in `METADATA_DATA_AGREEMENT`. |
| `custom_fields_json` | `string` | Yes | FabricOps metadata schema registry | `custom_fields_json` field in `METADATA_DATA_AGREEMENT`. |
| `_committed_by` | `string` | No | FabricOps metadata schema registry | `_committed_by` field in `METADATA_DATA_AGREEMENT`. |
| `_committed_at` | `timestamp` | No | FabricOps metadata schema registry | `_committed_at` field in `METADATA_DATA_AGREEMENT`. |
| `_workspace_id` | `string` | No | FabricOps metadata schema registry | `_workspace_id` field in `METADATA_DATA_AGREEMENT`. |
| `_workspace_name` | `string` | No | FabricOps metadata schema registry | `_workspace_name` field in `METADATA_DATA_AGREEMENT`. |
| `_notebook_id` | `string` | No | FabricOps metadata schema registry | `_notebook_id` field in `METADATA_DATA_AGREEMENT`. |
| `_notebook_name` | `string` | No | FabricOps metadata schema registry | `_notebook_name` field in `METADATA_DATA_AGREEMENT`. |
| `_metadata_lakehouse_name` | `string` | No | FabricOps metadata schema registry | `_metadata_lakehouse_name` field in `METADATA_DATA_AGREEMENT`. |
| `_activity_id` | `string` | No | FabricOps metadata schema registry | `_activity_id` field in `METADATA_DATA_AGREEMENT`. |

[Back to release overview](../index.md)
