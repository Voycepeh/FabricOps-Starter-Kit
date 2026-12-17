# Observability and Operational Evidence

Profiling, run evidence, file metadata and bounded dataset samples.

## How is profiling scheduled without a Data Contract?

[`setup_pipeline()`](../api/reference/setup_pipeline.md) owns Standard profiling, Grain discovery and Frequency for the whole execution, independently of mandatory Guardrails. Standard profiling is enabled by default (`profiling_enabled=True`, `profiling_interval_days=1`); `profiling_max_rows=None` profiles the full available physical scope. A positive row cap produces **bounded, selection-only statistics**, not authoritative full-table totals or uniqueness. Grain discovery and Frequency both default to `False` and can be enabled separately.

??? info "Under the Hood — shared profiling eligibility"

    A due Standard profile follows the configured interval and prior confirmed physical-table completion history; opt-in Grain discovery and Frequency each run once per physical table when sufficient scope is available. A bounded completion cannot suppress a later full-table request. Profiling schedules do not change mandatory Grain uniqueness, Freshness, Schema or Data Quality checks, and they do not bound complete-source Source Drift evidence. See [`setup_pipeline()`](../api/reference/setup_pipeline.md) for exact controls.

## What evidence do I get after a run?

![Typed operational outcomes, profiling, lineage, guardrails, and checkpoints.](../assets/engineering/operational-evidence.svg){ .fabricops-section-evidence }

- physical table and file identity, latest observed schema and processing information in [`METADATA_DATA_CATALOGUE`](../reference/metadata/metadata_data_catalogue.md);
- Standard and Grain profile outcomes in [`METADATA_DATA_PROFILED`](../reference/metadata/metadata_data_profiled.md), plus Frequency results in [`METADATA_DATA_PROFILED_FREQUENCY`](../reference/metadata/metadata_data_profiled_frequency.md);
- registered source/target pipeline participation in [`METADATA_PIPELINE_RUN.operations`](../reference/metadata/metadata_pipeline_run.md);
- aggregate Guardrail results and continuation decisions in [`METADATA_GUARDRAIL_RESULTS`](../reference/metadata/metadata_guardrail_results.md);
- publication receipts, accepted checkpoints and Source Drift baselines in [Processing State](../maintainer/processing-state.md);
- the authoritative complete, failed or incomplete outcome in [`METADATA_PIPELINE_RUN`](../reference/metadata/metadata_pipeline_run.md).

??? info "Under the Hood — persistence and trade-offs"

    Persistent evidence is committed only at the applicable execution and finalization boundaries. Multiple target writes are independent publications, not one cross-target atomic transaction. Whole-table profiling, Frequency distributions and full Source Observation add compute and should be scheduled deliberately.

    The pipeline resolves each asset’s store through the active configuration. FabricOps requires one active Data Catalogue parent for new Profile, Frequency, and Access records using `asset_workspace_id + table_id + asset_type`. Delta stores each table independently. The solid lines in the ERD indicate application-level validation. Pipeline Run routing stays scoped to the active configuration. `_workspace_id` and `_workspace_name` describe the executing notebook. Run operations record source and target participation with `operations[].asset_workspace_id`.

    Retained evidence may use the old workspace convention. Data Contract authoring uses exact retained Run bindings for cross-workspace Profile lookups. Existing frozen Contracts and historical observations keep their saved payloads.

</div>


### Upgrade an existing Data Catalogue

Pause writers, then run `setup_metadata_tables(config=CONFIG, workspace_id=WORKSPACE_ID)` to upgrade the shared Metadata Lakehouse. Resume writers on the upgraded package after setup reports `ready`. Rerun setup after resolving any reported error. Tables that already upgraded retain their current Delta version.
The Catalogue and Contract Activation rename their physical workspace columns in
place. Existing Profile, Frequency, Access and Guardrail rows keep unverified
workspace values as `legacy_workspace_id`. Setup can identify physical file
profiles by their existing FILE identity and physical Access observations by
their TABLE marker. Contract authoring can use retained Run evidence to resolve
legacy profile locations.

Each upgraded table reports its pre-upgrade Delta version. Keep writers paused
while reconciling any later writes and restoring affected tables to the reported
versions. For direct metadata queries, use `asset_workspace_id` in the Catalogue
join and look up `asset_workspace_name` on the matching Catalogue row.

Pause pipelines that write to the shared Metadata Lakehouse and run `setup_metadata_tables()` with the original configuration-scope FabricStore mappings available. Setup checks each legacy TABLE row against its original FabricStore mapping and requires a matching stored item ID or retained successful Pipeline Run binding. Resolve any missing or conflicting evidence before proceeding. FILE rows are validated against their stored physical selector. The setup identity needs permission to read the display names of remote workspaces.

Setup validates active and inactive legacy column definitions, copies the active definitions and their original IDs to `columns_json`, then retires the legacy rows and fields in one Delta commit. SQL NULL means the schema has not been observed. An empty JSON array means the observed schema is empty. If setup reports a missing or conflicting mapping, verify the original store and asset records before rerunning.

Record the Catalogue result's `pre_upgrade_version`. To roll back, keep writers paused, check for writes after the upgrade, restore that Delta version using the returned recovery command, and run the matching prior FabricOps version. Later Catalogue writes require reconciliation before restore. Retain the Delta files for the rollback window.

## How is file metadata persisted?

**Files use the same metadata tables and operation boundary as tables.** `asset_type`
is `TABLE` or `FILE`. Table IDs and Column IDs retain their existing meaning;
files reuse the stable identity value resolved from physical workspace, Lakehouse item
and normalized relative selector as `table_id`. Both asset types use deterministic
`column_id` values derived from that identity and normalized column name. Replacing content at the same path preserves
that selector identity. Format and reader options do not change it.

| Metadata table | File behavior |
| --- | --- |
| `METADATA_DATA_CATALOGUE` | One `FILE` row per physical selector with workspace, item, path, format, active flag and observation timestamps. The existing file identity is stored in `table_id` and the latest observed fields are stored in `columns_json`. |
| `METADATA_DATA_PROFILED` | Per-column file snapshot metrics, common Table/Column IDs, column name, Run ID, role and selection scope. The common `table_id` identifies the file. Each profiling observation records per-column statistics. |
| `METADATA_DATA_PROFILED_FREQUENCY` | Ranked file distributions linked to the profile snapshot; independent frequency work has no statistical `profile_id`. |
| `METADATA_GUARDRAIL_RESULTS` | Schema, Data Quality, Grain and Freshness writers retain common Table IDs and explicit asset_type and exact selected Contract and rule versions. Failed checks remain outcomes, not successful lineage. No Contract means no invented checks. |
| `METADATA_PIPELINE_RUN` | Existing typed file operations and source associations; profiling JSON also records file identity and committed snapshots. Run ID identifies the attempt, and `_activity_id` correlates it with Fabric activity. The operation records the physical asset workspace. |
| `METADATA_DATA_CONTRACT`, `METADATA_DATA_CONTRACT_ACTIVATION` | Existing file source selectors and authored/activated Contract versions; execution does not manufacture Contracts or Governance decisions. |
| `METADATA_PIPELINE_ACTIVATION`, `METADATA_PIPELINE_REGISTRY` | Existing reviewed file Read configuration. Governed file targets remain unsupported and fail closed. |
| Processing State | Table incremental checkpoints, Source Drift baselines and publication receipts retain their existing semantics; files have no equivalent incremental/SCD implementation. |
| `METADATA_DATA_ACCESS`, `METADATA_DATA_STEWARD`, `METADATA_DATA_AGREEMENT` | SQL permission scans and Governance-owned authored records keep their current responsibilities; file IO does not create synthetic rows. |

File Reads commit successful participation before returning, including Reads with
profiling disabled. File Writes commit target participation after publication.
Profile aggregates calculated before overwrite are staged until the operation
succeeds. Failures propagate through the existing operation and Run handling;
a metadata failure after publication reports that publication already occurred.
Commits across metadata tables are not atomic: inspect the failed Run before
retrying, because an earlier profile or Catalogue merge may already have committed.
Metadata conflict retries do not replay the business Write.
Dry Run and standalone foundational file IO do not persist these records.
Repeated merges use deterministic participation and snapshot IDs. Finalization
does not replay file IO or insert duplicate participants.

A table Read followed by a file Write records both assets in the same Run.
The operation records show participation and retain the physical destination.
Exact DataFrame transformations are defined by the notebook code.

### Upgrade existing metadata

Run `setup_metadata_tables()` using the configured Metadata store while pipelines
are stopped. Nullable additions use the existing empty Delta schema-evolution append.
Existing operational `source_id` columns are consolidated into `table_id` by the
existing atomic migration utility. Conflicting populated identities block the
upgrade. Only after values are copied and validated is the redundant column removed.
File profile/frequency rows receive canonical Column IDs from their identity and
column name. Historical lineage IDs, profile IDs, audit values, extension columns,
and retained Run/Contract JSON remain intact. Repeated setup is safe.

| Table | Common identity and schema changes |
| --- | --- |
| Catalogue | One row per physical `asset_workspace_id`, `table_id` and `asset_type`. Successful full-schema observations update `columns_json` even when profiling is disabled. |
| Profile and Frequency | Common `table_id` and `column_id`, plus `asset_type`, file `run_id` and role. |
| Guardrail Results | Existing file `source_id` values move into common `table_id`; `asset_type` distinguishes files. |
| Contracts and activations | Common `table_id` and `asset_type`; frozen historical payload bytes and hashes remain unchanged. New payloads use format version 2. |
| Pipeline Run | New version 4 operations use `table_id`, `asset_type` and typed `source_assets` for table and file inputs. Run operations store `asset_workspace_id` directly beside `table_id` and `asset_type`; file selectors and profiling bindings use the same field name. Retained JSON and approved package hashes are preserved. Historical JSON is unchanged. |

For tables, historical null asset types are interpreted as TABLE. Source descriptors
in new authored Contracts, activations and public file results all use
`table_id` and `asset_type`. Submission packages use format version 2; existing
approved version 1 packages retain their original digests. No second operational identity column is needed. File-specific
processing still checks `asset_type`; a common identifier does not enable table-only
SCD, incremental checkpoint or SQL access processing for files.

The migration records its pre-upgrade Delta version. Restore that version together
with the prior package before resuming pipelines if rollback is required. Do not
roll back only the package after consolidating populated operational columns.

### Table and file participation examples

```python
pipeline = setup_pipeline(pipeline_mode="Ungoverned")
source = orchestrate_read(store="Bronze", relative_path="inventory/inventory.xlsx", file_format="excel")
orchestrate_write(source["dataframe"], store="Silver", schema="demo",
                  table_name="inventory_clean", write_mode="overwrite")
finalize_pipeline(pipeline)

pipeline = setup_pipeline(pipeline_mode="Ungoverned")
source = orchestrate_read(store="Silver", schema="demo", table_name="inventory_clean")
orchestrate_write(source["dataframe"], store="Bronze", relative_path="exports/inventory.csv",
                  file_format="csv", write_mode="overwrite")
finalize_pipeline(pipeline)
```

The second example records a TABLE source and FILE target. File profiles describe
the supplied Write DataFrame, not a post-publication scan of an appended dataset.
The Data Contract editor reads persisted file profiles and frequency values by
the shared Table/Column IDs. It reads file participation from Run operations.
File profiling eligibility remains per execution because selectors can change
contents without changing identity. Bounded profiles never claim full coverage.

## Bounded dataset samples

`setup_pipeline(data_sample_enabled=True)` opts into sample publication only when Standard profiling is due. `profile_table(data_sample_enabled=True, ...)` uses the same capture and publication path for standalone profiling. The default is **False** until the full workload and Metadata permissions have been verified; there is no sample-size setting.

Engineering collects at most 32 candidate rows in one bounded action and selects up to eight diverse intact rows in local memory. Nulls, names and cross-column relationships are retained. No distributed diversity search, frequency calculation, random sorting or source count is added. The separate `METADATA_DATA_SAMPLE` record references the physical asset, Standard profile snapshot and Run. `METADATA_PIPELINE_RUN` contains only the sample reference and capture status.

Versioned Lakehouse table profiles reuse the exact pinned Delta input, including profiles of committed Write output. Overwrite/new file Writes can reuse the existing materialized Write checkpoint. Append file Writes, unversioned file selections and Warehouse paths omit raw sampling and record why. Standalone file profiling with publication enabled publishes its profile and an explicit sample omission; it does not pretend an unversioned read is a stable snapshot. DataFrame-only profiling has no governed identity and remains transient.

Capture and sample-write failures do not fail Read/Write and never replay a business write. Oversize rows, unsupported schemas and samples that cannot fit the payload limit are omitted entirely. Limits are 256 columns, 16 KiB per candidate row/schema and 128 KiB for the retained sample. These are implementation bounds, not tuning controls. A bounded row operation may still read more physical data on some connectors, so those paths require performance verification before support is enabled.

Raw sensitive values can be retained. Before opting in, provision table-level access to `METADATA_DATA_SAMPLE` in the configured Engineering Metadata schema: scoped Engineering publication and authorized Governance reviewer reads only. Broad Metadata readers must not automatically receive access to raw samples. Confirm the effective Fabric/OneLake permissions; setup creates the schema and table but does not grant reviewer access. Revoke access and disable publication if the boundary cannot be enforced.

See [the sample benchmark results and remaining verification gates](../maintainer/data-sample-performance.md).
