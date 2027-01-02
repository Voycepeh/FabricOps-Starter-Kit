# Read, transform and write

Choose the source and target independently, using the same pipeline across configured stores. Read and Write modes control data movement; the project owns the PySpark transformation.

[Read & Write Modes](../reference/read-and-load-strategies.md#common-combinations) · [PySpark Transformation](../reference/pyspark-transformation.md) · [02 notebook walkthrough](../guided-demo/02-build-and-run-etl.md)

## Read tables and files { #how-do-i-read-lakehouses-warehouses-and-files }

For registered table pipelines, the same [`orchestrate_read()`](../api/reference/orchestrate_read.md) call shape works across configured Lakehouse and Warehouse stores. FabricOps resolves the store type internally:

![Logical store resolution and distinct Lakehouse file helper APIs.](../assets/engineering/fabric-sources.svg){ .fabricops-section-evidence }

- Lakehouse tables use OneLake Delta paths.
- Warehouse tables use the Fabric Spark connector.
- Full reads accept `query`: Spark SQL for Lakehouses and T-SQL pushed down to Warehouses. Incremental reads retain framework-owned bounds and reject caller SQL.
- Lakehouse SQL uses the declared `table_name` or `schema.table_name`, with optional aliases, CTEs and self joins. FabricOps binds it to the configured OneLake source, including cross-workspace stores, instead of the notebook's default Lakehouse. Other physical sources, paths and table functions are rejected.
- A simple `SELECT TOP (100) id FROM demo.orders ORDER BY id` on a Lakehouse can become Spark `LIMIT 100`. `TOP PERCENT`, `WITH TIES`, functions and compound T-SQL are rejected with a source-specific error. Write native Spark SQL for these cases. SQL endpoint fallback is not available because the store configuration does not identify a Lakehouse SQL endpoint. Use Spark backticks for quoted identifiers; bracket conversion is limited to simple TOP queries.

Omit `query` for a plain table Read. SQL does not register additional sources. The declared table remains the governed participant.

??? info "Read files without a pipeline"

    For direct, lower-level file access outside a pipeline, the format-specific foundational functions remain available: [`read_lakehouse_csv()`](../api/reference/read_lakehouse_csv.md), [`read_lakehouse_excel()`](../api/reference/read_lakehouse_excel.md), [`read_lakehouse_json()`](../api/reference/read_lakehouse_json.md) and [`read_lakehouse_parquet()`](../api/reference/read_lakehouse_parquet.md). For pipeline reads of files, prefer `orchestrate_read()` so the file participates in the usual read stages and operational evidence.

??? info "Under the Hood — store and file routing"

    `00_env_config` maps logical aliases to workspace IDs, item IDs, physical names and store types. Internal [`resolve_fabric_context()`](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/config/shared.py#L108), [`get_store()`](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/config/shared.py#L823) and [`resolve_store()`](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/io/shared.py#L155) select the location. Table callers do not choose a Lakehouse versus Warehouse reader.

    File helpers resolve the same logical Lakehouse store but operate under its `Files` area. [`orchestrate_read()`](../api/reference/orchestrate_read.md) selects [`read_lakehouse_table()`](../api/reference/read_lakehouse_table.md), [`read_warehouse_table()`](../api/reference/read_warehouse_table.md) or [`read_warehouse_query()`](../api/reference/read_warehouse_query.md). Table publication ultimately uses [`write_lakehouse_table()`](../api/reference/write_lakehouse_table.md) or [`write_warehouse_table()`](../api/reference/write_warehouse_table.md); file targets can be published through `orchestrate_write()` in Ungoverned mode (Preview); Governed file targets remain blocked until file-target promotion is supported.

[![Full Read output and order rows in the Fabric demo](../assets/2a/Read_Block_Output.png)](../assets/2a/Read_Block_Output.png){ .fo-screenshot }

### Read a Lakehouse file

Use Full Read for CSV, JSON, Parquet or Excel. Supply a path under the configured Lakehouse Files root. You can select a file, folder or wildcard such as `incoming/*.csv`. Warehouse stores and brace expansion are unsupported.

```python
source = orchestrate_read(
    store="Bronze", relative_path="demo/orders.csv", file_format="csv",
    read_options={"header": True, "inferSchema": True},
)
orders = source["dataframe"]
```

The file ID identifies the selector. Files have no incremental checkpoints or Source Drift checks. See [file metadata](observability.md#how-is-file-metadata-persisted) for participation and profiling.

## Run SQL at the source { #how-does-sql-query-pushdown-reduce-data-transferred-to-spark }

For a **Full Read**, pass `query` to [`orchestrate_read()`](../api/reference/orchestrate_read.md). FabricOps preserves the configured physical source identity for governance while executing the returned SQL result. The engine differs by source:

- **Warehouse:** validate one read-only T-SQL SELECT/CTE and send it through the Fabric Warehouse Spark connector to the Warehouse SQL engine. The Warehouse performs the query's filtering, projections, aggregations and joins **before** Spark receives the result; `query=None` retains the full-table reader.
- **Lakehouse:** parse read-only Spark SQL, verify that physical table references stay within the declared source, bind them to its configured OneLake Delta DataFrame using a private temporary view, and let Spark plan the query. This is **Spark SQL execution over the configured Lakehouse**, not a push to a Warehouse SQL endpoint.
- **Incremental:** caller-supplied `query` is rejected; FabricOps owns the accepted-watermark predicate. Incremental Warehouse reads push the bounded predicate to the Warehouse connector, while incremental Lakehouse reads apply a Delta DataFrame filter.

```python
# Warehouse: only the filtered and projected result reaches Spark.
warehouse_orders = orchestrate_read(
    store="Gold", schema="demo", table_name="order_history",
    read_mode="full",
    query="""
        SELECT customer_id, COUNT(*) AS order_count
        FROM demo.order_history
        WHERE customer_id IS NOT NULL
        GROUP BY customer_id
    """,
)

# Lakehouse: Spark SQL runs against the configured Delta source.
lakehouse_orders = orchestrate_read(
    store="Bronze", schema="demo", table_name="orders",
    read_mode="full",
    query="SELECT order_id, customer_id FROM demo.orders WHERE is_active = true",
)
```

??? info "Under the Hood — SQL validation, execution and boundaries"

    [`pipeline_read()`](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/pipeline/pipeline_read.py) selects the reader after resolving the configured store. [`read_warehouse_query()`](../api/reference/read_warehouse_query.md) passes validated T-SQL and the configured Warehouse artifact to the Fabric connector. A query narrows the returned rows and columns; it does **not** discover extra governed source participants or change the physical source's Freshness evaluation scope.

    For Lakehouse SQL, aliases, CTEs and self-joins against the declared source are supported. A limited simple T-SQL `TOP (n)` pattern can be converted to Spark `LIMIT`; `TOP PERCENT`, `WITH TIES`, unsupported T-SQL features, additional physical tables and table-valued sources are rejected rather than silently reinterpreted. Use native Spark SQL for more complex Lakehouse expressions.

    Pushdown can reduce Spark-side data transfer and downstream processing, but does not promise a particular speedup: SQL execution cost, Warehouse connector behavior, result size and Spark workload still matter. Filtering a result also does not prove that fewer underlying storage bytes were scanned by the query engine.

## Transform your DataFrame

[![PySpark transformation output from the 02A full refresh demo](../assets/2a/Transform_Output.png)](../assets/2a/Transform_Output.png){ .fo-screenshot }

Use ordinary PySpark to join, filter, aggregate or derive values from the DataFrames returned by Reads. FabricOps does not prescribe the business logic. See [PySpark examples and optimization guidance](../reference/pyspark-transformation.md) or the [02 notebook transformation](../guided-demo/02-build-and-run-etl.md#understanding-the-transformation).

## Choose read and write modes { #how-do-full-incremental-append-and-scd-processing-work }

Read Mode controls which source rows enter this run. Write Mode controls how prepared rows change the target. They are independent.

![Independent Read modes and Write strategies.](../assets/engineering/read-write-modes.svg){ .fabricops-section-evidence }

| Side | Mode | Use it when |
| --- | --- | --- |
| Read | Full | The complete source should be processed. |
| Read | Incremental | Only source changes after the accepted source-to-target watermark should be processed. |
| Write | Overwrite | The complete target should be replaced. |
| Write | Append All | Every prepared row should be appended, including repeated content. |
| Write | Append New Only | Only previously unseen final row content should be appended. |
| Write | SCD1 | The latest state should replace the previous state by business key. |
| Write | SCD2 | Historical versions should be retained by business key and effective column. |

Incremental Lakehouse reads filter the Delta DataFrame. Incremental Warehouse reads push a bounded T-SQL predicate through the connector. SCD1 requires `key_columns`; SCD2 also requires `effective_column` and can limit `tracked_columns`.

Use the [Read & Write Modes reference](../reference/read-and-load-strategies.md) for exact parameters and combinations.

??? info "Under the Hood — accepted checkpoints and SCD state"

    [`orchestrate_read()`](../api/reference/orchestrate_read.md) resolves the last accepted source-to-target watermark and captures the upper bound for the current batch. Internal [`pipeline_write()`](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/pipeline/pipeline_write.py) accepts that progress only after it can verify publication in [Processing State](../maintainer/processing-state.md).

    SCD2 maintains `_effective_from`, `_effective_to` and `_is_current`. FabricOps also recalculates `_row_hash` from final incoming business values after transformation and Sensitive Data treatment. Incorrect business keys still produce incorrect SCD semantics; the framework cannot infer business identity for you.

## Write Lakehouse files { #how-do-i-write-lakehouse-files }

**Use file coordinates instead of table coordinates.** Both foundational
[`write_lakehouse_file()`](../api/reference/write_lakehouse_file.md) (Preview) and
[`orchestrate_write()`](../api/reference/orchestrate_write.md) support CSV, Parquet and
newline-delimited JSON under the Lakehouse `Files/` root configured by `00_env_config`.

```python
result = orchestrate_write(
    dataframe=final_df, store="Silver",
    relative_path="Exports/orders.parquet", file_format="parquet",
    write_mode="overwrite",
)
```

| Write mode | Output |
| --- | --- |
| `overwrite` | One file where possible. Above 1,000,000 rows or 100 MB encoded, Spark writes a folder at the requested path. |
| `append_all` | A dataset folder. An existing physical file blocks the append. |

Use Full Read sources for file targets. Dry Run publishes nothing. Ungoverned checks for protected destinations and overlapping folders. Governed file Writes remain blocked.

**File output remains Preview until signed-in Fabric validation is complete.**
Local Spark coverage does not prove OneLake permissions, cross-workspace routing,
shortcut write/rename support, rollback, recovery after lost acknowledgements or
reader coordination. These checks are required before production use. File overwrite
profiles the supplied input before publication so lazy reads of the destination
remain valid.

??? info "Staging, partitioning and file limits"

    Overwrite automatically attempts one physical file with a matching format
    extension. Exceeding the internal policy of 1,000,000 rows or 100,000,000 encoded
    bytes (100 MB) writes all rows as a distributed dataset folder at the **exact
    requested path**. These thresholds are internal implementation policy, not public
    parameters or a Microsoft OneLake file-size limit. The bounded row check skips
    single-partition staging; byte overflow discards staging and rewrites the full input.
    No `_parts` path is used. Input must remain stable and deterministic across these
    actions. `repartition_by` applies before staging; small output coalesces to one part,
    while distributed output retains the requested repartitioning.
    File modes are `overwrite` and `append_all`. `append_all` automatically writes a
    dataset folder and rejects an existing physical file. Table-only SCD and Append New Only
    strategies are rejected. Use foundational I/O when pipeline participation and
    profiling are unnecessary; see the [source package guide](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/README.md#lakehouse-files-output)
    for both APIs and output safeguards.

??? info "Publication evidence and profiling"

    Dry Run never stages or publishes files. Ungoverned checks protection of physical
    file destinations and overlapping folders. Governed file targets remain blocked
    because current Pipeline Promotion authorizes file Reads only. File targets carry
    the same `table_id` and `asset_type` fields as table targets. Existing
    [`METADATA_PIPELINE_RUN`](../reference/metadata/metadata_pipeline_run.md) operations
    capture source participation, physical output, writer settings, status and available
    filesystem metrics. File Write results expose actual `output_layout`,
    `overflow_occurred` and `overflow_reason` (`row_limit`, `byte_limit` or `None`);
    these outcomes are retained in `file_write_parameters_json`. Dry Run reports actual
    layout/overflow as unknown (`None`) and publication status as `not_published`.
    No additional metadata table is introduced.

    File profiling honors pipeline settings, evaluates the supplied DataFrame and
    persists typed Source ID snapshots after successful publication; Dry Run stays in memory. Successful publication leaves
    the execution open for `finalize_pipeline()`. Incremental checkpoint publication
    remains table-only; use Full Read sources for file targets.

!!! warning "Single artifacts and shortcuts"

    Single-file output counts a bounded input, uses one executor, checks staged
    output bytes and renames a temporary Spark part. Its row/byte caps do not bound
    executor working memory. CSV/JSON overwrite exports are uncompressed; append batches
    support compression, and Parquet retains internal compression. Dataset overwrite
    also stages all rows before replacing its destination. Overwrites preserve the
    old file or folder in a backup, allowing either layout to replace the other and attempt restoration on failure; failed or ambiguous
    publication retains recovery paths on the raised exception for inspection.
    Unrelated staging or publication failures never trigger automatic overflow.
    Overwrite/rename remains nontransactional. Concurrent writes to the same
    physical path or overlapping folders are unsupported, including store aliases;
    there is no distributed lock. Serialize writers externally and coordinate
    readers, which may observe a temporary gap between renames. Inspect uncertain
    outcomes and recovery paths before retrying. Shortcuts must
    support writes, deletes and renames; SharePoint shortcuts are not presumed
    writable. Fabric failures never redirect output to another destination.

## Prevent duplicate writes { #how-does-fabricops-stop-me-loading-the-same-data-twice }

There are two protections for different failure modes:

![Append New Only hashing and independent retry publication receipts.](../assets/engineering/duplicate-prevention.svg){ .fabricops-section-evidence }

1. **Append New Only** removes duplicate hashes inside the incoming batch and anti-joins them against target `_row_hash` values. Unchanged content is not appended again.
2. **Publication receipts and checkpoints** identify the exact prepared batch and accept incremental progress only after physical publication can be verified. A retry can finalize metadata without publishing the same verified batch again.

??? info "Row hashes and duplicate detection"

    Every managed output receives a lowercase SHA256 `_row_hash` through internal [`add_row_hash()`](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/pipeline/shared.py#L1005). Append New Only uses [`filter_unpublished_rows()`](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/pipeline/shared.py#L1046). Append All intentionally does not de-duplicate. A changed row hash is new content in Append New Only; it is not an update. Existing managed targets without valid historical hashes fail before non-overwrite publication and require a reviewed overwrite or migration.

??? info "Under the Hood — retry recovery"

    The publication identity includes the prepared business-row multiset, Processing definition, source membership, workspace and target. Lakehouse recovery verifies Delta commit evidence. Warehouse recovery requires the exact audit-marker row count. Partial or unverifiable publication fails closed instead of advancing the checkpoint.

    Source observations, incremental checkpoints, drift baselines and publication receipts are separate typed records in [Processing State](../maintainer/processing-state.md). Each business target has one owning pipeline; scheduling prevents overlapping writes, including old and new notebook versions. Stop that pipeline before changing its Contract Activation. Runtime does not acquire target leases or use a publication coordination Files ledger.

**Next:** [Source evaluation and Data Contracts](governance.md) · [Profiling and run evidence](observability.md) · [Engineering Dashboard](../metadata-dashboard-architecture.md).
