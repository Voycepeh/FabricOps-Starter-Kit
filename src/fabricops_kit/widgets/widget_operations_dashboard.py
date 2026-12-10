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


def _load_overview(context, filters, limit, page=0, now=None):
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
        latest = latest.select("workspace_id", "pipeline_id", "run_id", "outcome", "execution_mode", "_notebook_name",
                               "_workspace_name", "run_schema_version", _bounded_json("operations"))
        summaries = _rows(grouped.join(latest, ["workspace_id", "pipeline_id"])
                          .orderBy("outcome", "_workspace_name", "_notebook_name", "workspace_id", "pipeline_id"), limit, page * limit)
        for row in summaries["rows"]:
            try:
                row.update(_operation_counts(_operations(row)))
            except (ValueError, TypeError, KeyError):
                row.update({k: None for k in ("tables_read", "tables_written", "files_read", "files_written")})
            row.pop("operations", None)
        timezone_name = filters["timezone_name"]
        zone = ZoneInfo(timezone_name)
        now = (now or datetime.now(UTC)).astimezone(zone)
        today_start = datetime.combine(now.date(), time.min, zone)
        today_frame = _runs(context, **{**filters, "start": today_start, "end": now + timedelta(microseconds=1), "status": ""}).cache()
        today = _latest(today_frame).agg(F.count("*").alias("pipelines"),
                 F.count(F.when(F.col("outcome") == "Passing", 1)).alias("passing"),
                 F.count(F.when(F.col("outcome") == "Failing", 1)).alias("failing")).first().asDict()
        return {"totals": totals, "health": health, "workload": workload, "today": {**today, "date": now.date().isoformat()}, "pipelines": summaries,
                "series": _series(selected, filters["start"], filters["end"], timezone_name),
                "filters": filters, "generated_at": now, "page": page}
    finally:
        frame.unpersist()
        if today_frame is not None:
            today_frame.unpersist()


def _load_pipeline(context, filters, workspace_id, pipeline_id, limit, page=0):
    from pyspark.sql import functions as F
    selected = {**filters, "workspace_id": workspace_id, "pipeline_id": pipeline_id}
    frame = _runs(context, **selected).cache()
    try:
        runs = _rows(frame.select(*_RUN_COLUMNS, "outcome", "duration_seconds")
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


def _load_asset(context, asset):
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
        latest = profiles.orderBy(F.col("_committed_at").desc(), F.col("profile_snapshot_id").desc()).select("profile_snapshot_id").first()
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
    return "Not captured" if value is None else f"{value / 60:,.2f} min"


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
        ("Passing today", percent), ("Passing", today["passing"]), ("Failing", today["failing"]),
        ("Pipelines in period", t["pipelines"]), ("Runs in period", t["runs"]))) + '</div>'
    html += f'<p>Today: {_text(today["date"])} · {_text(timezone_name)}. Latest Run per pipeline; incomplete counts as failing.</p>'
    first_day = data["filters"]["start"].astimezone(ZoneInfo(timezone_name)).date()
    last_day = (data["filters"]["end"].astimezone(ZoneInfo(timezone_name)) - timedelta(microseconds=1)).date()
    html += f'<p>Period: {first_day} through {last_day}.</p>'
    return _wrap(html)


def _render_pipelines(data):
    html = _table("Pipelines", ("Pipeline", "Workspace", "Latest status", "Runs", "Median", "P95", "Tables read / written¹"),
        [(_pipeline_name(r), _workspace_name(r), r["outcome"], r["runs"], _duration((r["percentiles"] or [None, None])[0]),
          _duration((r["percentiles"] or [None, None])[1]), f'{r["tables_read"]} / {r["tables_written"]}' if r["tables_read"] is not None else "Unavailable")
         for r in data["pipelines"]["rows"]], truncated=data["pipelines"]["truncated"],
        note="¹ Tables in the latest Run. Status uses the latest Run; median/P95 include all Runs in the period.")
    return _wrap(html)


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
    return '.'.join(str(v) for v in (destination.get("schema"), destination.get("table_name")) if v) or op.get("table_id") or "Unknown"


def _render_run(run, timezone_name="UTC", workspace_names=None):
    ops = run["operations"]
    counts = _operation_counts(ops)
    label = "Passing" if run["status"] in {"succeeded", "ungoverned_completed"} and run.get("boundary_completed") and run.get("completed_at") is not None else "Failing"
    html = f'<p>Run {_text(run["run_id"])} · {label} · {_text(run["execution_mode"])} · {_time(run["started_at"], timezone_name)}</p>'
    html += '<p>' + ' · '.join(f'{k.replace("_", " ").capitalize()}: {v}' for k, v in counts.items()) + '</p>'
    html += _table("Read / Write summary", ("Operation", "Dataset", "Asset workspace", "Mode", "Rows", "Status", "Duration", "Contract used"),
                   [("Read" if o["pipeline_role"] == "source" else "Write", _asset_label(o), (workspace_names or {}).get(o.get("asset_workspace_id"), "Name not recorded"), o.get("read_mode") or o.get("write_mode"),
                     _row_measure(o), o.get("status"), _duration(_operation_duration(o)),
                     f'{o["contract_id"]} v{o.get("contract_version")}' if o.get("contract_id") else "None recorded") for o in ops])
    failures = run.get("failures")
    if failures:
        html += _table("Recorded failures", ("Code", "Exception type"), [(r.get("code"), r.get("exception_type")) for r in failures])
    return _wrap(html)


def _render_asset(data, timezone_name="UTC"):
    html = ''
    for name in data["unavailable"]:
        html += f'<p role="alert">{_text(name.capitalize())} unavailable. Check metadata access and schema.</p>'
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
    profiles = data.get("profile", {}).get("rows", [])
    if "profile" in data:
        note = "No saved profile."
        if profiles:
            first = profiles[0]
            note = f'Latest saved snapshot {first["profile_snapshot_id"]}; Run {first["run_id"]}; scope {first["profile_scope"]}; row limit {first.get("profiling_max_rows") if first.get("profiling_max_rows") is not None else "none recorded"}; committed {_time(first["_committed_at"], timezone_name)}. Not necessarily the selected Run.'
        html += _table("Latest saved profile", ("Column", "Type", "Profiled rows", "Null %", "Distinct", "Mean", "Min", "Max"),
                       [(r["column_name"], r["data_type"], r["row_count"], r["null_percent"], r["distinct_count"], r["mean_value"], r["min_value"], r["max_value"]) for r in profiles],
                       note=note, truncated=data["profile"]["truncated"])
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
    The overview charts count latest Passing/Failing pipelines and group latest
    Run durations by recorded workload: Read rows plus Write input rows, or
    distinct Read/Write dataset counts. Repeated rows count again across operations;
    missing measurements have an Unknown bin, never an estimated zero.
    Distinct TABLE/FILE counts use started operations in the latest matching Run.
    Per-operation rows follow Finalize: returned rows for Reads, committed rows
    for Writes, or explicitly labelled input rows when commits are unavailable.
    Catalogue, Contracts, activations and latest profile are current metadata,
    displayed separately from the historical Contract pinned to an operation.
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
    health_report, workload_report, pipeline_table = widgets.HTML(), widgets.HTML(), widgets.HTML()
    workload_metric = widgets.ToggleButtons(options=[("Rows handled", "rows"), ("Datasets read / written", "datasets")], value="rows")
    def workload_changed(_change):
        if state["snapshot"]:
            workload_report.value = _wrap(_render_workload(state["snapshot"]["workload"], workload_metric.value))
    workload_metric.observe(workload_changed, names="value")
    pipeline_buttons = widgets.VBox(layout=widgets.Layout(width="100%"))
    detail, run_report, asset_report, sample_report, history_report, pipeline_trends = (widgets.HTML() for _ in range(6))
    run_picker = widgets.Dropdown(options=[], description="Run", layout=widgets.Layout(width="100%"))
    previous_runs, next_runs = widgets.Button(description="Previous Runs"), widgets.Button(description="Next Runs")
    operation_picker = widgets.Dropdown(options=[], description="Dataset", layout=widgets.Layout(width="100%"))
    asset_button, compare_button = widgets.Button(description="Open dataset", disabled=True), widgets.Button(description="Compare operation", disabled=True)
    sample_button = widgets.Button(description="Load saved sample", disabled=True)
    overview_tab = widgets.VBox([report, health_report, failing_today, workload_metric, workload_report, pipeline_table, pipeline_buttons, widgets.HBox([previous, next_button]), trends], layout=widgets.Layout(width="100%"))
    pipeline_tab = widgets.VBox([detail, run_picker, widgets.HBox([previous_runs, next_runs]), run_report, operation_picker,
                                widgets.HBox([asset_button, compare_button]), history_report, pipeline_trends], layout=widgets.Layout(width="100%"))
    dataset_tab = widgets.VBox([asset_report, sample_button, sample_report], layout=widgets.Layout(width="100%"))
    tabs = widgets.Tab(children=[overview_tab, pipeline_tab, dataset_tab], layout=widgets.Layout(width="100%"))
    for i, label in enumerate(("Overview", "Pipeline", "Dataset")):
        tabs.set_title(i, label)
    state = {"snapshot": None, "filters": None, "pipeline": None, "run": None, "asset": None, "page": 0, "run_page": 0, "updating": False, "timezone_name": timezone_name, "names": [], "date_updating": False}
    def clear_details():
        state.update(pipeline=None, run=None, asset=None)
        detail.value = run_report.value = asset_report.value = sample_report.value = history_report.value = pipeline_trends.value = ""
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
    def operation_changed(_change):
        state["asset"] = None
        asset_report.value = sample_report.value = history_report.value = ""
        sample_button.disabled = True
    operation_picker.observe(operation_changed, names="value")
    def selected_operation():
        if not state["run"] or operation_picker.value is None:
            raise ValueError("Select a Run and dataset first.")
        return state["run"]["operations"][operation_picker.value]
    def load_run():
        state.update(run=None, asset=None)
        run_report.value = asset_report.value = sample_report.value = history_report.value = ""
        sample_button.disabled = asset_button.disabled = compare_button.disabled = True
        operation_picker.options = []
        if run_picker.value is None:
            return
        run = _load_run(routed, run_picker.value, state["pipeline"]["filters"]["workspace_id"])
        state["run"] = run
        run_report.value = _render_run(run, state["timezone_name"], {r["workspace_id"]: _workspace_name(r) for r in state["names"]})
        operation_picker.options = [(f'{"Read" if o["pipeline_role"] == "source" else "Write"} · {_asset_label(o)} · {o.get("read_mode") or o.get("write_mode") or "Unknown mode"}', i)
                                    for i, o in enumerate(run["operations"])]
        operation_picker.value = 0 if run["operations"] else None
        asset_button.disabled = compare_button.disabled = not bool(run["operations"])
    def open_pipeline(row, run_page=0):
        clear_details()
        state["run_page"] = run_page
        state["updating"] = True
        try:
            loaded = _load_pipeline(routed, state["filters"], row["workspace_id"], row["pipeline_id"], row_limit, run_page)
            state["pipeline"] = loaded
            row = next((r for r in state["names"] if (r["workspace_id"], r["pipeline_id"]) == (row["workspace_id"], row["pipeline_id"])), row)
            detail.value = _wrap(f'<h3>{_text(_pipeline_name(row))}</h3><p>{_text(_workspace_name(row))}</p>')
            pipeline_trends.value = _wrap(_render_series(loaded["series"], state["timezone_name"]))
            run_picker.options = [(f'{_time(r["started_at"], state["timezone_name"])} · {r["outcome"]} · {r["execution_mode"]} · {r["run_id"]}', r["run_id"]) for r in loaded["runs"]["rows"]]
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
        report.value = trends.value = health_report.value = workload_report.value = pipeline_table.value = ""
        pipeline_buttons.children = []
        state["updating"] = True
        try:
            clear_details()
            if reset:
                refresh_names()
        finally:
            state["updating"] = False
        state["snapshot"] = None
        report.value = trends.value = health_report.value = workload_report.value = pipeline_table.value = ""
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
        data = _load_overview(routed, state["filters"], row_limit, state["page"])
        state["snapshot"] = data
        report.value = _render_overview(data)
        pipeline_table.value = _render_pipelines(data)
        health_report.value = _wrap(_render_health(data["health"]))
        workload_report.value = _wrap(_render_workload(data["workload"], workload_metric.value))
        trends.value = _wrap('<details><summary>Daily trends</summary>' + _render_series(data["series"], state["timezone_name"]) + '</details>')
        failing_today.disabled = not data["today"]["failing"]
        buttons = []
        for row in data["pipelines"]["rows"]:
            button = widgets.Button(description=_pipeline_name(row), tooltip=_workspace_name(row),
                                    layout=widgets.Layout(width="280px", max_width="100%"))
            button.on_click(event(lambda row=row: open_pipeline(row)))
            label = widgets.HTML(_wrap(f'<p>{_text(_workspace_name(row))} · {_text(row["outcome"])}</p>'))
            line = widgets.GridBox([button, label], layout=widgets.Layout(display="grid", width="100%", grid_template_columns="minmax(150px,280px) minmax(0,1fr)", grid_gap="12px"))
            line.add_class("fo-ops-pipeline-row")
            buttons.append(line)
        pipeline_buttons.children = [widgets.HTML('<h3>Open a pipeline</h3>'), *buttons] if buttons else []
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
        asset_report.value = sample_report.value = ""
        sample_button.disabled = True
        op = selected_operation()
        if any(not op.get(k) for k in _ASSET_KEY):
            raise ValueError("This historical operation has no complete physical asset key.")
        loaded = _load_asset(routed, {k: op[k] for k in _ASSET_KEY})
        state["asset"] = loaded
        asset_report.value = _render_asset(loaded, state["timezone_name"])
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
                                                   note=f'Snapshot {loaded["profile_snapshot_id"]}. Saved sample, not a live dataset preview.'))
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
                            description="Pipelines, Run duration and recorded dataset details.", children=[widgets.HTML(_STYLE), filters, custom_dates, outcome, refresh_button, status, tabs])
    ip.display(page)
    refresh()
    return {"widget": page, "controls": {"period": period, "start": start, "end": end, "workspace": workspace_selector,
            "pipeline": pipeline_selector, "outcome": outcome, "failing_today": failing_today, "workload_metric": workload_metric, "refresh": refresh_button, "run": run_picker,
            "operation": operation_picker, "open_asset": asset_button, "compare": compare_button, "sample": sample_button, "tabs": tabs},
            "state": state, "refresh": refresh}
