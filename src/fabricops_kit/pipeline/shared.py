"""Shared pipeline implementation helpers."""

from __future__ import annotations

from fabricops_kit.config.metadata_schemas import migrate_asset_references, has_retained_asset_workspaces, operation_physical_binding, RETIRED_METADATA_COLUMNS

from fabricops_kit.io.shared import (
    committed_run_frame, replace_confirmed_run_file, retry_delta_metadata, validate_metadata_merge, write_metadata_frame,
)

import hashlib
import json
import ast
import re
import time
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import reduce
from threading import RLock
from dataclasses import dataclass, field as dataclass_field
from uuid import uuid4
from typing import Any, Mapping

from contextvars import ContextVar
from functools import wraps


_EXECUTION_TIMING = ContextVar("fabricops_execution_timing", default=None)
_PIPELINE_OPERATION = ContextVar("fabricops_pipeline_operation", default=None)


_SKIPPED_COUNT = "skipped_to_avoid_extra_scan"
_SKIPPED_COUNT_LABEL = "Skipped to avoid an extra scan"


class ExecutionTiming:
    """Measure notebook phases and capture optional versioned operation summaries."""

    def __init__(self, name, *, parent=None, action=None):
        """Open one monotonic interval and retain a precise audit timestamp."""
        self.name, self.parent, self.action = name, parent, name if action is True else action
        self.started = time.perf_counter()
        self.started_at = datetime.now(UTC).isoformat()
        self.ended = self.completed_at = None
        self.status = "running"
        self.children = []
        self.fields = []
        self.detail_fields = []
        self.callbacks = []
        self.operation_key = None
        self.counts = {}
        self.workload = {}
        if parent is not None:
            parent.children.append(self)

    def __enter__(self):
        """Bind nested measurements to this Python execution context."""
        self.token = _EXECUTION_TIMING.set(self)
        if self.action:
            self.root.progress(self.action)
        return self

    def progress(self, label, *, finished=False):
        """Replace a single notebook message at stage boundaries without polling."""
        if not getattr(self, "_show_progress", False):
            return
        try:
            from html import escape
            from IPython import display as ip
            elapsed = ExecutionTiming.format((self.ended if finished else time.perf_counter()) - self.started)
            detail = f"{self.name} · {self._dataset} · {label} · {elapsed} elapsed"
            message = ip.HTML(f"<div role='status'>{escape(detail)}</div>")
            handle = getattr(self, "_progress_handle", None)
            if handle is None:
                self._progress_handle = ip.display(message, display_id=True)
                self._show_progress = self._progress_handle is not None
            else:
                handle.update(message)
        except Exception:
            self._show_progress = False

    def __exit__(self, exc_type, exc, traceback):
        """Close failures as well as successful or explicitly skipped phases."""
        self.ended = time.perf_counter()
        self.completed_at = datetime.now(UTC).isoformat()
        if exc_type is not None:
            self.status = "failed"
        elif self.status == "running":
            self.status = "completed"
        _EXECUTION_TIMING.reset(self.token)
        return False

    @staticmethod
    def current():
        """Return the current in-memory phase, if reporting is active."""
        return _EXECUTION_TIMING.get()

    @property
    def root(self):
        """Return the current operation or lifecycle boundary."""
        node = self
        while node.parent is not None:
            node = node.parent
        return node

    @staticmethod
    def emit(*args, **kwargs):
        """Keep notebook stdout failures outside execution and publication outcomes."""
        try:
            print(*args, **kwargs)
        except Exception:
            pass

    @staticmethod
    def notebook_display():
        """Detect rich notebook output without starting Spark work."""
        try:
            from IPython import get_ipython
            shell = get_ipython()
            return shell is not None and getattr(shell, "kernel", None) is not None
        except Exception:
            return False

    @staticmethod
    def partition(start, end, intervals):
        """Partition interval unions; concurrent labels get an explicit shared bucket."""
        clipped = [(max(start, a), min(end, b), label) for a, b, label in intervals
                   if a is not None and b is not None and min(end, b) > max(start, a)]
        points = sorted({start, end, *(v for a, b, _label in clipped for v in (a, b))})
        totals = {}
        for a, b in zip(points, points[1:]):
            labels = {label for left, right, label in clipped if left < b and right > a}
            label = next(iter(labels)) if len(labels) == 1 else "Concurrent operations" if labels else "Time outside tracked FabricOps operations"
            totals[label] = totals.get(label, 0.0) + b - a
        return totals

    @staticmethod
    def format(seconds):
        """Format elapsed time for people; snapshots retain precise seconds."""
        if seconds is None:
            return "Not captured"
        if seconds < 1:
            return "Under 1s"
        ticks = int(seconds + 0.5)
        hours, ticks = divmod(ticks, 3600)
        minutes, seconds = divmod(ticks, 60)
        return " ".join(value for value in (
            f"{hours}h" if hours else "", f"{minutes}m" if minutes else "",
            f"{seconds}s" if seconds or not (hours or minutes) else "") if value)

    @staticmethod
    def display_durations(values):
        """Format precise buckets; rounded labels are not an accounting ledger."""
        return [ExecutionTiming.format(value) for value in values]

    def snapshot(self):
        """Retain inclusive spans and a mutually exclusive accounting of their union."""
        end = self.ended if self.ended is not None else time.perf_counter()
        spans = []

        def visit(node, parent_id=None, depth=0):
            index = len(spans)
            spans.append({"id": index, "parent_id": parent_id, "name": node.name, "depth": depth,
                          "status": node.status, "action": node.action, "started_at": node.started_at, "completed_at": node.completed_at,
                          "start": node.started, "end": min(node.ended if node.ended is not None else end, end),
                          "duration_seconds": max(0.0, (node.ended if node.ended is not None else end) - node.started),
                          "exclusive_seconds": 0.0, "call_count": 1, "counts": dict(node.counts),
                          "workload": dict(node.workload)})
            for child in node.children:
                visit(child, index, depth + 1)
        visit(self)
        points = sorted({self.started, end, *(v for span in spans for v in (max(self.started, span["start"]), min(end, span["end"])))})
        concurrent = 0.0
        for left, right in zip(points, points[1:]):
            active = [span for span in spans if span["start"] < right and span["end"] > left]
            if active:
                parents = {span["parent_id"] for span in active}
                leaves = [span for span in active if span["id"] not in parents]
                if len(leaves) == 1:
                    leaves[0]["exclusive_seconds"] += right - left
                else:
                    concurrent += right - left
        if concurrent:
            spans.append({"id": len(spans), "parent_id": 0, "name": "Concurrent phases", "depth": 1,
                          "status": "completed", "started_at": None, "completed_at": None,
                          "start": None, "end": None, "aggregate": True, "action": "Concurrent actions",
                          "duration_seconds": concurrent, "exclusive_seconds": concurrent})
        return {"name": self.name, "status": self.status, "start": self.started, "end": end,
                "started_at": self.started_at, "completed_at": self.completed_at,
                "duration_seconds": max(0.0, end - self.started), "phases": spans,
                "operation_key": self.operation_key,
                "invocation_counts": {name: sum(span["name"] == name for span in spans if not span.get("aggregate"))
                                      for name in {span["name"] for span in spans}}}

    def persisted_operation(self, start):
        """Bound actual monotonic phase intervals to the accepted operation.

        Excludes the final Run persistence and notebook rendering, which cannot
        be included in the metadata write measuring itself. Inclusive parent
        spans and exclusive child allocations are retained separately.
        """
        snapshot = self.snapshot()
        if sum(span.get("start") is not None for span in snapshot["phases"]) > 256:
            # Do not reassign omitted children to a parent's exclusive time.
            # Keep the measured operation total; omit the optional breakdown.
            return None
        end = snapshot["end"]
        phases = []
        for span in snapshot["phases"]:
            if span.get("start") is None:
                continue
            a, b = max(start, span["start"]), min(end, span["end"])
            if b < a:
                a = b = min(end, max(start, b))
            phases.append({"id": span["id"], "parent_id": span["parent_id"], "name": span["name"],
                "status": span["status"], "start_seconds": a-start, "end_seconds": b-start,
                "inclusive_seconds": b-a, "exclusive_seconds": 0.0})
        points = sorted({0.0, end-start, *(v for phase in phases for v in (phase["start_seconds"], phase["end_seconds"]))})
        for a, b in zip(points, points[1:]):
            active = [p for p in phases if p["start_seconds"] < b and p["end_seconds"] > a]
            parents = {p["parent_id"] for p in active}
            leaves = [p for p in active if p["id"] not in parents]
            if len(leaves) == 1:
                leaves[0]["exclusive_seconds"] += b-a
        for phase in phases:
            # The active exit-metadata span ends at this persisted boundary.
            if phase["status"] == "running":
                phase["status"] = "failed" if self.status == "failed" else "boundary_captured"
            phase["exclusive_seconds"] = min(phase["exclusive_seconds"], phase["inclusive_seconds"])
        return {"version": 1, "boundary": "accepted_operation_to_pre_persistence", "duration_seconds": end-start,
                "coverage": "complete", "phases": phases}

    @staticmethod
    def status_for(value):
        """Retain actual outcomes instead of treating a non-raising helper as success."""
        if not isinstance(value, dict):
            return "completed"
        if value.get("can_continue") is False:
            return "blocked"
        status = str(value.get("status") or "completed").lower()
        if status in {"skip", "skipped"}:
            reason = value.get("reason")
            if reason == "disabled":
                return "disabled"
            if reason in {"not_due", "already_completed", "interval_not_elapsed", "Not due for this operation"}:
                return "not_due"
        return {"passed": "completed", "succeeded": "completed", "success": "completed",
                "not_applicable": "skipped", "skip": "skipped", "not_due": "not_due"}.get(status, status)

    @staticmethod
    def activity(name, *, action=None):
        """Track a helper; declare an action label only for a user-facing job boundary."""
        def decorate(function):
            @wraps(function)
            def measured(*args, **kwargs):
                parent = _EXECUTION_TIMING.get()
                if parent is None:
                    return function(*args, **kwargs)
                with ExecutionTiming(kwargs.get("stage", name) if name == "Stage" else name, parent=parent) as phase:
                    if name == "Profile calculation":
                        activities = set(kwargs.get("activities") or [])
                        phase.name = ({"standard": "Standard profiling", "grain": "Grain discovery", "frequency": "Frequency profiling"}[next(iter(activities))]
                                      if len(activities) == 1 else "Shared profiling calculations")
                    phase.action = (phase.name if action is True else action)
                    if name == "Stage" and phase.name != "Profile":
                        phase.action = phase.name
                    if phase.action:
                        phase.root.progress(phase.action)
                    context = kwargs.get("context") or {}
                    plan = context.get("execution_plan") or (args[0] if args and isinstance(
                        getattr(args[0], "__dict__", {}).get("evidence"), dict) else getattr(parent.root, "plan", None))
                    drift_before = getattr(plan, "evidence", {}).get("source_drift_decision")
                    lineage_before = getattr(plan, "evidence", {}).get("lineage_projection")
                    cached = set(map(id, (getattr(plan, "evidence", {}).get("_sensitivity_assessments") or {}).values()))
                    announce = name == "AI sensitivity assessment" and getattr(parent.root, "verbose", False) and (getattr(plan, "evidence", {}).get("profiling_configuration") or {}).get("sensitivity_assessment_enabled", False)
                    if announce:
                        ExecutionTiming.emit(f"{name} ... running")
                    result = function(*args, **kwargs)
                    try:
                        if phase.status == "running":
                            phase.status = ExecutionTiming.status_for(result[1] if name == "Stage" else result)
                        if name == "Data sample capture":
                            phase.status = {"captured": "completed", "failed": "failed"}.get(result.get("capture_status"),
                                "omitted" if phase.counts.get("spark_collect_invocations") else "skipped")
                            phase.counts.update(sample_rows=result.get("sample_count", 0),
                                                candidate_rows=result.get("candidate_count", 0))
                            phase.workload = {"rows": result.get("sample_count"), "row_label": "sample rows"}
                        if name == "Run serialization":
                            # The returned status describes the Run lifecycle, not serialization.
                            phase.status = "completed"
                        if name == "Retained profile lookup":
                            phase.status = "reused" if result is not None or phase.status == "reused" else "unavailable"
                        if "metadata" in name.lower() or name == "Source Drift baseline acceptance":
                            phase.status = "disabled" if plan is not None and not getattr(plan, "permits_persistence", True) else "completed"
                        if name == "Lineage metadata" and phase.status != "disabled":
                            lineage_after = getattr(plan, "evidence", {}).get("lineage_projection")
                            phase.status = "skipped" if lineage_after is None else "reused" if lineage_after is lineage_before else "completed"
                        if name == "Source Drift" and drift_before is not None and result is drift_before:
                            phase.status = "reused" if result.get("can_continue") is not False else "blocked"
                        if name == "Stage" and kwargs.get("stage") == "Profile":
                            ExecutionTiming.profiling_states(result[0])
                            activities = result[0].get("activities", {}) if isinstance(result[0], dict) else {}
                            if isinstance(activities, dict) and activities and all(row.get("status") == "skipped" for row in activities.values()):
                                phase.status = "disabled" if all(row.get("reason") == "disabled" for row in activities.values()) else "not_due"
                        if name == "AI sensitivity assessment":
                            assessment = args[0].get("sensitivity_assessment") if args and isinstance(args[0], dict) else None
                            if assessment is None:
                                enabled = (getattr(plan, "evidence", {}).get("profiling_configuration") or {}).get("sensitivity_assessment_enabled", False)
                                phase.status = "skipped" if enabled else "disabled"
                            elif id(assessment) in cached:
                                phase.status = "reused"
                            else:
                                phase.status = "completed" if assessment.get("assessment_status") == "completed" and assessment.get("ai_status") == "completed" else "incomplete"
                    except Exception:
                        phase.status = "unavailable"
                    if announce:
                        ExecutionTiming.emit(f"{name} ... {phase.status.replace('_', ' ').title()}")
                    return result
            return measured
        return decorate

    @staticmethod
    def boundary(name):
        """Include preparation, rendering and operation-exit metadata in one measured call."""
        def decorate(function):
            @wraps(function)
            def measured(*args, **kwargs):
                session = _ACTIVE_PIPELINE.get()
                if name == "Finalization" and args and hasattr(args[0], "plan"):
                    session = args[0]
                if name == "Finalization":
                    session = kwargs.get("pipeline", session)
                result = None
                phase = ExecutionTiming(name)
                phase.plan = getattr(session, "plan", None)
                phase.verbose = kwargs.get("verbose", False)
                if name in {"READ", "WRITE"} and ExecutionTiming.notebook_display():
                    phase._dataset = kwargs.get("relative_path") or kwargs.get("table_name") or "Dataset"
                    phase._show_progress = True
                    phase.progress("Starting")
                    # One rich result replaces routine console progress. Warnings,
                    # exceptions and the statistical-profile table remain visible.
                    kwargs = {**kwargs, "verbose": False}
                    phase.verbose = False
                try:
                    with phase:
                        if name in {"READ", "WRITE"} and phase.verbose:
                            dataset = kwargs.get("relative_path") or kwargs.get("table_name") or "Dataset"
                            mode = PIPELINE_MODE_NAMES.get(getattr(phase.plan, "execution_mode", None), "")
                            ExecutionTiming.emit(f"FabricOps {name} · {dataset}" + (f" · {mode}" if mode else ""))
                        result = function(*args, **kwargs)
                        if name in {"READ", "WRITE"} and isinstance(result, dict):
                            metrics = result.get("read_metrics" if name == "READ" else "write_metrics") or {}
                            committed = metrics.get("rows_committed")
                            rows = metrics.get("rows_read") if name == "READ" else committed if committed is not None else metrics.get("input_rows")
                            workload = {"rows": rows,
                                "input_rows": metrics.get("input_rows") if name == "WRITE" else None,
                                "columns": metrics.get("columns" if name == "READ" else "input_columns"),
                                "row_label": "rows read" if name == "READ" else "rows committed" if committed is not None else "input rows",
                                "column_label": "columns" if name == "READ" else "input columns"}
                            for child in phase.children:
                                if child.action in {name.title(), "Processing"}:
                                    child.workload = workload
                                    break
                        if name == "Finalization" and isinstance(result, dict):
                            phase.status = ExecutionTiming.status_for(result)
                        if name in {"READ", "WRITE"} and isinstance(result, dict) and isinstance(result.get("profile_result"), dict) and not any(child.name == "Profile" for child in phase.children):
                            point = ExecutionTiming("Profiling", parent=phase)
                            point.ended, point.completed_at = point.started, point.started_at
                            point.status = ExecutionTiming.status_for(result["profile_result"])
                        if name in {"READ", "WRITE"} and isinstance(result, dict) and (result.get("validation_passed") is False or any(s.get("status") in {"failed", "blocked"} for s in (result.get("orchestration_stages") or []) if isinstance(s, dict))):
                            phase.status = "blocked"
                        elif name in {"READ", "WRITE"} and isinstance(result, dict) and result.get("status") not in {"failed", "blocked"}:
                            _display_operation_dataframe(phase, result.get("dataframe"))
                    return result
                finally:
                    if name == "Setup" and hasattr(result, "plan"):
                        session = result
                    try:
                        phase.progress(phase.status.title(), finished=True)
                        snapshot = phase.snapshot()
                        if name in {"READ", "WRITE"} and isinstance(result, dict):
                            phase.add_operation_details(result, kwargs, snapshot)
                        if name == "READ" and isinstance(result, dict) and (result.get("is_query") or kwargs.get("query") is not None):
                            snapshot["is_query"] = True
                            phase.fields.append(("Custom SQL", "query result only" if
                                (result.get("profile_result") or {}).get("profile_subject") == "query_result"
                                else "automatic table profiling skipped"))
                        if session is not None and hasattr(session, "plan"):
                            session.plan.evidence.setdefault("_execution_reports", []).append(snapshot)
                            if name == "Finalization" and isinstance(result, dict) and "operations" in result:
                                result["execution_timing"] = session.plan.evidence.setdefault(
                                    "_pipeline_execution_timing", ExecutionTiming.pipeline_report(session.plan, result))
                        if name in {"READ", "WRITE"}:
                            if session is not None and hasattr(session, "plan") and not any(label == "Mode" for label, _ in phase.fields):
                                phase.fields.insert(0, ("Mode", PIPELINE_MODE_NAMES[session.plan.execution_mode]))
                            if isinstance(result, dict):
                                result["execution_timing"] = snapshot
                                result["total_duration_seconds"] = snapshot["duration_seconds"]
                            ExecutionTiming.render_operation(phase, snapshot, verbose=kwargs.get("verbose", False))
                        rendering_started = time.perf_counter()
                        token = _EXECUTION_TIMING.set(phase)
                        try:
                            for callback in phase.callbacks:
                                callback()
                        finally:
                            _EXECUTION_TIMING.reset(token)
                        if name in {"Setup", "Finalization"}:
                            ExecutionTiming.render_operation(phase, snapshot, verbose=False)
                        snapshot["reporting_duration_seconds"] = max(0.0, time.perf_counter() - rendering_started)
                    except Exception:
                        pass  # Reporting never invalidates physical IO or changes its exception.
            return measured
        return decorate

    def add_operation_details(self, result, options, snapshot):
        """Project only recorded scalar facts. Keep DataFrames and raw SQL out of the display."""
        read = self.name == "READ"
        metrics = result.get("read_metrics" if read else "write_metrics") or {}
        if read and metrics.get("measurement_source") == _SKIPPED_COUNT:
            self.fields.append(("Row count", _SKIPPED_COUNT_LABEL))
        if read:
            scope = result.get("scope") or {}
            for key, label in (("column", "Watermark"), ("after", "After"), ("through", "Through")):
                if scope.get(key) is not None:
                    self.detail_fields.append((label, scope[key]))
        else:
            strategy = result.get("strategy") or options.get("write_mode")
            if strategy and not any(key == "Strategy" for key, _ in self.fields):
                self.fields.append(("Strategy", strategy.replace("_", " ").title()))
            if options.get("partition_by"):
                keys = options["partition_by"]
                self.fields.append(("Partition by", keys if isinstance(keys, str) else ", ".join(keys)))
            if result.get("publication_status"):
                snapshot["publication_status"] = result["publication_status"]
                if not any(key == "Load status" for key, _ in self.fields):
                    self.fields.append(("Load status", result["publication_status"].replace("_", " ")))
        for key, label in (("measurement_source", "Count source"), ("total_target_rows", "Total target rows"),
                           ("read_bytes", "Selected file bytes"), ("write_bytes", "Write bytes"),
                           ("output_bytes", "Output bytes"), ("file_count", "Files")):
            value = metrics.get(key)
            if value is not None and value != _SKIPPED_COUNT:
                self.detail_fields.append((label, value.replace("_", " ") if isinstance(value, str) else value))
        profile = result.get("profile_result") or {}
        activities = profile.get("activities")
        standard = activities.get("standard", profile) if isinstance(activities, dict) else profile
        status = standard.get("reason") or standard.get("status")
        if status:
            self.fields.append(("Standard profiling", str(status).replace("_", " ")))
        if isinstance(activities, dict):
            for key, label in (("grain", "Grain discovery"), ("frequency", "Frequency profiling")):
                activity = activities.get(key) or {}
                outcome = activity.get("reason") or activity.get("status")
                if outcome:
                    self.detail_fields.append((label, outcome.replace("_", " ")))
        for key, label in (("freshness_result", "Freshness"), ("schema_result", "Schema"),
                           ("dq_result", "Data Quality"), ("sensitive_result", "Sensitive Data")):
            status = (result.get(key) or {}).get("status")
            if status:
                self.detail_fields.append((label, str(status).replace("_", " ")))

    @staticmethod
    def render_operation(phase, snapshot, *, verbose):
        """Display recorded operation facts and high-level stages without evaluating the input."""
        from html import escape

        inactive = {"reused", "not_due", "disabled", "skipped", "unavailable", "not_applicable"}
        def state(value):
            return "Skipped" if value in inactive else value.replace("_", " ").title()

        groups, grouped_phases, first_seen, workloads = {}, {}, {}, {}
        by_id = {row["id"]: row for row in snapshot["phases"]}
        for row in snapshot["phases"]:
            node, group = row, None
            while node is not None and group is None:
                group = node.get("action")
                node = by_id.get(node["parent_id"])
            group = group or "Preparation and reporting"
            groups[group] = groups.get(group, 0.0) + row["exclusive_seconds"]
            grouped_phases.setdefault(group, []).append(row)
            if row.get("workload"):
                work = workloads.setdefault(group, {})
                for key, value in row["workload"].items():
                    if value is not None and work.get(key) is None:
                        work[key] = value
            if row["start"] is not None and row["parent_id"] is not None:
                first_seen[group] = min(first_seen.get(group, float("inf")), row["start"])
        groups = dict(sorted(groups.items(), key=lambda item: first_seen.get(item[0], float("inf"))))
        snapshot["exclusive_groups"] = groups
        snapshot["action_workloads"] = workloads
        labels = {label for label, _value in phase.fields}
        fields = [*phase.fields, *[(label, value) for label, value in phase.detail_fields if label not in labels]]
        total = snapshot["duration_seconds"]
        display_name = "Pipeline" if phase.name == "Finalization" else phase.name
        duration_label = "Finalization elapsed" if phase.name == "Finalization" else "Total duration"
        title = f"FabricOps {display_name} Summary · {state(snapshot['status']).upper() if phase.name == 'Finalization' else state(snapshot['status'])} · {duration_label}: {ExecutionTiming.format(total)}"
        summary = " · ".join(f"{key}: {_summary_value(value)}" for key, value in fields
                             if key.lower() in {"mode", "source", "target", "dataset", "table", "execution mode", "pipeline duration", "run id", "pipeline id", "custom sql", "row count",
                                                "read mode", "strategy", "load status", "partition by", "standard profiling", "dataframe schema", "dataframe preview"})
        details_fields = [f"{key}: {_summary_value(value)}" for key, value in fields]
        extra_fields = [line for line in details_fields if line not in summary]
        if ("Row count", _SKIPPED_COUNT_LABEL) in fields:
            extra_fields = [line for line in extra_fields if line != "Rows read: Not captured"]
        notices = [row["name"] + ": " + state(row["status"]) for row in snapshot["phases"]
                   if row["status"] in {"failed", "blocked", "incomplete", "warning", "warn"}]
        summary += (" · " + "; ".join(notices)) if notices else ""
        display_groups = {}
        for name, seconds in groups.items():
            if not any(row["status"] not in inactive for row in grouped_phases[name]):
                continue
            display_groups[name] = seconds
        def work_label(name):
            work = workloads.get(name, {})
            parts = [f"{work[key]:,} {work.get(key[:-1] + '_label', key)}" for key in ("rows", "columns")
                     if isinstance(work.get(key), int) and not isinstance(work[key], bool) and work[key] >= 0]
            if (isinstance(work.get("input_rows"), int) and not isinstance(work["input_rows"], bool)
                    and work["input_rows"] >= 0 and work.get("row_label") != "input rows"):
                parts.insert(0, f"{work['input_rows']:,} input rows")
            scope = {"bounded_selection": "bounded selection", "full_table": "full table",
                     "supplied_dataframe": "input data", "file_selection": "file selection"}.get(work.get("scope"))
            if scope:
                parts.append(scope)
            return " · ".join(parts)
        group_lines = [f"{name}: " + (work_label(name) + " · " if work_label(name) else "")
                       + ExecutionTiming.format(seconds) for name, seconds in display_groups.items()]
        has_work = any(work_label(name) for name in display_groups)
        try:
            from IPython import display as ip
            if ExecutionTiming.notebook_display():
                cell_style = "padding:5px 8px;border-bottom:1px solid #e2e8f0;text-align:left;vertical-align:top"
                number_style = cell_style + ";text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums"
                table_style = "width:100%;border-collapse:collapse;font-size:13px;line-height:1.4"
                group_rows = []
                for name, seconds in display_groups.items():
                    duration = ExecutionTiming.format(seconds)
                    group_rows.append(
                        f"<tr><th scope='row' style='{cell_style}'>{escape(name)}"
                        + "</th>" + (f"<td style='{cell_style}'>{escape(work_label(name))}</td>" if has_work else "")
                        + f"<td style='{number_style}'>{escape(duration)}</td></tr>")
                ip.display(ip.HTML(
                    "<section aria-label='Execution timing' style='font-family:Segoe UI,Arial,sans-serif;"
                    "color:#0f172a;background:#fff;border:1px solid #cbd5e1;border-radius:6px;"
                    "padding:12px;overflow-wrap:anywhere'>"
                    + "<strong>" + escape(display_name) + " · " + escape(state(snapshot["status"])) + "</strong>"
                    + "<div style='font-size:24px;font-weight:600;margin:4px 0'>"
                    + escape(ExecutionTiming.format(total)) + " <small style='font-size:12px;font-weight:400'>"
                    + escape(duration_label) + "</small></div>"
                    + ("<p style='margin:6px 0'>" + escape(summary) + "</p>" if summary else "")
                    + f"<table aria-label='Exclusive duration by stage' style='{table_style}'>"
                    + "<thead><tr>" + "".join(f"<th scope='col' style='{number_style if label == 'Duration' else cell_style}'>{label}</th>"
                                                          for label in (("Stage", "Work done", "Duration") if has_work else ("Stage", "Duration")))
                    + "</tr></thead><tbody>" + "".join(group_rows) + "</tbody></table>"
                    + ("<details><summary>Operation details</summary><p>" + escape(" · ".join(extra_fields))
                       + "</p></details>" if extra_fields and phase.name in {"READ", "WRITE"} else "")
                    + "</section>"))
                return
        except Exception:
            pass
        ExecutionTiming.emit(title)
        ExecutionTiming.emit(summary)
        if extra_fields:
            ExecutionTiming.emit(" · ".join(extra_fields))
        ExecutionTiming.emit("Execution breakdown (exclusive groups)")
        ExecutionTiming.emit(" · ".join(group_lines))

    @staticmethod
    def pipeline_report(plan, result):
        """Reconcile the historical Run clock using interval unions, never summed calls."""
        def instant(value):
            if value is None:
                return None
            try:
                value = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
                return (value if value.tzinfo is not None else value.replace(tzinfo=UTC)).timestamp()
            except (ValueError, TypeError, OverflowError):
                return None

        evidence = plan.evidence
        start, end = evidence.get("_timing_started"), evidence.get("_timing_completed")
        intervals = []
        reports = evidence.get("_execution_reports", [])
        clock = "monotonic"
        if start is None or end is None:
            start, end = instant(result.get("started_at")), instant(result.get("completed_at"))
            clock = "stored_audit_timestamps"
            for operation in result.get("operations") or []:
                left, right = instant(operation.get("started_at")), instant(operation.get("completed_at"))
                if left is not None and right is not None:
                    intervals.append((left, right, "Read operations" if operation.get("pipeline_role") == "source" else "Write operations"))
        else:
            labels = {"READ": "Read operations", "WRITE": "Write operations", "Setup": "Setup within Run clock", "Finalization": "Finalization within Run clock"}
            intervals = [(r["start"], r["end"], labels[r["name"]]) for r in reports if r["name"] in labels]
        if start is None or end is None:
            return {"clock": clock, "duration_seconds": None, "breakdown": {}, "boundary": "Run started_at to completed_at"}
        end = max(start, end)
        breakdown = ExecutionTiming.partition(start, end, intervals)
        for label in ("Read operations", "Write operations", "Time outside tracked FabricOps operations"):
            breakdown.setdefault(label, 0.0)
        return {"clock": clock, "start": start, "end": end, "duration_seconds": end - start,
                **({"end_to_end_duration_seconds": max(0.0, evidence["_timing_finalized"] - start)}
                   if clock == "monotonic" and "_timing_finalized" in evidence else {}),
                "breakdown": breakdown, "activities": list(reports), "boundary": "Plan creation to Run completed_at; subsequent publication and cleanup excluded"}

    @staticmethod
    def profiling_states(result):
        """Expose scheduling outcomes with zero scan time for activities that did not run."""
        parent = _EXECUTION_TIMING.get()
        if parent is None or not isinstance(result, dict):
            return
        activities = result.get("activities")
        if not isinstance(activities, dict):
            settings = getattr(getattr(parent.root, "plan", None), "evidence", {}).get("profiling_configuration") or {}
            enabled = {"standard": settings.get("profiling_mode", "full") == "full",
                       "grain": settings.get("grain_discovery_enabled", False), "frequency": settings.get("frequency_enabled", False)}
            activities = {key: {"status": "passed" if key in (activities or []) else "skipped",
                                "reason": "not_due" if enabled[key] else "disabled"} for key in enabled}
        for name, outcome in activities.items():
            status = ExecutionTiming.status_for(outcome)
            if status == "skipped":
                reason = outcome.get("reason", "")
                status = "disabled" if reason == "disabled" else "not_due" if reason in {"not_due", "already_completed", "interval_not_elapsed", "Not due for this operation"} else "skipped"
            if status != "completed":
                point = ExecutionTiming({"standard": "Standard profiling", "grain": "Grain discovery", "frequency": "Frequency profiling"}[name], parent=parent)
                point.ended = point.started
                point.completed_at = point.started_at
                point.status = status


PIPELINE_MODE_NAMES = {
    "dry_run": "Dry Run",
    "ungoverned": "Ungoverned",
    "governed": "Governed",
}

@dataclass(frozen=True)
class PipelineExecutionPlan:
    """Immutable run authority with an isolated in-memory diagnostic journal."""

    execution_mode: str
    workspace_id: str
    notebook_id: str
    plan_id: str
    participants_json: str
    selections_json: str
    contracts_json: str
    runtime_context: Any = dataclass_field(repr=False, compare=False)
    pipeline_id: str = ""
    pipeline_version: int | None = None
    promotion_id: str = ""
    governed_notebook_id: str = ""
    activated_operations_json: str = "[]"
    lock: Any = dataclass_field(default_factory=RLock, repr=False, compare=False)
    evidence: dict = dataclass_field(default_factory=dict, repr=False, compare=False)
    results: list = dataclass_field(default_factory=list, repr=False, compare=False)
    simulations: list = dataclass_field(default_factory=list, repr=False, compare=False)
    lineage: dict = dataclass_field(default_factory=dict, repr=False, compare=False)
    # JVM file handles stay outside the journal and never transfer to copied plans.
    _run_files: dict = dataclass_field(default_factory=dict, init=False, repr=False, compare=False)

    def __post_init__(self):
        """Reject unsupported execution authority at construction."""
        if not self.evidence:
            operations = {f"{role}:{identity.get('logical_id') or identity['store'] + '/' + identity['table_name']}":
                          {"status": "not_started", "stages": []}
                          for identity in json.loads(self.participants_json).values() for role in identity["roles"]}
            self.evidence.update(started_at=datetime.now(UTC), operations=operations, failures=[], sealed=False, persistence_failed=False)
        self.evidence.setdefault("_timing_started", time.perf_counter())
        if self.execution_mode not in PIPELINE_MODE_NAMES:
            raise ValueError("Execution mode must be dry_run, ungoverned or governed.")

    @property
    def permits_persistence(self):
        """Whether this run permits durable mutations."""
        return self.execution_mode in {"ungoverned", "governed"}

    @property
    def run_result(self):
        """Return the persisted whole-run outcome after the execution boundary exits."""
        if not self.evidence.get("sealed"):
            raise RuntimeError("The whole-run boundary has not completed.")
        return dict(self.evidence["final_result"])

    def __enter__(self):
        """Open the explicit whole-run boundary, including project transformations."""
        with self.lock:
            if self.evidence.get("sealed") or self.evidence.get("boundary_open"):
                raise RuntimeError("Run boundary is already open or closed; create a new plan.")
            if self.evidence.get("failures") or any(
                operation["status"] != "not_started" for operation in self.evidence["operations"].values()
            ):
                raise RuntimeError("Open the whole-run boundary before executing any operation; create a new plan.")
            self.evidence["boundary_open"] = True
        return self

    def __exit__(self, exc_type, exc, traceback):
        """Automatically record completion only when the entire boundary exits."""
        self.evidence["boundary_completed"] = exc_type is None
        finalize_pipeline_run(self, failed=exc_type is not None,
                              spark_session=self.runtime_context.get("_pipeline_spark"))
        return False


def persistence_permitted(context):
    """Apply the single execution-level policy at a durable mutation boundary."""
    plan = (context or {}).get("execution_plan")
    if getattr(plan, "execution_mode", None) in {"governed"}:
        from fabricops_kit.activated_pipeline.shared import verify_governed_plan
        verify_governed_plan(plan)
    return plan is None or plan.permits_persistence


def source_observation_run_id(context):
    """Reuse the pipeline attempt identity without replacing Fabric activity audit."""
    return getattr((context or {}).get("execution_plan"), "plan_id", None)


def execution_result(context, table_id, *, stages=()):
    """Describe execution authority and publication limits without Spark actions."""
    plan = context["execution_plan"]
    contract = context["_pipeline_contracts"].get(table_id)
    return {
        "execution_mode": plan.execution_mode, "execution_plan_id": plan.plan_id,
        "execution_workspace_id": plan.workspace_id,
        "guardrail_outcomes": [dict(row) for row in plan.results if row.get("table_id") == table_id],
        "simulation_outcomes": list(plan.simulations),
        "selected_contract": ({"contract_id": contract["contract_id"],
                               "contract_version": contract["contract_version"]} if contract else None),
        "applicable_guardrails": sorted(pipeline_guardrail_types(context, table_id)),
        "persistence_status": "completed" if plan.permits_persistence else "disabled",
        "persistence_policy": "allow_commits" if plan.permits_persistence else "read_only",
        "publication_status": "not_requested" if plan.permits_persistence else "not_published",
        "checks_not_exercised": [] if plan.permits_persistence else [
            "Fabric publication permissions", "target transaction and concurrency behavior",
            "cross-store metadata finalization"] + [
                f"{stage['stage']}: {stage.get('reason', 'not fully evaluated')}" for stage in stages
                if stage.get("evaluation_status") == "not_fully_evaluated"],
    }


def _orchestration_status(result: Any) -> str:
    """Normalize a capability result into an orchestration stage status."""
    if isinstance(result, (list, tuple)):
        statuses = [_orchestration_status(item) for item in result]
        if "blocked" in statuses:
            return "blocked"
        if "warning" in statuses:
            return "warning"
        if statuses and all(status == "skipped" for status in statuses):
            return "skipped"
        return "passed"
    if isinstance(result, dict):
        status = str(result.get("status", "")).strip().lower().replace("-", "_").replace(" ", "_")
        if result.get("can_continue") is False:
            return "blocked"
        if status in {"skip", "skipped", "not_applicable", "not_due", "disabled"}:
            return "skipped"
        if status in {"warn", "warning"}:
            return "warning"
        if status in {"block", "blocked", "fail", "failed", "failure", "error"}:
            return "blocked"
        if status in {"pass", "passed", "success", "succeeded", "completed"}:
            return "passed"
        if status:
            return "warning"
    return "passed"


@ExecutionTiming.activity("Stage")
def run_orchestration_stage(*, operation: str, name: str, index: int, total: int, stage: str, function, verbose: bool, allow_blocked: bool = False):
    """Run one visible stage while retaining its original exception as the cause."""
    started = time.perf_counter()
    if verbose:
        ExecutionTiming.emit(f"[{index:,}/{total:,}] {stage} ... running")
    try:
        try:
            result = function()
        except ValueError as exc:
            if not allow_blocked or stage not in {"Freshness", "Schema", "Grain", "Data Quality"}:
                raise
            result = {"status": "blocked", "can_continue": False, "checks": [],
                      "evaluation_status": "not_fully_evaluated", "reason": str(exc)}
        if verbose and stage == "Data Quality" and isinstance(result, dict) and result.get("summary"):
            summary = result["summary"]
            ExecutionTiming.emit(f"  DQ applicable rows: {summary.get('DQ_PASSED_ROW_PERCENT', 0):,.2f}% pass, "
                  f"{summary.get('DQ_FAILED_ROW_PERCENT', 0):,.2f}% with violations; "
                  f"{summary.get('DQ_NOT_APPLICABLE_ROW_COUNT', 0):,} not applicable. Tolerances determine continuation.")
        status = _orchestration_status(result)
        if stage in {"Schema", "Grain", "Data Quality", "Sensitive Data", "Source Drift", "Freshness"}:
            items = result if isinstance(result, list) else [result]
            normalized = []
            for item in items:
                unavailable = (
                    not isinstance(item, dict) or str(item.get("status") or "").lower() not in {
                        "passed", "pass", "success", "succeeded", "baseline_created", "warning", "warn",
                        "failed", "fail", "failure", "error", "blocked", "block", "skip", "skipped", "not_applicable"
                    }
                    or (str(item["status"]).lower() in {"skip", "skipped", "not_applicable"}
                        and not (stage == "Freshness" and item.get("rule_type") == "skip"))
                    or item.get("evaluation_status") == "not_fully_evaluated"
                )
                normalized.append({**(item if isinstance(item, dict) else {}),
                                   "status": "blocked", "can_continue": False,
                                   "evaluation_status": "not_fully_evaluated",
                                   "reason": "A configured Guardrail did not execute."} if unavailable else item)
            result = normalized if isinstance(result, list) else normalized[0]
            if not normalized:
                result = {"status": "blocked", "can_continue": False,
                          "evaluation_status": "not_fully_evaluated",
                          "reason": "A configured Guardrail did not execute."}
            status = _orchestration_status(result)
        if status == "blocked" and not allow_blocked:
            blocked_items = result if isinstance(result, list) else [result]
            reason = next((item.get("reason") for item in blocked_items
                           if isinstance(item, dict) and item.get("reason")), None)
            detail = f" Reason: {reason}" if reason else ""
            raise RuntimeError(f"Stage returned blocking status.{detail}")
    except Exception as exc:
        duration = max(0.0, time.perf_counter() - started)
        root = exc
        seen = set()
        while id(root) not in seen:
            seen.add(id(root))
            next_error = root.__cause__ or (root.__context__ if not root.__suppress_context__ else None)
            if next_error is None:
                break
            root = next_error
        reason = f"{type(root).__name__}: {root}"
        location = ""
        if root.__traceback__ is not None:
            import traceback

            origin = traceback.extract_tb(root.__traceback__)[-1]
            location = f" ({origin.filename.rsplit('/', 1)[-1]}:{origin.lineno} in {origin.name})"
        if verbose:
            ExecutionTiming.emit(f"[{index:,}/{total:,}] {stage} ... ✗ Failed ({ExecutionTiming.format(duration)})")
            ExecutionTiming.emit(f"  Root cause → {reason}{location}")
            ExecutionTiming.emit(f"{operation} {name!r} stopped at {stage}. Later stages did not run.")
        failure = RuntimeError(f"{operation} {name!r} failed during {stage}. Root cause: {reason}{location}")
        for field_name in ("published", "table_id", "write_metrics", "failed_stage", "persistence_status",
                           "recovery_paths", "resolved_path", "publication_status", "output_layout", "overflow_occurred", "overflow_reason"):
            if hasattr(exc, field_name):
                setattr(failure, field_name, getattr(exc, field_name))
        raise failure from exc
    duration = max(0.0, time.perf_counter() - started)
    if verbose:
        outcomes = {
            "skipped": ("○", "Skipped / not applicable"),
            "warning": ("⚠", "Warning"),
            "passed": ("✓", "Passed"),
            "blocked": ("✗", "Blocked (diagnostic)"),
        }
        display_status = status
        activities = result.get("activities") if stage == "Profile" and isinstance(result, dict) else None
        if isinstance(activities, dict) and activities and all(row.get("status") == "skipped" for row in activities.values()):
            display_status = "skipped"
        marker, label = outcomes[display_status]
        ExecutionTiming.emit(f"[{index:,}/{total:,}] {stage} ... {marker} {label} ({ExecutionTiming.format(duration)})")
    record = {"name": name, "stage": stage, "status": status, "duration_seconds": duration}
    details = result if isinstance(result, list) else [result]
    incomplete = next((item for item in details if isinstance(item, dict) and item.get("evaluation_status")), None)
    if incomplete:
        record.update(evaluation_status=incomplete["evaluation_status"], reason=incomplete.get("reason"))
    return result, record


from fabricops_kit.config.shared import (
    get_default_fabric_context,
    get_current_audit_timestamp,
    is_table_not_found_error,
    metadata_timestamp_sort_key,
    normalize_audit_datetime,
    resolve_fabric_context,
)
from fabricops_kit.io import read_lakehouse_table, read_warehouse_query, write_lakehouse_table
from ..io.shared import (
    get_spark_session,
    read_delta_path,
    resolve_configured_lakehouse_table,
    write_delta_path,
    resolve_lakehouse_table_location,
    resolve_warehouse_table_location,
)
from ..config.audit import _audit_timestamp_value, build_runtime_audit_fields
from ..config.shared import build_column_id, build_table_id, get_store, resolve_asset_workspace_name
from ..config.metadata_schemas import (
    _require_catalogue_assets,
    audit_schema_fields,
    STANDARD_AUDIT_COLUMNS,
    build_metadata_schema,
    coerce_schema_row_types,
    metadata_schema_type_name,
    coerce_metadata_row_types,
    encode_metadata_row,
    decode_metadata_row,
    decode_metadata_dataframe,
    metadata_table_physical_schema,
    metadata_table_schema_registry,
)


_DEFAULT_PROFILE_EXCLUDE_COLUMNS = {
    "_pipeline_run_id",
    "_pipeline_name",
    "_pipeline_workspace_id",
    "_source_table",
    "_record_loaded_timestamp",
    "_notebook_name",
    "_loaded_by",
    "_dq_check_status",
    "_dq_failed_rules",
    "_source_system",
    "_source_extract_timestamp",
    "_watermark_value",
    "_sample_bucket",
    "_row_ingest_id",
    "_business_key_hash",
    "_row_hash",
    "pipeline_ts",
    "ingested_at_utc",
    "notebook_name",
    "loaded_by",
    "p_bucket",
    "sample_bucket",
    "row_ingest_id",
    "ingest_run_id",
    "pipeline_run_id",
    "loaded_at",
    "run_ingest_id",
    "_fabricops_run_id",
    "_fabricops_pipeline_name",
    "_fabricops_created_at",
    "_dq_check_status",
    "_dq_failed_rules",
}
_DEFAULT_PROFILE_EXCLUDE_PREFIXES = ("_fabricops_", "_dq_")
_TARGET_AUDIT_COLUMNS = (
    "_committed_at",
    "_committed_by",
    "_activity_id",
    "_workspace_id",
    "_notebook_id",
    "_notebook_name",
)
_SCD2_LIFECYCLE_COLUMNS = ("_effective_from", "_effective_to", "_is_current")
_TARGET_TECHNICAL_COLUMNS = {
    *_DEFAULT_PROFILE_EXCLUDE_COLUMNS,
    *_TARGET_AUDIT_COLUMNS,
    *_SCD2_LIFECYCLE_COLUMNS,
}


PROCESSING_STATE_SCHEMA = "misc"
PROCESSING_STATE_TABLE = "PROCESSING_STATE"
_CURRENT_FRESHNESS_EVIDENCE: dict[tuple[str, str, str], dict[str, Any]] = {}
_PENDING_SOURCE_OBSERVATIONS: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
_INCREMENTAL_SOURCE_SCOPES: dict[tuple[str, str, str, str], dict[str, Any]] = {}
_ACTIVE_PUBLICATION_SOURCES: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
_CURRENT_TABLE_IDENTITIES: dict[str, dict[str, str | None]] = {}


def display_table_identity(
    table_id: str,
    *,
    config: Any | None = None,
    active_workspace_id: str | None = None,
    spark_session=None,
    context=None,
) -> str:
    """Return a readable table label without forcing Catalogue registration."""
    raw_value = str(table_id or "").strip()
    if not raw_value:
        return raw_value
    identity = _CURRENT_TABLE_IDENTITIES.get(raw_value)
    if identity is None and config is not None and active_workspace_id is not None:
        try:
            identity = resolve_catalogue_table_identity(
                config,
                active_workspace_id,
                raw_value,
                spark_session=spark_session,
                context=context,
            )
        except Exception:
            identity = None
    if identity is None:
        return raw_value
    parts = (identity.get("store"), identity.get("schema"), identity.get("table_name"))
    label = ".".join(str(part).strip() for part in parts if str(part or "").strip())
    return label or raw_value


def print_guardrail_result(
    name: str,
    result: Mapping[str, Any],
    *,
    verbose: bool,
    table_id: str | None = None,
    source_table_id: str | None = None,
    target_table_id: str | None = None,
    config: Any | None = None,
    active_workspace_id: str | None = None,
    spark_session=None,
    context=None,
) -> None:
    """Print one concise, normalized public Guardrail outcome."""
    if not verbose:
        return

    def _display_label(value: str | None) -> str | None:
        if not value:
            return None
        return display_table_identity(
            value,
            config=config,
            active_workspace_id=active_workspace_id,
            spark_session=spark_session,
            context=context,
        )
    raw_status = str(result.get("status") or "skipped").strip().lower()
    status = {
        "passed": "PASS",
        "pass": "PASS",
        "warning": "WARN",
        "warn": "WARN",
        "failed": "BLOCK" if not result.get("can_continue", False) else "WARN",
        "block": "BLOCK",
        "blocked": "BLOCK",
        "skipped": "SKIPPED",
    }.get(raw_status, raw_status.upper())
    print(f"FabricOps Check → {name}")
    if table_id:
        print(f"  Table  {_display_label(table_id)}")
    if source_table_id:
        print(f"  Source {_display_label(source_table_id)}")
    if target_table_id:
        print(f"  Target {_display_label(target_table_id)}")
    print(f"  Result {status}")


def validate_freshness_parameters(parameters):
    """Validate an explicit evidence method, scope, and positive age threshold."""
    if not isinstance(parameters, dict):
        raise ValueError("Freshness parameters must be an object.")
    method = parameters.get("evidence_method")
    if method != "metadata":
        raise ValueError("Freshness requires metadata-only evidence; use Data Quality for timestamp-column checks.")
    age = parameters.get("maximum_age")
    if type(age) not in {int, float} or not math.isfinite(age) or age <= 0:
        raise ValueError("Freshness maximum_age must be finite and positive.")
    if parameters.get("maximum_age_unit") not in {"minutes", "hours", "days"}:
        raise ValueError("Freshness maximum_age_unit must be minutes, hours, or days.")
    scope = parameters.get("evaluation_scope")
    if scope != "full_dataset":
        raise ValueError("Metadata Freshness describes the full physical source.")
    if "freshness_column" in parameters:
        raise ValueError("Freshness cannot use a timestamp column; author a Data Quality rule instead.")
    return dict(parameters)


def _freshness_timestamp(value):
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime.combine(value, datetime.min.time())
    elif isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    else:
        raise ValueError("Timestamp is absent or invalid.")
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def collect_freshness_evidence(parameters, *, dataframe=None, source=None, spark_session=None):
    """Observe only the selected current source and explicit scope.

    Delta history supplies physical-table modification metadata. Files use every
    resolved member's modification time;
    directories are recursively expanded, wildcards resolve before evaluation,
    and hidden Spark control files are excluded. The oldest member governs the
    collection so one recent file cannot hide stale members. No business-event
    time is inferred from filesystem timestamps.
    """
    params = validate_freshness_parameters(parameters)
    source = dict(source or {})
    evidence = {"evidence_method": params["evidence_method"], "evaluation_scope": params["evaluation_scope"],
                "observed_at": datetime.now(UTC).isoformat(), "source": source,
                "outcome": "unavailable", "latest_value": None}
    try:
        if source.get("asset_type") == "FILE":
            selection_options = {"pathGlobFilter", "modifiedBefore", "modifiedAfter", "recursiveFileLookup", "ignoreMissingFiles", "ignoreCorruptFiles"}
            if selection_options.intersection(source.get("reader_options") or {}):
                return {**evidence, "reason": "Reader selection options require reader-resolved file membership; metadata evidence is unavailable."}
            path = source.get("resolved_path")
            if not path:
                return {**evidence, "reason": "Resolved file source is unavailable."}
            jvm = spark_session._jvm
            root = jvm.org.apache.hadoop.fs.Path(path)
            fs = root.getFileSystem(spark_session._jsc.hadoopConfiguration())
            pending = list(fs.globStatus(root) or [])
            members = {}
            while pending:
                entry = pending.pop()
                name = entry.getPath().getName()
                if name.startswith(("_", ".")):
                    continue
                if entry.isDirectory():
                    pending.extend(fs.listStatus(entry.getPath()))
                else:
                    members[str(entry.getPath())] = int(entry.getModificationTime())
            if not members:
                return {**evidence, "reason": "File selector resolved no data files."}
            records = sorted(members.items())
            latest = datetime.fromtimestamp(min(members.values()) / 1000, UTC)
            evidence.update(file_count=len(members), members=records,
                members_sha256=hashlib.sha256(json.dumps(records, separators=(",", ":")).encode()).hexdigest(),
                aggregation="oldest_member_modification", scan_required=False)
        elif source.get("store_type") in {"lakehouse", "warehouse"}:
            from delta.tables import DeltaTable
            path = source.get("resolved_path")
            if not path:
                return {**evidence, "reason": "Physical table path is unavailable."}
            from pyspark.sql import functions as F
            history = DeltaTable.forPath(spark_session, path).history()
            required_history_fields = {"operation", "version", "timestamp"}
            if not required_history_fields.issubset(set(history.columns)):
                return {**evidence, "reason": "Delta transaction history lacks required operation, version, or timestamp metadata."}
            updates = history.filter(F.col("operation").isin("WRITE", "MERGE", "UPDATE", "DELETE", "STREAMING UPDATE", "CREATE TABLE AS SELECT", "CREATE OR REPLACE TABLE AS SELECT", "RESTORE"))
            row = updates.orderBy(F.col("version").desc()).first()
            if row is None:
                return {**evidence, "reason": "Reliable data update history is unavailable."}
            latest = row["timestamp"]
            evidence.update(table_version=int(row["version"]), operation=row["operation"], scan_required=False)
        else:
            return {**evidence, "reason": "Reliable physical-table update metadata is unsupported for this source."}
        evidence.update(outcome="available", latest_value=_freshness_timestamp(latest).isoformat())
    except (ValueError, TypeError, OverflowError):
        evidence.update(outcome="invalid", reason="Freshness timestamp evidence is invalid.")
    except Exception as exc:
        evidence.update(outcome="unavailable", reason="Source evidence could not be read.", error_type=type(exc).__name__)
    return evidence


def evaluate_freshness_evidence(evidence, parameters, *, action, reference_time=None):
    """Return an auditable Warn/Block outcome without switching evidence methods."""
    params = validate_freshness_parameters(parameters)
    if action not in {"Warn", "Block"}:
        raise ValueError("Freshness action must be Warn or Block.")
    now = _freshness_timestamp(reference_time) if reference_time else datetime.now(UTC)
    age = params["maximum_age"] * {"minutes": 60, "hours": 3600, "days": 86400}[params["maximum_age_unit"]]
    minimum = now - timedelta(seconds=age)
    outcome = evidence.get("outcome", "unavailable")
    reason = evidence.get("reason", "")
    if any(evidence.get(key) != params[key] for key in ("evidence_method", "evaluation_scope")):
        outcome, reason = "invalid", "Evidence method or scope differs from the frozen rule."
    if outcome == "available" and evidence.get("aggregation") == "oldest_member_modification":
        try:
            members = evidence.get("members")
            if not members:
                raise ValueError("Resolved file membership is missing.")
            if any(datetime.fromtimestamp(stamp / 1000, UTC) > now for _path, stamp in members):
                outcome, reason = "invalid", "A resolved file modification timestamp is in the future."
        except (ValueError, TypeError, OverflowError, OSError):
            outcome, reason = "invalid", "Resolved file modification timestamps are invalid."
    passed = False
    if outcome == "available":
        try:
            latest = _freshness_timestamp(evidence.get("latest_value"))
            if latest > now:
                outcome, reason = "invalid", "Source timestamp is in the future."
            else:
                passed = latest >= minimum
                reason = "Source is fresh." if passed else "Source is older than the configured maximum age."
        except (ValueError, TypeError, OverflowError):
            outcome, reason = "invalid", "Source timestamp is invalid."
    return {"guardrail_type": "freshness", "rule_type": "freshness", "action": action,
        "status": "passed" if passed else "warning" if action == "Warn" else "failed",
        "can_continue": passed or action == "Warn", "evidence_outcome": outcome,
        "reason": reason, "expected": {**params, "required_min_value": minimum.isoformat()},
        "actual": dict(evidence), "checks": [{"check": "freshness", "passed": passed, "evidence_outcome": outcome}]}


def get_current_freshness_evidence(
    *, workspace_id: str, activity_id: str, table_id: str
) -> dict[str, Any]:
    """Return current-run freshness evidence for one governed table."""
    key = (workspace_id, activity_id, table_id)
    if key not in _CURRENT_FRESHNESS_EVIDENCE:
        raise ValueError(
            f"No current freshness evidence exists for {table_id!r}; call orchestrate_read() first."
        )
    return _CURRENT_FRESHNESS_EVIDENCE[key]


def resolve_physical_table_identity(
    config: Any,
    active_workspace_id: str,
    *,
    store: Any,
    schema: Any,
    table_name: Any,
) -> dict[str, str | None]:
    """Resolve one configured table to its canonical physical identity."""
    if not isinstance(store, str) or not store.strip():
        raise ValueError("store must be a non-empty string.")
    if not isinstance(table_name, str) or not table_name.strip():
        raise ValueError("table_name must be a non-empty string.")
    store_key = store.strip()
    configured_store = get_store(config, active_workspace_id, store_key)
    # The execution workspace selects the logical store mapping. The configured
    # FabricStore owns the physical workspace/item location and may be remote.
    store_kind = str(getattr(configured_store, "kind", "")).strip().lower()
    if store_kind == "lakehouse":
        if getattr(configured_store, "schema_enabled", False) and schema is None and not getattr(configured_store, "schema", None):
            raise ValueError(
                f"schema is required for schema-enabled Lakehouse store '{store_key}'; "
                "pass schema or configure a default schema."
            )
        normalized_table, normalized_schema, _path = resolve_lakehouse_table_location(
            configured_store, table_name, schema
        )
        if getattr(configured_store, "schema_enabled", False) and normalized_schema is None:
            raise ValueError(
                f"schema is required for schema-enabled Lakehouse store '{store_key}'; "
                "pass schema or configure a default schema."
            )
    elif store_kind == "warehouse":
        configured_schema = schema if schema is not None else getattr(configured_store, "schema", None)
        if configured_schema is None or not str(configured_schema).strip():
            raise ValueError(
                f"schema is required for Warehouse store '{store_key}'; "
                "pass schema or configure a default schema."
            )
        normalized_schema, normalized_table, _object_name = resolve_warehouse_table_location(
            configured_store, configured_schema, table_name, warehouse_name=configured_store.key
        )
    else:
        raise ValueError(
            f"Store '{store_key}' has unsupported kind {store_kind or '<blank>'!r}; "
            "supported kinds are: lakehouse, warehouse."
        )
    identity = {
        "table_id": build_table_id(store_kind, store_key, normalized_schema, normalized_table),
        "asset_type": "TABLE",
        "store": store_key,
        "schema": normalized_schema,
        "table_name": normalized_table,
        "store_kind": store_kind,
    }
    _CURRENT_TABLE_IDENTITIES[str(identity["table_id"])] = identity
    return identity


def resolve_profiled_columns(df, exclude_columns: list[str] | set[str] | None = None) -> list[str]:
    """Return non-technical column names from a Spark DataFrame."""
    excluded = set(_DEFAULT_PROFILE_EXCLUDE_COLUMNS)
    if exclude_columns:
        excluded.update(exclude_columns)
    return [
        name
        for name, _dtype in df.dtypes
        if name not in excluded and str(name).casefold() not in STANDARD_AUDIT_COLUMNS
        and not any(str(name).startswith(prefix) for prefix in _DEFAULT_PROFILE_EXCLUDE_PREFIXES)
    ]


FREQUENCY_PROFILE_COLUMNS = [
    "COLUMN_NAME",
    "DATA_TYPE",
    "VALUE",
    "FREQUENCY_COUNT",
    "FREQUENCY_PERCENT",
    "FREQUENCY_RANK",
    "PROFILED_ROW_COUNT",
    "PROFILED_NON_NULL_COUNT",
]


@ExecutionTiming.activity("Frequency profiling", action=True)
def build_frequency_distribution_dataframe(df, *, columns=None, top_n: int | None = None, pinned_rows=None):
    """Return exact value-frequency rows for selected Spark DataFrame columns."""
    from pyspark.sql import functions as F
    from pyspark.sql import types as T
    from pyspark.sql.types import ArrayType, BinaryType, MapType, StructType
    from pyspark.sql.window import Window

    if top_n is not None and top_n <= 0:
        raise ValueError("top_n must be greater than zero when supplied.")

    fields = {field.name: field for field in df.schema.fields}
    if columns is None:
        selected_columns = [
            name
            for name in resolve_profiled_columns(df)
            if not isinstance(fields[name].dataType, ArrayType | MapType | StructType | BinaryType)
        ]
    else:
        selected_columns = list(columns)
        missing = [name for name in selected_columns if name not in fields]
        if missing:
            raise ValueError(f"Requested columns do not exist: {', '.join(missing)}")

    if not selected_columns:
        schema = T.StructType(
            [
                T.StructField("COLUMN_NAME", T.StringType(), False),
                T.StructField("DATA_TYPE", T.StringType(), False),
                T.StructField("VALUE", T.StringType(), True),
                T.StructField("FREQUENCY_COUNT", T.LongType(), False),
                T.StructField("FREQUENCY_PERCENT", T.DoubleType(), True),
                T.StructField("FREQUENCY_RANK", T.IntegerType(), False),
                T.StructField("PROFILED_ROW_COUNT", T.LongType(), False),
                T.StructField("PROFILED_NON_NULL_COUNT", T.LongType(), False),
            ]
        )
        return df.sparkSession.createDataFrame([], schema)

    def column(name: str):
        return F.col(f"`{name.replace('`', '``')}`")

    known = {row["COLUMN_NAME"]: row for row in pinned_rows or ()}
    reuse = all(name in known and known[name]["DATA_TYPE"] == fields[name].dataType.simpleString()
                for name in selected_columns)
    if not reuse:
        metric_exprs = [F.count(F.lit(1)).cast("long").alias("PROFILED_ROW_COUNT")]
        for column_name in selected_columns:
            metric_exprs.append(
                F.count(column(column_name)).cast("long").alias(f"__{column_name}__PROFILED_NON_NULL_COUNT")
            )
        metrics_df = df.agg(*metric_exprs)
    row_count = F.col("PROFILED_ROW_COUNT")
    branches = []
    rank_window = Window.orderBy(F.col("FREQUENCY_COUNT").desc(), F.col("VALUE").asc_nulls_first())
    for column_name in selected_columns:
        value = column(column_name).cast("string")
        grouped = (
            df.groupBy(value.alias("VALUE"))
            .agg(F.count(F.lit(1)).cast("long").alias("FREQUENCY_COUNT"))
        )
        if reuse:
            row = known[column_name]
            grouped = grouped.select("*", F.lit(row["ROW_COUNT"]).cast("long").alias("PROFILED_ROW_COUNT"),
                F.lit(row["NON_NULL_COUNT"]).cast("long").alias(f"__{column_name}__PROFILED_NON_NULL_COUNT"))
        else:
            grouped = grouped.crossJoin(metrics_df)
        grouped = (
            grouped.withColumn(
                "FREQUENCY_PERCENT",
                F.when(row_count == 0, F.lit(0.0)).otherwise(
                    F.round((F.col("FREQUENCY_COUNT").cast("double") / row_count.cast("double")) * 100, 3)
                ),
            )
            .withColumn("FREQUENCY_RANK", F.row_number().over(rank_window))
        )
        if top_n is not None:
            grouped = grouped.where(F.col("FREQUENCY_RANK") <= F.lit(top_n))
        branches.append(
            grouped.select(
                F.lit(column_name).alias("COLUMN_NAME"),
                F.lit(fields[column_name].dataType.simpleString()).alias("DATA_TYPE"),
                F.col("VALUE"),
                F.col("FREQUENCY_COUNT"),
                F.col("FREQUENCY_PERCENT"),
                F.col("FREQUENCY_RANK"),
                F.col("PROFILED_ROW_COUNT"),
                column(f"__{column_name}__PROFILED_NON_NULL_COUNT").alias("PROFILED_NON_NULL_COUNT"),
            ).select(*FREQUENCY_PROFILE_COLUMNS)
        )

    return reduce(lambda left, right: left.unionByName(right), branches).select(*FREQUENCY_PROFILE_COLUMNS)


PROFILE_DATAFRAME_COLUMNS = [
    "COLUMN_NAME",
    "DATA_TYPE",
    "ROW_COUNT",
    "NON_NULL_COUNT",
    "NULL_COUNT",
    "NULL_PERCENT",
    "DISTINCT_COUNT",
    "DISTINCT_PERCENT",
    "MEAN",
    "STDDEV",
    "MIN_VALUE",
    "MAX_VALUE",
    "PROFILING_MODE",
    "DISTINCT_METHOD",
    "DISTINCT_RANGE",
]


def _profile_column_expr(name: str):
    """Return a safely quoted Spark column expression."""
    from pyspark.sql import functions as F

    return F.col(f"`{name.replace('`', '``')}`")


def _distinct_band(estimate, count, *, different):
    """Widen across bands touched by a 20% margin, without promising coverage."""
    lower = 2 if different else 1
    estimate = min(count, max(lower, estimate))
    low, high = max(lower, estimate * 4 // 5), min(count, (estimate * 6 + 4) // 5)
    bounds = [1, 5, 10, 50, 100]
    while bounds[-1] < high:
        bounds.append(bounds[-1] * 10)
    start = max(lower, 1 + max((b for b in bounds if b < low), default=0))
    end = min(count, next(b for b in bounds if b >= high))
    return f"{start:,}–{end:,}"


@ExecutionTiming.activity("Shared profile plan")
def build_profile_dataframe(df, *, exclude_columns=None, profiling_mode="full", metrics=None):
    """Aggregate one source snapshot and detach the compact results before reshaping."""
    from pyspark.sql import functions as F
    from pyspark.sql.types import ArrayType, DateType, MapType, NumericType, StringType, StructType, TimestampNTZType, TimestampType

    names = resolve_profiled_columns(df, exclude_columns=exclude_columns)
    if not names:
        raise ValueError("No eligible non-technical columns found for metadata profiling.")
    fields = {field.name: field.dataType for field in df.schema.fields}
    expressions = [F.count("*").alias("ROW_COUNT")]
    groups = []
    columns = []
    for i, name in enumerate(names):
        if profiling_mode == "full" and i and i % 4 == 0:
            groups.append(expressions)
            expressions = []
        dtype = fields[name]
        columns.append((name, dtype.simpleString(), None))
        col = _profile_column_expr(name)
        expressions.append(F.count(col).alias(f"C{i}_NON_NULL_COUNT"))
        if isinstance(dtype, (ArrayType, StructType, MapType)):
            continue
        if profiling_mode == "full":
            expressions.append(F.count_distinct(col).alias(f"C{i}_DISTINCT_COUNT"))
        else:
            expressions.append(F.approx_count_distinct(col, 0.1).alias(f"C{i}_ESTIMATE"))
        if isinstance(dtype, NumericType):
            expressions.extend([F.avg(col).cast("double").alias(f"C{i}_MEAN"),
                                F.stddev_samp(col).cast("double").alias(f"C{i}_STDDEV")])
        if isinstance(dtype, (NumericType, DateType, TimestampType, TimestampNTZType, StringType)):
            expressions.extend([F.min(col).cast("string").alias(f"C{i}_MIN_VALUE"),
                                F.max(col).cast("string").alias(f"C{i}_MAX_VALUE")])
            if profiling_mode == "essential":
                expressions.append((F.min(col) == F.max(col)).alias(f"C{i}_CONSTANT"))
    groups.append(expressions)
    if len(groups) == 1:
        wide = df.agg(*expressions).collect()
    else:
        # Multiple exact distincts trigger Expand. Limit fan-out to four, and
        # isolate volatile inputs before executing separate group aggregates.
        frozen = df.localCheckpoint(eager=True)
        try:
            values = {}
            for group in groups:
                values.update(frozen.agg(*group).collect()[0].asDict())
            wide = [values]
        finally:
            frozen._jdf.logicalPlan().rdd().unpersist(False)
    return _compact_profile(wide, columns, spark_session=df.sparkSession,
                            profiling_mode=profiling_mode, metrics=metrics)


PROFILED_TABLE = "METADATA_DATA_PROFILED"
CATALOGUE_TABLE = "METADATA_DATA_CATALOGUE"
GUARDRAIL_RESULTS_TABLE = "METADATA_GUARDRAIL_RESULTS"
DATA_CONTRACT_TABLE = "METADATA_DATA_CONTRACT"


# ---------------------------------------------------------------------------
# Public API layer
# ---------------------------------------------------------------------------


def observation_rows(dataframe: Any) -> list[dict[str, Any]]:
    """Return canonical observation rows as dictionaries."""
    values = dataframe.collect() if hasattr(dataframe, "collect") else dataframe
    return [row.asDict(recursive=True) if hasattr(row, "asDict") else dict(row) for row in values or []]


def _latest_source_target_observation(
    history: Any,
    *,
    source_table_id: str,
    target_table_id: str,
    workspace_id: str,
) -> list[dict[str, Any]]:
    """Return the latest committed baseline for one source-to-target relationship."""
    candidates = [
        row
        for row in _processing_state_rows(history, workspace_id=workspace_id, target_table_id=target_table_id)
        if str(row.get("source_table_id") or "") == source_table_id
        and str(row.get("target_table_id") or "") == target_table_id
        and str(row.get("workspace_id") or "") == workspace_id
        and row.get("record_type") == "incremental_checkpoint"
        and row.get("status") == "committed"
    ]
    latest_at = max((metadata_timestamp_sort_key(row.get("_committed_at")) for row in candidates), default=None)
    return [row for row in candidates if metadata_timestamp_sort_key(row.get("_committed_at")) == latest_at]


def _progress_key(value: Any, *, timestamp: bool = False) -> tuple[int, Any]:
    """Return a stable ordering key for numeric, temporal, or textual progress."""
    text = str(value)
    try:
        return (0, Decimal(text))
    except InvalidOperation:
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            if timestamp:
                raise ValueError(
                    f"Committed timestamp watermark {text!r} is ambiguous. "
                    "Existing progress is preserved; the timestamp boundary cannot be interpreted safely."
                )
            return (2, text)
        if parsed.tzinfo is None:
            if timestamp:
                raise ValueError(
                    f"Committed timestamp watermark {text!r} has no timezone. "
                    "Existing progress is preserved; the timestamp boundary cannot be interpreted safely."
                )
            return (1, text)
        return (1, parsed.astimezone(UTC))


def _watermark_timestamp(value: Any) -> str:
    """Serialize Spark-collected TimestampType values as unambiguous UTC ISO text."""
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            instant = value.astimezone(UTC)
        else:
            # PySpark collects TimestampType in the Python process's local zone,
            # independently of spark.sql.session.timeZone.
            instant = value.astimezone(UTC)
        return instant.isoformat(timespec="microseconds").replace("+00:00", "Z")
    text = str(value)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(
            f"Timestamp watermark {text!r} is timezone-naive or invalid; "
            "set an explicit timezone before retrying."
        ) from exc
    if parsed.tzinfo is None:
        raise ValueError(
            f"Timestamp watermark {text!r} is timezone-naive; its instant cannot be inferred."
        )
    return parsed.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _compact_value(value: Any, *, timestamp: bool = False, timestamp_ntz: bool = False) -> str | None:
    if value is None:
        return None
    if timestamp_ntz:
        return value.isoformat(timespec="microseconds") if isinstance(value, datetime) else str(value)
    if timestamp or isinstance(value, datetime):
        return _watermark_timestamp(value)
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _publication_value(column, datatype):
    """Canonicalize nested maps without collecting business rows to the driver."""
    from pyspark.sql import functions as F
    from pyspark.sql.types import ArrayType, MapType, StructType

    if isinstance(datatype, MapType):
        return F.array_sort(F.transform(F.map_entries(column), lambda entry: F.struct(
            _publication_value(entry["key"], datatype.keyType).alias("key"),
            _publication_value(entry["value"], datatype.valueType).alias("value"),
        )))
    if isinstance(datatype, ArrayType):
        return F.transform(column, lambda item: _publication_value(item, datatype.elementType))
    if isinstance(datatype, StructType):
        return F.when(column.isNull(), F.lit(None)).otherwise(F.struct(*[
            _publication_value(column[field.name], field.dataType).alias(field.name) for field in sorted(datatype.fields, key=lambda item: item.name)
        ]))
    return column


def row_hash_expression(dataframe, *, values=None):
    """Build a canonical typed hash expression, optionally for resulting SCD values.

    This internal expression ignores any supplied hash. Only FabricOps-owned audit,
    SCD lifecycle and reserved DQ/FabricOps fields are excluded; source Job IDs,
    ingestion timestamps and similarly named business values remain significant.
    """
    from pyspark.sql import functions as F
    from pyspark.sql.types import ArrayType, MapType, StructType

    def descriptor(datatype):
        if isinstance(datatype, StructType):
            return {"struct": [(item.name, descriptor(item.dataType))
                               for item in sorted(datatype.fields, key=lambda item: item.name)]}
        if isinstance(datatype, ArrayType):
            return {"array": descriptor(datatype.elementType)}
        if isinstance(datatype, MapType):
            return {"map": [descriptor(datatype.keyType), descriptor(datatype.valueType)]}
        return datatype.simpleString()

    values = values or {}
    names = sorted(name for name in dataframe.columns
                   if name not in {*_TARGET_AUDIT_COLUMNS, *_SCD2_LIFECYCLE_COLUMNS, "_row_hash"}
                   and not name.startswith(_DEFAULT_PROFILE_EXCLUDE_PREFIXES))
    if not names or len(dataframe.columns) != len(set(dataframe.columns)):
        raise ValueError("A managed write requires unique named incoming data columns.")
    schema = json.dumps({"version": 1, "columns": [(name, descriptor(dataframe.schema[name].dataType))
                                                for name in names]}, separators=(",", ":"), ensure_ascii=True)
    values = F.struct(*[_publication_value(values.get(name, F.col("`" + name.replace("`", "``") + "`")),
                                         dataframe.schema[name].dataType).alias(name) for name in names])
    encoded = F.to_json(values, options={"ignoreNullFields": "false", "timeZone": "UTC",
                                        "timestampFormat": "yyyy-MM-dd'T'HH:mm:ss.SSSSSSXXX",
                                        "timestampNTZFormat": "yyyy-MM-dd'T'HH:mm:ss.SSSSSS"})
    return F.sha2(F.concat(F.lit(schema + "\n"), encoded), 256)


@ExecutionTiming.activity("Prepare row hashes")
def add_row_hash(dataframe):
    """Recalculate the mandatory hash of final incoming data without a Spark action."""
    return dataframe.withColumn("_row_hash", row_hash_expression(dataframe))


def _target_hash_version(identity, context):
    """Read ID and version from one current Delta snapshot, never from separate probes."""
    if identity.get("store_type") != "lakehouse" or not hasattr(context.get("execution_plan"), "evidence"):
        return None
    try:
        spark = get_spark_session(context=context)
        _, _, _, path = resolve_configured_lakehouse_table(
            identity["store"], identity["table_name"], identity.get("schema"), context=context)
        log = spark._jvm.org.apache.spark.sql.delta.DeltaLog.forTable(spark._jsparkSession, path)
        transaction = log.startTransaction()
        table_id, version = transaction.metadata().id(), transaction.readVersion()
        if isinstance(table_id, str) and table_id and type(version) is int and version >= 0:
            return (path, table_id), version
    except Exception:
        # Unsupported Delta API or insufficient provenance requires normal validation.
        pass
    return None


def _managed_write_head(spark, current):
    """Read only the pinned head's exact write receipt, never a previous commit."""
    from delta.tables import DeltaTable

    key, version = current
    head = DeltaTable.forPath(spark, key[0]).history(1).select(
        "version", "operation", "operationParameters", "userMetadata").first()
    if head["version"] != version or head["operation"] != "WRITE" or not head["userMetadata"]:
        return None
    parameters = head["operationParameters"]
    mode = parameters.get("mode")
    if mode == "Append" and json.loads(head["userMetadata"]).get("strategy") != "overwrite":
        return head["userMetadata"]
    if (mode == "Overwrite" and "predicate" not in parameters
            and json.loads(head["userMetadata"]).get("strategy") == "overwrite"):
        return head["userMetadata"]
    return None


def _hash_validation_payload(current, receipt, partitions=()):
    """Bind the validation rule, physical Delta snapshot and winning receipt."""
    binding = _processing_state_id(current, json.dumps(receipt, sort_keys=True))
    proof = {"row_hash_format_v1": binding}
    if partitions:
        proof["partition_hash_v1"] = _processing_state_id(binding, partitions)
    return json.dumps(proof)


def _has_committed_hash_validation(identity, context, current, spark, partitions=()):
    """Reuse validation only when trusted Processing State corroborates this exact head."""
    from pyspark.sql import functions as F

    try:
        workspace, target = context["scope_workspace_id"], identity["table_id"]
        metadata = _managed_write_head(spark, current)
        if not metadata:
            return False
        receipt = json.loads(metadata)
        if receipt.get("strategy") not in {"append_all", "append_new_only", "overwrite"}:
            return False
        publication = _processing_state_id(workspace, target, receipt["batch_id"],
            receipt["activity_id"], receipt["committed_at"])
        rows = read_processing_state(context=context).where(
            (F.col("workspace_id") == workspace) & (F.col("target_table_id") == target)
            & (F.col("record_id") == publication)
        ).limit(2).collect()
        if len(rows) != 1:
            return False
        row = rows[0].asDict()
        if not (row.get("record_type") == "publication_receipt" and row.get("status") == "committed"
                and row.get("publication_id") == publication and row.get("accepted_at") is not None
                and json.dumps(_publication_receipt(row), sort_keys=True) == metadata):
            return False
        payload = row.get("snapshot_payload_json")
        if partitions and payload == _hash_validation_payload(current, receipt, partitions):
            context["execution_plan"].evidence.setdefault("_partition_hash_versions", {})[current] = partitions
            return True
        return payload == _hash_validation_payload(current, receipt)
    except Exception:
        # Missing provenance never relaxes validation. Publication independently
        # requires a successful Processing State read before staging.
        return False


def record_confirmed_hash_version(batch):
    """Certify full replacement, initial creation or one append to a validated version."""
    strategy = batch.processing["load_strategy"]
    if batch.already_applied or strategy not in {"append_all", "append_new_only", "overwrite"}:
        return None
    if strategy == "overwrite" and not batch.complete_overwrite:
        return None
    plan = batch.context.get("execution_plan")
    verified = getattr(plan, "evidence", {}).get("_verified_hash_versions", {})
    current = _target_hash_version(batch.identity, batch.context)
    if not current:
        return None
    key, version = current
    if strategy != "overwrite" and version != 0 and verified.get(key) != version - 1:
        return None
    try:
        if (_managed_write_head(batch.dataframe.sparkSession, current) == json.dumps(batch.receipt, sort_keys=True)
                and _target_hash_version(batch.identity, batch.context) == current):
            plan.evidence.setdefault("_verified_hash_versions", {})[key] = version
            # Format validation alone cannot prove that a hash belongs to its partition.
            # Start only at creation/full replacement and extend an unbroken managed chain.
            partitions = getattr(batch, "hash_partitions", ())
            if partitions:
                proven = plan.evidence.setdefault("_partition_hash_versions", {})
                if strategy == "overwrite" or version == 0 or proven.get((key, version - 1)) == partitions:
                    proven[current] = partitions
                    return _hash_validation_payload(current, batch.receipt, partitions)
            return _hash_validation_payload(current, batch.receipt)
    except Exception:
        # This optional proof must never change a confirmed publication outcome.
        return None
    return None


def partition_hash_signature(frame, columns):
    """Only certify lossless partition types included in the canonical business hash."""
    excluded = {*_TARGET_AUDIT_COLUMNS, *_SCD2_LIFECYCLE_COLUMNS, "_row_hash"}
    result = []
    for name in columns:
        if (name in excluded or name.startswith(_DEFAULT_PROFILE_EXCLUDE_PREFIXES)
                or name not in frame.columns or sum(c.lower() == name.lower() for c in frame.columns) != 1):
            return ()
        kind = frame.schema[name].dataType.simpleString()
        if kind not in {"date", "boolean", "tinyint", "smallint", "int", "bigint", "string"}:
            return ()
        result.append((name, kind))
    return tuple(result)


def _partition_hashes(target, incoming, partitions):
    """Build a bounded static Delta partition predicate from cached incoming keys."""
    from pyspark.sql import functions as F

    columns = [name for name, _ in partitions]
    if partition_hash_signature(target, columns) != partitions:
        return target.select("_row_hash")
    keys = [F.col("`" + name.replace("`", "``") + "`") for name in columns]
    # Bound both driver materialization and predicate size. Avoid collecting long strings.
    projection = [F.substring(key, 1, 257) if kind == "string" else key
                  for key, (_, kind) in zip(keys, partitions)]
    rows = incoming.select(*projection).distinct().limit(65).collect()
    if not rows or len(rows) > 64:
        return target.select("_row_hash")
    predicate = F.lit(False)
    for row in rows:
        match = F.lit(True)
        for key, value in zip(keys, row):
            # Empty strings may be encoded as null by partitioned writers.
            if isinstance(value, str) and (not value or len(value) > 256 or value == "__HIVE_DEFAULT_PARTITION__"):
                return target.select("_row_hash")
            match = match & key.eqNullSafe(F.lit(value))
        predicate = predicate | match
    return target.where(predicate).select("_row_hash")


@ExecutionTiming.activity("Historical hash validation", action="Write preparation")
def validate_target_row_hash(identity, *, context, cache_hashes=False, partitions=(), incoming=None):
    """Fail explicitly on legacy targets; overwrite is the complete replacement boundary."""
    from fabricops_kit.io import read_warehouse_table

    current = _target_hash_version(identity, context)
    if current:
        key, version = current
        verified = context["execution_plan"].evidence.setdefault("_verified_hash_versions", {})
    try:
        if identity.get("store_type") == "lakehouse":
            target = read_lakehouse_table(identity["table_name"], store=identity["store"],
                                          schema=identity.get("schema"), context=context,
                                          **({"versionAsOf": version} if current else {}))
        else:
            target = read_warehouse_table(identity["schema"], identity["table_name"],
                                          store=identity["store"], context=context)
    except Exception as exc:
        if is_table_not_found_error(exc):
            return
        raise
    if "_row_hash" not in target.columns:
        raise ValueError("Existing target has no _row_hash. Non-overwrite publication requires valid hashes "
                         "for every existing row; the target has been preserved.")
    from pyspark.sql import functions as F
    from pyspark.sql.types import StringType
    if not isinstance(target.schema["_row_hash"].dataType, StringType):
        raise ValueError("Existing target _row_hash must use the canonical SHA256 string type; reconcile before publication.")
    hashes = target.select("_row_hash")
    if current and (verified.get(key) == version
                    or _has_committed_hash_validation(identity, context, current, target.sparkSession, partitions)):
        if _target_hash_version(identity, context) != current:
            raise RuntimeError("Target changed during hash validation. Retry against a stable table.")
        verified[key] = version
        if (incoming is not None and partitions
                and context["execution_plan"].evidence.get("_partition_hash_versions", {}).get(current) == partitions):
            return _partition_hashes(target, incoming, partitions)
        # Append New Only still consumes the pinned hashes in its anti-join.
        return hashes
    if cache_hashes:
        from pyspark import StorageLevel
        cache_hashes = hashes.storageLevel == StorageLevel.NONE
        if cache_hashes:
            hashes.persist(StorageLevel.MEMORY_AND_DISK)
    try:
        if hashes.where(F.col("_row_hash").isNull() | ~F.col("_row_hash").rlike("^[0-9a-f]{64}$")).limit(1).count():
            raise ValueError("Existing target has missing or invalid historical _row_hash values; reconcile before publication.")
        if current:
            if _target_hash_version(identity, context) != current:
                raise RuntimeError("Target changed during hash validation. Retry against a stable table.")
            verified[key] = version
    except BaseException:
        if cache_hashes:
            hashes.unpersist()
        raise
    return hashes


def filter_unpublished_rows(dataframe, identity, *, context, target_hashes=None, anti_first=False):
    """Compare exact hashes, reducing the input before the join for duplicate-heavy batches."""
    from fabricops_kit.io import read_warehouse_table

    if target_hashes is None:
        try:
            if identity.get("store_type") == "lakehouse":
                target = read_lakehouse_table(identity["table_name"], store=identity["store"],
                                              schema=identity.get("schema"), context=context)
            else:
                target = read_warehouse_table(identity["schema"], identity["table_name"],
                                              store=identity["store"], context=context)
        except Exception as exc:
            if is_table_not_found_error(exc):
                return dataframe.dropDuplicates(["_row_hash"])
            raise
        target_hashes = target.select("_row_hash")
    candidates = dataframe if anti_first else dataframe.dropDuplicates(["_row_hash"])
    unseen = candidates.join(target_hashes, on="_row_hash", how="left_anti")
    if anti_first:
        unseen = unseen.dropDuplicates(["_row_hash"])
    return unseen.select(*["`" + name.replace("`", "``") + "`" for name in dataframe.columns])


def _row_hash_aggregates(*extra_aggregates):
    """Use identical decimal sums and aliases for observed and standalone totals."""
    from pyspark.sql import functions as F
    return [F.count("*").alias("rows"), *extra_aggregates, *[
        F.sum(F.conv(F.substring("_row_hash", offset, 16), 16, 10).cast("decimal(38,0)")).alias(f"h{offset}")
        for offset in (1, 17, 33, 49)
    ]]


@ExecutionTiming.activity("Publication hash totals", action="Write preparation")
def row_hash_totals(dataframe, *extra_aggregates):
    """Reduce cached hashes to a bounded multiset fingerprint, preserving multiplicity."""
    return dataframe.agg(*_row_hash_aggregates(*extra_aggregates)).first().asDict()


def _checkpoint_output_rows(dataframe, name):
    """Read only the completed post-filter observation, including exact zero."""
    try:
        rows = dataframe._jdf.queryExecution().observedMetrics().apply(name).getAs("rows")
    except Exception:
        return None
    return rows if type(rows) is int and rows >= 0 else None


def _checkpoint_hash_totals(dataframe, name):
    """Read completed checkpoint metrics without waiting for a listener callback."""
    from decimal import Decimal

    keys = ("h1", "h17", "h33", "h49")
    try:
        # Spark 3.5 lacks a non-blocking Observation.get. A named observation
        # exposes the executed plan's metrics directly on both Spark 3.5 and 4.
        metrics = dataframe._jdf.queryExecution().observedMetrics().apply(name)
        totals = {key: metrics.getAs(key) for key in ("rows", *keys)}
    except Exception:
        # Unsupported plan introspection requires the frozen-frame aggregate.
        return None
    rows = totals["rows"]
    if type(rows) is not int or rows < 0:
        return None
    if all(isinstance(totals[k], Decimal) if rows else totals[k] is None for k in keys):
        return totals
    return None


def validate_source_drift_configuration(configuration=None):
    """Validate independent, opt-in Engineering Source Drift settings."""
    result = {"source_drift_enabled": False, "source_drift_interval_days": 1, "source_drift_block": True}
    if configuration is not None:
        if not isinstance(configuration, dict) or set(configuration) - set(result):
            raise ValueError("Invalid Source Drift configuration.")
        result.update(configuration)
    for name in ("source_drift_enabled", "source_drift_block"):
        if type(result[name]) is not bool:
            raise ValueError(f"{name} must be a boolean.")
    if type(result["source_drift_interval_days"]) is not int or result["source_drift_interval_days"] <= 0:
        raise ValueError("source_drift_interval_days must be a positive integer.")
    return result


def source_snapshot_context(identity, *, context):
    """Bind shared history to an execution workspace and exact physical source."""
    plan = context["execution_plan"]
    physical = pipeline_physical_bindings({identity["table_id"]: identity},
        config=context["config"], workspace_id=plan.workspace_id)[identity["table_id"]]
    descriptor = {"workspace_id": plan.workspace_id, "table_id": identity["table_id"], "physical": physical}
    # Preserve released context hashes so the rename does not reset accepted history.
    hash_physical = {"workspace_id": physical["asset_workspace_id"],
                     **{key: value for key, value in physical.items() if key != "asset_workspace_id"}}
    return _metadata_hash({**descriptor, "physical": hash_physical}), descriptor


def _source_snapshot_state(context):
    """Keep source hash rows distributed and history independent of Pipeline ID."""
    from pyspark.sql import functions as F
    return read_processing_state(context=context).where(F.col("workspace_id") == context["execution_plan"].workspace_id)


def _source_snapshot_keys(identity, context):
    """Use authored Grain or source processing keys without inferring identity from values."""
    plan = context["execution_plan"]
    contract = json.loads(plan.contracts_json).get(identity["table_id"])
    payload = (contract or {}).get("contract_payload") or {}
    if not payload and (contract or {}).get("contract_payload_json"):
        payload = migrate_asset_references(json.loads(contract["contract_payload_json"]))
    names = {column["column_id"]: column["column_name"] for column in payload.get("table", {}).get("columns", [])}
    for rule in payload.get("guardrails", []):
        if rule.get("guardrail_type") == "grain" and rule.get("is_active", True):
            return [names.get(name, name) for name in rule.get("rule_parameters", {}).get("columns", [])]
    processing_identity = identity
    if "load_strategy_parameters_json" not in identity:
        try:
            processing_identity = resolve_catalogue_table_identity(context["config"], plan.workspace_id,
                identity["table_id"], spark_session=get_spark_session(context=context),
                context={**context, "_pipeline_identities": None})
        except Exception as exc:
            if not (is_table_not_found_error(exc) or (isinstance(exc, ValueError) and
                    str(exc).startswith("No active registered Catalogue table exists for table_id"))):
                raise
            processing_identity = {}
    processing = processing_identity.get("load_strategy_parameters_json") or {}
    if isinstance(processing, str):
        processing = json.loads(processing)
    return list(processing.get("key_columns") or [])


def source_snapshot_projection(dataframe, keys=()):
    """Project deterministic SHA256 identity/content multiplicities in Spark.

    Validated keys identify historical rows. Missing/null/nonunique keys fall
    back to content multisets; no arbitrary old/new pairing claims modifications.
    """
    from functools import reduce
    from pyspark.sql import functions as F
    columns = sorted(name for name in dataframe.columns
                     if name not in {*_TARGET_AUDIT_COLUMNS, *_SCD2_LIFECYCLE_COLUMNS, "_row_hash"}
                     and not name.startswith(_DEFAULT_PROFILE_EXCLUDE_PREFIXES))
    content = dataframe.select(*[F.col("`" + name.replace("`", "``") + "`") for name in columns])
    schema = [(name, content.schema[name].dataType.json()) for name in columns]
    keys = list(keys)
    reason = "No authored row key; content multiset comparison."
    if keys and len(keys) == len(set(keys)) and set(keys) <= set(columns):
        key_columns = [F.col("`" + name.replace("`", "``") + "`") for name in keys]
        grouped = content.groupBy(*[column.alias(f"k{i}") for i, column in enumerate(key_columns)]).count()
        nulls = reduce(lambda left, right: left | right, (F.col(f"k{i}").isNull() for i in range(len(keys))))
        if grouped.where(nulls | (F.col("count") > 1)).limit(1).count():
            keys = []
            reason = "Authored keys contain null or duplicate values; content multiset comparison."
    else:
        if keys:
            reason = "Authored keys are missing or invalid; content multiset comparison."
        keys = []
    content_hash = row_hash_expression(content)
    if keys:
        identity_hash = row_hash_expression(content.select(*key_columns))
        reason = "Historical rows compared by validated unique authored keys."
    else:
        identity_hash = content_hash
    evidence = content.select(identity_hash.alias("partition_value"), content_hash.alias("content_fingerprint"))
    evidence = evidence.groupBy("partition_value", "content_fingerprint").count().withColumnRenamed("count", "row_count")
    return evidence, {"version": 1, "schema": schema, "keys": keys, "identity_reason": reason}


def _source_evidence_totals(evidence, *, validate=False):
    """Fingerprint the compact hash multiset and count source rows without driver collection."""
    from pyspark.sql import functions as F
    hashes = evidence.withColumn("_row_hash", F.sha2(F.to_json(F.struct(
        "partition_value", "content_fingerprint", "row_count")), 256))
    checks = [F.sum("row_count").alias("source_rows")]
    if validate:
        invalid = (F.col("row_count").isNull() | (F.col("row_count") <= 0)
            | F.col("partition_value").isNull() | ~F.col("partition_value").rlike("^[0-9a-f]{64}$")
            | F.col("content_fingerprint").isNull() | ~F.col("content_fingerprint").rlike("^[0-9a-f]{64}$"))
        checks.append(F.max(F.when(invalid, 1).otherwise(0)).alias("invalid"))
    totals = row_hash_totals(hashes, *checks)
    if totals.pop("invalid", None):
        raise RuntimeError("Source snapshot hash evidence is corrupt or incomplete.")
    rows = totals.pop("source_rows") or 0
    return {"groups": totals["rows"], "rows": rows,
            "fingerprint": hashlib.sha256(json.dumps(totals, sort_keys=True, default=str).encode()).hexdigest()}


def compare_source_snapshot_evidence(current, previous, *, keyed):
    """Compare compact historical row evidence, retaining only ten hash samples per category."""
    from pyspark.sql import functions as F
    if not keyed:
        current = current.groupBy("content_fingerprint").agg(F.sum("row_count").alias("row_count"))
        previous = previous.groupBy("content_fingerprint").agg(F.sum("row_count").alias("row_count"))
        join_key = "content_fingerprint"
    else:
        join_key = "partition_value"
    before, after = previous.alias("p"), current.alias("c")
    changes = before.join(after, F.col("p." + join_key) == F.col("c." + join_key), "full_outer")
    if keyed:
        categories = {
            "added": (F.col("p.partition_value").isNull(), F.col("c.row_count")),
            "removed": (F.col("c.partition_value").isNull(), F.col("p.row_count")),
            "modified": (F.col("p.partition_value").isNotNull() & F.col("c.partition_value").isNotNull()
                         & (F.col("p.content_fingerprint") != F.col("c.content_fingerprint")), F.lit(1)),
        }
    else:
        delta = F.coalesce(F.col("c.row_count"), F.lit(0)) - F.coalesce(F.col("p.row_count"), F.lit(0))
        categories = {"added": (delta > 0, delta), "removed": (delta < 0, -delta)}
    # Only persist the compact comparison, never underlying business rows.
    owned = not changes.is_cached
    if owned:
        changes.persist()
    try:
        counts = changes.agg(*[
            F.coalesce(F.sum(F.when(condition, amount)), F.lit(0)).alias(category + "_count")
            for category, (condition, amount) in categories.items()
        ]).first().asDict()
        counts.setdefault("modified_count", None)
        samples = {category: [] for category in categories}
        for category, (condition, amount) in categories.items():
            if not counts[category + "_count"]:
                continue
            affected = changes.where(condition).select(
                F.coalesce(F.col("p." + join_key), F.col("c." + join_key)).alias("identity_hash"),
                F.col("p.content_fingerprint").alias("previous_hash"),
                F.col("c.content_fingerprint").alias("current_hash"), amount.cast("long").alias("affected_rows"))
            samples[category] = [row.asDict() for row in affected.orderBy("identity_hash").limit(10).collect()]
    finally:
        if owned:
            changes.unpersist()
    counts["ambiguous_count"] = 0 if keyed else counts["removed_count"]
    return {**counts, "samples": samples, "samples_limit": 10,
            "ambiguous_count_overlaps_removed": not keyed}


def _persist_source_snapshot(evidence, header, *, context):
    """Commit immutable distributed evidence and its manifest in one Delta append."""
    from pyspark.sql import functions as F
    schema = processing_state_schema()
    row_fields = {**header, "record_type": "source_row_evidence", "snapshot_payload_json": None}
    identity = F.sha2(F.concat_ws(":", F.lit(header["observation_id"]), F.col("partition_value"), F.col("content_fingerprint")), 256)
    frame = evidence.select(*[
        (identity if field.name == "record_id" else F.col(field.name) if field.name in evidence.columns else
         F.lit(row_fields.get(field.name))).cast(field.dataType).alias(field.name) for field in schema])
    path = processing_state_path(context)
    manifest = get_spark_session(context=context).createDataFrame([header], schema)
    snapshot = frame.unionByName(manifest)
    retry_delta_metadata(lambda: write_delta_path(snapshot, path, mode="append"))


def _validated_source_snapshot(state, observation_id, *, context_key):
    """Require a complete immutable manifest and matching distributed hash multiset."""
    from pyspark.sql import functions as F
    headers = state.where((F.col("record_type") == "source_snapshot")
        & (F.col("observation_id") == observation_id)).limit(2).collect()
    if len(headers) != 1:
        raise RuntimeError("Source snapshot manifest is missing or ambiguous.")
    header = headers[0].asDict()
    metadata = json.loads(header["snapshot_payload_json"])
    if metadata.get("version") != 2 or metadata.get("context_key") != context_key:
        raise RuntimeError("Source snapshot physical context or version changed.")
    evidence = state.where((F.col("record_type") == "source_row_evidence")
        & (F.col("observation_id") == observation_id)).select("partition_value", "content_fingerprint", "row_count")
    if _source_evidence_totals(evidence, validate=True) != metadata.get("totals"):
        raise RuntimeError("Source snapshot hash evidence is corrupt or incomplete.")
    if evidence.groupBy("partition_value", "content_fingerprint").count().where("count > 1").limit(1).count():
        raise RuntimeError("Duplicate source hash evidence.")
    if metadata.get("keys") and evidence.groupBy("partition_value").agg(F.sum("row_count").alias("n")).where("n != 1").limit(1).count():
        raise RuntimeError("Keyed source snapshot contains ambiguous identities.")
    return evidence, metadata, header


def _record_source_drift_result(result, *, context, table_id="", table_name="", rule_type="historical_source_content"):
    """Use existing aggregate Guardrail Results without any Contract policy authority."""
    context = {**context, "_fabricops_suppress_io_log": True}
    plan = context["execution_plan"]
    write_guardrail_result_row(spark_session=get_spark_session(context=context), config=context["config"],
        active_workspace_id=plan.workspace_id, run_id=plan.plan_id, dataset_name="", table_name=table_name,
        store_type="", layer="", table_id=table_id, guardrail_type="source_drift", rule_type=rule_type,
        result={**result, "guardrail_rule_id": "pipeline_source_drift_v2:" + rule_type, "guardrail_version": 2,
            "guardrail_type": "source_drift", "rule_context": {"rule_type": rule_type}}, context=context)


def source_drift_requires_intervention(result):
    """Separate historical changes from ordinary additive source growth."""
    return bool(result.get("status") == "observation_failed" or result.get("schema_changed")
        or result.get("removed_count") or result.get("modified_count"))


@ExecutionTiming.activity("Source Drift observation", action='Source Drift')
def observe_full_source(identity, *, dataframe=None, context):
    """Automatically observe a complete source, never the profiling or query scope."""
    plan = context.get("execution_plan")
    policy = validate_source_drift_configuration(getattr(plan, "evidence", {}).get("source_drift_policy"))
    if not policy["source_drift_enabled"]:
        return {"status": "disabled", "can_continue": True, "reason": "Source Drift disabled."}
    from pyspark import StorageLevel
    from pyspark.sql import functions as F
    from fabricops_kit.io import read_warehouse_table
    source_id = identity["table_id"]
    observations = plan.evidence.setdefault("source_drift_observations", {})
    if source_id in observations:
        return observations[source_id]
    context = {**context, "_fabricops_suppress_io_log": True}
    candidates = plan.evidence.setdefault("source_drift_candidates", {})
    evidence = None
    owned_cache = False
    result = {"table_id": source_id, "table_name": identity["table_name"], "pipeline_id": plan.pipeline_id,
              "run_id": plan.plan_id, "added_count": None, "removed_count": None, "modified_count": None,
              "ambiguous_count": None, "samples_limit": 10}
    try:
        context_key, descriptor = source_snapshot_context(identity, context=context)
        state = _source_snapshot_state(context).where(F.col("source_table_id") == source_id)
        head_id = _processing_state_id("source_drift_head", context_key)
        heads = state.where((F.col("record_type") == "source_drift_baseline")
            & (F.col("record_id") == head_id)).limit(2).collect()
        if len(heads) > 1:
            raise RuntimeError("Ambiguous shared source baseline.")
        head = heads[0].asDict() if heads else None
        now = datetime.now(UTC)
        if head:
            if head.get("status") != "committed" or not head.get("observation_id") or head.get("accepted_at") is None:
                raise RuntimeError("Accepted source baseline is incomplete.")
            last = head["accepted_at"]
            last = last.replace(tzinfo=UTC) if last.tzinfo is None else last
            if now - last < timedelta(days=policy["source_drift_interval_days"]):
                result.update(status="not_due", reason="Confirmed source observation interval has not elapsed.",
                    historical_checked=False, context_key=context_key)
                observations[source_id] = {**result, "can_continue": True}
                return observations[source_id]
        previous, previous_meta = None, None
        if head:
            previous, previous_meta, _ = _validated_source_snapshot(state, head["observation_id"], context_key=context_key)
        if dataframe is None:
            dataframe = (read_lakehouse_table(identity["table_name"], store=identity["store"], schema=identity.get("schema"), context=context)
                if (identity.get("store_type") or identity.get("store_kind")) == "lakehouse" else
                read_warehouse_table(identity["schema"], identity["table_name"], store=identity["store"], context=context))
        owned_cache = not dataframe.is_cached
        if owned_cache:
            dataframe.persist(StorageLevel.MEMORY_AND_DISK)
        evidence, metadata = source_snapshot_projection(dataframe, _source_snapshot_keys(identity, context))
        evidence.persist(StorageLevel.MEMORY_AND_DISK)
        metadata.update(version=2, context_key=context_key, physical=descriptor["physical"],
            parent_observation_id=head["observation_id"] if head else None, totals=_source_evidence_totals(evidence))
        metadata = json.loads(json.dumps(metadata))
        schema_changed = bool(previous_meta and metadata["schema"] != previous_meta["schema"])
        keyed = bool(previous_meta and metadata["keys"] and metadata["keys"] == previous_meta["keys"]
            and all(dict(metadata["schema"]).get(key) == dict(previous_meta["schema"]).get(key) for key in metadata["keys"]))
        comparison = (compare_source_snapshot_evidence(evidence, previous, keyed=keyed) if previous is not None else
            {"added_count": None, "removed_count": None, "modified_count": None, "ambiguous_count": None, "samples": {}})
        changed = previous is not None and (schema_changed or any(comparison.get(key) for key in
            ("added_count", "removed_count", "modified_count")))
        observation_id = str(uuid4())
        audit = build_pipeline_audit_fields(config=context["config"], active_workspace_id=plan.workspace_id, runtime_context=context)
        header = {**audit, "record_id": _processing_state_id(context_key, observation_id), "record_type": "source_snapshot",
            "status": "observed", "observation_id": observation_id, "pipeline_id": plan.pipeline_id, "run_id": plan.plan_id,
            "workspace_id": plan.workspace_id, "source_table_id": source_id, "source_table_name": identity["table_name"],
            "observed_at": now, "row_count": metadata["totals"]["rows"], "content_fingerprint": metadata["totals"]["fingerprint"],
            "snapshot_payload_json": json.dumps(metadata, sort_keys=True)}
        if persistence_permitted(context):
            _persist_source_snapshot(evidence, header, context=context)
        candidates[source_id] = header
        result.update(comparison, status="changes_detected" if changed else "no_change" if previous is not None else "baseline_pending",
            changed=bool(changed), historical_checked=previous is not None, schema_changed=schema_changed,
            identity_strategy="key" if keyed or (previous is None and metadata["keys"]) else "content_multiset",
            row_count=metadata["totals"]["rows"], context_key=context_key, observation_id=observation_id,
            reason=("Initial exact snapshot; no historical change counts are known. " if previous is None else
                    "Complete-source comparison. ") + metadata["identity_reason"], baseline_status="pending_finalization")
    except Exception as exc:
        candidates.pop(source_id, None)
        result.update(status="observation_failed", changed=None, historical_checked=False,
            reason="Complete source or accepted snapshot could not be verified; inspect access and snapshot integrity.",
            error_type=type(exc).__name__)
    finally:
        if evidence is not None:
            evidence.unpersist()
        if owned_cache:
            dataframe.unpersist()
    requires_intervention = source_drift_requires_intervention(result)
    addition_only = bool(result.get("changed")) and not requires_intervention
    result.update(requires_intervention=requires_intervention,
        can_continue=not (policy["source_drift_block"] and requires_intervention),
        action="Block" if policy["source_drift_block"] and not addition_only else "Warn",
        severity="blocking" if policy["source_drift_block"] and not addition_only else "warning")
    if result["status"] in {"changes_detected", "observation_failed"}:
        result["investigation_query"] = source_drift_investigation_query(plan, source_id)
    try:
        _record_source_drift_result(result, context=context, table_id=source_id, table_name=identity["table_name"])
    except Exception as exc:
        candidates.pop(source_id, None)
        result.update(status="observation_failed", requires_intervention=True, can_continue=not policy["source_drift_block"],
            action="Block" if policy["source_drift_block"] else "Warn",
            severity="blocking" if policy["source_drift_block"] else "warning",
            reason="Source Drift diagnostics could not be persisted; no baseline will be accepted.", error_type=type(exc).__name__)
    observations[source_id] = result
    return result


def source_drift_investigation_query(plan, source_id, *, evaluation_id=None):
    """Build an executable, scoped next-cell query with actual runtime identifiers."""
    schema = metadata_table_physical_schema(plan.runtime_context["config"], "METADATA_GUARDRAIL_RESULTS")
    return ("from fabricops_kit import read_lakehouse_table\nfrom pyspark.sql import functions as F\n"
            f"diagnostics = read_lakehouse_table('METADATA_GUARDRAIL_RESULTS', store='Metadata', schema={schema!r})\n"
            "display(diagnostics.where(\n"
            f"    (F.col('run_id') == {plan.plan_id!r})\n"
            f"    & ((F.col('table_id') == {source_id!r}) | (F.col('rule_type') == 'pipeline_observation'))\n"
            "    & (F.col('guardrail_type') == 'source_drift')\n"
            f"    & (F.get_json_object('result_payload_json', '$.pipeline_id') == {plan.pipeline_id!r})\n"
            + (f"    & (F.get_json_object('result_payload_json', '$.evaluation_id') == {evaluation_id!r})\n" if evaluation_id else "")
            + ").select('table_name', 'table_id', 'rule_type', 'status', 'can_continue', 'reason', 'result_payload_json', '_committed_at'))")


@ExecutionTiming.activity("Source Drift", action='Source Drift')
def evaluate_pipeline_source_drift(plan, *, verbose=False, spark_session=None):
    """Close the Read set and consolidate every source before any target publication."""
    policy = validate_source_drift_configuration(plan.evidence.get("source_drift_policy"))
    if not policy["source_drift_enabled"]:
        return {"status": "disabled", "can_continue": True, "sources": []}
    if "source_drift_decision" in plan.evidence:
        decision = plan.evidence["source_drift_decision"]
        if not decision["can_continue"]:
            error = RuntimeError("Source Drift blocks publication; restore the source or review source_drift_block=False in a new run.")
            error.result = decision
            raise error
        return decision
    identities = json.loads(plan.participants_json)
    source_ids = {tid for tid, identity in identities.items() if "source" in identity["roles"] and identity.get("asset_type") != "FILE"}
    observations = plan.evidence.get("source_drift_observations", {})
    missing = source_ids - set(observations)
    results = [observations[tid] for tid in sorted(source_ids & set(observations))]
    unavailable = bool(missing) or any(row["status"] == "observation_failed" for row in results)
    changed = any(row.get("changed") for row in results)
    requires_intervention = unavailable or any(source_drift_requires_intervention(row) for row in results)
    allowed = not missing and not (policy["source_drift_block"] and requires_intervention)
    decision = {"status": "blocked" if not allowed else "warning" if unavailable or changed else "not_due"
        if not results or all(row["status"] == "not_due" for row in results) else "baseline_pending"
        if any(row["status"] == "baseline_pending" for row in results) else "no_change",
        "can_continue": allowed, "requires_intervention": requires_intervention, "sources": results, "source_ids": sorted(source_ids),
        "missing_source_ids": sorted(missing), "enabled": True, "interval_days": policy["source_drift_interval_days"],
        "block": policy["source_drift_block"], "observed": sum(row["status"] != "not_due" for row in results),
        "skipped": sum(row["status"] == "not_due" for row in results), "baseline_status": "pending_finalization"}
    for name in ("added_count", "removed_count", "modified_count", "ambiguous_count"):
        decision[name] = sum(row[name] for row in results) if results and all(row.get(name) is not None for row in results) else None
    plan.evidence["source_drift_reads_closed"] = True
    context = {**plan.runtime_context, "execution_plan": plan, "_spark_session": spark_session, "_fabricops_suppress_io_log": True}
    try:
        _record_source_drift_result({**decision, "sources": [{k: v for k, v in row.items() if k not in {"samples", "investigation_query"}} for row in results],
            "pipeline_id": plan.pipeline_id, "action": "Block" if not allowed else "Warn",
            "severity": "blocking" if not allowed else "warning", "reason": "All required sources must be read before Write." if missing else "Consolidated complete-source decision."},
            context=context, rule_type="pipeline_observation")
    except Exception as exc:
        unavailable = True
        decision.update(status="observation_failed", can_continue=not policy["source_drift_block"] and not missing,
            diagnostics_error_type=type(exc).__name__)
    if unavailable or not decision["can_continue"]:
        plan.evidence["source_drift_candidates"] = {}
        decision["baseline_status"] = "not_eligible"
    plan.evidence["source_drift_decision"] = decision
    if verbose:
        counts = " · ".join(name.removesuffix("_count").title() + ": " +
            (str(decision[name]) if decision[name] is not None else "unknown") for name in
            ("added_count", "removed_count", "modified_count"))
        ExecutionTiming.emit(f"FabricOps SOURCE DRIFT · Sources: {len(source_ids)} · Observed: {decision['observed']} · Skipped: {decision['skipped']}")
        ExecutionTiming.emit(counts + f" · Decision: {decision['status']} · Publication: {'Allowed' if decision['can_continue'] else 'Blocked'}")
    if not decision["can_continue"]:
        error = RuntimeError("Source Drift blocks publication. Read every source before any Write; review complete-source diagnostics in a new execution.")
        error.result = decision
        raise error
    return decision


def record_pipeline_publication(target_table_id, status, *, receipt=None, context=None):
    """Retain exact publication outcomes for the final source baseline boundary."""
    plan = (context or {}).get("execution_plan")
    if plan is not None:
        plan.evidence.setdefault("publication_outcomes", {})[target_table_id] = {"status": status, "receipt": receipt}


@ExecutionTiming.activity("Source Drift baseline acceptance", action='Source Drift')
def accept_pipeline_source_snapshots(plan, *, spark_session=None):
    """Conditionally accept all complete source candidates after verified finalization."""
    candidates = plan.evidence.get("source_drift_candidates", {})
    if not candidates or not plan.permits_persistence:
        plan.evidence.setdefault("source_snapshot_acceptance", {"status": "diagnostic_only" if not plan.permits_persistence else
            "not_due" if plan.evidence.get("source_drift_decision", {}).get("status") == "not_due" else "not_eligible"})
        return
    if (plan.evidence.get("final_result", {}).get("status") not in {"succeeded", "ungoverned_completed"}
            or plan.evidence["final_result"].get("boundary_completed") is not True):
        raise RuntimeError("Successful confirmed whole-run finalization is required for source baseline acceptance.")
    if not plan.evidence.get("source_drift_decision", {}).get("can_continue"):
        raise RuntimeError("A consolidated Source Drift decision is required.")
    from delta.tables import DeltaTable
    from pyspark.sql import functions as F
    context = {**plan.runtime_context, "execution_plan": plan, "_spark_session": spark_session, "_fabricops_suppress_io_log": True}
    identities = json.loads(plan.participants_json)
    observations = plan.evidence.get("source_drift_observations", {})
    expected_sources = {tid for tid, identity in identities.items()
                        if "source" in identity["roles"] and identity.get("asset_type") != "FILE"}
    expected_candidates = {tid for tid, row in observations.items() if row["status"] != "not_due"}
    if (set(observations) != expected_sources or expected_candidates != set(candidates)
            or any(not row.get("can_continue", True) or row["status"] == "observation_failed" for row in observations.values())):
        raise RuntimeError("Partial or blocked source observations cannot accept a baseline.")
    for tid, identity in identities.items():
        if "target" not in identity["roles"]:
            continue
        outcome = plan.evidence.get("publication_outcomes", {}).get(tid, {})
        receipt = outcome.get("receipt")
        if ((not receipt and outcome.get("status") in {"empty_incremental_scope", "no_unseen_hashes"})
                or (receipt and receipt.get("run_id") != plan.plan_id)):
            plan.evidence["source_snapshot_acceptance"] = {"status": "not_eligible",
                "reason": "A required Write has no publication from this execution; prior-run recovery cannot accept a new source snapshot.",
                "target_table_id": tid}
            return
        if not receipt or not _physical_target_has_publication({**identity,
                "store_type": identity.get("store_type") or identity.get("store_kind")}, receipt, context=context):
            raise RuntimeError("All required target publications must be confirmed; nonpublishing Writes cannot accept source baselines.")
    records = []
    for source_id, header in candidates.items():
        metadata = json.loads(header["snapshot_payload_json"])
        key = metadata["context_key"]
        state = _source_snapshot_state(context).where(F.col("source_table_id") == source_id)
        _, actual_meta, actual_header = _validated_source_snapshot(state, header["observation_id"], context_key=key)
        if actual_meta != metadata or actual_header["content_fingerprint"] != header["content_fingerprint"]:
            raise RuntimeError("Candidate source snapshot changed before acceptance.")
        head = {**header, "record_id": _processing_state_id("source_drift_head", key),
            "record_type": "source_drift_baseline", "status": "committed", "accepted_at": datetime.now(UTC)}
        records.extend([head, {**head, "record_id": _processing_state_id(head["record_id"], header["observation_id"], "acceptance"),
            "record_type": "source_snapshot_acceptance"}])
    spark = get_spark_session(spark_session, context=context)
    frame = spark.createDataFrame(records, processing_state_schema())
    path = processing_state_path(context)
    target = DeltaTable.forPath(spark, path)
    validate_processing_state_isolation(target)
    parent = "get_json_object(source.snapshot_payload_json, '$.parent_observation_id')"
    same = f"target.observation_id <=> {parent}"
    values = {name: f"source.`{name}`" for name in frame.columns}
    values["observation_id"] = f"CASE WHEN ({same}) OR target.observation_id = source.observation_id THEN source.observation_id ELSE raise_error('Source baseline advanced concurrently; repeat from Read.') END"
    inserted = {name: f"source.`{name}`" for name in frame.columns}
    inserted["observation_id"] = f"CASE WHEN source.record_type <> 'source_drift_baseline' OR {parent} IS NULL THEN source.observation_id ELSE raise_error('Source baseline disappeared; repeat from Read.') END"
    try:
        retry_delta_metadata(lambda: target.alias("target").merge(frame.alias("source"), "target.record_id = source.record_id")
            .whenMatchedUpdate(condition="source.record_type = 'source_drift_baseline' AND NOT (target.observation_id <=> source.observation_id)", set=values)
            .whenNotMatchedInsert(values=inserted).execute())
    except Exception:
        # Immutable acceptance receipts survive a later legitimate head advance.
        expected = {row["record_id"]: row["observation_id"] for row in records if row["record_type"] == "source_snapshot_acceptance"}
        try:
            accepted = _source_snapshot_state(context).where(F.col("record_id").isin(*expected)
                & (F.col("status") == "committed")).select("record_id", "observation_id").collect()
        except Exception as verification_error:
            error = RuntimeError("Source baseline acceptance outcome is unknown; inspect immutable acceptance records before retrying.")
            error.outcome_unknown = True
            raise error from verification_error
        if len(accepted) != len(expected) or {row["record_id"]: row["observation_id"] for row in accepted} != expected:
            raise
    plan.evidence["source_snapshot_acceptance"] = {"status": "accepted", "source_ids": sorted(candidates)}


@ExecutionTiming.activity("Freeze publication input", action="Write preparation")
def materialize_pipeline_write_snapshot(dataframe):
    """Freeze writer input, preferring a configured recoverable Spark checkpoint."""
    spark = getattr(dataframe, "sparkSession", None)
    directory = spark.sparkContext.getCheckpointDir() if spark is not None else None
    if isinstance(directory, str) and directory:
        # Reliable checkpoints retain a filesystem lineage after cache release
        # or executor loss. Spark owns their lifecycle; unpersist must not delete
        # the checkpoint files while a returned DataFrame can still reference them.
        return dataframe.checkpoint(eager=True)
    snapshot = dataframe.localCheckpoint(eager=True)
    checkpoint_rdd = snapshot._jdf.logicalPlan().rdd()
    dataframe_unpersist = snapshot.unpersist

    def release_snapshot(blocking=False):
        error = None
        try:
            dataframe_unpersist(blocking)
        except Exception as exc:
            error = exc
        try:
            checkpoint_rdd.unpersist(blocking)
        except Exception as exc:
            if error is None:
                raise
            error.add_note(f"Checkpoint cleanup also failed ({type(exc).__name__}).")
        if error is not None:
            raise error
        return snapshot

    # DataFrame.unpersist() only addresses SQL cache-manager entries; a local
    # checkpoint owns a separate persisted RDD. Keep the native caller-facing
    # cleanup method while extending this snapshot instance to release both.
    snapshot.unpersist = release_snapshot
    return snapshot


class PublicationBatch:
    """Bind an immutable prepared batch to a durable, exact target-write marker.

    The content identity includes processing, source membership and target identity.
    A staged receipt binds that identity to a fresh (activity, timestamp) pair;
    both audit literals are written atomically with the business rows. Legacy
    activity-only observations are deliberately ineligible for automatic recovery.
    """

    def __init__(self, dataframe, *, identity, processing, source_table_ids, audit, context):
        """Retain the publication boundary without evaluating Spark data."""
        self.dataframe = add_row_hash(dataframe)
        self.identity = identity
        self.processing = processing
        self.source_table_ids = source_table_ids
        self.audit = dict(audit)
        self.context = context
        self.already_applied = False
        self.finalization_recovery = False
        self.complete_overwrite = False
        self.receipt = {}
        self.publication_snapshot = []
        self._pending_caller_snapshot = None
        self._snapshot_totals = None
        self.snapshot_output_rows = None
        self._owns_cache = processing["load_strategy"] not in {"append_all", "overwrite"}

    def __enter__(self):
        """Materialize and identify the exact input before staging or writing."""
        from pyspark import StorageLevel
        from pyspark.sql import functions as F

        self.audit["_committed_at"] = datetime.now(UTC)
        try:
            if self._owns_cache:
                self.dataframe.persist(StorageLevel.MEMORY_AND_DISK)
            else:
                # These strategies publish every input row unchanged. Freeze once
                # before totals so retries, the sink and caller see identical rows.
                self.dataframe = self.materialize_caller_snapshot(add_target_audit_fields(self.dataframe, self.audit))
            names = sorted(name for name in self.dataframe.columns
                           if name not in {*_TARGET_AUDIT_COLUMNS, *_SCD2_LIFECYCLE_COLUMNS, "_row_hash"}
                           and not name.startswith(_DEFAULT_PROFILE_EXCLUDE_PREFIXES))
            if not names:
                raise ValueError("A publication batch must contain business columns.")
            totals = self._snapshot_totals
            if self.processing["load_strategy"] == "append_new_only":
                # Estimate in the existing reduction. Never include a probabilistic
                # statistic in batch identity, retry evidence or output counts.
                totals = row_hash_totals(self.dataframe, F.approx_count_distinct("_row_hash").alias("estimated_keys"))
                estimate = totals.pop("estimated_keys")
                self.anti_first = totals["rows"] > 0 and estimate >= 0.9 * totals["rows"]
            elif totals is None:
                totals = row_hash_totals(self.dataframe)
            self.input_rows = totals["rows"]
            boundary = {
                "workspace_id": self.context["scope_workspace_id"], "target": self.identity["table_id"],
                "sources": sorted(self.source_table_ids), "processing": self.processing,
                "schema": [(n, self.dataframe.schema[n].dataType.jsonValue()) for n in names],
                "content": totals,
            }
            batch_id = hashlib.sha256(json.dumps(boundary, sort_keys=True, default=str).encode()).hexdigest()
            # Content identifies recovery; execution identifies a new user publication.
            # A fresh Overwrite/Append All must execute even for identical content.
            content_id = batch_id
            incremental = incremental_publication_scopes(workspace_id=self.context["scope_workspace_id"],
                activity_id=source_observation_run_id(self.context) or str(self.audit["_activity_id"]),
                target_table_id=self.identity["table_id"], source_table_ids=self.source_table_ids)
            execution_id = source_observation_run_id(self.context) or str(self.audit["_activity_id"])
            journal = getattr(self.context.get("execution_plan"), "evidence", self.context)
            # Successful acceptance clears transient checkpoints. Retained-frame
            # retries must keep the identity chosen when this execution admitted it.
            classifications = journal.setdefault("publication_scopes", {})
            self.execution_scoped = classifications.setdefault((execution_id, content_id),
                self.processing["load_strategy"] == "overwrite" or (
                    self.processing["load_strategy"] == "append_all" and not incremental))
            if self.execution_scoped:
                batch_id = f"{content_id}:{execution_id}"
            self.receipt = {"batch_id": batch_id, "activity_id": self.audit["_activity_id"],
                            "committed_at": self.audit["_committed_at"].isoformat(), "input_rows": self.input_rows,
                            "run_id": source_observation_run_id(self.context),
                            "strategy": self.processing["load_strategy"]}
            execution_id = source_observation_run_id(self.context) or str(self.audit["_activity_id"])
            journal = getattr(self.context.get("execution_plan"), "evidence", self.context)
            recoveries = journal.setdefault("publication_recoveries", {})
            alias_key = (execution_id, content_id)
            alias = recoveries.get(alias_key)
            if alias and _accepts_publication_receipt(self, alias):
                self.receipt, self.already_applied = alias, True
            history = read_processing_state(context=self.context)
            receipts = []
            history_rows = _processing_state_rows(history,
                workspace_id=self.context["scope_workspace_id"], target_table_id=self.identity["table_id"])
            for row in history_rows:
                if (row.get("record_type") != "publication_receipt" or row.get("workspace_id") != self.context["scope_workspace_id"]
                        or row.get("target_table_id") != self.identity["table_id"]):
                    continue
                receipt = _publication_receipt(row, history_rows)
                if (receipt.get("batch_id") == batch_id or (
                        self.execution_scoped
                        and row.get("status") == "staged"
                        and str(receipt.get("batch_id", "")).split(":", 1)[0] == content_id
                    )) and receipt not in receipts:
                    receipts.append(receipt)
            for receipt in receipts:
                if _accepts_publication_receipt(self, receipt):
                    self.receipt = receipt
                    self.already_applied = True
                    break
            if not self.already_applied:
                receipt = _find_applied_publication(
                    self.identity, batch_id, context=self.context, spark_session=self.dataframe.sparkSession,
                )
                # The lookup has just verified the exact receipt and target marker.
                # Keyed strategies still need a fresh check of the current head.
                if receipt and _publication_is_current(self, receipt):
                    self.receipt = receipt
                    self.already_applied = True
            if self.already_applied and self.receipt["batch_id"] != batch_id:
                recoveries[alias_key] = dict(self.receipt)
            if self.already_applied:
                _verify_retry_observations(self, history_rows)
                self._freeze_publication_snapshot(history_rows)
            _verify_publication_progress(self, history_rows)
            self._active_sources = {
                key: [dict(row) for row in _PENDING_SOURCE_OBSERVATIONS.get(key, [])]
                for source_id in self.source_table_ids
                for key in [(self.context["scope_workspace_id"], source_observation_run_id(self.context) or str(self.audit["_activity_id"]), source_id, self.identity["table_id"])]
            }
            _ACTIVE_PUBLICATION_SOURCES.update(self._active_sources)
            return self
        except BaseException as exc:
            self._active_sources = {}
            self.__exit__(type(exc), exc, exc.__traceback__)
            raise

    def _freeze_publication_snapshot(self, history):
        """Bind retry acknowledgement to the full durable membership of the winning receipt."""
        publication_id = _processing_state_id(
            self.context["scope_workspace_id"], self.identity["table_id"], self.receipt["batch_id"],
            self.receipt["activity_id"], self.receipt["committed_at"],
        )
        self.publication_snapshot = [dict(row) for row in history
            if row.get("publication_id") == publication_id
            and row.get("workspace_id") == self.context["scope_workspace_id"]
            and row.get("target_table_id") == self.identity["table_id"]]
        self.finalization_recovery = any(row.get("status") == "staged" for row in self.publication_snapshot)

    def confirm(self):
        """Refuse metadata advancement if a writer silently omitted this batch."""
        if self.input_rows == 0 and self.processing["load_strategy"] in {"scd1", "scd2"}:
            # An empty keyed input cannot change business rows or advance a
            # watermark; no-op merges may legitimately leave no Delta commit.
            return
        if not _physical_target_has_publication(self.identity, self.receipt, context=self.context):
            # A concurrent identical append may have won Delta's transaction
            # identity. Accept its exact receipt, never the loser's timestamp.
            receipt = _find_applied_publication(
                self.identity, self.receipt["batch_id"], context=self.context, spark_session=self.dataframe.sparkSession,
            )
            if receipt:
                self.receipt = receipt
                self.already_applied = True
                history = read_processing_state(context=self.context)
                self._freeze_publication_snapshot(_processing_state_rows(history,
                    workspace_id=self.context["scope_workspace_id"], target_table_id=self.identity["table_id"]))
                return
            raise RuntimeError(
                "Physical publication did not establish the exact batch receipt; "
                "Source Observation was not committed. Inspect the target before retrying."
            )
        return record_confirmed_hash_version(self)

    def materialize_caller_snapshot(self, dataframe):
        """Detach the exact writer input and retain it until caller hand-off."""
        if self._pending_caller_snapshot is not None:
            if dataframe is not self._pending_caller_snapshot:
                raise RuntimeError("Cannot substitute a different publication snapshot.")
            return dataframe
        fragment = capture_write_lineage(dataframe, context=self.context,
            table_id=self.identity["table_id"], write_mode=self.processing["load_strategy"])
        observation = None
        count_output = self.processing["load_strategy"] == "append_new_only" and not self.already_applied
        if count_output or not self._owns_cache:
            # Capture lineage before attaching metrics to the exact writer input.
            observation = f"publication_{uuid4().hex}"
            try:
                from pyspark.sql import functions as F

                aggregates = [F.count("*").alias("rows")] if count_output else _row_hash_aggregates()
                dataframe = dataframe.observe(observation, *aggregates)
            except Exception:
                # Registration is lazy. Never retry an actual checkpoint action.
                observation = None
        snapshot = materialize_pipeline_write_snapshot(dataframe)
        self._pending_caller_snapshot = snapshot
        if observation is not None:
            if count_output:
                self.snapshot_output_rows = _checkpoint_output_rows(dataframe, observation)
            else:
                self._snapshot_totals = _checkpoint_hash_totals(dataframe, observation)
        bridge_write_snapshot(snapshot, fragment, context=self.context)
        return self._pending_caller_snapshot

    def transfer_caller_snapshot(self):
        """Transfer cleanup ownership of the detached writer input to the caller."""
        snapshot = self._pending_caller_snapshot
        if snapshot is None:
            raise RuntimeError("The publication input snapshot has not been materialized.")
        self._pending_caller_snapshot = None
        return snapshot

    def __exit__(self, exc_type, exc, traceback):
        """Release internal caches and any snapshot not transferred to the caller."""
        frames = []
        if getattr(self, "target_hashes", None) is not None and self.target_hashes.is_cached:
            frames.append(self.target_hashes)
        if self._pending_caller_snapshot is not None:
            frames.append(self._pending_caller_snapshot)
        for key, captured in self._active_sources.items():
            if _ACTIVE_PUBLICATION_SOURCES.get(key) == captured:
                _ACTIVE_PUBLICATION_SOURCES.pop(key, None)
        if self._owns_cache:
            frames.append(self.dataframe)
        for frame in frames:
            try:
                frame.unpersist()
            except Exception as cleanup_error:
                if exc is not None:
                    exc.add_note(f"Write cache cleanup also failed ({type(cleanup_error).__name__}).")
                ExecutionTiming.emit(f"Write cache cleanup warning ({type(cleanup_error).__name__}); publication outcome is unchanged.")


def _source_observation_signature(rows):
    """Compare source states without activity, capture IDs or audit timestamps."""
    fields = ("partition_value", "row_count", "min_change_value", "max_change_value", "content_fingerprint", "is_present", "partition_column", "change_column", "watermark_type")
    return sorted({json.dumps({name: row.get(name) for name in fields}, sort_keys=True, default=str) for row in rows})


def _verify_retry_observations(batch, history):
    """Refuse to attach a newer Read's checkpoint to an already-published frame."""
    for source_id in batch.source_table_ids:
        key = (batch.context["scope_workspace_id"], source_observation_run_id(batch.context) or str(batch.audit["_activity_id"]), source_id, batch.identity["table_id"])
        for pending, record_type in (
            (_PENDING_SOURCE_OBSERVATIONS.get(key, []), "incremental_checkpoint"),
        ):
            if not pending:
                continue
            candidates = {}
            for row in history:
                if (row.get("workspace_id") == batch.context["scope_workspace_id"] and row.get("source_table_id") == source_id
                        and row.get("target_table_id") == batch.identity["table_id"] and row.get("record_type") == record_type
                        and _publication_receipt(row, history) == batch.receipt):
                    candidates.setdefault(row["observation_id"], []).append(row)
            if not any(_source_observation_signature(pending) == _source_observation_signature(rows) for rows in candidates.values()):
                raise RuntimeError(
                    "The already-published prepared batch does not match this Read's pending source observations. "
                    "Publish the DataFrame prepared from the pending Read; the checkpoint was not advanced."
                )


def _verify_publication_progress(batch, history):
    """Reject a retained batch after another run has advanced its source checkpoint."""
    execution_id = source_observation_run_id(batch.context) or str(batch.audit["_activity_id"])
    for source_id in batch.source_table_ids:
        scope = _INCREMENTAL_SOURCE_SCOPES.get((batch.context["scope_workspace_id"], execution_id, source_id, batch.identity["table_id"]))
        if not scope or not scope.get("has_data"):
            continue
        accepted = _latest_source_target_observation(
            history, source_table_id=source_id, target_table_id=batch.identity["table_id"], workspace_id=batch.context["scope_workspace_id"],
        )
        progress = max((row["max_change_value"] for row in accepted if row.get("max_change_value") is not None), key=_progress_key, default=None)
        expected = [None if scope.get("seeded") else scope.get("after")]
        if batch.already_applied:
            expected.append(scope.get("through"))
        if not any((progress is None and value is None) or (
            progress is not None and value is not None and _progress_key(progress) == _progress_key(value)
        ) for value in expected):
            raise RuntimeError(
                "The source checkpoint advanced after this batch's Read in another pipeline run. "
                "Start a new run and repeat Read, Transform and Write; the retained batch was not published."
            )


def _accepts_publication_receipt(batch, receipt):
    """Require current target state before suppressing a keyed SCD merge."""
    if not _physical_target_has_publication(batch.identity, receipt, context=batch.context):
        return False
    return _publication_is_current(batch, receipt)


def _publication_is_current(batch, receipt):
    """Check the current head after physical attestation in this attempt."""
    if batch.processing["load_strategy"] not in {"scd1", "scd2", "append_new_only"}:
        return True
    if batch.identity.get("store_type") == "lakehouse":
        from delta.tables import DeltaTable

        _store, _table, _schema, path = resolve_configured_lakehouse_table(
            batch.identity["store"], batch.identity["table_name"], batch.identity.get("schema"), context=batch.context,
        )
        latest = DeltaTable.forPath(batch.dataframe.sparkSession, path).history(1).select("userMetadata").first()
        return latest["userMetadata"] == json.dumps(dict(receipt), sort_keys=True)
    schema = str(batch.identity["schema"]).replace("]", "]]")
    table = str(batch.identity["table_name"]).replace("]", "]]")
    latest = read_warehouse_query(
        f"SELECT MAX([_committed_at]) AS fabricops_latest_publication FROM [{schema}].[{table}]",
        store=batch.identity["store"], context=batch.context,
    ).first()["fabricops_latest_publication"]
    instant = datetime.fromisoformat(receipt["committed_at"]).astimezone(UTC).replace(tzinfo=None)
    return latest is not None and latest.replace(tzinfo=None) == instant


@ExecutionTiming.activity("Publication receipt lookup", action="Publication verification")
def _find_applied_publication(identity, batch_id, *, context, spark_session):
    """Find the exact winning Delta receipt, including source-free publications."""
    if identity.get("store_type") != "lakehouse":
        return None
    from delta.tables import DeltaTable
    from pyspark.sql import functions as F

    _store, _table, _schema, path = resolve_configured_lakehouse_table(
        identity["store"], identity["table_name"], identity.get("schema"), context=context,
    )
    if not DeltaTable.isDeltaTable(spark_session, path):
        return None
    commits = DeltaTable.forPath(spark_session, path).history().where(
        F.get_json_object("userMetadata", "$.batch_id") == batch_id
    ).select("userMetadata").collect()
    for commit in commits:
        receipt = json.loads(commit["userMetadata"])
        if _physical_target_has_publication(identity, receipt, context=context):
            return receipt
    return None


def processing_state_schema():
    """Build the physical schema shared by runtime and operator setup."""
    return build_metadata_schema(
        "Processing State",
        [
            ("record_id", "string", False),
            ("record_type", "string", False),
            ("status", "string", False),
            ("observation_id", "string"),
            ("run_id", "string"),
            ("pipeline_id", "string"),
            ("source_table_id", "string"),
            ("source_table_name", "string"),
            ("target_table_id", "string"),
            ("target_table_name", "string"),
            ("workspace_id", "string", False),
            ("observed_at", "timestamp"),
            ("accepted_at", "timestamp"),
            ("partition_column", "string"),
            ("change_column", "string"),
            ("watermark_type", "string"),
            ("partition_value", "string"),
            ("row_count", "long"),
            ("min_change_value", "string"),
            ("max_change_value", "string"),
            ("content_fingerprint", "string"),
            ("is_present", "boolean"),
            ("publication_id", "string"),
            ("publication_batch_id", "string"),
            ("publication_activity_id", "string"),
            ("publication_at", "timestamp"),
            ("publication_input_rows", "long"),
            ("publication_strategy", "string"),
            ("snapshot_payload_json", "string"),
            *audit_schema_fields(),
        ],
    )


def validate_processing_state_schema(schema):
    """Check exact field names and types independently of Delta nullability."""
    def fields_by_type(value):
        return {field.name: metadata_schema_type_name(field.dataType) for field in value.fields}

    if fields_by_type(schema) != fields_by_type(processing_state_schema()):
        raise RuntimeError(
            "Incompatible Processing State schema. Existing checkpoints and publication receipts are preserved."
        )


def validate_processing_state_isolation(target):
    """Require Serializable isolation for concurrent Source Drift baseline acceptance."""
    properties = target.detail().select("properties").first()["properties"]
    if properties.get("delta.isolationLevel") != "Serializable":
        raise RuntimeError(
            "Processing State requires Serializable Delta isolation. "
            "Set the existing store's delta.isolationLevel property to Serializable and rerun setup."
        )


def processing_state_path(context):
    """Resolve the operational Delta table in the configured shared Lakehouse."""
    store, _, _, path = resolve_configured_lakehouse_table(
        "Metadata", PROCESSING_STATE_TABLE, PROCESSING_STATE_SCHEMA, context=context,
    )
    if not store.schema_enabled:
        raise ValueError("The Processing State Lakehouse must be schema-enabled.")
    return path


def read_processing_state(*, context):
    """Read Processing State, surfacing missing or inaccessible storage."""
    path = processing_state_path(context)
    try:
        return read_delta_path(get_spark_session(context=context), path)
    except Exception as exc:
        raise RuntimeError(
            f"Unable to read {PROCESSING_STATE_SCHEMA}.{PROCESSING_STATE_TABLE}. Check access "
            f"in the configured Lakehouse and run setup_metadata_tables() if needed. {exc}"
        ) from None


def _validate_processing_state_schema(history):
    """Check column compatibility without submitting an empty Spark query."""
    required = set(processing_state_schema().fieldNames()) - {"snapshot_payload_json"}
    if hasattr(history, "columns") and (
        required - set(history.columns) or {"observation_status", "publication_payload_json"} & set(history.columns)
    ):
        raise RuntimeError("Incompatible Processing State schema; existing progress is preserved and cannot be inferred safely.")


@ExecutionTiming.activity("Processing State collection", action="Processing State")
def _processing_state_rows(history, *, workspace_id=None, target_table_id=None, recovery_source=None):
    """Collect only one publication scope, retaining all its source and receipt members."""
    _validate_processing_state_schema(history)
    snapshot_types = {"source_snapshot", "source_row_evidence", "source_drift_baseline", "source_snapshot_acceptance"}
    if hasattr(history, "where"):
        from pyspark.sql import functions as F
        if workspace_id is not None:
            history = history.where(F.col("workspace_id") == workspace_id)
        if target_table_id is not None:
            history = history.where(F.col("target_table_id") == target_table_id)
        history = history.where(F.col("record_type").isNull() | ~F.col("record_type").isin(*snapshot_types))
        if recovery_source is not None:
            from pyspark.sql import Window
            # Incremental reads need only this source's checkpoints and all members
            # of its staged publications. Keep malformed rows for validation below.
            kind, status = F.col("record_type"), F.col("status")
            source = F.col("source_table_id") == recovery_source
            valid = (F.col("record_id").isNotNull() & (F.col("record_id") != "") & (
                ((kind == "source_observation") & (status == "observed"))
                | (kind.isin("incremental_checkpoint", "drift_baseline", "full_source_baseline", "publication_receipt")
                   & status.isin("staged", "committed"))))
            staged = F.max(F.when(source & (status == "staged"), 1).otherwise(0)).over(Window.partitionBy("publication_id"))
            history = (history.withColumn("_needs_recovery", staged)
                .where((F.col("_needs_recovery") == 1) | (source & (kind == "incremental_checkpoint"))
                    | ~F.coalesce(valid, F.lit(False))).drop("_needs_recovery"))
    rows = [row for row in observation_rows(history) if row.get("record_type") not in snapshot_types
            and (workspace_id is None or row.get("workspace_id") == workspace_id)
            and (target_table_id is None or row.get("target_table_id") == target_table_id)]
    for row in rows:
        if ("observation_status" in row or "publication_payload_json" in row
                or row.get("record_type") not in {"source_observation", "incremental_checkpoint", "drift_baseline", "full_source_baseline", "publication_receipt"}
                or row.get("status") not in ({"observed"} if row.get("record_type") == "source_observation" else {"staged", "committed"})
                or not row.get("record_id")):
            raise RuntimeError("Incompatible or invalid Processing State record; existing progress is preserved and cannot be inferred safely.")
    return rows


def _publication_receipt(row: Mapping[str, Any], history=()) -> dict[str, Any]:
    """Resolve one typed publication receipt without copying its payload onto source rows."""
    if row.get("record_type") != "publication_receipt":
        matches = [item for item in history if item.get("record_type") == "publication_receipt"
                   and item.get("publication_id") == row.get("publication_id")
                   and item.get("workspace_id") == row.get("workspace_id")
                   and item.get("target_table_id") == row.get("target_table_id")]
        if not row.get("publication_id"):
            return {}
        if len(matches) != 1:
            raise RuntimeError("Processing State publication reference is missing or ambiguous; reconcile before retrying.")
        row = matches[0]
    receipt = {"batch_id": row.get("publication_batch_id"), "activity_id": row.get("publication_activity_id"),
               "committed_at": _watermark_timestamp(row["publication_at"]) if row.get("publication_at") else None,
               "input_rows": row.get("publication_input_rows"), "run_id": row.get("run_id"),
               "strategy": row.get("publication_strategy")}
    if not all(receipt.get(k) for k in ("batch_id", "activity_id", "committed_at", "strategy")) or receipt["input_rows"] is None:
        raise ValueError("Processing State publication receipt is incomplete.")
    # Use the same UTC spelling as receipts stored in Delta userMetadata.
    receipt["committed_at"] = datetime.fromisoformat(receipt["committed_at"].replace("Z", "+00:00")).isoformat()
    return receipt


def matches_committed_publication(table_id, workspace_id, receipt, commit_instant, *, context):
    """Match a Delta commit to the exact accepted Processing State publication."""
    from pyspark.sql import functions as F

    frame = read_processing_state(context=context).where(
        (F.col("record_type") == "publication_receipt")
        & (F.col("status") == "committed")
        & (F.col("workspace_id") == workspace_id)
        & (F.col("target_table_id") == table_id)
        & (F.col("run_id") == receipt["run_id"])
        & (F.col("publication_batch_id") == receipt["batch_id"])
    )
    # Spark transports timestamps to Python in the driver's timezone. Keep the
    # persisted publication instant unambiguous when comparing the receipt.
    rows = frame.withColumn("_publication_us", F.unix_micros("publication_at")).withColumn(
        "_accepted_us", F.unix_micros("accepted_at")
    ).limit(2).collect()
    if len(rows) != 1:
        return False
    row = rows[0].asDict()
    accepted_at = row["_accepted_us"]
    if accepted_at is None or commit_instant > accepted_at or row["_publication_us"] is None:
        return False
    row["publication_at"] = datetime.fromtimestamp(row["_publication_us"] / 1_000_000, UTC)
    return _publication_receipt(row) == receipt


@ExecutionTiming.activity("Target marker and receipt check", action="Publication verification")
def _physical_target_has_publication(
    identity: Mapping[str, Any], receipt: Mapping[str, Any], *, context: Mapping[str, Any]
) -> bool:
    """Verify both literals bound to an exact staged batch's atomic write."""
    if not receipt:
        return False
    # Preserve historical receipt facts verbatim; new strategy validation rejects append.
    if receipt.get("strategy") not in {"append", "append_all", "append_new_only", "overwrite", "scd1", "scd2"}:
        raise RuntimeError("Unsupported legacy target publication receipt; reconcile and rebuild/replay the target under the new Processing State schema before retrying.")
    store_kind = str(identity.get("store_type") or identity.get("store_kind") or "").lower()
    escaped = receipt["activity_id"].replace("'", "''")
    instant = datetime.fromisoformat(receipt["committed_at"])
    if instant.tzinfo is None:
        raise ValueError("Publication marker timestamp must include its timezone.")
    try:
        if store_kind == "lakehouse":
            from delta.tables import DeltaTable
            from pyspark.sql import functions as F

            _store, _table, _schema, path = resolve_configured_lakehouse_table(
                identity["store"], identity["table_name"], identity.get("schema"), context=context,
            )
            spark = get_spark_session(context=context)
            if not DeltaTable.isDeltaTable(spark, path):
                return False
            attested = DeltaTable.forPath(spark, path).history().where(
                F.col("userMetadata") == json.dumps(dict(receipt), sort_keys=True)
            ).limit(1).count() > 0
            if receipt.get("input_rows") == 0:
                return attested
            frame = read_lakehouse_table(
                str(identity["table_name"]), store=str(identity["store"]),
                schema=identity.get("schema"), context=context,
            ).where((F.col("_activity_id") == receipt["activity_id"]) & (F.col("_committed_at") == F.lit(instant)))
            marked = frame.limit(1).count() > 0
            if marked and not attested:
                raise RuntimeError(
                    "An exact-batch target marker exists but its Delta commit receipt is unavailable; "
                    "reconcile the publication before retrying."
                )
            return marked and attested
        elif store_kind == "warehouse":
            schema = str(identity["schema"]).replace("]", "]]")
            table = str(identity["table_name"]).replace("]", "]]")
            timestamp = instant.astimezone(UTC).replace(tzinfo=None).isoformat(timespec="microseconds")
            frame = read_warehouse_query(
                f"SELECT COUNT_BIG(*) AS fabricops_publication_rows FROM [{schema}].[{table}] "
                f"WHERE [_activity_id] = '{escaped}' AND [_committed_at] = CAST('{timestamp}' AS datetime2(6))",
                store=str(identity["store"]), context=context,
            )
            marked = int(frame.first()["fabricops_publication_rows"])
            if receipt.get("strategy") in {"append", "append_all", "append_new_only", "overwrite"}:
                if marked and marked != receipt["input_rows"]:
                    raise RuntimeError("Incomplete Warehouse publication marker count; reconcile the partial publication before retrying. Checkpoint was not advanced.")
                if receipt["input_rows"] == 0:
                    raise RuntimeError("An empty Warehouse publication has no durable row marker; reconcile before retrying.")
                return marked == receipt["input_rows"]
            return marked > 0
        else:
            return False
    except Exception as exc:
        if is_table_not_found_error(exc):
            return False
        raise


def _validate_observation_records(records):
    """Require valid state rows and a unique receipt for each publication member."""
    _processing_state_rows(records)
    for row in records:
        if row["record_type"] != "source_observation" and not _publication_receipt(row, records):
            raise ValueError("A checkpoint or baseline requires its publication receipt in the same atomic merge.")


@ExecutionTiming.activity("Processing State merge", action="Processing State")
def _merge_source_observation_records(
    records: list[dict[str, Any]], *, context: Mapping[str, Any]
) -> None:
    """Idempotently merge typed Processing State records at the configured Lakehouse table path."""
    if not records or not persistence_permitted(context):
        return
    try:
        from delta.tables import DeltaTable
    except Exception as exc:  # pragma: no cover - Fabric/Delta runtime dependency
        raise RuntimeError(
            "Delta Lake merge support is required for idempotent Source Observation commits."
        ) from exc
    spark = get_spark_session(context=context)
    frame = spark.createDataFrame(records, schema=processing_state_schema())
    path = processing_state_path(context)
    target = DeltaTable.forPath(spark, path)
    _validate_processing_state_schema(target.toDF())
    _validate_observation_records(records)
    from pyspark.sql import functions as F

    match = F.col("target.record_id") == F.col("source.record_id")
    # Give Delta a target-only filter for small receipt batches. Avoid growing
    # the physical plan with a literal list for large observation batches.
    if len(records) <= 32:
        match = match & F.col("target.record_id").isin([row["record_id"] for row in records])
        frame = frame.coalesce(1)
    (
        retry_delta_metadata(lambda: target.alias("target")
        .merge(frame.alias("source"), match)
        .whenMatchedUpdate(condition="target.status <> 'committed'", set={name: f"source.{name}" for name in frame.columns})
        .whenNotMatchedInsertAll().execute())
    )


def _recover_completed_source_observations(
    history: Any, *, config: Any, active_workspace_id: str, context: Mapping[str, Any],
    source_table_id: str, target_table_id: str,
) -> list[dict[str, Any]]:
    """Accept an entire staged publication in one Delta transaction after verification."""
    rows = _processing_state_rows(history, workspace_id=active_workspace_id, target_table_id=target_table_id,
        recovery_source=source_table_id)
    publication_ids = {row.get("publication_id") for row in rows
                       if row.get("workspace_id") == active_workspace_id and row.get("source_table_id") == source_table_id
                       and row.get("target_table_id") == target_table_id and row.get("status") == "staged"}
    if not publication_ids:
        return rows
    identity = _CURRENT_TABLE_IDENTITIES.get(str(target_table_id))
    identity = (_validated_observation_identity(config, active_workspace_id, target_table_id, identity) if identity is not None
                else resolve_catalogue_table_identity(config, active_workspace_id, target_table_id, context=dict(context)))
    recovered = []
    for publication_id in publication_ids:
        members = [row for row in rows if row.get("publication_id") == publication_id
                   and row.get("workspace_id") == active_workspace_id and row.get("target_table_id") == target_table_id]
        receipt = _publication_receipt(members[0], rows)
        if _physical_target_has_publication(identity, receipt, context=context):
            accepted_at = datetime.now(UTC)
            recovered.extend(row if row.get("status") == "committed" else
                             {**row, "status": "committed", "accepted_at": accepted_at}
                             for row in members if row.get("status") == "staged" or row.get("record_type") == "publication_receipt")
    if recovered and not persistence_permitted(context):
        context["execution_plan"].simulations.append({"check": "Source Observation recovery", "outcome": "simulated",
                                                    "source_table_id": source_table_id, "target_table_id": target_table_id})
    _merge_source_observation_records(recovered, context=context)
    if recovered:
        context.setdefault("_fabricops_source_observation_recovery", []).append({
            "source_table_id": source_table_id, "target_table_id": target_table_id,
            "status": "metadata_recovered" if persistence_permitted(context) else "recovery_simulated",
            "batches": len({row["publication_id"] for row in recovered}),
        })
    by_id = {row["record_id"]: row for row in [*rows, *recovered]}
    return list(by_id.values())


def _ensure_unambiguous_source_observation(key, pending, *, accepted=()):
    """Keep a second Read from rebinding an unpublished DataFrame's checkpoint."""
    previous = _PENDING_SOURCE_OBSERVATIONS.get(key, [])
    scope = _INCREMENTAL_SOURCE_SCOPES.get(key, {})
    if not previous or scope.get("has_data") is False:
        return
    # An in-flight Write has already frozen these exact observations. Permit
    # its next Read, but never replace another pending Read made in the meantime.
    if key in _ACTIVE_PUBLICATION_SOURCES and previous == _ACTIVE_PUBLICATION_SOURCES[key]:
        return
    if _source_observation_signature(previous) == _source_observation_signature(accepted):
        return
    if _source_observation_signature(previous) != _source_observation_signature(pending):
        raise RuntimeError(
            "A different incremental source state is already awaiting publication for this source and target. "
            "Publish or retry the existing Read's prepared DataFrame before reading newer data; "
            "the newer Read was rejected and the pending checkpoint was preserved. "
            "If that DataFrame was discarded, create a fresh pipeline plan/run and rerun Read, Transform and Write; standalone callers can restart their notebook session."
        )


def resolve_incremental_source_scope(
    *,
    source_table_id: str,
    target_table_id: str,
    observation: Any,
    initial_watermark: str | None = None,
    context=None,
) -> dict[str, Any]:
    """Resolve and stage the unconsumed scope for one source-to-target relationship."""
    config, active_workspace_id, context = resolve_fabric_context() if context is None else (context["config"], context["scope_workspace_id"], context)
    audit = build_pipeline_audit_fields(config=config, active_workspace_id=active_workspace_id, runtime_context=context)
    activity_id = source_observation_run_id(context) or str(audit["_activity_id"])
    current = observation_rows(observation)
    if not current:
        raise ValueError(f"Current source observation for {source_table_id!r} is empty.")
    history = read_processing_state(context=context)
    history = _recover_completed_source_observations(
        history,
        config=config,
        active_workspace_id=active_workspace_id,
        context=context,
        source_table_id=source_table_id,
        target_table_id=target_table_id,
    )
    previous = _latest_source_target_observation(
        history,
        source_table_id=source_table_id,
        target_table_id=target_table_id,
        workspace_id=active_workspace_id,
    )

    first = current[0]
    partition_column = str(first.get("partition_column") or "").strip()
    change_column = str(first.get("change_column") or "").strip()
    if not partition_column or not change_column:
        raise ValueError("Incremental Source Observation is missing its processing columns.")

    if partition_column != change_column:
        raise ValueError(
            "Incremental Source Observation must use one governed watermark column."
        )
    for row in previous:
        for field, value in (("change_column", change_column), ("watermark_type", first.get("watermark_type"))):
            if row.get(field) and value and row[field] != value:
                raise ValueError("Incremental checkpoint column or type changed; reconcile Processing State before retrying.")
    current_max_value = next(
        (row.get("max_change_value") for row in current if row.get("max_change_value") is not None),
        None,
    )
    if first.get("watermark_type") == "timestamp_ntz":
        for row in [*current, *previous]:
            value = row.get("max_change_value")
            if value is not None and datetime.fromisoformat(str(value)).tzinfo is not None:
                raise ValueError("TimestampNTZ history contains a timezone; the incompatible checkpoint is preserved and execution is blocked.")
    timestamp_watermark = first.get("watermark_type") != "timestamp_ntz" and (bool(first.get("watermark_type") == "timestamp") or isinstance(
        current_max_value, datetime
    ) or str(current_max_value or "").endswith("Z") or (
        isinstance(current_max_value, str)
        and len(current_max_value) >= 19
        and current_max_value[4:5] == "-"
        and current_max_value[7:8] == "-"
        and current_max_value[10:11] in {"T", " "}
        and current_max_value[13:14] == ":"
    ))
    if timestamp_watermark:
        for row in previous:
            value = row.get("max_change_value")
            if value is not None:
                if row.get("watermark_type") != "timestamp":
                    raise ValueError("Committed timestamp watermark has no matching explicit type; existing Processing State is preserved and cannot be interpreted safely.")
                row["max_change_value"] = _watermark_timestamp(value)
        for row in current:
            value = row.get("max_change_value")
            if value is not None:
                row["max_change_value"] = _watermark_timestamp(value)
            value = row.get("min_change_value")
            if value is not None:
                row["min_change_value"] = _watermark_timestamp(value)
            value = row.get("partition_value")
            if value not in (None, ""):
                row["partition_value"] = _watermark_timestamp(value)
    seeded = not previous and initial_watermark is not None
    if seeded:
        from fabricops_kit.pipeline.pipeline_write import _target_has_rows

        day = date.fromisoformat(initial_watermark)
        if day.isoformat() != initial_watermark or first.get("watermark_type") not in {"timestamp", "timestamp_ntz"}:
            raise ValueError("initial_watermark requires YYYY-MM-DD and a timestamp watermark column.")
        spark = context.get("_pipeline_spark")
        target = resolve_catalogue_table_identity(config, active_workspace_id, target_table_id,
                                                  context=context, spark_session=spark)
        if not _target_has_rows(identity=target, context=context, spark_session=spark):
            raise ValueError("initial_watermark requires an existing populated target. Verify the manual backfill.")
    has_rows = any(int(row.get("row_count") or 0) > 0 for row in current)
    pending = [dict(row) for row in current] if has_rows else []
    key = (active_workspace_id, activity_id, source_table_id, target_table_id)
    _ensure_unambiguous_source_observation(key, pending, accepted=previous)

    previous_values = [
        str(row["max_change_value"])
        for row in previous
        if row.get("max_change_value") is not None
    ]
    current_values = [
        str(row["max_change_value"])
        for row in current
        if row.get("max_change_value") is not None
    ]
    baseline = max(
        previous_values,
        key=lambda value: _progress_key(value, timestamp=timestamp_watermark),
        default=None,
    )
    current_max = max(
        current_values,
        key=lambda value: _progress_key(value, timestamp=timestamp_watermark),
        default=None,
    )

    if seeded:
        # Warehouse datetime2 is a wall clock. Its SQL literal is rendered
        # from the UTC component of the connector's TimestampType encoding.
        baseline = initial_watermark + "T23:59:59" + (".000000Z" if timestamp_watermark else ".000000")
    if not previous and not seeded:
        scope = {
            "type": "full",
            "first_run": True,
            "has_data": has_rows,
            "observed_row_count": sum(int(row.get("row_count") or 0) for row in current),
            "column": change_column,
            "through": current_max,
        }
    else:
        scope = {
            "type": "watermark",
            "first_run": False,
            "has_data": has_rows and (
                baseline is None or (current_max is not None and _progress_key(current_max) > _progress_key(baseline))
            ),
            "column": change_column,
            "after": baseline,
            "through": current_max,
        }
    if seeded:
        scope["seeded"] = True
    _PENDING_SOURCE_OBSERVATIONS[key] = pending if scope["has_data"] else []
    _INCREMENTAL_SOURCE_SCOPES[key] = scope
    return scope


def incremental_publication_scopes(
    *, workspace_id: str, activity_id: str, target_table_id: str, source_table_ids: list[str]
) -> dict[str, dict[str, Any]]:
    """Return staged incremental scopes for one exact publication boundary."""
    return {
        source_table_id: _INCREMENTAL_SOURCE_SCOPES[
            (workspace_id, activity_id, source_table_id, target_table_id)
        ]
        for source_table_id in source_table_ids
        if (workspace_id, activity_id, source_table_id, target_table_id)
        in _INCREMENTAL_SOURCE_SCOPES
    }


def snapshot_pipeline_write_observations(*, workspace_id, activity_id, target_table_id, source_table_ids, context=None):
    """Freeze source evidence so later reads cannot change a publication's checkpoint."""
    return {
        source_id: {
            "incremental": [dict(row) for row in _PENDING_SOURCE_OBSERVATIONS.get((workspace_id, activity_id, source_id, target_table_id), [])],
        }
        for source_id in source_table_ids
    }


def _processing_state_id(*values):
    """Build stable, unambiguous identities for typed records and publication links."""
    return hashlib.sha256(json.dumps(values, default=str, separators=(",", ":")).encode()).hexdigest()


def _pipeline_write_state_records(success_context, *, audit, active_workspace_id, status):
    """Build one publication receipt and its source members for a single atomic merge."""
    receipt = success_context.get("publication")
    if not receipt:
        raise ValueError("Processing State acceptance requires an exact publication receipt.")
    persisted = success_context.get("publication_snapshot") or []
    if persisted:
        return [dict(row) if status == "staged" or row["status"] == "committed" else
                {**row, "status": "committed", "accepted_at": audit["_committed_at"]} for row in persisted]
    context = success_context.get("context") or {}
    target_id = success_context["target_table_id"]
    publication_id = _processing_state_id(active_workspace_id, target_id, receipt["batch_id"], receipt["activity_id"], receipt["committed_at"])
    target_name = success_context.get("target_table_name") or _CURRENT_TABLE_IDENTITIES.get(target_id, {}).get("table_name")
    accepted_at = audit["_committed_at"] if status == "committed" else None
    common = {"workspace_id": active_workspace_id, "target_table_id": target_id, "target_table_name": target_name,
              "publication_id": publication_id, "status": status, "accepted_at": accepted_at,
              "pipeline_id": getattr(context.get("execution_plan"), "pipeline_id", None), **audit}
    records = [{**common, "record_id": publication_id, "record_type": "publication_receipt",
                "run_id": receipt.get("run_id"), "publication_batch_id": receipt["batch_id"],
                "publication_activity_id": receipt["activity_id"], "publication_at": datetime.fromisoformat(receipt["committed_at"]),
                "publication_input_rows": receipt["input_rows"], "publication_strategy": receipt["strategy"],
                "snapshot_payload_json": success_context.get("hash_validation") if status == "committed" else None}]
    for source_id in success_context.get("source_table_ids", []):
        captured = success_context["observation_snapshot"][source_id]
        source_name = _CURRENT_TABLE_IDENTITIES.get(source_id, {}).get("table_name") or resolve_catalogue_table_identity(
            context["config"], active_workspace_id, source_id, context=context).get("table_name")
        for kind, record_type in (("incremental", "incremental_checkpoint"),):
            for row in captured.get(kind, []):
                records.append({**{name: row.get(name) for name in (
                    "observation_id", "partition_value", "row_count", "min_change_value", "max_change_value",
                    "content_fingerprint", "is_present", "partition_column", "change_column", "watermark_type")},
                    **common, "record_type": record_type,
                    "record_id": _processing_state_id(publication_id, record_type, source_id, row["observation_id"],
                        {"empty_source": True} if row.get("is_present") is None else row.get("partition_value")),
                    "source_table_id": source_id, "source_table_name": source_name,
                    "run_id": source_observation_run_id(context),
                    "observed_at": row.get("observed_at") or row.get("_committed_at")})
    return [coerce_schema_row_types(processing_state_schema(), row) for row in records]


def commit_pipeline_write_success(success_context: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Acknowledge the publication's original source members; Run owns participation."""
    if not isinstance(success_context, Mapping):
        raise ValueError("success_context must be returned by write_pipeline_prep().")
    target_table_id = str(success_context.get("target_table_id") or "").strip()
    source_table_ids = [str(value).strip() for value in success_context.get("source_table_ids") or ()]
    activity_id = str(success_context.get("activity_id") or "").strip()
    notebook_name = str(success_context.get("notebook_name") or "").strip()
    if not target_table_id or not activity_id or not notebook_name:
        raise ValueError("success_context is missing target, activity, or logical notebook identity.")

    config, active_workspace_id, context = resolve_fabric_context(context=success_context.get("context"))
    audit = build_pipeline_audit_fields(config=config, active_workspace_id=active_workspace_id, runtime_context=context)
    audit["_activity_id"] = activity_id
    snapshot = success_context["observation_snapshot"]
    records = _pipeline_write_state_records(success_context, audit=audit, active_workspace_id=active_workspace_id, status="committed")
    _merge_source_observation_records(records, context=context)
    record_pipeline_publication(target_table_id, "committed", receipt=success_context.get("publication"), context=context)
    for source_table_id in source_table_ids:
        key = (active_workspace_id, source_observation_run_id(context) or activity_id, source_table_id, target_table_id)
        captured = snapshot[source_table_id]
        if _PENDING_SOURCE_OBSERVATIONS.get(key, []) == captured["incremental"]:
            _PENDING_SOURCE_OBSERVATIONS.pop(key, None)
            _INCREMENTAL_SOURCE_SCOPES.pop(key, None)
    return records


@ExecutionTiming.activity("Stage Source Observations", action="Processing State")
def stage_pipeline_write_observations(success_context: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Durably stage target-specific observations before physical publication."""
    target_table_id = str(success_context.get("target_table_id") or "").strip()
    activity_id = str(success_context.get("activity_id") or "").strip()
    notebook_name = str(success_context.get("notebook_name") or "").strip()
    if not target_table_id or not activity_id or not notebook_name:
        raise ValueError("success_context is missing target, activity, or logical notebook identity.")
    config, active_workspace_id, context = resolve_fabric_context(context=success_context.get("context"))
    audit = build_pipeline_audit_fields(config=config, active_workspace_id=active_workspace_id, runtime_context=context)
    audit["_activity_id"] = activity_id
    records = _pipeline_write_state_records(success_context, audit=audit, active_workspace_id=active_workspace_id, status="staged")
    # An exact retry already loaded these members from Processing State.
    # Rewriting staged rows cannot advance them. Acceptance still follows
    # physical confirmation and commits the original membership together.
    if success_context.get("publication_snapshot"):
        _validate_observation_records(records)
    else:
        _merge_source_observation_records(records, context=context)
    return records


def _parameters(rule: dict[str, Any]) -> dict[str, Any]:
    raw = rule.get("rule_parameters_json") or "{}"
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else dict(raw)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("Sensitive Data rule_parameters_json must contain a JSON object.") from exc
    if not isinstance(parsed, dict):
        raise ValueError("Sensitive Data rule_parameters_json must contain a JSON object.")
    return parsed


def _validate_token_mapping(mapping):
    """Reject missing or conflicting assignments in the supplied lookup scope."""
    from pyspark.sql import functions as F

    caller_cached = mapping.is_cached
    checked = mapping if caller_cached else mapping.cache()
    try:
        if checked.where(F.col("original_value").isNull() | F.col("token_value").isNull()).limit(1).count():
            raise ValueError("Existing token mappings must contain non-null original and token values.")
        if checked.groupBy("original_value").agg(F.countDistinct("token_value").alias("count")).where(F.col("count") > 1).limit(1).count():
            raise ValueError("Existing mapping assigns multiple tokens to one original value.")
        if checked.groupBy("token_value").agg(F.countDistinct("original_value").alias("count")).where(F.col("count") > 1).limit(1).count():
            raise ValueError("Existing mapping reuses one token for multiple original values.")
    finally:
        if not caller_cached:
            checked.unpersist()


def _build_token_mapping(dataframe, *, column_name, column_id, table_id, existing_mapping,
                         config=None, active_workspace_id=None, context=None):
    """Materialize batch lookups for a vault, or cumulative caller-owned assignments."""
    from pyspark.sql import functions as F

    required = ["table_id", "column_id", "original_value", "token_value"]
    original_type = dataframe.schema[column_name].dataType.simpleString()
    originals = dataframe.where(F.col(column_name).isNotNull()).select(
        F.col(column_name).cast("string").alias("original_value")
    ).distinct()
    target = dict(getattr(getattr(config, "governance_config", None), "sensitive_data_token_mapping", {}) or {})
    vault, saved, established = None, None, None
    io_context = {**(context or {}), "config": config, "scope_workspace_id": active_workspace_id, "_fabricops_suppress_io_log": True}
    if target:
        from delta.tables import DeltaTable

        if existing_mapping is not None:
            raise ValueError("Use the configured token mapping store or existing_mapping, not both.")
        _store, _table, _schema, path = resolve_configured_lakehouse_table(
            target["store"], target["table_name"], target.get("schema"), context=io_context,
        )
        if not DeltaTable.isDeltaTable(dataframe.sparkSession, path):
            raise ValueError("Provision the restricted Sensitive Data token mapping Delta table before running this pipeline.")
        vault = DeltaTable.forPath(dataframe.sparkSession, path)
        saved = read_lakehouse_table(target["table_name"], store=target["store"], schema=target.get("schema"),
                                    context={**(io_context or {}), "_spark_session": dataframe.sparkSession})
        if not set(required + ["original_data_type"]) <= set(saved.columns):
            raise ValueError("Token mapping store requires table_id, column_id, original_value, token_value and original_data_type.")
        if any(saved.schema[name].dataType.simpleString() != "string" for name in required + ["original_data_type"]):
            raise ValueError("Token mapping store columns must use string data types.")
        saved = saved.where((F.col("table_id") == table_id) & (F.col("column_id") == column_id)).select(*required)
        established = saved.join(originals, "original_value", "left_semi").dropDuplicates()
    elif existing_mapping is not None:
        missing = sorted(set(required) - set(existing_mapping.columns))
        if missing:
            raise ValueError("existing_mapping is missing required column(s): " + ", ".join(missing) + ".")
        established = existing_mapping.where((F.col("table_id") == table_id) & (F.col("column_id") == column_id)).select(*required).dropDuplicates()
        _validate_token_mapping(established)

    unmatched = originals if established is None else originals.join(established.select("original_value"), "original_value", "left_anti")
    generated = unmatched.withColumn("token_value", F.expr("uuid()"))
    generated = generated.withColumn("table_id", F.lit(table_id)).withColumn("column_id", F.lit(column_id)).select(*required)
    available = generated if established is None else established.unionByName(generated)
    mapping = available.withColumn("original_data_type", F.lit(original_type)).cache()
    canonical = None
    try:
        mapping.count()
        if vault is not None:
            # Only proposed new assignments enter the Delta merge. Historical rows are never merged again.
            new_assignments = mapping.join(unmatched, "original_value", "left_semi")
            if persistence_permitted(context) and new_assignments.limit(1).count():
                condition = " AND ".join(f"target.`{key}` <=> source.`{key}`" for key in ("table_id", "column_id", "original_value"))
                vault.alias("target").merge(new_assignments.alias("source"), condition).whenNotMatchedInsert(
                    values={name: f"source.`{name}`" for name in required + ["original_data_type"]}
                ).execute()
                saved = read_lakehouse_table(target["table_name"], store=target["store"], schema=target.get("schema"),
                                            context={**(io_context or {}), "_spark_session": dataframe.sparkSession}).where(
                    (F.col("table_id") == table_id) & (F.col("column_id") == column_id)
                ).select(*required)
                canonical = originals.join(saved, "original_value", "left").withColumn("original_data_type", F.lit(original_type)).cache()
                canonical.count()
            current = canonical if canonical is not None else mapping
            # Check reverse collisions only for tokens used by this batch, including collisions with absent identities.
            related = saved.join(current.select("token_value").distinct(), "token_value", "left_semi").select(*required)
            _validate_token_mapping(current.select(*required).unionByName(related).dropDuplicates())
            if canonical is not None:
                mapping.unpersist()
                return canonical
        return mapping
    except Exception:
        if canonical is not None:
            canonical.unpersist()
        mapping.unpersist()
        raise


def _apply_token_mapping(dataframe, *, column_name, column_id, table_id, mapping):
    """Join a materialized mapping without forcing a broadcast of sensitive values."""
    from pyspark.sql import functions as F

    original_temp = "__fabricops_sensitive_original"
    token_temp = "__fabricops_sensitive_token"
    while original_temp in dataframe.columns or token_temp in dataframe.columns:
        original_temp += "_"
        token_temp += "_"
    lookup = mapping.where((F.col("table_id") == table_id) & (F.col("column_id") == column_id)).select(
        F.col("original_value").alias(original_temp),
        F.col("token_value").alias(token_temp),
    )
    tokenized = (
        dataframe.withColumn(original_temp, F.col(column_name).cast("string"))
        .join(lookup, on=original_temp, how="left")
        .withColumn(
        column_name,
        F.when(F.col(original_temp).isNull(), F.lit(None)).otherwise(F.col(token_temp)),
        )
        .drop(original_temp, token_temp)
    )
    return tokenized


def _mask_column(dataframe, *, column_name, parameters):
    """Return rows with the configured middle characters obscured."""
    from pyspark.sql import functions as F

    preserve_start = parameters["preserve_start"]
    preserve_end = parameters["preserve_end"]
    value = F.col(column_name).cast("string")
    length = F.length(value)
    mask_literal = "'" + parameters["mask_character"].replace("'", "''") + "'"
    hidden = F.expr(
        f"repeat({mask_literal}, greatest(length(cast(`{column_name.replace('`', '``')}` as string)) "
        f"- {preserve_start} - {preserve_end}, 0))"
    )
    if preserve_start:
        start = F.substring(value, 1, preserve_start)
    else:
        start = F.lit("")
    if preserve_end:
        end = F.reverse(F.substring(F.reverse(value), 1, preserve_end))
    else:
        end = F.lit("")
    full_mask = F.expr(f"repeat({mask_literal}, length(cast(`{column_name.replace('`', '``')}` as string)))")
    masked = F.when(length <= preserve_start + preserve_end + 1, full_mask).otherwise(
        F.concat(
            start,
            hidden,
            end,
        )
    )
    return dataframe.withColumn(column_name, F.when(F.col(column_name).isNull(), F.lit(None)).otherwise(masked))


def _bucket_column(dataframe, *, column_name, parameters):
    """Return rows with exact numeric values replaced by coarse labels."""
    from pyspark.sql import functions as F
    from pyspark.sql.types import NumericType

    if not isinstance(dataframe.schema[column_name].dataType, NumericType):
        raise ValueError("Sensitive Data bucket treatment requires a numeric column.")
    value = F.col(column_name)
    if "bin_width" in parameters:
        from decimal import Decimal
        from pyspark.sql.types import DecimalType, DoubleType, FloatType

        width, origin = Decimal(str(parameters["bin_width"])), Decimal(str(parameters["bin_origin"]))
        source_type = dataframe.schema[column_name].dataType
        needed_scale = max(0, -width.as_tuple().exponent, -origin.as_tuple().exponent)
        working_scale = max(getattr(source_type, "scale", 0), needed_scale,
                            18 if isinstance(source_type, (FloatType, DoubleType)) else 0)
        if working_scale > 36:
            raise ValueError("Fixed-width buckets exceed supported decimal precision; use wider intervals or transform the column first.")
        exact = value.cast("string").cast(DecimalType(36, working_scale))
        shifted = exact if not origin else exact - F.lit(origin)
        lower = exact - F.pmod(shifted, F.lit(width))
        upper = lower + F.lit(width)
        bounds = dataframe.select(shifted.alias("shifted"), lower.alias("lower"), upper.alias("upper"))
        if any(getattr(field.dataType, "scale", 0) < working_scale for field in bounds.schema.fields):
            raise ValueError("Fixed-width buckets exceed supported decimal precision; use wider intervals or transform the column first.")
        def bound_label(expression):
            return F.regexp_replace(F.regexp_replace(expression.cast("string"), r"(\.\d*?)0+$", "$1"), r"\.$", "")
        invalid = ~exact.cast(source_type).eqNullSafe(value) | lower.isNull() | upper.isNull()
        label = F.when(value.isNotNull() & invalid, F.raise_error("Numeric value exceeds supported bucket precision.")).otherwise(
            F.concat(F.lit("["), bound_label(lower), F.lit(", "), bound_label(upper), F.lit(")"))
        )
        return dataframe.withColumn(column_name, F.when(value.isNull(), F.lit(None)).otherwise(label))
    bins = parameters["bins"]
    labels = parameters["labels"]
    bucket = F.lit(labels[0])
    for boundary, label in zip(bins[1:], labels[1:]):
        bucket = F.when(value >= F.lit(boundary), F.lit(label)).otherwise(bucket)
    return dataframe.withColumn(column_name, F.when(value.isNull(), F.lit(None)).otherwise(bucket))


def check_sensitive_data_rules(
    dataframe,
    *,
    rules: list[dict[str, Any]],
    identity: dict[str, Any],
    config,
    active_workspace_id: str,
    spark_session,
    run_id: str = "",
    existing_mapping=None,
    context=None,
) -> dict[str, Any]:
    """Apply supplied exact-contract Sensitive Data rules without resolving contract state."""
    from fabricops_kit.data_contract.shared import validate_sensitive_data_parameters

    transformed = dataframe
    mappings = []
    token_columns = []
    checks = []
    support_mapping = None
    try:
        for rule in rules:
            action = "Block"
            column_id = str(rule.get("column_id") or "").strip()
            column_name = str(rule.get("column_name") or "").strip()
            treatment = ""
            error = ""
            try:
                params = validate_sensitive_data_parameters(_parameters(rule))
                treatment = params["treatment"]
                if not column_id or not column_name:
                    raise ValueError("Sensitive Data Guardrail has an unresolved column identity or invalid scope.")
                if column_name not in transformed.columns:
                    raise ValueError(f"Sensitive Data column {column_name!r} is missing from the DataFrame.")
                if treatment == "remove":
                    transformed = transformed.drop(column_name)
                elif treatment == "tokenize":
                    mapping = _build_token_mapping(
                        transformed,
                        column_name=column_name,
                        column_id=column_id,
                        table_id=identity["table_id"],
                        existing_mapping=existing_mapping,
                        config=config, active_workspace_id=active_workspace_id, context=context,
                    )
                    mappings.append(mapping)
                    token_columns.append((column_name, column_id))
                elif treatment == "mask":
                    transformed = _mask_column(transformed, column_name=column_name, parameters=params)
                else:
                    transformed = _bucket_column(transformed, column_name=column_name, parameters=params)
            except ValueError as exc:
                error = str(exc)
            except Exception:
                error = f"{treatment.title() or 'Sensitive Data'} treatment could not be applied."
            passed = not error
            can_continue = passed
            check = {
                "guardrail_rule_id": str(rule.get("guardrail_rule_id") or rule.get("rule_id") or ""),
                "guardrail_version": int(rule.get("guardrail_version") or 1),
                "contract_id": str(rule.get("contract_id") or ""),
                "contract_version": int(rule.get("contract_version") or 0),
                "table_id": identity["table_id"],
                "column_id": column_id,
                "treatment": treatment,
                "action": action,
                "status": "passed" if passed else "failed",
                "can_continue": can_continue,
                "severity": "blocking",
                "reason": "Treatment applied." if passed else error,
            }
            checks.append(check)
            write_guardrail_result_row(
                spark_session=spark_session,
                config=config,
                active_workspace_id=active_workspace_id,
                run_id=run_id,
                dataset_name="",
                table_name=identity["table_name"],
                store_type=identity["store_type"],
                layer="",
                schema_name=identity["schema"],
                guardrail_type="sensitive_data",
                rule_type=treatment,
                result=check,
                column_name=column_name,
                table_id=identity["table_id"],
                contract_id=str(rule.get("contract_id") or ""),
                contract_version=int(rule.get("contract_version") or 0),

                context=context,
            )
        can_continue = all(check["can_continue"] for check in checks)
        support_mapping = None
        if not can_continue:
            for mapping in mappings:
                mapping.unpersist()
        elif mappings:
            support_mapping = mappings[0]
            if len(mappings) > 1:
                for mapping in mappings[1:]:
                    support_mapping = support_mapping.unionByName(mapping)
                # One caller-owned cache, including every treated column. The returned
                # DataFrame and support mapping both use this stable set of UUIDs.
                support_mapping = support_mapping.cache()
                support_mapping.count()
                for mapping in mappings:
                    mapping.unpersist()
            for column_name, column_id in token_columns:
                transformed = _apply_token_mapping(transformed, column_name=column_name,
                    column_id=column_id, table_id=identity["table_id"], mapping=support_mapping)
        result = {
            "status": "passed" if can_continue else "failed",
            "can_continue": can_continue,
            "dataframe": transformed,
            "support_mapping": support_mapping,
            "mapping_persisted": bool(persistence_permitted(context) and support_mapping is not None
                                      and getattr(getattr(config, "governance_config", None), "sensitive_data_token_mapping", {})),
            "checks": checks,
        }
        return result
    except Exception:
        if support_mapping is not None:
            support_mapping.unpersist()
        for mapping in mappings:
            mapping.unpersist()
        raise


def _guardrail_workspace_fields(context, table_id, active_workspace_id):
    binding = ((context or {}).get("_pipeline_bindings") or {}).get(table_id)
    return {
        "asset_workspace_id": str(binding["asset_workspace_id"]).lower() if binding else None,
        "execution_workspace_id": None if binding else active_workspace_id,
    }


def write_guardrail_result_row(
    *,
    spark_session: Any,
    config: Any,
    active_workspace_id: str,
    run_id: str,
    dataset_name: str,
    table_name: str,
    store_type: str,
    layer: str,
    schema_name: str | None = None,
    guardrail_type: str,
    rule_type: str,
    result: dict[str, Any],
    rule_key: str = "",
    column_name: str = "",
    table_id: str = "",
    contract_id: str = "",
    contract_version: int = 0,
    results_table: str = "METADATA_GUARDRAIL_RESULTS",
    context=None,
) -> None:
    """Append one aggregate outcome for one exact contract and Guardrail revision."""
    del dataset_name, store_type, layer, schema_name, column_name
    if spark_session is None or not hasattr(spark_session, "createDataFrame"):
        return
    guardrail_rule_id = str(result.get("guardrail_rule_id") or "").strip()
    if not guardrail_rule_id:
        return
    guardrail_version = int(result.get("guardrail_version") or 0)
    if guardrail_version <= 0:
        raise ValueError("guardrail_version is required to persist a Guardrail result.")
    plan = (context or {}).get("execution_plan")
    audit = build_pipeline_audit_fields(config=config, active_workspace_id=active_workspace_id,
                                       runtime_context=plan.runtime_context if plan is not None else context)
    resolved_run_id = str(run_id or "").strip() or str(audit["_activity_id"])
    resolved_execution_type = plan.execution_mode if plan is not None else "governed"
    if plan is not None:
        resolved_run_id = plan.plan_id
    payload = {
        key: value
        for key, value in result.items()
        if key not in {"dataframe", "support_mapping"}
    }
    timing = ExecutionTiming.current()
    if timing is not None and timing.root.operation_key:
        payload["operation_key"] = timing.root.operation_key
    rule_context = result.get("rule_context") or {}
    if not rule_context:
        try:
            rules = load_table_guardrail_rules(
                config, active_workspace_id, spark_session=spark_session,
                table_id=str(table_id or result.get("table_id") or "").strip(),
                context=context or {"config": config, "scope_workspace_id": active_workspace_id},
            )
            for rule_row in observation_rows(rules):
                if (str(rule_row.get("guardrail_rule_id") or "") == guardrail_rule_id
                        and int(rule_row.get("guardrail_version") or 0) == guardrail_version):
                    rule_context = rule_row
                    break
        except Exception:
            rule_context = {}
    asset_identity = str(table_id or result.get("table_id") or "").strip()
    row = {
        "guardrail_result_id": str(uuid4()),
        "guardrail_rule_id": guardrail_rule_id,
        "guardrail_version": guardrail_version,
        "table_id": asset_identity,
        "asset_type": "FILE" if asset_identity.startswith("file:") else "TABLE",
        "table_name": str(table_name or "").strip(),
        "contract_id": str(contract_id or result.get("contract_id") or "").strip(),
        "contract_version": int(contract_version or result.get("contract_version") or 0),
        "execution_type": resolved_execution_type,
        "run_id": resolved_run_id,
        **_guardrail_workspace_fields(context, asset_identity, active_workspace_id),
        "status": str(result.get("status") or "not_run"),
        "can_continue": bool(result.get("can_continue", True)),
        "severity": str(result.get("severity") or "blocking"),
        "guardrail_type": str(result.get("guardrail_type") or rule_context.get("guardrail_type") or guardrail_type or ""),
        "rule_id": str(result.get("rule_id") or rule_context.get("rule_id") or rule_key or ""),
        "rule_type": str(result.get("rule_type") or rule_context.get("rule_type") or rule_type or ""),
        "action": str(result.get("action") or rule_context.get("action") or result.get("severity") or ""),
        "reason": str(result.get("reason") or result.get("message") or ""),
        "result_payload_json": json.dumps(payload, default=str, sort_keys=True, separators=(",", ":")),
        **audit,
    }
    if plan is not None:
        plan.results.append(row)
        if not plan.permits_persistence:
            plan.evidence.setdefault("guardrail_history", []).append(dict(row))
    if not persistence_permitted(context):
        return
    write_lakehouse_table(
        spark_session.createDataFrame([coerce_metadata_row_types(results_table, row)],
            schema=metadata_table_schema_registry()[results_table]),
        results_table,
        store="Metadata",
        schema=metadata_table_physical_schema(config, results_table),
        context={"config": config, "scope_workspace_id": active_workspace_id,
                 "_fabricops_suppress_io_log": (context or {}).get("_fabricops_suppress_io_log", False)},
        mode="append",
    )

_DEFAULT_STABILITY_EXCLUDE_COLUMNS = {
    "_fabricops_run_id",
    "_fabricops_pipeline_name",
    "_fabricops_created_at",
    "_dq_check_status",
    "_dq_failed_rules",
}

_DEFAULT_STABILITY_EXCLUDE_PREFIXES = ("_fabricops_", "_dq_")

_ACTIVE_RULE_REVIEW_STATUSES = {"authored", "self_approved", "governance_approved", "active_pending_governance_review"}

_BYPASS_POST_REVIEW_WARNING = "Rule is active through approval bypass and requires governance post-review."


STANDARD_DQ_RULE_TYPES = ("completeness", "uniqueness", "value_set", "range", "pattern")
TABLE_DQ_RULE_TYPES = (
    "column_relationship", "conditional_completeness", "conditional_values",
    "custom_expression",
)
DQ_RULE_TYPES = [*STANDARD_DQ_RULE_TYPES, *TABLE_DQ_RULE_TYPES]


def dq_tolerance_parameter(rule_type: str, mode: str = "") -> str | None:
    """Return the meaningful percentage setting for a DQ rule, if applicable.

    Prohibited values are strict. Structural Guardrails (Schema, Grain,
    Sensitive Data) and freshness/drift limits do not use a DQ row percentage.
    """
    if rule_type in {"completeness", "conditional_completeness"}:
        return "maximum_missing_percent"
    if rule_type == "uniqueness":
        return "maximum_failure_percent"
    if rule_type in {"value_set", "conditional_values"}:
        return "maximum_failure_percent" if mode == "allow" else None
    if rule_type in {"range", "pattern", "column_relationship", "custom_expression"}:
        return "maximum_failure_percent"
    return None

DQ_COMPARISON_OPERATORS = ("=", "!=", ">", ">=", "<", "<=")


def _rule_review_status(row: dict) -> str:
    return _string_value(_catalogue_value(row, "review_state", "review_status")).lower()

def _is_active_guardrail_rule(row: dict) -> bool:
    activation_state = _string_value(_catalogue_value(row, "activation_state")).lower()
    if activation_state:
        if activation_state != "active":
            return False
    elif _catalogue_value(row, "is_active") is not True:
        return False
    review_status = _rule_review_status(row)
    return not review_status or review_status in _ACTIVE_RULE_REVIEW_STATUSES

def _parse_rule_parameters(row: dict) -> dict:
    raw = _catalogue_value(row, "rule_parameters_json") or "{}"
    try:
        return json.loads(raw) if isinstance(raw, str) else dict(raw or {})
    except Exception:
        return {}

def _select_table_guardrail_rule(rules_df, *, guardrail_type: str, dataset_name: str, table_name: str, workspace_id: str = "", table_id: str = "") -> dict | None:
    if rules_df is None:
        return None
    rows = rules_df.collect() if hasattr(rules_df, "collect") else ([rules_df] if isinstance(rules_df, dict) else rules_df)
    candidates = []
    for raw in rows or []:
        row = _row_to_dict(raw)
        if _string_value(_catalogue_value(row, "guardrail_type")).lower() != guardrail_type:
            continue
        rule_workspace_id = _string_value(_catalogue_value(row, "workspace_id"))
        if rule_workspace_id and workspace_id and rule_workspace_id != workspace_id:
            continue
        if dataset_name and _string_value(_catalogue_value(row, "dataset_name")) != dataset_name:
            continue
        if table_name and _string_value(_catalogue_value(row, "table_name")) != table_name:
            continue
        rule_table_id = _string_value(_catalogue_value(row, "table_id"))
        if table_id and rule_table_id != table_id:
            continue
        if not _is_active_guardrail_rule(row):
            continue
        candidates.append(row)
    if not candidates:
        return None
    candidates.sort(key=lambda row: (int(_catalogue_value(row, "configuration_version") or 0), metadata_timestamp_sort_key(_catalogue_value(row, "approved_at", "created_at", "_committed_at"))), reverse=True)
    return candidates[0]

def _contract_payload(row: dict[str, Any]) -> dict[str, Any]:
    """Return and minimally validate one Data Contract payload."""
    try:
        payload = migrate_asset_references(json.loads(str(row.get("contract_payload_json") or "")))
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("Active Data Contract contract_payload_json is invalid JSON.") from exc
    contract = payload.get("contract") if isinstance(payload, dict) else None
    table = payload.get("table") if isinstance(payload, dict) else None
    if not isinstance(contract, dict) or not isinstance(table, dict):
        raise ValueError("Active Data Contract payload must identify its contract and table.")
    if str(contract.get("contract_id") or "") != str(row.get("contract_id") or ""):
        raise ValueError("Active Data Contract payload contract_id does not match its version row.")
    if int(contract.get("contract_version") or 0) != int(row.get("contract_version") or 0):
        raise ValueError("Active Data Contract payload contract_version does not match its version row.")
    if str(table.get("table_id") or "") != str(row.get("table_id") or ""):
        raise ValueError("Active Data Contract payload table_id does not match its version row.")
    return payload


def dry_run_contract_snapshot(row: dict[str, Any]) -> dict[str, Any]:
    """Use the activation payload for a draft without freezing the stored revision."""
    if str(row.get("status") or "").lower() == "draft":
        from fabricops_kit.data_contract.shared import freeze_contract_record

        row = {**freeze_contract_record(draft=row, audit={}), "status": "draft"}
    return {**row, "contract_payload": _contract_payload(row)}


def resolve_data_contract_version(
    config,
    active_workspace_id: str,
    table_id: str,
    contract_id: str,
    contract_version: Any,
    *,
    spark_session=None,
    context: Mapping[str, Any] | None = None,
    allow_draft: bool = False,
) -> dict[str, Any]:
    """Resolve an exact Data Contract, allowing saved draft snapshots for Dry Run."""
    try:
        requested_version = int(contract_version)
    except (TypeError, ValueError) as exc:
        raise ValueError("data_contract_version must identify an exact integer version.") from exc
    try:
        frame = read_lakehouse_table(
            DATA_CONTRACT_TABLE,
            store="Metadata",
            schema=metadata_table_physical_schema(config, DATA_CONTRACT_TABLE),
            context={**(context or {"config": config, "scope_workspace_id": active_workspace_id}), "_spark_session": spark_session},
        )
    except Exception as exc:
        if is_table_not_found_error(exc):
            raise ValueError(
                f"Data Contract {contract_id!r} version {requested_version} does not exist."
            ) from exc
        raise
    escaped_contract_id = contract_id.replace("'", "''")
    matches = [
        _row_to_dict(row)
        for row in frame.filter(
            f"`contract_id` = '{escaped_contract_id}' "
            f"AND `contract_version` = {requested_version}"
        ).limit(2).collect()
    ]
    if not matches:
        raise ValueError(f"Data Contract {contract_id!r} version {requested_version} does not exist.")
    if len(matches) > 1:
        raise RuntimeError(
            f"Data Contract integrity error: {contract_id!r} version {requested_version} has duplicate version rows."
        )
    row = dict(matches[0])
    if (row.get("table_id") or str(row.get("table_id") or "")) != table_id:
        raise ValueError(
            f"Data Contract {contract_id!r} version {requested_version} does not belong to table_id {table_id!r}."
        )
    status = str(row.get("status") or "").strip().lower()
    if allow_draft and status == "draft":
        return dry_run_contract_snapshot(row)
    if status != "frozen":
        raise ValueError(f"Data Contract {contract_id!r} version {requested_version} must be frozen before validation.")
    row["contract_payload"] = _contract_payload(row)
    return row


@ExecutionTiming.activity("Preparation")
def prepare_pipeline_execution(table_ids, *, execution_plan, spark_session=None):
    """Validate explicit run authority and reuse its frozen contract snapshots."""
    if not isinstance(execution_plan, PipelineExecutionPlan):
        raise ValueError("An explicit PipelineExecutionPlan is required for every Read and Write.")
    plan = execution_plan
    config, active_workspace_id, runtime = resolve_fabric_context(context=plan.runtime_context)
    if active_workspace_id != plan.workspace_id or str(runtime.get("notebook_id") or "") != plan.notebook_id:
        raise ValueError("Execution plan workspace_id or notebook identity changed; create a new plan.")
    identities = json.loads(plan.participants_json)
    if set(table_ids) - set(identities):
        raise ValueError("Every Read/Write table must participate in the execution plan.")
    context = {**runtime, "config": config, "scope_workspace_id": active_workspace_id, "execution_plan": plan,
               "_pipeline_contracts": json.loads(plan.contracts_json),
               "_pipeline_rules": {}, "_pipeline_identities": identities}
    # Isolate transient Dry Run caches without replacing persisted Fabric audit identity.
    if plan.execution_mode == "dry_run":
        context["activity_id"] = plan.plan_id
    context.pop("data_contract_overrides", None)
    if plan.execution_mode == "governed":
        from fabricops_kit.activated_pipeline.shared import verify_governed_plan
        verify_governed_plan(plan, spark_session=spark_session)
    for table_id in identities:
        contract = context["_pipeline_contracts"].get(table_id)
        if identities[table_id].get("asset_type") == "FILE" and contract is not None:
            payload = contract.get("contract_payload") or _contract_payload(contract)
            if payload.get("source") != file_participant_source(identities[table_id]):
                raise ValueError("File source or reader options differ from the exact frozen contract.")
        load_table_guardrail_rules(config, active_workspace_id, table_id=table_id, spark_session=spark_session, context=context)
    return context


def tested_contract_identities(context, table_ids):
    """Describe exact immutable versions covered by this diagnostic relationship."""
    return {
        table_id: {"contract_id": contract["contract_id"], "contract_version": contract["contract_version"],
                   "payload_sha256": hashlib.sha256(contract["contract_payload_json"].encode()).hexdigest()}
        for table_id in table_ids
        if (contract := context["_pipeline_contracts"].get(table_id)) is not None
    }


def source_guardrail_results(context, sources):
    """Enforce each configured Read rule before consuming its source in Write.

    No Contract, empty rule lists and disabled checks impose no requirement.
    Results must belong to this plan and exact frozen rule revision; a caught
    failed Read cannot authorize publication using an earlier successful result.
    """
    plan = context["execution_plan"]
    outcomes = []
    for source in sources:
        table_id = participant_id(source)
        identity_field = "table_id"
        contract = context["_pipeline_contracts"].get(table_id)
        if contract is None:
            continue
        for rule in context["_pipeline_rules"].get(table_id, []):
            kind = rule["guardrail_type"]
            if kind not in {"schema", "grain", "freshness", "data_quality"}:
                continue
            if kind == "freshness" and rule.get("rule_type") == "skip":
                continue
            def matches(row):
                if kind == "grain":
                    try:
                        scope = json.loads(row.get("result_payload_json") or "{}").get("validation_scope")
                    except (TypeError, ValueError, AttributeError):
                        return False
                    if scope not in {"read_full", "read_incremental_batch"}:
                        return False
                return (row.get("table_id")) == table_id and all(row.get(key) == value for key, value in {
                    "contract_id": contract["contract_id"],
                    "contract_version": contract["contract_version"], "guardrail_type": kind,
                    "guardrail_rule_id": rule["guardrail_rule_id"],
                    "guardrail_version": rule.get("guardrail_version", 1),
                }.items())
            saved = [row for row in source.get("guardrail_outcomes", []) if matches(row)]
            current = [row for row in plan.results if matches(row)]
            def permits(rows):
                if not rows:
                    return False
                latest = max(metadata_timestamp_sort_key(row.get("_committed_at")) for row in rows)
                return all(row.get("can_continue") is True and str(row.get("status")).lower() in {
                    "passed", "pass", "warning", "warn", "baseline_created"
                } for row in rows if metadata_timestamp_sort_key(row.get("_committed_at")) == latest)
            allowed = permits(saved) and permits(current)
            outcome = {identity_field: table_id, "guardrail_rule_id": rule["guardrail_rule_id"],
                       "guardrail_type": kind, "action": rule.get("action"), "can_continue": allowed,
                       "status": ("warning" if any(str(row.get("status")).lower() in {"warn", "warning"}
                                                  for row in saved) else "passed") if allowed else "blocked"}
            outcomes.append(outcome)
            if not allowed and plan.permits_persistence:
                raise RuntimeError(f"Source {table_id!r} configured {kind} Guardrail has no successful Read result for this plan and contract revision.")
    return outcomes


def pipeline_guardrail_types(context, table_id):
    """Return configured active Guardrail types for a resolved participant."""
    return {str(row.get("guardrail_type") or "").lower() for row in context["_pipeline_rules"].get(table_id, [])}


def print_pipeline_contract(context, table_id, *, operation, guardrails, verbose):
    """Explain the contract decision once before the planned execution stages."""
    if not verbose:
        return
    contract = context["_pipeline_contracts"].get(table_id)
    if contract is None and any(context["_pipeline_contracts"].values()):
        ExecutionTiming.emit("No target Data Contract selected; enforcing configured source Guardrails.")
    elif contract is None:
        ExecutionTiming.emit(f"No Data Contract selected; no Guardrails. Continuing with {operation.title()}.")
    elif guardrails:
        ExecutionTiming.emit(f"Data Contract v{contract['contract_version']} · Checking {', '.join(guardrails)}.")
    else:
        ExecutionTiming.emit(f"Data Contract v{contract['contract_version']} · No applicable {operation.title()} Guardrails.")


def resolve_pipeline_data_contract(
    config,
    active_workspace_id: str,
    table_id: str,
    *,
    spark_session=None,
    context: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Resolve only an explicit plan snapshot; Governed snapshots come from activation."""
    cache = (context or {}).get("_pipeline_contracts")
    if cache is not None and table_id in cache:
        return cache[table_id]
    raise ValueError("Data Contract resolution requires an explicit execution plan; Governed authority is activated metadata.")


def resolve_catalogue_table_id(
    config,
    active_workspace_id: str,
    *,
    store_type: str,
    layer: str,
    schema_name: str | None,
    table_name: str,
    spark_session=None,
) -> str:
    """Resolve one physical runtime table to its canonical Catalogue identity."""
    frame = read_lakehouse_table(
        CATALOGUE_TABLE, store="Metadata",
        schema=metadata_table_physical_schema(config, CATALOGUE_TABLE),
        context={"config": config, "scope_workspace_id": active_workspace_id, "_spark_session": spark_session},
    )
    expected = tuple(str(value or "").strip().lower() for value in (store_type, layer, schema_name, table_name))
    physical_workspace_id = get_store(config, active_workspace_id, layer).workspace_id.lower()
    matches = []
    for raw in frame.collect():
        row = _row_to_dict(raw)
        actual = tuple(str(row.get(name) or "").strip().lower() for name in ("store_type", "layer", "schema_name", "table_name"))
        if (
            str(row.get("asset_workspace_id") or "").lower() == physical_workspace_id
            and row.get("asset_type") == "TABLE"
            and row.get("is_active") is not False
            and actual == expected
        ):
            matches.append(str(row.get("table_id") or ""))
    identities = sorted(set(value for value in matches if value))
    if not identities:
        raise ValueError(
            f"No active Catalogue table matches runtime table {table_name!r}; "
            "profile and register the table before enforcing its Data Contract."
        )
    if len(identities) > 1:
        raise RuntimeError(f"Catalogue integrity error: runtime table {table_name!r} resolves to multiple table_id values.")
    return identities[0]


def resolve_catalogue_table_identity(
    config,
    active_workspace_id: str,
    table_id: str,
    *,
    spark_session=None,
    context: Mapping[str, Any] | None = None,
    physical_workspace_id: str | None = None,
) -> dict[str, Any]:
    """Resolve one active registered Catalogue table by canonical table identity."""
    canonical_id = str(table_id or "").strip()
    if not canonical_id:
        raise ValueError("table_id must be a non-empty canonical FabricOps table identity.")
    cache = (context or {}).get("_pipeline_identities")
    if physical_workspace_id is None and cache is not None and canonical_id in cache:
        return cache[canonical_id]
    frame = read_lakehouse_table(
        CATALOGUE_TABLE,
        store="Metadata",
        schema=metadata_table_physical_schema(config, CATALOGUE_TABLE),
        context={
            **(dict(context) if context is not None else {"config": config, "scope_workspace_id": active_workspace_id}),
            "_fabricops_suppress_io_log": True,
            "_spark_session": spark_session,
        },
    )
    matches = []
    scope = str((context or {}).get("scope_workspace_id") or active_workspace_id)
    if hasattr(frame, "where"):
        from pyspark.sql import functions as F
        frame = frame.where((F.col("table_id") == canonical_id) & (F.col("asset_type") == "TABLE"))
    for raw in frame.collect():
        row = _row_to_dict(raw)
        if row.get("asset_type") != "TABLE" or row.get("table_id") != canonical_id or row.get("is_active") is False:
            continue
        if physical_workspace_id is not None:
            physical = physical_workspace_id
        else:
            try:
                store = get_store(config, scope, str(row.get("layer") or ""))
                physical = store.workspace_id
            except ValueError:
                continue
        if str(row.get("asset_workspace_id") or "").lower() == physical.lower():
            if physical_workspace_id is None and row.get("item_id") not in (None, store.item_id):
                raise ValueError(f"Configured store item disagrees with Catalogue TABLE {canonical_id!r} in {physical!r}.")
            matches.append(decode_metadata_row(CATALOGUE_TABLE, row))
    if not matches:
        raise ValueError(
            f"No active registered Catalogue table exists for table_id {canonical_id!r} "
            f"in workspace_id {active_workspace_id!r}."
        )
    if len(matches) != 1:
        raise RuntimeError(
            f"Catalogue integrity error: table_id {canonical_id!r} resolves to "
            f"{len(matches)} active table identities."
        )
    row = dict(matches[0])
    required = ("store_type", "layer", "table_name")
    missing = [name for name in required if not str(row.get(name) or "").strip()]
    if missing:
        raise ValueError(
            f"Catalogue table_id {canonical_id!r} is not a registered table identity; "
            f"missing {', '.join(missing)}."
        )
    store_type = str(row["store_type"]).strip().lower()
    if store_type not in {"lakehouse", "warehouse"}:
        raise ValueError(
            f"Catalogue table_id {canonical_id!r} has unsupported store_type {store_type!r}."
        )
    identity = {
        **row,
        "table_id": canonical_id,
        "store_type": store_type,
        "store": str(row["layer"]).strip(),
        "schema": str(row.get("schema_name") or "").strip() or None,
        "table_name": str(row["table_name"]).strip(),
    }

    if physical_workspace_id is None and cache is not None:
        cache[canonical_id] = identity
    return identity


def catalogue_authored_processing(identity: Mapping[str, Any]) -> dict[str, Any]:
    """Return current processing authoring from a Catalogue table identity."""
    strategy = str(identity.get("load_strategy") or "").strip()
    parameters = identity.get("load_strategy_parameters_json") or {}
    return {"load_strategy": strategy, **{name: value for name, value in parameters.items() if value is not None}}


def validate_grain_parameters(parameters, *, active=True):
    """Validate a singular table Grain key; inactive definitions may have no key.

    Grain rejects SQL null in any key component. Empty strings are values.
    The key combination is unique within the evaluated DataFrame only.
    """
    if not isinstance(parameters, dict):
        raise ValueError("Grain parameters must be an object.")
    if set(parameters) - {"columns"}:
        raise ValueError("Grain supports only configured key columns.")
    columns = parameters.get("columns", [])
    if (not isinstance(columns, list)
            or any(not isinstance(name, str) or not name.strip() for name in columns)
            or len(set(columns)) != len(columns)
            or any(name != name.strip() for name in columns)):
        raise ValueError("Grain columns must be distinct non-blank column names.")
    if active and not columns:
        raise ValueError("Enforced Grain requires at least one key column.")
    return {"columns": list(columns)}


def contract_guardrail_rows(contract: dict[str, Any], *, workspace_id: str, table_id: str) -> list[dict[str, Any]]:
    """Adapt frozen contract Guardrails to the existing runtime rule shape."""
    payload = contract.get("contract_payload") or _contract_payload(contract)
    table = payload.get("table")
    if not isinstance(table, dict) or "columns" not in table:
        raise ValueError("Active Data Contract table.columns is missing.")
    columns = table["columns"]
    if not isinstance(columns, list):
        raise ValueError("Active Data Contract table.columns must be a list.")
    audit_ids = set()
    expected_schema: dict[str, str] = {}
    column_names_by_id: dict[str, str] = {}
    for index, column in enumerate(columns):
        if not isinstance(column, dict):
            raise ValueError(f"Active Data Contract table.columns[{index}] must be an object.")
        column_id = str(column.get("column_id") or "").strip()
        column_name = str(column.get("column_name") or "").strip()
        data_type = str(column.get("data_type") or "").strip()
        if not column_id or not column_name or not data_type:
            raise ValueError(
                f"Active Data Contract table.columns[{index}] must define non-blank column_id, column_name, and data_type."
            )
        if column_name.casefold() in STANDARD_AUDIT_COLUMNS:
            audit_ids.add(column_id)
            continue
        if column_name in expected_schema:
            raise ValueError(f"Active Data Contract table.columns contains duplicate column_name {column_name!r}.")
        expected_schema[column_name] = data_type
        column_names_by_id[column_id] = column_name
    required_columns = [str(column["column_name"]) for column in columns if column.get("presence", "required") == "required"
                        and str(column["column_name"]).casefold() not in STANDARD_AUDIT_COLUMNS]
    rules = payload.get("guardrails")
    if not isinstance(rules, list):
        raise ValueError("Active Data Contract guardrails must be a list.")
    authored_schema = next((rule for rule in rules if rule.get("guardrail_type") == "schema"), {})
    structural = {
        "guardrail_rule_id": authored_schema.get("guardrail_rule_id") or str(uuid5(NAMESPACE_URL, f"fabricops-schema:{contract['contract_id']}:{contract['contract_version']}")),
        "guardrail_version": int(authored_schema.get("guardrail_version") or 1), "guardrail_type": "schema", "rule_id": "contract_schema", "rule_type": "strict",
        "action": "Block", "is_active": True,
        "rule_parameters": {"required_columns": required_columns},
    }
    adapted = []
    for raw in [structural, *[rule for rule in rules if rule.get("guardrail_type") not in {"schema", "source_drift"} ]]:
        if not isinstance(raw, dict):
            raise ValueError("Active Data Contract contains an invalid Guardrail definition.")
        if raw.get("is_active", True) is False:
            continue
        params = raw.get("rule_parameters") or {}
        if not isinstance(params, dict):
            raise ValueError("Active Data Contract Guardrail rule_parameters must be an object.")
        if str(raw.get("column_id") or "") in audit_ids:
            continue
        if any(str(name) in audit_ids or str(name).casefold() in STANDARD_AUDIT_COLUMNS
               for name in params.get("columns", [])):
            continue
        if str(raw.get("guardrail_type") or "").strip().lower() == "schema":
            params = {
                **{
                    name: value for name, value in params.items()
                    if name not in {"columns", "data_types", "selected_columns", "expected_data_types"}
                },
                "columns": list(expected_schema),
                "data_types": expected_schema,
            }
            if "required_columns" in params:
                params["required_columns"] = [
                    column_names_by_id.get(str(column), str(column))
                    for column in params["required_columns"]
                ]
        if str(raw.get("guardrail_type") or "").strip().lower() == "grain":
            params = validate_grain_parameters(params)
            if raw.get("column_id") or raw.get("rule_type") != "uniqueness":
                raise ValueError("Grain requires a table-level uniqueness rule.")
            if set(params["columns"]) - set(expected_schema):
                raise ValueError("Grain references columns outside the Data Contract.")
            if raw.get("action", "Block") not in {"Warn", "Block"}:
                raise ValueError("Grain policy must be Warn or Block.")
            if any(row.get("managed_by") == "grain" for row in adapted):
                raise ValueError("A Data Contract has one Grain definition.")
        adapted.append({
            **{name: value for name, value in raw.items() if name not in {"rule_parameters", "severity"}},
            **({"guardrail_type": "data_quality", "managed_by": "grain"} if raw.get("guardrail_type") == "grain" else {}),
            "table_id": table_id,
            "column_name": column_names_by_id.get(str(raw.get("column_id") or ""), ""),
            "workspace_id": workspace_id,
            "rule_parameters_json": json.dumps({**params, **({"require_non_null": True, "maximum_failure_percent": 0} if raw.get("guardrail_type") == "grain" else {})}, sort_keys=True),
            "is_active": True,
            "activation_state": "active",
            "review_status": "governance_approved",
            "configuration_version": int(raw.get("guardrail_version") or 1),
        })
    return adapted


def validated_processing(processing: Any) -> dict[str, Any]:
    """Return a valid Engineering-owned executable processing definition."""
    if not isinstance(processing, dict):
        raise ValueError("Engineering processing definition is missing or malformed.")
    strategy = str(processing.get("load_strategy") or "").strip().lower()
    if strategy not in {"overwrite", "append_all", "append_new_only", "scd1", "scd2"}:
        raise ValueError("Processing definition has an invalid load_strategy.")
    definition = {**processing, "load_strategy": strategy}
    allowed = {
        "overwrite": {"load_strategy", "watermark_column"},
        "append_all": {"load_strategy", "watermark_column"},
        "append_new_only": {"load_strategy", "watermark_column"},
        "scd1": {"load_strategy", "key_columns", "watermark_column"},
        "scd2": {
            "load_strategy", "key_columns", "effective_column", "tracked_columns", "watermark_column",
        },
    }[strategy]
    unexpected = sorted(set(definition) - allowed)
    if unexpected:
        raise ValueError(f"Processing definition for {strategy} contains unsupported fields: {', '.join(unexpected)}.")
    for name in ("key_columns", "tracked_columns"):
        if name not in definition:
            continue
        values = definition[name]
        if not isinstance(values, list | tuple) or not values or any(
            not isinstance(value, str) or not value.strip() for value in values
        ):
            raise ValueError(f"Processing definition {name} must be a non-empty sequence of column names.")
        definition[name] = [value.strip() for value in values]
    if strategy in {"scd1", "scd2"} and "key_columns" not in definition:
        raise ValueError(f"Processing definition for {strategy} requires key_columns.")
    for name in ("effective_column", "watermark_column"):
        if name in definition and (not isinstance(definition[name], str) or not definition[name].strip()):
            raise ValueError(f"Processing definition {name} must be a non-empty column name.")
        if name in definition:
            definition[name] = definition[name].strip()
    if strategy == "scd2" and "effective_column" not in definition:
        raise ValueError("Processing definition for scd2 requires effective_column.")
    return definition


def validated_pipeline_processing(*, role, read_mode, write_mode, read_parameters, write_parameters, repartition_by):
    """Validate and snapshot the exact Engineering parameters retained for approval."""
    if role == "source":
        if read_mode not in {"full", "incremental"} or write_mode is not None or write_parameters is not None or repartition_by is not None:
            raise ValueError("Invalid source processing configuration.")
        parameters = read_parameters if read_parameters is not None else {}
        if not isinstance(parameters, dict) or set(parameters) - {"watermark_column", "initial_watermark"}:
            raise ValueError("Invalid read_parameters; expected watermark_column and optional initial_watermark.")
        if read_mode == "incremental":
            if not isinstance(parameters.get("watermark_column"), str) or not parameters["watermark_column"].strip():
                raise ValueError("Incremental reads require an explicit watermark_column.")
            if "initial_watermark" in parameters:
                seed = parameters["initial_watermark"]
                try:
                    if date.fromisoformat(seed).isoformat() != seed:
                        raise ValueError
                except (TypeError, ValueError) as exc:
                    raise ValueError("initial_watermark must be a YYYY-MM-DD business date.") from exc
        elif parameters:
            raise ValueError("Full reads do not accept read_parameters.")
        return {"read_parameters": dict(parameters), "write_parameters": None, "repartition_by": None}
    if role != "target" or read_mode is not None or read_parameters is not None:
        raise ValueError("Invalid target processing configuration.")
    parameters = write_parameters if write_parameters is not None else {}
    if not isinstance(parameters, dict) or set(parameters) - {"watermark_column", "key_columns", "effective_column", "tracked_columns", "partition_by", "repartition_columns"}:
        raise ValueError("Invalid write_parameters.")
    layout = {key: parameters[key] for key in ("partition_by", "repartition_columns") if key in parameters}
    for name, columns in layout.items():
        if (write_mode not in {"append_all", "append_new_only", "overwrite"} or not isinstance(columns, list)
                or not columns or any(not isinstance(c, str) or not c.strip() for c in columns)
                or len(set(columns)) != len(columns)):
            raise ValueError(f"Invalid {name} for simple table write.")
    validated_processing({**{k: v for k, v in parameters.items() if k not in layout}, "load_strategy": write_mode})
    if repartition_by is not None and (type(repartition_by) is not int or repartition_by < 1):
        raise ValueError("repartition_by must be a positive integer.")
    return {"read_parameters": None, "write_parameters": json.loads(canonical_pipeline_json(parameters)), "repartition_by": repartition_by}


def resolve_scd2_tracked_columns(columns: list[str], processing: Mapping[str, Any]) -> list[str]:
    """Return explicit or default business columns used to detect SCD2 changes."""
    explicit = processing.get("tracked_columns")
    if explicit:
        invalid = sorted(
            name for name in explicit
            if name not in columns
            or name in {*processing["key_columns"], processing["effective_column"], *_TARGET_TECHNICAL_COLUMNS}
            or name.startswith(_DEFAULT_PROFILE_EXCLUDE_PREFIXES)
        )
        if invalid:
            raise ValueError(f"SCD2 tracked_columns must contain only business columns: {', '.join(invalid)}.")
        return list(explicit)
    excluded = {
        *processing["key_columns"],
        processing["effective_column"],
        *_TARGET_TECHNICAL_COLUMNS,
    }
    return [
        name for name in columns
        if name not in excluded and not name.startswith(_DEFAULT_PROFILE_EXCLUDE_PREFIXES)
    ]


def resolve_scd1_business_columns(columns: list[str], key_columns: list[str]) -> list[str]:
    """Return non-key business columns eligible for SCD change detection."""
    return [
        name for name in columns
        if name not in {*key_columns, *_TARGET_TECHNICAL_COLUMNS}
        and not name.startswith(_DEFAULT_PROFILE_EXCLUDE_PREFIXES)
    ]


def resolve_target_audit_fields(context: Mapping[str, Any] | None) -> dict[str, Any]:
    """Resolve one compact, run-consistent audit record for business target rows."""
    runtime_context = dict(context or {})
    values = build_pipeline_audit_fields(
        config=runtime_context.get("config"),
        active_workspace_id=runtime_context.get("scope_workspace_id"),
        runtime_context=runtime_context,
    )
    return {name: values[name] for name in _TARGET_AUDIT_COLUMNS}


def add_target_audit_fields(df, audit_fields: Mapping[str, Any]):
    """Add resolved operational audit literals to incoming target rows."""
    from pyspark.sql import functions as F

    result = df if "_row_hash" in df.columns else add_row_hash(df)
    for name in _TARGET_AUDIT_COLUMNS:
        result = result.withColumn(name, F.lit(audit_fields[name]))
    return result


def validate_processing_input(dataframe, processing):
    """Evaluate common strategy input checks without staging or publication."""
    definition = validated_processing(dict(processing))
    strategy = definition["load_strategy"]
    columns = list(getattr(dataframe, "columns", ()))
    if not columns or len(columns) != len(set(columns)):
        raise ValueError("Prepared input must have unique named columns.")
    if strategy not in {"scd1", "scd2"}:
        return
    from pyspark.sql import functions as F

    keys = list(definition["key_columns"])
    if len(columns) != len(set(columns)) or set(keys) - set(columns):
        raise ValueError("SCD input must have unique named columns and all business keys.")
    invalid_keys = reduce(lambda a, b: a | b, [F.col(key).isNull() for key in keys])
    checks = dataframe.groupBy(*keys).count().agg(
        F.max(F.when(invalid_keys, 1).otherwise(0)).alias("has_null"),
        F.max(F.when(F.col("count") > 1, 1).otherwise(0)).alias("has_duplicate"),
    ).first()
    if checks["has_null"]:
        raise ValueError("Incoming target scope contains null business keys.")
    if checks["has_duplicate"]:
        raise ValueError("Incoming target scope contains duplicate business keys.")
    if strategy == "scd2":
        if definition["effective_column"] not in columns:
            raise ValueError("SCD2 input is missing its effective_column.")
        resolve_scd2_tracked_columns(columns, definition)
    else:
        resolve_scd1_business_columns(columns, keys)


def execute_lakehouse_processing(
    df,
    *,
    table_name: str,
    store: str,
    schema: str | None,
    processing: Mapping[str, Any],
    scope: Mapping[str, Any],
    context: Mapping[str, Any] | None = None,
) -> None:
    """Apply one already-resolved governed load definition to a Lakehouse target."""
    strategy = validated_processing(dict(processing))["load_strategy"]
    scope_type = str(scope.get("type") or "").strip()
    if scope_type != "full_dataset":
        raise ValueError("Write processing scope must use full_dataset.")

    columns = set(getattr(df, "columns", ()))
    persisted_df = df
    if not set(_TARGET_AUDIT_COLUMNS) <= columns:
        persisted_df = add_target_audit_fields(df, resolve_target_audit_fields(context))

    if strategy in {"append_all", "append_new_only"}:
        write_lakehouse_table(persisted_df, table_name, store=store, schema=schema, mode="append", context=context)
        return
    if strategy == "overwrite":
        write_lakehouse_table(persisted_df, table_name, store=store, schema=schema, mode="overwrite", context=context)
        return

    from delta.tables import DeltaTable
    from pyspark.sql import functions as F

    _store, _table, _schema, path = resolve_configured_lakehouse_table(store, table_name, schema, context=context)
    keys = list(processing["key_columns"])
    validate_processing_input(persisted_df, processing)
    if not DeltaTable.isDeltaTable(df.sparkSession, path):
        receipt = (context or {}).get("_fabricops_publication_receipt")
        options = {"userMetadata": json.dumps(receipt, sort_keys=True)} if receipt else None
        write_lakehouse_table(persisted_df, table_name, store=store, schema=schema, mode="overwrite", options=options, context=context)
        return
    merge_session = df.sparkSession
    receipt = (context or {}).get("_fabricops_publication_receipt")
    if receipt:
        merge_session = df.sparkSession.newSession()
        # Keep the caller's processing semantics while isolating commit tags.
        for name in ("spark.sql.session.timeZone", "spark.sql.caseSensitive",
                     "spark.sql.ansi.enabled", "spark.sql.storeAssignmentPolicy"):
            merge_session.conf.set(name, df.sparkSession.conf.get(name))
        merge_session.conf.set("spark.databricks.delta.schema.autoMerge.enabled",
                               df.sparkSession.conf.get("spark.databricks.delta.schema.autoMerge.enabled", "false"))
        merge_session.conf.set("spark.databricks.delta.commitInfo.userMetadata", json.dumps(receipt, sort_keys=True))
    delta = DeltaTable.forPath(merge_session, path)
    condition = " AND ".join(f"target.`{key}` <=> source.`{key}`" for key in keys)
    metrics = (context or {}).get("_fabricops_write_metrics")

    def capture_merge_metrics() -> None:
        """Decode the tagged MERGE commit without starting another Spark job."""
        if not isinstance(metrics, dict) or not receipt:
            return
        from fabricops_kit.io.shared import DeltaCommitMetrics

        native = DeltaCommitMetrics(token=json.dumps(receipt, sort_keys=True)).read_metrics(
            merge_session, path, operation="MERGE"
        )
        if native is None:
            return
        if type(native.get("numTargetBytesAdded")) is int and 0 <= native["numTargetBytesAdded"] < 2**63:
            metrics.update(write_bytes=native["numTargetBytesAdded"], byte_measurement_source="tagged_delta_merge_v1",
                           byte_measurement_scope="new_data_files_added_by_merge")
        inserted = native.get("numTargetRowsInserted")
        updated = native.get("numTargetRowsUpdated")
        if inserted is None:
            return
        if strategy == "scd1":
            metrics.update(
                rows_inserted=inserted,
                measurement_source="delta_merge",
            )
        else:
            metrics.update(
                versions_inserted=inserted,
                measurement_source="delta_merge",
            )
        if updated is not None:
            metrics["rows_committed"] = inserted + updated

    if strategy == "scd1":
        business_columns = resolve_scd1_business_columns(list(df.columns), keys)
        change = " OR ".join(f"NOT (target.`{name}` <=> source.`{name}`)" for name in business_columns) or "FALSE"
        technical_updates = {
            name: f"source.`{name}`" for name in persisted_df.columns
            if name in _TARGET_TECHNICAL_COLUMNS or name.startswith(_DEFAULT_PROFILE_EXCLUDE_PREFIXES)
        }
        merge = delta.alias("target").merge(persisted_df.alias("source"), condition).whenMatchedUpdateAll(condition=change)
        if technical_updates:
            merge = merge.whenMatchedUpdate(set=technical_updates)
        merge.whenNotMatchedInsertAll().execute()
        capture_merge_metrics()
        return

    effective = str(processing["effective_column"])
    tracked = resolve_scd2_tracked_columns(list(df.columns), processing)
    current_column, end_column = "_is_current", "_effective_to"
    current_rows = delta.toDF().where(F.col(current_column))
    if current_rows.groupBy(*keys).count().where(F.col("count") > 1).limit(1).count():
        raise RuntimeError("SCD2 target contains multiple current records for one or more business keys.")
    change = " OR ".join(f"NOT (target.`{name}` <=> source.`{name}`)" for name in tracked) or "FALSE"
    technical_updates = {
        name: f"source.`{name}`" for name in persisted_df.columns
        if (name in _TARGET_TECHNICAL_COLUMNS or name.startswith(_DEFAULT_PROFILE_EXCLUDE_PREFIXES))
        and name not in {*_SCD2_LIFECYCLE_COLUMNS, "_row_hash"}
    }
    if "_row_hash" in persisted_df.columns:
        # Only technical fields are refreshed on an unchanged version. In particular,
        # effective/untracked business values remain from the stored version.
        values = {
            name: F.col(
                ("source." if name in technical_updates else "target.")
                + "`" + name.replace("`", "``") + "`"
            )
            for name in persisted_df.columns
        }
        technical_updates["_row_hash"] = row_hash_expression(persisted_df, values=values)
    merge_keys = [f"_fabricops_merge_key_{index}" for index, _key in enumerate(keys)]
    reserved = sorted(set(merge_keys) & set(persisted_df.columns))
    if reserved:
        raise ValueError(f"Incoming target scope uses reserved SCD2 columns: {', '.join(reserved)}.")
    current_for_change = current_rows.select(
        *[F.col(name) for name in keys],
        *[F.col(name).alias(f"_fabricops_current_{index}") for index, name in enumerate(tracked)],
        F.col("_effective_from").alias("_fabricops_previous_start"),
    )
    joined = persisted_df.alias("incoming").join(current_for_change.alias("current"), on=keys, how="inner")
    changed_expression = reduce(
        lambda left, right: left | right,
        [
            ~F.col(f"incoming.`{name}`").eqNullSafe(F.col(f"current.`_fabricops_current_{index}`"))
            for index, name in enumerate(tracked)
        ],
        F.lit(False),
    )
    changed_matches = joined.where(changed_expression)
    incoming_time = F.col("incoming.`" + effective.replace("`", "``") + "`")
    invalid_time = changed_matches.where(
        incoming_time.isNull() | (incoming_time <= F.col("current._fabricops_previous_start"))
    )
    if invalid_time.limit(1).count():
        raise ValueError("Changed SCD2 rows require an effective time later than the current version start.")
    changed_existing = changed_matches.select("incoming.*")
    keyed = persisted_df
    inserts = changed_existing
    for merge_key, key in zip(merge_keys, keys, strict=True):
        keyed = keyed.withColumn(merge_key, F.col(key))
        inserts = inserts.withColumn(merge_key, F.lit(None).cast(persisted_df.schema[key].dataType))
    staged = keyed.unionByName(inserts)
    merge_condition = " AND ".join(
        f"target.`{key}` <=> source.`{merge_key}`"
        for key, merge_key in zip(keys, merge_keys, strict=True)
    ) + f" AND target.`{current_column}` = TRUE"
    merge = (
        delta.alias("target").merge(staged.alias("source"), merge_condition)
        .whenMatchedUpdate(condition=change, set={current_column: "false", end_column: f"source.`{effective}`"})
    )
    if technical_updates:
        merge = merge.whenMatchedUpdate(condition=f"NOT ({change})", set=technical_updates)
    merge.whenNotMatchedInsert(
        values={name: f"source.`{name}`" for name in persisted_df.columns}
    ).execute()
    capture_merge_metrics()


def load_table_guardrail_rules(
    config,
    active_workspace_id: str,
    *,
    spark_session=None,
    table_id: str = "",
    context: Mapping[str, Any] | None = None,
):
    """Resolve Guardrails from the pipeline-selected Data Contract."""
    if not table_id:
        raise ValueError("Guardrail resolution requires a canonical Catalogue table_id.")
    cache = (context or {}).get("_pipeline_rules")
    if cache is not None and table_id in cache:
        return cache[table_id]
    contract = resolve_pipeline_data_contract(config, active_workspace_id, table_id, spark_session=spark_session, context=context)
    rows = contract_guardrail_rows(contract, workspace_id=active_workspace_id, table_id=table_id) if contract else []
    if cache is not None:
        cache[table_id] = rows
    return rows


def select_table_guardrail_rule(rules_df, *, guardrail_type: str, table_id: str, workspace_id: str = "") -> dict | None:
    """Select the latest active approved table rule by canonical identity."""
    return _select_table_guardrail_rule(
        rules_df, guardrail_type=guardrail_type, dataset_name="", table_name="",
        workspace_id=workspace_id, table_id=table_id,
    )


def _apply_bypass_post_review_warning(result: dict, rule: dict | None) -> dict:
    if rule and _rule_review_status(rule) == "active_pending_governance_review":
        reason = str(result.get("reason") or result.get("message") or "")
        message = _BYPASS_POST_REVIEW_WARNING if not reason else f"{reason} {_BYPASS_POST_REVIEW_WARNING}"
        result["reason"] = message
        result["message"] = message
        result["bypass_warning"] = _BYPASS_POST_REVIEW_WARNING
    return result

class SchemaDriftError(Exception):
    """Raised when a guardrail check is configured to stop execution.

    Notes
    -----
    This exception is shared by schema-check workflows so notebook callers
    have one failure type to catch when they choose fail-fast behavior.

    """

def _normalize_datatype(data_type) -> str:
    raw = str(data_type).strip().lower()
    raw = re.sub(r"\s+", "", raw)

    decimal_match = re.search(r"decimaltype\((\d+),(\d+)\)|decimal\((\d+),(\d+)\)", raw)
    if decimal_match:
        precision = decimal_match.group(1) or decimal_match.group(3)
        scale = decimal_match.group(2) or decimal_match.group(4)
        return f"decimal({precision},{scale})"

    aliases = {
        "integertype()": "int",
        "integertype": "int",
        "integer": "int",
        "int32": "int",
        "int": "int",
        "longtype()": "bigint",
        "longtype": "bigint",
        "long": "bigint",
        "int64": "bigint",
        "bigint": "bigint",
        "stringtype()": "string",
        "stringtype": "string",
        "str": "string",
        "object": "string",
        "string": "string",
        "datetype()": "date",
        "datetype": "date",
        "date": "date",
        "timestamptype()": "timestamp",
        "timestamptype": "timestamp",
        "timestamp": "timestamp",
        "datetime64[ns]": "timestamp",
        "doubletype()": "double",
        "doubletype": "double",
        "double": "double",
        "float64": "double",
        "floattype()": "float",
        "floattype": "float",
        "float32": "float",
        "float": "float",
        "booleantype()": "boolean",
        "booleantype": "boolean",
        "bool": "boolean",
        "boolean": "boolean",
    }
    return aliases.get(raw, raw)

def _actual_schema(df) -> tuple[list[str], dict[str, str]]:
    schema = getattr(df, "schema", None)
    if schema is not None and hasattr(schema, "fields"):
        columns = [str(field.name) for field in schema.fields]
        types = {str(field.name): _normalize_datatype(getattr(field, "dataType", "")) for field in schema.fields}
        return columns, types

    dtypes = getattr(df, "dtypes", None)
    if dtypes is not None:
        dtype_items = dtypes.items() if hasattr(dtypes, "items") else dtypes
        types = {str(name): _normalize_datatype(dtype) for name, dtype in dtype_items}
        columns = [str(column) for column in getattr(df, "columns", list(types))]
        return columns, types

    columns = [str(column) for column in getattr(df, "columns", [])]
    return columns, {}


_SCHEMA_PRESETS = {"strict", "allow_new_columns", "monitor_only"}

def _guardrail_schema_check_base(
    dataframe,
    expected_schema: dict[str, str] | None = None,
    *,
    preset: str = "strict",
    rules_df=None,
    dataset_name: str = "",
    table_name: str = "",
    workspace_id: str = "",
    table_id: str = "",
) -> dict:
    """Apply an internal runtime schema check for the governed runtime checks.

    This helper is not a notebook-facing callable. It preserves runtime schema
    enforcement for widget-led guardrail flows without exposing a public schema
    validation API.

    Parameters
    ----------
    dataframe : Any
        Spark, pandas, or dataframe-like object with schema metadata.
    expected_schema : dict[str, str]
        Mapping of required column names to expected datatype strings.
    preset : {"strict", "allow_new_columns", "monitor_only"}, default="strict"
        Schema validation intent. ``strict`` blocks missing columns, datatype
        changes, and unexpected columns. ``allow_new_columns`` blocks missing
        columns and datatype changes while reporting additional columns as a
        warning. ``monitor_only`` reports all differences without blocking.
    rules_df : DataFrame or iterable of mappings, optional
        Approved schema rules used instead of ``expected_schema``.
    dataset_name : str, optional
        Dataset identity used to select an approved rule.
    table_name : str, optional
        Table identity used to select an approved rule.
    workspace_id : str, optional
        Workspace identity used to select an approved rule.
    table_id : str, optional
        Canonical table identity used to select an approved rule.

    Returns
    -------
    dict
        Standard guardrail result with ``status``, ``can_continue``,
        ``checks``, and ``message`` plus detailed schema difference fields.

    Raises
    ------
    ValueError
        If ``preset`` is not one of the supported schema presets.

    Notes
    -----
    This private helper is called by the governed runtime checks only. Notebook
    authors should use widget-authored rules and the guardrail gate instead of
    calling schema validation helpers directly.

    """
    rule = None
    rule_type = ""
    severity = "blocking"
    if rules_df is None and expected_schema is not None and not isinstance(expected_schema, dict):
        rules_df, expected_schema = expected_schema, None
    if rules_df is not None:
        rule = _select_table_guardrail_rule(rules_df, guardrail_type="schema", dataset_name=dataset_name, table_name=table_name, workspace_id=workspace_id, table_id=table_id)
        if not rule:
            expected_schema, preset = {}, "monitor_only"
        else:
            params = _parse_rule_parameters(rule)
            expected = params.get("data_types") or params.get("expected_data_types") or {}
            selected_columns = params.get("columns") or params.get("selected_columns") or list(expected)
            expected_schema = {column: expected.get(column, "") for column in selected_columns}
            rule_type = _string_value(_catalogue_value(rule, "rule_type") or "relaxed").lower()
            preset = {"strict": "strict", "minimum_required": "allow_new_columns", "relaxed": "allow_new_columns", "skip": "monitor_only"}.get(rule_type, "allow_new_columns")
            severity = _string_value(("blocking" if str(_catalogue_value(rule, "action") or "Block").casefold() == "block" else "warning")).lower()
    elif expected_schema is None:
        raise ValueError("expected_schema is required when rules_df is not supplied")

    normalized_preset = str(preset).lower()
    if normalized_preset not in _SCHEMA_PRESETS:
        raise ValueError("preset must be one of: strict, allow_new_columns, monitor_only")
    if severity not in {"blocking", "warning"}:
        raise ValueError("severity must be one of: blocking, warning")

    actual_columns, actual_types = _actual_schema(dataframe)
    actual_columns = [name for name in actual_columns if name.casefold() not in STANDARD_AUDIT_COLUMNS]
    expected_schema = {name: dtype for name, dtype in expected_schema.items()
                       if str(name).casefold() not in STANDARD_AUDIT_COLUMNS}
    actual_set = set(actual_columns)
    expected_names = [str(column) for column in expected_schema]
    expected_set = set(expected_names)

    missing_columns = [column for column in expected_names if column not in actual_set]
    datatype_mismatches = []
    for column, expected_type in expected_schema.items():
        column_name = str(column)
        if column_name in actual_set and column_name in actual_types:
            expected = _normalize_datatype(expected_type)
            actual = actual_types[column_name]
            if actual != expected:
                datatype_mismatches.append({"column": column_name, "expected": expected, "actual": actual})

    checks = []
    for column in missing_columns:
        checks.append({"check": "missing_column", "column": column, "status": "failed", "passed": False})
    for mismatch in datatype_mismatches:
        checks.append({"check": "datatype_mismatch", **mismatch, "status": "failed", "passed": False})
    actual_unexpected = [column for column in actual_columns if str(column) not in expected_set]
    for column in actual_unexpected:
        checks.append({"check": "unexpected_column", "column": column, "status": "warning" if normalized_preset == "allow_new_columns" else "failed", "passed": normalized_preset == "allow_new_columns"})

    blocking = bool(missing_columns or datatype_mismatches)
    if normalized_preset == "strict":
        blocking = blocking or bool(actual_unexpected)
    if normalized_preset == "monitor_only":
        status = "warning" if checks else "passed"
        can_continue = True
    elif blocking:
        status = "failed"
        can_continue = False
    elif normalized_preset == "allow_new_columns" and actual_unexpected:
        status = "warning"
        can_continue = True
    else:
        status = "passed"
        can_continue = True
    if status == "failed" and severity == "warning":
        status = "warning"
        can_continue = True

    message = (
        "Schema validation passed."
        if status == "passed"
        else f"Schema validation {status}: {len(missing_columns)} missing, {len(actual_unexpected)} unexpected, {len(datatype_mismatches)} datatype mismatch(es)."
    )
    result = {
        "status": status,
        "can_continue": can_continue,
        "checks": checks,
        "message": message,
        "missing_columns": missing_columns,
        "unexpected_columns": actual_unexpected,
        "datatype_mismatches": datatype_mismatches,
        "preset": normalized_preset,
        "severity": severity,
    }
    if rule is not None:
        result.update({"guardrail_type": "schema", "rule_type": rule_type, "rule_key": _string_value(_catalogue_value(rule, "rule_key", "rule_id"))})
        return _apply_bypass_post_review_warning(result, rule)
    return result

def _row_to_dict(row) -> dict:
    if row is None:
        return {}
    if isinstance(row, dict):
        return dict(row)
    if hasattr(row, "asDict"):
        return row.asDict(recursive=True)
    return {name: getattr(row, name) for name in dir(row) if not name.startswith("_")}


def _max_column_value(dataframe, column_name: str, *, config=None):
    if dataframe is None or not column_name:
        return None
    if hasattr(dataframe, "agg"):
        from pyspark.sql import functions as F

        aggregate = dataframe.agg(F.max(F.col(column_name)).alias("latest_value"))
        schema = getattr(aggregate, "schema", None)
        kind = type(schema["latest_value"].dataType).__name__ if schema is not None else ""
        if kind == "TimestampType":
            # Avoid interpreting collected naive datetime values as author input.
            rows = aggregate.select(F.unix_micros("latest_value").alias("latest_value")).collect()
            micros = rows[0]["latest_value"] if rows else None
            return datetime(1970, 1, 1, tzinfo=UTC) + timedelta(microseconds=micros) if micros is not None else None
        rows = aggregate.collect()
        if not rows:
            return None
        row = rows[0]
        if isinstance(row, dict):
            return row.get("latest_value")
        if hasattr(row, "asDict"):
            return row.asDict().get("latest_value")
        try:
            return row["latest_value"]
        except Exception:
            return getattr(row, "latest_value", None)
    if isinstance(dataframe, dict):
        values = [dataframe.get(column_name)]
    else:
        values = []
        for row in dataframe or []:
            if isinstance(row, dict):
                values.append(row.get(column_name))
            elif hasattr(row, "asDict"):
                values.append(row.asDict().get(column_name))
            else:
                values.append(getattr(row, column_name, None))
    values = [value for value in values if value not in (None, "")]
    temporal = [_coerce_datetime(value, config) for value in values]
    if temporal and all(value is not None for value in temporal):
        return values[max(range(len(values)), key=lambda index: temporal[index].astimezone(UTC))]
    return max(values) if values else None

def _coerce_date(value) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None

def _coerce_datetime(value, config=None) -> datetime | None:
    """Preserve offsets and interpret date/naive freshness values in the audit zone."""
    if value in (None, ""):
        return None
    try:
        return normalize_audit_datetime(value, config)
    except ValueError:
        return None

def _iso_date_value(value) -> str:
    parsed = _coerce_date(value)
    return parsed.isoformat() if parsed is not None else ("" if value is None else str(value))

def freshness_check_core(
    dataframe,
    freshness_column: str | None = None,
    max_lag_days: int | str | None = None,
    severity: str = "blocking",
    *,
    reference_date: date | datetime | str | None = None,
    rules_df=None,
    dataset_name: str = "",
    table_name: str = "",
    workspace_id: str = "",
    table_id: str = "",
    config: Any = None,
) -> dict:
    """Enforce that a DataFrame contains recent enough data.

    Parameters
    ----------
    dataframe : Any
        Spark DataFrame or iterable of row-like mappings to check.
    freshness_column : str or None
        Column whose maximum value represents the latest available data date.
        When omitted, the freshness guardrail is skipped.
    max_lag_days : int or str or None
        Maximum allowed lag, in days, between ``reference_date`` and the latest
        value in ``freshness_column``. Required when ``freshness_column`` is set.
    severity : {"blocking", "warning"}, default="blocking"
        Whether stale data blocks continuation or returns a non-blocking warning.
    reference_date : date, datetime, str, optional
        Reference time. Defaults to the configured audit clock. Offsets preserve
        instants; dates and timezone-free values use the configured audit zone.
    rules_df : DataFrame or iterable of mappings, optional
        Approved freshness rules used instead of direct arguments.
    dataset_name : str, optional
        Dataset identity used to select an approved rule.
    table_name : str, optional
        Table identity used to select an approved rule.
    workspace_id : str, optional
        Workspace identity used to select an approved rule.
    table_id : str, optional
        Canonical table identity used to select an approved rule.
    config : FrameworkConfig or dict, optional
        Audit timezone for the reference clock and timezone-free inputs.

    Returns
    -------
    dict
        Standard guardrail result with ``status``, ``can_continue``,
        ``check_type``, latest value, required minimum value, and message.

    """
    rule = None
    rule_type = ""
    max_age_seconds = None
    if rules_df is None and freshness_column is not None and not isinstance(freshness_column, str):
        rules_df, freshness_column = freshness_column, None
    if rules_df is not None:
        rule = _select_table_guardrail_rule(rules_df, guardrail_type="freshness", dataset_name=dataset_name, table_name=table_name, workspace_id=workspace_id, table_id=table_id)
        if rule:
            params = _parse_rule_parameters(rule)
            rule_type = _string_value(_catalogue_value(rule, "rule_type") or "max_lag_days").lower()
            if rule_type != "skip":
                freshness_column = params.get("freshness_column") or params.get("column_name") or _catalogue_value(rule, "column_name")
                if params.get("maximum_age") not in (None, ""):
                    unit = str(params.get("maximum_age_unit") or "days").lower()
                    factors = {"minutes": 60, "hours": 3600, "days": 86400}
                    if unit not in factors:
                        raise ValueError("maximum_age_unit must be minutes, hours, or days")
                    max_age_seconds = float(params["maximum_age"]) * factors[unit]
                else:
                    max_lag_days = params.get("max_lag_days")
                    max_age_seconds = None
                severity = ("blocking" if str(_catalogue_value(rule, "action") or "Block").casefold() == "block" else "warning")

    dataframe_columns = set(getattr(dataframe, "columns", ()))
    if not dataframe_columns and isinstance(dataframe, (list, tuple)) and dataframe:
        dataframe_columns = set(_row_to_dict(dataframe[0]))
    observation_evidence = {"table_id", "partition_value", "change_column", "max_change_value", "_committed_at"} <= dataframe_columns
    if observation_evidence and rule_type != "skip":
        rows = dataframe.collect() if hasattr(dataframe, "collect") else dataframe
        change_columns = {_string_value(_catalogue_value(_row_to_dict(row), "change_column")) for row in rows or []}
        change_columns.discard("")
        if len(change_columns) != 1:
            raise ValueError("Observation evidence must contain one authoritative change_column.")
        observation_change_column = next(iter(change_columns))
        configured_freshness_column = str(freshness_column or "").strip()
        if configured_freshness_column and configured_freshness_column != observation_change_column:
            raise ValueError(
                "Active freshness rule is invalid for observation evidence: "
                f"freshness_column {configured_freshness_column!r} does not match change_column {observation_change_column!r}."
            )
        freshness_column = "max_change_value"
    column = str(freshness_column or "").strip()
    normalized_severity = str(severity or "blocking").lower().strip()
    if normalized_severity not in {"blocking", "warning"}:
        raise ValueError("severity must be one of: blocking, warning")

    base_result = {
        "status": "skipped",
        "can_continue": True,
        "check_type": "freshness",
        "freshness_column": column,
        "freshness_max_lag_days": "" if max_lag_days in (None, "") else max_lag_days,
        "freshness_severity": normalized_severity,
        "latest_value": "",
        "required_min_value": "",
        "freshness_status": "skipped",
        "freshness_can_continue": True,
        "freshness_message": "Freshness check skipped because no freshness column is configured.",
        "message": "Freshness check skipped because no freshness column is configured.",
    }
    if rule is not None:
        base_result.update({
            "guardrail_type": "freshness",
            "rule_type": rule_type,
            "rule_key": _string_value(_catalogue_value(rule, "rule_key", "rule_id")),
            "guardrail_rule_id": _string_value(_catalogue_value(rule, "guardrail_rule_id", "rule_id")),
            "guardrail_version": int(_catalogue_value(rule, "guardrail_version", "configuration_version") or 1),
            "rule_id": _string_value(_catalogue_value(rule, "rule_id")),
        })
    if not column:
        return _apply_bypass_post_review_warning(base_result, rule)
    if max_age_seconds is None and (max_lag_days is None or str(max_lag_days).strip() == ""):
        raise ValueError("max_lag_days is required when freshness_column is set")
    lag_days = int(max_lag_days or 0)
    if lag_days < 0:
        raise ValueError("max_lag_days must be greater than or equal to zero")
    base_result["freshness_max_lag_days"] = lag_days

    reference = _coerce_datetime(reference_date, config) if reference_date is not None else datetime.fromisoformat(get_current_audit_timestamp(config, drop_microseconds=False))
    if reference is None:
        raise ValueError("reference_date must be a date, datetime, or ISO date string")
    reference = reference.astimezone(UTC)
    required_min = reference - timedelta(seconds=max_age_seconds) if max_age_seconds is not None else reference - timedelta(days=lag_days)
    latest_raw = _max_column_value(dataframe, column, config=config)
    latest_date = _coerce_datetime(latest_raw, config)
    latest_display = latest_date.isoformat() if max_age_seconds is not None and latest_date else _iso_date_value(latest_raw)
    required_local = normalize_audit_datetime(required_min, config)
    required_display = required_local.isoformat() if max_age_seconds is not None else required_local.date().isoformat()
    base_result.update(latest_value=latest_display, required_min_value=required_display)

    if latest_date is not None and latest_date.astimezone(UTC) >= required_min:
        message = "Freshness check passed."
        base_result.update(
            status="passed",
            can_continue=True,
            freshness_status="passed",
            freshness_can_continue=True,
            freshness_message=message,
            message=message,
        )
        return _apply_bypass_post_review_warning(base_result, rule)

    message = f"Freshness check failed: latest {column} is older than allowed lag."
    status = "failed" if normalized_severity == "blocking" else "warning"
    can_continue = normalized_severity == "warning"
    base_result.update(
        status=status,
        can_continue=can_continue,
        freshness_status=status,
        freshness_can_continue=can_continue,
        freshness_message=message,
        message=message,
    )
    return _apply_bypass_post_review_warning(base_result, rule)


def _catalogue_value(row: dict, *names: str):
    for name in names:
        if name in row:
            return row.get(name)
        upper = name.upper()
        if upper in row:
            return row.get(upper)
        lower = name.lower()
        for key, value in row.items():
            if str(key).lower() == lower:
                return value
    return None

def _string_value(value) -> str:
    return "" if value is None else str(value)


def stop_if_failed(result) -> None:
    """Stop notebook execution when a guardrail result is blocking.

    Parameters
    ----------
    result : dict
        Direct schema, freshness, profile behavior, or DQ guardrail result.

    Raises
    ------
    SchemaDriftError
        If the resolved result has ``can_continue=False``.

    """
    resolved = (result or {}).get("result") if isinstance(result, dict) and "result" in result else result
    resolved = resolved or {}
    if bool(resolved.get("can_continue", True)):
        return
    status = resolved.get("status", "failed")
    detail = resolved.get("message") or resolved.get("summary") or "Guardrail blocked execution."
    raise SchemaDriftError(f"Guardrail blocked execution with status: {status}. {detail}")


def _canonical_dq_rule_type(rule_type: Any) -> str:
    return str(rule_type or "").strip()

def _normalize_dq_severity(severity: Any) -> str:
    """Normalize guardrail/DQ severity labels for DQ validation."""
    value = str(severity or "warning").strip().lower()
    return "error" if value in {"block", "blocking", "error"} else "warning"

def _spark_sql_helpers():
    """Return Spark SQL helper modules lazily for DQ runtime helpers."""
    try:
        from pyspark.sql import SparkSession, functions as F
        from pyspark.sql.window import Window
    except Exception as exc:  # pragma: no cover - Fabric/runtime dependency guard
        raise RuntimeError("DQ enforcement helpers require pyspark in the active runtime.") from exc
    return SparkSession, F, Window


_CUSTOM_COLUMN_METHODS = {
    "isNull", "isNotNull", "isin", "rlike", "contains", "startswith", "endswith",
}


def _custom_expression_tree(expression: str) -> ast.Expression:
    """Parse the deliberately small, side-effect-free PySpark Column grammar."""
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ValueError("Custom DQ expression is not valid Python expression syntax.") from exc
    allowed = (
        ast.Expression, ast.BinOp, ast.BitAnd, ast.BitOr,
        ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod,
        ast.UnaryOp, ast.Invert, ast.USub, ast.UAdd,
        ast.Compare, ast.Eq, ast.NotEq, ast.Gt, ast.GtE, ast.Lt, ast.LtE,
        ast.Call, ast.Attribute, ast.Name, ast.Load, ast.Constant,
    )
    for node in ast.walk(tree):
        if not isinstance(node, allowed):
            raise ValueError(f"Custom DQ expression contains unsupported syntax: {type(node).__name__}.")
        if isinstance(node, ast.Name) and node.id != "F":
            raise ValueError(f"Custom DQ expression contains unsupported name {node.id!r}.")
        if isinstance(node, ast.Call):
            is_col = (
                isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "F"
                and node.func.attr in {"col", "lit"}
            )
            is_method = isinstance(node.func, ast.Attribute) and node.func.attr in _CUSTOM_COLUMN_METHODS
            if not (is_col or is_method) or node.keywords:
                raise ValueError(
                    "Custom DQ expression contains an unsupported call. Allowed operations are "
                    "F.col, F.lit, isNull, isNotNull, isin, rlike, contains, startswith, and endswith."
                )
            if is_col:
                if len(node.args) != 1 or not isinstance(node.args[0], ast.Constant):
                    raise ValueError(f"{node.func.attr} requires exactly one literal argument.")
                if node.func.attr == "col" and not isinstance(node.args[0].value, str):
                    raise ValueError("F.col requires a literal string column name.")
            elif node.func.attr in {"isNull", "isNotNull"} and node.args:
                raise ValueError(f"{node.func.attr} does not accept arguments.")
            elif node.func.attr == "isin":
                if not node.args or not all(isinstance(argument, ast.Constant) for argument in node.args):
                    raise ValueError("isin requires one or more literal values.")
            elif node.func.attr in {"rlike", "contains", "startswith", "endswith"}:
                if (
                    len(node.args) != 1
                    or not isinstance(node.args[0], ast.Constant)
                    or not isinstance(node.args[0].value, str)
                ):
                    raise ValueError(f"{node.func.attr} requires exactly one literal string.")
        if isinstance(node, ast.BinOp) and not isinstance(
            node.op, (ast.BitAnd, ast.BitOr, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod)
        ):
            raise ValueError("Custom DQ expression contains an unsupported binary operator.")
        if isinstance(node, ast.UnaryOp) and not isinstance(
            node.op, (ast.Invert, ast.USub, ast.UAdd)
        ):
            raise ValueError("Custom DQ expression contains an unsupported unary operator.")
        if isinstance(node, ast.Compare) and (len(node.ops) != 1 or len(node.comparators) != 1):
            raise ValueError("Custom DQ expression comparisons must be explicit and joined with & or |.")
    return tree


def _custom_expression_columns(expression: str) -> set[str]:
    """Return statically referenced columns after validating the custom grammar."""
    tree = _custom_expression_tree(expression)
    columns: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "F"
            and node.func.attr == "col"
        ):
            if len(node.args) != 1 or not isinstance(node.args[0], ast.Constant) or not isinstance(node.args[0].value, str):
                raise ValueError("F.col requires exactly one literal column name.")
            columns.add(node.args[0].value)
    if not columns:
        raise ValueError("Custom DQ expression must reference at least one column with F.col().")
    return columns


def _custom_expression_column(expression: str, functions):
    """Compile the constrained AST into a native Spark boolean Column without eval()."""
    tree = _custom_expression_tree(expression)

    def build(node):
        if isinstance(node, ast.Expression):
            return build(node.body)
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.BinOp):
            left, right = build(node.left), build(node.right)
            if isinstance(node.op, ast.BitAnd):
                return left & right
            if isinstance(node.op, ast.BitOr):
                return left | right
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                return left / right
            if isinstance(node.op, ast.Mod):
                return left % right
            raise ValueError("Custom DQ expression contains an unsupported binary operator.")
        if isinstance(node, ast.UnaryOp):
            operand = build(node.operand)
            if isinstance(node.op, ast.Invert):
                return ~operand
            if isinstance(node.op, ast.USub):
                return -operand
            if isinstance(node.op, ast.UAdd):
                return +operand
            raise ValueError("Custom DQ expression contains an unsupported unary operator.")
        if isinstance(node, ast.Compare) and len(node.ops) == len(node.comparators) == 1:
            left, right, operator = build(node.left), build(node.comparators[0]), node.ops[0]
            if isinstance(operator, ast.Eq):
                return left == right
            if isinstance(operator, ast.NotEq):
                return left != right
            if isinstance(operator, ast.Gt):
                return left > right
            if isinstance(operator, ast.GtE):
                return left >= right
            if isinstance(operator, ast.Lt):
                return left < right
            return left <= right
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if isinstance(node.func.value, ast.Name):
                value = build(node.args[0])
                return functions.col(value) if node.func.attr == "col" else functions.lit(value)
            target = build(node.func.value)
            return getattr(target, node.func.attr)(*[build(argument) for argument in node.args])
        raise ValueError("Custom DQ expression could not be compiled to a Spark Column.")

    return build(tree)

def _validate_dq_rules(rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validate canonical DQ rules before loading or enforcement."""
    if not isinstance(rules, list):
        raise ValueError("DQ rules must be a list of dictionaries.")

    optional_common = {"severity", "description", "rule_id", "is_active", "review_status"}
    del optional_common  # Documents intentionally accepted fields for callers and tests.

    def require_columns(rule: dict[str, Any], count: int | None = None, *, minimum: int | None = None) -> list[str]:
        cols = rule.get("columns")
        if isinstance(cols, str):
            cols = [c.strip() for c in cols.split(",") if c.strip()]
            rule["columns"] = cols
        if not isinstance(cols, list) or not cols or not all(str(c).strip() for c in cols):
            raise ValueError(f"DQ rule '{rule.get('rule_id', '?')}' columns must be a non-empty list.")
        cols = [str(c).strip() for c in cols]
        rule["columns"] = cols
        if count is not None and len(cols) != count:
            raise ValueError(f"DQ rule '{rule.get('rule_id', '?')}' requires exactly {count} column(s).")
        if minimum is not None and len(cols) < minimum:
            raise ValueError(f"DQ rule '{rule.get('rule_id', '?')}' requires at least {minimum} column(s).")
        return cols

    for i, rule in enumerate(rules):
        if not isinstance(rule, dict):
            raise ValueError(f"DQ rule at index {i} must be a dictionary.")
        rule.setdefault("rule_id", f"dq_rule_{i + 1}")
        rule.setdefault("severity", "warning")
        rule["severity"] = _normalize_dq_severity(rule.get("severity"))
        rule.setdefault("description", "")
        rule["rule_type"] = _canonical_dq_rule_type(rule.get("rule_type"))
        rtype = rule["rule_type"]
        if rtype not in DQ_RULE_TYPES:
            raise ValueError(f"DQ rule '{rule['rule_id']}' has unsupported rule_type '{rtype}'.")

        if rtype in {"completeness", "value_set", "range", "pattern"}:
            require_columns(rule, count=1)
        elif rtype == "uniqueness":
            require_columns(rule, minimum=1)
        elif rtype == "column_relationship":
            require_columns(rule, count=2)
        elif rtype in {"conditional_completeness", "conditional_values"}:
            require_columns(rule, count=2)
        elif rtype == "custom_expression":
            rule.setdefault("columns", [])

        if rtype == "completeness":
            if rule.get("maximum_missing_percent") is None:
                raise ValueError(f"DQ rule '{rule['rule_id']}' requires maximum_missing_percent.")
            if isinstance(rule["maximum_missing_percent"], bool):
                raise ValueError("maximum_missing_percent must be a percentage between 0 and 100.")
            threshold = float(rule["maximum_missing_percent"])
            if not 0 <= threshold <= 100:
                raise ValueError(f"DQ rule '{rule['rule_id']}' maximum_missing_percent must be between 0 and 100.")
            rule["maximum_missing_percent"] = threshold
            if not isinstance(rule.get("treat_blank_as_missing"), bool):
                raise ValueError(f"DQ rule '{rule['rule_id']}' requires boolean treat_blank_as_missing.")
        if rtype == "uniqueness" and "minimum_unique_percent" in rule:
            if isinstance(rule.get("minimum_unique_percent"), bool):
                raise ValueError("minimum_unique_percent must be a percentage between 0 and 100.")
            threshold = float(rule["minimum_unique_percent"])
            if not 0 <= threshold <= 100:
                raise ValueError(
                    f"DQ rule '{rule['rule_id']}' minimum_unique_percent must be between 0 and 100."
                )
            rule["minimum_unique_percent"] = threshold
        if rtype == "value_set":
            if rule.get("mode") not in {"allow", "block"}:
                raise ValueError(f"DQ rule '{rule['rule_id']}' mode must be 'allow' or 'block'.")
            if not isinstance(rule.get("values"), list) or not rule["values"]:
                raise ValueError(f"DQ rule '{rule['rule_id']}' requires a non-empty values list.")
        if rtype == "range":
            if rule.get("minimum") is None and rule.get("maximum") is None:
                raise ValueError(f"DQ rule '{rule['rule_id']}' requires minimum or maximum.")
            rule["minimum_inclusive"] = bool(rule.get("minimum_inclusive", True))
            rule["maximum_inclusive"] = bool(rule.get("maximum_inclusive", True))
        if rtype == "pattern" and not str(rule.get("pattern") or ""):
            raise ValueError(f"DQ rule '{rule['rule_id']}' requires pattern.")
        if rtype == "column_relationship":
            if rule["columns"][0] == rule["columns"][1]:
                raise ValueError(f"DQ rule '{rule['rule_id']}' requires two different columns.")
            if str(rule.get("operator") or "") not in DQ_COMPARISON_OPERATORS:
                raise ValueError(f"DQ rule '{rule['rule_id']}' has unsupported operator.")
        if rtype in {"conditional_completeness", "conditional_values"}:
            if rule["columns"][0] == rule["columns"][1]:
                raise ValueError(f"DQ rule '{rule['rule_id']}' requires two different columns.")
            if str(rule.get("condition_operator") or "") not in {"=", "!="}:
                raise ValueError(
                    f"DQ rule '{rule['rule_id']}' condition_operator must be '=' or '!='."
                )
            if "condition_value" not in rule:
                raise ValueError(f"DQ rule '{rule['rule_id']}' requires condition_value.")
        if rtype == "conditional_completeness":
            if not isinstance(rule.get("treat_blank_as_missing"), bool):
                raise ValueError(
                    f"DQ rule '{rule['rule_id']}' requires boolean treat_blank_as_missing."
                )
        if rtype == "conditional_values":
            if rule.get("mode") not in {"allow", "block"}:
                raise ValueError(f"DQ rule '{rule['rule_id']}' mode must be 'allow' or 'block'.")
            if not isinstance(rule.get("values"), list) or not rule["values"]:
                raise ValueError(f"DQ rule '{rule['rule_id']}' requires a non-empty values list.")
        if rtype == "custom_expression":
            if str(rule.get("expression_language") or "").lower() != "pyspark":
                raise ValueError(f"DQ rule '{rule['rule_id']}' expression_language must be 'pyspark'.")
            expression = str(rule.get("expression") or "").strip()
            if not expression:
                raise ValueError(f"DQ rule '{rule['rule_id']}' requires expression.")
            rule["columns"] = sorted(_custom_expression_columns(expression))
        tolerance = dq_tolerance_parameter(rtype, str(rule.get("mode") or ""))
        if rtype == "uniqueness" and "minimum_unique_percent" in rule and "maximum_failure_percent" not in rule:
            tolerance = "minimum_unique_percent"
        for field in {"maximum_missing_percent", "minimum_unique_percent", "maximum_failure_percent"}:
            if field in rule and field != tolerance:
                raise ValueError(f"DQ rule '{rule['rule_id']}' does not support {field}; prohibited-value rules are strict.")
        if tolerance:
            value = rule.get(tolerance, 100 if tolerance == "minimum_unique_percent" else 0)
            if isinstance(value, bool):
                raise ValueError(f"{tolerance} must be a percentage between 0 and 100.")
            value = float(value)
            if not 0 <= value <= 100:
                raise ValueError(f"{tolerance} must be a percentage between 0 and 100.")
            rule[tolerance] = value
    return rules

def _load_active_dq_rules(metadata_df, table_id: str, active_workspace_id: str | None = None, dataset_name: str | None = None) -> list[dict[str, Any]]:
    """Load active DQ guardrail rules from append-only metadata rows."""
    if isinstance(metadata_df, list):
        latest = [row for row in metadata_df
                  if str(row.get("table_id") or "") == table_id
                  and str(row.get("guardrail_type") or "").lower() == "data_quality"
                  and (active_workspace_id is None or row.get("workspace_id") == active_workspace_id)
                  and (dataset_name is None or "dataset_name" not in row or row.get("dataset_name") == dataset_name)
                  and _is_active_guardrail_rule(row)]
    else:
        _, F, Window = _spark_sql_helpers()
        columns = set(getattr(metadata_df, "columns", []))
        if "rule_key" in columns:
            partition_columns = ["rule_key"]
        elif "rule_id" in columns:
            partition_columns = ["rule_id"]
        else:
            partition_columns = [name for name in ("table_id", "column_name", "rule_type") if name in columns]
        if not partition_columns:
            raise ValueError("DQ metadata must include rule_key or rule identity columns.")
        if "table_id" not in columns:
            raise ValueError("DQ metadata must include table_id for canonical table scoping.")
        latest = metadata_df.filter(F.col("table_id") == table_id)
        if "guardrail_type" in columns:
            latest = latest.filter(F.lower(F.col("guardrail_type")) == "data_quality")
        if active_workspace_id is not None and "workspace_id" in columns:
            latest = latest.filter(F.col("workspace_id") == active_workspace_id)
        if dataset_name is not None and "dataset_name" in columns:
            latest = latest.filter(F.col("dataset_name") == dataset_name)
        order_columns = [name for name in ("_committed_at", "approved_at") if name in columns]
        if order_columns:
            window = Window.partitionBy(*[F.col(name) for name in partition_columns]).orderBy(
                *[F.col(name).desc_nulls_last() for name in order_columns]
            )
            latest = latest.withColumn("_rn", F.row_number().over(window)).filter(F.col("_rn") == 1).drop("_rn")
        if "activation_state" in columns:
            latest = latest.filter(F.lower(F.coalesce(F.col("activation_state"), F.lit(""))) == "active")
        elif "is_active" in columns:
            latest = latest.filter(F.col("is_active") == True)
        else:
            return []
        if "action_type" in columns:
            latest = latest.filter(F.lower(F.coalesce(F.col("action_type"), F.lit("created"))) != "deactivated")
        if "review_state" in columns and "review_status" in columns:
            review_expr = F.coalesce(F.col("review_state"), F.col("review_status"))
        elif "review_state" in columns:
            review_expr = F.col("review_state")
        elif "review_status" in columns:
            review_expr = F.col("review_status")
        else:
            return []
        latest = latest.filter(F.lower(F.coalesce(review_expr, F.lit(""))).isin("self_approved", "governance_approved", "active_pending_governance_review"))

    rules: list[dict[str, Any]] = []
    for row in observation_rows(latest):
        params_raw = row.get("rule_parameters_json") or "{}"
        try:
            params = json.loads(params_raw) if isinstance(params_raw, str) else dict(params_raw)
        except Exception:
            params = {}
        columns_value = params.get("columns") or row.get("columns") or row.get("column_name")
        if isinstance(columns_value, str):
            rule_columns = [c.strip() for c in columns_value.split(",") if c.strip()]
        else:
            rule_columns = list(columns_value or [])
        params = {k: v for k, v in params.items() if k != "columns"}
        rules.append(
            {
                "rule_id": str(row.get("rule_id") or ""),
                "guardrail_rule_id": str(row.get("guardrail_rule_id") or row.get("rule_id") or ""),
                "guardrail_version": int(row.get("guardrail_version") or row.get("configuration_version") or 1),
                "rule_key": str(row.get("rule_key") or row.get("rule_id") or ""),
                "rule_type": _canonical_dq_rule_type(row.get("rule_type")),
                "columns": rule_columns,
                "severity": _normalize_dq_severity(row.get("action") or row.get("severity")),
                "description": str(row.get("description") or ""),
                "review_status": str(row.get("review_status") or ""),
                **({"managed_by": "grain"} if row.get("managed_by") == "grain" else {}),
                **params,
            }
        )
    return _validate_dq_rules(rules)

def check_dq_runtime(
    dataframe,
    config,
    active_workspace_id: str,
    table_name: str,
    *,
    table_id: str,
    store: str,
    store_type: str,
    schema_name: str | None,
    dataset_name: str = "",
    run_id: str = "",
    row_identity_columns: list[str] | None = None,
    context: Mapping[str, Any] | None = None,
    rules_df: Any = None,
    contract_id: str = "",
    contract_version: int = 0,
    diagnostics: str = "sample",
) -> dict[str, Any]:
    """Evaluate native Spark DQ flags, persist rule summaries, and return details.

    Exact observed counts remain visible even within tolerance. The default
    sample mode captures at most ten illustrative source records per rule in
    the same aggregation and stores them in the rule result payload. Full
    diagnostics are an explicit lazy output; none returns no examples. No rows
    are dropped. Unrelated source columns are excluded from sampled examples.
    """
    plan = (context or {}).get("execution_plan")
    execution_mode = plan.execution_mode if plan is not None else "governed"
    if diagnostics not in {"none", "sample", "full"}:
        raise ValueError("diagnostics must be 'none', 'sample', or 'full'.")
    spark_session = getattr(dataframe, "sparkSession", None)
    if spark_session is None or not hasattr(spark_session, "createDataFrame"):
        raise RuntimeError("check_dq requires a Spark DataFrame in the active Microsoft Fabric runtime.")
    source_columns = list(getattr(dataframe, "columns", []))
    identities = list(row_identity_columns or [])
    if not identities:
        identities = [name for name in ("row_uuid", "_row_uuid", "row_id") if name in source_columns][:1]
    missing_identities = [name for name in identities if name not in source_columns]
    if missing_identities:
        raise ValueError(f"row_identity_columns not found in dataframe: {', '.join(missing_identities)}")
    metadata_df = rules_df
    if metadata_df is None:
        metadata_df = load_table_guardrail_rules(
            config, active_workspace_id, spark_session=spark_session, table_id=table_id, context=context,
        )
    rules = (
        []
        if isinstance(metadata_df, list) and not metadata_df
        else _load_active_dq_rules(metadata_df, table_id, active_workspace_id=active_workspace_id, dataset_name=dataset_name or None)
    )
    evaluation = _evaluate_dq_rules(
        dataframe, table_name, rules, sample_size=10 if diagnostics != "none" else 0,
        row_identity_columns=identities,
    )
    checks = evaluation["checks"]
    result = _summarize_dq_guardrail(checks)
    result["diagnostics"] = {"mode": diagnostics, "sample_limit_per_rule": 10 if diagnostics != "none" else 0}
    result["dataframe"] = _dq_tagged_dataframe(dataframe, rules, evaluation=evaluation)
    total_count = evaluation["total_count"]
    failed_rule_count = sum(not check["passed"] for check in checks)
    failed_row_count = evaluation["failed_row_count"]
    applicable_count = evaluation["applicable_row_count"]
    result["summary"] = {
        "DQ_STATUS": result["status"],
        "DQ_RULE_COUNT": len(checks),
        "DQ_FAILED_RULE_COUNT": failed_rule_count,
        "DQ_WARNING_RULE_COUNT": sum(check["status"] == "warning" for check in checks),
        "DQ_ERROR_RULE_COUNT": sum(check["status"] == "failed" for check in checks),
        "DQ_FAILED_ROW_COUNT": failed_row_count,
        "DQ_FAILED_ROW_PERCENT": round((failed_row_count / applicable_count) * 100, 4) if applicable_count else 0.0,
        "DQ_TOTAL_ROW_COUNT": total_count,
        "DQ_CHECKED_ROW_COUNT": applicable_count,
        "DQ_NOT_APPLICABLE_ROW_COUNT": total_count - applicable_count,
        "DQ_PASSED_ROW_COUNT": applicable_count - failed_row_count,
        "DQ_PASSED_ROW_PERCENT": round(((applicable_count - failed_row_count) / applicable_count) * 100, 4) if applicable_count else 0.0,
        "DQ_VIOLATING_RULE_COUNT": sum(check["failed_count"] > 0 for check in checks),
        "DQ_CHECKED_AT": get_current_audit_timestamp(config=config, drop_microseconds=False),
    }
    if not rules:
        result["failed_values"] = _dq_empty_failed_values(spark_session)
        return result

    audit = build_pipeline_audit_fields(config=config, active_workspace_id=active_workspace_id,
                                       runtime_context=plan.runtime_context if plan is not None else context)
    resolved_run_id = str(run_id or "").strip() or str(audit["_activity_id"]).strip()
    if plan is not None:
        resolved_run_id = plan.plan_id
    result["run_id"] = resolved_run_id
    result_workspace = _guardrail_workspace_fields(context, table_id, active_workspace_id)
    summary_rows = []
    for rule, check in zip(rules, checks, strict=True):
        summary_rows.append({
            "guardrail_result_id": str(uuid4()),
            "guardrail_rule_id": rule["guardrail_rule_id"],
            "guardrail_version": rule["guardrail_version"],
            "table_id": table_id,
            "asset_type": "FILE" if str(table_id).startswith("file:") else "TABLE",
            "contract_id": str(contract_id or ""),
            "contract_version": int(contract_version or 0),
            "execution_type": execution_mode,
            "result_id": str(uuid4()),
            "run_id": resolved_run_id,
            "rule_id": rule["rule_id"],
            "action": "Warn" if rule["severity"] == "warning" else "Block",
            **result_workspace,
            "dataset_name": dataset_name,
            "table_name": table_name,
            "column_name": ",".join(rule["columns"]),
            "guardrail_type": "data_quality",
            "rule_type": rule["rule_type"],
            "status": check["status"],
            "can_continue": check["status"] != "failed",
            "severity": rule["severity"],
            "reason": f"{check['failed_count']} observed violation(s) in {check['applicable_count']} applicable row(s); "
                      + ("within tolerance." if check["passed"] else "tolerance exceeded."),
            "expected_value_json": json.dumps({key: value for key, value in rule.items() if key not in {"description", "guardrail_rule_id", "rule_id", "rule_key", "severity"}}, default=str, sort_keys=True),
            "actual_value_json": json.dumps({"failed_count": check["failed_count"], "failed_percent": check["failed_percent"], "total_count": check["total_count"]}, sort_keys=True),
            "result_payload_json": json.dumps({**check, **({"operation_key": ExecutionTiming.current().root.operation_key}
                if ExecutionTiming.current() is not None and ExecutionTiming.current().root.operation_key else {})}, default=str, sort_keys=True),
            **audit,
        })
    plan = (context or {}).get("execution_plan")
    if plan is not None:
        plan.results.extend(summary_rows)
        if not plan.permits_persistence:
            plan.evidence.setdefault("guardrail_history", []).extend(dict(row) for row in summary_rows)
    if persistence_permitted(context):
        write_lakehouse_table(
            spark_session.createDataFrame([coerce_metadata_row_types("METADATA_GUARDRAIL_RESULTS", row) for row in summary_rows],
                schema=metadata_table_schema_registry()["METADATA_GUARDRAIL_RESULTS"]),
            "METADATA_GUARDRAIL_RESULTS", store="Metadata",
            schema=metadata_table_physical_schema(config, "METADATA_GUARDRAIL_RESULTS"),
            context=context or {"config": config, "scope_workspace_id": active_workspace_id}, mode="append",
        )

    if diagnostics == "full":
        result["failed_values"] = _dq_failed_values_dataframe(
            dataframe, rules, run_id=resolved_run_id, row_identity_columns=identities, evaluation=evaluation,
        )
    elif diagnostics == "sample":
        result["failed_values"] = _dq_sample_failed_values(dataframe, rules, checks, run_id=resolved_run_id)
    else:
        result["failed_values"] = _dq_empty_failed_values(spark_session)
    return result


def _dq_failed_value_schema():
    """Return the stable normalized schema for caller-owned DQ failure details."""
    from pyspark.sql.types import StringType, StructField, StructType

    nullable = {"raw_value"}
    return StructType([
        StructField(name, StringType(), name in nullable)
        for name in (
            "failure_event_id", "run_id", "row_identity", "guardrail_rule_id",
            "rule_id", "rule_type", "action", "column_name", "column_role",
            "raw_value", "raw_value_type", "failure_reason",
        )
    ])


def _dq_empty_failed_values(spark_session):
    """Build canonical empty details without starting a Python Spark worker."""
    _, F, _ = _spark_sql_helpers()
    return spark_session.range(0).select(*[
        F.lit(None if field.nullable else "").cast(field.dataType).alias(field.name)
        for field in _dq_failed_value_schema()
    ])


def _dq_sample_failed_values(dataframe, rules, checks, *, run_id):
    """Return bounded captured examples without evaluating the source again."""
    _, F, _ = _spark_sql_helpers()
    types = dict(dataframe.dtypes)
    rows = []
    for rule, check in zip(rules, checks, strict=True):
        for example in check["failure_examples"]:
            values = {item["column_name"]: item["raw_value"] for item in example["values"]}
            event_id = hashlib.sha256(f"{run_id}|{rule['guardrail_rule_id']}|{example['source_record_id']}".encode()).hexdigest()
            for index, name in enumerate(rule["columns"]):
                role = ("left" if index == 0 else "right") if rule["rule_type"] == "column_relationship" else (
                    "participating" if rule["rule_type"] == "uniqueness" and len(rule["columns"]) > 1 else "target"
                )
                rows.append((event_id, run_id, example["row_identity"], rule["guardrail_rule_id"],
                             rule["rule_id"], rule["rule_type"], "Block" if rule["severity"] == "error" else "Warn",
                             name, role, values[name], types[name], f"Row violated {rule['rule_type']} rule {rule['rule_id']}."))
    empty = _dq_empty_failed_values(dataframe.sparkSession)
    if not rows:
        return empty
    schema = _dq_failed_value_schema()
    records = [F.struct(*[F.lit(value).cast(field.dataType).alias(field.name)
                         for field, value in zip(schema, row, strict=True)]) for row in rows]
    # One tiny native relation; union only relaxes raw_value nullability to the stable schema.
    return dataframe.sparkSession.range(1).select(F.explode(F.array(*records)).alias("record")).select("record.*").unionByName(empty)


def _dq_failed_values_dataframe(dataframe, rules, *, run_id: str, row_identity_columns: list[str], evaluation=None):
    """Expand shared failure flags into details using native Spark expressions."""
    _, F, _ = _spark_sql_helpers()
    evaluation = evaluation if evaluation is not None else _evaluate_dq_rules(dataframe, "", rules)
    source_columns = list(dataframe.columns)
    source_types = dict(dataframe.dtypes)
    if row_identity_columns:
        row_identity = F.to_json(
            F.struct(*[F.col(name).alias(name) for name in row_identity_columns]),
            {"ignoreNullFields": "false"},
        )
    else:
        canonical_row = F.to_json(
            F.struct(*[F.col(name).alias(name) for name in sorted(source_columns)]),
            {"ignoreNullFields": "false"},
        )
        row_identity = F.sha2(canonical_row, 256)
    source = evaluation["frame"]
    source_id = F.monotonically_increasing_id()
    events = []
    for rule, flag in zip(rules, evaluation["flags"], strict=True):
        if flag is None:
            continue
        columns = [str(name) for name in rule.get("columns") or ()]
        rule_type = str(rule.get("rule_type") or "")
        if rule_type == "column_relationship":
            column_roles = [(columns[0], "left"), (columns[1], "right")]
        else:
            role = "participating" if rule_type == "uniqueness" and len(columns) > 1 else "target"
            column_roles = [(name, role) for name in columns]
            condition = str(rule.get("condition_column") or "").strip()
            if condition and condition not in columns:
                column_roles.append((condition, "condition"))
        details = F.array(*[
            F.struct(
                F.lit(column_name).alias("column_name"),
                F.lit(column_role).alias("column_role"),
                (
                    F.when(F.col(flag), F.col(column_name).cast("string"))
                    if column_name in source_types
                    else F.lit(None).cast("string")
                ).alias("raw_value"),
                F.lit(source_types.get(column_name, "missing")).alias("raw_value_type"),
            )
            for column_name, column_role in column_roles
        ])
        event_id = F.sha2(F.concat_ws(
            "|", F.lit(run_id), F.lit(rule["guardrail_rule_id"]),
            source_id.cast("string"),
        ), 256)
        reason = f"Row failed {rule['rule_type']} rule {rule['rule_id']}."
        action = "Block" if rule["severity"] == "error" else "Warn"
        events.append(F.struct(
            F.col(flag).alias("failed"),
            F.coalesce(event_id, F.lit("")).alias("failure_event_id"),
            F.lit(run_id).alias("run_id"),
            F.coalesce(row_identity, F.lit("")).alias("row_identity"),
            F.lit(rule["guardrail_rule_id"]).alias("guardrail_rule_id"),
            F.lit(rule["rule_id"]).alias("rule_id"),
            F.lit(rule["rule_type"]).alias("rule_type"), F.lit(action).alias("action"),
            details.alias("details"), F.lit(reason).alias("failure_reason"),
        ))
    if not events:
        return _dq_empty_failed_values(dataframe.sparkSession)
    # Filter the array before exploding so passing rows/rules emit no detail rows.
    return (
        source.select(F.explode(F.filter(F.array(*events), lambda event: event["failed"])).alias("event"))
        .select("event.*")
        .select("*", F.explode("details").alias("detail"))
        .select(
            "failure_event_id", "run_id", "row_identity", "guardrail_rule_id",
            "rule_id", "rule_type", "action", "detail.column_name",
            "detail.column_role", "detail.raw_value", "detail.raw_value_type", "failure_reason",
        )
    ).to(_dq_failed_value_schema())

def _dq_failed_expression(df, rule: dict[str, Any]):
    """Build a raw row predicate without Spark actions or percentage gating."""
    _, F, Window = _spark_sql_helpers()
    rule = _validate_dq_rules([dict(rule)])[0]
    rtype = str(rule["rule_type"])
    cols = [str(column) for column in rule.get("columns", [])]
    dataframe_columns = set(getattr(df, "columns", []))
    missing_columns = [column for column in cols if column not in dataframe_columns]
    if missing_columns:
        raise ValueError(f"DQ rule '{rule['rule_id']}' references missing column(s): {', '.join(missing_columns)}.")
    col_name = cols[0] if cols else None

    def empty_string(column: str):
        return F.col(column).isNull() | (F.trim(F.col(column).cast("string")) == "")

    def compare(left, operator: str, right):
        if operator == "=":
            return left.eqNullSafe(right)
        if operator == "!=":
            return ~left.eqNullSafe(right)
        if operator == ">":
            return left > right
        if operator == ">=":
            return left >= right
        if operator == "<":
            return left < right
        return left <= right

    if rtype == "completeness":
        failed = empty_string(col_name) if rule["treat_blank_as_missing"] else F.col(col_name).isNull()
    elif rtype == "uniqueness":
        failed = F.count(F.lit(1)).over(
            Window.partitionBy(*[F.col("`" + c.replace("`", "``") + "`") for c in sorted(set(cols))])
        ) > F.lit(1)
        if rule.get("require_non_null"):
            for column in cols:
                failed = failed | F.col("`" + column.replace("`", "``") + "`").isNull()
    elif rtype == "value_set":
        contained = F.col(col_name).isin(list(rule["values"]))
        failed = F.col(col_name).isNotNull() & (contained if rule["mode"] == "block" else ~contained)
    elif rtype == "range":
        value_col = F.col(col_name)
        cond = F.lit(False)
        if rule.get("minimum") is not None:
            minimum = F.lit(rule["minimum"])
            cond = cond | (value_col < minimum if rule["minimum_inclusive"] else value_col <= minimum)
        if rule.get("maximum") is not None:
            maximum = F.lit(rule["maximum"])
            cond = cond | (value_col > maximum if rule["maximum_inclusive"] else value_col >= maximum)
        failed = F.col(col_name).isNotNull() & cond
    elif rtype == "pattern":
        failed = F.col(col_name).isNotNull() & ~F.col(col_name).cast("string").rlike(rule["pattern"])
    elif rtype == "column_relationship":
        left = F.col(cols[0])
        right = F.col(cols[1])
        failed = ~compare(left, rule["operator"], right)
        if rule["operator"] in {">", ">=", "<", "<="}:
            one_null = left.isNull() != right.isNull()
            failed = one_null | (left.isNotNull() & right.isNotNull() & failed)
    elif rtype in {"conditional_completeness", "conditional_values"}:
        condition_column = F.col(cols[0])
        condition_value = F.lit(rule["condition_value"])
        condition = compare(condition_column, rule["condition_operator"], condition_value)
        target_column = F.col(cols[1])
        if rtype == "conditional_completeness":
            target_failed = (
                empty_string(cols[1])
                if rule["treat_blank_as_missing"]
                else target_column.isNull()
            )
        else:
            contained = target_column.isin(list(rule["values"]))
            target_failed = target_column.isNotNull() & (
                contained if rule["mode"] == "block" else ~contained
            )
        failed = condition & target_failed
    elif rtype == "custom_expression":
        try:
            passed = _custom_expression_column(rule["expression"], F)
            resolved = df.select(passed.alias("_fabricops_custom_dq_predicate")).schema[0]
            if resolved.dataType.simpleString() != "boolean":
                raise ValueError(
                    "Custom DQ expression must resolve to a boolean Spark Column; "
                    f"received {resolved.dataType.simpleString()}."
                )
            failed = ~passed
        except Exception as exc:  # noqa: BLE001 - normalize Spark analysis failures as rule errors
            raise ValueError(f"Custom DQ rule '{rule['rule_id']}' could not be evaluated: {exc}") from exc
    else:
        raise ValueError(f"Unsupported rule_type: {rtype}")
    return F.coalesce(failed, F.lit(False))

def _dq_applicable_expression(rule):
    """Define the denominator without counting unrelated or ignored rows as passes."""
    _, F, _ = _spark_sql_helpers()
    kind, columns = rule["rule_type"], rule["columns"]
    if kind in {"value_set", "range", "pattern"}:
        return F.col(columns[0]).isNotNull()
    if kind == "custom_expression":
        return _custom_expression_column(rule["expression"], F).isNotNull()
    if kind in {"conditional_completeness", "conditional_values"}:
        condition = F.col(columns[0]).eqNullSafe(F.lit(rule["condition_value"]))
        if rule["condition_operator"] == "!=":
            condition = ~condition
        if kind == "conditional_values":
            condition = condition & F.col(columns[1]).isNotNull()
        return condition
    return F.lit(True)


def _dq_sample_record(rule, source_id, identities):
    """Build a narrow diagnostic record; unrelated business columns are excluded."""
    _, F, _ = _spark_sql_helpers()
    identity = (
        F.to_json(F.struct(*[F.col(name).alias(name) for name in identities]), {"ignoreNullFields": "false"})
        if identities else F.concat(F.lit("source_record:"), source_id.cast("string"))
    )
    return F.struct(
        source_id.cast("string").alias("source_record_id"), identity.alias("row_identity"),
        F.array(*[F.struct(
            F.lit(name).alias("column_name"), F.col(name).cast("string").alias("raw_value"),
        ) for name in sorted(set(rule["columns"]))]).alias("values"),
    )


def _evaluate_dq_rules(df, table_name: str, rules: list[dict[str, Any]], *, sample_size: int = 0,
                       row_identity_columns: list[str] | None = None) -> dict[str, Any]:
    """Aggregate exact observed outcomes and bounded examples in one Spark action.

    Percent tolerances affect the rule decision, never observed counts. Each
    sample slot retains one minimum hashed candidate per distinct predicate;
    no unbounded collection, failure sort, or second data scan is needed.
    Examples are illustrative and can contain fewer than sample_size records.
    """
    _, F, Window = _spark_sql_helpers()
    _validate_dq_rules(rules)
    if not rules:
        return {"frame": df, "flags": [], "checks": [], "total_count": int(df.count()),
                "failed_row_count": 0, "applicable_row_count": 0}
    prefix = "_fabricops_dq_"
    while any(name.startswith(prefix) for name in df.columns):
        prefix += "_"
    expressions, rule_flags, shared_flags, distinct_flags, applicable_flags = [], [], {}, {}, {}
    reporting_fields = {
        "rule_id", "guardrail_rule_id", "guardrail_version", "rule_key", "severity", "business_requirement",
        "description", "is_active", "review_status", "maximum_missing_percent", "minimum_unique_percent",
        "maximum_failure_percent",
    }
    representative_rules = {}
    for rule in rules:
        parameters = {key: value for key, value in rule.items() if key not in reporting_fields}
        if rule["rule_type"] == "uniqueness":
            parameters["columns"] = sorted(set(rule["columns"]))
        signature = json.dumps(parameters, default=lambda value: {
            "python_type": f"{type(value).__module__}.{type(value).__qualname__}", "value": str(value),
        }, sort_keys=True)
        if signature not in shared_flags:
            name = f"{prefix}failed_{len(shared_flags)}"
            shared_flags[signature] = name
            representative_rules[name] = rule
            applicable_flags[name] = f"{name}_applicable"
            expressions.extend([
                _dq_failed_expression(df, rule).alias(name),
                _dq_applicable_expression(rule).alias(applicable_flags[name]),
            ])
        rule_flags.append(shared_flags[signature])
        if rule["rule_type"] == "uniqueness" and "minimum_unique_percent" in rule:
            keys = tuple(sorted(set(rule["columns"])))
            if keys not in distinct_flags:
                name = f"{prefix}distinct_{len(distinct_flags)}"
                distinct_flags[keys] = name
                window = Window.partitionBy(*[F.col(key) for key in keys]).orderBy(F.lit(1))
                expressions.append((F.row_number().over(window) == 1).alias(name))
    evaluated = df.select("*", *expressions)
    source_name = f"{prefix}source_id"
    if sample_size:
        evaluated = evaluated.withColumn(source_name, F.monotonically_increasing_id())
    flags = list(shared_flags.values())
    any_failure = reduce(lambda left, right: left | right, [F.col(name) for name in flags], F.lit(False))
    any_applicable = reduce(lambda left, right: left | right,
                            [F.col(name) for name in applicable_flags.values()], F.lit(False))

    def count_true(predicate):
        return F.sum(F.when(predicate, 1).otherwise(0))

    samples = []
    for flag, rule in representative_rules.items():
        if not sample_size:
            break
        source_id = F.col(source_name)
        record = _dq_sample_record(rule, source_id, list(row_identity_columns or []))
        for slot in range(sample_size):
            samples.append(F.min(F.when(F.col(flag), F.struct(
                F.xxhash64(source_id, F.lit(slot)).alias("rank"), record.alias("record"),
            ))).alias(f"{flag}_sample_{slot}"))
    counts = evaluated.agg(
        F.count(F.lit(1)).alias("__total"),
        *[count_true(F.col(name)).alias(name) for name in [*flags, *applicable_flags.values(), *distinct_flags.values()]],
        count_true(any_failure).alias("__any_failed"), count_true(any_applicable).alias("__any_applicable"), *samples,
    ).first()
    checks = _dq_checks_from_counts(table_name, rules, rule_flags, distinct_flags, applicable_flags, counts)
    for check, flag in zip(checks, rule_flags, strict=True):
        examples = {}
        for slot in range(sample_size):
            candidate = counts[f"{flag}_sample_{slot}"]
            if candidate is not None:
                record = candidate["record"].asDict(recursive=True)
                examples[record["source_record_id"]] = record
        check["failure_examples"] = list(examples.values())
    return {
        "frame": evaluated, "flags": rule_flags, "checks": checks,
        "total_count": int(counts["__total"]), "failed_row_count": int(counts["__any_failed"] or 0),
        "applicable_row_count": int(counts["__any_applicable"] or 0),
    }


def _dq_checks_from_counts(table_name, rules, rule_flags, distinct_flags, applicable_flags, counts):
    """Keep exact observed metrics separate from the authored continuation decision."""
    total = int(counts["__total"])
    checks = []
    for rule, flag in zip(rules, rule_flags, strict=True):
        failed = int(counts[flag] or 0)
        applicable = int(counts[applicable_flags[flag]] or 0)
        failed_percent = (failed / applicable) * 100 if applicable else 0.0
        parameter = dq_tolerance_parameter(rule["rule_type"], str(rule.get("mode") or ""))
        threshold = float(rule.get(parameter, 0)) if parameter else 0.0
        if rule["rule_type"] == "uniqueness" and "minimum_unique_percent" in rule:
            threshold = float(rule["minimum_unique_percent"])
            parameter = "minimum_unique_percent"
            keys = tuple(sorted(set(rule["columns"])))
            distinct = int(counts[distinct_flags[keys]] or 0)
            observed = (distinct / total) * 100 if total else 100.0
            exceeded = observed < threshold
            metric, operator = "distinct_key_percent", ">="
        else:
            observed = failed_percent
            exceeded = observed > threshold
            metric, operator = "missing_percent" if parameter == "maximum_missing_percent" else "failure_percent", "<="
        severity = _normalize_dq_severity(rule.get("severity"))
        checks.append({
            **({"managed_by": "grain", "label": "GRAIN — Uniqueness"} if rule.get("managed_by") == "grain" else {}),
            "check": "dq_rule", "table_name": table_name, "rule_id": str(rule.get("rule_id") or ""),
            "rule_type": rule["rule_type"], "columns": list(rule["columns"]), "severity": severity,
            "status": ("failed" if severity == "error" else "warning") if exceeded else "passed",
            "passed": not exceeded, "tolerance_exceeded": exceeded,
            "failed_count": failed, "total_count": total, "applicable_count": applicable,
            "not_applicable_count": total - applicable, "passed_count": applicable - failed,
            "failed_percent": round(failed_percent, 4),
            "passed_percent": round(((applicable - failed) / applicable) * 100, 4) if applicable else 0.0,
            "observed_metric": metric, "observed_value": round(observed, 4),
            "threshold_parameter": parameter, "threshold_value": threshold, "threshold_operator": operator,
            "description": str(rule.get("description") or ""),
        })
    return checks


def _dq_tagged_dataframe(df, rules: list[dict[str, Any]], *, evaluation=None):
    """Return the full DataFrame tagged with failed DQ rule IDs and row status."""
    _, F, _ = _spark_sql_helpers()
    evaluation = evaluation if evaluation is not None else _evaluate_dq_rules(df, "", rules)
    evaluated = evaluation["frame"]
    sorted_rules = sorted(zip(rules, evaluation["flags"], evaluation["checks"], strict=True), key=lambda pair: str(pair[0].get("rule_id") or ""))
    failed_rule_columns = [
        F.when(F.col(flag), F.lit(str(rule.get("rule_id") or "")))
        for rule, flag, check in sorted_rules if flag is not None
    ]
    failed_rules = F.concat_ws(",", *failed_rule_columns) if failed_rule_columns else F.lit("")
    error_failures = [
        F.when(F.col(flag), F.lit(1)).otherwise(F.lit(0))
        for rule, flag, check in sorted_rules
        if flag is not None and check["status"] == "failed"
    ]
    warning_failures = [
        F.when(F.col(flag), F.lit(1)).otherwise(F.lit(0))
        for rule, flag, check in sorted_rules
        if flag is not None and check["status"] != "failed"
    ]
    error_count = error_failures[0] if error_failures else F.lit(0)
    for failure in error_failures[1:]:
        error_count = error_count + failure
    warning_count = warning_failures[0] if warning_failures else F.lit(0)
    for failure in warning_failures[1:]:
        warning_count = warning_count + failure
    return (
        evaluated.withColumn("_dq_failed_rules", failed_rules)
        .withColumn(
            "_dq_check_status",
            F.when(error_count > F.lit(0), F.lit("failed"))
            .when(warning_count > F.lit(0), F.lit("warning"))
            .otherwise(F.lit("passed")),
        ).select(*[
            F.col("`" + name.replace("`", "``") + "`")
            for name in dict.fromkeys([*df.columns, "_dq_failed_rules", "_dq_check_status"])
        ])
    )


def _summarize_dq_guardrail(checks: list[dict[str, Any]]) -> dict[str, Any]:
    if any(check.get("status") == "failed" for check in checks):
        status = "failed"
        can_continue = False
    elif any(check.get("status") == "warning" for check in checks):
        status = "warning"
        can_continue = True
    else:
        status = "passed"
        can_continue = True
    failed_checks = [check for check in checks if check.get("status") in {"warning", "failed"}]
    if not checks:
        message = "No active guardrail DQ rules found."
    elif failed_checks:
        message = f"DQ guardrail found {len(failed_checks)} rule failure(s): {status}."
    else:
        message = f"DQ guardrail passed {len(checks)} active guardrail rule(s)."
    return {"status": status, "can_continue": can_continue, "checks": checks, "message": message}

# ---------------------------------------------------------------------------
# Canonical Guardrail rule/runtime adapters
# ---------------------------------------------------------------------------

def _parse_parameters(row: Mapping[str, Any]) -> dict[str, Any]:
    raw = row.get("rule_parameters_json") or "{}"
    try:
        return json.loads(raw) if isinstance(raw, str) else dict(raw or {})
    except (TypeError, json.JSONDecodeError):
        return {}

def _select_rule(
    rules_df: Any,
    *,
    guardrail_type: str,
    table_id: str,
    workspace_id: str = "",
) -> dict[str, Any] | None:
    if rules_df is None:
        return None
    rows = (
        rules_df.collect()
        if hasattr(rules_df, "collect")
        else ([rules_df] if isinstance(rules_df, dict) else rules_df)
    )
    candidates: list[dict[str, Any]] = []
    for raw in rows or []:
        row = _row_to_dict(raw)
        if str(row.get("guardrail_type") or "").lower() != guardrail_type.lower():
            continue
        if (row.get("table_id") or str(row.get("table_id") or "")) != table_id:
            continue
        rule_workspace_id = str(row.get("workspace_id") or "")
        if workspace_id and rule_workspace_id != workspace_id:
            continue
        if row.get("is_active") is not True:
            continue
        candidates.append(row)
    if not candidates:
        return None
    candidates.sort(
        key=lambda row: (
            int(row.get("guardrail_version") or 0),
            metadata_timestamp_sort_key(row.get("_committed_at")),
        ),
        reverse=True,
    )
    return candidates[0]

def schema_check_core(
    dataframe: Any,
    expected_schema: dict[str, str] | None = None,
    *,
    preset: str = "strict",
    rules_df: Any = None,
    dataset_name: str = "",
    table_name: str = "",
    workspace_id: str = "",
    table_id: str = "",
) -> dict[str, Any]:
    """Evaluate schema intent using the canonical Guardrail rule contract."""
    del dataset_name, table_name
    if rules_df is None:
        return _guardrail_schema_check_base(dataframe, expected_schema, preset=preset)
    rule = _select_rule(
        rules_df,
        guardrail_type="schema",
        table_id=table_id,
        workspace_id=workspace_id,
    )
    if rule is None:
        return _guardrail_schema_check_base(dataframe, {}, preset="monitor_only")
    params = _parse_parameters(rule)
    expected = params.get("data_types") or {}
    selected_columns = params.get("columns") or list(expected)
    expected_schema = {
        str(column): str(expected.get(column, "")) for column in selected_columns
    }
    rule_type = str(rule.get("rule_type") or "relaxed").lower()
    if "required_columns" in params:
        required_columns = set(params["required_columns"])
        actual_columns, _ = _actual_schema(dataframe)
        # Presence applies only to Required selections; every present contracted
        # column still uses its frozen datatype, regardless of that selection.
        expected_schema = {
            column: datatype for column, datatype in expected_schema.items()
            if column in required_columns or column in actual_columns
        }
    resolved_preset = "strict"
    result = _guardrail_schema_check_base(dataframe, expected_schema, preset=resolved_preset)
    result.update(
        guardrail_type="schema",
        guardrail_rule_id=str(rule.get("guardrail_rule_id") or ""),
        guardrail_version=int(rule.get("guardrail_version") or 1),
        rule_id=str(rule.get("rule_id") or ""),
        rule_type=rule_type,
        severity="blocking",
        action="Block",
    )
    return result


_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _identifier(value: str | None, label: str) -> str:
    text = str(value or "").strip()
    if not _IDENTIFIER.fullmatch(text):
        raise ValueError(f"{label} must be a simple identifier containing letters, numbers, and underscores.")
    return text


def _warehouse_observation_query(schema: str, table_name: str, partition_column: str, change_column: str, *, watermark_only: bool = False) -> str:
    if watermark_only:
        return (
            f"SELECT MAX([{change_column}]) AS partition_value, COUNT_BIG(*) AS row_count, "
            f"MIN([{change_column}]) AS min_change_value, MAX([{change_column}]) AS max_change_value, "
            f"CAST('' AS varchar(64)) AS content_fingerprint FROM [{schema}].[{table_name}]"
        )
    return (
        "SELECT\n"
        f"  [{partition_column}] AS partition_value,\n"
        "  COUNT_BIG(*) AS row_count,\n"
        f"  MIN([{change_column}]) AS min_change_value,\n"
        f"  MAX([{change_column}]) AS max_change_value,\n"
        "  CONVERT(varchar(64), HASHBYTES('SHA2_256', "
        "STRING_AGG(CONVERT(varchar(max), row_fingerprint), '') "
        "WITHIN GROUP (ORDER BY row_fingerprint)), 2) AS content_fingerprint\n"
        "FROM (\n"
        "  SELECT source_row.*, CONVERT(varchar(64), HASHBYTES('SHA2_256', "
        "(SELECT source_row.* FOR JSON PATH, WITHOUT_ARRAY_WRAPPER)), 2) AS row_fingerprint\n"
        f"  FROM [{schema}].[{table_name}] AS source_row\n"
        ") AS fingerprinted\n"
        f"GROUP BY [{partition_column}]"
    )


def _compact_rows(frame: Any, *, timestamp_columns: set[str] | None = None) -> list[dict[str, Any]]:
    timestamp_columns = timestamp_columns or set()
    schema = {field.name: type(field.dataType).__name__ for field in getattr(getattr(frame, "schema", None), "fields", ())}
    source_types = {field.name: field.dataType.simpleString() for field in getattr(getattr(frame, "schema", None), "fields", ())}
    timestamp_columns = timestamp_columns | {name for name, kind in schema.items() if kind == "TimestampType"}
    ntz_columns = {name for name, kind in schema.items() if kind == "TimestampNTZType"}
    compact = []
    for row in frame.collect():
        value = row.asDict(recursive=True) if hasattr(row, "asDict") else dict(row)
        minimum = value.get("min_change_value")
        maximum = value.get("max_change_value")
        compact.append(
            {
                "partition_value": _compact_value(
                    value.get("partition_value"), timestamp="partition_value" in timestamp_columns,
                    timestamp_ntz="partition_value" in ntz_columns,
                ),
                "watermark_type": ("timestamp" if "max_change_value" in timestamp_columns else "timestamp_ntz" if "max_change_value" in ntz_columns else source_types.get("max_change_value", "string")),
                "is_present": int(value.get("row_count") or 0) > 0,
                "row_count": int(value.get("row_count") or 0),
                "min_change_value": _compact_value(minimum, timestamp="min_change_value" in timestamp_columns, timestamp_ntz="min_change_value" in ntz_columns),
                "max_change_value": _compact_value(maximum, timestamp="max_change_value" in timestamp_columns, timestamp_ntz="max_change_value" in ntz_columns),
                "content_fingerprint": str(value.get("content_fingerprint") or ""),
            }
        )
    return compact


def _observe_lakehouse(
    table_name: str,
    store: str,
    schema: str | None,
    partition_column: str,
    change_column: str,
    *,
    spark_session: Any,
    context: dict[str, Any],
    watermark_only: bool = False,
) -> list[dict[str, Any]]:
    from pyspark.sql import functions as F

    frame = read_lakehouse_table(
        table_name,
        store=store,
        schema=schema,
        context={**(context or {}), "_spark_session": spark_session},
    )
    return _observe_dataframe(frame, partition_column, change_column, watermark_only=watermark_only)


def _observe_dataframe(
    frame: Any, partition_column: str, change_column: str, *, watermark_only: bool = False
) -> list[dict[str, Any]]:
    """Aggregate an already-read source DataFrame into observation rows."""
    from pyspark.sql import functions as F

    if watermark_only:
        observed = frame.agg(
            F.max(F.col(change_column)).alias("partition_value"),
            F.count(F.lit(1)).alias("row_count"),
            F.min(F.col(change_column)).alias("min_change_value"),
            F.max(F.col(change_column)).alias("max_change_value"),
        ).select(
            "partition_value", "row_count",
            "min_change_value", "max_change_value", F.lit("").alias("content_fingerprint"),
        )
    else:
        observed = _observe_partition_dataframe(frame, partition_column, change_column)
    schema = {field.name: type(field.dataType).__name__ for field in frame.schema.fields}
    timestamp_columns = {"min_change_value", "max_change_value"} if schema.get(change_column) == "TimestampType" else set()
    if schema.get(partition_column) == "TimestampType":
        timestamp_columns.add("partition_value")
    return _compact_rows(observed, timestamp_columns=timestamp_columns)


def _observe_partition_dataframe(frame: Any, partition_column: str, change_column: str) -> Any:
    """Keep Source Drift fingerprints separate from incremental progress aggregates."""
    from pyspark.sql import functions as F

    row_columns = sorted(frame.columns)
    with_fingerprint = frame.withColumn(
        "_fabricops_content_hash",
        F.sha2(F.to_json(F.struct(*[F.col(name) for name in row_columns])), 256),
    )
    return (
        with_fingerprint.groupBy(partition_column)
        .agg(
            F.count(F.lit(1)).alias("row_count"),
            F.min(F.col(change_column)).alias("min_change_value"),
            F.max(F.col(change_column)).alias("max_change_value"),
            F.sha2(
                F.concat_ws("", F.sort_array(F.collect_list("_fabricops_content_hash"))),
                256,
            ).alias("content_fingerprint"),
        )
        .select(
            F.col(partition_column).alias("partition_value"),
            "row_count",
            "min_change_value",
            "max_change_value",
            "content_fingerprint",
        )
    )


def _validated_observation_identity(
    config: Any, active_workspace_id: str, table_id: str, identity: Mapping[str, Any]
) -> dict[str, Any]:
    """Revalidate a cached physical identity against the active workspace_id."""
    resolved = resolve_physical_table_identity(
        config,
        active_workspace_id,
        store=str(identity["store"]),
        schema=identity.get("schema"),
        table_name=str(identity["table_name"]),
    )
    if str(resolved["table_id"]) != str(table_id):
        raise ValueError(
            f"Physical identity for {table_id!r} does not match workspace_id {active_workspace_id!r}."
        )
    return resolved


@ExecutionTiming.activity("Source Observation", action='Source Observation')
def capture_source_observation(
    *,
    table_id: str,
    dataframe: Any = None,
    incremental_columns: tuple[str, str] | None = None,
    source_identity: Mapping[str, Any] | None = None,
    context=None,
    spark_session=None,
) -> Any:
    """Capture independently configured current-run source Guardrail evidence."""
    config, active_workspace_id, context = resolve_fabric_context() if context is None else (context["config"], context["scope_workspace_id"], context)
    spark = get_spark_session(spark_session, dataframe=dataframe, context=context)
    # An explicit physical source identity does not require Catalogue activation.
    # Revalidate it against this workspace_id rather than trusting global cache state.
    governed_source = (
        _validated_observation_identity(config, active_workspace_id, table_id, source_identity)
        if source_identity is not None
        else None
    )
    if governed_source is None:
        governed_source = resolve_catalogue_table_identity(
            config,
            active_workspace_id,
            table_id,
            spark_session=spark,
            context=context,
        )
    governed_table_id = str(governed_source["table_id"])
    store_key = str(governed_source["store"])
    table_value = _identifier(governed_source["table_name"], "table_name")
    schema = governed_source.get("schema")
    schema_value = _identifier(schema, "schema") if schema is not None else None
    source_type = str(
        governed_source.get("store_type") or governed_source.get("store_kind") or ""
    ).lower()
    if source_type not in {"lakehouse", "warehouse"}:
        raise ValueError(f"Store {store_key!r} must resolve to a Lakehouse or Warehouse.")
    configured_store = get_store(config, active_workspace_id, store_key)
    warehouse_history_path = None
    if source_type == "warehouse":
        configured_schema = schema_value if schema_value is not None else getattr(configured_store, "schema", None)
        if configured_schema is None or not str(configured_schema).strip():
            raise ValueError("schema is required for Warehouse observation; pass it or configure a default schema.")
        schema_value, table_value, _object_name = resolve_warehouse_table_location(
            configured_store, configured_schema, table_value, warehouse_name=configured_store.key
        )
        # Fabric Warehouse publishes read-only Delta logs for tables in OneLake.
        # Metadata may lag the SQL commit; failed access stays unavailable.
        warehouse_history_path = (
            f"abfss://{configured_store.workspace_id}@onelake.dfs.fabric.microsoft.com/"
            f"{configured_store.item_id}/Tables/{schema_value}/{table_value}"
        )
    else:
        table_value, schema_value, _path = resolve_lakehouse_table_location(configured_store, table_value, schema_value)
        if getattr(configured_store, "schema_enabled", False) and schema_value is None:
            raise ValueError(
                "schema is required for schema-enabled Lakehouse observation; pass it or configure a default schema."
            )

    rules_df = load_table_guardrail_rules(
        config,
        active_workspace_id,
        spark_session=spark,
        table_id=governed_table_id,
        context=context,
    )
    freshness_rule = select_table_guardrail_rule(
        rules_df,
        guardrail_type="freshness",
        table_id=governed_table_id,
        workspace_id=active_workspace_id,
    )
    audit = build_pipeline_audit_fields(config=config, active_workspace_id=active_workspace_id, runtime_context=context)

    if (
        freshness_rule is not None
        and str(_catalogue_value(freshness_rule, "rule_type") or "").strip().lower() != "skip"
    ):
        parameters = validate_freshness_parameters(_parse_rule_parameters(freshness_rule))
        # Batch scope is evaluated after the incremental filter by check_freshness.
        if parameters["evaluation_scope"] == "full_dataset":
            evidence = collect_freshness_evidence(parameters,
                source={"asset_type": "TABLE", "table_id": governed_table_id, "store_type": source_type,
                        "resolved_path": _path if source_type == "lakehouse" else warehouse_history_path}, spark_session=spark)
            _CURRENT_FRESHNESS_EVIDENCE[
                (active_workspace_id, source_observation_run_id(context) or str(audit["_activity_id"]), governed_table_id)
            ] = {**evidence, "_activity_id": str(audit["_activity_id"])}

    def capture_columns(partition_column: str, change_column: str, *, watermark_only: bool = False) -> Any:
        observation_columns = {partition_column, change_column}
        if dataframe is not None and observation_columns <= set(
            getattr(dataframe, "columns", ())
        ):
            current = _observe_dataframe(dataframe, partition_column, change_column, watermark_only=watermark_only)
        elif source_type == "warehouse":
            current = _compact_rows(
                read_warehouse_query(
                    _warehouse_observation_query(
                        schema_value, table_value, partition_column, change_column, watermark_only=watermark_only
                    ),
                    store=store_key,
                    context={**(context or {}), "_spark_session": spark},
                )
            )
        else:
            current = _observe_lakehouse(
                table_value,
                store_key,
                schema_value,
                partition_column,
                change_column,
                spark_session=spark,
                context=context,
                watermark_only=watermark_only,
            )
        if not current:
            current = [{"partition_value": None, "row_count": 0, "is_present": None}]
        observation_id = str(uuid4())
        values = [
            {
                **coerce_schema_row_types(
                    processing_state_schema(),
                    {
                        **row,
                        "observation_id": observation_id,
                        "source_table_id": governed_table_id,
                        "target_table_id": None,
                        "workspace_id": active_workspace_id,
                        "run_id": source_observation_run_id(context),
                        "record_id": _processing_state_id(active_workspace_id, governed_table_id, observation_id,
                            {"empty_source": True} if row.get("is_present") is None else row.get("partition_value")),
                        "record_type": "source_observation", "status": "observed",
                        "source_table_name": table_value, "observed_at": audit["_committed_at"],
                        "pipeline_id": getattr(context.get("execution_plan"), "pipeline_id", None),
                        **audit,
                    },
                ),
                "partition_column": partition_column,
                "change_column": change_column,
            }
            for row in current
        ]
        _merge_source_observation_records(values, context=context)
        return spark.createDataFrame(values, schema=processing_state_schema())

    if incremental_columns is not None:
        return capture_columns(*incremental_columns, watermark_only=True)
    return None


def _summary_value(value):
    """Group numeric display values while retaining text and unavailable markers."""
    if value is None:
        return "Not captured"
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        return format(value, ",")
    return str(value)


class ExecutionSummary:
    """Format notebook summaries without materializing any DataFrame."""

    def __init__(self, operation, *, verbose):
        """Start the lifecycle wall clock independently of rounded stage durations."""
        self.operation = operation
        self.verbose = verbose
        self.started = time.perf_counter()

    def details(self, fields):
        """Print aligned, explicit unavailable values to notebook stdout."""
        current = ExecutionTiming.current()
        if self.verbose and current is not None and current.root.name in {"READ", "WRITE"}:
            current.root.detail_fields.extend(fields)
        elif self.verbose:
            for label, value in fields:
                ExecutionTiming.emit(f"   {label:<16}{' ' if len(label) >= 16 else ''}→ {_summary_value(value)}")

    def finish(self, fields):
        """Print a concise successful summary; expand it when verbose output is enabled."""
        current = ExecutionTiming.current()
        if current is not None and current.root.name in {"READ", "WRITE"}:
            current.root.fields = list(fields)
            return max(0.0, time.perf_counter() - current.root.started)
        elapsed = round(max(0.01, time.perf_counter() - self.started), 2)
        total = int(round(elapsed))
        hours, remainder = divmod(total, 3600)
        minutes, seconds = divmod(remainder, 60)
        duration = f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        if self.verbose:
            ExecutionTiming.emit(f"\nFabricOps {self.operation} Summary")
            for label, value in [*fields, ("Total duration", duration)]: ExecutionTiming.emit(f"   {label:<16}{' ' if len(label) >= 16 else ''}→ {_summary_value(value)}")  # noqa: E701
        else: ExecutionTiming.emit(f"FabricOps {self.operation} Summary · " + " · ".join(f"{label}: {_summary_value(value)}" for label, value in [*fields, ("Total duration", duration)]))  # noqa: E701, E501
        return elapsed


def participant_id(participant):
    """Return a typed participant's canonical Table ID or distinct file Source ID."""
    return participant["table_id"]


def resolve_file_participant(*, store, relative_path, file_format, read_options=None, context):
    """Resolve the configured Files root and reuse the canonical contract identity."""
    from fabricops_kit.io.shared import resolve_configured_file_path
    from fabricops_kit.data_contract.shared import file_source_identity
    # Validate before path resolution, including traversal that a path normalizer could hide.
    file_source_identity(asset_workspace_id="validation", item_id="validation", relative_path=relative_path,
                         file_format=file_format, reader_options=read_options)
    options = dict(read_options or {})
    if any(str(key).lower() in {"path", "paths", "context", "store", "relative_path"} for key in options):
        raise ValueError("read_options cannot override the approved file location or runtime context.")
    configured, path, _ = resolve_configured_file_path(store, relative_path, context=context)
    if str(configured.kind).lower() != "lakehouse":
        raise ValueError("File reads require a Lakehouse store; Warehouse file routing is unsupported.")
    source = file_source_identity(asset_workspace_id=configured.workspace_id, item_id=configured.item_id,
        relative_path=path, file_format=file_format, reader_options=options)
    return {**source, "store": store, "logical_id": f"{store}/Files/{source['relative_path']}"}


def resolve_file_write_participant(*, store, relative_path, file_format, context):
    """Resolve exact file target identity independently of writer options."""
    from fabricops_kit.io.shared import validate_file_write
    validate_file_write(relative_path, file_format, "append_all")
    return resolve_file_participant(store=store, relative_path=relative_path, file_format=file_format, context=context)


def writer_scheduled_refresh(*, audit: dict[str, Any], context=None) -> dict[str, Any]:
    """Return the writer schedule, recording unavailable discovery without blocking writes."""
    from fabricops_kit.data_contract.scheduled_refresh import discover_scheduled_refresh

    from copy import deepcopy

    plan = (context or {}).get("execution_plan")
    key = (audit.get("_workspace_id"), audit.get("_notebook_id"))
    cache = None
    if plan is not None and all(isinstance(v, str) and v.strip() for v in key):
        cache = plan.evidence.setdefault("_writer_schedules", {})
        if key in cache:
            return deepcopy(cache[key])
    try:
        discovered = discover_scheduled_refresh(
            context={
                "workspace_id": audit.get("_workspace_id"),
                "notebook_id": audit.get("_notebook_id"),
            },
            workspace_id=str(audit.get("_workspace_id") or "") or None,
            item_id=str(audit.get("_notebook_id") or "") or None,
        )
        status = str(discovered.get("status") or "").strip().lower()
        if status in {"configured", "not_configured"}:
            result = {"status": status, "schedules": list(discovered.get("schedules") or [])}
            if cache is not None:
                cache[key] = deepcopy(result)
            return result
    except Exception:
        # Schedule discovery is optional operational metadata, including runtime/auth failures.
        pass
    return {"status": "unavailable", "schedules": []}


@ExecutionTiming.activity("File Catalogue metadata", action='Recording run and table details')
def persist_file_catalogue(identity, *, context, profile_summary=None, columns=None, write_mode=None):
    """Upsert the current FILE asset and its latest observed schema."""
    if not persistence_permitted(context):
        raise RuntimeError("Dry Run cannot commit Catalogue.")
    from fabricops_kit.data_contract.shared import file_source_identity
    expected = file_source_identity(**{key: identity.get(key) for key in
        ("asset_workspace_id", "item_id", "relative_path", "file_format")})
    table_id = expected["table_id"]
    if table_id != identity.get("table_id") or not identity.get("store"):
        raise ValueError("File Catalogue requires a resolved file participant.")
    config, workspace_id, runtime = resolve_fabric_context(context=context)
    audit = build_pipeline_audit_fields(config=config, active_workspace_id=workspace_id, runtime_context=runtime)
    try:
        configured_workspace_name = getattr(get_store(config, workspace_id, identity["store"]), "workspace_name", None)
    except ValueError:
        configured_workspace_name = None
    asset = {
        "asset_type": "FILE", "table_id": table_id,
        "asset_workspace_id": expected["asset_workspace_id"], "item_id": expected["item_id"],
        "asset_workspace_name": resolve_asset_workspace_name(expected["asset_workspace_id"], context=runtime,
            configured_name=configured_workspace_name, allow_id_fallback=True),
        "columns_json": _catalogue_columns(table_id, None if columns is None else
            [(column.get("column_name"), column.get("data_type")) for column in columns]),
        "layer": identity["store"], "store_type": "lakehouse", "table_name": expected["relative_path"],
        "relative_path": expected["relative_path"], "file_format": expected["file_format"], "is_active": True,
        "first_observed_at": audit["_committed_at"],
        "last_observed_at": audit["_committed_at"], **audit,
    }
    if write_mode is not None:
        asset.update(load_strategy=write_mode, load_strategy_parameters_json={},
            writer_workspace_id=audit["_workspace_id"], writer_notebook_id=audit["_notebook_id"],
            writer_notebook_name=audit["_notebook_name"],
            scheduled_refresh_json=writer_scheduled_refresh(audit=audit, context=context))
    if profile_summary and "grain" in profile_summary.get("activities", []):
        asset["profile_key_candidates_json"] = {"status": "resolved", "max_combination_width": 3,
            **profile_summary["scope"], "candidates": profile_summary["grain_candidates"]}
    merge_catalogue_assets([asset], context=runtime, spark_session=get_spark_session(context=runtime))
    return table_id


def read_file_participant(identity, *, context, spark_session):
    """Read a planned file using foundational I/O and the execution-owned Spark session."""
    from fabricops_kit.io import read_lakehouse_csv, read_lakehouse_json, read_lakehouse_parquet, read_lakehouse_excel
    from fabricops_kit.io.shared import resolve_configured_file_path
    readers = {"csv": read_lakehouse_csv, "json": read_lakehouse_json,
               "parquet": read_lakehouse_parquet, "excel": read_lakehouse_excel}
    _, _, path = resolve_configured_file_path(identity["store"], identity["relative_path"], context=context)
    frame = readers[identity["file_format"]](identity["relative_path"], store=identity["store"],
        context={**context, "_spark_session": spark_session, "_fabricops_suppress_io_log": True}, **identity["reader_options"])
    from fabricops_kit.io.shared import measure_selected_file_bytes
    return {**file_participant_source(identity), "store": identity["store"], "dataframe": frame,
            "source_location": {"asset_workspace_id": identity["asset_workspace_id"], "item_id": identity["item_id"],
                                "relative_path": identity["relative_path"]},
            "resolved_path": path, "read_mode": "full", "is_query": False,
            "_reader_name": readers[identity["file_format"]].__name__,
            "read_metrics": {"rows_read": None, "columns": len(frame.columns), "measurement_source": None, **measure_selected_file_bytes(frame)}}


def _file_profiling_event(plan, source_id, operation, activity, *, executed_at, **outcome):
    binding = plan.runtime_context.get("_pipeline_bindings", {}).get(source_id)
    physical = ({"asset_workspace_id": binding["asset_workspace_id"], "item_id": binding["item_id"],
                 "kind": "lakehouse", "schema": None, "table_name": binding["relative_path"]}
                if binding else None)
    return {"context_key": source_id, "table_id": source_id, "asset_type": "FILE",
            "profiling_mode": (plan.evidence.get("profiling_configuration") or {}).get("profiling_mode", "full"),
            "asset_workspace_id": binding["asset_workspace_id"] if binding else None,
            "workspace_id": plan.workspace_id, "physical": physical,
            "activity": activity, "trigger": operation, "pipeline_run_id": plan.plan_id,
            "executed_at": executed_at, **outcome}


def _file_assessment_reference(plan, source_id, operation):
    binding = plan.runtime_context.get("_pipeline_bindings", {}).get(source_id, {})
    return {"table_id": source_id, "asset_type": "FILE", "asset_workspace_id": binding.get("asset_workspace_id"),
            "run_id": plan.plan_id, "operation": operation, "profile_subject": "file_selection"}


def retain_checked_source(dataframe, *, context):
    """Share the required validation action with consumers until session close."""
    from pyspark import StorageLevel

    plan = context.get("execution_plan")
    if plan is None or not hasattr(dataframe, "persist") or dataframe.is_cached:
        return
    if dataframe.storageLevel != StorageLevel.NONE:
        return
    dataframe.persist(StorageLevel.MEMORY_AND_DISK)
    plan.evidence.setdefault("source_observation_caches", []).append(dataframe)


def schedule_file_profiling(dataframe, *, source_id, context, presentations, operation="read"):
    """Calculate typed file snapshots; commit them only after operation success.

    File completion history is session-local. No durable interval is consumed;
    each new execution reevaluates eligibility because files may be replaced.
    """
    plan = context["execution_plan"]
    settings = validate_pipeline_profiling(plan.evidence.get("profiling_configuration"))
    history = plan.evidence.setdefault("file_profiles", {}).setdefault(source_id, {}).setdefault(operation, {})
    policy = pipeline_profiling_policy(context=context)
    executed_at = datetime.now(UTC).isoformat()
    journal = plan.evidence.setdefault("profiling", [])
    due = {activity for activity in PROFILING_ACTIVITIES
           if profiling_due(policy[activity], history.get(activity, {}), operation, datetime.now(UTC))}
    for activity in PROFILING_ACTIVITIES:
        enabled = policy[activity]["enabled"] and policy[activity]["trigger"] in {operation, "read_or_write"}
        journal.append(_file_profiling_event(plan, source_id, operation, activity, executed_at=executed_at,
            status="running" if activity in due else "skipped",
            **({"results_persisted": False} if activity in due else
               {"reason": "Not due for this operation" if enabled else "disabled"})))
    if not due:
        if settings["profiling_mode"] == "full":
            return _profile_operation_dataframe(dataframe, subject=f"{operation}_dataframe",
                configuration=settings, context=context, presentations=presentations)
        return {"status": "not_due" if any(policy[name]["enabled"] for name in policy) else "disabled",
                "profiling_mode": settings["profiling_mode"],
                "table_id": source_id, "results_persisted": False,
                "assessment_reference": _file_assessment_reference(plan, source_id, operation)}
    limit = settings["profiling_max_rows"]
    scope = {"profiling_mode": settings["profiling_mode"], "profile_scope": "bounded_selection" if limit is not None else "supplied_dataframe", "profiling_max_rows": limit}
    if operation == "read" and limit is None:
        retain_checked_source(dataframe, context=context)
    selected = dataframe.limit(limit) if limit is not None else dataframe
    try:
        metrics = {"preview_rows": []}
        profile = build_profile_dataframe(selected, profiling_mode=settings["profiling_mode"], metrics=metrics)
        row_count = metrics["row_count"]
        candidates = (_spark_profile_key_candidates(selected, profile, max_columns=3, max_candidates=8)
                      if "grain" in due else [])
        columns = (_selected_frequency_columns(selected, metrics.get("compact_rows") or profile, None, 80.0)
                   if "frequency" in due else [])
        frequency = build_frequency_distribution_dataframe(selected, columns=columns, top_n=5) if columns else None
        if "standard" in due:
            presentation = capture_profile_presentation(metrics["preview_rows"], scope=scope, dry_run=not plan.permits_persistence)
            if presentation:
                presentation["spark_session"] = profile.sparkSession
                presentation["title"] += " · File selection"
                presentations.append(presentation)
        sample = None
        if "standard" in due and settings["data_sample_enabled"] and plan.permits_persistence:
            safe_write = operation == "write" and context.get("_sample_file_write_mode") in {"overwrite", "error", "errorifexists"}
            sample = (capture_data_sample(selected) if safe_write else
                      {"capture_status": "omitted", "reason": "unversioned_file_selection",
                       "candidate_count": 0, "sample_count": 0, "rows_json": None, "columns_json": None})
        if plan.permits_persistence:
            if frequency is not None:
                # Detach bounded top-five aggregates before deferred file publication.
                frequency = dataframe.sparkSession.createDataFrame(frequency.collect(), frequency.schema)
            plan.evidence.setdefault("pending_file_profiles", {})[(source_id, operation)] = {
                "profile": profile, "activities": sorted(due), "grain_candidates": candidates,
                "frequency": frequency, "data_sample": sample, "scope": scope, "executed_at": executed_at,
            }
        result = {"status": "completed", "table_id": source_id, "profile": profile, "row_count": row_count,
                  "results_persisted": False, **scope, "grain_candidates": candidates, "frequency_profile": frequency,
                  "assessment_reference": _file_assessment_reference(plan, source_id, operation),
                  "activities": sorted(due)}
        if plan.permits_persistence:
            plan.evidence["pending_file_profiles"][(source_id, operation)]["result"] = result
        else:
            completed_at = datetime.now(UTC).isoformat()
            for activity in sorted(due):
                journal.append(_file_profiling_event(plan, source_id, operation, activity,
                    executed_at=executed_at, status="passed", results_persisted=False,
                    reason="read_only_diagnostic", completed_at=completed_at,
                    empty_result=activity == "frequency" and frequency is None,
                    row_count=row_count, **scope))
        return result
    except BaseException as exc:
        for activity in sorted(due):
            journal.append(_file_profiling_event(plan, source_id, operation, activity,
                executed_at=executed_at, status="failed", results_persisted=False, reason=type(exc).__name__))
        raise


@ExecutionTiming.activity("File profile metadata")
def _persist_file_profile(identity, *, operation, context):
    plan = context["execution_plan"]
    pending = plan.evidence.get("pending_file_profiles", {}).get((identity["table_id"], operation))
    if pending is None:
        return None
    if not persistence_permitted(context):
        raise RuntimeError("Dry Run cannot commit file profiles.")
    if pending.get("completed"):
        return pending
    try:
        role = "source" if operation == "read" else "target"
        snapshot = str(uuid5(NAMESPACE_URL, f"fabricops-file-profile|{plan.workspace_id}|{plan.plan_id}|{identity['table_id']}|{role}"))
        runtime = {**context, "_profile_scope": pending["scope"], "_profile_run_id": plan.plan_id,
                   "_profile_role": role, "table_name": identity["relative_path"]}
        spark = pending["profile"].sparkSession
        profiled = _canonical_profiled_dataframe(pending["profile"], config=context["config"],
            active_workspace_id=plan.workspace_id, runtime_context=runtime, workspace_id=identity["asset_workspace_id"],
            table_id=identity["table_id"], asset_type="FILE", profile_snapshot_id=snapshot)
        _require_catalogue_assets(profiled, context=context, table_name="FILE profiling")
        if "standard" in pending["activities"]:
            _replace_snapshot_rows(dataframe=profiled, table_name=PROFILED_TABLE, row_id="profile_id",
                config=context["config"], active_workspace_id=plan.workspace_id, spark_session=spark)
        if "frequency" in pending["activities"]:
            frequency = (_frequency_metadata_dataframe(pending["frequency"], profiled_df=profiled, table_id=identity["table_id"], config=context["config"], active_workspace_id=plan.workspace_id,
                runtime_context=runtime) if pending["frequency"] is not None else None)
            if frequency is not None and "standard" not in pending["activities"]:
                from pyspark.sql import functions as F
                frequency = frequency.withColumn("profile_id", F.lit(None).cast("string"))
            _replace_frequency_rows(frequency_df=frequency, profiled_df=profiled, config=context["config"],
                active_workspace_id=plan.workspace_id, spark_session=spark)
        completed_at = datetime.now(UTC).isoformat()
        if "standard" in pending["activities"]:
            audit = build_pipeline_audit_fields(config=context["config"], active_workspace_id=plan.workspace_id,
                                                runtime_context=context)
            merge_catalogue_assets([{"asset_type": "FILE", "asset_workspace_id": identity["asset_workspace_id"],
                "table_id": identity["table_id"], "first_profiled_at": audit["_committed_at"],
                "last_profiled_at": audit["_committed_at"], **audit}], context=context, spark_session=spark)
        if pending.get("data_sample") is not None:
            pending["result"]["data_sample"] = publish_profile_sample(
                None, identity=identity, profile_snapshot_id=snapshot, context={**runtime, "_spark_session": spark},
                provenance={"profile_subject": "published_write_batch" if operation == "write" else "file_selection"},
                captured=pending["data_sample"])
        pending["profile_snapshot_id"] = snapshot
        pending["result"].update(results_persisted=True, profile_snapshot_id=snapshot)
        history = plan.evidence.setdefault("file_profiles", {}).setdefault(identity["table_id"], {}).setdefault(operation, {})
        for activity in pending["activities"]:
            empty = activity == "frequency" and pending["frequency"] is None
            event = _file_profiling_event(plan, identity["table_id"], operation, activity,
                executed_at=pending["executed_at"], status="passed", results_persisted=True,
                profile_snapshot_id=snapshot if activity != "grain" and not empty else None,
                completed_at=completed_at, empty_result=empty,
                **({"data_sample": pending["result"]["data_sample"]}
                   if activity == "standard" and pending["result"].get("data_sample") else {}),
                row_count=pending["result"]["row_count"], **pending["scope"])
            plan.evidence.setdefault("profiling", []).append(event)
            history[activity] = {"last_success": completed_at}
        pending["completed"] = True
        return pending
    except BaseException as exc:
        for activity in pending["activities"]:
            plan.evidence.setdefault("profiling", []).append(_file_profiling_event(
                plan, identity["table_id"], operation, activity, executed_at=pending["executed_at"],
                status="failed", reason=type(exc).__name__, results_persisted=None))
        raise


def file_participant_source(identity):
    """Extract the common asset identity and physical file selector for approval comparison."""
    return {key: identity[key] for key in ("asset_type", "table_id", "asset_workspace_id", "item_id",
                                         "relative_path", "file_format", "reader_options")}


def file_binding_source(binding):
    """Decode the explicit reader-options JSON in a persisted file destination."""
    if "reader_options_json" not in binding:
        return dict(binding)
    return {**{key: value for key, value in binding.items() if key != "reader_options_json"},
            "reader_options": json.loads(binding["reader_options_json"])}


def pipeline_physical_bindings(identities, *, config, workspace_id):
    """Capture each participant's configured physical destination independently of execution scope."""
    bindings = {}
    for table_id, item in identities.items():
        if item.get("asset_type") == "FILE":
            source = file_participant_source(item)
            bindings[table_id] = {**{key: value for key, value in source.items() if key != "reader_options"},
                                  "reader_options_json": canonical_pipeline_json(source["reader_options"])}
            continue
        if item.get("asset_type") == "TABLE" and item.get("item_id"):
            bindings[table_id] = {"asset_workspace_id": item["asset_workspace_id"], "item_id": item["item_id"],
                                  "kind": item["store_type"], "schema": item.get("schema"), "table_name": item["table_name"]}
            continue
        store = get_store(config, workspace_id, item["store"])
        bindings[table_id] = {"asset_workspace_id": store.workspace_id, "item_id": store.item_id,
                              "kind": store.kind, "schema": item.get("schema"), "table_name": item["table_name"]}
    return bindings


def build_pipeline_execution_plan(*, execution_mode, sources, targets, selections=None, context=None, spark_session=None, pipeline_id=None):
    """Freeze dynamic Dry Run or Ungoverned participants under one execution."""
    if execution_mode == "governed":
        raise ValueError("Governed requires Pipeline Promotion authority; use setup_pipeline to resolve it.")
    from types import MappingProxyType

    if execution_mode not in {"dry_run", "ungoverned"}:
        raise ValueError("execution_mode must be dry_run, ungoverned or governed.")
    from fabricops_kit.data_contract.shared import validate_contract_definitions

    config, active_workspace_id, runtime = resolve_fabric_context(context=context)
    notebook_id = str(runtime.get("notebook_id") or "").strip()
    identities = resolve_pipeline_participants(
        config, active_workspace_id, sources=sources, targets=targets, context=runtime, spark_session=spark_session,
    )
    pipeline_id = validate_pipeline_id(pipeline_id)
    if selections is None:
        selections = {table_id: {"no_contract": True} for table_id in identities}
    if not isinstance(selections, dict) or set(selections) != set(identities):
        raise ValueError("Supply an explicit contract or No Contract choice for every participating table only.")
    contracts = {}
    for table_id, choice in selections.items():
        if not isinstance(choice, dict):
            raise ValueError("Every contract selection must be an explicit mapping.")
        if choice == {"no_contract": True}:
            contracts[table_id] = None
            continue
        if execution_mode == "ungoverned":
            raise ValueError("Ungoverned does not select or enforce Data Contracts.")
        if set(choice) != {"contract_id", "contract_version"}:
            raise ValueError("Select exact contract_id/contract_version or explicit no_contract=True.")
        selected = resolve_data_contract_version(
            config, active_workspace_id, table_id, choice["contract_id"], choice["contract_version"],
            spark_session=spark_session, context=runtime, allow_draft=execution_mode == "dry_run",
        )
        validate_contract_definitions(selected["contract_payload"])
        contract_guardrail_rows(selected, workspace_id=active_workspace_id, table_id=table_id)
        contracts[table_id] = selected
    plan_id = str(uuid4())
    run_context = {**runtime, "config": config, "scope_workspace_id": active_workspace_id, "_pipeline_spark": spark_session,
                   "_pipeline_bindings": pipeline_physical_bindings(identities, config=config, workspace_id=active_workspace_id)}
    plan = PipelineExecutionPlan(
        execution_mode, active_workspace_id, notebook_id, plan_id,
        json.dumps(identities, default=str, sort_keys=True),
        json.dumps(selections, sort_keys=True), json.dumps(contracts, default=str, sort_keys=True),
        MappingProxyType(run_context),
        pipeline_id=pipeline_id,
    )
    persist_pipeline_run(plan, spark_session=spark_session)
    return plan


def resolve_pipeline_participants(config, active_workspace_id, *, sources, targets, context=None, spark_session=None):
    """Resolve configured participants once under the shared identity validation rules."""
    identities = {}
    for role, participants in (("source", sources), ("target", targets)):
        for participant in participants:
            if participant.get("relative_path") is not None:
                if role == "target":
                    identity = resolve_file_write_participant(**{key: participant.get(key) for key in
                        ("store", "relative_path", "file_format")}, context={**(context or {}), "config": config, "scope_workspace_id": active_workspace_id})
                else:
                    identity = resolve_file_participant(**{key: participant.get(key) for key in
                    ("store", "relative_path", "file_format", "read_options")}, context={**(context or {}), "config": config, "scope_workspace_id": active_workspace_id})
            elif "store" in participant:
                identity = resolve_physical_table_identity(config, active_workspace_id, **{
                    key: participant[key] for key in ("store", "schema", "table_name")
                })
                if participant.get("table_id") not in (None, identity["table_id"]):
                    raise ValueError("Configured participant does not match its canonical table_id.")
            else:
                identity = resolve_catalogue_table_identity(
                    config, active_workspace_id, participant["table_id"], context=context, spark_session=spark_session,
                )
            identity = {**identity, "store_type": identity.get("store_type") or identity.get("store_kind")}
            table_id = participant_id(identity)
            logical_id = participant.get("logical_id") or identity.get("logical_id") or f"{identity['store']}/{identity['table_name']}"
            if table_id in identities and identities[table_id].get("logical_id") != logical_id:
                raise ValueError("A participant must use the same logical_id in every role.")
            roles = list(identities.get(table_id, {}).get("roles", []))
            if role in roles:
                raise ValueError(f"Duplicate {role} participant {table_id!r}.")
            identities[table_id] = {**identity, "logical_id": logical_id, "roles": [*roles, role]}
    if not identities:
        raise ValueError("Configure at least one actual source or target.")
    return identities


def _pipeline_json_default(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def canonical_pipeline_json(value):
    """Serialize pipeline metadata strictly, with ISO date and timestamp values."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                      allow_nan=False, default=_pipeline_json_default)


def _metadata_hash(value):
    return hashlib.sha256(canonical_pipeline_json(value).encode("utf-8")).hexdigest()


def pipeline_record_content(value):
    """Normalize native timestamp instants for exact Spark commit read-back."""
    if isinstance(value, datetime):
        return (value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo else value).isoformat()
    if isinstance(value, dict):
        return {key: pipeline_record_content(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [pipeline_record_content(item) for item in value]
    return value


def validate_pipeline_run(row):
    """Validate native operation facts without a configuration snapshot or definition join."""
    retained = decode_metadata_row("METADATA_PIPELINE_RUN", row)
    row = migrate_asset_references(retained)
    provenance = ("pipeline_version", "promotion_id", "governed_notebook_id", "execution_identity", "run_schema_version")
    if row.get("run_schema_version") is None:
        if any(row.get(key) is not None for key in provenance):
            raise ValueError("Legacy Run has unexpected new provenance; retained evidence cannot be reinterpreted.")
        row = {key: value for key, value in row.items() if key not in provenance}
        retained = {key: value for key, value in retained.items() if key not in provenance}
    elif row["run_schema_version"] not in {3, 4}:
        raise ValueError("Unsupported Pipeline Run schema version.")
    elif row.get("execution_mode") == "governed" and any(row.get(key) in (None, "") for key in provenance):
        raise ValueError("Governed Run requires exact Pipeline Promotion and execution identity provenance.")
    operations = row["operations"]
    keys = [(participant_id(item), item["pipeline_role"]) for item in operations]
    if len(keys) != len(set(keys)) or len({item["operation_key"] for item in operations}) != len(keys):
        raise ValueError("Duplicate Pipeline Run operation membership.")
    for item in operations:
        if item["pipeline_role"] not in {"source", "target"} or not participant_id(item) or not item["destination"]:
            raise ValueError("Pipeline Run requires exact participant roles and destinations.")
        if item.get("asset_type") == "FILE":
            from fabricops_kit.data_contract.shared import validate_contract_source
            source = file_binding_source(operation_physical_binding(item))
            validate_contract_source({"source": source, "table": {}})
            if item["table_id"] != source["table_id"]:
                raise ValueError("File operation table_id must match its physical selector identity.")
            if item["pipeline_role"] == "source" and item["read_mode"] != "full" and item["status"] != "not_started":
                raise ValueError("File source operations require a full Read.")
            if item["pipeline_role"] == "target":
                if row.get("execution_mode") == "governed":
                    raise ValueError("Governed file target authorization is unsupported.")
                if item.get("contract_id") is not None:
                    raise ValueError("File targets cannot use table contracts.")
                if item["status"] == "succeeded" and item["write_mode"] not in {"overwrite", "append_all", "append", "errorifexists", "ignore"}:
                    raise ValueError("Unsupported file write mode.")
        elif item.get("asset_type") != "TABLE" or str(item["table_id"]).startswith("file:"):
            raise ValueError("Table operations require asset_type TABLE and a table identity.")
        refs = [item.get(key) for key in ("contract_id", "contract_version", "payload_sha256")]
        if any(value is not None for value in refs) and not all(value is not None for value in refs):
            raise ValueError("Incomplete Pipeline Run contract reference.")
        refs = item["source_assets"]
        if len({(ref["table_id"], ref["asset_type"]) for ref in refs}) != len(refs):
            raise ValueError("Duplicate Pipeline Run source association.")
        if item["status"] == "succeeded":
            mode = item["read_mode"] if item["pipeline_role"] == "source" else item["write_mode"]
            # Run records retain historical strategy facts; execution validates the five current choices.
            allowed = {"full", "incremental"} if item["pipeline_role"] == "source" else {"overwrite", "append", "append_all", "append_new_only", "scd1", "scd2"}
            if item.get("asset_type") == "FILE" and item["pipeline_role"] == "target":
                allowed = {"overwrite", "append_all", "append", "errorifexists", "ignore"}
            if mode not in allowed:
                raise ValueError("Successful Pipeline Run operation requires its execution mode.")
    if row["status"] == "succeeded" and (not row.get("completed_at") or row["boundary_completed"] is not True
            or row["failures"] or not operations or any(item["status"] != "succeeded" or not item["stages"]
            or len({stage["stage"] for stage in item["stages"]}) != len(item["stages"])
            or any(stage.get("status") not in {"passed", "warning", "skipped"}
                   or stage.get("evaluation_status") == "not_fully_evaluated" for stage in item["stages"])
            for item in operations)):
        raise ValueError("Pipeline Run success requires complete whole-run operation results.")
    return retained if retained.get("run_schema_version") != 4 or has_retained_asset_workspaces(retained) else row


def pipeline_participation(runs):
    """Project persisted Run operations into queryable participant rows in Spark.

    Declared but unstarted operations are excluded. Failed attempts remain visible;
    neither overall Run success nor source associations imply data dependencies.
    Each operation’s asset_workspace_id identifies the physical participant, independently of
    the execution workspace. Files reuse their existing Source ID as the common Catalogue asset key.
    Released Run descriptors keep their original source_id/table_id fields.
    """
    from pyspark.sql import functions as F

    decoded = decode_metadata_dataframe("METADATA_PIPELINE_RUN", runs)
    operations = decoded.select("*", F.explode("operations").alias("operation"))
    return operations.filter(F.col("operation.status") != "not_started").select(
        "run_id", "pipeline_id", F.col("workspace_id").alias("execution_workspace_id"),
        F.col("status").alias("run_status"), "execution_mode",
        F.col("started_at").alias("run_started_at"),
        F.col("completed_at").alias("run_completed_at"),
        "_activity_id", "_notebook_id", "_notebook_name", "_workspace_name",
        F.col("operation.operation_key").alias("operation_key"),
        F.col("operation.table_id").alias("table_id"),
        F.col("operation.asset_type").alias("asset_type"),
        F.col("operation.pipeline_role").alias("pipeline_role"),
        F.col("operation.status").alias("operation_status"),
        F.col("operation.publication_status").alias("publication_status"),
        F.col("operation.started_at").alias("operation_started_at"),
        F.col("operation.completed_at").alias("operation_completed_at"),
        F.col("operation.destination").alias("destination"),
        F.lower(F.col("operation.asset_workspace_id")).alias("asset_workspace_id"),
    )


def reconcile_pipeline_participation(legacy, runs):
    """Classify archived activity participation without modifying either input.

    A match requires the activity, execution workspace, physical notebook, Table
    ID and role. More than one candidate Run is ambiguous; no Run ID is invented.
    This is a migration report, never a runtime fallback or a dependency graph.
    """
    from pyspark.sql import functions as F

    candidates = pipeline_participation(runs).filter(F.col("table_id").isNotNull()).alias("run")
    historical = legacy.alias("legacy")
    legacy_asset_id = (F.coalesce(F.col("legacy.table_id"), F.col("legacy.source_id"))
                       if "source_id" in legacy.columns else F.col("legacy.table_id"))
    condition = (
        (F.col("legacy._activity_id") == F.col("run._activity_id"))
        & (F.col("legacy.workspace_id") == F.col("run.execution_workspace_id"))
        & (F.col("legacy._notebook_id") == F.col("run._notebook_id"))
        & (F.length(F.trim(F.col("legacy._activity_id"))) > 0)
        & (F.length(F.trim(F.col("legacy._notebook_id"))) > 0)
        & (legacy_asset_id == F.col("run.table_id"))
        & (F.col("legacy.pipeline_role") == F.col("run.pipeline_role"))
    )
    matches = historical.join(candidates, condition, "left").groupBy(
        F.col("legacy.workspace_id").alias("workspace_id"),
        F.col("legacy.lineage_id").alias("lineage_id"),
    ).agg(F.countDistinct("run.run_id").alias("candidate_run_count"), F.min("run.run_id").alias("candidate_run_id"))
    return legacy.join(matches, ["workspace_id", "lineage_id"], "left").withColumn(
        "match_status", F.when(F.col("candidate_run_count") == 1, "matched")
        .when(F.col("candidate_run_count") > 1, "ambiguous").otherwise("unmatched")
    ).withColumn("run_id", F.when(F.col("candidate_run_count") == 1, F.col("candidate_run_id"))).drop("candidate_run_id")


# Run-scoped Catalyst dependency graphs describe Write input, not retained target rows.
_LINEAGE_MAX_NODES = 10000
_LINEAGE_MAX_EDGES = 30000
_LINEAGE_MAX_BYTES = 1000000
_LINEAGE_MAX_OUTPUTS = 1000
_LINEAGE_PASSTHROUGH = {"SubqueryAlias", "View", "Filter", "Sort", "GlobalLimit", "LocalLimit",
    "Distinct", "Deduplicate", "Repartition", "RepartitionByExpression", "ResolvedHint", "CollectMetrics"}
_LINEAGE_KNOWN_EXPRESSIONS = set("""Alias AttributeReference Literal Cast Add Subtract Multiply Divide IntegralDivide
Remainder UnaryMinus UnaryPositive Abs Round BRound Ceil Floor Pmod Pow Sqrt Exp Log Greatest Least
EqualTo EqualNullSafe LessThan LessThanOrEqual GreaterThan GreaterThanOrEqual And Or Not IsNull
IsNotNull In InSet Coalesce CaseWhen If Upper Lower Concat ConcatWs Substring StringTrim
StringTrimLeft StringTrimRight Length StringLength RegExpReplace RegExpExtract StringReplace
Contains StartsWith EndsWith Like RLike StringLocate StringTranslate StringLPad StringRPad
AggregateExpression Sum Count Average Min Max First Last CollectList CollectSet
ApproxCountDistinct HyperLogLogPlusPlus VariancePop VarianceSamp StddevPop StddevSamp
SortOrder WindowExpression RowNumber Rank DenseRank PercentRank CumeDist NTile Lead Lag
GetStructField GetArrayItem GetMapValue CreateNamedStruct CreateArray CreateMap ArrayJoin
ArrayDistinct ArraySort SortArray ArrayContains Size ElementAt GetArrayStructFields
ToJson StructsToJson JsonToStructs FromJson Sha2 Md5 XxHash64 Murmur3Hash Crc32
Year Month DayOfMonth DayOfWeek Hour Minute Second DateAdd DateSub DateDiff AddMonths
TruncDate TruncTimestamp ParseToDate ParseToTimestamp UnixTimestamp FromUnixTime
DateFormatClass CurrentDate CurrentTimestamp Uuid Rand Randn KnownNotNull PromotePrecision
CheckOverflow NormalizeNaNAndZero IsNaN NaNvl IfNull NullIf NullIfZero TryEval TryCast
Explode PosExplode Inline Stack UnresolvedSeed""".split())


def _lineage_seq(value):
    return [value.apply(i) for i in range(value.size())]


def _lineage_option(value):
    return value.get() if value.isDefined() else None


def _lineage_key(attribute):
    expr = attribute.exprId()
    return f"{expr.jvmId()}:{expr.id()}"


def _lineage_plan(dataframe):
    return dataframe._jdf.queryExecution().analyzed()


def _lineage_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass
class LineageTracker:
    """Session-owned trusted boundaries; JVM references never enter persisted Runs."""

    reads: list = dataclass_field(default_factory=list)
    bridges: list = dataclass_field(default_factory=list)
    serial: int = 0
    source_limit_reached: bool = False

    def register(self, dataframe, asset, *, opaque=False):
        """Bind physical Read leaves, or retain an explicit opaque query boundary."""
        root = _lineage_plan(dataframe)
        pending = [root]
        leaves, visited = [], 0
        while pending:
            visited += 1
            if visited > _LINEAGE_MAX_NODES:
                self.source_limit_reached = True
                raise ValueError("lineage_limit")
            node = pending.pop()
            children = _lineage_seq(node.children())
            if children:
                pending.extend(children)
            else:
                leaves.append(node)
            if len(leaves) + len(pending) > 128:
                self.source_limit_reached = True
                raise ValueError("Read plan exceeds the bounded source registry.")
        if len(self.reads) + len(leaves) > 128:
            # Eviction could hide a conflicting identity for an equivalent plan.
            self.source_limit_reached = True
            raise ValueError("lineage_limit")
        for node in leaves:
            self.reads.append((node, dict(asset), opaque))

    def analyse(self, dataframe):
        """Build a bounded expression graph without evaluating business rows."""
        if self.source_limit_reached:
            raise ValueError("lineage_limit")
        return _ColumnLineageBuilder(self).analyse(_lineage_plan(dataframe))

    def bridge(self, dataframe, fragment):
        """Retain a proven FabricOps-owned snapshot boundary, never a user conversion."""
        self.bridges.append((_lineage_plan(dataframe), fragment))
        self.bridges[:] = self.bridges[-32:]


class _ColumnLineageBuilder:
    def __init__(self, tracker):
        self.tracker = tracker
        self.nodes = {}
        self.edges = set()
        self.depth = 0

    def node(self, kind, operation, *, stable=None, **fields):
        if len(self.nodes) >= _LINEAGE_MAX_NODES:
            raise ValueError("lineage_limit")
        self.tracker.serial += 1
        key = f"source:{_lineage_digest(stable)}" if stable is not None else f"n{self.tracker.serial}"
        self.nodes[key] = {"node_id": key, "node_type": kind, "operation": operation, **fields}
        return key

    def edge(self, source, target, role="VALUE"):
        if len(self.edges) >= _LINEAGE_MAX_EDGES:
            raise ValueError("lineage_limit")
        if source != target:
            self.edges.add((source, target, role))

    def unknown(self, operation, code):
        return self.node("UNKNOWN", operation, gap_code=code)

    def expression(self, expr, inputs):
        kind = expr.getClass().getSimpleName()
        if kind == "AttributeReference":
            return inputs.get(_lineage_key(expr)) or self.unknown(kind, "unresolved_attribute")
        fields = {}
        if kind == "Alias":
            fields["name"] = str(expr.name())
        try:
            fields["data_type"] = str(expr.dataType().simpleString())
        except Exception:
            pass
        # Never persist expr.sql(), treeString(), Python code or literal values.
        token = self.node("LITERAL" if kind == "Literal" else "EXPRESSION", kind, **fields)
        if kind not in _LINEAGE_KNOWN_EXPRESSIONS:
            self.nodes[token]["gap_code"] = "opaque_udf" if "UDF" in kind else "unsupported_expression"
        if kind == "AggregateExpression":
            self.nodes[token]["name"] = "DISTINCT" if expr.isDistinct() else "ALL"
            self.edge(self.expression(expr.aggregateFunction(), inputs), token)
            condition = _lineage_option(expr.filter())
            if condition is not None:
                self.edge(self.expression(condition, inputs), token, "FILTER")
        elif kind == "WindowExpression":
            self.edge(self.expression(expr.windowFunction(), inputs), token)
            spec = expr.windowSpec()
            for value in _lineage_seq(spec.partitionSpec()):
                self.edge(self.expression(value, inputs), token, "GROUP")
            for value in _lineage_seq(spec.orderSpec()):
                self.edge(self.expression(value, inputs), token, "ORDER")
        elif kind == "CaseWhen":
            for branch in _lineage_seq(expr.branches()):
                self.edge(self.expression(branch._1(), inputs), token, "CONDITION")
                self.edge(self.expression(branch._2(), inputs), token)
            otherwise = _lineage_option(expr.elseValue())
            if otherwise is not None:
                self.edge(self.expression(otherwise, inputs), token)
        else:
            for index, child in enumerate(_lineage_seq(expr.children())):
                self.edge(self.expression(child, inputs), token, "CONDITION" if kind == "If" and index == 0 else "VALUE")
        return token

    def visit(self, plan):
        self.depth += 1
        if self.depth > 160:
            raise ValueError("lineage_limit")
        try:
            return self.plan_node(plan)
        finally:
            self.depth -= 1

    def plan_node(self, plan):
        kind = str(plan.nodeName())
        attributes = _lineage_seq(plan.output())
        # Only framework-owned checkpoints can bridge a severed logical plan.
        for boundary, fragment in reversed(self.tracker.bridges):
            if plan.sameResult(boundary):
                if len(attributes) != len(fragment["output_ids"]):
                    break
                self.nodes.update(fragment["nodes"])
                self.edges.update(fragment["edges"])
                return dict(zip((_lineage_key(a) for a in attributes), fragment["output_ids"])), fragment["rowset"]
        children = _lineage_seq(plan.children())
        if not children:
            matches = [(asset, opaque) for root, asset, opaque in self.tracker.reads if plan.sameResult(root)]
            identities = {}
            for asset, opaque in matches:
                key = _lineage_digest(asset)
                identities[key] = (asset, opaque or identities.get(key, ({}, False))[1])
            if len(identities) == 1:
                asset, opaque = next(iter(identities.values()))
                if not opaque:
                    rowset = self.node("SOURCE_ASSET", "Read", stable=[asset, "rows"], **asset)
                    outputs = {}
                    for attribute in attributes:
                        name = str(attribute.name())
                        column = {**asset, "column_id": build_column_id(asset["table_id"], name), "name": name,
                                  "data_type": str(attribute.dataType().simpleString())}
                        outputs[_lineage_key(attribute)] = self.node("SOURCE_COLUMN", "Read", stable=column, **column)
                    return outputs, rowset
            if kind in {"Range", "OneRowRelation"} and not matches:
                rowset = self.node("GENERATED", kind)
                return {_lineage_key(a): self.node("GENERATED", kind, name=str(a.name())) for a in attributes}, rowset
            reason = "ambiguous_read" if len(identities) > 1 else "opaque_query" if matches else "unregistered_or_severed_read"
            rowset = self.unknown(kind, reason)
            return {_lineage_key(a): rowset for a in attributes}, rowset
        supported = kind in _LINEAGE_PASSTHROUGH | {"Project", "Aggregate", "Join", "Union", "Window", "Generate"}
        if not supported:
            rowset = self.unknown(kind, "unsupported_plan")
            return {_lineage_key(a): rowset for a in attributes}, rowset
        results = [self.visit(child) for child in children]
        inputs = {}
        for columns, _rowset in results:
            for key, value in columns.items():
                if key in inputs and inputs[key] != value:
                    inputs[key] = self.unknown(kind, "ambiguous_attribute")
                else:
                    inputs[key] = value
        labels = {}
        if kind == "SubqueryAlias":
            labels["name"] = str(plan.identifier().name())
        stage = self.node("OPERATOR", kind, **labels)
        for _columns, rowset in results:
            self.edge(rowset, stage, "ROW_SET")
        influence = []
        if kind == "Filter":
            influence = [(plan.condition(), "FILTER")]
        elif kind == "Join":
            condition = _lineage_option(plan.condition())
            influence = [(condition, "JOIN")] if condition is not None else []
            self.nodes[stage]["name"] = str(plan.joinType().sql())
        elif kind == "Aggregate":
            influence = [(e, "GROUP") for e in _lineage_seq(plan.groupingExpressions())]
        elif kind == "Sort":
            influence = [(e, "ORDER") for e in _lineage_seq(plan.order())]
        elif kind == "Deduplicate":
            influence = [(e, "GROUP") for e in _lineage_seq(plan.keys())]
        elif kind == "Distinct":
            influence = [(a, "GROUP") for a in _lineage_seq(children[0].output())]
        elif kind == "RepartitionByExpression":
            influence = [(e, "PARTITION") for e in _lineage_seq(plan.partitionExpressions())]
        for expr, role in influence:
            self.edge(self.expression(expr, inputs), stage, role)
        named = {}
        if kind in {"Project", "Aggregate", "Window"}:
            expressions = _lineage_seq(getattr(plan, {"Project": "projectList", "Aggregate": "aggregateExpressions", "Window": "windowExpressions"}[kind])())
            named = {_lineage_key(expr): expr for expr in expressions}
        generator = self.expression(plan.generator(), inputs) if kind == "Generate" else None
        generated = {_lineage_key(a) for a in _lineage_seq(plan.generatorOutput())} if generator else set()
        if generator:
            self.edge(generator, stage, "ROW_SET")
        outputs = {}
        for index, attribute in enumerate(attributes):
            key = _lineage_key(attribute)
            column = self.node("COLUMN", kind, name=str(attribute.name()), data_type=str(attribute.dataType().simpleString()))
            self.edge(stage, column, "TRANSFORM")
            if kind == "Union":
                for child, (mapping, _rowset) in zip(children, results):
                    fields = _lineage_seq(child.output())
                    self.edge(mapping[_lineage_key(fields[index])], column)
            elif key in named:
                self.edge(self.expression(named[key], inputs), column)
            elif key in generated:
                self.edge(generator, column)
            elif key in inputs:
                self.edge(inputs[key], column)
            else:
                self.edge(self.unknown(kind, "unresolved_output"), column)
            outputs[key] = column
        return outputs, stage

    def analyse(self, plan):
        columns, rowset = self.visit(plan)
        if len(self.nodes) > _LINEAGE_MAX_NODES or len(self.edges) > _LINEAGE_MAX_EDGES:
            raise ValueError("lineage_limit")
        return {"nodes": self.nodes, "edges": self.edges, "rowset": rowset,
                "output_ids": [columns[_lineage_key(a)] for a in _lineage_seq(plan.output())]}


def _lineage_ancestors(fragment, output):
    incoming = {}
    for source, target, role in fragment["edges"]:
        incoming.setdefault(target, []).append((source, role))
    pending, seen, roots, gaps, transformations = [(output, ())], set(), {}, set(), set()
    while pending:
        token, roles = pending.pop()
        if (token, roles) in seen:
            continue
        seen.add((token, roles))
        if len(seen) > _LINEAGE_MAX_EDGES * 2:
            raise ValueError("lineage_limit")
        node = fragment["nodes"][token]
        if node.get("gap_code"):
            gaps.add(node["gap_code"])
        if node["node_type"] in {"EXPRESSION", "OPERATOR"}:
            transformations.add(token)
        if node["node_type"] in {"SOURCE_COLUMN", "SOURCE_ASSET"}:
            roots.setdefault(token, set()).update(roles or ("VALUE",))
        for source, dependency in incoming.get(token, []):
            next_roles = set(roles)
            if dependency not in {"VALUE", "TRANSFORM"}:
                next_roles.add(dependency)
            if next_roles - {"ROW_SET"}:
                next_roles.discard("ROW_SET")
            pending.append((source, tuple(sorted(next_roles))))
    status = "partial" if gaps and roots else "unknown" if gaps else "complete"
    return {"status": status, "sources": [{"node_id": key, "dependency_types": sorted(roles)} for key, roles in sorted(roots.items())],
            "gaps": sorted(gaps), "transformation_node_ids": sorted(transformations)}, {token for token, _role in seen}


def _lineage_graph(fragment, names, table_id, write_mode):
    outputs, keep = [], set()
    for name, token in zip(names, fragment["output_ids"]):
        detail, ancestors = _lineage_ancestors(fragment, token)
        keep.update(ancestors)
        outputs.append({"column_id": build_column_id(table_id, name), "column_name": name, "node_id": token, **detail})
    statuses = {row["status"] for row in outputs}
    status = "complete" if statuses == {"complete"} else "unknown" if statuses <= {"unknown"} else "partial"
    graph = {"version": 1, "detector": "spark_catalyst_v1", "scope": "write_input", "write_mode": write_mode,
             "status": status, "output_count": len(names), "omitted_output_count": 0, "gaps": [], "outputs": outputs,
             "nodes": [fragment["nodes"][key] for key in sorted(keep)],
             "edges": [{"source_node_id": a, "target_node_id": b, "dependency_type": c}
                       for a, b, c in sorted(fragment["edges"]) if a in keep and b in keep]}
    if len(json.dumps(graph).encode()) > _LINEAGE_MAX_BYTES:
        raise ValueError("lineage_limit")
    return graph


def _lineage_tracker(plan):
    return plan.lineage.setdefault("tracker", LineageTracker())


def register_read_lineage(plan, result):
    """Freeze trusted Read identities without persisting JVM objects or row data."""
    try:
        table_id = result["table_id"]
        binding = plan.runtime_context["_pipeline_bindings"][table_id]
        asset = {"table_id": table_id, "asset_type": result.get("asset_type", "TABLE"),
                 "asset_workspace_id": binding["asset_workspace_id"]}
        _lineage_tracker(plan).register(result["dataframe"], asset,
            opaque=bool(result.get("is_query") and binding.get("kind") == "warehouse"))
    except Exception:
        # Unsupported runtimes still retain participation and an explicit Write gap.
        pass


def capture_write_lineage(dataframe, *, context, table_id, write_mode):
    """Attach lineage before writer materialization; introspection never fails a Write."""
    plan = (context or {}).get("execution_plan")
    if plan is None:
        return None
    try:
        identity = json.loads(plan.participants_json).get(table_id)
        if not identity:
            return None
        key = "target:" + (identity.get("logical_id") or identity['store'] + '/' + identity['table_name'])
        record = plan.evidence["operations"].get(key)
        if record is None:
            return None
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    names, fragment = [], None
    try:
        names = list(dataframe.columns)
        if len(names) > _LINEAGE_MAX_OUTPUTS:
            raise ValueError("lineage_limit")
        fragment = _lineage_tracker(plan).analyse(dataframe)
        graph = _lineage_graph(fragment, names, table_id, write_mode)
    except Exception as exc:
        code = "lineage_limit" if isinstance(exc, (ValueError, RecursionError)) else "plan_access_unavailable"
        # A bounded fallback must itself succeed even if JVM access or graph budgets fail.
        # Omitted outputs are explicit; a shortened graph can never claim completeness.
        fragment = None
        outputs, nodes, used_bytes = [], [], 0
        for index, name in enumerate(names[:_LINEAGE_MAX_OUTPUTS]):
            used_bytes += len(json.dumps(name).encode()) + 1000
            if used_bytes > _LINEAGE_MAX_BYTES // 2:
                break
            token = f"unknown:{index}"
            outputs.append({"column_id": build_column_id(table_id, name), "column_name": name,
                "node_id": token, "status": "unknown", "sources": [], "gaps": [code], "transformation_node_ids": []})
            nodes.append({"node_id": token, "node_type": "UNKNOWN", "operation": "Unresolved", "gap_code": code})
        graph = {"version": 1, "detector": "spark_catalyst_v1", "scope": "write_input", "write_mode": write_mode,
            "status": "unknown", "output_count": len(names), "omitted_output_count": len(names) - len(outputs),
            "gaps": [code], "outputs": outputs, "nodes": nodes, "edges": []}

    record["lineage"] = graph
    return fragment


def bridge_write_snapshot(dataframe, fragment, *, context):
    """Preserve only snapshots produced and verified by FabricOps itself."""
    plan = (context or {}).get("execution_plan")
    if plan is not None and fragment is not None:
        try:
            _lineage_tracker(plan).bridge(dataframe, fragment)
        except Exception:
            pass


def _column_lineage_snapshot(run):
    from fabricops_kit.config.metadata_schemas import decode_metadata_row

    decoded = decode_metadata_row("METADATA_PIPELINE_RUN", validate_pipeline_run(run))
    fields = metadata_table_schema_registry()["METADATA_PIPELINE_RUN"].fieldNames()
    return pipeline_record_content({name: decoded[name] for name in fields if name in decoded})


def column_lineage_rows(run):
    """Project scalar Power BI facts from a Run; participation never becomes a dependency.

    Grain: Run/Write/output/source/dependency type, with null-source rows for
    constants and gaps. Historical Runs without a graph produce no facts.
    """
    from fabricops_kit.config.metadata_schemas import AUDIT_SCHEMA_FIELDS, decode_metadata_row

    decoded = decode_metadata_row("METADATA_PIPELINE_RUN", validate_pipeline_run(run))
    rows = []
    audit = {name: run.get(name) for name, *_ in AUDIT_SCHEMA_FIELDS}
    for operation in decoded.get("operations", []):
        graph = operation.get("lineage")
        if graph is None:
            continue
        if graph["version"] != 1:
            raise ValueError("Unsupported Run column-lineage version.")
        nodes = {node["node_id"]: node for node in graph["nodes"]}
        base = {"lineage_version": 1, "run_id": run["run_id"], "operation_key": operation["operation_key"],
            "target_asset_workspace_id": operation["asset_workspace_id"], "target_table_id": operation["table_id"],
            "target_asset_type": operation["asset_type"],
            "publication_status": operation.get("publication_status"), **audit}
        for output in graph["outputs"]:
            for source in output["sources"] or [{"node_id": None, "dependency_types": []}]:
                root = nodes.get(source["node_id"], {})
                for dependency in source["dependency_types"] or [None]:
                    record_type = ("COLUMN_DEPENDENCY" if root.get("column_id") else "ROW_SET_DEPENDENCY" if root
                                   else "OUTPUT" if output["status"] == "complete" else "GAP")
                    row = {**base, "record_type": record_type,
                        "target_column_id": output["column_id"], "target_column_name": output["column_name"],
                        "source_asset_workspace_id": root.get("asset_workspace_id"), "source_table_id": root.get("table_id"),
                        "source_asset_type": root.get("asset_type"), "source_column_id": root.get("column_id"),
                        "source_column_name": root.get("name"), "dependency_type": dependency,
                        "coverage": output["status"]}
                    row["lineage_id"] = _metadata_hash([run["run_id"], operation["operation_key"], output["column_id"],
                                                        source["node_id"], dependency])
                    rows.append(row)
        if graph["gaps"] or graph["omitted_output_count"]:
            rows.append({**base, "lineage_id": _metadata_hash([run["run_id"], operation["operation_key"], "capture_gap"]),
                "record_type": "CAPTURE_GAP", "coverage": "unknown"})
    return rows


def publish_column_lineage(run, *, context, spark_session=None):
    """Materialize an exact finalized Run as retry-safe scalar Delta facts.

    The Run is verified before publication. A single idempotent Delta append
    projects the entire immutable snapshot; confirmed aborted metadata conflicts
    can retry without replaying business Writes. Exact read-back confirms lost
    acknowledgements. Historical participation rows remain untouched.
    """
    if not persistence_permitted(context):
        return {"status": "diagnostic_only", "row_count": 0}
    if not run.get("completed_at"):
        raise ValueError("Column lineage publication requires a finalized Run.")
    rows = column_lineage_rows(run)
    if not rows:
        return {"status": "not_captured", "row_count": 0}
    from delta.tables import DeltaTable
    from pyspark.sql import functions as F
    from fabricops_kit.config.metadata_schemas import coerce_metadata_row_types

    spark = get_spark_session(spark_session, context=context)
    table = "METADATA_DATA_LINEAGE"
    schema = metadata_table_schema_registry()[table]
    # Spark materializes omitted nullable columns as SQL NULL. Compare the same
    # physical shape, including sparse CAPTURE_GAP rows, without dropping fields.
    physical = [coerce_metadata_row_types(table, {**dict.fromkeys(schema.fieldNames()), **row}) for row in rows]
    expected = {row["lineage_id"]: pipeline_record_content(row) for row in physical}
    if len(expected) != len(physical):
        raise ValueError("Column lineage contains duplicate fact identities.")
    stored = read_lakehouse_table("METADATA_PIPELINE_RUN", store="Metadata",
        schema=metadata_table_physical_schema(context["config"], "METADATA_PIPELINE_RUN"),
        context={**context, "_spark_session": spark, "_fabricops_suppress_io_log": True})
    matches = _collect_pipeline_metadata_rows(stored.where(F.col("run_id") == run["run_id"]).limit(2))
    if len(matches) != 1 or _column_lineage_snapshot(matches[0]) != _column_lineage_snapshot(run):
        raise ValueError("Lineage requires the exact committed finalized Run snapshot.")
    _store, _table, _schema, path = resolve_configured_lakehouse_table("Metadata", table,
        metadata_table_physical_schema(context["config"], table), context=context)
    properties = DeltaTable.forPath(spark, path).detail().select("properties").first()["properties"]
    if "delta.setTransactionRetentionDuration" in properties:
        raise RuntimeError("Column lineage requires unbounded Delta transaction identity retention.")

    confirmation = {}
    def confirmed():
        observed = (spark.read.format("delta").load(path).where((F.col("run_id") == run["run_id"])
            & (F.col("lineage_version") == 1)).select(*schema.fieldNames()))
        values = [pipeline_record_content(row) for row in _collect_pipeline_metadata_rows(observed)]
        actual = {row["lineage_id"]: row for row in values}
        different = {key for key in expected.keys() & actual.keys() if expected[key] != actual[key]}
        fields = sorted({name for key in different for name in expected[key].keys() | actual[key].keys()
                         if name not in expected[key] or name not in actual[key] or expected[key][name] != actual[key][name]})
        confirmation.update(expected_rows=len(expected), observed_rows=len(values),
            missing_rows=len(expected.keys() - actual.keys()), unexpected_rows=len(actual.keys() - expected.keys()),
            duplicate_rows=len(values) - len(actual), mismatched_rows=len(different), differing_fields=fields)
        return len(values) == len(expected) and actual == expected

    frame = spark.createDataFrame(physical, schema)
    try:
        write_metadata_frame(frame, path, table, options={"txnAppId": "fabricops-column-lineage:" + run["run_id"], "txnVersion": 1})
    except Exception:
        if not confirmed():
            raise
    if not confirmed():
        error = RuntimeError("Column lineage projection was not confirmed; inspect the Run and projection before retrying. "
                             "Confirmation: " + canonical_pipeline_json(confirmation))
        error.lineage_confirmation = dict(confirmation)
        raise error
    return {"status": "published", "row_count": len(physical), "source_run_sha256": _metadata_hash(_column_lineage_snapshot(run))}


@ExecutionTiming.activity("Lineage metadata", action='Recording run and table details')
def sync_pipeline_lineage(plan, *, spark_session=None):
    """Retry projection independently of the already committed business/Run outcome."""
    run = plan.evidence["final_result"]
    if not plan.permits_persistence or not any(op.get("lineage") for op in run.get("operations", [])):
        return
    digest = _metadata_hash(_column_lineage_snapshot(run))
    if plan.evidence.get("lineage_projection", {}).get("source_run_sha256") == digest:
        return
    try:
        plan.evidence["lineage_projection"] = publish_column_lineage(run,
            context={**plan.runtime_context, "execution_plan": plan}, spark_session=spark_session)
    except Exception as exc:
        plan.evidence["lineage_projection"] = {"status": "failed", "error_type": type(exc).__name__}
        if getattr(exc, "lineage_confirmation", None) is not None:
            plan.evidence["lineage_projection"]["confirmation"] = dict(exc.lineage_confirmation)
        error = RuntimeError(f"Run {run['run_id']} is committed, but column lineage projection failed. Retry finalize_pipeline(pipeline) "
                             "or rebuild from the finalized Run; do not replay business Writes.")
        error.run_id = run["run_id"]
        error.published = any(op.get("publication_status") == "published" for op in run.get("operations", []))
        error.failed_stage = "Lineage metadata"
        raise error from exc


@ExecutionTiming.activity("Run serialization")
def pipeline_run_row(plan, *, status, completed_at=None, durable=False):
    """Capture actual table/contract participation and governed settings."""
    identities, contracts = json.loads(plan.participants_json), json.loads(plan.contracts_json)
    operations = []
    for table_id, identity in identities.items():
        contract = contracts.get(table_id)
        for role in identity["roles"]:
            key = f"{role}:{identity.get('logical_id') or identity['store'] + '/' + identity['table_name']}"
            actual = plan.evidence["operations"][key]
            operations.append({"operation_key": key,
                "table_id": table_id, "asset_type": identity.get("asset_type", "TABLE"),
                "asset_workspace_id": plan.runtime_context["_pipeline_bindings"][table_id]["asset_workspace_id"],
                "pipeline_role": role,
                "contract_id": contract["contract_id"] if contract else None,
                "contract_version": contract["contract_version"] if contract else None,
                "payload_sha256": hashlib.sha256(contract["contract_payload_json"].encode()).hexdigest() if contract else None,
                **({"publication_status": actual.get("publication_status") or plan.evidence.get("publication_outcomes", {}).get(table_id, {}).get("status")}
                   if role == "target" and (actual.get("publication_status") or table_id in plan.evidence.get("publication_outcomes", {})) else {}),
                **({name: actual.get(name) for name in ("file_write_parameters_json", "output_path")}
                   if role == "target" and identity.get("asset_type") == "FILE" else {}),
                "destination": {key: value for key, value in plan.runtime_context["_pipeline_bindings"][table_id].items()
                                if key not in {"asset_workspace_id", "table_id", "asset_type"}},
                **{name: actual.get(name) for name in ("read_parameters", "write_parameters", "repartition_by", "read_mode", "write_mode", "query_sha256", "incremental_target_table_id",
                    "started_at", "completed_at", "rows_read", "rows_written", "observed_columns_json")},
                "metrics": dict(actual.get("metrics") or {}),
                **({"lineage": actual["lineage"]} if "lineage" in actual else {}),
                **({"timing": actual["timing"]} if actual.get("timing") is not None else {}),
                "source_assets": actual.get("source_assets", []),
                "status": actual["status"], "stages": actual["stages"]})
    config = plan.runtime_context["config"]
    row = {"run_id": plan.plan_id, "pipeline_id": plan.pipeline_id,
        "execution_mode": plan.execution_mode, "workspace_id": plan.workspace_id,
        "started_at": plan.evidence["started_at"], "completed_at": completed_at, "status": status,
        "pipeline_version": plan.pipeline_version,
        "promotion_id": plan.promotion_id or None, "governed_notebook_id": plan.governed_notebook_id or None,
        "execution_identity": plan.runtime_context.get("user_id") or plan.runtime_context.get("user_name") or None,
        "run_schema_version": 4,
        "boundary_completed": plan.evidence.get("boundary_completed", False),
        "operations": sorted(operations, key=lambda item: item["operation_key"]),
        "profiling": plan.evidence.get("profiling", []), "failures": plan.evidence["failures"],
        "warnings_json": canonical_pipeline_json(plan.evidence.get("warnings", [])),
        **(build_runtime_audit_fields(config=config, active_workspace_id=plan.workspace_id, runtime_context=plan.runtime_context) if durable else {})}
    validate_pipeline_run(row)
    return coerce_metadata_row_types("METADATA_PIPELINE_RUN", row)


def _collect_pipeline_metadata_rows(frame):
    """Collect physical pipeline metadata timestamps as unambiguous UTC instants."""
    from pyspark.sql import functions as F
    from pyspark.sql.types import TimestampType

    # TimestampType.collect() returns driver-local naive datetimes, whereas
    # timestamps inside Run JSON are UTC. Collect physical instants as integer
    # microseconds to avoid local-time ambiguity (including DST overlaps). Keep
    # aware UTC values in the CAS snapshot so createDataFrame preserves instants.
    timestamps = {field.name for field in frame.schema.fields if isinstance(field.dataType, TimestampType)}
    frame = frame.select(*[F.unix_micros(F.col(name)).alias(name) if name in timestamps else F.col(name)
                           for name in frame.columns])
    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    rows = [_row_to_dict(row) for row in frame.collect()]
    for row in rows:
        for name in timestamps:
            if row[name] is not None:
                row[name] = epoch + timedelta(microseconds=row[name])
    return rows


@ExecutionTiming.activity("Run read-back")
def _read_pipeline_run_rows(plan, *, spark_session=None, candidate=None):
    timing = ExecutionTiming.current()
    if timing is not None:
        timing.counts["spark_collect_actions"] = 1
    if candidate is not None:
        frame = committed_run_frame(spark_session, candidate)
        if frame is not None:
            if timing is not None:
                timing.counts["committed_file_reads"] = 1
            return _collect_pipeline_metadata_rows(frame.limit(2))
    if timing is not None:
        timing.counts["table_lookups"] = 1
    frame = read_lakehouse_table("METADATA_PIPELINE_RUN", store="Metadata",
        schema=metadata_table_physical_schema(plan.runtime_context["config"], "METADATA_PIPELINE_RUN"),
        context={**(plan.runtime_context or {}), "_spark_session": spark_session, "_fabricops_suppress_io_log": True})
    return _collect_pipeline_metadata_rows(frame.filter(
        "`run_id` = '" + plan.plan_id.replace("'", "''") + "'").limit(2))


def _pipeline_run_publication_content(row):
    """Treat absent and SQL NULL declared retired Run fields as equivalent."""
    retirements = RETIRED_METADATA_COLUMNS["METADATA_PIPELINE_RUN"]
    return {name: value for name, value in pipeline_record_content(row).items()
            if not (name in retirements and retirements[name] is None and value is None)}


@ExecutionTiming.activity("Run publication")
def _merge_pipeline_run_row(plan, row, *, spark_session=None):
    from delta.tables import DeltaTable
    from pyspark.sql.types import StructField, StructType

    spark = get_spark_session(spark_session, context=plan.runtime_context)
    table = "METADATA_PIPELINE_RUN"
    schema = metadata_table_schema_registry()[table]
    physical = encode_metadata_row(table, validate_pipeline_run(row))
    expected = plan.evidence.get("persisted_run_row")
    if expected is not None:
        expected = encode_metadata_row(table, expected)
    unchanged = expected is not None and _pipeline_run_publication_content(expected) == _pipeline_run_publication_content(physical)
    _store, _table, _schema, path = resolve_configured_lakehouse_table(
        "Metadata", table, metadata_table_physical_schema(plan.runtime_context["config"], table), context=plan.runtime_context)
    previous = plan._run_files.get(path)
    plan._run_files.clear()
    candidate = None
    replaced = False
    if previous is not None and expected is not None and not unchanged:
        with ExecutionTiming("Run Delta replacement", parent=ExecutionTiming.current()) as timing:
            def count_replacement(name):
                timing.counts[name] = timing.counts.get(name, 0) + 1
            replaced, candidate = retry_delta_metadata(lambda: replace_confirmed_run_file(
                spark, path, previous, expected, physical, schema, count_replacement))
            timing.counts["snapshot_misses"] = int(not replaced)
            timing.counts["retries"] = max(0, timing.counts.get("delta_attempts", 0) - 1)
    if unchanged:
        candidate = previous
        timing = ExecutionTiming.current()
        if timing is not None:
            timing.counts["unchanged_writes_avoided"] = 1
    elif expected is None:
        # The pinned append transaction checks the ID and unbounded retention.
        # Confirm the winner below even when SetTransaction reports a replay.
        with ExecutionTiming("Run Delta append", parent=ExecutionTiming.current()) as timing:
            timing.counts["delta_write_invocations"] = 1
            def count_action(name):
                timing.counts[name] = timing.counts.get(name, 0) + 1
                if name == "delta_attempts":
                    timing.counts["retries"] = timing.counts[name] - 1
            candidate = write_metadata_frame(physical, path, table, spark_session=spark,
                options={"txnAppId": "fabricops-pipeline-run:" + plan.plan_id, "txnVersion": 0}, on_action=count_action)
    elif not replaced:
        # Compare the complete previous row inside the transaction. No physical
        # token column or per-update table metadata mutation is needed.
        with ExecutionTiming("Run merge validation", parent=ExecutionTiming.current()) as timing:
            def count_action(name):
                timing.counts[name] = timing.counts.get(name, 0) + 1
            validate_metadata_merge(table, [physical], path, on_action=count_action, spark_session=spark)
        frame = spark.createDataFrame([{**physical, "_expected": expected}], StructType([
            *schema.fields, StructField("_expected", schema, True)])).coalesce(1)
        previous = "struct(" + ",".join("target.`" + name + "`" for name in schema.fieldNames()) + ")"
        changes = {name: "source.`" + name + "`" for name in schema.fieldNames()}
        # Newly published Runs leave retained retired columns NULL. Fence those
        # values too: another writer must not add a historical approval mid-run.
        retired_nulls = "".join(" AND target.`" + name + "` IS NULL" for name in sorted(
            set(expected) & set(RETIRED_METADATA_COLUMNS[table])))
        changes["run_id"] = ("CASE WHEN target.completed_at IS NULL AND "
            "(target.status <> 'failed' OR source.status = 'failed') AND (" + previous + " <=> source._expected) " + retired_nulls + " "
            "THEN source.run_id ELSE CAST(raise_error('Stale or terminal Pipeline Run') AS STRING) END")
        from pyspark.sql import functions as F
        # Give Delta a target-only predicate for file pruning as well as the
        # source equality. Keep the complete previous-row fence on the update.
        match = (F.col("target.run_id") == F.lit(physical["run_id"])) & (F.col("target.run_id") == F.col("source.run_id"))
        timing = ExecutionTiming.current()
        def attempt():
            if timing is not None:
                timing.counts["delta_attempts"] = timing.counts.get("delta_attempts", 0) + 1
                timing.counts["retries"] = timing.counts["delta_attempts"] - 1
            with ExecutionTiming("Run Delta merge", parent=timing):
                return DeltaTable.forPath(spark, path).alias("target").merge(
                    frame.alias("source"), match).whenMatchedUpdate(set=changes).execute()
        retry_delta_metadata(attempt)
    stored = _read_pipeline_run_rows(plan, spark_session=spark, candidate=None if unchanged else candidate)
    observed = validate_pipeline_run(stored[0]) if len(stored) == 1 else {}
    wanted = validate_pipeline_run(physical)
    observed_content, wanted_content = _pipeline_run_publication_content(observed), _pipeline_run_publication_content(wanted)
    if not observed or observed_content != wanted_content:
        differing = sorted(name for name in observed_content.keys() | wanted_content.keys()
                           if name not in observed_content or name not in wanted_content
                           or observed_content[name] != wanted_content[name])
        # Field names diagnose canonical differences without logging metadata values.
        raise RuntimeError("Pipeline Run publication was not confirmed. "
                           + ("Differing fields: " + ", ".join(differing) if len(stored) == 1
                              else f"Expected one Run row; observed {len(stored)}."))
    plan.evidence["persisted_run_row"] = stored[0]
    # Retain provenance only after the exact physical read-back, including raw
    # JSON, timestamps and audit fields. Unknown acknowledgements never seed it.
    if (candidate is not None and candidate.physical == stored[0]
            and stored[0]["completed_at"] is None and stored[0]["status"] == "incomplete"):
        plan._run_files[path] = candidate
    timing = ExecutionTiming.current()
    if timing is not None:
        timing.counts["confirmed_changed_publications"] = int(not unchanged)


@ExecutionTiming.activity("Run metadata", action='Recording run and table details')
def persist_pipeline_run(plan, *, spark_session=None, status="incomplete", completed_at=None):
    """Persist one authoritative Delta snapshot; confirm lost acknowledgements by read-back."""
    durable = plan.permits_persistence
    row = None
    try:
        if plan.evidence["failures"] or any(item["status"] == "failed" for item in plan.evidence["operations"].values()) or any(
            result.get("can_continue") is False for result in plan.results):
            status = "failed"
        row = pipeline_run_row(plan, status=status, completed_at=completed_at, durable=durable)
        if durable:
            previous = plan.evidence.get("persisted_run_row")
            if previous is not None:
                before, after = (_pipeline_run_publication_content(value) for value in (previous, row))
                before.pop("_committed_at", None)
                after.pop("_committed_at", None)
                if before == after:
                    row["_committed_at"] = previous.get("_committed_at")
            _merge_pipeline_run_row(plan, row, spark_session=spark_session)
        return row
    except Exception as exc:
        if row is not None:
            try:
                matches = _read_pipeline_run_rows(plan, spark_session=spark_session)
                if len(matches) == 1:
                    observed = validate_pipeline_run(matches[0])
                    if _pipeline_run_publication_content(observed) == _pipeline_run_publication_content(row):
                        plan.evidence["persisted_run_row"] = matches[0]
                        return row
            except Exception:
                plan.evidence["persistence_failed"] = True
                plan.evidence["failures"].append({"code": "evidence_commit_unknown"})
                raise RuntimeError(
                    "Pipeline run evidence persistence outcome is unknown; inspect the committed Delta snapshot. "
                    "A committed complete snapshot is authoritative; do not replay this plan. Create a new plan for a retry."
                ) from exc
        plan.evidence["persistence_failed"] = True
        # Connector exception messages can contain credentials or business values.
        plan.evidence["failures"].append({"code": "evidence_persistence_failed", "exception_type": type(exc).__name__})
        raise RuntimeError("Pipeline run evidence persistence failed; create a new plan.") from exc


class PipelineOperation:
    """Serialize a plan's operations and finalization, including rejected retries."""

    def __init__(self, plan, role, arguments):
        """Capture bound parameters without retaining data or credentials in metadata."""
        self.plan, self.role, self.arguments = plan, role, arguments
        self.record = None
        self.observed_columns = None

    @ExecutionTiming.activity("Admission")
    def __enter__(self):
        """Reserve the operation before iterating inputs or executing any stage."""
        plan = self.plan
        if not isinstance(plan, PipelineExecutionPlan):
            raise ValueError("An explicit PipelineExecutionPlan is required.")
        plan.lock.acquire()
        args = self.arguments
        try:
            if plan.evidence.get("sealed") or plan.evidence.get("persistence_failed"):
                raise RuntimeError("Execution plan is closed or evidence persistence failed; create a new plan.")
            if plan.evidence["failures"] and plan.permits_persistence:
                raise RuntimeError("Pipeline run previously failed; create a new plan.")
            physical_identity = (resolve_file_participant(**{key: args.get(key) for key in
                ("store", "relative_path", "file_format", "read_options")}, context=plan.runtime_context)
                if self.role == "source" and args.get("relative_path") is not None else
                resolve_file_write_participant(**{key: args.get(key) for key in ("store", "relative_path", "file_format")}, context=plan.runtime_context)
                if self.role == "target" and args.get("relative_path") is not None else
                resolve_physical_table_identity(plan.runtime_context["config"], plan.workspace_id,
                    **{key: args[key] for key in ("store", "schema", "table_name")}))
            self.physical_identity = physical_identity
            table_id = participant_id(physical_identity)
            identities = json.loads(plan.participants_json)
            identity = identities.get(table_id)
            if identity is None or self.role not in identity["roles"]:
                raise ValueError("Operation must match a declared pipeline participant and role.")
            actual_binding = pipeline_physical_bindings(
                {table_id: physical_identity}, config=plan.runtime_context["config"], workspace_id=plan.workspace_id,
            )[table_id]
            expected_binding = plan.runtime_context.get("_pipeline_bindings", {}).get(table_id)
            if actual_binding != expected_binding:
                raise ValueError("Operation physical destination differs from the execution plan's frozen binding.")
            logical = identity.get("logical_id") or f"{identity['store']}/{identity['table_name']}"
            key = f"{self.role}:{logical}"
            if plan.evidence["operations"][key]["status"] != "not_started":
                raise ValueError("Duplicate operation: retries require a new pipeline execution plan.")
            timing = ExecutionTiming.current()
            if timing is not None:
                timing.root.operation_key = key
            self.timing_started = time.perf_counter()
            self.record = {"status": "incomplete", "stages": [],
                           "started_at": datetime.now(UTC).isoformat()}
            plan.evidence["operations"][key] = self.record
            # These are the notebook settings retained and compared in Governed mode.
            # Exact processing parameters are retained in the approved Pipeline Activation.
            is_file_target = self.role == "target" and identity.get("asset_type") == "FILE"
            processing_parameters = ({"read_parameters": None, "write_parameters": None,
                "repartition_by": args.get("repartition_by")} if is_file_target else validated_pipeline_processing(role=self.role,
                read_mode=str(args.get("read_mode", "full") or "").strip().lower() if self.role == "source" else None,
                write_mode=str(args.get("write_mode", "overwrite") or "").strip().lower() if self.role == "target" else None,
                read_parameters=args.get("read_parameters") if self.role == "source" else None,
                write_parameters=args.get("write_parameters") if self.role == "target" else None,
                repartition_by=args.get("repartition_by") if self.role == "target" else None))
            if is_file_target:
                if plan.execution_mode == "governed":
                    raise ValueError("Governed file targets require explicit destination authorization; file-target Pipeline Promotion is not supported.")
                self.record["file_write_parameters_json"] = canonical_pipeline_json({key: args.get(key) for key in
                    ("write_options",)})
            self.record.update(
                store=str(identity["store"]),
                requested_schema=args.get("schema"),
                read_parameters=json.loads(canonical_pipeline_json(args.get("read_parameters") or {})) if self.role == "source" else None,
                repartition_by=args.get("repartition_by") if self.role == "target" else None,
                write_parameters=json.loads(canonical_pipeline_json(args.get("write_parameters") or {})) if self.role == "target" else None,
                read_mode=str(args.get("read_mode", "full") or "").strip().lower() if self.role == "source" else None,
                write_mode=str(args.get("write_mode", "overwrite") or "").strip().lower() if self.role == "target" else None,
                query_sha256=hashlib.sha256(args["query"].encode()).hexdigest() if args.get("query") else None,
                incremental_target_table_id=args.get("target_table_id"),
                rows_read=None,
                rows_written=None,
                metrics={},
                source_assets=[],
            )
            self.record.update(processing_parameters)
            if self.role == "target":
                args["sources"] = tuple(args["sources"])
                self.record["source_assets"] = sorted(
                    [{"table_id": source["table_id"], "asset_type": source.get("asset_type", "TABLE")} for source in args["sources"]],
                    key=lambda ref: ref["table_id"])
            if plan.execution_mode == "governed":
                from fabricops_kit.activated_pipeline.shared import verify_governed_plan
                verify_governed_plan(plan, spark_session=args.get("spark_session"))
                activated = {(participant_id(item), item["pipeline_role"]): item for item in json.loads(plan.activated_operations_json)}
                selected = activated.get((table_id, self.role))
                enforced = ("read_parameters", "repartition_by", "write_parameters", "read_mode", "write_mode", "query_sha256", "incremental_target_table_id", "source_assets")
                if not plan.promotion_id or selected is None or any(self.record.get(name) != selected.get(name) for name in enforced):
                    raise ValueError("Governed table or execution mode differs from activated authority.")
            elif plan.execution_mode == "ungoverned" and self.role == "target":
                from fabricops_kit.activated_pipeline.shared import guard_ungoverned_write
                guard_ungoverned_write(plan, table_id, actual_binding, spark_session=args.get("spark_session"))
            persist_pipeline_run(plan, spark_session=args.get("spark_session"))
            self.profiling_token = _PIPELINE_OPERATION.set(plan)
            return self
        except BaseException as exc:
            try:
                if not plan.evidence.get("sealed") and not plan.evidence.get("persistence_failed"):
                    plan.evidence["failures"].append({"code": "operation_start_failed", "exception_type": type(exc).__name__})
                    if self.record is not None:
                        self.record["status"] = "failed"
                        self.record["completed_at"] = datetime.now(UTC).isoformat()
                    persist_pipeline_run(plan, spark_session=args.get("spark_session"), status="failed")
            finally:
                plan.lock.release()
                session = plan.evidence.get("session")
                if session is not None:
                    try:
                        session.close(failed=True)
                    except Exception as cleanup_error:
                        exc.add_note(f"Pipeline session cleanup also failed ({type(cleanup_error).__name__}).")
            raise

    def capture_metrics(self, metrics):
        """Retain already-measured operation facts without evaluating data."""
        self.record["metrics"] = {
            str(name): (int(value) if isinstance(value, int) and not isinstance(value, bool) else value)
            for name, value in dict(metrics or {}).items()
        }
        if self.role == "source" and self.record["metrics"].get("rows_read") is not None:
            self.record["rows_read"] = int(self.record["metrics"]["rows_read"])
        if self.role == "target" and self.record["metrics"].get("rows_committed") is not None:
            self.record["rows_written"] = int(self.record["metrics"]["rows_committed"])

    def complete(self, stages, *, rows_read=None, rows_written=None, metrics=None):
        """Capture outcomes and persist file Catalogue/profiles before returning."""
        if metrics is not None:
            self.capture_metrics(metrics)
        if rows_read is not None:
            self.record["rows_read"] = int(rows_read)
        if rows_written is not None:
            self.record["rows_written"] = int(rows_written)
        self.record["completed_at"] = datetime.now(UTC).isoformat()
        self.record["stages"] = [{key: stage[key] for key in ("stage", "status", "evaluation_status") if key in stage}
                                 for stage in stages]
        self.record["status"] = "failed" if any(
            stage.get("status") in {"blocked", "failed"} or stage.get("evaluation_status") == "not_fully_evaluated"
            for stage in stages) else "succeeded"
        if (self.record["status"] == "succeeded" and self.plan.permits_persistence
                and self.physical_identity.get("asset_type") == "FILE"
                and (self.role == "source" or self.record.get("publication_status") == "published")):
            context = {**self.plan.runtime_context, "execution_plan": self.plan,
                       "_spark_session": self.arguments.get("spark_session")}
            try:
                operation = "read" if self.role == "source" else "write"
                profile = self.plan.evidence.get("pending_file_profiles", {}).get(
                    (self.physical_identity["table_id"], operation)
                )
                columns = (self.observed_columns if self.role == "source" else
                    [{"column_name": field.name, "data_type": field.dataType.simpleString()}
                     for field in getattr(getattr(self.arguments.get("dataframe"), "schema", None), "fields", [])])
                persist_file_catalogue(self.physical_identity, context=context, profile_summary=profile, columns=columns,
                    write_mode=self.record.get("write_mode") if self.role == "target" else None)
                _persist_file_profile(self.physical_identity, operation=operation, context=context)
            except Exception as exc:
                error = RuntimeError("File Catalogue persistence failed after successful file IO.")
                if self.role == "target":
                    error.published = self.record.get("publication_status") == "published"
                    error.write_metrics = dict(self.record.get("metrics") or {})
                    error.failed_stage = "File metadata"
                    error.resolved_path = self.record.get("output_path")
                raise error from exc

    @ExecutionTiming.activity("Operation metadata and refresh")
    def __exit__(self, exc_type, exc, traceback):
        """Persist the outcome and release the plan even when storage fails."""
        plan = self.plan
        active_error = exc
        try:
            if exc is not None:
                self.record["status"] = "failed"
                self.record["completed_at"] = datetime.now(UTC).isoformat()
                if self.role == "target" and getattr(exc, "published", False):
                    write_metrics = getattr(exc, "write_metrics", {}) or {}
                    self.capture_metrics(write_metrics)
                    self.record["publication_status"] = "published"
                    if self.arguments.get("relative_path") is not None:
                        self.record["output_path"] = getattr(exc, "resolved_path", None) or self.record.get("output_path")
                plan.evidence["failures"].append({"code": "operation_failed", "exception_type": exc_type.__name__})
            self.record["completed_at"] = datetime.now(UTC).isoformat()
            timing = ExecutionTiming.current()
            if timing is not None and hasattr(self, "timing_started"):
                self.record["timing"] = timing.root.persisted_operation(self.timing_started)
            try:
                persist_pipeline_run(plan, spark_session=self.arguments.get("spark_session"))
            except RuntimeError as persistence_error:
                active_error = persistence_error
                for name in ("published", "table_id", "write_metrics", "failed_stage", "persistence_status",
                           "recovery_paths", "resolved_path", "publication_status", "output_layout", "overflow_occurred", "overflow_reason"):
                    if exc is not None and hasattr(exc, name):
                        setattr(persistence_error, name, getattr(exc, name))
                if self.role == "target" and any(stage.get("stage") == "Write" and stage.get("status") == "passed"
                                                  for stage in self.record["stages"]):
                    persistence_error.published = True
                    persistence_error.failed_stage = "Run evidence"
                raise
        finally:
            _PIPELINE_OPERATION.reset(self.profiling_token)
            plan.lock.release()
            session = plan.evidence.get("session")
            if session is not None:
                if active_error is not None:
                    try:
                        session.close(failed=True)
                    except Exception as cleanup_error:
                        active_error.add_note(f"Pipeline session cleanup also failed ({type(cleanup_error).__name__}).")
                else:
                    session.refresh()
        return False


def finalize_pipeline_run(plan, *, spark_session=None, failed=False):
    """Seal a run after every declared operation; never race an in-flight operation."""
    if not isinstance(plan, PipelineExecutionPlan):
        raise ValueError("An explicit PipelineExecutionPlan is required.")
    with plan.lock:
        if plan.evidence.get("persistence_failed"):
            raise RuntimeError("Evidence persistence failed; create a new plan.")
        if plan.evidence.get("sealed"):
            sync_pipeline_catalogue(plan, spark_session=spark_session)
            sync_pipeline_lineage(plan, spark_session=spark_session)
            plan.evidence.setdefault("_timing_finalized", time.perf_counter())
            return plan.evidence["final_result"]
        if failed:
            plan.evidence["failures"].append({"code": "project_execution_failed"})
        if plan.evidence.get("boundary_completed") and not failed and not plan.evidence["failures"]:
            try:
                evaluate_pipeline_source_drift(plan, spark_session=spark_session)
            except RuntimeError:
                plan.evidence["failures"].append({"code": "source_drift_blocked"})
        operations = plan.evidence["operations"]
        blocked = failed or bool(plan.evidence["failures"]) or any(
            row.get("can_continue") is False for row in plan.results) or any(
            operation["status"] == "failed" for operation in operations.values())
        expected = {f"{role}:{identity.get('logical_id') or identity['store'] + '/' + identity['table_name']}"
                    for identity in json.loads(plan.participants_json).values() for role in identity["roles"]}
        complete = bool(expected) and set(operations) == expected and all(operation["status"] == "succeeded" for operation in operations.values())
        complete = complete and bool(plan.evidence.get("boundary_completed"))
        status = "failed" if blocked else "succeeded" if complete else "incomplete"
        if status == "succeeded" and plan.execution_mode == "dry_run":
            status = "dry_run_completed"
        elif status == "succeeded" and plan.execution_mode == "ungoverned":
            status = "ungoverned_completed"
        completed_at = datetime.now(UTC)
        plan.evidence.setdefault("_timing_completed", time.perf_counter())
        row = persist_pipeline_run(plan, spark_session=spark_session, status=status, completed_at=completed_at)
        plan.evidence["final_result"] = row
        if status in {"succeeded", "ungoverned_completed", "dry_run_completed"} and plan.evidence.get("source_drift_policy", {}).get("source_drift_enabled"):
            if not plan.permits_persistence:
                plan.evidence["source_snapshot_acceptance"] = {"status": "diagnostic_only"}
            else:
                try:
                    accept_pipeline_source_snapshots(plan, spark_session=spark_session)
                except Exception as exc:
                    unknown = bool(getattr(exc, "outcome_unknown", False))
                    reason = ("Baseline acceptance outcome is unknown; inspect shared heads and immutable acceptance records before retrying. Do not assume rollback."
                        if unknown else "Baseline acceptance was not confirmed; inspect snapshot integrity and concurrent acceptance before a new execution from Read.")
                    plan.evidence["source_snapshot_acceptance"] = {"status": "acceptance_unknown" if unknown else "acceptance_failed",
                        "error_type": type(exc).__name__, "reason": reason}
                    try:
                        _record_source_drift_result({"status": "warning", "can_continue": True, "action": "Warn", "severity": "warning",
                            "pipeline_id": plan.pipeline_id, "reason": reason},
                            context={**plan.runtime_context, "execution_plan": plan, "_spark_session": spark_session}, rule_type="baseline_acceptance")
                    except Exception:
                        plan.evidence["source_snapshot_acceptance"]["diagnostics_persisted"] = False
        plan.evidence.update(sealed=True, final_result=row)
        sync_pipeline_catalogue(plan, spark_session=spark_session)
        sync_pipeline_lineage(plan, spark_session=spark_session)
        if plan.execution_mode == "dry_run" and status == "dry_run_completed" and plan.evidence.get("notebook_snapshot") is not None:
            from fabricops_kit.activated_pipeline.shared import persist_engineering_dry_run
            try:
                plan.evidence["dry_run_evidence_uri"] = persist_engineering_dry_run(plan, spark_session=spark_session)
            except Exception:
                plan.evidence["submission_persistence_failed"] = True
                raise
        plan.evidence.setdefault("_timing_finalized", time.perf_counter())
        return row


def _pipeline_execution_owner():
    from threading import get_ident
    from asyncio import current_task
    try:
        task = current_task()
    except RuntimeError:
        task = None
    return get_ident(), task


# Each Python context owns an execution instance; names are never used as keys.
_ACTIVE_PIPELINE = ContextVar("fabricops_pipeline_execution", default=None)


class PipelineSession:
    """Own one notebook execution, contract choices and pipeline source association."""

    def __init__(self, plan, spark, *, inspector=None):
        """Bind immutable authority separately from the execution's mutable journal."""
        self.plan, self.spark, self.inspector = plan, spark, inspector
        self.sources = []
        self.choices = {}
        self.selected_contracts = {}
        self.contract_rows = []
        self.controls = []
        self.reviews = {}
        self.report = None
        self.shell = None
        self.closed = False
        self.owner = _pipeline_execution_owner()
        plan.evidence["session"] = self

    @property
    def pipeline_id(self):
        """Return the permanent registered UUID independently of this run ID."""
        return self.plan.pipeline_id

    def owns_current_execution(self):
        """Reject inherited bindings in concurrent tasks or threads."""
        current = _pipeline_execution_owner()
        if current == self.owner:
            return True
        if (self.shell is not None and current[0] == self.owner[0]
                and self.owner[1] is not None and self.owner[1].done()):
            self.owner = current
            return True
        return False

    def validate_current_context(self):
        """Reject changed notebook setup before operating or completing an open run."""
        try:
            runtime = get_default_fabric_context(require_notebook_setup=True)
            if runtime.get("_notebook_setup") is not self.plan.runtime_context.get("_notebook_setup"):
                raise RuntimeError("Notebook configuration changed. Call setup_pipeline() again after setup_notebook().")
        except RuntimeError:
            self.close()
            raise

    def select_contract(self, table_id, contract_id=None, contract_version=None, *, no_contract=False):
        """Pin explicit contract choices before data operations start."""
        if self.closed or self.plan.evidence["operations"] or self.plan.execution_mode not in {"dry_run"}:
            raise RuntimeError("Contract choices are locked; they are available only before a Dry Run starts.")
        if no_contract:
            if contract_id is not None or contract_version is not None:
                raise ValueError("No Contract cannot include a contract identity.")
            self.selected_contracts.pop(table_id, None)
            self.choices[table_id] = {"no_contract": True}
        else:
            matches = [row for row in self.contract_rows if participant_id(row) == table_id
                       and row["contract_id"] == contract_id and row["contract_version"] == contract_version]
            if not matches and self.shell is None:
                matches = [resolve_data_contract_version(self.plan.runtime_context["config"], self.plan.workspace_id,
                    table_id, contract_id, contract_version, spark_session=self.spark, context=self.plan.runtime_context,
                    allow_draft=True)]
            if len(matches) != 1:
                raise ValueError("Select an available exact saved Data Contract version.")
            self.selected_contracts[table_id] = dict(matches[0])
            self.choices[table_id] = {"contract_id": contract_id, "contract_version": contract_version}
        self.refresh()

    def operation_plan(self, role, arguments):
        """Discover dynamic participants; Governed stays activation-bound."""
        from dataclasses import replace
        if self.closed:
            raise RuntimeError("Pipeline execution is closed; run Setup Pipeline again.")
        with self.plan.lock:
            if role == "source" and self.plan.evidence.get("source_drift_reads_closed"):
                raise RuntimeError("Source Drift requires all Reads before any Write. Start a new pipeline and read every source first.")
            if self.plan.execution_mode in {"dry_run", "ungoverned"}:
                identities = json.loads(self.plan.participants_json)
                identity = (resolve_file_participant(**{key: arguments.get(key) for key in
                    ("store", "relative_path", "file_format", "read_options")}, context=self.plan.runtime_context)
                    if role == "source" and arguments.get("relative_path") is not None else
                    resolve_file_write_participant(**{key: arguments.get(key) for key in ("store", "relative_path", "file_format")}, context=self.plan.runtime_context)
                    if role == "target" and arguments.get("relative_path") is not None else
                    resolve_physical_table_identity(self.plan.runtime_context["config"], self.plan.workspace_id,
                        **{key: arguments[key] for key in ("store", "schema", "table_name")}))
                requested = [(role, identity)]
                if role == "source" and arguments.get("target_store") is not None:
                    requested.append(("target", resolve_physical_table_identity(
                        self.plan.runtime_context["config"], self.plan.workspace_id,
                        store=arguments["target_store"], schema=arguments.get("target_schema"),
                        table_name=arguments["target_table_name"])))
                selections = json.loads(self.plan.selections_json)
                contracts = json.loads(self.plan.contracts_json)
                for participant_role, identity in requested:
                    table_id = participant_id(identity)
                    if (self.plan.execution_mode == "ungoverned" and participant_role == "target"
                            and table_id in self.plan.runtime_context.get("_governed_table_ids", ())):
                        raise ValueError(f"Ungoverned cannot write governed table {table_id!r}; use Governed mode with its activated Data Contract.")
                    roles = list(identities.get(table_id, {}).get("roles", []))
                    if participant_role not in roles:
                        logical = identity.get("logical_id") or f"{identity['store']}/{identity['table_name']}"
                        identities[table_id] = {**identity, "logical_id": logical, "roles": [*roles, participant_role]}
                        choice = (self.choices.get(table_id, {"no_contract": True})
                                  if self.plan.execution_mode == "dry_run" else {"no_contract": True})
                        if participant_role == "target" and identity.get("asset_type") == "FILE" and choice != {"no_contract": True}:
                            raise ValueError("File targets do not support Data Contracts; select No Contract.")
                        selections[table_id] = choice
                        if choice == {"no_contract": True}:
                            contracts[table_id] = None
                        else:
                            selected = resolve_data_contract_version(self.plan.runtime_context["config"], self.plan.workspace_id,
                                table_id, choice["contract_id"], choice["contract_version"],
                                spark_session=self.spark, context=self.plan.runtime_context, allow_draft=True)
                            reviewed = self.selected_contracts.get(table_id, {})
                            reviewed_payload = reviewed.get("contract_payload_json")
                            if reviewed.get("status") == "draft" and "contract_payload" not in reviewed:
                                reviewed_payload = dry_run_contract_snapshot(reviewed)["contract_payload_json"]
                            if reviewed_payload is not None and reviewed_payload != selected["contract_payload_json"]:
                                raise RuntimeError("Data Contract changed since selection; start a new execution.")
                            from fabricops_kit.data_contract.shared import validate_contract_definitions
                            validate_contract_definitions(selected["contract_payload"])
                            contract_guardrail_rows(selected, workspace_id=self.plan.workspace_id, table_id=table_id)
                            contracts[table_id] = selected
                        self.plan.evidence["operations"][f"{participant_role}:{logical}"] = {
                            "status": "not_started", "stages": []}
                context = {**self.plan.runtime_context, "_pipeline_bindings": pipeline_physical_bindings(
                    identities, config=self.plan.runtime_context["config"], workspace_id=self.plan.workspace_id)}
                from types import MappingProxyType
                self.plan = replace(self.plan, participants_json=canonical_pipeline_json(identities),
                    selections_json=canonical_pipeline_json(selections), contracts_json=canonical_pipeline_json(contracts),
                    runtime_context=MappingProxyType(context))
            return self.plan

    def register_source(self, result):
        """Associate Read participation and register its trusted column-lineage boundary."""
        with self.plan.lock:
            if result.get("execution_plan_id") != self.plan.plan_id:
                raise ValueError("Read belongs to another execution.")
            self.sources.append(result)
            register_read_lineage(self.plan, result)
        self.refresh()
        return result

    def refresh(self):
        """Refresh a compact report using status text as well as mode color."""
        if self.report is None:
            return
        try:
            import html
            mode = PIPELINE_MODE_NAMES[self.plan.execution_mode]
            color = {"Dry Run": "#986f0b", "Ungoverned": "#0078d4", "Governed": "#107c10"}[mode]
            result = self.plan.evidence.get("final_result", {})
            status = result.get("status") or ("failed" if self.plan.evidence["failures"] else "incomplete")
            operations = "".join(f"<li>{html.escape(key)}: {html.escape(item['status'])}</li>"
                                 for key, item in self.plan.evidence["operations"].items())
            checks = "".join(f"<li>{html.escape(str(row.get('guardrail_type', 'Guardrail')))}: "
                             f"{html.escape(str(row.get('status', 'unknown')))}</li>" for row in self.plan.results)
            failures = "".join(f"<li>{html.escape(str(row.get('code', 'execution_failed')))}</li>"
                               for row in self.plan.evidence["failures"])
            self.report.value = (f'<div style="font:13px Segoe UI, sans-serif;color:#243449;border-left:4px solid {color};padding:10px 14px">'
                f'<b>{html.escape(self.plan.pipeline_id)}</b> · {mode} · {html.escape(status)}'
                '<p>Source associations describe pipeline participation.</p>'
                f'<ul>{operations}</ul><details><summary>Guardrail results and diagnostics</summary><ul>{checks}{failures}</ul></details></div>')
            for table_id, (detail, row) in self.reviews.items():
                detail.value = self.inspector(row, ("source", "target"), self.plan.results)
            for control in self.controls:
                control.disabled = self.closed or bool(self.plan.evidence["operations"])
        except Exception as exc:
            ExecutionTiming.emit(f"Pipeline report unavailable ({type(exc).__name__}); Run ID: {self.plan.plan_id}. Execution outcome is unchanged.")

    def cell_completed(self, result):
        """Use IPython's supported error signal, never its per-cell success as run success."""
        if not self.owns_current_execution():
            return
        error = getattr(result, "error_before_exec", None) or getattr(result, "error_in_exec", None)
        if error is not None:
            try:
                self.close(failed=True)
            except Exception as finalization_error:
                error.add_note(f"Pipeline failure finalization also failed ({type(finalization_error).__name__}).")
                recovery = ("Retry finalize_pipeline(pipeline, failed=True) with the retained session."
                    if self.plan.evidence.get("sealed") else
                    "Run finalization was not confirmed; inspect METADATA_PIPELINE_RUN before recovery.")
                ExecutionTiming.emit(
                    f"Pipeline failure finalization failed ({type(finalization_error).__name__}); "
                    f"Run ID: {self.plan.plan_id}. {recovery} Do not repeat completed Writes."
                )
        else:
            self.refresh()

    def close(self, *, failed=False):
        """Seal failure or an incomplete boundary and discard source references."""
        if self.closed:
            return
        primary_error = None
        try:
            finalize_pipeline_run(self.plan, spark_session=self.spark, failed=failed)
        except BaseException as exc:
            primary_error = exc
            raise
        finally:
            import atexit
            atexit.unregister(self.close)
            self.closed = True
            if _ACTIVE_PIPELINE.get() is self:
                _ACTIVE_PIPELINE.set(None)
            cleanup_errors = []
            for frame in self.plan.evidence.pop("source_observation_caches", []):
                try:
                    frame.unpersist()
                except Exception as exc:
                    cleanup_errors.append(exc)
            self.plan.evidence.pop("pending_file_profiles", None)
            if failed or not self.plan.evidence.get("boundary_completed") or self.plan.evidence.get("final_result", {}).get("status") not in {"succeeded", "ungoverned_completed", "dry_run_completed"}:
                self.plan.evidence.pop("profile_observations", None)
            self.sources.clear()
            self.plan.lineage.clear()
            for cache in (_CURRENT_FRESHNESS_EVIDENCE,
                          _PENDING_SOURCE_OBSERVATIONS,
                          _INCREMENTAL_SOURCE_SCOPES, _ACTIVE_PUBLICATION_SOURCES):
                for key in list(cache):
                    if key[:2] == (self.plan.workspace_id, self.plan.plan_id):
                        cache.pop(key, None)
            if self.shell is not None:
                try:
                    self.shell.events.unregister("post_run_cell", self.cell_completed)
                except Exception as exc:
                    cleanup_errors.append(exc)
            try:
                self.refresh()
            except Exception as exc:
                cleanup_errors.append(exc)
            for exc in cleanup_errors:
                if primary_error is not None:
                    primary_error.add_note(f"Pipeline cleanup also failed ({type(exc).__name__}).")
                ExecutionTiming.emit(f"Pipeline cleanup warning ({type(exc).__name__}); Run ID: {self.plan.plan_id}.")


def close_current_pipeline_session():
    """Close only the pipeline owned by this execution before replacing setup."""
    previous = _ACTIVE_PIPELINE.get()
    if previous is not None and previous.owns_current_execution():
        previous.close()


def current_pipeline_session():
    """Return only the execution bound to this Python context."""
    session = _ACTIVE_PIPELINE.get()
    if session is None or session.closed:
        raise RuntimeError("Run setup_pipeline(pipeline_mode=...) before Read or Write.")
    if not session.owns_current_execution():
        raise RuntimeError("This execution belongs to another task or thread; run setup_pipeline in this context.")
    session.validate_current_context()
    return session


def validate_pipeline_id(pipeline_id):
    """Return a canonical Fabric GUID used as an internal logical Pipeline ID."""
    from uuid import UUID
    try:
        identity = UUID(pipeline_id) if isinstance(pipeline_id, str) else None
    except ValueError:
        identity = None
    if identity is None or str(identity) != pipeline_id.lower():
        raise ValueError("Pipeline identity must be a canonical Fabric Notebook ID GUID.")
    return str(identity)


def start_pipeline_session(pipeline_mode, *, inspector=None):
    """Resolve runtime services and install conservative notebook lifecycle reporting."""
    import atexit
    from contextlib import nullcontext
    try:
        from IPython import get_ipython
    except ModuleNotFoundError as exc:
        if exc.name != "IPython":
            raise
        shell = None
    else:
        shell = get_ipython()
    startup = None
    if shell is not None:
        from fabricops_kit.widgets.shared import WidgetStartup
        startup = WidgetStartup("Pipeline execution", tone="engineering", reserved_height="360px")
    from types import MappingProxyType
    from fabricops_kit.config.shared import resolve_runtime_context
    close_current_pipeline_session()
    with startup.phase("initialization", "Reusing notebook configuration…") if startup else nullcontext():
        runtime = get_default_fabric_context(require_notebook_setup=True)
        config, active_workspace_id = runtime["config"], runtime["scope_workspace_id"]
        runtime = {**runtime, **{key: value for key, value in resolve_runtime_context(context=runtime).items() if value is not None},
                   "config": config, "scope_workspace_id": active_workspace_id}
    with startup.phase("spark_loading", "Resolving the Spark session…") if startup else nullcontext():
        spark = get_spark_session()
    with startup.phase("metadata_loading", "Resolving the execution plan…") if startup else nullcontext():
        notebook_id = runtime.get("notebook_id")
        identity_row = None
        if notebook_id:
            from fabricops_kit.activated_pipeline.shared import resolve_pipeline_identity
            pipeline_id, identity_row = resolve_pipeline_identity(context=runtime, spark_session=spark)
        elif pipeline_mode == "Dry Run":
            # Headless diagnostics may run without Fabric identity, but cannot be promoted.
            pipeline_id = str(uuid4())
        else:
            raise RuntimeError("Persistent pipeline execution requires Fabric currentNotebookId; no manual Pipeline ID is accepted.")
        if identity_row is not None and identity_row["role"] == "governed" and pipeline_mode != "Governed":
            raise RuntimeError("This notebook is a promoted implementation. Run it in Governed mode; do not execute a promoted snapshot as Ungoverned.")
        print(f"FabricOps Pipeline\nPipeline ID: {pipeline_id}\nNotebook ID: {notebook_id or 'Unavailable'}\nMode: {pipeline_mode}")
        if pipeline_mode == "Governed":
            from fabricops_kit.activated_pipeline.shared import build_governed_pipeline_plan
            plan = build_governed_pipeline_plan(pipeline_id=pipeline_id, context=runtime, spark_session=spark)
        else:
            execution_mode = "dry_run" if pipeline_mode == "Dry Run" else "ungoverned"
            plan = PipelineExecutionPlan(execution_mode, active_workspace_id, str(notebook_id or ""), str(uuid4()),
                "{}", "{}", "{}", MappingProxyType({**runtime, "_pipeline_spark": spark, "_pipeline_bindings": {}}),
                pipeline_id=pipeline_id)
            plan.evidence["dynamic_participants"] = True
            if pipeline_mode == "Dry Run" and notebook_id:
                try:
                    from fabricops_kit.activated_pipeline.shared import FabricNotebookClient
                    plan.evidence["notebook_snapshot"] = FabricNotebookClient().definition(active_workspace_id, notebook_id)
                except Exception:
                    plan.evidence["notebook_snapshot_unavailable"] = True
    session = PipelineSession(plan, spark, inspector=inspector)
    try:
        if shell is not None:
            with startup.phase("form_loading", "Loading optional saved Data Contracts…" if pipeline_mode == "Dry Run" else "Preparing pipeline controls…"):
                from fabricops_kit.widgets.shared import require_ipywidgets, form_page
                widgets = require_ipywidgets()
                session.report = widgets.HTML()
                children = [session.report]
                if pipeline_mode == "Dry Run":
                    rows = read_lakehouse_table("METADATA_DATA_CONTRACT", store="Metadata",
                        schema=metadata_table_physical_schema(config, "METADATA_DATA_CONTRACT"),
                        context={**(runtime or {}), "_spark_session": spark}).collect()
                    session.contract_rows = [row for item in rows if (row := _row_to_dict(item)).get("status") in {"draft", "frozen"}]
                    for table_id in sorted({participant_id(row) for row in session.contract_rows}):
                        versions = [row for row in session.contract_rows if participant_id(row) == table_id]
                        options = [("No Contract", "")] + [(f"{row.get('contract_name') or row['contract_id']} · v{row['contract_version']} · {row['status'].title()}",
                            f"{row['contract_id']}\n{row['contract_version']}") for row in versions]
                        payload = _contract_payload(versions[0])
                        label = payload.get("source", {}).get("relative_path") or payload.get("table", {}).get("table_name") or versions[0].get("contract_name") or "Dataset"
                        import html
                        dataset_label = widgets.HTML("<b>" + html.escape(str(label)) + "</b>")
                        control = widgets.Dropdown(options=options, description="Contract", layout=widgets.Layout(width="100%"))
                        detail = widgets.HTML("<p>No Contract selected.</p>")
                        def change(event, table_id=table_id, detail=detail, versions=versions):
                            value = event["new"]
                            if not value:
                                session.select_contract(table_id, no_contract=True)
                                session.reviews.pop(table_id, None)
                                detail.value = "<p>No Contract selected.</p>"
                            else:
                                contract_id, version = value.split("\n")
                                session.select_contract(table_id, contract_id, int(version))
                                row = next(row for row in versions if row["contract_id"] == contract_id and row["contract_version"] == int(version))
                                session.reviews[table_id] = (detail, row)
                                detail.value = inspector(row, ("source", "target"), session.plan.results) if inspector else ""
                        control.observe(change, names="value")
                        session.controls.append(control)
                        children.extend([dataset_label, control, detail])
                root = form_page(widgets, title="Pipeline execution", description="", children=children)
                session.refresh()
                startup.display(root)
            session.shell = shell
            shell.events.register("post_run_cell", session.cell_completed)
        _ACTIVE_PIPELINE.set(session)
        atexit.register(session.close)
        session.refresh()
        if startup:
            session.startup_timings = startup.timings
        return session
    except BaseException:
        session.close(failed=True)
        raise


def build_pipeline_audit_fields(*, config=None, active_workspace_id=None, runtime_context=None):
    """Allow absent notebook audit fields only for nonpersisting Dry Run diagnostics."""
    return build_runtime_audit_fields(config=config, active_workspace_id=active_workspace_id, runtime_context=runtime_context,
        require_notebook_identity=persistence_permitted(runtime_context))


PROFILING_ACTIVITIES = ("standard", "grain", "frequency")


def validate_pipeline_profiling(configuration=None):
    """Validate Engineering-owned profiling settings without bool-as-int coercion."""
    result = {"profiling_mode": "full", "profiling_interval_days": 1, "profiling_max_rows": None, "preview_rows": 1000,
              "grain_discovery_enabled": False, "frequency_enabled": False, "data_sample_enabled": False,
              "sensitivity_assessment_enabled": False}
    if configuration is not None:
        if not isinstance(configuration, dict) or set(configuration) - set(result):
            raise ValueError("Invalid pipeline profiling configuration.")
        result.update(configuration)
    if type(result["preview_rows"]) is not int or result["preview_rows"] < 0:
        raise ValueError("preview_rows must be a non-negative integer.")
    if result["profiling_mode"] not in ("essential", "full", None):
        raise ValueError("profiling_mode must be 'essential', 'full' or None.")
    for name in ("grain_discovery_enabled", "frequency_enabled", "data_sample_enabled", "sensitivity_assessment_enabled"):
        if not isinstance(result[name], bool):
            raise ValueError(f"{name} must be a boolean.")
        if result[name] and result["profiling_mode"] != "full":
            raise ValueError(f"{name}=True requires profiling_mode='full'.")
    for name in ("profiling_interval_days", "profiling_max_rows"):
        value = result[name]
        if name == "profiling_max_rows" and value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"{name} must be a positive integer" + (" or None." if name == "profiling_max_rows" else "."))
    return result


def pipeline_profiling_policy(*, context):
    """Read only the active pipeline session's independent activity configuration."""
    configuration = validate_pipeline_profiling(context["execution_plan"].evidence.get("profiling_configuration"))
    return {
        "standard": {"enabled": configuration["profiling_mode"] == "full", "frequency": "interval",
                     "trigger": "read_or_write", "days": configuration["profiling_interval_days"]},
        "grain": {"enabled": configuration["grain_discovery_enabled"], "frequency": "first", "trigger": "read_or_write"},
        "frequency": {"enabled": configuration["frequency_enabled"], "frequency": "first", "trigger": "read_or_write"},
    }


def profiling_due(settings, history, operation, now):
    """Use successful completion, never an attempt, to determine eligibility."""
    if operation not in {"read", "write"}:
        raise ValueError("Profiling operation must be read or write.")
    if not settings.get("enabled", True) or settings["trigger"] not in {operation, "read_or_write"}:
        return False
    last = history.get("last_success")
    if not last or settings["frequency"] == "every":
        return True
    if settings["frequency"] == "first":
        return False
    return (now - datetime.fromisoformat(last)).total_seconds() >= settings["days"] * 86400


def profiling_context_key(table_id, *, context, spark_session=None):
    """Separate physical table bindings and workspaces while retaining global Table ID."""
    config, active_workspace_id, runtime = resolve_fabric_context(context=context)
    identities = context.get("_pipeline_identities") or {}
    identity = identities.get(table_id) or resolve_catalogue_table_identity(
        config, active_workspace_id, table_id, context=runtime, spark_session=spark_session)
    physical = pipeline_physical_bindings({table_id: identity}, config=config, workspace_id=active_workspace_id)[table_id]
    descriptor = {"table_id": table_id, "workspace_id": active_workspace_id, "physical": physical}
    # Preserve released context hashes so the rename does not reset accepted history.
    hash_physical = {"workspace_id": physical["asset_workspace_id"],
                     **{key: value for key, value in physical.items() if key != "asset_workspace_id"}}
    key = _metadata_hash({**descriptor, "physical": hash_physical})
    descriptor.update(asset_type=identity.get("asset_type", "TABLE"),
                      asset_workspace_id=physical["asset_workspace_id"])
    return key, descriptor


@ExecutionTiming.activity("Profiling history", action='Checking profiling history')
def profiling_completion_history(table_id, *, context, spark_session=None, activity=None):
    """Aggregate confirmed physical-context completions in Spark before collecting."""
    from pyspark.sql import functions as F

    config, active_workspace_id, _runtime = resolve_fabric_context(context=context)
    key, _descriptor = profiling_context_key(table_id, context=context, spark_session=spark_session)
    requested_activities = None if activity is None else (activity,) if isinstance(activity, str) else tuple(activity)
    timing = ExecutionTiming.current()
    def frame(table):
        if timing is not None:
            timing.counts["metadata_table_read_invocations"] = timing.counts.get("metadata_table_read_invocations", 0) + 1
        return read_lakehouse_table(table, store="Metadata",
            schema=metadata_table_physical_schema(config, table),
            context={**(context or {}), "_spark_session": spark_session, "_fabricops_suppress_io_log": True})
    events = (decode_metadata_dataframe("METADATA_PIPELINE_RUN", frame("METADATA_PIPELINE_RUN").filter(
        F.col("workspace_id") == active_workspace_id))
        .filter(F.col("execution_mode").isin("ungoverned", "governed", "live"))
        .select(F.explode("profiling").alias("event"))
        .select("event.*")
        .filter((F.col("context_key") == key) & (F.col("status") == "passed")
                & F.col("results_persisted") & F.col("completed_at").isNotNull()))
    settings = validate_pipeline_profiling(context["execution_plan"].evidence.get("profiling_configuration"))
    requested_limit = settings["profiling_max_rows"]
    # Released Standard completions predate Essential and contain exact counts.
    if settings["profiling_mode"] == "full":
        events = events.filter(F.col("profiling_mode").isNull() | (F.col("profiling_mode") == "full"))
    # Historical scheduler completions predate bounded profiling and covered full
    # physical tables. Supplied DataFrames never establish physical coverage.
    sufficient_scope = F.col("profile_scope").isNull() | (F.col("profile_scope") == "full_table")
    if requested_limit is not None:
        sufficient_scope = sufficient_scope | ((F.col("profile_scope") == "bounded_selection")
            & (F.col("profiling_max_rows") >= requested_limit))
    events = events.filter(sufficient_scope)
    if requested_activities is not None:
        events = events.filter(F.col("activity").isin(*requested_activities))
    marker = (F.col("activity") == "grain") | ((F.col("activity") == "frequency") & F.col("empty_result"))
    references = None
    for kind, table in (("standard", "METADATA_DATA_PROFILED"), ("frequency", "METADATA_DATA_PROFILED_FREQUENCY")):
        if requested_activities is not None and kind not in requested_activities:
            continue
        snapshots = (frame(table).filter(F.col("table_id") == table_id)
            .select(F.col("profile_snapshot_id").alias("_retained_snapshot_id"))
            .withColumn("_retained_activity", F.lit(kind)))
        references = snapshots if references is None else references.unionByName(snapshots)
    if requested_activities == ("standard",):
        # Only existence matters. Repeated column rows need no distinct shuffle.
        completed = events.join(references, events.profile_snapshot_id == references._retained_snapshot_id, "left_semi")
        matched = F.lit(True)
    elif references is not None:
        references = references.dropDuplicates()
        # Keep one Run-event branch, rather than repeating its JSON decode and
        # filters in a marker branch and a branch per snapshot table.
        completed = events.join(references,
            (events.profile_snapshot_id == references._retained_snapshot_id)
            & (events.activity == references._retained_activity), "left")
        matched = F.col("_retained_snapshot_id").isNotNull()
        completed = completed.filter(marker | matched)
    else:
        completed, matched = events.filter(marker), F.lit(False)
    completed = completed.select("activity", "completed_at", "profile_scope", "profiling_max_rows",
        F.when(matched, F.col("profile_snapshot_id")).otherwise(F.lit(None).cast("string")).alias("profile_snapshot_id"),
        F.when(matched, F.col("delta_version")).otherwise(F.lit(None).cast("long")).alias("delta_version"))
    latest = completed.groupBy("activity").agg(
        F.max(F.struct("completed_at", "profile_snapshot_id", "profile_scope", "profiling_max_rows", "delta_version")).alias("latest")
    )
    if timing is not None:
        timing.counts["spark_collect_actions"] = 1
    return {row["activity"]: {"last_success": row["latest"]["completed_at"],
                              "profile_snapshot_id": row["latest"]["profile_snapshot_id"],
                              "profile_scope": row["latest"]["profile_scope"],
                              "profiling_max_rows": row["latest"]["profiling_max_rows"],
                              **({"delta_version": row["latest"]["delta_version"]} if row["latest"]["delta_version"] is not None else {})}
            for row in latest.collect()}


@ExecutionTiming.activity("Profiling schedule metadata", action='Recording run and table details')
def record_profiling_outcome(outcome, *, context, spark_session=None):
    """Persist activity status without changing logical pipeline completion status."""
    plan = context["execution_plan"]
    journal = plan.evidence.setdefault("profiling", [])
    event = dict(outcome)
    journal.append(event)
    if event.get("status") == "skipped" and _PIPELINE_OPERATION.get() is plan:
        # No work started: the operation's mandatory exit snapshot records this
        # decision before returning, including when a later stage raises.
        timing = ExecutionTiming.current()
        if timing is not None:
            timing.counts["decisions_coalesced_with_operation"] = 1
        return
    try:
        persist_pipeline_run(plan, spark_session=spark_session)
    except BaseException:
        # A later operation-exit snapshot must not publish an unconfirmed event.
        journal.remove(event)
        raise


def skip_table_profiling(table_id, operation, reason, *, context, spark_session=None, selected_activities=None):
    """Journal all activities when a target has no successful publication."""
    key, descriptor = profiling_context_key(table_id, context=context, spark_session=spark_session)
    activities, events = {}, []
    for activity in PROFILING_ACTIVITIES if selected_activities is None else selected_activities:
        outcome = {"status": "skipped", "reason": reason}
        events.append({**descriptor, **outcome, "context_key": key, "activity": activity,
            "trigger": operation, "pipeline_run_id": context["execution_plan"].plan_id,
            "executed_at": datetime.now(UTC).isoformat()})
        activities[activity] = outcome
    plan = context["execution_plan"]
    journal = plan.evidence.setdefault("profiling", [])
    previous_length = len(journal)
    journal.extend(events)
    if _PIPELINE_OPERATION.get() is not plan:
        try:
            persist_pipeline_run(plan, spark_session=spark_session)
        except BaseException:
            del journal[previous_length:]
            raise
    else:
        timing = ExecutionTiming.current()
        if timing is not None:
            timing.counts["decisions_coalesced_with_operation"] = len(events)
    return {"status": "skipped", "reason": reason, "activities": activities,
            "assessment_reference": _table_assessment_reference(descriptor, context, operation)}


# Preview bounds apply to column-level aggregates, never to source profiling.
_PREVIEW_COLUMNS = 100
_CELL_CHARACTERS = 120
_METRICS = (
    ("COLUMN_NAME", "column_name", "Column", "text"),
    ("DATA_TYPE", "data_type", "Type", "text"),
    ("ROW_COUNT", "row_count", "Rows", "count"),
    ("NON_NULL_COUNT", "non_null_count", "Non-null", "count"),
    ("NULL_COUNT", "null_count", "Nulls", "count"),
    ("NULL_PERCENT", "null_percent", "Null %", "percent"),
    ("PROFILING_MODE", "profiling_mode", "Mode", "text"),
    ("DISTINCT_RANGE", "distinct_range", "Estimated distinct", "text"),
    ("DISTINCT_METHOD", "distinct_method", "Method", "text"),
    ("DISTINCT_COUNT", "distinct_count", "Distinct", "count"),
    ("DISTINCT_PERCENT", "distinct_percent", "Distinct % (all rows)", "percent"),
    ("MEAN", "mean_value", "Mean", "number"),
    ("STDDEV", "stddev_value", "Std. deviation", "number"),
    ("MIN_VALUE", "min_value", "Minimum", "text"),
    ("MAX_VALUE", "max_value", "Maximum", "text"),
)


def _format_value(value, kind):
    """Format a preview cell without changing the statistical result."""
    if value is None:
        return "—"
    if kind == "count":
        return f"{value:,}"
    if kind == "percent":
        return f"{value:,.2f}%"
    if kind == "number":
        return f"{value:,.4g}"
    return str(value).replace("\n", " ").replace("\r", " ").replace("\t", " ")


def _sensitivity_reasons(assessment):
    """Explain the outcome using assessed columns and actual policy findings."""
    def names_text(names):
        shown = ", ".join(names[:6])
        return shown + (f" and {len(names) - 6} more" if len(names) > 6 else "")

    if assessment.get("dataset_rationale"):
        return [assessment["dataset_rationale"]]
    columns = assessment.get("columns") or []
    level = assessment.get("classification")
    if level is None:
        unknown = [c["column_name"] for c in columns if c.get("classification") is None]
        if unknown:
            noun = "column" if len(unknown) == 1 else "columns"
            return [f"Classification remains unresolved for {len(unknown)} {noun}: {names_text(unknown)}. "
                    f"Precautionary suggestion: {assessment.get('suggested_classification') or assessment.get('minimum_handling_classification') or 'Review'}. "
                    "Confirm the business categories before Governance approval."]
        return ["The available coverage and assessment findings do not establish a conclusive dataset classification."]
    reasons = []
    findings = assessment.get("dataset_findings") or []
    for finding in findings:
        if finding.get("code") == "sensitive_combination" and finding.get("classification") == level:
            names = [c["column_name"] for c in columns if c.get("category") in finding.get("categories", [])]
            reasons.append(f"The combination of {names_text(names)} matches a configured {level} rule. "
                           "The dataset receives that classification even when the individual columns have lower classifications.")
    if any(f.get("code") == "identifiable_sensitive_information" for f in findings):
        reasons.append("Sensitive linkage has been confirmed for this dataset: the information can be linked to an identifiable person. "
                       f"The policy requires at least {assessment.get('minimum_handling_classification') or level} handling.")
    matching = [c["column_name"] for c in columns if c.get("classification") == level]
    if matching:
        noun = "column is" if len(matching) == 1 else "columns are"
        reasons.append(f"{len(matching)} {noun} assessed as {level}: {names_text(matching)}. "
                       "The dataset inherits that classification.")
    if assessment.get("approved_classification") == level:
        reasons.append(f"The applicable active Data Contract classifies this dataset as {level}.")
    return reasons or ["The dataset-level assessment establishes this classification; review its findings and limitations below."]


def annotate_profile_sensitivity(presentations, assessment):
    """Annotate detached profile rows without changing statistics or reading data again."""
    columns = {column["column_name"]: column for column in assessment.get("columns") or []}
    illustrative = assessment.get("assessment_mode") == "illustrative_demo"
    for presentation in presentations:
        if presentation is None:
            continue
        rows = []
        for name, row in zip(presentation["column_names"], presentation["rows"], strict=True):
            column = columns.get(name, {})
            reason = column.get("rationale") or "No assessment is available for this column."
            suggested = (column.get("suggested_classification") or column.get("minimum_handling_classification")
                         or column.get("classification") or "Unresolved")
            unresolved = column.get("classification") is None
            if unresolved and suggested != "Unresolved":
                reason = f"Use at least {suggested} until reviewed. {reason}"
            approved = column.get("approved_classification")
            if approved and approved != suggested:
                reason = f"Approved {approved}. {reason}"
            label = (suggested + " (precautionary)" if unresolved and illustrative else
                     "Needs review" if unresolved else suggested)
            extra = (label, reason)
            rows.append((*row[:1], *extra, *row[1:]))
        presentation["headers"] = [*presentation["headers"][:1], "Suggested classification", "Assessment reason",
                                   *presentation["headers"][1:]]
        presentation["rows"] = rows
        presentation["title"] = presentation.get("title", "").replace(
            "Text cells limited to 120 characters", "Statistical text limited to 120 characters; assessment reasons shown in full")


def sensitivity_presentation(assessment):
    """Render provisional dataset and column recommendations in one stable HTML output."""
    from html import escape

    def text(value):
        return escape(str(value if value is not None else "Unresolved"))

    columns = assessment.get("columns") or []
    scope = assessment.get("scope") or {}
    coverage = {
        "supplied_dataframe": "Supplied DataFrame",
        "full_table": "Complete table",
        "bounded_selection": "Bounded selection",
    }.get(scope.get("kind"), str(scope.get("kind") or "Unavailable").replace("_", " "))
    if "historical_profile" in assessment.get("limitations", []):
        coverage += " (retained snapshot; not current table state)"
    suggested = assessment.get("suggested_classification") or assessment.get("classification")
    assessed = assessment.get("classification")
    fields = []
    mode = assessment.get("assessment_mode")
    completed = assessment.get("assessment_status") == "completed"
    if mode:
        if not completed:
            fields.extend([
                ("Assessment", {"ai_assisted": "AI-assisted assessment", "ai_only": "AI sensitivity assessment",
                                "illustrative_demo": "Saved demo assessment"}.get(mode, str(mode))),
                ("Status", str(assessment.get("assessment_status") or "unknown").replace("_", " ")),
            ])
        if mode in {"ai_assisted", "ai_only"}:
            fields.append(("AI status", str(assessment.get("ai_status") or "unavailable").replace("_", " ")))
            if assessment.get("ai_error_message"):
                fields.append(("AI failure", assessment["ai_error_message"]))
            fields.append(("Value sample", str(assessment.get("ai_sample_status") or "unavailable").replace("_", " ")))
            if assessment.get("ai_sample_status") != "captured" and assessment.get("ai_sample_reason"):
                fields.append(("Sample detail", str(assessment["ai_sample_reason"]).replace("_", " ")))
    if assessed is not None and assessed != suggested:
        fields.append(("Assessed classification", assessed))
    if scope.get("kind") != "full_table" or "historical_profile" in assessment.get("limitations", []):
        fields.append(("Coverage", coverage))
    summary = "".join(f"<dt>{text(label)}</dt><dd>{text(value)}</dd>" for label, value in fields)
    reason_text = _sensitivity_reasons(assessment)
    if (columns and not assessment.get("human_review_required") and not assessment.get("limitations")
            and not assessment.get("dataset_findings") and scope.get("kind") == "full_table"
            and all(column.get("classification") == suggested for column in columns)):
        categories = {column.get("category") for column in columns}
        if len(categories) == 1 and None not in categories:
            category = next(iter(categories)).replace("_", " ")
            reason_text = [f"All {len(columns)} columns match the {category} category."]
        else:
            reason_text = [f"All {len(columns)} profiled columns are {suggested}."]
    reasons = "".join(f"<p>{text(reason)}</p>" for reason in reason_text)
    if assessed is None and mode != "illustrative_demo" and not assessment.get("dataset_rationale"):
        reasons = (f"<p><strong>Use at least {text(assessment.get('minimum_handling_classification'))} until reviewed.</strong></p>" if assessment.get("minimum_handling_classification") else "")
        unknown = [column["column_name"] for column in columns if column.get("classification") is None]
        if unknown:
            reasons += (f"<p><strong>Columns needing review ({len(unknown)}):</strong></p>"
                "<ul>" + "".join(f"<li><strong>{text(name)}</strong></li>" for name in unknown[:_PREVIEW_COLUMNS]) + "</ul>"
                "<p>Confirm what each column contains and how it is used. "
                "The available information does not yet establish its classification.</p>")
        else:
            reasons += "<p>The available information does not yet establish the dataset classification.</p>"
    evidence_note = ""
    if completed and mode in {"ai_assisted", "ai_only"}:
        evidence_note = ("Based on profile statistics and approved sample values." if assessment.get("ai_sample_status") == "captured"
                         else "Based on profile statistics; no sample values were shared with AI.")
        if scope.get("kind") != "full_table":
            evidence_note += " Whole-table coverage is unverified."
        if "historical_profile" in assessment.get("limitations", []):
            evidence_note += " The profile is a retained snapshot, not current table state."
        evidence_note += " Steward review is required before approval."
    notes = [str(item).replace("_", " ") for item in assessment.get("limitations") or []
             if not (evidence_note and item in {"whole_table_coverage_unverified", "stewardship_unresolved"})]
    for finding in assessment.get("dataset_findings") or []:
        if assessment.get("dataset_rationale") and finding.get("rationale") == assessment["dataset_rationale"]:
            continue
        notes.append(str(finding.get("rationale") or finding.get("reason") or finding.get("code")
                         or "Dataset finding requires review").replace("_", " "))
    if mode == "illustrative_demo":
        notes.extend("Clarification: " + str(question) for question in assessment.get("unresolved_questions") or [])
    table = {"headers": ["Column"], "column_names": [column["column_name"] for column in columns],
             "rows": [(column["column_name"],) for column in columns]}
    annotate_profile_sensitivity([table], assessment)
    headers = "".join(f"<th scope='col'>{text(header)}</th>" for header in table["headers"])
    rows = "".join("<tr>" + "".join(f"<td data-label='{text(header)}'>{text(cell)}</td>"
                   for header, cell in zip(table["headers"], row, strict=True)) + "</tr>"
                   for row in table["rows"])
    reasons_html = (
        "<h4>AI Suggested Sensitivity Assessment</h4>"
        "<table class='fops-assessment-table'><colgroup><col style='width:20%'>"
        "<col style='width:22%'><col style='width:58%'></colgroup>"
        f"<thead><tr>{headers}</tr></thead><tbody>{rows}</tbody></table>"
        if rows else ""
    )
    notes_html = "<ul>" + "".join(f"<li>{text(note)}</li>" for note in notes) + "</ul>" if notes else ""
    return (
        '<section class="fops-sensitivity" aria-label="Data Sensitivity Assessment">'
        "<style>.fops-sensitivity{font:13px 'Segoe UI',Arial,sans-serif;color:#19243A;background:#FFFFFF;"
        "border:1px solid #DDE3F3;padding:16px;margin:12px 0;max-width:100%;box-sizing:border-box;overflow-wrap:anywhere;container-type:inline-size}"
        ".fops-sensitivity h3{font-size:18px;margin:0 0 16px}.fops-sensitivity p{margin:12px 0;line-height:1.55}"
        ".fops-sensitivity ul{padding-left:24px;margin:12px 0 16px;line-height:1.55}"
        ".fops-sensitivity dl{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,2fr);gap:6px 16px;margin:16px 0}"
        ".fops-sensitivity dt{color:#52627A}.fops-sensitivity dd{margin:0;font-weight:600}"
        ".fops-sensitivity li{margin:6px 0}"
        ".fops-sensitivity h4{font-size:15px;margin:20px 0 12px}"
        ".fops-sensitivity .fops-assessment-table{width:100%;table-layout:fixed;border-collapse:collapse}"
        ".fops-assessment-table th,.fops-assessment-table td{text-align:left;vertical-align:top;"
        "padding:10px 12px;border-bottom:1px solid #DDE3F3;white-space:normal;overflow-wrap:anywhere;line-height:1.55}"
        ".fops-assessment-table th{background:#F6F8FF;font-weight:600}"
        "@container (max-width:600px){.fops-assessment-table colgroup,.fops-assessment-table thead{display:none}"
        ".fops-assessment-table tbody{display:block}.fops-assessment-table tr{display:grid;"
        "grid-template-columns:minmax(0,1fr) minmax(0,1fr);border-bottom:1px solid #DDE3F3;padding:8px 0}"
        ".fops-assessment-table td{display:block;border:0;padding:6px}"
        ".fops-assessment-table td:last-child{grid-column:1/-1}"
        ".fops-assessment-table td::before{content:attr(data-label);display:block;font-weight:600;margin-bottom:4px}}"
        "</style>"
        + ((f"<h3>Example dataset classification: {text(suggested)}"
            + (" (precautionary)" if assessed is None else "") + "</h3>") if mode == "illustrative_demo" else
           "<h3>Dataset classification: <strong>Needs review</strong></h3>" if assessed is None
           else f"<h3>Dataset classification: {text(suggested)}</h3>") + reasons
        + (f"<p>{text(evidence_note)}</p>" if evidence_note else "")
        + "<p>AI classifications are provisional recommendations. The Data Steward (Lead) must accept "
        "or override them before approval; column recommendations remain separate from the dataset recommendation.</p>"
        + (f"<dl>{summary}</dl>" if not completed and summary else "")
        + (notes_html if not completed else "") + reasons_html + "</section>"
    )


def build_profile_presentation_rows(rows, *, title):
    """Format detached canonical aggregate rows for notebook or browser display.

    The same headers, cell formatting and presentation limits apply to both.
    This helper performs no Spark action and reads no source or Metadata data.
    """
    selected = list(rows)[:_PREVIEW_COLUMNS]
    names, formatted = [], []
    for row in selected:
        names.append(row.get("_column_name", row.get("COLUMN_NAME", row.get("column_name"))))
        cells = []
        for raw, persisted, _label, kind in _METRICS:
            value = row.get(raw, row.get(persisted))
            if value is not None and kind == "text":
                value = str(value)[:_CELL_CHARACTERS]
            cells.append(_format_value(value, kind))
        formatted.append(tuple(cells))
    return {"title": title, "headers": [item[2] for item in _METRICS], "rows": formatted,
            "column_names": names}


@ExecutionTiming.activity("Profile preview materialization")
def capture_profile_presentation(profile, *, scope, dry_run=False, table=None):
    """Format detached aggregate rows or capture a bounded Spark preview.

    Detached row sequences require no Spark action. DataFrames read at most one
    row per profiled column, with one sentinel to detect truncation.
    String projection is bounded in Spark before collection. No source rows,
    frequency values, count action, pandas conversion or metadata read is needed.
    Presentation errors never change the profiling outcome.
    """
    try:
        detached = isinstance(profile, (list, tuple))
        if detached:
            rows = profile[:_PREVIEW_COLUMNS + 1]
        else:
            from pyspark.sql import functions as F

            columns = set(profile.columns)
            selected = []
            for raw, persisted, label, kind in _METRICS:
                name = raw if raw in columns else persisted
                expression = F.col(name) if name in columns else F.lit(None)
                if kind == "text":
                    expression = F.substring(expression.cast("string"), 1, _CELL_CHARACTERS)
                selected.append(expression.alias(raw))
            # Keep exact column identifiers for joining assessment labels after the
            # bounded preview is detached. Displayed names remain text-bounded.
            name = "COLUMN_NAME" if "COLUMN_NAME" in columns else "column_name"
            rows = profile.select(*selected, F.col(name).alias("_column_name")).limit(_PREVIEW_COLUMNS + 1).collect()
        if scope["profile_scope"] == "bounded_selection":
            coverage = f"Bounded selection (at most {scope['profiling_max_rows']:,} rows); not the entire table"
        elif scope["profile_scope"] == "full_table":
            coverage = "Complete table"
        else:
            coverage = "Supplied DataFrame; complete-table coverage not asserted"
        title = f"Statistical profile · {coverage}"
        if table:
            title += f" · {table}"
        if dry_run:
            title += " · Dry Run (not persisted)"
        if len(rows) > _PREVIEW_COLUMNS:
            title += f" · First {_PREVIEW_COLUMNS} columns shown (presentation limit only)"
        title += f" · Text cells limited to {_CELL_CHARACTERS} characters"
        presentation = build_profile_presentation_rows([
            row.asDict() if hasattr(row, "asDict") else row for row in rows], title=title)
        if not detached:
            presentation["spark_session"] = profile.sparkSession
        return presentation
    except Exception:
        return None


def profile_presentation_html(presentation):
    """Render the shared bounded profile table as escaped, horizontally scrollable HTML."""
    from html import escape

    headers = "".join(
        "<th style='text-align:left;padding:6px 10px;"
        "border-bottom:1px solid #bbb;white-space:nowrap'>"
        + escape(str(value)) + "</th>"
        for value in presentation["headers"]
    )
    rows = "".join(
        "<tr>" + "".join(
            "<td style='padding:6px 10px;border-bottom:1px solid #eee;"
            + ("white-space:normal;overflow-wrap:anywhere;min-width:24ch;max-width:56ch' >"
               if presentation["headers"][index] == "Assessment reason" else "white-space:nowrap'>")
            + escape(str(value)) + "</td>"
            for index, value in enumerate(row)
        ) + "</tr>"
        for row in presentation["rows"]
    )
    return (
        "<div style='max-width:100%;overflow-x:auto' tabindex='0' role='region' aria-label='Column profile'>"
        "<table style='border-collapse:collapse;font-family:Segoe UI,Arial,sans-serif;font-size:13px;color:#19243A'>"
        f"<thead><tr>{headers}</tr></thead><tbody>{rows}</tbody>"
        "</table></div>"
    )


def _native_notebook_display():
    """Find Fabric's Spark renderer without mistaking IPython display for it."""
    import builtins
    import inspect

    native_display = None
    try:
        from IPython import get_ipython
        from IPython.display import display as generic_display

        shell = get_ipython()
        candidates = []
        if shell is not None:
            candidates.append((getattr(shell, "user_ns", None) or {}).get("display"))
            candidates.append((getattr(shell, "user_global_ns", None) or {}).get("display"))
        candidates.append(getattr(builtins, "display", None))
        # The notebook may inject display only into its calling frame.
        frame = inspect.currentframe()
        try:
            while frame is not None:
                candidates.append(frame.f_globals.get("display"))
                frame = frame.f_back
        finally:
            del frame
        native_display = next(
            (fn for fn in candidates if callable(fn) and fn is not generic_display),
            None,
        )
    except ImportError:
        pass

    return native_display


def _display_operation_dataframe(phase, dataframe):
    """Render schema from metadata and optionally show bounded notebook values."""
    if dataframe is None:
        return
    try:
        columns = dataframe.dtypes
        phase.fields.append(("DataFrame schema", ", ".join(f"{name} ({kind})" for name, kind in columns)))
        settings = phase.plan.evidence.get("profiling_configuration") or {}
        limit = settings.get("preview_rows", 1000)
        if settings.get("profiling_mode") != "full" or not limit or not ExecutionTiming.notebook_display():
            return
        with ExecutionTiming("DataFrame preview", parent=phase, action=True):
            preview = dataframe.limit(limit)
            native = _native_notebook_display()
            if native is not None:
                native(preview)
            else:
                from IPython import display as ip
                html = profile_presentation_html({"headers": [name for name, _ in columns], "rows": preview.collect()})
                ip.display(ip.HTML(f'<div style="max-height:400px;overflow:auto">{html}</div>'))
    except Exception:
        # A renderer failure must never invalidate or retry a completed publication.
        phase.fields.append(("DataFrame preview", "Unavailable"))


@ExecutionTiming.activity("Profile and AI rendering")
def display_profile_presentations(presentations):
    """Display profile previews as Fabric-native Spark tables, not ASCII tables."""
    for presentation in presentations:
        if presentation is None:
            continue
        try:
            if presentation.get("sensitivity_assessment") is not None:
                from IPython import display as ip
                ip.display(ip.HTML(sensitivity_presentation(presentation["sensitivity_assessment"])))
            print(presentation["title"])
            if not presentation["rows"]:
                print("No statistical profile rows.")
                continue

            if presentation.get("spark_session") is None:
                from IPython import display as ip
                ip.display(ip.HTML(profile_presentation_html(presentation)))
                continue

            from pyspark.sql.types import StringType, StructField, StructType

            schema = StructType([
                StructField(name, StringType(), False)
                for name in presentation["headers"]
            ])
            preview = presentation["spark_session"].createDataFrame(
                presentation["rows"], schema
            )
            native_display = _native_notebook_display()
            if native_display is not None:
                try:
                    native_display(preview)
                    continue
                except Exception:
                    # The Fabric renderer may exist but be unavailable at runtime.
                    # Fall through to a bounded, notebook-readable HTML table.
                    pass

            # Portable notebook fallback: scrollable HTML, never wrapped ASCII.
            from IPython.display import HTML, display as ipython_display

            ipython_display(HTML(profile_presentation_html(presentation)))
        except Exception as exc:
            # Rendering must not invalidate a successful Read or Write.
            try:
                print(f"Statistical profile display unavailable: {type(exc).__name__}: {exc}")
            except Exception:
                pass


@ExecutionTiming.activity("AI sensitivity assessment", action='Sensitivity assessment')
def assess_pipeline_profile(profile_result, *, context, presentations, spark_session=None):
    """Assess fresh or retained Standard profiles, retaining only in-session results.

    Scheduling and successful completion remain owned by profiling. This helper
    never profiles, captures values, persists usage or writes recommendations.
    """
    plan = context["execution_plan"]
    if not validate_pipeline_profiling(getattr(plan, "evidence", {}).get("profiling_configuration"))["sensitivity_assessment_enabled"]:
        return
    activities = profile_result.get("activities") or {}
    standard = activities.get("standard", {}) if isinstance(activities, Mapping) else {}
    completed = standard.get("status") == "passed" if isinstance(activities, Mapping) else (
        "standard" in activities and profile_result.get("status") == "completed")
    retained = standard.get("status") == "skipped" and standard.get("reason") in {
        "interval_not_elapsed", "already_completed", "Not due for this operation"}
    if not completed and not retained:
        return
    if completed and profile_result.get("profile") is None:
        return
    reference = profile_result.get("assessment_reference") or {}
    evidence = profile_result if completed else profile_result.get("assessment_profile")
    if evidence is not None and retained:
        # A saved snapshot belongs to its original run, not the current Read/Write.
        evidence = {**evidence, "assessment_reference": {key: value for key, value in reference.items()
            if key not in {"run_id", "operation", "profile_subject"}}}
    snapshot = (evidence or {}).get("profile_snapshot_id") or standard.get("profile_snapshot_id")
    key = (reference.get("asset_workspace_id"), reference.get("table_id"), reference.get("asset_type"),
           snapshot or (id(evidence["profile"]) if evidence is not None else "unavailable"))
    assessments = plan.evidence.setdefault("_sensitivity_assessments", {})
    if key not in assessments:
        try:
            from fabricops_kit.data_contract.shared import assess_sensitivity_profile

            if evidence is None:
                raise LookupError("No retained Standard profile is available.")
            assessments[key] = assess_sensitivity_profile(evidence,
                context={**context, "_spark_session": spark_session or context.get("_spark_session")},
                persist_ai_usage=False)
            if retained and "standard_profile_unavailable" in assessments[key].get("limitations", []):
                assessments[key].update(ai_status="profile_unavailable", ai_error_code="profile_unavailable",
                    ai_error_message="No saved Standard profile is available for assessment. Profiling was not rerun.")
        except Exception:
            # Preparation failures must not invalidate successful physical IO or
            # expose provider details, prompts or source values in diagnostics.
            assessments[key] = {"assessment_mode": "ai_only", "assessment_status": "incomplete",
                "ai_status": "profile_unavailable" if evidence is None else "execution_failed",
                "ai_error_code": "profile_unavailable" if evidence is None else "assessment_preparation_failed",
                "ai_error_message": "No saved Standard profile is available for assessment. Profiling was not rerun."
                    if evidence is None else "Sensitivity assessment could not be prepared. Check Governance settings and Metadata access, then reassess the returned profile.",
                "classification": None, "suggested_classification": None, "columns": [],
                "human_review_required": True, "limitations": ["standard_profile_unavailable" if evidence is None else "assessment_preparation_failed"],
                "ai_sample_status": "unavailable", "ai_sample_reason": "No approved matching sample was supplied."}
    assessment = assessments[key]
    profile_result["sensitivity_assessment"] = assessment
    if presentations is not None and not any(presentation is not None for presentation in presentations):
        presentations.append({"title": "Sensitivity assessment", "headers": [], "rows": [], "column_names": []})
    for presentation in presentations or []:
        if presentation is None or "sensitivity_assessment" in presentation:
            continue
        presentation["sensitivity_assessment"] = assessment


def display_sensitivity_assessment(assessment, profile_result):
    """Show AI recommendations once, without rendering or querying statistical rows.

    Rendering is best effort and never changes the returned assessment.
    """
    try:
        from IPython import display as ip

        ip.display(ip.HTML(sensitivity_presentation(assessment)))
    except Exception:
        # Display must not hide a completed response or replay an AI request.
        print("Sensitivity assessment display unavailable; inspect the returned assessment for recommendations and review flags.")


@ExecutionTiming.activity("Retained profile lookup", action='Checking profiling history')
def _show_previous_table_profile(table_id, previous, *, context, spark_session, presentations, reuse_for_assessment=False):
    """Present and optionally reuse one confirmed snapshot without a source scan."""
    snapshot_id = previous.get("profile_snapshot_id")
    completed_at = previous.get("last_success")
    if not snapshot_id or not completed_at or (presentations is None and not reuse_for_assessment):
        return
    retained = None
    try:
        from zoneinfo import ZoneInfo
        from fabricops_kit.config.shared import get_audit_timezone
        from pyspark.sql import functions as F

        config = context["config"]
        zone_name = get_audit_timezone(config)
        instant = datetime.fromisoformat(str(completed_at).replace("Z", "+00:00"))
        # Scheduler records are emitted as UTC ISO timestamps.
        if instant.tzinfo is None:
            instant = instant.replace(tzinfo=UTC)
        local_time = instant.astimezone(ZoneInfo(zone_name))
        timestamp = local_time.strftime("%Y-%m-%d %H:%M:%S %Z (%z)")
        scope = {"profile_scope": previous.get("profile_scope") or "full_table",
                 "profiling_max_rows": previous.get("profiling_max_rows")}
        plan = context.get("execution_plan")
        descriptor = None
        if plan is not None:
            _key, descriptor = profiling_context_key(table_id, context=context, spark_session=spark_session)
        cache_key = _metadata_hash({"table_id": table_id, "snapshot_id": snapshot_id,
            "completed_at": completed_at, "scope": scope, "timezone": zone_name, "descriptor": descriptor})
        cached = plan.evidence.get("_retained_profile_preview") if plan is not None else None
        cached = cached if cached is not None and cached["key"] == cache_key else None
        if cached is not None and presentations is not None and not reuse_for_assessment:
            from copy import deepcopy
            presentations.append(deepcopy(cached["preview"]))
            timing = ExecutionTiming.current()
            if timing is not None:
                timing.status = "reused"
                timing.counts["preview_collects_avoided"] = 1
            return None
        profile = read_lakehouse_table(
            "METADATA_DATA_PROFILED",
            store="Metadata",
            schema=metadata_table_physical_schema(config, "METADATA_DATA_PROFILED"),
            context={**context, "_spark_session": spark_session, "_fabricops_suppress_io_log": True},
        ).filter(
            (F.col("table_id") == table_id) & (F.col("profile_snapshot_id") == snapshot_id)
        )
        if descriptor is not None:
            profile = profile.filter((F.col("asset_workspace_id") == descriptor["asset_workspace_id"])
                                     & (F.col("asset_type") == descriptor["asset_type"]))
        if reuse_for_assessment:
            retained = {"profile": profile, **scope, "profile_snapshot_id": snapshot_id,
                        "profile_reused": True, "delta_version": previous.get("delta_version")}
        if presentations is not None:
            from copy import deepcopy
            preview = deepcopy(cached["preview"]) if cached is not None else capture_profile_presentation(profile, scope=scope)
            if preview and preview["rows"]:
                if cached is None:
                    preview["title"] = (
                        f"Profiling skipped; showing previous state as of {timestamp} "
                        f"[{zone_name}] · " + preview["title"]
                    )
                if plan is not None and cached is None:
                    plan.evidence["_retained_profile_preview"] = {"key": cache_key,
                        "preview": deepcopy({key: value for key, value in preview.items() if key != "spark_session"})}
                presentations.append(preview)
                timing = ExecutionTiming.current()
                if timing is not None:
                    timing.status = "reused"
    except Exception:
        # A missing/unavailable historical preview must not invalidate a successful operation.
        pass
    return retained


def _table_assessment_reference(descriptor, context, operation):
    physical = context.get("_pipeline_bindings", {}).get(descriptor["table_id"], descriptor.get("physical")) or {}
    return {**{key: descriptor.get(key) for key in ("table_id", "asset_workspace_id", "asset_type")},
            "physical": {key: physical.get(key) for key in ("asset_workspace_id", "kind", "item_id", "schema", "table_name")},
            "run_id": context["execution_plan"].plan_id, "operation": operation,
            "profile_subject": "prepared_input" if operation == "write" and not persistence_permitted(context)
            else "physical_source" if operation == "read" else "persisted_output"}


@ExecutionTiming.activity("DataFrame profiling", action=True)
def _profile_operation_dataframe(dataframe, *, subject, configuration, context, presentations):
    """Profile one operation result without publishing it as a physical table snapshot."""
    limit = configuration["profiling_max_rows"]
    scope = {"profiling_mode": configuration["profiling_mode"], "profiling_max_rows": limit,
             "profile_scope": "bounded_selection" if limit is not None else "supplied_dataframe"}
    if limit is None and subject != "write_dataframe":
        retain_checked_source(dataframe, context=context)
    selected = dataframe.limit(limit) if limit is not None else dataframe
    metrics = {"preview_rows": []}
    profile = build_profile_dataframe(selected, profiling_mode=scope["profiling_mode"], metrics=metrics)
    measured = metrics["row_count"]
    timing = ExecutionTiming.current()
    if timing is not None:
        timing.workload = {"rows": measured, "columns": len(resolve_profiled_columns(selected)), "scope": scope["profile_scope"]}
    if presentations is not None:
        preview = capture_profile_presentation(metrics["preview_rows"], scope=scope,
            dry_run=not persistence_permitted(context), table="SQL query result" if subject == "query_result" else subject.split("_")[0].title() + " DataFrame")
        if preview:
            preview["spark_session"] = dataframe.sparkSession
            presentations.append(preview)
    return {**scope, "status": "passed", "profile_subject": subject, "results_persisted": False,
            "profile": profile, "profiled_row_count": measured,
            "row_count": measured if limit is None or measured < limit else None,
            "activities": {"standard": {"status": "passed", "results_persisted": False}},
            "assessment_reference": {"profile_subject": "supplied_dataframe"}}


def schedule_table_profiling(table_id, operation, *, context, spark_session=None, dataframe=None, verbose=False,
                             presentations=None, query_result=None):
    """Profile due work using successful completion history as the schedule."""
    if operation not in {"read", "write"}:
        raise ValueError("Profiling operation must be read or write.")
    configuration = validate_pipeline_profiling(context["execution_plan"].evidence.get("profiling_configuration"))
    max_rows = configuration["profiling_max_rows"]
    scope = "bounded_selection" if max_rows is not None else ("supplied_dataframe" if dataframe is not None and operation == "write" and not persistence_permitted(context) else "full_table")
    profile_scope = {"profiling_mode": configuration["profiling_mode"], "profile_scope": scope, "profiling_max_rows": max_rows}
    context = {**context, "_profile_run_id": context["execution_plan"].plan_id,
               "_profile_role": "source" if operation == "read" else "target"}
    scope_message = (f"bounded selection of at most {max_rows} rows; physical reads may exceed the limit."
        if max_rows is not None else "prepared Dry Run DataFrame; no physical target publication or complete-table coverage asserted."
        if scope == "supplied_dataframe" else "complete table from the available input when due.")
    def operation_profile():
        return _profile_operation_dataframe(query_result if query_result is not None else dataframe,
            subject="query_result" if query_result is not None else f"{operation}_dataframe",
            configuration=configuration, context=context, presentations=presentations)

    if configuration["profiling_mode"] != "full" or context.get("_defer_profile") or query_result is not None:
        reason = "disabled" if configuration["profiling_mode"] != "full" else "deferred_to_profile_table"
        skipped = skip_table_profiling(table_id, operation, reason, context=context, spark_session=spark_session)
        if configuration["profiling_mode"] == "full" and (query_result is not None or dataframe is not None):
            return operation_profile()
        return {**skipped, "row_count": None, "profiled_row_count": None, "profiling_mode": configuration["profiling_mode"]}
    scope_reported = False
    outcomes = {}
    standard_profile = None
    retained_profile = None
    if not persistence_permitted(context):
        # Dry Run can inspect due work, but never consumes successful intervals.
        policy = pipeline_profiling_policy(context=context)
        enabled = tuple(name for name in PROFILING_ACTIVITIES if policy[name]["enabled"])
        history = profiling_completion_history(table_id, context=context, spark_session=spark_session,
            activity=enabled[0] if len(enabled) == 1 else enabled)
        key, descriptor = profiling_context_key(table_id, context=context, spark_session=spark_session)
        due = {activity for activity in PROFILING_ACTIVITIES
               if profiling_due(policy[activity], history.get(activity, {}), operation, datetime.now(UTC))}
        if due and verbose:
            ExecutionTiming.emit("Profiling scope → " + scope_message)
        profile = (execute_table_profile(table_id=table_id, dataframe=dataframe,
            context={**context, "_profile_trigger": operation, "_profile_scope": profile_scope}, spark_session=spark_session,
            verbose=False, activities=due, presentations=presentations) if due else {})
        for activity in PROFILING_ACTIVITIES:
            if activity in due:
                outcomes[activity] = {**profile, "status": "passed"}
                if activity != "frequency" and "frequency_profile" in profile:
                    outcomes[activity]["frequency_profile"] = None
                if activity != "grain" and "grain_candidates" in profile:
                    outcomes[activity]["grain_candidates"] = []
                diagnostic = {"status": "passed", "results_persisted": False, "reason": "read_only_diagnostic",
                              **profile_scope, "row_count": profile.get("row_count")}
            else:
                outcomes[activity] = {"status": "skipped", "reason": "Not due for this operation"}
                diagnostic = outcomes[activity]
                if dataframe is None and activity == "standard" and policy[activity].get("enabled", True) and policy[activity]["trigger"] in {operation, "read_or_write"}:
                    retained_profile = _show_previous_table_profile(
                        table_id, history.get(activity, {}), context=context,
                        spark_session=spark_session, presentations=presentations,
                        reuse_for_assessment=configuration["sensitivity_assessment_enabled"],
                    )
            record_profiling_outcome({**descriptor, **diagnostic, "context_key": key, "activity": activity,
                "trigger": operation, "pipeline_run_id": context["execution_plan"].plan_id,
                "executed_at": datetime.now(UTC).isoformat()}, context=context, spark_session=spark_session)
        if dataframe is not None and "standard" not in due:
            return operation_profile()
        return {**profile, "status": "passed", "activities": outcomes, "persistence_status": "disabled",
                **({"assessment_profile": retained_profile} if retained_profile is not None else {}),
                "row_count": profile.get("row_count") if scope != "bounded_selection" else None, **profile_scope,
                "profiled_row_count": profile.get("row_count"),
                "assessment_reference": _table_assessment_reference(descriptor, context, operation)}
    policy = pipeline_profiling_policy(context=context)
    if all(not policy[activity].get("enabled", True) or policy[activity]["trigger"] not in {operation, "read_or_write"}
           for activity in PROFILING_ACTIVITIES):
        skipped = skip_table_profiling(table_id, operation, "disabled", context=context, spark_session=spark_session)
        return {**skipped, "status": "passed", "row_count": None, **profile_scope, "profiled_row_count": None}
    key, descriptor = profiling_context_key(table_id, context=context, spark_session=spark_session)
    eligible = tuple(activity for activity in PROFILING_ACTIVITIES
                     if policy[activity].get("enabled", True) and policy[activity]["trigger"] in {operation, "read_or_write"})
    disabled = tuple(activity for activity in PROFILING_ACTIVITIES if activity not in eligible)
    if disabled:
        skipped = skip_table_profiling(table_id, operation, "disabled", context=context,
            spark_session=spark_session, selected_activities=disabled)
        outcomes.update(skipped["activities"])
    history = profiling_completion_history(table_id, context=context, spark_session=spark_session,
        activity=eligible[0] if len(eligible) == 1 else eligible)
    for activity in PROFILING_ACTIVITIES:
        base = {**descriptor, "context_key": key, "activity": activity, "trigger": operation,
                "pipeline_run_id": context["execution_plan"].plan_id, "executed_at": datetime.now(UTC).isoformat()}
        settings = policy[activity]
        if not settings.get("enabled", True) or settings["trigger"] not in {operation, "read_or_write"}:
            continue
        if not profiling_due(settings, history.get(activity, {}), operation, datetime.now(UTC)):
            skipped = {"status": "skipped", "reason": (
                "already_completed" if settings["frequency"] == "first" else "interval_not_elapsed")}
            outcomes[activity] = skipped
            if dataframe is None and activity == "standard":
                retained_profile = _show_previous_table_profile(
                    table_id, history.get(activity, {}), context=context,
                    spark_session=spark_session, presentations=presentations,
                    reuse_for_assessment=configuration["sensitivity_assessment_enabled"],
                )
            record_profiling_outcome({**base, **skipped}, context=context, spark_session=spark_session)
            continue
        if verbose and not scope_reported:
            ExecutionTiming.emit("Profiling scope → " + scope_message)
            scope_reported = True
        profile_snapshot_id = str(uuid4())
        outcome = None
        completion_recorded = False
        try:
            record_profiling_outcome({**base, "status": "running", "profile_snapshot_id": profile_snapshot_id,
                "results_persisted": False}, context=context, spark_session=spark_session)
            profile_context = {**context, "activity_id": profile_snapshot_id,
                               "_profile_snapshot_id": profile_snapshot_id, "_profile_scope": profile_scope}
            outcome = execute_table_profile(table_id=table_id, dataframe=dataframe, context=profile_context,
                spark_session=spark_session, verbose=False, activities={activity}, presentations=presentations,
                data_sample_enabled=activity == "standard" and configuration["data_sample_enabled"])
            if activity == "standard":
                standard_profile = outcome.get("profile")
            completed_at = datetime.now(UTC).isoformat()
            outcomes[activity] = {"status": "passed", "profile_snapshot_id": profile_snapshot_id if activity != "grain" and not outcome.get("empty_result") else None,
                                   "executed_at": base["executed_at"],
                                  "row_count": outcome.get("row_count"), **profile_scope, "results_persisted": True,
                                  "empty_result": outcome.get("empty_result", False),
                                  "completed_at": completed_at}
            if activity == "standard" and outcome.get("data_sample") is not None:
                outcomes[activity]["data_sample"] = outcome["data_sample"]
            if activity == "standard" and outcome.get("delta_version") is not None:
                outcomes[activity]["delta_version"] = outcome["delta_version"]
            record_profiling_outcome({**base, **outcomes[activity]}, context=context, spark_session=spark_session)
            completion_recorded = True
        except BaseException as exc:
            # Retain the attempted/failed activity even when orchestration raises.
            if not completion_recorded and not context["execution_plan"].evidence.get("persistence_failed"):
                record_profiling_outcome({**base, "status": "failed", "reason": type(exc).__name__,
                    "profile_snapshot_id": profile_snapshot_id if activity != "grain" else None,
                    "results_persisted": True if outcome is not None else None}, context=context, spark_session=spark_session)
            raise
        finally:
            profile = outcome.get("profile") if outcome is not None else None
            if profile is not None and hasattr(profile, "unpersist"):
                profile.unpersist()
    counts = [outcome.get("row_count") for outcome in outcomes.values() if outcome.get("row_count") is not None]
    if dataframe is not None and outcomes["standard"]["status"] == "skipped":
        return operation_profile()
    # An independently pinned sample may observe a newer commit than the caller's frame.
    input_count = next((item["row_count"] for item in outcomes.values()
                        if item.get("row_count") is not None
                        and (dataframe is None or item.get("delta_version") is None)), None)
    return {"status": "passed", "activities": outcomes,
            **({"assessment_profile": retained_profile} if retained_profile is not None else {}),
            **({"profile": standard_profile} if configuration["sensitivity_assessment_enabled"] and standard_profile is not None else {}),
            "row_count": input_count if scope == "full_table" else None, **profile_scope,
            "profiled_row_count": counts[0] if counts else None,
            "assessment_reference": _table_assessment_reference(descriptor, context, operation)}


# Persisted-table profiling implementation shared by standalone and scheduled calls.
import math
from itertools import combinations, islice
from typing import Sequence
from uuid import NAMESPACE_URL, uuid5


PROFILED_FREQUENCY_TABLE = "METADATA_DATA_PROFILED_FREQUENCY"


PROFILED_COLUMNS = metadata_table_schema_registry()[PROFILED_TABLE].fieldNames()


PROFILED_FREQUENCY_COLUMNS = metadata_table_schema_registry()[PROFILED_FREQUENCY_TABLE].fieldNames()


_PROFILE_EXCLUDED_NAMES = {
    "_pipeline_run_id", "_pipeline_name", "_pipeline_workspace_id", "_source_table",
    "_record_loaded_timestamp", "_notebook_name", "_loaded_by", "_dq_check_status",
    "_dq_failed_rules", "_source_system", "_source_extract_timestamp", "_watermark_value",
    "_sample_bucket", "_row_ingest_id", "_business_key_hash",
    "_row_hash", "pipeline_ts", "ingested_at_utc", "notebook_name", "loaded_by",
    "p_bucket", "sample_bucket", "row_ingest_id", "ingest_run_id", "pipeline_run_id",
    "loaded_at", "run_ingest_id", "_fabricops_run_id", "_fabricops_pipeline_name",
    "_fabricops_created_at", "_activity_id", "_committed_at", "_committed_by",
    "_notebook_id", "_workspace_id", "_workspace_name", "_metadata_lakehouse_name",
}


_PROFILE_EXCLUDED_PREFIXES = ("_fabricops_", "_dq_")


_KEY_CANDIDATE_MAX_SIZE = 3


_KEY_CANDIDATE_MAX_RESULTS = 8


_WAREHOUSE_NUMERIC_TYPES = {
    "bigint", "decimal", "float", "int", "money", "numeric", "real",
    "smallint", "smallmoney", "tinyint",
}


_WAREHOUSE_MIN_MAX_TYPES = _WAREHOUSE_NUMERIC_TYPES | {
    "char", "date", "datetime", "datetime2", "datetimeoffset", "nchar",
    "nvarchar", "smalldatetime", "time", "varchar",
}


_WAREHOUSE_NON_SCALAR_TYPES = {"binary", "image", "varbinary", "xml"}


def _sql_identifier(value: str) -> str:
    """Quote one resolved SQL Server identifier."""
    return f"[{str(value).replace(']', ']]')}]"


def _sql_string(value: str) -> str:
    """Quote one internal SQL string literal."""
    return "N'" + str(value).replace("'", "''") + "'"


def _warehouse_type_name(row: Mapping[str, Any]) -> str:
    """Return the canonical PySpark type name for Warehouse metadata.

    Warehouse profiling may calculate statistics with SQL pushdown, but FabricOps
    stores schema metadata in the same type vocabulary produced by PySpark
    DataFrame schemas because downstream schema and Guardrail checks run in
    PySpark.
    """
    name = str(row["DATA_TYPE"]).lower()
    if name in {"decimal", "numeric", "money", "smallmoney"}:
        return f"decimal({int(row['NUMERIC_PRECISION'])},{int(row['NUMERIC_SCALE'])})"
    return {
        "bigint": "bigint",
        "binary": "binary",
        "bit": "boolean",
        "char": "string",
        "date": "date",
        "datetime": "timestamp",
        "datetime2": "timestamp",
        "datetimeoffset": "timestamp",
        "float": "double",
        "image": "binary",
        "int": "int",
        "nchar": "string",
        "nvarchar": "string",
        "real": "float",
        "smalldatetime": "timestamp",
        "smallint": "smallint",
        "time": "string",
        "tinyint": "smallint",
        "uniqueidentifier": "binary",
        "varbinary": "binary",
        "varchar": "string",
        "xml": "string",
    }.get(name, "string")


def _warehouse_columns(identity: Mapping[str, Any], *, spark_session: Any, context: dict[str, Any]):
    """Read Warehouse columns and normalize their types to PySpark names."""
    schema = _sql_string(str(identity["schema"]))
    table = _sql_string(str(identity["table_name"]))
    query = (
        "SELECT COLUMN_NAME, DATA_TYPE, NUMERIC_PRECISION, NUMERIC_SCALE "
        "FROM INFORMATION_SCHEMA.COLUMNS "
        f"WHERE TABLE_SCHEMA = {schema} AND TABLE_NAME = {table}"
    )
    rows = []
    for row in read_warehouse_query(
        query, store=str(identity["store"]), context={**(context or {}), "_spark_session": spark_session}
    ).collect():
        value = row.asDict(recursive=True) if hasattr(row, "asDict") else dict(row)
        normalized = {str(key).upper(): item for key, item in value.items()}
        rows.append((str(normalized["COLUMN_NAME"]), _warehouse_type_name(normalized), str(normalized["DATA_TYPE"]).lower()))
    return rows


def _warehouse_statistical_query(identity: Mapping[str, Any], columns: Sequence[tuple[str, str, str]], *, profiling_mode="full") -> str:
    """Push supported aggregates down without assuming sketch support in Fabric SQL."""
    source = f"{_sql_identifier(str(identity['schema']))}.{_sql_identifier(str(identity['table_name']))}"
    expressions = ["COUNT_BIG(*) AS ROW_COUNT"]
    for index, (name, _canonical_type, sql_type) in enumerate(columns):
        column = _sql_identifier(name)
        numeric = sql_type in _WAREHOUSE_NUMERIC_TYPES
        min_max = sql_type in _WAREHOUSE_MIN_MAX_TYPES
        prefix = f"C{index}"
        expressions.extend(
            [
                f"COUNT_BIG({column}) AS {prefix}_NON_NULL_COUNT",
                *([f"COUNT_BIG(DISTINCT {column}) AS {prefix}_DISTINCT_COUNT"] if profiling_mode == "full" else
                  [f"CASE WHEN MIN({column}) = MAX({column}) THEN 1 ELSE 0 END AS {prefix}_CONSTANT"] if min_max else []),
                (
                    f"AVG(CONVERT(float, {column})) AS {prefix}_MEAN"
                    if numeric else f"CAST(NULL AS float) AS {prefix}_MEAN"
                ),
                (
                    f"STDEV(CONVERT(float, {column})) AS {prefix}_STDDEV"
                    if numeric else f"CAST(NULL AS float) AS {prefix}_STDDEV"
                ),
                (
                    f"CONVERT(varchar(max), MIN({column})) AS {prefix}_MIN_VALUE"
                    if min_max else f"CAST(NULL AS varchar(max)) AS {prefix}_MIN_VALUE"
                ),
                (
                    f"CONVERT(varchar(max), MAX({column})) AS {prefix}_MAX_VALUE"
                    if min_max else f"CAST(NULL AS varchar(max)) AS {prefix}_MAX_VALUE"
                ),
            ]
        )
    return "SELECT\n  " + ",\n  ".join(expressions) + f"\nFROM {source}"


def _compact_profile(collected, columns, *, spark_session, profiling_mode, metrics=None):
    """Collect a single aggregate row from Spark or Warehouse and reshape locally."""
    from decimal import Decimal, ROUND_HALF_UP

    if len(collected) != 1:
        raise RuntimeError("Statistical profiling must return exactly one compact aggregate row.")
    raw = collected[0].asDict() if hasattr(collected[0], "asDict") else dict(collected[0])
    values = {str(key).upper(): value for key, value in raw.items()}
    total = int(values["ROW_COUNT"])
    if metrics is not None:
        metrics["row_count"] = total

    def percent(count):
        if not total:
            return 0.0
        return float((Decimal(count) * 100 / total).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP))

    rows = []
    for i, (name, dtype, sql_type) in enumerate(columns):
        prefix = f"C{i}_"
        count = int(values[prefix + "NON_NULL_COUNT"])
        constant = values.get(prefix + "CONSTANT")
        estimate = values.get(prefix + "ESTIMATE")
        exact = values.get(prefix + "DISTINCT_COUNT") if profiling_mode == "full" else None
        band = None
        if count <= 1 or constant:
            exact = min(1, count)
        if exact is not None:
            method = "exact"
        elif estimate is not None:
            method = "spark_hll_rsd_0.1"
            band = _distinct_band(estimate, count, different=constant is False)
        else:
            method = "warehouse_estimator_unverified" if sql_type else "unsupported_type"
        rows.append((name, dtype, total, count, total - count, percent(total - count),
                     exact, percent(exact) if exact is not None else None,
                     values.get(prefix + "MEAN"), values.get(prefix + "STDDEV"),
                     values.get(prefix + "MIN_VALUE"), values.get(prefix + "MAX_VALUE"),
                     profiling_mode, method, band))
    if metrics is not None and "compact_rows" in metrics:
        metrics["compact_rows"] = tuple(dict(zip(PROFILE_DATAFRAME_COLUMNS, row, strict=True)) for row in rows)
    if metrics is not None and "preview_rows" in metrics:
        metrics["preview_rows"].extend(dict(zip(PROFILE_DATAFRAME_COLUMNS, row, strict=True))
                                       for row in rows[:_PREVIEW_COLUMNS + 1])
    return spark_session.createDataFrame(rows, schema=(
        "COLUMN_NAME string, DATA_TYPE string, ROW_COUNT long, NON_NULL_COUNT long, NULL_COUNT long, "
        "NULL_PERCENT double, DISTINCT_COUNT long, DISTINCT_PERCENT double, MEAN double, STDDEV double, "
        "MIN_VALUE string, MAX_VALUE string, PROFILING_MODE string, DISTINCT_METHOD string, DISTINCT_RANGE string"
    ))


def _warehouse_frequency_query(
    identity: Mapping[str, Any], columns: Sequence[tuple[str, str, str]], *, top_n: int | None
) -> str:
    """Build Warehouse-native exact frequency queries with per-column ranking."""
    source = f"{_sql_identifier(str(identity['schema']))}.{_sql_identifier(str(identity['table_name']))}"
    branches = []
    for name, canonical_type, _sql_type in columns:
        column = _sql_identifier(name)
        limit = f"WHERE FREQUENCY_RANK <= {int(top_n)}" if top_n is not None else ""
        branches.append(
            "SELECT COLUMN_NAME, DATA_TYPE, VALUE, FREQUENCY_COUNT, FREQUENCY_PERCENT, FREQUENCY_RANK, "
            f"PROFILED_ROW_COUNT, PROFILED_NON_NULL_COUNT FROM (SELECT {_sql_string(name)} AS COLUMN_NAME, "
            f"{_sql_string(canonical_type)} AS DATA_TYPE, CONVERT(varchar(max), {column}) AS VALUE, COUNT_BIG(*) AS FREQUENCY_COUNT, "
            f"CAST(ROUND(100.0 * COUNT_BIG(*) / NULLIF(SUM(COUNT_BIG(*)) OVER (), 0), 3) AS float) AS FREQUENCY_PERCENT, "
            f"ROW_NUMBER() OVER (ORDER BY COUNT_BIG(*) DESC, CASE WHEN {column} IS NULL THEN 0 ELSE 1 END, CONVERT(varchar(max), {column})) AS FREQUENCY_RANK, "
            f"SUM(COUNT_BIG(*)) OVER () AS PROFILED_ROW_COUNT, SUM(COUNT_BIG({column})) OVER () AS PROFILED_NON_NULL_COUNT "
            f"FROM {source} GROUP BY {column}) AS ranked {limit}"
        )
    return "\nUNION ALL\n".join(branches)


@ExecutionTiming.activity("Warehouse profile calculations")
def _warehouse_profile_dataframes(identity, *, grain_only=False, spark_session, context, frequency_columns, threshold_percent, top_n, metrics=None, profiling_mode="full"):
    """Calculate compact canonical profile outputs in Fabric Warehouse."""
    from fabricops_kit.pipeline.shared import FREQUENCY_PROFILE_COLUMNS, PROFILE_DATAFRAME_COLUMNS

    io_context = {**(context or {}), "_fabricops_suppress_io_log": True}
    all_columns = _warehouse_columns(identity, spark_session=spark_session, context=io_context)
    profile_columns = [
        column for column in all_columns
        if column[0] not in _PROFILE_EXCLUDED_NAMES and column[0].casefold() not in STANDARD_AUDIT_COLUMNS
        and not any(column[0].startswith(prefix) for prefix in _PROFILE_EXCLUDED_PREFIXES)
    ]
    if not profile_columns:
        raise ValueError("No eligible non-technical columns found for metadata profiling.")
    if grain_only and any(col[2] not in _WAREHOUSE_NON_SCALAR_TYPES for col in all_columns):
        return None, None, all_columns
    wide_profile = read_warehouse_query(
        _warehouse_statistical_query(identity, profile_columns, profiling_mode=profiling_mode),
        store=str(identity["store"]), context={**(io_context or {}), "_spark_session": spark_session},
    )
    profile = _compact_profile(wide_profile.collect(), profile_columns, spark_session=spark_session,
                               profiling_mode=profiling_mode, metrics=metrics)
    if frequency_columns is None:
        scalar = {name for name, _canonical, sql_type in profile_columns if sql_type not in _WAREHOUSE_NON_SCALAR_TYPES}
        selected = _automatic_frequency_columns(
            (metrics or {}).get("compact_rows") or profile, scalar_columns=list(scalar), threshold_percent=threshold_percent
        )
    else:
        selected = list(frequency_columns)
        available = {name for name, _canonical, _sql_type in all_columns}
        missing = [name for name in selected if name not in available]
        if missing:
            raise ValueError(f"Requested columns do not exist: {', '.join(missing)}")
    timing = ExecutionTiming.current()
    if timing is not None and timing.parent is not None and timing.parent.name == "Frequency profiling":
        timing.workload = {"columns": len(selected), "column_label": "columns selected"}
    frequency = None
    if selected:
        selected_set = set(selected)
        selected_metadata = [column for column in all_columns if column[0] in selected_set]
        frequency = read_warehouse_query(
            _warehouse_frequency_query(identity, selected_metadata, top_n=top_n),
            store=str(identity["store"]), context={**(io_context or {}), "_spark_session": spark_session},
        ).select(*FREQUENCY_PROFILE_COLUMNS)
    return profile, frequency, all_columns


def _key_candidate_evidence(
    candidates: Sequence[Mapping[str, Any]], *, evaluated: bool = True,
    max_columns: int = _KEY_CANDIDATE_MAX_SIZE, scope=None
) -> dict[str, Any]:
    """Return one explicit table-level key-discovery evidence envelope."""
    values = [dict(candidate) for candidate in candidates]
    return {
        "status": "resolved" if values else ("unresolved" if evaluated else "not_evaluated"),
        "max_combination_width": max_columns if evaluated else 0,
        "candidates": values,
        **(scope or {}),
    }


def _key_candidate_payload(columns: Sequence[str], *, row_count: int) -> dict[str, Any]:
    """Return one deterministic proven key-candidate evidence record."""
    return {
        "columns": [str(column) for column in columns],
        "column_count": len(columns),
        "row_count": int(row_count),
        "distinct_count": int(row_count),
        "uniqueness_percent": 100.0,
        "null_count": 0,
    }


def _possible_grain_keys(rows, size, row_count):
    """Yield candidates in discovery order using only exact null-free counts."""
    # A constant cannot improve a smaller key. Singles were already checked.
    varying = [row for row in rows if row["distinct_count"] > 1]
    # Both backends sort by descending cardinality. If even the strongest
    # group falls short, avoid enumerating the entire width on the driver.
    if size > len(varying):
        return
    for index, group in enumerate(combinations(varying, size)):
        upper = 1
        for row in group:
            upper = min(row_count, upper * row["distinct_count"])
        if upper == row_count:
            yield tuple(row["column_name"] for row in group)
        elif index == 0:
            return


@ExecutionTiming.activity("Grain discovery", action=True)
def _spark_profile_key_candidates(
    dataframe: Any, statistical_profile: Any, *, metrics=None, pinned_rows=None,
    max_columns: int = _KEY_CANDIDATE_MAX_SIZE, max_candidates: int = _KEY_CANDIDATE_MAX_RESULTS
) -> list[dict[str, Any]]:
    """Discover the smallest null-free unique keys from all scalar Spark columns."""
    del statistical_profile
    from pyspark.sql import functions as F
    from pyspark.sql.types import ArrayType, MapType, StructType

    fields = [
        field for field in dataframe.schema.fields
        if not isinstance(field.dataType, ArrayType | MapType | StructType)
    ]
    if not fields:
        if metrics is not None and metrics.get("row_count") is None:
            metrics["row_count"] = dataframe.count()
        return []

    timing = ExecutionTiming.current()
    if pinned_rows and len(fields) == len(pinned_rows) and all(
        row["PROFILING_MODE"] == "full" and row["DISTINCT_COUNT"] is not None
        and (row["COLUMN_NAME"], row["DATA_TYPE"]) == (field.name, field.dataType.simpleString())
        for field, row in zip(fields, pinned_rows)
    ):
        values = {"__ROW_COUNT": pinned_rows[0]["ROW_COUNT"]}
        for index, row in enumerate(pinned_rows):
            values[f"C{index}_NON_NULL_COUNT"] = row["NON_NULL_COUNT"]
            values[f"C{index}_DISTINCT_COUNT"] = row["DISTINCT_COUNT"]
    else:
        expressions = [F.count(F.lit(1)).cast("long").alias("__ROW_COUNT")]
        for index, field in enumerate(fields):
            column = F.col(f"`{field.name.replace('`', '``')}`")
            expressions.extend([
                F.count(column).cast("long").alias(f"C{index}_NON_NULL_COUNT"),
                F.count_distinct(column).cast("long").alias(f"C{index}_DISTINCT_COUNT"),
            ])
        if timing is not None:
            timing.counts["statistical_aggregate_actions"] = 1
        values = dataframe.agg(*expressions).first()
    if values is None:
        return []
    row_count = int(values["__ROW_COUNT"] or 0)
    if timing is not None:
        timing.workload = {"rows": row_count, "columns": len(fields)}
    if metrics is not None:
        metrics["row_count"] = row_count
    if row_count <= 0:
        return []

    rows = [
        {
            "column_name": field.name,
            "row_count": row_count,
            "distinct_count": int(values[f"C{index}_DISTINCT_COUNT"] or 0),
        }
        for index, field in enumerate(fields)
        if int(values[f"C{index}_NON_NULL_COUNT"] or 0) == row_count
    ]
    rows.sort(
        key=lambda item: (
            -int(item["distinct_count"]),
            str(item["column_name"]).casefold(),
        )
    )
    singles = [
        _key_candidate_payload([row["column_name"]], row_count=row_count)
        for row in rows
        if int(row["distinct_count"]) == row_count
    ]
    if singles:
        return singles[:max_candidates]

    for size in range(2, min(max_columns, len(rows)) + 1):
        matches = []
        candidates = _possible_grain_keys(rows, size, row_count)
        # Preserve early exit for the strongest candidate. Bound later exact
        # checks to four sets per aggregate to limit distinct-state expansion.
        batch = list(islice(candidates, 1))
        while batch:
            if timing is not None:
                timing.counts["candidate_check_actions"] = timing.counts.get("candidate_check_actions", 0) + 1
                timing.counts["candidate_sets_checked"] = timing.counts.get("candidate_sets_checked", 0) + len(batch)
            if len(batch) == 1:
                counts = [int(dataframe.select(*[F.col("`" + name.replace("`", "``") + "`")
                                               for name in batch[0]]).dropDuplicates().count())]
            else:
                distinct = dataframe.agg(*[
                    F.count_distinct(F.struct(*[F.col("`" + name.replace("`", "``") + "`") for name in columns]))
                        .alias(f"candidate_{index}") for index, columns in enumerate(batch)
                ]).first()
                counts = [int(distinct[f"candidate_{index}"]) for index in range(len(batch))]
            for columns, distinct_count in zip(batch, counts):
                if distinct_count == row_count:
                    matches.append(_key_candidate_payload(columns, row_count=row_count))
                    if len(matches) >= max_candidates:
                        break
            if len(matches) >= max_candidates:
                break
            batch = list(islice(candidates, 4))
        if matches:
            return matches
    return []


@ExecutionTiming.activity("Grain discovery", action=True)
def _warehouse_profile_key_candidates(
    identity: Mapping[str, Any],
    statistical_profile: Any,
    *,
    spark_session: Any,
    context: dict[str, Any],
    warehouse_columns: Sequence[tuple[str, str, str]] | None = None, metrics=None,
    max_columns: int = _KEY_CANDIDATE_MAX_SIZE,
    max_candidates: int = _KEY_CANDIDATE_MAX_RESULTS,
) -> list[dict[str, Any]]:
    """Discover the smallest null-free unique keys from all scalar Warehouse columns."""
    del statistical_profile
    discovered_columns = (
        list(warehouse_columns)
        if warehouse_columns is not None
        else _warehouse_columns(
            identity,
            spark_session=spark_session,
            context={**(context or {}), "_fabricops_suppress_io_log": True},
        )
    )
    all_columns = [
        column for column in discovered_columns
        if column[2] not in _WAREHOUSE_NON_SCALAR_TYPES
    ]
    if not all_columns:
        return []

    source = (
        f"{_sql_identifier(str(identity['schema']))}."
        f"{_sql_identifier(str(identity['table_name']))}"
    )
    expressions = ["COUNT_BIG(*) AS ROW_COUNT"]
    for index, (name, _canonical_type, _sql_type) in enumerate(all_columns):
        column = _sql_identifier(name)
        expressions.extend([
            f"COUNT_BIG({column}) AS C{index}_NON_NULL_COUNT",
            f"COUNT_BIG(DISTINCT {column}) AS C{index}_DISTINCT_COUNT",
        ])
    evidence_query = "SELECT " + ", ".join(expressions) + f" FROM {source}"
    io_context = {**(context or {}), "_fabricops_suppress_io_log": True}
    values = read_warehouse_query(
        evidence_query,
        store=str(identity["store"]),
        context={**(io_context or {}), "_spark_session": spark_session},
    ).collect()
    if len(values) != 1:
        raise RuntimeError("Warehouse Grain discovery requires exactly one aggregate row.")
    mapped = (
        values[0].asDict(recursive=True)
        if hasattr(values[0], "asDict")
        else dict(values[0])
    )
    normalized = {str(key).upper(): value for key, value in mapped.items()}
    required = ["ROW_COUNT", *(f"C{i}_{metric}" for i in range(len(all_columns))
                               for metric in ("NON_NULL_COUNT", "DISTINCT_COUNT"))]
    if any(normalized.get(key) is None for key in required):
        raise RuntimeError("Warehouse Grain discovery requires complete exact counts.")
    row_count = int(normalized["ROW_COUNT"])
    if metrics is not None:
        metrics["row_count"] = row_count
    timing = ExecutionTiming.current()
    if timing is not None:
        timing.workload = {"rows": row_count, "columns": len(all_columns), "scope": "full_table"}
    if row_count <= 0:
        return []

    rows = [
        {
            "column_name": name,
            "row_count": row_count,
            "distinct_count": int(normalized.get(f"C{index}_DISTINCT_COUNT") or 0),
        }
        for index, (name, _canonical_type, _sql_type) in enumerate(all_columns)
        if int(normalized.get(f"C{index}_NON_NULL_COUNT") or 0) == row_count
    ]
    rows.sort(
        key=lambda item: (
            -int(item["distinct_count"]),
            str(item["column_name"]).casefold(),
        )
    )
    singles = [
        _key_candidate_payload([row["column_name"]], row_count=row_count)
        for row in rows
        if int(row["distinct_count"]) == row_count
    ]
    if singles:
        return singles[:max_candidates]

    for size in range(2, min(max_columns, len(rows)) + 1):
        matches = []
        for columns in _possible_grain_keys(rows, size, row_count):
            projected = ", ".join(_sql_identifier(column) for column in columns)
            query = (
                "SELECT COUNT_BIG(*) AS DISTINCT_COUNT FROM "
                f"(SELECT DISTINCT {projected} FROM {source}) AS fabricops_key_candidate"
            )
            values = read_warehouse_query(
                query,
                store=str(identity["store"]),
                context={**(io_context or {}), "_spark_session": spark_session},
            ).collect()
            if values:
                value = values[0]
                mapped = value.asDict(recursive=True) if hasattr(value, "asDict") else dict(value)
                distinct_count = int(
                    next(
                        (item for key, item in mapped.items() if str(key).upper() == "DISTINCT_COUNT"),
                        0,
                    ) or 0
                )
                if distinct_count == row_count:
                    matches.append(_key_candidate_payload(columns, row_count=row_count))
                    if len(matches) >= max_candidates:
                        break
        if matches:
            return matches
    return []


def _scalar_frequency_columns(df, candidate_columns: Sequence[str]) -> list[str]:
    """Return candidate columns whose Spark types are scalar frequency types."""
    from pyspark.sql.types import ArrayType, BinaryType, MapType, StructType

    fields = {field.name: field for field in df.schema.fields}
    return [
        name
        for name in candidate_columns
        if name in fields and not isinstance(fields[name].dataType, ArrayType | MapType | StructType | BinaryType)
    ]


def _automatic_frequency_columns(
    profile_df, *, scalar_columns: Sequence[str], threshold_percent: float | None
) -> list[str]:
    """Return automatic scalar columns that pass the frequency cardinality guard."""
    from pyspark.sql import functions as F

    if isinstance(profile_df, tuple):
        scalar = set(scalar_columns)
        selected = []
        for row in profile_df:
            count = row["NON_NULL_COUNT"]
            if not count or row["COLUMN_NAME"] not in scalar:
                continue
            distinct = row["DISTINCT_COUNT"]
            if distinct is None and row["DISTINCT_RANGE"]:
                distinct = int(row["DISTINCT_RANGE"].split("–")[1].replace(",", ""))
            if threshold_percent is None or (distinct is not None and float(distinct) / float(count) * 100 <= threshold_percent):
                selected.append(row["COLUMN_NAME"])
        return selected

    non_null_count = F.col("NON_NULL_COUNT").cast("double")
    distinct_count = F.col("DISTINCT_COUNT").cast("double")
    if "DISTINCT_RANGE" in profile_df.columns:
        # Automatic selection is opt-in. Use the upper end for a conservative filter.
        upper = F.regexp_replace(F.split(F.col("DISTINCT_RANGE"), "–").getItem(1), ",", "").cast("double")
        distinct_count = F.coalesce(distinct_count, upper)
    raw_cardinality_percent = (distinct_count / non_null_count) * 100
    eligible = profile_df.where(F.col("COLUMN_NAME").isin(list(scalar_columns))).where(
        F.col("NON_NULL_COUNT").cast("long") > 0
    )
    if threshold_percent is not None:
        eligible = eligible.where(raw_cardinality_percent <= F.lit(float(threshold_percent)))
    return [row.COLUMN_NAME for row in eligible.select("COLUMN_NAME").collect()]


def _selected_frequency_columns(
    source_df, profile_df, frequency_columns: Sequence[str] | None, threshold_percent: float | None
) -> list[str]:
    """Return explicitly requested or automatically eligible frequency columns."""
    if frequency_columns is not None:
        return list(frequency_columns)
    scalar_columns = _scalar_frequency_columns(source_df, source_df.columns)
    return _automatic_frequency_columns(profile_df, scalar_columns=scalar_columns, threshold_percent=threshold_percent)


def _audit_literal_columns(*, config: Any, active_workspace_id: str, runtime_context: dict[str, Any]) -> dict[str, Any]:
    """Return Spark literals for the canonical runtime audit field set."""
    from pyspark.sql import functions as F

    audit = build_runtime_audit_fields(config=config, active_workspace_id=active_workspace_id, runtime_context=runtime_context)
    return {
        "_committed_by": F.lit(audit["_committed_by"]).cast("string"),
        "_committed_at": F.lit(audit["_committed_at"]).cast("timestamp_ltz"),
        "_workspace_id": F.lit(audit["_workspace_id"]).cast("string"),
        "_workspace_name": F.lit(audit["_workspace_name"]).cast("string"),
        "_notebook_id": F.lit(audit["_notebook_id"]).cast("string"),
        "_notebook_name": F.lit(audit["_notebook_name"]).cast("string"),
        "_metadata_lakehouse_name": F.lit(audit["_metadata_lakehouse_name"]).cast("string"),
        "_activity_id": F.lit(audit["_activity_id"]).cast("string"),
    }


def _canonical_profiled_dataframe(
    profile_df,
    *,
    config: Any,
    active_workspace_id: str,
    runtime_context: dict[str, Any],
    workspace_id: str,
    table_id: str,
    profile_snapshot_id: str,
    asset_type: str = "TABLE",
):
    """Map statistical profiler output to the normalized Profile schema."""
    from pyspark.sql import functions as F
    from pyspark.sql import types as T

    column_id_udf = F.udf(lambda column_name: build_column_id(table_id, column_name), T.StringType())
    profile_id_udf = F.udf(
        lambda column_name: str(uuid5(NAMESPACE_URL, f"{profile_snapshot_id}|{build_column_id(table_id, column_name)}")),
        T.StringType(),
    )
    audit_columns = _audit_literal_columns(config=config, active_workspace_id=active_workspace_id, runtime_context=runtime_context)
    base = profile_df.select(
        F.col("COLUMN_NAME").alias("_column_name"),
        F.col("DATA_TYPE").alias("data_type"),
        F.col("ROW_COUNT").cast("long").alias("row_count"),
        F.col("NON_NULL_COUNT").cast("long").alias("non_null_count"),
        F.col("NULL_COUNT").cast("long").alias("null_count"),
        F.col("NULL_PERCENT").cast("double").alias("null_percent"),
        F.col("DISTINCT_COUNT").cast("long").alias("distinct_count"),
        F.col("DISTINCT_METHOD").alias("distinct_method"),
        F.col("DISTINCT_RANGE").alias("distinct_range"),
        F.col("PROFILING_MODE").alias("profiling_mode"),
        F.col("DISTINCT_PERCENT").cast("double").alias("distinct_percent"),
        F.col("MEAN").cast("double").alias("mean_value"),
        F.col("STDDEV").cast("double").alias("stddev_value"),
        F.col("MIN_VALUE").cast("string").alias("min_value"),
        F.lit(None).cast("double").alias("percentile_25_value"),
        F.lit(None).cast("double").alias("median_value"),
        F.lit(None).cast("double").alias("percentile_75_value"),
        F.col("MAX_VALUE").cast("string").alias("max_value"),
    )
    return base.select(
        F.lit(asset_type).alias("asset_type"),
        F.lit(runtime_context.get("_profile_run_id")).cast("string").alias("run_id"),
        F.lit(runtime_context.get("_profile_role")).cast("string").alias("pipeline_role"),
        profile_id_udf(F.col("_column_name")).alias("profile_id"),
        F.lit(profile_snapshot_id).cast("string").alias("profile_snapshot_id"),
        F.lit(table_id).cast("string").alias("table_id"),
        column_id_udf(F.col("_column_name")).alias("column_id"),
        F.lit(workspace_id).cast("string").alias("asset_workspace_id"),
        F.col("data_type").cast("string"),
        F.lit(str(runtime_context.get("table_name") or "")).cast("string").alias("table_name"),
        F.col("_column_name").cast("string").alias("column_name"),
        F.lit((runtime_context.get("_profile_scope") or {}).get("profile_scope", "full_table")).alias("profile_scope"),
        F.lit((runtime_context.get("_profile_scope") or {}).get("profiling_max_rows")).cast("long").alias("profiling_max_rows"),
        "row_count",
        "non_null_count",
        "null_count",
        "null_percent",
        "profiling_mode", "distinct_method", "distinct_range",
        "distinct_count",
        "distinct_percent",
        "mean_value",
        "stddev_value",
        "min_value",
        "percentile_25_value",
        "median_value",
        "percentile_75_value",
        "max_value",
        *[column.alias(name) for name, column in audit_columns.items()],
    ).select(*PROFILED_COLUMNS)


def _frequency_metadata_dataframe(
    frequency_df,
    *,
    profiled_df,
    table_id: str,
    config: Any,
    active_workspace_id: str,
    runtime_context: dict[str, Any],
):
    """Map flattened frequency output to the same logical column profile."""
    from pyspark.sql import functions as F
    from pyspark.sql import types as T

    column_id_udf = F.udf(lambda column_name: build_column_id(table_id, column_name), T.StringType())
    identities = profiled_df.select(
        "column_id", "column_name", "table_id", "table_name", "data_type",
        "asset_workspace_id", "profile_id", "profile_snapshot_id", "asset_type", "run_id", "pipeline_role",
    )
    source = frequency_df.withColumn("_column_id", column_id_udf(F.col("COLUMN_NAME")))
    joined = source.join(
        identities,
        (F.col("_column_id") == identities.column_id)
        & (frequency_df.DATA_TYPE == identities.data_type),
        "inner",
    )
    audit_columns = _audit_literal_columns(config=config, active_workspace_id=active_workspace_id, runtime_context=runtime_context)
    frequency_id_udf = F.udf(
        lambda profile_id, rank: str(uuid5(NAMESPACE_URL, f"{profile_id}|{rank}")),
        T.StringType(),
    )
    return joined.select(
        identities.asset_type, identities.run_id, identities.pipeline_role,
        frequency_id_udf(identities.profile_id, F.col("FREQUENCY_RANK")).alias("frequency_id"),
        identities.profile_id.cast("string").alias("profile_id"),
        identities.profile_snapshot_id.cast("string").alias("profile_snapshot_id"),
        identities.table_id.cast("string").alias("table_id"),
        identities.column_id.cast("string").alias("column_id"),
        identities.table_name.cast("string").alias("table_name"),
        identities.column_name.cast("string").alias("column_name"),
        identities.data_type.cast("string").alias("data_type"),
        identities.asset_workspace_id.cast("string").alias("asset_workspace_id"),
        F.lit((runtime_context.get("_profile_scope") or {}).get("profile_scope", "full_table")).alias("profile_scope"),
        F.lit((runtime_context.get("_profile_scope") or {}).get("profiling_max_rows")).cast("long").alias("profiling_max_rows"),
        F.col("VALUE").cast("string").alias("value"),
        F.col("FREQUENCY_COUNT").cast("long").alias("frequency_count"),
        F.col("FREQUENCY_PERCENT").cast("double").alias("frequency_percent"),
        F.col("FREQUENCY_RANK").cast("integer").alias("frequency_rank"),
        F.col("PROFILED_ROW_COUNT").cast("long").alias("profiled_row_count"),
        F.col("PROFILED_NON_NULL_COUNT").cast("long").alias("profiled_non_null_count"),
        *[column.alias(name) for name, column in audit_columns.items()],
    ).select(*PROFILED_FREQUENCY_COLUMNS)


def _replace_snapshot_rows(
    *, dataframe: Any, table_name: str, row_id: str, config: Any, active_workspace_id: str, spark_session: Any,
    materialized_snapshot: tuple[str, int] | None = None,
) -> None:
    """Atomically replace one snapshot's rows using their deterministic row identities."""
    try:
        from delta.tables import DeltaTable
    except Exception as exc:  # pragma: no cover - depends on Fabric/Delta runtime
        raise RuntimeError(f"Delta Lake support is required for replacement {table_name} writes.") from exc
    _store, _table_value, _schema_value, path = resolve_configured_lakehouse_table(
        "Metadata", table_name, metadata_table_physical_schema(config, table_name),
        context={"config": config, "scope_workspace_id": active_workspace_id},
    )
    validate_metadata_merge(table_name, dataframe, path)
    if materialized_snapshot is not None:
        snapshot_id, columns = materialized_snapshot
        if not columns:
            return
    else:
        snapshot = dataframe.select("profile_snapshot_id").first()
        if snapshot is None:
            return
        snapshot_id = snapshot["profile_snapshot_id"]
    snapshot_id = str(snapshot_id).replace("'", "''")
    (
        retry_delta_metadata(lambda: DeltaTable.forPath(spark_session, path)
        .alias("target")
        .merge(dataframe.alias("source"), f"target.{row_id} = source.{row_id}")
        .whenMatchedUpdate(set={name: f"source.{name}" for name in dataframe.columns})
        .whenNotMatchedInsert(values={name: f"source.{name}" for name in dataframe.columns})
        .whenNotMatchedBySourceDelete(
            condition=f"target.profile_snapshot_id = '{snapshot_id}'"
        )
        .execute())
    )


def _replace_frequency_rows(
    *, frequency_df: Any | None, profiled_df: Any, config: Any, active_workspace_id: str, spark_session: Any
) -> None:
    """Replace flattened Frequency rows only for the current profiling snapshot."""
    if frequency_df is not None:
        _replace_snapshot_rows(
            dataframe=frequency_df, table_name=PROFILED_FREQUENCY_TABLE,
            row_id="frequency_id", config=config, active_workspace_id=active_workspace_id, spark_session=spark_session,
        )
        return
    try:
        from delta.tables import DeltaTable
    except Exception as exc:  # pragma: no cover - depends on Fabric/Delta runtime
        raise RuntimeError(
            "Delta Lake support is required for replacement METADATA_DATA_PROFILED_FREQUENCY writes."
        ) from exc
    _store, _table_value, _schema_value, path = resolve_configured_lakehouse_table(
        "Metadata",
        PROFILED_FREQUENCY_TABLE,
        metadata_table_physical_schema(config, PROFILED_FREQUENCY_TABLE),
        context={"config": config, "scope_workspace_id": active_workspace_id},
    )
    snapshots = profiled_df.select("profile_snapshot_id").dropDuplicates()
    (retry_delta_metadata(lambda: DeltaTable.forPath(spark_session, path).alias("target")
     .merge(snapshots.alias("source"), "target.profile_snapshot_id = source.profile_snapshot_id")
     .whenMatchedDelete().execute()))


def _delete_profile_snapshot(
    *, profiled_df: Any, config: Any, active_workspace_id: str, spark_session: Any
) -> None:
    """Remove an uncommitted snapshot, deleting summary rows before orphan frequencies."""
    from delta.tables import DeltaTable

    snapshots = profiled_df.select("profile_snapshot_id").dropDuplicates()
    for table_name in (PROFILED_TABLE, PROFILED_FREQUENCY_TABLE):
        _store, _table_value, _schema_value, path = resolve_configured_lakehouse_table(
            "Metadata", table_name, metadata_table_physical_schema(config, table_name),
            context={"config": config, "scope_workspace_id": active_workspace_id},
        )
        (retry_delta_metadata(lambda: DeltaTable.forPath(spark_session, path).alias("target")
         .merge(snapshots.alias("source"), "target.profile_snapshot_id = source.profile_snapshot_id")
         .whenMatchedDelete().execute()))


def _stage_catalogue_profile_retry(*, catalogue_asset, context, spark_session) -> bool:
    """Validate or register the physical parent before replacing a profile snapshot."""
    from delta.tables import DeltaTable
    from pyspark.sql import functions as F

    config = context["config"]
    workspace_id, table_id = catalogue_asset["asset_workspace_id"], catalogue_asset["table_id"]
    _, _, _, path = resolve_configured_lakehouse_table(
        "Metadata", CATALOGUE_TABLE, metadata_table_physical_schema(config, CATALOGUE_TABLE),
        context=context,
    )
    key = ((F.col("asset_type") == "TABLE") & (F.col("asset_workspace_id") == workspace_id)
           & (F.col("table_id") == table_id))
    target = DeltaTable.forPath(spark_session, path)
    existing = target.toDF().where(key).select("item_id", "is_active", "_activity_id").limit(2).collect()
    if len(existing) > 1:
        raise ValueError(f"Profiling requires one Catalogue parent for {table_id!r} in {workspace_id!r}.")
    if not existing or existing[0]["is_active"] is False:
        merge_catalogue_assets([catalogue_asset], context=context, spark_session=spark_session)
        return False
    item = existing[0]["item_id"]
    if item and item.lower() != catalogue_asset["item_id"].lower():
        raise ValueError(f"Profiling Catalogue item disagrees with the resolved store for {table_id!r}.")
    activity_id = catalogue_asset["_activity_id"]
    if existing[0]["_activity_id"] != activity_id:
        return False

    retry_delta_metadata(lambda: DeltaTable.forPath(spark_session, path).update(
        condition=key & (F.col("_activity_id") == activity_id),
        set={"last_profiled_at": F.lit(None).cast("timestamp")},
    ))
    return True


def _profile_snapshot_id(*, config: Any, active_workspace_id: str, context: dict[str, Any], table_id: str) -> str:
    """Return the stable snapshot identity for one table and Fabric activity."""
    if context.get("_profile_snapshot_id"):
        return str(context["_profile_snapshot_id"])
    activity_id = build_runtime_audit_fields(
        config=config, active_workspace_id=active_workspace_id, runtime_context=context
    )["_activity_id"]
    return str(uuid5(NAMESPACE_URL, f"fabricops-profile|{active_workspace_id}|{table_id}|{activity_id}"))


def _catalogue_columns(table_id, fields):
    """Build the current schema while retaining the established column ID algorithm."""
    if fields is None:
        return None
    return [{"column_id": build_column_id(table_id, name), "column_name": name, "data_type": dtype}
            for name, dtype in fields]


def table_catalogue_observation(identity, *, context, dataframe=None, fields=None, audit=None):
    """Build a physical TABLE registration with optional full schema observation."""
    config, scope, runtime = resolve_fabric_context(context=context)
    if audit is None:
        audit = build_pipeline_audit_fields(config=config, active_workspace_id=scope, runtime_context=runtime)
    store = get_store(config, scope, identity["store"])
    workspace = store.workspace_id.lower()
    if fields is None and getattr(getattr(dataframe, "schema", None), "fields", None) is not None:
        fields = [(field.name, field.dataType.simpleString()) for field in dataframe.schema.fields]
    return {
        "asset_type": "TABLE", "asset_workspace_id": workspace,
        "asset_workspace_name": resolve_asset_workspace_name(workspace, context=runtime,
            configured_name=getattr(store, "workspace_name", None), allow_id_fallback=True), "item_id": store.item_id,
        "table_id": identity["table_id"], "store_type": identity.get("store_kind") or identity["store_type"],
        "layer": identity["store"], "schema_name": identity.get("schema"), "table_name": identity["table_name"],
        "columns_json": _catalogue_columns(identity["table_id"], fields),
        "first_observed_at": audit["_committed_at"] if fields is not None else None,
        "last_observed_at": audit["_committed_at"] if fields is not None else None,
        "is_active": True, **audit,
    }


def record_table_observation(row, *, context, spark_session):
    """Queue observational Read metadata; standalone reads publish immediately."""
    plan = context.get("execution_plan")
    if plan is None or _PIPELINE_OPERATION.get() is not plan:
        merge_catalogue_assets([row], context=context, spark_session=spark_session)
        return
    key = (row["asset_workspace_id"], row["table_id"], row["asset_type"])
    from copy import deepcopy
    pending = plan.evidence.setdefault("pending_table_observations", {})
    previous = pending.get(key, {})
    if (previous.get("item_id") and row.get("item_id")
            and str(previous["item_id"]).lower() != str(row["item_id"]).lower()):
        raise ValueError("Catalogue asset key is already registered to a different Fabric item")
    observation = deepcopy(row)
    first = previous.get("first_observed_at")
    if first is not None:
        current = observation.get("first_observed_at")
        observation["first_observed_at"] = min(first, current) if current is not None else first
    old_observed, new_observed = previous.get("last_observed_at"), observation.get("last_observed_at")
    if previous.get("columns_json") is not None and (observation.get("columns_json") is None
            or new_observed is None or old_observed is not None and old_observed > new_observed):
        observation["columns_json"] = deepcopy(previous["columns_json"])
    if old_observed is not None:
        observation["last_observed_at"] = max(old_observed, new_observed) if new_observed is not None else old_observed
    pending[key] = observation


@ExecutionTiming.activity("Catalogue metadata finalization", action="Recording run and table details")
def sync_pipeline_catalogue(plan, *, spark_session=None):
    """Publish queued observations after Run commit; retry without replaying business IO."""
    pending = plan.evidence.get("pending_table_observations", {})
    if not pending or not plan.permits_persistence:
        return
    try:
        # Builders supply identical fields; one MERGE covers every observed table.
        merge_catalogue_assets(list(pending.values()), context=plan.runtime_context,
            spark_session=get_spark_session(spark_session, context=plan.runtime_context), observations_only=True)
    except Exception as exc:
        plan.evidence["catalogue_projection"] = {"status": "failed", "error_type": type(exc).__name__}
        error = RuntimeError("Run is committed, but Catalogue observations were not confirmed. "
                             "Retry finalize_pipeline(pipeline); do not replay business Writes.")
        error.run_id = plan.plan_id
        error.failed_stage = "Catalogue finalization"
        error.published = any(op.get("publication_status") == "published"
                              for op in plan.evidence.get("final_result", {}).get("operations", []))
        raise error from exc
    plan.evidence["catalogue_projection"] = {"status": "published", "row_count": len(pending)}
    pending.clear()


@ExecutionTiming.activity("Catalogue metadata", action='Recording run and table details')
def merge_catalogue_assets(rows, *, context, spark_session, observations_only=False):
    """Merge one homogeneous batch, preserving schema and newer observations."""
    config = context["config"]
    schema = metadata_table_schema_registry()[CATALOGUE_TABLE]
    rows = [dict(row) for row in rows]
    if not rows:
        return
    plan = context.get("execution_plan")
    pending = plan.evidence.get("pending_table_observations", {}) if plan is not None else {}
    for item in rows:
        key = tuple(item.get(name) for name in ("asset_workspace_id", "table_id", "asset_type"))
        previous = pending.get(key) or {}
        if (previous.get("item_id") and item.get("item_id")
                and str(previous["item_id"]).lower() != str(item["item_id"]).lower()):
            raise ValueError("Catalogue asset key is already registered to a different Fabric item")
        first, observed = previous.get("first_observed_at"), item.get("first_observed_at")
        if isinstance(first, datetime) and isinstance(observed, datetime):
            item["first_observed_at"] = min(first, observed)
    row = rows[0]
    if any(set(item) != set(row) for item in rows):
        raise ValueError("Catalogue batches require the same fields for every asset.")
    physical = [encode_metadata_row(CATALOGUE_TABLE, item) for item in rows]
    from delta.tables import DeltaTable

    source = spark_session.createDataFrame(physical, schema=schema)
    if len(physical) == 1:
        source = source.coalesce(1)
    _, _, _, path = resolve_configured_lakehouse_table(
        "Metadata", CATALOGUE_TABLE, metadata_table_physical_schema(config, CATALOGUE_TABLE), context=context,
    )
    validate_metadata_merge(CATALOGUE_TABLE, physical, path, spark_session=spark_session)
    updates = {name: f"source.{name}" for name in row
               if name not in {"asset_workspace_id", "table_id", "asset_type", "first_observed_at", "first_profiled_at"}}
    if "asset_workspace_name" in row:
        updates["asset_workspace_name"] = (
            "CASE WHEN source.asset_workspace_name = source.asset_workspace_id "
            "AND target.asset_workspace_name IS NOT NULL "
            "AND target.asset_workspace_name <> target.asset_workspace_id "
            "THEN target.asset_workspace_name ELSE source.asset_workspace_name END"
        )
    if any(item.get("item_id") for item in rows):
        updates["item_id"] = (
            "CASE WHEN target.item_id IS NOT NULL AND lower(target.item_id) <> lower(source.item_id) "
            "THEN CAST(raise_error('Catalogue asset key is already registered to a different Fabric item') AS STRING) "
            "ELSE source.item_id END"
        )
    for name in ("first_observed_at", "first_profiled_at"):
        if name in row:
            updates[name] = f"coalesce(target.{name}, source.{name})"
    if "columns_json" in row:
        updates["columns_json"] = (
            "CASE WHEN source.columns_json IS NOT NULL AND "
            "(target.columns_json IS NULL OR target.last_observed_at IS NULL OR source.last_observed_at >= target.last_observed_at) "
            "THEN source.columns_json ELSE target.columns_json END"
        )
        updates["last_observed_at"] = "greatest(target.last_observed_at, source.last_observed_at)"
    if observations_only:
        # Observation freshness and profile/audit freshness are different clocks.
        # A newer profile-only update must not suppress a newly observed schema.
        for name, expression in list(updates.items()):
            if name in {"item_id", "columns_json", "last_observed_at", "first_observed_at", "first_profiled_at"}:
                continue
            fresh = "target._committed_at IS NULL OR source._committed_at >= target._committed_at"
            updates[name] = f"CASE WHEN {fresh} THEN {expression} ELSE target.`{name}` END"
    retry_delta_metadata(lambda: DeltaTable.forPath(spark_session, path).alias("target")
        .merge(source.alias("source"), "target.asset_workspace_id = source.asset_workspace_id "
               "AND target.table_id = source.table_id AND target.asset_type = source.asset_type")
        .whenMatchedUpdate(set=updates)
        .whenNotMatchedInsert(values={name: f"source.{name}" for name in schema.fieldNames()})
        .execute())

    plan = context.get("execution_plan")
    pending = plan.evidence.get("pending_table_observations", {}) if plan is not None else {}
    if not observations_only:
        for item in rows:
            key = tuple(item.get(name) for name in ("asset_workspace_id", "table_id", "asset_type"))
            previous = pending.get(key)
            old, new = (previous or {}).get("_committed_at"), item.get("_committed_at")
            if (previous and set(previous) <= set(item) and isinstance(old, datetime)
                    and isinstance(new, datetime) and new >= old):
                pending.pop(key)


@ExecutionTiming.activity("Profile calculation", action=True)
def execute_table_profile(
    *,
    dataframe=None,
    store: str | None = None,
    schema: str | None = None,
    table_name: str | None = None,
    table_id: str | None = None,
    relative_path: str | None = None,
    file_format: str | None = None,
    read_options: dict[str, Any] | None = None,
    grain_discovery_enabled: bool = False,
    grain_discovery_max_columns: int = 3,
    grain_discovery_max_candidates: int = 8,
    frequency_columns=None,
    frequency_enabled: bool = False, frequency_top_n: int | None = 5,
    frequency_max_distinct_percent: float | None = 80.0,
    context=None,
    spark_session=None,
    verbose: bool = True,
    activities=None,
    presentations=None,
    include_presentation: bool = True,
    data_sample_enabled: bool = False,
    profiling_mode: str | None = "full",
):
    """Profile a Spark DataFrame, a physical table, or a Lakehouse file selection."""
    for name, value in (
        ("grain_discovery_max_columns", grain_discovery_max_columns),
        ("grain_discovery_max_candidates", grain_discovery_max_candidates),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError(f"{name} must be a positive integer.")
    for name, value in (("grain_discovery_enabled", grain_discovery_enabled), ("frequency_enabled", frequency_enabled)):
        if not isinstance(value, bool):
            raise ValueError(f"{name} must be a boolean.")
    coordinates = (store, schema, table_name)
    file_requested = any(value is not None for value in (relative_path, file_format, read_options))
    if file_requested:
        if store is None or relative_path is None or file_format is None:
            raise ValueError("Provide store, relative_path, and file_format when profiling files.")
        if any(value is not None for value in (dataframe, schema, table_name, table_id)):
            raise ValueError("File profiling cannot be combined with a DataFrame or table identity.")
    has_coordinates = not file_requested and any(value is not None for value in coordinates)
    if table_id is not None and has_coordinates:
        raise ValueError("table_id cannot be combined with store, schema, or table_name.")
    if has_coordinates and (store is None or table_name is None):
        raise ValueError("Provide both store and table_name when using physical identity.")
    if dataframe is None and table_id is None and not has_coordinates and not file_requested:
        raise ValueError("Provide dataframe, table_id, or both store and table_name.")
    if frequency_max_distinct_percent is not None and (
        not math.isfinite(frequency_max_distinct_percent)
        or not 0.0 <= frequency_max_distinct_percent <= 100.0
    ):
        raise ValueError("frequency_max_distinct_percent must be finite and between 0.0 and 100.0 when supplied.")

    if type(data_sample_enabled) is not bool:
        raise ValueError("data_sample_enabled must be a boolean.")
    emit = print if verbose else lambda *args, **kwargs: None
    selected_activities = set(activities) if activities is not None else {"standard", *({"grain"} if grain_discovery_enabled else set()), *({"frequency"} if frequency_enabled else set())}
    if not selected_activities or selected_activities - {"standard", "grain", "frequency"}:
        raise ValueError("Select standard, grain or frequency profiling activities.")
    grain_discovery_enabled = "grain" in selected_activities
    frequency_enabled = "frequency" in selected_activities
    selected_frequency_columns = [] if not frequency_enabled else (None if frequency_columns is None else list(frequency_columns))
    if frequency_top_n is not None and frequency_top_n <= 0:
        raise ValueError("frequency_top_n must be greater than zero when supplied.")
    if activities is not None:
        profiling_mode = (context.get("_profile_scope") or {}).get("profiling_mode", profiling_mode)
    validate_pipeline_profiling({"profiling_mode": profiling_mode})
    if profiling_mode is None:
        if frequency_enabled or grain_discovery_enabled or data_sample_enabled:
            raise ValueError("Explicit profiling activities require an active profiling_mode.")
        return {"profiling_mode": None, "profile": None, "frequency_profile": None, "row_count": None, "status": "disabled"}
    spark_session = get_spark_session(spark_session, dataframe=dataframe, context=context)
    identity = None
    file_identity = None
    delta_version = None
    delta_table_id = None
    config = active_workspace_id = None
    warehouse_fields = None
    warehouse_physical = False
    profile_input_label = "supplied DataFrame"
    backend_label = "PySpark"

    if file_requested:
        _, _, context = resolve_fabric_context(context=context)
        file_identity = resolve_file_participant(
            store=store, relative_path=relative_path, file_format=file_format, read_options=read_options, context=context,
        )
        dataframe = read_file_participant(file_identity, context=context, spark_session=spark_session)["dataframe"]
        emit("FabricOps Profile")
        emit(f"1. File selection → {file_identity['logical_id']}")
        emit(f"2. Profiling backend → {backend_label}")
    elif table_id is not None or has_coordinates:
        config, active_workspace_id, context = resolve_fabric_context() if context is None else (context["config"], context["scope_workspace_id"], context)
        if table_id is not None:
            identity = resolve_catalogue_table_identity(config, active_workspace_id, table_id, spark_session=spark_session, context=context)
        else:
            identity = resolve_physical_table_identity(
                config, active_workspace_id, store=store, schema=schema, table_name=table_name
            )
        store_kind = str(identity.get("store_kind") or identity.get("store_type") or "").lower()
        if store_kind not in {"lakehouse", "warehouse"}:
            raise ValueError(f"Configured table has unsupported store kind {store_kind or '<blank>'!r}.")
        identity["store_kind"] = store_kind
        physical_identity = ".".join(
            str(value)
            for value in (identity.get("store"), identity.get("schema"), identity.get("table_name"))
            if value
        )
        # A scheduled sample and its statistics must share one verified Delta snapshot.
        pin_sample = (activities is not None and data_sample_enabled and "standard" in selected_activities
                      and store_kind == "lakehouse" and persistence_permitted(context)
                      and (context.get("_profile_scope") or {}).get("profile_scope") == "full_table")
        if dataframe is None or pin_sample:
            if store_kind == "lakehouse":
                options = {}
                if (activities is None or ("standard" in selected_activities
                        and (context.get("_profile_scope") or {}).get("profile_scope") == "full_table")):
                    try:
                        from delta.tables import DeltaTable

                        _, _, _, path = resolve_configured_lakehouse_table(
                            identity["store"], identity["table_name"], identity.get("schema"), context=context)
                        delta_table = DeltaTable.forPath(spark_session, path)
                        commit = delta_table.history(1).select("version").first()
                        delta_version = int(commit["version"])
                        options = {"versionAsOf": delta_version}
                        detail = delta_table.detail().select("id").first()
                        if detail is not None and isinstance(detail["id"], str):
                            delta_table_id = detail["id"]
                    except Exception:
                        # Profiling remains available when exact Delta provenance cannot be read.
                        pass
                if dataframe is None or options:
                    dataframe = read_lakehouse_table(table_id=str(identity["table_id"]),
                        context={**(context or {}), "_spark_session": spark_session}, **options)
                    profile_input_label = "complete persisted Lakehouse table"
                else:
                    profile_input_label = "supplied DataFrame"
            else:
                warehouse_physical = True
                backend_label = "Warehouse SQL pushdown"
                profile_input_label = "complete persisted Warehouse table"
        else:
            profile_input_label = "supplied DataFrame"

        emit("FabricOps Profile")
        emit(f"1. Table → {physical_identity}")
        emit(f"   Input → {profile_input_label}")
        emit(f"2. Profiling backend → {backend_label}")
    else:
        emit("FabricOps Profile")
        emit("1. Identity → DataFrame only; no governed table_id")
        emit("2. Profiling backend → PySpark")

    scope = dict((context or {}).get("_profile_scope") or {
        "profile_scope": "supplied_dataframe" if profile_input_label == "supplied DataFrame" else "full_table",
        "profiling_max_rows": None,
    })
    max_rows = scope["profiling_max_rows"]
    if activities is not None and max_rows is None and context.get("_profile_role") == "source" and profile_input_label == "supplied DataFrame":
        retain_checked_source(dataframe, context=context)
    if max_rows is not None:
        if warehouse_physical:
            dataframe = read_warehouse_query(
                f"SELECT TOP ({max_rows}) * FROM {_sql_identifier(identity['schema'])}.{_sql_identifier(identity['table_name'])}",
                store=identity["store"], context={**context, "_spark_session": spark_session})
            warehouse_physical = False
        dataframe = dataframe.limit(max_rows)
        if grain_discovery_enabled or frequency_enabled:
            dataframe = dataframe.cache()
    context = {**(context or {}), "_profile_scope": scope}
    try:
        profile_metrics = {"row_count": None, "compact_rows": None}
        grain_only = selected_activities == {"grain"} and identity is not None and persistence_permitted(context)
        profile_key_candidates: list[dict[str, Any]] = []
        if warehouse_physical:
            statistical_profile, frequency_profile, warehouse_columns = _warehouse_profile_dataframes(
                identity, spark_session=spark_session, context=context,
                frequency_columns=selected_frequency_columns, grain_only=grain_only,
                threshold_percent=frequency_max_distinct_percent, top_n=frequency_top_n, metrics=profile_metrics, profiling_mode=profiling_mode,
            )
            warehouse_fields = [(name, canonical) for name, canonical, _sql_type in warehouse_columns]
            if identity is not None and grain_discovery_enabled:
                profile_key_candidates = _warehouse_profile_key_candidates(
                    identity,
                    statistical_profile,
                    spark_session=spark_session,
                    context=context,
                    warehouse_columns=warehouse_columns, metrics=profile_metrics if grain_only else None,
                    max_columns=grain_discovery_max_columns,
                    max_candidates=grain_discovery_max_candidates,
                )
        else:
            statistical_profile = None
            if grain_only:
                if not resolve_profiled_columns(dataframe):
                    raise ValueError("No eligible non-technical columns found for metadata profiling.")
            else:
                statistical_profile = build_profile_dataframe(dataframe, profiling_mode=profiling_mode, metrics=profile_metrics)
            compact = profile_metrics["compact_rows"]
            # Only a complete versionAsOf read here pins the same physical input
            # across actions. Arbitrary frames and unordered limits can change.
            pinned = compact if delta_version is not None and delta_table_id and max_rows is None else None
            selected_columns = _selected_frequency_columns(
                dataframe, compact or statistical_profile, selected_frequency_columns, frequency_max_distinct_percent
            )
            frequency_profile = None
            if selected_columns:
                frequency_profile = build_frequency_distribution_dataframe(
                    dataframe, columns=selected_columns, top_n=frequency_top_n, pinned_rows=pinned
                )
            if identity is not None and grain_discovery_enabled:
                profile_key_candidates = _spark_profile_key_candidates(
                    dataframe, statistical_profile, metrics=profile_metrics, pinned_rows=pinned,
                    max_columns=grain_discovery_max_columns, max_candidates=grain_discovery_max_candidates,
                )

        compact = profile_metrics.pop("compact_rows")
        if identity is not None:
            emit("   Grain discovery → " + ("calculated" if grain_discovery_enabled else "disabled; saved candidates preserved"))
        frequency_label = "calculated" if frequency_profile is not None else "skipped; no eligible/requested columns"
        emit("3. Statistical profile → calculated" if statistical_profile is not None else "3. Statistical profile → skipped")
        emit(f"4. Frequency profile → {frequency_label}")


        if file_identity is not None and data_sample_enabled and persistence_permitted(context):
            # Standalone file observation publication is opt-in. Unversioned file
            # values remain omitted; Governance still receives the typed profile
            # and the explicit reason instead of needing source permissions.
            try:
                file_snapshot = str(uuid4())
                file_runtime = {**context, "_spark_session": spark_session, "_profile_scope": scope}
                persist_file_catalogue(file_identity, context=file_runtime,
                    columns=[{"column_name": field.name, "data_type": field.dataType.simpleString()}
                             for field in dataframe.schema.fields])
                file_profile = _canonical_profiled_dataframe(statistical_profile, config=context["config"],
                    active_workspace_id=context["scope_workspace_id"], runtime_context=file_runtime,
                    workspace_id=file_identity["asset_workspace_id"], table_id=file_identity["table_id"],
                    asset_type="FILE", profile_snapshot_id=file_snapshot)
                _require_catalogue_assets(file_profile, context=file_runtime, table_name=PROFILED_TABLE)
                _replace_snapshot_rows(dataframe=file_profile, table_name=PROFILED_TABLE, row_id="profile_id",
                    config=context["config"], active_workspace_id=context["scope_workspace_id"], spark_session=spark_session)
                result = {"profile": file_profile, "frequency_profile": frequency_profile,
                          "profile_snapshot_id": file_snapshot, **profile_metrics}
            except Exception as exc:
                result = {"profile": statistical_profile, "frequency_profile": frequency_profile, **profile_metrics,
                          "data_sample": {"sample_id": None, "capture_status": "failed",
                                          "reason": "file_profile_metadata_" + type(exc).__name__}}
        elif identity is None or not persistence_permitted(context):
            if file_identity is not None:
                emit("5. Metadata persistence → skipped for standalone file selections")
            elif identity is not None:
                emit("5. Metadata persistence → disabled by Dry Run policy")
            else:
                emit("5. Metadata persistence → skipped; DataFrame-only profiling does not invent a table_id")
            emit("Result → profile outputs returned; no Catalogue or profiling metadata was written.")
            result = {"profile": statistical_profile, "frequency_profile": frequency_profile, **({"grain_candidates": profile_key_candidates} if activities is not None else {}), **profile_metrics}
        else:
            observation = {
                "identity": identity, "profile": statistical_profile, "frequency_profile": frequency_profile,
                "grain_candidates": profile_key_candidates, "row_count": profile_metrics["row_count"],
                "activities": selected_activities, "grain_discovery_max_columns": grain_discovery_max_columns,
                "replace_frequency": frequency_enabled or activities is None,
                "source_fields": warehouse_fields, "source_df": dataframe,
            }
            result = _persist_profile_observation(observation,
                context={**context, "config": config, "scope_workspace_id": active_workspace_id},
                spark_session=spark_session, emit=emit)
        result["profiling_mode"] = profiling_mode
        if data_sample_enabled and "standard" in selected_activities and "data_sample" not in result:
            sample_identity = ({**identity, "asset_type": "TABLE", "asset_workspace_id":
                get_store(config, active_workspace_id, identity["store"]).workspace_id.lower()}
                if identity is not None else file_identity)
            provenance = {"profile_subject": "physical_table" if delta_version is not None else "supplied_dataframe",
                          "delta_version": delta_version, "delta_table_id": delta_table_id}
            reason = ("unregistered_dataframe" if sample_identity is None else
                      "unversioned_file_selection" if file_identity is not None else
                      "dry_run" if not persistence_permitted(context) else
                      "unversioned_source" if delta_version is None else
                      "delta_identity_unavailable" if not delta_table_id else None)
            result["data_sample"] = publish_profile_sample(
                dataframe, identity=sample_identity, profile_snapshot_id=result.get("profile_snapshot_id"),
                context={**context, "_spark_session": spark_session}, provenance=provenance, omission_reason=reason)
        if delta_version is not None:
            result["delta_version"] = delta_version
        if delta_table_id is not None:
            result["delta_table_id"] = delta_table_id
        if activities is None and identity is not None:
            result["profile_scope"] = scope["profile_scope"]
            result["profiling_max_rows"] = scope["profiling_max_rows"]
            result["assessment_reference"] = {
                "profile_subject": "supplied_dataframe" if profile_input_label == "supplied DataFrame" else "physical_table",
                "table_id": identity["table_id"],
                "asset_type": "TABLE",
                "asset_workspace_id": identity.get("asset_workspace_id") or get_store(
                    config, active_workspace_id, identity["store"]).workspace_id,
            }
        elif file_identity is not None:
            result.update(scope, assessment_reference={
                "profile_subject": "file_selection",
                **{key: file_identity[key] for key in ("table_id", "asset_type", "asset_workspace_id")},
            })
        if activities is not None and "standard" in selected_activities and context.get("execution_plan") is not None:
            operation = "read" if context.get("_profile_role") == "source" else "write"
            descriptor = {**identity, "asset_type": "TABLE", "asset_workspace_id": identity.get("asset_workspace_id")
                          or get_store(config, active_workspace_id, identity["store"]).workspace_id}
            result.update(scope, assessment_reference=_table_assessment_reference(descriptor, context, operation))
        detached_profile_rows = None
        if "standard" in selected_activities and result.get("profile") is not None:
            # Detach compact statistical rows while the profiling cache is owned.
            # A later explicit assessment must not replay lazy source aggregates.
            retained_profile = result["profile"]
            if retained_profile is statistical_profile and compact is not None:
                detached_profile_rows = compact
            else:
                try:
                    detached_profile_rows = retained_profile.collect()
                    result["profile"] = spark_session.createDataFrame(detached_profile_rows, retained_profile.schema)
                finally:
                    retained_profile.unpersist()
        timing = ExecutionTiming.current()
        if timing is not None and selected_activities != {"grain"}:
            rows = result.get("row_count")
            if rows is None and detached_profile_rows:
                first = detached_profile_rows[0]
                first = first.asDict() if hasattr(first, "asDict") else first
                rows = first.get("row_count", first.get("ROW_COUNT"))
            columns = len(detached_profile_rows) if detached_profile_rows is not None else None
            if selected_activities == {"frequency"} and not warehouse_physical:
                columns = len(selected_columns)
            timing.workload = {"rows": rows, "columns": columns, "scope": scope["profile_scope"]}
            if selected_activities == {"frequency"}:
                timing.workload["column_label"] = "columns selected"
        if include_presentation and "standard" in selected_activities and result.get("profile") is not None:
            presentation = capture_profile_presentation(detached_profile_rows, scope=scope,
                dry_run=not persistence_permitted(context), table=physical_identity if identity is not None else None)
            if presentations is None:
                display_profile_presentations([presentation])
            elif presentation is not None:
                presentations.append(presentation)
        return result
    finally:
        if max_rows is not None and (grain_discovery_enabled or frequency_enabled):
            dataframe.unpersist()


@ExecutionTiming.activity("Profile materialization and metadata")
def _persist_profile_observation(observation, *, context, spark_session, emit):
    """Publish already calculated aggregates through the existing metadata boundaries."""
    config, active_workspace_id = context["config"], context["scope_workspace_id"]
    identity = observation["identity"]
    statistical_profile, frequency_profile = observation["profile"], observation["frequency_profile"]
    profile_key_candidates = observation["grain_candidates"]
    profile_metrics = {"row_count": observation["row_count"]}
    selected_activities = observation["activities"]
    grain_discovery_enabled = "grain" in selected_activities
    grain_discovery_max_columns = observation["grain_discovery_max_columns"]
    if selected_activities == {"grain"}:
        _persist_grain_candidates(identity, profile_key_candidates, max_columns=grain_discovery_max_columns,
            config=config, active_workspace_id=active_workspace_id, context=context, spark_session=spark_session)
        return {"grain_candidates": profile_key_candidates, **profile_metrics}

    physical_workspace_id = get_store(config, active_workspace_id, identity["store"]).workspace_id.lower()
    profile_snapshot_id = _profile_snapshot_id(
        config=config, active_workspace_id=active_workspace_id, context=context, table_id=identity["table_id"]
    )
    profiled_df = _canonical_profiled_dataframe(
        statistical_profile,
        config=config,
        active_workspace_id=active_workspace_id,
        runtime_context={**context, "table_name": identity.get("table_name")},
        workspace_id=physical_workspace_id,
        table_id=identity["table_id"],
        profile_snapshot_id=profile_snapshot_id,
    ).cache()
    try:
        if profile_metrics["row_count"] is None:
            from pyspark.sql import functions as F
            # A full aggregate fills every cached partition; a bare first()
            # would leave later partitions free to recompute generated IDs.
            measured = profiled_df.agg(F.count(F.lit(1)).alias("_columns"),
                F.first("row_count", ignorenulls=False).alias("row_count")).first()
            profile_columns = measured["_columns"]
            profile_metrics["row_count"] = measured["row_count"] if profile_columns else 0
        else:
            profile_columns = profiled_df.count()
        frequency_metadata_df = None
        if frequency_profile is not None:
            frequency_metadata_df = _frequency_metadata_dataframe(
                frequency_profile,
                profiled_df=profiled_df,
                table_id=identity["table_id"],
                config=config,
                active_workspace_id=active_workspace_id,
                runtime_context=context,
            )
        if "standard" not in selected_activities:
            _require_catalogue_assets(profiled_df, context=context, table_name=PROFILED_FREQUENCY_TABLE,
                                      single_asset=(physical_workspace_id, identity["table_id"], "TABLE") if profile_columns else None)
            if "grain" in selected_activities:
                _persist_grain_candidates(identity, profile_key_candidates, max_columns=grain_discovery_max_columns,
                    config=config, active_workspace_id=active_workspace_id, context=context, spark_session=spark_session)
            from pyspark.sql import functions as F
            # Independent Frequency snapshots have no statistical-profile foreign key.
            # Table ID, Column ID and the activity snapshot retain complete identity.
            if frequency_metadata_df is not None:
                frequency_metadata_df = frequency_metadata_df.withColumn("profile_id", F.lit(None).cast("string"))
            try:
                _replace_frequency_rows(frequency_df=frequency_metadata_df, profiled_df=profiled_df,
                    config=config, active_workspace_id=active_workspace_id, spark_session=spark_session)
                return {"frequency_profile": frequency_profile, "empty_result": frequency_metadata_df is None or frequency_metadata_df.isEmpty(), **profile_metrics}
            finally:
                profiled_df.unpersist()

        row = table_catalogue_observation(identity, context=context,
            dataframe=observation["source_df"], fields=observation["source_fields"])
        summary_persisted = False
        try:
            same_activity_retry = _stage_catalogue_profile_retry(
                catalogue_asset=row, context=context, spark_session=spark_session,
            )
            _replace_snapshot_rows(
                dataframe=profiled_df, table_name=PROFILED_TABLE, row_id="profile_id",
                materialized_snapshot=(profile_snapshot_id, profile_columns),
                config=config, active_workspace_id=active_workspace_id, spark_session=spark_session,
            )
            summary_persisted = True
            profile_action = "refreshed existing activity snapshot" if same_activity_retry else "created new activity snapshot"
            emit(f"5. Profile snapshot → {profile_action}")
            if observation["replace_frequency"]:
                _replace_frequency_rows(
                    frequency_df=frequency_metadata_df, profiled_df=profiled_df,
                    config=config, active_workspace_id=active_workspace_id, spark_session=spark_session,
                )
            if frequency_metadata_df is not None:
                frequency_action = (
                    "refreshed existing activity rows"
                    if same_activity_retry
                    else "created new activity rows"
                )
            elif same_activity_retry:
                frequency_action = "cleared existing activity rows; no frequency profile generated"
            else:
                frequency_action = "skipped; no frequency profile generated"
            emit(f"6. Frequency profile metadata → {frequency_action}")
            row.update(first_profiled_at=row["_committed_at"], last_profiled_at=row["_committed_at"])
            if grain_discovery_enabled:
                row["profile_key_candidates_json"] = _key_candidate_evidence(
                    profile_key_candidates, max_columns=grain_discovery_max_columns, scope=context.get("_profile_scope"))
            merge_catalogue_assets([row], context=context, spark_session=spark_session)
        except Exception:
            if summary_persisted:
                try:
                    _delete_profile_snapshot(
                        profiled_df=profiled_df, config=config, active_workspace_id=active_workspace_id, spark_session=spark_session
                    )
                except Exception as cleanup_error:
                    warning = (
                        "Warning: incomplete profiling snapshot cleanup failed; "
                        "Catalogue completion state remains authoritative. "
                        f"Cleanup error: {cleanup_error}"
                    )
                    emit(warning)
                    print(warning)
            raise
        catalogue_action = "updated" if same_activity_retry else "registered or updated"
        emit(
            f"7. Catalogue → {catalogue_action} table schema; "
            "existing load strategy and parameters preserved"
        )
        emit("Result → Profile completed and metadata saved.")
        return {"profile": profiled_df, "frequency_profile": frequency_profile,
                "profile_snapshot_id": profile_snapshot_id, **profile_metrics}
    except BaseException:
        profiled_df.unpersist()
        raise


def _persist_grain_candidates(identity, candidates, *, max_columns, config, active_workspace_id, context, spark_session):
    """Update only discovered candidates on an existing Catalogue table identity."""
    from delta.tables import DeltaTable
    from pyspark.sql import functions as F
    _store, _table, _schema, path = resolve_configured_lakehouse_table("Metadata", CATALOGUE_TABLE,
        metadata_table_physical_schema(config, CATALOGUE_TABLE), context=context)
    table = DeltaTable.forPath(spark_session, path)
    store = get_store(config, active_workspace_id, identity["store"])
    condition = ((F.col("table_id") == identity["table_id"]) & (F.col("asset_workspace_id") == store.workspace_id.lower())
                 & (F.col("asset_type") == "TABLE")
                 & (F.col("item_id").isNull() | (F.lower(F.col("item_id")) == store.item_id.lower())))
    if table.toDF().where(condition).limit(2).count() != 1:
        raise RuntimeError("Grain Discovery requires one registered Catalogue table in this workspace_id.")
    audit = build_runtime_audit_fields(config=config, active_workspace_id=active_workspace_id, runtime_context=context)
    candidate_value = F.lit(encode_metadata_row(CATALOGUE_TABLE, {
        "profile_key_candidates_json": _key_candidate_evidence(candidates, max_columns=max_columns, scope=context.get("_profile_scope")),
    })["profile_key_candidates_json"])
    updates = {"profile_key_candidates_json": candidate_value,
        **{name: F.lit(value) for name, value in audit.items()}}
    retry_delta_metadata(lambda: DeltaTable.forPath(spark_session, path).update(condition=condition, set=updates))


@ExecutionTiming.activity("Data sample capture", action="Data sampling")
def capture_data_sample(dataframe):
    """Detach <=32 candidates in one bounded action and select <=8 intact rows locally.

    JSON preserves names and nulls. Oversize/unsupported rows omit the entire capture;
    values are never truncated into apparently valid evidence. This is a preview,
    not population statistics or proof that sensitive values are absent.
    """
    import json
    from pyspark.sql import functions as F

    result = {"capture_status": "omitted", "reason": None, "candidate_count": 0,
              "sample_count": 0, "rows_json": None, "columns_json": None}
    try:
        fields = dataframe.schema.fields
        names = [field.name for field in fields]
        if not names or len(names) > 256 or len({name.casefold() for name in names}) != len(names):
            return {**result, "reason": "unsupported_width_or_column_names"}
        columns_json = json.dumps([{ "name": field.name, "data_type": field.dataType.simpleString()}
                                   for field in fields], ensure_ascii=False, separators=(",", ":"))
        if len(columns_json.encode("utf-8")) > 16384:
            return {**result, "reason": "schema_payload_limit"}
        columns = [F.col("`" + name.replace("`", "``") + "`") for name in names]
        encoded = F.to_json(F.struct(*columns), options={"ignoreNullFields": "false"})
        # Limit precedes serialization. Bound bytes returned to the driver, including
        # large values in a single row. No UDF, shuffle, random sort or source count.
        bounded = dataframe.limit(32).select(encoded.alias("row_json"))
        candidate_frame = bounded.select(F.when(F.length(F.encode("row_json", "UTF-8")) <= 16384,
                                                F.col("row_json")).alias("row_json"))
        timing = ExecutionTiming.current()
        if timing is not None:
            timing.counts["spark_collect_invocations"] = 1
        candidates = candidate_frame.collect()
        result["candidate_count"] = len(candidates)
        if any(row["row_json"] is None for row in candidates):
            return {**result, "reason": "row_payload_limit"}
        rows = [json.loads(row["row_json"], parse_float=str) for row in candidates]
        if any(set(row) != set(names) for row in rows):
            return {**result, "reason": "incomplete_row"}
        selected = select_sample_rows(rows)
        raw_by_identity = {id(row): raw["row_json"] for row, raw in zip(rows, candidates, strict=True)}
        payload = "[" + ",".join(raw_by_identity[id(row)] for row in selected) + "]"
        if len(payload.encode("utf-8")) > 131072:
            return {**result, "reason": "sample_payload_limit"}
        return {**result, "capture_status": "captured", "rows_json": payload,
                "columns_json": columns_json, "sample_count": len(selected)}
    except Exception as exc:
        # Exception text may contain sensitive source values or paths.
        return {**result, "capture_status": "failed", "reason": "capture_" + type(exc).__name__}


def select_sample_rows(rows):
    """Greedily cover novel column/value pairs among bounded local candidates."""
    import json

    remaining = list(rows[:32])
    selected, covered = [], set()
    while remaining and len(selected) < 8:
        features = [{(name, json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False))
                     for name, value in row.items()} for row in remaining]
        index = max(range(len(remaining)), key=lambda i: len(features[i] - covered))
        if selected and not features[index] - covered:
            break
        covered.update(features[index])
        selected.append(remaining.pop(index))
    return selected


@ExecutionTiming.activity("Sample publication", action="Data sampling")
def publish_profile_sample(dataframe, *, identity, profile_snapshot_id, context, provenance,
                           omission_reason=None, captured=None):
    """Best-effort sample publication after its exact Standard profile succeeds.

    Reuse canonical Metadata routing, Catalogue parent checks, key enforcement and
    aborted-transaction retries. Only a reference leaves this boundary. A metadata
    failure is recorded in the Run outcome and cannot fail the business operation.
    """
    import json
    from fabricops_kit.config.metadata_schemas import metadata_table_schema_registry

    timing = ExecutionTiming.current()
    reference = {"sample_id": None, "capture_status": "omitted", "reason": omission_reason}
    if not identity or not profile_snapshot_id or not persistence_permitted(context):
        if timing is not None:
            timing.status = "disabled" if not persistence_permitted(context) else "skipped"
        return {**reference, "reason": omission_reason or "profile_snapshot_not_published"}
    key = "|".join(str(identity[name]) for name in ("asset_workspace_id", "table_id", "asset_type"))
    reference["sample_id"] = str(uuid5(NAMESPACE_URL, f"fabricops-data-sample|{key}|{profile_snapshot_id}"))
    captured = (captured if captured is not None else
                {"capture_status": "omitted", "reason": omission_reason, "candidate_count": 0,
                 "sample_count": 0, "rows_json": None, "columns_json": None} if omission_reason else
                capture_data_sample(dataframe))
    reference.update({name: captured[name] for name in ("capture_status", "reason")})
    try:
        config, workspace_id, runtime = resolve_fabric_context(context=context)
        audit = build_pipeline_audit_fields(config=config, active_workspace_id=workspace_id, runtime_context=runtime)
        row = {**{name: identity[name] for name in ("asset_workspace_id", "table_id", "asset_type")},
               **captured, "sample_id": reference["sample_id"], "profile_snapshot_id": profile_snapshot_id,
               "run_id": context.get("_profile_run_id") or source_observation_run_id(context),
               "captured_at": datetime.now(UTC), "sampling_method": "bounded32_local_diversity8_v1",
               "snapshot_provenance_json": json.dumps(provenance, sort_keys=True), **audit}
        spark = get_spark_session(context=context, dataframe=dataframe)
        frame = spark.createDataFrame([row], metadata_table_schema_registry()["METADATA_DATA_SAMPLE"])
        _require_catalogue_assets(frame, context=context, table_name="METADATA_DATA_SAMPLE")
        if timing is not None:
            timing.counts["metadata_publication_invocations"] = 1
        _replace_snapshot_rows(dataframe=frame, table_name="METADATA_DATA_SAMPLE", row_id="sample_id",
            config=config, active_workspace_id=workspace_id, spark_session=spark)
    except Exception as exc:
        if timing is not None:
            timing.status = "failed"
        return {**reference, "capture_status": "failed", "reason": "metadata_" + type(exc).__name__}
    if timing is not None:
        timing.status = reference["capture_status"] if reference["capture_status"] in {"omitted", "failed"} else "completed"
    return reference
