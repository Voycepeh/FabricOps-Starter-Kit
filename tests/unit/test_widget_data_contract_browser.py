"""Optional Chromium geometry checks of native contract controls with in-memory services."""

from __future__ import annotations

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import shutil
from threading import Thread

import pytest

from tests.unit.test_widget_data_contract import _enable_ai, module, widget_runtime


@pytest.fixture
def contract_browser(tmp_path):
    """Serve offline widget snapshots without manually injecting enhancement JavaScript."""
    bundle = os.environ.get("FABRICOPS_WIDGET_EMBED_BUNDLE")
    if not bundle or not Path(bundle).is_file():
        pytest.skip("Set FABRICOPS_WIDGET_EMBED_BUNDLE to html-manager dist/embed.js.")
    playwright = pytest.importorskip("playwright.sync_api")
    widgets = pytest.importorskip("ipywidgets")
    from ipywidgets.embed import dependency_state, embed_minimal_html

    browser = shutil.which("chromium") or shutil.which("google-chrome")
    if not browser:
        pytest.skip("Chromium is required.")
    shutil.copyfile(bundle, tmp_path / "embed.js")
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(tmp_path)))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with playwright.sync_playwright() as driver:
            instance = driver.chromium.launch(executable_path=browser, headless=True, args=["--no-sandbox"])
            page = instance.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))

            def show(root, width, name):
                embed_minimal_html(str(tmp_path / "contract.html"), views=[root], requirejs=False,
                                   embed_url="./embed.js", state=dependency_state([root]))
                page.set_viewport_size({"width": width, "height": 900})
                page.goto(f"http://127.0.0.1:{server.server_port}/contract.html")
                page.wait_for_selector(".fabricops-data-contract")
                page.wait_for_timeout(150)
                if os.environ.get("FABRICOPS_WIDGET_SCREENSHOT_DIR"):
                    target = Path(os.environ["FABRICOPS_WIDGET_SCREENSHOT_DIR"])
                    target.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(target / f"{name}-{width}.png"), full_page=True)
                return page

            yield widgets, show
            assert not errors
            instance.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_searchable_entry_dropdown_wraps_and_filters_without_expanding_form(monkeypatch, contract_browser):
    """Open and search one dropdown; long labels fit without shifting adjacent fields."""
    widgets, show = contract_browser
    runtime = widget_runtime.__wrapped__(monkeypatch)
    runtime["catalogue"][0]["table_name"] = "inventory_movements_append_all_" * 7
    monkeypatch.setattr(module.shared, "require_ipywidgets", lambda: widgets)
    state = runtime["start"]()
    controls = state["_controls"]
    controls["workspace_select"].value = "dev"
    controls["store_select"].value = "Silver"
    from fabricops_kit.widgets import _FABRIC_NOTEBOOK_UX_JAVASCRIPT
    for width in (1440, 1050, 700, 420):
        page = show(controls["page"], width, "entry-dropdown")
        page.evaluate(_FABRIC_NOTEBOOK_UX_JAVASCRIPT)
        field = page.locator(".fabricops-searchable-selector-v2 input").nth(2)
        contract = page.locator(".fabricops-searchable-selector-v2").nth(3)
        before = contract.evaluate("e => [e.offsetTop, e.offsetLeft, e.offsetWidth, e.offsetHeight]")
        field.click()
        option = page.locator(".fabricops-selector-popup [role=option]").filter(has_text="inventory_movements").first
        option.wait_for()
        assert option.evaluate("e => e.scrollWidth <= e.clientWidth + 1")
        assert option.evaluate("e => getComputedStyle(e).whiteSpace === 'normal'")
        field.fill("no-such-dataset")
        assert page.locator(".fabricops-selector-popup [role=option]").count() == 0
        field.fill("inventory_movements")
        option.wait_for()
        assert contract.evaluate("e => [e.offsetTop, e.offsetLeft, e.offsetWidth, e.offsetHeight]") == before
        if os.environ.get("FABRICOPS_WIDGET_SCREENSHOT_DIR"):
            page.screenshot(path=str(Path(os.environ["FABRICOPS_WIDGET_SCREENSHOT_DIR"]) / f"dropdown-open-{width}.png"), full_page=True)
        assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")
        field.press("ArrowDown")
        field.press("Enter")
        assert page.locator(".fabricops-selector-popup").count() == 0
        assert "inventory_movements" in field.input_value()
        selected = page.locator(".fabricops-selector-value").nth(2)
        assert selected.evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    controls["page"].close()


def test_single_content_body_keeps_actions_and_navigation_outside_scroll(monkeypatch, contract_browser):
    """All tabs fit widths, with optional expansion confined to the active body."""
    widgets, show = contract_browser
    runtime = widget_runtime.__wrapped__(monkeypatch)
    _enable_ai(runtime, monkeypatch)
    monkeypatch.setattr(module.shared, "require_ipywidgets", lambda: widgets)
    state = runtime["open"]()
    controls = state["_controls"]
    for section in module._TABS:
        controls["top_nav"].value = section
        for width in (1440, 1050, 700, 420):
            page = show(controls["page"], width, section.replace(" ", "-"))
            result = page.evaluate("""() => {
                const root = document.querySelector('.fabricops-data-contract');
                const detail = root.querySelector('.fabricops-contract-detail');
                const nav = root.querySelector('.fabricops-contract-nav');
                const actions = root.querySelector('.fabricops-contract-actions');
                const before = [nav.getBoundingClientRect().top, actions.getBoundingClientRect().top];
                detail.scrollTop = detail.scrollHeight;
                return {
                    duplicateHeading: [...detail.querySelectorAll("h3")].some(e =>
                        ["Table", "File", "Columns", "Data Quality", "Review", "Logs"].includes(e.textContent.trim())),
                    overflow: document.documentElement.scrollWidth > innerWidth,
                    bounded: detail.clientHeight >= innerHeight * .7 && detail.clientHeight <= innerHeight,
                    compactHeader: innerWidth < 700 || root.querySelector(".fabricops-contract-sidebar").getBoundingClientRect().height < 150,
                    stable: before[0] === nav.getBoundingClientRect().top && before[1] === actions.getBoundingClientRect().top,
                    outside: !detail.contains(actions) && !detail.contains(nav),
                    actionVisible: actions.getBoundingClientRect().bottom <= innerHeight,
                };
            }""")
            assert not result["duplicateHeading"], (section, width, result)
            assert not result["overflow"], (section, width, result)
            assert result["bounded"] and result["stable"] and result["outside"], (section, width, result)
            assert result["actionVisible"] and result["compactHeader"], (section, width, result)
    controls["top_nav"].value = "Table"
    controls["table_context"].selected_index = 0
    page = show(controls["page"], 700, "expanded-context")
    assert page.locator(".fabricops-contract-detail").evaluate("e => e.clientHeight >= 630")
    page.set_viewport_size({"width": 1440, "height": 1200})
    assert page.locator(".fabricops-contract-detail").evaluate("e => e.clientHeight >= 1000")
    state["_dispose_editor"]()
    controls["page"].close()


def test_external_prompt_copy_supports_clipboard_and_keyboard_fallback(monkeypatch, contract_browser):
    """The Fabric-safe HTML action copies the canonical prompt and retains fallback selection."""
    from copy import deepcopy
    from fabricops_kit.widgets import _FABRIC_NOTEBOOK_UX_JAVASCRIPT
    from tests.unit.test_unified_sensitivity_assessment import prepared

    widgets, show = contract_browser
    pending = prepared()
    pending.pop("policy_version", None)
    runtime = widget_runtime.__wrapped__(monkeypatch)
    monkeypatch.setattr(module.shared, "require_ipywidgets", lambda: widgets)
    monkeypatch.setattr(module, "assess_sensitivity_profile", lambda *a, **k: deepcopy(pending))
    state = runtime["open"]()
    controls = state["_controls"]
    controls["assessment_method"].value = "external_ai"
    controls["run_assessment"].click()
    for width in (1440, 1024, 420):
        page = show(controls["page"], width, "external-assessment")
        page.evaluate(_FABRIC_NOTEBOOK_UX_JAVASCRIPT)
        page.context.grant_permissions(["clipboard-read", "clipboard-write"])
        page.locator("[data-fabricops-copy-assessment]").click()
        page.locator("[data-fabricops-copy-status]").filter(has_text="Prompt copied").wait_for()
        assert page.evaluate("navigator.clipboard.readText()") == pending["assessment_request"]["prompt"]
        page.evaluate("() => { navigator.clipboard.writeText = async () => { throw new Error('blocked'); }; }")
        page.locator("[data-fabricops-copy-assessment]").click()
        page.locator("[data-fabricops-copy-status]").filter(has_text="Prompt selected").wait_for()
        prompt = page.locator("textarea[readonly]")
        assert prompt.evaluate("e => e.selectionEnd - e.selectionStart === e.value.length")
        assert prompt.evaluate("e => document.activeElement === e")
        assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")
    controls["page"].close()


def test_shared_sharing_terms_header_retains_governance_style(contract_browser):
    """Native accordion headers keep the shared governance tint when expanded."""
    from fabricops_kit.widgets import shared

    widgets, show = contract_browser
    terms = widgets.Accordion(children=[widgets.HTML("Sharing conditions")], selected_index=None)
    terms.set_title(0, "Optional sharing terms")
    terms.add_class("fabricops-sharing-terms")
    root = shared.form_page(widgets, title="Data Agreement", description="Review sharing", children=[terms], tone="governance")
    root.add_class("fabricops-data-contract")
    try:
        for width in (1440, 1024, 320):
            page = show(root, width, "sharing-terms")
            header = page.get_by_text("Optional sharing terms", exact=True)
            assert header.locator("..").evaluate("e => getComputedStyle(e).backgroundColor") == "rgb(241, 237, 248)"
            header.click()
            assert page.get_by_text("Sharing conditions", exact=True).is_visible()
            assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")
    finally:
        root.close()
