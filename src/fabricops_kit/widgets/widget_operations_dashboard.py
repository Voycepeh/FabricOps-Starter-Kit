"""Metadata-only notebook operations dashboard; approved design PR #1943."""
from __future__ import annotations

import json
import math
from datetime import UTC, datetime, time, timedelta
from html import escape
from uuid import uuid4
from zoneinfo import ZoneInfo

from fabricops_kit.config.metadata_schemas import decode_metadata_row, metadata_table_physical_schema, migrate_asset_references, parse_metadata_json
from fabricops_kit.config.shared import get_audit_timezone, resolve_fabric_context
from fabricops_kit.data_contract.shared import load_profile_sample
from fabricops_kit.io.read_lakehouse_table import read_lakehouse_table
from fabricops_kit.io.shared import get_spark_session
from fabricops_kit.widgets import shared

_RUN_COLUMNS = ("run_id", "pipeline_id", "workspace_id", "started_at", "completed_at", "status", "_committed_at",
    "boundary_completed", "execution_mode", "pipeline_version", "run_schema_version", "_notebook_name", "_workspace_name")
_ASSET_KEY = ("asset_workspace_id", "table_id", "asset_type")
_PROFILE_COLUMNS = (*_ASSET_KEY, "profile_snapshot_id", "run_id", "pipeline_role", "column_name", "data_type", "row_count", "null_percent", "distinct_count",
    "mean_value", "min_value", "max_value", "profile_scope", "profiling_max_rows", "_committed_at")
_CONTRACT_COLUMNS = (*_ASSET_KEY, "contract_id", "contract_version", "status", "contract_payload_json")
_GUARDRAIL_COLUMNS = (*_ASSET_KEY, "run_id", "execution_workspace_id", "contract_id", "contract_version", "guardrail_result_id", "guardrail_rule_id", "guardrail_version",
    "status", "can_continue", "action", "reason", "result_payload_json", "_committed_at")
_JOURNAL_BYTES = 2 * 1024 * 1024
_SIZE_BANDS = ("Under 100 MB", "100 MB–<1 GB", "1–<10 GB", "10 GB+")


def _read(table, columns, context):
    frames = context.get('_dashboard_frames', {})
    if table in frames:
        if isinstance(frames[table], Exception):
            raise frames[table]
        return frames[table].select(*columns)
    plans = context.get('_dashboard_read_plans')
    if plans is None or table not in plans:
        frame = read_lakehouse_table(
            table, store="Metadata", schema=metadata_table_physical_schema(context["config"], table),
            context={**context, "_fabricops_suppress_io_log": True},
        )
        if plans is not None:
            plans[table] = frame
    else:
        frame = plans[table]
    return frame.select(*columns)


def _rows(frame, limit, offset=0):
    rows = [row.asDict(recursive=True) for row in frame.offset(offset).limit(limit + 1).collect()]
    return {"rows": rows[:limit], "truncated": len(rows) > limit}


def _bounded_json(name):
    from pyspark.sql import functions as F
    return F.when(F.length(F.encode(F.col(name), "UTF-8")) <= _JOURNAL_BYTES, F.col(name)).alias(name)


def _runs(context, start, end, workspace_id="", pipeline_id="", timezone_name="UTC"):
    from pyspark.sql import functions as F
    frame = _read("METADATA_PIPELINE_RUN", (*_RUN_COLUMNS, "operations", "failures"), context)
    frame = frame.where((F.col("started_at").cast("double") >= start.timestamp())
                        & (F.col("started_at").cast("double") < end.timestamp())
                        & F.col("execution_mode").isin("governed", "ungoverned"))
    for name, value in (("workspace_id", workspace_id), ("pipeline_id", pipeline_id)):
        if value:
            frame = frame.where(F.col(name) == value)
    success = (F.col("status").isin("succeeded", "ungoverned_completed")
               & F.col("boundary_completed") & F.col("completed_at").isNotNull())
    frame = (frame.withColumn("outcome", F.when(success, "Passing").otherwise("Failing"))
             .withColumn("duration_seconds", F.when(F.col("completed_at") >= F.col("started_at"),
                         F.col("completed_at").cast("double") - F.col("started_at").cast("double"))))
    return frame


def _latest(frame, partitions=("workspace_id", "pipeline_id")):
    from pyspark.sql import Window, functions as F
    return frame.withColumn("rank", F.row_number().over(Window.partitionBy(*partitions)
                 .orderBy(F.col("_committed_at").desc_nulls_last(), F.col("run_id").desc()))).where(F.col("rank") == 1).drop("rank")


def _local_day(column, timezone_name):
    from pyspark.sql import functions as F
    # JSON timestamp formatting accepts its own explicit timezone and therefore
    # avoids depending on, or mutating, the notebook's Spark session timezone.
    return F.get_json_object(F.to_json(F.struct(F.col(column).alias("instant")),
        options={"timeZone": timezone_name, "timestampFormat": "yyyy-MM-dd"}), "$.instant")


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
        return len({_asset_identity(op) for op in operations
                    if op.get("pipeline_role") == role and op.get("asset_type") == kind})
    return {"tables_read": count("source", "TABLE"), "tables_written": count("target", "TABLE"),
            "files_read": count("source", "FILE"), "files_written": count("target", "FILE")}


def _asset_identity(asset):
    return str(asset.get('asset_workspace_id') or '').lower(), asset.get('table_id'), asset.get('asset_type')


def _asset_frame(table, columns, context, asset):
    from pyspark.sql import functions as F
    frame = _read(table, columns, context)
    for key in _ASSET_KEY:
        frame = frame.where(F.lower(F.col(key)) == str(asset[key]).lower()) if key == "asset_workspace_id" else frame.where(F.col(key) == asset[key])
    return frame


def _text(value):
    if value is None:
        return "—"
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, default=str)
    return escape(str(value))


def _time(value, timezone_name="UTC"):
    if value is None:
        return "—"
    if isinstance(value, datetime):
        return value.astimezone(ZoneInfo(timezone_name)).strftime("%Y-%m-%d %H:%M %Z")
    return datetime.fromtimestamp(value, ZoneInfo(timezone_name)).strftime("%Y-%m-%d %H:%M %Z")


def _duration(value):
    if value is None or value < 0 or not math.isfinite(value):
        return "—"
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
        note += " More rows exist beyond this bounded preview."
    return (f'<section><h3>{_text(title)}</h3><p>{_text(note)}</p><div class="fo-ops-scroll" tabindex="0" role="region" aria-label="{_text(title)}">'
            '<table><thead><tr>' + ''.join(f'<th scope="col">{_text(h)}</th>' for h in headers) + '</tr></thead><tbody>' + body + '</tbody></table></div></section>')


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


def _operation_duration(op):
    try:
        start = datetime.fromisoformat(str(op["started_at"]).replace("Z", "+00:00"))
        end = datetime.fromisoformat(str(op["completed_at"]).replace("Z", "+00:00"))
        seconds = (end - start).total_seconds()
        return seconds if seconds >= 0 else None
    except (KeyError, ValueError, TypeError):
        return None


def _asset_label(op):
    destination = op.get("destination") or {}
    return (destination.get("relative_path") if op.get("asset_type") == "FILE" else None) or '.'.join(str(v) for v in (destination.get("schema"), destination.get("table_name")) if v) or op.get("table_id") or "Unknown"


def _load_names(context, workspace_id=None, limit=1000):
    from pyspark.sql import functions as F
    frame = _read("METADATA_PIPELINE_RUN", _RUN_COLUMNS, context)
    if workspace_id:
        frame = frame.where(F.col("workspace_id") == workspace_id)
    return [r.asDict() for r in _latest(frame).withColumn("started_at", F.col("started_at").cast("double"))
            .orderBy("_workspace_name", "_notebook_name", "workspace_id", "pipeline_id").limit(limit).collect()]


def _byte_pair(raw, version):
    try:
        ops = _operations({"operations": raw, "run_schema_version": version})
    except (TypeError, KeyError, ValueError):
        return None, None
    return _operation_bytes(ops)


def _operation_bytes(ops):
    values = []
    for role, key in (("source", "read_bytes"), ("target", "write_bytes")):
        current = [o.get("metrics") or {} for o in ops if o["pipeline_role"] == role]
        known = bool(current) and all(type(m.get(key)) is int and m[key] >= 0 and m.get("byte_measurement_source") and m.get("byte_measurement_scope") for m in current)
        value = sum(m[key] for m in current) if known else None
        values.append(value if value is None or value < 2**63 else None)
    return tuple(values)


def _measured(frame):
    from pyspark.sql import functions as F
    return frame.withColumn("bytes", F.udf(_byte_pair, "struct<read:long,write:long>")(_bounded_json("operations"), F.col("run_schema_version")))


def _load_overview(context, filters, limit, page=0, selected_day=None, workspace_sort=None, focus_workspace=None):
    from pyspark.sql import Window, functions as F
    frame = _measured(_runs(context, **filters)).cache()
    try:
        zone = ZoneInfo(filters["timezone_name"])
        first = filters["start"].astimezone(zone).date()
        last = (filters["end"].astimezone(zone)-timedelta(microseconds=1)).date()
        selected_day = selected_day or last
        unique = _latest(frame).count()
        # Choose latest success BEFORE testing coverage; never substitute an older measured Run.
        successful = _latest(frame.where(F.col("outcome") == "Passing"))
        measured = successful.where(F.col("bytes.read").isNotNull() & F.col("bytes.write").isNotNull())
        totals = measured.agg(F.sum("bytes.read").alias("read_bytes"), F.sum("bytes.write").alias("write_bytes"), F.count("*").alias("measured")).first().asDict()
        totals.update(pipelines=unique, successful=successful.count())
        daily = _latest(frame.where(F.col("outcome") == "Passing").withColumn("day", _local_day("started_at", filters["timezone_name"])), ("workspace_id", "pipeline_id", "day"))
        size = F.col("bytes.read") + F.col("bytes.write")
        daily = daily.where(size.isNotNull()).groupBy("day").agg(*[
            F.count(F.when((size >= low) & ((size < high) if i < 3 else F.lit(True)), 1)).alias(str(i))
            for i, (low, high) in enumerate(((0, 100_000_000), (100_000_000, 1_000_000_000), (1_000_000_000, 10_000_000_000), (10_000_000_000, 0)))])
        lookup = {r["day"]: [r[str(i)] for i in range(4)] for r in daily.collect()}
        days, day = [], last
        while day >= first:
            counts = lookup.get(day.isoformat(), [0]*4)
            days.append({"day": day, "counts": counts, "total": sum(counts)})
            day -= timedelta(days=1)
        latest_day = _latest(frame.where(_local_day("started_at", filters["timezone_name"]) == selected_day.isoformat()))
        failed_first = [key for key, enabled in (workspace_sort or {}).items() if enabled]
        order = [F.col("_committed_at").desc_nulls_last(), F.col("run_id").desc()]
        if failed_first or focus_workspace:
            # Retain each workspace's global positions, replacing only its own
            # local ordering. Sorting remains correct before global pagination.
            slots = latest_day.select("workspace_id", "_committed_at", "run_id").withColumn(
                "_global_slot", F.row_number().over(Window.orderBy(*order))).withColumn(
                "_workspace_rank", F.row_number().over(Window.partitionBy("workspace_id").orderBy(*order)))
            if focus_workspace:
                first_slot = slots.where(F.col("workspace_id") == focus_workspace).agg(F.min("_global_slot")).first()[0]
                page = (first_slot-1)//limit if first_slot is not None else 0
        if failed_first:
            local_order = [F.when(F.col("workspace_id").isin(failed_first) & (F.col("outcome") == "Failing"), 0).otherwise(1), *order]
            ranked = latest_day.withColumn("_workspace_rank", F.row_number().over(Window.partitionBy("workspace_id").orderBy(*local_order)))
            latest_day = ranked.join(slots.select("workspace_id", "_workspace_rank", "_global_slot"), ["workspace_id", "_workspace_rank"])
            order = [F.col("_global_slot")]
        summaries = _rows(latest_day.select(*_RUN_COLUMNS, "outcome", "duration_seconds", "bytes", _bounded_json("operations"),
                *(["_global_slot"] if failed_first else []))
            .withColumn("started_at", F.col("started_at").cast("double"))
            .withColumn("completed_at", F.col("completed_at").cast("double"))
            .withColumn("_committed_at", F.col("_committed_at").cast("double"))
            .orderBy(*order).drop("_global_slot"), limit, page*limit)
        for row in summaries["rows"]:
            try:
                row.update(_operation_counts(_operations(row)))
            except (TypeError, KeyError, ValueError):
                row.update(dict.fromkeys(_operation_counts([])))
            row.pop("operations", None)
        workspaces = [r.asDict() for r in latest_day.groupBy("workspace_id").agg(
            F.max_by("_workspace_name", F.struct("_committed_at", "run_id")).alias("_workspace_name"),
            F.count("*").alias("pipelines"), F.count(F.when(F.col("outcome") == "Passing", 1)).alias("passing"),
            F.count(F.when(F.col("outcome") == "Failing", 1)).alias("failing")).orderBy("_workspace_name", "workspace_id").collect()]
        reasons = latest_day.where(F.col('outcome') == 'Failing').withColumn('primary_reason',
            F.coalesce(F.get_json_object(_bounded_json('failures'), '$[0].code'), F.lit('No recorded failure reason')))
        grouped = [r.asDict() for r in reasons.groupBy('workspace_id', 'primary_reason').count().collect()]
        for workspace in workspaces:
            workspace['failure_reasons'] = sorted((r for r in grouped if r['workspace_id'] == workspace['workspace_id']), key=lambda r:(-r['count'], r['primary_reason']))
        search = _load_search({**context, '_dashboard_frames':{'METADATA_PIPELINE_RUN':frame}}, filters)
        return {"totals": totals, "days": days, "selected_day": selected_day, "pipelines": summaries,
                "workspaces": workspaces, "filters": filters, "page": page, "search":search}
    finally:
        frame.unpersist()


def _load_pipeline(context, filters, workspace_id, pipeline_id, limit, page=0):
    from pyspark.sql import functions as F
    selected = {**filters, "workspace_id": workspace_id, "pipeline_id": pipeline_id}
    frame = _runs(context, **selected)
    runs = _rows(frame.select(*_RUN_COLUMNS, "outcome", "duration_seconds")
        .withColumn("started_at", F.col("started_at").cast("double"))
        .withColumn("completed_at", F.col("completed_at").cast("double"))
        .withColumn("_committed_at", F.col("_committed_at").cast("double"))
        .orderBy(F.col("_committed_at").desc_nulls_last(), F.col("run_id").desc()), limit, page*limit)
    # A bounded chart, independent of Run-history pagination; disclose its coverage.
    points = [r.asDict() for r in frame.select("run_id", "duration_seconds", F.col("started_at").cast("double").alias("started_at"))
        .orderBy(F.col("started_at").desc(), F.col("run_id").desc()).limit(500).collect()]
    return {"runs": runs, "history": points, "filters": selected}


def _load_run(context, run_id, workspace_id):
    from pyspark.sql import functions as F
    frame = _read("METADATA_PIPELINE_RUN", (*_RUN_COLUMNS, "operations", "failures", "profiling"), context)
    rows = frame.where((F.col("run_id") == run_id) & (F.col("workspace_id") == workspace_id)).select(
        *[F.col(c).cast("double").alias(c) if c in {"started_at", "completed_at", "_committed_at"} else c for c in _RUN_COLUMNS],
        *[_bounded_json(c) for c in ("operations", "failures", "profiling")]).limit(2).collect()
    if len(rows) != 1:
        raise ValueError("Run unavailable or ambiguous. Refresh the overview.")
    row = rows[0].asDict(recursive=True)
    row["operations"] = _operations(row)
    for name in ("failures", "profiling"):
        row[name] = decode_metadata_row("METADATA_PIPELINE_RUN", {name: row[name], "run_schema_version": row["run_schema_version"]})[name] if row[name] is not None else []
    return row


def _load_search(context, filters, limit=100, query=''):
    from pyspark.sql import functions as F
    frame = _runs(context, **filters)
    query = query.strip().lower()
    if query:
        journal = F.from_json(_bounded_json('operations'), 'array<struct<status:string,destination:struct<schema:string,table_name:string,relative_path:string>>>')
        table_match = F.exists(journal, lambda o:(o.status != 'not_started') & F.lower(F.concat_ws(' ',
            F.concat_ws('.',o.destination['schema'],o.destination.table_name),o.destination.relative_path)).contains(query))
        frame = frame.where(F.lower(F.concat_ws(' · ', '_notebook_name', '_workspace_name')).contains(query) | table_match)
    loaded = _rows(_latest(frame).select(*_RUN_COLUMNS, _bounded_json("operations"))
        .orderBy(F.col("_committed_at").desc_nulls_last(), F.col("run_id").desc()), limit)
    choices, seen = [], set()
    for row in loaded["rows"]:
        base = {k: row[k] for k in ("workspace_id", "pipeline_id", "run_id", "_notebook_name", "_workspace_name")}
        identity = (row["workspace_id"], row["pipeline_id"])
        if identity not in seen:
            choices.append({**base, "label": _pipeline_name(row)+" · "+_workspace_name(row), "operation_key": None})
            seen.add(identity)
        try:
            for op in _operations(row):
                key = (*identity, op["operation_key"])
                if key not in seen:
                    choices.append({**base, "label": _asset_label(op)+" · "+_pipeline_name(row)+" · "+_workspace_name(row), "operation_key": op["operation_key"]})
                    seen.add(key)
        except (ValueError, TypeError, KeyError):
            continue
    if query:
        choices = [r for r in choices if query in r['label'].lower()]
    return {"rows": choices[:1000], "truncated": loaded["truncated"] or len(choices)>1000}


def _load_profile(context, asset, run_id, pipeline_role, committed_at=None):
    from pyspark.sql import functions as F
    frame = _asset_frame("METADATA_DATA_PROFILED", _PROFILE_COLUMNS, context, asset).where(F.col("pipeline_role") == pipeline_role)
    if committed_at is not None:
        cutoff = committed_at.timestamp() if isinstance(committed_at, datetime) else committed_at
        frame = frame.where((F.col('run_id') == run_id) | (F.col('_committed_at').cast('double') <= cutoff))
    latest = frame.orderBy(F.when(F.col("run_id") == run_id, 0).otherwise(1), F.col("_committed_at").desc(), F.col("profile_snapshot_id").desc()).first()
    if not latest:
        return {"rows": [], "truncated": False}
    return _rows(frame.where(F.col("profile_snapshot_id") == latest["profile_snapshot_id"])
        .withColumn("_committed_at", F.col("_committed_at").cast("double")).orderBy("column_name"), 100)


def _load_details(context, run, operation):
    from pyspark.sql import functions as F
    from fabricops_kit.activated_pipeline.shared import validate_activation_contract_payload
    asset = {k: operation[k] for k in _ASSET_KEY}
    result = {"asset": asset, "operation": operation, "profile": {"rows": [], "truncated": False}, "contract": None,
              "guardrails": {"rows": [], "truncated": False}, "unavailable": []}
    try:
        result["profile"] = _load_profile(context, asset, run["run_id"], operation["pipeline_role"], run.get('_committed_at'))
    except Exception:
        result["unavailable"].append("profile")
    if not operation.get("contract_id"):
        return result
    try:
        frame = _asset_frame("METADATA_DATA_CONTRACT", _CONTRACT_COLUMNS, context, asset)
        records = frame.where((F.col("contract_id") == operation["contract_id"]) & (F.col("contract_version") == operation["contract_version"]))
        rows = records.select(*_ASSET_KEY, "contract_id", "contract_version", "status", _bounded_json("contract_payload_json")).limit(2).collect()
        if len(rows) != 1:
            raise ValueError("Exact Contract missing or ambiguous.")
        result["contract"] = validate_activation_contract_payload(rows[0].asDict(), operation)
    except Exception:
        result["unavailable"].append("exact Contract integrity")
    try:
        from pyspark.sql import Window
        cols = _GUARDRAIL_COLUMNS
        frame = _asset_frame("METADATA_GUARDRAIL_RESULTS", cols, context, asset).where(
            (F.col("run_id") == run["run_id"]) & (F.col("execution_workspace_id") == run["workspace_id"])
            & (F.col("contract_id") == operation["contract_id"]) & (F.col("contract_version") == operation["contract_version"]))
        same_asset = [op for op in run["operations"] if _asset_identity(op) == _asset_identity(asset)]
        frame = frame.withColumn('result_payload_json', _bounded_json('result_payload_json'))
        key = F.get_json_object('result_payload_json', '$.operation_key')
        if len(same_asset) > 1 and frame.where(key.isNull()).limit(1).count():
            result['unavailable'].append('historical Guardrail operation association')
        frame = frame.where((key == operation['operation_key']) | (key.isNull() & F.lit(len(same_asset) == 1)))
        # Only frozen rules belonging to this exact operation's verified Contract
        # enter counts or previews. Deduplicate retries before aggregating.
        rules = F.lit(False)
        for rule in (result['contract'] or {}).get('guardrails', []):
            rules = rules | ((F.col('guardrail_rule_id') == rule['guardrail_rule_id']) & (F.col('guardrail_version') == rule['guardrail_version']))
        frame = frame.where(rules).withColumn('_rule_rank', F.row_number().over(Window.partitionBy('guardrail_rule_id', 'guardrail_version')
            .orderBy(F.col('_committed_at').desc(), F.col('guardrail_result_id').desc()))).where(F.col('_rule_rank') == 1).drop('_rule_rank').cache()
        try:
            counts = {r['status']:r['count'] for r in frame.groupBy('status').count().collect()}
            loaded = _rows(frame.select(*cols).orderBy(F.when(F.col('status').isin('failed','blocked','error'),0).otherwise(1),
                F.col('_committed_at').desc(), 'guardrail_result_id'), 100)
        finally:
            frame.unpersist()
        accepted = []
        for row in loaded["rows"]:
            payload = parse_metadata_json(row["result_payload_json"], field="result_payload_json")
            key = payload.get("operation_key")
            if key == operation["operation_key"] or key is None and len(same_asset) == 1:
                accepted.append({**row, "payload": payload})
            elif key is None:
                result["unavailable"].append("historical Guardrail operation association")
        result["guardrails"] = {**loaded, "rows": accepted, "counts": counts}
    except Exception:
        result["unavailable"].append("Guardrail results")
    return result


def _load_run_evidence(context, run):
    """Read scoped metadata once, then reuse exact decoded details for this Run."""
    from pyspark.sql import functions as F
    frames = {}
    scoped = {**context, '_dashboard_frames': frames}
    keys = list({_asset_identity(o) for o in run['operations']})
    if not keys:
        return []
    try:
        for table, cols in (('METADATA_DATA_PROFILED', _PROFILE_COLUMNS), ('METADATA_DATA_CONTRACT', _CONTRACT_COLUMNS), ('METADATA_GUARDRAIL_RESULTS', _GUARDRAIL_COLUMNS)):
            try:
                frame = _read(table, cols, context)
                assets = frame.sparkSession.createDataFrame(keys, list(_ASSET_KEY))
                frame = frame.withColumn('asset_workspace_id', F.lower('asset_workspace_id')).join(F.broadcast(assets), list(_ASSET_KEY), 'left_semi')
                if table == 'METADATA_GUARDRAIL_RESULTS':
                    frame = frame.where((F.col('run_id') == run['run_id']) & (F.col('execution_workspace_id') == run['workspace_id']))
                frames[table] = frame.cache()
            except Exception as exc:
                frames[table] = exc
        return [_load_details(scoped, run, op) for op in run['operations']]
    finally:
        for frame in frames.values():
            if not isinstance(frame, Exception):
                frame.unpersist()


_STYLE = """<style>
.fo-ops{font:13px/1.5 Segoe UI,Arial,sans-serif;color:#19243A;background:#fff}
.fo-ops *{box-sizing:border-box}.fo-ops h3{font-size:16px;margin:16px 0 8px}.fo-ops p{color:#52627A;margin:6px 0 12px}
.fo-ops-scroll{overflow:auto;max-width:100%;max-height:420px;border:1px solid #DDE3F3}
.fo-ops table{border-collapse:collapse;width:100%;min-width:650px;font-size:12px;table-layout:fixed}
.fo-ops th,.fo-ops td{padding:8px 10px;border-bottom:1px solid #DDE3F3;text-align:left;vertical-align:top;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
.fo-ops th{background:#F6F8FF;position:sticky;top:0}.fo-ops svg{display:block;min-width:620px;width:100%;height:auto}.fo-ops-chart{max-width:100%;overflow:auto}
.fo-ops-kpis{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;margin:16px 0}
.fo-ops-kpis>div{padding:16px;border:1px solid #DDE3F3}.fo-ops-kpis strong{display:block;font:650 26px/1.5 Segoe UI,Arial,sans-serif;font-variant-numeric:tabular-nums;margin-top:4px}
.fo-ops-native-row{display:grid;grid-template-columns:minmax(180px,1.5fr) repeat(5,minmax(90px,1fr));gap:12px;border-bottom:1px solid #DDE3F3;padding:8px;align-items:center;width:100%;min-width:800px}
.fo-ops-day-row .widget-button{min-height:30px}.fo-ops-day-row{padding-block:4px;grid-template-columns:minmax(115px,1.5fr) repeat(5,minmax(85px,1fr));min-width:690px}
.fo-ops-native-row .widget-button{white-space:normal;overflow-wrap:anywhere;text-align:left;height:auto;min-height:36px;color:#2563EB;background:transparent;border:0}
.fo-ops-native-row .widget-html-content{font:12px/1.4 Segoe UI,Arial,sans-serif;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
.fo-ops-native-row small{display:block;color:#52627A}.fo-selected-day{text-decoration:underline;font-weight:650}
.fo-ops-native-heading{font-weight:650;background:#F6F8FF}
.fo-ops-filters{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(210px,100%),1fr));gap:12px;width:100%}
.fo-ops-field .widget-inline-hbox{flex-direction:column;align-items:stretch;height:auto}.fo-ops-field .widget-label{text-align:left;width:auto!important;margin:0 0 4px}
.fo-ops-status{display:inline-block;font-weight:650}.fo-ops-fail{color:#B91C1C}.fo-ops-pass{color:#15803D}
.fo-ops-summary{display:flex;flex-wrap:wrap;gap:24px;padding:12px 0;border-block:1px solid #DDE3F3;font-variant-numeric:tabular-nums}.fo-ops-summary strong{margin-left:8px;font-size:18px}
.fo-ops-aggregates{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px 24px}.fo-ops .fo-ops-aggregates table{min-width:0}
.fo-timing{position:relative;min-width:130px}.fo-timing-trigger{font:12px Segoe UI,Arial,sans-serif;border:1px solid #DDE3F3;border-radius:3px;min-height:34px;width:100%;background:linear-gradient(to right,#DDE3F3 var(--portion),#F6F8FF var(--portion));color:#19243A;text-align:left;padding:7px;cursor:pointer}
.fo-pop{display:none;position:fixed;top:20%;left:calc(50% - 150px);width:300px;max-height:65vh;overflow:auto;max-width:75vw;background:white;border:1px solid #DDE3F3;padding:12px;z-index:30;font:12px/1.5 Segoe UI,Arial,sans-serif;box-shadow:0 4px 12px #19243A18;overflow-wrap:anywhere}
.fo-timing:not([data-dismissed]):hover>.fo-pop,.fo-timing:not([data-dismissed]):focus-within>.fo-pop,.fo-timing[data-pinned]>.fo-pop{display:block}.fo-pop ul{padding-left:16px;margin:6px 0}.fo-pop button{font:inherit;cursor:pointer}
.fo-ops :focus-visible,.fo-timing-trigger:focus-visible{outline:2px solid #2563EB;outline-offset:2px}
@media(max-width:650px){.fo-ops-kpis,.fo-ops-aggregates{grid-template-columns:1fr}.fo-pop{position:fixed;top:20%;left:5%;width:90%;max-width:90vw}}
</style>"""


def _bytes(value):
    if value is None:
        return "—"
    for unit, divisor in (("TB", 1e12), ("GB", 1e9), ("MB", 1e6), ("KB", 1e3)):
        if value >= divisor:
            return f"{value/divisor:,.1f} {unit}"
    return f"{value:,} B"


def _outcome(run):
    return "Passing" if run.get("status") in {"succeeded", "ungoverned_completed"} and run.get("boundary_completed") and run.get("completed_at") is not None else "Failing"


def _status(value):
    passed = value == "Passing"
    return f'<span class="fo-ops-status fo-ops-{"pass" if passed else "fail"}">{"✓ Pass" if passed else "× Fail"}</span>'


def _elapsed(run):
    start, end = run.get("started_at"), run.get("completed_at")
    return end-start if start is not None and end is not None and end >= start else None


def _render_overview(data):
    totals = data["totals"]
    coverage = f'{totals["measured"]} of {totals["successful"]} latest successful Runs have both byte measurements. Missing values excluded; no older measured Run substituted.'
    values = (("Unique pipelines", f'{totals["pipelines"]:,}', "Distinct execution workspace + pipeline in this period"),
        ("Read · latest success", _bytes(totals["read_bytes"]), coverage), ("Write · latest success", _bytes(totals["write_bytes"]), coverage))
    return _wrap('<div class="fo-ops-kpis">' + ''.join(f'<div><span tabindex="0" title="{_text(note)}">{_text(label)}</span><strong>{_text(value)}</strong></div>' for label, value, note in values) + '</div>')


def _timing_breakdown(timing):
    categories, supporting = {}, []
    phases = {p["id"]: p for p in timing["phases"]}
    def category_for(phase):
        ancestor, visited = phase, set()
        while ancestor is not None and ancestor["id"] not in visited:
            visited.add(ancestor["id"])
            if ancestor["status"] in {"disabled", "skipped", "not_due", "not_applicable", "not_run", "omitted"}:
                return "Supporting activities"
            ancestor = phases.get(ancestor["parent_id"])
        seen = set()
        while phase is not None and phase["id"] not in seen:
            seen.add(phase["id"])
            name = phase["name"].lower()
            if any(word in name for word in ("metadata", "history", "schedule", "admission", "preparation", "rendering", "reporting")):
                return "Supporting activities"
            if phase["parent_id"] is not None:
                if name in {"read", "write", "table write", "file write"}:return "Main activity"
                if any(t in name for t in ("guardrail", "schema", "data quality", "freshness", "sensitive data", "source drift")):return "Guardrails"
                if "sampl" in name:return "Sampling"
                if "profil" in name:return "Profiling"
            phase = phases.get(phase["parent_id"])
        return "Supporting activities"
    for phase in timing["phases"]:
        seconds = phase["exclusive_seconds"]
        if seconds <= 0:
            continue
        category = category_for(phase)
        categories[category] = categories.get(category, 0)+seconds
        if category == "Supporting activities":
            supporting.append((phase["name"] if phase["parent_id"] is not None else "Operation self time", seconds))
    remainder = timing["duration_seconds"]-sum(categories.values())
    if remainder>0.000001:
        categories["Concurrent / unallocated time"] = remainder
    return categories, supporting


def _run_aggregates(run, details):
    """Aggregate only attributable measurements; count each physical table once."""
    categories = dict.fromkeys(('Data movement', 'Guardrails', 'Profiling', 'Supporting activities'), 0.)
    timed = 0
    partial = 0
    unallocated = 0.
    for op in run['operations']:
        timing = op.get('timing')
        if not timing:
            continue
        timed += 1
        partial += timing['coverage'] != 'complete'
        measured, _ = _timing_breakdown(timing)
        for key, seconds in measured.items():
            category = {'Main activity':'Data movement', 'Sampling':'Profiling'}.get(key, key)
            if category in categories:
                categories[category] += seconds
            else:
                unallocated += seconds
    guardrails = {'pass':0, 'fail':0, 'other':0, 'operations':0, 'unresolved':0, 'missing':0}
    tables = {}
    affected = {}
    for index, (op, data) in enumerate(zip(run['operations'], details, strict=True)):
        recorded = data['guardrails']
        if data['contract'] is not None and 'counts' in recorded:
            guardrails['operations'] += bool(recorded['counts'])
            guardrails['missing'] += max(0, len({(r['guardrail_rule_id'],r['guardrail_version']) for r in data['contract'].get('guardrails',[])}) - sum(recorded['counts'].values()))
            for status, count in recorded['counts'].items():
                key = 'pass' if status == 'passed' else 'fail' if status in {'failed','blocked','error'} else 'other'
                guardrails[key] += count
                if key == 'fail':
                    affected.setdefault(_asset_identity(op), index)
        elif op.get('contract_id'):
            guardrails['unresolved'] += 1
        if op['asset_type'] != 'TABLE':
            continue
        entry = tables.setdefault(_asset_identity(op), {'labels':set(), 'unresolved':False, 'missing_label':False, 'profiles':[], 'index':index})
        payload = data['contract']
        if payload is None:
            entry['unresolved'] = bool(op.get('contract_id')) or entry['unresolved']
            entry['missing_label'] = True
        else:
            label = next((e.get('value') for e in (payload.get('enrichment') or {}).get('table', [])
                if e.get('column_id') == '' and str(e.get('enrichment_type', '')).lower() == 'classification'), None)
            if label:
                entry['labels'].add(str(label))
            else:
                entry['missing_label'] = True
        profiles = data['profile']['rows']
        entry['profiles'].append('No recorded profile' if not profiles else 'Selected Run profile' if profiles[0]['run_id'] == run['run_id'] else 'Older profile')
    classifications = {}
    profiling = dict.fromkeys(('Selected Run profile', 'Older profile', 'No recorded profile'), 0)
    for identity, entry in tables.items():
        labels = sorted(entry['labels'])
        if len(labels) > 1:
            classification = 'Conflicting: ' + ' / '.join(labels)
            affected.setdefault(identity, entry['index'])
        elif entry['unresolved'] or entry['missing_label'] and labels:
            classification = 'Unresolved Contract classification' + (' · ' + labels[0] + ' recorded' if labels else '')
            affected.setdefault(identity, entry['index'])
        else:
            classification = labels[0] if labels else 'No recorded classification'
        classifications[classification] = classifications.get(classification, 0) + 1
        coverage = max(entry['profiles'], key=lambda label:('Selected Run profile','Older profile','No recorded profile').index(label))
        profiling[coverage] += 1
    return {'timings':categories if timed else dict.fromkeys(categories), 'timed':timed, 'partial':partial, 'unallocated':unallocated,
            'guardrails':guardrails, 'classifications':classifications, 'profiling':profiling, 'tables':len(tables), 'affected':list(affected.values())}


def _render_run_aggregates(run, summary):
    def panel(title, headers, rows, hint, coverage):
        return '<div>'+_table(title,headers,rows,note=hint)+'<details><summary>Coverage</summary><p>'+_text(coverage)+'</p></details></div>'
    timing_note = (f'{summary["timed"]} of {len(run["operations"])} operations have recorded phase timings; {summary["partial"]} partial. '
        'Exclusive timings are summed per operation; overlapping operations/phases may exceed Run elapsed. Profiling includes saved-sample capture. '
        'Final Run persistence, rendering and time outside accepted-operation boundaries are excluded. '
        f'Concurrent/unallocated recorded time: {_duration(summary["unallocated"]) if summary["timed"] else "—"}.')
    guards = summary['guardrails']
    guard_note = (f'{guards["operations"]} operations with verified outcomes; {guards["unresolved"]} unresolved Contract/result associations. '
        'Latest outcome per operation and exact rule revision. Missing outcomes are excluded, not passes. Use affected tables below or operation rows for rule details.')
    html = '<h3>Run summary</h3><div class="fo-ops-aggregates">'
    html += panel('Recorded time', ('Activity','Measured exclusive time'), [(k,_duration(v)) for k,v in summary['timings'].items()],
        f'{summary["timed"]}/{len(run["operations"])} operations measured · {summary["partial"]} partial. Phase sums may overlap Run elapsed.',timing_note)
    html += panel('Guardrails', ('Outcome','Rule executions'), [('Pass',guards['pass']),('Fail',guards['fail']),('Other recorded status',guards['other']),('Not recorded',guards['missing'])],
        f'{guards["unresolved"]} unresolved operation associations.',guard_note)
    html += panel('Contract classification', ('Approved classification','Distinct tables'), sorted(summary['classifications'].items()),
        f'{summary["tables"]} distinct physical tables.', 'Exact operation Contracts only; conflicting classifications stay visible. Unresolved associations are excluded from approved labels.')
    html += panel('Profiling coverage', ('Coverage','Distinct tables'), list(summary['profiling'].items()),
        'Each table once; least-covered participating role.',
        'Each table counted once using its least-covered participating role. Older/different Run profiles are not selected-Run evidence; unavailable metadata counts as no recorded profile, not proof profiling never ran.')
    return _wrap(html + '</div>')


def _timing_popover(op, run):
    duration, total = _operation_duration(op), _elapsed(run)
    percentage = 100*duration/total if duration is not None and total is not None and total>0 else None
    percent = f'{percentage:.0f}%' if percentage is not None else '—'
    width = min(100, max(0, percentage or 0))
    identity = 'fo-timing-'+uuid4().hex
    timing = op.get("timing")
    html = f'<div class="fo-timing"><button type="button" class="fo-timing-trigger" style="--portion:{width:.3f}%" aria-expanded="false" aria-controls="{identity}">{_duration(duration)} · {percent}</button><div class="fo-pop" id="{identity}" role="dialog" aria-label="Recorded operation timing"><strong>Operation elapsed: {_duration(duration)} · {percent}</strong>'
    if not timing:
        html += '<p>Stage timing not recorded for this Run.</p>'
    else:
        categories, supporting = _timing_breakdown(timing)
        html += '<p>Recorded clock: ' + _duration(timing["duration_seconds"]) + '</p><ul>' + ''.join(f'<li>{_text(k)}: {_duration(v)}</li>' for k,v in categories.items()) + '</ul>'
        if supporting:
            html += '<strong>Supporting detail</strong><ul>' + ''.join(f'<li>{_text(k)}: {_duration(v)}</li>' for k,v in supporting[:20]) + '</ul>'
        html += '<p>Accepted operation to pre-persistence boundary. Final Run metadata persistence and notebook rendering are outside this clock. Coverage: '+_text(timing["coverage"])+'.</p>'
    return html + '<button type="button" data-fo-close>Close timing</button></div></div>'


def _render_guardrails(data):
    contract = data["contract"]
    if contract is None:
        return _wrap('<p>No verified exact Contract for this operation.</p>')
    results = data["guardrails"]
    rows = []
    names = {c['column_id']:c['column_name'] for c in (contract.get('table') or {}).get('columns',[])}
    for rule in contract.get("guardrails", []):
        matches = [r for r in results["rows"] if r["guardrail_rule_id"] == rule["guardrail_rule_id"] and r["guardrail_version"] == rule["guardrail_version"]]
        for result in matches or [None]:
            payload = result["payload"] if result else {}
            expected = payload.get("expected", rule.get("rule_parameters"))
            observed = payload.get("observed", payload.get("actual"))
            if observed is None and result:
                observed = {k:payload[k] for k in ("failed_count", "failed_percent", "total_count", "applicable_count", "missing_columns", "unexpected_columns", "datatype_mismatches", "summary") if k in payload} or None
            label = str(rule.get("rule_type") or "—") + (" · " + names[rule["column_id"]] if rule.get("column_id") in names else "")
            rows.append((label, expected, observed, result["status"] if result else "No matching recorded outcome",
                         (str(result.get("action") or rule.get("action") or "") + " · " + ("Continue" if result["can_continue"] else "Block")) if result else None, result.get("reason") if result else None))
    return _wrap(_table("Guardrails used", ("Rule", "Expected", "Observed", "Outcome", "Action", "Reason"), rows,
        truncated=results["truncated"], note="Exact Run, physical asset, Contract and rule revision. Expected/observed values are recorded aggregate outcomes."))


def _render_classification(data):
    payload = data["contract"]
    if payload is None:
        return _wrap('<p>No verified exact Contract classification available.</p>')
    op = data["operation"]
    columns = (payload.get("table") or {}).get("columns") or []
    enrichment = payload.get("enrichment") or {}
    entries = [*enrichment.get("table", []), *enrichment.get("columns", [])]
    def value(column, kind):
        return next((e.get("value") for e in entries if e.get("column_id") == column and str(e.get("enrichment_type", "")).lower() == kind), None)
    html = f'<p>Exact Contract version {_text(op["contract_version"])} used by this Run. Final values are steward-authored Contract decisions.</p>'
    html += _table("Final classification and descriptions", ("Dataset / column", "Classification", "Description"),
        [("Dataset", value("", "classification"), value("", "description")),
         *[(c["column_name"], value(c["column_id"], "classification"), value(c["column_id"], "description")) for c in columns[:100]]], truncated=len(columns)>100)
    for history in (payload.get("sensitivity_assessment") or {}).get("history", [])[-5:]:
        rec = history.get("recommendations") or {}
        html += _table("Retained AI suggestions", ("Subject", "Suggestion", "Reasoning"),
            [("Dataset", rec.get("dataset_classification"), rec.get("dataset_rationale")),
             *[(r.get("column_name") or r.get("column_id"), r.get("ai_suggested_classification"), r.get("rationale")) for r in rec.get("columns", [])[:100]]],
            note=f'Advisory, separate from final steward decisions. Assessed {history.get("assessed_at")}; method {history.get("method")}.')
    return _wrap(html)


def _render_profile(data, run, timezone_name):
    records = data["profile"]
    if not records["rows"]:
        return _wrap('<p>No saved profile for this asset.</p>')
    first = records["rows"][0]
    origin = 'Selected Run' if first["run_id"] == run["run_id"] else 'Different Run — latest available snapshot'
    note = f'{origin} · {_time(first["_committed_at"], timezone_name)} · scope {first["profile_scope"]} · row limit {first.get("profiling_max_rows")}. Snapshot {first["profile_snapshot_id"]}; Run {first["run_id"]}.'
    return _wrap('<p><strong>'+_text(origin)+'</strong></p>'+_table("Data profile", ("Column", "Type", "Profiled rows", "Null %", "Distinct", "Mean", "Min", "Max"),
        [(r["column_name"],r["data_type"],r["row_count"],r["null_percent"],r["distinct_count"],r["mean_value"],r["min_value"],r["max_value"]) for r in records["rows"]], note=note, truncated=records["truncated"]))


def _browser_support(scope, *, scroll=False):
    from IPython import display as ip
    # Native widgets retain Python callbacks. This small scoped enhancement only
    # supplies explicit navigation focus/scroll, semantic rows and timing popovers.
    script = """(()=>{const scope=SCOPE;
let scrolled=false;const install=()=>{const root=document.querySelector('.'+scope);if(!root)return false;
root.querySelectorAll('.fo-data-table').forEach(t=>t.setAttribute('role','table'));
root.querySelectorAll('.fo-ops-native-row').forEach(r=>{r.setAttribute('role','row');Array.from(r.children).forEach(c=>c.setAttribute('role',r.classList.contains('fo-ops-native-heading')?'columnheader':'cell'));});
if(!root.dataset.foInstalled){root.dataset.foInstalled='1';
const roles=()=>{root.querySelectorAll('.fo-data-table').forEach(t=>t.setAttribute('role','table'));root.querySelectorAll('.fo-ops-native-row').forEach(r=>{r.setAttribute('role','row');Array.from(r.children).forEach(c=>c.setAttribute('role',r.classList.contains('fo-ops-native-heading')?'columnheader':'cell'));});};
const observer=new MutationObserver(()=>requestAnimationFrame(roles));observer.observe(root,{childList:true,subtree:true});
const place=b=>{const r=b.querySelector('button').getBoundingClientRect(),p=b.querySelector('.fo-pop');p.style.left=Math.max(8,Math.min(innerWidth-308,r.left))+'px';p.style.top=Math.max(8,Math.min(innerHeight-330,r.bottom+6))+'px';};
root.addEventListener('focusin',e=>{const b=e.target.closest('.fo-timing');if(b)place(b);});
root.addEventListener('click',e=>{const box=e.target.closest('.fo-timing');
 if(e.target.closest('[data-fo-close]')){box.removeAttribute('data-pinned');box.dataset.dismissed='1';box.querySelector('button').setAttribute('aria-expanded','false');box.querySelector('button').focus();}
 else if(e.target.closest('.fo-timing-trigger')){if(box.hasAttribute('data-pinned')){box.removeAttribute('data-pinned');box.dataset.dismissed='1';}else{delete box.dataset.dismissed;box.dataset.pinned='1';}box.querySelector('button').setAttribute('aria-expanded',box.hasAttribute('data-pinned')?'true':'false');}});
root.addEventListener('keydown',e=>{if(e.key==='Escape'){root.querySelectorAll('.fo-timing').forEach(b=>{delete b.dataset.pinned;b.dataset.dismissed='1';b.querySelector('button').setAttribute('aria-expanded','false');});}});
root.addEventListener('mouseover',e=>{const box=e.target.closest('.fo-timing');if(box&&!box.contains(e.relatedTarget)){delete box.dataset.dismissed;place(box);}});
root.addEventListener('focusout',e=>{const box=e.target.closest('.fo-timing');if(box&&!box.contains(e.relatedTarget))delete box.dataset.dismissed;});}
SCROLL;return true};if(!install()){const pending=new MutationObserver(()=>{if(install())pending.disconnect();});pending.observe(document.body,{childList:true,subtree:true});setTimeout(()=>pending.disconnect(),10000);}setTimeout(install,150);})();"""
    script = script.replace('SCOPE', json.dumps(scope)).replace('SCROLL', "if(!scrolled){scrolled=true;root.scrollTop=0;root.scrollIntoView({block:'start',behavior:'instant'});root.setAttribute('tabindex','-1');root.focus({preventScroll:true});}" if scroll else '')
    ip.display(ip.Javascript(script))


def widget_operations_dashboard(*, days: int = 7, workspace_id: str | None = None, row_limit: int = 25, context: dict | None = None) -> dict:
    """Display the operational overview with pipeline and table drill-through tabs.

    Parameters
    ----------
    days : int, default=7
        Initial recent calendar-day window, from 1 to 90. Latest restores this
        invocation's window. All dates follow configured audit_timezone.
    workspace_id : str | None, optional
        Exact execution workspace scope; controls show searchable names.
    row_limit : int, default=25
        Pipeline/Run page size, from 1 to 100; full-scope aggregates are separate.
    context : dict | None, optional
        setup_notebook context with the configured Metadata store.

    Returns
    -------
    dict
        Displayed widget, controls, snapshot state and refresh action.

    Notes
    -----
    Preview API. Dashboard navigation only reads configured Metadata tables and
    explicitly requested validated saved samples. No business-data scans, new
    profiling, assessments or estimates are triggered. Calendar membership uses
    Run start instants. Latest metadata commits rank Runs, with run_id tie-breaks;
    metadata commits do not assert successful data publication.
    Unique pipelines are execution workspace + pipeline identity in the period.
    Bytes select one latest successful completed-boundary Run first, then exclude
    unmeasured selections; reruns do not multiply totals. Daily size counts require
    both Read/Write byte measurements and count each measured successful pipeline
    once/day; the daily Total excludes successful pipelines with missing bytes.
    Historical and unsupported bytes remain unavailable, not zero. Stored selected
    source-file footprint and newly published file bytes have explicit recorded
    sources/scopes; these are not executor/network traffic counters.
    Selected-day workspace health uses each pipeline's latest Run; incomplete
    counts as failing. Workspace failure controls sort without filtering.
    Timing bars compare actual operation elapsed with Run elapsed; overlap may
    make percentages sum above 100. Versioned child timings exclude final Run
    persistence and rendering. Old Runs retain totals without fabricated splits.
    Exact immutable Contract versions/hashes and Guardrail association are checked.
    Profiles match the operation role and prefer the selected Run, then label any
    latest-snapshot fallback. Saved historical samples retain snapshot validation.
    Workspace failure groups count each latest failing pipeline once by its first
    recorded failure code. Run summaries deduplicate physical tables, expose
    conflicting exact-Contract classifications, use measured exclusive timings
    without reconciling overlap/outside-boundary time to elapsed, and count exact
    operation/rule outcomes before limiting previews. Profiling coverage uses the
    least-covered participating role; fallbacks never borrow future snapshots.
    Quick jump filters scope/name/table before selecting up to 100 latest matching
    pipelines/1000 entries; reruns cannot crowd out other pipelines. Metadata plans,
    scoped evidence and decoded measurements are reused within a refresh.
    Duration history covers up to 500 Runs. Table clicks open a separate Table
    details tab with Guardrails, Classification, Data profile and Sample sections.
    Back to pipeline preserves the selected Run without reloading metadata.
    Explicit date/Run/search navigation scrolls to the widget start. Tab/popover
    updates preserve position. Errors replace old details and retain scope.

    """
    if isinstance(days, bool) or not isinstance(days, int) or not 1<=days<=90:
        raise ValueError("days must be an integer from 1 to 90.")
    if isinstance(row_limit, bool) or not isinstance(row_limit, int) or not 1<=row_limit<=100:
        raise ValueError("row_limit must be an integer from 1 to 100.")
    if workspace_id is not None and not isinstance(workspace_id, str):
        raise ValueError("workspace_id must be text or None.")
    from IPython import display as ip
    widgets = shared.require_ipywidgets()
    config, _, runtime = resolve_fabric_context(context=context)
    routed = {**runtime, "config": config}
    zone_name = get_audit_timezone(config)
    today = datetime.now(ZoneInfo(zone_name)).date()
    scope = 'fo-dashboard-'+uuid4().hex
    state = {"snapshot": None, "filters": None, "names": [], "pipeline": None, "pipeline_row": None, "run": None, "asset": None,
             "evidence": None,
             "page": 0, "run_page": 0, "selected_day": None, "workspace_sort": {}, "workspace_open": {}, "generation": 0, "updating": False, "timezone_name": zone_name}
    layout = widgets.Layout
    def html(value=''):
        return widgets.HTML(value, layout=layout(width="100%", min_width="0", overflow="visible"))
    def field(label, control):
        control.description = label
        control.style.description_width = 'initial'
        box = widgets.VBox([control], layout=layout(width="100%", min_width="0"))
        box.add_class('fo-ops-field')
        return box
    period = widgets.Dropdown(options=[('Today',1),('Last 7 days',7),('Last 30 days',30),('Last 90 days',90),('Custom',0)], value=days if days in (1,7,30,90) else 0, layout=layout(width="100%"))
    start, end = widgets.DatePicker(value=today-timedelta(days=days-1), layout=layout(width="100%")), widgets.DatePicker(value=today, layout=layout(width="100%"))
    workspace_selector = shared.render_searchable_selector(widgets=widgets,label='Workspace',rows=[],label_fn=_workspace_name,value_fn=lambda r:r['workspace_id'],empty_label='All workspaces',placeholder='Search workspaces…')
    pipeline_selector = shared.render_searchable_selector(widgets=widgets,label='Pipeline',rows=[],label_fn=lambda r:_pipeline_name(r)+' · '+_workspace_name(r),value_fn=lambda r:json.dumps([r['workspace_id'],r['pipeline_id']]),empty_label='All pipelines',placeholder='Search pipelines…')
    workspace, pipeline = workspace_selector['selector'], pipeline_selector['selector']
    quick = shared.render_searchable_selector(widgets=widgets,label='Quick jump',rows=[],label_fn=lambda r:r['label'],value_fn=lambda r:json.dumps({k:r[k] for k in ('workspace_id','pipeline_id','run_id','operation_key')}),empty_label='Find a pipeline or table',placeholder='Find a pipeline or table…')
    latest = widgets.Button(description='↶ Latest',icon='',tooltip='Restore the recent window; retain workspace and pipeline')
    refresh_button = widgets.Button(description='Refresh')
    back = widgets.Button(description='Workspace overview')
    report, status, dates_label, search_note, pipeline_heading, run_summary, chart, operation_heading, inspector_heading = (html() for _ in range(9))
    run_insights = widgets.VBox(layout=layout(width='100%',min_width='0'))
    find = widgets.Button(description='Find',tooltip='Search scoped metadata before limiting results')
    quick['search'].ensure_option=False
    daily, workspaces, history, operations = (widgets.VBox(layout=layout(width="100%",min_width="0")) for _ in range(4))
    guardrails, classification, profile_report, sample_report = (html() for _ in range(4))
    sample_button = widgets.Button(description='Load saved sample',disabled=True)
    inspector = widgets.Tab(children=[guardrails, classification, profile_report, widgets.VBox([sample_button,sample_report])],layout=layout(width='100%'))
    for i,title in enumerate(('Guardrails','Classification','Data profile','Sample')):
        inspector.set_title(i,title)
    table_hint=html(_wrap('<p>Select a table from a pipeline Run.</p>'))
    inspector.layout.display='none'
    table_view=widgets.VBox([table_hint,inspector_heading,inspector],layout=layout(width='100%',min_width='0'))
    run_history = widgets.Accordion(children=[history],selected_index=0)
    run_history.set_title(0,'Run history')
    previous, next_button, previous_runs, next_runs = (widgets.Button(description=t) for t in ('Previous pipelines','Next pipelines','Previous Runs','Next Runs'))
    overview_view = widgets.VBox([widgets.HBox([quick['search'],find]),search_note,report,html(_wrap('<h3>Daily pipelines by data size</h3><p>Counts and Total include only successful pipelines with both Read and Write bytes recorded. Incremental/query Reads may be unmeasured and excluded.</p>')),daily,workspaces,widgets.HBox([previous,next_button])],layout=layout(width='100%',min_width='0'))
    pipeline_view = widgets.VBox([pipeline_heading,run_summary,chart,run_history,widgets.HBox([previous_runs,next_runs]),run_insights,operation_heading,operations],layout=layout(width='100%',min_width='0'))
    tabs=widgets.Tab(children=[overview_view,pipeline_view,table_view],layout=layout(width='100%'))
    tabs.set_title(0,'Overview');tabs.set_title(1,'Pipeline');tabs.set_title(2,'Table details')
    def clear_details():
        state.update(run=None,asset=None,evidence=None)
        run_insights.children=[]
        run_summary.value=chart.value=operation_heading.value=inspector_heading.value=''
        operations.children=history.children=[]
        for output in (guardrails,classification,profile_report,sample_report):
            output.value=''
        table_hint.value=_wrap('<p>Select a table from a pipeline Run.</p>')
        inspector.layout.display='none';sample_button.disabled=True
    def action(function):
        def invoke(_=None):
            refresh_button.disabled=latest.disabled=True
            status.value='<p role="status" aria-live="polite">Loading metadata…</p>'
            try:
                value=function()
                status.value=''
                return value
            except Exception:
                status.value='<p role="alert">Metadata unavailable. Check access and scope, then refresh.</p>'
                raise
            finally:
                refresh_button.disabled=latest.disabled=False
        return invoke
    def event(function):
        def invoke(_=None):
            try:
                return action(function)()
            except Exception:
                return None
        return invoke
    def native_row(cells, *, heading=False, daily_row=False):
        row=widgets.Box(cells,layout=layout(width='100%',min_width='690px' if daily_row else '800px'))
        row.add_class('fo-ops-native-row')
        if daily_row:row.add_class('fo-ops-day-row')
        if heading:row.add_class('fo-ops-native-heading')
        return row
    def table(rows):
        box=widgets.VBox(rows,layout=layout(width='100%',min_width='0',overflow='auto'))
        box.add_class('fo-data-table')
        return box
    def render_workspaces():
        data=state['snapshot'];groups=[]
        if not data:return
        for group in data['workspaces']:
            wid=group['workspace_id']
            rows=[r for r in data['pipelines']['rows'] if r['workspace_id']==wid]
            if not rows:continue
            fail=widgets.Button(description=f'× {group["failing"]} fail',tooltip='Sort failures first; click again to restore committed order')
            restore=widgets.Button(description='Latest committed ↓',tooltip='Run-metadata commit time; not business publication')
            def sort_group(wid=wid):
                state['workspace_sort'][wid]=not state['workspace_sort'].get(wid,False)
                load_overview(False,focus_workspace=wid)
            fail.on_click(event(sort_group))
            def restore_group(wid=wid):
                state['workspace_sort'][wid]=False
                load_overview(False,focus_workspace=wid)
            restore.on_click(event(restore_group))
            body=[]
            lines=[native_row([html('<b>Pipeline</b>'),html('<b>Result</b>'),restore,html('<b>Elapsed</b>'),html('<b>Bytes in</b>'),html('<b>Bytes out</b>')],heading=True)]
            for row in rows:
                button=widgets.Button(description=_pipeline_name(row),tooltip='Open pipeline',layout=layout(width='100%'))
                button.on_click(event(lambda row=row:open_pipeline(row,row['run_id'])))
                counts='—' if row.get('tables_read') is None else f'{row["tables_read"]+(row.get("files_read") or 0)} reads · {row["tables_written"]+(row.get("files_written") or 0)} writes'
                name=widgets.VBox([button,html('<small>'+_text(counts)+'</small>')],layout=layout(min_width='0'))
                measures=row.get('bytes') or {}
                lines.append(native_row([name,html(_wrap(_status(row['outcome']))),html(_text(_time(row.get('_committed_at'),state['timezone_name']))),html(_duration(row.get('duration_seconds'))),html(_bytes(measures.get('read'))),html(_bytes(measures.get('write')))]))
            reasons=group.get('failure_reasons',[])
            body=widgets.VBox([*([html(_wrap(_table('Primary failure reason',('Recorded reason','Unique pipelines'),[(r['primary_reason'],r['count']) for r in reasons])))] if reasons else []),table(lines)])
            expanded=state['workspace_open'].get(wid,True)
            body.layout.display='' if expanded else 'none'
            toggle=widgets.ToggleButton(description=_workspace_name(group),value=expanded,tooltip='Expand / collapse workspace',layout=layout(width='auto'))
            def expand(change,wid=wid,body=body):
                state['workspace_open'][wid]=change['new'];body.layout.display='' if change['new'] else 'none'
            toggle.observe(expand,names='value')
            counts=html(_wrap(f'<span>{group["pipelines"]} unique pipelines · ✓ {group["passing"]} pass</span>'))
            counts.layout.width='auto';counts.layout.flex='1 1 auto';fail.layout.width='100px'
            heading=widgets.HBox([toggle,counts,fail],layout=layout(flex_flow='row wrap',align_items='center',width='100%'))
            panel=widgets.VBox([heading,body],layout=layout(width='100%',min_width='0',border='1px solid #DDE3F3',padding='12px'))
            groups.append(panel)
        workspaces.children=[html(_wrap(f'<h3>Pipelines · {_text(data["selected_day"])}</h3>')),*groups] if groups else [html(_wrap('<p>No pipeline Runs on the selected day.</p>'))]
    def render_overview_data(data,search=None):
        state['snapshot']=data;state['page']=data['page'];report.value=_render_overview(data)
        if search is not None:
            state['updating']=True
            try:quick['selector'].refresh_rows(search['rows'],selected='')
            finally:state['updating']=False
        if search is not None:search_note.value=_wrap('<p>Quick jump: type a name/table and choose Find. Up to 100 matching pipelines / 1000 entries; one latest matching Run per pipeline. Selectors: up to 1000 retained pipeline names.'+(' More matching metadata exists.' if search['truncated'] else '')+'</p>')
        header=native_row([html('<b>'+_text(x)+'</b>') for x in ('Day',*_SIZE_BANDS,'Total')],heading=True,daily_row=True)
        lines=[header]
        for day in data['days']:
            button=widgets.Button(description=day['day'].isoformat(),tooltip='Select this day',layout=layout(width='100%'))
            def select_day(day=day['day']):
                state['selected_day']=day;state['page']=0
                load_overview(False);_browser_support(scope,scroll=True)
            if day['day']==data['selected_day']:button.add_class('fo-selected-day')
            button.on_click(event(select_day))
            lines.append(native_row([button,*[html(f'<span>{n}</span>') for n in (*day['counts'],day['total'])]],daily_row=True))
        daily.children=[table(lines)]
        render_workspaces();previous.disabled=state['page']==0;next_button.disabled=not data['pipelines']['truncated']
        dates_label.value=_wrap(f'<p>{start.value} through {end.value} · {_text(state["timezone_name"])}</p>')
        tabs.selected_index=0;_browser_support(scope)
        return data
    def load_overview(reset=True,focus_workspace=None):
        state['generation']+=1;generation=state['generation']
        state['snapshot']=None;state['pipeline']=None;state['pipeline_row']=None
        clear_details();report.value='';daily.children=workspaces.children=[]
        state['updating']=True
        try:
            if reset:
                routed['_dashboard_read_plans']={}
                state['page']=0
                state['timezone_name']=get_audit_timezone(config)
                selected_workspace=workspace.value if state['names'] else workspace_id
                names=_load_names(routed,selected_workspace);state['names']=names
                if selected_workspace and not any(r['workspace_id']==selected_workspace for r in names):raise ValueError('Selected workspace has no retained Run names.')
                workspace.refresh_rows(list({r['workspace_id']:r for r in names}.values()),selected=selected_workspace or '')
                pipeline.refresh_rows([r for r in names if not workspace.value or r['workspace_id']==workspace.value],selected=pipeline.value)
                if period.value:
                    end.value=datetime.now(ZoneInfo(state['timezone_name'])).date();start.value=end.value-timedelta(days=period.value-1)
                if start.value is None or end.value is None or not 0<=(end.value-start.value).days<366:
                    raise ValueError('Select 1 to 366 calendar days.')
                zone=ZoneInfo(state['timezone_name']);wid,pid=workspace.value or '',''
                if pipeline.value:wid,pid=json.loads(pipeline.value)
                state['filters']={'start':datetime.combine(start.value,time.min,zone),'end':datetime.combine(end.value+timedelta(days=1),time.min,zone),'workspace_id':wid,'pipeline_id':pid,'timezone_name':state['timezone_name']}
                state['selected_day']=end.value
            data=_load_overview(routed,state['filters'],row_limit,state['page'],state['selected_day'],workspace_sort=dict(state['workspace_sort']),focus_workspace=focus_workspace)
            search=data.get('search')
            if search is None:search=_load_search(routed,state['filters'])
            if generation!=state['generation']:return None
            return render_overview_data(data,search)
        finally:
            state['updating']=False
    def show_run(run_id):
        state['generation']+=1;generation=state['generation']
        clear_details()
        selected=state['pipeline_row']
        run=_load_run(routed,run_id,selected['workspace_id'])
        if run['pipeline_id']!=selected['pipeline_id']:raise ValueError('Run does not belong to selected pipeline.')
        if generation!=state['generation']:return
        state['run']=run
        state['selected_day']=datetime.fromtimestamp(run['started_at'],ZoneInfo(state['timezone_name'])).date()
        pair=_operation_bytes(run['operations'])
        run_summary.value=_wrap('<div class="fo-ops-summary">'+_status(_outcome(run))+''.join(f'<span>{_text(k)}<strong>{_text(v)}</strong></span>' for k,v in (('Mode',run['execution_mode']),('Elapsed',_duration(_elapsed(run))),('Bytes in',_bytes(pair[0])),('Bytes out',_bytes(pair[1]))))+'</div>')
        points=sorted(state['pipeline']['history'],key=lambda r:(r['started_at'],r['run_id']))
        chart.value=_wrap(_chart('Run duration',[(r['started_at'],[r['duration_seconds']/60 if r['duration_seconds'] is not None else None]) for r in points],unit='Minutes',series_labels=('Elapsed',),timezone_name=state['timezone_name'],colors=('#2563EB',))+'<p>Up to 500 matching Runs. Ordered by Run start time.</p>')
        render_history()
        evidence=_load_run_evidence(routed,run)
        if generation!=state['generation']:return
        state['evidence']=evidence
        summary=_run_aggregates(run,evidence)
        affected=[]
        for index in summary['affected']:
            button=widgets.Button(description=_asset_label(run['operations'][index]),tooltip='Open affected table details')
            button.on_click(event(lambda index=index:open_operation(index)))
            affected.append(button)
        run_insights.children=[html(_render_run_aggregates(run,summary)),*([html('<b>Affected tables</b>'),widgets.HBox(affected,layout=layout(flex_flow='row wrap'))] if affected else [])]
        ops=run['operations'];counts=_operation_counts(ops)
        newest=state['pipeline']['runs']['rows']
        label='Latest Pipeline' if state['run_page']==0 and newest and newest[0]['run_id']==run_id else 'Pipeline run'
        operation_heading.value=_wrap(f'<h3>{label} · {counts["tables_read"]+counts["files_read"]} reads – {counts["tables_written"]+counts["files_written"]} writes</h3><p>{_time(run["started_at"],state["timezone_name"])}</p>')
        lines=[native_row([html('<b>'+label+'</b>') for label in ('Table','Result','Elapsed / pipeline time','Rows','Columns','Bytes')],heading=True)]
        for index,op in enumerate(ops):
            source=op['pipeline_role']=='source';metrics=op.get('metrics') or {}
            button=widgets.Button(description=_asset_label(op),tooltip='Open Table details tab',layout=layout(width='100%'))
            button.on_click(event(lambda index=index:open_operation(index)))
            name=widgets.VBox([button,html(_text(('Read' if source else 'Write')+' · '+str(op.get('read_mode') or op.get('write_mode') or '—')))],layout=layout(min_width='0'))
            rows=op.get('rows_read') if source else metrics.get('input_rows')
            if rows is None and source:rows=metrics.get('rows_read')
            outcome='Passing' if op.get('status')=='succeeded' else 'Failing'
            lines.append(native_row([name,html(_wrap(_status(outcome))),html(_wrap(_timing_popover(op,run))),
                html(_text(f'{rows:,}' if rows is not None else None)),html(_text(metrics.get('columns' if source else 'input_columns'))),html(_bytes(metrics.get('read_bytes' if source else 'write_bytes')))]))
        operations.children=[table(lines)]
        pipeline_heading.value=_wrap(f'<h3>{_text(_pipeline_name(selected))}</h3><p>{_text(_workspace_name(selected))} · {_time(run["started_at"],state["timezone_name"])}</p>')
        if run.get('failures'):
            operations.children=(*operations.children,html(_wrap(_table('Recorded failures',('Code','Exception'),[(f['code'],f.get('exception_type')) for f in run['failures']]))))
        tabs.selected_index=1;_browser_support(scope,scroll=True)
    def render_history():
        rows=state['pipeline']['runs']['rows'];lines=[native_row([html('<b>'+t+'</b>') for t in ('Run started','Result','Run metadata committed','Elapsed','Mode','Selected')],heading=True)]
        for row in rows:
            button=widgets.Button(description=_time(row['started_at'],state['timezone_name']),layout=layout(width='100%'))
            button.on_click(event(lambda rid=row['run_id']:show_run(rid)))
            lines.append(native_row([button,html(_wrap(_status(row['outcome']))),html(_text(_time(row.get('_committed_at'),state['timezone_name']))),html(_duration(row.get('duration_seconds'))),html(_text(row['execution_mode'])),html('✓' if state['run'] and state['run']['run_id']==row['run_id'] else '')]))
        history.children=[table(lines)] if rows else [html(_wrap('<p>No Runs in this timeframe. Use Latest to restore the recent window.</p>'))]
        previous_runs.disabled=state['run_page']==0;next_runs.disabled=not state['pipeline']['runs']['truncated']
    def open_pipeline(row, run_id=None, operation_key=None):
        state["generation"]+=1;generation=state["generation"]
        state['pipeline_row']=row;state['run_page']=0
        clear_details()
        loaded=_load_pipeline(routed,state['filters'],row['workspace_id'],row['pipeline_id'],row_limit)
        if generation!=state['generation']:return
        state['pipeline']=loaded
        rows=loaded['runs']['rows']
        pipeline_heading.value=_wrap(f'<h3>{_text(_pipeline_name(row))}</h3><p>{_text(_workspace_name(row))}</p>')
        if run_id or rows:
            show_run(run_id or rows[0]['run_id'])
            if operation_key:
                matches=[i for i,op in enumerate(state['run']['operations']) if op['operation_key']==operation_key]
                if len(matches)!=1:raise ValueError('Operation unavailable or ambiguous.')
                open_operation(matches[0]);_browser_support(scope,scroll=True)
        else:
            render_history();tabs.selected_index=1;_browser_support(scope,scroll=True)
    def open_operation(index):
        state['generation']+=1;generation=state['generation']
        state['asset']=None;inspector.layout.display='none';sample_button.disabled=True
        inspector_heading.value='';table_hint.value=_wrap('<p>Select a table from a pipeline Run.</p>')
        sample_report.value=guardrails.value=classification.value=profile_report.value=''
        run=state['run'];op=run['operations'][index]
        loaded=state['evidence'][index] if state['evidence'] is not None else _load_details(routed,run,op)
        if generation!=state['generation']:return
        state['asset']=loaded
        warnings=''.join('<p role="status">'+_text(name)+' unavailable.</p>' for name in loaded['unavailable'])
        metrics=op.get('metrics') or {}
        row_note='' if op['pipeline_role']=='source' else f' · Write input rows: {_text(metrics.get("input_rows"))} · Committed changes: {_text(op.get("rows_written") if op.get("rows_written") is not None else metrics.get("rows_committed"))}'
        selected=state['pipeline_row']
        inspector_heading.value=_wrap(f'<h3>{_text(_asset_label(op))}</h3><p>{_text(_pipeline_name(selected))} · {_text(_workspace_name(selected))} · {_time(run["started_at"],state["timezone_name"])} · {"Read" if op["pipeline_role"]=="source" else "Write"}</p><p>Bytes: {_text(str(metrics["byte_measurement_scope"]).replace("_", " ") if metrics.get("byte_measurement_scope") else None)}{row_note}</p>'+warnings)
        guardrails.value=_render_guardrails(loaded);classification.value=_render_classification(loaded)
        profile_report.value=_render_profile(loaded,run,state['timezone_name'])
        records=loaded['profile']['rows']
        sample_button.disabled=not bool(records)
        if records:
            profile=records[0];origin='Selected Run' if profile['run_id']==run['run_id'] else 'Different Run — latest available snapshot'
            sample_report.value=_wrap(f'<p><strong>{origin}</strong> · {_time(profile["_committed_at"],state["timezone_name"])}. Load the validated saved sample explicitly.</p>')
        else:sample_report.value=_wrap('<p>No saved profile/sample available for this asset.</p>')
        inspector.selected_index=0;table_hint.value='';inspector.layout.display=''
        tabs.selected_index=2;_browser_support(scope,scroll=True)
    def show_sample():
        data=state['asset'];run=state['run'];generation=state['generation']
        sample_report.value='';sample_button.disabled=True
        try:
            asset=data['asset'];profile=data['profile']['rows'][0]
            result=load_profile_sample(config=config,active_workspace_id=asset['asset_workspace_id'],spark_session=get_spark_session(context=routed),table_id=asset['table_id'],profile_snapshot_id=profile['profile_snapshot_id'],run_id=profile['run_id'],require_latest=False)
            if generation!=state['generation']:return
            if result['capture_status']!='captured':sample_report.value=_wrap('<p>No validated sample available for this snapshot.</p>')
            else:
                cols=[c['name'] for c in result['columns']]
                origin='Selected Run' if profile['run_id']==run['run_id'] else 'Different Run'
                sample_report.value=_wrap(_table('Saved sample',cols,[[r.get(c) for c in cols] for r in result['rows']],note=f'{origin} · Captured {_time(result.get("captured_at"),state["timezone_name"])} · Snapshot {profile["profile_snapshot_id"]}; Run {profile["run_id"]}. Saved values, not live data.'))
        finally:
            sample_button.disabled=state['asset'] is None or not bool(state['asset']['profile']['rows'])
    def go_back():
        if tabs.selected_index==2:
            tabs.selected_index=1 if state['pipeline_row'] else 0
            _browser_support(scope,scroll=True)
            return
        snapshot=state['snapshot']
        if snapshot and snapshot['selected_day']!=state['selected_day']:
            state['generation']+=1;generation=state['generation'];state['page']=0
            data=_load_overview(routed,state['filters'],row_limit,0,state['selected_day'],workspace_sort=dict(state['workspace_sort']))
            if generation!=state['generation']:return
            render_overview_data(data)
        tabs.selected_index=0
    def latest_view():
        state['updating']=True
        try:
            period.value=days if days in (1,7,30,90) else 0
            end.value=datetime.now(ZoneInfo(get_audit_timezone(config))).date();start.value=end.value-timedelta(days=days-1)
        finally:state['updating']=False
        apply_scope()
        _browser_support(scope,scroll=True)
    def apply_scope():
        row=state['pipeline_row'] if tabs.selected_index in (1,2) else None
        if load_overview() is None:return
        filters=state['filters']
        if filters['pipeline_id']:
            row=next((r for r in state['names'] if (r['workspace_id'],r['pipeline_id'])==(filters['workspace_id'],filters['pipeline_id'])),None)
        elif row and filters['workspace_id'] and row['workspace_id']!=filters['workspace_id']:
            row=None
        if row:open_pipeline(row)
    def quick_changed(_):
        if state['updating'] or not quick['selector'].value:return
        selected=json.loads(quick['selector'].value)
        row=next((r for r in state['names'] if (r['workspace_id'],r['pipeline_id'])==(selected['workspace_id'],selected['pipeline_id'])),selected)
        event(lambda:open_pipeline(row,selected['run_id'],selected['operation_key']))()
    def find_matches():
        query=quick['search'].value
        loaded=_load_search(routed,state['filters'],query=query)
        state['updating']=True
        try:
            quick['selector'].refresh_rows(loaded['rows'],selected='')
            quick['search'].value=query
        finally:state['updating']=False
        search_note.value=_wrap(f'<p>{len(loaded["rows"])} matching entries. Scope and name/table search apply before result limits.'+(' More matching pipelines exist; narrow the search.' if loaded['truncated'] else '')+'</p>')
    def workspace_changed(_):
        if not state['updating']:
            pipeline.refresh_rows([r for r in state['names'] if not workspace.value or r['workspace_id']==workspace.value],selected=pipeline.value)
    def dates_changed(_):
        if not state['updating']:period.value=0
    def preset(_):
        custom_dates.layout.display='none' if period.value else 'grid'
        if period.value and not state['updating']:event(apply_scope)()
    def move_page(delta):
        state['page']=max(0,state['page']+delta);load_overview(False)
    def move_runs(delta):
        state['run_page']=max(0,state['run_page']+delta);clear_details()
        row=state['pipeline_row'];state['pipeline']=_load_pipeline(routed,state['filters'],row['workspace_id'],row['pipeline_id'],row_limit,state['run_page'])
        rows=state['pipeline']['runs']['rows']
        if rows:show_run(rows[0]['run_id'])
        else:render_history()
    back.layout.display='none'
    def tab_changed(change):
        back.layout.display='' if change['new'] in (1,2) else 'none'
        back.description='Back to pipeline' if change['new']==2 and state['pipeline_row'] else 'Workspace overview'
    tabs.observe(tab_changed,names='selected_index')
    workspace.observe(workspace_changed,names='value');quick['selector'].observe(quick_changed,names='value')
    start.observe(dates_changed,names='value');end.observe(dates_changed,names='value');period.observe(preset,names='value')
    latest.on_click(event(latest_view));refresh_button.on_click(event(apply_scope));back.on_click(event(go_back));sample_button.on_click(event(show_sample))
    find.on_click(event(find_matches))
    previous.on_click(event(lambda:move_page(-1)));next_button.on_click(event(lambda:move_page(1)))
    previous_runs.on_click(event(lambda:move_runs(-1)));next_runs.on_click(event(lambda:move_runs(1)))
    filters=widgets.GridBox([field('Timeframe',period),field('Workspace',workspace_selector['search']),field('Pipeline',pipeline_selector['search'])]);filters.add_class('fo-ops-filters')
    custom_dates=widgets.GridBox([field('From',start),field('Through',end)],layout=layout(display='none' if period.value else 'grid'));custom_dates.add_class('fo-ops-filters')
    page=shared.form_page(widgets,title='Operational overview',description='Workspace → pipeline → table details.',children=[html(_STYLE),filters,custom_dates,widgets.HBox([latest,refresh_button,back],layout=layout(flex_flow='row wrap')),dates_label,status,tabs])
    page.add_class(scope)
    ip.display(page)
    action(load_overview)()
    return {'widget':page,'controls':{'period':period,'start':start,'end':end,'workspace':workspace_selector,'pipeline':pipeline_selector,'quick':quick,'find':find,'latest':latest,'refresh':refresh_button,'tabs':tabs,'inspector':inspector,'sample':sample_button,'back':back},'state':state,'refresh':action(apply_scope)}
