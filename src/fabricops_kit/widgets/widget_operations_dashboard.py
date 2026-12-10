"""Notebook operational dashboard backed only by existing FabricOps metadata."""
from __future__ import annotations

import json
import math
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo
from html import escape
from uuid import uuid4

from fabricops_kit.config.metadata_schemas import (
    decode_metadata_dataframe, decode_metadata_row, metadata_table_physical_schema, migrate_asset_references,
)
from fabricops_kit.config.shared import get_audit_timezone, resolve_fabric_context
from fabricops_kit.data_contract.shared import load_profile_sample
from fabricops_kit.io.read_lakehouse_table import read_lakehouse_table
from fabricops_kit.io.shared import get_spark_session
from fabricops_kit.widgets import shared

_RUN_COLUMNS = ("run_id", "pipeline_id", "workspace_id", "started_at", "completed_at", "status",
                "boundary_completed", "execution_mode", "pipeline_version", "run_schema_version", "_notebook_name", "_workspace_name")
_ASSET_KEY = ("asset_workspace_id", "table_id", "asset_type")
_JOURNAL_BYTES = 2 * 1024 * 1024


def _read(table, columns, context):
    return read_lakehouse_table(
        table, store="Metadata", schema=metadata_table_physical_schema(context["config"], table),
        context={**context, "_fabricops_suppress_io_log": True},
    ).select(*columns)


def _rows(frame, limit, offset=0):
    rows = [row.asDict(recursive=True) for row in frame.offset(offset).limit(limit + 1).collect()]
    return {"rows": rows[:limit], "truncated": len(rows) > limit}


def _bounded_json(name):
    from pyspark.sql import functions as F
    return F.when(F.length(F.encode(F.col(name), "UTF-8")) <= _JOURNAL_BYTES, F.col(name)).alias(name)


def _runs(context, start, end, workspace_id="", pipeline_id="", mode="", status="", timezone_name="UTC", version=None):
    from pyspark.sql import functions as F
    frame = _read("METADATA_PIPELINE_RUN", (*_RUN_COLUMNS, "operations"), context)
    frame = frame.where((F.col("started_at").cast("double") >= start.timestamp())
                        & (F.col("started_at").cast("double") < end.timestamp())
                        & F.col("execution_mode").isin("governed", "ungoverned"))
    for name, value in (("workspace_id", workspace_id), ("pipeline_id", pipeline_id), ("execution_mode", mode)):
        if value:
            frame = frame.where(F.col(name) == value)
    success = (F.col("status").isin("succeeded", "ungoverned_completed")
               & F.col("boundary_completed") & F.col("completed_at").isNotNull())
    frame = (frame.withColumn("outcome", F.when(success, "Passing").otherwise("Failing"))
             .withColumn("duration_seconds", F.when(F.col("completed_at") >= F.col("started_at"),
                         F.col("completed_at").cast("double") - F.col("started_at").cast("double"))))
    if version is not None:
        frame = frame.where(F.col("pipeline_version") == version)
    # Status is deliberately applied to each pipeline's latest Run, never to
    # attempts before ranking. Historical failures remain available in drilldown.
    return frame


def _aggregates():
    from pyspark.sql import functions as F
    return [F.count("*").alias("runs"), F.count("duration_seconds").alias("timed_runs"),
            F.percentile_approx("duration_seconds", [0.5, 0.95], 10000).alias("percentiles")]


def _latest(frame, partitions=("workspace_id", "pipeline_id")):
    from pyspark.sql import Window, functions as F
    return frame.withColumn("rank", F.row_number().over(Window.partitionBy(*partitions)
                 .orderBy(F.col("started_at").desc(), F.col("run_id").desc()))).where(F.col("rank") == 1).drop("rank")


def _local_day(column, timezone_name):
    from pyspark.sql import functions as F
    # JSON timestamp formatting accepts its own explicit timezone and therefore
    # avoids depending on, or mutating, the notebook's Spark session timezone.
    return F.get_json_object(F.to_json(F.struct(F.col(column).alias("instant")),
        options={"timeZone": timezone_name, "timestampFormat": "yyyy-MM-dd"}), "$.instant")


def _series(frame, start, end, timezone_name):
    from pyspark.sql import functions as F
    dated = frame.withColumn("day", _local_day("started_at", timezone_name))
    counts = {(r["day"], r["execution_mode"]): r["pipelines"] for r in
              _latest(dated, ("workspace_id", "pipeline_id", "day")).groupBy("day", "execution_mode")
              .agg(F.count("*").alias("pipelines")).collect()}
    metrics = {(r["day"], r["execution_mode"]): r.asDict() for r in
               dated.groupBy("day", "execution_mode").agg(*_aggregates()).collect()}
    zone = ZoneInfo(timezone_name)
    day = start.astimezone(zone).date()
    rows = []
    while datetime.combine(day, time.min, zone) < end:
        for mode in ("governed", "ungoverned"):
            row = metrics.get((day.isoformat(), mode), {"runs": 0, "timed_runs": 0, "percentiles": None})
            rows.append({**row, "bucket": datetime.combine(day, time.min, zone).timestamp(),
                         "execution_mode": mode, "pipelines": counts.get((day.isoformat(), mode), 0)})
        day += timedelta(days=1)
    return rows


def _load_names(context):
    from pyspark.sql import functions as F
    frame = _read("METADATA_PIPELINE_RUN", ("workspace_id", "pipeline_id", "started_at", "run_id", "_notebook_name", "_workspace_name"), context)
    return [r.asDict() for r in _latest(frame).select("workspace_id", "pipeline_id", "_notebook_name", "_workspace_name",
            F.col("started_at").cast("double").alias("started_at")).orderBy("_workspace_name", "_notebook_name", "workspace_id", "pipeline_id").collect()]


def _pipeline_name(row):
    return row.get("_notebook_name") or "Unnamed pipeline · " + str(row["pipeline_id"])[-8:]


def _workspace_name(row):
    return row.get("_workspace_name") or "Unnamed workspace · " + str(row["workspace_id"])[-8:]


def _operations(row):
    if row.get("operations") is None:
        raise ValueError("Operation journal unavailable or exceeds the 2 MiB preview limit.")
    decoded = decode_metadata_row("METADATA_PIPELINE_RUN", {
        "operations": row["operations"], "run_schema_version": row.get("run_schema_version")})
    return [migrate_asset_references(op) for op in decoded["operations"] if op.get("status") != "not_started"]


def _operation_counts(operations):
    def count(role, kind):
        return len({tuple(op.get(k) for k in _ASSET_KEY) for op in operations
                    if op.get("pipeline_role") == role and op.get("asset_type") == kind})
    return {"tables_read": count("source", "TABLE"), "tables_written": count("target", "TABLE"),
            "files_read": count("source", "FILE"), "files_written": count("target", "FILE")}


_DURATION_BANDS = ("<1 min", "1–5 min", "5–15 min", "15–60 min", "≥60 min", "Unknown")
_ROW_BANDS = ("0", "1–10k", "10k–100k", "100k–1m", ">1m", "Unknown")
_DATASET_BANDS = ("0", "1–2", "3–5", "6–10", ">10", "Unknown")


def _workload_bands(raw, version):
    try:
        ops = _operations({"operations": raw, "run_schema_version": version})
    except (ValueError, TypeError, KeyError):
        return "Unknown", "Unknown"
    counts = _operation_counts(ops)
    datasets = sum(counts.values())
    dataset_band = "0" if datasets == 0 else "1–2" if datasets <= 2 else "3–5" if datasets <= 5 else "6–10" if datasets <= 10 else ">10"
    values = []
    for op in ops:
        metrics = op.get("metrics") or {}
        rows = op.get("rows_read") if op["pipeline_role"] == "source" else metrics.get("input_rows")
        if rows is None and op["pipeline_role"] == "source":
            rows = metrics.get("rows_read")
        if not isinstance(rows, int) or isinstance(rows, bool) or rows < 0:
            return "Unknown", dataset_band
        values.append(rows)
    rows = sum(values)
    row_band = "0" if rows == 0 else "1–10k" if rows <= 10000 else "10k–100k" if rows <= 100000 else "100k–1m" if rows <= 1000000 else ">1m"
    return row_band, dataset_band



def _operation_summary(raw, version):
    try:
        ops = _operations({"operations": raw, "run_schema_version": version})
    except (ValueError, TypeError, KeyError):
        return dict.fromkeys((*_operation_counts([]), "read_rows", "write_input_rows", "committed_rows", "output_bytes"))
    result = _operation_counts(ops)
    def total(role, key, fallback=None):
        selected = [op for op in ops if op["pipeline_role"] == role]
        values = []
        for op in selected:
            value = op.get(fallback) if fallback else None
            if value is None:
                value = (op.get("metrics") or {}).get(key)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                return None
            values.append(value)
        return sum(values)
    result.update(read_rows=total("source", "rows_read", "rows_read"),
                  write_input_rows=total("target", "input_rows"),
                  committed_rows=total("target", "rows_committed", "rows_written"),
                  output_bytes=total("target", "output_bytes"))
    return result

def _workload_distribution(latest):
    from pyspark.sql import functions as F
    bands = F.udf(_workload_bands, "struct<rows:string,datasets:string>")
    duration = F.col("duration_seconds")
    frame = latest.withColumn("workload", bands("operations", "run_schema_version"))
    frame = frame.withColumn("duration_band", F.when(duration.isNull(), "Unknown").when(duration < 60, "<1 min")
                .when(duration < 300, "1–5 min").when(duration < 900, "5–15 min")
                .when(duration < 3600, "15–60 min").otherwise("≥60 min"))
    return [r.asDict() for r in frame.select("duration_band", F.col("workload.rows").alias("rows"), F.col("workload.datasets").alias("datasets"))
            .groupBy("duration_band", "rows", "datasets").count().collect()]


def _load_overview(context, filters, limit, page=0, now=None, sort="attention"):
    from pyspark.sql import functions as F
    frame = _runs(context, **filters).cache()
    today_frame = None
    try:
        latest = _latest(frame)
        health = latest.agg(F.count("*").alias("pipelines"), F.count(F.when(F.col("outcome") == "Passing", 1)).alias("passing"),
                            F.count(F.when(F.col("outcome") == "Failing", 1)).alias("failing")).first().asDict()
        if filters.get("status"):
            latest = latest.where(F.col("outcome") == filters["status"])
        selected = frame.join(latest.select("workspace_id", "pipeline_id"), ["workspace_id", "pipeline_id"], "left_semi")
        totals = selected.agg(*_aggregates(), F.countDistinct(F.struct("workspace_id", "pipeline_id")).alias("pipelines"),
                              F.countDistinct("workspace_id").alias("workspaces")).first().asDict()
        workload = _workload_distribution(latest)
        grouped = selected.groupBy("workspace_id", "pipeline_id").agg(*_aggregates())
        prior = frame.alias("prior").join(latest.alias("last"),
            (F.col("prior.workspace_id") == F.col("last.workspace_id"))
            & (F.col("prior.pipeline_id") == F.col("last.pipeline_id"))
            & (F.col("prior.started_at") < F.col("last.started_at"))
            & (F.col("prior.execution_mode") == F.col("last.execution_mode"))
            & F.col("prior.pipeline_version").eqNullSafe(F.col("last.pipeline_version")))
        baseline = prior.where(F.col("prior.outcome") == "Passing").select(
            "prior.workspace_id", "prior.pipeline_id", F.col("prior.duration_seconds").alias("seconds"))
        baseline = baseline.groupBy("workspace_id", "pipeline_id").agg(
            F.percentile_approx("seconds", 0.5, 10000).alias("usual_seconds"), F.count("seconds").alias("baseline_runs"))
        summary_type = "struct<tables_read:long,tables_written:long,files_read:long,files_written:long,read_rows:long,write_input_rows:long,committed_rows:long,output_bytes:long>"
        measured = latest.withColumn("measure", F.udf(_operation_summary, summary_type)(_bounded_json("operations"), F.col("run_schema_version")))
        measured = measured.select(*[c for c in latest.columns if c != "operations"], "measure.*")
        measured = measured.join(grouped, ["workspace_id", "pipeline_id"]).join(baseline, ["workspace_id", "pipeline_id"], "left")
        measured = measured.withColumn("duration_ratio", F.when(F.col("usual_seconds") > 0, F.col("duration_seconds") / F.col("usual_seconds")))
        quantities = ("read_rows", "write_input_rows", "output_bytes")
        workspace_summary = measured.groupBy("workspace_id").agg(F.max_by("_workspace_name", F.struct("started_at", "run_id")).alias("_workspace_name"),
            F.count("*").alias("pipelines"), F.count(F.when(F.col("outcome") == "Failing", 1)).alias("failing"),
            *[F.when(F.count(k) == F.count("*"), F.sum(k)).alias(k) for k in quantities])
        workspaces = [r.asDict() for r in workspace_summary.orderBy(F.col("failing").desc(), "_workspace_name", "workspace_id").collect()]
        ordering = {"attention": [F.col("outcome").asc(), F.col("duration_ratio").desc_nulls_last(), F.col("duration_seconds").desc_nulls_last()],
                    "duration": [F.col("duration_seconds").desc_nulls_last()],
                    "rows": [F.col("read_rows").desc_nulls_last(), F.col("write_input_rows").desc_nulls_last()]}
        summaries = _rows(measured.withColumn("started_at", F.col("started_at").cast("double"))
                          .withColumn("completed_at", F.col("completed_at").cast("double"))
                          .orderBy(*ordering[sort], "_workspace_name", "_notebook_name", "workspace_id", "pipeline_id"), limit, page * limit)
        timezone_name = filters["timezone_name"]
        zone = ZoneInfo(timezone_name)
        now = (now or datetime.now(UTC)).astimezone(zone)
        today_start = datetime.combine(now.date(), time.min, zone)
        today_frame = _runs(context, **{**filters, "start": today_start, "end": now + timedelta(microseconds=1), "status": ""}).cache()
        today = _latest(today_frame).agg(F.count("*").alias("pipelines"),
                 F.count(F.when(F.col("outcome") == "Passing", 1)).alias("passing"),
                 F.count(F.when(F.col("outcome") == "Failing", 1)).alias("failing")).first().asDict()
        return {"totals": totals, "health": health, "workspaces": workspaces, "workload": workload, "today": {**today, "date": now.date().isoformat()}, "pipelines": summaries,
                "series": _series(selected, filters["start"], filters["end"], timezone_name),
                "filters": filters, "generated_at": now, "page": page}
    finally:
        frame.unpersist()
        if today_frame is not None:
            today_frame.unpersist()


def _load_pipeline(context, filters, workspace_id, pipeline_id, limit, page=0):
    from pyspark.sql import Window, functions as F
    selected = {**filters, "workspace_id": workspace_id, "pipeline_id": pipeline_id}
    frame = _runs(context, **selected).cache()
    try:
        prior = Window.partitionBy("workspace_id", "pipeline_id", "execution_mode", "pipeline_version").orderBy(F.unix_micros("started_at")).rangeBetween(Window.unboundedPreceding, -1)
        passed = F.when(F.col("outcome") == "Passing", F.col("duration_seconds"))
        measured = frame.withColumn("usual_seconds", F.percentile_approx(passed, 0.5, 10000).over(prior))
        measured = measured.withColumn("baseline_runs", F.count(passed).over(prior))
        runs = _rows(measured.select(*_RUN_COLUMNS, "outcome", "duration_seconds", "usual_seconds", "baseline_runs")
                     .withColumn("started_at", F.col("started_at").cast("double"))
                     .withColumn("completed_at", F.col("completed_at").cast("double"))
                     .orderBy(F.col("started_at").desc(), F.col("run_id").desc()), limit, page * limit)
        return {"runs": runs, "series": _series(frame, filters["start"], filters["end"], filters["timezone_name"]), "filters": selected}
    finally:
        frame.unpersist()


def _load_run(context, run_id, workspace_id):
    from pyspark.sql import functions as F
    frame = _read("METADATA_PIPELINE_RUN", (*_RUN_COLUMNS, "operations", "failures"), context)
    rows = frame.where((F.col("run_id") == run_id) & (F.col("workspace_id") == workspace_id)).select(
        *[F.col(c).cast("double").alias(c) if c in {"started_at", "completed_at"} else c for c in _RUN_COLUMNS],
        _bounded_json("operations"), _bounded_json("failures")).limit(2).collect()
    if len(rows) != 1:
        raise ValueError("Run unavailable or its identity is ambiguous. Refresh the overview.")
    row = rows[0].asDict(recursive=True)
    row["operations"] = _operations(row)
    if row["failures"] is not None:
        row["failures"] = decode_metadata_row("METADATA_PIPELINE_RUN", {
            "failures": row["failures"], "run_schema_version": row["run_schema_version"]})["failures"]
    return row


def _load_operation_history(context, filters, operation, limit=100):
    """Compare only the selected operation, mode, asset and Pipeline version."""
    from pyspark.sql import functions as F
    source = operation["pipeline_role"] == "source"
    decoded = decode_metadata_dataframe("METADATA_PIPELINE_RUN", _runs(context, **filters)
                                        .select(*_RUN_COLUMNS, "operations"))
    rows = decoded.select("run_id", "pipeline_version", "execution_mode", "started_at", F.explode("operations").alias("op"))
    condition = F.col("op.operation_key") == operation["operation_key"]
    for key in (*_ASSET_KEY, "pipeline_role", "read_mode", "write_mode", "query_sha256"):
        condition = condition & F.col("op." + key).eqNullSafe(F.lit(operation.get(key)))
    rows = rows.where(condition & (F.col("op.status") != "not_started"))
    start = F.to_timestamp("op.started_at").cast("double")
    end = F.to_timestamp("op.completed_at").cast("double")
    metric = "rows_read" if source else "input_rows"
    volume = F.coalesce(F.col("op.rows_read"), F.col("op.metrics.rows_read")) if source else F.col("op.metrics.input_rows")
    result = rows.select("run_id", "pipeline_version", "execution_mode", F.col("started_at").cast("double").alias("started_at"),
                         F.col("op.status").alias("status"), volume.alias("rows"),
                         F.when(end >= start, end - start).alias("duration_seconds"))
    result = result.where(F.col("pipeline_version").eqNullSafe(F.lit(filters.get("version"))))
    loaded = _rows(result.orderBy(F.col("started_at").desc(), F.col("run_id").desc()), limit)
    loaded["metric"] = metric
    return loaded


def _asset_frame(table, columns, context, asset):
    from pyspark.sql import functions as F
    frame = _read(table, columns, context)
    for key in _ASSET_KEY:
        frame = frame.where(F.lower(F.col(key)) == str(asset[key]).lower()) if key == "asset_workspace_id" else frame.where(F.col(key) == asset[key])
    return frame


def _load_asset(context, asset, selected_run_id=None):
    from pyspark.sql import functions as F
    result = {"asset": asset, "unavailable": []}
    requests = {
        "catalogue": ("METADATA_DATA_CATALOGUE", (*_ASSET_KEY, "table_name", "schema_name", "asset_workspace_name", "item_id",
                       "store_type", "layer", "relative_path", "file_format", "is_active", "columns_json", "load_strategy")),
        "contracts": ("METADATA_DATA_CONTRACT", (*_ASSET_KEY, "contract_id", "contract_version", "status")),
        "activations": ("METADATA_DATA_CONTRACT_ACTIVATION", (*_ASSET_KEY, "contract_id", "contract_version", "revision", "status", "activated_at")),
    }
    for name, (table, columns) in requests.items():
        try:
            frame = _asset_frame(table, columns, context, asset)
            if name == "contracts":
                frame = frame.orderBy(F.col("contract_version").desc(), "contract_id")
            elif name == "activations":
                frame = frame.withColumn("activated_at", F.col("activated_at").cast("double")).orderBy(F.col("revision").desc())
            result[name] = _rows(frame, 1 if name != "contracts" else 25)
        except Exception:
            result["unavailable"].append(name)
    try:
        columns = (*_ASSET_KEY, "profile_snapshot_id", "run_id", "column_name", "data_type", "row_count", "null_percent", "distinct_count",
                   "mean_value", "min_value", "max_value", "profile_scope", "profiling_max_rows", "_committed_at")
        profiles = _asset_frame("METADATA_DATA_PROFILED", columns, context, asset)
        latest = profiles.orderBy(F.when(F.col("run_id") == selected_run_id, 0).otherwise(1), F.col("_committed_at").desc(), F.col("profile_snapshot_id").desc()).select("profile_snapshot_id").first()
        result["profile"] = _rows(profiles.where(F.col("profile_snapshot_id") == latest[0])
                                  .withColumn("_committed_at", F.col("_committed_at").cast("double")).orderBy("column_name"), 100) if latest else {"rows": [], "truncated": False}
    except Exception:
        result["unavailable"].append("profile")
    return result


def _text(value):
    if value is None:
        return "Not captured"
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, default=str)
    return escape(str(value))


def _time(value, timezone_name="UTC"):
    if value is None:
        return "Not captured"
    if isinstance(value, datetime):
        return value.astimezone(ZoneInfo(timezone_name)).strftime("%Y-%m-%d %H:%M %Z")
    return datetime.fromtimestamp(value, ZoneInfo(timezone_name)).strftime("%Y-%m-%d %H:%M %Z")


def _duration(value):
    if value is None or value < 0 or not math.isfinite(value):
        return "Not captured"
    if value < 1:
        return "Under 1 second"
    seconds = int(value)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return " ".join(f"{n} {unit}" for n, unit in ((hours, "hr"), (minutes, "min"), (seconds, "sec")) if n)


def _table(title, headers, rows, *, note="", truncated=False):
    body = "".join("<tr>" + "".join(f'<td>{_text(cell)}</td>' for cell in row) + "</tr>" for row in rows)
    if not body:
        body = f'<tr><td colspan="{len(headers)}">No matching records.</td></tr>'
    if truncated:
        note += " More rows available; narrow the selection or use the page controls."
    return (f'<section><h3>{_text(title)}</h3><p>{_text(note)}</p><div class="fo-ops-scroll" tabindex="0" role="region" aria-label="{_text(title)}">'
            '<table><thead><tr>' + ''.join(f'<th scope="col">{_text(h)}</th>' for h in headers) + '</tr></thead><tbody>' + body + '</tbody></table></div></section>')


_STYLE = """<style>
.fo-ops{font:13px/1.5 Segoe UI,Arial,sans-serif;color:#19243A;background:#FFFFFF}
.fo-ops *{box-sizing:border-box}.fo-ops h3{font-size:15px;margin:18px 0 6px}.fo-ops p{color:#52627A;margin:4px 0 10px}
.fo-ops .fo-ops-metrics{display:flex;flex-wrap:wrap;gap:24px;padding:14px 0;border-block:1px solid #DDE3F3}
.fo-ops .fo-ops-outcome{display:grid;grid-template-columns:70px 1fr 100px;gap:12px;align-items:center;margin:10px 0}
.fo-ops .fo-ops-bar{display:block;background:#F6F8FF}
.fo-ops .fo-ops-metrics strong{display:block;font-size:24px;font-weight:650;font-variant-numeric:tabular-nums}
.fo-ops .fo-ops-scroll{max-height:360px;overflow:auto;max-width:100%;border:1px solid #DDE3F3}
.fo-ops table{border-collapse:collapse;width:100%;font-size:12px;min-width:680px;table-layout:fixed}
.fo-ops th{text-align:left;background:#F6F8FF;position:sticky;top:0}
.fo-ops th,.fo-ops td{padding:9px 10px;border-bottom:1px solid #DDE3F3;vertical-align:top;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
.fo-ops .fo-ops-chart{overflow:auto;max-width:100%;margin:12px 0}.fo-ops svg{display:block;width:100%;min-width:640px;max-width:1000px;height:auto}
.fo-ops :focus-visible{outline:2px solid #2563EB;outline-offset:2px}.fo-ops summary{cursor:pointer;margin:12px 0 6px}
.fo-ops-field .widget-inline-hbox{flex-direction:column;align-items:stretch;height:auto}
.fo-ops-field .widget-label{text-align:left;width:auto!important;margin:0 0 4px}
.fo-ops-filters{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(250px,100%),1fr));gap:12px;width:100%}
.fo-ops-pipeline-row{display:flex;flex-wrap:wrap;align-items:center;gap:12px;border-bottom:1px solid #DDE3F3;padding:8px 0}
.fo-ops-native-row{display:grid;grid-template-columns:minmax(160px,1.5fr) minmax(0,4fr);gap:12px;padding:8px 0;border-bottom:1px solid #DDE3F3;width:100%;align-items:center}
.fo-ops-native-row>.widget-button{color:#2563EB;text-align:left;background:transparent;border:0;white-space:normal;height:auto;min-height:36px}
.fo-ops-row-values{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px;align-items:center}
.fo-ops-pipeline-values{grid-template-columns:repeat(6,minmax(0,1fr))}
.fo-ops-row-values small{display:block;color:#52627A;font-size:11px}.fo-ops-row-values strong{font-size:13px}
.fo-ops .fo-ops-timeline{min-width:680px}.fo-ops .fo-ops-time-row{display:grid;grid-template-columns:110px 1fr;gap:12px;align-items:center;min-height:36px}
.fo-ops .fo-ops-track{position:relative;height:24px;background:#F6F8FF;border-inline:1px solid #DDE3F3}
.fo-ops .fo-ops-track span{position:absolute;top:4px;height:16px;min-width:2px;background:#52627A;border-radius:3px}
.fo-ops .fo-ops-axis{display:flex;justify-content:space-between;color:#52627A;font-size:11px;margin-left:122px}
.fo-ops .fo-ops-fail{color:#B91C1C}.fo-ops .fo-ops-pass{color:#15803D}
@media(max-width:720px){.fo-ops-native-row{grid-template-columns:minmax(0,1fr)}.fo-ops-row-values,.fo-ops-pipeline-values{grid-template-columns:repeat(3,minmax(0,1fr))}}
</style>"""


def _wrap(html):
    return _STYLE + '<div class="fo-ops">' + html + '</div>'


def _chart(title, points, *, unit, series_labels, colors=("#7C3AED", "#2563EB"), bounds=None, timezone_name="UTC"):
    """Render true timestamp positions, zero-based values and gaps for missing data."""
    if not points:
        return f'<h3>{_text(title)}</h3><p>No matching measurements.</p>'
    identity = "fo-chart-" + uuid4().hex
    start, end = bounds or (min(p[0] for p in points), max(p[0] for p in points))
    span = max(end - start, 1)
    maximum = max((v for _, values in points for v in values if v is not None and math.isfinite(v)), default=1) or 1
    svg = (f'<h3>{_text(title)}</h3><div class="fo-ops-chart"><svg viewBox="0 0 800 240" role="img" aria-labelledby="{identity}-title {identity}-desc">'
           f'<title id="{identity}-title">{_text(title)}</title><desc id="{identity}-desc">{_text(unit)} over {_text(timezone_name)} time; missing measurements remain gaps.</desc>')
    for i in range(5):
        y = 184 - i * 36
        svg += f'<line x1="80" y1="{y}" x2="768" y2="{y}" stroke="#DDE3F3"/><text x="70" y="{y+4}" text-anchor="end" fill="#52627A" font-size="12">{maximum*i/4:,.1f}</text>'
    svg += f'<text x="80" y="24" fill="#52627A" font-size="12">{_text(unit)}</text>'
    for index, label in enumerate(series_labels):
        segment = []
        for timestamp, values in points + [(end, [None] * len(series_labels))]:
            value = values[index]
            if value is None or not math.isfinite(value):
                if segment:
                    svg += '<polyline points="' + ' '.join(segment) + f'" fill="none" stroke="{colors[index]}" stroke-width="2" stroke-dasharray="{"6 3" if index else "none"}"/>'
                segment = []
                continue
            x, y = 80 + 688 * (timestamp - start) / span, 184 - 144 * value / maximum
            segment.append(f'{x:.2f},{y:.2f}')
            svg += f'<circle cx="{x:.2f}" cy="{y:.2f}" r="2.5" fill="{colors[index]}"><title>{_text(_time(timestamp, timezone_name))}: {_text(label)} {value:,.2f}</title></circle>'
        svg += f'<line x1="{80 + index*300}" y1="230" x2="{100 + index*300}" y2="230" stroke="{colors[index]}" stroke-width="2" stroke-dasharray="{"6 3" if index else "none"}"/>'
        svg += f'<text x="{110 + index*300}" y="234" fill="{colors[index]}" font-size="12">{_text(label)}</text>'
    for x, timestamp, align in ((80, start, "start"), (424, (start + end) / 2, "middle"), (768, end, "end")):
        svg += f'<text x="{x}" y="210" text-anchor="{align}" fill="#52627A" font-size="12">{_text(datetime.fromtimestamp(timestamp, ZoneInfo(timezone_name)).strftime("%d %b"))}</text>'
    return svg + '</svg></div>'


def _render_series(rows, timezone_name="UTC"):
    modes = ("governed", "ungoverned")
    buckets = sorted({r["bucket"] for r in rows})
    lookup = {(r["bucket"], r["execution_mode"]): r for r in rows}
    counts, durations = [], []
    for bucket in buckets:
        pair = [lookup[(bucket, mode)] for mode in modes]
        counts.append((bucket, [r["pipelines"] for r in pair]))
        durations.append((bucket, [r["percentiles"][0] / 60 if r["percentiles"] else None for r in pair]))
    html = _chart("Pipelines by day", counts, unit="Pipelines", series_labels=("Governed", "Ungoverned"), timezone_name=timezone_name)
    html += _chart("Median Run duration by day", durations, unit="Minutes", series_labels=("Governed", "Ungoverned"), timezone_name=timezone_name)
    html += "<details><summary>Daily values</summary>" + _table("By day", ("Date", "Execution", "Pipelines", "Runs", "Median", "P95"),
        [(datetime.fromtimestamp(r["bucket"], ZoneInfo(timezone_name)).date(), r["execution_mode"].capitalize(), r["pipelines"], r["runs"],
          _duration((r["percentiles"] or [None, None])[0]), _duration((r["percentiles"] or [None, None])[1])) for r in rows]) + "</details>"
    return html


def _render_health(health):
    total = health["pipelines"]
    html = '<h3>Latest pipeline outcomes in period</h3>'
    if not total:
        return html + '<p>No Runs in this period.</p>'
    for label, key, color in (("Passing", "passing", "#15803D"), ("Failing", "failing", "#B91C1C")):
        count = health[key]
        percentage = count / total * 100
        html += (f'<div class="fo-ops-outcome"><span>{label}</span><span class="fo-ops-bar">'
                 f'<span style="display:block;height:16px;width:{percentage:.2f}%;background:{color}"></span></span>'
                 f'<span>{count:,} ({percentage:.0f}%)</span></div>')
    return html + '<p>One latest Run per pipeline and execution workspace. Earlier failures cleared by a pass are excluded.</p>'


def _render_workload(records, metric="rows"):
    bands = list(_ROW_BANDS if metric == "rows" else _DATASET_BANDS)
    durations = list(_DURATION_BANDS)
    if not any(r[metric] == "Unknown" for r in records):
        bands.remove("Unknown")
    if not any(r["duration_band"] == "Unknown" for r in records):
        durations.remove("Unknown")
    counts = {(duration, band): sum(r["count"] for r in records if r["duration_band"] == duration and r[metric] == band)
              for duration in durations for band in bands}
    maximum = max(counts.values(), default=0) or 1
    if not records:
        return '<h3>Pipeline count by duration and workload</h3><p>No matching pipelines.</p>'
    html = '<h3>Pipeline count by duration and workload</h3><div class="fo-ops-scroll" role="region" aria-label="Pipeline duration and workload" tabindex="0"><table><thead><tr><th scope="col">Duration</th>'
    html += ''.join(f'<th scope="col">{_text(b)}</th>' for b in bands) + '</tr></thead><tbody>'
    for duration in durations:
        html += '<tr><th scope="row">' + _text(duration) + '</th>'
        for band in bands:
            count = counts[(duration, band)]
            opacity = 0.04 + 0.26 * count / maximum
            html += f'<td style="text-align:center;background:rgba(25,36,58,{opacity:.3f})">{count}</td>'
        html += '</tr>'
    note = ('Rows handled = Read rows + Write input rows. Repeated rows across operations count again; missing measurements are Unknown.'
            if metric == "rows" else 'Datasets = distinct Read assets + distinct Write assets in the latest Run, including files.')
    return html + '</tbody></table></div><p>Each pipeline counts once, using its latest Run. ' + note + '</p>'


def _render_overview(data):
    t, today = data["totals"], data["today"]
    timezone_name = data["filters"]["timezone_name"]
    percent = f'{100 * today["passing"] / today["pipelines"]:.0f}%' if today["pipelines"] else "No Runs yet"
    html = '<div class="fo-ops-metrics">' + ''.join(f'<div>{_text(k)}<strong>{_text(v)}</strong></div>' for k, v in (
        ("Pipelines passing today", percent), ("Workspaces in period", t["workspaces"]),
        ("Pipelines in period", t["pipelines"]), ("Run attempts in period", t["runs"]))) + '</div>'
    html += f'<p>Today: {_text(today["date"])} · {_text(timezone_name)}. Latest Run per pipeline; incomplete counts as failing.</p>'
    first_day = data["filters"]["start"].astimezone(ZoneInfo(timezone_name)).date()
    last_day = (data["filters"]["end"].astimezone(ZoneInfo(timezone_name)) - timedelta(microseconds=1)).date()
    html += f'<p>Period: {first_day} through {last_day}.</p>'
    return _wrap(html)



def _quantity(value):
    return "Not captured" if value is None else f"{value:,}"


def _comparison(row):
    ratio = row.get("duration_ratio")
    count = row.get("baseline_runs") or 0
    if ratio is None:
        return "No prior baseline"
    return f"{ratio:.1f}× prior median · {count} Runs"


def _render_pipeline_values(row):
    values = (("Latest status", row["outcome"]), ("Elapsed", _duration(row.get("duration_seconds"))),
              ("Vs prior Runs", _comparison(row)), ("Rows read", _quantity(row.get("read_rows"))), ("Write input rows", _quantity(row.get("write_input_rows"))),
              ("Inputs / outputs", _quantity(None if row.get("tables_read") is None else row["tables_read"] + (row.get("files_read") or 0)) + " / " + _quantity(None if row.get("tables_written") is None else row["tables_written"] + (row.get("files_written") or 0))))
    return _wrap('<div class="fo-ops-row-values fo-ops-pipeline-values">' + ''.join(f'<div><small>{_text(k)}</small><strong class="{"fo-ops-fail" if v == "Failing" else ""}">{_text(v)}</strong></div>' for k, v in values) + '</div>')


def _render_workspace(row):
    return _wrap('<p>' + f'{row["pipelines"]:,} pipelines · {row["failing"]:,} failing · ' +
        f'Rows read: {_quantity(row.get("read_rows"))} · Write input rows: {_quantity(row.get("write_input_rows"))} · ' +
        f'Recorded output bytes: {_quantity(row.get("output_bytes"))}' + '</p>')


def _operation_duration(op):
    try:
        start = datetime.fromisoformat(str(op["started_at"]).replace("Z", "+00:00"))
        end = datetime.fromisoformat(str(op["completed_at"]).replace("Z", "+00:00"))
        seconds = (end - start).total_seconds()
        return seconds if seconds >= 0 else None
    except (KeyError, ValueError, TypeError):
        return None


def _row_measure(op):
    metrics = op.get("metrics") or {}
    source = op.get("pipeline_role") == "source"
    count = op.get("rows_read" if source else "rows_written")
    if count is None:
        count = metrics.get("rows_read" if source else "rows_committed")
    if count is not None:
        return f'{count:,} ' + ("read" if source else "committed")
    if not source and metrics.get("input_rows") is not None:
        return f'{metrics["input_rows"]:,} processed; committed not captured'
    return "Not captured"


def _asset_label(op):
    destination = op.get("destination") or {}
    return (destination.get("relative_path") if op.get("asset_type") == "FILE" else None) or '.'.join(str(v) for v in (destination.get("schema"), destination.get("table_name")) if v) or op.get("table_id") or "Unknown"


def _instant(value):
    try:
        if isinstance(value, (float, int)):
            return float(value)
        if isinstance(value, datetime):
            return value.timestamp() if value.tzinfo else None
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.timestamp() if parsed.tzinfo else None
    except (ValueError, TypeError):
        return None


def _timeline(run, timezone_name):
    start, end = _instant(run.get("started_at")), _instant(run.get("completed_at"))
    if start is None or end is None or end < start:
        return '<h3>Operation timeline</h3><p>Complete Run boundaries not captured.</p>'
    span = max(end - start, 1)
    html = '<h3>Operation timeline</h3><p>Shared elapsed-time axis. Read / Write includes its child activities.</p><div class="fo-ops-scroll" tabindex="0" role="region" aria-label="Operation timeline"><div class="fo-ops-timeline">'
    html += '<div class="fo-ops-axis">' + ''.join(f'<span>{"0 sec" if i == 0 else _duration((end-start) * i / 4)}</span>' for i in range(5)) + '</div>'
    intervals = []
    for i, op in enumerate(run["operations"]):
        a, b = _instant(op.get("started_at")), _instant(op.get("completed_at"))
        role = "Read" if op["pipeline_role"] == "source" else "Write"
        html += f'<div class="fo-ops-time-row"><span>{role} {i+1}</span><div class="fo-ops-track">'
        if a is not None and b is not None and start <= a <= b <= end:
            intervals.append((a, b))
            color = '#B91C1C' if op.get("status") in {"failed", "blocked"} else '#2563EB' if role == "Write" else '#52627A'
            title = f'{_asset_label(op)} · {_duration(b-a)} · {_time(a, timezone_name)} → {_time(b, timezone_name)}'
            html += f'<span style="left:{100*(a-start)/span:.4f}%;width:{100*(b-a)/span:.4f}%;background:{color}" title="{_text(title)}"></span>'
        else:
            html += '<small>Timing not captured or outside Run boundaries</small>'
        html += '</div></div>'
    covered, right = 0, start
    for a, b in sorted(intervals):
        covered += max(0, b - max(a, right))
        right = max(right, b)
    html += '</div></div>'
    if len(intervals) == len(run["operations"]):
        html += f'<p>Other / untracked time: {_duration(max(0, end-start-covered))}. Overlapping operations count once.</p>'
    else:
        html += '<p>Other / untracked time unavailable: some operation timings are missing.</p>'
    return html


def _render_run(run, timezone_name="UTC", workspace_names=None):
    counts = _operation_counts(run["operations"])
    label = "Passing" if run["status"] in {"succeeded", "ungoverned_completed"} and run.get("boundary_completed") and run.get("completed_at") is not None else "Failing"
    start, end = _instant(run.get("started_at")), _instant(run.get("completed_at"))
    elapsed = end-start if start is not None and end is not None and end >= start else None
    summary = _operation_summary(json.dumps(run["operations"], default=str), run.get("run_schema_version"))
    html = '<div class="fo-ops-metrics">' + ''.join(f'<div>{_text(k)}<strong>{_text(v)}</strong></div>' for k, v in (
        ("Selected Run", label), ("Elapsed", _duration(elapsed)), ("Rows read", _quantity(summary["read_rows"])),
        ("Write input rows", _quantity(summary["write_input_rows"])),
        ("Inputs → outputs", f'{counts["tables_read"]+counts["files_read"]} → {counts["tables_written"]+counts["files_written"]}'))) + '</div>'
    html += f'<p>{_time(run["started_at"], timezone_name)} · {_text(run["execution_mode"])}</p>'
    html += '<p>Vs prior passing Runs: ' + _text(_comparison(run)) + '</p>'
    html += _timeline(run, timezone_name)
    if run.get("failures"):
        html += _table("Recorded failures", ("Code", "Exception type"), [(r.get("code"), r.get("exception_type")) for r in run["failures"]])
    return _wrap(html)


def _render_operation(op, run, timezone_name):
    metrics = op.get("metrics") or {}
    source = op["pipeline_role"] == "source"
    role = "Read" if source else "Write"
    html = f'<h3>{role} · {_text(_asset_label(op))} · {_duration(_operation_duration(op))}</h3>'
    html += _table("This operation", ("Measure", "Recorded value"), [
        ("Outcome", op.get("status")), ("Mode", op.get("read_mode") if source else op.get("write_mode")),
        ("Rows", _row_measure(op)), ("Write input rows", metrics.get("input_rows")),
        ("Columns" if source else "Input columns", metrics.get("columns") if source else metrics.get("input_columns")),
        ("Output bytes", metrics.get("output_bytes")), ("Started", _time(_instant(op.get("started_at")), timezone_name)),
        ("Completed", _time(_instant(op.get("completed_at")), timezone_name))],
        note="Rows and columns describe shape; output bytes, where captured, describe physical file output.")
    return _wrap(html)


def _render_operation_checks(op):
    stages = op.get("stages") or []
    if not stages:
        return ""
    opened = ' open' if any(r.get("status") in {"failed", "blocked"} for r in stages) else ''
    return _wrap('<details' + opened + '><summary>Profiling and checks</summary>' + _table("Recorded stages", ("Stage", "Outcome", "Evaluation"),
        [(r["stage"], r["status"], r.get("evaluation_status")) for r in stages], note="Stage durations are not retained in Run metadata.") + '</details>')


def _render_operation_identifiers(op, run):
    return _wrap('<details><summary>Contract used and technical identifiers</summary>' + _table("Selected operation identifiers", ("Field", "Value"),
        [(k, op.get(k)) for k in (*_ASSET_KEY, "contract_id", "contract_version", "payload_sha256", "operation_key")] + [("run_id", run["run_id"])]) + '</details>')


def _render_asset(data, timezone_name="UTC", selected_run_id=None):
    html = ''
    profiles = data.get("profile", {}).get("rows", [])
    if profiles:
        profile = profiles[0]
        origin = "Selected Run" if profile["run_id"] == selected_run_id else "Different Run — latest available snapshot"
        html += f'<p><strong>{origin}</strong> · {_time(profile["_committed_at"], timezone_name)} · Run {_text(profile["run_id"])}</p>'
    for name in data["unavailable"]:
        html += f'<p role="alert">{_text(name.capitalize())} unavailable. Check metadata access and schema.</p>'
    profiles = data.get("profile", {}).get("rows", [])
    if "profile" in data:
        note = "No saved profile."
        if profiles:
            first = profiles[0]
            note = f'Saved snapshot {first["profile_snapshot_id"]}; Run {first["run_id"]}; scope {first["profile_scope"]}; row limit {first.get("profiling_max_rows") if first.get("profiling_max_rows") is not None else "none recorded"}; committed {_time(first["_committed_at"], timezone_name)}.'
        html += _table("Saved profile", ("Column", "Type", "Profiled rows", "Null %", "Distinct", "Mean", "Min", "Max"),
                       [(r["column_name"], r["data_type"], r["row_count"], r["null_percent"], r["distinct_count"], r["mean_value"], r["min_value"], r["max_value"]) for r in profiles],
                       note=note, truncated=data["profile"]["truncated"])
    html += '<details><summary>Catalogue, schema and configured Contracts</summary>'
    catalogue = data.get("catalogue", {}).get("rows", [])
    if catalogue:
        row = catalogue[0]
        html += _table("Catalogue", ("Name", "Value"), [(k.replace('_', ' ').capitalize(), row[k]) for k in
                       ("table_name", "schema_name", "asset_type", "asset_workspace_name", "asset_workspace_id", "store_type", "layer", "load_strategy", "is_active")],
                       note="Current Catalogue entry; it may differ from the selected Run.")
        try:
            columns = decode_metadata_row("METADATA_DATA_CATALOGUE", {"columns_json": row["columns_json"]})["columns_json"] or []
            html += _table("Observed schema", ("Column", "Type"), [(c["column_name"], c["data_type"]) for c in columns[:100]], truncated=len(columns) > 100)
        except (TypeError, ValueError, KeyError):
            html += '<p>Observed schema unavailable.</p>'
        if data["catalogue"]["truncated"]:
            html += '<p role="alert">Conflicting Catalogue entries; verify the asset identity.</p>'
    elif "catalogue" not in data["unavailable"]:
        html += '<p>No Catalogue entry for this exact asset.</p>'
    if "contracts" in data:
        html += "<p>Contract configured: " + ("Yes, saved versions below." if data["contracts"]["rows"] else "No saved Contract for this asset.") + "</p>"
        html += _table("Configured Contracts", ("Contract", "Version", "Status"),
                       [(r["contract_id"], r["contract_version"], r["status"]) for r in data["contracts"]["rows"]],
                       truncated=data["contracts"]["truncated"], note="Current saved versions for this asset; presence does not mean activated or used by this Run.")
    if "activations" in data:
        html += _table("Latest Contract activation revision", ("Contract", "Version", "Status", "Activated"),
                       [(r["contract_id"], r["contract_version"], r["status"], _time(r["activated_at"], timezone_name)) for r in data["activations"]["rows"]])
    html += '</details>'
    return _wrap(html)


def widget_operations_dashboard(*, days: int = 1, workspace_id: str | None = None, row_limit: int = 25, context: dict | None = None) -> dict:
    """Display pipeline performance and dataset details inside a Fabric notebook.

    Parameters
    ----------
    days : int, default=1
        Initial calendar-day window, from 1 to 90 days; 1 means Today.
        Dates, daily buckets and labels follow the configured audit_timezone.
        Controls also allow a custom inclusive date range up to 366 days.
    workspace_id : str | None, optional
        Exact execution workspace filter. None includes accessible workspaces.
    row_limit : int, default=25
        Pipelines and Runs per page, from 1 to 100. Aggregates cover the full
        selected timeframe independently of pagination.
    context : dict | None, optional
        Context from setup_notebook, including the configured Metadata store.

    Returns
    -------
    dict
        Displayed widget, controls, current snapshot state and refresh action.
        Click a pipeline, select a Run and open a dataset for additional detail.

    Raises
    ------
    ValueError
        If arguments or the selected date range are invalid.
    RuntimeError
        If configuration, Spark or notebook widget support is unavailable.

    Notes
    -----
    Preview API. Reads existing Metadata tables without creating reporting
    tables or scanning business data. Run start time determines timeframe
    membership. Each date uses midnight boundaries in the configured timezone.
    Latest Run per execution workspace/Pipeline ID determines Passing/Failing;
    incomplete and failed are Failing. A later pass clears earlier failures.
    The Today KPI counts each pipeline once, independently of the history dates
    and status toggle, but respects workspace and pipeline selections.
    Governed and Ungoverned use separate daily lines. Duration statistics retain
    all attempts of the selected pipelines. Missing measurements stay unavailable.
    Workspace groups contain ranked, clickable pipeline rows. Read rows and Write
    input rows stay separate. Prior median excludes the latest Run and uses only
    earlier passing Runs of the same version/mode in the selected period.
    Optional distributions group latest Run durations by recorded workload.
    Missing measurements have an Unknown bin, never an estimated zero.
    The selected Run timeline uses recorded operation boundaries on a shared
    elapsed-time axis; overlapping operations count once for untracked time.
    Stage outcomes are retained; individual stage durations are not available.
    Distinct TABLE/FILE counts use started operations in the latest matching Run.
    Per-operation rows follow Finalize: returned rows for Reads, committed rows
    for Writes, or explicitly labelled input rows when commits are unavailable.
    Catalogue, Contracts and activations are current metadata, displayed separately
    from the historical Contract pinned to an operation. Profiles prefer the
    selected Run, falling back to the latest saved snapshot with clear provenance.
    Saved sample values load only on request, using the existing exact-snapshot
    sample validator. Never queries the underlying dataset or captures new data.
    Optional source failures are labelled unavailable. Refresh clears old details.
    Share saved notebook output only with the intended metadata/sample audience.

    Examples
    --------
    >>> dashboard = widget_operations_dashboard(context=context)
    >>> dashboard["refresh"]()

    """
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 90:
        raise ValueError("days must be an integer from 1 to 90.")
    if isinstance(row_limit, bool) or not isinstance(row_limit, int) or not 1 <= row_limit <= 100:
        raise ValueError("row_limit must be an integer from 1 to 100.")
    if workspace_id is not None and not isinstance(workspace_id, str):
        raise ValueError("workspace_id must be text or None.")
    from IPython import display as ip

    widgets = shared.require_ipywidgets()
    config, _, runtime = resolve_fabric_context(context=context)
    routed = {**runtime, "config": config}
    timezone_name = get_audit_timezone(config)
    today = datetime.now(ZoneInfo(timezone_name)).date()
    def field(label, control):
        control.description = label
        control.style.description_width = "initial"
        box = widgets.VBox([control], layout=widgets.Layout(min_width="0", width="100%"))
        box.add_class("fo-ops-field")
        return box
    options = [("Today", 1), ("Last 7 days", 7), ("Last 30 days", 30), ("Last 90 days", 90), ("Custom", 0)]
    period = widgets.Dropdown(options=options, value=days if days in (1, 7, 30, 90) else 0, layout=widgets.Layout(width="100%"))
    start = widgets.DatePicker(value=today - timedelta(days=days - 1), layout=widgets.Layout(width="100%"))
    end = widgets.DatePicker(value=today, layout=widgets.Layout(width="100%"))
    workspace_selector = shared.render_searchable_selector(widgets=widgets, label="Workspace", rows=[],
        label_fn=_workspace_name, value_fn=lambda r: r["workspace_id"], empty_label="All workspaces", placeholder="Search workspaces…")
    pipeline_selector = shared.render_searchable_selector(widgets=widgets, label="Pipeline", rows=[],
        label_fn=lambda r: _pipeline_name(r) + " · " + _workspace_name(r),
        value_fn=lambda r: json.dumps([r["workspace_id"], r["pipeline_id"]]), empty_label="All pipelines", placeholder="Search pipelines…")
    workspace, pipeline = workspace_selector["selector"], pipeline_selector["selector"]
    outcome = widgets.ToggleButtons(options=[("All", ""), ("Passing", "Passing"), ("Failing", "Failing")], value="",
                                    description="Show", layout=widgets.Layout(width="100%"))
    refresh_button = widgets.Button(description="Refresh overview")
    previous, next_button = widgets.Button(description="Previous pipelines"), widgets.Button(description="Next pipelines")
    failing_today = widgets.Button(description="View today’s failing pipelines")
    report, status, trends = widgets.HTML(), widgets.HTML(), widgets.HTML()
    health_report, workload_report = widgets.HTML(), widgets.HTML()
    rank = widgets.Dropdown(options=[("Needs attention", "attention"), ("Longest duration", "duration"), ("Most rows read", "rows")], value="attention", description="Order", layout=widgets.Layout(width="100%"))
    back_overview = widgets.Button(description="All workspaces")
    back_pipeline = widgets.Button(description="Pipeline", disabled=True)
    breadcrumb = widgets.HTML()
    navigation = widgets.HBox([back_overview, back_pipeline, breadcrumb], layout=widgets.Layout(flex_flow="row wrap"))
    workload_metric = widgets.ToggleButtons(options=[("Rows handled", "rows"), ("Datasets read / written", "datasets")], value="rows")
    def workload_changed(_change):
        if state["snapshot"]:
            workload_report.value = _wrap(_render_workload(state["snapshot"]["workload"], workload_metric.value))
    workload_metric.observe(workload_changed, names="value")
    pipeline_buttons = widgets.VBox(layout=widgets.Layout(width="100%"))
    detail, run_report, asset_report, sample_report, history_report, pipeline_trends = (widgets.HTML() for _ in range(6))
    operation_report, origin_report, checks_report, identifiers_report = (widgets.HTML() for _ in range(4))
    operation_buttons = widgets.VBox(layout=widgets.Layout(width="100%"))
    run_picker = widgets.Dropdown(options=[], description="Run", layout=widgets.Layout(width="100%"))
    previous_runs, next_runs = widgets.Button(description="Previous Runs"), widgets.Button(description="Next Runs")
    operation_picker = widgets.Dropdown(options=[], description="Dataset", layout=widgets.Layout(width="100%"))
    asset_button, compare_button = widgets.Button(description="Open dataset", disabled=True), widgets.Button(description="Compare operation", disabled=True)
    sample_button = widgets.Button(description="Load saved sample", disabled=True)
    distribution = widgets.Accordion(children=[widgets.VBox([health_report, workload_metric, workload_report])], selected_index=None)
    distribution.set_title(0, "Outcome and workload distributions")
    overview_tab = widgets.VBox([report, failing_today, rank, widgets.HTML(_wrap('<h3>Workspaces → pipelines</h3><p>Latest Run workload. Prior median uses earlier passing Runs in this period with the same version and execution mode.</p>')), pipeline_buttons, widgets.HBox([previous, next_button]), trends, distribution], layout=widgets.Layout(width="100%"))
    pipeline_tab = widgets.VBox([detail, run_picker, widgets.HBox([previous_runs, next_runs]), run_report,
                                operation_buttons, pipeline_trends], layout=widgets.Layout(width="100%"))
    dataset_tab = widgets.VBox([operation_report, origin_report, sample_button, sample_report, checks_report, asset_report, identifiers_report, compare_button, history_report], layout=widgets.Layout(width="100%"))
    tabs = widgets.Tab(children=[overview_tab, pipeline_tab, dataset_tab], layout=widgets.Layout(width="100%"))
    for i, label in enumerate(("Overview", "Pipeline", "Dataset")):
        tabs.set_title(i, label)
    state = {"snapshot": None, "filters": None, "pipeline": None, "run": None, "asset": None, "page": 0, "run_page": 0, "updating": False, "timezone_name": timezone_name, "names": [], "date_updating": False}
    def clear_details():
        state.update(pipeline=None, run=None, asset=None)
        detail.value = run_report.value = operation_report.value = origin_report.value = checks_report.value = identifiers_report.value = asset_report.value = sample_report.value = history_report.value = pipeline_trends.value = ""
        operation_buttons.children = []
        back_pipeline.disabled = True
        breadcrumb.value = ""
        run_picker.options = []
        operation_picker.options = []
        sample_button.disabled = asset_button.disabled = compare_button.disabled = True
        previous_runs.disabled = next_runs.disabled = True
        detail.value = _wrap("<p>Open a pipeline from Overview.</p>")
        asset_report.value = _wrap("<p>Open a dataset from the Pipeline tab.</p>")
    def guarded(action):
        refresh_button.disabled = True
        status.value = '<p role="status" aria-live="polite">Loading metadata…</p>'
        try:
            result = action()
            status.value = ""
            return result
        except Exception:
            status.value = '<p role="alert">Metadata unavailable. Check the selected interval, metadata access and schema, then refresh.</p>'
            raise
        finally:
            refresh_button.disabled = False
    def event(action):
        def clicked(_event):
            try:
                guarded(action)
            except Exception:
                pass  # A visible error replaces failed results; public actions raise.
        return clicked
    def update_breadcrumb():
        run = state["run"]
        if not run:
            return
        filters = state["pipeline"]["filters"]
        row = next((r for r in state["names"] if (r["workspace_id"], r["pipeline_id"]) == (filters["workspace_id"], filters["pipeline_id"])), filters)
        back_pipeline.description = _pipeline_name(row)
        back_pipeline.disabled = False
        label = _workspace_name(row) + " → " + _time(run["started_at"], state["timezone_name"])
        if state["asset"]:
            label += " → " + _asset_label(selected_operation())
        breadcrumb.value = _wrap('<p>' + _text(label) + '</p>')
    back_overview.on_click(lambda _: setattr(tabs, "selected_index", 0))
    back_pipeline.on_click(lambda _: setattr(tabs, "selected_index", 1))
    def operation_changed(_change):
        state["asset"] = None
        operation_report.value = origin_report.value = checks_report.value = identifiers_report.value = asset_report.value = sample_report.value = history_report.value = ""
        sample_button.disabled = True
    operation_picker.observe(operation_changed, names="value")
    def selected_operation():
        if not state["run"] or operation_picker.value is None:
            raise ValueError("Select a Run and dataset first.")
        return state["run"]["operations"][operation_picker.value]
    def load_run():
        state.update(run=None, asset=None)
        run_report.value = operation_report.value = origin_report.value = checks_report.value = identifiers_report.value = asset_report.value = sample_report.value = history_report.value = ""
        sample_button.disabled = asset_button.disabled = compare_button.disabled = True
        operation_picker.options = []
        if run_picker.value is None:
            return
        run = _load_run(routed, run_picker.value, state["pipeline"]["filters"]["workspace_id"])
        state["run"] = run
        baseline = next((r for r in state["pipeline"]["runs"]["rows"] if r["run_id"] == run["run_id"]), {})
        run.update({k: baseline.get(k) for k in ("usual_seconds", "baseline_runs")})
        run["duration_ratio"] = (baseline["duration_seconds"] / baseline["usual_seconds"]
                                 if baseline.get("usual_seconds") and baseline.get("duration_seconds") is not None else None)
        run_report.value = _render_run(run, state["timezone_name"], {r["workspace_id"]: _workspace_name(r) for r in state["names"]})
        operation_picker.options = [(f'{"Read" if o["pipeline_role"] == "source" else "Write"} · {_asset_label(o)} · {o.get("read_mode") or o.get("write_mode") or "Unknown mode"}', i)
                                    for i, o in enumerate(run["operations"])]
        operation_picker.value = 0 if run["operations"] else None
        asset_button.disabled = compare_button.disabled = not bool(run["operations"])
        buttons = []
        for i, op in enumerate(run["operations"]):
            role = "Read" if op["pipeline_role"] == "source" else "Write"
            button = widgets.Button(description=_asset_label(op), tooltip=f"{role} {i+1} · Open operation details", layout=widgets.Layout(width="100%"))
            def select_operation(i=i):
                operation_picker.value = i
                open_asset()
            button.on_click(event(select_operation))
            metrics = op.get("metrics") or {}
            columns = metrics.get("columns" if role == "Read" else "input_columns")
            values = (("Activity", f"{role} {i+1}"), ("Rows", _row_measure(op) + (f' · {_quantity(metrics["input_rows"])} input' if role == "Write" and metrics.get("input_rows") is not None else "")), ("Columns", _quantity(columns)),
                      ("Duration", _duration(_operation_duration(op))), ("Mode / outcome", f'{op.get("read_mode") or op.get("write_mode") or "Not captured"} · {op.get("status")}'))
            summary = widgets.HTML(_wrap('<div class="fo-ops-row-values">' + ''.join(f'<div><small>{_text(k)}</small><strong>{_text(v)}</strong></div>' for k, v in values) + '</div>'))
            line = widgets.Box([button, summary], layout=widgets.Layout(width="100%"))
            line.add_class("fo-ops-native-row")
            buttons.append(line)
        operation_buttons.children = [widgets.HTML(_wrap('<h3>Operations</h3><p>Select a table or file to inspect this operation.</p>')), *buttons]
        update_breadcrumb()
    def open_pipeline(row, run_page=0):
        clear_details()
        state["run_page"] = run_page
        state["updating"] = True
        try:
            loaded = _load_pipeline(routed, state["filters"], row["workspace_id"], row["pipeline_id"], row_limit, run_page)
            state["pipeline"] = loaded
            row = next((r for r in state["names"] if (r["workspace_id"], r["pipeline_id"]) == (row["workspace_id"], row["pipeline_id"])), row)
            detail.value = _wrap(f'<h3>{_text(_pipeline_name(row))}</h3><p>{_text(_workspace_name(row))}</p>')
            pipeline_trends.value = _wrap('<details><summary>Daily pipeline trends</summary>' + _render_series(loaded["series"], state["timezone_name"]) + '</details>')
            run_picker.options = [(f'{_time(r["started_at"], state["timezone_name"])} · {r["outcome"]} · {r["execution_mode"]}', r["run_id"]) for r in loaded["runs"]["rows"]]
            run_picker.value = loaded["runs"]["rows"][0]["run_id"] if loaded["runs"]["rows"] else None
            previous_runs.disabled = run_page == 0
            next_runs.disabled = not loaded["runs"]["truncated"]
        finally:
            state["updating"] = False
        load_run()
        tabs.selected_index = 1
    def move_runs(delta):
        f = state["pipeline"]["filters"]
        open_pipeline({"workspace_id": f["workspace_id"], "pipeline_id": f["pipeline_id"]}, state["run_page"] + delta)
    def pipeline_choices(_change=None):
        selected = pipeline.value
        rows = [r for r in state["names"] if not workspace.value or r["workspace_id"] == workspace.value]
        pipeline.refresh_rows(rows, selected=selected)
    workspace.observe(pipeline_choices, names="value")
    def refresh_names():
        selected_workspace = workspace.value or (workspace_id if not state["names"] else "")
        selected_pipeline = pipeline.value
        state["names"] = _load_names(routed)
        workspaces = {}
        for row in sorted(state["names"], key=lambda r: r["started_at"] or 0):
            workspaces[row["workspace_id"]] = row
        if selected_workspace and selected_workspace not in workspaces:
            raise ValueError("Selected workspace has no recorded Run metadata. Reopen with an available workspace.")
        workspace.refresh_rows(sorted(workspaces.values(), key=_workspace_name), selected=selected_workspace)
        pipeline_choices()
        pipeline.refresh_rows([r for r in state["names"] if not workspace.value or r["workspace_id"] == workspace.value], selected=selected_pipeline)
    def apply_overview(reset=True):
        state["snapshot"] = None
        report.value = trends.value = health_report.value = workload_report.value = ""
        pipeline_buttons.children = []
        state["updating"] = True
        try:
            clear_details()
            if reset:
                refresh_names()
        finally:
            state["updating"] = False
        state["snapshot"] = None
        report.value = trends.value = health_report.value = workload_report.value = ""
        pipeline_buttons.children = []
        if reset:
            state["page"] = 0
            if period.value:
                preset(None)
            if start.value is None or end.value is None or end.value < start.value or (end.value - start.value).days >= 366:
                raise ValueError("Select a date range from 1 to 366 days.")
            state["timezone_name"] = get_audit_timezone(config)
            zone = ZoneInfo(state["timezone_name"])
            first = datetime.combine(start.value, time.min, zone)
            last = datetime.combine(end.value + timedelta(days=1), time.min, zone)
            selected_workspace, selected_pipeline = workspace.value or "", ""
            if pipeline.value:
                selected_workspace, selected_pipeline = json.loads(pipeline.value)
            state["filters"] = {"start": first, "end": last, "workspace_id": selected_workspace, "pipeline_id": selected_pipeline,
                                "status": outcome.value, "timezone_name": state["timezone_name"]}
        data = _load_overview(routed, state["filters"], row_limit, state["page"], sort=rank.value)
        state["snapshot"] = data
        report.value = _render_overview(data)
        health_report.value = _wrap(_render_health(data["health"]))
        workload_report.value = _wrap(_render_workload(data["workload"], workload_metric.value))
        trends.value = _wrap('<details><summary>Daily trends</summary>' + _render_series(data["series"], state["timezone_name"]) + '</details>')
        failing_today.disabled = not data["today"]["failing"]
        groups = []
        for workspace_summary in data["workspaces"]:
            rows = [r for r in data["pipelines"]["rows"] if r["workspace_id"] == workspace_summary["workspace_id"]]
            if not rows:
                continue
            children = [widgets.HTML(_render_workspace(workspace_summary))]
            for row in rows:
                button = widgets.Button(description=_pipeline_name(row), tooltip="Open pipeline", layout=widgets.Layout(width="100%"))
                button.on_click(event(lambda row=row: open_pipeline(row)))
                line = widgets.Box([button, widgets.HTML(_render_pipeline_values(row))], layout=widgets.Layout(width="100%"))
                line.add_class("fo-ops-native-row")
                children.append(line)
            group = widgets.Accordion(children=[widgets.VBox(children)], selected_index=0)
            group.set_title(0, _workspace_name(workspace_summary))
            groups.append(group)
        pipeline_buttons.children = groups or [widgets.HTML(_wrap('<p>No matching pipelines. Change the timeframe or filters.</p>'))]
        previous.disabled = state["page"] == 0
        next_button.disabled = not data["pipelines"]["truncated"]
        tabs.selected_index = 0
        return data
    def refresh():
        return guarded(apply_overview)
    def move_page(delta):
        state["page"] = max(0, state["page"] + delta)
        return apply_overview(False)
    def open_asset():
        state["asset"] = None
        operation_report.value = origin_report.value = checks_report.value = identifiers_report.value = asset_report.value = sample_report.value = ""
        sample_button.disabled = True
        op = selected_operation()
        if any(not op.get(k) for k in _ASSET_KEY):
            raise ValueError("This historical operation has no complete physical asset key.")
        loaded = _load_asset(routed, {k: op[k] for k in _ASSET_KEY}, selected_run_id=state["run"]["run_id"])
        state["asset"] = loaded
        operation_report.value = _render_operation(op, state["run"], state["timezone_name"])
        checks_report.value = _render_operation_checks(op)
        identifiers_report.value = _render_operation_identifiers(op, state["run"])
        profiles = loaded.get("profile", {}).get("rows", [])
        if profiles:
            first = profiles[0]
            origin = "Selected Run" if first["run_id"] == state["run"]["run_id"] else "Different Run — latest available snapshot"
            origin_report.value = _wrap(f'<p><strong>Sample / profile: {origin}</strong> · {_time(first["_committed_at"], state["timezone_name"])} · Run {_text(first["run_id"])}</p>')
        else:
            origin_report.value = _wrap('<p>No saved sample / profile available.</p>')
        asset_report.value = _render_asset(loaded, state["timezone_name"], state["run"]["run_id"])
        update_breadcrumb()
        sample_button.disabled = not bool(loaded.get("profile", {}).get("rows"))
        tabs.selected_index = 2
    def compare():
        history_report.value = ""
        op = selected_operation()
        selected = {**state["pipeline"]["filters"], "mode": state["run"]["execution_mode"], "version": state["run"].get("pipeline_version")}
        loaded = _load_operation_history(routed, selected, op)
        records = sorted(loaded["rows"], key=lambda r: (r["started_at"], r["run_id"]))
        bounds = (selected["start"].timestamp(), selected["end"].timestamp())
        html = '<p>Same operation, asset, strategy, query and execution mode. Pipeline versions are shown in the table. Volume is not proof of a failure cause.</p>'
        html += _chart("Operation duration", [(r["started_at"], [r["duration_seconds"] / 60 if r["duration_seconds"] is not None else None]) for r in records], unit="Minutes", series_labels=("Duration",), bounds=bounds, timezone_name=state["timezone_name"])
        html += _chart("Recorded workload", [(r["started_at"], [r["rows"]]) for r in records], unit="Rows", series_labels=(loaded["metric"],), bounds=bounds, timezone_name=state["timezone_name"])
        html += _table("Operation history", ("Started", "Version", "Mode", "Status", loaded["metric"], "Duration", "Rows / second", "Run"),
                       [(_time(r["started_at"], state["timezone_name"]), r["pipeline_version"], r["execution_mode"], r["status"], r["rows"], _duration(r["duration_seconds"]),
                         round(r["rows"] / r["duration_seconds"], 2) if r["rows"] is not None and r["duration_seconds"] and r["duration_seconds"] > 0 else None, r["run_id"]) for r in records],
                       truncated=loaded["truncated"], note="Most recent 100 matching operations. Unknown volume stays unavailable.")
        history_report.value = _wrap(html)
    def show_sample():
        sample_report.value = ""
        sample_button.disabled = True
        try:
            data = state["asset"]
            asset = data["asset"]
            profile = data["profile"]["rows"][0]
            loaded = load_profile_sample(config=config, active_workspace_id=asset["asset_workspace_id"],
                                         spark_session=get_spark_session(context=routed), table_id=asset["table_id"],
                                         profile_snapshot_id=profile["profile_snapshot_id"], run_id=profile["run_id"])
            if loaded["capture_status"] != "captured":
                sample_report.value = _wrap('<p>No validated sample available for this profile snapshot.</p>')
            else:
                columns = [c["name"] for c in loaded["columns"]]
                sample_report.value = _wrap(_table("Saved sample", columns, [[r.get(c) for c in columns] for r in loaded["rows"]],
                                                   note=f'{"Selected Run" if profile["run_id"] == state["run"]["run_id"] else "Different Run"} · Run {profile["run_id"]} · Captured {_time(loaded.get("captured_at"), state["timezone_name"])} · Snapshot {loaded["profile_snapshot_id"]}. Saved sample.'))
        finally:
            sample_button.disabled = False
    def select_run(_change):
        if not state["updating"] and state["pipeline"]:
            event(load_run)(None)
    def preset(_change):
        custom_dates.layout.display = "none" if period.value else "grid"
        if period.value:
            state["date_updating"] = True
            try:
                end.value = datetime.now(ZoneInfo(get_audit_timezone(config))).date()
                start.value = end.value - timedelta(days=period.value - 1)
            finally:
                state["date_updating"] = False
    def dates_changed(_change):
        if not state["date_updating"]:
            period.value = 0
    start.observe(dates_changed, names="value")
    end.observe(dates_changed, names="value")
    period.observe(preset, names="value")
    def status_changed(_change):
        if not state["updating"]:
            event(apply_overview)(None)
    outcome.observe(status_changed, names="value")
    def show_failing_today():
        state["updating"] = True
        try:
            period.value = 1
            preset(None)
            outcome.value = "Failing"
        finally:
            state["updating"] = False
        apply_overview()
    def rank_changed(_change):
        if not state["updating"] and state["snapshot"]:
            state["page"] = 0
            event(lambda: apply_overview(False))(None)
    rank.observe(rank_changed, names="value")
    failing_today.on_click(event(show_failing_today))
    run_picker.observe(select_run, names="value")
    refresh_button.on_click(event(apply_overview))
    previous.on_click(event(lambda: move_page(-1)))
    next_button.on_click(event(lambda: move_page(1)))
    previous_runs.on_click(event(lambda: move_runs(-1)))
    next_runs.on_click(event(lambda: move_runs(1)))
    asset_button.on_click(event(open_asset))
    compare_button.on_click(event(compare))
    sample_button.on_click(event(show_sample))
    filters = widgets.GridBox([field(label, control) for label, control in (("Timeframe", period),
                              ("Workspace", workspace_selector["search"]), ("Pipeline", pipeline_selector["search"]))])
    custom_dates = widgets.GridBox([field("From", start), field("Through", end)], layout=widgets.Layout(display="none" if period.value else "grid"))
    custom_dates.add_class("fo-ops-filters")
    filters.add_class("fo-ops-filters")
    page = shared.form_page(widgets, title="Operational overview", tone="engineering",
                            description="Pipelines, Run duration and recorded dataset details.", children=[widgets.HTML(_STYLE), filters, custom_dates, outcome, refresh_button, status, navigation, tabs])
    ip.display(page)
    refresh()
    return {"widget": page, "controls": {"rank": rank, "back_overview": back_overview, "back_pipeline": back_pipeline, "period": period, "start": start, "end": end, "workspace": workspace_selector,
            "pipeline": pipeline_selector, "outcome": outcome, "failing_today": failing_today, "workload_metric": workload_metric, "refresh": refresh_button, "run": run_picker,
            "operation": operation_picker, "open_asset": asset_button, "compare": compare_button, "sample": sample_button, "tabs": tabs},
            "state": state, "refresh": refresh}
