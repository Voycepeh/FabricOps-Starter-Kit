"""Regression tests for the shared 00_env_config notebook template."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


def _env_config_source() -> str:
    notebook = json.loads(Path("templates/notebooks/00_env_config.ipynb").read_text(encoding="utf-8"))
    return "\n".join("".join(cell.get("source", [])) for cell in notebook["cells"])


def test_env_config_derives_runtime_setup_from_declared_paths() -> None:
    """Changing logical store names should not require edits later in the notebook."""
    source = _env_config_source()

    assert "REQUIRED_TARGETS =" not in source
    assert 'CONFIG.path_config.paths[ENV]["source"]' not in source
    assert "ACTIVE_STORE" not in source
    assert "setup_notebook(" not in source
    assert "notebookutils.notebook.exit(json.dumps(" in source


def test_env_config_leaves_metadata_schema_routing_to_framework() -> None:
    """Canonical metadata writers should own governance versus engineering schema routing."""
    source = _env_config_source()

    assert "    metadata_schema=" not in source
    assert "VALIDATION_MODE" not in source
    assert '"notebook_context"' not in source
    assert "builtins.FABRIC_CONTEXT" not in source
    assert '"config": asdict(CONFIG)' in source
    assert "governance_metadata_schema" in source
    assert "engineering_metadata_schema" in source


def test_env_config_leaves_custom_fields_to_governance_widget_settings() -> None:
    """Environment routing does not duplicate custom fields now owned by widgets."""
    source = _env_config_source()

    assert '"key": "optional_dropdown"' not in source
    assert '"type": "select"' not in source
    notebook = json.loads(Path("templates/notebooks/01_governance.ipynb").read_text(encoding="utf-8"))
    governance_source = "\n".join("".join(cell.get("source", [])) for cell in notebook["cells"])
    assert "widget_data_agreement()" in governance_source



def _path_config_source():
    notebook = json.loads(Path("templates/notebooks/00_env_config.ipynb").read_text())
    return next("".join(cell["source"]) for cell in notebook["cells"] if "ENGINEERING_WORKSPACES = {" in "".join(cell["source"]))


def _substituted_config_source(unresolved=None):
    import re
    return re.sub(r"<[A-Z_]+>", lambda match: match[0] if match[0] == unresolved else "example_" + match[0][1:-1], _path_config_source())


def test_generic_config_preserves_physical_names_and_metadata_routing():
    """Example item names survive construction alongside central Metadata routing."""
    from fabricops_kit import FabricStore, PathConfig
    namespace = {"FabricStore": FabricStore, "PathConfig": PathConfig}
    exec(compile(_substituted_config_source(), "<00_env_config>", "exec"), namespace)
    for active_workspace_id in ("example_engineering_workspace_id",):
        stores = namespace["PATH_CONFIG"].paths[active_workspace_id]
        assert stores["Gold"].name == "example_GOLD_NAME"
        assert stores["Gold"].item_id == "example_GOLD_ITEM_ID"
        assert stores["Gold"].workspace_id == active_workspace_id
        assert stores["Metadata"].schema == "governance"
        assert stores["Metadata"].workspace_id == "example_governance_workspace_id"
    governance = namespace["PATH_CONFIG"].paths["example_governance_workspace_id"]
    assert set(governance) == {"Metadata"}
    assert not hasattr(governance["Metadata"], "env")
    assert governance["Metadata"].workspace_id == "example_governance_workspace_id"
    assert governance["Metadata"].item_id == "example_GOVERNANCE_METADATA_LAKEHOUSE_ID"


@pytest.mark.parametrize("unresolved", ["<ENGINEERING_WORKSPACE_ID>", "<GOLD_NAME>", "<GOLD_ITEM_ID>",
                                        "<GOVERNANCE_WORKSPACE_ID>", "<GOVERNANCE_METADATA_LAKEHOUSE_ID>"])
def test_generic_config_rejects_placeholders_before_io(unresolved):
    """Unresolved deployment values fail during configuration construction."""
    from fabricops_kit import FabricStore, PathConfig
    with pytest.raises(ValueError, match="actual Fabric value"):
        exec(compile(_substituted_config_source(unresolved), "<00_env_config>", "exec"),
             {"FabricStore": FabricStore, "PathConfig": PathConfig})


def test_generic_config_supports_one_custom_environment_and_store():
    """Example workspace_id and layer names impose no mandatory topology."""
    from fabricops_kit import FabricStore, PathConfig
    source = _substituted_config_source()
    boundary = source.index("def _required_config_value")
    namespace = {"FabricStore": FabricStore, "PathConfig": PathConfig}
    exec(source[:boundary], namespace)
    namespace["ENGINEERING_WORKSPACES"] = {"custom_workspace": {"name": "Custom", "stores": {"Product": {"name": "wh_Custom", "item_id": "custom_item", "kind": "warehouse"}}}}
    exec(source[boundary:], namespace)
    assert set(namespace["PATH_CONFIG"].paths) == {"custom_workspace", "example_governance_workspace_id"}
    assert set(namespace["PATH_CONFIG"].paths["custom_workspace"]) == {"Product", "Metadata"}



def test_generic_config_routes_external_warehouse_without_changing_execution_scope():
    """An external physical Warehouse can be addressed from a local Engineering workspace."""
    from fabricops_kit import FabricStore, PathConfig
    source = _substituted_config_source()
    boundary = source.index("def _required_config_value")
    namespace = {"FabricStore": FabricStore, "PathConfig": PathConfig}
    exec(source[:boundary], namespace)
    namespace["ENGINEERING_WORKSPACES"] = {
        "execution_workspace": {
            "name": "Engineering",
            "stores": {
                "Bronze": {"name": "bronze", "item_id": "bronze_item", "kind": "lakehouse"},
                "ExternalWarehouse": {
                    "name": "external_wh", "workspace_id": "EXTERNAL_WORKSPACE",
                    "item_id": "external_item", "kind": "warehouse",
                },
            },
        }
    }
    exec(source[boundary:], namespace)
    stores = namespace["PATH_CONFIG"].paths["execution_workspace"]
    assert stores["Bronze"].workspace_id == "execution_workspace"
    assert stores["ExternalWarehouse"].workspace_id == "external_workspace"
    assert stores["ExternalWarehouse"].item_id == "external_item"
    assert stores["ExternalWarehouse"].name == "external_wh"
    assert stores["Metadata"].workspace_id == "example_governance_workspace_id"


def test_generic_config_rejects_unresolved_external_workspace():
    """Explicit external workspace IDs must not contain placeholders."""
    from fabricops_kit import FabricStore, PathConfig
    source = _substituted_config_source()
    boundary = source.index("def _required_config_value")
    namespace = {"FabricStore": FabricStore, "PathConfig": PathConfig}
    exec(source[:boundary], namespace)
    namespace["ENGINEERING_WORKSPACES"] = {
        "execution_workspace": {
            "name": "Engineering",
            "stores": {"ExternalWarehouse": {
                "name": "external_wh", "workspace_id": "<EXTERNAL_WORKSPACE_ID>",
                "item_id": "external_item", "kind": "warehouse",
            }},
        }
    }
    with pytest.raises(ValueError, match="ExternalWarehouse.workspace_id"):
        exec(source[boundary:], namespace)

def test_generic_template_contains_no_deployment_identifiers_or_saved_outputs():
    """Published configuration is independent of personal Fabric resources."""
    import re
    path = Path("templates/notebooks/00_env_config.ipynb")
    notebook = json.loads(path.read_text())
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", json.dumps({"source": _env_config_source(), "metadata": notebook["metadata"]}), re.I)
    assert "ODI" not in path.read_text()
    assert all(not cell.get("outputs") for cell in notebook["cells"])
    assert 'caller_workspace_id = ""' in _env_config_source()
    assert 'INITIALIZE_METADATA = True' in _env_config_source()
    assert "GOVERNANCE_ENVIRONMENT" not in _env_config_source()
    assert "ENGINEERING_WORKSPACES" in _env_config_source()
    assert "METADATA_ITEM_ID" not in _env_config_source()
    assert "ENV_PATHS" not in _env_config_source()
