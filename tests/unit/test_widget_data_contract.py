"""Focused interaction tests for the unified Data Contract widget."""

from __future__ import annotations

import importlib
import json
import sys
import types
from unittest.mock import Mock

import pytest

module = importlib.import_module("fabricops_kit.widgets.widget_data_contract")


def _catalogue_rows(count: int = 2) -> list[dict]:
    return [{
        "table_id": "orders", "asset_workspace_id": "dev", "asset_type": "TABLE",
        "schema_name": "sales", "table_name": "orders", "store_type": "Lakehouse",
        "layer": "Silver", "load_strategy": "append_all",
        "load_strategy_parameters_json": {}, "is_active": True,
        "asset_workspace_name": "Development", "_workspace_id": "workspace-id", "_workspace_name": "Execution",
        "_notebook_id": "writer-notebook-id",
        "columns_json": [
            {"column_id": f"col-{index}", "column_name": f"column_{index}",
             "data_type": "long" if index == 0 else "timestamp" if index == 1 else "string"}
            for index in range(count)
        ],
    }]


def _use_text_identifier(runtime):
    """Use a categorical identifier when exercising mask-specific controls."""
    runtime["catalogue"][0]["columns_json"][0]["data_type"] = "string"
    payload = json.loads(runtime["contract"]["contract_payload_json"])
    payload["table"]["columns"][0]["data_type"] = "string"
    runtime["contract"]["contract_payload_json"] = json.dumps(payload)
    sensitive = next(row for row in runtime["guardrails"] if row.get("guardrail_type") == "sensitive_data")
    sensitive.update({"rule_type": "mask", "rule_parameters_json": json.dumps({
        "scope": "column", "treatment": "mask", "preserve_start": 0, "preserve_end": 0, "mask_character": "*",
    })})


def _capture_fixture_columns(runtime):
    """Simulate creating a draft after the test's Engineering schema change."""
    payload = json.loads(runtime["contract"]["contract_payload_json"])
    payload["table"]["columns"] = [{**row, "presence": "required"} for row in runtime["catalogue"][0]["columns_json"]]
    runtime["contract"]["contract_payload_json"] = json.dumps(payload)


@pytest.fixture
def widget_runtime(monkeypatch):
    """Provide mutable canonical service state behind the real ipywidgets controls."""
    models = {}
    class Layout(types.SimpleNamespace):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            models[id(self)] = self
            self.closed = False

        def close(self):
            self.closed = True
            models.pop(id(self), None)

    class Widget:
        def __init__(self, value=None, options=(), description="", disabled=False, layout=None, **kwargs):
            models[id(self)] = self
            self.closed = False
            self._observers = []
            self._dom_classes = []
            self.description = description
            self.placeholder = kwargs.get("placeholder", "")
            self.continuous_update = kwargs.get("continuous_update", True)
            self.tooltip = kwargs.get("tooltip", "")
            self.disabled = disabled
            self.layout = layout or Layout()
            self.style = kwargs.get("style", {})
            self._options = options
            values = self._option_values(options)
            self._value = value if value is not None else (values[0] if values else None)

        @staticmethod
        def _option_values(options):
            return [item[1] if isinstance(item, tuple) else item for item in options]

        @property
        def options(self):
            return self._options

        @options.setter
        def options(self, options):
            self._options = options
            values = self._option_values(options)
            if self._value not in values:
                self.value = values[0] if values else None

        @property
        def value(self):
            return self._value

        @value.setter
        def value(self, value):
            old = self._value
            self._value = value
            if old != value:
                for callback in list(self._observers):
                    callback({"old": old, "new": value, "name": "value"})

        def observe(self, callback, names="value"):
            self._observers.append(callback)

        def add_class(self, name):
            self._dom_classes.append(name)

        def remove_class(self, name):
            if name in self._dom_classes:
                self._dom_classes.remove(name)

        def close(self):
            self.closed = True
            models.pop(id(self), None)

    class Dropdown(Widget):
        @Widget.value.setter
        def value(self, value):
            values = self._option_values(self._options)
            if value is not None and value not in values:
                raise ValueError("Invalid selection: value not found")
            old = self._value
            self._value = value
            if old != value:
                for callback in list(self._observers):
                    callback({"old": old, "new": value, "name": "value"})

    class Box(Widget):
        def __init__(self, children=(), **kwargs):
            super().__init__(**kwargs)
            self.children = tuple(children)

    class Button(Widget):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self._click_handlers = []

        def on_click(self, callback):
            self._click_handlers.append(callback)

        def click(self):
            if not self.disabled:
                for callback in list(self._click_handlers):
                    callback(self)

    class Tab(Box):
        def __init__(self, *args, selected_index=None, **kwargs):
            super().__init__(*args, **kwargs)
            self._selected_index = selected_index
            self._index_observers = []

        @property
        def selected_index(self):
            return self._selected_index

        @selected_index.setter
        def selected_index(self, value):
            old = self._selected_index
            self._selected_index = value
            if old != value:
                for callback in list(self._index_observers):
                    callback({"name": "selected_index", "old": old, "new": value})

        def observe(self, callback, names="value"):
            if names == "selected_index":
                self._index_observers.append(callback)
            else:
                super().observe(callback, names=names)

        def set_title(self, index, title):
            pass

    ipywidgets = types.SimpleNamespace(
        Layout=lambda **kwargs: Layout(**kwargs), HTML=Widget, Text=Widget, Textarea=Widget, IntText=Widget,
        Dropdown=Dropdown, Combobox=Widget, Checkbox=Widget, Select=Widget, SelectMultiple=Widget,
        ToggleButtons=Widget, ToggleButton=Widget, Accordion=Tab,
        Button=Button, VBox=Box, HBox=Box, GridBox=Box, Tab=Tab,
    )
    catalogue = _catalogue_rows()
    catalogue[0]["scheduled_refresh_json"] = {
        "status": "configured",
        "schedules": [{
            "enabled": True, "frequency": "daily", "times": ["08:00"],
            "timezone": "Asia/Singapore",
        }],
    }
    contract_payload = {
        "contract": {
            "contract_id": "contract-orders", "contract_version": 1, "status": "draft",
        },
        "table": {
            **catalogue[0],
            "processing": {"load_strategy": "append_all"},
            "processing_source": "catalogue",
            "columns": [{**row, "presence": "required" if index == 0 else "optional"} for index, row in enumerate(catalogue[0]["columns_json"])],
        },
        "enrichment": {"table": [], "columns": []},
        "guardrails": [],
    }
    contract = {
        "contract_id": "contract-orders", "contract_version": 1, "table_id": "orders",
        "workspace_id": "dev",
        "contract_payload_json": json.dumps(contract_payload, sort_keys=True, separators=(",", ":")),
        "status": "draft", "is_active": False,
    }
    enrichment = [
        {"enrichment_id": "table-description", "contract_id": "contract-orders", "contract_version": 1, "workspace_id": "dev", "enrichment_level": "table", "column_id": "", "enrichment_type": "Description", "value": "Orders table"},
        {"enrichment_id": "table-classification", "contract_id": "contract-orders", "contract_version": 1, "workspace_id": "dev", "enrichment_level": "table", "column_id": "", "enrichment_type": "Classification", "value": "Restricted"},
        {"enrichment_id": "column-description", "contract_id": "contract-orders", "contract_version": 1, "workspace_id": "dev", "enrichment_level": "column", "column_id": "col-0", "enrichment_type": "Description", "value": "Order identifier"},
        {"enrichment_id": "column-classification", "contract_id": "contract-orders", "contract_version": 1, "workspace_id": "dev", "enrichment_level": "column", "column_id": "col-0", "enrichment_type": "Classification", "value": "Confidential"},
    ]
    guardrails = [
        {"guardrail_rule_id": "schema", "guardrail_version": 1, "guardrail_type": "schema", "rule_type": "required_columns", "rule_parameters_json": '{"required_columns":["col-0"]}', "action": "Block", "is_active": True},
        {"guardrail_rule_id": "fresh", "guardrail_version": 1, "guardrail_type": "freshness", "rule_type": "freshness", "rule_parameters_json": '{"evidence_method":"metadata","evaluation_scope":"full_dataset","maximum_age":2,"maximum_age_unit":"days"}', "action": "Block", "is_active": True},
        {"guardrail_rule_id": "drift", "guardrail_version": 1, "guardrail_type": "source_drift", "rule_type": "source_drift", "rule_parameters_json": '{"partition_column":"column_0","change_column":"column_1"}', "action": "Warn", "is_active": True},
        {"guardrail_rule_id": "sensitive", "guardrail_version": 1, "guardrail_type": "sensitive_data", "column_id": "col-0", "rule_type": "tokenize", "rule_parameters_json": '{"scope":"column","treatment":"tokenize"}', "action": "Block", "is_active": True},
        {"guardrail_rule_id": "dq", "guardrail_version": 1, "guardrail_type": "data_quality", "column_id": "col-0", "rule_type": "completeness", "rule_parameters_json": '{"columns":["column_0"],"maximum_missing_percent":0,"treat_blank_as_missing":false}', "action": "Block", "is_active": True},
        {"guardrail_rule_id": "dq-pattern", "guardrail_version": 1, "guardrail_type": "data_quality", "column_id": "col-0", "rule_type": "pattern", "rule_parameters_json": '{"columns":["column_0"],"pattern":"^ORD-[0-9]+$"}', "action": "Warn", "is_active": True},
        {"guardrail_rule_id": "advanced", "guardrail_version": 1, "guardrail_type": "data_quality", "column_id": "", "rule_type": "column_relationship", "rule_parameters_json": '{"columns":["column_1","column_0"],"operator":">"}', "action": "Warn", "is_active": True},
    ]
    for row in guardrails:
        row.update({
            "contract_id": "contract-orders",
            "contract_version": 1,
            "workspace_id": "dev",
        })
    calls = {
        "draft": [], "enrichment": [], "guardrails": [], "freeze": 0,
        "activate": 0, "profiles": [], "list": [], "review": [],
        "save_kwargs": [], "freeze_kwargs": [],
    }
    ai_enrichment = {
        "enabled": False,
        "table_description_prompt": "configured table description prompt",
        "column_description_prompt": "configured column description prompt",
        "sensitive_data_prompt": "configured sensitive prompt",
        "grain_prompt": "configured grain prompt",
        "business_rule_prompt": "configured business rule prompt",
    }

    def review(**_kwargs):
        calls["review"].append(dict(_kwargs))
        catalogue_workspace_id = str(catalogue[0]["asset_workspace_id"])
        if contract["status"] == "draft":
            return {
                "contract": dict(contract), "contract_id": contract["contract_id"],
                "contract_version": 1, "table_id": "orders",
                "workspace_id": catalogue_workspace_id,
                "catalogue_rows": [dict(row) for row in catalogue],
                "available_columns": json.loads(contract["contract_payload_json"])["table"]["columns"],
                "enrichment": [dict(row) for row in enrichment],
                "guardrails": [dict(row) for row in guardrails],
            }
        return {
            "contract": dict(contract), "contract_id": contract["contract_id"],
            "contract_version": 1, "table_id": "orders",
            "workspace_id": catalogue_workspace_id,
            "catalogue_rows": [], "available_columns": json.loads(contract["contract_payload_json"])["table"]["columns"],
            "enrichment": [dict(row) for row in enrichment], "guardrails": [dict(row) for row in guardrails],
            "payload": manifest(),
        }

    def manifest():
        saved = json.loads(contract["contract_payload_json"])
        return {
            "contract": {"contract_id": "contract-orders", "contract_version": 1, "status": contract["status"]},
            "table": {
                **catalogue[0],
                "processing": dict(saved.get("table", {}).get("processing") or {}),
                "processing_source": str(saved.get("table", {}).get("processing_source") or "default"),
                "columns": [dict(row) for row in catalogue[0]["columns_json"]],
            },
            "enrichment": {
                "table": [dict(row) for row in enrichment if not row.get("column_id")],
                "columns": [dict(row) for row in enrichment if row.get("column_id")],
            },
            "guardrails": [{**row, "rule_parameters": module._parameters(row)} for row in guardrails if row.get("is_active", True)],
        }

    def save_contract_draft(*, draft, payload, **_kwargs):
        calls["save_kwargs"].append(dict(_kwargs))
        saved_payload = json.loads(json.dumps(payload))
        calls["draft"].append(saved_payload)
        contract["contract_payload_json"] = json.dumps(
            saved_payload, sort_keys=True, separators=(",", ":")
        )
        enrichment[:] = [
            dict(row)
            for row in [
                *saved_payload.get("enrichment", {}).get("table", []),
                *saved_payload.get("enrichment", {}).get("columns", []),
            ]
        ]
        calls["enrichment"].append([dict(row) for row in enrichment])
        guardrails[:] = []
        for item in saved_payload.get("guardrails", []):
            row = dict(item)
            row["rule_parameters_json"] = json.dumps(
                row.pop("rule_parameters", {}), sort_keys=True, separators=(",", ":")
            )
            row["is_active"] = bool(item.get("is_active", True))
            guardrails.append(row)
        calls["guardrails"].append([dict(row) for row in guardrails])
        return dict(contract)

    def freeze_contract(**_kwargs):
        calls["freeze_kwargs"].append(dict(_kwargs))
        calls["freeze"] += 1
        contract["status"] = "frozen"
        payload = json.loads(contract["contract_payload_json"])
        payload["contract"]["status"] = "frozen"
        contract["contract_payload_json"] = json.dumps(
            payload, sort_keys=True, separators=(",", ":")
        )
        return {"payload": payload}

    config = types.SimpleNamespace(
        path_config=types.SimpleNamespace(paths={
            "dev": {
                "Bronze": types.SimpleNamespace(kind="lakehouse", name="Raw Lakehouse"),
                "Silver": types.SimpleNamespace(kind="lakehouse", name="Curated Lakehouse"),
                "Gold": types.SimpleNamespace(kind="warehouse", name="Serving Warehouse"),
                "Metadata": types.SimpleNamespace(kind="lakehouse", name="Metadata Lakehouse"),
            }
        }),
        governance_config=types.SimpleNamespace(
            ai_enrichment=ai_enrichment,
            classification_levels=dict(module.DEFAULT_CLASSIFICATION_LEVELS),
        ),
    )
    monkeypatch.setattr(module, "resolve_fabric_context", lambda **_kwargs: (config, "dev", {}))
    monkeypatch.setattr(module.shared.config_shared, "resolve_fabric_context", lambda **_: (config, "dev", {}))
    monkeypatch.setattr(module.shared, "list_data_stewards", lambda *a, **k: [{"steward_id": "steward", "steward_name": "Data Steward"}])
    monkeypatch.setattr(module.contracts, "stewardship_registry", lambda **_: ({"teams": {}, "assignments": [], "agreements": [], "_active_stewards": ["steward"]}, {"revision": 1}))
    monkeypatch.setattr(module.contracts, "dataset_stewardship", lambda *a, **k: {"status": "resolved", "steward_id": "steward"})
    from fabricops_kit.config import shared as config_shared
    monkeypatch.setattr(config_shared, "read_governance_settings", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(module, "read_governance_settings", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(module, "get_spark_session", lambda _session=None, *_args, **_kwargs: object())
    monkeypatch.setattr(module.shared, "require_ipywidgets", lambda: ipywidgets)
    def list_contract_governance_state(**kwargs):
        calls["list"].append(dict(kwargs))
        return {"tables": [catalogue[0]], "contracts": [contract]}

    monkeypatch.setattr(module.contracts, "list_contract_governance_state", list_contract_governance_state)
    monkeypatch.setattr(module.contracts, "get_contract_review_state", review)
    monkeypatch.setattr(module.contracts, "save_contract_draft", save_contract_draft)
    monkeypatch.setattr(module.contracts, "freeze_contract", freeze_contract)
    monkeypatch.setattr(module.contracts, "get_asset_runtime_context", lambda **_kwargs: {
        "latest_profile": {
            "profile_snapshot_id": "snapshot-prod",
            "asset_workspace_id": "PROD",
            "pipeline_name": "02_pipeline",
            "committed_by": "voyce@example.com",
            "committed_at": "2026-09-26T02:45:00",
        },
        "writer_count": 1,
        "reader_count": 2,
        "participation": [
            {
                "workspace_id": "DEV", "relationship": "Writer",
                "pipeline_name": "02_pipeline", "last_seen": "2026-09-26T03:00:00",
            },
            {
                "workspace_id": "PROD", "relationship": "Reader",
                "pipeline_name": "04_reporting", "last_seen": "2026-09-26T02:30:00",
            },
        ],
    })
    monkeypatch.setattr(module.contracts, "get_column_profile_context", lambda column_id, **_kwargs: calls["profiles"].append(column_id) or {
        "kind": "profile",
        "profile": {
            "data_type": "long",
            "row_count": 10, "non_null_count": 9, "null_count": 1,
            "null_percent": 10.0, "distinct_count": 8, "distinct_percent": 80.0,
            "mean_value": 5.0, "stddev_value": 2.5,
            "min_value": "1", "percentile_25_value": 3.0, "median_value": 5.0,
            "percentile_75_value": 7.0, "max_value": "9",
        },
        "values": [{"value": column_id, "count": 2, "percent": 20.0}],
    })
    display_module = types.SimpleNamespace(display=lambda *_args, **_kwargs: None)
    monkeypatch.setitem(
        sys.modules, "IPython",
        types.SimpleNamespace(display=display_module, get_ipython=lambda: None),
    )
    def start():
        return module.widget_data_contract(table_id="orders", contract_version=1)

    def open_widget():
        state = start()
        controls = state["_controls"]
        controls["workspace_select"].value = "dev"
        controls["store_select"].value = "Silver"
        controls["table"].value = "orders"
        controls["contract"].value = "1"
        _choose_entry(controls)
        controls["open"].click()
        return state

    return {
        "start": start, "open": open_widget, "models": models,
        "calls": calls, "contract": contract, "catalogue": catalogue,
        "enrichment": enrichment, "guardrails": guardrails,
        "ai_enrichment": ai_enrichment, "config": config,
    }


def _choose_entry(controls):
    """Complete the dependent entry fields before exercising editor behaviour."""
    for key, preferred in (("workspace_select", "dev"), ("store_select", "Silver"),
                           ("table", "orders"), ("contract", "1")):
        control = controls[key]
        values = [value for _label, value in control.options if value]
        if not control.value and values:
            control.value = preferred if preferred in values else values[0]


def test_manifest_review_shows_business_rule_lifecycle_state():
    """Keep Business Rule intent and Engineering review visible outside raw JSON."""
    payload = {
        "table": {"columns": []},
        "enrichment": {"columns": []},
        "guardrails": [
            {
                "guardrail_type": "data_quality",
                "rule_type": "custom_expression",
                "action": "Block",
                "is_active": True,
                "rule_parameters": {
                    "business_requirement": "Total amount must equal the calculated amount",
                    "columns": ["TOTAL_AMOUNT", "QUANTITY", "UNIT_PRICE"],
                    "expression": "F.col('TOTAL_AMOUNT') == F.col('QUANTITY') * F.col('UNIT_PRICE')",
                    "engineering_review_required": True,
                    "engineering_review_status": "approved",
                    "engineering_reviewed_by": "engineer@example.com",
                },
            },
            {
                "guardrail_type": "data_quality",
                "rule_type": "column_relationship",
                "action": "Warn",
                "is_active": True,
                "rule_parameters": {
                    "business_requirement": "End date must be after start date",
                    "columns": ["END_DATE", "START_DATE"],
                    "operator": ">=",
                },
            },
        ],
    }

    review = module._manifest_sections(payload)["Review"]

    assert "Total amount must equal the calculated amount" in review
    assert "Expression:" in review
    assert "Engineering review: Approved by engineer@example.com" in review
    assert "End date must be after start date" in review
    assert "Engineering review: Not required" in review


def test_select_rejects_missing_explicit_contract_version(widget_runtime):
    """An explicit contract version never silently falls back to another version."""
    state = widget_runtime["start"]()

    with pytest.raises(ValueError, match="Data Contract v99 was not found"):
        state["select"]("orders", 99)

    assert state["current"] is None


def test_selector_is_explicit_and_pending_selection_cannot_change_active_contract(widget_runtime):
    """Entry stays inactive until upstream fields and an exact version are chosen."""
    state = widget_runtime["start"]()
    controls = state["_controls"]
    assert state["current"] is None
    assert controls["open"].disabled
    assert controls["store_select"].disabled
    assert controls["table"].disabled
    assert controls["contract"].disabled
    controls["workspace_select"].value = "dev"
    assert not controls["store_select"].disabled
    assert controls["table"].disabled
    controls["store_select"].value = "Silver"
    assert not controls["table"].disabled
    assert controls["table"].value == "orders"  # explicit constructor hint, after upstream selection
    assert controls["contract"].value == "1"
    controls["open"].click()
    assert state["current"]["table_id"] == "orders"
    controls["column_description"].value = "Keep my draft"
    controls["change_table"].click()
    assert controls["table_exit_confirm"].layout.display == ""
    controls["cancel_exit"].click()
    assert controls["column_description"].value == "Keep my draft"
    controls["change_table"].click()
    controls["confirm_exit_discard"].click()
    assert state["current"] is None
    assert controls["selector_panel"].layout.display == ""


@pytest.mark.parametrize("versions, expected", [([], "new"), ([3, 2, 1], "3")])
def test_contract_selector_defaults_to_latest_version_or_new_draft(widget_runtime, monkeypatch, versions, expected):
    """Available versions follow the dataset; a version choice is explicit."""
    monkeypatch.setattr(module.contracts, "list_contract_governance_state", lambda **kw: {
        "tables": [widget_runtime["catalogue"][0]], "contracts": [
            {**widget_runtime["contract"], "contract_version": version} for version in versions]})
    controls = module.widget_data_contract()["_controls"]
    controls["workspace_select"].value = "dev"
    controls["store_select"].value = "Silver"
    assert controls["table"].value == ""
    controls["table"].value = "orders"
    assert controls["contract"].value == ""
    assert controls["open"].disabled
    assert [value for label, value in controls["contract"].options] == ["", *map(str, versions), "new"]
    controls["contract"].value = expected
    assert not controls["open"].disabled


def test_initial_table_search_does_not_filter_by_selection_prompt(widget_runtime):
    """Filtering lists matches without selecting or retaining the prompt."""
    controls = module.widget_data_contract()["_controls"]
    controls["workspace_select"].value = "dev"
    controls["store_select"].value = "Silver"
    picker = controls["entry_pickers"][2]
    assert tuple(picker["container"].children) == (picker["search"],)
    picker["search"].value = "sales.ord"
    assert controls["table"].value == ""
    picker["search"].value = "sales.orders"
    assert controls["table"].value == "orders"


def test_configured_workspace_routes_authoring_to_its_metadata_mapping(widget_runtime):
    """A configured authoring workspace keeps its normal central Metadata route."""
    state = widget_runtime["open"]()

    assert state["authoring_workspace_id"] == "dev"
    assert state["tables"][0]["table_id"] == "orders"
    assert widget_runtime["calls"]["list"][0]["active_workspace_id"] == "dev"
    assert widget_runtime["calls"]["review"][-1]["active_workspace_id"] == "dev"


def test_unregistered_workspace_uses_central_metadata_without_taking_ownership(
    widget_runtime, monkeypatch
):
    """Governance can author centrally while the selected Catalogue workspace remains owner."""
    origin = {
        "config": widget_runtime["config"],
        "scope_workspace_id": "governance-authoring",
        "runtime_metadata": {"workspace_id": "governance-authoring"},
    }
    monkeypatch.setattr(
        module,
        "resolve_fabric_context",
        lambda **_kwargs: (widget_runtime["config"], "governance-authoring", origin),
    )
    for row in widget_runtime["catalogue"]:
        row["asset_workspace_id"] = "engineering-prod"
    widget_runtime["contract"]["workspace_id"] = "engineering-prod"
    payload = json.loads(widget_runtime["contract"]["contract_payload_json"])
    payload["table"]["workspace_id"] = "engineering-prod"
    widget_runtime["contract"]["contract_payload_json"] = json.dumps(payload)

    state = module.widget_data_contract(table_id="orders", contract_version=1)
    controls = state["_controls"]
    assert state["authoring_workspace_id"] == "governance-authoring"
    assert state["tables"][0]["table_id"] == "orders"
    assert state["contracts"][0]["contract_id"] == "contract-orders"
    assert widget_runtime["calls"]["list"][0]["active_workspace_id"] == "dev"

    controls["workspace_select"].value = "engineering-prod"
    _choose_entry(controls)
    controls["open"].click()
    state["save_data_contract"](return_to_selector_after=False)
    state["freeze"]()

    save = widget_runtime["calls"]["save_kwargs"][-1]
    freeze = widget_runtime["calls"]["freeze_kwargs"][-1]
    assert save["active_workspace_id"] == freeze["active_workspace_id"] == "engineering-prod"
    assert save["metadata_workspace_id"] == freeze["metadata_workspace_id"] == "dev"
    assert save["context"]["scope_workspace_id"] == "governance-authoring"
    assert freeze["context"]["scope_workspace_id"] == "governance-authoring"
    assert save["context"]["runtime_metadata"]["workspace_id"] == "governance-authoring"
    assert freeze["context"]["runtime_metadata"]["workspace_id"] == "governance-authoring"
    assert state["current"]["workspace_id"] == "engineering-prod"


@pytest.mark.parametrize("saved_settings", [None, {"enabled": False}])
def test_contract_ai_defaults_on_and_ignores_saved_disable(widget_runtime, monkeypatch, saved_settings):
    """Published legacy settings never hide drafting or create an enablement control."""
    widget_runtime["ai_enrichment"].clear()
    monkeypatch.setattr(module, "read_governance_settings", lambda *a, **k: (
        {"settings": saved_settings, "revision": 1} if saved_settings is not None else None
    ))
    state = widget_runtime["start"]()
    panel = state["_controls"]["authoring_preferences"]
    assert panel.children[0].children[0].description == "Settings"
    assert "enabled" not in state["ai_settings"]
    fields = panel.children[1].children[1].children
    assert not any("Enable AI" in field.description for field in fields)


def test_contract_settings_omit_model_parameters_already_supplied_to_the_callable(widget_runtime):
    """Keep published preferences focused on drafting prompts."""
    controls = widget_runtime["start"]()["_controls"]
    panel = controls["authoring_preferences"]
    fields = panel.children[1].children[1].children
    labels = [field.description.split(" *", 1)[0] for field in fields]
    assert "Enable AI-assisted contract drafting" not in labels
    assert not {"Model deployment name", "Reasoning effort", "Verbosity"}.intersection(labels)
    assert "Table description prompt" in labels


def test_data_contract_table_selector_fills_responsive_grid_cell(widget_runtime):
    """Rows allocate workspace/store equally and dataset/version at 70/30."""
    controls = widget_runtime["start"]()["_controls"]
    entry = controls["selector_panel"].children[0]
    assert entry.children[0].layout.grid_template_columns == "repeat(2,minmax(0,1fr))"
    assert entry.children[1].layout.grid_template_columns == "minmax(0,7fr) minmax(0,3fr)"
    assert [field.children[0].value for row in entry.children for field in row.children] == [
        "<b>Workspace</b>", "<b>Store</b>", "<b>Table / file</b>", "<b>Contract version</b>"]
    assert "white-space:normal; overflow-wrap:anywhere" in controls["page"].fabricops_page_header_copy.value


@pytest.mark.parametrize("path,kind", [("demo/orders.csv", "File"), ("demo/*.csv", "File selector")])
def test_file_labels_and_context_use_the_same_names_as_tables(widget_runtime, monkeypatch, path, kind):
    """Files use configured item names and known workspace names without changing their identity."""
    source = module.contracts.file_source_identity(
        asset_workspace_id="dev", item_id="raw-item-id", relative_path=path, file_format="csv",
    )
    dataset = {**source, "asset_workspace_id": source["asset_workspace_id"], "store": "Bronze", "configuration_workspace_id": "dev", "columns": []}
    monkeypatch.setattr(module.contracts, "contract_file_datasets", lambda *args, **kwargs: [dataset])
    original_review = module.contracts.get_contract_review_state

    def file_review(**kwargs):
        loaded = original_review(**kwargs)
        loaded["catalogue_rows"] = []
        loaded["payload"] = {**json.loads(loaded["contract"]["contract_payload_json"]), "source": dict(source)}
        return loaded

    monkeypatch.setattr(module.contracts, "get_contract_review_state", file_review)
    monkeypatch.setattr(module.contracts, "get_asset_runtime_context", lambda **kw: {"latest_profile": None, "column_profiles": {}, "profile_contexts": {}, "lineage": []})
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["store_select"].value = "Bronze"
    labels = {value: label for label, value in controls["table"].options}
    assert labels[source["table_id"]] == path
    assert "orders" not in labels
    assert ("Development", "dev") in controls["workspace_select"].options
    context = controls["table_context"].children[0].value
    assert "Development" not in context and "Raw Lakehouse" in context and path in context
    assert "File path" in context and "Full table name" not in context
    assert "Unknown workspace" not in context and ">Unknown<" not in context
    assert controls["top_nav"].options[0] == ("File", "Table")
    assert ">File</h3>" not in _sidebar_text(controls["right_pane"])
    assert "File definition" in _sidebar_text(controls["table_definition"])
    assert "<b>File</b>" in module._manifest_html(state["current"]["payload"])
    controls["top_nav"].value = "Data Quality"
    assert "File tab" in _sidebar_text(controls["right_pane"])
    controls["top_nav"].value = "Table"
    sidebar = controls["left_pane"].children
    assert "v1 · DRAFT" in sidebar[0].children[0].value
    assert sidebar[1:3] == (controls["operation_progress"], controls["status"])
    assert state["current"]["payload"]["source"] == source
    assert state["dirty"] is False


def test_workspace_selector_keeps_a_single_id_when_name_is_unavailable(widget_runtime):
    """An unnamed workspace has one useful fallback instead of ID (ID)."""
    for row in widget_runtime["catalogue"]:
        row.pop("asset_workspace_name", None)
    state = widget_runtime["start"]()
    assert ("dev", "dev") in state["_controls"]["workspace_select"].options


@pytest.mark.parametrize("status", ["draft", "frozen"])
def test_editor_keeps_one_columns_heading_and_navigation_for_frozen_contracts(widget_runtime, status):
    """Draft actions already navigate; frozen reviews retain a way back to datasets."""
    widget_runtime["contract"]["status"] = status
    state = widget_runtime["open"]()
    controls = state["_controls"]
    assert controls["table_exit_row"].layout.display == ("none" if status == "draft" else "")
    assert "freeze" not in controls
    controls["top_nav"].value = "Columns"
    assert controls["right_pane"].children[0] is controls["column_search"]
    assert "Select a column to review its details and rules." not in _sidebar_text(controls["right_pane"])
    if status == "frozen":
        controls["change_table"].click()
        assert state["current"] is None
        assert controls["selector_panel"].layout.display == ""
        assert widget_runtime["calls"]["draft"] == []


def test_selector_refresh_is_atomic_after_observers_are_registered(widget_runtime, monkeypatch):
    """Changing workspace or store clears dependent selections atomically."""
    rows = [dict(widget_runtime["catalogue"][0]), {**widget_runtime["catalogue"][0],
            "asset_workspace_id": "other", "table_id": "inventory", "table_name": "inventory"}]
    monkeypatch.setattr(module.contracts, "list_contract_governance_state", lambda **kw: {
        "tables": rows, "contracts": [widget_runtime["contract"]]})
    state = module.widget_data_contract()
    controls = state["_controls"]
    _choose_entry(controls)
    assert not controls["open"].disabled
    controls["workspace_select"].value = "other"
    assert controls["store_select"].value == controls["table"].value == controls["contract"].value == ""
    assert controls["table"].disabled and controls["contract"].disabled
    controls["store_select"].value = "Silver"
    assert [value for label, value in controls["table"].options] == ["", "inventory"]
    controls["table"].value = "inventory"
    assert controls["contract"].value == ""
    controls["contract"].value = "new"
    assert not controls["open"].disabled
    controls["store_select"].value = ""
    assert controls["table"].value == controls["contract"].value == ""
    assert controls["open"].disabled
    assert not state["_selector_refreshing"]


def test_table_labels_show_object_then_full_table_name(widget_runtime, monkeypatch):
    """Store names are separate; dataset labels contain schema and table only."""
    rows = [dict(widget_runtime["catalogue"][0]), {**widget_runtime["catalogue"][0],
            "table_id": "audit-orders", "layer": "Gold", "schema_name": "audit"}]
    monkeypatch.setattr(module.contracts, "list_contract_governance_state", lambda **kw: {
        "tables": rows, "contracts": [widget_runtime["contract"]]})
    controls = module.widget_data_contract()["_controls"]
    controls["workspace_select"].value = "dev"
    controls["store_select"].value = "Silver"
    assert dict((value, label) for label, value in controls["table"].options)["orders"] == "sales.orders"
    controls["store_select"].value = "Gold"
    assert dict((value, label) for label, value in controls["table"].options)["audit-orders"] == "audit.orders"


@pytest.mark.parametrize('strategy', ['append_all', 'append_new_only'])
def test_processing_is_not_authored_or_saved_in_contract(widget_runtime, strategy):
    """Processing controls and payloads belong to Engineering pipelines."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    assert {"load_strategy", "key_columns", "watermark_column", "processing_parameters"}.isdisjoint(controls)
    state["save_data_contract"](return_to_selector_after=False)
    assert "processing" not in json.loads(widget_runtime["contract"]["contract_payload_json"])["table"]


def test_manifest_view_exposes_exact_canonical_dictionary_and_escapes_html():
    """Human review and notebook variables share an escaped canonical object."""
    payload = {
        "contract": {"contract_id": "contract-1", "contract_version": 2, "status": "frozen"},
        "table": {"schema_name": "<demo>", "table_name": "orders", "columns": [], "processing": {}},
        "enrichment": {"table": [], "columns": []}, "guardrails": [],
    }
    rendered = module._manifest_html(payload)
    assert module.DATA_CONTRACT_MANIFEST is payload
    assert json.loads(module.DATA_CONTRACT_MANIFEST_JSON) == payload
    assert "Exact JSON manifest" in rendered
    assert "&lt;demo&gt;" in rendered
    assert "<demo>" not in rendered


def test_profile_context_renders_compact_datatype_aware_evidence():
    """Profile statistics and optional frequencies render as compact escaped text."""
    numeric = module._profile_html({
        "kind": "profile",
        "profile": {
            "data_type": "double", "row_count": 120, "null_count": 0,
            "null_percent": 0.0, "distinct_count": 100, "distinct_percent": 83.333,
            "mean_value": 237.42, "stddev_value": 281.16,
            "min_value": "29.9", "percentile_25_value": 89.0,
            "median_value": 149.0, "percentile_75_value": 399.0, "max_value": "1299.0",
        },
        "values": [{"value": "<Ready>", "count": 15, "percent": 12.5}],
    })
    assert "Row count: <b>120</b>" in numeric
    assert "Distinct count: <b>100</b>" in numeric
    assert "Distinct percent: <b>83.333%</b>" in numeric
    assert "Null count: <b>0</b>" in numeric
    assert "Null percent: <b>0%</b>" in numeric
    assert "Min value: <b>29.9</b>" in numeric
    assert "Max value: <b>1299.0</b>" in numeric
    assert "Median value: <b>149</b>" in numeric
    assert "Percentile 25 value: <b>89</b>" in numeric
    assert "Percentile 75 value: <b>399</b>" in numeric
    assert "Mean value: <b>237.42</b>" in numeric
    assert "Stddev value: <b>281.16</b>" in numeric
    assert "Value: <b>&lt;Ready&gt;</b>" in numeric
    assert "Count: <b>15</b>" in numeric
    assert "Percent: <b>12.5%</b>" in numeric
    assert "<b>Row count</b>" not in numeric

    high_cardinality = module._profile_html({
        "kind": "profile",
        "profile": {
            "data_type": "string", "row_count": 120, "null_percent": 0.0,
            "distinct_count": 120, "distinct_percent": 100.0,
        },
        "values": [],
    })
    assert "Shared sample unavailable" in high_cardinality
    assert "value frequency profiling was skipped" not in high_cardinality
    assert "Not yet profiled" in module._profile_html({"kind": "unavailable"})


def test_shared_layout_and_existing_state_hydrate(widget_runtime):
    """The unified page uses shared layout primitives and hydrates all main editors."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    assert "fabricops-form" in controls["page"]._dom_classes
    assert tuple(controls["top_nav"].options) == (
        "Table", "Columns", "Data Quality", "Review", "Logs"
    )
    assert controls["workspace"].layout.grid_template_columns == "minmax(0, 1fr)"
    assert len(controls["workspace"].children) == 2
    assert controls["table"].value == "orders"
    assert controls["contract"].value == "1"
    assert controls["table_description"].value == "Orders table"
    assert controls["table_classification"].value == "Confidential"
    assert controls["column_description"].value == "Order identifier"
    assert controls["column_classification"].value == "Confidential"
    assert controls["required"].value is True
    assert controls["table_guardrails"]["freshness"]["enabled"].value is True
    assert "source_drift" not in controls["table_guardrails"]
    assert controls["sensitive_enabled"].value is True
    assert controls["business_saved"].value == "__new_rule__"
    assert controls["row_key_columns"].value == ()
    assert controls["business_enabled"].description == "Enabled"
    assert controls["business_block"].description == "On failure"
    table_summary = controls["left_pane"].children[0].children[0].value
    assert "Scheduled refresh" not in table_summary


def test_existing_grain_hydrates_row_key(widget_runtime):
    """Grain owns its selected key and policy independently of DQ."""
    widget_runtime["guardrails"].append({
        "guardrail_rule_id": "grain", "guardrail_version": 1, "guardrail_type": "grain",
        "column_id": "", "rule_type": "uniqueness", "rule_parameters_json": '{"columns":["column_0","column_1"]}',
        "action": "Warn", "is_active": True, "contract_id": "contract-orders", "contract_version": 1, "workspace_id": "dev",
    })
    controls = widget_runtime["open"]()["_controls"]
    assert tuple(controls["row_key_columns"].value) == ("column_0", "column_1")
    assert controls["grain_enabled"].value is True
    assert controls["grain_policy"].value == "Warn"


def test_grain_changes_reuse_one_rule_and_never_enable_implicitly(widget_runtime):
    """Description and key edits retain inactive metadata until explicit enablement."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["table_grain"].value = "One row per key combination"
    assert not any(r.get("guardrail_type") == "grain" for r in state["current"]["guardrails"])
    controls["row_key_columns"].value = ("column_0",)
    def grains():
        return [r for r in state["current"]["guardrails"] if r.get("guardrail_type") == "grain"]
    assert len(grains()) == 1
    rule_id = grains()[0]["guardrail_rule_id"]
    assert grains()[0]["is_active"] is False
    read_summary = _sidebar_text(controls["sidebar_groups"]["read"])
    assert "GRAIN — Uniqueness · column_0 · Not enforced" in read_summary
    assert "State:</b> Not enforced" in read_summary
    assert "Turn on Enforce Grain" in read_summary
    controls["grain_enabled"].value = True
    assert controls["grain_policy"].value == "Block"
    read_summary = _sidebar_text(controls["sidebar_groups"]["read"])
    assert "GRAIN — Uniqueness · column_0 · Block" in read_summary
    assert "State:</b> Enabled" in read_summary
    assert "Turn on Enforce Grain" not in read_summary
    controls["grain_policy"].value = "Warn"
    controls["row_key_columns"].value = ("column_0", "column_1")
    controls["grain_enabled"].value = False
    assert len(grains()) == 1
    assert grains()[0]["guardrail_rule_id"] == rule_id
    assert json.loads(grains()[0]["rule_parameters_json"]) == {"columns": ["column_0", "column_1"]}
    controls["save_data_contract"].click()
    reopened_state = widget_runtime["open"]()
    reopened = reopened_state["_controls"]
    assert reopened["grain_enabled"].value is False
    assert reopened["grain_policy"].value == "Warn"
    assert reopened["row_key_columns"].value == ("column_0", "column_1")
    assert reopened["table_grain"].value == "One row per key combination"
    reopened["grain_enabled"].value = True
    assert reopened["grain_policy"].value == "Block"
    assert not any(r.get("guardrail_type") == "data_quality" and r.get("rule_type") == "uniqueness" for r in reopened_state["current"]["guardrails"])


def test_general_table_uniqueness_is_not_reinterpreted_as_grain(widget_runtime):
    """Existing DQ rules retain their ownership; no compatibility migration is inferred."""
    for rule_id, columns in (("dq-key-a", ["column_0"]), ("dq-key-b", ["column_1"])):
        widget_runtime["guardrails"].append({
            "guardrail_rule_id": rule_id, "guardrail_version": 1, "guardrail_type": "data_quality",
            "column_id": "", "rule_type": "uniqueness", "rule_parameters_json": json.dumps({"columns": columns}),
            "action": "Block", "is_active": True, "contract_id": "contract-orders", "contract_version": 1, "workspace_id": "dev",
        })
    state = widget_runtime["open"]()
    controls = state["_controls"]
    assert controls["row_key_columns"].value == ()
    assert controls["grain_enabled"].value is False
    controls["row_key_columns"].value = ("column_0", "column_1")
    assert len([r for r in state["current"]["guardrails"] if r.get("rule_type") == "uniqueness" and r.get("guardrail_type") == "data_quality"]) == 2


def test_reviewed_fields_round_trip_after_save_and_reopen(widget_runtime):
    """Saved governance choices hydrate without relying on the old widget instance."""
    widget_runtime["catalogue"][0]["store_type"] = "Warehouse"
    _use_text_identifier(widget_runtime)
    state = widget_runtime["open"]()
    controls = state["_controls"]

    controls["table_description"].value = "Persisted orders"
    controls["table_classification"].value = "Restricted"
    controls["table_grain"].value = "One row per order"
    controls["row_key_columns"].value = ("column_0",)
    controls["grain_enabled"].value = True

    freshness = controls["table_guardrails"]["freshness"]
    freshness["enabled"].value = True
    freshness["block"].value = False
    freshness["parameters"][1].value = "2"
    freshness["parameters"][2].value = "hours"

    controls["column_select"].value = "col-0"
    controls["column_description"].value = "Persisted identifier"
    controls["column_classification"].value = "Restricted"
    controls["required"].value = True
    controls["pii_type"].value = "direct"
    controls["pii_reason"].value = "Identifies an order"
    controls["sensitive_treatment"].value = "mask"
    controls["mask_start"].value = "1"
    controls["mask_end"].value = "2"
    controls["mask_character"].value = "#"
    controls["sensitive_enabled"].value = True

    completeness = controls["dq_family_controls"]["completeness"]
    completeness["enabled"].value = True
    completeness["block"].value = True
    completeness["parameters"][0].value = "5"
    completeness["parameters"][1].value = True

    controls["save_data_contract"].click()
    assert widget_runtime["calls"]["draft"]
    assert not any(
        rule["guardrail_type"] == "source_drift"
        for rule in widget_runtime["calls"]["guardrails"][-1]
    )

    reopened = widget_runtime["open"]()
    hydrated = reopened["_controls"]
    assert hydrated["table_description"].value == "Persisted orders"
    assert hydrated["table_classification"].value == "Confidential"
    assert hydrated["table_grain"].value == "One row per order"
    assert tuple(hydrated["row_key_columns"].value) == ("column_0",)
    assert hydrated["grain_enabled"].value is True

    reopened_freshness = hydrated["table_guardrails"]["freshness"]
    assert reopened_freshness["enabled"].value is True
    assert reopened_freshness["block"].value is False
    assert reopened_freshness["parameters"][0].value == "metadata"
    assert reopened_freshness["parameters"][1].value == "2.0"

    assert "source_drift" not in hydrated["table_guardrails"]

    hydrated["column_select"].value = "col-0"
    assert hydrated["column_description"].value == "Persisted identifier"
    assert hydrated["column_classification"].value == "Restricted"
    assert hydrated["required"].value is True
    assert hydrated["pii_type"].value == "direct"
    assert hydrated["pii_reason"].value == "Identifies an order"
    assert hydrated["sensitive_treatment"].value == "mask"
    assert hydrated["mask_start"].value == "1"
    assert hydrated["mask_end"].value == "2"
    assert hydrated["mask_character"].value == "#"
    assert hydrated["sensitive_enabled"].value is True
    assert "sensitive_block" not in hydrated

    reopened_completeness = hydrated["dq_family_controls"]["completeness"]
    assert reopened_completeness["enabled"].value is True
    assert reopened_completeness["block"].value is True
    assert reopened_completeness["parameters"][0].value == "5.0"
    assert reopened_completeness["parameters"][1].value is True


def test_sidebar_navigation_switches_content_and_retains_identity(widget_runtime):
    """Keep top navigation separate from the widened sidebar and editor pane."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    left_pane, right_column = controls["workspace"].children
    assert left_pane is controls["left_pane"]
    assert right_column.children == (controls["contract_nav_row"], controls["right_pane"])
    assert controls["contract_nav_row"] not in controls["editor_shell"].children

    for label in ("Table", "Columns", "Review"):
        controls["top_nav"].value = label
        assert len(controls["left_pane"].children) > 0
        assert len(controls["right_pane"].children) > 0

    controls["top_nav"].value = "Table"
    table_context = controls["left_pane"].children[0]
    assert "v1 · DRAFT" in table_context.children[0].value
    assert controls["table_context"].selected_index is None
    controls["table_context"].selected_index = 0
    table_summary = controls["table_context"].children[0].value
    assert "Latest profile" in table_summary
    assert "Workspace</div>" not in table_summary
    assert "Development" not in table_summary
    assert "Fabric object" in table_summary
    assert "Curated Lakehouse" in table_summary
    assert "Full table name" not in table_summary
    assert "sales.orders" not in table_summary
    assert "Unknown workspace · 02_pipeline" in table_summary
    assert "voyce@example.com · 26 Sep 2026, 02:45" in table_summary
    assert "Pipeline usage" in table_summary
    assert "1 write · 2 reads" in table_summary
    assert "View pipeline participation" in table_summary
    assert "class='fabricops-participation-table'" in table_summary
    assert "title='04_reporting'" in table_summary
    assert ">Workspace</th>" in table_summary
    assert ">Pipeline</th>" in table_summary
    assert ">Role</th>" in table_summary
    assert ">Run ID</th>" in table_summary
    assert ">Operation status</th>" in table_summary
    assert ">Publication status</th>" in table_summary
    assert ">Write</td>" in table_summary
    assert ">Read</td>" in table_summary
    assert "04_reporting" in table_summary
    assert "Classification" not in table_summary
    assert "Grain" not in table_summary
    assert "Row Key" not in table_summary
    assert "Scheduled refresh" not in table_summary
    assert controls["guardrail_disclosure"].selected_index is None
    assert controls["guardrail_disclosure"] not in controls["left_pane"].children
    page_style = controls["page"].fabricops_page_header_copy.value
    assert ".fabricops-participation-table th" in page_style
    assert "white-space:nowrap; overflow-wrap:normal" in page_style
    assert "Expected source refresh" not in table_summary
    assert "table_save" not in controls
    table_sections = controls["right_pane"].children[1:]
    assert [section.children[0].value for section in table_sections[:4]] == [
        "<div class=\"fabricops-section-heading\">Grain &amp; Row Key</div>",
        "<div class=\"fabricops-section-heading\">Table definition</div>",
        "<div class=\"fabricops-section-heading\">Data Sensitivity Assessment</div>",
        "<div class=\"fabricops-section-heading\">Freshness</div>",
    ]

    grain_section = controls["right_pane"].children[1]
    grain_controls = grain_section.children[1]
    assert grain_controls.children == (controls["grain_enabled"], controls["grain_policy"])
    assert "fabricops-grain-controls" in grain_controls._dom_classes
    assert grain_controls.layout.align_items == "flex-end"
    assert grain_controls.layout.flex_flow == "row wrap"
    assert controls["grain_policy"].layout.width == "220px"
    page_style = controls["page"].fabricops_page_header_copy.value
    assert ".fabricops-grain-controls > .fabricops-grain-policy" in page_style
    assert "width:220px !important" in page_style
    assert len(grain_section.children[3].children) == 2
    assert controls["table_grain"].layout.max_width == "560px"

    controls["top_nav"].value = "Columns"
    assert controls["column_search"] in controls["right_pane"].children
    assert controls["dq_panel"] not in controls["right_pane"].children
    assert list(controls["dq_family_controls"]) == [
        "completeness", "uniqueness", "value_set", "range",
    ]
    assert "pattern" not in controls["dq_family_controls"]
    assert any(
        "Pattern · column_0" in label
        for label, _value in controls["business_saved"].options
    )
    assert "save_column" not in controls
    assert "save_dq" not in controls

    assert "Data Quality" in tuple(controls["top_nav"].options)
    controls["top_nav"].value = "Review"
    assert controls["left_pane"].children[0] is table_context
    review_sections = controls["right_pane"].children
    assert any(controls["guardrail_disclosure"] in getattr(section, "children", ()) for section in review_sections)
    assert controls["guardrail_disclosure"] not in controls["left_pane"].children
    assert "Column definitions" in controls["manifest_preview"].value
    assert "Guardrails" in controls["manifest_preview"].value
    assert "<b>Table</b>" in controls["manifest_preview"].value
    assert "<b>Columns</b>" in controls["manifest_preview"].value
    assert "<b>DQ Rules</b>" in controls["manifest_preview"].value


@pytest.mark.parametrize("schedule", [
    None, {"status": "uncaptured", "schedules": []},
    {"status": "unavailable", "schedules": []},
    {"status": "not_configured", "schedules": []},
    {"status": "configured", "schedules": [{"frequency": "daily", "times": ["08:00"]}]},
    "invalid schedule metadata",
])
def test_schedule_does_not_affect_authoring_save_or_freeze(widget_runtime, monkeypatch, schedule):
    """Governance ignores operational schedule metadata while retaining Freshness."""
    from fabricops_kit.data_contract import scheduled_refresh

    def fail_discovery(**kwargs):
        raise AssertionError("Contract authoring must not discover schedules")

    monkeypatch.setattr(scheduled_refresh, "discover_scheduled_refresh", fail_discovery)
    widget_runtime["catalogue"][0]["scheduled_refresh_json"] = schedule
    state = widget_runtime["open"]()
    controls = state["_controls"]
    summary = controls["left_pane"].children[0].children[0].value
    assert "Scheduled refresh" not in summary
    assert "scheduled_refresh" not in state
    assert controls["table_guardrails"]["freshness"]["enabled"].value is True
    before = next(rule for rule in state["manifest"]["guardrails"] if rule["guardrail_type"] == "freshness")
    controls["table_description"].value = "Still governed"
    controls["save_data_contract"].click()
    saved = widget_runtime["calls"]["draft"][-1]
    assert "scheduled_refresh" not in saved["table"]
    after = next(rule for rule in saved["guardrails"] if rule["guardrail_type"] == "freshness")
    assert after == before
    state["select"]("orders", 1)
    controls = state["_controls"]
    controls["top_nav"].value = "Review"
    state["freeze"]()
    assert widget_runtime["calls"]["freeze"] == 1, state["message"]
    assert widget_runtime["catalogue"][0]["scheduled_refresh_json"] == schedule


def test_profile_context_is_lazy_and_cached_per_table_and_column(widget_runtime):
    """Profile evidence loads only when Columns is opened, then reuses the per-column cache."""
    state = widget_runtime["open"]()
    controls = state["_controls"]

    assert widget_runtime["calls"]["profiles"] == []

    controls["top_nav"].value = "Columns"
    assert widget_runtime["calls"]["profiles"].count("col-0") == 1

    controls["column_select"].value = "col-1"
    assert widget_runtime["calls"]["profiles"].count("col-1") == 1

    controls["column_select"].value = "col-0"
    assert widget_runtime["calls"]["profiles"].count("col-0") == 1

    state["load_profile_context"]("col-0")
    assert widget_runtime["calls"]["profiles"].count("col-0") == 1
    assert ("dev", "orders", "col-0") in state["_profile_cache"]


def test_column_selection_reuses_one_editor_and_refreshes_profile(widget_runtime):
    """Large schemas scroll inside the list only and rehydrate a single editor."""
    widget_runtime["catalogue"][:] = _catalogue_rows(250)
    _capture_fixture_columns(widget_runtime)
    state = widget_runtime["open"]()
    controls = state["_controls"]
    editor_identity = id(controls["column_description"])
    controls["column_select"].value = "col-249"
    assert id(controls["column_description"]) == editor_identity
    assert "column_249" in controls["column_context"].value
    assert widget_runtime["calls"]["profiles"] == []
    controls["top_nav"].value = "Columns"
    assert "col-249" in controls["profile_context"].value
    assert widget_runtime["calls"]["profiles"][-1] == "col-249"
    assert controls["column_select"] in controls["right_pane"].children
    assert controls["column_search"] in controls["right_pane"].children
    assert controls["workspace"].layout.grid_template_columns == "minmax(0, 1fr)"
    assert controls["column_select"].layout.height == "180px"
    assert controls["column_select"].layout.min_height == "130px"
    assert controls["column_select"].layout.flex == "0 0 auto"
    assert controls["column_select"].layout.max_height == "180px"
    assert "fabricops-contract-list" in controls["column_select"]._dom_classes


def test_column_without_dq_rule_resets_editor_instead_of_leaking_prior_rule(widget_runtime):
    """Selecting an unconfigured column must not retain another column's DQ values."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    families = controls["dq_family_controls"]
    assert controls["dq_completeness_failure"].value == "0"
    assert families["completeness"]["block"].value is True

    controls["column_select"].value = "col-1"

    assert controls["dq_completeness_failure"].value == "0"
    assert families["completeness"]["block"].value is False


def test_unsaved_column_edits_survive_an_unrelated_save_rerender(widget_runtime):
    """Per-column drafts live in widget state rather than one disposable render closure."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["column_select"].value = "col-1"
    controls["column_description"].value = "Unsaved local description"
    controls["column_select"].value = "col-0"

    controls["table_description"].value = "Saved table description"
    state["_controls"]["column_select"].value = "col-1"

    assert state["_controls"]["column_description"].value == "Unsaved local description"


def test_final_save_returns_to_selector_after_persisting_canonical_draft(widget_runtime):
    """Save and exit persists staged state and returns to the table selector."""
    state = widget_runtime["open"]()
    controls = state["_controls"]

    controls["column_description"].value = "Older local draft"
    controls["column_select"].value = "col-1"
    controls["column_select"].value = "col-0"
    controls["column_description"].value = "Canonical saved description"
    controls["pii_reason"].value = "Existing sensitive policy remains reviewed."

    assert widget_runtime["calls"]["enrichment"] == []
    assert state["dirty"] is True

    state["_controls"]["save_data_contract"].click()
    assert widget_runtime["calls"]["enrichment"]
    assert state["dirty"] is False
    assert state["current"] is None
    assert state["_controls"]["selector_panel"].layout.display != "none"
    assert state["_controls"]["editor_shell"].layout.display == "none"
    assert "draft saved" in state["message"]


def test_live_edits_stage_without_writes_until_final_save(widget_runtime):
    """Table and column edits stage locally; Review save persists once."""
    state = widget_runtime["open"]()
    controls = state["_controls"]

    controls["table_description"].value = "Governed orders"
    controls["column_description"].value = "Canonical ID"
    controls["required"].value = False

    assert widget_runtime["calls"]["enrichment"] == []
    assert widget_runtime["calls"]["guardrails"] == []
    assert state["dirty"] is True

    controls["save_data_contract"].click()

    assert len(widget_runtime["calls"]["enrichment"]) == 1
    assert len(widget_runtime["calls"]["guardrails"]) == 1
    assert any(
        record.get("value") == "Governed orders"
        for record in widget_runtime["calls"]["enrichment"][0]
    )
    assert any(
        module._parameters(record).get("required_columns") == []
        for record in widget_runtime["calls"]["guardrails"][0]
        if record.get("guardrail_type") == "schema"
    )
    assert state["dirty"] is False
    assert "draft saved" in state["message"]


def test_table_and_column_edits_stage_without_intermediate_actions(widget_runtime):
    """Table and column edits update session state without partial persistence."""
    state = widget_runtime["open"]()
    controls = state["_controls"]

    controls["table_description"].value = "Unified table save"
    controls["column_description"].value = "Unified column save"
    controls["pii_reason"].value = "Direct identifier for a person."

    assert widget_runtime["calls"]["enrichment"] == []
    assert widget_runtime["calls"]["guardrails"] == []
    assert state["_pending_enrichment"]
    assert state["_pending_guardrails"]

    controls["save_data_contract"].click()
    assert len(widget_runtime["calls"]["enrichment"]) == 1
    assert len(widget_runtime["calls"]["guardrails"]) == 1


def test_discard_changes_restores_canonical_state_without_writes(widget_runtime):
    """Discard confirmation can be cancelled before clearing staged changes."""
    state = widget_runtime["open"]()
    controls = state["_controls"]

    controls["table_description"].value = "Unsaved table change"
    assert state["dirty"] is True
    assert widget_runtime["calls"]["enrichment"] == []

    controls["discard_data_contract"].click()
    assert controls["discard_data_contract_confirm"].layout.display == ""
    assert state["dirty"] is True

    controls["cancel_discard_data_contract"].click()
    assert controls["discard_data_contract_confirm"].layout.display == "none"
    assert state["dirty"] is True
    assert controls["table_description"].value == "Unsaved table change"
    assert "Discard cancelled" in state["message"]

    controls["discard_data_contract"].click()
    controls["confirm_discard_data_contract"].click()
    assert state["dirty"] is False
    assert widget_runtime["calls"]["enrichment"] == []
    assert widget_runtime["calls"]["guardrails"] == []
    assert state["current"] is None
    assert controls["selector_panel"].layout.display == ""
    assert controls["editor_shell"].layout.display == "none"
    assert "discarded" in state["message"]


@pytest.mark.parametrize(
    "tab", ["Table", "Columns", "Data Quality", "Review", "Logs"]
)
def test_sidebar_saves_and_clears_from_every_section(
    widget_runtime, monkeypatch, tab
):
    """One sidebar persists the complete staged draft from every authoring section."""
    state, _captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    controls["top_nav"].value = tab
    controls["table_description"].value = f"Saved from {tab}"

    assert controls["sidebar_actions"] in controls["left_pane"].children[0].children
    assert controls["sidebar_actions"].layout.display == ""
    controls["save_data_contract"].click()

    saved_description = next(
        item for item in widget_runtime["calls"]["draft"][-1]["enrichment"]["table"]
        if item["enrichment_type"] == "Description"
    )
    assert saved_description["value"] == f"Saved from {tab}"
    assert state["current"] is None
    assert controls["selector_panel"].layout.display == ""
    assert controls["editor_shell"].layout.display == "none"


@pytest.mark.parametrize(
    "tab", ["Table", "Columns", "Data Quality", "Review", "Logs"]
)
def test_sidebar_preserves_state_when_save_fails(
    widget_runtime, monkeypatch, tab
):
    """A failed save remains in the editor with all staged changes intact."""
    state, _captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    controls["top_nav"].value = tab
    controls["table_description"].value = f"Unsaved from {tab}"

    def fail_save(**_kwargs):
        raise RuntimeError("Metadata store unavailable; retry the save.")

    monkeypatch.setattr(module.contracts, "save_contract_draft", fail_save)
    controls["save_data_contract"].click()

    assert state["current"] is not None
    assert state["dirty"] is True
    assert controls["table_description"].value == f"Unsaved from {tab}"
    assert controls["selector_panel"].layout.display == "none"
    assert controls["editor_shell"].layout.display == ""
    assert "Metadata store unavailable; retry the save." in state["message"]


@pytest.mark.parametrize(
    "tab", ["Table", "Columns", "Data Quality", "Review", "Logs"]
)
def test_shared_footer_discards_and_clears_from_every_tab(
    widget_runtime, monkeypatch, tab
):
    """Confirmed discard clears only staged state from every authoring tab."""
    persisted = widget_runtime["contract"]["contract_payload_json"]
    state, _captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    controls["top_nav"].value = tab
    controls["table_description"].value = f"Discarded from {tab}"

    controls["discard_data_contract"].click()
    assert controls["discard_data_contract_confirm"].layout.display == ""
    controls["cancel_discard_data_contract"].click()
    assert state["dirty"] is True
    assert controls["table_description"].value == f"Discarded from {tab}"

    controls["discard_data_contract"].click()
    controls["confirm_discard_data_contract"].click()

    assert widget_runtime["contract"]["contract_payload_json"] == persisted
    assert widget_runtime["calls"]["draft"] == []
    assert state["current"] is None
    assert controls["selector_panel"].layout.display == ""
    assert controls["editor_shell"].layout.display == "none"


def test_guardrail_edits_stage_then_final_save_persists(widget_runtime):
    """Guardrail editors stage normalized records and persist them only at final save."""
    state = widget_runtime["open"]()
    controls = state["_controls"]

    controls["table_guardrails"]["freshness"]["block"].value = False

    controls["sensitive_enabled"].value = True
    controls["sensitive_treatment"].value = "tokenize"
    controls["pii_reason"].value = "The identifier directly associates an order with a person."

    controls["dq_blank_missing"].value = True

    assert widget_runtime["calls"]["guardrails"] == []
    assert state["_pending_guardrails"]

    controls["save_data_contract"].click()
    saved = widget_runtime["calls"]["guardrails"][-1]

    by_type = {record["guardrail_type"] for record in saved}
    assert {"freshness", "sensitive_data", "data_quality"} <= by_type
    assert "source_drift" not in by_type
    assert any(
        record["rule_type"] == "completeness"
        and module._parameters(record)["treat_blank_as_missing"] is True
        for record in saved
    )

def _enable_ai(widget_runtime, monkeypatch, *, captures=None):
    """Enable deterministic AI responses for widget interaction tests."""
    widget_runtime["ai_enrichment"]["enabled"] = True
    captures = captures if captures is not None else {"enrichment": [], "grain": []}

    def enrichment(context, **_kwargs):
        captures["enrichment"].append(context)
        level = context["metadata_level"]
        return {"Description": f"Suggested {level} description"}

    def grain(context, **_kwargs):
        captures["grain"].append(context)
        candidates = context.get("profile_key_candidates") or []
        key_columns = list(candidates[0].get("columns", [])) if candidates else ["column_0"]
        return {
            "grain": "One row represents a single order line.",
            "key_columns": key_columns,
            "rationale": "Grounded in Engineering profile evidence.",
        }

    monkeypatch.setattr(module, "suggest_enrichment", enrichment)
    monkeypatch.setattr(module, "suggest_grain_key", grain)
    return captures


def _generate_initial_suggestions(widget_runtime, monkeypatch, *, captures=None):
    """Open manually, then explicitly request initial suggestions for AI review tests."""
    captures = _enable_ai(widget_runtime, monkeypatch, captures=captures)
    state = widget_runtime["start"]()
    _choose_entry(state["_controls"])
    state["_controls"]["open"].click()
    controls = state["_controls"]
    controls["suggest_grain"].click()
    controls["rerun_column_description"].click()
    return state, captures


def test_sensitive_ai_is_disabled_by_configuration(widget_runtime):
    """AI-disabled authoring keeps every manual editor available."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    assert controls["sensitivity_assist"].disabled is True
    assert controls["column_description"].disabled is False
    assert "save_column_enrichment" not in controls
    assert all(not drafts for drafts in state["_column_drafts"].values())


def test_opening_and_navigation_never_generate_ai(widget_runtime, monkeypatch):
    """Opening, rendering, navigation and refresh cannot submit an AI request."""
    captures = _enable_ai(widget_runtime, monkeypatch)
    state = widget_runtime["start"]()
    controls = state["_controls"]
    assert controls["open"].description == "Open Data Contract"
    assert "open_with_ai" not in controls and "open_without_ai" not in controls
    _choose_entry(controls)
    controls["open"].click()
    assert state["current"] is not None
    assert widget_runtime["calls"]["profiles"] == []
    sidebar = controls["left_pane"].children
    for section in module._TABS:
        controls["top_nav"].value = section
        assert controls["left_pane"].children == sidebar
    controls["column_select"].value = "col-1"
    state["refresh_manifest"]()
    state["discard_data_contract"]()
    assert captures == {"enrichment": [], "grain": []}
    assert state["ai_usage"] == []
    assert not state["dirty"]


def test_data_contract_uses_bounded_desktop_workspace_and_natural_sections(
    widget_runtime, monkeypatch
):
    """Desktop panes scroll in place while section content and compact layouts flow naturally."""
    state, _captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    style = controls["page"].fabricops_page_header_copy.value

    assert controls["page"].layout.height == "auto"
    assert controls["page"].layout.overflow == "visible"
    assert "height:500px" not in style
    assert "max-height:500px" not in style
    assert "height:calc(100vh - 190px)" in style
    assert "position:relative; align-self:stretch" in style
    assert "flex-direction:row; flex-wrap:wrap" in style
    assert "align-items:stretch !important; overflow:hidden !important" not in module._CONTRACT_STYLE
    assert "overflow-y:auto !important" not in module._CONTRACT_STYLE
    assert "fabricops-contract-nav-row" in controls["contract_nav_row"]._dom_classes
    controls["top_nav"].value = "Data Quality"
    for panel in (controls["current_dq_rules_section"], controls["right_pane"].children[-2]):
        assert panel.layout.height == "auto"
        assert panel.layout.overflow == "visible"
    assert controls["business_saved"].rows <= 5
    assert controls["rule_workspace_body"].children == (controls["new_rule_editor"],)
    controls["creation_method"].value = "AI-assisted"
    assert controls["creation_body"].children == (controls["ai_rule_editor"],)
    assert controls["resolve_business_rule"] in controls["ai_rule_editor"].children[-1].children
    controls["business_saved"].value = "advanced"
    assert controls["rule_workspace_body"].children[0].children[0] is not None
    assert controls["apply_business_rule"] in controls["business_review_actions"].children[-1].children

    for control_name in (
        "row_key_columns",
        "column_select", "business_columns", "manual_batch_columns",
        "manual_key_columns",
    ):
        assert "fabricops-contract-list" in controls[control_name]._dom_classes
    assert controls["row_key_columns"].layout.max_height == "252px"
    assert controls["business_columns"].layout.max_height == "220px"
    assert controls["profile_context"].layout.height == "auto"
    assert controls["profile_context"].layout.overflow == "visible"


def test_technical_columns_are_excluded_from_contract_authoring(widget_runtime):
    """FabricOps-managed underscore columns stay out of governance authoring controls."""
    widget_runtime["catalogue"][0]["columns_json"].append({
        "column_id": "col-technical", "column_name": "_row_hash", "data_type": "string",
    })
    _capture_fixture_columns(widget_runtime)

    controls = widget_runtime["open"]()["_controls"]

    assert "_row_hash" not in [
        label.removesuffix(" *") for label, _value in controls["column_select"].options
    ]
    assert "_row_hash" not in controls["row_key_columns"].options
    assert "_row_hash" not in [
        value for _label, value in controls["business_columns"].options
    ]

    controls["top_nav"].value = "Review"
    exact_json = controls["right_pane"].children[-1].children[1]
    assert exact_json.layout.height == "auto"
    assert exact_json.layout.overflow == "visible"


def test_persistent_sidebar_owns_lifecycle_actions_in_every_section(widget_runtime, monkeypatch):
    """One sidebar keeps lifecycle actions and feedback visible across navigation."""
    state, _ = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    def contains(root, target):
        return root is target or any(contains(child, target) for child in getattr(root, "children", ()))
    for section in module._TABS:
        controls["top_nav"].value = section
        assert contains(controls["editor_shell"].children[0], controls["top_nav"])
        for key in ("save_data_contract", "discard_data_contract", "change_table", "status", "operation_progress"):
            assert contains(controls["left_pane"], controls[key])
            assert not contains(controls["right_pane"], controls[key])
    assert controls["sidebar_actions"] not in controls["editor_shell"].children
    assert "authoring_footer" not in controls


def test_missing_profiled_key_candidate_shows_no_suggestion_without_profile_fallback(
    widget_runtime,
):
    """Missing Engineering key evidence stays explicit and does not infer a fallback key."""
    state = widget_runtime["open"]()
    controls = state["_controls"]

    assert tuple(controls["row_key_columns"].value) == ()
    assert "No row key suggestion available from the latest profile" in (
        controls["grain_profile_evidence"].value
    )
    assert widget_runtime["calls"]["profiles"] == []


def test_ai_suggestions_use_schema_context_when_table_has_never_been_profiled(
    widget_runtime, monkeypatch,
):
    """AI authoring remains available with schema and metadata context alone."""
    monkeypatch.setattr(
        module.contracts, "get_column_profile_context",
        lambda **_kwargs: {"kind": "unavailable", "message": "Not yet profiled."},
    )

    state, captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]

    assert captures["grain"]
    assert captures["grain"][0]["table_name"] == "orders"
    assert [row["column_name"] for row in captures["grain"][0]["columns"]] == [
        "column_0", "column_1",
    ]
    assert all("row_count" not in row for row in captures["grain"][0]["columns"])
    assert captures["enrichment"][0]["column_name"] == "column_0"
    assert captures["enrichment"][0]["data_type"] == "long"
    assert captures["enrichment"][0]["profile_evidence"] == []
    assert "Suggested column description" in controls["column_description_ai"].value
    assert controls["column_description"].disabled is False


def test_profiled_key_candidate_preselects_row_key_and_feeds_grain_ai(widget_runtime, monkeypatch):
    """Consume Engineering key evidence without asking AI to choose the key."""
    widget_runtime["catalogue"][0]["profile_key_candidates_json"] = {
        "status": "resolved",
        "max_combination_width": 3,
        "candidates": [{
            "columns": ["column_0", "column_1"],
            "column_count": 2,
            "row_count": 120,
            "distinct_count": 120,
            "uniqueness_percent": 100.0,
            "null_count": 0,
        }],
    }
    state, captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]

    assert tuple(controls["row_key_columns"].value) == ("column_0", "column_1")
    assert captures["grain"][0]["profile_key_candidates"][0]["columns"] == [
        "column_0", "column_1"
    ]
    assert "Profile evidence" in controls["grain_profile_evidence"].value
    assert "Profiled row key" in controls["grain_ai"].value
    assert "<details" in controls["grain_ai"].value
    assert "Why this suggestion?" in controls["grain_ai"].value
    assert widget_runtime["calls"]["guardrails"] == []

    controls["save_data_contract"].click()
    saved_uniqueness = next(
        record for record in widget_runtime["calls"]["guardrails"][-1]
        if record.get("rule_type") == "uniqueness"
    )
    assert module._parameters(saved_uniqueness)["columns"] == ["column_0", "column_1"]


def test_grain_ai_updates_wording_without_overwriting_manual_row_key(widget_runtime, monkeypatch):
    """AI can suggest Grain wording, but Engineering/manual evidence owns the row key."""
    state, _captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]

    controls["row_key_columns"].value = ("column_1",)
    assert tuple(controls["row_key_columns"].value) == ("column_1",)
    table_context = controls["table_context"].children[0].value
    assert "Row Key" not in table_context
    assert "column_1" not in table_context

    controls["accept_grain"].click()
    assert controls["accept_grain"].description == "Use grain wording"
    assert controls["table_grain"].value == "One row represents a single order line."
    assert tuple(controls["row_key_columns"].value) == ("column_1",)
    assert controls["grain_enabled"].value is False
    assert "Turn on Enforce Grain" in state["message"]
    table_context = controls["table_context"].children[0].value
    assert "One row represents a single order line." not in table_context
    assert "column_1" not in table_context


def test_managed_grain_is_visible_in_dq_without_duplicate_authoring(widget_runtime):
    """Table controls own the managed DQ rule's columns and decision."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["row_key_columns"].value = ("column_0",)
    controls["grain_enabled"].value = True
    controls["top_nav"].value = "Data Quality"
    managed = controls["managed_grain"]
    assert "GRAIN — Uniqueness" in managed.value
    assert "column_0" in managed.value and "Block" in managed.value
    controls["grain_policy"].value = "Warn"
    assert "Warn" in managed.value
    grain_options = dict(controls["business_saved"].options)
    grain_label = next(label for label in grain_options if "GRAIN — Uniqueness" in label)
    assert "Locked" in grain_label and "column_0" in grain_label and "Warn" in grain_label
    controls["business_saved"].value = "__managed_grain__"
    assert controls["delete_business_rule"].disabled is True
    assert controls["delete_business_rule"].layout.display == "none"
    assert "cannot be edited or deleted" in controls["rule_workspace_body"].children[0].value
    assert controls["apply_business_rule"] not in controls["rule_workspace_body"].children
    controls["row_key_columns"].value = ("column_1",)
    assert any("column_1" in label and value == "__managed_grain__"
               for label, value in controls["business_saved"].options)
    assert controls["business_saved"].value == "__managed_grain__"
    controls["grain_enabled"].value = False
    grain_labels = dict(controls["business_saved"].options)
    assert any("GRAIN — Uniqueness" in label and "Not enforced" in label for label in grain_labels)
    assert controls["business_saved"].value == "__managed_grain__"


def test_business_rule_delete_requires_confirmation_and_stages_removal(
    widget_runtime, monkeypatch
):
    """Delete removes only the selected draft Business Rule after explicit confirmation."""
    state, _captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    controls["top_nav"].value = "Data Quality"

    controls["business_saved"].value = "advanced"
    assert controls["delete_business_rule"].disabled is False
    assert controls["delete_business_rule_confirm"].layout.display == "none"

    controls["delete_business_rule"].click()
    assert controls["delete_business_rule_confirm"].layout.display == ""
    assert any(
        row.get("guardrail_rule_id") == "advanced"
        for row in state["current"]["guardrails"]
    )

    controls["confirm_delete_business_rule"].click()

    assert controls["business_saved"].value == "__new_rule__"
    assert controls["rule_workspace_body"].children == (
        controls["new_rule_editor"],
    )
    assert controls["delete_business_rule"].disabled is True
    assert not any(
        row.get("guardrail_rule_id") == "advanced"
        for row in state["current"]["guardrails"]
    )
    assert state["dirty"] is True
    assert "DQ Rule deletion staged" in state["message"]

    controls["save_data_contract"].click()
    assert not any(
        row.get("guardrail_rule_id") == "advanced"
        for row in widget_runtime["calls"]["draft"][-1]["guardrails"]
    )


def test_table_description_ai_uses_grain_and_manual_classification(widget_runtime, monkeypatch):
    """Generate Description after Grain and use manual Classification as context."""
    widget_runtime["enrichment"][:] = [
        row for row in widget_runtime["enrichment"]
        if not (
            not row.get("column_id")
            and row.get("enrichment_type") in {"Description", "Grain"}
        )
    ]
    _state, captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    _state["_controls"]["rerun_table_description"].click()

    table_context = captures["enrichment"][-1]
    assert table_context["grain"] == "One row represents a single order line."
    assert table_context["classification"] == "Confidential"
    assert captures["grain"]


def test_ai_requests_report_progress_only_after_explicit_click(widget_runtime, monkeypatch):
    """Opening records its own timing; each requested suggestion has separate progress."""
    _enable_ai(widget_runtime, monkeypatch)
    state = widget_runtime["open"]()
    controls = state["_controls"]
    progress = []
    def enrichment(context, **kwargs):
        progress.append(controls["operation_progress"].value)
        return {"Description": "Requested description"}
    monkeypatch.setattr(module, "suggest_enrichment", enrichment)
    assert progress == []
    controls["rerun_table_description"].click()
    controls["rerun_column_description"].click()
    assert "Generating table description" in progress[0]
    assert "Generating column description" in progress[1]
    assert controls["open_progress"].value == ""
    assert any(t["operation"] == "Opening Data Contract…" for t in state["_operation_timings"])


def test_enabling_sensitive_treatment_does_not_automatically_lower_classification(widget_runtime):
    """Classification requires a reviewed policy decision instead of a one-rank downgrade."""
    controls = widget_runtime["open"]()["_controls"]
    controls["sensitive_enabled"].value = False
    controls["column_classification"].value = "Confidential"
    controls["pii_type"].value = "direct"
    controls["sensitive_enabled"].value = True
    assert controls["column_classification"].value == "Confidential"


def test_accept_actions_modify_only_their_owned_controls(widget_runtime, monkeypatch):
    """Description acceptance preserves unrelated fields."""
    state, _captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    controls["required"].value = False
    controls["dq_whitelist_values"].value = "keep-me"

    original_classification = controls["column_classification"].value
    controls["accept_column_description"].click()
    assert controls["column_description"].value == "Suggested column description"
    assert controls["column_classification"].value == original_classification
    assert controls["required"].value is False
    assert controls["dq_whitelist_values"].value == "keep-me"


def test_manual_description_change_marks_dependent_ai_stale_and_requests_rerun(
    widget_runtime, monkeypatch
):
    """Changing Description invalidates dependent AI advice without changing manual controls."""
    state, _captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    scope = next(iter(state["_ai_suggestions"]))
    column_id = str(controls["column_select"].value)

    controls["column_description"].value = "Edited business description"

    suggestions = state["_ai_suggestions"][scope]["columns"][column_id]
    assert suggestions["description"]["stale"] is True


def test_accepting_description_does_not_invalidate_matching_ai_context(
    widget_runtime, monkeypatch
):
    """Accepting the exact AI Description keeps dependent advice current."""
    state, _captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    scope = next(iter(state["_ai_suggestions"]))
    column_id = str(controls["column_select"].value)

    controls["accept_column_description"].click()

    suggestions = state["_ai_suggestions"][scope]["columns"][column_id]
    assert suggestions["description"]["stale"] is False


def test_description_rerun_failure_replaces_stale_success(widget_runtime, monkeypatch):
    """A recoverable Description failure replaces stale output and supports retry."""
    state, _captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    responses = iter([
        RuntimeError("temporary provider timeout"),
        {"Description": "Recovered suggestion"},
    ])

    def suggest(*_args, **_kwargs):
        response = next(responses)
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(module, "suggest_enrichment", suggest)

    controls["rerun_column_description"].click()

    assert "could not be generated" in controls["column_description_ai"].value
    assert "temporary provider timeout" in state["_ai_failure"]
    assert state["_ai_failure_category"] == "execution"
    assert controls["accept_column_description"].disabled is True
    assert controls["rerun_column_description"].disabled is False

    controls["rerun_column_description"].click()
    assert "Recovered suggestion" in controls["column_description_ai"].value
    assert controls["accept_column_description"].disabled is False
    assert state["message"] == "Column AI suggestion generated after retry."
    assert state["_ai_failure"] == ""
    assert state["_ai_failure_category"] == ""
    assert state["_ai_failure_diagnostic"] == {}


def test_provider_failure_shows_actionable_retry_and_retains_detail(widget_runtime, monkeypatch):
    """Provider errors remain retryable and expose their detail only in diagnostic state."""
    from fabricops_kit.widgets.enrichment_shared import AIProviderError

    state, _captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    monkeypatch.setattr(
        module, "suggest_enrichment",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AIProviderError("capacity limit for provider deployment")
        ),
    )

    controls["rerun_column_description"].click()

    assert "capacity or rate limit" in controls["column_description_ai"].value
    assert "capacity limit" not in controls["column_description_ai"].value
    assert "capacity limit" in state["_ai_failure"]
    assert state["_ai_failure_category"] == "provider"
    assert controls["rerun_column_description"].disabled is False
    assert controls["column_description"].disabled is False


@pytest.mark.parametrize("button, service, pane", [
    ("rerun_table_description", "suggest_enrichment", "table_description_ai"),
    ("rerun_column_description", "suggest_enrichment", "column_description_ai"),
    ("suggest_grain", "suggest_grain_key", "grain_ai"),
    ("resolve_business_rule", "suggest_business_rule", "business_proposal"),
])
def test_configuration_failure_disables_ai_and_keeps_manual_authoring(
    widget_runtime, monkeypatch, button, service, pane
):
    """Configuration failures disable AI while preserving diagnostics and manual editing."""
    state, captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    attempts = []
    failure = ModuleNotFoundError("No module named 'synapse.ml.spark.aifunc'")

    def unavailable(*_args, **_kwargs):
        attempts.append(service)
        raise failure

    monkeypatch.setattr(module, service, unavailable)
    controls[button].click()

    assert attempts == [service]
    assert str(failure) in state["_ai_failure"]
    assert state["_ai_failure_category"] == "configuration"
    assert "not configured" in controls[pane].value
    assert str(failure) not in controls[pane].value
    for name in (
        "rerun_table_description", "rerun_column_description",
        "suggest_grain", "resolve_business_rule",
    ):
        assert controls[name].disabled, name
        controls[name].click()
    assert attempts == [service]
    assert controls["column_description"].disabled is False
    controls["column_description"].value = "Manual description"
    assert not state["_validation_errors"]

    successful_calls = {name: len(values) for name, values in captures.items()}
    controls["column_select"].value = "col-1"
    assert attempts == [service]
    assert {name: len(values) for name, values in captures.items()} == successful_calls
    assert controls["rerun_column_description"].disabled
    assert "not configured" in controls["column_description_ai"].value


@pytest.mark.parametrize("failure_action", ["resolve_business_rule", "rerun_column_description"])
def test_unavailable_ai_clears_previous_business_generation_validation(
    widget_runtime, monkeypatch, failure_action
):
    """An earlier AI response error must not block manual saves after AI becomes unavailable."""
    state, _captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    failures = iter([ValueError("Invalid AI response"), ModuleNotFoundError("AI runtime missing")])

    def unavailable(*_args, **_kwargs):
        raise next(failures)

    monkeypatch.setattr(module, "suggest_business_rule", unavailable)
    controls["resolve_business_rule"].click()
    assert "business_rule_ai" in state["_validation_errors"]
    assert controls["resolve_business_rule"].disabled is False

    monkeypatch.setattr(module, "suggest_enrichment", unavailable)
    state["_validation_errors"]["business_rule"] = "Authored rule needs correction"
    controls[failure_action].click()
    assert controls["resolve_business_rule"].disabled
    assert "business_rule_ai" not in state["_validation_errors"]
    assert state["_validation_errors"]["business_rule"] == "Authored rule needs correction"
    state["_validation_errors"].pop("business_rule")
    controls["column_description"].value = "Manually authored description"
    controls["save_data_contract"].click()
    assert widget_runtime["calls"]["draft"]


def test_unavailable_ai_is_discovered_on_demand_and_never_blocks_opening(widget_runtime, monkeypatch):
    """A missing provider is discovered only on explicit generation; reopening stays manual."""
    captures = _enable_ai(widget_runtime, monkeypatch)
    attempts = []
    def unavailable(*args, **kwargs):
        attempts.append("grain")
        raise ModuleNotFoundError("No module named 'synapse.ml.spark.aifunc'")
    monkeypatch.setattr(module, "suggest_grain_key", unavailable)
    state = widget_runtime["open"]()
    controls = state["_controls"]
    assert attempts == []
    controls["suggest_grain"].click()
    assert attempts == ["grain"]
    assert not controls["open"].disabled
    assert controls["rerun_column_description"].disabled
    controls["change_table"].click()
    _choose_entry(controls)
    controls["open"].click()
    assert state["current"] is not None
    assert not controls["column_description"].disabled
    assert attempts == ["grain"]
    assert captures == {"enrichment": [], "grain": []}


def test_sensitive_pii_assessment_requires_reason_before_save(widget_runtime):
    """Do not silently discard a reviewed Direct or Indirect PII assessment."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["pii_type"].value = "indirect"
    controls["pii_reason"].value = ""
    before = len(widget_runtime["calls"]["guardrails"])


    assert len(widget_runtime["calls"]["guardrails"]) == before
    assert any(
        "Explain why this column is Direct or Indirect PII." in message
        for message in state["_validation_errors"].values()
    )
    controls["save_data_contract"].click()
    assert "Complete the current draft configuration before saving" in state["message"]


def test_assessment_preserves_existing_unsaved_column_draft(widget_runtime, monkeypatch):
    """Assessment reads unsaved descriptions and previews treatment without changing classifications."""
    widget_runtime["config"].governance_config.classification_levels["Highly Sensitive"] = "Custom top tier"
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["top_nav"].value = "Columns"
    controls["column_description"].value = "Unsaved description"
    controls["column_classification"].value = "Confidential"
    controls["table_classification"].value = "Highly Sensitive"
    calls = []

    def assess(profile_result, **kwargs):
        calls.append((profile_result, kwargs))
        return {
            "ai_status": "completed", "classification": "Confidential", "minimum_handling_classification": "Confidential",
            "scope": {"kind": "full_table"}, "human_review_required": False,
            "columns": [{"column_name": "column_0", "classification": "Confidential",
                         "assessment_method": "inherited", "human_review_required": False}],
            "limitations": [], "residual_risks": [], "dataset_findings": [],
            "recommended_treatments": [{"column_name": "column_0", "kind": "guardrail",
                                         "parameters": {"scope": "column", "treatment": "remove"}}],
        }

    monkeypatch.setattr(module, "assess_sensitivity_profile", assess)
    monkeypatch.setattr(module.shared, "sensitivity_review_editor", lambda widgets, *a, **k: {"container": widgets.HTML()})
    controls["run_assessment"].click()
    reference, request = calls[0]
    assert reference["assessment_reference"]["column_id"] == "col-0"
    assert request["column_definitions"]["column_0"]["description"] == "Unsaved description"
    assert "target_classification" not in request and "sensitive_linkage" not in request
    assert "use_ai" not in request
    assert "completed" in controls["sensitivity_output"].value
    assert controls["column_description"].value == "Unsaved description"
    assert controls["column_classification"].value == "Confidential"
    assert controls["table_classification"].value == "Highly Sensitive"
    assert widget_runtime["calls"]["draft"] == []
    controls["column_description"].value = "Revised unsaved description"
    assert controls["apply_treatment"].disabled
    controls["top_nav"].value = "Table"
    controls["run_assessment"].click()
    assert "column_id" not in calls[-1][0]["assessment_reference"]
    assert "sensitive_linkage" not in calls[-1][1]
    assert {"column_0", "column_1"} <= calls[-1][1]["column_definitions"].keys()
    assert controls["apply_treatment"].disabled
    controls["top_nav"].value = "Columns"
    controls["run_assessment"].click()
    controls["required"].value = False
    controls["apply_treatment"].click()
    assert controls["sensitive_treatment"].value == "remove"
    assert controls["column_classification"].value == "Confidential"
    assert controls["table_classification"].value == "Highly Sensitive"
    assert widget_runtime["calls"]["draft"] == []


def test_switching_columns_preserves_suggestions_and_drafts(widget_runtime, monkeypatch):
    """Lazy suggestions and user drafts survive bounded column navigation."""
    state, captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    controls["column_description"].value = "First draft"
    controls["column_select"].value = "col-1"
    controls["column_description"].value = "Second draft"
    controls["column_select"].value = "col-0"

    assert controls["column_description"].value == "First draft"
    assert set(next(iter(state["_ai_suggestions"].values()))["columns"]) == {"col-0"}
    calls_before = len(captures["enrichment"])
    controls["column_select"].value = "col-1"
    assert controls["column_description"].value == "Second draft"
    assert len(captures["enrichment"]) == calls_before
    assert controls["rerun_column_description"].description == "Generate"
    controls["rerun_column_description"].click()
    assert captures["enrichment"][-1]["column_name"] == "column_1"
    assert len(captures["enrichment"]) == calls_before + 1


def test_rerun_uses_current_editable_context_and_never_persists(widget_runtime, monkeypatch):
    """Explicit refresh reads unsaved Enrichment values without invoking save paths."""
    state, captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    controls["table_description"].value = "Current unsaved table description"
    controls["column_description"].value = "Current unsaved description"
    controls["column_classification"].value = "Restricted"
    controls["rerun_column_description"].click()

    assert captures["enrichment"][-1]["existing_description"] == "Current unsaved description"
    assert widget_runtime["calls"]["enrichment"] == []
    assert widget_runtime["calls"]["guardrails"] == []


def test_ai_failure_is_non_blocking(widget_runtime, monkeypatch):
    """Unavailable Fabric AI reports status while preserving manual authoring."""
    widget_runtime["ai_enrichment"]["enabled"] = True
    monkeypatch.setattr(
        module, "suggest_enrichment",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("AI Functions unavailable")),
    )
    monkeypatch.setattr(
        module, "suggest_grain_key",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("AI Functions unavailable")),
    )
    state = widget_runtime["start"]()
    assert all(not errors for errors in state["_ai_errors"].values())
    _choose_entry(state["_controls"])
    state["_controls"]["open"].click()
    controls = state["_controls"]
    assert controls["column_description"].disabled is False
    controls["column_description"].value = "Manual still works"
    assert widget_runtime["calls"]["enrichment"] == []
    assert state["_pending_enrichment"]
    controls["save_data_contract"].click()
    assert widget_runtime["calls"]["enrichment"]
    assert state["_ai_errors"]


def test_immutable_contract_does_not_run_authoring_ai(widget_runtime, monkeypatch):
    """Frozen review-only versions never invoke authoring AI."""
    widget_runtime["contract"]["status"] = "frozen"
    widget_runtime["ai_enrichment"]["enabled"] = True
    monkeypatch.setattr(
        module, "suggest_enrichment", lambda *_args, **_kwargs: pytest.fail("AI must not run")
    )
    monkeypatch.setattr(
        module, "assess_sensitivity_profile", lambda *_args, **_kwargs: pytest.fail("Assessment must not run")
    )
    state = widget_runtime["open"]()
    controls = state["_controls"]
    assert controls["sensitivity_assist"].disabled is True
    controls["top_nav"].value = "Data Quality"
    assert controls["business_parameters"].disabled is True
    assert controls["add_manual_rule"].disabled is True
    assert controls["apply_business_rule"].disabled is True
    assert controls["delete_business_rule"].disabled is True


def test_new_table_guardrails_require_and_save_canonical_parameters(widget_runtime):
    """A new Freshness rule stages live and blocks final save while incomplete."""
    widget_runtime["catalogue"][0]["store_type"] = "Warehouse"
    widget_runtime["guardrails"][:] = [
        rule for rule in widget_runtime["guardrails"]
        if rule["guardrail_type"] != "freshness"
    ]
    state = widget_runtime["open"]()
    freshness = state["_controls"]["table_guardrails"]["freshness"]
    freshness["enabled"].value = True
    before = len(widget_runtime["calls"]["guardrails"])
    assert len(widget_runtime["calls"]["guardrails"]) == before
    assert any(
        "could not convert string to float" in message
        for message in state["_validation_errors"].values()
    )

    freshness["parameters"][1].value = "6"
    freshness["parameters"][2].value = "hours"
    assert widget_runtime["calls"]["guardrails"] == []
    staged = next(
        record for records in state["_pending_guardrails"].values()
        for record in records.values()
        if record.get("guardrail_type") == "freshness"
    )
    assert module._parameters(staged) == {
        "evidence_method": "metadata", "evaluation_scope": "full_dataset",
        "maximum_age": 6.0,
        "maximum_age_unit": "hours",
    }

    state["_controls"]["save_data_contract"].click()
    assert widget_runtime["calls"]["guardrails"]


def test_disabled_guardrail_is_preserved_in_draft_json(widget_runtime):
    """Disabled Guardrails stay in the draft JSON so they can be re-enabled later."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    freshness = controls["table_guardrails"]["freshness"]

    freshness["enabled"].value = False
    controls["save_data_contract"].click()

    saved = widget_runtime["calls"]["draft"][-1]
    rule = next(
        item for item in saved["guardrails"]
        if item.get("guardrail_rule_id") == "fresh"
    )
    assert rule["is_active"] is False
    assert state["_controls"]["table_guardrails"]["freshness"]["enabled"].value is False


def test_invalid_dq_input_is_reported_in_status_without_persisting(widget_runtime):
    """Parameter conversion failures remain inside the widget error boundary."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    before = len(widget_runtime["calls"]["guardrails"])
    controls["dq_completeness_failure"].value = "not-a-number"


    assert len(widget_runtime["calls"]["guardrails"]) == before
    assert any(
        "could not convert string to float" in message
        for message in state["_validation_errors"].values()
    )


def test_pattern_is_owned_by_dq_rules_not_columns(widget_runtime):
    """Pattern remains a supported DQ Rule without exposing regex authoring in Columns."""
    state = widget_runtime["open"]()
    controls = state["_controls"]

    assert "pattern" not in controls["dq_family_controls"]
    assert "dq_pattern" not in controls
    pattern_options = [
        (label, value)
        for label, value in controls["business_saved"].options
        if "Pattern · column_0" in label
    ]
    assert len(pattern_options) == 1
    assert pattern_options[0][1] == "dq-pattern"


def test_review_sections_render_column_contract_table_with_profile_and_governance():
    """Render table guardrails, rich column rows, then Data Quality."""
    payload = {
        "table": {
            "table_name": "orders", "schema_name": "sales",
            "columns": [
                {
                    "column_id": "col-1", "column_name": "customer_id",
                    "data_type": "string",
                },
            ],
        },
        "contract": {"contract_version": 1, "status": "draft"},
        "enrichment": {
            "columns": [
                {
                    "column_id": "col-1", "enrichment_type": "Description",
                    "value": "Customer identifier",
                },
                {
                    "column_id": "col-1", "enrichment_type": "Classification",
                    "value": "Confidential",
                },
            ],
        },
        "guardrails": [
            {
                "guardrail_type": "schema", "rule_type": "required_columns", "column_id": "",
                "rule_parameters": {"required_columns": ["col-1"]},
            },
            {"guardrail_type": "freshness", "rule_type": "freshness", "column_id": ""},
            {
                "guardrail_type": "sensitive_data", "rule_type": "mask", "column_id": "col-1",
                "action": "Block",
                "rule_parameters": {
                    "pii_type": "direct", "treatment": "mask",
                    "preserve_start": 1, "preserve_end": 1,
                    "mask_character": "*",
                },
            },
            {
                "guardrail_type": "data_quality", "rule_type": "pattern", "column_id": "col-1",
                "action": "Warn", "rule_parameters": {"pattern": "^CUS-[0-9]+$"},
            },
            {"guardrail_type": "data_quality", "rule_type": "uniqueness", "column_id": ""},
            {"guardrail_type": "data_quality", "rule_type": "column_relationship", "column_id": ""},
            {"guardrail_type": "data_quality", "rule_type": "custom_expression", "column_id": ""},
        ],
    }
    profiles = {
        "col-1": {
            "row_count": 120, "null_count": 0, "null_percent": 0.0,
            "distinct_count": 120, "distinct_percent": 100.0,
            "min_value": "CUS-001", "max_value": "CUS-120",
            "example_values": ["CUS-042", "CUS-017"],
        },
    }

    sections = module._manifest_sections(payload, column_profiles=profiles)

    assert set(sections) == {"Review"}
    review = sections["Review"]
    assert review.index("<b>Column definitions</b>") < review.index("<b>Guardrails</b>")
    assert "<b>Column definitions</b> · 1 authoring columns" in review
    assert "<b>Guardrails</b> · 7 configured" in review
    assert ">Column</th>" in review
    assert ">Examples</th>" in review
    assert ">Datatype</th>" in review
    assert ">Required</th>" in review
    assert ">Sensitive</th>" in review
    assert ">Classification</th>" in review
    assert ">Description</th>" in review
    assert "CUS-042<br>CUS-017" in review
    assert "<th>Profile</th>" not in review
    assert "<th>Rules</th>" not in review
    assert "<b>Table</b>" in review
    assert "<b>Columns</b>" in review
    assert "<b>DQ Rules</b>" in review
    assert "Customer identifier" in review
    assert "Confidential" in review
    assert "Direct PII · Mask" in review
    assert "Partial mask; mask character: &#x27;*&#x27;; preserve start: 1; preserve end: 1" in review
    assert "Required" in review and ">Yes<" in review
    assert "required columns: customer_id" in review
    assert "required columns: col-1" not in review
    assert review.count("<b>Pattern</b>") == 1

    fallback = module._manifest_sections(
        payload,
        column_profiles={
            "col-1": {"min_value": "CUS-001", "max_value": "CUS-120"},
        },
    )["Review"]
    assert "CUS-001<br>CUS-120" not in fallback  # Aggregate extrema are not sample rows.


def test_manually_authored_dq_rule_appears_in_current_rules(widget_runtime):
    """Manual creation refreshes the shared current-rule list."""
    state = widget_runtime["open"]()
    controls = state["_controls"]

    controls["top_nav"].value = "Data Quality"
    controls["manual_rule_type"].value = "completeness"
    controls["manual_batch_columns"].value = ("column_0",)
    controls["add_manual_rule"].click()
    labels = [label for label, _value in controls["business_saved"].options]

    assert any("Completeness" in label and "column_0" in label for label in labels)
    assert "fabricops-dq-rule-list" in controls["business_saved"]._dom_classes
    assert controls["rule_workspace_body"].children[0].children[0] is not None
    assert controls["manual_batch_columns"].value == ()


def test_manual_batch_creation_stages_one_rule_per_selected_column(widget_runtime):
    """Supported single-column rules can be created across several columns at once."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["top_nav"].value = "Data Quality"
    controls["manual_rule_type"].value = "completeness"
    controls["manual_batch_columns"].value = ("column_0", "column_1")
    controls["manual_tolerance"].value = "1.5"
    controls["manual_block"].value = True

    assert controls["add_manual_rule"].description == "Add 2 DQ Rules"
    assert "<b>2 rules preview:</b>" in controls["manual_preview"].value
    controls["add_manual_rule"].click()

    staged = [
        record
        for records in state["_pending_guardrails"].values()
        for record in records.values()
        if record.get("rule_type") == "completeness"
    ]
    assert len(staged) == 2
    assert {record["column_id"] for record in staged} == {"col-0", "col-1"}
    assert {
        tuple(module._parameters(record)["columns"]) for record in staged
    } == {("column_0",), ("column_1",)}
    assert all(record["action"] == "Block" for record in staged)
    assert all(
        module._parameters(record)["maximum_missing_percent"] == 1.5
        for record in staged
    )
    assert "2 DQ Rules added" in state["message"]


def test_manual_uniqueness_can_apply_to_columns_together(widget_runtime):
    """Composite uniqueness remains a single rule with all selected columns."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["top_nav"].value = "Data Quality"
    controls["manual_rule_type"].value = "uniqueness"

    assert controls["manual_parameter_box"].children[:2] == (
        controls["manual_apply_mode"], controls["manual_batch_columns"],
    )
    controls["manual_apply_mode"].value = "together"
    controls["manual_batch_columns"].value = ("column_0", "column_1")
    assert controls["add_manual_rule"].description == "Add DQ Rule"
    controls["add_manual_rule"].click()

    staged = [
        record
        for records in state["_pending_guardrails"].values()
        for record in records.values()
        if record.get("rule_type") == "uniqueness"
    ]
    assert len(staged) == 1
    assert staged[0]["column_id"] == ""
    assert module._parameters(staged[0])["columns"] == [
        "column_0", "column_1",
    ]


def test_data_quality_tab_supports_manual_authoring_without_ai(widget_runtime):
    """Manual DQ stays discoverable while AI is unavailable."""
    state = widget_runtime["open"]()
    controls = state["_controls"]

    assert tuple(controls["top_nav"].options) == (
        "Table", "Columns", "Data Quality", "Review", "Logs"
    )
    controls["top_nav"].value = "Columns"
    assert controls["dq_panel"] not in controls["right_pane"].children

    controls["top_nav"].value = "Data Quality"
    assert controls["current_dq_rules_section"] in controls["right_pane"].children
    assert controls["business_saved"].value == "__new_rule__"
    assert controls["rule_workspace_body"].children == (controls["new_rule_editor"],)
    assert controls["creation_body"].children == (controls["manual_rule_editor"],)
    assert controls["add_manual_rule"].disabled is False


def test_manual_relationship_rule_uses_canonical_guardrail_model(widget_runtime):
    """Manual advanced rules stage the same deterministic record used by AI."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["top_nav"].value = "Data Quality"
    controls["manual_rule_type"].value = "column_relationship"
    assert controls["manual_parameter_box"].children[:2] == (
        controls["manual_left_column"], controls["manual_right_column"],
    )
    controls["manual_left_column"].value = "column_1"
    controls["manual_right_column"].value = "column_0"
    assert "column_1, column_0" in controls["manual_preview"].value
    controls["manual_operator"].value = ">="
    controls["manual_tolerance"].value = "2.5"
    controls["manual_block"].value = True

    controls["add_manual_rule"].click()

    staged = next(
        record for records in state["_pending_guardrails"].values()
        for record in records.values()
        if record.get("rule_type") == "column_relationship"
        and record.get("guardrail_rule_id") != "advanced"
    )
    assert staged["guardrail_type"] == "data_quality"
    assert staged["column_id"] == ""
    assert staged["action"] == "Block"
    assert staged["is_active"] is True
    assert module._parameters(staged) == {
        "columns": ["column_1", "column_0"],
        "maximum_failure_percent": 2.5,
        "operator": ">=",
    }
    assert widget_runtime["calls"]["guardrails"] == []
    assert "Save Data Contract to persist" in state["message"]


def test_current_dq_rule_parameters_policy_and_state_are_editable(widget_runtime):
    """Loaded rules can be edited regardless of their authoring origin."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["top_nav"].value = "Data Quality"
    controls["business_saved"].value = "advanced"
    assert controls["review_parameter_box"].children == (
        controls["review_left_column"],
        controls["review_operator"],
        controls["review_right_column"],
    )
    controls["review_operator"].value = "<="
    controls["business_tolerance"].value = "4"
    controls["business_block"].value = True
    controls["business_enabled"].value = False

    controls["apply_business_rule"].click()

    staged = next(
        record for records in state["_pending_guardrails"].values()
        for record in records.values()
        if record.get("guardrail_rule_id") == "advanced"
    )
    assert staged["action"] == "Block"
    assert staged["is_active"] is False
    assert module._parameters(staged)["operator"] == "<="
    assert module._parameters(staged)["maximum_failure_percent"] == 4


def test_business_rule_resolve_apply_stages_existing_guardrail_model(
    widget_runtime, monkeypatch
):
    """Resolve natural-language intent and Apply it into normal staged Guardrail state."""
    state, _captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]

    def resolve(_context, **kwargs):
        assert kwargs["requirement"] == "End date must be on or after start date."
        assert kwargs["relevant_columns"] == ["column_0", "column_1"]
        return [{
            "rule_type": "column_relationship",
            "columns": ["column_1", "column_0"],
            "parameters": {
                "columns": ["column_1", "column_0"],
                "operator": ">=",
                "business_requirement": kwargs["requirement"],
            },
            "business_requirement": kwargs["requirement"],
            "rationale": "Direct two-column comparison.",
            "engineering_review_required": False,
        }]

    monkeypatch.setattr(module, "suggest_business_rule", resolve)
    controls["top_nav"].value = "Data Quality"
    controls["business_saved"].value = ""
    controls["business_requirement"].value = "End date must be on or after start date."
    controls["business_columns"].value = ("column_0", "column_1")
    controls["resolve_business_rule"].click()

    assert "Column Relationship" in controls["business_proposal"].value
    assert "column_1, column_0" in controls["business_proposal"].value
    assert controls["apply_business_rule"].disabled is False

    controls["apply_business_rule"].click()

    staged = next(
        record for records in state["_pending_guardrails"].values()
        for record in records.values()
        if record.get("rule_type") == "column_relationship"
        and module._parameters(record).get("business_requirement")
        == "End date must be on or after start date."
    )
    assert staged["guardrail_type"] == "data_quality"
    assert module._parameters(staged)["operator"] == ">="
    assert widget_runtime["calls"]["guardrails"] == []
    assert "Save Data Contract to persist" in state["message"]


def test_multiple_business_rules_remain_independent(widget_runtime, monkeypatch):
    """Applying a new Business Rule must append rather than replace another rule."""
    state, _captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    requirements = [
        "End date must be on or after start date.",
        "Start date must be on or before end date.",
    ]

    def resolve(_context, **kwargs):
        requirement = kwargs["requirement"]
        return [{
            "rule_type": "column_relationship",
            "parameters": {
                "columns": ["column_1", "column_0"],
                "operator": ">=" if requirement == requirements[0] else "<=",
                "business_requirement": requirement,
            },
            "business_requirement": requirement,
            "engineering_review_required": False,
        }]

    monkeypatch.setattr(module, "suggest_business_rule", resolve)
    controls["top_nav"].value = "Data Quality"
    for requirement in requirements:
        controls["business_saved"].value = ""
        controls["business_requirement"].value = requirement
        controls["business_columns"].value = ("column_0", "column_1")
        controls["resolve_business_rule"].click()
        controls["apply_business_rule"].click()

    staged = [
        record for records in state["_pending_guardrails"].values()
        for record in records.values()
        if record.get("rule_type") == "column_relationship"
    ]
    assert len(staged) == 2
    assert {
        module._parameters(record)["business_requirement"] for record in staged
    } == set(requirements)


def test_multiple_uniqueness_business_rules_do_not_replace_table_grain(
    widget_runtime, monkeypatch
):
    """Repeatable uniqueness constraints stay separate from the singular Grain & Row Key."""
    state, _captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    controls["row_key_columns"].value = ("column_0",)

    requirements = [
        ("column_0 must be unique.", ["column_0"]),
        ("column_0 and column_1 together must also be unique.", ["column_0", "column_1"]),
    ]

    def resolve(_context, **kwargs):
        columns = next(cols for requirement, cols in requirements if requirement == kwargs["requirement"])
        return [{
            "rule_type": "uniqueness",
            "parameters": {
                "columns": columns,
                "business_requirement": kwargs["requirement"],
            },
            "business_requirement": kwargs["requirement"],
            "engineering_review_required": False,
        }]

    monkeypatch.setattr(module, "suggest_business_rule", resolve)
    controls["top_nav"].value = "Data Quality"
    for requirement, columns in requirements:
        controls["business_saved"].value = ""
        controls["business_requirement"].value = requirement
        controls["business_columns"].value = tuple(columns)
        controls["resolve_business_rule"].click()
        controls["apply_business_rule"].click()

    staged_uniqueness = [
        record for records in state["_pending_guardrails"].values()
        for record in records.values()
        if record.get("rule_type") == "uniqueness"
        and module._parameters(record).get("business_requirement")
    ]
    assert len(staged_uniqueness) == 2
    assert {tuple(module._parameters(record)["columns"]) for record in staged_uniqueness} == {
        ("column_0",), ("column_0", "column_1"),
    }
    assert controls["row_key_columns"].value == ("column_0",)


def test_pattern_business_rule_is_owned_by_dq_rules(widget_runtime, monkeypatch):
    """Create Pattern through the Data Quality workflow without a column regex editor."""
    state, _captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    requirement = "Order ID must start with ORD- followed by digits."

    def resolve(_context, **kwargs):
        return [{
            "rule_type": "pattern",
            "columns": ["column_0"],
            "parameters": {
                "columns": ["column_0"],
                "pattern": "^ORD-[0-9]+$",
                "business_requirement": kwargs["requirement"],
            },
            "business_requirement": kwargs["requirement"],
            "engineering_review_required": False,
        }]

    monkeypatch.setattr(module, "suggest_business_rule", resolve)
    controls["top_nav"].value = "Data Quality"
    controls["business_requirement"].value = requirement
    controls["business_columns"].value = ("column_0",)
    controls["resolve_business_rule"].click()
    controls["apply_business_rule"].click()

    staged = next(
        record for records in state["_pending_guardrails"].values()
        for record in records.values()
        if record.get("rule_type") == "pattern"
        and module._parameters(record).get("business_requirement") == requirement
    )
    assert staged["column_id"] == ""
    assert module._parameters(staged)["pattern"] == "^ORD-[0-9]+$"
    assert any(
        "Pattern · column_0" in label
        for label, _value in controls["business_saved"].options
    )


def test_single_column_business_rule_hydrates_column_rule(widget_runtime, monkeypatch):
    """A simple resolved rule belongs to Columns and hydrates its normal DQ editor."""
    state, _captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]

    def resolve(_context, **kwargs):
        return [{
            "rule_type": "completeness",
            "parameters": {
                "columns": ["column_0"],
                "maximum_missing_percent": 0,
                "treat_blank_as_missing": False,
                "business_requirement": kwargs["requirement"],
            },
            "business_requirement": kwargs["requirement"],
            "engineering_review_required": False,
        }]

    monkeypatch.setattr(module, "suggest_business_rule", resolve)
    controls["top_nav"].value = "Data Quality"
    controls["business_requirement"].value = "Order identifier is always required."
    controls["business_columns"].value = ("column_0",)
    controls["resolve_business_rule"].click()
    controls["apply_business_rule"].click()

    staged = next(
        record for records in state["_pending_guardrails"].values()
        for record in records.values()
        if record.get("rule_type") == "completeness"
        and module._parameters(record).get("business_requirement")
        == "Order identifier is always required."
    )
    assert staged["column_id"] == "col-0"
    assert controls["business_saved"].value

    controls["top_nav"].value = "Columns"
    assert float(controls["dq_completeness_failure"].value) == 0
    assert controls["dq_family_controls"]["completeness"]["enabled"].value is True
    assert "DQ Rule added to the current draft" in state["message"]


def test_custom_business_rule_requires_engineering_review_before_freeze(
    widget_runtime, monkeypatch
):
    """Custom Expressions stage pending review and require an explicit engineer approval."""
    state, _captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]

    def resolve(_context, **kwargs):
        return [{
            "rule_type": "custom_expression",
            "parameters": {
                "expression_language": "pyspark",
                "expression": '(F.col("status") != "Approved") | F.col("approved_date").isNotNull()',
                "business_requirement": kwargs["requirement"],
                "columns": ["column_0", "column_1"],
                "engineering_review_required": True,
            },
            "business_requirement": kwargs["requirement"],
            "rationale": "Conditional cross-column requirement.",
            "engineering_review_required": True,
        }]

    monkeypatch.setattr(module, "suggest_business_rule", resolve)
    controls["top_nav"].value = "Data Quality"
    controls["business_requirement"].value = "Approved rows require an approved date."
    controls["resolve_business_rule"].click()
    controls["apply_business_rule"].click()

    pending = next(
        record for records in state["_pending_guardrails"].values()
        for record in records.values()
        if record.get("rule_type") == "custom_expression"
    )
    assert module._parameters(pending)["engineering_review_status"] == "pending"
    assert controls["engineering_review_panel"].layout.display == ""
    assert "Engineering review pending" in controls["engineering_review_status"].value

    controls["approve_engineering_review"].click()
    assert any(
        "Engineering reviewer is required" in message
        for message in state["_validation_errors"].values()
    )

    controls["engineering_reviewer"].value = "data.engineer@example.com"
    controls["engineering_review_note"].value = "Expression and referenced columns reviewed."
    controls["approve_engineering_review"].click()

    approved = next(
        record for records in state["_pending_guardrails"].values()
        for record in records.values()
        if record.get("rule_type") == "custom_expression"
    )
    params = module._parameters(approved)
    assert params["engineering_review_status"] == "approved"
    assert params["engineering_reviewed_by"] == "data.engineer@example.com"
    assert params["engineering_review_note"] == "Expression and referenced columns reviewed."
    assert "Engineering review approved" in controls["engineering_review_status"].value


def test_column_uniqueness_failure_rate_round_trips(widget_runtime):
    """Author and hydrate one accepted duplicate-row failure rate."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    families = controls["dq_family_controls"]

    assert "uniqueness" in families
    assert controls["dq_uniqueness_failure"].value == "0"

    families["uniqueness"]["enabled"].value = True
    families["uniqueness"]["block"].value = True
    controls["dq_uniqueness_failure"].value = "5"

    assert widget_runtime["calls"]["guardrails"] == []
    controls["save_data_contract"].click()

    saved = next(
        record for record in widget_runtime["calls"]["guardrails"][-1]
        if record.get("rule_type") == "uniqueness"
        and record.get("column_id") == "col-0"
    )
    assert saved["action"] == "Block"
    assert module._parameters(saved) == {
        "columns": ["column_0"],
        "maximum_failure_percent": 5.0,
    }
    reopened = widget_runtime["open"]()["_controls"]
    assert float(reopened["dq_uniqueness_failure"].value) == 5
    assert reopened["dq_family_controls"]["uniqueness"]["block"].value is True
    reopened["column_select"].value = "col-1"
    assert float(reopened["dq_uniqueness_failure"].value) == 0
    reopened["column_select"].value = "col-0"
    assert float(reopened["dq_uniqueness_failure"].value) == 5
    assert "dq_min_unique" not in reopened and "dq_max_missing" not in reopened
    for family in reopened["dq_family_controls"].values():
        assert tuple(family["block"].options) == (("Warn", False), ("Block", True))


def test_value_lists_create_independent_whitelist_and_blacklist_rules(widget_runtime):
    """Whitelist and Blacklist render as two text lists and persist as separate value-set rules."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    family = controls["dq_family_controls"]["value_set"]

    assert len(family["display"]) == 2
    controls["dq_whitelist_values"].value = "Active, Inactive, Pending"
    controls["dq_whitelist_max_failure"].value = "2"
    controls["dq_blacklist_values"].value = "Unknown, N/A"
    assert "3 values" in controls["dq_whitelist_count"].value
    assert "2 values" in controls["dq_blacklist_count"].value
    assert "comma-separated" in controls["dq_whitelist_count"].value

    family["enabled"].value = True
    family["block"].value = True
    controls["save_data_contract"].click()

    rules = [
        record for record in widget_runtime["calls"]["guardrails"][-1]
        if record.get("rule_type") == "value_set"
        and record.get("column_id") == "col-0"
        and record.get("is_active")
    ]
    assert len(rules) == 2
    by_mode = {
        module._parameters(record)["mode"]: module._parameters(record)
        for record in rules
    }
    assert by_mode["allow"]["values"] == ["Active", "Inactive", "Pending"]
    assert by_mode["allow"]["maximum_failure_percent"] == 2
    assert by_mode["block"]["values"] == ["Unknown", "N/A"]
    assert "maximum_failure_percent" not in by_mode["block"]
    assert all(record["action"] == "Block" for record in rules)


def test_dq_parameter_checkboxes_align_with_the_fields_they_modify(widget_runtime):
    """Completeness and range options stay grouped below their full-width field."""
    state = widget_runtime["open"]()
    controls = state["_controls"]

    completeness_row = controls["dq_family_controls"]["completeness"]["display"][0]
    lower_row, upper_row, tolerance = controls["dq_family_controls"]["range"]["display"]
    assert tolerance is controls["dq_range_max_failure"]

    assert completeness_row.children == (
        controls["dq_completeness_failure"], controls["dq_blank_missing"]
    )
    assert lower_row.children == (
        controls["dq_minimum"], controls["dq_minimum_inclusive"]
    )
    assert upper_row.children == (
        controls["dq_maximum"], controls["dq_maximum_inclusive"]
    )
    assert lower_row.layout.align_items == "stretch"
    assert upper_row.layout.align_items == "stretch"


def test_range_is_directly_authored_and_saves_without_ai(widget_runtime):
    """Range stays deterministic: edit bounds directly and persist them on contract save."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    before = len(widget_runtime["calls"]["guardrails"])

    controls["dq_family_controls"]["range"]["enabled"].value = True
    controls["dq_minimum"].value = "1"
    controls["dq_minimum_inclusive"].value = True
    controls["dq_maximum"].value = "100"
    controls["dq_maximum_inclusive"].value = False
    controls["dq_range_max_failure"].value = "1.5"

    assert len(widget_runtime["calls"]["guardrails"]) == before
    controls["save_data_contract"].click()

    saved = next(
        record for record in widget_runtime["calls"]["guardrails"][-1]
        if record.get("rule_type") == "range"
    )
    assert saved["column_id"] == "col-0"
    assert module._parameters(saved) == {
        "columns": ["column_0"],
        "minimum": "1",
        "minimum_inclusive": True,
        "maximum": "100",
        "maximum_inclusive": False,
        "maximum_failure_percent": 1.5,
    }


def test_business_rule_tolerance_control_follows_selected_rule(widget_runtime, monkeypatch):
    """Data Quality exposes the applicable percentage and keeps prohibited values strict."""
    state, _ = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    monkeypatch.setattr(module, "suggest_business_rule", lambda *_args, **_kwargs: [
        {"rule_type": "pattern", "columns": ["column_0"],
         "parameters": {"columns": ["column_0"], "pattern": "^[0-9]+$", "maximum_failure_percent": 2}},
        {"rule_type": "value_set", "columns": ["column_0"],
         "parameters": {"columns": ["column_0"], "mode": "block", "values": ["forbidden"]}},
    ])
    controls["business_requirement"].value = "Allow 2% format violations; prohibited values are never acceptable."
    controls["resolve_business_rule"].click()
    assert controls["business_tolerance"].layout.display == ""
    assert float(controls["business_tolerance"].value) == 2
    edited = json.loads(controls["business_parameters"].value)
    edited["pattern"] = "^[A-Z][0-9]+$"
    controls["business_parameters"].value = json.dumps(edited)
    controls["business_tolerance"].value = "3"
    controls["business_saved"].value = "__ai_draft__:1"
    assert controls["business_tolerance"].layout.display == "none"
    controls["business_saved"].value = "__ai_draft__:0"
    assert float(controls["business_tolerance"].value) == 3
    controls["apply_business_rule"].click()
    staged = [row for records in state["_pending_guardrails"].values() for row in records.values()]
    pattern = next(row for row in staged if row.get("rule_type") == "pattern")
    assert module._parameters(pattern)["maximum_failure_percent"] == 3
    assert module._parameters(pattern)["pattern"] == "^[A-Z][0-9]+$"


def test_freeze_refreshes_manifest_and_keeps_activation_out_of_authoring(widget_runtime):
    """Freeze reloads lifecycle state while immutable authoring stays review-only."""
    state = widget_runtime["open"]()
    before = module.DATA_CONTRACT_MANIFEST
    assert widget_runtime["calls"]["freeze"] == 0
    state["freeze"]()
    assert widget_runtime["calls"]["freeze"] == 1
    assert state["current"]["contract"]["status"] == "frozen"
    assert state["contracts"][0]["status"] == "frozen"
    assert state["_controls"]["table_description"].disabled is True
    assert module.DATA_CONTRACT_MANIFEST is not before
    assert "activate" not in state
    assert "activate" not in state["_controls"]
    assert widget_runtime["calls"]["activate"] == 0


def test_column_selector_marks_required_columns_and_aligns_checkbox(widget_runtime):
    """Required state stays visible in navigation and the header checkbox stays compact."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["column_select"].value = "col-1"

    label = next(
        label for label, value in controls["column_select"].options if value == "col-1"
    )
    assert label == "column_1"

    controls["required"].value = True

    label = next(
        label for label, value in controls["column_select"].options if value == "col-1"
    )
    assert label == "column_1 *"
    assert "option:nth-child(2)" in controls["column_option_style"].value
    assert "color:var(--form-accent)" in controls["column_option_style"].value
    assert controls["column_header"].children[1] is controls["column_required_controls"]
    assert controls["column_required_controls"].children[0] is controls["required"]
    assert controls["column_header"].layout.align_items == "center"
    assert "fabricops-column-header" in controls["column_header"]._dom_classes
    assert "fabricops-column-required-controls" in (
        controls["column_required_controls"]._dom_classes
    )
    assert "fabricops-column-required" in controls["required"]._dom_classes
    assert controls["required"].layout.width == "auto"
    assert widget_runtime["calls"]["guardrails"] == []


@pytest.mark.parametrize("identifiers", [["col-0"], ["column_0"], ["col-0", "column_0"]])
def test_clearing_required_removes_id_and_name_through_save_freeze_runtime(widget_runtime, identifiers):
    """Clearing Required removes either identifier without clearing other selections."""
    from fabricops_kit.pipeline import shared

    rule = next(row for row in widget_runtime["guardrails"] if row["guardrail_type"] == "schema")
    rule["rule_parameters_json"] = json.dumps({"required_columns": [*identifiers, "col-1"]})
    payload = json.loads(widget_runtime["contract"]["contract_payload_json"])
    payload["table"]["columns"][1]["presence"] = "required"
    widget_runtime["contract"]["contract_payload_json"] = json.dumps(payload)
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["column_select"].value = "col-0"
    assert controls["required"].value is True
    controls["required"].value = False
    controls["save_data_contract"].click()

    payload = widget_runtime["calls"]["draft"][-1]
    saved = next(row for row in payload["guardrails"] if row["guardrail_type"] == "schema")
    assert saved["rule_parameters"] == {"required_columns": ["col-1"]}
    _choose_entry(state["_controls"])
    state["_controls"]["open"].click()
    controls = state["_controls"]
    controls["column_select"].value = "col-0"
    assert controls["required"].value is False
    controls["column_select"].value = "col-1"
    assert controls["required"].value is True

    frozen = module.contracts.freeze_contract_record(
        draft={
            "contract_id": "contract-orders", "contract_version": 1,
            "table_id": "orders", "status": "draft", "contract_payload_json": json.dumps(payload),
        }, audit={},
    )
    rows = shared.contract_guardrail_rows(frozen, workspace_id="dev", table_id="orders")
    result = shared.schema_check_core(
        types.SimpleNamespace(columns=["column_1"], dtypes=[("column_1", "timestamp")]),
        rules_df=rows, table_id="orders", workspace_id="dev",
    )
    assert result["missing_columns"] == []
    assert result["status"] == "passed"
    assert result["can_continue"] is True


def test_required_schema_authors_block_and_reaches_runtime(widget_runtime):
    """Required selections save as blocking Schema intent and resolve by frozen ID."""
    from fabricops_kit.pipeline import shared

    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["column_select"].value = "col-1"
    controls["required"].value = True
    controls["save_data_contract"].click()
    payload = widget_runtime["calls"]["draft"][-1]
    schema_rule = next(rule for rule in payload["guardrails"] if rule["guardrail_type"] == "schema")
    assert schema_rule["rule_type"] == "strict"
    assert schema_rule["action"] == "Block"
    assert schema_rule["rule_parameters"] == {"required_columns": ["col-0", "col-1"]}
    frozen = module.contracts.freeze_contract_record(
        draft={
            "contract_id": "contract-orders", "contract_version": 1,
            "table_id": "orders", "status": "draft", "contract_payload_json": json.dumps(payload),
        }, audit={},
    )
    rows = shared.contract_guardrail_rows(frozen, workspace_id="dev", table_id="orders")
    result = shared.schema_check_core(
        types.SimpleNamespace(columns=[], dtypes=[]),
        rules_df=rows, table_id="orders", workspace_id="dev",
    )
    assert result["missing_columns"] == ["column_0", "column_1"]
    assert result["status"] == "failed"
    assert result["can_continue"] is False


def test_table_description_matches_grain_ai_layout(widget_runtime, monkeypatch):
    """Table Description uses the same primary/AI split as Grain & Row Key."""
    state, _captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]

    expected_ai_grid = "minmax(0, 68fr) minmax(240px, 32fr)"
    table_content = controls["table_definition"].children[1]
    grain_content = controls["right_pane"].children[1].children[3]
    assert table_content.layout.grid_template_columns == expected_ai_grid
    assert grain_content.layout.grid_template_columns == expected_ai_grid
    assert table_content.children[1].children[0].value == "<b>AI suggestion</b>"

    expected_column_grid = "120px minmax(240px, 1fr) minmax(240px, 1fr)"
    assert controls["column_definition"].children[1].layout.grid_template_columns == expected_column_grid
    assert controls["table_classification"].layout.width == "250px"
    assert controls["column_classification"].layout.width == "100%"
    assert controls["column_classification"].layout.max_width == "722px"
    assert controls["column_search"].layout.width == "100%"
    assert controls["column_select"].layout.width == "100%"
    assert [label for label, _value in controls["column_select"].options] == [
        "column_0 *",
        "column_1",
    ]
    assert "class='fabricops-column-name'" in controls["column_context"].value
    assert "class='fabricops-column-status'" in controls["column_context"].value
    page_style = controls["page"].fabricops_page_header_copy.value
    assert ".fabricops-column-header {" in page_style
    assert "padding:11px 16px" in page_style
    assert ".fabricops-column-name {" in page_style
    assert "font-size:16px" in page_style
    assert "Required:" not in controls["column_context"].value


def test_layout_avoids_blank_spacers_and_collapsed_columns(widget_runtime):
    """Keep form rows explicit, aligned, and free of empty placeholder widgets."""
    widget_runtime["catalogue"][0]["store_type"] = "Warehouse"
    state = widget_runtime["open"]()
    controls = state["_controls"]

    freshness = controls["table_guardrails"]["freshness"]
    assert len(freshness["parameters"]) == 3
    assert freshness["parameters"][0].value == "metadata"
    assert freshness["parameters"][0].disabled is True

    column_definition = controls["column_definition"].children[1]
    assert column_definition.layout.grid_template_columns == "120px minmax(240px, 1fr) minmax(240px, 1fr)"
    assert len(column_definition.children) == 3


def test_table_classification_stays_in_the_authoring_control_without_context_duplication(widget_runtime):
    """Classification remains editable without repeating it in the context summary."""
    widget_runtime["config"].governance_config.classification_levels["Highly Sensitive"] = "Custom top tier"
    state = widget_runtime["open"]()
    controls = state["_controls"]
    context = controls["table_context"].children[0]

    assert controls["table_classification"].value == "Confidential"
    assert "Confidential" not in context.value
    controls["table_classification"].value = "Restricted"
    assert controls["table_classification"].value == "Confidential"
    controls["table_classification"].value = "Highly Sensitive"
    assert controls["table_classification"].value == "Highly Sensitive"
    assert "Highly Sensitive" not in context.value
    assert widget_runtime["calls"]["enrichment"] == []


def test_datatype_drift_requires_explicit_contract_choice(widget_runtime):
    """Observed datatype drift stays red and does not silently replace the contract type."""
    widget_runtime["catalogue"][0]["columns_json"][0]["data_type"] = "string"
    state = widget_runtime["open"]()
    controls = state["_controls"]

    assert "Datatype drift detected" in controls["column_context"].value
    assert "Contract: <b>long</b>" in controls["column_context"].value
    assert "Observed: <b style='color:#a4262c'>string</b>" in controls["column_context"].value
    assert controls["datatype_choice"].layout.display == ""
    assert controls["datatype_choice"].value == "long"

    controls["datatype_choice"].value = "string"

    assert state["dirty"] is True
    assert "Datatype drift detected" not in controls["column_context"].value
    assert "class='fabricops-column-status'>string</span>" in controls["column_context"].value
    assert controls["datatype_choice"].layout.display == "none"
    payload = json.loads(state["current"]["contract"]["contract_payload_json"])
    selected = next(item for item in payload["table"]["columns"] if item["column_id"] == "col-0")
    assert selected["data_type"] == "string"
    assert widget_runtime["calls"]["draft"] == []


def test_guardrail_summary_tracks_working_controls_before_save(widget_runtime):
    """The Table summary reflects working Guardrail state before persistence."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    assert "Freshness" in _sidebar_text(controls["guardrail_sidebar"])
    controls["table_guardrails"]["freshness"]["enabled"].value = False
    assert "Freshness" in _sidebar_text(controls["guardrail_sidebar"])
    assert "Disabled · intentionally not executed" in _sidebar_text(controls["guardrail_sidebar"])
    assert widget_runtime["calls"]["guardrails"] == []


def test_manifest_description_is_truncated_and_expandable(widget_runtime):
    """Column descriptions stay compact without squeezing the review table."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["top_nav"].value = "Review"

    manifest = controls["manifest_preview"].value
    assert "table-layout:fixed" in manifest
    assert "text-overflow:ellipsis" in manifest
    assert "Click to expand" in manifest


def test_sensitive_data_output_classification_is_labeled(widget_runtime):
    """Sensitive Data keeps the output classification control visibly labelled."""
    state = widget_runtime["open"]()
    assert state["_controls"]["column_classification"].description == "Output classification"


def test_review_shows_changes_since_last_save(widget_runtime):
    """Review compares the working contract with the persisted draft baseline."""
    widget_runtime["config"].governance_config.classification_levels["Highly Sensitive"] = "Custom top tier"
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["table_classification"].value = "Highly Sensitive"
    controls["top_nav"].value = "Review"

    assert "Changes since last save" in controls["manifest_preview"].value or state["dirty"]
    assert "Highly Sensitive" in json.dumps(state["manifest"])
    assert widget_runtime["calls"]["draft"] == []


def test_stale_persisted_dropdown_values_do_not_block_widget_open(widget_runtime):
    """Stale metadata must not trigger ipywidgets 'Invalid selection: value not found'."""
    widget_runtime["catalogue"][0]["load_strategy"] = "append_all"
    widget_runtime["catalogue"][0]["load_strategy_parameters_json"] = {
        "watermark_column": "removed_watermark",
    }
    state = widget_runtime["open"]()

    controls = state["_controls"]
    assert "partition_column" not in controls


def test_stale_classification_value_falls_back_to_valid_dropdown_option():
    """A retired classification label is normalized before ipywidgets sees it."""
    options = ("", "Unclassified", "Restricted", "Confidential")

    assert module._valid_dropdown_value(
        options, "Retired Classification", fallback=""
    ) == ""
    assert module._valid_dropdown_value(options, "Restricted", fallback="") == "Restricted"


def test_stale_column_dropdown_metadata_does_not_block_widget_open(widget_runtime):
    """Column hydration normalizes stale dropdown-backed metadata before assignment."""
    classification = next(
        row for row in widget_runtime["enrichment"]
        if row["enrichment_level"] == "column"
        and row["enrichment_type"] == "Classification"
        and row["column_id"] == "col-0"
    )
    classification["value"] = "Retired Classification"
    sensitive = next(
        row for row in widget_runtime["guardrails"]
        if row["guardrail_type"] == "sensitive_data"
    )
    sensitive["rule_parameters_json"] = json.dumps({
        "scope": "column",
        "pii_type": "legacy_pii",
        "treatment": "legacy_treatment",
    })

    state = widget_runtime["open"]()
    controls = state["_controls"]

    assert controls["column_classification"].value == ""
    assert controls["pii_type"].value == "none"
    assert controls["sensitive_treatment"].value == "tokenize"


def test_file_freshness_automatically_uses_metadata_with_matching_editor(widget_runtime, monkeypatch):
    """File sources share the Freshness section but do not require a timestamp column."""
    original_review = module.contracts.get_contract_review_state

    def file_review(**kwargs):
        loaded = original_review(**kwargs)
        loaded["payload"] = {
            "source": module.contracts.file_source_identity(
                asset_workspace_id="dev", item_id="raw", relative_path="demo/orders.csv", file_format="csv",
            ),
            "table": {"table_id": "orders"},
        }
        return loaded

    monkeypatch.setattr(module.contracts, "get_contract_review_state", file_review)
    state = widget_runtime["open"]()
    controls = state["_controls"]
    freshness = controls["table_guardrails"]["freshness"]
    assert freshness["parameters"][0].value == "metadata"
    assert freshness["parameters"][0].disabled is True
    assert len(freshness["parameters"]) == 3
    assert "file" in freshness["display"][-1].value.lower()
    freshness["enabled"].value = True
    freshness["parameters"][1].value = "2"
    freshness["parameters"][2].value = "hours"
    saved = next(
        rule for records in state["_pending_guardrails"].values()
        for rule in records.values() if rule["guardrail_type"] == "freshness"
    )
    assert module._parameters(saved) == {
        "evidence_method": "metadata", "evaluation_scope": "full_dataset",
        "maximum_age": 2.0, "maximum_age_unit": "hours",
    }


def test_warehouse_freshness_is_metadata_only_without_temporal_columns(widget_runtime):
    """Warehouse authoring never offers column-based freshness or requires a date field."""
    widget_runtime["catalogue"][0]["store_type"] = "Warehouse"
    for column in widget_runtime["catalogue"][0]["columns_json"]:
        column["data_type"] = "string"
    _capture_fixture_columns(widget_runtime)
    state = widget_runtime["open"]()
    freshness = state["_controls"]["table_guardrails"]["freshness"]
    assert len(freshness["parameters"]) == 3
    assert freshness["parameters"][0].value == "metadata"
    assert freshness["parameters"][0].disabled is True
    assert "Delta transaction" in freshness["display"][-1].value
    freshness["parameters"][1].value = "3"
    assert "table.freshness" not in state["_validation_errors"]


def test_selection_diagnostic_names_control_table_column_and_valid_options():
    """Rejected selection values retain enough context to debug Fabric widget failures."""
    class Control:
        options = (("Public", "Public"), ("Restricted", "Restricted"))

        @property
        def value(self):
            return None

        @value.setter
        def value(self, value):
            if value not in {"Public", "Restricted"}:
                raise ValueError("Invalid selection: value not found")

    with pytest.raises(
        ValueError,
        match=(
            "control='column_classification'.*value='Legacy'.*"
            "table='curated_orders'.*column='customer_id'.*"
            "valid_options=\\['Public', 'Restricted'\\]"
        ),
    ):
        module._set_selection_value(
            Control(),
            "Legacy",
            control_name="column_classification",
            table_name="curated_orders",
            column_name="customer_id",
        )


def test_widget_exception_diagnostic_includes_phase_type_and_source_location():
    """Render failures expose the widget source location instead of only the trait error."""

    def fail():
        raise ValueError("Invalid selection: value not found")

    try:
        fail()
    except ValueError as exc:
        message = module._format_widget_exception(exc, phase="editor render")

    assert "Data Contract widget failed during editor render" in message
    assert "ValueError: Invalid selection: value not found" in message
    assert "Location:" in message
    assert "fail() line" in message

def _sidebar_text(widget):
    titles = getattr(widget, "titles", {})
    return str(getattr(widget, "value", "") or "") + str(getattr(widget, "description", "") or "") + " ".join(titles.values()) + " ".join(_sidebar_text(child) for child in getattr(widget, "children", ()))


def test_sidebar_paths_show_read_only_shared_rule_details(widget_runtime):
    """Both paths summarize one configuration without controlling the editor."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["table_grain"].value = "One row per combination"
    controls["row_key_columns"].value = ("column_0", "column_1")
    controls["grain_enabled"].value = True
    read = _sidebar_text(controls["sidebar_groups"]["read"])
    write = _sidebar_text(controls["sidebar_groups"]["write"])
    assert "When this table is read" in read and "orchestrate_read()" in read
    assert "Before this table is written" in write and "orchestrate_write()" in write
    assert "Freshness" in read and "Freshness" not in write
    assert "Source Drift" not in read and "Source Drift" not in write
    assert "Sensitive Data · 1 treatment" not in read and "Sensitive Data · 1 treatment" in write
    for content in (read, write):
        assert "GRAIN — Uniqueness · column_0 + column_1 · Block" in content
        assert "Schema · 1 required column" in content
        assert "column_0: long" in content and "column_1: timestamp" in content
        assert "extra columns" in content
        assert "Data Quality · 4 rules across 2 columns" in content
        assert "Accepted failure rate %" in content
        assert "Operator" in content
    assert "treatment must succeed" in write
    assert "Checks:</b> Returned rows before downstream processing." in read
    assert "Checks:</b> Prepared input before publication." in write
    assert "SCD2 history" not in read and "SCD2 history" not in write
    assert "Passed" not in write and "Skipped" not in write
    sidebar = _sidebar_text(controls["guardrail_sidebar"])
    assert "Guardrail Coverage" not in sidebar
    assert "State:</b> Enabled" in sidebar and "Profile" not in sidebar
    controls["grain_policy"].value = "Warn"
    for group in controls["sidebar_groups"].values():
        assert "GRAIN — Uniqueness · column_0 + column_1 · Warn" in _sidebar_text(group)
    assert len([r for r in state["current"]["guardrails"] if r.get("guardrail_type") == "grain"]) == 1
    assert "sidebar_rule_buttons" not in controls
    assert "_guardrail_editor_target" not in state
    assert "fabricops-guardrail-summary" in sidebar
    original_tab = controls["top_nav"].value
    original_right = controls["right_pane"].children
    read_group = controls["sidebar_groups"]["read"]
    first_rule = read_group.children[1].children[1]
    first_rule.children[0].value = not first_rule.children[0].value
    assert controls["top_nav"].value == original_tab
    assert controls["right_pane"].children == original_right
    assert widget_runtime["calls"]["draft"] == []


def test_sidebar_unsaved_parameters_types_counts_and_reopen(widget_runtime):
    """Live staging updates details and counts without waiting for Save."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["column_select"].value = "col-0"
    completeness = controls["dq_family_controls"]["completeness"]
    completeness["parameters"][0].value = "17"
    completeness["block"].value = True
    content = _sidebar_text(controls["sidebar_groups"]["write"])
    assert "Accepted failure rate %:</b> 17.0" in content
    assert "Policy:</b> Block" in content
    controls["required"].value = False
    assert "Schema · 0 required columns" in _sidebar_text(controls["sidebar_groups"]["read"])
    controls["grain_enabled"].value = True
    controls["save_data_contract"].click()
    assert "Grain" in state["_validation_errors"]["table.row_key"]
    assert widget_runtime["calls"]["draft"] == []
    controls["row_key_columns"].value = ("column_0",)
    controls["save_data_contract"].click()
    reopened = widget_runtime["open"]()["_controls"]
    assert "Accepted failure rate %:</b> 17.0" in _sidebar_text(reopened["sidebar_groups"]["write"])
    assert "GRAIN — Uniqueness · column_0 · Block" in _sidebar_text(reopened["sidebar_groups"]["read"])


def test_sidebar_shows_incomplete_working_sensitive_data_configuration(widget_runtime):
    """Unsaved Sensitive Data choices remain visible while required Reason is missing."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["column_select"].value = "col-1"
    controls["pii_type"].value = "indirect"
    controls["sensitive_treatment"].value = "tokenize"
    controls["sensitive_enabled"].value = True
    controls["column_classification"].value = "Restricted"

    write = _sidebar_text(controls["sidebar_groups"]["write"])
    assert "Sensitive Data" in write
    assert "Indirect PII" in write
    assert "tokenize" in write
    assert "Restricted" in write
    assert "Incomplete" in write
    assert "provide a Reason before saving" in write
    assert "column.col-1.sensitive" in state["_validation_errors"]

    controls["pii_reason"].value = "Timestamp can contribute to re-identification."

    write = _sidebar_text(controls["sidebar_groups"]["write"])
    assert "Incomplete" not in write
    assert "column.col-1.sensitive" not in state["_validation_errors"]


def test_sidebar_state_is_replaced_when_another_table_is_opened(widget_runtime, monkeypatch):
    """Switch tables in one widget without carrying rules or navigation callbacks."""
    other_catalogue = [{**row, "table_id": "inventory", "table_name": "inventory"} for row in widget_runtime["catalogue"]]
    payload = json.loads(widget_runtime["contract"]["contract_payload_json"])
    payload["table"]["table_id"] = "inventory"
    other_contract = {**widget_runtime["contract"], "contract_id": "contract-inventory", "table_id": "inventory", "contract_payload_json": json.dumps(payload)}
    original_review = module.contracts.get_contract_review_state
    def review(**kwargs):
        if kwargs["contract_id"] != "contract-inventory":
            return original_review(**kwargs)
        return {"contract": other_contract, "contract_id": "contract-inventory", "contract_version": 1,
                "table_id": "inventory", "workspace_id": "dev", "catalogue_rows": other_catalogue,
                "available_columns": other_catalogue[0]["columns_json"], "enrichment": [], "guardrails": []}
    monkeypatch.setattr(module.contracts, "get_contract_review_state", review)
    monkeypatch.setattr(module.contracts, "list_contract_governance_state", lambda **_kw: {
        "tables": [widget_runtime["catalogue"][0], other_catalogue[0]],
        "contracts": [widget_runtime["contract"], other_contract],
    })
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["table_grain"].value = "Old grain"
    controls["row_key_columns"].value = ("column_0",)
    controls["grain_enabled"].value = True
    first_sidebar = controls["guardrail_sidebar"]
    controls["change_table"].click()
    controls["confirm_exit_discard"].click()
    controls["table"].value = "inventory"
    _choose_entry(controls)
    controls["open"].click()
    controls = state["_controls"]
    assert state["table_id"] == "inventory", state["message"]
    assert controls["grain_enabled"].value is False
    assert controls["row_key_columns"].value == ()
    assert "GRAIN — Uniqueness ·" not in _sidebar_text(controls["guardrail_sidebar"])
    assert "Old grain" not in _sidebar_text(controls["guardrail_sidebar"])
    assert first_sidebar is not controls["guardrail_sidebar"]
    controls["row_key_columns"].value = ("column_1",)
    controls["grain_enabled"].value = True
    assert "GRAIN — Uniqueness · column_1 · Block" in _sidebar_text(controls["guardrail_sidebar"])
    assert "sidebar_rule_buttons" not in controls
    assert len(controls["right_pane"].children) > 1
    assert "inventory" in controls["left_pane"].children[0].children[0].value


def test_sidebar_expand_controls_preserve_state_during_live_updates(widget_runtime):
    """Native toggle controls expose named expansion state and retain it across edits."""
    controls = widget_runtime["open"]()["_controls"]
    read = controls["sidebar_groups"]["read"]
    header, body = read.children
    assert header.description == "When this table is read" and header.value is True
    header.value = False
    assert body.layout.display == "none"
    assert header.description == "When this table is read"
    controls["table_classification"].value = "Restricted"
    read = controls["sidebar_groups"]["read"]
    assert read.children[0].value is False
    assert read.children[0].tooltip == "Expand When this table is read"
    read.children[0].value = True
    schema = next(section for section in read.children[1].children[1:] if section.children[0].description.startswith("Schema"))
    schema.children[0].value = True
    assert schema.children[1].layout.display == ""
    assert schema.children[0].tooltip.startswith("Collapse Schema")


def test_sidebar_has_no_duplicate_configuration_buttons(widget_runtime):
    """Configured Guardrails remain read-only without configuration controls."""
    controls = widget_runtime["open"]()["_controls"]
    assert "configure_guardrails" not in controls
    assert "configure_options" not in controls
    assert "configure_guardrail_buttons" not in controls
    assert "sidebar_rule_buttons" not in controls
    assert len(controls["guardrail_sidebar"].children) == 2


@pytest.mark.parametrize("finish", ["select_key", "disable_grain"])
def test_correcting_incomplete_grain_clears_only_its_own_errors(widget_runtime, finish):
    """An unfinished Grain key must not attach errors to unrelated valid edits."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["grain_enabled"].value = True
    controls["table_grain"].value = "One row per order"
    controls["table_description"].value = "New description while choosing a key"
    controls["required"].value = False
    assert set(state["_validation_errors"]) == {"table.row_key"}
    assert widget_runtime["calls"]["draft"] == []
    if finish == "select_key":
        controls["row_key_columns"].value = ("column_0",)
    else:
        controls["grain_enabled"].value = False
    assert state["_validation_errors"] == {}
    controls["save_data_contract"].click()
    assert len(widget_runtime["calls"]["draft"]) == 1


def test_sidebar_releases_replaced_models_and_preserves_configuration_controls(widget_runtime):
    """Live edits keep the number of open sidebar widgets and layouts bounded."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["row_key_columns"].value = ("column_0",)
    controls["grain_enabled"].value = True
    before = len(widget_runtime["models"])
    original_groups = list(controls["sidebar_groups"].values())
    for index in range(20):
        controls["table_grain"].value = "A" * (index + 1)
        assert len(widget_runtime["models"]) == before
    assert all(group.closed and group.layout.closed for group in original_groups)
    assert not controls["sidebar_groups"]["read"].closed


def test_sidebar_skips_rebuilding_unchanged_configuration(widget_runtime):
    """Description edits unrelated to active checks do not recreate the sidebar."""
    controls = widget_runtime["open"]()["_controls"]
    group = controls["sidebar_groups"]["read"]
    controls["table_description"].value = "Only descriptive Enrichment changed"
    assert controls["sidebar_groups"]["read"] is group
    assert not group.closed


def test_removed_column_definitions_are_reviewed_and_explicitly_removed(widget_runtime):
    """Opening a draft preserves unavailable definitions until Governance removes them."""
    widget_runtime["enrichment"].append({
        "enrichment_id": "removed-description", "contract_id": "contract-orders", "contract_version": 1,
        "workspace_id": "dev", "enrichment_level": "column", "column_id": "removed-column",
        "enrichment_type": "Description", "value": "Keep this until reviewed",
    })
    widget_runtime["guardrails"].append({
        "guardrail_rule_id": "removed-sensitive", "guardrail_version": 1,
        "contract_id": "contract-orders", "contract_version": 1, "workspace_id": "dev",
        "guardrail_type": "sensitive_data", "column_id": "removed-column", "rule_type": "remove",
        "rule_parameters_json": '{"scope":"column","treatment":"remove"}', "action": "Block", "is_active": True,
    })
    state = widget_runtime["open"]()
    assert any(item.get("column_id") == "removed-column" for item in state["current"]["guardrails"])
    assert any(item.get("column_id") == "removed-column" for item in state["current"]["enrichment"])
    assert not state["dirty"]
    state["_controls"]["remove_unavailable_definitions"].click()
    assert state["dirty"]
    assert not any(item.get("column_id") == "removed-column" for item in state["current"]["enrichment"])
    state["save_data_contract"]()
    saved = json.loads(widget_runtime["contract"]["contract_payload_json"])
    assert not any(item.get("column_id") == "removed-column" for item in saved["enrichment"]["columns"])
    assert not any(item.get("column_id") == "removed-column" for item in saved["guardrails"])


def test_rejected_save_retains_pending_widget_edits(widget_runtime, monkeypatch):
    """A stale Save never clears edits or reports that the draft was saved."""
    state = widget_runtime["open"]()
    state["_controls"]["table_description"].value = "Unsaved description"
    def reject(**kwargs):
        raise RuntimeError("Data Contract changed in another session. Your pending edits are retained.")
    monkeypatch.setattr(module.contracts, "save_contract_draft", reject)
    with pytest.raises(RuntimeError, match="pending edits are retained"):
        state["save_data_contract"]()
    assert state["dirty"]
    assert state["_pending_enrichment"]
    assert any(item.get("value") == "Unsaved description" for item in state["current"]["enrichment"])


@pytest.mark.parametrize("old_limit,expected", [(100, "0"), (95, "")])
def test_legacy_uniqueness_hydration_requires_explicit_tolerance(widget_runtime, old_limit, expected):
    """Never silently reinterpret a saved distinct-key tolerance."""
    widget_runtime["guardrails"].append({
        "guardrail_rule_id": "legacy-unique", "guardrail_version": 1,
        "guardrail_type": "data_quality", "column_id": "col-0", "rule_type": "uniqueness",
        "rule_parameters_json": json.dumps({"columns": ["column_0"], "minimum_unique_percent": old_limit}),
        "action": "Warn", "is_active": True,
    })
    state = widget_runtime["open"]()
    controls = state["_controls"]
    assert controls["dq_uniqueness_failure"].value == expected
    if not expected:
        controls["dq_family_controls"]["uniqueness"]["block"].value = True
        controls["save_data_contract"].click()
        assert not widget_runtime["calls"]["draft"]
        assert "legacy distinct-key" in str(state["_validation_errors"])
        controls["dq_uniqueness_failure"].value = "5"
        controls["save_data_contract"].click()
        saved = next(rule for rule in widget_runtime["calls"]["guardrails"][-1] if rule.get("guardrail_rule_id") == "legacy-unique")
        assert module._parameters(saved) == {"columns": ["column_0"], "maximum_failure_percent": 5.0}


def test_saved_business_uniqueness_uses_same_failure_rate_editor(widget_runtime):
    """Table rules and column rules hydrate the same accepted failure percentage."""
    widget_runtime["guardrails"].append({
        "guardrail_rule_id": "table-unique", "guardrail_version": 1,
        "guardrail_type": "data_quality", "column_id": None, "rule_type": "uniqueness",
        "rule_parameters_json": json.dumps({"columns": ["column_0", "column_1"], "maximum_failure_percent": 4}),
        "action": "Block", "is_active": True,
    })
    controls = widget_runtime["open"]()["_controls"]
    controls["business_saved"].value = "table-unique"
    assert controls["business_tolerance"].description == "Accepted failure rate %"
    assert float(controls["business_tolerance"].value) == 4
    assert controls["business_block"].value is True
    controls["business_tolerance"].value = "3"
    controls["apply_business_rule"].click()
    controls["save_data_contract"].click()
    reopened = widget_runtime["open"]()["_controls"]
    reopened["business_saved"].value = "table-unique"
    assert float(reopened["business_tolerance"].value) == 3


def test_sensitive_ui_defaults_to_full_mask_and_hides_technical_settings(widget_runtime):
    """The simplest protection exposes no character-count or mask-symbol settings."""
    _use_text_identifier(widget_runtime)
    state = widget_runtime['open']()
    controls = state['_controls']
    controls['column_select'].value = 'col-0'
    controls['pii_type'].value = 'direct'
    controls['pii_reason'].value = 'Identifies the customer'
    controls['sensitive_enabled'].value = True
    assert controls['sensitive_treatment'].value == 'mask'
    assert controls['mask_mode'].value == 'full'
    assert controls['mask_start'].layout.display == 'none'
    assert controls['mask_character'].layout.display == 'none'
    controls['mask_mode'].value = 'partial'
    assert controls['mask_start'].layout.display == ''
    controls['mask_start'].value = '1'
    controls['mask_mode'].value = 'full'
    assert controls['mask_start'].value == '0'
    assert not state['_validation_errors']


def test_sensitive_treatment_guidance_explains_all_effective_behaviors():
    """Governance can understand each treatment without seeing implementation details."""
    mask = module._sensitive_treatment_guidance({
        "treatment": "mask", "preserve_start": 1, "preserve_end": 1,
        "mask_character": "*",
    })
    tokenize = module._sensitive_treatment_guidance({"treatment": "tokenize"})
    bucket = module._sensitive_treatment_guidance({
        "treatment": "bucket", "bins": [0, 18, 30],
        "labels": ["Under 18", "18-29", "30+"],
    })
    remove = module._sensitive_treatment_guidance({"treatment": "remove"})

    assert "S1234567A" in mask and "S*******A" in mask
    assert "Full mask" in mask and "partial mask" in mask
    assert "opaque UUID" in tokenize and "persistent token mapping" in tokenize
    assert "same token within one run" in tokenize and "across runs" in tokenize
    assert "pseudonymisation" in tokenize and "not guaranteed anonymisation" in tokenize
    assert "Original-to-token mappings are never shown here" in tokenize
    assert "550e8400-e29b-41d4-a716-446655440000" in tokenize
    assert "18-29" in bucket and "without aggregating or removing rows" in bucket
    assert "first label also covers values below the first configured bound" in bucket
    assert "final label is open-ended" in bucket
    assert "Column removed" in remove and "before downstream checks and publication" in remove


@pytest.mark.parametrize(
    "start,end,expected",
    [(0, 0, "*********"), (1, 1, "S*******A"), (4, 4, "*********")],
)
def test_sensitive_mask_examples_follow_runtime_short_value_safety(start, end, expected):
    """The preview never implies that an unsafe short value remains visible."""
    assert module._mask_treatment_example(
        preserve_start=start, preserve_end=end, mask_character="*"
    ) == ("S1234567A", expected)


def test_sensitive_bucket_examples_use_configured_boundaries_and_widths():
    """Bucket previews use the selected lower-inclusive configuration."""
    assert module._bucket_treatment_example({
        "bins": [0, 18, 30], "labels": ["Under 18", "18-29", "30+"],
    }) == ("18", "18-29")
    assert module._bucket_treatment_example({
        "bin_width": "10", "bin_origin": "5",
    }) == ("5", "[5, 15)")
    assert module._bucket_treatment_example({
        "bins": [0, 18], "labels": ["Under 18"],
    }) is None


def test_sensitive_guidance_updates_with_working_parameters(widget_runtime):
    """Changing treatment parameters immediately updates the before/after example."""
    _use_text_identifier(widget_runtime)
    controls = widget_runtime["open"]()['_controls']
    controls['column_select'].value = 'col-0'
    controls['pii_type'].value = 'direct'
    controls['pii_reason'].value = 'Identifies the customer'
    controls['sensitive_enabled'].value = True
    controls['mask_mode'].value = 'partial'
    controls['mask_start'].value = '1'
    controls['mask_end'].value = '1'
    assert "S*******A" in controls['treatment_help'].value

    controls['sensitive_treatment'].value = 'tokenize'
    assert "persistent token mapping" in controls['treatment_help'].value


@pytest.mark.parametrize(
    "parameters,expected",
    [
        ({"treatment": "mask", "preserve_start": 1, "preserve_end": 2,
          "mask_character": "#"},
         "Partial mask; mask character: '#'; preserve start: 1; preserve end: 2"),
        ({"treatment": "tokenize"},
         "persistent mapping required for consistent reuse across runs"),
        ({"treatment": "bucket", "bins": [0, 18], "labels": ["Under 18", "18+"]},
         "first and last ranges open-ended"),
        ({"treatment": "remove"}, "Column absent from the published dataset"),
    ],
)
def test_sensitive_review_describes_effective_settings(parameters, expected):
    """The contract review wording exposes the frozen treatment configuration."""
    assert expected in module._sensitive_treatment_review(parameters)


def test_sensitive_fixed_width_policy_survives_save_and_reopen(widget_runtime):
    """Persist fixed intervals rather than recomputing groups from observed rows."""
    state = widget_runtime['open']()
    controls = state['_controls']
    controls['column_select'].value = 'col-0'
    controls['pii_type'].value = 'indirect'
    controls['pii_reason'].value = 'Reduce precision'
    controls['sensitive_enabled'].value = True
    controls['sensitive_treatment'].value = 'bucket'
    controls['bucket_mode'].value = 'width'
    controls['bucket_width'].value = '10'
    controls['bucket_origin'].value = '5'
    assert controls['bucket_width'].layout.display == ''
    assert controls['bucket_bins'].layout.display == 'none'
    assert not state['_validation_errors']
    controls['save_data_contract'].click()
    assert widget_runtime['calls']['guardrails']
    reopened = widget_runtime['open']()['_controls']
    reopened['column_select'].value = 'col-0'
    assert reopened['bucket_mode'].value == 'width'
    assert reopened['bucket_width'].value == '10.0'
    assert reopened['bucket_origin'].value == '5.0'


def test_text_columns_do_not_offer_numeric_buckets(widget_runtime):
    """Category mappings belong in the transformation workflow."""
    state = widget_runtime['open']()
    controls = state['_controls']
    controls['column_select'].value = 'col-1'  # timestamp, also non-numeric
    assert 'bucket' not in [value for _label, value in controls['sensitive_treatment'].options]


def test_saved_numeric_bucket_restores_after_viewing_text_column(widget_runtime):
    """Filtering available treatments cannot make a saved numeric rule unopenable."""
    state = widget_runtime['open']()
    controls = state['_controls']
    controls['column_select'].value = 'col-0'
    controls['pii_type'].value = 'indirect'
    controls['pii_reason'].value = 'Reduce precision'
    controls['sensitive_enabled'].value = True
    controls['sensitive_treatment'].value = 'bucket'
    controls['bucket_mode'].value = 'width'
    controls['save_data_contract'].click()
    reopened = widget_runtime['open']()
    controls = reopened['_controls']
    controls['column_select'].value = 'col-1'
    controls['column_select'].value = 'col-0'
    assert controls['sensitive_treatment'].value == 'bucket'
    assert controls['bucket_mode'].value == 'width'
    assert not reopened['_validation_errors']


def test_numeric_columns_offer_bucket_tokenize_remove_without_mask(widget_runtime):
    """Numeric identifiers can be tokenized; numerical measures can be bucketed."""
    controls = widget_runtime['open']()['_controls']
    assert {value for _label, value in controls['sensitive_treatment'].options} == {'bucket', 'tokenize', 'remove'}


def test_categorical_columns_offer_mask_tokenize_remove_without_bucket(widget_runtime):
    """Physical text columns expose no numeric interval configuration."""
    _use_text_identifier(widget_runtime)
    controls = widget_runtime['open']()['_controls']
    assert {value for _label, value in controls['sensitive_treatment'].options} == {'mask', 'tokenize', 'remove'}


def test_saved_incompatible_treatment_requires_explicit_repair(widget_runtime):
    """Opening a numeric mask does not silently replace the saved governance decision."""
    rule = next(row for row in widget_runtime['guardrails'] if row.get('guardrail_type') == 'sensitive_data')
    rule.update({'rule_type': 'mask', 'rule_parameters_json': json.dumps({
        'scope': 'column', 'treatment': 'mask', 'preserve_start': 0, 'preserve_end': 0, 'mask_character': '*',
    })})
    state = widget_runtime['open']()
    controls = state['_controls']
    assert controls['sensitive_treatment'].value is None
    assert state['_validation_errors']
    controls['save_data_contract'].click()
    assert not widget_runtime['calls']['guardrails']
    controls['sensitive_treatment'].value = 'tokenize'
    controls['pii_reason'].value = 'Numeric customer identifier'
    controls['save_data_contract'].click()
    assert widget_runtime['calls']['guardrails']


def test_business_rule_list_selects_ai_drafts_for_review_without_persisting(widget_runtime, monkeypatch):
    """AI drafts enter the shared rule list and use the same staged editor as saved rules."""
    state, _ = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    monkeypatch.setattr(module, "suggest_business_rule", lambda *a, **kw: [{
        "rule_type": "range", "columns": ["column_0"],
        "parameters": {"minimum": 1, "maximum_failure_percent": 0},
        "business_requirement": "Identifiers must be positive.", "executable": True,
    }])
    controls["business_requirement"].value = "Identifiers must be positive."
    controls["resolve_business_rule"].click()
    ai_drafts = [
        (label, value) for label, value in controls["business_saved"].options
        if str(value).startswith("__ai_draft__:")
    ]
    assert len(ai_drafts) == 1
    assert "AI draft" in ai_drafts[0][0]
    assert controls["business_saved"].value == ai_drafts[0][1]
    assert getattr(controls["business_saved"].layout, "display", "") == ""
    assert controls["rule_workspace_body"].children == (controls["rule_reviewer"],)
    controls["business_block"].value = True
    controls["apply_business_rule"].click()
    assert all(
        not str(value).startswith("__ai_draft__:")
        for _label, value in controls["business_saved"].options
    )
    assert controls["apply_business_rule"].description == "Update DQ Rule"
    assert widget_runtime["calls"]["draft"] == []


def test_business_generation_busy_state_and_failure_restore_the_reviewer(widget_runtime, monkeypatch):
    """A failed generation leaves no stale actionable result and restores the Generate CTA."""
    state, _ = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]

    def fail(*args, **kwargs):
        assert controls["resolve_business_rule"].disabled
        assert controls["resolve_business_rule"].description == "Generating DQ Rules…"
        assert controls["apply_business_rule"].disabled
        assert controls["business_rule_controls"].layout.display == "none"
        raise ValueError("Example generation failure")

    monkeypatch.setattr(module, "suggest_business_rule", fail)
    controls["resolve_business_rule"].click()
    assert controls["resolve_business_rule"].description == "Generate DQ Rules"
    assert not controls["resolve_business_rule"].disabled
    assert controls["apply_business_rule"].disabled
    assert "failed response validation" in controls["business_proposal"].value
    assert "Example generation failure" in state["_ai_failure"]
    assert widget_runtime["calls"]["draft"] == []


@pytest.mark.parametrize('status', ['draft', 'frozen'])
def test_contract_authoring_has_no_profiling_execution_controls(widget_runtime, status):
    """Engineering owns profiling; contract definitions retain their Guardrails."""
    widget_runtime['contract']['status'] = status
    state = widget_runtime['open']()
    assert '_profiling_editor' not in state
    assert 'profiling' not in state['manifest']
    assert 'guardrails' in state['manifest']


@pytest.mark.parametrize('uniqueness', [None, 0.0, 100.0])
def test_native_candidate_metrics_do_not_invent_missing_or_zero_values(widget_runtime, uniqueness):
    """Migrated list-only candidates can have unknown metrics; zero remains zero."""
    widget_runtime['catalogue'][0]['profile_key_candidates_json'] = {
        'status': None, 'max_combination_width': None,
        'candidates': [{'columns': ['column_0'], 'column_count': None, 'row_count': None,
                        'distinct_count': None, 'uniqueness_percent': uniqueness, 'null_count': None}],
    }
    state = widget_runtime['open']()
    evidence = state['_controls']['grain_profile_evidence'].value
    assert ('Uniqueness not recorded' if uniqueness is None else f'{uniqueness}% unique') in evidence
    assert 'Missing-key count not recorded' in evidence
    assert 'no missing key values' not in evidence
    assert tuple(state['_controls']['row_key_columns'].value) == ('column_0',)


@pytest.mark.parametrize(('null_count', 'expected'), [(0, 'no missing key values'), (2, '2 missing key values')])
def test_native_candidate_missing_key_counts_are_displayed_exactly(widget_runtime, null_count, expected):
    """The native metric, rather than a presumed proven-key outcome, owns the label."""
    widget_runtime['catalogue'][0]['profile_key_candidates_json'] = {
        'status': None, 'max_combination_width': None,
        'candidates': [{'columns': ['column_0'], 'uniqueness_percent': 100.0, 'null_count': null_count}],
    }
    state = widget_runtime['open']()
    assert expected in state['_controls']['grain_profile_evidence'].value


@pytest.mark.parametrize("overrides,expected", [
    ({}, ("gpt-5.1", "medium", "low")),
    ({"ai_model": "gpt-5-mini", "ai_reasoning_effort": "high", "ai_verbosity": "medium"},
     ("gpt-5-mini", "high", "medium")),
])
def test_ai_widget_overrides_and_effective_information(widget_runtime, overrides, expected):
    """Effective configuration is visible before opt-in and in the editor."""
    widget_runtime["ai_enrichment"].update({
        "enabled": True, "model_deployment_name": "gpt-5.1", "reasoning_effort": "medium", "verbosity": "low",
    })
    state = module.widget_data_contract(table_id="orders", contract_version=1, **overrides)
    assert tuple(state["ai_settings"].values()) == expected
    text = state["_controls"]["authoring_information"].value
    for value in expected:
        assert value in text
    assert "Fabric capacity" in text and "Manual authoring remains available" in text
    assert "<details>" not in text and "widget_data_contract(" not in text
    assert state["ai_usage"] == []


def test_ai_information_is_contained_in_its_own_editor_tab(widget_runtime):
    """AI guidance and usage do not lengthen every authoring tab."""
    state = widget_runtime["open"]()
    controls = state["_controls"]

    assert controls["authoring_information"] in controls["authoring_preferences"].children[1].children
    assert controls["ai_usage"] not in controls["editor_shell"].children

    controls["top_nav"].value = "Logs"

    assert controls["authoring_information"] not in controls["right_pane"].children
    assert controls["ai_usage"] in controls["right_pane"].children
    assert controls["top_nav"] in controls["contract_nav_row"].children


@pytest.mark.parametrize("override", [
    {"ai_model": "gpt-6"}, {"ai_reasoning_effort": "extreme"}, {"ai_verbosity": "minimal"},
])
def test_invalid_widget_ai_override_preserves_manual_editor(widget_runtime, override):
    """A bad AI override disables assistance and preserves the manual editor."""
    state = module.widget_data_contract(table_id="orders", **override)
    _choose_entry(state["_controls"])
    state["_controls"]["open"].click()
    assert state["current"] is not None
    assert state["_controls"]["rerun_table_description"].disabled
    assert "ai_enrichment" in state["_ai_unavailable"]


def test_authoring_ai_callbacks_reach_real_helpers_with_one_configuration(widget_runtime, monkeypatch):
    """Trace widget callbacks through prompt building and JSON validation to the provider boundary."""
    enrichment = importlib.import_module("fabricops_kit.widgets.enrichment_shared")
    settings = widget_runtime["ai_enrichment"]
    settings.update({"enabled": True, "model_deployment_name": "gpt-5-mini", "reasoning_effort": "low"})
    calls = []

    def invoke(prompt, **kwargs):
        calls.append((prompt, kwargs))
        kwargs["usage"].append({"model": kwargs["ai_config"]["model_deployment_name"],
                                "operation": kwargs["operation"], "statistics": [{"input_tokens": 12}]})
        operation = kwargs["operation"]
        if operation == "grain_key":
            return '```json\n{"grain":"One order", "rationale":"Governed context"}\n```'
        if operation == "business_rule_ai":
            return '[{"requirement":"Positive values", "rule_type":"range", "columns":["column_0"], "parameters":{"minimum":0,"minimum_inclusive":true,"maximum_inclusive":true}, "rationale":"Requested minimum"}]'
        return "Suggested description"

    monkeypatch.setattr(enrichment, "invoke_fabric_ai", invoke)
    state = module.widget_data_contract(
        table_id="orders", contract_version=1,
        ai_model="gpt-5.1", ai_reasoning_effort="high", ai_verbosity="medium",
    )
    assert calls == []
    _choose_entry(state["_controls"])
    state["_controls"]["open"].click()
    controls = state["_controls"]
    assert calls == []
    for button in ("suggest_grain", "rerun_column_description", "rerun_table_description"):
        controls[button].click()
    controls["business_columns"].value = ()
    controls["business_requirement"].value = "column_0 must be positive"
    controls["resolve_business_rule"].click()
    assert not state["_ai_failure"], state["_ai_failure"]
    assert {kwargs["operation"] for _, kwargs in calls} == {
        "table_enrichment", "column_enrichment", "grain_key", "business_rule_ai",
    }
    sessions = [kwargs["spark_session"] for _, kwargs in calls]
    assert all(session is sessions[0] for session in sessions)
    for _, kwargs in calls:
        assert kwargs["ai_config"]["model_deployment_name"] == "gpt-5.1"
        assert kwargs["ai_config"]["reasoning_effort"] == "high"
        assert kwargs["ai_config"]["verbosity"] == "medium"
    assert any("configured table description prompt" in prompt for prompt, _ in calls)
    assert len(state["ai_usage"]) == len(calls)
    assert "input_tokens" in controls["ai_usage"].value
    assert not state["_ai_failure_diagnostic"]


@pytest.mark.parametrize("enabled", [True, False])
def test_manual_path_never_initializes_or_invokes_ai_even_when_callbacks_clicked(widget_runtime, monkeypatch, enabled):
    """Manual authoring stays usable and guarded callbacks cannot accidentally submit AI."""
    enrichment = importlib.import_module("fabricops_kit.widgets.enrichment_shared")
    widget_runtime["ai_enrichment"]["enabled"] = enabled
    monkeypatch.setattr(enrichment, "invoke_fabric_ai", lambda *a, **k: pytest.fail("Unexpected AI request"))
    state = widget_runtime["open"]()
    controls = state["_controls"]
    for section in module._TABS:
        controls["top_nav"].value = section
    controls["column_select"].value = "col-1"
    controls["table_description"].value = "Manual business description"
    controls["column_description"].value = "Manual column description"
    assert not controls["table_description"].disabled
    assert not controls["table_grain"].disabled
    assert not controls["column_description"].disabled
    assert state["ai_usage"] == []
    assert state["_ai_diagnostics"] == {}


def test_ai_diagnostics_are_scoped_to_instance_and_retry_operation(widget_runtime, monkeypatch):
    """Recovering one operation preserves another failure and never mutates a second widget."""
    state, _ = _generate_initial_suggestions(widget_runtime, monkeypatch)
    second = widget_runtime["start"]()
    controls = state["_controls"]

    def failure(*args, **kwargs):
        raise RuntimeError("provider execution failure private context")

    monkeypatch.setattr(module, "suggest_enrichment", failure)
    controls["rerun_table_description"].click()
    controls["rerun_column_description"].click()
    scope = next(iter(state["_ai_diagnostics"]))
    assert set(state["_ai_diagnostics"][scope]) == {"table_enrichment", ("col-0", "enrichment")}
    assert second["_ai_diagnostics"] == {} and not second["_ai_failure"]
    monkeypatch.setattr(module, "suggest_enrichment", lambda *a, **k: {"Description": "Recovered"})
    controls["rerun_table_description"].click()
    assert set(state["_ai_diagnostics"][scope]) == {("col-0", "enrichment")}
    assert state["_ai_failure"]
    controls["rerun_column_description"].click()
    assert state["_ai_diagnostics"][scope] == {}
    assert not state["_ai_failure"] and not state["_ai_failure_diagnostic"]


@pytest.mark.parametrize("value, expected", [
    ("2026-09-26T02:45:00Z", "26 Sep 2026, 10:45"),
    ("2026-09-26T04:45:00+02:00", "26 Sep 2026, 10:45"),
    ("2026-09-26T02:45:00", "26 Sep 2026, 02:45"),
    (None, "Unknown"),
    ("unparseable", "unparseable"),
])
def test_runtime_timestamps_use_audit_timezone(widget_runtime, monkeypatch, value, expected):
    """Profile provenance and participation use the same configured audit zone."""
    widget_runtime["config"].audit_timezone = "Asia/Singapore"
    module = importlib.import_module("fabricops_kit.widgets.widget_data_contract")
    monkeypatch.setattr(module.contracts, "get_asset_runtime_context", lambda **_kwargs: {
        "latest_profile": {"committed_at": value},
        "participation": [{"last_seen": value}],
    })
    controls = widget_runtime["open"]()["_controls"]
    controls["table_context"].selected_index = 0
    summary = controls["table_context"].children[0].value
    assert f" · {expected}</div>" in summary
    assert f"title='{expected}'>{expected}</td>" in summary


def test_open_loads_profile_and_participation_once_for_expanded_context(widget_runtime, monkeypatch):
    """Open context by default and reuse its metadata on subsequent expansions."""
    reads = []
    original = module.contracts.get_asset_runtime_context

    def load_context(**kwargs):
        reads.append(kwargs)
        return original(**kwargs)

    monkeypatch.setattr(module.contracts, "get_asset_runtime_context", load_context)
    controls = widget_runtime["open"]()["_controls"]
    assert len(reads) == 0
    assert controls["table_context"].selected_index is None
    controls["table_context"].selected_index = 0
    assert "Pipeline usage" in controls["table_context"].children[0].value
    controls["table_context"].selected_index = None
    controls["table_context"].selected_index = 0
    assert len(reads) == 1


def test_wide_table_navigation_reuses_bulk_profiles_without_ai(widget_runtime, monkeypatch):
    """Navigating sixty columns adds neither Spark profile reads nor AI requests."""
    module = importlib.import_module("fabricops_kit.widgets.widget_data_contract")
    widget_runtime["catalogue"][:] = _catalogue_rows(60)
    _capture_fixture_columns(widget_runtime)
    profiles = {f"col-{index}": {"kind": "profile", "profile": {"row_count": 10},
                "values": [{"value": f"sample-{index}", "count": 1, "percent": 10}]}
                for index in range(59)}
    monkeypatch.setattr(module.contracts, "get_asset_runtime_context", lambda **_kwargs: {
        "profile_contexts": profiles,
    })
    state, captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    controls["top_nav"].value = "Columns"
    before = {key: len(value) for key, value in captures.items()}
    for index in range(60):
        controls["column_select"].value = f"col-{index}"
        if index < 59:
            assert f"sample-{index}" in controls["profile_context"].value
    assert "Not yet profiled" in controls["profile_context"].value
    assert widget_runtime["calls"]["profiles"] == []
    assert {key: len(value) for key, value in captures.items()} == before


def test_spark_datetime_uses_process_zone_before_audit_zone(widget_runtime, monkeypatch):
    """A naive Spark collection is process-local even when the audit zone differs."""
    import time
    from datetime import datetime

    if not hasattr(time, "tzset"):
        pytest.skip("Process timezone switching requires POSIX time.tzset().")

    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        # 22:45 in New York is 02:45 UTC and 10:45 in Singapore.
        test_runtime_timestamps_use_audit_timezone(
            widget_runtime, monkeypatch, datetime(2026, 9, 25, 22, 45), "26 Sep 2026, 10:45"
        )
    finally:
        monkeypatch.undo()
        time.tzset()


def test_ai_progress_precedes_work_and_recovers_after_failure(widget_runtime, monkeypatch):
    """Blocking AI stays on the notebook thread with visible progress and safe retry controls."""
    import threading

    state, _ = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    caller_thread = threading.get_ident()
    observed = []
    def fail(*_args, **_kwargs):
        progress = controls["operation_progress"].value
        assert "Generating column description" in progress
        assert "<progress " in progress and "aria-busy='true'" in progress
        assert "value=" not in progress  # Unknown duration uses indeterminate progress.
        assert controls["rerun_column_description"].disabled
        assert controls["column_select"].disabled
        assert controls["top_nav"].disabled
        assert threading.get_ident() == caller_thread
        observed.append(progress)
        raise RuntimeError("temporary timeout")
    monkeypatch.setattr(module, "suggest_enrichment", fail)
    controls["rerun_column_description"].click()
    assert len(observed) == 1
    assert state["_busy_depth"] == 0
    assert not controls["rerun_column_description"].disabled
    assert not controls["column_select"].disabled
    assert not controls["top_nav"].disabled
    assert controls["accept_column_description"].disabled
    assert controls["operation_progress"].value == ""
    assert state["_operation_timings"][-1]["seconds"] >= 0


def test_save_progress_precedes_write_and_restores_controls(widget_runtime, monkeypatch):
    """A failed Metadata write leaves the draft editable and clears its busy state."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["table_description"].value = "Unsaved draft"
    def fail(**_kwargs):
        assert "Saving Data Contract" in controls["operation_progress"].value
        assert "<progress " in controls["operation_progress"].value
        assert controls["save_data_contract"].disabled
        assert controls["change_table"].disabled
        raise RuntimeError("write unavailable")
    monkeypatch.setattr(module.contracts, "save_contract_draft", fail)
    controls["save_data_contract"].click()
    assert "write unavailable" in state["message"]
    assert state["dirty"]
    assert controls["table_description"].value == "Unsaved draft"
    assert not controls["save_data_contract"].disabled
    assert not controls["change_table"].disabled
    assert state["_busy_depth"] == 0


def test_review_is_built_only_when_opened_and_refreshes_after_edits(widget_runtime, monkeypatch):
    """Opening and editing skip the full Review representation until it is visible."""
    builds = []
    original = module._manifest_sections
    def build(*args, **kwargs):
        builds.append(True)
        return original(*args, **kwargs)
    monkeypatch.setattr(module, "_manifest_sections", build)
    state = widget_runtime["open"]()
    controls = state["_controls"]
    assert builds == []
    controls["top_nav"].value = "Review"
    assert len(builds) == 1
    controls["top_nav"].value = "Table"
    controls["column_description"].value = "Updated description for Review"
    assert len(builds) == 1
    controls["top_nav"].value = "Review"
    assert len(builds) == 2
    assert "Updated description for Review" in controls["manifest_preview"].value


def test_reopening_releases_old_editor_models(widget_runtime):
    """Repeated editor sessions close old controls and keep live model counts bounded."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    counts = []
    for _ in range(4):
        previous = controls["column_description"]
        controls["change_table"].click()
        _choose_entry(controls)
        controls["open"].click()
        assert previous.closed
        assert previous.layout.closed
        assert not controls["column_description"].closed
        counts.append(len(widget_runtime["models"]))
    assert max(counts) - min(counts) <= 6
    assert not controls["change_table"].closed
    assert not controls["authoring_information"].closed


def test_discard_and_clear_does_not_reload_or_generate_ai(widget_runtime, monkeypatch):
    """Clearing the editor must not load profiles or make billable AI requests."""
    state, captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    controls["table_description"].value = "Discard this change"
    reads = len(widget_runtime["calls"]["review"])
    ai_calls = {key: len(value) for key, value in captures.items()}
    controls["discard_data_contract"].click()
    controls["confirm_discard_data_contract"].click()
    assert state["current"] is None
    assert not state["dirty"]
    assert len(widget_runtime["calls"]["review"]) == reads
    assert {key: len(value) for key, value in captures.items()} == ai_calls


def test_authoring_text_commits_on_blur_while_search_stays_live(widget_runtime):
    """Typing a long description must not assemble a complete contract per character."""
    controls = widget_runtime["open"]()["_controls"]
    for key in ("table_description", "table_grain", "column_description", "pii_reason",
                "manual_expression", "business_requirement"):
        assert controls[key].continuous_update is False
    assert controls["column_search"].continuous_update is True


def test_column_search_avoids_transient_selection_and_preserves_edits(monkeypatch):
    """Real selection widgets reset their index when options change; hydrate only the final choice."""
    real_widgets = pytest.importorskip("ipywidgets")
    runtime = widget_runtime.__wrapped__(monkeypatch)
    runtime["catalogue"][:] = _catalogue_rows(60)
    _capture_fixture_columns(runtime)
    monkeypatch.setattr(module.shared, "require_ipywidgets", lambda: real_widgets)
    state = runtime["open"]()
    controls = state["_controls"]
    controls["top_nav"].value = "Columns"
    controls["column_select"].value = "col-11"
    controls["column_description"].value = "Retain this column description"
    rendered = []
    original = module._profile_html
    def render_profile(value):
        rendered.append(value)
        return original(value)
    monkeypatch.setattr(module, "_profile_html", render_profile)
    try:
        controls["column_search"].value = "column_1"
        assert controls["column_select"].value == "col-11"
        assert controls["column_description"].value == "Retain this column description"
        assert rendered == []
        controls["column_search"].value = "column_2"
        assert controls["column_select"].value == "col-2"
        assert len(rendered) == 1
        controls["column_search"].value = ""
        assert len(rendered) == 1
        controls["column_select"].value = "col-11"
        assert controls["column_description"].value == "Retain this column description"
    finally:
        state["_dispose_editor"]()
        controls["page"].close()


def test_datatype_change_keeps_profile_visible_without_new_reads(widget_runtime):
    """Rehydrating the active Column editor must not leave the profile placeholder behind."""
    widget_runtime["catalogue"][0]["columns_json"][0]["data_type"] = "string"
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["top_nav"].value = "Columns"
    before = controls["profile_context"].value
    reads = list(widget_runtime["calls"]["profiles"])
    assert "Row count" in before
    controls["datatype_choice"].value = "string"
    assert controls["profile_context"].value == before
    assert widget_runtime["calls"]["profiles"] == reads


def test_profile_without_metrics_explains_empty_display():
    """A metadata-only profile record must not render as a blank paragraph."""
    assert "no metrics were recorded" in module._profile_html({
        "kind": "profile", "profile": {"profile_id": "profile-1", "column_id": "col-0"},
    })
    assert "&lt;workspace&gt;" in module._profile_html({
        "kind": "unavailable", "message": "No profile found in <workspace>.",
    })


def test_profile_cache_keeps_workspace_results_separate(widget_runtime, monkeypatch):
    """A missing profile in one observation must not hide a profile in another workspace."""
    original = module.contracts.list_contract_governance_state
    def list_state(**kwargs):
        result = original(**kwargs)
        result["tables"] = [*result["tables"], {**result["tables"][0], "asset_workspace_id": "prod"}]
        return result
    calls = []
    def profile_context(*, active_workspace_id, **_kwargs):
        calls.append(active_workspace_id)
        if active_workspace_id == "dev":
            return {"kind": "unavailable", "message": "No profile in dev."}
        return {"kind": "profile", "profile": {"row_count": 42}}
    monkeypatch.setattr(module.contracts, "list_contract_governance_state", list_state)
    monkeypatch.setattr(module.contracts, "get_column_profile_context", profile_context)
    state = widget_runtime["open"]()
    assert state["load_profile_context"]("col-0")["kind"] == "unavailable"
    state["_controls"]["workspace_select"].value = "prod"
    assert state["load_profile_context"]("col-0")["profile"]["row_count"] == 42
    assert calls == ["dev", "prod"]


@pytest.mark.parametrize("action", ["change_table", "discard_data_contract"])
def test_invalid_unstaged_edits_require_discard_confirmation(widget_runtime, action):
    """Invalid text is still unsaved work, even before a valid record can be staged."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    maximum_age = controls["table_guardrails"]["freshness"]["parameters"][1]
    maximum_age.value = "invalid age"
    assert not state["dirty"]
    assert "table.freshness" in state["_validation_errors"]
    controls[action].click()
    assert state["current"] is not None
    assert maximum_age.value == "invalid age"
    confirmation = "table_exit_confirm" if action == "change_table" else "discard_data_contract_confirm"
    assert controls[confirmation].layout.display == ""
    assert widget_runtime["calls"]["draft"] == []


@pytest.mark.parametrize("action", ["save_data_contract", "freeze"])
def test_notebook_actions_cannot_bypass_editor_validation(widget_runtime, action):
    """Returned notebook actions enforce the same validation as the visible buttons."""
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["table_guardrails"]["freshness"]["parameters"][1].value = "invalid age"
    with pytest.raises(ValueError, match="Complete the current draft configuration"):
        state[action]()
    assert widget_runtime["calls"]["draft"] == []
    assert widget_runtime["calls"]["freeze"] == 0
    assert state["current"] is not None


@pytest.mark.parametrize("action", ["save", "freeze"])
def test_optional_ai_failure_does_not_block_valid_manual_work(widget_runtime, monkeypatch, action):
    """An unaccepted AI request must not become a validation error on the authored contract."""
    state, _ = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    def fail(*_args, **_kwargs):
        raise RuntimeError("temporary provider timeout")
    monkeypatch.setattr(module, "suggest_business_rule", fail)
    controls["resolve_business_rule"].click()
    assert "business_rule_ai" in state["_validation_errors"]
    if action == "save":
        controls["table_description"].value = "Valid manually authored description"
        controls["save_data_contract"].click()
        assert len(widget_runtime["calls"]["draft"]) == 1
        saved = widget_runtime["calls"]["draft"][0]
        assert any(row.get("value") == "Valid manually authored description"
                   for row in saved["enrichment"]["table"])
    else:
        state["freeze"]()
        assert widget_runtime["calls"]["freeze"] == 1, state["message"]


def test_empty_column_search_hides_editor_and_disables_ai(widget_runtime, monkeypatch):
    """No matching column means no editable stale column and no model requests for an empty identity."""
    state, captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    controls = state["_controls"]
    controls["top_nav"].value = "Columns"
    controls["column_description"].value = "Keep this authored description"
    before = {key: len(value) for key, value in captures.items()}
    controls["column_search"].value = "no-such-column"
    assert controls["column_select"].value is None
    assert controls["right_pane"].children[-1] is controls["empty_column"]
    assert controls["column_select"] in controls["right_pane"].children
    for key in ("rerun_column_description", "accept_column_description"):
        assert controls[key].disabled
        controls[key].click()
    assert {key: len(value) for key, value in captures.items()} == before
    assert "" not in next(iter(state["_ai_suggestions"].values()))["columns"]
    controls["top_nav"].value = "Table"
    controls["top_nav"].value = "Columns"
    assert controls["right_pane"].children[-1] is controls["empty_column"]
    assert controls["column_select"] in controls["right_pane"].children
    controls["column_search"].value = ""
    assert controls["column_select"].value == "col-0"
    assert controls["column_description"].value == "Keep this authored description"
    assert controls["right_pane"].children != (controls["empty_column"],)
    assert not controls["rerun_column_description"].disabled


def test_ai_usage_totals_cached_pricing_and_reasoning_are_not_double_counted():
    """Price each model separately and treat cached/reasoning tokens as included breakdowns."""
    usage = module.render_ai_usage([
        {"operation": "column_enrichment", "model": "gpt-5-mini", "statistics": [{
            "input_tokens": 1000, "output_tokens": 100, "cached_tokens": 200, "reasoning_tokens": 80,
        }]},
        {"operation": "table_enrichment", "model": "gpt-5.1", "statistics": [{
            "input_tokens": 2000, "output_tokens": 200, "cached_tokens": 0, "reasoning_tokens": 0,
        }]},
    ])
    assert "<strong>Total input tokens: 3,000</strong>" in usage
    assert "<strong>Total output tokens: 300</strong>" in usage
    assert "164.877 CU-seconds" in usage
    assert "13.611</td>" in usage
    assert "151.266</td>" in usage
    assert "Column description" in usage
    assert "cached input: 200; reasoning output: 80" in usage
    assert "partial estimate" not in usage


def test_ai_usage_missing_statistics_are_partial_not_zero():
    """Unavailable usage must not look like free requests or complete totals."""
    records = [
        {"operation": "column_enrichment", "model": "gpt-5-mini", "statistics": [{
            "input_tokens": 1000, "output_tokens": 100, "cached_tokens": 0,
        }]},
        {"operation": "sensitive_data", "model": "gpt-5-mini", "statistics": None},
    ]
    usage = module.render_ai_usage(records)
    assert "Total input tokens: 1,000 (partial)" in usage
    assert "Total output tokens: 100 (partial)" in usage
    assert "15.123 CU-seconds" in usage
    assert "partial estimate" in usage
    assert "Unavailable" in usage
    unavailable = module.render_ai_usage(records[1:])
    assert "Total input tokens: Unavailable" in unavailable
    assert "Estimated AI capacity: <strong>Unavailable</strong>" in unavailable


def test_ai_usage_missing_cache_is_explicit_and_unknown_models_are_not_priced():
    """Avoid a fabricated rate for unknown models and disclose the no-cache assumption."""
    usage = module.render_ai_usage([{
        "operation": "<script>", "model": "unknown", "statistics": [{"input_tokens": 0, "output_tokens": 0}],
    }])
    assert "Total input tokens: 0" in usage
    assert "Total output tokens: 0" in usage
    assert "Estimated AI capacity: <strong>Unavailable</strong>" in usage
    assert "&lt;script&gt;" in usage and "<script>" not in usage
    usage = module.render_ai_usage([{
        "operation": "column_enrichment", "model": "gpt-5-mini", "statistics": [{"input_tokens": 1000, "output_tokens": 100}],
    }])
    assert "15.123 CU-seconds" in usage
    assert "assumes no cached-input discount" in usage


@pytest.mark.parametrize("value", [None, -1, 1.5, float("nan"), True])
def test_ai_usage_invalid_counts_do_not_become_measured_tokens(value):
    """Keep missing, malformed and negative counts out of measured totals and estimates."""
    usage = module.render_ai_usage([{
        "operation": "table_enrichment", "model": "gpt-5.1", "statistics": [{"input_tokens": value, "output_tokens": 10}],
    }])
    assert "Total input tokens: Unavailable" in usage
    assert "Estimated AI capacity: <strong>Unavailable</strong>" in usage


def test_ai_usage_without_requests_shows_zero_and_no_calls():
    """A new widget reports zero usage without requiring a provider request."""
    usage = module.render_ai_usage([])
    assert "Total input tokens: 0" in usage
    assert "Total output tokens: 0" in usage
    assert "No AI requests made" in usage
    assert "0.000 CU-seconds" in usage


def test_ai_usage_reports_unconfirmed_audit_without_exposing_storage_details():
    """Audit outages are visible in the widget's existing usage area."""
    usage = module.render_ai_usage([{
        "model": "gpt-5-mini", "statistics": [{"input_tokens": 5, "output_tokens": 2}],
        "persistence_status": "unconfirmed", "persistence_error_type": "PermissionError",
    }])
    assert "1 AI usage audit write(s) unconfirmed" in usage
    assert "private storage error" not in usage
    assert "Total input tokens: 5" in usage


@pytest.mark.parametrize("button,expected", [
    ("suggest_grain", "grain"),
    ("rerun_table_description", "enrichment"),
    ("rerun_column_description", "enrichment"),
])
def test_contextual_ai_click_generates_only_its_own_suggestion(widget_runtime, monkeypatch, button, expected):
    """An explicit contextual request must not fan out into other billable operations."""
    captures = _enable_ai(widget_runtime, monkeypatch)
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls[button].click()
    assert {key: len(items) for key, items in captures.items()} == {
        key: int(key == expected) for key in captures
    }
    assert not state["dirty"]
    assert widget_runtime["calls"]["draft"] == []
    before = {key: list(items) for key, items in captures.items()}
    scope = next(iter(state["_ai_suggestions"]))
    cached = json.loads(json.dumps(state["_ai_suggestions"][scope]))
    for section in module._TABS:
        controls["top_nav"].value = section
    controls["column_select"].value = "col-1"
    controls["column_select"].value = "col-0"
    assert captures == before
    assert state["_ai_suggestions"][scope] == cached
    controls[button].click()
    assert len(captures[expected]) == 2


@pytest.mark.parametrize("button,service", [
    ("suggest_grain", "suggest_grain_key"),
    ("rerun_table_description", "suggest_enrichment"),
    ("rerun_column_description", "suggest_enrichment"),
    ("resolve_business_rule", "suggest_business_rule"),
])
def test_running_ai_action_rejects_duplicate_dispatch(widget_runtime, monkeypatch, button, service):
    """Disabled buttons and the busy guard reject reentrant generation callbacks."""
    _enable_ai(widget_runtime, monkeypatch)
    state = widget_runtime["open"]()
    control = state["_controls"][button]
    attempts = []
    def generate(*args, **kwargs):
        attempts.append(service)
        assert control.disabled
        control.click()
        # Also exercise a queued/direct callback dispatch that bypasses disabled UI.
        for callback in control._click_handlers:
            callback(control)
        raise RuntimeError("Temporary provider failure")
    monkeypatch.setattr(module, service, generate)
    control.click()
    assert attempts == [service]
    assert not control.disabled
    assert state["_busy_depth"] == 0
    assert not state["_controls"]["table_description"].disabled


def test_cached_grain_and_column_suggestions_survive_editor_refresh(widget_runtime, monkeypatch):
    """Reconstructing controls reuses session proposals without new inference."""
    state, captures = _generate_initial_suggestions(widget_runtime, monkeypatch)
    counts = {key: len(items) for key, items in captures.items()}
    state["discard_data_contract"]()
    controls = state["_controls"]
    assert "One row represents a single order line" in controls["grain_ai"].value
    assert "Suggested column description" in controls["column_description_ai"].value
    assert {key: len(items) for key, items in captures.items()} == counts


@pytest.mark.parametrize('candidates', [[], [{'columns': ['column_0'], 'row_count': 10,
    'distinct_count': 10, 'uniqueness_percent': 100.0, 'null_count': 0}]])
def test_sampled_grain_discovery_is_labelled_and_never_preselects_table_key(widget_runtime, candidates):
    """A sample may suggest no keys or appear unique without proving physical Grain."""
    widget_runtime['catalogue'][0]['profile_key_candidates_json'] = {
        'status': 'resolved' if candidates else 'unresolved', 'max_combination_width': 3,
        'profile_scope': 'bounded_selection', 'profiling_max_rows': 10, 'candidates': candidates}
    state = widget_runtime['open']()
    controls = state['_controls']
    assert 'bounded selection' in controls['grain_profile_evidence'].value
    assert 'full-table uniqueness is unverified' in controls['grain_profile_evidence'].value
    assert tuple(controls['row_key_columns'].value) == ()


def test_lakehouse_freshness_automatically_uses_delta_history(widget_runtime):
    """Lakehouse tables use existing Delta history without requiring temporal columns."""
    for column in widget_runtime["catalogue"][0]["columns_json"]:
        column["data_type"] = "string"
    _capture_fixture_columns(widget_runtime)
    state = widget_runtime["open"]()
    freshness = state["_controls"]["table_guardrails"]["freshness"]
    assert freshness["parameters"][0].value == "metadata"
    assert freshness["parameters"][0].disabled is True
    assert len(freshness["parameters"]) == 3
    assert "Delta transaction" in freshness["display"][-1].value
    freshness["enabled"].value = True
    freshness["parameters"][1].value = "3"
    freshness["parameters"][1].value = "2"
    saved = next(
        item for records in state["_pending_guardrails"].values()
        for item in records.values() if item["guardrail_type"] == "freshness"
    )
    assert module._parameters(saved)["evidence_method"] == "metadata"
    assert "freshness_column" not in module._parameters(saved)


def test_file_runtime_profiles_are_reused_by_column_name(widget_runtime, monkeypatch):
    """File profiles remain Source ID records while the editor uses authored column tokens."""
    from unittest.mock import Mock
    from fabricops_kit.config.shared import build_column_id
    source = module.contracts.file_source_identity(
        asset_workspace_id='dev', item_id='raw-item-id', relative_path='orders.csv', file_format='csv')
    dataset = {**source, 'asset_workspace_id': source['asset_workspace_id'], 'store': 'Bronze', 'configuration_workspace_id': 'dev', 'columns': []}
    monkeypatch.setattr(module.contracts, 'contract_file_datasets', lambda *a, **kw: [dataset])
    original = module.contracts.get_contract_review_state
    def file_review(**kwargs):
        loaded = original(**kwargs)
        loaded['catalogue_rows'] = []
        loaded['payload'] = {**json.loads(loaded['contract']['contract_payload_json']), 'source': source}
        return loaded
    monkeypatch.setattr(module.contracts, 'get_contract_review_state', file_review)
    profile = {'kind': 'profile', 'profile': {'row_count': 42, 'table_id': source['table_id'],
                                           'column_id': build_column_id(source['table_id'], 'column_0')}}
    reader = Mock(return_value={'latest_profile': None, 'column_profiles': {},
        'profile_contexts': {build_column_id(source['table_id'], 'column_0'): profile}, 'lineage': [], 'reader_count': 1, 'writer_count': 0})
    monkeypatch.setattr(module.contracts, 'get_asset_runtime_context', reader)
    state = widget_runtime['open']()
    state['_controls']['table_context'].selected_index = 0
    assert reader.call_args.kwargs['table_id'] == source['table_id']
    assert 'source_id' not in reader.call_args.kwargs
    assert state['load_profile_context']('col-0') == profile


def test_searchable_picker_exposes_all_options_and_keeps_stable_selection():
    """Search and choose in one field, including values beyond the former page size."""
    import ipywidgets as widgets
    picker = module.shared.render_searchable_selector(
        widgets=widgets, label="Dataset", rows=[],
        label_fn=lambda row: row["label"], value_fn=lambda row: row["value"],
        empty_label="Select dataset",
    )
    rows = [{"value": str(index), "label": f"schema.dataset_{index:02d}_with_a_long_name"} for index in range(13)]
    picker["selector"].refresh_rows(rows, "5")
    assert tuple(picker["container"].children) == (picker["search"],)
    assert len(picker["search"].options) == 14
    picker["search"].value = "dataset_12"
    assert picker["selector"].value == "5"
    picker["search"].value = rows[12]["label"]
    assert picker["selector"].value == "12"
    picker["selector"].disabled = True
    assert picker["search"].disabled
    picker["selector"].disabled = False
    assert not picker["search"].disabled


def test_rule_creation_modes_retain_unsaved_manual_input(widget_runtime, monkeypatch):
    """Switching authoring methods changes visibility without rebuilding controls."""
    _enable_ai(widget_runtime, monkeypatch)
    controls = widget_runtime["open"]()["_controls"]
    controls["manual_pattern"].value = "^keep_this$"
    controls["creation_method"].value = "AI-assisted"
    assert controls["creation_body"].children == (controls["ai_rule_editor"],)
    controls["creation_method"].value = "Manual"
    assert controls["creation_body"].children == (controls["manual_rule_editor"],)
    assert controls["manual_pattern"].value == "^keep_this$"


@pytest.mark.parametrize("real_widgets", [False, True])
def test_rule_filter_preserves_selected_rule_and_pending_parameters(widget_runtime, monkeypatch, real_widgets):
    """Searching the collection does not rehydrate or erase the active rule editor."""
    if real_widgets:
        import ipywidgets as widgets
        monkeypatch.setattr(module.shared, "require_ipywidgets", lambda: widgets)
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["top_nav"].value = "Data Quality"
    selected = controls["business_saved"].options[2][1]
    controls["business_saved"].value = selected
    controls["business_tolerance"].value = "3.5"
    controls["rule_search"].value = "no other matching rules"
    assert controls["business_saved"].value == selected
    assert controls["business_tolerance"].value == "3.5"
    assert len(controls["business_saved"].options) == 2
    controls["top_nav"].value = "Table"
    controls["top_nav"].value = "Data Quality"
    assert controls["business_saved"].value == selected
    assert controls["business_tolerance"].value == "3.5"
    assert widget_runtime["calls"]["draft"] == []


def test_constructor_hints_are_consumed_before_later_upstream_changes(widget_runtime):
    """Constructor defaults cannot resurrect a cleared dataset or contract version."""
    controls = widget_runtime["start"]()["_controls"]
    controls["workspace_select"].value = "dev"
    controls["store_select"].value = "Silver"
    assert controls["table"].value == "orders"
    assert controls["contract"].value == "1"
    controls["store_select"].value = ""
    controls["store_select"].value = "Silver"
    assert controls["table"].value == controls["contract"].value == ""
    assert controls["open"].disabled


@pytest.mark.parametrize("tab", module._TABS)
def test_context_only_leads_table_and_review_and_timings_live_in_logs(widget_runtime, tab):
    """Context and diagnostics occupy their chosen tabs without adding global chrome."""
    controls = widget_runtime["open"]()["_controls"]
    controls["top_nav"].value = tab
    children = controls["right_pane"].children
    assert f">{tab}</h3>" not in _sidebar_text(controls["right_pane"])
    if tab in {"Table", "Review"}:
        assert children[0].children == (controls["table_context"],)
    else:
        assert not any(controls["table_context"] in getattr(child, "children", ()) for child in children)
    assert (controls["timing_panel"] in children) == (tab == "Logs")
    assert controls["timing_panel"] not in controls["page"].children
    if tab == "Logs":
        assert "Performance timings" in controls["timing_panel"].value
        assert controls["ai_usage"] in children
        assert controls["authoring_information"] not in children


@pytest.mark.parametrize("real_widgets", [False, True])
def test_logs_timing_widget_survives_reopening_editor(widget_runtime, monkeypatch, real_widgets):
    """Diagnostics keep their comm while disposable editor controls are replaced."""
    if real_widgets:
        import ipywidgets as widgets
        monkeypatch.setattr(module.shared, "require_ipywidgets", lambda: widgets)
    state = widget_runtime["open"]()
    controls = state["_controls"]
    timings = controls["timing_panel"]
    controls["top_nav"].value = "Logs"
    controls["change_table"].click()
    _choose_entry(controls)
    controls["open"].click()
    controls["top_nav"].value = "Logs"
    assert timings in controls["right_pane"].children
    assert not getattr(timings, "closed", False)
    if real_widgets:
        assert timings.comm is not None


@pytest.mark.parametrize("failure", [False, True])
def test_sensitivity_assessment_uses_the_current_tab_and_existing_descriptions(widget_runtime, monkeypatch, failure):
    """Table and column actions share one panel without redundant scope/meaning inputs."""
    state = widget_runtime["open"]()
    c = state["_controls"]
    assert not {"sensitivity_scope", "sensitivity_category", "sensitivity_target", "sensitivity_linkage"} & c.keys()
    assert c["sensitivity_panel"] in c["right_pane"].children
    c["table_description"].value = "Unsaved dataset purpose"
    calls = []
    def assess(reference, **request):
        calls.append((reference, request))
        return {"ai_status": "provider_error" if failure else "completed",
            "ai_error_message": "Check tenant access & capacity." if failure else None, "classification": None, "minimum_handling_classification": "Restricted",
            "scope": {"kind": "full_table"}, "human_review_required": True,
            "columns": [{"column_name": name, "classification": None, "assessment_method": "inconclusive",
                         "human_review_required": True, "evidence": [], "rationale": "Needs review."}
                        for name in request["column_definitions"]],
            "limitations": [], "residual_risks": [], "dataset_findings": [], "recommended_treatments": []}
    monkeypatch.setattr(module, "assess_sensitivity_profile", assess)
    monkeypatch.setattr(module.shared, "sensitivity_review_editor", lambda widgets, *a, **k: {"container": widgets.HTML()})
    c["run_assessment"].click()
    assert ("Check tenant access &amp; capacity." in c["sensitivity_output"].value) is failure
    assert "column_id" not in calls[-1][0]["assessment_reference"]
    assert calls[-1][1]["description"] == "Unsaved dataset purpose"
    assert set(calls[-1][1]["column_definitions"]) == {"column_0", "column_1"}
    c["top_nav"].value = "Columns"
    assert c["sensitivity_panel"] in c["right_pane"].children
    assert "apply_assessed_classification" not in c
    c["column_description"].value = "Unsaved selected-column purpose"
    c["run_assessment"].click()
    assert calls[-1][0]["assessment_reference"]["column_id"] == "col-0"
    assert calls[-1][1]["description"] == "Unsaved selected-column purpose"
    assert calls[-1][1]["column_definitions"] == {"column_0": {"description": "Unsaved selected-column purpose"}}
    assert "sensitive_linkage" not in calls[-1][1] and "target_classification" not in calls[-1][1]
    c["top_nav"].value = "Table"
    assert "apply_assessed_classification" not in c
    assert "Run the assessment again" in c["sensitivity_output"].value
    assert widget_runtime["calls"]["draft"] == []


def test_external_assessment_import_uses_shared_review_and_stages_history(widget_runtime, monkeypatch):
    """External JSON enters the existing editor and Apply stages without a Metadata write."""
    from copy import deepcopy
    from fabricops_kit.data_contract import shared as contracts
    from tests.unit.test_unified_sensitivity_assessment import prepared, response
    pending = prepared()
    pending["columns"][0]["column_name"] = "column_0"
    pending["columns"][1]["column_name"] = "column_1"
    pending["assessment_request"]["references"] = {"c0": "column_0", "c1": "column_1"}
    pending.pop("policy_version", None)
    calls, reviews = [], []
    def assess(reference, **kwargs):
        calls.append(kwargs)
        return deepcopy(pending)
    def review(widgets, assessment, **kwargs):
        reviews.append((assessment, kwargs["stage"]))
        return {"container": widgets.HTML("Shared review")}
    monkeypatch.setattr(module, "assess_sensitivity_profile", assess)
    monkeypatch.setattr(module.shared, "sensitivity_review_editor", review)
    state = widget_runtime["open"]()
    controls = state["_controls"]
    controls["assessment_method"].value = "external_ai"
    controls["run_assessment"].click()
    assert not reviews
    assert "response_schema" in controls["external_prompt"].value
    assert calls[-1]["context"]["_assessment_method"] == "external_ai"
    assert calls[-1]["ai_sample_values"] is False
    controls["external_response"].value = json.dumps(response(pending["assessment_request"]))
    controls["external_import"].click()
    assert len(reviews) == 1 and reviews[0][0]["assessment_method"] == "external_ai"
    assert reviews[0][0]["ai_status"] == "completed"
    assert widget_runtime["calls"]["draft"] == []
    # Review service validation has separate real-control tests; exercise the owner staging callback here.
    from tests.unit.test_dataset_stewardship import review_runtime as fixture
    with pytest.MonkeyPatch.context() as review_patch:
        reviewed = fixture.__wrapped__(review_patch)
        provenance = contracts.review_sensitivity_assessment(reviewed["assessment"], reviewed["decisions"], context={"config": {}}, spark_session=None)
    decisions = {"dataset": {"classification": "Confidential", "rationale": ""},
        "column:column_0": {"classification": "Restricted", "rationale": ""},
        "column:column_1": {"classification": "Restricted", "rationale": ""}}
    saved_revision = state["current"]["contract"]["contract_payload_json"]
    reviews[0][1](decisions, provenance)
    assert state["current"]["contract"]["contract_payload_json"] == saved_revision
    assert state["dirty"]
    assert state["manifest"]["sensitivity_assessment"]["history"] == [provenance]
    assert widget_runtime["calls"]["draft"] == []
    # Changing method invalidates the old exchange rather than reusing a different dataset's response.
    state["_controls"]["assessment_method"].value = "external_ai"
    state["_controls"]["run_assessment"].click()
    state["_controls"]["table_description"].value = "Changed business context"
    assert state["_controls"]["external_import"].disabled


@pytest.mark.parametrize("fresh_request", [None, {"context_hash": "new-approval"}])
def test_embedded_review_rechecks_current_protection_before_staging(widget_runtime, monkeypatch, fresh_request):
    """A new Contract approval or unavailable context invalidates an embedded review."""
    from copy import deepcopy
    from tests.unit.test_unified_sensitivity_assessment import prepared
    baseline = prepared()
    baseline.update(ai_status="completed", assessment_method="embedded_ai")
    baseline.pop("policy_version", None)
    baseline["columns"][0]["column_name"] = "column_0"
    baseline["columns"][1]["column_name"] = "column_1"
    changed = {**deepcopy(baseline), "assessment_request": fresh_request}
    results = iter([baseline, changed])
    reviews = []
    monkeypatch.setattr(module, "assess_sensitivity_profile", lambda *a, **k: deepcopy(next(results)))
    def editor(widgets, assessment, **kwargs):
        reviews.append(kwargs["stage"])
        return {"container": widgets.HTML()}
    monkeypatch.setattr(module.shared, "sensitivity_review_editor", editor)
    state = widget_runtime["open"]()
    saved = state["current"]["contract"]["contract_payload_json"]
    state["_controls"]["run_assessment"].click()
    assert len(reviews) == 1
    with pytest.raises(ValueError, match="inputs changed"):
        reviews[0]({}, {})
    assert state["current"]["contract"]["contract_payload_json"] == saved
    assert not state["_pending_assessments"]
    assert not widget_runtime["calls"]["draft"]


@pytest.mark.parametrize("ownership", [{"status": "unresolved", "reason": "no_owner"}, {"status": "conflict"}, {"status": "resolved", "steward_id": "inactive"}])
def test_assessment_attempted_with_unresolved_dataset_steward(widget_runtime, monkeypatch, ownership):
    """Ownership limits approval separately from either AI request path."""
    monkeypatch.setattr(module.contracts, "dataset_stewardship", lambda *a, **k: ownership)
    provider = Mock(side_effect=RuntimeError("Assessment transport reached"))
    monkeypatch.setattr(module, "assess_sensitivity_profile", provider)
    controls = widget_runtime["open"]()["_controls"]
    assert not controls["run_assessment"].disabled
    controls["run_assessment"].click()
    controls["assessment_method"].value = "external_ai"
    assert not controls["run_assessment"].disabled
    controls["run_assessment"].click()
    assert provider.call_count == 2
    assert "Stewardship is unresolved" in controls["assessment_owner_status"].value


def test_assessment_reports_permission_failure(widget_runtime, monkeypatch):
    """A lost team membership produces an actionable error without leaking a prompt."""
    def denied(*a, **k):
        assert k["context"]["_assessment_governed_review"] is True
        raise PermissionError("Only the stewardship team's members can prepare this assessment.")
    monkeypatch.setattr(module, "assess_sensitivity_profile", denied)
    controls = widget_runtime["open"]()["_controls"]
    controls["run_assessment"].click()
    assert "team&#x27;s members" in controls["sensitivity_output"].value
    assert controls["external_prompt"].value == ""
    assert not controls["run_assessment"].disabled


def test_assigning_steward_clears_assessment_limitation_without_reopening(widget_runtime, monkeypatch):
    """The ownership selector clears its limitation without changing AI availability."""
    owner = {"status": "unresolved", "reason": "no_owner"}
    monkeypatch.setattr(module.contracts, "dataset_stewardship", lambda *a, **k: dict(owner))
    def publish(action, values, **kwargs):
        assert action == "assign"
        owner.update(status="resolved", steward_id=values["steward_id"])
        return {"revision": 1}
    monkeypatch.setattr(module.contracts, "publish_stewardship_change", publish)
    controls = widget_runtime["open"]()["_controls"]
    assert not controls["run_assessment"].disabled
    controls["stewardship"]["steward"].value = "steward"
    assert not controls["run_assessment"].disabled
    assert controls["assessment_owner_status"].value == ""
