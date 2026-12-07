"""Startup uses ordinary display output before synchronous services and real widgets."""
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import Mock

import ipywidgets as widgets
import pytest
from IPython import display as ip

from fabricops_kit.widgets.shared import WidgetStartup, form_page, list_data_stewards, list_data_agreements
from tests.helpers import agreement_config, framework_config, steward_row


@pytest.fixture
def outputs(monkeypatch):
    """Capture notebook protocol output while keeping native widget construction."""
    events = []
    monkeypatch.setattr(ip, "display", lambda value, **kw: events.append(("display", value, kw)))
    monkeypatch.setattr(ip, "update_display", lambda value, **kw: events.append(("update", value, kw)))
    return events


@pytest.mark.parametrize("name", ["widget_data_steward", "widget_data_agreement",
                                  "widget_data_contract", "widget_activate_pipeline"])
def test_public_widget_displays_before_services_without_duplicate_reads(name, monkeypatch, outputs):
    """Every public Governance entrypoint publishes loading before its first read."""
    module = import_module("fabricops_kit.widgets." + name)
    config = framework_config() if name == "widget_data_contract" else agreement_config()
    reads = []
    if name == "widget_data_agreement":
        from fabricops_kit.data_contract import shared as contracts
        from fabricops_kit.config import shared as config_shared
        monkeypatch.setattr(contracts, "read_governance_settings", lambda *a, **k: None)
        monkeypatch.setattr(config_shared, "read_governance_settings", lambda *a, **k: None)

    def read(label, result):
        def service(*args, **kwargs):
            assert len(outputs) >= 3
            assert "role=\"status\"" in outputs[-1][1].data
            assert "<progress " in outputs[-1][1].data
            reads.append(label)
            return result
        return service

    monkeypatch.setattr(module, "resolve_fabric_context", lambda **kw: (config, "dev", {}))
    if "steward" in name or "agreement" in name:
        monkeypatch.setattr(module, "list_data_stewards", read("stewards", [steward_row()]))
        if "agreement" in name:
            monkeypatch.setattr(module, "list_data_agreements", read("agreements", []))
        monkeypatch.setattr(module, "get_spark_session", lambda *_args, **kwargs: object())
        state = getattr(module, name)()
        root = state["container"]
        assert reads == (["agreements", "stewards"] if "agreement" in name else ["stewards"])
    elif name == "widget_data_contract":
        monkeypatch.setattr(module, "get_spark_session", lambda *_, **_kwargs: object())
        monkeypatch.setattr(module.contracts, "list_contract_governance_state", read("catalogue", {"tables": [], "contracts": []}))
        state = module.widget_data_contract()
        root = state["_controls"]["page"]
        assert reads == ["catalogue"]
    else:
        monkeypatch.setattr(module, "read_registry", read("deployments", []))
        monkeypatch.setattr(module, "read_approvals", read("approvals", []))
        monkeypatch.setattr(module, "get_spark_session", lambda *_args, **kwargs: object())
        state = module.widget_activate_pipeline()
        root = state["widget"]
        assert reads == ["approvals", "deployments"]
    assert outputs[-1][1] is root
    banner_updates = [
        value
        for kind, value, options in outputs
        if kind == "update" and str(options.get("display_id", "")).endswith("-banner")
    ]
    assert banner_updates
    banner = banner_updates[-1]
    if hasattr(root, "fabricops_page_banner"):
        assert banner is root.fabricops_page_banner
        copy, settings_header = banner.children[0].children
        assert root.fabricops_page_title in copy.value
        assert root.fabricops_page_description in copy.value
        toggle = settings_header.children[0]
        body = banner.children[1]
        assert toggle.description == "Settings" and body.layout.display == "none"
        toggle.value = True
        assert body.layout.display == ""
        toggle.value = False
        assert body.layout.display == "none"
        assert banner not in root.children
    else:
        assert root.fabricops_page_title in banner.data
        assert root.fabricops_page_description in banner.data
    # The shared stylesheet must remain rendered: display:none can prevent
    # Fabric notebook frontends from applying the embedded <style> rules.
    assert root.children[0] is root.fabricops_page_style
    assert root.children[0].layout.display is None
    assert root.children[0].layout.height == "0px"
    assert ".fabricops-form .fabricops-section" in root.children[0].value
    assert root.layout.border == "1px solid #dce4ed"
    assert root.layout.padding == "20px"
    if name == "widget_data_agreement":
        accordions = [child for child in root.children if isinstance(child, widgets.Accordion)]
        assert len(accordions) == 1
        assert "fabricops-sharing-terms" in accordions[0]._dom_classes
        assert accordions[0].layout.border == "1px solid #dce4ed"
    assert root.startup_timings["metadata_loading"] >= 0
    assert "interactive_ready" not in root.startup_timings
    root._view_count = 1
    assert root.startup_timings["interactive_ready"] >= root.startup_timings["form_display_submitted"]
    root.close()


def test_pipeline_loading_precedes_initialization_and_collect(monkeypatch, outputs):
    """The Engineering path keeps metadata collection and session work on this thread."""
    import IPython
    from fabricops_kit.pipeline import shared
    shell = SimpleNamespace(events=Mock())
    config = framework_config()
    monkeypatch.setattr(IPython, "get_ipython", lambda: shell)
    calls = []

    def reuse(**kwargs):
        assert outputs and "Pipeline execution" in outputs[0][1].data
        calls.append("reuse")
        return {"config": config, "scope_workspace_id": "dev"}

    def collect():
        assert "Loading optional saved" in outputs[-1][1].data
        calls.append("collect")
        return []

    monkeypatch.setattr(shared, "get_default_fabric_context", reuse)
    monkeypatch.setattr(shared, "resolve_fabric_context", lambda **kw: (config, "dev", {}))
    monkeypatch.setattr(shared, "get_spark_session", lambda *_args, **_kwargs: object())
    monkeypatch.setattr(shared, "read_lakehouse_table", lambda *a, **kw: SimpleNamespace(collect=collect))
    from fabricops_kit.activated_pipeline import shared as authority
    token = shared._ACTIVE_PIPELINE.set(None)
    session = None
    try:
        session = shared.start_pipeline_session("Dry Run")
        assert calls == ["reuse", "collect"]
        assert "spark_loading" in session.startup_timings
        assert session.controls == []
    finally:
        if session:
            session.close()
        shared._ACTIVE_PIPELINE.reset(token)


def test_load_failure_is_actionable_and_preserves_exception(outputs):
    """Report recovery steps without swallowing or exposing sensitive exception text in HTML."""
    startup = WidgetStartup("Data Agreement")
    original = RuntimeError("private <path>")
    with pytest.raises(RuntimeError) as caught:
        with startup.phase("metadata_loading", "Loading agreements…"):
            raise original
    assert caught.value is original
    assert "rerun this cell" in outputs[-1][1].data
    assert "private" not in outputs[-1][1].data
    assert "failed" in startup.timings


@pytest.mark.parametrize("loader", [list_data_stewards, list_data_agreements])
def test_missing_ok_never_turns_access_failure_into_empty_metadata(loader, monkeypatch):
    """Access failures must reach the startup error instead of a misleading empty form."""
    shared = import_module("fabricops_kit.widgets.shared")
    monkeypatch.setattr(shared, "read_lakehouse_table", Mock(side_effect=PermissionError("denied")))
    with pytest.raises(PermissionError):
        loader(agreement_config(), "dev", missing_ok=True)


def test_notebook_setup_summary_uses_escaped_styled_html(monkeypatch, outputs):
    """The banner sequences setup and emphasizes exact store parameter values."""
    import IPython
    from fabricops_kit.config import shared
    monkeypatch.setattr(IPython, "get_ipython", lambda: object())
    config = framework_config()
    context = SimpleNamespace(runtime_metadata={}, workspace_name="<workspace>", notebook_name="<notebook>",
                              run_id="generic", workspace_id="dev", paths=config.path_config.paths["dev"], readiness_status="ready",
                              validation_results=[])
    shared._print_notebook_setup_summary(context, config=config, config_workspace_id=None)
    html = outputs[-1][1].data
    assert "#0f6cbd" in html and "FabricOps v" in html
    assert "&lt;notebook&gt;" in html and "&lt;workspace&gt;" in html
    assert "text-transform:uppercase" in html and ">ready</span>" in html
    assert "Metadata schemas:" not in html
    assert "1. Configuration" in html and "2. Runtime" in html and "3. Fabric store parameters" in html
    assert "<strong>store=&quot;Bronze&quot;</strong>" in html
    assert "workspace ID: dev" in html and "item ID: dev-lakehouse-item" in html
    assert "Use the exact bold value" in html
    assert 'href="https://github.com/Voycepeh/FabricOps-Starter-Kit"' in html


def test_pipeline_reserved_startup_keeps_banner_separate_and_actionable_errors(outputs):
    """The persistent banner stays separate from the bounded loading/error region."""
    startup = WidgetStartup("Pipeline execution", tone="engineering", reserved_height="360px")
    with pytest.raises(PermissionError, match="denied"):
        with startup.phase("metadata_loading", "Loading registry…"):
            raise PermissionError("denied <private>")
    assert len([event for event in outputs if event[0] == "display"]) == 2
    assert {event[2]["display_id"] for event in outputs} == {
        startup.display_id, startup.display_id + "-banner"
    }
    banner = next(value.data for kind, value, options in outputs
                  if kind == "display" and options["display_id"] == startup.display_id + "-banner")
    assert "Pipeline execution" in banner
    for _kind, value, options in outputs:
        if options["display_id"] == startup.display_id:
            assert "height:360px" in value.data and "overflow:auto" in value.data
            assert "border-left:4px solid #0f6cbd" not in value.data
    assert 'role="alert"' in outputs[-1][1].data
    assert "rerun this cell" in outputs[-1][1].data and "private" not in outputs[-1][1].data


def test_pipeline_controls_and_report_are_populated_before_display(monkeypatch, outputs):
    """Real controls stay interactive and cell events refresh the bounded report."""
    import IPython
    from fabricops_kit.pipeline import shared
    from tests.unit.test_setup_pipeline import _row

    shell = SimpleNamespace(events=Mock())
    config = framework_config()
    monkeypatch.setattr(IPython, "get_ipython", lambda: shell)
    monkeypatch.setattr(shared, "get_default_fabric_context", lambda **kw: {"config": config, "scope_workspace_id": "dev"})
    monkeypatch.setattr(shared, "resolve_fabric_context", lambda **kw: (config, "dev", {}))
    monkeypatch.setattr(shared, "get_spark_session", lambda: object())
    monkeypatch.setattr(shared, "read_lakehouse_table", lambda *a, **kw: SimpleNamespace(collect=lambda: [_row()]))
    from fabricops_kit.activated_pipeline import shared as authority
    original_update = ip.update_display
    displayed_reports = []

    def update(value, **kwargs):
        if isinstance(value, widgets.VBox):
            displayed_reports.append(value.children[1].value)
        original_update(value, **kwargs)

    monkeypatch.setattr(ip, "update_display", update)
    token = shared._ACTIVE_PIPELINE.set(None)
    session = None
    try:
        session = shared.start_pipeline_session("Dry Run", inspector=lambda *args: "<p>Saved contract</p>")
        root = outputs[-1][1]
        assert root.layout.height == "360px" and root.layout.overflow == "auto"
        assert root.children[0] is root.fabricops_page_style
        assert root.children[0].layout.display is None
        assert root.children[0].layout.height == "0px"
        assert len([event for event in outputs if event[0] == "display"]) == 2
        assert displayed_reports and "incomplete" in displayed_reports[0]
        session.controls[0].value = "contract-source\n1"
        assert session.choices["source"] == {"contract_id": "contract-source", "contract_version": 1}
        assert root.children[-1].value == "<p>Saved contract</p>"
        session.controls[0].value = ""
        assert session.choices["source"] == {"no_contract": True}
        session.plan.evidence["operations"]["source:orders"] = {"status": "passed"}
        session.cell_completed(SimpleNamespace(error_in_exec=None, error_before_exec=None))
        assert "source:orders: passed" in session.report.value
        assert session.controls[0].disabled
        shell.events.register.assert_called_once_with("post_run_cell", session.cell_completed)
        root._view_count = 1
        assert "interactive_ready" in session.startup_timings
    finally:
        if session:
            session.close()
        shared._ACTIVE_PIPELINE.reset(token)
