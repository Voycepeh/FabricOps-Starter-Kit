"""Profile CSV data and run Data Sensitivity Assessment in the docs calculator."""

import csv
import io
import json
import re
from datetime import date
from types import SimpleNamespace

from fabricops_kit import GovernanceConfig, assess_data_sensitivity
from fabricops_kit.config.shared import _unique_policy_json_keys, sensitivity_policy_guide
from fabricops_kit.data_contract.assess_data_sensitivity import assessment_value_signals
from fabricops_kit.data_contract.shared import assessment_profile_evidence


DEFAULT = GovernanceConfig()
PROFILE_FIELDS = {
    "column_name", "data_type", "row_count", "non_null_count", "null_count", "distinct_count",
    "min_value", "max_value", "profile_snapshot_id", "profile_scope",
}


HEADER_CATEGORIES = {
    "personal_email": "personal_contact", "personal_phone": "personal_contact",
    "work_email": "business_contact", "business_email": "business_contact", "office_phone": "business_contact",
    "staff_number": "institutional_identifier", "staff_id": "institutional_identifier",
    "student_number": "institutional_identifier", "student_id": "institutional_identifier",
    "employee_number": "institutional_identifier", "employee_id": "institutional_identifier",
    "salary": "payroll", "base_salary": "payroll", "monthly_salary": "payroll",
    "annual_salary": "payroll", "employee_salary": "payroll",
    "exam_mark": "academic_record", "exam_grade": "academic_record", "exam_score": "academic_record",
    "student_assessment_score": "academic_record",
    "medical_diagnosis": "health_record", "admission_decision": "admissions_record",
    "employee_bank_account": "employee_bank_account", "vendor_bank_account": "vendor_bank_account",
    "internal_budget": "internal_budget", "operating_budget": "internal_budget",
    "credit_card_number": "payment_card", "nric": "personal_identifier", "nric_number": "personal_identifier",
    "passport_number": "personal_identifier",
}
HEADER_TOKEN_ALIASES = {
    "acct": "account", "admissions": "admission", "emp": "employee",
    "grades": "grade", "marks": "mark", "no": "number", "num": "number",
    "sal": "salary", "scores": "score", "supplier": "vendor", "tel": "phone",
}
HEADER_PHRASES = [(frozenset(phrase.split("_")), category) for phrase, category in HEADER_CATEGORIES.items()
                  if "_" in phrase]
HEADER_METADATA = {"count", "flag", "format", "hash", "label", "mask", "template"}
PAYROLL_SUMMARIES = {"aggregate", "average", "band", "budget", "forecast", "median", "range", "total"}
VALUE_DETECTORS = ("email", "phone", "payment_card", "nric_fin")
INTEGER = re.compile(r"[+-]?(?:0|[1-9][0-9]*)")
DECIMAL = re.compile(r"[+-]?(?:0|[1-9][0-9]*)\.[0-9]+")
ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _header_hint(name):
    # Use whole words and common abbreviations. Ambiguous or metadata headers stay open.
    separated = re.sub(r"([A-Z])([A-Z][a-z])", r"\1 \2", name)
    separated = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", separated)
    words = [HEADER_TOKEN_ALIASES.get(word, word) for word in re.findall(r"[a-z0-9]+", separated.lower())]
    tokens = set(words)
    if tokens & HEADER_METADATA:
        return None
    matches = {}
    for phrase, category in HEADER_PHRASES:
        if phrase <= tokens:
            matches[category] = max(matches.get(category, 0), len(phrase))
    if category := HEADER_CATEGORIES.get("_".join(words)):
        matches[category] = len(tokens)
    if "personal_identifier" in matches:
        # An explicit identifier scheme is more specific than an employee or student prefix.
        matches.pop("institutional_identifier", None)
    strongest = max(matches.values(), default=0)
    candidates = {category for category, specificity in matches.items() if specificity == strongest}
    if len(candidates) != 1:
        return None
    category = candidates.pop()
    if category == "payroll" and tokens & PAYROLL_SUMMARIES:
        return None
    return category


def _value_type(value):
    if value.lower() in {"true", "false"}:
        return "boolean"
    if INTEGER.fullmatch(value):
        return "long"
    if DECIMAL.fullmatch(value):
        return "decimal"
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
    records = _csv_records(text)
    names = [name.strip() for name in next(records, [])]
    if not names or "" in names or len(names) != len(set(names)):
        raise ValueError("The CSV needs a header with non-empty, unique column names.")
    if len(names) > 500:
        raise ValueError("Use a CSV with at most 500 columns.")

    values = [set() for _ in names]
    counts = [0] * len(names)
    types = [set() for _ in names]
    witnesses = [{} for _ in names]
    pending = [dict.fromkeys(VALUE_DETECTORS) for _ in names]
    row_count = 0
    for row_count, record in enumerate(records, 1):
        if len(record) != len(names):
            raise ValueError(f"Data row {row_count} has {len(record)} fields. Expected {len(names)}.")
        if example_rows is not None and len(example_rows) < 10:
            example_rows.append(record)
        for index, raw in enumerate(record):
            if not (value := raw.strip()):
                continue
            counts[index] += 1
            if value in values[index]:
                continue
            values[index].add(value)
            if "string" not in types[index]:
                types[index].add(_value_type(value))
            if pending[index]:
                for signal in assessment_value_signals(value, pending[index]):
                    witnesses[index][signal] = value
                    del pending[index][signal]
    if not row_count:
        raise ValueError("Add at least one data row to the CSV.")

    profile, frequency, definitions = [], [], {}
    for index, name in enumerate(names):
        observed = types[index]
        kind = next(iter(observed), "unknown") if len(observed) <= 1 else (
            "decimal" if observed == {"long", "decimal"} else "string"
        )
        profile.append({
            "column_name": name, "data_type": kind, "row_count": row_count,
            "non_null_count": counts[index], "null_count": row_count - counts[index],
            "distinct_count": len(values[index]),
        })
        # One witness per detected pattern fits within the engine's frequency evidence limit.
        for value in dict.fromkeys(witnesses[index].values()):
            frequency.append({"column_name": name, "value": value})
        readable = re.sub(r"[_-]+", " ", name)
        definitions[name] = {"description": f"Values for {readable}.", "headerHint": _header_hint(name)}

    return {"profile": profile, "frequency_profile": frequency,
            "profile_scope": "full_table"}, definitions


def _dictionary(text, is_csv, names, categories):
    if is_csv:
        records = _csv_records(text)
        headings = [heading.strip().lower() for heading in next(records, [])]
        required = {"column_name", "description"}
        if len(headings) != len(set(headings)) or not required <= set(headings) or set(headings) - (required | {"category"}):
            raise ValueError("Dictionary CSV needs column_name and description headers. Category is optional.")
        entries = {}
        for row in records:
            if len(row) != len(headings):
                raise ValueError("Every dictionary row must match its headers.")
            entry = dict(zip(headings, row))
            name = entry.pop("column_name").strip()
            if name in entries:
                raise ValueError("The dictionary contains duplicate column names.")
            if not entry.get("category"):
                entry.pop("category", None)
            entries[name] = entry
    else:
        entries = json.loads(text.removeprefix("\ufeff"), object_pairs_hook=_unique_policy_json_keys)
        if not isinstance(entries, dict):
            raise ValueError("Dictionary JSON must map column names to descriptions or objects.")

    result = {}
    allowed = set(names)
    for name, entry in entries.items():
        if name not in allowed:
            raise ValueError(f"Dictionary column {name!r} does not match a dataset column.")
        if isinstance(entry, str):
            entry = {"description": entry}
        if (not isinstance(entry, dict) or set(entry) - {"description", "category"}
                or not isinstance(entry.get("description"), str)
                or ("category" in entry and (not isinstance(entry["category"], str) or entry["category"] not in categories))):
            raise ValueError("Dictionary entries need a description and may use a configured business category.")
        result[name] = entry
    if not result:
        raise ValueError("The dictionary has no column descriptions.")
    return result


def _local_profile(payload):
    columns, scope, _, single, _ = assessment_profile_evidence(payload, None)
    if not columns:
        raise ValueError("Provide a profile with at least one column.")
    if len(columns) > 500:
        raise ValueError("Use a profile with at most 500 columns.")
    # Retain the engine-selected values and scope after validating the uploaded snapshot.
    # The docs calculator cannot resolve physical asset identity or approve treatment.
    rows = [{key: value for key, value in column.items() if key in PROFILE_FIELDS}
            for column in columns.values()]
    extra_values = {
        name: column["observed_values"][sum(column.get(key) is not None for key in ("min_value", "max_value")):]
        for name, column in columns.items()
    }
    if not isinstance(scope["kind"], str):
        raise ValueError("PROFILE_SCOPE must be a string.")
    if single:
        return {"kind": "column", "profile": rows[0], "profile_scope": scope["kind"],
                "values": [{"value": value} for value in next(iter(extra_values.values()))]}
    return {"profile": rows, "profile_scope": scope["kind"], "frequency_profile": [
        {"column_name": name, "value": value} for name, values in extra_values.items() for value in values
    ]}


def _policy(config):
    return {"classification_levels": config.classification_levels,
            "sensitivity_assessment": {**config.sensitivity_assessment, "include_default_categories": False}}


def default_policy_payload():
    """Build the calculator's initial policy and guide from the FabricOps defaults."""
    return {"defaultPolicy": _policy(DEFAULT), "policyGuide": sensitivity_policy_guide(DEFAULT)}


def _assess(profile, definitions, config, target=None, *, sensitive_linkage=None):
    return assess_data_sensitivity(
        profile, column_definitions=definitions, target_classification=target, use_ai=False,
        sensitive_linkage=sensitive_linkage,
        context={"config": SimpleNamespace(governance_config=config), "scope_workspace_id": "docs"},
    )


def handle_message(request_json):
    """Return only the browser's JSON-serializable result."""
    request = json.loads(request_json)
    action = request["action"]
    if action == "dictionary":
        return json.dumps({"definitions": _dictionary(
            request["text"], request["csv"], request["columns"], request["categories"],
        )})
    if action in {"load", "dataset", "sample"}:
        definitions = {}
        example_rows = [] if action == "sample" else None
        if action in {"dataset", "sample"}:
            payload, definitions = _dataset_profile(request["text"], example_rows=example_rows)
            if example_rows is not None:
                scope = request.get("profileScope", "full_table")
                if scope not in {"full_table", "bounded_selection"}:
                    raise ValueError("CSV assessment scope must be a full table or a bounded selection.")
                if request.get("columnOnly"):
                    if len(payload["profile"]) != 1:
                        raise ValueError("A column assessment requires exactly one column.")
                    payload = {**payload, "kind": "column", "profile": payload["profile"][0]}
                payload["profile_scope"] = scope
        else:
            payload = json.loads(request["text"])
            if isinstance(payload, list):
                payload = {"profile": payload}
        profile = _local_profile(payload)
        rows = profile["profile"]
        return json.dumps({
            "profile": json.dumps(profile),
            "columns": [
                {key: row[key] for key in ("column_name", "data_type", "row_count", "null_count", "distinct_count")
                 if key in row} for row in (rows if isinstance(rows, list) else [rows])
            ],
            "definitions": definitions,
            "exampleRows": example_rows,
            "columnOnly": "kind" in profile,
            **default_policy_payload(),
        })

    settings = json.loads(request["policy"], object_pairs_hook=_unique_policy_json_keys)
    allowed = {"classification_levels", "sensitivity_assessment", "sensitivity_rules"}
    if not isinstance(settings, dict) or settings.keys() - allowed:
        raise ValueError("Enter a JSON object containing the GovernanceConfig policy settings.")
    config = GovernanceConfig(**settings)
    if action == "policy":
        return json.dumps({"policy": _policy(config), "guide": sensitivity_policy_guide(config)})
    if action == "rule_prompt":
        return json.dumps({"prompt": config.sensitivity_rule_prompt(request["requirement"])})
    if action == "stage_rule":
        candidate = config.with_sensitivity_rule(request["draft"], requirement=request["requirement"])
        return json.dumps({"policy": _policy(candidate)})
    profile = json.loads(request["profile"])
    definitions = request["definitions"]
    return json.dumps(_assess(
        profile, definitions, config, request.get("target"), sensitive_linkage=request.get("sensitiveLinkage"),
    ))
