# `read_warehouse_query`

<p class="reference-catalogue-item-meta reference-catalogue-item-badges reference-lifecycle-badges">
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-live reference-lifecycle-chip-prominent">Live</span>
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-live reference-lifecycle-chip-prominent">Live since 0.1.0</span>
</p>

> This function is part of the supported FabricOps public contract. Changes to its signature, behaviour, public export, or Live-critical dependencies require Live-contract review.

Read warehouse rows with SQL pushdown through a configured Fabric warehouse target.

<p class="reference-catalogue-item-meta reference-catalogue-item-badges">
<span class="reference-chip">00C_demo_setup</span>
</p>

## Usage notes

Apply selective filters, projections, joins, and aggregations in the SQL query where practical so the Warehouse processes them before rows are transferred into Spark. Avoid SELECT * for very large tables when only a subset of fields is required.


## Example usage

<div class="reference-example-usage" markdown="1">

```python
active_students_df = read_warehouse_query("SELECT student_id, programme_code, enrolment_status FROM dbo.student_enrolment WHERE enrolment_status = 'Active'", store="warehouse")
```

</div>

<details class="reference-signature-details" markdown="1">
<summary>Signature</summary>

## Signature

<div class="reference-api-definition" markdown="1">

```python
def read_warehouse_query(
    query: str,
    *,
    store: str='warehouse',
    context: dict[str, Any] | None=None,
    **options,
):
```

</div>

</details>

## Parameters

Required describes the Python signature. An optional parameter may still be needed for the selected mode or identity form; see its description. `—` means no signature default.

<div class="reference-input-table" markdown="1">

| Parameter | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `query` | `str` | Yes | `—` | Read-only SQL ``SELECT`` statement, or a CTE beginning with ``WITH`` and ending in a ``SELECT``, to execute through the Fabric Warehouse SQL serving engine. |
| `store` | `str` | No | `'warehouse'` | Logical Warehouse store key from ``00_env_config``. |
| `context` | `dict[str, Any] \| None` | No | `None` | Active Fabric context override. |
| `**options` | `—` | No | `—` | Additional Fabric Warehouse Spark connector reader options. Required Fabric connector options are always set from ``00_env_config``. |

</div>

## Returns

pyspark.sql.DataFrame
    A Spark DataFrame containing exactly the rows and columns returned by
    the supplied Warehouse SQL query.

### Return interpretation

The returned DataFrame contains the query result from the warehouse SQL serving engine.

## Raises / Errors

ValueError
    If SQL is not one SELECT/CTE, contains mutation keywords outside quoted
    text or identifiers, advances a sequence, or has multiple statements.

### Common failure causes

- Invalid, blank, or non-read-only SQL.
- Unknown tables or columns, unresolved Warehouse connection, or permission failure.
- Unsupported Warehouse-to-Spark type conversion.
- Very large result transfers can be slow or fail; empty result sets are successful DataFrames with zero rows.

## Notes

<div class="reference-docstring-notes" markdown="1">

``store`` selects a logical configuration alias. Set ``FabricStore.name``
to the actual Warehouse name when it differs from that alias. Without a
configured name, the alias remains the physical name for existing deployments.

FabricOps resolves the configured Warehouse store, sets the Fabric
connector database to that warehouse artifact, and delegates the read-only
SQL text to the Fabric Warehouse Spark connector for pushdown. Query callers
can use two-part names such as ``dbo.orders`` when the configured store
identifies the warehouse database/artifact. Conceptual example:

``df = read_warehouse_query("""SELECT DepartmentId, DepartmentName FROM dbo.DimDepartment WHERE IsActive = 1""")``

That query returns only the selected columns, filters rows in the
Warehouse engine, and transfers only the resulting dataset to Spark.

</div>

## Behavior and scope

<div class="reference-docstring-intro" markdown="1">

Spark is resolved automatically from the existing execution session.
No session is created; Spark-dependent work raises
``RuntimeError`` when no session is available.

Use this instead of ``read_warehouse_table`` when filtering, projection,
aggregation, joins, or row limits should be performed before data reaches
Spark. The supplied SQL is pushed down to the Warehouse SQL serving engine,
and Spark receives only the query result. Column projection and row
filtering should be written directly in the SQL. The function accepts a
``SELECT`` statement or a CTE beginning with ``WITH`` and ending in a
``SELECT``, validates that the query is read-only, and does not
automatically add filters, projections, or limits beyond what the caller
includes in the SQL. Reads use the Fabric Warehouse Spark connector rather
than native Delta access.

``read_warehouse_table`` is equivalent to a full-table ``SELECT *`` read.
``read_warehouse_query`` provides caller-controlled SQL pushdown. For large
or repeated PySpark processing, save the filtered result into the
Bronze Lakehouse as Delta and continue from ``read_lakehouse_table``.

Rule-of-thumb sizing guidance: small filtered or narrow slices under
roughly 1 million rows or 1 GB are usually acceptable for ad hoc work;
1 million to 10 million rows or 1 to 10 GB should be benchmarked first;
and tables over roughly 10 million rows, over 10 GB, with hundreds of
columns, or with large text fields should be loaded incrementally into
Lakehouse Delta before Spark transformations.

</div>

## See also

- [Templates](https://github.com/Voycepeh/FabricOps-Starter-Kit/tree/main/templates/notebooks)

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/io/read_warehouse_query.py:15`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/io/read_warehouse_query.py#L15-L109">View on GitHub</a>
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
| Live-critical dependencies | 15 |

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
<li><code>fabricops_kit.config.shared._get_fabric_runtime_context</code></li>
<li><code>fabricops_kit.config.shared._get_fabric_runtime_metadata</code></li>
<li><code>fabricops_kit.config.shared._normalize_path_config</code></li>
<li><code>fabricops_kit.config.shared.get_default_fabric_context</code></li>
<li><code>fabricops_kit.config.shared.get_store</code></li>
<li><code>fabricops_kit.config.shared.resolve_fabric_context</code></li>
<li><code>fabricops_kit.io.shared._require_fabric_connector</code></li>
<li><code>fabricops_kit.io.shared._validate_lakehouse_store</code></li>
<li><code>fabricops_kit.io.shared._validate_warehouse_store</code></li>
<li><code>fabricops_kit.io.shared.get_spark_session</code></li>
<li><code>fabricops_kit.io.shared.read_warehouse_synapsesql</code></li>
<li><code>fabricops_kit.io.shared.resolve_configured_warehouse_query_store</code></li>
<li><code>fabricops_kit.io.shared.resolve_store</code></li>
<li><code>fabricops_kit.io.shared.resolve_warehouse_name</code></li>
<li><code>fabricops_kit.io.shared.validate_select_query</code></li>
</ul>


</details>
