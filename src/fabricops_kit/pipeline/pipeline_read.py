"""Internal owner for governed pipeline source-read orchestration."""

from __future__ import annotations

from fabricops_kit.io.shared import get_spark_session, validate_select_query

from typing import Any

from fabricops_kit.config.shared import resolve_fabric_context
from fabricops_kit.io import read_lakehouse_table, read_warehouse_query, read_warehouse_table
from fabricops_kit.pipeline.shared import (
    capture_source_observation,
    observe_full_source,
    record_table_observation,
    persistence_permitted,
    table_catalogue_observation,
    resolve_catalogue_table_identity,
    resolve_incremental_source_scope,
    resolve_pipeline_data_contract,
    resolve_physical_table_identity,
)


def _measure_returned_rows(dataframe: Any, *, context: dict[str, Any]) -> int | None:
    """Materialize one returned scope once and retain its cache for downstream work."""
    count = getattr(dataframe, "count", None)
    if not callable(count):
        return None
    owned_cache = False
    plan = context.get("execution_plan")
    try:
        if plan is not None and not bool(getattr(dataframe, "is_cached", False)) and hasattr(dataframe, "persist"):
            from pyspark import StorageLevel

            dataframe.persist(StorageLevel.MEMORY_AND_DISK)
            owned_cache = True
        rows = int(count())
    except Exception:
        if owned_cache and hasattr(dataframe, "unpersist"):
            dataframe.unpersist()
        return None
    if owned_cache:
        plan.evidence.setdefault("source_observation_caches", []).append(dataframe)
    return rows


def _warehouse_incremental_query(identity: dict[str, Any], scope: dict[str, Any]) -> str:
    """Build framework-owned SQL pushdown for one resolved incremental scope."""
    schema = str(identity["schema"]).replace("]", "]]")
    table = str(identity["table_name"]).replace("]", "]]")
    query = f"SELECT * FROM [{schema}].[{table}]"
    if scope.get("has_data") is False:
        return f"{query} WHERE 1 = 0"
    column = str(scope["column"]).replace("]", "]]")
    through = scope["through"]
    if through is None:
        return f"{query} WHERE [{column}] IS NULL"
    upper = _warehouse_watermark_literal(through).replace("'", "''")
    after = scope.get("after")
    if after is None:
        return f"{query} WHERE ([{column}] <= '{upper}' OR [{column}] IS NULL)"
    lower = _warehouse_watermark_literal(after).replace("'", "''")
    return f"{query} WHERE [{column}] > '{lower}' AND [{column}] <= '{upper}'"


def _warehouse_watermark_literal(value: Any) -> str:
    """Render canonical UTC timestamp text as a timezone-stable SQL datetime2 literal."""
    text = str(value)
    from datetime import UTC, datetime

    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC)
        return parsed.strftime("%Y-%m-%d %H:%M:%S.%f").rstrip("0").rstrip(".")
    return text


def _filter_lakehouse_incremental(dataframe: Any, scope: dict[str, Any]) -> Any:
    """Apply a resolved incremental scope while preserving Spark pushdown."""
    if scope.get("has_data") is False:
        return dataframe.limit(0)
    from pyspark.sql import functions as F

    from datetime import datetime

    column = F.col(scope["column"])
    column_type = type(dataframe.schema[scope["column"]].dataType).__name__
    timestamp_ntz = column_type == "TimestampNTZType"

    def _bound(value: Any) -> Any:
        if timestamp_ntz:
            # NTZ is a wall clock. Never let Spark cast an instant using the
            # session zone before comparing it with this column.
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                raise ValueError("TimestampNTZ watermark must not contain a timezone; review source history.")
            return F.lit(parsed.isoformat()).cast("timestamp_ntz")
        if column_type == "TimestampType" and isinstance(value, str):
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if value.tzinfo is None:
                raise ValueError("Timestamp watermark must contain a timezone; review source history.")
        return F.lit(value)

    through = scope["through"]
    if through is None:
        return dataframe.where(column.isNull())
    upper = column <= _bound(through)
    after = scope.get("after")
    if after is None:
        return dataframe.where(upper | column.isNull())
    return dataframe.where((column > _bound(after)) & upper)



def _resolve_requested_incremental_columns(
    identity: dict[str, Any],
    contract: dict[str, Any] | None,
    read_parameters: dict[str, Any] | None,
) -> tuple[str, str]:
    """Use Engineering-owned incremental authoring, captured by Pipeline Activation."""
    if not read_parameters:
        raise ValueError("Incremental reads require explicit read_parameters.watermark_column.")
    requested = read_parameters["watermark_column"].strip()
    return requested, requested


def _lakehouse_query(query: str, identity: dict[str, Any], *, context, spark_session):
    """Bind a read-only Spark query to the configured source, never the default catalog."""
    from uuid import uuid4

    import sqlglot
    from sqlglot import exp, errors
    from sqlglot.optimizer.scope import traverse_scope

    label = ".".join(str(identity[key]) for key in ("store", "schema", "table_name") if identity.get(key))

    def invalid(reason):
        return ValueError(f"Lakehouse source {label!r}: {reason}")

    sql = str(query or "").strip()
    # Only a simple TOP projection has a deliberately supported conversion.
    # Do not use general-purpose transpilation as proof of SQL equivalence.
    try:
        tokens = sqlglot.Dialect.get_or_raise("spark").tokenize(sql)
        tsql = any(token.text.upper() == "TOP" and token.token_type.name not in
                   {"STRING", "IDENTIFIER"} for token in tokens)
        if not tsql and any(token.token_type.name == "L_BRACKET" and
                            (index == 0 or tokens[index - 1].token_type.name not in
                             {"VAR", "IDENTIFIER", "R_PAREN", "R_BRACKET"})
                            for index, token in enumerate(tokens)):
            raise invalid("T-SQL bracket identifiers require native Spark backtick identifiers; "
                          "automatic bracket conversion is supported only with simple TOP queries.")
        statements = sqlglot.parse(sql, read="tsql" if tsql else "spark")
    except (errors.ParseError, errors.TokenError) as exc:
        raise invalid("expected one read-only Spark SQL SELECT/CTE; unsupported T-SQL must be rewritten as Spark SQL.") from exc
    if len(statements) != 1 or not isinstance(statements[0], exp.Query):
        raise invalid("expected one read-only Spark SQL SELECT/CTE.")
    tree = statements[0]
    forbidden = (exp.DDL, exp.DML, exp.Command, exp.Into, exp.Lock, exp.Parameter)
    if any(isinstance(node, forbidden) for node in tree.walk()):
        raise invalid("mutations, SELECT INTO, commands, locks and parameters are unsupported.")
    if tsql:
        allowed = (exp.Select, exp.From, exp.Table, exp.Identifier, exp.Column, exp.Star,
                   exp.Alias, exp.Limit, exp.Literal, exp.Where, exp.And, exp.Or, exp.Not,
                   exp.Paren, exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE,
                   exp.Is, exp.Null, exp.Boolean, exp.Order, exp.Ordered)
        limit = tree.args.get("limit")
        if (not isinstance(tree, exp.Select) or limit is None
                or not isinstance(limit.expression, exp.Literal) or not limit.expression.is_int
                or any(not isinstance(node, allowed) for node in tree.walk())
                or any(node.args.get("limit_options") for node in tree.find_all(exp.Limit))):
            raise invalid("T-SQL TOP conversion supports only a simple projection/filter/order with an integer row count; "
                          "PERCENT, WITH TIES, functions, joins and compound queries require native Spark SQL.")
    # Scope analysis distinguishes real tables from CTE names, including nested CTEs.
    # Only the explicitly governed physical source may be bound by this operation.
    references = []
    try:
        sources = [pair for scope in traverse_scope(tree) for pair in scope.selected_sources.values()]
    except errors.OptimizeError as exc:
        raise invalid(f"ambiguous query source: {exc}") from exc
    for node, source in sources:
        if not isinstance(source, exp.Table):
            continue
        if (not isinstance(source.this, exp.Identifier) or source.catalog
                or source.name != str(identity["table_name"])
                or (source.db and source.db != identity.get("schema"))
                or set(source.args) - {"this", "db", "catalog", "alias"}):
            raise invalid("query tables must name the declared source (table or schema.table); "
                          "other sources, catalog names, paths, table functions and hints are unsupported.")
        references.append(node)
    if not references:
        raise invalid("query must read the declared physical source.")
    # Reject table-valued functions and external sources that scope analysis does
    # not classify as physical Table nodes (for example read_files or UNNEST).
    if any(isinstance(node, (exp.UDTF, exp.Lateral)) for node in tree.walk()):
        raise invalid("external and table-valued sources are unsupported.")
    view = "_fabricops_query_" + uuid4().hex
    for node in references:
        alias = node.args.get("alias") or exp.TableAlias(this=exp.to_identifier(node.name))
        node.replace(exp.Table(this=exp.to_identifier(view), alias=alias.copy()))
    # Removing a schema qualifier from a table also requires resolving qualified
    # column references against its preserved alias.
    for column in tree.find_all(exp.Column):
        if column.db or column.catalog:
            if column.catalog or column.db != identity.get("schema") or column.table != identity["table_name"]:
                raise invalid("column qualifiers must refer to the declared source or its alias.")
            column.set("db", None)
    try:
        sql = tree.sql(dialect="spark", unsupported_level=errors.ErrorLevel.RAISE)
    except errors.UnsupportedError as exc:
        raise invalid("SQL cannot be represented safely in Spark; use native Spark SQL.") from exc
    dataframe = read_lakehouse_table(str(identity["table_name"]), store=str(identity["store"]),
                                    schema=identity.get("schema"), context=context)
    dataframe.createOrReplaceTempView(view)
    try:
        # Spark analyzes and binds the logical plan while the private view exists.
        return spark_session.sql(sql)
    except Exception as exc:
        raise invalid(f"Spark SQL analysis failed: {exc}") from exc
    finally:
        spark_session.catalog.dropTempView(view)


def pipeline_read(
    *,
    store: str | None = None,
    schema: str | None = None,
    table_name: str | None = None,
    table_id: str | None = None,
    query: str | None = None,
    read_mode: str = "full",
    read_parameters: dict[str, Any] | None = None,
    target_table_id: str | None = None,
    verbose: bool = True,
    context=None,
) -> dict[str, Any]:
    """Read one governed pipeline source through the appropriate Fabric store.

    Spark is resolved automatically from the existing execution session.
    No session is created; Spark-dependent work raises
    ``RuntimeError`` when no session is available.

    ``pipeline_read`` is the governed pipeline-orchestration equivalent of the
    foundational :func:`read_lakehouse_table`, :func:`read_warehouse_table`,
    and :func:`read_warehouse_query` readers. Describe the governed source
    once; FabricOps resolves its identity and configured store, selects the
    physical reader, and returns the data needed by the notebook. Callers do
    not supply a store type, resolve a canonical table identity first, or
    choose between Lakehouse and Warehouse table readers.

    Parameters
    ----------
    store : str, optional
        Configured source store key, such as ``"source"`` or ``"product"``.
        Supply it with ``table_name`` and optional ``schema`` instead of
        ``table_id``.
    schema : str, optional
        Physical source schema, when the configured store uses schemas.
    table_name : str, optional
        Physical source table name. Required with ``store`` when ``table_id``
        is omitted. ``store``, optional ``schema``, and ``table_name`` form
        one identity form.
    table_id : str, optional
        Canonical registered source identity. This is the alternative identity
        form and is mutually exclusive with ``store``, ``schema``, and
        ``table_name``.
    query : str, optional
        Read-only Spark SQL for a Lakehouse or T-SQL for a Warehouse in full mode only;
        incremental mode rejects caller-owned SQL. The supplied source
        identity remains the governed source participant even when the result
        is a projection, filter, join, or aggregation. FabricOps does not infer
        arbitrary source identity by parsing SQL. A query may accompany either
        physical coordinates or ``table_id`` when the resolved store is a
        Lakehouse or Warehouse. Lakehouse queries bind only the declared source,
        using table or schema.table names, including CTEs and self joins.
        Simple integer TOP projection/filter/order queries are converted to LIMIT;
        complex T-SQL raises ValueError rather than risking a changed meaning.
        SQL endpoint fallback is not configured by this API.
    read_mode : {"full", "incremental"}, default="full"
        Explicit source read behaviour. ``full`` preserves the complete-source
        read. ``incremental`` resolves unconsumed work from the last Source
        Observation committed for this exact source-to-target relationship.
    read_parameters : dict, optional
        Required for incremental mode; supports watermark_column and optional initial_watermark.
        Engineering owns this configuration and Pipeline Activation approves it.
        For incremental mode, provide ``{"watermark_column": "modified_at"}``.
        Data Contracts contain no watermark processing configuration.
        None is valid for full reads, which accept no incremental parameters.
    target_table_id : str, optional
        Canonical governed target being prepared. It is accepted for both read
        modes so target flows can use one consistent call shape, and is required
        when ``read_mode="incremental"``.
    context : dict, optional
        Call-scoped resolved contracts, rules, and Catalogue identities.
    verbose : bool, default=True
        Whether to print one concise orchestration message showing the resolved
        Fabric store type, physical table identity, and selected foundational
        reader. This makes the hidden routing understandable without exposing
        workspace IDs, SQL text, contract payloads, or runtime plumbing.

    Returns
    -------
    dict
        Full Lakehouse selections may also retain bounded stored input-file
        bytes and their source/scope. Incremental and query bytes stay unavailable.

        ``read_metrics`` contains the rows actually returned by this full,
        query, bootstrap, or target-specific incremental scope, plus ``columns``
        from schema metadata. A known empty incremental scope is exactly zero;
        an unavailable runtime measurement remains None. It never substitutes
        the complete physical source's observation count for a smaller
        incremental batch.
        A deliberately small result with these fields:

        - ``dataframe``: the Spark DataFrame returned by the selected
          foundational Fabric I/O reader.
        - ``table_id``: the canonical identity of the governed physical source.
        - ``is_query``: whether ``dataframe`` is a custom SQL query
          result rather than the complete physical table.
        - ``has_contract``: whether an workspace_id-selected immutable Data
          Contract applies. The contract record itself is not exposed.
        - ``read_mode``: the explicit source read mode.
        - ``has_data`` and ``should_process``: whether this read contributes
          unconsumed work. Full reads return ``True``.
        - ``scope``: a compact summary of the resolved full, bootstrap, or
          watermark scope; no metadata rows are exposed.

    Raises
    ------
    ValueError
        If identity inputs conflict or are incomplete, the source is not
        registered, its configured store kind is unsupported, a Lakehouse query contains unsupported SQL or other physical sources,
        incremental mode has no target, or caller-owned SQL is combined with incremental mode.
    RuntimeError
        If a different source state is already awaiting publication for this
        source and target. Finish or retry that Read's prepared batch before
        reading newer data. The rejected Read preserves the pending checkpoint.

    Maintainer Notes
    ----------------
    The governed orchestration performs these mechanical steps:

    1. Resolve the canonical source ``table_id``.
    2. Resolve the configured physical source identity.
    3. Infer whether that configured source is a Lakehouse or Warehouse.
    4. For incremental reads, observe the complete physical source, resolve the
       last committed watermark for the exact target, and read rows strictly
       after it and at or below the observed upper watermark. A missing baseline
       bootstraps through that same observed upper bound, retaining null-watermark
       rows. Rows arriving above the observed bound wait for the next run.
    5. Select and call ``read_lakehouse_table``, ``read_warehouse_table``, or
       framework-owned ``read_warehouse_query`` pushdown.
    6. Capture transient current-run Source Observation state without advancing
       accepted progress. Only successful target publication commits it.
    7. Return the DataFrame, explicit ``table_id``, and small source metadata
       required by the notebook.

    Exact row measurement reuses a matching Source Observation aggregate when
    it describes the same Lakehouse bootstrap/full scope. Other returned scopes
    are materialized once and cached for downstream checks and transformations;
    the pipeline lifecycle releases that cache. Warehouse query and incremental
    counts therefore scan only their pushed-down result scope, not the complete
    physical table. Finalization performs no count.

    Higher-level governed pipeline code normally uses ``pipeline_read``.
    Foundational readers remain available for direct lower-level or
    general-purpose Fabric reads that do not need pipeline orchestration.
    ``pipeline_read`` orchestrates governed table sources only. Raw Lakehouse
    Files do not have a canonical ``table_id`` and should continue to use the
    foundational CSV, Excel, JSON, or Parquet readers directly.

    Incremental reads reject caller-owned ``query`` SQL because
    FabricOps cannot safely compose arbitrary SQL with its target-specific
    progress predicate. Source Drift remains a separate compatibility check;
    incremental scope answers only what this target has not consumed.

    Complete Read, Transform and Write for a pending incremental batch before
    reading a newer source state for the same target in this pipeline run. Re-reading
    identical state is allowed. A Write already in progress freezes its own
    observation snapshot, allowing the next Read without changing that checkpoint.

    This function does not execute Freshness, Source Drift, Schema, DQ, or
    Sensitive Data checks. It also does not profile
    data, transform rows, or write a pipeline target. Those meaningful
    engineering decisions remain explicit in ``02_pipeline`` and the
    optional processing-mode Guided Demo scenarios.

    With ``verbose=True``, a Warehouse table read reports a line such as
    ``FabricOps Read → Warehouse table 'product.demo.orders' → read_warehouse_table``.

    Examples
    --------
    Read a governed table without knowing whether ``source`` resolves to a
    Lakehouse or Warehouse:

    >>> result = pipeline_read(
    ...     store="Bronze",
    ...     schema="demo",
    ...     table_name="orders",
    ... )
    >>> orders_df = result["dataframe"]
    >>> orders_table_id = result["table_id"]

    Read only work not yet committed for one target:

    >>> result = pipeline_read(
    ...     store="Bronze", schema="demo", table_name="orders",
    ...     read_mode="incremental", target_table_id=target_table_id,
    ... )
    >>> result["should_process"]
    True

    Read a governed Warehouse source through project-owned SQL:

    >>> result = pipeline_read(
    ...     store="Gold",
    ...     schema="demo",
    ...     table_name="order_history",
    ...     query='''
    ...         SELECT customer_id, COUNT(*) AS order_count
    ...         FROM demo.order_history
    ...         GROUP BY customer_id
    ...     ''',
    ... )
    >>> history_df = result["dataframe"]
    >>> result["is_query"]
    True

    The query result is marked as derived so later notebook logic can use
    ``profile_table(dataframe=history_df)`` without registering it as the
    complete physical ``demo.order_history`` source table.

    See Also
    --------
    read_lakehouse_table, read_warehouse_table, read_warehouse_query,
    profile_table

    """
    read_mode = str(read_mode or "").strip().lower()
    if read_mode not in {"full", "incremental"}:
        raise ValueError("read_mode must be 'full' or 'incremental'.")
    if read_parameters is not None:
        if not isinstance(read_parameters, dict):
            raise ValueError("read_parameters must be a dictionary.")
        if read_mode != "incremental":
            raise ValueError("read_parameters is supported only for incremental reads.")
        unexpected = set(read_parameters) - {"watermark_column", "initial_watermark"}
        if unexpected:
            raise ValueError(f"Unsupported read_parameters: {', '.join(sorted(unexpected))}.")
        value = read_parameters.get("watermark_column")
        if not isinstance(value, str) or not value.strip():
            raise ValueError("read_parameters.watermark_column must be a non-empty string.")
    coordinates = (store, schema, table_name)
    if read_mode == "incremental" and not str(target_table_id or "").strip():
        raise ValueError("target_table_id is required when read_mode='incremental'.")
    if read_mode == "incremental" and query is not None:
        raise ValueError("query cannot be combined with read_mode='incremental'; FabricOps owns the incremental predicate.")
    if table_id and any(value is not None for value in coordinates):
        raise ValueError("table_id cannot be combined with store, schema, or table_name.")
    if not table_id and (store is None or table_name is None):
        raise ValueError("Provide table_id or both store and table_name.")

    config, active_workspace_id, context = resolve_fabric_context() if context is None else (context["config"], context["scope_workspace_id"], context)
    spark_session = get_spark_session(context=context)
    context = {**context, "_pipeline_spark": spark_session}
    if table_id:
        identity = resolve_catalogue_table_identity(config, active_workspace_id, table_id, context=context)
    else:
        identity = resolve_physical_table_identity(
            config, active_workspace_id, store=store, schema=schema, table_name=table_name
        )
    store_kind = str(identity.get("store_type") or identity.get("store_kind") or "").lower()
    identity["store_type"] = store_kind
    identity["store_kind"] = store_kind

    if store_kind not in {"lakehouse", "warehouse"}:
        raise ValueError(
            f"Configured source has unsupported store kind {store_kind or '<blank>'!r}; "
            "supported kinds are: lakehouse, warehouse."
        )
    if store_kind == "warehouse" and query is not None:
        try:
            query = validate_select_query(query)
        except ValueError as exc:
            raise ValueError(f"Warehouse source {identity['store']}.{identity['table_name']}: {exc}") from exc

    canonical_target_id = str(target_table_id).strip() if target_table_id is not None else None

    contract = resolve_pipeline_data_contract(
        config, active_workspace_id, str(identity["table_id"]), context=context
    )
    has_contract = contract is not None
    incremental_columns = (
        (
            _resolve_requested_incremental_columns(identity, contract, read_parameters)
        )
        if read_mode == "incremental"
        else None
    )
    store_label = "Lakehouse" if store_kind == "lakehouse" else "Warehouse"
    source_parts = [f"Object: {store_label}", f"Store: {identity['store']}"]
    if identity.get("schema"):
        source_parts.append(f"Schema: {identity['schema']}")
    source_parts.append(f"Table: {identity['table_name']}")
    io_context = {**context, "_fabricops_suppress_io_log": True}
    if store_kind == "lakehouse":
        reader_name = "Spark SQL via read_lakehouse_table" if query is not None else "read_lakehouse_table"
    elif query is not None or read_mode == "incremental":
        reader_name = "read_warehouse_query"
    else:
        reader_name = "read_warehouse_table"

    if verbose:
        contract_label = "selected" if has_contract else "none"
        print("FabricOps Read")
        print(f"1. Source → {' | '.join(source_parts)}")
        print(f"   Identity → {identity['table_id']}")
        print(f"2. Data Contract → {contract_label}")
        print(f"3. Physical read → {reader_name}")

    recovery_start = len(context.get("_fabricops_source_observation_recovery", []))
    observation = None
    scope: dict[str, Any] = {"type": "full", "first_run": False}
    complete_dataframe = None
    if store_kind == "lakehouse" and query is not None:
        dataframe = _lakehouse_query(query, identity, context={**io_context, "_spark_session": spark_session},
                                    spark_session=spark_session)
    elif store_kind == "lakehouse":
        complete_dataframe = read_lakehouse_table(str(identity["table_name"]), store=str(identity["store"]), schema=identity.get("schema"), context={**(io_context or {}), "_spark_session": spark_session})
        if read_mode == "incremental":
            observation = capture_source_observation(
                table_id=str(identity["table_id"]),
                dataframe=complete_dataframe,
                incremental_columns=incremental_columns,
                source_identity=identity, context=context, spark_session=spark_session,
            )
            scope = resolve_incremental_source_scope(
                source_table_id=str(identity["table_id"]),
                target_table_id=str(canonical_target_id), initial_watermark=(read_parameters or {}).get("initial_watermark"),
                observation=observation, context=context,
            )
            dataframe = _filter_lakehouse_incremental(complete_dataframe, scope)
        else:
            dataframe = complete_dataframe
    elif query is not None:
        try:
            dataframe = read_warehouse_query(query, store=str(identity["store"]), context={**(io_context or {}), "_spark_session": spark_session})
        except Exception as exc:
            exc.add_note(f"Warehouse source {identity['store']}.{identity.get('schema')}.{identity['table_name']}: "
                         "query execution uses the configured T-SQL engine; SQL is not converted or retried on another source.")
            raise
    elif read_mode == "incremental":
        observation = capture_source_observation(
            table_id=str(identity["table_id"]),
            incremental_columns=incremental_columns,
            source_identity=identity, context=context, spark_session=spark_session,
        )
        scope = resolve_incremental_source_scope(
            source_table_id=str(identity["table_id"]),
            target_table_id=str(canonical_target_id), initial_watermark=(read_parameters or {}).get("initial_watermark"),
            observation=observation, context=context,
        )
        dataframe = read_warehouse_query(
            _warehouse_incremental_query(identity, scope),
            store=str(identity["store"]),
            context={**(io_context or {}), "_spark_session": spark_session},
        )
    else:
        dataframe = read_warehouse_table(
            str(identity["schema"]),
            str(identity["table_name"]),
            store=str(identity["store"]),
            context={**(io_context or {}), "_spark_session": spark_session},
        )

    full_observation = observe_full_source(identity,
        dataframe=(complete_dataframe if store_kind == "lakehouse" else dataframe if read_mode == "full" and query is None else None),
        context=context)
    if has_contract and observation is None:
        observation = capture_source_observation(
            table_id=str(identity["table_id"]), dataframe=None if query is not None else dataframe, source_identity=identity, context=context, spark_session=spark_session
        )
        observation_label = (
            "captured current-run state"
            if observation is not None
            else "no observation required"
        )
    elif observation is not None:
        scope_label = "bootstrap full read" if scope.get("first_run") else scope["type"]
        observation_label = f"captured; target-specific {scope_label} scope resolved"
    else:
        observation_label = "skipped; no selected Data Contract"

    recovery = context.get("_fabricops_source_observation_recovery", [])[recovery_start:]
    if verbose:
        print(f"4. Source Observation → {observation_label}")
        if full_observation["status"] not in {"skipped", "disabled", "not_due"}:
            print(f"   Full physical source → {full_observation['status']}")
        for recovered in recovery:
            print(f"   Recovery → {recovered['status'].replace('_', ' ')}; {recovered['batches']} exact batch(es) verified")
        if scope.get("has_data") is False:
            print("   Scope → empty incremental scope; no new source records")
        print("Result → DataFrame returned; checks, profiling, transformations, and writes remain explicit.")

    rows_read = None
    measurement_source = None
    if scope.get("has_data") is False:
        rows_read, measurement_source = 0, "empty_incremental_scope"
    elif full_observation.get("row_count") is not None and read_mode == "full" and query is None:
        rows_read, measurement_source = int(full_observation["row_count"]), "full_source_observation"
    elif (
        read_mode == "incremental"
        and store_kind == "lakehouse"
        and scope.get("first_run")
        and scope.get("observed_row_count") is not None
    ):
        rows_read = int(scope["observed_row_count"])
        measurement_source = "incremental_observation"
    else:
        rows_read = _measure_returned_rows(dataframe, context=context)
        if rows_read is not None:
            measurement_source = "returned_dataframe"

    if persistence_permitted(context) and getattr(getattr(dataframe, "schema", None), "fields", None) is not None:
        # A projection is not authoritative for the physical table schema.
        row = table_catalogue_observation(identity, context=context, dataframe=dataframe if query is None else None)
        record_table_observation(row, context=context, spark_session=spark_session)

    from fabricops_kit.io.shared import measure_selected_file_bytes

    return {
        "source_observation_recovery": recovery,
        "full_source_observation": full_observation,
        "read_metrics": {
            **(measure_selected_file_bytes(dataframe)
               if store_kind == "lakehouse" and read_mode == "full" and query is None else {}),
            "rows_read": rows_read,
            "columns": len(dataframe.columns) if hasattr(dataframe, "columns") else None,
            "measurement_source": measurement_source,
        },
        "dataframe": dataframe,
        "_reader_name": reader_name,
        "table_id": str(identity["table_id"]),
        "is_query": query is not None,
        "has_contract": has_contract,
        "read_mode": read_mode,
        "has_data": bool(scope.get("has_data", True)),
        "should_process": bool(scope.get("has_data", True)),
        "scope": {
            name: value
            for name, value in scope.items()
            if name
            in {
                "type",
                "first_run",
                "has_data",
                "column",
                "after",
                "through",
            }
        },
    }
