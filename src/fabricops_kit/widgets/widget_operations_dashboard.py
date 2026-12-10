"""Notebook operational dashboard backed only by existing FabricOps metadata."""
from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta
from html import escape
from uuid import uuid4

from fabricops_kit.config.metadata_schemas import (
    decode_metadata_dataframe, decode_metadata_row, metadata_table_physical_schema, migrate_asset_references,
)
from fabricops_kit.config.shared import resolve_fabric_context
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


def _runs(context, start, end, workspace_id="", pipeline_id="", mode="", outcome="", granularity="Day", version=None):
    from pyspark.sql import functions as F
    frame = _read("METADATA_PIPELINE_RUN", (*_RUN_COLUMNS, "operations"), context)
    frame = frame.where((F.col("started_at").cast("double") >= start.timestamp())
                        & (F.col("started_at").cast("double") < end.timestamp()))
    for name, value in (("workspace_id", workspace_id), ("pipeline_id", pipeline_id), ("execution_mode", mode)):
        if value:
            frame = frame.where(F.col(name) == value)
    success = (F.col("status").isin("succeeded", "ungoverned_completed")
               & F.col("boundary_completed") & F.col("completed_at").isNotNull())
    frame = (frame.withColumn("outcome", F.when(success, "Completed").when(F.col("status") == "failed", "Failed")
                             .when(F.col("status") == "incomplete", "Incomplete").otherwise("Other"))
             .withColumn("duration_seconds", F.when(F.col("completed_at") >= F.col("started_at"),
                         F.col("completed_at").cast("double") - F.col("started_at").cast("double"))))
    if version is not None:
        frame = frame.where(F.col("pipeline_version") == version)
    return frame.where(F.col("outcome") == outcome) if outcome else frame


def _aggregates():
    from pyspark.sql import functions as F
    return [F.count("*").alias("runs"),
            F.count(F.when(F.col("outcome") == "Failed", 1)).alias("failed"),
            F.count(F.when(F.col("outcome") == "Completed", 1)).alias("completed"),
            F.count(F.when(F.col("outcome") == "Incomplete", 1)).alias("incomplete"),
            F.count("duration_seconds").alias("timed_runs"),
            F.sum("duration_seconds").alias("total_seconds"),
            F.percentile_approx("duration_seconds", [0.5, 0.95], 10000).alias("percentiles")]


def _bucket(granularity):
    return {"Hour": (3600, 0), "Day": (86400, 0), "Week": (604800, 345600)}[granularity]


def _series(frame, start, end, granularity):
    from pyspark.sql import functions as F
    step, anchor = _bucket(granularity)
    data = frame.withColumn("bucket", F.floor((F.col("started_at").cast("double") - anchor) / step) * step + anchor)
    values = {int(row["bucket"]): row.asDict() for row in data.groupBy("bucket").agg(*_aggregates()).collect()}
    first = math.floor((start.timestamp() - anchor) / step) * step + anchor
    return [values.get(t, {"bucket": t, "runs": 0, "failed": 0, "completed": 0, "incomplete": 0,
                           "total_seconds": None, "timed_runs": 0, "percentiles": None})
            for t in range(first, math.ceil(end.timestamp()), step)]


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


def _load_overview(context, filters, limit, page=0):
    from pyspark.sql import Window, functions as F
    frame = _runs(context, **filters).cache()
    try:
        totals = frame.agg(*_aggregates(), F.countDistinct(F.struct("workspace_id", "pipeline_id")).alias("pipelines"),
                           F.countDistinct("workspace_id").alias("workspaces")).first().asDict()
        grouped = frame.groupBy("workspace_id", "pipeline_id").agg(*_aggregates())
        latest = frame.withColumn("rank", F.row_number().over(Window.partitionBy("workspace_id", "pipeline_id")
                      .orderBy(F.col("started_at").desc(), F.col("run_id").desc()))).where(F.col("rank") == 1)
        latest = latest.select("workspace_id", "pipeline_id", "run_id", "outcome", "execution_mode", "_notebook_name",
                               "_workspace_name", "run_schema_version", _bounded_json("operations"))
        summaries = _rows(grouped.join(latest, ["workspace_id", "pipeline_id"])
                          .orderBy(F.col("total_seconds").desc_nulls_last(), "workspace_id", "pipeline_id"), limit, page * limit)
        for row in summaries["rows"]:
            try:
                row.update(_operation_counts(_operations(row)))
            except (ValueError, TypeError, KeyError):
                row.update({k: None for k in ("tables_read", "tables_written", "files_read", "files_written")})
            row.pop("operations", None)
        return {"totals": totals, "pipelines": summaries, "series": _series(frame, filters["start"], filters["end"], filters["granularity"]),
                "filters": filters, "generated_at": datetime.now(UTC), "page": page}
    finally:
        frame.unpersist()


def _load_pipeline(context, filters, workspace_id, pipeline_id, limit, page=0):
    from pyspark.sql import functions as F
    selected = {**filters, "workspace_id": workspace_id, "pipeline_id": pipeline_id}
    frame = _runs(context, **selected).cache()
    try:
        runs = _rows(frame.select(*_RUN_COLUMNS, "outcome", "duration_seconds")
                     .withColumn("started_at", F.col("started_at").cast("double"))
                     .withColumn("completed_at", F.col("completed_at").cast("double"))
                     .orderBy(F.col("started_at").desc(), F.col("run_id").desc()), limit, page * limit)
        return {"runs": runs, "series": _series(frame, filters["start"], filters["end"], filters["granularity"]), "filters": selected}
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


def _utc(value):
    if value is None:
        return "Not captured"
    if isinstance(value, datetime):
        return value.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    return datetime.fromtimestamp(value, UTC).strftime("%Y-%m-%d %H:%M UTC")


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
.fo-ops .fo-ops-metrics strong{display:block;font-size:24px;font-weight:650;font-variant-numeric:tabular-nums}
.fo-ops .fo-ops-scroll{max-height:360px;overflow:auto;max-width:100%;border:1px solid #DDE3F3}
.fo-ops table{border-collapse:collapse;width:100%;font-size:12px;min-width:680px;table-layout:fixed}
.fo-ops th{text-align:left;background:#F6F8FF;position:sticky;top:0}
.fo-ops th,.fo-ops td{padding:9px 10px;border-bottom:1px solid #DDE3F3;vertical-align:top;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
.fo-ops .fo-ops-chart{overflow:auto;max-width:100%;margin:12px 0}.fo-ops svg{display:block;width:100%;min-width:640px;max-width:1000px;height:auto}
.fo-ops :focus-visible{outline:2px solid #2563EB;outline-offset:2px}.fo-ops summary{cursor:pointer;margin:12px 0 6px}
.fo-ops-field .widget-inline-hbox{flex-direction:column;align-items:stretch;height:auto}
.fo-ops-field .widget-label{text-align:left;width:auto!important;margin:0 0 4px}
.fo-ops-filters{display:grid!important;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:12px;width:100%}
.fo-ops-pipeline-row{display:flex;flex-wrap:wrap;align-items:center;gap:12px;border-bottom:1px solid #DDE3F3;padding:8px 0}
</style>"""


def _wrap(html):
    return _STYLE + '<div class="fo-ops">' + html + '</div>'


def _chart(title, points, *, unit, series_labels, colors=("#2563EB", "#52627A"), bounds=None):
    """Render true timestamp positions, zero-based values and gaps for missing data."""
    if not points:
        return f'<h3>{_text(title)}</h3><p>No matching measurements.</p>'
    identity = "fo-chart-" + uuid4().hex
    start, end = bounds or (min(p[0] for p in points), max(p[0] for p in points))
    span = max(end - start, 1)
    maximum = max((v for _, values in points for v in values if v is not None and math.isfinite(v)), default=1) or 1
    svg = (f'<h3>{_text(title)}</h3><div class="fo-ops-chart"><svg viewBox="0 0 800 240" role="img" aria-labelledby="{identity}-title {identity}-desc">'
           f'<title id="{identity}-title">{_text(title)}</title><desc id="{identity}-desc">{_text(unit)} over UTC time; missing measurements remain gaps.</desc>')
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
                    svg += '<polyline points="' + ' '.join(segment) + f'" fill="none" stroke="{colors[index]}" stroke-width="2"/>'
                segment = []
                continue
            x, y = 80 + 688 * (timestamp - start) / span, 184 - 144 * value / maximum
            segment.append(f'{x:.2f},{y:.2f}')
            svg += f'<circle cx="{x:.2f}" cy="{y:.2f}" r="2.5" fill="{colors[index]}"><title>{_text(_utc(timestamp))}: {_text(label)} {value:,.2f}</title></circle>'
        svg += f'<text x="{80 + index*300}" y="234" fill="{colors[index]}" font-size="12">{_text(label)}</text>'
    for x, timestamp, align in ((80, start, "start"), (424, (start + end) / 2, "middle"), (768, end, "end")):
        svg += f'<text x="{x}" y="210" text-anchor="{align}" fill="#52627A" font-size="12">{_text(datetime.fromtimestamp(timestamp, UTC).strftime("%d %b %H:%M"))}</text>'
    return svg + '</svg></div>'


def _render_series(rows):
    html = (_chart("Runs over time", [(r["bucket"], [r["runs"], r["failed"]]) for r in rows], unit="Runs", series_labels=("All Runs", "Failed"), colors=("#2563EB", "#B91C1C"))
            + _chart("Run duration over time", [(r["bucket"], [r["percentiles"][0] / 60 if r["percentiles"] else None,
                                                                  r["percentiles"][1] / 60 if r["percentiles"] else None]) for r in rows],
                     unit="Minutes", series_labels=("Median", "P95")))
    html += "<details><summary>Time series values</summary>" + _table("By period (UTC)",
        ("Period", "Runs", "Failed", "Timed Runs", "Total duration", "Median", "P95"),
        [(_utc(r["bucket"]), r["runs"], r["failed"], r["timed_runs"], _duration(r["total_seconds"]),
          _duration((r["percentiles"] or [None, None])[0]), _duration((r["percentiles"] or [None, None])[1])) for r in rows],
        note="First and last periods may be partial. Total duration includes only captured end times.") + "</details>"
    return html


def _render_overview(data):
    t = data["totals"]
    metrics = (("Pipelines", t["pipelines"]), ("Workspaces", t["workspaces"]), ("Runs", t["runs"]),
               ("Failed", t["failed"]), ("Incomplete", t["incomplete"]), ("Total duration", _duration(t["total_seconds"])))
    html = '<div class="fo-ops-metrics">' + ''.join(f'<div>{_text(k)}<strong>{_text(v)}</strong></div>' for k, v in metrics) + '</div>'
    html += f'<p>{_utc(data["filters"]["start"])} to {_utc(data["filters"]["end"])} (end exclusive). Loaded {_utc(data["generated_at"])}.</p>'
    html += _table("Pipeline durations", ("Pipeline", "Workspace", "Runs", "Failed", "Total", "Median", "P95", "Tables read / written¹"),
                   [(r["_notebook_name"] or r["pipeline_id"], r["_workspace_name"] or r["workspace_id"], r["runs"], r["failed"], _duration(r["total_seconds"]),
                     _duration((r["percentiles"] or [None, None])[0]), _duration((r["percentiles"] or [None, None])[1]),
                     f'{r["tables_read"]} / {r["tables_written"]}' if r["tables_read"] is not None else "Unavailable") for r in data["pipelines"]["rows"]],
                   truncated=data["pipelines"]["truncated"], note="¹ Distinct TABLE assets in the latest matching Run. Total duration sums captured elapsed times, including overlaps; missing end times are excluded. Percentiles are approximate.")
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


def _render_run(run):
    ops = run["operations"]
    counts = _operation_counts(ops)
    html = f'<p>Run {_text(run["run_id"])} · {_text(run["status"])} · {_text(run["execution_mode"])} · {_utc(run["started_at"])}</p>'
    html += '<p>' + ' · '.join(f'{k.replace("_", " ").capitalize()}: {v}' for k, v in counts.items()) + '</p>'
    html += _table("Read / Write summary", ("Operation", "Dataset", "Asset workspace", "Mode", "Rows", "Status", "Duration", "Contract used"),
                   [("Read" if o["pipeline_role"] == "source" else "Write", _asset_label(o), o.get("asset_workspace_id"), o.get("read_mode") or o.get("write_mode"),
                     _row_measure(o), o.get("status"), _duration(_operation_duration(o)),
                     f'{o["contract_id"]} v{o.get("contract_version")}' if o.get("contract_id") else "None recorded") for o in ops])
    failures = run.get("failures")
    if failures:
        html += _table("Recorded failures", ("Code", "Exception type"), [(r.get("code"), r.get("exception_type")) for r in failures])
    return _wrap(html)


def _render_asset(data):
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
                       [(r["contract_id"], r["contract_version"], r["status"], _utc(r["activated_at"])) for r in data["activations"]["rows"]])
    profiles = data.get("profile", {}).get("rows", [])
    if "profile" in data:
        note = "No saved profile."
        if profiles:
            first = profiles[0]
            note = f'Latest saved snapshot {first["profile_snapshot_id"]}; Run {first["run_id"]}; scope {first["profile_scope"]}; row limit {first.get("profiling_max_rows") if first.get("profiling_max_rows") is not None else "none recorded"}; committed {_utc(first["_committed_at"])}. Not necessarily the selected Run.'
        html += _table("Latest saved profile", ("Column", "Type", "Profiled rows", "Null %", "Distinct", "Mean", "Min", "Max"),
                       [(r["column_name"], r["data_type"], r["row_count"], r["null_percent"], r["distinct_count"], r["mean_value"], r["min_value"], r["max_value"]) for r in profiles],
                       note=note, truncated=data["profile"]["truncated"])
    return _wrap(html)


def widget_operations_dashboard(*, days: int = 7, workspace_id: str | None = None, row_limit: int = 25, context: dict | None = None) -> dict:
    """Display pipeline performance and dataset details inside a Fabric notebook.

    Parameters
    ----------
    days : int, default=7
        Initial history window, from 1 to 90 days. Controls also allow a custom
        UTC interval up to 366 days, grouped by hour, day or week.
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
        If arguments or the selected UTC interval are invalid.
    RuntimeError
        If configuration, Spark or notebook widget support is unavailable.

    Notes
    -----
    Preview API. Reads existing Metadata tables without creating reporting
    tables or scanning business data. Run start time determines timeframe
    membership; the end is exclusive. Durations derive from stored timestamps;
    cumulative duration includes overlapping Runs and is not compute cost.
    Incomplete does not mean running. Missing measurements remain unavailable.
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
    now = datetime.now(UTC).replace(tzinfo=None)
    def field(label, control):
        control.description = label
        control.style.description_width = "initial"
        box = widgets.VBox([control], layout=widgets.Layout(min_width="0", width="100%"))
        box.add_class("fo-ops-field")
        return box
    def text(value="", placeholder=""):
        return widgets.Text(value=value, placeholder=placeholder, layout=widgets.Layout(width="100%"))
    options = [("Last 24 hours", 1), ("Last 7 days", 7), ("Last 30 days", 30), ("Last 90 days", 90), ("Custom", 0)]
    period = widgets.Dropdown(options=options, value=days if days in (1, 7, 30, 90) else 0, layout=widgets.Layout(width="100%"))
    start = widgets.NaiveDatetimePicker(value=now - timedelta(days=days), layout=widgets.Layout(width="100%"))
    end = widgets.NaiveDatetimePicker(value=now, layout=widgets.Layout(width="100%"))
    granularity = widgets.Dropdown(options=["Hour", "Day", "Week"], value="Hour" if days == 1 else "Day", layout=widgets.Layout(width="100%"))
    workspace = text(workspace_id or "", "All execution workspaces…")
    pipeline = text(placeholder="All pipeline IDs…")
    mode = widgets.Dropdown(options=[("All", ""), ("Governed", "governed"), ("Ungoverned", "ungoverned")], layout=widgets.Layout(width="100%"))
    outcome = widgets.Dropdown(options=[("All", ""), *[(v, v) for v in ("Completed", "Failed", "Incomplete", "Other")]], layout=widgets.Layout(width="100%"))
    for control, label in ((period, "Timeframe"), (start, "From UTC"), (end, "To UTC"), (granularity, "Group by"),
                           (workspace, "Execution workspace ID"), (pipeline, "Pipeline ID"), (mode, "Execution mode"), (outcome, "Outcome")):
        control.tooltip = label
    refresh_button = widgets.Button(description="Refresh overview")
    previous, next_button = widgets.Button(description="Previous pipelines"), widgets.Button(description="Next pipelines")
    report, status, trends = widgets.HTML(), widgets.HTML(), widgets.HTML()
    pipeline_buttons = widgets.VBox(layout=widgets.Layout(width="100%"))
    detail, run_report, asset_report, sample_report, history_report, pipeline_trends = (widgets.HTML() for _ in range(6))
    run_picker = widgets.Dropdown(options=[], description="Run", layout=widgets.Layout(width="100%"))
    previous_runs, next_runs = widgets.Button(description="Previous Runs"), widgets.Button(description="Next Runs")
    operation_picker = widgets.Dropdown(options=[], description="Dataset", layout=widgets.Layout(width="100%"))
    asset_button, compare_button = widgets.Button(description="Open dataset", disabled=True), widgets.Button(description="Compare operation", disabled=True)
    sample_button = widgets.Button(description="Load saved sample", disabled=True)
    overview_tab = widgets.VBox([report, pipeline_buttons, widgets.HBox([previous, next_button]), trends], layout=widgets.Layout(width="100%"))
    pipeline_tab = widgets.VBox([detail, run_picker, widgets.HBox([previous_runs, next_runs]), run_report, operation_picker,
                                widgets.HBox([asset_button, compare_button]), history_report, pipeline_trends], layout=widgets.Layout(width="100%"))
    dataset_tab = widgets.VBox([asset_report, sample_button, sample_report], layout=widgets.Layout(width="100%"))
    tabs = widgets.Tab(children=[overview_tab, pipeline_tab, dataset_tab], layout=widgets.Layout(width="100%"))
    for i, label in enumerate(("Overview", "Pipeline", "Dataset")):
        tabs.set_title(i, label)
    state = {"snapshot": None, "filters": None, "pipeline": None, "run": None, "asset": None, "page": 0, "run_page": 0, "updating": False}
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
        run_report.value = _render_run(run)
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
            detail.value = _wrap(f'<h3>{_text(row.get("_notebook_name") or row["pipeline_id"])}</h3><p>{_text(row["workspace_id"])} / {_text(row["pipeline_id"])}</p>')
            pipeline_trends.value = _wrap(_render_series(loaded["series"]))
            run_picker.options = [(f'{_utc(r["started_at"])} · {r["outcome"]} · {r["execution_mode"]} · {r["run_id"]}', r["run_id"]) for r in loaded["runs"]["rows"]]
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
    def apply_overview(reset=True):
        state["updating"] = True
        try:
            clear_details()
        finally:
            state["updating"] = False
        state["snapshot"] = None
        report.value = trends.value = ""
        pipeline_buttons.children = []
        if reset:
            state["page"] = 0
            if start.value is None or end.value is None:
                raise ValueError("Select both UTC timestamps.")
            first, last = start.value.replace(tzinfo=UTC), end.value.replace(tzinfo=UTC)
            if not first < last or last - first > timedelta(days=366):
                raise ValueError("Choose a positive UTC interval no longer than 366 days.")
            state["filters"] = {"start": first, "end": last, "workspace_id": workspace.value.strip(), "pipeline_id": pipeline.value.strip(),
                                "mode": mode.value, "outcome": outcome.value, "granularity": granularity.value}
        data = _load_overview(routed, state["filters"], row_limit, state["page"])
        state["snapshot"] = data
        report.value = _render_overview(data)
        trends.value = _wrap(_render_series(data["series"]))
        buttons = []
        for row in data["pipelines"]["rows"]:
            button = widgets.Button(description=row["_notebook_name"] or row["pipeline_id"], tooltip=f'{row["workspace_id"]} / {row["pipeline_id"]}',
                                    layout=widgets.Layout(width="280px", max_width="100%"))
            button.on_click(event(lambda row=row: open_pipeline(row)))
            label = widgets.HTML(_wrap(f'<p>{_text(row["_workspace_name"] or row["workspace_id"])} · {_text(row["execution_mode"])} · {_text(row["outcome"])}</p>'))
            line = widgets.HBox([button, label], layout=widgets.Layout(width="100%"))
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
        asset_report.value = _render_asset(loaded)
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
        html += _chart("Operation duration", [(r["started_at"], [r["duration_seconds"] / 60 if r["duration_seconds"] is not None else None]) for r in records], unit="Minutes", series_labels=("Duration",), bounds=bounds)
        html += _chart("Recorded workload", [(r["started_at"], [r["rows"]]) for r in records], unit="Rows", series_labels=(loaded["metric"],), bounds=bounds)
        html += _table("Operation history", ("Started", "Version", "Mode", "Status", loaded["metric"], "Duration", "Rows / second", "Run"),
                       [(_utc(r["started_at"]), r["pipeline_version"], r["execution_mode"], r["status"], r["rows"], _duration(r["duration_seconds"]),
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
        if period.value:
            end.value = datetime.now(UTC).replace(tzinfo=None)
            start.value = end.value - timedelta(days=period.value)
            granularity.value = "Hour" if period.value == 1 else "Day"
    period.observe(preset, names="value")
    run_picker.observe(select_run, names="value")
    refresh_button.on_click(event(apply_overview))
    previous.on_click(event(lambda: move_page(-1)))
    next_button.on_click(event(lambda: move_page(1)))
    previous_runs.on_click(event(lambda: move_runs(-1)))
    next_runs.on_click(event(lambda: move_runs(1)))
    asset_button.on_click(event(open_asset))
    compare_button.on_click(event(compare))
    sample_button.on_click(event(show_sample))
    filters = widgets.GridBox([field(label, control) for label, control in (("Timeframe", period), ("From UTC", start), ("To UTC", end),
                              ("Group by", granularity), ("Execution workspace ID", workspace), ("Pipeline ID", pipeline), ("Mode", mode), ("Outcome", outcome))])
    filters.add_class("fo-ops-filters")
    page = shared.form_page(widgets, title="Operational overview", tone="engineering",
                            description="Pipelines, Run duration and recorded dataset details.", children=[widgets.HTML(_STYLE), filters, refresh_button, status, tabs])
    ip.display(page)
    refresh()
    return {"widget": page, "controls": {"period": period, "start": start, "end": end, "granularity": granularity, "workspace_id": workspace,
            "pipeline_id": pipeline, "mode": mode, "outcome": outcome, "refresh": refresh_button, "run": run_picker,
            "operation": operation_picker, "open_asset": asset_button, "compare": compare_button, "sample": sample_button, "tabs": tabs},
            "state": state, "refresh": refresh}
