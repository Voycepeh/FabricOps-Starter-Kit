<!-- Generated file. Edit docs/releases/manifests/0.5.5.yml or the authoritative source metadata and regenerate. -->

# `profile_table`

<span class="fabricops-release-status fabricops-release-status--live">Live</span>

Package version: `0.5.5`

Qualified callable: `fabricops_kit.pipeline.profile_table.profile_table`

Source path: `src/fabricops_kit/pipeline/profile_table.py`

Frozen source ref: `v0.5.5`

[View frozen source](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/v0.5.5/src/fabricops_kit/pipeline/profile_table.py)

Signature: `profile_table(*, dataframe=None, profiling_mode: 'str | None' = 'full', store: 'str | None' = None, schema: 'str | None' = None, table_name: 'str | None' = None, table_id: 'str | None' = None, relative_path: 'str | None' = None, file_format: 'str | None' = None, read_options: 'dict[str, Any] | None' = None, grain_discovery_enabled: 'bool' = False, grain_discovery_max_columns: 'int' = 3, grain_discovery_max_candidates: 'int' = 8, frequency_columns=None, data_sample_enabled: 'bool' = False, frequency_enabled: 'bool' = False, frequency_top_n: 'int | None' = 5, frequency_max_distinct_percent: 'float | None' = 80.0, context=None, verbose: 'bool' = True)`

## Description

Profile a Spark DataFrame, a governed physical table, or Lakehouse files.

## Parameters

profiling_mode : {"essential", "full", None}, default="full"
    Essential returns exact counts and extrema with estimated scalar distinct
    ranges. Bands widen near boundaries and cannot establish uniqueness.
    Warehouse Essential reports unavailable cardinality without a verified
    estimator. Full computes exact scalar distinct counts and percentages
    over all rows. Nested columns retain counts and null statistics.
    None skips profiling and cannot accompany optional profiling activities.
dataframe : pyspark.sql.DataFrame, optional
    Supply a Spark DataFrame, a physical table identity, or a file selection.
    A DataFrame supplied with a table identity replaces the physical table read.
store : str, optional
    Configured physical store key. Supply with ``table_name`` and optional
    ``schema``, or with ``relative_path`` and ``file_format`` for Lakehouse files.
schema : str, optional
    Physical schema when the configured store uses schemas.
table_name : str, optional
    Physical table name. Required with ``store`` when ``table_id`` is
    omitted.
table_id : str, optional
    Canonical governed table identity, mutually exclusive with physical
    coordinates.
relative_path : str, optional
    File, folder, or wildcard selector beneath the configured Lakehouse Files
    root. File inputs are mutually exclusive with a DataFrame or table identity.
file_format : {"csv", "json", "parquet", "excel"}, optional
    Required with ``relative_path``. Uses the corresponding Lakehouse reader.
read_options : dict, optional
    Format-specific reader options. The configured file location and context
    cannot be overridden.
grain_discovery_enabled : bool, default=False
    Whether to discover candidate Grain keys for a governed table. False
    skips discovery queries and preserves saved Catalogue candidates.
    The caller controls when to enable discovery; no scheduling is applied.
    This option does not disable contract Grain checks. DataFrame-only
    profiling does not discover or persist candidates.
grain_discovery_max_columns : int, default=3
    Maximum columns in a candidate key. 1 checks single columns only; 2
    also checks pairs. Must be a positive integer. Wider searches can be costly.
grain_discovery_max_candidates : int, default=8
    Maximum candidate keys to retain at the smallest valid key width.
    Must be a positive integer. Discovery stops after enough keys are found;
    this limit does not cap work when no valid key exists.
frequency_columns : sequence of str, optional
    Columns to frequency profile. ``None`` automatically selects eligible
    scalar columns; an empty sequence skips frequency profiling.
data_sample_enabled : bool, default=False
    Publish a bounded eight-row Metadata sample with a successful Standard
    profile when snapshot identity is safe. Disabled pending workload verification.
    Unsupported paths record an omission; no sample-size setting is exposed.
    Raw sensitive values may be retained in METADATA_DATA_SAMPLE. Configure
    scoped sample-table access before opting in. Capture failures are isolated.
frequency_enabled : bool, default=False
    Whether to calculate frequency distributions for this call. False skips all
    frequency columns. The caller controls when to enable frequency profiling.
frequency_top_n : int or None, default=5
    Ranked values to retain after grouping all rows per selected column. ``None`` retains all.
frequency_max_distinct_percent : float or None, default=80.0
    Maximum distinct-per-non-null percentage for automatically selected
    columns. Essential uses the estimated upper endpoint when available.
    Select columns explicitly to bypass this filter. ``None`` disables it.
context : dict, optional
    Explicit pipeline context; Dry Run returns profiles without persistence.
verbose : bool, optional
    Expand the PROFILE execution summary when True. Statistical results display
    automatically even when False.

## Return value

dict
    ``profile`` contains the canonical statistical Spark DataFrame and
    ``frequency_profile`` contains the applicable canonical frequency
    Spark DataFrame, or ``None`` when no columns were selected. Governed
    ``profile`` rows additionally contain persisted snapshot identities
    and audit fields. When a table identity or file selector is supplied, ``profile_scope``,
    ``profiling_max_rows`` and ``assessment_reference`` identify coverage,
    limit and subject for optional later review. When a physical
    Lakehouse read can be pinned, ``delta_version`` identifies the version
used to calculate the profile. ``delta_table_id`` additionally identifies
the Delta table when available, distinguishing a recreated table from its
predecessor even when version numbers match.
    With sample publication enabled, ``data_sample`` contains only its Metadata
    reference, status and omission/failure reason; raw rows are stored separately.

## Usage notes

Statistical results display automatically using native Fabric notebook display
when available, with an HTML table fallback. The preview contains at most 100
column rows and 120 characters per text cell; returned DataFrames are complete.
Coverage is labelled as a complete table, supplied DataFrame, or bounded
selection, with Dry Run identified separately. Returned statistical rows are
detached from source queries for later explicit assessment without rescanning.
Display failures do not fail
successful profiling. Grain discovery and frequency remain opt-in.

The result also includes ``row_count``, reused from an existing aggregate
when available (None otherwise). No additional Spark job is run for this
metric. It describes the profiled dataset, not rows committed by a writer.

[Back to release overview](../index.md)
