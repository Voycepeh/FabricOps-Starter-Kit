"""A stable stewardship team separates supporting work from Lead approvals."""
# ruff: noqa: F811
from copy import deepcopy
import json
from unittest.mock import Mock

import pytest

from fabricops_kit.data_contract import shared as services
from tests.unit.test_dataset_stewardship import C, change, governed  # noqa: F401


def roster(lead='lead', *, delegate=False, support='central'):
    """Build a Lead-led team with an optional explicit supporting delegate."""
    return {'format_version': 1, 'lead': {'name': 'Accountable Lead', 'principal_id': lead}, 'members': [
        {'name': 'Central support', 'principal_id': support, 'access_sharing_delegate': delegate}]}


def test_roles_never_implicitly_grant_approval_and_principals_are_normalized():
    """Role labels cannot substitute for explicit approval authority."""
    team = services.steward_team_roster({'team_json': json.dumps(roster(' Lead ', support=' CENTRAL '))}, require_lead=True)
    registry = {'teams': {'team': team}}
    assert services.steward_team_principals(registry, 'team') == {'lead', 'central'}
    assert services.steward_team_principals(registry, 'team', approval=True) == {'lead'}
    assert services.steward_team_principals(registry, 'team', approval=True, approval_scope='access_sharing') == {'lead'}
    team['members'][0]['access_sharing_delegate'] = True
    assert services.steward_team_principals(registry, 'team', approval=True) == {'lead'}
    assert services.steward_team_principals(registry, 'team', approval=True, approval_scope='access_sharing') == {'lead', 'central'}


@pytest.mark.parametrize('change_value', [
    lambda team: team['members'][0].update(principal_id='Lead'),
    lambda team: team['members'][0].update(access_sharing_delegate='true'),
    lambda team: team['lead'].update(principal_id=''),
    lambda team: team.update(format_version=True),
])
def test_invalid_or_ambiguous_rosters_fail_before_writing(change_value):
    """Reject duplicate people, implicit delegation and incomplete identities."""
    team = roster()
    change_value(team)
    with pytest.raises(ValueError):
        services.steward_team_roster({'team_json': team}, require_lead=True)


def test_legacy_steward_data_does_not_guess_a_lead_or_convert_old_authorisations():
    """Preserve legacy records without silently promoting existing support users."""
    old = {'steward_name': 'Previous individual', 'contact': 'person@example.test', 'steward_role': 'Data Owner'}
    original = deepcopy(old)
    assert services.steward_team_roster(old)['lead']['principal_id'] == ''
    assert not services.steward_team_principals({'memberships': {'old': ['person']}}, 'old', approval=True)
    with pytest.raises(ValueError, match='accountable Lead'):
        services.steward_team_roster(old, require_lead=True)
    assert old == original


@pytest.mark.parametrize('actor,approval,allowed', [
    ('lead', False, True), ('central', False, True), ('lead', True, True),
    ('central', True, False), ('governor', False, True), ('governor', True, False), ('stranger', False, False),
])
def test_support_and_governance_cannot_implicitly_give_lead_approval(monkeypatch, actor, approval, allowed):
    """Supporting and Governance authors cannot impersonate a Lead approval."""
    registry = {'administrators': ['governor'], 'teams': {'team': roster()}}
    monkeypatch.setattr(services, 'stewardship_actor', lambda: actor)
    monkeypatch.setattr(services, 'active_registered_stewards', lambda **k: {'team'})
    if allowed:
        assert services.require_stewardship_permission(registry, steward_id='team', context={}, approval=approval) == actor
    else:
        with pytest.raises(PermissionError):
            services.require_stewardship_permission(registry, steward_id='team', context={}, approval=approval)


@pytest.fixture
def team_store(monkeypatch):
    """Run the authority and revision checks against mutable canonical team rows."""
    from fabricops_kit.activated_pipeline import shared as metadata
    old = {'steward_id': 'team', 'steward_name': 'Reporting', 'team_json': json.dumps(roster(delegate=True)), 'is_active': True}
    state = {'rows': [old], 'actor': 'central', 'writes': []}
    registry = {'administrators': ['governor'], 'teams': {'team': roster(delegate=True)}}
    monkeypatch.setattr(services, 'stewardship_registry', lambda **k: (registry, {'revision': 1}))
    monkeypatch.setattr(services, 'resolve_fabric_context', lambda **k: ({}, 'test', {}))
    monkeypatch.setattr(services, 'stewardship_actor', lambda: state['actor'])
    def mutate(table, callback, **kwargs):
        rows, result = callback(deepcopy(state['rows']))
        state['writes'].append(table)
        state['rows'] = rows
        return result
    monkeypatch.setattr(metadata, 'mutate_metadata', mutate)
    return state


@pytest.mark.parametrize('actor', ['central', 'stranger'])
def test_even_a_delegate_cannot_replace_lead_or_grant_more_delegation(team_store, actor):
    """Delegated approval does not grant team administration."""
    original = deepcopy(team_store['rows'][0])
    team_store['actor'] = actor
    updated = {**original, 'team_json': json.dumps(roster(lead=actor, support="different-worker"))}
    with pytest.raises(PermissionError, match='current Lead'):
        services.save_steward_team(updated, expected=original, context={}, spark_session=Mock())
    assert team_store['rows'] == [original] and not team_store['writes']


def test_lead_updates_supporting_members_without_reassigning_any_tables(team_store):
    """Retain the stable team ID and refuse stale roster edits."""
    original = deepcopy(team_store['rows'][0])
    team_store['actor'] = 'lead'
    updated = {**original, 'team_json': json.dumps(roster(support='new-worker'))}
    services.save_steward_team(updated, expected=original, context={}, spark_session=Mock())
    assert team_store['rows'][0]['steward_id'] == 'team'
    assert team_store['writes'] == ['METADATA_DATA_STEWARD']
    with pytest.raises(ValueError, match='changed'):
        services.save_steward_team(original, expected=original, context={}, spark_session=Mock())


def test_data_manager_can_prepare_but_cannot_approve_ownership_transfer(governed):
    """Access/sharing delegation does not authorize a stewardship transfer."""
    for party in ('hr', 'finance'):
        governed['registry']['teams'][party]['members'] = roster(delegate=True)['members']
    governed['actor'] = 'central'
    result = change(governed, 'propose_agreement', asset=C, steward_id='it', rationale='Reporting', responsibilities='Source teams retain responsibility')
    for party in ('hr', 'finance'):
        with pytest.raises(PermissionError, match='Lead'):
            change(governed, 'approve_agreement', agreement_id=result['agreement_id'], steward_id=party, confirmed=True)


def test_replaced_steward_cannot_complete_a_pending_agreement(governed):
    """A replaced Lead's pending consent is rechecked before final approval."""
    result = change(governed, 'propose_agreement', asset=C, steward_id='it', rationale='Reporting', responsibilities='Keep restrictions')
    identity = result['agreement_id']
    governed['actor'] = 'alice'
    change(governed, 'approve_agreement', agreement_id=identity, steward_id='hr', confirmed=True)
    governed['registry']['teams']['hr']['lead']['principal_id'] = 'new-alice'
    for actor, party in [('bob', 'finance'), ('carol', 'it')]:
        governed['actor'] = actor
        change(governed, 'approve_agreement', agreement_id=identity, steward_id=party, confirmed=True)
    assert governed['registry']['agreements'][identity]['status'] == 'proposed'
    assert 'hr' not in governed['registry']['agreements'][identity]['approvals']
    governed['actor'] = 'new-alice'
    change(governed, 'approve_agreement', agreement_id=identity, steward_id='hr', confirmed=True)
    assert governed['registry']['agreements'][identity]['status'] == 'approved'


@pytest.fixture
def team_widget(monkeypatch):
    """Render the native team controls with in-memory directory services."""
    import importlib
    import ipywidgets as widgets
    from tests.helpers import agreement_config, call_with_spark
    module = importlib.import_module('fabricops_kit.widgets.widget_data_steward')
    config = agreement_config()
    config.data_agreement_config.data_steward_widget['custom_fields'] = []
    monkeypatch.setattr(module, 'resolve_fabric_context', lambda **k: (config, 'test', {}))
    monkeypatch.setattr(module, 'require_ipywidgets', lambda: widgets)
    monkeypatch.setattr(module, 'list_data_stewards', lambda *a, **k: [])
    writes = []
    monkeypatch.setattr(module, '_create_or_update_data_steward', lambda **kw: writes.append(kw) or {
        'steward_id': 'team', 'steward_name': kw['values']['steward_name']})
    state = call_with_spark(Mock(), module.widget_data_steward)
    return state, writes


def test_team_form_requires_lead_and_keeps_delegation_explicit(team_widget):
    """Require the Lead identity and preserve ordinary membership on save."""
    state, writes = team_widget
    assert state['save_button'].disabled
    state['fields']['steward_name'].value = 'Central reporting'
    state['fields']['lead_name'].value = 'Department head'
    assert state['save_button'].disabled
    state['fields']['lead_principal_id'].value = 'lead-user'
    assert not state['save_button'].disabled
    member = state['add_member']()
    assert member['access_sharing_delegate'].value is False
    member['name'].value = 'Supporting manager'
    member['principal_id'].value = 'support-user'
    assert not state['save_button'].disabled
    state['save_button'].click()
    assert len(writes) == 1
    saved = json.loads(writes[0]['values']['team_json'])
    assert saved['lead']['principal_id'] == 'lead-user'
    assert saved['members'][0]['access_sharing_delegate'] is False
    assert not state['member_rows'] and state['fields']['steward_name'].value == ''


def test_explicit_delegate_round_trips_without_promoting_other_members(team_widget):
    """Persist delegation only for the deliberately selected member."""
    state, writes = team_widget
    for key, value in [('steward_name', 'Reporting'), ('lead_name', 'Head'), ('lead_principal_id', 'head-user')]:
        state['fields'][key].value = value
    for identity, delegate in [('manager', True), ('central-support', False)]:
        member = state['add_member']()
        member['name'].value = identity
        member['principal_id'].value = identity
        member['access_sharing_delegate'].value = delegate
    state['save_button'].click()
    members = json.loads(writes[0]['values']['team_json'])['members']
    assert [member['access_sharing_delegate'] for member in members] == [True, False]


@pytest.mark.parametrize('actor,allowed', [('lead', True), ('central', False), ('worker', False), ('governor', False)])
def test_contract_final_approval_checks_live_team_role(monkeypatch, actor, allowed):
    """Only the Data Steward can freeze; access delegation grants no contract approval."""
    asset = {'asset_workspace_id': 'example', 'table_id': 'table', 'asset_type': 'TABLE'}
    team = roster(delegate=True)
    team['members'].append({'name': 'Worker', 'principal_id': 'worker', 'access_sharing_delegate': False})
    registry = {'administrators': ['governor'], 'teams': {'team': team}}
    owner = {'status': 'resolved', 'steward_id': 'team', 'lineage_fingerprint': 'same', 'registry_revision': 1}
    monkeypatch.setattr(services, 'stewardship_actor', lambda: actor)
    monkeypatch.setattr(services, 'stewardship_registry', lambda **k: (registry, {'revision': 1}))
    monkeypatch.setattr(services, 'dataset_stewardship', lambda *a, **k: dict(owner))
    monkeypatch.setattr(services, 'resolve_dataset_steward', lambda *a, **k: dict(owner))
    monkeypatch.setattr(services, 'stewardship_lineage', lambda **k: [])
    monkeypatch.setattr(services, 'active_registered_stewards', lambda **k: {'team'})
    assert services.require_dataset_steward(asset, context={})['steward_id'] == 'team'
    if allowed:
        approved = services.require_dataset_steward(asset, context={}, approval=True)
        assert approved['approved_by'] == actor
        assert approved['approval_role'] == 'Data Steward'
    else:
        with pytest.raises(PermissionError, match='Lead'):
            services.require_dataset_steward(asset, context={}, approval=True)


def test_configured_directory_alias_keeps_canonical_schema_and_physical_routing(monkeypatch):
    """A custom steward table receives the same guarded metadata mutation."""
    from fabricops_kit.activated_pipeline import shared as metadata
    from tests.helpers import agreement_config
    config = agreement_config(metadata_tables={'data_steward': 'CUSTOM_STEWARD'})
    assert services.steward_table_name(config) == 'CUSTOM_STEWARD'
    monkeypatch.setattr(metadata, 'resolve_fabric_context', lambda **k: (config, 'dev', {}))
    capture = []
    monkeypatch.setattr(metadata, 'resolve_configured_lakehouse_table', lambda store, table, schema, **k: capture.append(table) or (None, None, None, 'target-path'))
    assert metadata.metadata_path('METADATA_DATA_STEWARD', context={}, physical_table='CUSTOM_STEWARD') == 'target-path'
    assert capture == ['CUSTOM_STEWARD']



def test_member_form_has_two_roles_and_no_role_selector(team_widget):
    """The form captures Member identity and one scoped permission without extra hierarchy."""
    state, _ = team_widget
    member = state['add_member']()
    assert 'role' not in member
    assert member['access_sharing_delegate'].description == 'Approve access / sharing'
    assert not member['access_sharing_delegate'].value
