"""Public completion boundary for a pipeline execution."""

import json
from fabricops_kit.config.metadata_schemas import migrate_asset_references
from datetime import datetime, timezone

from fabricops_kit.pipeline.shared import (
    ExecutionTiming,
    _SKIPPED_COUNT,
    _SKIPPED_COUNT_LABEL,
    PipelineSession,
    current_pipeline_session,
    _ACTIVE_PIPELINE,
    sync_pipeline_lineage,
    sync_pipeline_catalogue,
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
        elif not is_read and count is not None and metrics.get("input_rows") is not None:
            count_text = f"{metrics['input_rows']:,} input · {count:,} committed"
        elif count is not None:
            count_text = f"{count:,}"
        elif not is_read and metrics.get("input_rows") is not None:
            count_text = f"{metrics['input_rows']:,} processed; committed not captured"
        else:
            count_text = "Not captured"
        report = reports.get(operation.get("operation_key"))
        duration = report["duration_seconds"] if report else _elapsed_seconds(operation.get("started_at"), operation.get("completed_at"))
        mode = str(operation.get("read_mode") if is_read else operation.get("write_mode") or "Not captured")
        if is_read and (operation.get("query_sha256") or (report or {}).get("is_query")):
            mode += " (custom query)"
        if is_read and count is None and metrics.get("measurement_source") == _SKIPPED_COUNT:
            count_text = _SKIPPED_COUNT_LABEL
        status = str(operation.get("status") or "Not captured").replace("_", " ").title()
        publication = operation.get("publication_status") or (report or {}).get("publication_status")
        if not is_read and publication:
            status += " · " + publication.replace("_", " ")
        rows.append(("Read" if is_read else "Write", dataset, mode.replace("_", " ").title(), count_text,
                     status, _format_duration(duration)))
    return rows


def _display_operation_summary(rows):
    """Show finalized Read and Write outcomes without using Spark."""
    if not rows:
        ExecutionTiming.emit("No Read/Write operations were recorded.")
        return
    if ExecutionTiming.notebook_display():
        try:
            from html import escape
            from IPython import display as ip

            columns = ("Operation", "Dataset", "Mode", "Rows", "Status", "Duration")
            cell_style = "padding:5px 8px;border-bottom:1px solid #e2e8f0;text-align:left;vertical-align:top"
            header = "".join(f"<th scope='col' style='{cell_style}'>{label}</th>" for label in columns)
            body = "".join(
                "<tr>" + "".join(f"<td style='{cell_style}'>{escape(str(value))}</td>" for value in row) + "</tr>"
                for row in rows
            )
            ip.display(ip.HTML(
                "<table style='width:100%;border-collapse:collapse;font:13px Segoe UI,Arial,sans-serif'>"
                "<caption style='text-align:left;font-weight:600;padding:6px 0'>Read and Write outcomes</caption>"
                f"<thead><tr>{header}</tr></thead><tbody>{body}</tbody></table>"
            ))
            return
        except Exception:
            pass  # Keep the operation outcomes readable when rich output is unavailable.
    for row in rows:
        ExecutionTiming.emit(" · ".join(map(str, row)))


def _run_costs(timing):
    """Attribute each interval once, including notebook gaps and overlapping operations."""
    if timing.get("clock") != "monotonic":
        return {}
    start = timing["start"]
    end = start + timing.get("end_to_end_duration_seconds", timing["duration_seconds"])
    events = {}
    for index, report in enumerate(timing["activities"]):
        for span in report.get("phases", ()):
            if span.get("start") is None:
                continue
            left, right = max(start, span["start"]), min(end, span["end"])
            if left >= right:
                continue
            key = (index, span["id"])
            events.setdefault(left, []).append((key, span))
            events.setdefault(right, []).append((key, None))
    active, totals = {}, {}
    previous = start
    for instant in sorted({*events, end}):
        if instant > previous:
            parents = {(i, span["parent_id"]) for (i, _), span in active.items()}
            leaves = [span for key, span in active.items() if key not in parents]
            if not leaves:
                label = "Time outside tracked FabricOps operations"
            elif len(leaves) > 1:
                label = "Concurrent work"
            else:
                span = leaves[0]
                label = span["action"] or span["name"]
                if label in {"Read", "READ", "Write", "WRITE"}:
                    label = label.title() + " orchestration"
            totals[label] = totals.get(label, 0.0) + (instant - previous)
        for key, span in events.get(instant, ()):
            if span is None:
                active.pop(key, None)
            else:
                active[key] = span
        previous = instant
    return dict(sorted(totals.items(), key=lambda item: -item[1]))


def _display_run_costs(timing):
    """Surface the largest measured cost while keeping low-level details optional."""
    costs = _run_costs(timing)
    total = sum(costs.values())
    if not total:
        return
    lines = [f"{name} · {_format_duration(value)} · {value / total:.1%}" for name, value in costs.items()]
    heading = "Largest share of pipeline time · " + lines[0]
    if ExecutionTiming.notebook_display():
        try:
            from html import escape
            from IPython import display as ip
            ip.display(ip.HTML("<details><summary>" + escape(heading) + "</summary>"
                "<p>Plan creation through finalization. Concurrent work is counted once.</p><ol>"
                + "".join("<li>" + escape(line) + "</li>" for line in lines) + "</ol></details>"))
            return
        except Exception:
            pass
    ExecutionTiming.emit(heading)
    for line in lines[1:]:
        ExecutionTiming.emit(line)


def _print_pipeline_summary(pipeline, result):
    """Reconcile wall time and display a compact table from existing in-memory facts."""
    operations = result.get("operations") or []
    reads = sum(item.get("pipeline_role") == "source" for item in operations)
    writes = sum(item.get("pipeline_role") == "target" for item in operations)
    timing = result.get("execution_timing") or ExecutionTiming.pipeline_report(pipeline.plan, result)
    mode = str(result.get("execution_mode") or "Unknown").replace("_", " ").title()
    status = str(result.get("status") or "Unknown").replace("_", " ").upper()
    # Display existing Python facts; presentation must never start Spark work.
    for failure in result.get("failures") or []:
        ExecutionTiming.emit(f"Failure: {failure.get('code') or 'unknown'} ({failure.get('exception_type') or 'Unknown'})")
    report = ExecutionTiming.current()
    if report is not None:
        report.root.fields.extend([("Mode", mode), ("Reads", reads), ("Writes", writes),
                                  ("Run ID", result.get("run_id") or pipeline.plan.plan_id),
                                  ("Pipeline ID", result.get("pipeline_id") or pipeline.pipeline_id),
                                  ("Pipeline duration", _format_duration(timing.get("end_to_end_duration_seconds", timing["duration_seconds"])))])
    else:
        ExecutionTiming.emit(f"FabricOps Pipeline Summary · {status} · Total duration: {_format_duration(timing.get('end_to_end_duration_seconds', timing['duration_seconds']))}")
        ExecutionTiming.emit(f"Mode: {mode} | Reads: {reads:,} | Writes: {writes:,}")
        ExecutionTiming.emit(f"Pipeline ID: {result.get('pipeline_id') or pipeline.pipeline_id}")
        ExecutionTiming.emit(f"Run ID: {result.get('run_id') or pipeline.plan.plan_id}")
        ExecutionTiming.emit(f"Pipeline duration: {_format_duration(timing.get('end_to_end_duration_seconds', timing['duration_seconds']))}")
        for label, seconds in timing["breakdown"].items():
            ExecutionTiming.emit(f"{label}: {_format_duration(seconds)}")
    _display_operation_summary(_operation_summary_rows(result, pipeline=pipeline))
    _display_run_costs(timing)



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

    The default operation table appears above finalization timing and shows Operation, Dataset, Mode, Rows, Status
    and Duration. Write rows distinguish input from committed changes. Reads
    identify counts skipped to avoid another scan. Detailed metrics and stage
    records remain in the returned Run.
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
        without replaying business Writes. Table Read observations are batched
        into the Catalogue after Run commit. A Catalogue finalization failure is
        retryable with the retained session and does not replay business Writes.
        Dry Run retains graphs only in memory. ``catalogue_projection`` reports
        the observational batch outcome when present. Structured timing includes
        end_to_end_duration_seconds through final metadata/lineage projection,
        alongside the unchanged immutable Run audit duration.
        When no session is active, returns the resolved pipeline_id and handoff
        (the displayed controls and their state/actions), without a Run record.

    Raises
    ------
    ValueError
        If pipeline is not a setup_pipeline session or audit identity is missing.
    RuntimeError
        If notebook setup is invalid, runtime identity has changed, another task
        owns the execution, or metadata publication fails. Run and Guardrail IDs
        remain stable for supported publication retries. Catalogue or column-lineage
        projection failure can occur after the immutable Run commits; retrying
        with the retained session retries pending projections without business IO.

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
            if not pipeline.plan.evidence.get("sealed"):
                raise RuntimeError(
                    "Run finalization was not confirmed. Inspect METADATA_PIPELINE_RUN "
                    f"for Run ID {pipeline.plan.plan_id} before recovery; do not repeat completed Writes."
                )
            # close() already projects a newly finalized Run. Closed sessions
            # retain the explicit projection retry without replaying the Run.
            sync_pipeline_catalogue(pipeline.plan, spark_session=pipeline.spark)
            sync_pipeline_lineage(pipeline.plan, spark_session=pipeline.spark)
            import time
            pipeline.plan.evidence.setdefault("_timing_finalized", time.perf_counter())
        result = pipeline.plan.run_result
        if "lineage_projection" in pipeline.plan.evidence:
            result = {**result, "lineage_projection": dict(pipeline.plan.evidence["lineage_projection"])}
        if "catalogue_projection" in pipeline.plan.evidence:
            result = {**result, "catalogue_projection": dict(pipeline.plan.evidence["catalogue_projection"])}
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
