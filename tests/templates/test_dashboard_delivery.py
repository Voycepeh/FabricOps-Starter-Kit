"""Local checks for the Fabric dashboard delivery template. No Fabric or SharePoint writes."""

import base64
import inspect
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

import nbformat
import pytest
import fabricops_kit

pytestmark = pytest.mark.contract

TEMPLATES = Path(__file__).resolve().parents[2] / "templates"
NAMES = ("data.csv", "data.json", "dashboard.html")


def cells(name):
    """Load code exactly as authored and verify the notebook contract."""
    notebook = nbformat.read(TEMPLATES / "notebooks" / (name + ".ipynb"), as_version=4)
    nbformat.validate(notebook)
    code = {c.id: c.source for c in notebook.cells if c.cell_type == "code"}
    for source in code.values():
        compile(source, name, "exec")
    return code


SETUP = cells("setup_dashboard_delivery")
EXPORT = cells("04_operations_dashboard")


def guid(n):
    """Create a deterministic synthetic item ID."""
    return str(UUID(int=n))


@pytest.fixture
def config(monkeypatch):
    """Use the real public generator signature and mock Fabric services."""
    lake = SimpleNamespace(kind="lakehouse", workspace_id=guid(3), item_id=guid(4))
    context = SimpleNamespace(paths={"Metadata": lake, "Archive": lake}, workspace_id=guid(1))
    monkeypatch.setattr(fabricops_kit, "setup_notebook", Mock(return_value=context))
    env = {}
    exec(SETUP["configure"], env)
    exec(SETUP["builder"], env)
    env.update(
        EXPORT_NOTEBOOK_ID=guid(2),
        SHAREPOINT_CONNECTION_ID=guid(5),
        ROUTES=[
            {"workspace_id": guid(6), "audience": "Finance", "destination": "Shared Documents/Reports/Finance"},
            {"workspace_id": guid(7), "audience": "Logistics", "destination": "Shared Documents/Reports/Logistics"},
        ],
    )
    return env


def test_pipeline_definition(config):
    """Check definition packaging, connection binding, gates and per-audience paths."""
    exec(SETUP["review"], config)
    exec(SETUP["deploy"], config)
    assert not config["CREATE_PIPELINE"]
    assert config["endpoint"] == f"/v1/workspaces/{guid(1)}/items"
    (part,) = config["request_body"]["definition"]["parts"]
    assert part["path"] == "pipeline-content.json" and part["payloadType"] == "InlineBase64"
    definition = json.loads(base64.b64decode(part["payload"]))
    expected = (TEMPLATES / "pipelines/pipeline-content.json").read_text()
    for n, label in enumerate(
        (
            "PIPELINE_WORKSPACE",
            "EXPORT_NOTEBOOK",
            "LAKEHOUSE_WORKSPACE",
            "LAKEHOUSE",
            "SHAREPOINT_CONNECTION",
            "FINANCE_WORKSPACE",
            "LOGISTICS_WORKSPACE",
        ),
        1,
    ):
        expected = expected.replace("<" + label + "_ID>", guid(n))
    assert definition == json.loads(expected)
    assert definition["properties"]["concurrency"] == 1
    generate, loop = definition["properties"]["activities"]
    assert [generate["type"], loop["type"]] == ["TridentNotebook", "ForEach"]
    assert loop["dependsOn"] == [{"activity": generate["name"], "dependencyConditions": ["Succeeded"]}]
    assert loop["typeProperties"]["isSequential"]
    items = loop["typeProperties"]["items"]["value"]
    assert items.startswith("@json('") and items.endswith("')")
    assert json.loads(items[7:-2]) == [
        {"audience": route["audience"], "destination": route["destination"]} for route in config["ROUTES"]
    ]
    previous = []
    for copy, name in zip(loop["typeProperties"]["activities"], NAMES, strict=True):
        assert copy["type"] == "Copy" and copy["dependsOn"] == previous
        previous = [{"activity": copy["name"], "dependencyConditions": ["Succeeded"]}]
        source, sink = [copy["typeProperties"][k] for k in ("source", "sink")]
        assert source["type"] == "BinarySource" and sink["type"] == "BinarySink"
        assert not source["storeSettings"]["recursive"]
        assert source["datasetSettings"]["linkedService"]["properties"]["typeProperties"] == {
            "rootFolder": "Files",
            "workspaceId": guid(3),
            "artifactId": guid(4),
        }
        assert sink["datasetSettings"]["externalReferences"] == {"connection": guid(5)}
        src, dst = [s["datasetSettings"]["typeProperties"]["location"] for s in (source, sink)]
        assert src["fileName"] == dst["fileName"] == name
        exit_id = "activity('Generate dashboard').output.result.exitValue"
        assert (
            src["folderPath"]["value"]
            == f"@concat('dashboards/operations/', {exit_id}, '/audiences/', item().audience)"
        )
        assert dst["folderPath"]["value"] == "@item().destination"
    assert "internal" not in json.dumps(definition)


@pytest.mark.parametrize(
    "key,value",
    [
        ("audience", "internal"),
        ("audience", "FINANCE"),
        ("audience", "../Finance"),
        ("workspace_id", guid(6)),
        ("workspace_id", ""),
        ("destination", "Shared Documents/Reports"),
        ("destination", "shared documents/REPORTS/FINANCE"),
        ("destination", "Shared Documents/Reports/Finance/Child"),
        ("destination", "a/../b"),
        ("destination", "@item().file"),
        ("destination", "a'"),
        ("destination", "/absolute"),
    ],
)
def test_bad_route(config, key, value):
    """Reject ambiguous routing before submitting a definition."""
    exec(SETUP["review"], config)
    config["ROUTES"][1][key] = value
    with pytest.raises(ValueError):
        exec(SETUP["review"], config)
    assert config["request_body"] is None


@pytest.mark.parametrize(
    "problem", ["success", "moved", "failed", "invalid", "partial", "internal", "wrong_generation"]
)
def test_handoff(config, monkeypatch, problem):
    """Pass the bound settings into the actual notebook cells, including failure paths."""
    config.update(STORE="Archive", RELATIVE_PATH="reports/ops")
    exec(SETUP["review"], config)
    activity = config["pipeline_definition"]["properties"]["activities"][0]
    settings = activity["typeProperties"]["parameters"]["dashboard_config"]["value"]
    signature = inspect.signature(fabricops_kit.generate_operations_dashboard)
    outputs = {}
    for route in config["ROUTES"]:
        folder = "audiences/" + route["audience"]
        root = f"abfss://lake/Files/reports/ops/{'a' * 32}/{folder}"
        outputs[folder] = {"paths": {name: f"{root}/{name}" for name in NAMES}}
    paths = outputs["audiences/Finance"]["paths"]
    if problem == "internal":
        paths["dashboard.html"] = paths["dashboard.html"].replace("audiences/Finance", "internal")
    if problem == "wrong_generation":
        paths["data.json"] = paths["data.json"].replace("a" * 32, "b" * 32)
    if problem == "partial":
        del outputs["audiences/Finance"]["paths"]["data.csv"]
    generate = Mock(return_value={"generation_id": "bad" if problem == "invalid" else "a" * 32, "outputs": outputs})
    if problem == "failed":
        generate.side_effect = RuntimeError("publication failed")
    if problem == "moved":
        config["context"].paths["Archive"].item_id = guid(99)
    monkeypatch.setattr(fabricops_kit, "generate_operations_dashboard", generate)
    exit_notebook = Mock()
    monkeypatch.setitem(sys.modules, "notebookutils", SimpleNamespace(notebook=SimpleNamespace(exit=exit_notebook)))
    env = {"dashboard_config": settings}

    def run():
        for key in ("setup", "generate", "exit"):
            exec(EXPORT[key], env)

    if problem == "success":
        run()
        signature.bind(**generate.call_args.kwargs)
        generate.assert_called_once_with(
            store="Archive", relative_path="reports/ops", days=7, audiences={guid(6): "Finance", guid(7): "Logistics"}
        )
        exit_notebook.assert_called_once_with("a" * 32)
    else:
        with pytest.raises((RuntimeError, ValueError)):
            run()
        exit_notebook.assert_not_called()
        if problem == "moved":
            generate.assert_not_called()


def test_reconfigure_invalidates_preview(config):
    """Do not create a pipeline from an outdated preview after changing settings."""
    exec(SETUP["review"], config)
    exec(SETUP["configure"], config)
    with pytest.raises(ValueError, match="preview"):
        exec(SETUP["deploy"].replace("CREATE_PIPELINE = False", "CREATE_PIPELINE = True"), config)


@pytest.mark.parametrize("status", [201, 202])
def test_create_only(config, monkeypatch, status):
    """Mock Fabric creation and asynchronous operation polling. No job or update request."""
    exec(SETUP["review"], config)
    client = Mock()
    client.post.return_value.status_code = status
    client.post.return_value.headers = {"x-ms-operation-id": guid(10)}
    client.get.return_value.json.return_value = {"status": "Succeeded"}
    monkeypatch.setattr(time, "sleep", lambda _: None)
    monkeypatch.setitem(sys.modules, "sempy.fabric", SimpleNamespace(FabricRestClient=lambda: client))
    exec(SETUP["deploy"].replace("CREATE_PIPELINE = False", "CREATE_PIPELINE = True"), config)
    client.post.assert_called_once_with(config["endpoint"], json=config["request_body"])
    assert client.get.call_count == int(status == 202)
