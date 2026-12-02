"""Domain removal preserves historical authority and keeps current forms simple."""
import importlib
import json
from unittest.mock import Mock

import pytest

from fabricops_kit.activated_pipeline.shared import agreement_definition, manifest_digest
from fabricops_kit.config.metadata_schemas import metadata_table_schema_registry
from fabricops_kit.data_contract import shared as contracts
from fabricops_kit.widgets import shared as ui

setup = importlib.import_module('fabricops_kit.config.setup_metadata_tables')


@pytest.mark.parametrize('custom', [None, '', '{ "team": "Reporting" }'])
@pytest.mark.parametrize('domain', [None, 'Finance'])
def test_domain_removal_preserves_exact_existing_agreement_hash(custom, domain):
    """Frozen Activation associations remain valid after the domain column is removed."""
    original = {'agreement_id': 'existing', 'agreement_version': '1.0.0',
        'domain': domain, 'custom_fields_json': custom, 'ownership_json': None}
    updated = setup._archive_retired_domain(original, 'METADATA_DATA_AGREEMENT')
    updated.pop('domain')
    assert manifest_digest(agreement_definition(updated)) == manifest_digest(agreement_definition(original))
    assert setup._archive_retired_domain(updated, 'METADATA_DATA_AGREEMENT') == updated
    assert original['custom_fields_json'] == custom


@pytest.mark.parametrize('table,field', [('METADATA_DATA_AGREEMENT', 'custom_fields_json'),
    ('METADATA_SENSITIVITY_FEEDBACK', 'review_json')])
@pytest.mark.parametrize('invalid', ['[]', '{bad', '{"_retired_domain":"other"}'])
def test_domain_migration_rejects_unverifiable_archives(table, field, invalid):
    """No malformed or colliding historical JSON is overwritten."""
    with pytest.raises(ValueError):
        setup._archive_retired_domain({'domain': 'Finance', field: invalid}, table)


def test_canonical_columns_have_no_domain():
    """Neither Agreements nor sensitivity feedback require an artificial domain."""
    schemas = metadata_table_schema_registry()
    for table in ('METADATA_DATA_AGREEMENT', 'METADATA_SENSITIVITY_FEEDBACK'):
        assert 'domain' not in schemas[table].fieldNames()


def test_agreement_editor_selects_named_datasets_and_proposes_direct_steward(monkeypatch):
    """The real controls create a proposal with a steward ID and one registered dataset."""
    import ipywidgets as widgets
    asset = {'asset_workspace_id': 'example', 'asset_type': 'TABLE', 'table_id': 'orders', 'table_name': 'Orders'}
    registry = {'administrators': ['governor'], 'memberships': {}, 'assignments': {}, 'agreements': {}}
    monkeypatch.setattr(ui.config_shared, 'resolve_fabric_context', lambda **_: ({}, 'example', {}))
    monkeypatch.setattr(ui, 'list_data_stewards', lambda *a, **k: [{'steward_id': 'new-owner', 'steward_name': 'New Steward'}])
    monkeypatch.setattr(ui, 'read_lakehouse_table', lambda *a, **k: [asset])
    monkeypatch.setattr(contracts, 'current_catalogue_observations', lambda rows: rows)
    monkeypatch.setattr(contracts, 'stewardship_registry', lambda **_: (registry, {'revision': 1}))
    monkeypatch.setattr(contracts, 'dataset_stewardship', lambda *a, **k: {'status': 'conflict', 'contributors': ['source-a', 'source-b']})
    publish = Mock(side_effect=ValueError('Proposal intercepted'))
    monkeypatch.setattr(contracts, 'publish_stewardship_change', publish)
    editor = ui.stewardship_editor(widgets, context={'config': {}}, spark=Mock(), mode='agreements')
    assert 'domain' not in editor['controls']
    assert 'Orders' in editor['controls']['dataset'].options[1][0]
    editor['controls']['dataset'].value = contracts.stewardship_asset_key(asset)
    editor['steward'].value = 'new-owner'
    editor['controls']['rationale'].value = 'Resolve shared reporting ownership'
    editor['controls']['responsibilities'].value = 'Keep source responsibilities'
    assert not editor['controls']['propose'].disabled
    editor['controls']['propose'].click()
    assert publish.call_args.args[0] == 'propose_agreement'
    assert publish.call_args.args[1]['steward_id'] == 'new-owner'
    assert 'domain' not in publish.call_args.args[1]


def test_existing_cross_steward_approval_survives_domain_removal_but_not_real_lineage_changes():
    """Retained owner/column fingerprints remain meaningful after deleting domain labels."""
    import hashlib
    from tests.unit.test_dataset_stewardship import A, B, C, registry, dependency
    root = registry()
    root['assignments'][contracts.stewardship_asset_key(A)]['domain'] = 'HR'
    root['assignments'][contracts.stewardship_asset_key(B)]['domain'] = 'Finance'
    lineage = [dependency(A), dependency(B)]
    initial = contracts.resolve_dataset_steward(C, registry=root, lineage=lineage)
    domains = {'hr': 'HR', 'finance': 'Finance'}
    historical_columns = [{**row, 'source_domain': domains[row['source_steward_id']]} for row in initial['contributions']]
    old_fingerprint = hashlib.sha256(json.dumps({
        'sources': sorted(contracts.stewardship_asset_key(a) for a in (A, B)),
        'stewards': ['finance', 'hr'], 'lineage_complete': True, 'gaps': [],
        'columns': sorted(historical_columns, key=lambda row: json.dumps(row, sort_keys=True)),
    }, sort_keys=True).encode()).hexdigest()
    root['assignments'][contracts.stewardship_asset_key(C)] = {
        'steward_id': 'it', 'domain': 'IT', 'lineage_fingerprint': old_fingerprint,
    }
    current = contracts.resolve_dataset_steward(C, registry=root, lineage=lineage)
    assert current['status'] == 'resolved'
    assert current['steward_id'] == 'it'
    changed = [{**lineage[0], 'target_column_name': 'changed'}, lineage[1]]
    assert contracts.resolve_dataset_steward(C, registry=root, lineage=changed)['status'] == 'review_required'
