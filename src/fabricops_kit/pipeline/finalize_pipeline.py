"""Public completion boundary for a pipeline execution."""

import json
from fabricops_kit.config.metadata_schemas import migrate_asset_references
from datetime import datetime, timezone

from fabricops_kit.pipeline.shared import (
    ExecutionTiming,
    PipelineSession,
    current_pipeline_session,
    _ACTIVE_PIPELINE,
    sync_pipeline_lineage,
)


def _elapsed_seconds(started_at, completed_at):
    """Return elapsed seconds for two stored timestamps without Spark actions."""
    if started_at is None or completed_at is None:
        return None
    try:
        def parse(value):
            if isinstance(value, datetime):
                return value
            return datetime.fromisoformat(str(value).replace("Z", "+00:00"))

        started = parse(started_at)
        completed = parse(completed_at)
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        if completed.tzinfo is None:
            completed = completed.replace(tzinfo=timezone.utc)
        return max(0.0, (completed - started).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None


def _format_duration(seconds):
    """Format a duration from stored run timestamps for the notebook summary."""
    return ExecutionTiming.format(seconds)


def _operation_summary_rows(result, *, pipeline=None):
    """Project six readable columns, retaining detailed metrics in the Run result."""
    identities = json.loads(pipeline.plan.participants_json) if pipeline is not None else {}
    evidence = pipeline.plan.evidence if pipeline is not None else {}
    reports = {r.get("operation_key"): r for r in evidence.get("_execution_reports", [])
               if r["name"] in {"READ", "WRITE"} and r.get("operation_key")}
    rows = []
    for original in result.get("operations") or []:
        operation = migrate_asset_references(original)
        identity = identities.get(operation.get("table_id"), {})
        runtime = evidence.get("operations", {}).get(operation.get("operation_key"), {})
        destination = operation.get("destination") or {}
        is_read = operation.get("pipeline_role") == "source"
        metrics = operation.get("metrics") or runtime.get("metrics") or {}
        store = identity.get("store") or runtime.get("store") or destination.get("store")
        is_file = (operation.get("asset_type") or identity.get("asset_type") or destination.get("asset_type")) == "FILE"
        if is_file:
            relative_path = destination.get("relative_path") or identity.get("relative_path")
            dataset = f"{store or 'Not captured'}/Files/{relative_path or 'Not captured'}"
        else:
            dataset = ".".join(str(value) for value in (store, identity.get("schema") or destination.get("schema"),
                identity.get("table_name") or destination.get("table_name") or operation.get("table_id") or "Unknown") if value)
        key = "rows_read" if is_read else "rows_written"
        count = next((value for value in (operation.get(key), runtime.get(key),
                     metrics.get("rows_read" if is_read else "rows_committed")) if value is not None), None)
        if not is_read and result.get("execution_mode") == "dry_run":
            processed = metrics.get("input_rows")
            count_text = f"{processed:,} processed (not published)" if processed is not None else "Not published"
        elif count is not None:
            count_text = f"{count:,}"
        elif not is_read and metrics.get("input_rows") is not None:
            count_text = f"{metrics['input_rows']:,} processed; committed not captured"
        else:
            count_text = "Not captured"
        report = reports.get(operation.get("operation_key"))
        duration = report["duration_seconds"] if report else _elapsed_seconds(operation.get("started_at"), operation.get("completed_at"))
        mode = str(operation.get("read_mode") if is_read else operation.get("write_mode") or "Not captured")
        rows.append(("Read" if is_read else "Write", dataset, mode.replace("_", " ").title(), count_text,
                     str(operation.get("status") or "Not captured").replace("_", " ").title(), _format_duration(duration)))
    return rows


def _print_pipeline_summary(pipeline, result):
    """Reconcile wall time and display a compact table from existing in-memory facts."""
    operations = result.get("operations") or []
    reads = sum(item.get("pipeline_role") == "source" for item in operations)
    writes = sum(item.get("pipeline_role") == "target" for item in operations)
    timing = result.get("execution_timing") or ExecutionTiming.pipeline_report(pipeline.plan, result)
    mode = str(result.get("execution_mode") or "Unknown").replace("_", " ").title()
    status = str(result.get("status") or "Unknown").replace("_", " ").upper()
    ExecutionTiming.emit(f"\nFabricOps Pipeline Summary · {status}")
    ExecutionTiming.emit(f"Mode: {mode} | Reads: {reads:,} | Writes: {writes:,}")
    ExecutionTiming.emit(f"Pipeline ID: {result.get('pipeline_id') or pipeline.pipeline_id}")
    ExecutionTiming.emit(f"Run ID: {result.get('run_id') or pipeline.plan.plan_id}")
    ExecutionTiming.emit("Execution breakdown (wall time; overlapping calls counted once)")
    breakdown = timing["breakdown"]
    labels = list(breakdown)
    for label, duration in zip(labels, ExecutionTiming.display_durations(list(breakdown.values()))):
        ExecutionTiming.emit(f"   {label:<48} {duration}")
    ExecutionTiming.emit(f"   {'Pipeline duration':<48} {_format_duration(timing['duration_seconds'])}")
    ExecutionTiming.emit("Clock: Plan creation to Run completed_at; later metadata publication and cleanup are excluded.")
    ExecutionTiming.emit("Time outside tracked FabricOps operations may include user code, Spark execution, Python work or idle time.")
    if timing.get("clock") == "stored_audit_timestamps":
        ExecutionTiming.emit("Historical timing uses stored operation timestamps; phases outside those boundaries cannot be attributed.")
    else:
        reports = pipeline.plan.evidence.get("_execution_reports", [])
        for report in reports:
            if report["name"] == "Setup":
                before = max(0.0, min(report["end"], timing["start"]) - report["start"])
                ExecutionTiming.emit(f"Setup before Run start (excluded): {_format_duration(before)}")
        finalizations = [r for r in reports if r["name"] == "Finalization"]
        if finalizations:
            latest = finalizations[-1]
            after = max(0.0, latest["end"] - max(latest["start"], timing["end"]))
            ExecutionTiming.emit(f"Finalization after Run completion (excluded): {_format_duration(after)}")
    for failure in result.get("failures") or []:
        detail = f" ({failure['exception_type']})" if failure.get("exception_type") else ""
        ExecutionTiming.emit(f"Failure: {failure.get('code') or 'unknown'}{detail}")
    rows = _operation_summary_rows(result, pipeline=pipeline)
    if not rows:
        ExecutionTiming.emit("No Read/Write operations were recorded.")
        return
    ExecutionTiming.emit("Operation durations cover full calls; pipeline accounting clips intervals to the Run clock.")
    ExecutionTiming.emit("Rows: Reads show returned rows; Writes show committed rows unless explicitly labelled processed.")
    try:
        columns = ["Operation", "Dataset", "Mode", "Rows", "Status", "Duration"]
        frame = pipeline.spark.createDataFrame(rows, schema=columns)
        display_function = globals().get("display")
        if not callable(display_function):
            from IPython import get_ipython
            shell = get_ipython()
            display_function = shell.user_ns.get("display") if shell else None
        if callable(display_function):
            display_function(frame)
        else:
            frame.show(truncate=False)
    except Exception:
        ExecutionTiming.emit("Operation details could not be rendered; the run was finalized.")


@ExecutionTiming.boundary("Finalization")
def finalize_pipeline(pipeline=None, *, failed=False):
    """Finalize execution or reopen persisted Engineering deployment/recovery controls.

    Call once after all Reads, transformations and Writes, including read-only
    runs. Pass the session returned by setup_pipeline, or omit it to use the
    current execution. Set failed=True when a project exception was caught.
    To reopen persisted approval/deployment/recovery controls after notebook setup
    in an independent session, omit the session; FabricOps resolves the current
    notebook through the Pipeline Registry. This does not start or finalize a run,
    export a new candidate, deploy or repair automatically.
    A successful Write or cell never completes the whole pipeline by itself.
    Open sessions require the current initialized notebook configuration and
    runtime identity, whether passed explicitly or selected implicitly. Already
    closed sessions retain their recorded outcome for repeat finalization.

    The notebook summary identifies table and file operations. Files show their
    configured Store, path beneath Files, format and, for Writes, output layout,
    publication status and available output file/byte counts. Filesystem counts
    describe the output, not rows committed by this attempt. Missing historical
    details remain not captured. Rendering uses retained operation records and
    session metadata without reading source or target data again.

    Dry Run returns a session-only summary and persists no target, watermark,
    processing state, profile observation or run metadata. A completed captured
    Dry Run retains complete saved-definition and test claims in Engineering
    Files for independent submission. For a completed captured Dry Run, save a
    saved package for direct Governance selection and display its status plus
    approval refresh, explicit
    deployment and recovery controls below the summary. Repeat finalization on
    the retained session to reopen them; it reuses the package and does not
    repeat the run or deploy automatically. Presentation/export failures are
    reported separately and do not change the finalized outcome. This is not
    Governance approval. Ungoverned and
    Governed executions persist their real operational outcome. Persistent
    finalization records whole-run completion. Interrupted runs remain incomplete
    and are never reported as successful finalization. Each target has one owning
    pipeline; schedules must prevent overlapping writes to the same target.

    The compact operation table shows Operation, Dataset, Mode, Rows, Status
    and Duration; detailed metrics and stage records remain in the returned Run.
    ``execution_timing`` is an in-memory reconciliation of the historical Run
    clock: plan creation through Run completed_at. Setup before that boundary
    and subsequent metadata publication/cleanup are labelled separately.
    Read/Write interval unions and explicit concurrent time prevent double
    counting. Time outside tracked FabricOps operations is uninstrumented;
    it can include user code, Spark execution, Python processing or idle time.
    Repeat finalization retains the first reconciliation and records retry
    durations separately in the session without changing the immutable Run.

    Parameters
    ----------
    pipeline : PipelineSession, optional
        Execution returned by setup_pipeline. Retain it for repeat finalization.
    failed : bool, default=False
        Mark a caught project failure; recorded failures cannot become success.

    Returns
    -------
    dict
        Final execution summary. For persistent modes this is the
        METADATA_PIPELINE_RUN snapshot; Dry Run returns the in-memory equivalent.
        When pipeline Source Drift is enabled, adds a source_drift diagnostic
        summary and separate baseline acceptance status without altering the
        immutable Run record. Failed or unconfirmed baseline acceptance does
        not roll back completed target publications. An unconfirmed outcome
        requires inspection of immutable acceptance history before retrying.
        Each operation retains legacy rows_read/rows_written plus its available
        detailed Read or strategy-specific Write metrics. Missing fields on
        historical records remain valid and display as not captured. Prepared Writes
        additionally retain operations[].lineage: a versioned graph of source columns,
        transformations and explicit coverage gaps. Persistent finalization also
        materializes scalar versioned dependency facts in METADATA_DATA_LINEAGE.
        lineage_projection reports the separate projection outcome; a projection
        failure after Run commit is retryable via finalize_pipeline(pipeline)
        without replaying business Writes. Dry Run retains graphs only in memory.
        When no session is active, returns the resolved pipeline_id and handoff
        (the displayed controls and their state/actions), without a Run record.

    Raises
    ------
    ValueError
        If pipeline is not a setup_pipeline session or audit identity is missing.
    RuntimeError
        If notebook setup is invalid, runtime identity has changed, another task
        owns the execution, or metadata publication fails. Run and Guardrail IDs
        remain stable for supported publication retries. A column-lineage projection
        failure can occur after the immutable Run commits; retrying this function
        with the retained session retries only that projection.

    Examples
    --------
    >>> pipeline = setup_pipeline(pipeline_mode="Ungoverned")
    >>> source = orchestrate_read(store="Bronze", schema="demo", table_name="orders")
    >>> pipeline_result = finalize_pipeline(pipeline)
    >>> handoff = finalize_pipeline()

    """
    if pipeline is None:
        active = _ACTIVE_PIPELINE.get()
        if active is not None and not active.closed:
            pipeline = current_pipeline_session()
    if pipeline is None:
        if failed:
            raise ValueError("failed=True requires an active PipelineSession.")
        from fabricops_kit.config.shared import get_default_fabric_context
        from fabricops_kit.activated_pipeline.shared import resolve_pipeline_identity, display_pipeline_handoff
        runtime = get_default_fabric_context(require_notebook_setup=True)
        pipeline_id, identity = resolve_pipeline_identity(context=runtime)
        if identity["role"] != "source":
            pipeline_id = identity["row"]["pipeline_id"]
        return {"pipeline_id": pipeline_id, "handoff": display_pipeline_handoff(pipeline_id=pipeline_id, context=runtime)}
    if not isinstance(pipeline, PipelineSession):
        raise ValueError("Pass the session returned by setup_pipeline.")
    if not pipeline.owns_current_execution():
        raise RuntimeError("This execution belongs to another task or thread.")
    with pipeline.plan.lock:
        if not pipeline.closed:
            pipeline.validate_current_context()
            pipeline.plan.evidence["boundary_completed"] = not failed
            pipeline.close(failed=failed)
        else:
            # close() already projects a newly finalized Run. Closed sessions
            # retain the explicit projection retry without replaying the Run.
            sync_pipeline_lineage(pipeline.plan, spark_session=pipeline.spark)
        result = pipeline.plan.run_result
        if "lineage_projection" in pipeline.plan.evidence:
            result = {**result, "lineage_projection": dict(pipeline.plan.evidence["lineage_projection"])}
        # Render from the finalized run snapshot; do not re-read metadata or
        # trigger additional source/target actions just to build the report.
        timing = ExecutionTiming.current()
        if timing is not None:
            timing.root.callbacks.append(lambda: _print_pipeline_summary(pipeline, result))
        else:
            _print_pipeline_summary(pipeline, result)
        if (result.get("status") == "dry_run_completed" and
                pipeline.plan.evidence.get("notebook_snapshot") is not None):
            from fabricops_kit.activated_pipeline.shared import display_pipeline_handoff
            try:
                pipeline.plan.evidence["handoff"] = display_pipeline_handoff(
                    pipeline_id=pipeline.pipeline_id, dry_run=pipeline,
                    context=pipeline.plan.runtime_context)
            except Exception as exc:
                ExecutionTiming.emit(f"Submission/deployment controls unavailable: {exc}. Run finalize_pipeline(pipeline) again to retry; the run outcome is unchanged.")
        if pipeline.plan.evidence.get("source_drift_policy", {}).get("source_drift_enabled"):
            acceptance = pipeline.plan.evidence.get("source_snapshot_acceptance", {"status": "not_accepted"})
            drift = {**pipeline.plan.evidence.get("source_drift_decision", {}), "baseline": acceptance}
            ExecutionTiming.emit(f"Source Drift · Decision: {drift.get('status', 'incomplete')} · Baseline: {acceptance['status']}")
            return {**result, "source_drift": drift}
        return result
