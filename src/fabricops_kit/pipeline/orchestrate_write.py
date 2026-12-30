"""Public owner for the standard governed target lifecycle."""
from __future__ import annotations

import json
from contextlib import contextmanager
from typing import Any
from datetime import UTC, datetime
from fabricops_kit.pipeline.check_dq import check_dq
from fabricops_kit.pipeline.check_schema import check_schema
from fabricops_kit.pipeline.check_sensitive_data import check_sensitive_data
from fabricops_kit.pipeline.pipeline_write import pipeline_write
from fabricops_kit.pipeline.resolve_table_id import resolve_table_id
from fabricops_kit.pipeline.shared import (
    ExecutionTiming,
    ExecutionSummary,
    participant_id,
    display_profile_presentations,
    assess_pipeline_profile,
    current_pipeline_session,
    schedule_table_profiling,
    evaluate_pipeline_source_drift,
    skip_table_profiling,
    PipelineOperation,
    execution_result,
    tested_contract_identities,
    source_guardrail_results,
    run_orchestration_stage,
    prepare_pipeline_execution,
    pipeline_guardrail_types,
    print_pipeline_contract,
    PIPELINE_MODE_NAMES,
)


def _write_metrics(result):
    """Normalize already-measured table Write metrics without evaluating any data."""
    metrics = dict(result.get("write_metrics") or {})
    for key in ("input_rows", "rows_committed", "total_target_rows", "rows_inserted", "rows_updated",
                "rows_unchanged", "versions_inserted", "versions_expired", "measurement_source"):
        metrics.setdefault(key, None)
    return metrics


@ExecutionTiming.boundary("WRITE")
def orchestrate_write(dataframe: Any, *, store: str, schema: str | None = None, table_name: str | None = None, write_mode: str, write_parameters: dict[str, Any] | None = None, partition_by: str | list[str] | tuple[str, ...] | None = None, repartition_by: int | str | list[int | str] | tuple[int | str, ...] | None = None, existing_mapping=None, verbose: bool = False, dq_diagnostics: str = "sample", relative_path: str | None = None, file_format: str | None = None, write_options: dict[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate or publish a target using the active pipeline's runtime.

    Define the dataframe, destination, write_mode and processing parameters.
    Select either store/schema/table_name for tables or store/relative_path/file_format
    for Lakehouse Files. File modes are overwrite and append_all;
    Append New Only and SCD strategies are table-only.
    Files support Dry Run and Ungoverned; Governed file targets fail closed because
    current Pipeline Promotion authorizes only file Reads. Files reuse their existing identity as the common metadata table_id;
    asset_type=FILE distinguishes them from tables. Table Contracts do not apply. Protected file destinations and overlapping
    folders remain blocked in Ungoverned mode. Incremental checkpoint publication
    is table-only; file writes require Full Read sources.

    File profiling uses the supplied DataFrame and setup_pipeline settings.
    Successful publication persists typed file snapshots in
    METADATA_DATA_PROFILED and METADATA_DATA_PROFILED_FREQUENCY, using common
    Table IDs and deterministic Column IDs; Dry Run stays in memory. File overwrite profiles
    its supplied input before publication so lazy reads of the target remain valid.
    A bounded profile cannot
    establish complete row counts. 
    File overwrite attempts one physical file and automatically overflows above
    internal limits of 1,000,000 rows or 100,000,000 encoded bytes (100 MB), keeping
    every row at the exact requested path. append_all always uses a dataset folder.
    These are internal safety limits, not Microsoft OneLake limits. CSV/JSON
    overwrite exports are uncompressed; Parquet retains internal compression.
    Stable, deterministic input is required across count, staging and fallback
    actions. Size checks never bound executor memory; unrelated failures propagate.
    See write_lakehouse_file for nontransactional publication and recovery caveats.
    File options, physical location, publication status and available filesystem
    metrics are retained in METADATA_PIPELINE_RUN operations. File targets do not
    receive table audit columns, row hashes or SCD processing. Successful file Writes register FILE target
    participation in METADATA_PIPELINE_RUN.operations and the selector in METADATA_DATA_CATALOGUE.
    A successful file Write leaves the pipeline open for finalize_pipeline().
    All reads registered in this execution are associated with this target as
    pipeline participants, not proven transformation dependencies. File participation
    is returned in source_assets as typed table_id/asset_type references and retained
    in the same form in Run operations with the execution Run ID. Each prepared Write
    also captures a bounded Catalyst dependency graph in operations[].lineage, with
    source-column identities, expression/operator steps and per-output coverage.
    This graph describes the Write input; retained append/SCD target rows are outside
    its scope. Opaque Python/pandas boundaries and unsupported plans are explicit
    gaps. Introspection failure never blocks publication. Dry Run evaluates
    processing and applicable Guardrails without publishing or committing metadata.
    Ungoverned writes without contract checks but cannot target an already governed
    table. Governed requires activated contracts, ownership and a pinned revision.
    Advanced repartitioning, Sensitive Data mapping and DQ diagnostics remain
    available. The result includes publication metrics and Guardrail diagnostics.
    Every attempted Write is recorded in METADATA_PIPELINE_RUN.operations;
    known table publication status survives later operation or notebook failure.
    A successful Write does not imply successful completion of the notebook.

    In Full mode Dry Run profiles the prepared DataFrame without publishing the target.
    For Data Sensitivity Assessment, profile_result identifies the coverage and subject.
    Fresh Overwrite can profile the frozen writer input. Append, SCD and
    recovery defer physical-table profiling to an explicit profile_table call.
    Statistics on eligible inputs are
    bounded only by setup_pipeline(profiling_max_rows=...).
    Pipeline-owned settings apply independently of selected Contracts; Dry Run observations
    do not consume persisted schedules. Guardrail checks run regardless
    of profiling eligibility.

    Standard profiling remains deterministic. With
    setup_pipeline(sensitivity_assessment_enabled=True), assess each newly completed
    Standard profile or reuse the confirmed saved snapshot when profiling is not due.
    Saved profiles are labelled as historical; missing profiles leave assessment
    incomplete without triggering a new profiling scan.
    Statistics appear alongside a separate AI recommendation table;
    runtime/provider failure leaves assessment incomplete without failing IO.
    No additional profiling scan, assessment persistence or Contract approval is
    performed. Sample-value sharing still requires organisation permission.
    assess_data_sensitivity(profile_result) remains available for manual reassessment.

    Full profiles the returned DataFrame even between scheduled table profiles.
    It shows up to preview_rows actual rows in notebooks (default 1000, zero hides values).
    The separate statistical preview has an HTML fallback and shows at most 100
    columns and 120 characters per text cell. Display failures do not fail a
    successful operation. Returned profile_result identifies the profile scope
    and retained snapshot for optional explicit assessment.

    Execution timing is in-memory only. ``execution_timing`` retains precise
    monotonic phase intervals, statuses and exclusive durations. The full call
    clock includes preparation, profiling, AI assessment, rendering and exit
    metadata. ``total_duration_seconds`` uses that clock. The final summary is
    emitted after exit metadata. Rich notebooks show one compact report with
    available workload counts; routine console progress is suppressed. Outside
    rich notebooks, live stage progress follows ``verbose``. No extra Spark
    action is performed to measure rows or columns for presentation.
    Profiling children and concurrent work are counted once in the exclusive
    breakdown. Persisted operation timestamps retain their existing boundaries.

    Parameters
    ----------
    dataframe : object
        Transformed Spark DataFrame; Sensitive Data treatment prepares the input.
    store : str
        Configured target store key.
    schema : str or None
        Explicit physical table schema; pass None for a schemaless store or omit for files.
    table_name : str
        Physical target table name; omit for file destinations.
    write_mode : str
        Table strategies: overwrite, append_all, append_new_only, scd1, scd2,
        captured exactly by Pipeline Activation. File modes: overwrite, append_all.
    relative_path : str, optional
        Exact destination beneath the configured Lakehouse Files area.
    file_format : {"csv", "parquet", "json"}, optional
        Required with relative_path. JSON is newline-delimited.
    write_options : dict, optional
        Spark file writer options. Cannot override destination, mode or layout.
    write_parameters : dict, optional
        Strategy parameters including SCD key_columns and SCD2 effective_column.
    existing_mapping : object, optional
        Caller-managed Sensitive Data mapping; incompatible with a configured vault.
        Existing assignments are reused. The returned sensitive_result.support_mapping
        remains caller-owned; persist it only in persistent workflows, then unpersist() its
        cache after consumption. A configured restricted mapping store is read-only
        during Dry Run and reused/updated during persistent writes. Failures release the cache.
    partition_by : str or list[str] or tuple[str, ...], optional
        Physical Delta columns for Lakehouse overwrite, append_all or append_new_only.
        Names must exist and match the existing layout in order. Files, Warehouse
        and SCD writes reject this option. DATE columns retain their type.
        For append_new_only, FabricOps limits hash comparison to up to 64 incoming
        partition combinations when managed Delta history proves the partition
        keys are covered by the hash. Otherwise it compares against all hashes.
    repartition_by : int or str or list or tuple, optional
        Spark shuffle count or columns for simple table writes. A leading count
        is optional, for example (64, "event_date"). File exports accept a positive integer count only
        and apply this before staging: small output coalesces to one file; distributed
        overflow and append_all preserve the requested partition count.
    verbose : bool
        Print concise stages outside rich notebooks when True; rich output avoids duplicate console progress.
    dq_diagnostics : {"sample", "none", "full"}
        Exact metrics with bounded samples, no samples or lazy full violations.

    Returns
    -------
    dict
        Final prepared Write input under ``dataframe``, selected contract, execution identity, validation results,
        write metrics, publication state and profiling outcome. File writes report
        the full profiled input count as rows committed after successful publication;
        bounded or unavailable profiles leave it unknown. Successful file writes
        register their write mode, writer notebook and discovered schedule in
        METADATA_DATA_CATALOGUE. Per-source
        Source Drift results remain under ``source_drift_results``; the independent
        pipeline decision is under ``source_drift_decision``. Dry Run returns
        processing diagnostics without publication; persistent modes return the
        actual publication outcome. The DataFrame includes Sensitive Data treatment,
        row hash and target audit columns, plus SCD2 lifecycle columns where applicable.
        Append New Only returns only rows submitted for insertion. SCD previews
        represent processing input, not the reconstructed post-merge destination.
        Persistent modes return an eagerly materialized, caller-owned snapshot of
        the exact physical writer input. It remains inspectable after publication;
        call ``result["dataframe"].unpersist()`` when inspection is complete.
        A configured Spark checkpoint directory enables a recoverable snapshot;
        use shared storage with business-data permissions and appropriate retention.
        Without that configuration the snapshot is local to Spark executors and
        cannot recover from lost checkpoint blocks. Re-read a committed target
        for later inspection rather than repeating its Write.
        Persistent file results likewise return the frozen writer input; Dry Run
        returns the supplied DataFrame without table preparation. File results
        include table_id, asset_type=FILE, resolved_path and filesystem write_metrics.
        File output_layout, overflow_occurred and overflow_reason describe the actual
        publication and are retained in file_write_parameters_json on the operation.
        Dry Run leaves actual layout and overflow unknown (None) and returns a
        publication_status=not_published because it does not stage or publish output.
        ``rows_committed`` measures this attempt; ``total_target_rows`` is the
        destination total where profiling provides it.

    Raises RuntimeError when no pipeline is active or a persistent stage fails, and
    ValueError for an invalid operation or inconsistent approved configuration.

    Examples
    --------
    >>> result = orchestrate_write(dataframe=final_df, store="Silver",
    ...     relative_path="Exports/orders.parquet", file_format="parquet", write_mode="overwrite")
    >>> result = orchestrate_write(summary_df, store="Gold", schema="demo",
    ...     table_name="customer_summary", write_mode="overwrite")

    """
    session = current_pipeline_session()
    spark_session = session.spark
    try:
        is_file = relative_path is not None or file_format is not None or write_options is not None
        if is_file:
            from fabricops_kit.io.shared import validate_file_write, repartition_dataframe_for_write
            if partition_by is not None or table_name is not None or schema is not None or write_parameters is not None or existing_mapping is not None:
                raise ValueError("Select table destination/processing arguments or file arguments, not both.")
            if relative_path is None or file_format is None:
                raise ValueError("File writes require relative_path and file_format.")
            if session.plan.execution_mode == "governed":
                raise ValueError("Governed file targets require explicit destination authorization; file-target Pipeline Promotion is not supported.")
            write_mode, write_options = validate_file_write(relative_path, file_format, write_mode, write_options)
            if repartition_by is not None and (type(repartition_by) is not int or repartition_by < 1):
                raise ValueError("Orchestrated repartition_by must be a positive integer.")
            repartition_dataframe_for_write(dataframe, repartition_by)
        elif not table_name:
            raise ValueError("table_name or a complete file destination is required.")
        from fabricops_kit.io.shared import split_repartition

        count, columns = split_repartition(repartition_by)
        recorded = write_parameters
        if not is_file:
            if isinstance(write_parameters, dict) and {"partition_by", "repartition_columns"} & write_parameters.keys():
                raise ValueError("Use top-level partition_by and repartition_by.")
            if columns or partition_by is not None:
                recorded = dict(write_parameters or {})
                if columns:
                    recorded["repartition_columns"] = columns
                if partition_by is not None:
                    recorded["partition_by"] = list(partition_by) if isinstance(partition_by, (tuple, list)) else [partition_by]
        arguments = {
            "dataframe": dataframe, "store": store, "schema": schema, "table_name": table_name,
            "write_mode": write_mode, "write_parameters": recorded, "repartition_by": count,
            "existing_mapping": existing_mapping, "relative_path": relative_path, "file_format": file_format,
            "write_options": write_options, "verbose": verbose, "dq_diagnostics": dq_diagnostics,
            "spark_session": spark_session,
        }
        execution_plan = session.operation_plan("target", arguments)
    except BaseException:
        session.close(failed=True)
        raise
    arguments["sources"] = tuple(session.sources)
    with _publication_handoff() as pending, PipelineOperation(execution_plan, "target", arguments) as operation:
        sources = operation.arguments["sources"]
        if dq_diagnostics not in {"none", "sample", "full"}:
            raise ValueError("dq_diagnostics must be 'none', 'sample', or 'full'.")
        if is_file:
            file_result = _write_file(dataframe, operation=operation, execution_plan=execution_plan, sources=sources,
                store=store, relative_path=relative_path, file_format=file_format, write_mode=write_mode,
                write_options=write_options, repartition_by=repartition_by,
                verbose=verbose, spark_session=spark_session)
            if execution_plan.permits_persistence:
                pending.append(file_result)
            return file_result
        summary = ExecutionSummary("WRITE", verbose=verbose)
        presentations = []
        target = ".".join(str(part) for part in (store, schema, table_name) if part)
        sources = list(sources)
        if any(source.get("execution_plan_id") != execution_plan.plan_id for source in sources):
            raise ValueError("Every source must be a Read result from the same execution plan.")
        participant_ids = [participant_id(source) for source in sources]
        source_ids = [source["table_id"] for source in sources if source.get("asset_type", "TABLE") == "TABLE"]
        target_id = resolve_table_id(store=store, schema=schema, table_name=table_name, context=execution_plan.runtime_context)
        context = prepare_pipeline_execution([target_id, *participant_ids], execution_plan=execution_plan, spark_session=spark_session)
        context = {**context, "_fabricops_suppress_io_log": True}
        if any("source" not in context["_pipeline_identities"][source_id]["roles"] for source_id in participant_ids):
            raise ValueError("Every contributing source must have an explicit source role in the plan.")
        if "target" not in context["_pipeline_identities"][target_id]["roles"]:
            raise ValueError("Write requires an explicit target participant.")
        active = pipeline_guardrail_types(context, target_id)
        drift_decision = evaluate_pipeline_source_drift(execution_plan, verbose=verbose, spark_session=spark_session)
        drift_by_source = {row["table_id"]: row for row in drift_decision.get("sources", [])}
        source_checks = source_guardrail_results(context, sources)
        names = []
        if "sensitive_data" in active:
            names.append("Sensitive Data")
        if "schema" in active:
            names.append("Schema")
        if "data_quality" in active:
            names.append("Data Quality")
        if not execution_plan.permits_persistence:
            names.extend(["Processing", "Profile"])
        else:
            names.extend(["Write", "Profile"])
        stages = []
        print_pipeline_contract(context, target_id, operation="Write", guardrails=[name for name in names if name not in {"Write", "Profile", "Processing"}], verbose=verbose)
        def run(stage, function):
            result, record = run_orchestration_stage(operation="WRITE", name=table_name, index=names.index(stage)+1, total=len(names), stage=stage, function=function, verbose=verbose, allow_blocked=not execution_plan.permits_persistence)
            stages.append(record)
            return result
        skipped = {"status": "skipped", "can_continue": True, "checks": []}
        sensitive = {**skipped, "dataframe": dataframe, "support_mapping": None}
        try:
            if "sensitive_data" in active:
                sensitive = run("Sensitive Data", lambda: check_sensitive_data(dataframe, table_id=target_id, existing_mapping=existing_mapping, verbose=False, context={**(context or {}), "_spark_session": spark_session}))
            prepared = sensitive["dataframe"]
            schema_result = run("Schema", lambda: check_schema(prepared, table_id=target_id, verbose=False, context={**(context or {}), "_spark_session": spark_session})) if "schema" in active else dict(skipped)
            dq_result = run("Data Quality", lambda: check_dq(prepared, table_id=target_id, verbose=False, context={**(context or {}), "_spark_session": spark_session}, diagnostics=dq_diagnostics)) if "data_quality" in active else dict(skipped)
            common_results = {
                "table_id": target_id, "asset_type": "TABLE",
                **execution_result(context, target_id, stages=stages),
                "schema_result": schema_result,
                "sensitive_result": sensitive,
                "source_drift_results": [drift_by_source.get(source_id, dict(skipped)) for source_id in source_ids],
                "source_drift_decision": drift_decision,
                "dq_result": dq_result,
                "source_guardrail_results": source_checks,
                "source_association": "pipeline_participation",
                "source_assets": [{"table_id": source["table_id"], "asset_type": source.get("asset_type", "TABLE")} for source in sources],
                "orchestration_stages": stages,
            }
            if not execution_plan.permits_persistence:
                def evaluate_processing():
                    try:
                        return pipeline_write(
                            prepared, store=store, schema=schema, table_name=table_name,
                            load_strategy=write_mode, load_strategy_parameters=write_parameters,
                            source_table_ids=source_ids, partition_by=partition_by, repartition_by=repartition_by, verbose=False, context={**(context or {}), "_spark_session": spark_session},
                        )
                    except ValueError as exc:
                        return {"table_id": target_id, "strategy": write_mode, "published": False,
                                "status": "blocked", "can_continue": False,
                                "write_metrics": {"rows_committed": None, "measurement_source": "dry_run"},
                                "dry_run": {"status": "blocked", "reason": str(exc), "fully_evaluated": [],
                                            "simulated": [], "not_verified": ["target preparation and publication"]}}
                dry_run = run("Processing", evaluate_processing)
                profile = run("Profile", lambda: schedule_table_profiling(target_id, "write", verbose=verbose, presentations=presentations, dataframe=prepared, context=context, spark_session=spark_session))
                metrics = _write_metrics(dry_run)
                if metrics["input_rows"] is None:
                    metrics["input_rows"] = profile.get("row_count")
                columns = getattr(prepared, "columns", None)
                metrics.setdefault("input_columns", len(columns) if columns is not None else None)
                operation.capture_metrics(metrics)
                passed = all(item["can_continue"] for item in source_checks) and all(stage["status"] != "blocked" for stage in [
                    *stages, *(stage for source in sources for stage in source.get("orchestration_stages", []))
                ])
                write_result = dry_run
                published, publication_status = False, "not_published"
                fields = [("Mode", "Dry Run"), ("Target", target), ("Checks passed", passed),
                          ("Published", "No"), ("Persistence", "Disabled")]
            else:
                write_result = run("Write", lambda: pipeline_write(prepared, store=store, schema=schema, table_name=table_name, load_strategy=write_mode, load_strategy_parameters=write_parameters, source_table_ids=source_ids, partition_by=partition_by, repartition_by=repartition_by, verbose=False, context={**(context or {}), "_spark_session": spark_session}))
                pending.append(write_result)
                published = write_result.get("published", True)
                publication_status = write_result.get("publication_status", "published")
                metrics = _write_metrics(write_result)
                strategy = write_result.get("strategy", write_mode)
                columns = getattr(prepared, "columns", None)
                metrics.setdefault("input_columns", len(columns) if columns is not None else None)
                operation.capture_metrics(metrics)
                try:
                    complete = strategy == "overwrite" and publication_status == "published" and write_result.get("dataframe") is not None
                    profile = (run("Profile", lambda: schedule_table_profiling(write_result["table_id"], "write",
                               verbose=verbose, presentations=presentations, dataframe=write_result.get("dataframe"),
                               context=context if complete else {**context, "_defer_profile": True}, spark_session=spark_session))
                               if published or write_result.get("dataframe") is not None else skip_table_profiling(target_id, "write", "No successful publication", context=context, spark_session=spark_session))
                except RuntimeError as exc:
                    exc.published = published
                    exc.table_id = write_result["table_id"]
                    exc.write_metrics = dict(metrics)
                    exc.failed_stage = "Profile"
                    message = ("Target publication and checkpoint finalization already succeeded; Profile failed afterwards."
                               if published else "The empty incremental scope was not published; Profile failed afterwards.")
                    exc.args = (f"{exc} {message}",)
                    if verbose:
                        ExecutionTiming.emit(message)
                    raise
                if profile.get("row_count") is not None and profile.get("profile_subject") != "write_dataframe":
                    metrics["total_target_rows"] = profile["row_count"]
                load_status = (
                    "Already loaded"
                    if publication_status in {"already_applied", "metadata_recovered"}
                    else "Skipped — no new data"
                    if publication_status in {"empty_incremental_scope", "no_unseen_hashes"}
                    else "Loaded"
                    if published
                    else "Not loaded"
                )
                fields = [
                    ("Target", target),
                    ("Strategy", strategy.replace("_", " ").title()),
                    ("Load status", load_status),
                    ("Rows processed", metrics["input_rows"]),
                ]
                if strategy == "scd1":
                    fields.extend((label, metrics[key]) for label, key in (("Rows inserted", "rows_inserted"), ("Rows updated", "rows_updated"), ("Rows unchanged", "rows_unchanged")))
                elif strategy == "scd2":
                    fields.extend((label, metrics[key]) for label, key in (("Versions inserted", "versions_inserted"), ("Versions expired", "versions_expired"), ("Rows unchanged", "rows_unchanged")))
                elif strategy in {"append_all", "append_new_only"}:
                    fields.extend((label, metrics[key]) for label, key in (("Rows inserted", "rows_inserted"), ("Rows committed", "rows_committed")))
                else:
                    fields.append(("Rows committed", metrics["rows_committed"]))
            if execution_plan.permits_persistence:
                operation.complete(stages, rows_written=metrics.get("rows_committed"), metrics=metrics)
            else:
                operation.complete(stages, metrics=metrics)
            assess_pipeline_profile(profile, context=context, presentations=presentations, spark_session=spark_session)
            duration = summary.finish(fields)
            display_profile_presentations(presentations)
            result = {**common_results, **write_result, "write_metrics": metrics,
                      "total_duration_seconds": duration, "dataframe": write_result.get("dataframe", prepared),
                      "published": published, "publication_status": publication_status, "profile_result": profile}
            if not execution_plan.permits_persistence:
                result.update(validation_passed=passed, testing_completed_at=datetime.now(UTC).isoformat(),
                              tested_contracts=tested_contract_identities(context, [target_id, *participant_ids]))
            return result
        except BaseException as exc:
            mapping = sensitive.get("support_mapping")
            if mapping is not None:
                try:
                    mapping.unpersist()
                except Exception as cleanup:
                    exc.add_note(f"Mapping cleanup also failed ({type(cleanup).__name__}).")
            raise


@contextmanager
def _publication_handoff():
    """Retain the writer-owned snapshot until PipelineOperation exits successfully."""
    pending = []
    try:
        yield pending
    except BaseException as exc:
        for result in pending:
            if result.get("published"):
                exc.published = True
                exc.write_metrics = getattr(exc, "write_metrics", result.get("write_metrics"))
                exc.table_id = result.get("table_id")
            snapshot = result.get("dataframe")
            if snapshot is not None:
                try:
                    snapshot.unpersist()
                except Exception as cleanup:
                    exc.add_note(f"Write snapshot cleanup also failed ({type(cleanup).__name__}).")
        raise


def _write_file(dataframe, *, operation, execution_plan, sources, store, relative_path, file_format,
                write_mode, write_options, repartition_by, verbose, spark_session):
    """Publish an admitted exact file destination under the existing run boundary."""
    from fabricops_kit.io import write_lakehouse_file
    from fabricops_kit.io.shared import resolve_configured_file_path
    from fabricops_kit.pipeline.shared import materialize_pipeline_write_snapshot, resolve_file_write_participant, schedule_file_profiling, bridge_write_snapshot
    identity = resolve_file_write_participant(store=store, relative_path=relative_path,
        file_format=file_format, context=execution_plan.runtime_context)
    target_id = identity["table_id"]
    if any(source.get("execution_plan_id") != execution_plan.plan_id for source in sources):
        raise ValueError("Every source must be a Read result from the same execution plan.")
    context = prepare_pipeline_execution([target_id, *[participant_id(source) for source in sources]],
        execution_plan=execution_plan, spark_session=spark_session)
    context = {**context, "_fabricops_suppress_io_log": True}
    if context["_pipeline_contracts"].get(target_id) is not None:
        raise ValueError("File targets cannot use table or read-source contracts.")
    checks = source_guardrail_results(context, sources)
    drift = evaluate_pipeline_source_drift(execution_plan, verbose=verbose, spark_session=spark_session)
    if execution_plan.permits_persistence and (any(not row["can_continue"] for row in checks)
                                               or drift.get("can_continue") is False):
        raise ValueError("Source Guardrails block file publication.")
    if any(source.get("read_mode") == "incremental" for source in sources):
        raise ValueError("File targets do not support incremental checkpoint publication; use Full Read sources.")
    summary = ExecutionSummary("WRITE", verbose=verbose)
    presentations, stages = [], []
    def run(name, function):
        result, record = run_orchestration_stage(operation="WRITE", name=relative_path,
            index=len(stages)+1, total=2, stage=name, function=function, verbose=verbose,
            allow_blocked=not execution_plan.permits_persistence)
        stages.append(record)
        return result
    from fabricops_kit.pipeline.shared import capture_write_lineage
    fragment = capture_write_lineage(dataframe, context=context, table_id=target_id, write_mode=write_mode)
    _, _, path = resolve_configured_file_path(store, relative_path, context=context)
    snapshot = None
    def publish():
        nonlocal snapshot, dataframe
        snapshot = materialize_pipeline_write_snapshot(dataframe)
        dataframe = snapshot
        bridge_write_snapshot(snapshot, fragment, context=context)
        return write_lakehouse_file(dataframe, relative_path, store=store,
            file_format=file_format, mode=write_mode, write_options=write_options,
            repartition_by=repartition_by, verbose=False, context=context)
    try:
        if execution_plan.permits_persistence:
            try:
                result = run("Write", publish)
            except RuntimeError as exc:
                if getattr(exc, "published", False):
                    parameters = json.loads(operation.record["file_write_parameters_json"])
                    parameters.update({key: getattr(exc, key, None) for key in ("output_layout", "overflow_occurred", "overflow_reason")})
                    operation.record["file_write_parameters_json"] = json.dumps(parameters, sort_keys=True)
                raise
        else:
            result = run("Processing", lambda: {"published": False, "publication_status": "not_published",
                "resolved_path": path, "relative_path": relative_path, "write_metrics": {"rows_committed": None,
                "measurement_source": "dry_run", "file_count": None, "output_bytes": None},
                "output_layout": None, "overflow_occurred": None, "overflow_reason": None,
                "file_count": None, "output_bytes": None,
                "dry_run": {"status": "passed",
                "not_verified": ["destination permissions, collisions, size limits and publication"]}})
        operation.record.update(output_path=result["resolved_path"], publication_status=result["publication_status"])
        parameters = json.loads(operation.record["file_write_parameters_json"])
        parameters.update({key: result.get(key) for key in ("output_layout", "overflow_occurred", "overflow_reason")})
        operation.record["file_write_parameters_json"] = json.dumps(parameters, sort_keys=True)
        metrics = {**result["write_metrics"], "input_columns": len(dataframe.columns)}
        operation.capture_metrics(metrics)
        try:
            profile = run("Profile", lambda: schedule_file_profiling(dataframe, source_id=target_id, context={**context, "_sample_file_write_mode": write_mode},
                presentations=presentations, operation="write"))
        except RuntimeError as exc:
            exc.published = result["published"]
            exc.write_metrics = dict(metrics)
            exc.failed_stage = "Profile"
            raise
        if profile.get("profiling_max_rows") is None:
            metrics["input_rows"] = profile.get("row_count")
            if result["published"] and metrics["input_rows"] is not None:
                metrics["rows_committed"] = metrics["input_rows"]
                metrics["measurement_source"] = "published_input_dataframe"
        operation.complete(stages, metrics=metrics)
        assess_pipeline_profile(profile, context=context, presentations=presentations, spark_session=spark_session)
        duration = summary.finish([("Target", f"{store}/Files/{relative_path}"),
            ("Mode", PIPELINE_MODE_NAMES[execution_plan.execution_mode]), ("Published", result["published"])])
        display_profile_presentations(presentations)
        return {**execution_result(context, target_id, stages=stages), **result, "asset_type": "FILE",
            "table_id": target_id, "dataframe": dataframe, "write_mode": write_mode,
            "file_format": file_format,
            "validation_passed": all(row["can_continue"] for row in checks) and drift.get("can_continue", True)
                and all(stage.get("status") != "blocked" for source in sources for stage in source.get("orchestration_stages", [])),
            "tested_contracts": tested_contract_identities(context, [participant_id(source) for source in sources]),
            **({"testing_completed_at": datetime.now(UTC).isoformat()} if not execution_plan.permits_persistence else {}),
            "source_drift_results": [row for row in drift.get("sources", []) if row.get("table_id") in
                {source.get("table_id") for source in sources if source.get("table_id")}],
            "source_assets": [{"table_id": source["table_id"], "asset_type": source.get("asset_type", "TABLE")} for source in sources],
            "source_association": "pipeline_participation", "source_guardrail_results": checks,
            "source_drift_decision": drift, "profile_result": profile, "write_metrics": metrics,
            "orchestration_stages": stages, "total_duration_seconds": duration}
    except BaseException as exc:
        if snapshot is not None:
            try:
                snapshot.unpersist()
            except Exception as cleanup_error:
                exc.add_note(f"File Write snapshot cleanup also failed ({type(cleanup_error).__name__}).")
        raise
