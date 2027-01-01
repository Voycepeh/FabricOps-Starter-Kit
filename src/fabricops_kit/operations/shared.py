"""Run metrics for the standalone FabricOps Engineering Dashboard."""

import math
import re
from collections import defaultdict
from datetime import datetime

from fabricops_kit.activated_pipeline.shared import validate_activation_contract_payload
from fabricops_kit.config.metadata_schemas import parse_metadata_json


def dashboard_operation_counts(operations):
    """Count distinct participating assets by role and kind."""

    def count(role, kind):
        return len(
            {
                dashboard_asset_identity(op)
                for op in operations
                if op.get("pipeline_role") == role and op.get("asset_type") == kind
            }
        )

    return {
        "tables_read": count("source", "TABLE"),
        "tables_written": count("target", "TABLE"),
        "files_read": count("source", "FILE"),
        "files_written": count("target", "FILE"),
    }


def dashboard_asset_identity(asset):
    """Identify a physical asset across repeated operations."""
    return str(asset.get("asset_workspace_id") or "").lower(), asset.get("table_id"), asset.get("asset_type")


def dashboard_operation_bytes(ops):
    """Sum only fully measured roles with recorded provenance."""
    values = []
    for role, key in (("source", "read_bytes"), ("target", "write_bytes")):
        current = [o.get("metrics") or {} for o in ops if o["pipeline_role"] == role]
        known = bool(current) and all(
            type(m.get(key)) is int
            and m[key] >= 0
            and m.get("byte_measurement_source")
            and m.get("byte_measurement_scope")
            for m in current
        )
        value = sum(m[key] for m in current) if known else None
        values.append(value if value is None or value < 2**63 else None)
    return tuple(values)


def dashboard_outcome(run):
    """Treat incomplete Runs as failing even with a success status."""
    return (
        "Passing"
        if run.get("status") in {"succeeded", "ungoverned_completed"}
        and run.get("boundary_completed")
        and run.get("completed_at") is not None
        and run["completed_at"] >= run["started_at"]
        else "Failing"
    )


def dashboard_label(value):
    """Keep short display labels, withholding paths, addresses and control characters."""
    if isinstance(value, str) and re.fullmatch(r"[^/\\@\x00-\x1f\x7f]{1,256}", value):
        return value.strip() or None
    return None


def _token(value):
    return value if isinstance(value, str) and re.fullmatch(r"[\w .:+-]{1,80}", value) else None


def _phase_group(phase, phases):
    seen = set()
    while phase and phase["id"] not in seen:
        seen.add(phase["id"])
        name = phase["name"].lower()
        if phase["parent_id"] is None or phase["status"] in {
            "disabled",
            "skipped",
            "not_due",
            "not_run",
            "omitted",
            "not_applicable",
        }:
            break
        if any(
            key in name
            for key in ("metadata", "history", "schedule", "preparation", "reporting", "admission", "rendering")
        ):
            break
        if name in {"read", "write", "table write", "file write", "file read", "table read"}:
            return "Main activity"
        if any(
            key in name
            for key in ("guardrail", "data quality", "schema", "freshness", "sensitive data", "source drift")
        ):
            return "Guardrails"
        if "sampl" in name:
            return "Sampling"
        if "profil" in name:
            return "Profiling"
        phase = phases.get(phase["parent_id"])
    return "Supporting work"


def _timing(op):
    timing = op.get("timing")
    if not timing:
        try:
            start, end = (datetime.fromisoformat(str(op.get(key))) for key in ("started_at", "completed_at"))
            return {"seconds": (end - start).total_seconds() if end >= start else None}
        except (TypeError, ValueError):
            return {"seconds": None}
    total = timing["duration_seconds"]
    summary = {"seconds": total, "coverage": timing["coverage"]}
    phases = {p["id"]: p for p in timing["phases"]}
    if phases:
        groups = defaultdict(float)
        for phase in phases.values():
            if phase["exclusive_seconds"]:
                groups[_phase_group(phase, phases)] += phase["exclusive_seconds"]
        gap = round(total - sum(groups.values()), 6)
        if gap > 0:
            groups["Unallocated"] = gap
        summary.update(parts=dict(groups), overlap=max(0, -gap))
    return summary


def _operation(op):
    m = op.get("metrics") or {}
    source = op["pipeline_role"] == "source"
    dest = op["destination"]
    if op["asset_type"] == "FILE":
        name = (dest.get("relative_path") or dest.get("table_name") or "").rsplit("/", 1)[-1]
    else:
        name = ".".join(filter(None, (dest.get("schema"), dest.get("table_name"))))
    counters = (
        ("rows_read", "columns")
        if source
        else (
            "input_rows",
            "input_columns",
            "rows_committed",
            "rows_inserted",
            "rows_updated",
            "versions_inserted",
            "versions_expired",
        )
    )
    return {
        "role": op["pipeline_role"],
        "kind": op["asset_type"],
        "table_id": dashboard_label(op["table_id"]),
        "asset_workspace_id": op["asset_workspace_id"],
        "name": dashboard_label(name),
        "mode": _token(op.get("read_mode" if source else "write_mode")),
        "status": _token(op["status"]),
        "publication_status": _token(op.get("publication_status")),
        "stages": [{key: _token(s.get(key)) for key in ("stage", "status", "evaluation_status")} for s in op["stages"]],
        "timing": _timing(op),
        **{key: m[key] for key in counters if m.get(key) is not None},
        "bytes": dashboard_operation_bytes([op])[0 if source else 1],
        **{k: _token(m.get(k)) for k in ("measurement_source", "byte_measurement_source", "byte_measurement_scope")},
        "rules": [],
        "classification": [],
        "profile": [],
    }


def _revision(rule):
    return rule["guardrail_rule_id"], rule["guardrail_version"]


def _contract(op, row, detail):
    if not row or not row.get("contract_payload_json"):
        return {}
    try:
        payload = validate_activation_contract_payload(row, op)
    except (ValueError, TypeError, KeyError):
        return {}
    table = payload.get("table") or {}
    identity = payload.get("contract") or {}
    if any(table.get(k, op[k]) != op[k] for k in ("table_id", "asset_workspace_id", "asset_type")):
        return {}
    columns = {c["column_id"]: dashboard_label(c["column_name"]) for c in table.get("columns", [])}
    enrichment = payload.get("enrichment") or {}
    entries = [*enrichment.get("table", []), *enrichment.get("columns", [])]
    rules = payload.get("guardrails", [])
    if any(
        item.get(k, op[k]) != op[k]
        for item in [identity, *entries, *rules]
        for k in ("contract_id", "contract_version")
    ):
        return {}
    if len({_revision(r) for r in rules}) != len(rules):
        return {}
    labels = {"": {"name": "Dataset"}, **{k: {"name": v} for k, v in columns.items()}}
    for entry in entries:
        key = entry.get("column_id") or ""
        field = entry["enrichment_type"].lower()
        if key in labels and field in {"classification", "description"}:
            labels[key][field] = dashboard_label(entry.get("value"))
    detail.update(
        contract_version=op["contract_version"],
        contract_id=dashboard_label(op["contract_id"]),
        classification=list(labels.values()),
    )
    index = {}
    for rule in rules:
        params = rule.get("rule_parameters") or {}
        item = {
            "rule": _token(rule.get("rule_type") or rule.get("guardrail_type")),
            "type": _token(rule.get("guardrail_type")),
            "column": columns.get(rule.get("column_id")),
            "version": rule["guardrail_version"],
            "active": rule.get("is_active", True),
        }
        if isinstance(params.get("required_columns"), list):
            item["required_columns"] = len(params["required_columns"])
        detail["rules"].append(item)
        index[_revision(rule)] = item
    return index


def _outcome(row, payload):
    outcome = {"status": _token(row["status"]), "action": _token(row["action"]), "can_continue": row["can_continue"]}
    for key in (
        "failed_count",
        "failed_percent",
        "applicable_count",
        "total_count",
        "observed_value",
        "threshold_value",
        "expected",
        "observed",
    ):
        value = payload.get(key)
        if type(value) in (float, int) and math.isfinite(value):
            outcome[key] = value
    for key in ("observed_metric", "threshold_parameter", "evidence_outcome"):
        if _token(payload.get(key)):
            outcome[key] = payload[key]
    if payload.get("threshold_operator") in ("<", "<=", "=", "==", ">=", ">"):
        outcome["operator"] = payload["threshold_operator"]
    for key in ("missing_columns", "unexpected_columns", "datatype_mismatches"):
        if isinstance(payload.get(key), list):
            outcome[key] = len(payload[key])
    expected = payload.get("expected")
    if (
        isinstance(expected, dict)
        and expected.get("maximum_age_unit") in ("hours", "days", "minutes")
        and type(expected.get("maximum_age")) in (int, float)
    ):
        outcome["maximum_age"] = f"{expected['maximum_age']} {expected['maximum_age_unit']}"
    return outcome


def _guardrails(run, ops, rules, results):
    """Resolve role before revision matching, even if only one role has a Contract."""
    workspace = run["workspace_id"]
    latest = {}
    local = True
    by_asset = defaultdict(list)
    for i, op in enumerate(ops):
        by_asset[dashboard_asset_identity(op)].append(i)
    for row in results:
        if (
            not workspace
            or row["_workspace_id"] != workspace
            or row["execution_workspace_id"] not in (None, workspace)
            or row["execution_type"] != run["execution_mode"]
            or run["_workspace_id"] != workspace
        ):
            local = False
            continue
        payload = parse_metadata_json(row["result_payload_json"], field="result_payload_json")
        if not isinstance(payload, dict):
            local = False
            continue
        revision = _revision(row)
        matches = by_asset[dashboard_asset_identity(row)]
        if row["guardrail_type"] == "source_drift" and revision == (
            "pipeline_source_drift_v2:" + str(row["rule_type"]),
            2,
        ):
            if row["table_id"] or row["asset_workspace_id"]:
                if not any(ops[i]["pipeline_role"] == "source" for i in matches):
                    local = False
                    continue
            elif not row["execution_workspace_id"]:
                local = False
                continue
            # Only the consolidated decision counts. Per-source observations are diagnostics.
            if row["rule_type"] != "pipeline_observation":
                continue
            index = None
        else:
            if "operation_key" in payload:
                matches = [i for i in matches if ops[i]["operation_key"] == payload["operation_key"]]
            if len(matches) != 1:
                local = False
                continue
            index = matches[0]
            if (
                any(row[k] != ops[index].get(k) for k in ("contract_id", "contract_version"))
                or revision not in rules[index]
            ):
                continue
        key = (index, revision)
        order = (row["_committed_at"] is not None, row["_committed_at"], row["guardrail_result_id"])
        if key not in latest or order > latest[key][0]:
            latest[key] = (order, _outcome(row, payload))
    drift = None
    for (index, revision), (_, outcome) in latest.items():
        if index is None:
            drift = outcome
        else:
            rules[index][revision].update(outcome)
    blocking = sum(value["can_continue"] is False for _, value in latest.values())
    return local, {"guardrail_results": len(latest), "blocking_results": blocking, "source_drift": drift}


def _profile_key(event):
    """Use the physical binding for older Table events without a top-level asset workspace."""
    physical = event.get("physical") or {}
    return (
        str(event.get("asset_workspace_id") or physical.get("asset_workspace_id") or "").lower(),
        event.get("table_id"),
        event.get("asset_type") or "TABLE",
        {"read": "source", "write": "target"}.get(event.get("trigger")),
    )


def _profiles(run, ops, details, events, records, zone):
    index = defaultdict(list)
    for i, op in enumerate(ops):
        index[(*dashboard_asset_identity(op), op["pipeline_role"])].append(i)
    snapshots = {}
    local = True
    for event in events:
        key = _profile_key(event)
        if (
            len(index[key]) != 1
            or event.get("pipeline_run_id") not in (None, run["run_id"])
            or event.get("workspace_id") not in (None, run["workspace_id"])
            or (event.get("physical") or {}).get("asset_workspace_id", key[0]) != key[0]
        ):
            local = False
            continue
        if event["activity"] != "standard":
            continue
        i = index[key][0]
        sample = event.get("data_sample") or {}
        details[i].update(sample_status=_token(sample.get("capture_status")), scope=_token(event.get("profile_scope")))
        if event["status"] == "passed" and event.get("results_persisted") and event.get("profile_snapshot_id"):
            snapshots[(*key, event["profile_snapshot_id"])] = i
    columns = defaultdict(dict)
    # Discard conflicting duplicates instead of letting Spark partition order choose.
    for row in records:
        key = (*dashboard_asset_identity(row), row["pipeline_role"], row["profile_snapshot_id"])
        if (
            key not in snapshots
            or row["_workspace_id"] != run["workspace_id"]
            or run["_workspace_id"] != run["workspace_id"]
        ):
            local = False
            continue
        stamp = row["_committed_at"]
        if stamp is None or run["_committed_at"] is None or stamp > run["_committed_at"]:
            continue
        column = {
            k: row[k] for k in ("row_count", "null_count", "null_percent", "distinct_count", "profiling_max_rows")
        }
        column.update(
            name=dashboard_label(row["column_name"]),
            data_type=dashboard_label(row["data_type"]),
            scope=_token(row["profile_scope"]),
            at=datetime.fromtimestamp(stamp, zone).isoformat(),
        )
        bucket = columns[snapshots[key]]
        identity = row["column_id"] or row["column_name"]
        if identity:
            bucket[identity] = column if bucket.get(identity, column) == column else None
    for i, values in columns.items():
        details[i]["profile"] = [values[k] for k in sorted(values) if values[k]]
    return local


def dashboard_evidence(run, ops, events, contracts, results, profiles, zone):
    """Build a portable projection. No raw journals, payloads or samples leave this boundary."""
    details = [_operation(op) for op in ops]
    rules = []
    for op, detail in zip(ops, details, strict=True):
        key = (*dashboard_asset_identity(op), op.get("contract_id"), op.get("contract_version"))
        rules.append(_contract(op, contracts.get(key), detail))
    local, counts = _guardrails(run, ops, rules, results)
    verified = _profiles(run, ops, details, events, profiles, zone)
    return local and verified, {"operations": details, **counts}
