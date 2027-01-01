"""Generate a dated FabricOps Engineering Dashboard snapshot in Lakehouse Files."""

import csv
import json
import re
from collections import defaultdict
from contextlib import suppress
from datetime import UTC, datetime, time, timedelta
from hashlib import sha256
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
from fabricops_kit.operations.shared import (
    dashboard_operation_bytes,
    dashboard_operation_counts,
    dashboard_outcome,
    dashboard_asset_identity,
    dashboard_evidence,
    dashboard_label,
    dashboard_sample,
)

_RUN = "METADATA_PIPELINE_RUN"
_RESULTS = "METADATA_GUARDRAIL_RESULTS"
_CONTRACT = "METADATA_DATA_CONTRACT"
_PROFILE = "METADATA_DATA_PROFILED"
_ASSET = ("asset_workspace_id", "table_id", "asset_type")
_VERSION = ("contract_id", "contract_version")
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
    "boundary_completed",
    "source_drift",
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
_SPLIT_COLUMNS = set(_FIELDS) - {"operations", "source_drift"}
_COMPONENT = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}")


def _validate(split_by, relative_path, store, days):
    if not isinstance(store, str) or not _COMPONENT.fullmatch(store):
        raise ValueError("Use a configured Lakehouse store key.")
    if type(days) is not int or not 1 <= days <= 90:
        raise ValueError("Use 1 to 90 calendar days.")
    if split_by is not None and (not isinstance(split_by, str) or split_by not in _SPLIT_COLUMNS):
        raise ValueError("Use one scalar dashboard column for split_by or None for the combined dashboard only.")
    if not isinstance(relative_path, str):
        raise ValueError("Use a relative Lakehouse Files path.")
    for part in relative_path.split("/"):
        if not _COMPONENT.fullmatch(part) or part.lower() in {"files", "all", "by"}:
            raise ValueError("Use a dedicated relative Files directory with simple, non-reserved path components.")


def _local_assets(workspace, operations):
    # Inspect the full journal, including operations that never started. Source
    # references carry only type and ID and must resolve to an actual local Read.
    if not workspace or any(op.get("asset_workspace_id") != workspace for op in operations):
        return False
    sources = {
        (op["asset_type"], op["table_id"])
        for op in operations
        if op["pipeline_role"] == "source" and op["status"] != "not_started"
    }
    targets = {op["table_id"] for op in operations if op["pipeline_role"] == "target"}
    for op in operations:
        if op.get("incremental_target_table_id") and op["incremental_target_table_id"] not in targets:
            return False
        if any((s["asset_type"], s["table_id"]) not in sources for s in op["source_assets"]):
            return False
        for node in (op.get("lineage") or {}).get("nodes", []):
            if node.get("asset_workspace_id") not in (None, workspace) or (
                node.get("table_id") and not node.get("asset_workspace_id")
            ):
                return False
    return True


def _decode(run):
    journals = decode_metadata_row(
        _RUN, {k: run[k] for k in ("run_schema_version", "operations", "profiling", "failures")}
    )
    # Decoding validates legacy journals but preserves the original physical field names.
    for key in ("operations", "profiling"):
        journals[key] = migrate_asset_references(journals[key])
    return journals


def _project(run, zone, *, journals=None, contracts=None, results=(), profiles=(), runtime=None):
    """Project a single authoritative Run and its verified evidence."""
    journals = journals or _decode(run)
    operations = journals["operations"]
    active = [op for op in operations if op["status"] != "not_started"]
    verified, evidence = dashboard_evidence(
        run, active, journals["profiling"], contracts or {}, results, profiles, zone
    )
    local = verified and run["_workspace_id"] == run["workspace_id"] and _local_assets(run["workspace_id"], operations)
    if runtime:
        _attach_samples(run, active, journals["profiling"], profiles, evidence["operations"], runtime)
    read, written = dashboard_operation_bytes(active)
    start, end = run["started_at"], run["completed_at"]
    started = datetime.fromtimestamp(start, zone)
    return {
        "workspace_id": run["workspace_id"],
        "workspace": dashboard_label(run["_workspace_name"]),
        "pipeline_id": run["pipeline_id"],
        "pipeline": dashboard_label(run["_notebook_name"]),
        "run_id": run["run_id"],
        "day": started.date().isoformat(),
        "started_at": started.isoformat(),
        "committed_at": datetime.fromtimestamp(run["_committed_at"], zone).isoformat()
        if run["_committed_at"] is not None
        else None,
        "execution_mode": run["execution_mode"],
        "status": run["status"] if _COMPONENT.fullmatch(run["status"]) else None,
        "outcome": dashboard_outcome(run),
        "failure_code": next((f["code"] for f in journals["failures"] if _COMPONENT.fullmatch(f["code"])), None),
        "duration_seconds": round(end - start, 6) if end is not None and end >= start else None,
        "read_bytes": read,
        "write_bytes": written,
        **dashboard_operation_counts(active),
        "single_workspace": local,
        "boundary_completed": run["boundary_completed"],
        **evidence,
    }


def _attach_samples(run, operations, events, profiles, details, runtime):
    """Only show the exact sample of an unambiguous operation in the selected Run."""
    if not profiles or run["_workspace_id"] != run["workspace_id"]:
        return
    for op, detail in zip(operations, details, strict=True):
        if detail.get("sample_status") != "captured" or not detail.get("profile"):
            continue
        identity = dashboard_asset_identity(op)
        role = op["pipeline_role"]
        if sum(dashboard_asset_identity(o) == identity and o["pipeline_role"] == role for o in operations) != 1:
            continue
        matches = [
            e
            for e in events
            if e["activity"] == "standard"
            and dashboard_asset_identity(e) == identity
            and e.get("trigger") == ("read" if role == "source" else "write")
            and e.get("pipeline_run_id") in (None, run["run_id"])
            and e.get("workspace_id") in (None, run["workspace_id"])
        ]
        if len(matches) != 1:
            continue
        event = matches[0]
        if event["status"] != "passed" or not event.get("results_persisted"):
            continue
        records = [
            r
            for r in profiles
            if dashboard_asset_identity(r) == identity
            and r["pipeline_role"] == role
            and r["profile_snapshot_id"] == event.get("profile_snapshot_id")
            and r["run_id"] == run["run_id"]
            and r["_workspace_id"] == run["workspace_id"]
            and r["_committed_at"] is not None
            and r["_committed_at"] <= run["_committed_at"]
        ]
        binding = op if detail.get("contract_version") else {k: op[k] for k in _ASSET}
        sample_id = (event.get("data_sample") or {}).get("sample_id")
        detail["sample"] = dashboard_sample(binding, records, sample_id, runtime, historical=True)


def _snapshot(context, first, last, zone):
    from pyspark.sql import functions as F

    def read(table):
        return read_lakehouse_table(
            table,
            store="Metadata",
            schema=metadata_table_physical_schema(context["config"], table),
            context={**context, "_fabricops_suppress_io_log": True},
        )

    def bounded(name):
        # Reject oversized journals in Spark before they reach the driver.
        value = F.col(name)
        return (
            F.when(
                F.length(F.encode(value, "UTF-8")) > 2 * 1024 * 1024, F.raise_error("Dashboard payload limit exceeded")
            )
            .otherwise(value)
            .alias(name)
        )

    def selected(table, columns, keys, fields):
        if not keys:
            return
        frame = read(table)
        key_frame = frame.sparkSession.createDataFrame(sorted(keys), frame.select(*columns).schema)
        for row in frame.join(key_frame, list(columns), "left_semi").select(*fields).toLocalIterator():
            yield row.asDict()

    # Keep the timestamp column unmodified in the predicate for Delta file pruning.
    start = datetime.combine(first, time.min, zone)
    stop = datetime.combine(last + timedelta(days=1), time.min, zone)
    runs = (
        read(_RUN)
        .where(
            (F.col("started_at") >= start)
            & (F.col("started_at") < stop)
            & F.col("execution_mode").isin("governed", "ungoverned")
        )
        .select(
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
            *(bounded(c) for c in ("operations", "profiling", "failures")),
            *(F.col(c).cast("double").alias(c) for c in ("started_at", "completed_at", "_committed_at")),
        )
    )
    history = {}
    versions = set()
    snapshots = set()
    for record in runs.toLocalIterator():
        run = record.asDict()
        if any(
            value and dashboard_label(value) != value
            for value in (record.run_id, record.pipeline_id, record.workspace_id)
        ):
            raise ValueError("Invalid Run identity.")
        if not record.run_id or record.run_id in history:
            raise ValueError("Missing or duplicate Pipeline Run ID in snapshot.")
        journals = _decode(run)
        for field in ("operations", "profiling", "failures"):
            del run[field]
        history[record.run_id] = (run, journals)
        for op in journals["operations"]:
            if op.get("contract_id") and op.get("contract_version") and op["status"] != "not_started":
                versions.add((*dashboard_asset_identity(op), op["contract_id"], op["contract_version"]))
        for event in journals["profiling"]:
            if event["activity"] == "standard" and event.get("profile_snapshot_id") and event.get("results_persisted"):
                snapshots.add((record.run_id, event["profile_snapshot_id"]))

    contracts = {}
    keys = (*_ASSET, *_VERSION)
    for row in selected(_CONTRACT, keys, versions, (*keys, "status", bounded("contract_payload_json"))):
        key = tuple(row[k] for k in keys)
        contracts[key] = None if key in contracts else row

    audit = ("run_id", "_workspace_id", F.col("_committed_at").cast("double").alias("_committed_at"))
    results = defaultdict(list)
    fields = (
        *audit,
        *_ASSET,
        *_VERSION,
        "execution_workspace_id",
        "execution_type",
        "guardrail_result_id",
        "guardrail_rule_id",
        "guardrail_version",
        "guardrail_type",
        "rule_type",
        "action",
        "status",
        "can_continue",
        bounded("result_payload_json"),
    )
    for row in selected(_RESULTS, ("run_id",), {(key,) for key in history}, fields):
        results[row["run_id"]].append(row)
    profiles = defaultdict(list)
    fields = (
        *audit,
        *_ASSET,
        "profile_snapshot_id",
        "pipeline_role",
        "column_id",
        "column_name",
        "data_type",
        "row_count",
        "null_count",
        "null_percent",
        "distinct_count",
        "profile_scope",
        "profiling_max_rows",
    )
    for row in selected(_PROFILE, ("run_id", "profile_snapshot_id"), snapshots, fields):
        profiles[row["run_id"]].append(row)

    # Sort the IDs already on the driver instead of shuffling the full journals in Spark.
    def commit_order(key):
        stamp = history[key][0]["_committed_at"]
        return stamp is not None, stamp, key

    rows = []
    for key in sorted(history, key=commit_order, reverse=True):
        run, journals = history.pop(key)
        rows.append(
            _project(
                run,
                zone,
                journals=journals,
                contracts=contracts,
                results=results.pop(key, ()),
                profiles=profiles.pop(key, ()),
                runtime=context,
            )
        )
    return rows


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _cell(value):
    if isinstance(value, (list, dict)):
        return _json(value)
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _artifacts(template, metadata, rows, export_csv, export_json):
    data = _json({**metadata, "rows": rows}).replace("<", r"\u003c")
    columns = [*metadata, *_FIELDS]
    html = template.replace("__COLUMNS__", _json(columns)).replace("__SNAPSHOT__", data)
    artifacts = {"dashboard.html": html}
    if export_json:
        artifacts["data.json"] = data
    if export_csv:
        csv_data = StringIO(newline="")
        writer = csv.writer(csv_data)
        writer.writerow(columns)
        prefix = tuple(map(_cell, metadata.values()))
        for row in rows:
            writer.writerow([*prefix, *(_cell(row[k]) for k in _FIELDS)])
        artifacts["data.csv"] = csv_data.getvalue()
    return artifacts


def _write_verified(jvm, fs, path, content):
    data = content.encode("utf-8")
    stream = fs.create(path, False)
    try:
        stream.write(bytearray(data))
    finally:
        stream.close()
    stream = fs.open(path)
    try:
        # Stream the readback in the JVM so only the digest crosses back to Python.
        if jvm.org.apache.commons.codec.digest.DigestUtils.sha256Hex(stream) != sha256(data).hexdigest():
            raise OSError("Staged dashboard verification failed.")
    finally:
        stream.close()


def _split_folder(value):
    """Keep IDs readable and distinguish labels that simplify to the same path."""
    text = str(value)
    if _COMPONENT.fullmatch(text):
        return text
    label = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-")[:100] or "value"
    return f"{label}-{sha256(text.encode()).hexdigest()[:16]}"


def _groups(rows, split_by):
    """Group only verified Runs, preserving their commit order within each output."""
    if split_by is None:
        return {}
    grouped = defaultdict(list)
    for row in rows:
        value = row[split_by]
        if row["single_workspace"] and value is not None and value != "":
            grouped[value].append(row)

    groups = {}
    seen = set()
    for value, selected in grouped.items():
        folder = _split_folder(value)
        if folder.lower() in seen:
            raise ValueError("Distinct split values resolve to the same folder. Choose a unique grouping column.")
        seen.add(folder.lower())
        groups[f"{split_by}-{folder}"] = selected
    return groups


def _replace_files(fs, path, root, stage, staged, window):
    """Serialize same-window writers and retain backups if rollback itself fails."""
    lock = path(root, ".publishing-" + window)
    backups = []
    installed = []
    fs.create(lock, False).close()
    try:
        for index, (source, target) in enumerate(staged):
            if not fs.mkdirs(target.getParent()):
                raise OSError("Could not create dashboard directory.")
            if fs.exists(target):
                backup = path(stage, f"previous-{index}")
                if not fs.getFileStatus(target).isFile() or not fs.rename(target, backup):
                    raise OSError("Could not back up dashboard file.")
                backups.append((backup, target))
            if not fs.rename(source, target):
                raise OSError("Could not publish dashboard file.")
            installed.append(target)
    except Exception:
        for target in reversed(installed):
            if not fs.delete(target, False):
                raise OSError("Dashboard rollback failed. Inspect staging backups.") from None
        for backup, target in reversed(backups):
            if not fs.rename(backup, target):
                raise OSError("Dashboard restore failed. Inspect staging backups.") from None
        raise
    finally:
        with suppress(Exception):
            fs.delete(lock, False)


def _publish(spark, root, metadata, rows, split_by, export_csv, export_json):
    jvm = spark._jvm
    fs, _, path = lakehouse_file_filesystem(None, root, context={"_spark_session": spark})
    stage = path(root, ".staging-" + metadata["generation_id"])
    window = f"{metadata['first_day']}_{metadata['last_day']}"
    if fs.exists(stage):
        raise FileExistsError("Staging directory already exists.")
    template = files(__package__).joinpath("dashboard.html").read_text(encoding="utf-8")
    if template.count("__SNAPSHOT__") != 1 or template.count("__COLUMNS__") != 1:
        raise ValueError("Invalid packaged dashboard template.")
    bundles = {"all": rows, **_groups(rows, split_by)}
    outputs = {}
    staged = []
    try:
        for relative, selected in bundles.items():
            column = None if relative == "all" else split_by
            value = selected[0][column] if column else None
            scope = {**metadata, "scope": relative, "split_by": column, "split_value": value}
            artifacts = _artifacts(template, scope, selected, export_csv, export_json)
            paths = {}
            for name, content in artifacts.items():
                _, ext = name.split(".")
                filename = f"fabricops_dashboard_{window}.{ext}"
                suffix = f"{relative}/{filename}" if column else filename
                source, target = path(stage, suffix), path(root, suffix)
                _write_verified(jvm, fs, source, content)
                staged.append((source, target))
                paths[name] = target.toString()
            outputs[relative] = {"split_value": value, "row_count": len(selected), "paths": paths}
        _replace_files(fs, path, root, stage, staged, window)
    except Exception:
        # Never discard the only remaining copy of a previous export.
        with suppress(Exception):
            if not any(
                fs.exists(path(stage, f"previous-{i}")) for i in range(len(staged))
            ):
                fs.delete(stage, True)
        raise
    with suppress(Exception):
        fs.delete(stage, True)
    return outputs


def generate_operations_dashboard(
    relative_path: str = "dashboards",
    *,
    store: str = "Metadata",
    split_by: str | None = None,
    export_csv: bool = False,
    export_json: bool = False,
    days: int = 90,
    context: dict | None = None,
) -> dict:
    """Publish a combined FabricOps Engineering Dashboard and optional single-column splits.

    Parameters
    ----------
    relative_path : str, default="dashboards"
        Dedicated output directory relative to the selected Lakehouse Files area.
    store : str, default="Metadata"
        Configured private Lakehouse key for all outputs, including the combined
        snapshot. Source tables always come from the configured Metadata store.
    split_by : str or None, default=None
        Add one subfolder per eligible scalar value, e.g. "workspace" for recorded
        names or "workspace_id" for distinct IDs. By default only publish combined HTML.
    export_csv : bool, default=False
        Also write CSV to the Lakehouse. CSV is always downloadable from HTML.
    export_json : bool, default=False
        Also write JSON to the Lakehouse. JSON is always downloadable from HTML.
    days : int, default=90
        Recent calendar days including today in the audit timezone, from 1 to 90.
    context : dict | None, optional
        Explicit runtime mapping. Defaults to the active mapping registered by setup_notebook().

    Returns
    -------
    dict
        Generation ID and outputs keyed by "all" or split folder with split values,
        paths and row counts. Use `outputs["all"]["paths"]["dashboard.html"]` for the combined file.

    Raises
    ------
    ValueError
        Invalid split column, destination, period or runtime argument.
    RuntimeError
        Setup, snapshot assembly, staged verification or publication failed.

    Notes
    -----
    Preview. Requires an existing Spark session. Files use the inclusive date suffix
    _YYYY-MM-DD_YYYY-MM-DD. Reruns replace only requested files for that range.
    Publication is file by file. Avoid concurrent readers during replacement.
    All Runs enter the combined dashboard. Only verified single-workspace
    Runs with a nonempty group value enter splits. Other columns can group several
    workspaces together. Keep the root private. The snapshot must fit in driver memory.
    Saved samples are masked before export. Missing classifications trigger AI
    assessment without sample values. Suggestions never authorise disclosure.

    Examples
    --------
    >>> result = generate_operations_dashboard()
    >>> reports = generate_operations_dashboard(split_by="workspace_id", export_csv=True)

    """
    if context is not None and not isinstance(context, dict):
        raise ValueError("Omit context after setup_notebook() or provide a runtime mapping.")
    if type(export_csv) is not bool or type(export_json) is not bool:
        raise ValueError("Use booleans for export_csv and export_json.")
    _validate(split_by, relative_path, store, days)
    generation = uuid4().hex
    try:
        config, _, runtime = resolve_fabric_context(context=context)
        spark = get_spark_session(context=runtime)
        zone = ZoneInfo(get_audit_timezone(config))
    except Exception:
        raise RuntimeError("Dashboard setup failed. Check setup_notebook(), Spark and the audit timezone.") from None
    try:
        _, _, root = resolve_configured_file_path(store, relative_path, context=runtime)
    except (KeyError, ValueError, TypeError):
        raise ValueError("Choose a configured Lakehouse store and relative Files path.") from None
    except Exception:
        raise RuntimeError("Dashboard destination setup failed. Check the Lakehouse configuration.") from None
    try:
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
        rows = _snapshot(runtime, first, last, zone)
    except Exception:
        raise RuntimeError(
            "Dashboard snapshot assembly failed. Check Metadata access, journal sizes and Run identities."
        ) from None
    try:
        outputs = _publish(spark, root, metadata, rows, split_by, export_csv, export_json)
    except Exception:
        raise RuntimeError(
            "Dashboard verification or publication failed. Check Files permissions, staging and same-range publication locks."
        ) from None
    return {"generation_id": generation, "outputs": outputs}
