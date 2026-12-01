# METADATA_DATA_SAMPLE

Stores one bounded Engineering-owned dataset sample for a successful Standard profile snapshot.

## Writer functions

* [`orchestrate_read`](../../api/reference/orchestrate_read.md)
* [`orchestrate_write`](../../api/reference/orchestrate_write.md)
* [`profile_table`](../../api/reference/profile_table.md)

## Used in Workflow Template

No starter template or solution is traced for the public writer functions.

## Model

**Authoritative writer:** `engineering`

**Default physical schema:** `engineering`

**Grain:** One physical asset and profile snapshot, with at most eight intact rows.

**Primary key:** `sample_id`

**Composite foreign key (checked by FabricOps):** (`asset_workspace_id` + `table_id` + `asset_type`) → [METADATA_DATA_CATALOGUE](metadata_data_catalogue.md) (`asset_workspace_id` + `table_id` + `asset_type`).
FabricOps checks the three columns together against one active Catalogue row before saving new observations.

**Relationships:**

`METADATA_DATA_CATALOGUE` **(N → 1)**
via `asset_workspace_id` + `table_id` + `asset_type`

`METADATA_DATA_PROFILED` **(1 → N)**
via `profile_snapshot_id`

**Implementation details:** Opt-in only pending workload benchmarks. Captures at most 32 candidates in one bounded action and selects eight diverse rows locally. Nulls and column names are preserved; raw sensitive values may be retained. Oversize and unsupported captures store an omission reason without partial rows. Governance reads only this separately access-controlled Metadata table. Reads and writes route to the configured Engineering Metadata schema. Profile, asset and Run identities must match; retries cannot reuse earlier values. METADATA_PIPELINE_RUN stores references only. Grant Engineering scoped publication rights and authorized Governance reviewers read access; do not grant broad access to raw samples.

## Column summary

<div class="metadata-column-kpis" aria-label="Column counts by responsibility">
<div class="metadata-column-kpi metadata-column-kpi--total"><span class="metadata-column-kpi__label">Total columns</span><strong class="metadata-column-kpi__value">23</strong></div>
<div class="metadata-column-kpi metadata-column-kpi--engineering"><span class="metadata-column-kpi__label">Engineering columns</span><strong class="metadata-column-kpi__value">15</strong></div>
<div class="metadata-column-kpi metadata-column-kpi--governance"><span class="metadata-column-kpi__label">Governance columns</span><strong class="metadata-column-kpi__value">0</strong></div>
<div class="metadata-column-kpi metadata-column-kpi--audit"><span class="metadata-column-kpi__label">Standard audit columns</span><strong class="metadata-column-kpi__value">8</strong></div>
</div>

## Implemented schema

Blue rows are Engineering columns; purple rows are Governance columns. Neutral rows are standard audit columns.

<div class="metadata-schema-table">
<table class="metadata-schema-table"><thead><tr><th scope="col">Column</th><th scope="col">Data type</th><th scope="col">Description</th></tr></thead><tbody>
<tr class="metadata-column--engineering"><td><code>sample_id</code></td><td><code>string</code></td><td>Deterministic identity of the physical asset and profile snapshot; metadata retries replace this record.</td></tr>
<tr class="metadata-column--engineering"><td><code>asset_workspace_id</code></td><td><code>string</code></td><td>ID of the Fabric workspace that contains the physical asset. For new rows, this is part of the Catalogue reference.</td></tr>
<tr class="metadata-column--engineering"><td><code>table_id</code></td><td><code>string</code></td><td>Common operational asset key for TABLE or FILE assets across workspace, dataset, and table context.</td></tr>
<tr class="metadata-column--engineering"><td><code>asset_type</code></td><td><code>string</code></td><td>Explicit asset discriminator: TABLE or FILE. Historical null values with table_id are TABLE.</td></tr>
<tr class="metadata-column--engineering"><td><code>profile_snapshot_id</code></td><td><code>string</code></td><td>Exact successfully published Standard profile snapshot. Values from earlier profile attempts are invalid.</td></tr>
<tr class="metadata-column--engineering"><td><code>run_id</code></td><td><code>string</code></td><td>Run associated with the parent profile, or null for standalone observations without a pipeline Run.</td></tr>
<tr class="metadata-column--engineering"><td><code>captured_at</code></td><td><code>timestamp</code></td><td>UTC capture/publication timestamp; must not predate a replacement parent profile.</td></tr>
<tr class="metadata-column--engineering"><td><code>sampling_method</code></td><td><code>string</code></td><td>Versioned bounded32_local_diversity8_v1 algorithm: one bounded candidate action and local novelty selection.</td></tr>
<tr class="metadata-column--engineering"><td><code>candidate_count</code></td><td><code>integer</code></td><td>Number of bounded candidates returned, from zero through 32; never a population estimate.</td></tr>
<tr class="metadata-column--engineering"><td><code>sample_count</code></td><td><code>integer</code></td><td>Number of intact retained rows, from zero through eight. Omitted or failed captures retain no rows.</td></tr>
<tr class="metadata-column--engineering"><td><code>rows_json</code></td><td><code>string</code></td><td>At most 128 KiB of complete JSON rows with nulls and names preserved. May contain raw sensitive values; separately restrict reviewer access. Numeric JSON text is retained without reserialization precision loss.</td></tr>
<tr class="metadata-column--engineering"><td><code>columns_json</code></td><td><code>string</code></td><td>At most 16 KiB of ordered original column names and canonical data types for matching the parent profile. Decimal/floating previews may decode as exact numeric text.</td></tr>
<tr class="metadata-column--engineering"><td><code>capture_status</code></td><td><code>string</code></td><td>captured, omitted or failed. Only captured records passing asset, snapshot, Run, schema and payload checks can be previewed.</td></tr>
<tr class="metadata-column--engineering"><td><code>reason</code></td><td><code>string</code></td><td>Bounded omission/failure code without source values, exception text or physical paths.</td></tr>
<tr class="metadata-column--engineering"><td><code>snapshot_provenance_json</code></td><td><code>string</code></td><td>Source/profile subject and available pinned Delta version/table identity. File overwrite samples describe the published immutable Write checkpoint.</td></tr>
<tr class="metadata-column--audit"><td><code>_committed_by</code></td><td><code>string</code></td><td>User principal or runtime identity that committed the metadata row.</td></tr>
<tr class="metadata-column--audit"><td><code>_committed_at</code></td><td><code>timestamp</code></td><td>Timestamp when the metadata row was committed.</td></tr>
<tr class="metadata-column--audit"><td><code>_workspace_id</code></td><td><code>string</code></td><td>ID of the executing notebook’s Fabric workspace, captured when the metadata row was written.</td></tr>
<tr class="metadata-column--audit"><td><code>_workspace_name</code></td><td><code>string</code></td><td>Display name of the executing notebook’s Fabric workspace, captured when the metadata row was written.</td></tr>
<tr class="metadata-column--audit"><td><code>_notebook_id</code></td><td><code>string</code></td><td>Fabric notebook identifier captured from runtime audit context.</td></tr>
<tr class="metadata-column--audit"><td><code>_notebook_name</code></td><td><code>string</code></td><td>Fabric notebook name captured from runtime audit context.</td></tr>
<tr class="metadata-column--audit"><td><code>_metadata_lakehouse_name</code></td><td><code>string</code></td><td>Configured metadata lakehouse name used for the write.</td></tr>
<tr class="metadata-column--audit"><td><code>_activity_id</code></td><td><code>string</code></td><td>Fabric execution activity identifier for the current notebook or pipeline run.</td></tr>
</tbody></table>
</div>
