"""Profile CSV data and run Data Sensitivity Assessment in the docs calculator."""

import csv
import io
import json
import re
import statistics
from datetime import date
from types import SimpleNamespace

from fabricops_kit import GovernanceConfig
from fabricops_kit.config.shared import sensitivity_policy_guide, sensitivity_rule_description
from fabricops_kit.data_contract.shared import assess_sensitivity_profile
from fabricops_kit.pipeline.shared import (
    annotate_profile_sensitivity, build_profile_presentation_rows, resolve_profiled_columns, sensitivity_presentation,
)


DEFAULT = GovernanceConfig()


INTEGER = re.compile(r"[+-]?(?:0|[1-9][0-9]*)")
DECIMAL = re.compile(r"[+-]?(?:0|[1-9][0-9]*)\.[0-9]+")
ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _value_type(value):
    if value.lower() in {"true", "false"}:
        return "boolean"
    if INTEGER.fullmatch(value):
        return "bigint"
    if DECIMAL.fullmatch(value):
        return "double"
    if ISO_DATE.fullmatch(value):
        try:
            date.fromisoformat(value)
            return "date"
        except ValueError:
            pass
    return "string"


def _csv_records(text):
    reader = csv.reader(io.StringIO(text.removeprefix("\ufeff")), strict=True)
    for record in reader:
        if record:
            yield record


def _dataset_profile(text, *, example_rows=None):
    """Compute standard CSV aggregates; sensitivity receives min/max, not a value scan."""
    records = _csv_records(text)
    names = next(records, [])
    if not names or any(not name.strip() for name in names) or len(names) != len(set(names)):
        raise ValueError("The CSV needs a header with non-empty, unique column names.")
    if len(names) > 500:
        raise ValueError("Use a CSV with at most 500 columns.")
    values = [[] for _ in names]
    row_count = 0
    for row_count, record in enumerate(records, 1):
        if len(record) != len(names):
            raise ValueError(f"Data row {row_count} has {len(record)} fields. Expected {len(names)}.")
        if example_rows is not None and len(example_rows) < 10:
            example_rows.append(record)
        for index, value in enumerate(record):
            if value != "":
                values[index].append(value)
    if not row_count:
        raise ValueError("Add at least one data row to the CSV.")
    profile = []
    for name, raw_values in zip(names, values, strict=True):
        types = {_value_type(value) for value in raw_values}
        kind = next(iter(types), "string") if len(types) <= 1 else (
            "double" if types <= {"bigint", "double"} else "string")
        convert = (int if kind == "bigint" else float if kind == "double" else
                   (lambda value: value.lower() == "true") if kind == "boolean" else str)
        typed = [convert(value) for value in raw_values]
        numeric = kind in {"bigint", "double"}
        ordered = sorted(typed)
        percentiles = []
        for fraction in (0.25, 0.5, 0.75):
            index = (len(ordered) - 1) * fraction
            lower = int(index)
            percentiles.append(ordered[lower] + (ordered[min(lower + 1, len(ordered) - 1)] - ordered[lower])
                               * (index - lower) if numeric and ordered else None)
        nulls = row_count - len(typed)
        distinct = len(set(typed))
        profile.append({
            "column_name": name, "data_type": kind, "row_count": row_count,
            "non_null_count": len(typed), "null_count": nulls,
            "null_percent": round(nulls / row_count * 100, 3),
            "distinct_count": distinct, "distinct_percent": round(distinct / row_count * 100, 3),
            "mean_value": statistics.mean(typed) if numeric and typed else None,
            "stddev_value": statistics.stdev(typed) if numeric and len(typed) > 1 else None,
            "min_value": str(ordered[0]) if ordered and kind != "boolean" else None,
            "percentile_25_value": percentiles[0], "median_value": percentiles[1],
            "percentile_75_value": percentiles[2],
            "max_value": str(ordered[-1]) if ordered and kind != "boolean" else None,
        })
    eligible = resolve_profiled_columns(SimpleNamespace(dtypes=[(row["column_name"], row["data_type"]) for row in profile]))
    profile = [row for row in profile if row["column_name"] in eligible]
    if not profile:
        raise ValueError("No eligible non-technical columns found for metadata profiling.")
    return {"profile": profile, "profile_scope": "full_table"}, {}


def default_policy_payload():
    """Build the display labels and guide from the FabricOps defaults."""
    return {
        "categoryCodes": list(DEFAULT.sensitivity_assessment["categories"]),
        "classificationLevels": list(DEFAULT.classification_levels),
        "policyGuide": sensitivity_policy_guide(DEFAULT),
        "defaultRules": {level: {
            "rules": [rule for rule in DEFAULT.sensitivity_assessment["rules"]
                      if rule["suggested_classification"] == level],
            "categories": [name for name, rule in DEFAULT.sensitivity_assessment["categories"].items()
                           if rule["classification"] == level],
            "combinations": [rule for rule in DEFAULT.sensitivity_assessment["combinations"]
                             if rule["classification"] == level],
            "handlingFloors": [name for key, name in (
                ("unresolved_handling", "Missing or ambiguous evidence"),
                ("suspected_handling", "Possible sensitive findings"),
            ) if DEFAULT.sensitivity_assessment[key] == level],
        } for level in DEFAULT.classification_levels},
        "smallGroupMinimum": DEFAULT.sensitivity_assessment["small_group_minimum"],
        "ruleDescriptions": {rule["rule_id"]: sensitivity_rule_description(
            rule, DEFAULT.sensitivity_assessment["small_group_minimum"])
            for rule in DEFAULT.sensitivity_assessment["rules"]},
    }


def handle_message(request_json):
    """Return only the browser's JSON-serializable result."""
    request = json.loads(request_json)
    action = request["action"]
    if action in {"dataset", "sample"}:
        example_rows = []  # Preview the first 10 rows for uploads and demos alike.
        profile, definitions = _dataset_profile(request["text"], example_rows=example_rows)
        rows = profile["profile"]
        column_only = action == "sample" and bool(request.get("columnOnly"))
        if action == "sample":
            scope = request.get("profileScope", "full_table")
            if scope not in {"full_table", "bounded_selection"}:
                raise ValueError("CSV assessment scope must be a full table or a bounded selection.")
            profile["profile_scope"] = scope
        if column_only:
            if len(rows) != 1:
                raise ValueError("A column assessment requires exactly one column.")
            profile = {"kind": "column", "profile": rows[0], "profile_scope": profile["profile_scope"],
                       "values": []}
        return json.dumps({
            "profile": profile,
            "columns": [
                {key: row[key] for key in ("column_name", "data_type", "row_count", "null_count", "distinct_count")}
                for row in rows
            ],
            "definitions": definitions,
            "exampleRows": example_rows,
            "columnOnly": column_only,
            "defaultPolicy": default_policy_payload(),
        })

    if action != "assess":
        raise ValueError("Unsupported calculator action.")
    result = assess_sensitivity_profile(
        request["profile"], column_definitions=request["definitions"],
        target_classification=request.get("target"), use_ai=False, sensitive_linkage=request.get("sensitiveLinkage"),
        context={"config": SimpleNamespace(governance_config=DEFAULT), "scope_workspace_id": "docs"},
    )
    rows = request["profile"]["profile"]
    rows = [rows] if isinstance(rows, dict) else rows
    presentation = build_profile_presentation_rows(rows, title="Statistical profile · Complete CSV input · Browser calculation (not persisted)")
    annotate_profile_sensitivity([presentation], result)
    result["profile_presentation"] = presentation
    result["sensitivity_presentation_html"] = sensitivity_presentation(result)
    return json.dumps(result)
