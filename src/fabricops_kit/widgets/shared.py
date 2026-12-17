"""Shared widget rendering helpers for FabricOps notebook widgets."""

from __future__ import annotations

from fabricops_kit.io import read_lakehouse_table, write_lakehouse_table

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field as dataclass_field
from datetime import date, datetime, timezone
import hashlib
import json
import logging
from contextlib import contextmanager
from time import perf_counter
from typing import Any, Iterable, Mapping
import uuid

from fabricops_kit.config import shared as config_shared
from fabricops_kit.io.shared import (
    configured_lakehouse_schema,
    resolve_configured_lakehouse_table,
    retry_delta_metadata,
    write_metadata_frame,
)
from fabricops_kit.config.audit import _audit_timestamp_value, _resolve_action_by, build_runtime_audit_fields
from fabricops_kit.config.metadata_keys import _build_dq_rule_key
from fabricops_kit.config.metadata_schemas import (
    CANONICAL_METADATA_TABLES,
    coerce_metadata_row_types,
    metadata_table_physical_schema,
    metadata_table_schema_registry,
)
from fabricops_kit.pipeline.shared import DQ_RULE_TYPES


_WIDGET_LABEL_WIDTH = "150px"
_WIDGET_FIELD_MAX_WIDTH = "100%"
_WIDGET_STYLE = {"description_width": _WIDGET_LABEL_WIDTH}
_WIDGET_FIELD_MIN_WIDTH = "0"
_WIDGET_FIELD_WIDTH = "100%"
_TEXTAREA_HEIGHT = "80px"
_AUTHORING_PANE_HEIGHT = "560px"
_FORM_PAGE_HEIGHT = "720px"
_STATUS_MIN_HEIGHT = "32px"

_FORM_STYLE = """<style>
.fabricops-form {
    --form-accent:#0f6cbd; --form-tint:#eaf3fb; --form-text:#243449; --form-border:#dce4ed;
    font:13px/1.5 'Segoe UI',Arial,sans-serif; color:var(--form-text);
    background:#f6f8fb; border:1px solid var(--form-border); border-radius:10px;
    padding:20px; gap:16px; container-type:inline-size; scrollbar-gutter:stable;
}
.fabricops-form.fabricops-governance { --form-accent:#6750a4; --form-tint:#f1edf8; }
.fabricops-form, .fabricops-form *, .fabricops-form *::before, .fabricops-form *::after { box-sizing:border-box; }
.fabricops-form > *, .fabricops-form .widget-box > * { flex-shrink:0; }
.fabricops-form .widget-box, .fabricops-form .widget-gridbox { min-width:0; max-width:100%; }
.fabricops-form .widget-vbox { gap:12px; }
.fabricops-form .widget-hbox { gap:12px; flex-wrap:wrap; align-items:center; }
.fabricops-form .widget-inline-hbox:not(.widget-checkbox):not(.widget-html) {
    display:grid; grid-template-columns:minmax(0,1fr); align-items:start; gap:6px;
    width:100% !important; min-width:0 !important; max-width:100% !important; height:auto !important; margin:0;
}
.fabricops-form .widget-inline-hbox > .widget-label {
    width:100% !important; min-width:0 !important; max-width:100% !important;
    height:auto; min-height:0; margin:0; text-align:left; justify-self:start;
    white-space:normal; overflow-wrap:anywhere; font-size:13px; font-weight:600; line-height:1.5;
}
.fabricops-form .widget-label:empty { display:none; }
.fabricops-form .widget-html.widget-inline-hbox { display:block; width:100% !important; max-width:100% !important; margin:0; padding:0; }
.fabricops-form .widget-html-content { width:100%; max-width:none; padding:0; overflow-wrap:anywhere; line-height:1.5; }
.fabricops-form .widget-html:not(.fabricops-status):has(> .widget-html-content:empty),
.fabricops-form .widget-html:has(> .widget-html-content > style:only-child) { display:none; }
.fabricops-form .fabricops-page-header {
    background:var(--form-tint); border-left:4px solid var(--form-accent); border-radius:6px;
    padding:16px 20px; color:var(--form-text);
}
.fabricops-form.fabricops-banner {
    background:var(--form-tint); border:0; border-left:4px solid var(--form-accent);
    border-radius:6px; padding:16px 20px; gap:12px; overflow:visible;
}
.fabricops-form .fabricops-header-row { align-items:flex-start; flex-wrap:nowrap; }
.fabricops-form .fabricops-header-row > .widget-html { flex:1 1 auto; width:auto !important; }
.fabricops-form .fabricops-header-row > .widget-vbox { flex:0 0 auto; width:auto !important; max-width:45%; }
.fabricops-form .fabricops-page-title { font-size:21px; font-weight:650; line-height:1.3; }
.fabricops-form.fabricops-started .fabricops-page-title { display:none; }
.fabricops-form.fabricops-started .fabricops-page-header { display:none; }
.fabricops-form .fabricops-page-description { color:#526477; margin-top:5px; max-width:80ch; }
.fabricops-form .fabricops-section {
    background:#fff; border:1px solid var(--form-border) !important; border-radius:8px;
    padding:20px !important; gap:16px;
}
.fabricops-form .fabricops-section-heading { font-size:14px; font-weight:650; line-height:1.4; color:var(--form-text); }
.fabricops-form .fabricops-sharing-terms {
    width:100%; background:#fff; border:1px solid var(--form-border); border-radius:8px;
    overflow:visible;
}
.fabricops-form .fabricops-sharing-terms :is(.widget-accordion-title,.p-Accordion-header,.p-Accordion-headerText,.jupyter-widget-Collapse-header) {
    background:var(--form-tint); color:var(--form-text); font-weight:600;
}
.fabricops-form .fabricops-sharing-terms :is(.widget-accordion-content,.p-Accordion-content,.jupyter-widget-Collapse-contents) {
    background:#fff;
}

.fabricops-form .fabricops-authoring-pane { background:#fff; border:1px solid var(--form-border); border-radius:8px; padding:16px; }
.fabricops-form input:not([type=checkbox]), .fabricops-form select, .fabricops-form textarea {
    width:100%; min-width:0; max-width:100%; min-height:36px; border:1px solid #b8c5d3;
    border-radius:5px; padding:7px 10px; background:#fff; color:var(--form-text);
    font:13px/1.5 'Segoe UI',Arial,sans-serif;
}
.fabricops-form .fabricops-searchable-selector-v2,
.fabricops-form .fabricops-searchable-selector-v2 .widget-combobox-container,
.fabricops-form .fabricops-searchable-selector-v2 .widget-combobox-container input {
    width:100% !important; min-width:0 !important; max-width:100% !important;
}
.fabricops-form .fabricops-searchable-selector-v2 { position:relative; }
.fabricops-form .fabricops-searchable-selector-v2::after {
    content:"▾"; position:absolute; right:12px; bottom:9px; pointer-events:none; color:#526477;
}
.fabricops-form .fabricops-searchable-selector-v2 input { padding-right:30px; }
.fabricops-form .fabricops-searchable-selector-v2 input::-webkit-calendar-picker-indicator { display:none !important; }
.fabricops-form .fabricops-searchable-selector-v2.fabricops-selector-wrapped input {
    grid-area:2 / 1; height:100%;
}
.fabricops-form .fabricops-selector-value {
    grid-area:2 / 1; align-self:center; z-index:1; min-width:0;
    padding:8px 30px 8px 11px; pointer-events:none; white-space:normal; overflow-wrap:anywhere;
}
.fabricops-form .fabricops-selector-value[data-empty=true] { color:#657587; }
.fabricops-form .fabricops-selector-wrapped:focus-within .fabricops-selector-value { visibility:hidden; }
.fabricops-form .fabricops-selector-wrapped:not(:focus-within) input,
.fabricops-form .fabricops-selector-wrapped:not(:focus-within) input::placeholder { color:transparent; }
/* Portalled to body so notebook panes cannot clip the open menu. */
.fabricops-selector-popup {
    position:fixed; z-index:10000; box-sizing:border-box; overflow-y:auto; overflow-x:hidden;
    background:#fff; color:#243449; border:1px solid #b8c5d3; border-radius:5px;
    padding:4px; font:13px/1.5 'Segoe UI',Arial,sans-serif;
    box-shadow:0 4px 12px #19243a1a; overscroll-behavior:contain;
}
.fabricops-selector-popup [role=option] {
    padding:8px 10px; cursor:pointer; white-space:normal; overflow-wrap:anywhere;
}
.fabricops-selector-popup [role=option]:hover,
.fabricops-selector-popup [aria-selected=true] { background:#eaf3fb; outline:1px solid #0f6cbd; outline-offset:-1px; }
.fabricops-form .widget-textarea textarea { height:110px; min-height:96px; resize:vertical; }
.fabricops-form .widget-select select { height:130px; padding:5px; }
.fabricops-form .widget-select-multiple select { height:96px; }
.fabricops-form option { padding:6px 8px; }
.fabricops-form input:disabled, .fabricops-form select:disabled,
.fabricops-form textarea:disabled { background:#f2f5f8; color:#657587; }
.fabricops-form .widget-checkbox { display:flex; align-items:center; min-height:36px; min-width:0 !important; width:auto !important; max-width:100% !important; margin:0; }
.fabricops-form .widget-checkbox > .widget-label { display:none; }
.fabricops-form .widget-checkbox .widget-label-basic { display:flex; gap:8px; align-items:center; white-space:normal; margin:0; max-width:100%; }
.fabricops-form .widget-checkbox .widget-label-basic > span { min-width:0; white-space:normal; overflow-wrap:anywhere; }
.fabricops-form .widget-checkbox input { flex:0 0 14px; }
.fabricops-form input[type=checkbox] { width:14px; min-width:14px; height:14px; accent-color:var(--form-accent); }
.fabricops-form .widget-button, .fabricops-form .widget-toggle-button {
    min-height:36px; height:auto; border-radius:5px; padding:7px 14px; margin:0;
    font:600 13px/1.5 'Segoe UI',Arial,sans-serif; box-shadow:none; white-space:normal;
}
.fabricops-form .widget-button {
    width:auto; min-width:120px; max-width:100%; background:#fff; color:#34465b;
    border:1px solid #b8c5d3;
}
.fabricops-form .widget-button.mod-primary { background:var(--form-accent); border-color:var(--form-accent); color:#fff; }
.fabricops-form .widget-button.mod-info { background:#fff; border-color:var(--form-accent); color:var(--form-accent); }
.fabricops-form .widget-button.mod-danger { background:#fff; border-color:#c58a92; color:#a4262c; }
.fabricops-form .widget-button.fabricops-confirm-danger { background:#a4262c; border-color:#a4262c; color:#fff; }
.fabricops-form .widget-button.mod-warning { background:#fff6df; border-color:#9b7415; color:#735600; }
.fabricops-form .widget-button:disabled {
    background:#edf0f4; border-color:#d4dce5; color:#68788a; opacity:1; cursor:not-allowed;
}
.fabricops-form .widget-button:not(:disabled):hover { filter:brightness(.95); }
.fabricops-form :is(input,select,textarea,button,summary):focus-visible { outline:2px solid var(--form-accent); outline-offset:2px; }
.fabricops-form .widget-toggle-buttons > div { display:flex; flex-wrap:wrap; gap:4px; }
.fabricops-form .widget-toggle-buttons .mod-active { background:var(--form-tint); color:var(--form-accent); }
.fabricops-settings-body pre { white-space:pre-wrap; overflow-wrap:anywhere; }
.fabricops-form .fabricops-settings-toggle {
    min-width:96px; border:1px solid var(--form-border); border-radius:18px;
    background:#fff; color:var(--form-text);
}
.fabricops-form .fabricops-settings-toggle.mod-active { background:var(--form-tint); }
@container (max-width:680px) {
    .fabricops-form .fabricops-settings-fields { grid-template-columns:minmax(0,1fr) !important; }
}
.fabricops-form .fabricops-actions { gap:10px; flex-wrap:wrap; }
.fabricops-form summary { cursor:pointer; padding:7px 0; font-weight:600; color:var(--form-accent); }
.fabricops-form details { min-width:0; max-width:100%; }
.fabricops-form table { width:100%; border-collapse:collapse; font-size:12px; }
.fabricops-form th { background:#f2f5f9; color:#526477; text-align:left; }
.fabricops-form td, .fabricops-form th { padding:10px 12px; border-bottom:1px solid #e8edf3; overflow-wrap:anywhere; }
.fabricops-form pre { white-space:pre-wrap; overflow-wrap:anywhere; }
.fabricops-form .fabricops-document-row { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,2fr) auto; gap:12px; align-items:end; }
@container (max-width:800px) {
    .fabricops-form .fabricops-authoring-workspace, .fabricops-form .fabricops-activation-flow,
    .fabricops-form .fabricops-document-row { grid-template-columns:minmax(0,1fr) !important; }
    .fabricops-form .fabricops-steward-panels { display:grid; grid-template-columns:minmax(0,1fr); }
    .fabricops-form .fabricops-steward-panels > .widget-vbox { width:100% !important; min-width:0 !important; }
}
@media (prefers-reduced-motion:reduce) { .fabricops-form * { scroll-behavior:auto !important; } }
</style>"""


DATA_CONTRACT_TABLE = "METADATA_DATA_CONTRACT"


def parse_data_contract_payload(row: Mapping[str, Any]) -> dict[str, Any]:
    """Parse and validate the immutable identity in one contract payload."""
    try:
        payload = json.loads(str(row.get("contract_payload_json") or ""))
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("Selected contract_payload_json is invalid JSON.") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("contract"), dict) or not isinstance(payload.get("table"), dict):
        raise ValueError("Selected Data Contract payload must identify its contract and table.")
    if str(payload["contract"].get("contract_id") or "") != str(row.get("contract_id") or ""):
        raise ValueError("Selected Data Contract payload contract_id does not match its version row.")
    if int(payload["contract"].get("contract_version") or 0) != int(row.get("contract_version") or 0):
        raise ValueError("Selected Data Contract payload contract_version does not match its version row.")
    if str(payload["table"].get("table_id") or "") != str(row.get("table_id") or ""):
        raise ValueError("Selected Data Contract payload table_id does not match its version row.")
    return payload


def require_ipywidgets():
    """Return ipywidgets or raise an actionable optional-dependency error."""
    try:
        import ipywidgets as widgets
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(
            "The FabricOps widget feature requires the 'dq-review' extra. "
            'Install with: pip install "fabricops-kit[dq-review]"'
        ) from exc
    return widgets


def widget_common(widgets_module: Any, description: str, *, textarea: bool = False) -> dict[str, Any]:
    """Return common style and layout keyword arguments for form controls."""
    label = str(description or "").strip()
    common: dict[str, Any] = {
        "description": label,
        "style": {
            **_WIDGET_STYLE,
            "description_width": _WIDGET_LABEL_WIDTH if label else "0px",
        },
    }
    layout_class = getattr(widgets_module, "Layout", None)
    if layout_class is not None:
        kwargs = {
            "width": _WIDGET_FIELD_WIDTH,
            "min_width": _WIDGET_FIELD_MIN_WIDTH,
            "max_width": _WIDGET_FIELD_MAX_WIDTH,
        }
        if textarea:
            kwargs["height"] = _TEXTAREA_HEIGHT
        common["layout"] = layout_class(**kwargs)
    return common


def form_page(widgets: Any, *, title: str, description: str, children: Iterable[Any], tone: str = "engineering", settings: Any = None) -> Any:
    """Compose a bounded notebook form with shared fields and a pastel workflow header."""
    header_copy = widgets.HTML(
        value=(
            _FORM_STYLE
            + ('<div>' if settings is not None else '<div class="fabricops-page-header">')
            + f'<div class="fabricops-page-title" style="font:650 21px/1.3 Segoe UI,Arial,sans-serif;color:#243449;">{_html_escape(title)}</div>'
            f'<div class="fabricops-page-description" style="font:13px/1.5 Segoe UI,Arial,sans-serif;color:#526477;margin-top:5px;">{_html_escape(description)}</div>'
            "</div>"
        ),
        layout=widgets.Layout(width="100%", height="auto", overflow="visible"),
    )
    header = header_copy
    if settings is not None:
        # Reuse the live controls and callbacks; keep the expanded editor full width.
        row = widgets.HBox([header, settings.children[0]], layout=widgets.Layout(width="100%"))
        row.add_class("fabricops-header-row")
        header = widgets.VBox([row, settings.children[1]], layout=widgets.Layout(width="100%"))
        header.add_class("fabricops-form")
        header.add_class("fabricops-banner")
        header.add_class("fabricops-governance" if tone == "governance" else "fabricops-engineering")
    page = widgets.VBox(
        [header, *children],
        layout=widgets.Layout(
            width="100%", min_width="0", max_width="100%",
            height=_FORM_PAGE_HEIGHT, overflow="auto",
            border="1px solid #dce4ed", padding="20px",
        ),
    )
    # Keep a zero-height but *rendered* stylesheet carrier in the widget tree.
    # Fabric notebook frontends may discard CSS inside display:none widget views.
    # The explicit Layout styles above preserve the outer form border if CSS is scoped.
    page.fabricops_page_style = widgets.HTML(
        value=_FORM_STYLE,
        layout=widgets.Layout(width="100%", height="0px", min_height="0px", overflow="hidden"),
    )
    if settings is not None:
        page.fabricops_page_banner = header
    page.fabricops_page_header_copy = header_copy
    page.fabricops_page_title = title
    page.fabricops_page_description = description
    page.fabricops_page_tone = tone
    add_class = getattr(page, "add_class", None)
    if callable(add_class):
        add_class("fabricops-form")
        add_class("fabricops-governance" if tone == "governance" else "fabricops-engineering")
    return page


class WidgetStartup:
    """Publish plain HTML before blocking I/O, independently of widget comms.

    Timings describe kernel milestones, not browser paint. A frontend view-count
    acknowledgement records readiness separately when the widget manager supports it.
    Spark always remains on the calling notebook thread.
    """

    def __init__(self, title: str, *, tone: str = "governance", reserved_height: str | None = None):
        """Submit the themed banner and initial loading state as ordinary HTML."""
        from IPython import display as ip

        self.ip = ip
        self.title = title
        self.reserved_height = reserved_height
        self.started = perf_counter()
        self.timings: dict[str, float] = {}
        self.phase_elapsed = 0.0
        self.logger = logging.getLogger(__name__)
        self.display_id = "fabricops-startup-" + uuid.uuid4().hex
        self.html_available = callable(getattr(ip, "HTML", None))
        accent, tint = ("#6750a4", "#f1edf8") if tone == "governance" else ("#0f6cbd", "#eaf3fb")
        self.banner = (
            '<div style="font:13px/1.5 Segoe UI,Arial,sans-serif;color:#243449;'
            f'background:{tint};border-left:4px solid {accent};padding:16px 20px;border-radius:6px">'
            f'<div style="font-size:21px;font-weight:650">{_html_escape(title)}</div></div>'
        )
        if self.html_available:
            loading = ('<p role="status" aria-live="polite">Initializing FabricOps…</p>'
                       '<progress aria-label="Initializing FabricOps" style="width:100%;height:6px"></progress>')
            # Keep the banner in its own stable output. Replacing a plain HTML
            # loading view with a widget view in the same output can flicker in
            # notebook frontends, especially when the placeholder also owns the banner.
            ip.display(ip.HTML(self.banner), display_id=self.display_id + "-banner")
            ip.display(ip.HTML(self._reserved_html(loading) if reserved_height else loading),
                       display_id=self.display_id)
        self.mark("first_display_submitted")

    def _reserved_html(self, content: str) -> str:
        """Reserve a bounded loading/error region beneath the persistent banner."""
        return (f'<div style="height:{_html_escape(self.reserved_height)};box-sizing:border-box;overflow:auto;'
                'font:13px/1.5 Segoe UI,Arial,sans-serif;color:#243449;background:#f6f8fb;'
                'border:1px solid #dce4ed;border-radius:10px;padding:20px;scrollbar-gutter:stable">'
                + content + '</div>')

    def mark(self, name: str) -> None:
        """Record an elapsed kernel milestone without claiming frontend paint."""
        self.timings[name] = perf_counter() - self.started
        self.logger.info("FabricOps startup %s: %s=%.3fs", self.title, name, self.timings[name])

    @contextmanager
    def phase(self, name: str, message: str):
        """Time one synchronous stage and retain actionable failure output."""
        began = perf_counter()
        if self.html_available:
            content = (f'<p role="status">{_html_escape(message)}</p>'
                       f'<progress aria-label="{_html_escape(message)}" '
                       'style="width:100%;height:6px"></progress>')
            self.ip.update_display(self.ip.HTML(self._reserved_html(content) if self.reserved_height else content),
                                   display_id=self.display_id)
        try:
            yield
        except BaseException:
            if self.html_available:
                content = ('<p role="alert">Unable to load ' + _html_escape(self.title)
                    + '. Check the active FabricOps configuration, Metadata store access and Spark session, '
                    'then rerun this cell. The original error is reported below.</p>')
                self.ip.update_display(self.ip.HTML(self._reserved_html(content) if self.reserved_height else content),
                                       display_id=self.display_id)
            self.mark("failed")
            raise
        finally:
            elapsed = perf_counter() - began
            self.phase_elapsed += elapsed
            self.timings[name] = self.timings.get(name, 0.0) + elapsed
            self.logger.info("FabricOps startup %s: %s=%.3fs", self.title, name, self.timings[name])

    def display(self, root: Any) -> None:
        """Populate the output once; keep the already visible banner in place."""
        self.timings["widget_construction"] = max(0.0, perf_counter() - self.started
            - self.phase_elapsed - self.timings["first_display_submitted"])
        self.mark("controls_constructed")
        if self.html_available:
            banner = getattr(root, "fabricops_page_banner", None)
            if banner is not None:
                if self.reserved_height:
                    root.layout.height = self.reserved_height
                self.ip.update_display(banner, display_id=self.display_id + "-banner")
                root.children = (root.fabricops_page_style, *root.children[1:])
            elif self.reserved_height:
                root.layout.height = self.reserved_height
                # Preserve the page description in the persistent banner while
                # hiding the duplicate header in the replaceable widget body.
                title = getattr(root, "fabricops_page_title", self.title)
                tone = getattr(root, "fabricops_page_tone", "governance")
                description = getattr(root, "fabricops_page_description", "")
                accent, tint = (( "#6750a4", "#f1edf8") if tone == "governance"
                                else ("#0f6cbd", "#eaf3fb"))
                subtitle = (
                    f'<div style="color:#526477;margin-top:5px;max-width:80ch">'
                    f'{_html_escape(description)}</div>'
                    if description else ""
                )
                self.banner = (
                    '<div style="font:13px/1.5 Segoe UI,Arial,sans-serif;color:#243449;'
                    f'background:{tint};border-left:4px solid {accent};padding:16px 20px;border-radius:6px">'
                    f'<div style="font-size:21px;font-weight:650">{_html_escape(title)}</div>'
                    f'{subtitle}</div>'
                )
                self.ip.update_display(self.ip.HTML(self.banner), display_id=self.display_id + "-banner")
                root.children = (root.fabricops_page_style, *root.children[1:])
            else:
                # Keep the title and description together in the static banner while
                # hiding the duplicate header embedded in the returned widget tree.
                title = getattr(root, "fabricops_page_title", self.title)
                tone = getattr(root, "fabricops_page_tone", "governance")
                description = getattr(root, "fabricops_page_description", "")
                accent, tint = (("#6750a4", "#f1edf8") if tone == "governance"
                                else ("#0f6cbd", "#eaf3fb"))
                subtitle = (
                    f'<div style="color:#526477;margin-top:5px;max-width:80ch">'
                    f'{_html_escape(description)}</div>'
                    if description else ""
                )
                self.banner = (
                    '<div style="font:13px/1.5 Segoe UI,Arial,sans-serif;color:#243449;'
                    f'background:{tint};border-left:4px solid {accent};padding:16px 20px;border-radius:6px">'
                    f'<div style="font-size:21px;font-weight:650">{_html_escape(title)}</div>'
                    f'{subtitle}</div>'
                )
                self.ip.update_display(self.ip.HTML(self.banner), display_id=self.display_id + "-banner")
                root.children = (root.fabricops_page_style, *root.children[1:])
            if hasattr(root, "_view_count"):
                root._view_count = 0

                def viewed(change):
                    if change["new"] and "interactive_ready" not in self.timings:
                        self.mark("interactive_ready")
                        root.unobserve(viewed, names="_view_count")

                root.observe(viewed, names="_view_count")
            self.ip.update_display(root, display_id=self.display_id)
        else:
            self.ip.display(root)
        root.startup_timings = self.timings
        self.mark("form_display_submitted")


def status_message(widgets: Any) -> Any:
    """Create a full-width message region that reserves space as text changes."""
    message = widgets.HTML(value="", layout=widgets.Layout(
        width="100%",
        min_width="0",
        max_width="100%",
        min_height=_STATUS_MIN_HEIGHT,
        height="auto",
        overflow="visible",
    ))
    add_class = getattr(message, "add_class", None)
    if callable(add_class):
        add_class("fabricops-status")
    return message


def bounded_region(widgets: Any, children: Iterable[Any], *, height: str = _AUTHORING_PANE_HEIGHT) -> Any:
    """Contain long authoring content in a stable, internally scrolling region."""
    return widgets.VBox(
        list(children),
        layout=widgets.Layout(
            width="100%",
            min_width="0",
            max_width="100%",
            height=height,
            overflow="auto",
            gap="8px",
        ),
    )


def authoring_pane(widgets: Any, *, title: str, children: Iterable[Any]) -> Any:
    """Compose one named, bounded pane in a landscape authoring workspace."""
    heading = widgets.HTML(
        value=(
            '<div style="color:#0f548c;font-size:15px;font-weight:600;'
            f'border-bottom:1px solid #d7e7f5;padding-bottom:6px;">{_html_escape(title)}</div>'
        )
    )
    pane = bounded_region(widgets, [heading, *children])
    add_class = getattr(pane, "add_class", None)
    if callable(add_class):
        add_class("fabricops-authoring-pane")
    return pane


def authoring_workspace(
    widgets: Any,
    *,
    target: Iterable[Any],
    selection: Iterable[Any],
    configuration: Iterable[Any],
    titles: tuple[str, str, str] = ("Target", "Selection", "Configuration"),
) -> Any:
    """Compose a stable full-width 25/30/45 landscape authoring workspace."""
    panes = [
        authoring_pane(widgets, title=title, children=children)
        for title, children in zip(titles, (target, selection, configuration), strict=True)
    ]
    workspace = widgets.GridBox(
        panes,
        layout=widgets.Layout(
            width="100%",
            min_width="0",
            max_width="100%",
            grid_template_columns="minmax(0, 25fr) minmax(0, 30fr) minmax(0, 45fr)",
            grid_gap="12px",
            align_items="stretch",
            overflow="visible",
        ),
    )
    add_class = getattr(workspace, "add_class", None)
    if callable(add_class):
        add_class("fabricops-authoring-workspace")
    return workspace


def preview_region(widgets: Any, preview: Any, *, height: str = "180px") -> Any:
    """Apply a bounded, readable layout to a canonical preview control."""
    preview.layout = widgets.Layout(
        width="100%", min_width="0", max_width="100%", height=height, overflow="auto"
    )
    return preview


def form_section(widgets: Any, *, title: str, children: Iterable[Any]) -> Any:
    """Group naturally expanding form content in one consistent FabricOps section."""
    heading = widgets.HTML(
        value=f'<div class="fabricops-section-heading">{_html_escape(title)}</div>',
        layout=widgets.Layout(width="100%", height="auto", overflow="visible"),
    )
    section = widgets.VBox(
        [heading, *children],
        layout=widgets.Layout(
            width="100%", height="auto", overflow="visible",
            border="1px solid #dce4ed", padding="20px",
        ),
    )
    add_class = getattr(section, "add_class", None)
    if callable(add_class):
        add_class("fabricops-section")
    return section


def form_grid(widgets: Any, children: Iterable[Any]) -> Any:
    """Lay out form controls in responsive, wrapping columns."""
    return widgets.GridBox(
        list(children),
        layout=widgets.Layout(
            width="100%",
            height="auto",
            overflow="visible",
            grid_template_columns="repeat(auto-fit, minmax(min(100%, 280px), 1fr))",
            grid_gap="16px 24px",
        ),
    )


def checkbox_group(widgets: Any, *, label: str, checkboxes: Iterable[Any]) -> Any:
    """Render a labelled, naturally expanding checkbox option group."""
    label_widget = widgets.HTML(value=f"<b>{_html_escape(label)}</b>")
    options = widgets.GridBox(
        list(checkboxes),
        layout=widgets.Layout(
            width="100%",
            height="auto",
            overflow="visible",
            grid_template_columns="repeat(auto-fit, minmax(140px, 1fr))",
            grid_gap="6px 12px",
        ),
    )
    return widgets.VBox(
        [label_widget, options], layout=widgets.Layout(width="100%", height="auto", overflow="visible", gap="4px")
    )


def action_row(widgets: Any, controls: Iterable[Any], *, consequence: Any | None = None) -> Any:
    """Position form actions and an optional consequence summary in a footer row."""
    children = ([consequence] if consequence is not None else []) + list(controls)
    row = widgets.HBox(
        children,
        layout=widgets.Layout(
            width="100%",
            height="auto",
            overflow="visible",
            justify_content="flex-end",
            align_items="center",
            gap="10px",
        ),
    )

    add_class = getattr(row, "add_class", None)
    if callable(add_class):
        add_class("fabricops-actions")
    return row


def _html_escape(value: Any) -> str:
    """Return display-safe HTML text for notebook context snippets."""
    import html

    return html.escape(str(value or ""))


def render_searchable_selector(
    *,
    widgets: Any,
    label: str,
    rows: list[dict[str, Any]],
    label_fn: Callable[[dict[str, Any]], str],
    value_fn: Callable[[dict[str, Any]], str],
    placeholder: str = "Search...",
    max_results: int = 25,
    search_fields: list[str] | None = None,
    context_fields: list[tuple[str, str]] | None = None,
    empty_label: str | None = None,
    selected_value: str | None = None,
    search_label: str | None = None,
) -> dict[str, Any]:
    """Render a compact searchable combobox backed by stable row values."""
    del max_results, search_fields, search_label

    combobox = widgets.Combobox(
        value="",
        options=[],
        placeholder=placeholder,
        ensure_option=True,
        **widget_common(widgets, label),
    )
    add_class = getattr(combobox, "add_class", None)
    if callable(add_class):
        add_class("fabricops-searchable-selector-v2")
    selector = widgets.Select(options=[])
    context = widgets.HTML(value="")
    lookup: dict[str, dict[str, Any]] = {}
    labels_by_value: dict[str, str] = {}
    values_by_label: dict[str, str] = {}
    indexed_rows: list[dict[str, Any]] = []
    syncing = False

    def _context_html(row: dict[str, Any] | None) -> str:
        if not row or not context_fields:
            return ""
        parts = [
            f"<b>{_html_escape(field_label)}:</b> {_html_escape(row.get(field, ''))}"
            for field, field_label in context_fields
        ]
        return "<br>".join(parts)

    def _unique_label(base_label: str, value: str) -> str:
        candidate = base_label
        if candidate not in values_by_label:
            return candidate
        if values_by_label[candidate] == value:
            return candidate
        suffix = 2
        while f"{base_label} · {suffix}" in values_by_label:
            suffix += 1
        return f"{base_label} · {suffix}"

    def _set_rows(new_rows: list[dict[str, Any]]) -> None:
        lookup.clear()
        labels_by_value.clear()
        values_by_label.clear()
        indexed_rows.clear()
        if empty_label is not None:
            labels_by_value[""] = empty_label
            values_by_label[empty_label] = ""
        for row in new_rows:
            value = str(value_fn(row) or "")
            if not value:
                continue
            base_label = str(label_fn(row) or value)
            display_label = _unique_label(base_label, value)
            lookup[value] = row
            labels_by_value[value] = display_label
            values_by_label[display_label] = value
            indexed_rows.append(row)

    def _sync_visible_value() -> None:
        nonlocal syncing
        value = str(selector.value or "")
        label_value = labels_by_value.get(value, "") if value else ""
        syncing = True
        try:
            combobox.value = label_value
            context.value = _context_html(lookup.get(value))
        finally:
            syncing = False

    def _refresh_options(*_: Any) -> None:
        candidate = selected_value if selected_value is not None else str(selector.value or "")
        options = [(labels_by_value[value], value) for value in labels_by_value]
        values = [value for _, value in options]
        selector.options = options
        combobox.options = [label_value for label_value, _ in options]
        selector.value = candidate if candidate in values else (values[0] if values else None)
        _sync_visible_value()

    def _on_combobox(change: dict[str, Any]) -> None:
        nonlocal syncing
        if syncing or change.get("name") != "value":
            return
        label_value = str(change.get("new") or "")
        if label_value not in values_by_label:
            return
        syncing = True
        try:
            selector.value = values_by_label[label_value]
        finally:
            syncing = False
        context.value = _context_html(lookup.get(str(selector.value or "")))

    def _on_select(change: dict[str, Any]) -> None:
        if change.get("name") == "value" and not syncing:
            _sync_visible_value()

    def _on_disabled(change: dict[str, Any]) -> None:
        combobox.disabled = bool(change["new"])

    def _refresh_rows(new_rows: list[dict[str, Any]], selected: str | None = None) -> None:
        nonlocal selected_value
        selected_value = selected
        _set_rows(new_rows)
        _refresh_options()

    combobox.observe(_on_combobox, names="value")
    selector.observe(_on_select, names="value")
    selector.observe(_on_disabled, names="disabled")
    _set_rows(rows)
    _refresh_options()
    selector.refresh_rows = _refresh_rows
    children = [combobox]
    if context_fields:
        children.append(context)
    container = widgets.VBox(
        children,
        layout=widgets.Layout(
            width="100%", min_width="0", max_width="100%",
            height="auto", overflow="visible", gap="6px",
        ),
    )
    return {
        "container": container,
        "search": combobox,
        "selector": selector,
        "context": context,
        "rows_by_value": lookup,
    }

def render_custom_fields(config: list[dict[str, Any]] | dict[str, Any], *, values: dict[str, Any] | None = None) -> dict[str, Any]:
    """Render organization-specific custom fields from normalized config."""
    widgets = require_ipywidgets()
    fields = config.get("custom_fields", []) if isinstance(config, dict) else config
    rendered: dict[str, Any] = {}
    values = values or {}
    for field in fields or []:
        key = str(field.get("key") or "").strip()
        if not key:
            continue
        label = str(field.get("label") or key.replace("_", " ").title())
        field_type = str(field.get("type") or "text").lower()
        default = values.get(key, field.get("default", ""))
        common = widget_common(widgets, label, textarea=field_type == "textarea")
        if field_type == "textarea":
            rendered[key] = widgets.Textarea(value=str(default or ""), **common)
        elif field_type == "dropdown":
            options = [
                (str(option[0]), option[1]) if isinstance(option, (tuple, list)) and len(option) == 2
                else (str(option), option)
                for option in (field.get("options", []) or [])
            ]
            option_values = [option[1] for option in options]
            if field.get("required"):
                value = default if default in option_values else (option_values[0] if option_values else "")
            else:
                value = default if default in option_values else ""
            options = [("Select an option", ""), *options]
            rendered[key] = widgets.Dropdown(options=options, value=value, **common)
        elif field_type == "checkbox":
            rendered[key] = widgets.Checkbox(value=bool(default), **common)
        else:
            rendered[key] = widgets.Text(value=str(default or ""), **common)
    return rendered


def standard_widget(field: str, value: Any = "", *, options: list[Any] | None = None) -> Any:
    """Render a standard widget control for a configured field name."""
    widgets = require_ipywidgets()
    description = field.replace("_", " ").title()
    if options is not None:
        option_values = [
            option[1] if isinstance(option, tuple) and len(option) == 2 else option
            for option in options
        ]
        default_value = value if value in option_values else (option_values[0] if option_values else None)
        return widgets.Dropdown(options=options, value=default_value, **widget_common(widgets, description))
    if field.endswith("_date") or field in {"effective_from", "effective_to", "start_date", "expiry_date"}:
        return widgets.DatePicker(value=date.fromisoformat(str(value)[:10]) if value else None, **widget_common(widgets, description))
    if field == "is_active":
        return widgets.Checkbox(value=True if value == "" else str(value).strip().lower() in {"1", "true", "yes", "y"}, **widget_common(widgets, description))
    if field in {"business_purpose"}:
        return widgets.Textarea(value=str(value or ""), **widget_common(widgets, description, textarea=True))
    return widgets.Text(value=str(value or ""), **widget_common(widgets, description))


# Widget-owned helper implementations migrated from data_agreement.py.
DATA_AGREEMENT_TABLE = "METADATA_DATA_AGREEMENT"
DATA_STEWARD_TABLE = "METADATA_DATA_STEWARD"
STANDARD_RUNTIME_AUDIT_COLUMNS = ["_committed_by", "_committed_at", "_workspace_id", "_workspace_name", "_notebook_id", "_notebook_name", "_metadata_lakehouse_name", "_activity_id"]
# Group name and contact are computed from group_code and the current Primary.
DATA_STEWARD_VISIBLE_FIELDS = ["group_code", "description"]
DATA_STEWARD_BACKEND_FIELDS = [
    "steward_id", "steward_name", *DATA_STEWARD_VISIBLE_FIELDS,
    "members_json", "sensitivity_rules_json", "contact", "is_active",
]
DATA_AGREEMENT_VISIBLE_FIELDS = ["agreement_name", "participants_json", "start_date", "expiry_date", "business_purpose"]
DATA_AGREEMENT_GENERATED_FIELDS = ["agreement_id", "agreement_version"]
DATA_STEWARD_FIELDS = DATA_STEWARD_BACKEND_FIELDS + ["custom_fields_json"] + STANDARD_RUNTIME_AUDIT_COLUMNS
DATA_AGREEMENT_FIELDS = DATA_AGREEMENT_GENERATED_FIELDS + DATA_AGREEMENT_VISIBLE_FIELDS + ["ownership_json", "supporting_documents_json", "approved_usage_json", "custom_fields_json"] + STANDARD_RUNTIME_AUDIT_COLUMNS
WIDGET_CONFIG_DEFAULTS = {"data_steward_widget": {"visible_columns": DATA_STEWARD_VISIBLE_FIELDS, "custom_fields": []}, "data_agreement_widget": {"visible_columns": DATA_AGREEMENT_VISIBLE_FIELDS, "approved_usage_options": ["internal", "research", "external"], "custom_fields": []}}
FIELD_LABELS = {"participants_json": "Participating Data Stewards","steward_id": "Steward ID", "steward_name": "Team name", "steward_role": "Steward Role", "contact": "Team contact (optional)", "effective_from": "Effective From", "effective_to": "Effective To", "is_active": "Is Active", "agreement_name": "Agreement Name", "start_date": "Start Date", "expiry_date": "Expiry Date", "business_purpose": "Business Purpose"}
CATALOGUE_TABLE = "METADATA_DATA_CATALOGUE"
PROFILED_TABLE = "METADATA_DATA_PROFILED"
GUARDRAIL_RESULTS_TABLE = "METADATA_GUARDRAIL_RESULTS"
GUARDRAIL_TYPES = ["schema", "freshness", "profile_behavior", "dq"]
DATA_ACCESS_TABLE = "METADATA_DATA_ACCESS"
CLASSIFICATION_LEVELS = list(config_shared.DEFAULT_CLASSIFICATION_LEVELS)


@dataclass
class PipelineRunContext:
    """Internal runtime context resolved for guided notebook defaults."""

    run_id: str
    pipeline_started_at: str
    pipeline_name: str
    spark_session: Any = None
    metadata_schema: str = ""
    notebook_type: str = "02_pipeline"
    agreement_id: str = ""
    agreement_version: str = ""
    agreement: dict[str, Any] = dataclass_field(default_factory=dict)
    context: dict[str, Any] | None = None
    read_only: bool = False
    source_definitions: dict[str, dict[str, Any]] = dataclass_field(default_factory=dict)
    target_definitions: dict[str, dict[str, Any]] = dataclass_field(default_factory=dict)


_ACTIVE_PIPELINE_CONTEXT: PipelineRunContext | None = None


def pipeline_active_context() -> PipelineRunContext | None:
    """Return the active pipeline context when one has been started."""
    return _ACTIVE_PIPELINE_CONTEXT


_SELECTED_AGREEMENT: dict[str, Any] | None = None


def serialize_custom_fields(values: dict[str, Any] | None) -> str:
    """Serialize organization-specific intake values to deterministic JSON.

    Parameters
    ----------
    values : dict[str, Any] or None
        Extra values collected from configured custom fields.

    Returns
    -------
    str
        JSON object text suitable for ``custom_fields_json``.

    """
    return json.dumps(values or {}, sort_keys=True, default=to_iso_date)

def deserialize_custom_fields(custom_fields_json: Any) -> dict[str, Any]:
    """Deserialize stored custom-field JSON for widget display.

    Parameters
    ----------
    custom_fields_json : Any
        JSON object text, an existing mapping, or a blank value.

    Returns
    -------
    dict[str, Any]
        Parsed custom field values. Blank input produces an empty mapping.

    Raises
    ------
    ValueError
        If non-blank text is not a JSON object.

    """
    if custom_fields_json in (None, ""):
        return {}
    if isinstance(custom_fields_json, dict):
        return dict(custom_fields_json)
    try:
        values = json.loads(str(custom_fields_json))
    except json.JSONDecodeError as exc:
        raise ValueError("custom_fields_json must be a JSON object.") from exc
    if not isinstance(values, dict):
        raise ValueError("custom_fields_json must be a JSON object.")
    return values

def config_value(config: Any, name: str, default: Any) -> Any:
    """Return a data-agreement widget configuration value."""
    agreement_config = config.get("data_agreement_config", config) if isinstance(config, dict) else getattr(config, "data_agreement_config", config)
    if isinstance(agreement_config, dict):
        return agreement_config.get(name, default)
    return getattr(agreement_config, name, default)

def get_widget_visible_fields(config: Any, kind: str) -> list[str]:
    """Return configured editable columns without backend audit fields.

    Parameters
    ----------
    config : FrameworkConfig or dict
        Workspace configuration containing widget settings.
    kind : {"data_steward_widget", "data_agreement_widget"}
        Widget configuration section to inspect.

    Returns
    -------
    list[str]
        Safe editable fields. Technical audit fields are always excluded.

    """
    configured = {**WIDGET_CONFIG_DEFAULTS[kind], **dict(config_value(config, kind, {}) or {})}.get("visible_columns", [])
    hidden = set(STANDARD_RUNTIME_AUDIT_COLUMNS) | {"custom_fields_json"}
    if kind == "data_steward_widget":
        hidden.update({"steward_id", "is_active"})
        hidden.update(set(configured) - set(DATA_STEWARD_VISIBLE_FIELDS))
    if kind == "data_agreement_widget":
        hidden.update(DATA_AGREEMENT_GENERATED_FIELDS)
        hidden.update(set(configured) - set(DATA_AGREEMENT_VISIBLE_FIELDS))
    return [field for field in configured if field not in hidden]

def collect_custom_fields(config: list[dict[str, Any]] | dict[str, Any], widgets_by_key: dict[str, Any]) -> dict[str, Any]:
    """Collect and validate configured custom-field widget values.

    Parameters
    ----------
    config : list[dict[str, Any]] or dict[str, Any]
        Custom-field definitions or widget config.
    widgets_by_key : dict[str, ipywidgets.Widget]
        Rendered custom widgets keyed by configured field key.

    Returns
    -------
    dict[str, Any]
        JSON-ready custom values.

    Raises
    ------
    ValueError
        If a required configured field is blank.

    """
    definitions = config.get("custom_fields", []) if isinstance(config, dict) else config
    values: dict[str, Any] = {}
    for definition in definitions:
        key = str(definition["key"])
        value = widgets_by_key[key].value
        if isinstance(value, tuple):
            value = list(value)
        if isinstance(value, (date, datetime)):
            value = to_iso_date(value)
        if definition.get("required") and value in (None, "", []):
            raise ValueError(f"{definition.get('label', key)} is required.")
        values[key] = value
    return values

def _coerce_row_dicts(rows: Any) -> list[dict[str, Any]]:
    if rows is None:
        return []
    if hasattr(rows, "collect"):
        rows = rows.collect()
    return [row.asDict(recursive=True) if hasattr(row, "asDict") else dict(row) for row in rows]

def _latest_by_key(rows: Any, key: str) -> list[dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for row in _coerce_row_dicts(rows):
        value = str(row.get(key) or "").strip()
        if value and (value not in latest or config_shared.metadata_timestamp_sort_key(row.get("_committed_at")) >= config_shared.metadata_timestamp_sort_key(latest[value].get("_committed_at"))):
            latest[value] = row
    return sorted(latest.values(), key=lambda row: str(row.get(key) or "").lower())

def to_bool(value: Any) -> bool:
    """Normalize common notebook and metadata boolean representations.

    Blank values are treated as false. Any non-blank value outside the
    supported true/false spellings raises a clear validation error instead of
    relying on Python string truthiness.
    """
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    normalized = str(value).strip().lower()
    if normalized in {"true", "1", "yes", "y"}:
        return True
    if normalized in {"", "false", "0", "no", "n"}:
        return False
    raise ValueError(f"Unsupported boolean value: {value!r}. Use true/false, 1/0, yes/no, or y/n.")

def _audit_date(config: Any = None) -> date:
    """Return today in the configured FabricOps audit timezone."""
    return datetime.fromisoformat(config_shared.get_current_audit_timestamp(config=config)).date()

def active_steward(row: dict[str, Any], config: Any = None) -> bool:
    """Return whether an individual steward record is active."""
    is_active = row.get("is_active")
    return is_active in (None, "") or to_bool(is_active)


def list_data_stewards(config: Any, active_workspace_id: str, *, spark_session: Any = None, active_only: bool = True, missing_ok: bool = False, metadata_schema: str | None = None) -> list[dict[str, Any]]:
    """List current steward rows from the metadata lakehouse."""
    metadata_tables = config_value(config, "metadata_tables", {}) or {}
    try:
        rows = read_lakehouse_table(str(metadata_tables.get("data_steward", DATA_STEWARD_TABLE)), store="Metadata", schema=metadata_schema, context={"config": config, "scope_workspace_id": active_workspace_id, "_spark_session": spark_session})
    except Exception as exc:
        if missing_ok and _is_table_not_found_error(exc):
            return []
        raise
    latest = _latest_by_key(rows, "steward_id")
    return [row for row in latest if active_steward(row, config)] if active_only else latest

def write_widget_metadata_row(*, spark: Any, config: Any, active_workspace_id: str, table: str, row: dict[str, Any], expected_row=None) -> None:
    """Update a stewardship group or insert one unique Agreement version."""
    metadata_tables = config_value(config, "metadata_tables", {}) or {}
    canonical_table = {
        str(metadata_tables.get("data_steward", DATA_STEWARD_TABLE)): DATA_STEWARD_TABLE,
        str(metadata_tables.get("data_agreement", DATA_AGREEMENT_TABLE)): DATA_AGREEMENT_TABLE,
    }.get(table, table)
    canonical_schema = metadata_table_schema_registry().get(canonical_table)
    typed_row = coerce_metadata_row_types(canonical_table, row)
    if canonical_table == DATA_STEWARD_TABLE:
        from fabricops_kit.data_contract.shared import save_steward_team
        save_steward_team(typed_row, expected=expected_row,
            context={"config": config, "scope_workspace_id": active_workspace_id}, spark_session=spark)
        return
    frame = spark.createDataFrame([typed_row], schema=canonical_schema)
    write_lakehouse_table(frame, table, store="Metadata", schema=metadata_table_physical_schema(config, canonical_table),
        context={"config": config, "scope_workspace_id": active_workspace_id}, mode="append")

def parse_iso_date(value: Any, field_name: str, *, required: bool = False) -> date | None:
    """Return a date object or raise a clear intake validation error."""
    text = str(value or "").strip()
    if not text:
        if required:
            raise ValueError(f"{field_name} is required.")
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid ISO date (YYYY-MM-DD).") from exc

def _parse_agreement_version(version: Any) -> tuple[int, int, int]:
    """Parse a semantic contract version into a comparable tuple."""
    try:
        parts = str(version or "").strip().split(".")
        return tuple(int(parts[index]) if index < len(parts) else 0 for index in range(3))  # type: ignore[return-value]
    except (TypeError, ValueError):
        return (0, 0, 0)


def latest_agreement_versions(rows: Any) -> list[dict[str, Any]]:
    """Return the latest semantic version for each stable agreement ID."""

    def _agreement_sort_key(row: dict[str, Any]) -> tuple[Any, ...]:
        return (
            _parse_agreement_version(row.get("agreement_version")),
            config_shared.metadata_timestamp_sort_key(row.get("_committed_at")),
            str(row.get("agreement_name") or ""),
            str(row.get("agreement_id") or ""),
        )

    latest: dict[str, dict[str, Any]] = {}
    for row in _coerce_row_dicts(rows):
        key = str(row.get("agreement_id") or "").strip()
        if key and (key not in latest or _agreement_sort_key(row) > _agreement_sort_key(latest[key])):
            latest[key] = row
    return sorted(latest.values(), key=lambda row: (str(row.get("agreement_name") or "").lower(), str(row.get("agreement_id") or "")))

def list_all_data_agreement_rows(config: Any, active_workspace_id: str, *, spark_session: Any = None, missing_ok: bool = False, metadata_schema: str | None = None) -> list[dict[str, Any]]:
    """List all append-only agreement rows from the metadata lakehouse."""
    metadata_tables = config_value(config, "metadata_tables", {}) or {}
    try:
        rows = read_lakehouse_table(str(metadata_tables.get("data_agreement", DATA_AGREEMENT_TABLE)), store="Metadata", schema=metadata_table_physical_schema(config, DATA_AGREEMENT_TABLE), context={"config": config, "scope_workspace_id": active_workspace_id, "_spark_session": spark_session})
    except Exception as exc:
        if missing_ok and _is_table_not_found_error(exc):
            return []
        raise
    return _coerce_row_dicts(rows)

def list_data_agreements(config: Any, active_workspace_id: str, *, spark_session: Any = None, active_only: bool = False, missing_ok: bool = False, metadata_schema: str | None = None) -> list[dict[str, Any]]:
    """List latest versioned agreements from the configured metadata lakehouse."""
    rows = list_all_data_agreement_rows(config, active_workspace_id, spark_session=spark_session, missing_ok=missing_ok, metadata_schema=metadata_schema)
    agreements = latest_agreement_versions(rows)
    if not active_only:
        return agreements
    today = _audit_date(config)
    return [row for row in agreements if (not row.get("start_date") or date.fromisoformat(str(row["start_date"])[:10]) <= today) and (not row.get("expiry_date") or date.fromisoformat(str(row["expiry_date"])[:10]) >= today)]

def to_iso_date(value: Any) -> str:
    """Return a date-like widget value as an ISO string."""
    if value is None:
        return ""
    return value.date().isoformat() if isinstance(value, datetime) else value.isoformat() if isinstance(value, date) else str(value)

def _coerce_rows(rows_or_df: Any) -> list[dict[str, Any]]:
    if rows_or_df is None:
        return []
    if hasattr(rows_or_df, "collect"):
        rows_or_df = rows_or_df.collect()
    return [row.asDict(recursive=True) if hasattr(row, "asDict") else dict(row) for row in rows_or_df]


def _is_table_not_found_error(exc: Exception) -> bool:
    """Return whether a Spark/read exception clearly means the table is absent."""
    error_class_getter = getattr(exc, "getErrorClass", None)
    try:
        error_class = str(error_class_getter() or "") if callable(error_class_getter) else ""
    except Exception:
        error_class = ""
    if error_class.upper() in {"PATH_NOT_FOUND", "TABLE_OR_VIEW_NOT_FOUND", "DELTA_TABLE_NOT_FOUND"}:
        return True
    message = str(exc).lower()
    not_found_markers = (
        "path does not exist",
        "path_not_found",
        "table_or_view_not_found",
        "table not found",
        "no such file or directory",
        "doesn't exist",
        "does not exist",
    )
    non_not_found_markers = ("permission", "access denied", "unauthorized", "forbidden", "authentication", "credential", "malformed", "invalid configuration")
    return any(marker in message for marker in not_found_markers) and not any(marker in message for marker in non_not_found_markers)


def enrichment_control_options(config: Any) -> tuple[list[str], list[dict[str, Any]], list[dict[str, Any]]]:
    """Return configured column metadata enrichment controls."""
    governance = getattr(config, "governance_config", None)
    sensitivity = list(getattr(governance, "classification_levels", None) or CLASSIFICATION_LEVELS)
    context_widget = getattr(governance, "enrichment_context_widget", None) or {}
    classification_widget = getattr(governance, "enrichment_classification_widget", None) or {}
    context_fields = list(context_widget.get("custom_fields", []) or [])
    classification_fields = list(classification_widget.get("custom_fields", []) or [])
    return sensitivity, context_fields, classification_fields


# Governance readiness and policy helpers migrated from the retired mixed governance module.


# DQ authoring record helpers migrated to widget ownership.


CATALOGUE_TABLE = "METADATA_DATA_CATALOGUE"
PROFILE_TABLE = "METADATA_DATA_PROFILED"
PROFILE_FREQUENCY_TABLE = "METADATA_DATA_PROFILED_FREQUENCY"


# ---------------------------------------------------------------------------
# Guardrail authoring shared implementation
# ---------------------------------------------------------------------------

from fabricops_kit.config.shared import is_table_not_found_error

from fabricops_kit.data_contract.shared import (
    canonical_guardrail_rule_record,
    normalize_guardrail_action,
    validate_sensitive_data_parameters,
)

def _guardrail_stable_json(value: Any) -> str:
    """Serialize authoring parameters deterministically."""
    return json.dumps(value, default=str, sort_keys=True, separators=(",", ":"))

def latest_rule(
    existing_rules: Iterable[Mapping[str, Any]],
    guardrail_type: str,
    *,
    rule_id: str | None = None,
) -> dict[str, Any]:
    """Return the newest matching normalized Guardrail row."""
    matches = []
    for raw in existing_rules or ():
        row = dict(raw)
        if str(row.get("guardrail_type") or "") != guardrail_type:
            continue
        if rule_id is not None and str(row.get("rule_id") or "") != rule_id:
            continue
        matches.append(row)
    matches.sort(
        key=lambda row: (
            int(row.get("guardrail_version") or 0),
            config_shared.metadata_timestamp_sort_key(row.get("_committed_at")),
        ),
        reverse=True,
    )
    return matches[0] if matches else {}

def rule_parameters(rule: Mapping[str, Any]) -> dict[str, Any]:
    """Parse one normalized Guardrail parameter payload."""
    raw = rule.get("rule_parameters_json") or "{}"
    try:
        return json.loads(raw) if isinstance(raw, str) else dict(raw or {})
    except (TypeError, json.JSONDecodeError):
        return {}

def _column_id_for_name(state: Mapping[str, Any], column_name: str) -> str:
    """Resolve one visible column name to its canonical Catalogue column ID."""
    name = str(column_name or "").strip()
    column_ids = dict(state.get("column_ids") or {})
    column_id = str(column_ids.get(name) or "").strip()
    if not name or not column_id:
        raise ValueError(
            f"Column {name!r} does not resolve to a canonical column_id for the selected table."
        )
    return column_id

def _build_guardrail_rule_id(
    *,
    contract_id: str,
    contract_version: int,
    column_id: str,
    guardrail_type: str,
    rule_id: str,
    identity_parameters: Mapping[str, Any] | None = None,
) -> str:
    """Build a stable identity for one logical normalized Guardrail rule."""
    payload = {
        "contract_id": str(contract_id),
        "contract_version": int(contract_version),
        "column_id": str(column_id or ""),
        "guardrail_type": str(guardrail_type),
        "rule_id": str(rule_id),
        "identity_parameters": dict(identity_parameters or {}),
    }
    return f"guardrail_{hashlib.sha256(_guardrail_stable_json(payload).encode('utf-8')).hexdigest()}"

def _next_guardrail_version(
    existing_rules: Iterable[Mapping[str, Any]], guardrail_rule_id: str
) -> int:
    """Return the next append-only Guardrail version for one logical rule."""
    versions = [
        int(row.get("guardrail_version") or 0)
        for row in existing_rules or ()
        if str(row.get("guardrail_rule_id") or "") == guardrail_rule_id
    ]
    return max(versions, default=0) + 1

def build_rule_record(
    state: Mapping[str, Any],
    *,
    guardrail_type: str,
    rule_id: str,
    rule_type: str,
    parameters: Mapping[str, Any] | None = None,
    action: str = "Warn",
    column_name: str = "",
    identity_parameters: Mapping[str, Any] | None = None,
    guardrail_version: int | None = None,
    is_active: bool = True,
) -> dict[str, Any]:
    """Build one Stage 4A Guardrail row without obsolete identity or review fields."""
    table_id = str(state.get("table_id") or "").strip()
    contract_id = str(state.get("contract_id") or "").strip()
    contract_version = int(state.get("contract_version") or 0)
    workspace_id = str(state.get("workspace_id") or "").strip()
    if not table_id:
        raise ValueError("A selected profiled table with a canonical table_id is required.")
    if not workspace_id:
        raise ValueError("The selected profiled table must have an workspace_id.")
    if not contract_id or contract_version < 1:
        raise ValueError("A selected Data Contract version is required for Guardrail authoring.")
    column_id = _column_id_for_name(state, column_name) if column_name else ""
    guardrail_rule_id = _build_guardrail_rule_id(
        contract_id=contract_id,
        contract_version=contract_version,
        column_id=column_id,
        guardrail_type=guardrail_type,
        rule_id=rule_id,
        identity_parameters=identity_parameters,
    )
    version = guardrail_version or _next_guardrail_version(
        state.get("existing_rules") or (), guardrail_rule_id
    )
    return {
        "guardrail_rule_id": guardrail_rule_id,
        "guardrail_version": int(version),
        "contract_id": contract_id,
        "contract_version": contract_version,
        "column_id": column_id,
        "workspace_id": workspace_id,
        "guardrail_type": str(guardrail_type),
        "rule_id": str(rule_id),
        "rule_type": str(rule_type),
        "rule_parameters_json": _guardrail_stable_json(dict(parameters or {})),
        "action": normalize_guardrail_action(action),
        "is_active": bool(is_active),
    }

def dq_records_from_selection(
    state: Mapping[str, Any],
    *,
    rule_id: str,
    selected_columns: Iterable[str],
    parameters: Mapping[str, Any] | None = None,
    action: str = "Warn",
    column_selection: str = "independent",
) -> list[dict[str, Any]]:
    """Build canonical DQ authoring rows for the selected rule semantics."""
    columns = [str(column) for column in selected_columns]
    available = set(state.get("columns") or ())
    if any(column not in available for column in columns):
        raise ValueError("Selected DQ columns must come from the selected profiled table.")
    values = dict(parameters or {})
    if column_selection == "independent":
        return [
            build_rule_record(
                state,
                guardrail_type="data_quality",
                rule_id=rule_id,
                rule_type=rule_id,
                column_name=column,
                parameters={"columns": [column], **values},
                action=action,
            )
            for column in columns
        ]

    column_ids = [_column_id_for_name(state, column) for column in columns]
    identity_parameters: dict[str, Any] = {"column_ids": column_ids, **values}
    condition_column = str(values.get("condition_column") or "").strip()
    if condition_column:
        identity_parameters["condition_column_id"] = _column_id_for_name(
            state, condition_column
        )
    return [
        build_rule_record(
            state,
            guardrail_type="data_quality",
            rule_id=rule_id,
            rule_type=rule_id,
            parameters={"columns": columns, **values},
            action=action,
            identity_parameters=identity_parameters,
        )
    ]

def sensitive_data_record_from_selection(
    state: Mapping[str, Any],
    *,
    column_name: str,
    treatment: str,
    action: str = "Block",
    guardrail_version: int | None = None,
    is_active: bool = True,
    parameters: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build one canonical column-scoped Sensitive Data Guardrail row."""
    normalized_parameters = validate_sensitive_data_parameters({
        "scope": "column", "treatment": treatment, **dict(parameters or {}),
    })
    normalized_treatment = normalized_parameters["treatment"]
    column_id = _column_id_for_name(state, column_name)
    return build_rule_record(
        state,
        guardrail_type="sensitive_data",
        rule_id=f"sensitive_data_{column_id}",
        rule_type=normalized_treatment,
        parameters=normalized_parameters,
        action=action,
        column_name=column_name,
        guardrail_version=guardrail_version,
        is_active=is_active,
    )


def governance_settings_panel(widgets, *, publication, children):
    """Keep settings behind a keyboard-accessible status control with publication provenance."""
    from html import escape

    toggle = widgets.ToggleButton(description="Settings", layout=widgets.Layout(width="auto", max_width="100%"))
    toggle.add_class("fabricops-settings-toggle")
    provenance = widgets.HTML(layout=widgets.Layout(width="100%"))
    body = widgets.VBox(list(children), layout=widgets.Layout(display="none", width="100%", min_width="0"))
    body.add_class("fabricops-settings-body")

    def update(details):
        source = details.get("source", "default")
        settings_status = {"default": "Using defaults", "notebook": "Using notebook settings"}.get(source, "Using custom settings")
        toggle.tooltip = f"Open or close Settings · {settings_status}"
        author, timestamp = details.get("published_by"), details.get("published_at")
        text = ""
        if author or timestamp:
            verb = "Reset by" if source == "default" else "Published by"
            text = f"{verb} {author or 'unknown'}" + (f" · {timestamp}" if timestamp else "")
        provenance.value = f'<div style="text-align:right;overflow-wrap:anywhere;color:#52627A;font-size:12px">{escape(text)}</div>'
        provenance.layout.display = "" if text else "none"

    def disclose(change):
        body.layout.display = "" if change["new"] else "none"

    toggle.observe(disclose, names="value")
    update(publication)
    header = widgets.VBox([toggle, provenance], layout=widgets.Layout(width="100%", align_items="flex-end"))
    panel = widgets.VBox([header, body], layout=widgets.Layout(width="100%", min_width="0"))
    return panel, update


def governance_settings_editor(widgets, *, key, context, spark, defaults, current, publication, validate, information=None):
    """Offer a version-aware settings editor without changing the open authoring form."""
    from html import escape
    from fabricops_kit.config.shared import publish_governance_settings

    entries, markers = {}, {}
    saved_values, field_publication = dict(current), dict(publication)
    for name, value in current.items():
        label = name.replace("_", " ").capitalize()
        if isinstance(value, list) and (name.endswith("_options") or name == "visible_columns"):
            control = widgets.Textarea(value="\n".join(value), description=label, rows=4)
            entries[name] = (control, lambda text: [line.strip() for line in text.splitlines() if line.strip()])
        elif isinstance(value, bool):
            entries[name] = (widgets.Checkbox(value=value, description=label, indent=False), bool)
        elif isinstance(value, str):
            if name.endswith("_prompt"):
                entries[name] = (widgets.Textarea(value=value, description=label, rows=6), str)
            else:
                entries[name] = (widgets.Text(value=value, description=label), str)
        elif value is None or isinstance(value, (int, float)):
            entries[name] = (widgets.Text(value=json.dumps(value), description=label), json.loads)
        else:
            control = widgets.Textarea(value=json.dumps(value, indent=2), description=label, rows=5)
            entries[name] = (control, json.loads)
        control = entries[name][0]
        control.layout = widgets.Layout(width="100%", min_width="0")
        control.style = {"description_width": "initial"}
        base_label = control.description

        def mark_change(_change=None, *, name=name, control=control, base_label=base_label):
            try:
                value = entries[name][1](control.value)
                changed = value != defaults.get(name)
                unsaved = value != saved_values.get(name)
            except (TypeError, ValueError):
                changed, unsaved = True, True
            annotation = ""
            if changed:
                author, timestamp = field_publication.get("published_by"), field_publication.get("published_at")
                annotation = " * · Unsaved change" if unsaved else (
                    f" * · Saved by {author} · {timestamp}" if author else " * · Notebook setting")
            control.description = base_label + annotation

        control.observe(mark_change, names="value")
        markers[name] = mark_change
        mark_change()
    publish = widgets.Button(description="Publish settings", button_style="primary")
    reset = widgets.Button(description="Reset to defaults")
    confirm_reset = widgets.Checkbox(description="Confirm restoring FabricOps defaults", indent=False,
                                     layout=widgets.Layout(width="100%", height="auto"))
    status = widgets.HTML()
    revision = publication.get("revision", 0)

    def save(use_defaults):
        nonlocal revision, saved_values, field_publication
        try:
            if use_defaults and not confirm_reset.value:
                raise ValueError("Confirm the reset before publishing defaults.")
            settings = None if use_defaults else validate({name: parse(control.value) for name, (control, parse) in entries.items()})
            saved = publish_governance_settings(key, settings, expected_revision=revision, context=context, spark=spark)
            revision = saved["revision"]
            source = "default" if use_defaults else "published"
            effective = defaults if use_defaults else settings
            saved_values, field_publication = dict(effective), dict(saved)
            update_publication({**saved, "source": source})
            if use_defaults:
                for name, (control, _) in entries.items():
                    value = effective[name]
                    control.value = (value if isinstance(value, (str, bool)) else "\n".join(value)
                        if isinstance(value, list) and (name.endswith("_options") or name == "visible_columns")
                        else json.dumps(value, indent=2))
            for mark in markers.values():
                mark()
            status.value = "<p role='status'>Settings saved. Reopen this widget to use them in the authoring form.</p>"
            publish.disabled = reset.disabled = True
        except Exception as exc:
            status.value = f"<p role='alert'>{escape(str(exc))}</p>"

    publish.on_click(lambda _: save(False))
    reset.on_click(lambda _: save(True))
    fields = form_grid(widgets, [control for control, _ in entries.values()])
    fields.layout.grid_template_columns = "repeat(2,minmax(0,1fr))"
    fields.add_class("fabricops-settings-fields")
    editor, update_publication = governance_settings_panel(widgets, publication=publication,
        children=[*([information] if information is not None else []),
                  fields, confirm_reset, action_row(widgets, [publish, reset]), status])
    return editor


def agreement_widget_settings(widgets, *, config, context, spark, kind):
    """Resolve and expose the owning steward or agreement widget settings."""
    from copy import copy
    from dataclasses import replace
    from fabricops_kit.config.shared import DataAgreementConfig, DEFAULT_STEWARD_ROLE_OPTIONS, read_governance_settings

    defaults = dict(WIDGET_CONFIG_DEFAULTS[kind])
    if kind == "data_steward_widget":
        defaults["steward_role_options"] = list(DEFAULT_STEWARD_ROLE_OPTIONS)
    legacy = {**defaults, **{key: value for key, value in dict(config_value(config, kind, {}) or {}).items()
                             if key in defaults}}
    if kind == "data_steward_widget":
        legacy["steward_role_options"] = list(config_value(config, "steward_role_options", defaults["steward_role_options"]))

    def validate(values):
        if set(values) != set(defaults):
            raise ValueError("Published settings do not match this widget.")
        normalized = {}
        for name, value in values.items():
            if name == "custom_fields":
                if not isinstance(value, list) or any(not isinstance(field, dict) for field in value):
                    raise ValueError("Custom fields must be a list of field definitions.")
            elif not isinstance(value, list) or not value or any(not isinstance(item, str) or not item.strip() for item in value):
                raise ValueError(f"{name.replace('_', ' ').capitalize()} requires at least one non-empty value.")
            normalized[name] = value
        options = normalized.get("steward_role_options", DEFAULT_STEWARD_ROLE_OPTIONS)
        widget_values = {key: value for key, value in normalized.items() if key != "steward_role_options"}
        normalized.update(getattr(DataAgreementConfig(**{kind: widget_values, "steward_role_options": options}), kind))
        if len({field["key"] for field in normalized["custom_fields"]}) != len(normalized["custom_fields"]):
            raise ValueError("Custom field keys must be unique.")
        return normalized

    row = read_governance_settings(kind, context=context, spark=spark)
    if row:
        current = validate(row["settings"]) if row["settings"] is not None else defaults
        publication = {**row, "source": "published" if row["settings"] is not None else "default"}
        widget_values = {key: value for key, value in current.items() if key != "steward_role_options"}
        existing = config.get("data_agreement_config") if isinstance(config, dict) else getattr(config, "data_agreement_config", None)
        if isinstance(existing, dict):
            existing = DataAgreementConfig(**existing)
        settings = replace(existing or DataAgreementConfig(), **{kind: widget_values, **(
            {"steward_role_options": current["steward_role_options"]} if kind == "data_steward_widget" else {}
        )})
        if isinstance(config, dict):
            config = {**config, "data_agreement_config": settings}
        else:
            config = copy(config)
            object.__setattr__(config, "data_agreement_config", settings)
    else:
        current = legacy
        publication = {"source": "default" if legacy == defaults else "notebook"}
    editor = governance_settings_editor(widgets, key=kind, context=context, spark=spark, defaults=defaults,
                                        current=current, publication=publication, validate=validate)
    return config, editor


def stewardship_editor(widgets, *, context, spark, mode="contract", stewards=None, asset=None):
    """Select a source steward or review a transfer, without a domain setup step."""
    from fabricops_kit.data_contract import shared as contracts
    import json
    from html import escape

    status = status_message(widgets)
    controls = {}
    state = {"registry": {}, "publication": None, "ownership": {}}
    body = widgets.VBox(layout=widgets.Layout(width="100%"))

    def button(key, label, callback):
        control = widgets.Button(description=label, button_style="primary" if key in {"propose", "assign", "approve"} else "")
        def run(_):
            control.disabled = True
            try:
                callback()
            except Exception as exc:
                status.value = '<p role="alert">' + escape(str(exc)) + '</p>'
            finally:
                control.disabled = False
                if state.get("_sync_actions"):
                    state["_sync_actions"]()
        control.on_click(run)
        controls[key] = control
        return control

    try:
        config, workspace, runtime = config_shared.resolve_fabric_context(context=context)
        people = stewards if stewards is not None else list_data_stewards(config, workspace, spark_session=spark, missing_ok=True)
        names = {row["steward_id"]: row["steward_name"] for row in people}
        steward = widgets.Dropdown(description="Stewardship team", options=[("Select steward", ""), *[(name, key) for key, name in names.items()]])
        controls["steward"] = steward

        def refresh():
            if state["registry"]:
                current_people = list_data_stewards(config, workspace, spark_session=spark, missing_ok=True)
                names.clear()
                names.update({row["steward_id"]: row["steward_name"] for row in current_people})
                options = [("Select steward", ""), *[(name, key) for key, name in names.items()]]
                for selector in (steward, controls.get("approval_steward")):
                    if selector is not None:
                        selected = selector.value
                        selector.options = options
                        selector.value = selected if selected in names else ""
            registry, publication = contracts.stewardship_registry(context=context, spark_session=spark)
            state.update(registry=registry, publication=publication)

        def change(action, values):
            if not state["publication"]:
                contracts.publish_stewardship_change("bootstrap", {}, expected_revision=0, context=context, spark_session=spark)
                refresh()
            result = contracts.publish_stewardship_change(action, values,
                expected_revision=state["publication"]["revision"], context=context, spark_session=spark)
            refresh()
            status.value = '<p role="status">Saved.</p>'
            return result

        refresh()
        datasets = ([dict(asset)] if asset else contracts.current_catalogue_observations(read_lakehouse_table(
            "METADATA_DATA_CATALOGUE", store="Metadata", schema=metadata_table_physical_schema(config, "METADATA_DATA_CATALOGUE"),
            context={**runtime, "_spark_session": spark, "_fabricops_suppress_io_log": True})))
        assets = {contracts.stewardship_asset_key(row): row for row in datasets}
        def dataset_name(row):
            return str(row.get("table_name") or row.get("table_id") or "Dataset")
        dataset = widgets.Dropdown(description="Dataset", options=[("Select dataset", ""), *[
            (dataset_name(row) + (" · " + str(row.get("asset_workspace_name") or row["asset_workspace_id"]) if not asset else ""), key)
            for key, row in assets.items()]])
        controls["dataset"] = dataset
        ownership = widgets.HTML()
        rationale = widgets.Textarea(description="Reason", placeholder="Explain the transfer or conflict resolution", layout=widgets.Layout(width="100%", height="72px"))
        responsibilities = widgets.Textarea(description="Responsibilities", placeholder="Record continuing responsibilities or restrictions", layout=widgets.Layout(width="100%", height="72px"))
        controls.update(rationale=rationale, responsibilities=responsibilities)
        def selected_asset():
            row = assets[dataset.value]
            return {key: row[key] for key in ("asset_workspace_id", "table_id", "asset_type")}
        def inspect(_=None):
            if not dataset.value:
                ownership.value = ""
                return
            result = contracts.dataset_stewardship(selected_asset(), context=context, spark_session=spark)
            state["ownership"] = result
            owner = names.get(result.get("steward_id"), result.get("steward_id") or "Unassigned")
            ownership.value = '<p><b>Stewardship team: ' + escape(owner) + '</b>' + (
                ' · Inherited from source tables' if result.get("source") == "inherited" else '') + '</p>'
            if result["status"] in {"conflict", "review_required"}:
                ownership.value += '<p>Resolve the contributing stewards in Data Agreement.</p>'
            if mode == "contract":
                steward.disabled = result["status"] == "resolved" or result.get("reason") != "no_owner"
                steward.value = result.get("steward_id") if result.get("steward_id") in names else ""
        dataset.observe(inspect, names="value")
        if mode == "contract":
            assigning = {"active": False}
            def select(change_event):
                if assigning["active"] or not change_event["new"] or state["ownership"].get("status") == "resolved":
                    return
                assigning["active"] = True
                try:
                    change("assign", {"asset": selected_asset(), "steward_id": change_event["new"], "rationale": "Initial source steward selected in Data Contract."})
                    inspect()
                except Exception as exc:
                    status.value = '<p role="alert">' + escape(str(exc)) + '</p>'
                finally:
                    assigning["active"] = False
            steward.observe(select, names="value")
            if assets:
                dataset.value = next(iter(assets))
            body.children = (ownership, steward)
        else:
            agreements = widgets.Dropdown(description="Agreement")
            details = widgets.HTML()
            approval_steward = widgets.Dropdown(description="Approving team", options=steward.options)
            controls["approval_steward"] = approval_steward
            confirmed = widgets.Checkbox(description="I agree to this ownership decision", value=False)
            def show(change_event):
                confirmed.value = False
                item = state["registry"].get("agreements", {}).get(change_event["new"])
                if not item:
                    details.value = ""
                    controls["approve"].disabled = True
                    return
                controls["approve"].description = "Finish ownership transfer" if item.get("link_pending") else "Approve agreement"
                controls["approve"].disabled = not confirmed.value
                parties = ', '.join(names.get(key, key) for key in item["required_stewards"])
                approved = ', '.join(names.get(key, key) for key in item["approvals"]) or "None yet"
                table_rows = {contracts.stewardship_asset_key(item["asset"]): item["asset"]}
                for row in item.get("contributions", []):
                    source = {key: row.get("source_" + key) for key in ("asset_workspace_id", "table_id", "asset_type")}
                    if all(source.values()):
                        table_rows[contracts.stewardship_asset_key(source)] = source
                tables = ', '.join(dataset_name(assets.get(key, row)) for key, row in table_rows.items())
                details.value = '<p><b>Accountable team: ' + escape(names.get(item["steward_id"], item["steward_id"])) + '</b></p><p>Stewards: ' + escape(parties) + '<br>Datasets: ' + escape(tables) + '<br>Approved: ' + escape(approved) + '</p><p>' + escape(item["rationale"]) + '</p><p>' + escape(item["responsibilities"]) + '</p>'
                options = [(names.get(key, key), key) for key in item["required_stewards"]]
                approval_steward.options = [("Select steward", ""), *options]
            agreements.observe(show, names="value")
            confirmed.observe(lambda change: setattr(controls["approve"], "disabled", not change["new"] or not agreements.value), names="value")
            def refresh_agreements():
                refresh()
                agreements.options = [("Select agreement", ""), *[(dataset_name(assets.get(contracts.stewardship_asset_key(item["asset"]), item["asset"])) + ' → ' + names.get(item["steward_id"], item["steward_id"]), key)
                    for key, item in state["registry"].get("agreements", {}).items() if item["status"] == "proposed" or item.get("link_pending")]]
                show({"new": agreements.value})
            def propose():
                result = change("propose_agreement", {"asset": selected_asset(), "steward_id": steward.value,
                    "rationale": rationale.value, "responsibilities": responsibilities.value})
                refresh_agreements()
                agreements.value = result["agreement_id"]
                dataset.value = ""
                steward.value = ""
                rationale.value = ""
                responsibilities.value = ""
            def approve():
                change("approve_agreement", {"agreement_id": agreements.value, "steward_id": approval_steward.value, "confirmed": confirmed.value})
                refresh_agreements()
            review = form_section(widgets, title="Review agreement", children=[agreements, details, approval_steward, confirmed,
                action_row(widgets, [button("approve", "Approve agreement", approve), button("refresh", "Refresh", refresh_agreements)])])
            create = form_section(widgets, title="Transfer or resolve ownership", children=[form_grid(widgets, [dataset, steward]), ownership,
                form_grid(widgets, [rationale, responsibilities]), action_row(widgets, [button("propose", "Create agreement", propose)])])
            def sync_actions(*_):
                controls["propose"].disabled = not (dataset.value and steward.value and rationale.value.strip() and responsibilities.value.strip())
                controls["approve"].disabled = not (agreements.value and approval_steward.value and confirmed.value)
            state["_sync_actions"] = sync_actions
            for field in (dataset, steward, rationale, responsibilities, agreements, approval_steward, confirmed):
                field.observe(sync_actions, names="value")
            refresh_agreements()
            sync_actions()
            body.children = (create, review)
        return {"container": widgets.VBox([body, status]), "state": state, "controls": controls, "steward": steward, "status": status}
    except Exception as exc:
        status.value = '<p role="alert">Unable to load stewardship: ' + escape(str(exc)) + '</p>'
        # Retain partially created models in the editor tree so its normal
        # disposal closes them on navigation, including failed metadata loads.
        created = locals()
        retained = list(controls.values())
        retained.extend(created[name] for name in ("ownership", "rationale", "responsibilities", "agreements", "details", "confirmed") if name in created)
        body.children = tuple({id(control): control for control in retained}.values())
        for control in retained:
            if hasattr(control, "disabled"):
                control.disabled = True
        return {"container": widgets.VBox([body, status]), "state": state, "controls": controls, "status": status}


def sensitivity_review_editor(widgets, assessment, *, context, spark, stage):
    """Compose the shared provider-independent review and stage without persistence."""
    from fabricops_kit.data_contract import shared as contracts
    rows, editors, dataset_fields = [], {}, []
    grid_columns = "minmax(100px,1fr) minmax(140px,1fr) minmax(240px,3fr) minmax(220px,2fr)"
    status = status_message(widgets)
    policy, _ = config_shared.resolve_sensitivity_policy(context["config"], context=context, spark=spark)
    labels = [("Select classification", "")] + [(label, label) for label in policy.classification_levels]
    assessment_completed = assessment.get("ai_status") == "completed"
    try:
        contracts.require_dataset_steward(assessment["asset"], context=context, spark_session=spark)
        allowed = assessment_completed
    except (ValueError, PermissionError):
        allowed = False
    findings = [*([("dataset", assessment.get("ai_dataset_classification"), assessment.get("dataset_rationale"), assessment.get("approved_classification"))] if not assessment["scope"].get("column_only") else []),
        *[("column:" + item["column_name"], item.get("ai_suggested_classification"), item.get("rationale"), item.get("approved_classification")) for item in assessment["columns"]]]
    for name, suggestion, reason, approved in findings:
        reason_html = _html_escape(reason or "AI assessment incomplete")
        if assessment_completed and suggestion is None:
            description_field = "Table description" if name == "dataset" else "column description"
            reason_html = (
                "<strong>Needs follow-up</strong><br>" + reason_html
                + f"<br>Add the missing context to the {description_field}, then reassess."
            )
        choice = widgets.Dropdown(description="Classification" if name == "dataset" else name.removeprefix("column:") + " classification", tooltip=name, options=labels, value=suggestion if suggestion in policy.classification_levels else "", disabled=not allowed,
            layout=widgets.Layout(width="100%"))
        rationale = widgets.Textarea(description="Override rationale" if name == "dataset" else name.removeprefix("column:") + " override rationale", tooltip=name, placeholder="Required when changing the AI suggestion", disabled=not allowed,
            layout=widgets.Layout(width="100%", height="65px"))
        def show_override(change=None, *, choice=choice, rationale=rationale, suggestion=suggestion):
            rationale.layout.display = "" if choice.value != (suggestion or "") else "none"
        choice.observe(show_override, names="value")
        show_override()
        choice.tooltip = "Assessed: " + (suggestion or "Unresolved") + ("; current Contract: " + approved if approved else "")
        editors[name] = {"classification": choice, "rationale": rationale}
        if name == "dataset":
            dataset_fields = [form_section(widgets, title="Dataset assessment", children=[
                widgets.HTML('<p>' + reason_html + '</p>'),
                form_grid(widgets, [choice, rationale])])]
            continue
        cells = [widgets.HTML('<b>' + _html_escape(name.removeprefix('column:')) + '</b>'),
            choice, widgets.HTML(reason_html), rationale]
        row = widgets.GridBox(cells, layout=widgets.Layout(width="100%", min_width="720px", grid_template_columns=grid_columns, grid_gap="8px"))
        row.add_class("fabricops-assessment-review-row")
        rows.append(row)
    apply = widgets.Button(description="Apply to draft", button_style="primary", disabled=not allowed)
    def stage_review(_):
        apply.disabled = True
        try:
            decisions = {name: {key: control.value for key, control in controls.items()} for name, controls in editors.items()}
            provenance = contracts.review_sensitivity_assessment(assessment, decisions, context=context, spark_session=spark)
            stage(decisions, provenance)
            status.value = '<p role="status">Applied to draft only. Use Save draft to persist, then Freeze for Lead approval.</p>'
        except Exception as exc:
            status.value = '<p role="alert">' + _html_escape(str(exc)) + '</p>'
        finally:
            apply.disabled = not allowed
    apply.on_click(stage_review)
    header = widgets.GridBox([widgets.HTML('<b>' + title + '</b>') for title in
        ("Column", "Classification", "Reason", "Override rationale")],
        layout=widgets.Layout(width="100%", min_width="720px", grid_template_columns=grid_columns, grid_gap="8px"))
    header.add_class("fabricops-assessment-review-header")
    style = widgets.HTML("""<style>
.fabricops-assessment-review-header {background:var(--form-tint);padding:10px 8px;border-bottom:1px solid var(--form-border)}
.fabricops-assessment-review-row {background:#fff;padding:10px 8px;border-bottom:1px solid var(--form-border);align-items:start}
.fabricops-assessment-review-row .widget-label {position:absolute!important;width:1px!important;height:1px!important;overflow:hidden;clip-path:inset(50%)}
.fabricops-assessment-review-row .widget-html-content {overflow-wrap:anywhere}
.fabricops-assessment-review-row .widget-inline-hbox {display:block}
.fabricops-assessment-review-row textarea {height:72px!important;min-height:72px!important}
</style>""")
    table = widgets.VBox([header, *rows], tabbable=True, layout=widgets.Layout(width="100%", overflow="auto"))
    message = widgets.HTML('<p>Accountable team: ' + _html_escape(assessment.get("stewardship", {}).get("team_name") or assessment.get("stewardship", {}).get("steward_id") or "Unassigned") + '. Keep the assessed classification or override it with a reason. Apply to draft, then Save draft to persist. Members prepare the work; final Contract approval requires the Data Steward (Lead).</p>')
    return {"container": widgets.VBox([style, message, *dataset_fields, table, action_row(widgets, [apply]), status]),
        "editors": editors, "stage": apply, "status": status}
