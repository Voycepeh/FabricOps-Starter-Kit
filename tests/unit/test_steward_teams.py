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


@pytest.fixture
def group_widget(monkeypatch):
    """Exercise native widget events without writing to Fabric."""
    import importlib
    from unittest.mock import Mock
    import ipywidgets as widgets
    from tests.helpers import agreement_config, call_with_spark, steward_row

    module = importlib.import_module('fabricops_kit.widgets.widget_data_steward')
    config = agreement_config()
    from types import SimpleNamespace
    config.governance_config = SimpleNamespace(classification_levels={'Open': 'Public', 'Restricted': 'Controlled'})
    saved = steward_row(is_active=False)
    writes = []
    monkeypatch.setattr(module, 'resolve_fabric_context', lambda **_: (config, 'dev', {}))
    monkeypatch.setattr(module, 'require_ipywidgets', lambda: widgets)
    monkeypatch.setattr(module, 'list_data_stewards', lambda *a, **k: [saved])
    monkeypatch.setattr(module, 'build_runtime_audit_fields', lambda **_: {})
    monkeypatch.setattr(module, 'write_widget_metadata_row', lambda **kw: writes.append(kw))
    controls = call_with_spark(Mock(), module.widget_data_steward)
    return controls, writes, saved


def test_widget_primary_succession_retains_id_and_inactive_status(group_widget):
    """A name change keeps the group link, active status and stale-edit token."""
    controls, writes, saved = group_widget
    controls['existing_record'].value = saved['steward_id']
    assert controls['primary'].value == 'steward@example.com'
    person = controls['add_member']()
    person['name'].value = 'Next Primary'
    person['principal_id'].value = 'NEXT@example.test'
    controls['primary'].value = 'next@example.test'
    assert 'Configured Steward — Next Primary' in controls['group_display'].value
    controls['save_button'].click()
    assert len(writes) == 1, controls['status'].value
    assert writes[0]['expected_row'] == saved
    assert writes[0]['row']['steward_id'] == saved['steward_id']
    assert writes[0]['row']['is_active'] is False
    assert writes[0]['row']['steward_name'] == 'Configured Steward — Next Primary'
    assert writes[0]['row']['contact'] == 'next@example.test'
    assert controls['existing_record'].value == ''
    assert not controls['member_rows']


def test_widget_duplicate_members_cannot_save_and_primary_removal_invalidates(group_widget):
    """Native events invalidate duplicate identities and an absent Primary."""
    controls, writes, saved = group_widget
    controls['existing_record'].value = saved['steward_id']
    duplicate = controls['add_member']({'name': 'Duplicate', 'principal_id': 'STEWARD@example.com'})
    assert controls['save_button'].disabled
    controls['save_button'].click()
    assert not writes
    duplicate['container'].children[-1].click()
    assert not controls['save_button'].disabled
    controls['member_rows'][0]['container'].children[-1].click()
    assert controls['primary'].value == ''
    assert controls['save_button'].disabled


@pytest.fixture
def group_store(monkeypatch):
    """Run conditional group mutations against canonical in-memory rows."""
    from copy import deepcopy
    from fabricops_kit.activated_pipeline import shared as metadata
    from tests.helpers import steward_row

    original = steward_row()
    state = {'rows': [original], 'actor': 'steward@example.com'}
    monkeypatch.setattr(stewardship, 'resolve_fabric_context', lambda **_: ({}, 'dev', {}))
    monkeypatch.setattr(stewardship, 'stewardship_registry', lambda **_: ({'administrators': ['governor']}, {'revision': 1}))
    monkeypatch.setattr(stewardship, 'stewardship_actor', lambda: state['actor'])
    def mutate(table, callback, **kwargs):
        assert table == 'METADATA_DATA_STEWARD'
        rows, result = callback(deepcopy(state['rows']))
        state['rows'] = rows
        return result
    monkeypatch.setattr(metadata, 'mutate_metadata', mutate)
    return state, original


def test_current_primary_can_pass_authority_but_old_primary_cannot_edit(group_store):
    """Succession preserves the stable group ID and rejects stale or former actors."""
    from copy import deepcopy
    from unittest.mock import Mock

    state, original = group_store
    updated = {**original, 'steward_name': 'Configured Steward — Next', 'contact': 'next@example.test',
        'members_json': json.dumps({'primary_principal_id': 'next@example.test', 'members': [
            {'name': 'Next', 'principal_id': 'next@example.test'},
            {'name': 'Primary', 'principal_id': 'steward@example.com'}]})}
    stewardship.save_steward_team(updated, expected=original, context={}, spark_session=Mock())
    assert state['rows'] == [updated]
    assert updated['steward_id'] == original['steward_id']
    with pytest.raises(ValueError, match='changed'):
        stewardship.save_steward_team(updated, expected=original, context={}, spark_session=Mock())
    before = deepcopy(state['rows'])
    with pytest.raises(PermissionError, match='current Primary'):
        stewardship.save_steward_team(original, expected=updated, context={}, spark_session=Mock())
    assert state['rows'] == before
    state['actor'] = 'next@example.test'
    with pytest.raises(PermissionError, match='active status'):
        stewardship.save_steward_team({**updated, 'is_active': False}, expected=updated, context={}, spark_session=Mock())
    assert state['rows'] == before


def test_group_rules_use_configured_governance_classifications(group_widget):
    """Read root Governance labels for both rule controls and persisted validation."""
    controls, writes, saved = group_widget
    controls['existing_record'].value = saved['steward_id']
    rule = controls['add_rule']()
    assert tuple(rule['classification'].options) == ('Open', 'Restricted')
    rule['pattern'].value = '*salary*'
    rule['classification'].value = 'Restricted'
    controls['save_button'].click()
    assert len(writes) == 1, controls['status'].value
    assert json.loads(writes[0]['row']['sensitivity_rules_json']) == [
        {'pattern': '*salary*', 'classification': 'Restricted'}]
