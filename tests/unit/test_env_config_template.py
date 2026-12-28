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
    assert "setup_notebook(" not in _path_config_source()
    assert "CONFIG = setup_environment_config(" in source
    assert "stores=STORES" in source
    assert "caller_workspace_id=caller_workspace_id" in source
    assert "FabricStore(" not in source
    assert "WORKSPACE_PATHS" not in source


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
    return next("".join(cell["source"]) for cell in notebook["cells"] if "STORES = {" in "".join(cell["source"]))


@pytest.mark.parametrize("kind", ["lakehouse", "warehouse"])
def test_environment_config_requires_physical_workspace_for_each_store(monkeypatch, kind):
    """Both store kinds use the declared workspace and reject a missing ID."""
    import sys
    from types import SimpleNamespace

    from fabricops_kit import setup_environment_config

    monkeypatch.setitem(sys.modules, "notebookutils", SimpleNamespace(
        runtime=SimpleNamespace(context={"currentWorkspaceId": "caller"}),
    ))
    store = {"workspace_id": "EXTERNAL", "item_id": "item", "name": "physical_name", "kind": kind}
    settings = {
        "governance_workspace_id": "governance",
        "governance_metadata_lakehouse_id": "metadata",
        "governance_metadata_lakehouse_name": "central_metadata",
        "stores": {"Source": store},
        "initialize_metadata": False,
    }
    config = setup_environment_config(**settings)
    assert config.path_config.paths["caller"]["Source"].workspace_id == "external"
    assert config.path_config.paths["caller"]["Metadata"].workspace_id == "governance"

    store.pop("workspace_id")
    with pytest.raises(ValueError, match=r"Source\.workspace_id"):
        setup_environment_config(**settings)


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
    assert "STORES = {" in _env_config_source()
    assert "<ENGINEERING_WORKSPACE_ID>" not in _env_config_source()
    assert "METADATA_ITEM_ID" not in _env_config_source()
    assert "ENV_PATHS" not in _env_config_source()
