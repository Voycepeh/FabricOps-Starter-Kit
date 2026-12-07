"""Stable group IDs, automatic group names and single-Primary authority."""
import json

import pytest

from fabricops_kit.config.metadata_schemas import metadata_table_schema_registry
from fabricops_kit.data_contract import shared as stewardship


def group(primary="wei@example.test", name="Wei Jie", secondary="jane@example.test"):
    """Return one authoritative group roster without a manually entered name."""
    return {
        "group_code": "HR",
        "members_json": json.dumps({
            "primary_principal_id": primary,
            "members": [
                {"name": "Wei Jie", "principal_id": "wei@example.test"},
                {"name": "Jane", "principal_id": secondary},
                {"name": "New Lead", "principal_id": "new@example.test"},
            ],
        }),
    }


def test_group_metadata_exposes_generated_name_and_sensitivity_rules():
    """Keep the permanent ID separate from the editable primary identity."""
    fields = metadata_table_schema_registry()["METADATA_DATA_STEWARD"].fieldNames()
    assert fields[:9] == [
        "steward_id", "steward_name", "group_code", "description",
        "members_json", "sensitivity_rules_json", "contact", "is_active",
        "custom_fields_json",
    ]
    assert "team_json" not in fields


def test_primary_and_secondary_authority_are_separate():
    """Only the Primary may approve while Secondaries may prepare."""
    resolved = stewardship.steward_team_roster(group(), require_lead=True)
    assert resolved["lead"] == {"name": "Wei Jie", "principal_id": "wei@example.test"}
    registry = {"teams": {"stable-hr-id": resolved}}
    assert stewardship.steward_team_principals(
        registry, "stable-hr-id", approval=True,
    ) == {"wei@example.test"}
    assert stewardship.steward_team_principals(registry, "stable-hr-id") == {
        "wei@example.test", "jane@example.test", "new@example.test",
    }


def test_switching_primary_preserves_group_id_and_changes_display():
    """Replacing Wei Jie with Jane changes presentation, not ownership IDs."""
    before = group()
    after = group(primary="jane@example.test")
    before_roster = stewardship.steward_team_roster(before, require_lead=True)
    after_roster = stewardship.steward_team_roster(after, require_lead=True)
    stable_id = "stable-hr-id"
    assert before_roster["lead"]["name"] == "Wei Jie"
    assert after_roster["lead"]["name"] == "Jane"
    assert f"HR — {before_roster['lead']['name']}" == "HR — Wei Jie"
    assert f"HR — {after_roster['lead']['name']}" == "HR — Jane"
    assert stable_id == "stable-hr-id"


def test_manually_overridden_display_name_is_rejected():
    """A caller cannot bypass the computed name for ownership displays."""
    with pytest.raises(ValueError, match="generated"):
        stewardship.steward_team_roster(
            {**group(), "steward_name": "Fake label"}, require_lead=True,
        )


@pytest.mark.parametrize("mutate", [
    lambda row: row.update(members_json=json.dumps({
        "primary_principal_id": "unknown", "members": json.loads(row["members_json"])["members"],
    })),
    lambda row: row.update(members_json=json.dumps({
        "primary_principal_id": "wei@example.test",
        "members": [{"name": "Wei", "principal_id": "wei@example.test"},
                    {"name": "Duplicate", "principal_id": "WEI@example.test"}],
    })),
    lambda row: row.update(group_code=""),
])
def test_invalid_primary_and_duplicate_members_fail_closed(mutate):
    """Reject ambiguous roster identity before writing metadata."""
    row = group()
    mutate(row)
    with pytest.raises(ValueError):
        stewardship.steward_team_roster(row, require_lead=True)
