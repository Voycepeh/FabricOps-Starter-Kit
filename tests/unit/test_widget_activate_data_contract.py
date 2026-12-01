"""Native Contract Activation review pins exact physical binding and frozen payload."""
import importlib
import hashlib
import json
from unittest.mock import Mock

import pytest

from tests.unit.test_activated_pipeline import operation
from fabricops_kit.config.metadata_schemas import operation_physical_binding


@pytest.mark.parametrize("edited_after_review", [False, True])
def test_activate_freezes_only_the_reviewed_saved_draft(monkeypatch, edited_after_review):
    """Review is read-only and confirmation binds the same revision to activation."""
    from IPython import display as ip
    from fabricops_kit.data_contract import shared as contracts
    from tests.unit.test_data_contract_resolution import contract_row

    module = importlib.import_module("fabricops_kit.widgets.widget_activate_data_contract")
    pipeline = importlib.import_module("fabricops_kit.pipeline.shared")
    monkeypatch.setattr(ip, "display", lambda *a, **kw: None)
    monkeypatch.setattr(module, "resolve_fabric_context", lambda **kw: ({}, "DEV", {}))
    monkeypatch.setattr(module, "get_spark_session", lambda **kw: object())
    monkeypatch.setattr(module, "read_activation_history", lambda **kw: [])
    draft = contract_row(table_id="orders", contract_id="contract", status="draft")
    monkeypatch.setattr(module, "metadata_records", lambda table, **kw: [draft] if table == "METADATA_DATA_CONTRACT" else [])
    binding = operation_physical_binding(operation())
    monkeypatch.setattr(pipeline, "resolve_catalogue_table_identity", lambda *a, **kw: {"table_id": "orders"})
    monkeypatch.setattr(pipeline, "pipeline_physical_bindings", lambda *a, **kw: {"orders": binding})
    freeze = Mock()
    activate = Mock(return_value={"status": "active"})
    monkeypatch.setattr(contracts, "freeze_contract", freeze)
    monkeypatch.setattr(module, "set_table_contract_activation", activate)

    ui = module.widget_activate_data_contract("orders", "contract", 1)
    reviewed = ui["actions"]["review"]()
    assert ui["controls"]["activate"].description == "Freeze and activate"
    freeze.assert_not_called()
    ui["controls"]["confirm"].value = True
    if edited_after_review:
        payload = json.loads(draft["contract_payload_json"])
        payload["table"]["table_name"] = "edited"
        draft["contract_payload_json"] = json.dumps(payload)
        with pytest.raises(ValueError, match="changed after review"):
            ui["actions"]["activate"]()
        freeze.assert_not_called()
        activate.assert_not_called()
    else:
        assert ui["actions"]["activate"]()["status"] == "active"
        assert freeze.call_args.kwargs["draft"] == draft
        assert activate.call_args.kwargs["expected_payload_sha256"] == reviewed["payload_sha256"]


def test_reviewed_contract_binding_and_payload_are_passed_to_atomic_action(monkeypatch):
    """The checkbox authorizes only the exact displayed physical binding and frozen content."""
    module = importlib.import_module('fabricops_kit.widgets.widget_activate_data_contract')
    pipeline = importlib.import_module('fabricops_kit.pipeline.shared')
    from IPython import display as ip
    monkeypatch.setattr(ip, 'display', lambda *a, **kw: None)
    monkeypatch.setattr(module, 'resolve_fabric_context', lambda **kw: ({}, 'DEV', {}))
    monkeypatch.setattr(module, 'get_spark_session', lambda **kw: object())
    monkeypatch.setattr(module, 'read_activation_history', lambda **kw: [])
    contract = dict(table_id='orders', contract_id='contract', contract_version=1, status='frozen', contract_payload_json='{}')
    monkeypatch.setattr(module, 'metadata_records', lambda table, **kw: [contract] if table == 'METADATA_DATA_CONTRACT' else [])
    monkeypatch.setattr(pipeline, 'resolve_catalogue_table_identity', lambda *a, **kw: {'table_id': 'orders'})
    binding = operation_physical_binding(operation())
    monkeypatch.setattr(pipeline, 'pipeline_physical_bindings', lambda *a, **kw: {'orders': binding})
    action = Mock(return_value={'status': 'active'})
    monkeypatch.setattr(module, 'set_table_contract_activation', action)
    ui = module.widget_activate_data_contract('orders', 'contract', 1)
    assert ui['destination'] == binding
    assert ui['controls']['activate'].disabled
    ui['actions']['review']()
    ui['controls']['confirm'].value = True
    assert ui['actions']['activate']()['status'] == 'active'
    assert action.call_args.kwargs['expected_destination'] == binding
    assert action.call_args.kwargs['expected_payload_sha256'] == hashlib.sha256(b'{}').hexdigest()


def test_explicit_physical_workspace_keeps_governance_metadata_routing(monkeypatch):
    """Governance can review a remote physical table without rerouting the central Metadata store."""
    module = importlib.import_module('fabricops_kit.widgets.widget_activate_data_contract')
    pipeline = importlib.import_module('fabricops_kit.pipeline.shared')
    from IPython import display as ip
    monkeypatch.setattr(ip, 'display', lambda *a, **kw: None)
    monkeypatch.setattr(module, 'resolve_fabric_context', lambda **kw: ({}, 'GOVERNANCE', {'metadata_workspace_id': 'CENTRAL'}))
    monkeypatch.setattr(module, 'get_spark_session', lambda **kw: object())
    observed = []
    def activations(**kwargs):
        observed.append(kwargs['context'])
        return []
    monkeypatch.setattr(module, 'read_activation_history', lambda **kw: [])
    monkeypatch.setattr(module, 'read_activation_history', activations)
    monkeypatch.setattr(module, 'metadata_records', lambda table, **kw: [dict(table_id='orders', contract_id='contract', contract_version=1, status='frozen', contract_payload_json='{}')] if table == 'METADATA_DATA_CONTRACT' else [])
    monkeypatch.setattr(pipeline, 'resolve_catalogue_table_identity', lambda *a, **kw: {'table_id': 'orders'})
    monkeypatch.setattr(pipeline, 'pipeline_physical_bindings', lambda *a, **kw: {'orders': operation_physical_binding(operation(workspace=kw['workspace_id']))})
    ui = module.widget_activate_data_contract('orders', 'contract', 1, workspace_id='PROD')
    assert ui['destination']['asset_workspace_id'] == 'PROD'
    assert observed[0]['scope_workspace_id'] == 'PROD'
    assert observed[0]['metadata_workspace_id'] == 'CENTRAL'


def test_no_argument_widget_selects_physical_table_and_frozen_version(monkeypatch):
    """The complete Governance workflow is available through the zero-argument interface."""
    module = importlib.import_module('fabricops_kit.widgets.widget_activate_data_contract')
    pipeline = importlib.import_module('fabricops_kit.pipeline.shared')
    from IPython import display as ip
    monkeypatch.setattr(ip, 'display', lambda *a, **kw: None)
    monkeypatch.setattr(module, 'resolve_fabric_context', lambda **kw: ({}, 'GOV', {'metadata_workspace_id': 'CENTRAL'}))
    monkeypatch.setattr(module, 'get_spark_session', lambda **kw: object())
    monkeypatch.setattr(module, 'read_activation_history', lambda **kw: [])
    data = {
        'METADATA_DATA_CATALOGUE': [dict(table_id='orders', asset_workspace_id='DEV', asset_type='TABLE', is_active=True)],
        'METADATA_DATA_CONTRACT': [dict(table_id='orders', contract_id='contract', contract_version=2, status='frozen', contract_payload_json='{}')],
        'METADATA_DATA_AGREEMENT': [],
    }
    monkeypatch.setattr(module, 'metadata_records', lambda table, **kw: data[table])
    monkeypatch.setattr(pipeline, 'resolve_catalogue_table_identity', lambda *a, **kw: {'table_id': 'orders'})
    monkeypatch.setattr(pipeline, 'pipeline_physical_bindings', lambda *a, **kw: {'orders': operation_physical_binding(operation())})
    action = Mock(return_value={'status': 'active'})
    monkeypatch.setattr(module, 'set_table_contract_activation', action)
    ui = module.widget_activate_data_contract()
    assert ui['controls']['workspace'].value is None
    ui['controls']['workspace'].value = 'DEV'
    ui['controls']['table'].value = 'orders'
    assert ui['controls']['contract'].value is None  # no latest-version fallback
    ui['controls']['contract'].value = ('contract', 2)
    ui['actions']['review']()
    ui['controls']['confirm'].value = True
    assert ui['actions']['activate']()['status'] == 'active'
    assert action.call_args.args == ('orders', 'contract', 2)
    ui['controls']['contract'].value = None
    assert ui['state']['review'] is None and ui['controls']['activate'].disabled


def test_named_file_activation_uses_common_asset_identity(monkeypatch):
    """The shared activation widget passes exact file source/configuration to its service."""
    import json
    from fabricops_kit.data_contract import shared as contracts
    module = importlib.import_module('fabricops_kit.widgets.widget_activate_data_contract')
    source = contracts.file_source_identity(asset_workspace_id='w', item_id='i', relative_path='demo/orders.csv', file_format='csv')
    frozen = dict(table_id=source['table_id'], asset_type='FILE', contract_id='file-contract', contract_version=1,
                  status='frozen', contract_payload_json=json.dumps({'source': source, 'table': {'columns': []}}))
    from IPython import display as ip
    monkeypatch.setattr(ip, 'display', lambda *a, **kw: None)
    monkeypatch.setattr(module, 'resolve_fabric_context', lambda **kw: ({}, 'w', {}))
    monkeypatch.setattr(module, 'get_spark_session', lambda **kw: object())
    monkeypatch.setattr(module, 'metadata_records', lambda table, **kw: [frozen] if table == 'METADATA_DATA_CONTRACT' else [])
    monkeypatch.setattr(module, 'read_activation_history', lambda **kw: [])
    monkeypatch.setattr(contracts, 'contract_file_datasets', lambda *a, **kw: [{**source, 'asset_workspace_id': source['asset_workspace_id'], 'store': 'Bronze', 'configuration_workspace_id': 'engineering-route'}])
    action = Mock(return_value={'status': 'active', 'table_id': source['table_id'], 'asset_type': 'FILE'})
    monkeypatch.setattr(module, 'set_table_contract_activation', action)
    ui = module.widget_activate_data_contract()
    ui['controls']['workspace'].value = 'w'
    choices = ui['controls']['table'].options
    assert any('demo/orders.csv' in label and value == source['table_id'] for label, value in choices)
    ui['controls']['table'].value = source['table_id']
    ui['controls']['contract'].value = ('file-contract', 1)
    reviewed = ui['actions']['review']()
    assert reviewed['asset_type'] == 'FILE' and reviewed['table_id'] == source['table_id']
    ui['controls']['confirm'].value = True
    assert ui['actions']['activate']()['table_id'] == source['table_id']
    assert action.call_args.args[0] == source['table_id']
    assert action.call_args.kwargs['file_source'] == source
    assert action.call_args.kwargs['file_store'] == 'Bronze'
    assert action.call_args.kwargs['file_configuration_workspace_id'] == 'engineering-route'
