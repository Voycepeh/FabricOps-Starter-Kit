"""Focused helpers for workspace-aware metadata enrichment."""

from __future__ import annotations

from fabricops_kit.config.metadata_schemas import decode_metadata_row

from functools import partial
import json
import html
from decimal import Decimal, InvalidOperation
from typing import Any

from fabricops_kit.pipeline.shared import dq_tolerance_parameter
from fabricops_kit.config.shared import metadata_timestamp_sort_key
from fabricops_kit.data_contract.shared import (
    AIConfigurationError,
    AIExecutionError,
    AIProviderError,
    ai_failure_diagnostic,
    invoke_fabric_ai,
    parse_ai_json,
    normalize_guardrail_action,
)

CATALOGUE_TABLE = "METADATA_DATA_CATALOGUE"
_PROFILE_CONTEXT_FIELDS = (
    "profile_scope", "profiling_max_rows",
    "row_count", "non_null_count", "null_count", "null_percent",
    "distinct_count", "distinct_percent", "mean_value", "stddev_value",
        "min_value", "percentile_25_value", "median_value",
        "percentile_75_value", "max_value",
)
PII_LABELS = {"direct": "Direct PII", "indirect": "Indirect PII", "none": "Not PII"}
STANDARD_DQ_TYPES = frozenset({"completeness", "value_set", "range", "pattern"})
BUSINESS_RULE_TYPES = frozenset({
    "completeness", "uniqueness", "value_set", "range", "pattern",
    "column_relationship", "conditional_completeness", "conditional_values",
    "custom_expression",
})
BUSINESS_RULE_OPERATORS = frozenset({"=", "!=", ">", ">=", "<", "<="})


def build_ai_enrichment_context(
    catalogue_row: dict[str, Any],
    *,
    metadata_level: str,
    existing_description: str,
    profile_rows: Any = (),
    column_rows: Any = (),
) -> dict[str, Any]:
    """Build compact technical context for an Enrichment suggestion."""
    column_id = str(catalogue_row.get("column_id") or "")
    profiles = [
        {name: row.get(name) for name in _PROFILE_CONTEXT_FIELDS if row.get(name) is not None}
        for row in _rows(profile_rows)
        if not column_id or str(row.get("column_id") or "") == column_id
    ]
    columns = [
        {
            "column_name": str(row.get("column_name") or ""),
            "data_type": str(row.get("data_type") or ""),
        }
        for row in _rows(column_rows)
        if str(row.get("column_name") or "")
    ]
    return {
        "metadata_level": str(metadata_level),
        "table_name": str(catalogue_row.get("table_name") or ""),
        "column_name": str(catalogue_row.get("column_name") or ""),
        "data_type": str(catalogue_row.get("data_type") or ""),
        "existing_description": str(existing_description or ""),
        "table_columns": columns,
        "profile_evidence": profiles[:3],
    }


def suggest_enrichment(
    context: dict[str, Any],
    *,
    description_prompt: str,
    invoke: Any = None,
    ai_config: dict[str, Any] | None = None, spark_session: Any = None,
    runtime_context: dict[str, Any] | None = None,
    usage: list[dict[str, Any]] | None = None, operation: str = "suggest_enrichment",
) -> dict[str, str]:
    """Return one transient AI Description suggestion."""
    if not str(description_prompt).strip():
        raise AIConfigurationError("An AI Enrichment description prompt is required.")
    call = invoke or partial(
        invoke_fabric_ai, ai_config=ai_config, spark_session=spark_session, usage=usage, operation=operation, runtime_context=runtime_context,
    )
    context_json = json.dumps(context, sort_keys=True, default=str)
    guidance = ""
    if str(context.get("metadata_level") or "") == "table":
        guidance = (
            "\n\nWrite a concise business description of what the dataset represents and what it supports. "
            "Use grain and classification as context. Do not list or paraphrase columns. "
            "Do not mention technical or operational metadata. Do not repeat the grain verbatim. "
            "Do not explain the classification itself."
        )
    description = str(
        call(f"{description_prompt.strip()}{guidance}\n\nContext:\n{context_json}")
    ).strip()
    return {"Description": description}


def build_ai_dq_context(state: dict[str, Any]) -> dict[str, Any]:
    """Build governed metadata/profile context without raw rows or internal identifiers."""
    fields = (
        "profile_scope", "profiling_max_rows",
        "row_count", "non_null_count", "null_count", "null_percent",
        "distinct_count", "distinct_percent", "mean_value", "stddev_value",
        "min_value", "percentile_25_value", "median_value",
        "percentile_75_value", "max_value",
    )
    return {
        "table_name": str(state.get("table_name") or ""),
        "schema_name": str(state.get("schema_name") or ""),
        "layer": str(state.get("layer") or ""),
        "table_description": str(state.get("table_description") or ""),
        "table_classification": str(state.get("table_classification") or ""),
        "columns": [
            {
                "column_name": str(row.get("column_name") or ""),
                "data_type": str(row.get("data_type") or ""),
                "description": str(row.get("description") or ""),
                "classification": str(row.get("classification") or ""),
                "profile_evidence": {name: row.get(name) for name in fields if row.get(name) is not None},
                "frequency_evidence": list(row.get("frequency_evidence") or [])[:10],
            }
            for row in state.get("catalogue_profile_rows", [])
        ],
    }


def suggest_grain_key(
    context: dict[str, Any], *, prompt: str, invoke: Any = None,
    ai_config: dict[str, Any] | None = None, spark_session: Any = None,
    runtime_context: dict[str, Any] | None = None,
    usage: list[dict[str, Any]] | None = None, operation: str = "suggest_grain_key",
) -> dict[str, Any]:
    """Return one transient grain wording suggestion grounded by profiled key evidence."""
    if not str(prompt).strip():
        raise AIConfigurationError("An AI Grain prompt is required.")
    allowed_columns = {
        str(row.get("column_name") or "") for row in context.get("columns", [])
        if str(row.get("column_name") or "")
    }
    candidates = [
        candidate for candidate in context.get("profile_key_candidates", [])
        if isinstance(candidate, dict)
    ]
    key_columns: list[str] = []
    for candidate in candidates:
        columns = [str(name) for name in candidate.get("columns", [])]
        if columns and all(name in allowed_columns for name in columns):
            key_columns = columns
            break
    if not key_columns:
        single_candidates = [
            str(row.get("column_name") or "")
            for row in context.get("columns", [])
            if str(row.get("column_name") or "") in allowed_columns
            and float(row.get("distinct_percent") or 0) >= 100.0
            and float(row.get("null_percent") or 0) <= 0.0
        ]
        if single_candidates:
            key_columns = [single_candidates[0]]

    instruction = f"""{prompt.strip()}

The row-key candidate has already been determined deterministically from Engineering profiling evidence.
Do not choose, replace, expand, or reinterpret the key columns.
Your task is only to describe what one row represents in concise business language.
Do not enumerate the table schema, repeat technical metadata, or describe operational FabricOps fields.
Use the supplied key only as structural evidence for the row grain.
Return JSON only with grain and rationale.

Profiled row-key candidate:
{json.dumps(key_columns, default=str)}

Context:
{json.dumps(context, sort_keys=True, default=str)}"""
    call = invoke or partial(
        invoke_fabric_ai, ai_config=ai_config, spark_session=spark_session, usage=usage, operation=operation, runtime_context=runtime_context,
    )
    raw = str(call(instruction)).strip()
    candidate = parse_ai_json(raw, "AI Grain suggestion")
    if not isinstance(candidate, dict):
        raise ValueError("AI Grain suggestion must be a JSON object.")
    return {
        "grain": str(candidate.get("grain") or "").strip(),
        "key_columns": key_columns,
        "rationale": str(candidate.get("rationale") or "").strip(),
    }

def suggest_dq_rules(context: dict[str, Any], *, prompt: str, invoke: Any = None,
                     ai_config: dict[str, Any] | None = None, spark_session: Any = None,
                     runtime_context: dict[str, Any] | None = None, usage: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Return validated, transient suggestions for the four column-level DQ families."""
    if not str(prompt).strip():
        raise AIConfigurationError("An AI Data Quality prompt is required.")
    allowed_columns = {
        str(row.get("column_name") or "") for row in context.get("columns", [])
        if str(row.get("column_name") or "")
    }
    instruction = f"""{prompt.strip()}

Return JSON only: a list of objects with rule_type, columns, parameters, rationale, and selected.
Allowed rule_type values: completeness, value_set, range, pattern.
Suggest only single-column rules. Never suggest relationships, conditional logic, SQL, Python, or executable code.
Completeness requires maximum_missing_percent and treat_blank_as_missing. Zero observed nulls alone is not requiredness evidence.
Uniqueness requires semantic ID/key evidence; current 100% distinctness alone is insufficient.
Value Set requires mode allow or block and a values list, only for stable categorical domains.
Range requires minimum and/or maximum plus both inclusivity booleans; observed extrema are evidence, not contract limits.
Pattern requires a regex only for clearly structured text. Use governed evidence only.

Context:
{json.dumps(context, sort_keys=True, default=str)}"""
    raw = str((invoke or partial(invoke_fabric_ai, ai_config=ai_config, spark_session=spark_session,
                                      runtime_context=runtime_context, usage=usage, operation="suggest_dq_rules"))(instruction)).strip()
    if raw.startswith("```"):
        raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        candidates = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("AI Data Quality suggestion was not valid JSON.") from exc
    if not isinstance(candidates, list):
        raise ValueError("AI Data Quality suggestion must be a JSON list.")
    suggestions = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            raise ValueError("Each AI Data Quality suggestion must be a JSON object.")
        rule_type = str(candidate.get("rule_type") or "")
        if rule_type not in STANDARD_DQ_TYPES:
            raise ValueError(f"AI Data Quality suggestion used unsupported rule_type {rule_type!r}.")
        columns = candidate.get("columns")
        if not isinstance(columns, list) or len(columns) != 1 or columns[0] not in allowed_columns:
            raise ValueError("AI standard Data Quality suggestions require exactly one known column.")
        parameters = _normalize_ai_dq_parameters(
            rule_type, dict(candidate.get("parameters") or {})
        )
        _validate_ai_dq_parameters(rule_type, parameters)
        suggestions.append({
            "rule_type": rule_type, "columns": list(columns), "parameters": parameters,
            "rationale": str(candidate.get("rationale") or "").strip(),
            "selected": bool(candidate.get("selected", True)),
        })
    return suggestions


def _normalize_ai_dq_parameters(
    rule_type: str, parameters: dict[str, Any]
) -> dict[str, Any]:
    """Keep only canonical parameters supported by the selected DQ family."""
    expected = {
        "completeness": {"maximum_missing_percent", "treat_blank_as_missing"},
        "value_set": {"mode", "values"},
        "range": {"minimum", "maximum", "minimum_inclusive", "maximum_inclusive"},
        "pattern": {"pattern"},
    }[rule_type]
    expected.update({"maximum_failure_percent"})
    return {key: value for key, value in parameters.items() if key in expected}


def _ai_dq_tolerance(rule_type, parameters):
    """Retain only an explicit, meaningful percentage from an AI proposal."""
    field = dq_tolerance_parameter(rule_type, str(parameters.get("mode") or ""))
    fields = {"maximum_failure_percent", "maximum_missing_percent", "minimum_unique_percent"}
    if any(name in parameters and name != field for name in fields):
        raise ValueError("DQ percentage is not supported for this rule; prohibited values are strict.")
    if field and field in parameters:
        value = parameters[field]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 100:
            raise ValueError("DQ percentage must be between 0 and 100.")
        return {field: value}
    return {}


def _validate_ai_dq_parameters(rule_type: str, parameters: dict[str, Any]) -> None:
    """Reject malformed or executable AI-authored standard-rule parameters."""
    _ai_dq_tolerance(rule_type, parameters)
    if rule_type == "completeness":
        value = parameters.get("maximum_missing_percent")
        if not isinstance(value, (int, float)) or not 0 <= value <= 100 or not isinstance(parameters.get("treat_blank_as_missing"), bool):
            raise ValueError("AI completeness parameters are invalid.")
    elif rule_type == "value_set":
        if parameters.get("mode") not in {"allow", "block"} or not isinstance(parameters.get("values"), list) or not parameters["values"]:
            raise ValueError("AI value_set parameters are invalid.")
    elif rule_type == "range":
        if parameters.get("minimum") is None and parameters.get("maximum") is None:
            raise ValueError("AI range requires minimum or maximum.")
        if not all(isinstance(parameters.get(name), bool) for name in ("minimum_inclusive", "maximum_inclusive")):
            raise ValueError("AI range inclusivity parameters are required booleans.")
    elif rule_type == "pattern":
        pattern = parameters.get("pattern")
        if not isinstance(pattern, str) or not pattern or "F." in pattern or "SELECT " in pattern.upper():
            raise ValueError("AI pattern parameters are invalid.")


def build_ai_business_rule_context(state: dict[str, Any]) -> dict[str, Any]:
    """Build governed metadata and DQ context for natural-language rule authoring."""
    columns = []
    for row in state.get("columns", []):
        column_name = str(row.get("column_name") or "").strip()
        if not column_name:
            continue
        profile = dict(row.get("profile") or {})
        profile_evidence = {
            name: profile.get(name)
            for name in _PROFILE_CONTEXT_FIELDS
            if profile.get(name) is not None
        }
        examples = [
            value for value in profile.get("example_values", [])
            if value not in (None, "")
        ][:3]
        if examples:
            profile_evidence["example_values"] = examples
        column = {
            "column_name": column_name,
            "data_type": str(row.get("data_type") or ""),
            "description": str(row.get("description") or ""),
            "classification": str(row.get("classification") or ""),
        }
        if profile_evidence:
            column["profile"] = profile_evidence
        columns.append(column)

    existing_dq_rules = []
    for row in state.get("existing_dq_rules", []):
        rule_type = str(row.get("rule_type") or "").strip()
        rule_columns = [
            str(name).strip()
            for name in row.get("columns", [])
            if str(name).strip()
        ]
        if not rule_type or not rule_columns:
            continue
        existing_dq_rules.append({
            "rule_type": rule_type,
            "columns": rule_columns,
            "parameters": dict(row.get("parameters") or {}),
        })

    return {
        "table_name": str(state.get("table_name") or ""),
        "schema_name": str(state.get("schema_name") or ""),
        "layer": str(state.get("layer") or ""),
        "table_description": str(state.get("table_description") or ""),
        "table_classification": str(state.get("table_classification") or ""),
        "columns": columns,
        "existing_dq_rules": existing_dq_rules,
        **({"sample_rows": list(state["sample_rows"])[:8]} if state.get("sample_rows") else {}),
    }


def suggest_sensitivity_rule(governance, *, requirement, replace_existing=False, **ai_request):
    """Draft one rule through Fabric AI and validate it before exposing it for review."""
    prompt = governance.sensitivity_rule_prompt(requirement, replace_existing=replace_existing)
    raw = invoke_fabric_ai(prompt, **ai_request).strip()
    if raw.startswith("```"):
        raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    governance.with_sensitivity_rule(raw, requirement=requirement, replace_existing=replace_existing)
    return json.dumps(json.loads(raw), indent=2, ensure_ascii=False)


def suggest_business_rule(
    context: dict[str, Any],
    *,
    requirement: str,
    relevant_columns: list[str] | tuple[str, ...] = (),
    prompt: str,
    invoke: Any = None,
    ai_config: dict[str, Any] | None = None, spark_session: Any = None,
    runtime_context: dict[str, Any] | None = None,
    usage: list[dict[str, Any]] | None = None, operation: str = "suggest_business_rule",
) -> list[dict[str, Any]]:
    """Resolve natural-language business intent into one or more atomic Guardrails."""
    business_requirement = str(requirement or "").strip()
    if not business_requirement:
        raise ValueError("Describe what must be true before generating DQ Rules.")
    if not str(prompt).strip():
        raise AIConfigurationError("An AI Business Rule prompt is required.")

    allowed_columns = {
        str(row.get("column_name") or "").strip()
        for row in context.get("columns", [])
        if str(row.get("column_name") or "").strip()
    }
    selected_columns = [
        str(name).strip() for name in relevant_columns if str(name).strip()
    ]
    unknown_selected = sorted(set(selected_columns).difference(allowed_columns))
    if unknown_selected:
        raise ValueError(
            "DQ Rule column constraint contains unknown columns: "
            + ", ".join(unknown_selected)
        )

    instruction = f"""{prompt.strip()}

Business requirement:
{business_requirement}

Optional column constraint selected by Governance:
{json.dumps(selected_columns)}

Return JSON only as an array containing one or more atomic rule objects.
Each object must contain requirement, rule_type, columns, parameters, and rationale.
Decompose compound requirements into the smallest independent enforceable rules. One condition that can fail independently should be one rule.
Resolve business-language column references against the governed table and column context. If the optional column constraint is empty, infer the required columns from the full governed context. If it is populated, use only those columns.
Do not invent columns. Do not return a rule that is already represented in existing_dq_rules.
Allowed rule_type values: completeness, uniqueness, value_set, range, pattern, column_relationship, conditional_completeness, conditional_values, custom_expression.
Resolve against every canonical FabricOps DQ pattern before using custom_expression. Use custom_expression if and only if none of the canonical patterns can faithfully represent that atomic requirement without changing its meaning.
Completeness: exactly one column; parameters maximum_missing_percent and treat_blank_as_missing.
Uniqueness: one or more columns; optional maximum_failure_percent, default 0 (all rows in duplicate key groups / total rows). This is a repeatable uniqueness constraint, not the table Grain & Row Key. Do not infer or replace Grain & Row Key from a DQ Rule. Grain is a separate singular table definition authored in the Table workspace.
Value Set: exactly one column; parameters mode (allow or block) and non-empty values. Interpret whitelist as mode=allow and blacklist as mode=block. If Governance explicitly requires both for the same column, return two independent value_set rules.
Range: exactly one column; parameters minimum and/or maximum plus minimum_inclusive and maximum_inclusive booleans.
Pattern: exactly one column; parameter pattern containing the governed regular expression. Translate the stated business-language text format into the regex; regex is an implementation detail, not something Governance is expected to author manually.
Column Relationship: exactly two different columns; parameter operator using =, !=, >, >=, <, or <=.
Conditional Completeness: exactly two columns, condition column then required target column; parameters condition_operator (= or !=), condition_value, and treat_blank_as_missing.
Conditional Values: exactly two columns, condition column then target column; parameters condition_operator (= or !=), condition_value, mode (allow or block), and non-empty values.
Custom Expression: only when no pattern above is sufficient; parameters expression_language="pyspark" and expression.
A custom expression must be one safe PySpark boolean Column expression using only F.col("known_column"), F.lit(...), literals, comparisons, &, |, ~, arithmetic (+, -, *, /, %), and approved null/text methods already supported by FabricOps. Do not return imports, assignments, SQL, UDFs, eval/exec, file/network access, arbitrary Python calls, exponentiation, floor division, or matrix multiplication.
Percent tolerance: preserve it only when the business requirement explicitly states it. Completeness and conditional completeness use maximum_missing_percent; conditional percentages use only matching applicable rows. Uniqueness uses maximum_failure_percent and counts all rows in duplicate key groups. Allowed-value, range, pattern, relationship, and custom row rules may use maximum_failure_percent. Prohibited-value rules (mode=block) are strict and must not carry a percentage. Never invent a tolerance. These DQ percentages do not apply to Required/Schema, Grain, Sensitive Data, Freshness, or Source Drift.
Observed profile and frequency values are evidence, not automatic contractual requirements. Never turn observed values into whitelist or blacklist entries, mappings, patterns, or thresholds unless the business requirement explicitly states them.
Do not force a known pattern when it would weaken, broaden, or otherwise change the atomic requirement.

Context:
{json.dumps(context, sort_keys=True, default=str)}"""
    call = invoke or partial(
        invoke_fabric_ai, ai_config=ai_config, spark_session=spark_session, usage=usage, operation=operation, runtime_context=runtime_context,
    )
    raw = str(call(instruction)).strip()
    candidates = parse_ai_json(raw, "AI DQ Rule proposal")
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("AI DQ Rule proposal must be a non-empty JSON array.")

    resolved: list[dict[str, Any]] = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            raise ValueError("Every AI DQ Rule proposal must be one JSON object.")

        atomic_requirement = str(
            candidate.get("requirement") or business_requirement
        ).strip()
        rule_type = str(candidate.get("rule_type") or "").strip()
        if rule_type not in BUSINESS_RULE_TYPES:
            raise ValueError(
                f"AI DQ Rule proposal used unsupported rule_type {rule_type!r}."
            )

        columns = candidate.get("columns")
        if not isinstance(columns, list) or not columns:
            raise ValueError(
                "AI DQ Rule proposal must reference at least one known column."
            )
        normalized_columns = [str(name).strip() for name in columns]
        if len(set(normalized_columns)) != len(normalized_columns):
            raise ValueError("AI DQ Rule proposal cannot repeat the same column.")
        if any(name not in allowed_columns for name in normalized_columns):
            raise ValueError("AI DQ Rule proposal referenced an unknown column.")
        if selected_columns and any(
            name not in selected_columns for name in normalized_columns
        ):
            raise ValueError(
                "AI DQ Rule proposal used a column outside the selected constraint."
            )

        parameters = dict(candidate.get("parameters") or {})
        tolerance_parameters = _ai_dq_tolerance(rule_type, parameters)
        if rule_type in STANDARD_DQ_TYPES:
            if len(normalized_columns) != 1:
                raise ValueError(f"{rule_type} requires exactly one known column.")
            canonical_parameters = _normalize_ai_dq_parameters(rule_type, parameters)
            _validate_ai_dq_parameters(rule_type, canonical_parameters)
            canonical_parameters.update({
                "columns": normalized_columns,
                "business_requirement": atomic_requirement,
            })
        elif rule_type == "uniqueness":
            if set(parameters) - {"maximum_failure_percent"}:
                raise ValueError(
                    "Uniqueness proposal does not accept rule-specific parameters."
                )
            canonical_parameters = {
                "columns": normalized_columns,
                "business_requirement": atomic_requirement,
            }
        elif rule_type == "column_relationship":
            if len(normalized_columns) != 2:
                raise ValueError(
                    "Column Relationship requires exactly two known columns."
                )
            if normalized_columns[0] == normalized_columns[1]:
                raise ValueError(
                    "Column Relationship requires two different columns."
                )
            operator = str(parameters.get("operator") or "").strip()
            if operator not in BUSINESS_RULE_OPERATORS:
                raise ValueError(
                    "Column Relationship proposal used an unsupported operator."
                )
            canonical_parameters = {
                "columns": normalized_columns,
                "operator": operator,
                "business_requirement": atomic_requirement,
            }
        elif rule_type in {"conditional_completeness", "conditional_values"}:
            if (
                len(normalized_columns) != 2
                or normalized_columns[0] == normalized_columns[1]
            ):
                raise ValueError(
                    f"{rule_type} requires exactly two different known columns."
                )
            condition_operator = str(
                parameters.get("condition_operator") or ""
            ).strip()
            if condition_operator not in {"=", "!="}:
                raise ValueError(
                    f"{rule_type} condition_operator must be '=' or '!='."
                )
            if "condition_value" not in parameters:
                raise ValueError(f"{rule_type} requires condition_value.")
            canonical_parameters = {
                "columns": normalized_columns,
                "condition_operator": condition_operator,
                "condition_value": parameters["condition_value"],
                "business_requirement": atomic_requirement,
            }
            if rule_type == "conditional_completeness":
                if not isinstance(parameters.get("treat_blank_as_missing"), bool):
                    raise ValueError(
                        "conditional_completeness requires boolean "
                        "treat_blank_as_missing."
                    )
                canonical_parameters["treat_blank_as_missing"] = parameters[
                    "treat_blank_as_missing"
                ]
            else:
                if parameters.get("mode") not in {"allow", "block"}:
                    raise ValueError(
                        "conditional_values mode must be 'allow' or 'block'."
                    )
                if (
                    not isinstance(parameters.get("values"), list)
                    or not parameters["values"]
                ):
                    raise ValueError(
                        "conditional_values requires a non-empty values list."
                    )
                canonical_parameters.update({
                    "mode": parameters["mode"],
                    "values": list(parameters["values"]),
                })
        else:
            expression_language = str(
                parameters.get("expression_language") or ""
            ).strip().lower()
            expression = str(parameters.get("expression") or "").strip()
            if expression_language != "pyspark":
                raise ValueError(
                    "Custom Expression proposal must use "
                    "expression_language='pyspark'."
                )
            if not expression:
                raise ValueError(
                    "Custom Expression proposal requires a PySpark boolean expression."
                )
            lowered = expression.lower()
            forbidden = (
                "import ", "exec(", "eval(", "__", "spark.sql", "udf(", "open(",
                "subprocess", "requests.", "urllib", "os.", "sys.",
            )
            if any(token in lowered for token in forbidden):
                raise ValueError(
                    "Custom Expression proposal contains unsupported executable content."
                )
            canonical_parameters = {
                "expression_language": "pyspark",
                "expression": expression,
                "business_requirement": atomic_requirement,
                "columns": normalized_columns,
                "engineering_review_required": True,
            }

        canonical_parameters.update(tolerance_parameters)
        resolved.append({
            "rule_type": rule_type,
            "columns": normalized_columns,
            "parameters": canonical_parameters,
            "business_requirement": atomic_requirement,
            "rationale": str(candidate.get("rationale") or "").strip(),
            "engineering_review_required": rule_type == "custom_expression",
        })

    return resolved

def _rows(value: Any) -> list[dict[str, Any]]:
    """Return row-like values as dictionaries."""
    source = value.collect() if hasattr(value, "collect") else value
    return [row.asDict(recursive=True) if hasattr(row, "asDict") else dict(row) for row in (source or [])]


def catalogue_table_options(catalogue_rows: Any, *, workspace_id: str) -> list[dict[str, str]]:
    """Return current table-level Catalogue options for one workspace_id."""
    latest: dict[str, dict[str, Any]] = {}
    for row in _rows(catalogue_rows):
        if str(row.get("asset_workspace_id") or "") != str(workspace_id):
            continue
        if row.get("asset_type") != "TABLE":
            continue
        table_id = str(row.get("table_id") or "").strip()
        if not table_id:
            continue
        order = (metadata_timestamp_sort_key(row.get("last_profiled_at")), str(row.get("_activity_id") or ""))
        current = latest.get(table_id)
        if current is None or order > current["_sort_key"]:
            latest[table_id] = {**row, "_sort_key": order}
    options: list[dict[str, str]] = []
    for table_id, row in latest.items():
        if row.get("is_active") is False:
            continue
        schema_name = str(row.get("schema_name") or "").strip()
        layer = str(row.get("layer") or "").strip()
        table_name = str(row.get("table_name") or table_id)
        context = " / ".join(value for value in (layer, schema_name) if value)
        label = f"{table_name} — {context}" if context else table_name
        options.append({"table_id": table_id, "label": label, "table_name": table_name, "layer": layer, "schema_name": schema_name})
    return sorted(options, key=lambda row: (row["label"].casefold(), row["table_id"]))


def latest_enrichment_values(rows: Any, *, workspace_id: str) -> dict[tuple[str, str, int, str, str], dict[str, Any]]:
    """Return latest enrichment by level, contract version, column, and type."""
    latest: dict[tuple[str, str, int, str, str], dict[str, Any]] = {}
    for row in _rows(rows):
        if str(row.get("workspace_id") or "") != str(workspace_id):
            continue
        level = str(row.get("enrichment_level") or "").lower()
        contract_id = str(row.get("contract_id") or "")
        contract_version = int(row.get("contract_version") or 0)
        column_id = str(row.get("column_id") or "")
        enrichment_type = str(row.get("enrichment_type") or "")
        if not level or not contract_id or contract_version < 1 or not enrichment_type:
            continue
        key = (level, contract_id, contract_version, column_id, enrichment_type)
        order = (
            metadata_timestamp_sort_key(row.get("_committed_at")),
            str(row.get("_activity_id") or ""),
            str(row.get("enrichment_id") or ""),
        )
        current = latest.get(key)
        if current is None or order > current["_sort_key"]:
            latest[key] = {**row, "_sort_key": order}
    for row in latest.values():
        row.pop("_sort_key", None)
    return latest


def _enrichment_values(
    current_values: dict[tuple[str, str, int, str, str], dict[str, Any]],
    *,
    level: str,
    contract_id: str,
    contract_version: int,
    column_id: str = "",
) -> dict[str, str]:
    """Return enrichment values for one Catalogue identity."""
    result: dict[str, str] = {}
    for (stored_level, stored_contract_id, stored_version, stored_column_id, enrichment_type), row in current_values.items():
        if (stored_level, stored_contract_id, stored_version, stored_column_id) != (level, contract_id, contract_version, column_id):
            continue
        result[enrichment_type] = str(row.get("value") or "")
    return result


def catalogue_table_browser_state(
    catalogue_rows: Any,
    table_id: str,
    *,
    workspace_id: str,
    contract_id: str,
    contract_version: int,
    current_values: dict[tuple[str, str, int, str, str], dict[str, Any]],
) -> dict[str, Any]:
    """Return one physical Catalogue table and its current observed columns."""
    rows = [row for row in _rows(catalogue_rows)
            if row.get("asset_type") == "TABLE" and row.get("is_active") is not False
            and row.get("asset_workspace_id") == workspace_id and row.get("table_id") == table_id]
    if len(rows) != 1:
        raise ValueError(f"Expected one active Catalogue TABLE {table_id!r} in workspace {workspace_id!r}.")
    table_row = rows[0]
    observed = decode_metadata_row("METADATA_DATA_CATALOGUE", table_row).get("columns_json")
    columns = [{
        "column_id": column["column_id"], "column_name": column["column_name"], "status": "current",
        "last_observed_at": table_row.get("last_observed_at"), "catalogue_row": dict(column),
        "enrichment_values": _enrichment_values(current_values, level="column", contract_id=contract_id,
                                                contract_version=contract_version, column_id=column["column_id"]),
    } for column in observed or []]
    columns.sort(key=lambda row: (row["column_name"].casefold(), row["column_id"]))
    return {
        "table_id": table_id,
        "contract_id": contract_id,
        "contract_version": contract_version,
        "workspace_id": workspace_id,
        "table_name": str(table_row.get("table_name") or table_id),
        "table_row": dict(table_row),
        "current_columns": [row for row in columns if row["status"] == "current"],
        "removed_columns": [row for row in columns if row["status"] == "removed"],
        "all_historical_columns": columns,
        "current_enrichment_values": {
            "table": _enrichment_values(current_values, level="table", contract_id=contract_id, contract_version=contract_version),
        },
    }


__all__ = [
    "AIConfigurationError",
    "AIExecutionError",
    "AIProviderError",
    "CATALOGUE_TABLE",
    "ai_failure_diagnostic",
    "catalogue_table_browser_state",
    "catalogue_table_options",
    "build_ai_enrichment_context",
    "build_ai_dq_context",
    "build_ai_business_rule_context",
    "latest_enrichment_values",
    "suggest_enrichment",
    "suggest_dq_rules",
    "suggest_business_rule",
    "PII_LABELS",
]


def render_ai_usage(records: list[dict[str, Any]], *, dataset_label: str = "Table") -> str:
    """Render measured tokens and an explicitly estimated Fabric AI capacity equivalent."""
    # Microsoft AI Functions billing rates, checked 7 November 2026, per 1,000 tokens.
    rates = {"gpt-5-mini": (Decimal("8.40"), Decimal("0.84"), Decimal("67.23")),
             "gpt-5.1": (Decimal("42.02"), Decimal("4.20"), Decimal("336.13"))}
    rates["gpt-5-mini-2025-08-07"] = rates["gpt-5-mini"]
    rates["gpt-5.1-2025-11-13"] = rates["gpt-5.1"]
    fields = ("input_tokens", "output_tokens", "cached_tokens", "reasoning_tokens")
    totals = {field: 0 for field in fields}
    known = {field: 0 for field in fields}
    missing = {field: False for field in fields}
    estimated = Decimal(0)
    estimated_rows = 0
    estimate_partial = False
    cache_assumed = False
    rows = []
    labels = {"table_enrichment": f"{dataset_label} description", "column_enrichment": "Column description",
              "grain_key": "Grain and row key", "sensitive_data": "Sensitive Data",
              "business_rule_ai": "Data Quality suggestions", "sensitivity_rule_ai": "Sensitivity rule draft"}

    def count(value: Any) -> int | None:
        if value is None or isinstance(value, bool):
            return None
        try:
            number = Decimal(str(value))
            return int(number) if number.is_finite() and number >= 0 and number == number.to_integral_value() else None
        except (InvalidOperation, ValueError, OverflowError):
            return None

    def shown(value: int, available: int, partial: bool) -> str:
        if not available:
            return "Unavailable"
        return f"{value:,}" + (" (partial)" if partial else "")

    for index, record in enumerate(records, 1):
        stats = record.get("statistics") or []
        values = {field: 0 for field in fields}
        available = {field: 0 for field in fields}
        partial = {field: not bool(stats) for field in fields}
        request_estimate = Decimal(0)
        request_priced = 0
        request_partial = not bool(stats)
        for stat in stats:
            counts = {field: count(stat.get(field)) for field in fields}
            for field, value in counts.items():
                if value is None:
                    partial[field] = True
                else:
                    values[field] += value
                    available[field] += 1
            input_count, output_count = counts["input_tokens"], counts["output_tokens"]
            cached_count = counts["cached_tokens"]
            model_rates = rates.get(str(stat.get("model") or record.get("model") or ""))
            if model_rates is None or input_count is None or output_count is None:
                request_partial = True
                continue
            if cached_count is None:
                cache_assumed = True
                cached_count = 0
            if cached_count > input_count:
                request_partial = True
                continue
            input_rate, cached_rate, output_rate = model_rates
            # Cached input and reasoning are breakdowns of input/output respectively.
            request_estimate += ((input_count - cached_count) * input_rate
                                 + cached_count * cached_rate + output_count * output_rate) / 1000
            request_priced += 1
        for field in fields:
            totals[field] += values[field]
            known[field] += available[field]
            missing[field] |= partial[field]
        estimated += request_estimate
        estimated_rows += request_priced
        estimate_partial |= request_partial
        operation = str(record.get("operation") or "AI request")
        model = str(record.get("model") or "Unknown")
        capacity = (f"{request_estimate:,.3f}" + (" (partial)" if request_partial else "")) if request_priced else "Unavailable"
        rows.append(
            f"<tr><td>{index}</td><td>{html.escape(labels.get(operation, operation))}</td>"
            f"<td>{html.escape(model)}</td>"
            f"<td><strong>{shown(values['input_tokens'], available['input_tokens'], partial['input_tokens'])}</strong></td>"
            f"<td><strong>{shown(values['output_tokens'], available['output_tokens'], partial['output_tokens'])}</strong></td>"
            f"<td>{capacity}</td></tr>"
        )
    unsaved = sum(record.get("persistence_status") == "unconfirmed" for record in records)
    persistence_notice = (f"<p><strong>{unsaved} AI usage audit write(s) unconfirmed.</strong> Check Metadata access; requests were not replayed.</p>" if unsaved else "")
    input_total = shown(totals["input_tokens"], known["input_tokens"], missing["input_tokens"]) if records else "0"
    output_total = shown(totals["output_tokens"], known["output_tokens"], missing["output_tokens"]) if records else "0"
    capacity_total = (
        f"{estimated:,.3f} CU-seconds ({estimated / 3600:,.6f} CU-hours)"
        + (" — partial estimate" if estimate_partial else "")
    ) if estimated_rows or not records else "Unavailable"
    table = (
        "<div style='overflow:auto;max-height:360px;max-width:100%;'><table class='fabricops-ai-usage-table'>"
        "<caption>Recorded AI requests for this widget instance</caption>"
        "<thead><tr><th>#</th><th>Operation</th><th>Model</th><th>Input tokens</th>"
        "<th>Output tokens</th><th>Estimated CU-seconds</th></tr></thead><tbody>"
        + "".join(rows) + "</tbody></table></div>"
    ) if rows else "<p>No AI requests made by this widget.</p>"
    return (
        persistence_notice +
        "<h4 style='margin:0 0 12px;'>AI usage</h4>"
        f"<p><strong>Total input tokens: {input_total}</strong><br>"
        f"<strong>Total output tokens: {output_total}</strong></p>"
        + ("<p style='font-size:12px;'>Included breakdowns — cached input: "
           + shown(totals["cached_tokens"], known["cached_tokens"], missing["cached_tokens"])
           + "; reasoning output: " + shown(totals["reasoning_tokens"], known["reasoning_tokens"], missing["reasoning_tokens"])
           + ".</p>" if records else "")
        + f"<p>Estimated AI capacity: <strong>{capacity_total}</strong></p>"
        + table
        + ("<p>Totals include available statistics only; missing values are not counted as zero.</p>"
           if any(missing.values()) and records else "")
        + ("<p>Cache statistics were unavailable for some requests; their estimate assumes no cached-input discount.</p>"
           if cache_assumed else "")
        + "<details><summary>Capacity and money estimate</summary>"
        "<p>Rates checked 7 Nov 2026; CU-seconds per 1,000 tokens: "
        "gpt-5-mini: input 8.40, cached input 0.84, output 67.23; "
        "gpt-5.1: input 42.02, cached input 4.20, output 336.13. Rates can change. "
        "Cached input is included in input tokens; reasoning is included in output tokens and is not added again.</p>"
        "<p>Money equivalent ≈ estimated CU-hours × (your capacity hourly price ÷ capacity CUs). "
        "This allocates capacity cost; it is not an invoice amount. Spark compute is separate.</p>"
        "<p>Verify consumption in <a href='https://learn.microsoft.com/en-us/fabric/enterprise/metrics-app'>"
        "Fabric Capacity Metrics</a>. <a href='https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/billing'>"
        "Microsoft AI Functions billing rates</a>.</p></details>"
        "<details><summary>Raw statistics</summary><pre style='white-space:pre-wrap;max-height:240px;overflow:auto;'>"
        + html.escape(json.dumps(records, ensure_ascii=False, indent=2, default=str)) + "</pre></details>"
    )
