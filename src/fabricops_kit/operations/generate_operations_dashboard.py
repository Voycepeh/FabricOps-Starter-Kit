"""Generate a single, immutable Operations Dashboard snapshot in Lakehouse Files."""

import csv
import json
import re
from datetime import UTC, datetime, time, timedelta
from importlib.resources import files
from io import StringIO
from uuid import uuid4
from zoneinfo import ZoneInfo

from fabricops_kit.config.metadata_schemas import (
    decode_metadata_row,
    metadata_table_physical_schema,
    migrate_asset_references,
)
from fabricops_kit.config.shared import get_audit_timezone, resolve_fabric_context
from fabricops_kit.io.read_lakehouse_table import read_lakehouse_table
from fabricops_kit.io.shared import get_spark_session, lakehouse_file_filesystem, resolve_configured_file_path
from fabricops_kit.operations.shared import dashboard_operation_bytes, dashboard_operation_counts, dashboard_outcome

_RUN = "METADATA_PIPELINE_RUN"
_RESULTS = "METADATA_GUARDRAIL_RESULTS"
_FIELDS = (
    "workspace_id",
    "workspace",
    "pipeline_id",
    "pipeline",
    "run_id",
    "day",
    "started_at",
    "committed_at",
    "execution_mode",
    "status",
    "outcome",
    "failure_code",
    "duration_seconds",
    "read_bytes",
    "write_bytes",
    "tables_read",
    "tables_written",
    "files_read",
    "files_written",
    "guardrail_results",
    "blocking_results",
    "single_workspace",
    "operations",
)
_COMPONENT = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}")


def _validate(audiences, relative_path, store, days):
    if not isinstance(store, str) or not store.strip() or store != store.strip():
        raise ValueError("Use a configured Lakehouse store key.")
    if type(days) is not int or not 1 <= days <= 90:
        raise ValueError("Use 1 to 90 calendar days.")
    if not isinstance(audiences, dict) or not audiences:
        raise ValueError("Provide a nonempty workspace ID to folder mapping.")
    if not isinstance(relative_path, str):
        raise ValueError("Use a relative Lakehouse Files path.")
    parts = relative_path.split("/")
    for value in [*parts, *audiences, *audiences.values()]:
        if not isinstance(value, str) or not _COMPONENT.fullmatch(value):
            raise ValueError("Use simple workspace IDs and path components without separators or dots.")
    if any(p.lower() in {"internal", "audiences", "files"} for p in [*parts, *audiences.values()]):
        raise ValueError("Choose a dedicated root and audience folders without reserved names.")
    for values in (audiences, audiences.values()):
        if len({v.lower() for v in values}) != len(audiences):
            raise ValueError("Workspace IDs and destination folders must each be unique.")


def _local_assets(workspace, operations, profiles):
    # Inspect the full journal, including operations that never started. Source
    # references carry only type and ID and must resolve to an actual local Read.
    if not workspace or any(op.get("asset_workspace_id") != workspace for op in operations):
        return False
    sources = {(op["asset_type"], op["table_id"]) for op in operations if op["pipeline_role"] == "source"}
    for op in operations:
        if any((s["asset_type"], s["table_id"]) not in sources for s in op["source_assets"]):
            return False
        for node in (op.get("lineage") or {}).get("nodes", []):
            if node.get("asset_workspace_id") not in (None, workspace) or (
                node.get("table_id") and not node.get("asset_workspace_id")
            ):
                return False
    return all(
        p.get("asset_workspace_id") == workspace
        and p.get("workspace_id") in (None, workspace)
        and (p.get("physical") or {}).get("asset_workspace_id", workspace) == workspace
        for p in profiles
    )


def _project(run, zone):
    """Allowlist operational fields before serializing any data."""
    journals = decode_metadata_row(
        _RUN, {k: run[k] for k in ("run_schema_version", "operations", "profiling", "failures")}
    )
    operations = migrate_asset_references(journals["operations"])
    local = (
        run["_workspace_id"] == run["workspace_id"]
        and not run["foreign_results"]
        and _local_assets(run["workspace_id"], operations, journals["profiling"])
    )
    active = [op for op in operations if op["status"] != "not_started"]
    read, written = dashboard_operation_bytes(active)
    start, end = run["started_at"], run["completed_at"]
    started = datetime.fromtimestamp(start, zone)
    return {
        "workspace_id": run["workspace_id"],
        "workspace": run["_workspace_name"],
        "pipeline_id": run["pipeline_id"],
        "pipeline": run["_notebook_name"],
        "run_id": run["run_id"],
        "day": started.date().isoformat(),
        "started_at": started.isoformat(),
        "committed_at": datetime.fromtimestamp(run["_committed_at"], zone).isoformat()
        if run["_committed_at"] is not None
        else None,
        "execution_mode": run["execution_mode"],
        "status": run["status"],
        "outcome": dashboard_outcome(run),
        "failure_code": next((f["code"] for f in journals["failures"]), None),
        "duration_seconds": round(end - start, 6) if end is not None and end >= start else None,
        "read_bytes": read,
        "write_bytes": written,
        **dashboard_operation_counts(active),
        "guardrail_results": run["guardrail_results"] or 0,
        "blocking_results": run["blocking_results"] or 0,
        "single_workspace": local,
        "operations": [
            {
                "role": op["pipeline_role"],
                "kind": op["asset_type"],
                "table_id": op["table_id"],
                "name": op["destination"].get("table_name"),
                "status": op["status"],
                "rows": (op.get("metrics") or {}).get("rows_read" if op["pipeline_role"] == "source" else "input_rows"),
                "rows_committed": (op.get("metrics") or {}).get("rows_committed"),
            }
            for op in active
        ],
    }


def _snapshot(context, first, last, zone):
    from pyspark.sql import functions as F

    def read(table):
        return read_lakehouse_table(
            table,
            store="Metadata",
            schema=metadata_table_physical_schema(context["config"], table),
            context={**context, "_fabricops_suppress_io_log": True},
        )

    start = datetime.combine(first, time.min, zone).timestamp()
    stop = datetime.combine(last + timedelta(days=1), time.min, zone).timestamp()
    runs = read(_RUN).select(
        "workspace_id",
        "pipeline_id",
        "run_id",
        "_workspace_id",
        "_workspace_name",
        "_notebook_name",
        "execution_mode",
        "status",
        "boundary_completed",
        "run_schema_version",
        "operations",
        "profiling",
        "failures",
        *(F.col(c).cast("double").alias(c) for c in ("started_at", "completed_at", "_committed_at")),
    )
    runs = runs.where(
        (F.col("started_at") >= start)
        & (F.col("started_at") < stop)
        & F.col("execution_mode").isin("governed", "ungoverned")
    )
    # Count stored results, not verified rules. Reduce to the join key before joining to Runs.
    results = (
        read(_RESULTS)
        .groupBy(F.col("execution_workspace_id").alias("workspace_id"), "run_id")
        .agg(
            F.count("*").alias("guardrail_results"),
            F.count(F.when(~F.col("can_continue"), 1)).alias("blocking_results"),
            F.count(F.when(~F.col("asset_workspace_id").eqNullSafe(F.col("execution_workspace_id")), 1)).alias(
                "foreign_results"
            ),
        )
    )
    frame = runs.join(results, ["workspace_id", "run_id"], "left").orderBy(
        F.desc_nulls_last("_committed_at"), F.desc("run_id")
    )
    rows = []
    seen = set()
    for record in frame.toLocalIterator():
        if record.run_id in seen:
            raise ValueError("Duplicate Pipeline Run ID in snapshot.")
        seen.add(record.run_id)
        rows.append(_project(record.asDict(), zone))
    return rows


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _cell(value):
    if isinstance(value, (list, dict)):
        return _json(value)
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _artifacts(template, metadata, rows):
    data = _json({**metadata, "rows": rows}).replace("<", r"\u003c")
    csv_data = StringIO(newline="")
    writer = csv.writer(csv_data)
    writer.writerow([*metadata, *_FIELDS])
    for row in rows:
        writer.writerow([*metadata.values(), *(_cell(row[k]) for k in _FIELDS)])
    return {
        "data.json": data,
        "data.csv": csv_data.getvalue(),
        "dashboard.html": template.replace("__SNAPSHOT__", data),
    }


def _write_verified(jvm, fs, path, content):
    data = content.encode("utf-8")
    stream = fs.create(path, False)
    try:
        stream.write(bytearray(data))
    finally:
        stream.close()
    stream = fs.open(path)
    try:
        if bytes(jvm.org.apache.commons.io.IOUtils.toByteArray(stream)) != data:
            raise OSError("Staged dashboard verification failed.")
    finally:
        stream.close()


def _publish(spark, root, metadata, rows, audiences):
    jvm = spark._jvm
    fs, _, path = lakehouse_file_filesystem(None, root, context={"_spark_session": spark})
    generation = metadata["generation_id"]
    stage = path(root, ".staging-" + generation)
    target = path(root, generation)
    if fs.exists(target) or fs.exists(stage):
        raise FileExistsError("Generation already exists.")
    template = files(__package__).joinpath("dashboard.html").read_text(encoding="utf-8")
    if template.count("__SNAPSHOT__") != 1:
        raise ValueError("Invalid packaged dashboard template.")
    outputs = {}
    try:
        for workspace, folder in [(None, "internal"), *audiences.items()]:
            relative = "audiences/" + folder if workspace else "internal"
            selected = (
                rows
                if workspace is None
                else [row for row in rows if row["workspace_id"] == workspace and row["single_workspace"]]
            )
            scope = {**metadata, "scope": workspace or "internal"}
            artifacts = _artifacts(template, scope, selected)
            for name, content in artifacts.items():
                _write_verified(jvm, fs, path(stage, f"{relative}/{name}"), content)
            outputs[relative] = {
                "row_count": len(selected),
                "paths": {name: f"{target.toString()}/{relative}/{name}" for name in artifacts},
            }
        if fs.exists(target) or not fs.rename(stage, target):
            raise OSError("Could not publish generation.")
    except Exception:
        if fs.exists(stage):
            fs.delete(stage, True)
        raise
    return outputs


def generate_operations_dashboard(
    relative_path: str = "dashboards/operations",
    *,
    store: str = "Metadata",
    audiences: dict[str, str],
    days: int = 7,
    context: dict | None = None,
) -> dict:
    """Publish a standalone Operations Dashboard and data files for each approved workspace.

    Parameters
    ----------
    relative_path : str, default="dashboards/operations"
        Dedicated output directory relative to the selected Lakehouse Files area.
    store : str, default="Metadata"
        Configured private Lakehouse key for all outputs, including the internal
        snapshot. Source tables always come from the configured Metadata store.
    audiences : dict[str, str]
        Nonempty mapping of exact execution workspace IDs to unique folder names.
    days : int, default=7
        Recent calendar days including today in the audit timezone, from 1 to 90.
    context : dict | None, optional
        Notebook setup context. Uses the current FabricOps context by default.

    Returns
    -------
    dict
        Generation ID, outputs keyed by relative folder with paths and row counts,
        and errors. On failure outputs is empty. Distribute only successful generations.

    Notes
    -----
    Preview. Requires an existing Spark session. Each invocation creates a new
    generation. Only single-workspace Runs enter audience snapshots. Keep the
    entire output root private. The snapshot must fit in driver memory.

    Examples
    --------
    >>> result = generate_operations_dashboard("dashboards/operations", store="Metadata", audiences={workspace_id: "finance"})
    >>> if result["errors"]:
    ...     raise RuntimeError(result["errors"])

    """
    generation = uuid4().hex
    result = {"generation_id": generation, "outputs": {}, "errors": []}
    phase = "validation"
    try:
        if isinstance(audiences, dict):
            audiences = dict(audiences)
        _validate(audiences, relative_path, store, days)
        phase = "Lakehouse setup"
        config, _, runtime = resolve_fabric_context(context=context)
        spark = get_spark_session(context=runtime)
        _, _, root = resolve_configured_file_path(store, relative_path, context=runtime)
        zone = ZoneInfo(get_audit_timezone(config))
        now = datetime.now(UTC)
        last = now.astimezone(zone).date()
        first = last - timedelta(days=days - 1)
        metadata = {
            "generation_id": generation,
            "generated_at": now.isoformat(),
            "timezone": zone.key,
            "first_day": first.isoformat(),
            "last_day": last.isoformat(),
        }
        phase = "snapshot assembly"
        rows = _snapshot(runtime, first, last, zone)
        phase = "publication"
        result["outputs"] = _publish(spark, root, metadata, rows, audiences)
    except Exception as exc:
        # Never include raw Spark messages, paths or journal content in notebook output.
        result["errors"].append(str(exc) if phase == "validation" else f"{phase} failed ({type(exc).__name__})")
    return result
