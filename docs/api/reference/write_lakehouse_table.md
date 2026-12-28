# `write_lakehouse_table`

<p class="reference-catalogue-item-meta reference-catalogue-item-badges reference-lifecycle-badges">
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-live reference-lifecycle-chip-prominent">Live</span>
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-live reference-lifecycle-chip-prominent">Live since 0.1.0</span>
</p>

> This function is part of the supported FabricOps public contract. Changes to its signature, behaviour, public export, or Live-critical dependencies require Live-contract review.

Write a Spark DataFrame to a configured Fabric lakehouse Delta table.

<p class="reference-catalogue-item-meta reference-catalogue-item-badges">
<span class="reference-chip">00C_demo_setup</span>
<span class="reference-chip">02B_incremental_append_demo</span>
<span class="reference-chip">02C_scd_demo</span>
</p>

## Usage notes

Parallel processing is Spark distributed execution over DataFrame partitions, not Python threading, multiprocessing, parallel submission of separate tables, or a separate orchestration helper. repartition_by changes Spark execution partitions for the current write; partition_by changes the persisted Delta layout.


## Example usage

<div class="reference-example-usage" markdown="1">

```python
write_lakehouse_table(orders_df, "orders_clean", store="Silver", schema="demo", mode="overwrite")
```

</div>


<details class="reference-signature-details" markdown="1">
<summary>Signature</summary>

## Signature

<div class="reference-api-definition" markdown="1">

```python
def write_lakehouse_table(
    df,
    table_name: str,
    *,
    store: str='Silver',
    schema=None,
    mode='append',
    partition_by=None,
    repartition_by=None,
    options=None,
    verbose=True,
    context=None,
):
```

</div>

</details>

## Parameters

Required describes the Python signature. An optional parameter may still be needed for the selected mode or identity form; see its description. `—` means no signature default.

<div class="reference-input-table" markdown="1">

| Parameter | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `df` | `pyspark.sql.DataFrame` | Yes | `—` | Spark DataFrame to write. When ``repartition_by`` is provided, the function creates a repartitioned DataFrame for the write; it does not mutate the original DataFrame object. |
| `table_name` | `str` | Yes | `—` | Lakehouse table name. Supply ``schema`` and ``table_name`` separately; do not pass a qualified name such as ``schema.table`` through ``table_name``. |
| `store` | `str` | No | `'Silver'` | Logical Lakehouse store key from ``00_env_config``. FabricOps resolves the selected workspace_id, workspace, Lakehouse item, optional schema, table name, and OneLake Delta path under the Lakehouse ``Tables`` area. |
| `schema` | `str or None` | No | `None` | Optional schema override for schema-enabled Lakehouses. |
| `mode` | `{"append", "overwrite", "errorifexists", "ignore"}` | No | `'append'` | Controls how the target table is written. ``append`` adds rows, ``overwrite`` may replace existing table data and should be selected explicitly, ``errorifexists`` fails when the destination exists, and ``ignore`` skips the write when the destination exists. |
| `partition_by` | `str or list[str] or tuple[str, ...]` | No | `None` | Optional column name or collection of columns used to physically partition the persisted Delta table. This controls the table's stored layout and is separate from Spark execution repartitioning. Use columns with appropriate cardinality and stable downstream filtering value. |
| `repartition_by` | `int or str or list[str] or tuple[str, ...]` | No | `None` | Optional Spark repartitioning instruction applied immediately before the write. A positive integer controls the number of Spark execution partitions. A column name or collection of column names redistributes rows by those keys. A list or tuple beginning with a positive integer supplies both the partition count and the distribution columns. Repartitioning triggers a shuffle and should be used deliberately for large, under-partitioned, or skewed datasets. |
| `options` | `dict` | No | `None` | Additional Spark Delta ``DataFrameWriter`` options passed to the underlying write operation, such as ``mergeSchema`` or ``overwriteSchema`` where supported by the active Spark runtime. FabricOps forwards these options and does not claim schema evolution unless the supplied Spark/Delta option supports it. |
| `verbose` | `bool` | No | `True` | Whether to print the resolved output path before writing. |
| `context` | `dict[str, Any]` | No | `None` | Active Fabric context override. |

</div>

## Advanced examples

<div class="reference-example-usage" markdown="1">

Small lookup table without explicit repartitioning:

```python
write_lakehouse_table(
    small_lookup_df,
    "COUNTRY_REGION_MAPPING",
    store="Silver",
    schema=DATA_SCHEMA,
    mode="overwrite",
)
```

A small lookup table generally does not need explicit repartitioning.
Forcing many Spark partitions for a small dataset can create unnecessary
shuffle work and many small output files.

Integer repartitioning for a large dataset:

```python
write_lakehouse_table(
    large_df,
    "STUDENT_ENROLMENT_CURATED",
    store="Silver",
    schema=DATA_SCHEMA,
    mode="overwrite",
    repartition_by=32,
)
```

The DataFrame is shuffled into 32 Spark partitions before the Delta write.
This is appropriate only when the dataset is large enough to benefit from
additional parallel tasks.

Column-based repartitioning:

```python
write_lakehouse_table(
    large_df,
    "STUDENT_ENROLMENT_CURATED",
    store="Silver",
    schema=DATA_SCHEMA,
    mode="overwrite",
    repartition_by=["academic_year", "semester"],
)
```

Combined Spark repartitioning and physical Delta partitioning:

```python
write_lakehouse_table(
    large_df,
    "STUDENT_ENROLMENT_CURATED",
    store="Silver",
    schema=DATA_SCHEMA,
    mode="overwrite",
    repartition_by=32,
    partition_by=["academic_year"],
)
```

Here, Spark first creates 32 execution partitions to distribute the write
work. The resulting Delta table is physically partitioned by
``academic_year``. The number of Spark execution partitions is not the same
thing as the number of physical table partition values.

Large historical dataset pattern:

```python
write_lakehouse_table(
    enrolment_df,
    "STUDENT_ENROLMENT_HISTORY",
    store="Silver",
    schema=DATA_SCHEMA,
    mode="overwrite",
    repartition_by=48,
    partition_by=["academic_year"],
)
```

This pattern is intended for a large historical dataset containing millions
of rows. The value ``48`` is an example, not a universal recommendation.

</div>

## Returns

None
    The function performs the Spark Delta write before returning.

### Return interpretation

No value is returned; successful completion means the configured Lakehouse write was submitted.

## Raises / Errors

Raises ValueError for unsafe names, invalid write modes, or non-lakehouse targets.

### Common failure causes

- Zero or negative repartition counts, unsupported repartition_by types, empty lists/tuples, non-string column values after any leading partition count, or missing repartition columns.
- Invalid partition_by columns, schema mismatch, append-versus-overwrite conflicts, or unintended destructive overwrite.
- Insufficient write permissions, concurrent writes to the same target table, partial or failed Delta commits, empty DataFrame handling, small-file risk, or Spark shuffle failure.

## Notes

<div class="reference-docstring-notes" markdown="1">

Canonical metadata keys
    Writes through the Metadata store enforce the diagram primary key as a
    non-null, non-blank unique row identity. Duplicate inserts fail atomically.
    Existing tables require setup_metadata_tables() before using this protocol.
    For existing canonical metadata, options are limited to txnAppId,
    txnVersion and userMetadata; schema or partition changes require setup
    or an explicit metadata migration. Ordinary business table writes retain
    their writer options. External writers must follow the same protocol
    to preserve uniqueness.

Parallel processing and write concurrency
    Spark writes DataFrame partitions concurrently across available
    executors. ``write_lakehouse_table`` can repartition the input
    DataFrame before writing, allowing the caller to influence how many
    Spark tasks participate in the write and how records are distributed
    between those tasks.

    This is distributed Spark execution, not Python thread-level
    concurrency. The function does not start multiple Python writers and
    does not submit the same table write several times.

    Repartitioning can improve throughput when the existing DataFrame has
    too few partitions, poorly distributed partitions, or severe data
    skew. It also introduces a Spark shuffle, so increasing the partition
    count does not automatically make every write faster.

Integer repartitioning
    Passing a positive integer to ``repartition_by`` redistributes the
    DataFrame into that number of Spark partitions before writing by
    calling ``df.repartition(number)``. Spark can then schedule up to that
    many partition-writing tasks, subject to available executor capacity
    and Spark/Delta writer behaviour.

Column-based repartitioning
    Passing a column name, string-only list, or string-only tuple repartitions
    the DataFrame by the selected values before writing by calling
    ``df.repartition(*columns)``.
    Rows with the same partitioning key are routed consistently according
    to Spark's hash partitioning. Column-based repartitioning can help
    distribute a large write using meaningful keys, but low-cardinality or
    heavily skewed keys can create unbalanced partitions. This does not
    physically partition the stored Delta table unless ``partition_by`` is
    also supplied. A list or tuple such as ``(32, "academic_year",
    "semester")`` calls ``df.repartition(32, "academic_year",
    "semester")`` and controls both Spark task count and distribution keys
    for the current write.

Repartitioning versus physical Delta partitioning

    | Setting | Affects | Purpose | Persisted in table layout |
    | --- | --- | --- | --- |
    | ``repartition_by`` | Spark DataFrame before writing | Controls task parallelism and row distribution during the write | No |
    | ``partition_by`` | Delta table files and folders | Organizes stored data by selected columns for pruning and maintenance | Yes |

    ``repartition_by`` changes the DataFrame's Spark execution partitions
    before the write. It affects how Spark performs the current operation
    but does not define the long-term physical partition columns of the
    Delta table.

    ``partition_by`` defines the physical Delta table partition layout. It
    should be selected based on query patterns, cardinality, data volume,
    and file-management considerations rather than being used as a general
    concurrency switch.

    Both options may be used together when the execution distribution and
    persisted Delta layout intentionally serve different requirements.

Implementation sequence
    The function validates the DataFrame writer, validates the table
    identity and write mode, resolves the Lakehouse store and optional
    schema, validates ``repartition_by``, calls ``df.repartition(number)``
    for a positive integer, ``df.repartition(*columns)`` for a column
    name/list/tuple, or ``df.repartition(number, *columns)`` when a list or
    tuple begins with a positive integer, passes the resulting DataFrame to
    the Delta writer,
    applies ``partition_by`` only to the physical Delta write
    configuration, executes the selected write mode, and returns ``None``.
    It does not resolve Data Contracts or processing strategies and does
    not commit pipeline metadata.

Performance notes
    The existing number of DataFrame partitions may already be
    appropriate. Check the workload before forcing repartitioning. Too few
    partitions can underuse available Spark executors and produce very
    large individual write tasks. Too many partitions can increase shuffle
    overhead and create excessive small files. Repartitioning by a skewed
    column may concentrate a large proportion of records in only a few
    tasks. Physical Delta partitioning with high-cardinality columns can
    create excessive directories and small files. Repartitioning improves
    the opportunity for concurrent Spark task execution but does not
    override cluster capacity, lakehouse service limits, locking
    behaviour, or concurrent-operation constraints.

Errors and edge cases
    ``repartition_by`` rejects zero or negative integers, missing columns
    when DataFrame columns are available, unsupported types, empty lists or
    tuples, and non-string column values after any leading partition count. Invalid ``partition_by`` columns, schema mismatch,
    append-versus-overwrite conflicts, insufficient permissions,
    concurrent writes to the same target table, partial or failed Delta
    commits, empty DataFrames, small-file risk, and Spark shuffle failures
    are handled by Spark/Delta or the configured Fabric runtime. The
    function does not make simultaneous independent writes to the same
    business table safe. Canonical Metadata appends retry only confirmed
    aborted Delta concurrency transactions with bounded jittered backoff.
    Permission errors and unknown commit outcomes propagate without replay.

Side effects
    This function performs a physical Delta table write and triggers Spark
    execution. Depending on the selected mode, it may create, append to,
    replace, or overwrite the target table. ``repartition_by`` triggers a
    shuffle before the write. ``partition_by`` affects the persisted Delta
    layout.

</div>

## Behavior and scope

<div class="reference-docstring-intro" markdown="1">

``write_lakehouse_table`` writes a Spark DataFrame to a Fabric lakehouse
table using the configured FabricOps store, schema, table name, and write
settings. It supports Spark-side repartitioning before the write so large
datasets can be processed by multiple Spark tasks concurrently.

The function also supports physical Delta table partitioning when
``partition_by`` is supplied. Spark execution repartitioning and Delta
table partitioning solve different problems and should not be treated as
interchangeable.

Use this function after a pipeline DataFrame has been prepared and passed
the required validation or guardrail checks. For small datasets, use the
default write path without forcing repartitioning. For large datasets,
including datasets containing millions of rows, use ``repartition_by``
when additional Spark write parallelism is needed. Use ``partition_by``
only when the persisted Delta table should be physically organized by
stable, commonly filtered columns. Do not add physical partitions merely to
make one write faster.

</div>

## See also

- [Templates](https://github.com/Voycepeh/FabricOps-Starter-Kit/tree/main/templates/notebooks)

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/io/write_lakehouse_table.py:19`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/io/write_lakehouse_table.py#L19-L350">View on GitHub</a>
</div>


<details class="reference-implementation-details" markdown="1">
<summary>Maintainer architecture details</summary>

## Contract impact

| Property | Value |
| --- | --- |
| Lifecycle | <span class="reference-chip reference-lifecycle-chip reference-lifecycle-live">Live</span> |
| Live since | 0.1.0 |
| Discontinued in | — |
| Contract classification | Live public function |
| Contract risk | Live |
| Live-critical dependencies | 31 |

### Release history

| Status | Version |
| --- | --- |
| Live | 0.1.0 |
| Live | 0.2.0 |
| Live | 0.2.5 |
| Live | 0.3.0 |
| Live | 0.3.1 |
| Live | 0.4.0 |
| Live | 0.4.1 |
| Live | 0.5.0 |
| Live | 0.5.1 |
| Live | 0.5.2 |
| Live | 0.5.3 |
| Live | 0.5.4 |
| Live | 0.5.5 |

### Live-critical dependencies

<ul class="reference-compact-list">
<li><code>fabricops_kit.config.metadata_schemas.audit_schema_fields</code></li>
<li><code>fabricops_kit.config.metadata_schemas.build_metadata_schema</code></li>
<li><code>fabricops_kit.config.metadata_schemas.metadata_table_owner</code></li>
<li><code>fabricops_kit.config.metadata_schemas.metadata_table_physical_schema</code></li>
<li><code>fabricops_kit.config.metadata_schemas.metadata_table_schema_registry</code></li>
<li><code>fabricops_kit.config.shared._get_fabric_runtime_context</code></li>
<li><code>fabricops_kit.config.shared._get_fabric_runtime_metadata</code></li>
<li><code>fabricops_kit.config.shared._normalize_path_config</code></li>
<li><code>fabricops_kit.config.shared.get_default_fabric_context</code></li>
<li><code>fabricops_kit.config.shared.get_store</code></li>
<li><code>fabricops_kit.config.shared.resolve_fabric_context</code></li>
<li><code>fabricops_kit.io.shared._commit_metadata_files</code></li>
<li><code>fabricops_kit.io.shared._join_lakehouse_area_path</code></li>
<li><code>fabricops_kit.io.shared._normalize_schema_name</code></li>
<li><code>fabricops_kit.io.shared._normalize_table_name</code></li>
<li><code>fabricops_kit.io.shared._resolve_lakehouse_schema</code></li>
<li><code>fabricops_kit.io.shared._resolve_lakehouse_table_path</code></li>
<li><code>fabricops_kit.io.shared._run_file</code></li>
<li><code>fabricops_kit.io.shared._validate_lakehouse_store</code></li>
<li><code>fabricops_kit.io.shared._validate_warehouse_store</code></li>
<li><code>fabricops_kit.io.shared.normalize_write_mode</code></li>
<li><code>fabricops_kit.io.shared.repartition_dataframe_for_write</code></li>
<li><code>fabricops_kit.io.shared.resolve_configured_lakehouse_table</code></li>
<li><code>fabricops_kit.io.shared.resolve_lakehouse_table_location</code></li>
<li><code>fabricops_kit.io.shared.resolve_store</code></li>
<li><code>fabricops_kit.io.shared.retry_delta_metadata</code></li>
<li><code>fabricops_kit.io.shared.split_repartition</code></li>
<li><code>fabricops_kit.io.shared.validate_dataframe_writer</code></li>
<li><code>fabricops_kit.io.shared.validate_metadata_primary_key</code></li>
<li><code>fabricops_kit.io.shared.write_delta_path</code></li>
<li><code>fabricops_kit.io.shared.write_metadata_frame</code></li>
</ul>


</details>
