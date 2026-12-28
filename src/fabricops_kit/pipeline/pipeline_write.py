"""Internal owner for governed pipeline target-write orchestration."""

from __future__ import annotations

from fabricops_kit.io.shared import get_spark_session

import json
from typing import Any

from fabricops_kit.config.audit import build_runtime_audit_fields
from fabricops_kit.config.shared import is_table_not_found_error, resolve_fabric_context
from fabricops_kit.pipeline.shared import (
    ExecutionTiming,
    add_target_audit_fields,
    add_row_hash,
    partition_hash_signature,
    filter_unpublished_rows,
    validate_target_row_hash,
    catalogue_authored_processing,
    merge_catalogue_assets,
    table_catalogue_observation,
    incremental_publication_scopes,
    record_pipeline_publication,
    resolve_catalogue_table_identity,
    resolve_physical_table_identity,
    validated_processing,
    resolve_target_audit_fields,
    writer_scheduled_refresh,
)


def _persist_target_processing(
    *,
    identity: dict[str, Any],
    processing: dict[str, Any],
    scheduled_refresh: dict[str, Any],
    audit: dict[str, Any],
    config: Any,
    active_workspace_id: str,
    dataframe: Any,
    context: dict[str, Any] | None = None,
    spark_session=None,
) -> None:
    """Persist the resolved target processing definition on its Catalogue table row."""
    parameter_names = {
        "watermark_column",
        "key_columns",
        "effective_column",
        "tracked_columns",
    }
    parameters = {name: processing[name] for name in parameter_names if name in processing}
    runtime_context = {
        **dict(context or {}),
        "config": config,
        "scope_workspace_id": active_workspace_id,
        "activity_id": audit["_activity_id"],
        "workspace_id": audit["_workspace_id"],
        "notebook_id": audit["_notebook_id"],
        "notebook_name": audit["_notebook_name"],
    }
    metadata_audit = build_runtime_audit_fields(
        config=config,
        active_workspace_id=active_workspace_id,
        committed_by=audit["_committed_by"],
        committed_at=audit["_committed_at"],
        runtime_context=runtime_context,
    )
    row = table_catalogue_observation(identity, context=runtime_context, dataframe=dataframe, audit=metadata_audit)
    row.update(
        load_strategy=str(processing["load_strategy"]),
        load_strategy_parameters_json=parameters,
        writer_workspace_id=audit["_workspace_id"],
        writer_notebook_id=audit["_notebook_id"],
        writer_notebook_name=audit["_notebook_name"],
        scheduled_refresh_json=scheduled_refresh,
    )
    merge_catalogue_assets([row], context=runtime_context, spark_session=spark_session or dataframe.sparkSession)


def _write_scope() -> dict[str, Any]:
    """Return the default complete write scope."""
    return {"type": "full_dataset"}


def _warehouse_target_exists(
    *, identity: dict[str, Any], context: dict[str, Any], spark_session=None
) -> bool:
    """Return whether the configured Warehouse target table already exists."""
    from fabricops_kit.io import read_warehouse_query

    schema = str(identity["schema"]).replace("'", "''")
    table = str(identity["table_name"]).replace("'", "''")
    frame = read_warehouse_query(
        "SELECT CASE WHEN EXISTS ("
        "SELECT 1 FROM INFORMATION_SCHEMA.TABLES "
        f"WHERE TABLE_SCHEMA = N'{schema}' AND TABLE_NAME = N'{table}' AND TABLE_TYPE = 'BASE TABLE'"
        ") THEN 1 ELSE 0 END AS fabricops_target_exists",
        store=str(identity["store"]),
        context={**(context or {}), "_spark_session": spark_session},
    )
    rows = frame.collect()
    if not rows:
        return False
    row = rows[0]
    value = row["fabricops_target_exists"] if hasattr(row, "__getitem__") else None
    return bool(value)


def _target_has_rows(
    *, identity: dict[str, Any], context: dict[str, Any], spark_session=None
) -> bool:
    """Return whether an existing physical target contains at least one row."""
    from fabricops_kit.io import read_lakehouse_table, read_warehouse_query

    io_context = {**context, "_fabricops_suppress_io_log": True}
    store_kind = str(identity.get("store_type") or identity.get("store_kind") or "").lower()
    try:
        if store_kind == "lakehouse":
            frame = read_lakehouse_table(
                str(identity["table_name"]),
                store=str(identity["store"]),
                schema=identity.get("schema"),
                context={**(io_context or {}), "_spark_session": spark_session},
            )
        elif store_kind == "warehouse":
            if not _warehouse_target_exists(
                identity=identity,
                context=context,
                spark_session=spark_session,
            ):
                return False
            schema = str(identity["schema"]).replace("]", "]]")
            table = str(identity["table_name"]).replace("]", "]]")
            frame = read_warehouse_query(
                f"SELECT TOP (1) 1 AS fabricops_target_row FROM [{schema}].[{table}]",
                store=str(identity["store"]),
                context={**(context or {}), "_spark_session": spark_session},
            )
        else:
            raise ValueError(f"Configured target has unsupported store kind {store_kind or '<blank>'!r}.")
        return frame.limit(1).count() > 0
    except Exception as exc:
        if is_table_not_found_error(exc):
            return False
        raise



def _source_table_ids(values: list[str] | tuple[str, ...] | None) -> list[str]:
    """Return unique source participant identities associated with this target."""
    if not isinstance(values, list | tuple):
        raise ValueError(
            "source_table_ids must identify registered source participants for this target. "
            "Use [] for a source-free publication; participation does not prove transformation dependencies."
        )
    source_ids: list[str] = []
    for value in values:
        source_id = str(value).strip() if isinstance(value, str) else ""
        if not source_id:
            raise ValueError("source_table_ids must contain only non-empty canonical table_id strings.")
        if source_id not in source_ids:
            source_ids.append(source_id)
    return source_ids


def _record_recovered_metrics(metrics, strategy):
    """Report zero new business mutations for a verified previously published batch."""
    metrics.update(rows_committed=0, measurement_source="already_applied")
    if strategy == "scd1":
        metrics.update(rows_inserted=0, rows_updated=0)
    elif strategy == "scd2":
        metrics.update(versions_inserted=0, versions_expired=0)
    else:
        metrics["rows_inserted"] = 0


def _check_delta_layout(identity, columns, *, context, spark_session):
    """Reject incompatible partitioning before any publication or overwrite."""
    from delta.tables import DeltaTable
    from fabricops_kit.io.shared import resolve_configured_lakehouse_table

    *_, path = resolve_configured_lakehouse_table(
        identity["store"], identity["table_name"], identity.get("schema"), context=context,
    )
    if DeltaTable.isDeltaTable(spark_session, path):
        existing = DeltaTable.forPath(spark_session, path).detail().select("partitionColumns").first()[0]
        if existing != columns:
            raise ValueError(f"partition_by {columns} conflicts with existing Delta layout {existing}.")


def pipeline_write(
    df,
    *,
    store: str | None = None,
    schema: str | None = None,
    table_name: str | None = None,
    table_id: str | None = None,
    load_strategy: str | None = None,
    load_strategy_parameters: dict[str, Any] | None = None,
    source_table_ids: list[str] | tuple[str, ...] | None = None,
    partition_by: str | list[str] | tuple[str, ...] | None = None, repartition_by: int | str | list[int | str] | tuple[int | str, ...] | None = None,
    options: dict[str, Any] | None = None,
    verbose: bool = True,
    context=None,
) -> dict[str, Any]:
    """Publish one governed pipeline table target through its configured Fabric store.

    Spark is resolved automatically from the existing execution session (or the
    supplied DataFrame). No session is created; Spark-dependent work raises
    ``RuntimeError`` when no session is available.

    ``pipeline_write`` is the governed pipeline-orchestration equivalent of
    :func:`write_lakehouse_table` and :func:`write_warehouse_table`. Describe
    the governed target once; FabricOps resolves its canonical identity and
    configured store, validates Engineering processing parameters independently
    of Data Contracts, and selects the physical publication path. It commits
    publication receipts and Source Observation metadata only after publication succeeds.
    Orchestration records participation in METADATA_PIPELINE_RUN.operations.

    Parameters
    ----------
    df : pyspark.sql.DataFrame
        Prepared target DataFrame after explicit target checks have passed.
    store : str, optional
        Configured store key. Supply it with ``table_name`` and optional
        ``schema`` instead of ``table_id``.
    schema : str, optional
        Physical target schema when the configured store uses schemas.
    table_name : str, optional
        Physical target table name. Required with ``store`` when ``table_id``
        is omitted.
    table_id : str, optional
        Canonical registered target identity. This identity form is mutually
        exclusive with ``store``, ``schema``, and ``table_name``.
    load_strategy : {"overwrite", "append_all", "append_new_only", "scd1", "scd2"}, optional
        Engineering-owned strategy. Pipeline Activation approves the exact mode
        and parameters before Governed orchestration can invoke publication.
    load_strategy_parameters : dict, optional
        Engineering strategy parameters captured by Pipeline Activation.
        SCD1 requires ``key_columns``; SCD2 requires ``key_columns`` and
        ``effective_column`` and may specify ``tracked_columns``.
    source_table_ids : list[str] or tuple[str, ...], optional
        Required for every call despite its None default. Use [] only for a
        source-free target. Canonical source participant identities associated with
        this publication. Orchestration supplies successful Reads registered
        so far. This association does not prove which sources contributed to
        the target DataFrame; no transformation dependency is inferred.
    partition_by : str or list or tuple, optional
        Ordered physical Delta columns for simple Lakehouse writes.
    repartition_by : int or str or list[str] or tuple[str, ...], optional
        Optional Spark repartitioning passed to simple physical writes.
    options : dict, optional
        Additional physical writer options for append or overwrite publication.
    context : dict, optional
        Call-scoped resolved contracts, rules, and Catalogue identities.
    verbose : bool, default=True
        Whether to print one concise orchestration message showing the resolved
        Fabric store type, physical table identity, governed strategy, and
        selected foundational writer or governed SCD publication path. This
        explains hidden routing without exposing implementation plumbing.

    Returns
    -------
    dict
        The canonical ``table_id``, resolved ``strategy``, ``dataframe`` and ``write_metrics``.
        ``dataframe`` is the final logical publication input, including row hash
        and target audit columns. Append New Only returns the filtered rows
        submitted for insertion. SCD1/SCD2 return prepared processing input
        (including SCD2 lifecycle columns), not the post-merge destination.
        Persistent modes eagerly detach this exact writer input before publication,
        so it remains inspectable after destination changes and internal cache cleanup.
        The returned snapshot is caller-owned; call ``dataframe.unpersist()`` after
        inspection to release its Spark cache.
        Dry Run returns the prepared input available before publication.
        Metrics use integers when reliably measured and None otherwise:
        ``input_rows``, ``input_columns``, ``rows_committed``, ``total_target_rows``,
        ``rows_inserted``, ``rows_updated``, ``rows_unchanged``,
        ``versions_inserted``, and ``versions_expired``. ``measurement_source``
        identifies Delta WRITE/MERGE commit metadata, Warehouse transaction metrics,
        a confirmed Warehouse publication receipt, or an already-applied retry.
        Committed rows describe this invocation's physical publication only.
        An already-applied append/overwrite retry reports zero new commits.
        Warehouse overwrite/append metrics fall back to confirmed receipt input rows.
        Warehouse SCD transactions report business inserts/updates or inserted/
        expired versions separately. Delta MERGE reports exact inserted rows or
        versions and total physically committed rows; detailed updates, expirations,
        and unchanged counts remain unavailable when native totals also include
        audit-only refreshes. They are never relabelled as business changes.
        Metrics add no reporting-only target scans or Spark jobs.
        Batch identity and publication verification perform the separate actions
        required for retry safety.
        Profile the persisted target through an explicit read-back rather than
        treating the input DataFrame as persisted state.

    Raises
    ------
    ValueError
        If identity inputs conflict or are incomplete, ``source_table_ids`` is
        missing or invalid, Engineering processing is invalid, the target
        store is unsupported, incremental input is paired
        with whole-table overwrite, or an incremental append bootstrap finds
        an already-populated target without committed source-to-target state.

    Maintainer Notes
    ----------------
    Every published row carries a lowercase SHA256 ``_row_hash`` of final incoming
    values after caller transformations and Sensitive Data treatment. Hash contract
    v1 includes column names and exact logical types, sorts column/nested struct
    names and map entries, preserves array order, includes explicit nulls, and uses
    Spark JSON with UTC timestamps at microsecond precision. Null, empty and absent
    schema fields differ. Source Job IDs and ingestion timestamps are included.
    Only ``_row_hash``, FabricOps audit and SCD lifecycle fields and reserved
    ``_fabricops_*``/``_dq_*`` fields are excluded. Supplied hashes are recalculated.
    Existing targets without valid historical hashes fail before non-overwrite
    publication; full overwrite replaces the complete target.

    The governed orchestration performs these mechanical steps:

    1. Resolve the canonical target ``table_id``.
    2. Resolve the configured physical target identity.
    3. Validate the Engineering-owned processing definition.
    4. Resolve the governed load strategy and parameters.
    5. Resolve processing scope.
    6. Apply FabricOps target audit fields.
    7. Prepare the input using the validated strategy.
    8. Identify the exact prepared publication batch and its durable receipt.
    9. Perform physical processing unless the exact batch is verified in the target.
    10. Persist the resolved target load strategy and parameters on the
        physical asset's ``METADATA_DATA_CATALOGUE`` row alongside its observed schema.
    11. Only after physical and Catalogue success, idempotently commit target
        publication receipts and accepted Source Observation/write-success metadata.
    12. Return a small publication result with no hidden profiling state.

    Callers do not provide a store type, manually resolve ``table_id``, choose
    a Lakehouse versus Warehouse writer, construct processing scope or success
    context, or manually commit Run participation or Source Observation metadata. Callers
    provide canonical source participant identities associated with this target,
    rather than internal read or preparation dictionaries. Publication receipts
    and accepted checkpoints remain target-specific.

    Overwrite replaces the entire target and Append All appends every incoming row,
    including duplicates. Identical content in a new full-read execution publishes
    again. Append New Only deduplicates incoming hashes and appends a distributed
    anti-join against target hashes. A changed hash is additional content, not an update.
    An empty unseen scope is an explicit no-op and does not advance Processing State.
    New Run metrics record zero Write bytes only for explicit empty-scope,
    no-unseen-hash or verified-retry branches that skip the physical writer.
    Zero changed rows alone never imply zero physical bytes; old Runs are not filled.
    Target leases in the existing Serializable Pipeline Registry exclude concurrent
    managed writers; interrupted leases require reconciliation before another writer.

    Retries identify the exact prepared business-row multiset, processing definition,
    source membership, workspace_id and target. The pipeline plan ID scopes transient
    source state and is persisted as Source Observation run_id. The original writer
    run_id is retained in the batch receipt, allowing verified cross-run recovery
    of staged publications. Completed full-read Append All/Overwrite runs are
    independent publications; incremental retry protection remains checkpoint-bound
    while preserving the real Fabric activity audit. Before publication, target-specific
    Source Observations bind that batch to the real Fabric activity and a fresh
    publication timestamp. Both audit literals materialize in the same physical transaction
    as the business rows; an activity marker alone never proves publication.
    Warehouse append/overwrite requires the entire batch marker count. A partial
    marker count fails closed and requires reconciliation before retrying.
    A verified retry skips mutation and idempotently finalizes metadata. It restores
    every original source member from persisted Processing State if pending
    in-memory snapshots were lost, and preserves their originating run identities. New batches
    in a reused interactive activity proceed through the existing writers and keyed
    SCD merges. Empty Warehouse writes fail closed when no durable row marker can prove publication.

    SCD retry suppression additionally requires the receipt to describe the latest
    target publication. An older receipt surviving on an untouched row cannot
    suppress a newly requested keyed merge. Warehouse writes also stage target-only
    publication receipts when no incremental or Source Drift observations exist;
    these receipt records never establish or advance a source watermark.
    Processing State’s ``record_type`` distinguishes source observations,
    incremental checkpoints, drift baselines and publication receipts. Checkpoints
    and baselines link to one typed receipt through publication_id; staged members
    and their receipt are acknowledged in one Delta merge.

    Recovery promotes only staged observations carrying an exact verified receipt.
    Incompatible Processing State schemas block execution and preserve existing
    progress; missing checkpoints are never inferred. Prepared rows are cached while their
    content identity is calculated and published, then the owned cache is released.
    This identity action is required for retry safety, not display metrics.

    A first incremental append has no committed baseline and therefore reads a
    complete bootstrap scope. FabricOps permits that bootstrap only for a new
    or empty physical target. A populated target fails before publication so
    missing metadata cannot silently duplicate all source rows. SCD1 and SCD2
    bootstraps continue through their existing keyed, idempotent merge paths.

    With ``verbose=True``, a simple Lakehouse overwrite reports a line such as
    ``FabricOps Write → Lakehouse table 'unified.demo.curated_orders' → overwrite → write_lakehouse_table``.

    This function does not perform transformations, schema checks, DQ checks,
    Sensitive Data Guardrails, Source Drift, or profiling. These remain
    explicit notebook engineering and governance steps. ``pipeline_write`` publishes governed
    table targets only. Raw Lakehouse Files do not have a canonical FabricOps
    ``table_id``; direct file-output concerns, if supported in future, belong
    outside this governed table orchestration API.

    Examples
    --------
    Publish without knowing whether ``unified`` is a Lakehouse or Warehouse:

    >>> result = pipeline_write(
    ...     prepared_df, store="Silver", schema="demo",
    ...     table_name="curated_orders",
    ...     source_table_ids=[orders_result["table_id"]],
    ... )
    >>> result["table_id"]
    'lakehouse:unified:demo:curated_orders'

    Engineering supplies processing independently of Contract selection:

    >>> pipeline_write(
    ...     prepared_df, store="Silver", schema="demo",
    ...     table_name="curated_orders", load_strategy="overwrite",
    ...     source_table_ids=[orders_result["table_id"]],
    ... )

    See Also
    --------
    pipeline_read, write_lakehouse_table, write_warehouse_table,
    profile_table

    """
    from fabricops_kit.io import write_lakehouse_table, write_warehouse_table
    from fabricops_kit.io.shared import execute_warehouse_processing
    from fabricops_kit.pipeline.shared import (
        PublicationBatch,
        source_observation_run_id,
        commit_pipeline_write_success,
        execute_lakehouse_processing,
        stage_pipeline_write_observations,
        snapshot_pipeline_write_observations,
        persistence_permitted,
        validate_processing_input,
    )

    config, active_workspace_id, context = resolve_fabric_context() if context is None else (context["config"], context["scope_workspace_id"], context)
    spark_session = get_spark_session(dataframe=df, context=context)
    context = {**context, "_pipeline_spark": spark_session}
    coordinates = (store, schema, table_name)
    if table_id and any(value is not None for value in coordinates):
        raise ValueError("table_id cannot be combined with store, schema, or table_name.")
    if not table_id and (store is None or table_name is None):
        raise ValueError("Provide table_id or both store and table_name.")

    if table_id:
        identity = resolve_catalogue_table_identity(config, active_workspace_id, table_id, context=context)
        authored = (
            {"load_strategy": load_strategy, **(load_strategy_parameters or {})}
            if load_strategy is not None
            else catalogue_authored_processing(identity)
        )
    else:
        identity = resolve_physical_table_identity(config, active_workspace_id, store=store, schema=schema, table_name=table_name)
        identity["store_type"] = identity["store_kind"]
        authored = {"load_strategy": load_strategy, **(load_strategy_parameters or {})}

    processing = validated_processing(authored)
    publication_source_ids = _source_table_ids(source_table_ids)
    audit = resolve_target_audit_fields(context)
    activity_id = str(audit["_activity_id"])
    execution_id = source_observation_run_id(context) or activity_id
    target_table_id = str(identity["table_id"])
    strategy = str(processing.get("load_strategy") or "")
    incremental_scopes = incremental_publication_scopes(
        workspace_id=active_workspace_id,
        activity_id=execution_id,
        target_table_id=target_table_id,
        source_table_ids=publication_source_ids,
    )
    scope = _write_scope()
    store_kind = str(identity.get("store_type") or identity.get("store_kind") or "").lower()
    object_label = "Lakehouse" if store_kind == "lakehouse" else "Warehouse"
    target_parts = [f"Object: {object_label}", f"Store: {identity['store']}"]
    if identity.get("schema"):
        target_parts.append(f"Schema: {identity['schema']}")
    target_parts.append(f"Table: {identity['table_name']}")
    input_columns = getattr(df, "columns", None)
    if partition_by is not None:
        if store_kind != "lakehouse" or strategy not in {"append_all", "append_new_only", "overwrite"}:
            raise ValueError("partition_by requires a simple Lakehouse table write.")
        columns = [partition_by] if isinstance(partition_by, str) else partition_by
        if (not isinstance(columns, (list, tuple)) or not columns
                or any(not isinstance(c, str) or not c.strip() or c not in (input_columns or []) for c in columns)
                or len(set(columns)) != len(columns)):
            raise ValueError("partition_by requires distinct existing DataFrame columns.")
        _check_delta_layout(identity, list(columns), context=context, spark_session=spark_session)
    write_metrics = {
        "input_columns": len(input_columns) if input_columns is not None else None,
        "input_rows": None, "rows_committed": None, "total_target_rows": None,
        "rows_inserted": None, "rows_updated": None, "rows_unchanged": None,
        "versions_inserted": None, "versions_expired": None,
        "measurement_source": None,
    }
    io_context = {**context, "_fabricops_suppress_io_log": True, "_fabricops_write_metrics": write_metrics}
    physical_options = dict(options or {})
    if incremental_scopes and strategy == "overwrite":
        raise ValueError(
            "Incremental source data cannot be published with whole-table overwrite. "
            "Use append_all, append_new_only, SCD1, or SCD2."
        )
    bootstrap_sources = [
        source_table_id
        for source_table_id, incremental_scope in incremental_scopes.items()
        if incremental_scope.get("first_run")
    ]
    success_context = {
        "target_table_id": target_table_id,
        "target_store_type": store_kind,
        "target_table_name": str(identity["table_name"]),
        "source_table_ids": publication_source_ids,
        "activity_id": activity_id,
        "notebook_name": audit["_notebook_name"],
        "notebook_id": audit["_notebook_id"],
        "context": context,
        "observation_snapshot": snapshot_pipeline_write_observations(
            workspace_id=active_workspace_id, activity_id=execution_id, target_table_id=target_table_id,
            source_table_ids=publication_source_ids, context=context,
        ),
    }
    if not persistence_permitted(context):
        prepared_df = add_target_audit_fields(add_row_hash(df), audit)
        if strategy == "append_all" and bootstrap_sources and _target_has_rows(
            identity=identity, context=context, spark_session=spark_session,
        ):
            raise ValueError(
                "Incremental append bootstrap requires a new or empty target. "
                "Testing found a populated target without an accepted source-to-target baseline; "
                "reconcile the relationship before Live publication."
            )
        from fabricops_kit.io.shared import repartition_dataframe_for_write
        prepared_df = repartition_dataframe_for_write(prepared_df, repartition_by)
        validate_processing_input(prepared_df, processing)
        from fabricops_kit.pipeline.shared import capture_write_lineage
        capture_write_lineage(prepared_df, context=context, table_id=target_table_id, write_mode=strategy)
        write_metrics.update(rows_committed=None, measurement_source="dry_run")
        return {
            "table_id": target_table_id, "strategy": strategy, "published": False,
            "write_metrics": write_metrics, "dataframe": prepared_df,
            "dry_run": {"status": "passed", "fully_evaluated": [
                "processing definition", "incremental publication safety",
                "input column names"] + (["SCD business keys"] if strategy in {"scd1", "scd2"} else []),
                "simulated": [f"{strategy} publication"],
                "not_verified": ["destination permissions", "target transaction", "concurrent target writes",
                                 "metadata finalization after publication"]},
        }
    partitions = partition_hash_signature(df, columns) if partition_by is not None and not options else ()
    if strategy not in {"overwrite", "append_new_only"}:
        validate_target_row_hash(identity, context=context, partitions=partitions)
    with PublicationBatch(
        df, identity=identity, processing=processing,
        source_table_ids=publication_source_ids, audit=audit, context=context,
    ) as batch:
        if strategy == "append_new_only":
            batch.target_hashes = validate_target_row_hash(
                identity, context=context, cache_hashes=True, partitions=partitions,
                incoming=None if batch.already_applied else batch.dataframe)
        batch.hash_partitions = partitions
        audit = batch.audit
        prepared_df = (batch.dataframe if strategy in {"append_all", "overwrite"}
                       else add_target_audit_fields(batch.dataframe, audit))
        write_metrics["input_rows"] = batch.input_rows
        if batch.input_rows == 0 and incremental_scopes and not batch.already_applied:
            record_pipeline_publication(target_table_id, "empty_incremental_scope", context=context)
            write_metrics.update(rows_committed=0, measurement_source="empty_incremental_scope",
                write_bytes=0, byte_measurement_source="execution_no_physical_write_v1", byte_measurement_scope="no_physical_write")
            if verbose:
                print("FabricOps Write → empty incremental scope; no publication or checkpoint commit")
            prepared_df = batch.materialize_caller_snapshot(prepared_df)
            return {"table_id": target_table_id, "strategy": strategy, "published": False,
                    "publication_status": "empty_incremental_scope", "write_metrics": write_metrics,
                    "dataframe": batch.transfer_caller_snapshot()}
        success_context["publication"] = batch.receipt
        success_context["publication_snapshot"] = batch.publication_snapshot
        io_context["_fabricops_publication_receipt"] = batch.receipt
        if store_kind == "lakehouse" and strategy == "overwrite":
            physical_options["overwriteSchema"] = "true"
            # Only standard whole-table replacements can certify all target rows.
            # Custom options or dynamic partitions may retain historical files.
            if not options:
                try:
                    batch.complete_overwrite = (
                        prepared_df.sparkSession.conf.get("spark.sql.sources.partitionOverwriteMode").upper() == "STATIC")
                except Exception:
                    batch.complete_overwrite = False
        if store_kind == "lakehouse" and strategy in {"append_all", "append_new_only", "overwrite"}:
            physical_options["userMetadata"] = json.dumps(batch.receipt, sort_keys=True)
            if strategy in {"append_all", "append_new_only"}:
                physical_options["txnAppId"] = f"fabricops-publication:{batch.receipt['batch_id']}"
                physical_options["txnVersion"] = 0
        if (
            strategy == "append_all"
            and bootstrap_sources
            and not batch.already_applied
            and _target_has_rows(identity=identity, context=context, spark_session=spark_session)
        ):
            raise ValueError(
                "Incremental append bootstrap requires a new or empty target. "
                "The target already contains rows but no committed source-to-target baseline exists; "
                "restore the accepted Source Observation baseline or choose a governed idempotent strategy."
            )
        if strategy == "append_new_only" and batch.already_applied:
            # The verified retry submits no rows for insertion in this attempt.
            prepared_df = prepared_df.limit(0)
        if strategy == "append_new_only" and not batch.already_applied:
            prepared_df = filter_unpublished_rows(
                prepared_df, identity, context=context, target_hashes=batch.target_hashes, anti_first=batch.anti_first)
            # Count the final detached input, including for a zero-row receipt.
            prepared_df = batch.materialize_caller_snapshot(prepared_df)
            output_rows = batch.snapshot_output_rows
            # Neither deduplication nor a left anti join can add rows.
            if output_rows is None or output_rows > batch.input_rows:
                output_rows = prepared_df.count()
            if output_rows == 0:
                record_pipeline_publication(target_table_id, "no_unseen_hashes", context=context)
                write_metrics.update(rows_committed=0, rows_inserted=0, measurement_source="no_unseen_hashes",
                    write_bytes=0, byte_measurement_source="execution_no_physical_write_v1", byte_measurement_scope="no_physical_write")
                return {"table_id": target_table_id, "strategy": strategy, "published": False,
                        "publication_status": "no_unseen_hashes", "write_metrics": write_metrics,
                        "dataframe": batch.transfer_caller_snapshot()}
            batch.receipt["input_rows"] = output_rows
            success_context["publication"] = batch.receipt
            if store_kind == "lakehouse":
                physical_options["userMetadata"] = json.dumps(batch.receipt, sort_keys=True)
        if strategy == "scd2":
            from pyspark.sql import functions as F

            effective = str(processing["effective_column"])
            effective_type = prepared_df.schema[effective].dataType
            prepared_df = (
                prepared_df.withColumn("_effective_from", F.col(effective))
                .withColumn("_effective_to", F.lit(None).cast(effective_type))
                .withColumn("_is_current", F.lit(True))
            )

        # Eagerly detach the exact physical writer input before publication can
        # change a destination referenced by its logical plan. The batch releases
        # this snapshot on failure; a successful return transfers cleanup ownership
        # to the caller through DataFrame.unpersist().
        prepared_df = batch.materialize_caller_snapshot(prepared_df)

        stage_pipeline_write_observations(success_context)

        if strategy in {"scd1", "scd2"}:
            publication_path = "execute_lakehouse_processing" if store_kind == "lakehouse" else "execute_warehouse_processing"
        else:
            publication_path = "write_lakehouse_table" if store_kind == "lakehouse" else "write_warehouse_table"
        processing_source = "Engineering pipeline parameters"
        scope_label = "full dataset"
        if scope.get("type") == "partition":
            scope_label = f"partition {scope['column']} ({len(scope['values'])} value(s))"

        if verbose:
            print("FabricOps Write")
            print(f"1. Target → {' | '.join(target_parts)}")
            print(f"   Identity → {identity['table_id']}")
            print(f"2. Processing → {strategy.upper()} from {processing_source}")
            print(f"3. Scope → {scope_label}")
            print("4. Audit → runtime audit fields applied")
            print(f"5. Physical publication → {publication_path}")

        physical_processing = (
            processing
            if strategy in {"scd1", "scd2"}
            else None
        )

        if batch.already_applied:
            _record_recovered_metrics(write_metrics, strategy)
            write_metrics.update(write_bytes=0, byte_measurement_source="execution_no_physical_write_v1", byte_measurement_scope="no_physical_write")
            if verbose:
                label = "metadata-finalization recovery" if batch.finalization_recovery else "already-applied exact batch"
                print(f"5. Physical publication → {label}; exact batch verified")
        else:
            with ExecutionTiming("Physical Write", parent=ExecutionTiming.current(), action="Physical Write"):
                if store_kind == "lakehouse":
                    if strategy in {"append_all", "append_new_only", "overwrite"}:
                        write_lakehouse_table(
                            prepared_df,
                            str(identity["table_name"]),
                            store=str(identity["store"]),
                            schema=identity.get("schema"),
                            mode="append" if strategy in {"append_all", "append_new_only"} else "overwrite",
                            partition_by=partition_by, repartition_by=repartition_by,
                            options=physical_options,
                            verbose=False,
                            context=io_context,
                        )
                    elif strategy in {"scd1", "scd2"}:
                        execute_lakehouse_processing(
                            prepared_df,
                            table_name=str(identity["table_name"]),
                            store=str(identity["store"]),
                            schema=identity.get("schema"),
                            processing=physical_processing,
                            scope=scope,
                            context=io_context,
                        )
                    else:
                        raise ValueError(f"Unsupported governed load strategy {strategy!r}.")
                elif store_kind == "warehouse":
                    if strategy in {"append_all", "append_new_only", "overwrite"}:
                        write_warehouse_table(
                            prepared_df,
                            str(identity["schema"]),
                            str(identity["table_name"]),
                            store=str(identity["store"]),
                            mode="append" if strategy in {"append_all", "append_new_only"} else "overwrite",
                            repartition_by=repartition_by,
                            options=physical_options,
                            context=io_context,
                        )
                    elif strategy in {"scd1", "scd2"}:
                        execute_warehouse_processing(
                            prepared_df,
                            schema=str(identity["schema"]),
                            table_name=str(identity["table_name"]),
                            store=str(identity["store"]),
                            processing=physical_processing,
                            context=io_context,
                            options=physical_options,
                        )
                    else:
                        raise ValueError(f"Unsupported governed load strategy {strategy!r}.")
                else:
                    raise ValueError(f"Configured store has unsupported kind {store_kind or '<blank>'!r}.")

        attempted_receipt = success_context["publication"]
        success_context["hash_validation"] = batch.confirm()
        if batch.receipt != attempted_receipt:
            success_context["publication"] = batch.receipt
            if store_kind == "lakehouse":
                physical_options["userMetadata"] = json.dumps(batch.receipt, sort_keys=True)
            success_context["publication_snapshot"] = batch.publication_snapshot
            stage_pipeline_write_observations(success_context)
            _record_recovered_metrics(write_metrics, strategy)
        record_pipeline_publication(target_table_id, "published", receipt=batch.receipt, context=context)
        # Receipt counts become committed metrics only after physical confirmation.
        # Keyed merges cannot infer business changes from their input cardinality.
        if (store_kind == "warehouse" and strategy in {"overwrite", "append_all", "append_new_only"}
                and not batch.already_applied and write_metrics["rows_committed"] is None):
            committed_rows = batch.receipt.get("input_rows")
            if committed_rows is not None:
                write_metrics.update(rows_committed=committed_rows, measurement_source="publication_receipt")
                if strategy in {"append_all", "append_new_only"}:
                    write_metrics["rows_inserted"] = committed_rows
        try:
            from fabricops_kit.io import read_lakehouse_table, read_warehouse_query
            from fabricops_kit.io.shared import _quoted_warehouse_identifier

            schema_context = {**io_context, "_spark_session": spark_session}
            if store_kind == "lakehouse":
                published_table = read_lakehouse_table(identity["table_name"], store=identity["store"],
                    schema=identity.get("schema"), context=schema_context)
            else:
                schema_name = _quoted_warehouse_identifier(identity["schema"])
                table_name = _quoted_warehouse_identifier(identity["table_name"])
                published_table = read_warehouse_query(
                    f"SELECT TOP (0) * FROM {schema_name}.{table_name}", store=identity["store"], context=schema_context,
                )
            scheduled_refresh = writer_scheduled_refresh(audit=audit, context=context)
            _persist_target_processing(
                identity=identity,
                processing=processing,
                scheduled_refresh=scheduled_refresh,
                audit=audit,
                config=config,
                active_workspace_id=active_workspace_id,
                dataframe=published_table,
                context=context,
                spark_session=spark_session,
            )
            if verbose:
                print("6. Catalogue → load strategy and Scheduled Refresh persisted")

            commit_pipeline_write_success(success_context)
            if verbose:
                print("7. Success metadata → publication receipt and accepted Source Observation state committed")
                print("Result → target published; checks and profiling remain explicit notebook steps.")

        except Exception as exc:
            exc.published = True
            exc.table_id = target_table_id
            exc.write_metrics = dict(write_metrics)
            exc.failed_stage = "Metadata finalization"
            exc.persistence_status = "incomplete"
            raise

        if (
            strategy in {"scd1", "scd2"}
            and write_metrics["rows_committed"] is not None
            and write_metrics.get("measurement_source") == "delta_commit"
        ):
            if strategy == "scd1":
                write_metrics["rows_inserted"] = write_metrics["rows_committed"]
            else:
                write_metrics["versions_inserted"] = write_metrics["rows_committed"]
            write_metrics["rows_updated" if strategy == "scd1" else "versions_expired"] = 0
            write_metrics["rows_unchanged"] = 0
        return {"table_id": str(identity["table_id"]), "strategy": strategy, "write_metrics": write_metrics,
                "dataframe": batch.transfer_caller_snapshot(), "published": True, "publication_status": ("metadata_recovered" if batch.finalization_recovery else "already_applied") if batch.already_applied else "published"}
