"""Build a private Governance Dashboard from persisted Metadata only."""

import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from importlib.resources import files
from uuid import uuid4

from fabricops_kit.activated_pipeline.shared import (
    agreement_definition,
    manifest_digest,
    read_activations,
    validate_activation_contract_payload,
    validate_agreement,
)
from fabricops_kit.config.metadata_schemas import (
    decode_metadata_row,
    metadata_table_physical_schema,
    migrate_asset_references,
)
from fabricops_kit.config.shared import resolve_fabric_context
from fabricops_kit.data_contract.shared import (
    current_catalogue_observations,
    resolve_dataset_steward,
    stewardship_asset_key,
    stewardship_registry,
    steward_table_name,
    steward_team_roster,
)
from fabricops_kit.io.read_lakehouse_table import read_lakehouse_table
from fabricops_kit.io.shared import get_spark_session, lakehouse_file_filesystem, resolve_configured_file_path
from fabricops_kit.operations.shared import dashboard_label, dashboard_outcome, dashboard_sample

_KEY = ("asset_workspace_id", "table_id", "asset_type")
_RUN = "METADATA_PIPELINE_RUN"


def _stamp(value):
    """Normalize Spark local datetimes and journal timestamps to UTC."""
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def _index(rows, key):
    result = {}
    for row in rows:
        identity = key(row)
        if identity in result:
            raise ValueError("Ambiguous Governance metadata identity.")
        result[identity] = row
    return result


def _observations(rows, snapshot, timestamp):
    """Keep one complete observation per asset. Never combine snapshots tied in time."""
    groups = defaultdict(list)
    for row in rows:
        if all(row.get(k) for k in _KEY) and row.get(snapshot) and row.get(timestamp):
            groups[stewardship_asset_key(row)].append(row)
    result = {}
    for key, group in groups.items():
        latest = max(r[timestamp] for r in group)
        ids = {r[snapshot] for r in group if r[timestamp] == latest}
        if len(ids) == 1:
            result[key] = [r for r in group if r[snapshot] in ids]
    return result


def _run_evidence(rows):
    evidence = defaultdict(dict)
    for run in rows:
        decoded = migrate_asset_references(decode_metadata_row(_RUN, run))
        for op in decoded["operations"]:
            if op["pipeline_role"] != "target" or op["status"] == "not_started":
                continue
            item = evidence[stewardship_asset_key(op)]
            started = _stamp(run["started_at"])
            if (started, run["run_id"]) > (item.get("attempt", ""), item.get("run", "")):
                item.update(
                    attempt=started,
                    run=run["run_id"],
                    outcome=run["status"],
                    boundary=dashboard_outcome(run),
                    write=op["status"],
                    publication=op.get("publication_status"),
                )
            if op.get("publication_status") == "published":
                ended = _stamp(op["completed_at"].replace(tzinfo=UTC)) if op.get("completed_at") else None
                if ended and ended > item.get("published", ""):
                    item.update(published=ended, publishedRun=run["run_id"])
                if not ended:
                    item["undated"] = True
        for event in decoded["profiling"]:
            assessment = event.get("sensitivity_assessment")
            if not assessment or assessment["status"] not in {"assessed", "reused"}:
                continue
            physical = event.get("physical") or {}
            workspace = event.get("asset_workspace_id") or physical.get("asset_workspace_id")
            if (
                not workspace
                or physical.get("asset_workspace_id", workspace) != workspace
                or not event.get("asset_type")
                or not event.get("table_id")
                or event.get("pipeline_run_id") not in (None, run["run_id"])
            ):
                continue
            item = evidence[stewardship_asset_key({**event, "asset_workspace_id": workspace})]
            assessed = _stamp(assessment["assessed_at"])
            if assessed > item.get("assessed", ""):
                result = json.loads(assessment["result_json"])
                item.update(
                    assessed=assessed,
                    suggestion=dashboard_label(result.get("ai_dataset_classification")),
                    suggestedColumns=[
                        [dashboard_label(c.get("column_name")), dashboard_label(c["ai_suggested_classification"])]
                        for c in result["columns"]
                        if c.get("ai_suggested_classification")
                    ],
                )
    return evidence


def _agreement(activation, agreements):
    identity = activation.get("agreement_id"), activation.get("agreement_version")
    if not identity[0]:
        return {}
    row = agreements.get(identity)
    unavailable = {"agreementIssue": "Association expired, outside its validity period or unverified"}
    if not row or manifest_digest(agreement_definition(row)) != activation.get("agreement_sha256"):
        return unavailable
    try:
        validate_agreement(row)
        decision = json.loads(row.get("ownership_json") or "{}")
        if "asset" in decision and stewardship_asset_key(decision["asset"]) != stewardship_asset_key(activation):
            return unavailable
        usage = json.loads(row["approved_usage_json"])
        if not isinstance(usage, list) or not all(isinstance(u, str) for u in usage):
            return unavailable
    except (ValueError, TypeError, KeyError):
        return unavailable
    return {
        "agreement": row["agreement_name"],
        "agreementVersion": identity[1],
        "usage": usage,
        "purpose": row["business_purpose"],
        "expires": str(row["expiry_date"]),
        "validFrom": str(row["start_date"]),
    }


def _governance(asset, activation, contracts, agreements):
    if not activation:
        return {}
    version = activation["contract_id"], activation["contract_version"]
    row = contracts.get(version)
    key = stewardship_asset_key(asset)
    try:
        if not row or stewardship_asset_key(row) != key:
            raise ValueError
        payload = validate_activation_contract_payload(row, activation)
        table = payload["table"]
        if any(table.get(k, asset[k]) != asset[k] for k in _KEY):
            raise ValueError
        enrichment = payload.get("enrichment") or {}
        names = {c["column_id"]: c["column_name"] for c in table.get("columns", [])}
        entries = [*enrichment.get("table", []), *enrichment.get("columns", [])]
        rules = [r for r in payload.get("guardrails", []) if r.get("is_active", True)]
        for record in [payload.get("contract") or {}, *entries, *rules]:
            if any(record.get(k, activation[k]) != activation[k] for k in ("contract_id", "contract_version")):
                raise ValueError
        labels = _index(
            [e for e in entries if e["enrichment_type"].lower() in {"classification", "description"}],
            lambda e: (e.get("column_id") or "", e["enrichment_type"].lower()),
        )

        def field(column, name):
            return labels.get((column, name), {}).get("value") or None

        return {
            "contract": version[0],
            "version": version[1],
            "activated": _stamp(activation["activated_at"]),
            "classification": field("", "classification"),
            "description": field("", "description"),
            "approvedColumns": [
                [name, field(cid, "classification"), field(cid, "description")] for cid, name in names.items()
            ],
            "requirements": [
                [names.get(r.get("column_id"), "Dataset"), r.get("guardrail_type"), r.get("rule_type"), r.get("action")]
                for r in rules
            ],
            **_agreement(activation, agreements),
        }
    except (ValueError, KeyError, TypeError):
        return {"contractIssue": "Active Contract could not be verified"}


def _profile(rows, asset, permitted):
    if not rows:
        return {}
    row = rows[0]
    result = {
        "profileAt": _stamp(max(r["_committed_at"] for r in rows)),
        "scope": row["profile_scope"],
        "mode": row["profiling_mode"],
        "limit": row["profiling_max_rows"],
    }
    # An explicit release applies to just one snapshot. Never infer release from an Agreement.
    schema = {(c[0], c[1]) for c in asset["columns"]}
    approved = {c[0] for c in asset.get("approvedColumns", []) if c[1] == "Public"}
    if (
        row["profile_snapshot_id"] in permitted
        and asset.get("classification") == "Public"
        and schema
        and not any(r[1] == "sensitive_data" for r in asset["requirements"])
        and all(c[1] == "Public" for c in asset["approvedColumns"])
        and {c[0] for c in schema} == approved
        and schema == {(r["column_name"], r["data_type"]) for r in rows}
        and len(rows) == len(schema)
        and len({r["row_count"] for r in rows}) == 1
    ):
        result.update(
            rows=row["row_count"], statistics=[[r["column_name"], r["null_count"], r["distinct_count"]] for r in rows]
        )
    return result


def _assemble(data, registry, permitted, runtime=None):
    groups = []
    for row in data["STEWARD"]:
        if row["is_active"] is True:
            roster = steward_team_roster(row, require_lead=True)
            groups.append(
                dict(
                    id=row["steward_id"],
                    code=row["group_code"],
                    domain=row["description"],
                    lead=roster["lead"]["name"],
                    members=[m["name"] for m in roster["members"]],
                )
            )
    teams = _index(groups, lambda g: g["id"])
    active = _index(data["CONTRACT_ACTIVATION"], stewardship_asset_key)
    contracts = _index(data["CONTRACT"], lambda r: (r["contract_id"], r["contract_version"]))
    agreements = _index(data["AGREEMENT"], lambda r: (r["agreement_id"], r["agreement_version"]))
    profiles = _observations(data["PROFILED"], "profile_snapshot_id", "_committed_at")
    # A retained snapshot ID can be reused across physical workspaces.
    owners = defaultdict(set)
    for physical, records in profiles.items():
        owners[records[0]["profile_snapshot_id"]].add(physical)
    permitted = {identity for identity in permitted if len(owners[identity]) == 1}
    samples = _observations(data["SAMPLE"], "sample_id", "captured_at")
    access = _observations(data["ACCESS"], "access_snapshot_id", "_committed_at")
    runs = _run_evidence(data["RUN"])
    datasets = []
    for row in current_catalogue_observations(data["CATALOGUE"]):
        key = stewardship_asset_key(row)
        owner = resolve_dataset_steward(row, registry=registry, lineage=data["LINEAGE"])
        team = owner.get("steward_id") if owner["status"] == "resolved" else None
        columns = decode_metadata_row("METADATA_DATA_CATALOGUE", {"columns_json": row["columns_json"]})["columns_json"]
        asset = {
            k: row.get(k)
            for k in (
                *_KEY,
                "asset_workspace_name",
                "item_id",
                "schema_name",
                "table_name",
                "relative_path",
                "file_format",
                "store_type",
                "layer",
            )
        }
        asset.update(
            owner=team if team in teams else None,
            reason=owner.get("reason") or owner.get("source"),
            observed=_stamp(row.get("last_observed_at")),
            columns=[[c["column_name"], c["data_type"]] for c in columns or []],
            **_governance(row, active.get(key), contracts, agreements),
            **runs.get(key, {}),
        )
        asset.update(_profile(profiles.get(key), asset, permitted))
        if key in samples:
            sample = samples[key][0]
            asset.update(capture=sample["capture_status"], captured=_stamp(sample["captured_at"]))
            records = profiles.get(key, [])
            if (
                runtime
                and sample["capture_status"] == "captured"
                and records
                and sample.get("profile_snapshot_id") == records[0]["profile_snapshot_id"]
                and sorted(asset["columns"]) == sorted([r["column_name"], r["data_type"]] for r in records)
            ):
                binding = active[key] if asset.get("contract") else {k: row[k] for k in _KEY}
                asset["sample"] = dashboard_sample(binding, records, sample["sample_id"], runtime)
        asset["access"] = []
        for entry in access.get(key, []):
            asset["access"].append(
                [
                    entry["user_principal"] or entry["principal_object_id"],
                    entry["user_type"],
                    entry["role_name"],
                    entry["access_level"],
                    entry["access_value"],
                    entry["access_state"],
                    entry["permission_source"],
                    entry.get("scope"),
                    entry["access_verification_status"],
                    _stamp(entry["_committed_at"]),
                ]
            )
        datasets.append(asset)
    return dict(groups=groups, datasets=datasets, generated=_stamp(datetime.now(UTC)))


def _snapshot(runtime, spark, permitted):
    config = runtime["config"]

    from pyspark.sql import Window, functions as F

    def read(name, fields=None):
        table = _RUN if name == "RUN" else "METADATA_DATA_" + name
        frame = read_lakehouse_table(
            steward_table_name(config) if name == "STEWARD" else table,
            schema=metadata_table_physical_schema(config, table),
            store="Metadata",
            context=runtime,
        )
        if fields:
            frame = frame.select(*fields)
        if name == "LINEAGE":
            frame = frame.filter((F.col("publication_status") == "published") & F.col("lineage_version").isNotNull())
        if name == "CONTRACT":
            frame = frame.filter(F.col("status") == "frozen")
        if name in {"PROFILED", "SAMPLE", "ACCESS"}:
            # Drop history in Spark, retaining complete snapshots and all ties.
            snapshot, stamp = {
                "PROFILED": ("profile_snapshot_id", "_committed_at"),
                "ACCESS": ("access_snapshot_id", "_committed_at"),
                "SAMPLE": ("sample_id", "captured_at"),
            }[name]
            keys = [F.lower("asset_workspace_id"), "asset_type", "table_id"]
            frame = frame.filter(F.col(snapshot).isNotNull() & F.col(stamp).isNotNull())
            frame = frame.withColumn("_seen", F.max(stamp).over(Window.partitionBy(*keys, snapshot)))
            frame = frame.withColumn("_latest", F.max("_seen").over(Window.partitionBy(*keys)))
            frame = frame.filter(F.col("_seen") == F.col("_latest")).drop("_seen", "_latest")
        if name == "PROFILED":
            for field in ("null_count", "distinct_count", "row_count"):
                frame = frame.withColumn(
                    field,
                    F.when(F.col("profile_snapshot_id").isin(sorted(permitted)), F.col(field))
                    if permitted
                    else F.lit(None),
                )
        if name == "ACCESS":
            frame = frame.withColumn("scope", F.get_json_object("permission_details_json", "$.permission_path")).drop(
                "permission_details_json"
            )
        return (row.asDict(recursive=True) for row in frame.toLocalIterator())

    agreements = list(read("AGREEMENT"))
    registry, _ = stewardship_registry(context=runtime, spark_session=spark, agreement_rows=agreements)
    data = {
        "AGREEMENT": agreements,
        "CONTRACT_ACTIVATION": read_activations(context=runtime, spark_session=spark),
        "STEWARD": read("STEWARD"),
        "CONTRACT": read("CONTRACT"),
        "CATALOGUE": list(read("CATALOGUE")),
        "LINEAGE": list(read("LINEAGE")),
        "ACCESS": read("ACCESS"),
        "SAMPLE": read("SAMPLE", (*_KEY, "sample_id", "captured_at", "capture_status", "profile_snapshot_id")),
        "PROFILED": read(
            "PROFILED",
            (
                *_KEY,
                "profile_snapshot_id",
                "run_id",
                "_committed_at",
                "profile_scope",
                "profiling_mode",
                "profiling_max_rows",
                "column_name",
                "data_type",
                "row_count",
                "null_count",
                "distinct_count",
            ),
        ),
        "RUN": read(
            "RUN",
            (
                "run_schema_version",
                "operations",
                "profiling",
                "failures",
                "run_id",
                "started_at",
                "completed_at",
                "status",
                "boundary_completed",
            ),
        ),
    }
    return _assemble(data, registry, permitted, runtime)


def _render(snapshot):
    template = files(__package__).joinpath("governance.html").read_text(encoding="utf-8")
    payload = json.dumps(snapshot, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    return template.replace("__GOVERNANCE__", payload)


def generate_governance_dashboard(
    relative_path: str = "dashboards/governance",
    *,
    store: str = "Metadata",
    released_profile_ids: tuple[str, ...] = (),
    context: dict | None = None,
) -> str:
    """Publish a private standalone Governance Dashboard to Lakehouse Files.

    Parameters
    ----------
    relative_path : str
        Private directory beneath the configured Lakehouse Files root.
    store : str
        Destination Lakehouse key. The source is always configured Metadata.
    released_profile_ids : tuple[str, ...]
        Exact profile snapshot IDs explicitly cleared for count disclosure to all
        recipients. Only fully Public, schema-matched profiles qualify.
    context : dict or None
        Fabric runtime context. Omit after setup_notebook().

    Returns
    -------
    str
        Path of the new standalone HTML snapshot.

    Notes
    -----
    Each file includes identities, locations and access evidence for the entire
    catalogue. Restrict the destination to authorised Governance reviewers.
    Saved samples are masked before export. Missing classifications trigger AI
    assessment without sample values. Suggestions never authorise disclosure.

    Examples
    --------
    >>> path = generate_governance_dashboard()

    """
    if not isinstance(relative_path, str) or not all(
        re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}", p) for p in relative_path.split("/")
    ):
        raise ValueError("Choose a private relative Files directory.")
    if not isinstance(released_profile_ids, tuple) or not all(
        isinstance(i, str) and i.strip() for i in released_profile_ids
    ):
        raise ValueError("Provide a tuple of explicitly released profile snapshot IDs.")
    config, workspace, runtime = resolve_fabric_context(context=context)
    spark = get_spark_session(context=runtime)
    _, _, root = resolve_configured_file_path(store, relative_path, context=runtime)
    routed = {
        **runtime,
        "config": config,
        "_spark_session": spark,
        "_fabricops_suppress_io_log": True,
        "scope_workspace_id": str(runtime.get("metadata_workspace_id") or workspace),
    }
    html = _render(_snapshot(routed, spark, set(released_profile_ids)))
    fs, folder, path = lakehouse_file_filesystem(None, root, context={"_spark_session": spark})
    if not fs.exists(folder) and not fs.mkdirs(folder):
        raise OSError("Could not create Governance output directory.")
    name = "governance_" + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ_") + uuid4().hex
    temp, final = path(folder, "." + name), path(folder, name + ".html")
    try:
        stream = fs.create(temp, False)
        try:
            stream.write(bytearray(html.encode("utf-8")))
        finally:
            stream.close()
        if not fs.rename(temp, final):
            raise OSError("Could not publish Governance snapshot.")
    finally:
        if fs.exists(temp):
            fs.delete(temp, False)
    return final.toString()
