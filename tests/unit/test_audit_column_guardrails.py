"""Standard audit fields stay outside business-column governance checks."""

import copy
import json
from types import SimpleNamespace

import pytest

from fabricops_kit.config.metadata_schemas import STANDARD_AUDIT_COLUMNS, audit_schema_fields
from fabricops_kit.data_contract import shared as contracts
from fabricops_kit.pipeline import shared as pipeline
from tests.unit.test_assess_data_sensitivity import _context, _profile
from tests.unit.test_schema_contract_alignment import frozen_contract, schema_frame


def test_profiles_exclude_all_standard_audit_columns():
    """Use the schema authority while retaining ordinary underscore-prefixed fields."""
    names = ["id", "_business_code", *STANDARD_AUDIT_COLUMNS, *[name.upper() for name in STANDARD_AUDIT_COLUMNS]]
    frame = SimpleNamespace(dtypes=[(name, "string") for name in names])
    assert STANDARD_AUDIT_COLUMNS == {name for name, *_ in audit_schema_fields()}
    assert pipeline.resolve_profiled_columns(frame) == ["id", "_business_code"]


@pytest.mark.parametrize("present", [False, True])
def test_frozen_schema_and_column_rules_ignore_audit_fields(present):
    """Audit presence/types cannot fail Schema or trigger DQ/Sensitive Data rules."""
    contract = frozen_contract(True)
    payload = json.loads(contract["contract_payload_json"])
    for name in STANDARD_AUDIT_COLUMNS:
        payload["table"]["columns"].append({
            "column_id": name + "-id", "column_name": name, "data_type": "string",
        })
        for kind in ("data_quality", "sensitive_data"):
            payload["guardrails"].append({
                "column_id": name + "-id", "guardrail_type": kind,
                "rule_type": "not_null", "rule_parameters": {},
            })
    payload["guardrails"].append({
        "guardrail_type": "data_quality", "rule_type": "uniqueness",
        "rule_parameters": {"columns": ["id", "_activity_id"]},
    })
    contract["contract_payload_json"] = json.dumps(payload)
    before = copy.deepcopy(contract)
    rows = pipeline.contract_guardrail_rows(contract, workspace_id="dev", table_id="orders")
    assert len(rows) == 1
    assert json.loads(rows[0]["rule_parameters_json"])["columns"] == ["id", "note"]
    dtypes = [("id", "bigint")]
    if present:
        dtypes += [(name, "bigint") for name in STANDARD_AUDIT_COLUMNS]
    result = pipeline.schema_check_core(schema_frame(dtypes), rules_df=rows, table_id="orders", workspace_id="dev")
    assert result["status"] == "passed"
    assert contract == before


def test_mutable_contract_authoring_drops_audit_columns_and_definitions():
    """Draft normalization removes audit definitions and whole composite rules."""
    payload = {
        "table": {"columns": [{"column_id": name, "column_name": name, "data_type": "string"}
                               for name in ["id", "_business_code", *STANDARD_AUDIT_COLUMNS]]},
        "enrichment": {"columns": [{"column_id": name} for name in ["id", *STANDARD_AUDIT_COLUMNS]]},
        "guardrails": [
            {"guardrail_type": "schema", "rule_parameters": {"required_columns": ["id", *STANDARD_AUDIT_COLUMNS]}},
            {"guardrail_type": "data_quality", "column_id": "id", "rule_parameters": {}},
            *[{"guardrail_type": "data_quality", "column_id": name} for name in STANDARD_AUDIT_COLUMNS],
            {"guardrail_type": "data_quality", "rule_parameters": {"columns": ["id", "_committed_by"]}},
        ],
    }
    contracts._clean_authored_payload(payload)
    assert [column["column_name"] for column in payload["table"]["columns"]] == ["id", "_business_code"]
    assert payload["enrichment"]["columns"] == [{"column_id": "id"}]
    assert len(payload["guardrails"]) == 2
    cleaned = copy.deepcopy(payload)
    contracts._clean_authored_payload(payload)
    assert payload == cleaned
    assert payload["guardrails"][0]["rule_parameters"]["required_columns"] == ["id"]


def test_sensitivity_skips_audit_profiles_and_explicit_definitions(monkeypatch):
    """Retained profiles and explicit draft descriptions cannot reintroduce audits."""
    supplied = []

    def invoke(columns, *_args, **_kwargs):
        supplied.extend(columns)
        return "disabled", None

    monkeypatch.setattr(contracts, "invoke_assessment_ai", invoke)
    result = contracts.assess_sensitivity_profile(
        _profile("id", *STANDARD_AUDIT_COLUMNS),
        column_definitions={name: "Runtime identity" for name in STANDARD_AUDIT_COLUMNS},
        context=_context(),
    )
    assert supplied == ["id"]
    assert [column["column_name"] for column in result["columns"]] == ["id"]


@pytest.mark.parametrize("asset_type", ["TABLE", "FILE"])
def test_new_draft_captures_business_columns_only(monkeypatch, asset_type):
    """New drafts omit standard audit fields without changing the Catalogue."""
    columns = [{"column_id": name, "column_name": name, "data_type": "string"}
               for name in ["id", *STANDARD_AUDIT_COLUMNS]]
    catalogue = [{"table_id": "orders", "asset_workspace_id": "dev", "asset_type": asset_type,
                  "columns_json": columns, "is_active": True}]
    monkeypatch.setattr(contracts, "read_lakehouse_table", lambda name, **_: catalogue if name == "METADATA_DATA_CATALOGUE" else [])
    monkeypatch.setattr(contracts, "metadata_table_physical_schema", lambda *_: "governance")
    monkeypatch.setattr(contracts, "build_runtime_audit_fields", lambda **_: {})
    monkeypatch.setattr(contracts, "coerce_metadata_row_types", lambda _, row: row)
    monkeypatch.setattr(contracts, "write_lakehouse_table", lambda *_args, **_kwargs: None)
    spark = SimpleNamespace(createDataFrame=lambda rows, schema=None: rows)
    source = contracts.file_source_identity(asset_workspace_id="dev", item_id="item",
                                            relative_path="orders.csv", file_format="csv")
    if asset_type == "FILE":
        catalogue[0]["table_id"] = source["table_id"]
    draft = contracts.create_contract_draft(
        table_id="orders" if asset_type == "TABLE" else None, file_source=source if asset_type == "FILE" else None,
        config=object(), active_workspace_id="dev", spark_session=spark,
    )
    payload = json.loads(draft["contract_payload_json"])
    assert [column["column_name"] for column in payload["table"]["columns"]] == ["id"]
    assert len(catalogue[0]["columns_json"]) == 9
