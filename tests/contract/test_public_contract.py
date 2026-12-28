"""Test FabricOps behavior and reference contracts."""

from __future__ import annotations

import ast
import importlib
import inspect
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import fabricops_kit
from fabricops_kit import widgets
from fabricops_kit.public_api import SUPPORTED_PUBLIC_API
from scripts import generate_public_function_call_flows_json as flows

pytestmark = pytest.mark.contract

APPROVED_V1_CALLABLES = {qualified_name.rsplit(".", maxsplit=1)[-1] for qualified_name in SUPPORTED_PUBLIC_API}
APPROVED_V1_QUALIFIED_CALLABLES = set(SUPPORTED_PUBLIC_API)
APPROVED_V1_QUALIFIED_FUNCTIONS = {
    name for name in APPROVED_V1_QUALIFIED_CALLABLES if not name.rsplit(".", maxsplit=1)[-1][0].isupper()
}
CONFIG_PUBLIC_FUNCTION_QUALIFIED_NAMES = set()
CONFIG_PUBLIC_MODEL_QUALIFIED_NAMES = {
    "fabricops_kit.config.shared.FabricStore",
    "fabricops_kit.config.shared.PathConfig",
    "fabricops_kit.config.shared.GovernanceConfig",
    "fabricops_kit.config.shared.DataAgreementConfig",
    "fabricops_kit.config.shared.FrameworkConfig",
    "fabricops_kit.config.shared.ConfigSmokeCheckResult",
    "fabricops_kit.config.shared.NotebookSetupContext",
}
LIVE_V010_CALLABLES = {
    "setup_notebook",
    "read_lakehouse_table",
    "write_lakehouse_table",
    "read_lakehouse_csv",
    "read_lakehouse_parquet",
    "read_lakehouse_excel",
    "read_warehouse_table",
    "read_warehouse_query",
    "write_warehouse_table",
}
EXPECTED_CURRENT_LIVE_CALLABLES = LIVE_V010_CALLABLES | {
    "setup_environment_config",
    "finalize_pipeline",
    "orchestrate_read",
    "orchestrate_write",
    "setup_metadata_tables",
    "profile_table",
    "read_lakehouse_json",
    "read_lakehouse_query",
    "setup_pipeline",
    "widget_data_agreement",
    "widget_data_steward",
    "write_lakehouse_file",
    "orchestrate_demo_reset",
}

REMOVED_LEGACY_ALIASES = {
    "widget_render_data_steward",
    "widget_render_data_agreement",
    "validate_schema",
    "validate_schema_rule",
    "monitor_data_changes",
    "display_schema_profile",
    "print_schema_guardrail_config",
    "widget_render_agreement_intake_app",
    "setup_governance_metadata_tables",
    "setup_notebook_registry_table",
    "setup_data_agreement_tables",
    "draft_business_context",
    "prepare_business_context_profile_input",
    "extract_column_business_context_suggestions",
    "widget_review_business_context",
    "get_reviewed_business_context_rows",
    "write_business_context",
    "draft_dq_rules",
    "get_dq_review_results",
    "write_dq_rules",
    "load_dq_rules",
    "enforce_dq",
    "assert_dq_passed",
    "draft_governance",
    "prepare_governance_input",
    "extract_governance_suggestions",
    "widget_review_governance",
    "write_governance",
    "load_governance",
    "build_enrichment_rules_records",
    "commit_enrichment_rules",
    "build_dq_rule_records",
    "commit_dq_rules",
    "build_runtime_audit_fields",
    "current_notebook_active_registrations",
    "print_runtime_banner",
    "get_package_version",
}


def _clean_notebook_code(source: str) -> str:
    return "\n".join(line for line in source.splitlines() if not line.lstrip().startswith(("%", "!")))


def _template_called_fabricops_functions() -> set[str]:
    root = Path(__file__).parents[2]
    package_functions = set(APPROVED_V1_CALLABLES) | REMOVED_LEGACY_ALIASES
    calls: set[str] = set()
    for notebook_path in (root / "templates" / "notebooks").glob("*.ipynb"):
        notebook = json.loads(notebook_path.read_text(encoding="utf-8"))
        for cell in notebook.get("cells", []):
            if cell.get("cell_type") != "code":
                continue
            code = _clean_notebook_code("".join(cell.get("source", [])))
            try:
                tree = ast.parse(code)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else None
                if name in package_functions:
                    calls.add(name)
    return calls


def _signature_snapshot(function):
    signature = inspect.signature(function)
    parameters = []
    for parameter in signature.parameters.values():
        parameters.append(
            {
                "name": parameter.name,
                "kind": parameter.kind.name,
                "required": parameter.default is inspect.Parameter.empty,
            }
        )
    return {"parameters": parameters}


def test_supported_public_api_contract_uses_orchestrated_reads():
    """Verify the current Live API exposes orchestrated reads and standalone profiling."""
    message = (
        "The current supported API uses orchestrate_read and retains the "
        "remaining engineering and governance functions. Update SUPPORTED_PUBLIC_API "
        "and release docs intentionally if this changes."
    )

    assert len(SUPPORTED_PUBLIC_API) == 22, message
    assert len(set(SUPPORTED_PUBLIC_API)) == 22
    assert APPROVED_V1_CALLABLES == EXPECTED_CURRENT_LIVE_CALLABLES


def test_supported_public_api_imports_are_callable_and_root_exported():
    """Verify every contract entry imports, is callable, and remains root exported."""
    for qualified_name in SUPPORTED_PUBLIC_API:
        module_name, function_name = qualified_name.rsplit(".", maxsplit=1)
        module = importlib.import_module(module_name)
        function = getattr(module, function_name)

        assert callable(function), f"{qualified_name} must be callable"
        assert function_name in fabricops_kit.__all__
        assert getattr(fabricops_kit, function_name) is function


@pytest.mark.parametrize("name", ["pipeline_read", "resolve_table_id"])
def test_read_implementation_stages_are_internal(name):
    """Retain implementation while removing public exports, catalogue and classification."""
    from fabricops_kit.pipeline import __all__ as pipeline_exports
    from scripts.reference_docs_metadata import PUBLIC_SYMBOL_DOCS

    assert name not in fabricops_kit.__all__
    assert not hasattr(fabricops_kit, name)
    assert name not in pipeline_exports
    assert name not in flows.read_public_export_names()
    module = importlib.import_module(f"fabricops_kit.pipeline.{name}")
    assert callable(getattr(module, name))
    assert not any(item.get("symbol_name") == name for item in PUBLIC_SYMBOL_DOCS)
    contract = json.loads(
        (Path(__file__).parents[2] / "docs/reference/_data/public-function-call-flows.json").read_text()
    )
    qualified_name = f"fabricops_kit.pipeline.{name}.{name}"
    row = next(item for item in contract["functions"] if item["qualified_name"] == qualified_name)
    assert row["architecture_classification"] == "internal"
    assert row["lifecycle_status"] == "internal"
    assert row["contract_classification"] != "live_public_function"
    assert not any(item["qualified_name"] == qualified_name for item in contract["public_analysis"])


def test_supported_public_api_matches_generated_call_flow_contract():
    """Verify contract entries remain generated normalized callable-flow entries."""
    root = Path(__file__).parents[2]
    callable_flow = json.loads(
        (root / "docs" / "reference" / "_data" / "public-function-call-flows.json").read_text(encoding="utf-8")
    )
    dashboard_path = root / "docs" / "assets" / "public-function-call-flows-dashboard.html"

    public_qns = {row["qualified_name"] for row in callable_flow["public_analysis"]}
    flow_public = {
        row["function_name"]
        for row in callable_flow["functions"]
        if row["qualified_name"] in public_qns
    }

    assert dashboard_path.exists()
    assert callable_flow["metadata"]["schema"] == "fabricops_public_function_call_flows_v4"
    assert {name.rsplit(".", maxsplit=1)[-1] for name in APPROVED_V1_QUALIFIED_FUNCTIONS}.issubset(flow_public)


def test_setup_notebook_lifecycle_metadata_is_live_since_v010():
    """Verify setup_notebook is recorded as Live in the v0.1.0 lifecycle metadata."""
    root = Path(__file__).parents[2]
    callable_flow = json.loads(
        (root / "docs" / "reference" / "_data" / "public-function-call-flows.json").read_text(encoding="utf-8")
    )

    setup_row = next(row for row in callable_flow["functions"] if row["function_name"] == "setup_notebook")

    assert setup_row["lifecycle_status"] == "live"
    assert setup_row["live_since"] == "0.1.0"
    expected_history = [
        {"status": item["status"], "version": manifest["release_version"]}
        for manifest in flows.load_release_manifests()
        for item in manifest["functions"]
        if item["name"] == "setup_notebook"
    ]
    assert setup_row["release_history"] == expected_history


def test_supported_public_api_signature_snapshot_is_lightweight_and_stable():
    """Verify Live public signatures are importable and snapshot keys stay focused."""
    snapshots = {}
    for qualified_name in SUPPORTED_PUBLIC_API:
        module_name, function_name = qualified_name.rsplit(".", maxsplit=1)
        function = getattr(importlib.import_module(module_name), function_name)
        snapshots[qualified_name] = _signature_snapshot(function)

    assert set(snapshots) == APPROVED_V1_QUALIFIED_CALLABLES
    assert all(snapshot["parameters"] for snapshot in snapshots.values())


def test_notebook_templates_call_only_approved_v1_surface():
    """Verify notebook templates call only approved v1 surface."""
    called = _template_called_fabricops_functions()
    assert called <= APPROVED_V1_CALLABLES
    assert called.isdisjoint(REMOVED_LEGACY_ALIASES)


def test_removed_summary_module_is_not_part_of_v1_surface():
    """Verify removed summary module is not part of v1 surface."""
    root = Path(__file__).parents[2]
    deleted_symbols = {"build" + "_hand" + "over", "render" + "_hand" + "over_markdown"}

    assert not (root / "src" / "fabricops_kit" / ("hand" + "over.py")).exists()
    for name in deleted_symbols:
        assert name not in fabricops_kit.__all__
        assert not hasattr(fabricops_kit, name)

    scanned_suffixes = {".py", ".md", ".yml", ".yaml", ".json", ".ipynb"}
    offenders: list[str] = []
    for base in [root / "src", root / "templates", root / "docs"]:
        for path in base.rglob("*"):
            if not path.is_file() or path.suffix not in scanned_suffixes:
                continue
            text = path.read_text(encoding="utf-8")
            for needle in ["fabricops_kit." + "hand" + "over", "_build" + "_hand" + "over_record", *deleted_symbols]:
                if needle in text:
                    offenders.append(f"{path.relative_to(root)} references {needle}")
    assert offenders == []


def test_template_function_map_matches_actual_template_calls_and_pages():
    """Verify template function map matches actual template calls and pages."""
    root = Path(__file__).parents[2]
    manifest = json.loads((root / "docs" / "reference" / "_data" / "manifest.json").read_text(encoding="utf-8"))
    manifest_callables = {row["callable_name"] for row in manifest["callables"]}
    called = _template_called_fabricops_functions()

    assert LIVE_V010_CALLABLES.issubset(manifest_callables)
    assert called <= manifest_callables | APPROVED_V1_CALLABLES | {"widget_view_data_contract"}
    current_public_callables = set(fabricops_kit.__all__)
    for callable_name in manifest_callables & current_public_callables:
        canonical_page = root / "docs" / "api" / "reference" / f"{callable_name}.md"
        legacy_page = root / "docs" / "reference" / "callables" / f"{callable_name}.md"
        assert canonical_page.exists()
        assert not legacy_page.exists(), f"{legacy_page} duplicates canonical full-content page"


def test_generated_module_docs_are_not_public_surface():
    """Verify generated module docs are no longer part of the public docs surface."""
    root = Path(__file__).parents[2]
    stale_modules = {
        "config",
        "data_agreement",
        "governance_review",
        "pipeline",
        "io",
        "guardrails",
        "metadata",
        "pipeline",
    }
    module_dir = root / "docs" / "api" / "modules"
    module_docs = (
        set() if not module_dir.exists() else {path.stem for path in module_dir.glob("*.md") if path.stem != "index"}
    )
    mkdocs_text = (root / "mkdocs.yml").read_text(encoding="utf-8")

    assert module_docs == set()
    assert not any((module_dir / f"{module}.md").exists() for module in stale_modules)
    assert "api/modules/" not in mkdocs_text


def test_required_v1_imports_remain_available_and_prompt_helpers_are_not_exported():
    """Verify required v1 imports remain and prompt helpers are not exported."""
    from fabricops_kit import read_lakehouse_table, setup_metadata_tables, setup_notebook

    assert callable(setup_notebook)
    assert callable(setup_metadata_tables)
    assert callable(read_lakehouse_table)
    forbidden = {
        "AIPromptConfig",
        "draft_dq_rules",
        "BUSINESS_CONTEXT_PROMPT",
        "PDPA_PERSONAL_IDENTIFIER_PROMPT",
        "DQ_RULE_SUGGESTION_PROMPT",
    }
    assert forbidden.isdisjoint(set(fabricops_kit.__all__))
    for name in forbidden:
        assert not hasattr(fabricops_kit, name)


def test_individual_reference_generation_script_succeeds_without_module_docs():
    """Verify individual reference generation succeeds without restoring removed pages."""
    root = Path(__file__).parents[2]
    active_workspace_id = {**os.environ, "PYTHONPATH": str(root / "src")}
    call_flow_json = root / "docs" / "reference" / "_data" / "public-function-call-flows.json"
    dashboard_html = root / "docs" / "assets" / "public-function-call-flows-dashboard.html"
    call_flow_before = call_flow_json.read_text(encoding="utf-8")
    dashboard_before = dashboard_html.read_text(encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "scripts/generate_individual_function_reference_pages.py"],
        cwd=root,
        env=active_workspace_id,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert call_flow_json.read_text(encoding="utf-8") == call_flow_before
    assert dashboard_html.read_text(encoding="utf-8") == dashboard_before
    assert not (root / "docs" / "reference" / "template-function-map.md").exists()
    public_function_page = root / "docs" / "api" / "reference" / "read_lakehouse_csv.md"
    mkdocs_text = (root / "mkdocs.yml").read_text(encoding="utf-8")

    assert public_function_page.exists()
    function_text = public_function_page.read_text(encoding="utf-8")
    assert '<div class="reference-source-card" markdown="1">' in function_text
    assert 'reference-lifecycle-chip-prominent">Live</span>' in function_text
    assert 'Live since 0.1.0' in (root / "docs" / "api" / "reference" / "read_lakehouse_excel.md").read_text(encoding="utf-8")
    live_text = (root / "docs" / "api" / "reference" / "setup_metadata_tables.md").read_text(encoding="utf-8")
    assert 'reference-lifecycle-chip-prominent">Live</span>' in live_text
    assert "part of the supported FabricOps public contract" in live_text
    assert "Live since 0.2.0" in live_text
    assert "Changes to its signature, behaviour" in live_text
    assert "<summary>Maintainer architecture details</summary>" in function_text
    assert function_text.rfind("## Contract impact") > function_text.find("## See also")
    assert "| Contract classification | Live public function |" in function_text
    assert "| Contract risk | Live |" in function_text
    assert "| Live-critical dependencies |" in function_text
    assert "Direct Live dependents" not in function_text
    assert "Transitive Live dependents" not in function_text
    assert "### Live-critical dependencies" in function_text
    assert function_text.rfind("### Live-critical dependencies") > function_text.find("<summary>Maintainer architecture details</summary>")
    assert '<code>fabricops_kit.config.shared.resolve_fabric_context</code>' in function_text
    assert "Open Live contract call flow" not in function_text
    assert "public-function-call-flows-dashboard.html?function=" not in function_text
    assert "## Call-flow summary" not in function_text
    assert "Downstream callables:" not in function_text
    assert "Shared helpers:" not in function_text
    assert "Private helpers:" not in function_text
    reference_index = (root / "docs" / "reference" / "index.md").read_text(encoding="utf-8")
    assert 'data-callable-group="engineering"' in reference_index
    assert 'reference-lifecycle-chip reference-lifecycle-live' in reference_index
    assert "Live since 0.1.0" in reference_index
    assert "api-chip-module" not in function_text
    assert not (root / "docs" / "api" / "modules" / "config.md").exists()
    assert "api/modules/config.md" not in mkdocs_text


def test_lifecycle_reference_helpers_render_discontinued_and_missing_data() -> None:
    """Verify lifecycle helper output for discontinued and missing contract rows."""
    generator = importlib.import_module("scripts.generate_individual_function_reference_pages")
    discontinued = {
        "qualified_name": "fabricops_kit.old.old_function",
        "lifecycle_status": "Discontinued",
        "discontinued_in": "0.3.0",
        "contract_display": "Historical public callable",
        "live_critical_dependency_count": 0,
        "direct_live_dependent_count": 0,
        "transitive_live_dependent_count": 0,
    }

    header = "\n".join(generator._lifecycle_header_lines(discontinued))
    impact = "\n".join(
        generator._contract_impact_lines(discontinued, docs_metadata={}, public_page_names=set())
    )

    assert "Discontinued" in header
    assert "Discontinued in 0.3.0" in header
    assert "no longer part of the current supported public contract" in header
    assert "| Discontinued in | 0.3.0 |" in impact
    assert "| Contract risk | — |" in impact
    assert "Direct Live dependents" not in impact
    assert "Transitive Live dependents" not in impact
    with pytest.raises(RuntimeError, match="Public function reference lifecycle data missing for"):
        generator._lifecycle_status({"qualified_name": "fabricops_kit.io.read_lakehouse_excel.read_lakehouse_excel"})


def test_package_root_all_exports_are_importable() -> None:
    """Verify every package-root export supports notebook-friendly imports."""
    for name in fabricops_kit.__all__:
        namespace: dict[str, object] = {}
        exec(f"from fabricops_kit import {name}", namespace)
        assert namespace[name] is getattr(fabricops_kit, name)


def test_package_root_widget_exports_are_lazy() -> None:
    """Verify package-root import does not eagerly import widget modules."""
    code = """
import sys
import fabricops_kit
widget_modules = [
    "fabricops_kit.widgets.widget_data_agreement",
    "fabricops_kit.widgets.widget_data_steward",
    "fabricops_kit.widgets.widget_review_guardrail_governance",
]
assert not any(name in sys.modules for name in widget_modules), sorted(name for name in widget_modules if name in sys.modules)
value = fabricops_kit.widget_data_agreement
assert callable(value)
assert fabricops_kit.__dict__["widget_data_agreement"] is value
assert "fabricops_kit.widgets.widget_data_agreement" in sys.modules
"""
    active_workspace_id = os.environ.copy()
    active_workspace_id["PYTHONPATH"] = str(Path(__file__).resolve().parents[2] / "src")
    result = subprocess.run([sys.executable, "-c", code], env=active_workspace_id, text=True, capture_output=True, check=False)

    assert result.returncode == 0, result.stderr or result.stdout



def test_active_engineering_templates_do_not_call_internal_read_stages():
    """Standard templates and teaching demos use the simplified public interface."""
    root = Path(__file__).parents[2]
    for folder in ("notebooks", "DemoData"):
        for path in (root / "templates" / folder).glob("*.ipynb"):
            notebook = json.loads(path.read_text())
            for cell in notebook["cells"]:
                if cell["cell_type"] != "code":
                    continue
                code = _clean_notebook_code("".join(cell["source"]))
                assert "resolve_table_id" not in code, path.name
                assert "pipeline_read" not in code, path.name


@pytest.mark.parametrize("name", ["steward", "agreement"])
def test_governance_widget_rename_has_no_compatibility_surface(name: str) -> None:
    """New exports share one owner and removed modules cannot be imported."""
    new_name = f"widget_data_{name}"
    old_name = f"widget_render_data_{name}"
    owner = importlib.import_module(f"fabricops_kit.widgets.{new_name}")
    function = getattr(owner, new_name)
    assert getattr(fabricops_kit, new_name) is function
    assert getattr(widgets, new_name) is function
    assert str(inspect.signature(function)) == "(*, context: 'dict[str, Any] | None' = None) -> 'dict[str, Any]'"
    for package in (fabricops_kit, widgets):
        assert old_name not in package.__all__
        assert not hasattr(package, old_name)
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(f"fabricops_kit.widgets.{old_name}")
