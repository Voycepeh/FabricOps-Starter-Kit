"""Public widget entrypoint for ``widget_data_steward``."""
from __future__ import annotations

from html import escape
import json
from typing import Any
import uuid

from fabricops_kit.config.audit import build_runtime_audit_fields
from fabricops_kit.config.shared import resolve_fabric_context
from fabricops_kit.data_contract.shared import steward_team_roster
from fabricops_kit.io.shared import get_spark_session
from fabricops_kit.widgets.shared import (
    DATA_STEWARD_TABLE, WIDGET_CONFIG_DEFAULTS, WidgetStartup, action_row,
    active_steward, agreement_widget_settings, collect_custom_fields, config_value,
    deserialize_custom_fields, form_grid, form_page, form_section, get_widget_visible_fields, list_data_stewards,
    render_custom_fields, render_searchable_selector, require_ipywidgets,
    serialize_custom_fields, standard_widget, status_message, to_bool, write_widget_metadata_row,
)


def widget_data_steward(*, context: dict[str, Any] | None = None) -> dict[str, Any]:
    """Maintain stewardship teams led by an accountable Lead.

    Members prepare Contracts and reviews. The Data Steward (Lead) gives final
    approval. Members act as Data Managers and may receive delegated access/sharing approval. The current Lead or
    Governance administrators maintain the team roster and delegation. Existing
    steward IDs retain all table links; historical individual records need an
    explicit Lead identity before new approvals. Settings remain collapsed.

    Parameters
    ----------
    context : dict[str, Any], optional
        Fabric context, defaulting to the active notebook configuration.

    Returns
    -------
    dict[str, Any]
        Root, team/Lead controls, member rows and save/discard actions.

    Raises
    ------
    RuntimeError
        If no active Spark session exists or metadata cannot be persisted.
    ValueError
        If a team or identity is incomplete, duplicated or stale. Callbacks show
        validation failures in the form without changing stored data.
    PermissionError
        If the signed-in user cannot maintain this team. Members cannot grant delegation or replace the Lead.

    Examples
    --------
    >>> state = widget_data_steward()

    """
    spark = get_spark_session(context=context)
    startup = WidgetStartup("Data Steward")
    with startup.phase("initialization", "Resolving stewardship configuration…"):
        config, workspace, runtime = resolve_fabric_context(context=context)
    widgets = require_ipywidgets()
    config, settings = agreement_widget_settings(widgets, config=config, context=runtime, spark=spark, kind="data_steward_widget")
    widget_config = {**WIDGET_CONFIG_DEFAULTS["data_steward_widget"], **dict(config_value(config, "data_steward_widget", {}) or {})}
    after_save_callbacks = []
    with startup.phase("metadata_loading", "Loading stewardship teams…"):
        rows = list_data_stewards(config, workspace, spark_session=spark, active_only=False, missing_ok=True)
    lookup = {row["steward_id"]: row for row in rows}
    selector = render_searchable_selector(widgets=widgets, label="Select or create team", rows=rows,
        label_fn=_steward_label, value_fn=lambda row: row["steward_id"],
        placeholder="Search stewardship teams…", search_fields=["steward_name", "contact", "team_json"],
        context_fields=None, empty_label="Create new team", search_label="Search stewardship teams")
    selected = selector["selector"]
    form = {"steward_name": standard_widget("steward_name"), "contact": standard_widget("contact"),
        "lead_name": widgets.Text(description="Data Steward (Lead)", layout=widgets.Layout(width="100%")),
        "lead_principal_id": widgets.Text(description="Lead Fabric user ID", layout=widgets.Layout(width="100%"))}
    custom = render_custom_fields(widget_config)
    member_rows = []
    member_list = widgets.VBox(layout=widgets.Layout(width="100%"))
    add_member = widgets.Button(description="Add member")
    save = widgets.Button(description="Save and clear", button_style="primary")
    discard = widgets.Button(description="Discard and clear", button_style="danger")
    status = status_message(widgets)
    validation = widgets.HTML(layout=widgets.Layout(width="100%"))

    def values():
        return {**{key: str(field.value or "").strip() for key, field in form.items()},
            "team_json": json.dumps({"format_version": 1,
                "lead": {"name": form["lead_name"].value, "principal_id": form["lead_principal_id"].value},
                "members": [{key: row[key].value for key in ("name", "principal_id", "access_sharing_delegate")} for row in member_rows]})}

    def sync(*_):
        try:
            if not str(form["steward_name"].value or "").strip():
                raise ValueError("Team name is required.")
            steward_team_roster(values(), require_lead=True)
        except ValueError as exc:
            save.disabled = True
            validation.value = '<p role="alert">' + escape(str(exc)) + '</p>' if "only once" in str(exc) else ""
        else:
            save.disabled = False
            validation.value = ""

    def close_members():
        for row in list(member_rows):
            for control in [*row["container"].children, row["container"]]:
                for model in (getattr(control, "layout", None), getattr(control, "style", None), control):
                    if callable(getattr(model, "close", None)):
                        model.close()
        member_rows.clear()
        member_list.children = ()

    def add_person(person=None):
        person = person or {}
        controls = {key: widgets.Text(value=str(person.get(key) or ""), description=label, layout=widgets.Layout(width="100%"))
            for key, label in (("name", "Name"), ("principal_id", "Fabric user ID"))}
        controls["access_sharing_delegate"] = widgets.Checkbox(value=person.get("access_sharing_delegate") is True, description="Approve access / sharing", indent=False, layout=widgets.Layout(width="auto", align_self="center"))
        remove = widgets.Button(description="Remove", layout=widgets.Layout(width="auto", align_self="flex-end"))
        controls["container"] = widgets.GridBox([*controls.values(), remove], layout=widgets.Layout(width="100%", min_width="0", grid_template_columns="minmax(0,1fr) minmax(0,1.2fr) minmax(190px,1fr) auto", grid_gap="12px"))
        controls["container"].add_class("fabricops-team-member")
        def remove_person(_):
            member_rows.remove(controls)
            member_list.children = tuple(row["container"] for row in member_rows)
            for control in [*controls["container"].children, controls["container"]]:
                for model in (getattr(control, "layout", None), getattr(control, "style", None), control):
                    if callable(getattr(model, "close", None)):
                        model.close()
            sync()
        remove.on_click(remove_person)
        for key in ("name", "principal_id", "access_sharing_delegate"):
            controls[key].observe(sync, names="value")
        member_rows.append(controls)
        member_list.children = tuple(row["container"] for row in member_rows)
        sync()
        return controls

    def _populate(change):
        record = lookup.get(change["new"], {})
        roster = steward_team_roster(record)
        close_members()
        for key in ("steward_name", "contact"):
            form[key].value = str(record.get(key) or "")
        form["lead_name"].value = roster["lead"]["name"]
        form["lead_principal_id"].value = roster["lead"]["principal_id"]
        for person in roster["members"]:
            add_person(person)
        extras = deserialize_custom_fields(record.get("custom_fields_json"))
        for key, field in custom.items():
            value = extras.get(key, False if isinstance(field.value, bool) else "")
            options = [item[1] if isinstance(item, tuple) else item for item in (getattr(field, "options", None) or [])]
            field.value = value if not options or value in options else options[0]
        sync()

    selected.observe(_populate, names="value")
    callbacks = getattr(selected, "callbacks", None)
    if isinstance(callbacks, list) and callbacks:
        callbacks.insert(0, callbacks.pop())
    for field in form.values():
        field.observe(sync, names="value")
    add_member.on_click(lambda _: add_person())

    def refresh(selected_id=None):
        current = list_data_stewards(config, workspace, spark_session=spark, active_only=False, missing_ok=True)
        lookup.clear()
        lookup.update({row["steward_id"]: row for row in current})
        selected.refresh_rows(current, selected_id if selected_id in lookup else "")

    def reset():
        selected.value = ""
        _populate({"new": ""})

    def _save(_):
        save.disabled = True
        try:
            existing = lookup.get(selected.value)
            authored = {**values(), "steward_id": selected.value, "_expected_record": existing,
                "steward_role": (existing or {}).get("steward_role"), "is_active": (existing or {}).get("is_active", True)}
            extras = deserialize_custom_fields((existing or {}).get("custom_fields_json"))
            extras.update(collect_custom_fields(widget_config, custom))
            if not authored["steward_name"]:
                raise ValueError("Team name is required.")
            steward_team_roster(authored, require_lead=True)
            row = _create_or_update_data_steward(spark=spark, config=config, active_workspace_id=workspace,
                values=authored, custom_fields=extras, runtime_context=runtime)
        except Exception as exc:
            status.value = '<p role="alert">Team was not saved: ' + escape(str(exc)) + '</p>'
        else:
            warnings = []
            for callback in [lambda record: refresh(record["steward_id"]), *after_save_callbacks]:
                try:
                    callback(row)
                except Exception as exc:
                    warnings.append(str(exc))
            reset()
            status.value = '<p role="status">Stewardship team saved. Form cleared.' + (
                ' Refresh warning: ' + escape('; '.join(warnings)) if warnings else '') + '</p>'
        finally:
            sync()

    save.on_click(_save)
    def discard_changes(_):
        reset()
        status.value = '<p role="status">Unsaved team changes discarded.</p>'
    discard.on_click(discard_changes)
    sync()
    styles = widgets.HTML('<style>@container (max-width:900px){.fabricops-team-member{grid-template-columns:repeat(2,minmax(0,1fr))!important}}@container (max-width:480px){.fabricops-team-member{grid-template-columns:minmax(0,1fr)!important}}</style>')
    detail_fields = [form["steward_name"], *([form["contact"]] if "contact" in get_widget_visible_fields(config, "data_steward_widget") else [])]
    sections = [styles,
        form_section(widgets, title="Stewardship team", children=[selector["container"], form_grid(widgets, detail_fields)]),
        form_section(widgets, title="Data Steward (Lead)", children=[widgets.HTML("<p>The Data Steward is accountable for the data and appoints supporting members. The current Lead or Governance maintains this roster.</p>"), form_grid(widgets, [form["lead_name"], form["lead_principal_id"]])]),
        form_section(widgets, title="Members", children=[widgets.HTML('<p>Members act as Data Managers: they prepare Contracts and reviews and may receive access/sharing delegation. The Lead retains approval for Contracts, classifications and ownership changes. A person can support several teams.</p>'), member_list, action_row(widgets, [add_member])])]
    if custom:
        sections.append(form_section(widgets, title="Custom columns", children=[form_grid(widgets, custom.values())]))
    sections.append(form_section(widgets, title="Save team", children=[validation, action_row(widgets, [discard, save]), status]))
    container = form_page(widgets, title="Data Steward", tone="governance", description="One accountable Lead, supported by a stewardship team", children=sections, settings=settings)
    startup.display(container)
    return {"container": container, "existing_record": selected, "existing_record_search": selector["search"],
        "existing_record_context": selector["context"], "existing_records_by_id": lookup, "fields": form,
        "member_rows": member_rows, "add_member_button": add_member, "add_member": add_person,
        "identity_context": None, "custom_fields": custom, "refresh_existing_options": refresh, "after_save_callbacks": after_save_callbacks,
        "save_button": save, "discard_button": discard, "status": status}


def _generate_steward_id() -> str:
    return str(uuid.uuid4())


def _steward_label(row: dict[str, Any]) -> str:
    return str(row.get("steward_name") or row.get("steward_id") or "Unnamed team")


def _create_or_update_data_steward(*, spark: Any, config: Any, active_workspace_id: str, values: dict[str, Any], custom_fields: dict[str, Any] | None = None, committed_by: str | None = None, committed_at: str | None = None, runtime_context: dict[str, Any] | None = None) -> dict[str, Any]:
    name = str(values.get("steward_name") or "").strip()
    if not name:
        raise ValueError("steward_name (team name) is required.")
    roster = steward_team_roster(values, require_lead=True)
    identity = str(values.get("steward_id") or "").strip() or _generate_steward_id()
    uuid.UUID(identity)
    row = {"steward_id": identity, "steward_name": name, "contact": str(values.get("contact") or "").strip(),
        "steward_role": values.get("steward_role"), "team_json": json.dumps(roster, sort_keys=True, separators=(",", ":")),
        "is_active": False if values.get("is_active") not in (None, "") and not to_bool(values["is_active"]) else active_steward(values, config),
        "custom_fields_json": serialize_custom_fields(custom_fields)}
    row.update(build_runtime_audit_fields(config=config, active_workspace_id=active_workspace_id, committed_by=committed_by,
        committed_at=committed_at, runtime_context=runtime_context))
    metadata_tables = config_value(config, "metadata_tables", {}) or {}
    write_widget_metadata_row(spark=spark, config=config, active_workspace_id=active_workspace_id,
        table=str(metadata_tables.get("data_steward", DATA_STEWARD_TABLE)), row=row, expected_row=values.get("_expected_record"))
    return row
