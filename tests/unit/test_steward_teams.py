"""Regression contracts for the restored v0.5.1 individual Data Steward."""
from copy import deepcopy
from importlib import import_module
import json
from unittest.mock import Mock

import pytest

from fabricops_kit.data_contract import shared as services
from fabricops_kit.config.metadata_schemas import (
    RETIRED_METADATA_COLUMNS, metadata_table_schema_registry,
)


def steward(name="Person", contact="person@example.test"):
    """Build a representative individual Data Steward row."""
    return {"steward_id": "original-id", "steward_name": name, "steward_role": "Data Owner",
            "contact": contact, "is_active": True, "custom_fields_json": None}


def test_exact_v051_steward_schema_and_declared_migration():
    """Keep v0.5.1 fields and an explicit retired team policy."""
    fields = metadata_table_schema_registry()["METADATA_DATA_STEWARD"].fieldNames()
    assert fields[:6] == [
        "steward_id", "steward_name", "steward_role", "contact",
        "is_active", "custom_fields_json",
    ]
    assert "team_json" not in fields
    assert RETIRED_METADATA_COLUMNS["METADATA_DATA_STEWARD"] == {"team_json": "custom_fields_json"}


def test_individual_contact_is_only_approval_principal():
    """Authorize only the named individual's Fabric contact."""
    person = steward(contact=" Alice@Example.TEST ")
    roster = services.steward_team_roster(person, require_lead=True)
    assert roster["lead"]["principal_id"] == "alice@example.test"
    assert roster["members"] == []
    registry = {"teams": {"original-id": roster}}
    assert services.steward_team_principals(registry, "original-id") == {"alice@example.test"}
    assert services.steward_team_principals(registry, "original-id", approval=True) == {"alice@example.test"}
    assert services.steward_team_principals(
        registry, "original-id", approval=True, approval_scope="access_sharing"
    ) == {"alice@example.test"}
    with pytest.raises(ValueError):
        services.steward_team_roster(steward(contact=""), require_lead=True)
    assert services.steward_team_roster(steward(contact="office contact person"))["lead"]["principal_id"] == ""


@pytest.mark.parametrize("actor,approval,allowed", [
    ("alice@example.test", False, True),
    ("alice@example.test", True, True),
    ("governor", False, True),
    ("governor", True, False),
    ("unlisted@example.test", False, False),
    ("unlisted@example.test", True, False),
])
def test_current_fabric_identity_gates_governance(monkeypatch, actor, approval, allowed):
    """Require the live sign-in for final approval."""
    registry = {"administrators": ["governor"],
                "teams": {"original-id": services.steward_team_roster(steward(contact="alice@example.test"))}}
    monkeypatch.setattr(services, "stewardship_actor", lambda: actor)
    monkeypatch.setattr(services, "active_registered_stewards", lambda **k: {"original-id"})
    if allowed:
        assert services.require_stewardship_permission(
            registry, steward_id="original-id", context={}, approval=approval
        ) == actor
    else:
        with pytest.raises(PermissionError):
            services.require_stewardship_permission(
                registry, steward_id="original-id", context={}, approval=approval
            )


@pytest.fixture
def store(monkeypatch):
    """Build a guarded in-memory directory."""
    from fabricops_kit.activated_pipeline import shared as metadata
    original = steward()
    state = {"rows": [original], "actor": "person@example.test", "writes": []}
    registry = {"administrators": ["governor"],
                "teams": {"original-id": services.steward_team_roster(original)}}
    monkeypatch.setattr(services, "stewardship_registry", lambda **kw: (registry, {"revision": 1}))
    monkeypatch.setattr(services, "resolve_fabric_context", lambda **kw: ({}, "test", {}))
    monkeypatch.setattr(services, "stewardship_actor", lambda: state["actor"])
    def mutate(table, callback, **kwargs):
        rows, result = callback(deepcopy(state["rows"]))
        state["rows"] = rows
        state["writes"].append(table)
        return result
    monkeypatch.setattr(metadata, "mutate_metadata", mutate)
    return state


def test_individual_steward_can_edit_details_but_not_transfer_identity(store):
    """Allow profile edits but guard identity replacement."""
    old = deepcopy(store["rows"][0])
    updated = {**old, "steward_name": "New displayed name"}
    services.save_steward_team(updated, expected=old, context={}, spark_session=Mock())
    assert store["rows"][0]["steward_id"] == "original-id"
    assert store["rows"][0]["steward_name"] == "New displayed name"
    assert store["writes"] == ["METADATA_DATA_STEWARD"]
    with pytest.raises(ValueError, match="changed"):
        services.save_steward_team(old, expected=old, context={}, spark_session=Mock())
    with pytest.raises(PermissionError, match="Governance"):
        services.save_steward_team(
            {**updated, "contact": "someone-else@example.test"}, expected=updated,
            context={}, spark_session=Mock(),
        )


def test_governance_can_reassign_contact_but_cannot_approve_on_behalf(store):
    """Governance maintains identities without implicit approval."""
    old = deepcopy(store["rows"][0])
    store["actor"] = "governor"
    updated = {**old, "contact": "new-person@example.test", "is_active": False}
    services.save_steward_team(updated, expected=old, context={}, spark_session=Mock())
    assert store["rows"][0]["contact"] == "new-person@example.test"


def test_team_archive_preserves_values_and_uses_explicit_lead():
    """Preserve team history and migrate the known Lead."""
    setup = import_module("fabricops_kit.config.setup_metadata_tables")
    roster = json.dumps({"format_version": 1,
                         "lead": {"name": "Head of HR", "principal_id": "head@example.test"},
                         "members": [{"name": "Support", "principal_id": "manager@example.test",
                                      "access_sharing_delegate": True}]})
    old = {**steward("HR Team", "hr-office@example.test"),
           "custom_fields_json": json.dumps({"group": "HR"}), "team_json": roster}
    before = deepcopy(old)
    migrated = setup._archive_retired_steward_team(old)
    assert old == before
    assert migrated["steward_id"] == old["steward_id"]
    assert migrated["steward_name"] == "Head of HR"
    assert migrated["contact"] == "head@example.test"
    archived = json.loads(migrated["custom_fields_json"])
    assert archived["group"] == "HR"
    assert archived["_retired_steward_team"] == {
        "steward_name": "HR Team", "contact": "hr-office@example.test", "team_json": roster,
    }


@pytest.mark.parametrize("team", [
    "{not json}",
    json.dumps({"members": []}),
    json.dumps({"lead": {"name": "", "principal_id": ""}}),
])
def test_migration_refuses_unknown_approver_without_losing_data(team):
    """Reject unsafe legacy rows without modifying them."""
    setup = import_module("fabricops_kit.config.setup_metadata_tables")
    with pytest.raises(ValueError, match="preserved"):
        setup._archive_retired_steward_team({**steward(), "team_json": team})


def test_configured_directory_alias_preserves_physical_routing(monkeypatch):
    """Respect configured steward metadata routing."""
    from fabricops_kit.activated_pipeline import shared as metadata
    from tests.helpers import agreement_config
    config = agreement_config(metadata_tables={"data_steward": "CUSTOM_STEWARD"})
    assert services.steward_table_name(config) == "CUSTOM_STEWARD"
    monkeypatch.setattr(metadata, "resolve_fabric_context", lambda **kw: (config, "dev", {}))
    captured = []
    monkeypatch.setattr(metadata, "resolve_configured_lakehouse_table",
                        lambda store, table, schema, **kw:
                        captured.append(table) or (None, None, None, "target-path"))
    assert metadata.metadata_path(
        "METADATA_DATA_STEWARD", context={}, physical_table="CUSTOM_STEWARD",
    ) == "target-path"
    assert captured == ["CUSTOM_STEWARD"]
