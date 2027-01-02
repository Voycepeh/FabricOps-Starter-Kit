# Profiling and run evidence

Start with the [Engineering Dashboard](../metadata-dashboard-architecture.md) to investigate a run. Use the metadata tables below for individual operations.

## Inspect a completed run { #what-evidence-do-i-get-after-a-run }

![Typed operational outcomes, profiling, lineage, guardrails, and checkpoints.](../assets/engineering/operational-evidence.svg){ .fabricops-section-evidence }

Start with the [completed 02A run](../guided-demo/02-build-and-run-etl.md#successful-pipeline-run). Use its Run ID to look up the recorded operations.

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

## Choose a profiling mode { #how-is-profiling-scheduled-without-a-data-contract }

| Mode | What appears in the notebook |
| --- | --- |
| Essential (notebook default) | Schema and available counts. No automatic statistics or row preview. |
| Full (Python API default) | Operation profiles and up to 1,000 rows. Set `preview_rows=0` to hide values. |
| `None` | No automatic statistics or preview. |

Required checks and Catalogue observations are independent of the preview. A Write preview shows the returned batch. Check publication records for committed counts.

??? info "Profiling cost, scheduling and distinct counts"

    The Python API defaults to `setup_pipeline(profiling_mode="full", preview_rows=1000)`. Full profiles each operation’s DataFrame and displays up to 1,000 actual rows in notebook output. A Write preview describes the returned batch. Its size can differ from rows committed and the target total. Spark chooses the order. Set `preview_rows=0` to hide sensitive values. Previewing can trigger a Spark job and is independent of `profiling_max_rows` and persisted samples.

    Full reuses the current operation’s Standard profile when available. Otherwise it calculates session statistics separately from the physical table schedule. Optional Grain, Frequency, sample and sensitivity switches require Full in pipelines. Grain and Frequency run on the first eligible physical table profile for sufficient scope. File history is per run and operation. Samples accompany due Standard profiles.

    **Custom SQL** runs Standard profiling on each returned result in Full mode. The query result includes SQL filters, joins and aggregation, before any downstream Spark changes. This can materialize a large result during Read. Unbounded profiling caches it until the session closes. Column statistics stay in the session. The Run records the complete count with `query_profile` when that profile supplied it. Physical table snapshots, optional table activities and their schedules remain separate. Set `profiling_mode=None` to skip this work. For any orchestrated Read, FabricOps reuses an exact count from an eligible observation, Data Quality check or fresh profile covering the returned input. A bounded profile below its limit has exhausted the input. Reaching the limit leaves the total unknown.

    When no exact count is available, the summary shows **Skipped to avoid an extra scan**. Persistent runs save the Read in `METADATA_PIPELINE_RUN.operations` with `rows_read` null and `metrics.measurement_source` set to `skipped_to_avoid_extra_scan`. A measured zero remains zero. Dry Run retains the same decision in the session only. FabricOps never substitutes a historical table count or a downstream Write input count.

    Full Reads and fresh Overwrites can profile the available complete input when due. Query and incremental Reads, append, SCD and recovered Writes defer separate table scans to `profile_table()`. File statistics describe the supplied selection. A positive row limit describes only that bounded selection. It can still require more physical I/O. A bounded completion cannot satisfy an unrestricted request, and Essential cannot satisfy Full. Changed settings require a new validated promotion.

    Standalone `profile_table(profiling_mode="essential")` uses Spark HyperLogLog++ with relative standard deviation 0.1. Bands cover a 20% margin around the estimate, widened to adjacent display bands and clipped to feasible non-null counts. This heuristic is not a confidence interval. Only exact results populate `distinct_count` and `distinct_percent` (denominator includes null rows). A proven zero or singleton is exact. Warehouse SQL Essential leaves other cardinalities unavailable until estimator support is verified. Nested columns retain null statistics. Historical quartiles remain readable. Frequency top-N limits output after grouping.

## Bounded dataset samples { #bounded-dataset-samples }

Set `data_sample_enabled=True` in `setup_pipeline()` or `profile_table()` to request sample publication. Verify Metadata permissions first.

Engineering collects at most 32 candidate rows in one bounded action and selects up to eight diverse intact rows in local memory. Nulls, names and cross-column relationships are retained. No distributed diversity search, frequency calculation, random sorting or source count is added. The separate `METADATA_DATA_SAMPLE` record references the physical asset, Standard profile snapshot and Run. `METADATA_PIPELINE_RUN` contains only the sample reference and capture status.

For full Lakehouse profiles, requesting samples can add a version-pinned table read so the statistics and samples share a snapshot. Pipeline file creates and overwrites can sample the checkpointed batch after successful publication. Warehouse and unversioned selections record an omission. Standalone file profiling with publication enabled publishes its profile and an explicit sample omission; it does not pretend an unversioned read is a stable snapshot. DataFrame-only profiling has no governed identity and remains transient.

Capture and sample-write failures do not fail Read/Write and never replay a business write. Oversize rows, unsupported schemas and samples that cannot fit the payload limit are omitted entirely. Limits are 256 columns, 16 KiB per candidate row/schema and 128 KiB for the retained sample. These are implementation bounds, not tuning controls. A bounded row operation may still read more physical data on some connectors, so those paths require performance verification before support is enabled.

Raw sensitive values can be retained. Before opting in, provision table-level access to `METADATA_DATA_SAMPLE` in the configured Engineering Metadata schema: scoped Engineering publication and authorized Governance reviewer reads only. Broad Metadata readers must not automatically receive access to raw samples. Confirm the effective Fabric/OneLake permissions; setup creates the schema and table but does not grant reviewer access. Revoke access and disable publication if the boundary cannot be enforced.

See [the sample benchmark results and remaining verification gates](../maintainer/data-sample-performance.md).

## Trace file operations { #how-is-file-metadata-persisted }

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

A Read records participation before it returns. A Write publishes first and commits its staged profiles afterwards. Check the failed Run before retrying because a target or an earlier metadata update may already exist. Metadata retries never replay the business Write.

Dry Run and standalone file I/O do not persist participation. See [Read and Write](read-write.md#how-do-i-write-lakehouse-files) for file publication options.

### Table and file participation examples

??? info "Example notebook and recorded operations"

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

### Upgrade an existing Data Catalogue

??? info "Catalogue migration and rollback"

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

### Upgrade existing metadata

??? info "File and table metadata migration"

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

**Next:** [Engineering Dashboard](../metadata-dashboard-architecture.md) · [Metadata Tables](../reference/metadata.md) · [Processing State setup](../maintainer/processing-state.md).
