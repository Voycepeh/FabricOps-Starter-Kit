"""Test FabricOps behavior and reference contracts."""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

from fabricops_kit.config import (
    DataAgreementConfig,
    FrameworkConfig,
    PathConfig,
)
from fabricops_kit.config import FabricStore


def store(kind: str = "lakehouse", *, active_workspace_id: str = "dev") -> FabricStore:
    """Return store."""
    return FabricStore(

        workspace_id=active_workspace_id,
        item_id=f"{active_workspace_id}-{kind}-item",
        kind=kind,
    )


def framework_config() -> FrameworkConfig:
    """Return framework config."""
    return FrameworkConfig(
        path_config=PathConfig(
            paths={
                "dev": {
                    "Bronze": store("lakehouse"),
                    "Silver": store("lakehouse"),
                    "Gold": store("warehouse"),
                    "Metadata": FabricStore(

                        workspace_id="dev-workspace",
                        item_id="dev-lakehouse-item",
                        kind="lakehouse",
                        schema_enabled=True,
                        schema="metadata",
                        name="GovernanceMetadata",
                    ),
                }
            }
        ),
        data_agreement_config=DataAgreementConfig(),
    )


def agreement_config(*, metadata_tables: dict[str, str] | None = None) -> SimpleNamespace:
    """Return agreement config."""
    from fabricops_kit.widgets.shared import DATA_AGREEMENT_TABLE, DATA_STEWARD_TABLE

    return SimpleNamespace(
        path_config=SimpleNamespace(paths={"dev": {"Metadata": store("lakehouse")}}),
        data_agreement_config=DataAgreementConfig(
            metadata_tables=metadata_tables
            or {
                "data_steward": DATA_STEWARD_TABLE,
                "data_agreement": DATA_AGREEMENT_TABLE,
            },
            data_steward_widget={
                "visible_columns": ["steward_name", "steward_role", "contact"],
                "custom_fields": [{"key": "group", "label": "Group", "type": "text"}],
            },
            data_agreement_widget={
                "visible_columns": [
                    "agreement_name",
                    "participants_json",
                    "start_date",
                    "expiry_date",
                    "business_purpose",
                ],
                "approved_usage_options": ["internal", "research", "external"],
                "custom_fields": [
                    {"key": "consumer_group", "label": "Consumer group", "type": "select", "options": ["ODI"]}
                ],
            },
            steward_role_options=["Data Owner", "Data Steward", "Governance Reviewer"],
        ),
    )


def steward_row(**overrides: Any) -> dict[str, Any]:
    """Return steward row."""
    import json

    row = {
        "steward_id": "11111111-1111-4111-8111-111111111111",
        "steward_name": "Configured Steward — Primary",
        "group_code": "Configured Steward",
        "description": "",
        "members_json": json.dumps({"primary_principal_id": "steward@example.com",
            "members": [{"name": "Primary", "principal_id": "steward@example.com"}]}),
        "sensitivity_rules_json": "[]",
        "contact": "steward@example.com",
        "is_active": True,
    }
    row.update(overrides)
    return row


def agreement_row(**overrides: Any) -> dict[str, Any]:
    """Return agreement row."""
    row = {
        "agreement_name": "Orders Agreement",
        "participants_json": '[{"steward_id":"11111111-1111-4111-8111-111111111111","role":"participant"},{"steward_id":"22222222-2222-4222-8222-222222222222","role":"participant"}]',
        "start_date": "2026-01-01",
        "expiry_date": "2026-12-31",
        "business_purpose": "Governed reporting",
        "supporting_documents": [],
        "approved_usage": ["internal"],
    }
    row.update(overrides)
    return row


@dataclass
class FakeFrame:
    """Fakeframe test double."""

    rows: list[dict[str, Any]]
    columns: list[str] | None = None

    def __post_init__(self) -> None:
        """Validate and normalize initialized values."""
        if self.columns is None:
            self.columns = list(self.rows[0]) if self.rows else []

    def limit(self, count: int) -> "FakeFrame":
        """Return limit."""
        return FakeFrame(self.rows[:count], columns=list(self.columns or []))


class FakeSpark:
    """Fakespark test double."""

    def __init__(self) -> None:
        """Initialize the test helper."""
        self.source_rows: list[list[dict[str, Any]]] = []

    def createDataFrame(self, rows, schema=None):  # noqa: N802
        """Return createDataFrame."""
        if schema is not None:
            columns = schema.fieldNames()
            shaped_rows = [dict(zip(columns, row)) if not isinstance(row, dict) else row for row in rows]
            self.source_rows.append(shaped_rows)
            return FakeFrame(shaped_rows, columns=columns)
        rows = list(rows)
        self.source_rows.append(rows)
        return FakeFrame(rows)


def execution_plan_stub(mode="governed"):
    """Provide explicit authority for isolated orchestrator stage-order tests."""
    return SimpleNamespace(execution_mode=mode, permits_persistence=mode in {"ungoverned", "governed"}, plan_id="test-plan", runtime_context={}, workspace_id="dev", results=[], simulations=[])


def execution_context_stub(contracts, rules=None, *, mode="governed"):
    """Complete a mocked planning boundary while keeping stage tests independent of Fabric."""
    return {"execution_plan": execution_plan_stub(mode), "_pipeline_contracts": contracts,
            "_pipeline_rules": rules or {key: [] for key in contracts},
            "_pipeline_identities": {key: {"roles": ["source", "target"]} for key in {*contracts, "target"}}}


def run_pipeline_operation(function, *args, plan, sources=(), spark_session=None, **kwargs):
    """Inject the session service boundary for preplanned orchestrator unit tests.

    Production calls receive no plan or source arguments. These tests already
    replace physical planning and use their own operation-journal fixtures.
    """
    from importlib import import_module
    from unittest.mock import Mock, patch

    session = SimpleNamespace(closed=False, close=Mock(), owns_current_execution=lambda: True, spark=spark_session, sources=list(sources),
                              operation_plan=lambda *unused: plan,
                              register_source=lambda result: result)
    with patch.object(import_module(function.__module__), "current_pipeline_session", return_value=session):
        kwargs.setdefault("verbose", True)
        return function(*args, **kwargs)


def call_with_spark(session, function, *args, **kwargs):
    """Inject an active session at the private discovery boundary for one call."""
    from types import SimpleNamespace
    from unittest.mock import patch
    from fabricops_kit.io import shared

    original_import = shared.import_module

    def import_module(name):
        if name == "pyspark.sql":
            return SimpleNamespace(SparkSession=SimpleNamespace(getActiveSession=lambda: session))
        return original_import(name)

    with patch.object(shared, "import_module", import_module):
        return function(*args, **kwargs)


def metadata_schema_050(table_name: str):
    """Return a physical schema captured from the frozen v0.5.0 source tag."""
    import json
    from pathlib import Path
    from fabricops_kit.config.metadata_schemas import build_metadata_schema

    snapshot = json.loads((Path(__file__).parent / 'fixtures' / 'metadata_schema_0_5_0.json').read_text())
    return build_metadata_schema(table_name, [(name, {'bigint': 'long', 'int': 'integer'}.get(kind, kind), nullable)
        for name, kind, nullable in snapshot['tables'][table_name]])


def explicit_sensitivity_policy(*, include_signal_rules=False, **settings):
    """Configure former examples as explicit rules only for policy regression tests."""
    import json
    from pathlib import Path

    examples = json.loads((Path(__file__).parent / "fixtures" / "explicit_sensitivity_policy.json").read_text())
    cases = [item for group in examples["groups"] for item in group["examples"]]
    categories = {item["illustration"]["category"]: {key: value for key, value in item["illustration"].items()
        if key != "category"} for item in cases if item["kind"] == "category"}
    categories.update(settings.pop("categories", {}))
    return {
        "categories": categories,
        "rules": [item["illustration"] for item in cases if item["kind"] == "rule"] if include_signal_rules else [],
        "combinations": [item["illustration"] for item in cases if item["kind"] == "combination"],
        **settings,
    }


def assessment_response(prompt, response):
    """Simulate an AI provider echoing the supplied versioned assessment identity."""
    import json
    context = json.loads(prompt.rsplit("\n", 1)[1])
    value = json.loads(response) if isinstance(response, str) else dict(response)
    value.update(schema_version=1, assessment_id=context["assessment_id"])
    if not context["assess_dataset"]:
        value.pop("dataset_classification", None)
        value.pop("dataset_rationale", None)
    return json.dumps(value)
