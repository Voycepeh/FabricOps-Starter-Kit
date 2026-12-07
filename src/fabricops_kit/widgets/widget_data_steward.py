"""Public widget entrypoint for stewardship-group maintenance."""

from __future__ import annotations

from html import escape
import json
from typing import Any
import uuid

from fabricops_kit.config.audit import build_runtime_audit_fields
from fabricops_kit.config.shared import DEFAULT_CLASSIFICATION_LEVELS, resolve_fabric_context
from fabricops_kit.data_contract.shared import steward_team_roster
from fabricops_kit.io.shared import get_spark_session
from fabricops_kit.widgets.shared import (
    DATA_STEWARD_TABLE, WIDGET_CONFIG_DEFAULTS, WidgetStartup, action_row,
    active_steward, collect_custom_fields, config_value,
    deserialize_custom_fields, form_grid, form_page, form_section,
    list_data_stewards, render_custom_fields, render_searchable_selector,
    require_ipywidgets, serialize_custom_fields, status_message,
    write_widget_metadata_row,
)


def _steward_label(row: dict[str, Any]) -> str:
    """Show the current dynamically generated group/Primary label."""
    return str(row.get("steward_name") or row.get("group_code") or "Unnamed group")


def _create_or_update_data_steward(
    *, spark: Any, config: Any, active_workspace_id: str,
    values: dict[str, Any], custom_fields: dict[str, Any] | None = None,
    committed_by: str | None = None, committed_at: str | None = None,
    runtime_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Persist a group whose name and contact are derived, never authored."""
    group = str(values.get("group_code") or "").strip()
    description = str(values.get("description") or "").strip()
    if not group:
        raise ValueError("Department / Function is required.")
    roster = steward_team_roster({"group_code": group, "members_json": values.get("members_json")}, require_lead=True)
    lead = roster["lead"]
    label = f"{group} — {lead['name']}"
    members = [lead, *roster["members"]]
    members_json = json.dumps({
        "primary_principal_id": lead["principal_id"], "members": members,
    }, sort_keys=True, separators=(",", ":"))
    rules = values.get("sensitivity_rules_json") or "[]"
    rules = json.loads(rules) if isinstance(rules, str) else rules
    if not isinstance(rules, list):
        raise ValueError("Sensitivity rules must be a list.")
    policy = config.get("governance_config") if isinstance(config, dict) else getattr(config, "governance_config", None)
    levels = policy.get("classification_levels") if isinstance(policy, dict) else getattr(policy, "classification_levels", None)
    allowed = set(levels or DEFAULT_CLASSIFICATION_LEVELS)
    for rule in rules:
        if not isinstance(rule, dict) or set(rule) != {"pattern", "classification"}:
            raise ValueError("Each sensitivity rule needs a pattern and classification.")
        if not str(rule["pattern"] or "").strip() or rule["classification"] not in allowed:
            raise ValueError("Sensitivity rule pattern or classification is invalid.")
    identity = str(values.get("steward_id") or "").strip() or str(uuid.uuid4())
    uuid.UUID(identity)
    row = {
        "steward_id": identity,
        "steward_name": label,
        "group_code": group,
        "description": description,
        "members_json": members_json,
        "sensitivity_rules_json": json.dumps(rules, sort_keys=True, separators=(",", ":")),
        "contact": lead["principal_id"],
        "is_active": active_steward(values, config),
        "custom_fields_json": serialize_custom_fields(custom_fields),
    }
    row.update(build_runtime_audit_fields(
        config=config, active_workspace_id=active_workspace_id,
        committed_by=committed_by, committed_at=committed_at,
        runtime_context=runtime_context,
    ))
    metadata_tables = config_value(config, "metadata_tables", {}) or {}
    write_widget_metadata_row(
        spark=spark, config=config, active_workspace_id=active_workspace_id,
        table=str(metadata_tables.get("data_steward", DATA_STEWARD_TABLE)),
        row=row, expected_row=values.get("_expected_record"),
    )
    return row


def widget_data_steward(*, context: dict[str, Any] | None = None) -> dict[str, Any]:
    """Create stewardship groups with a derived display name and one Primary.

    The immutable steward_id identifies the group in Contracts and Agreements.
    Changing the Primary recomputes the visible name without changing that ID.
    Only the current Primary or Governance can modify an existing group;
    Secondaries may prepare governance work but cannot approve for the Primary.

    Parameters
    ----------
    context : dict[str, Any], optional
        Advanced override of the active Fabric context.

    Returns
    -------
    dict[str, Any]
        Form, member and sensitivity-rule controls.

    """
    spark = get_spark_session(context=context)
    startup = WidgetStartup("Data Steward")
    with startup.phase("initialization", "Resolving FabricOps configuration…"):
        config, workspace, runtime = resolve_fabric_context(context=context)
    widgets = require_ipywidgets()
    kind = "data_steward_widget"
    widget_config = {**WIDGET_CONFIG_DEFAULTS[kind], **dict(config_value(config, kind, {}) or {})}
    callbacks: list[Any] = []
    with startup.phase("metadata_loading", "Loading stewardship groups…"):
        rows = list_data_stewards(config, workspace, spark_session=spark, active_only=False, missing_ok=True)
    lookup = {str(row["steward_id"]): row for row in rows if row.get("steward_id")}
    selector = render_searchable_selector(
        widgets=widgets, label="Select or create stewardship group", rows=rows,
        label_fn=_steward_label, value_fn=lambda row: str(row["steward_id"]),
        placeholder="Search groups...", empty_label="Create new group",
        context_fields=None,
    )
    selected = selector["selector"]
    code = widgets.Text(description="Department / Function", layout=widgets.Layout(width="100%"))
    description = widgets.Text(description="Description (optional)", layout=widgets.Layout(width="100%"))
    group_name = widgets.HTML(value="<b>Group display:</b> Choose a department and Primary.")
    member_rows: list[dict[str, Any]] = []
    member_list = widgets.VBox(layout=widgets.Layout(width="100%"))
    primary = widgets.Dropdown(
        description="Primary Data Steward",
        options=[("Select Primary", "")], value="", layout=widgets.Layout(width="100%"),
    )
    add_member = widgets.Button(description="Add member")
    rule_rows: list[dict[str, Any]] = []
    rule_list = widgets.VBox(layout=widgets.Layout(width="100%"))
    add_rule = widgets.Button(description="Add sensitivity rule")
    save = widgets.Button(description="Save and clear", button_style="primary")
    discard = widgets.Button(description="Discard and clear", button_style="danger")
    status = status_message(widgets)
    custom = render_custom_fields(widget_config)
    policy = config.get("governance_config") if isinstance(config, dict) else getattr(config, "governance_config", None)
    levels = policy.get("classification_levels") if isinstance(policy, dict) else getattr(policy, "classification_levels", None)
    classifications = list(levels or DEFAULT_CLASSIFICATION_LEVELS)
    loading = False

    def refresh_name(*_: Any) -> None:
        """Recompute display and save state from current members."""
        entries = [(str(row["name"].value or "").strip(),
                    str(row["principal_id"].value or "").strip()) for row in member_rows]
        options = [("Select Primary", "")]
        options.extend((f"{name} ({principal})", principal.casefold())
                       for name, principal in entries if name and principal)
        current = str(primary.value or "").casefold()
        if list(primary.options) != options:
            primary.options = options
        desired = current if current in [item[1] for item in options] else ""
        if primary.value != desired:
            primary.value = desired
        chosen = next((name for name, principal in entries
                       if principal.casefold() == str(primary.value or "")), "")
        group = str(code.value or "").strip()
        display = f"{group} — {chosen}" if group and chosen else "Choose a department and Primary."
        group_name.value = f"<b>Group display (automatic):</b> {escape(display)}"
        valid = bool(group and chosen)
        principals = [principal.casefold() for _, principal in entries]
        valid = valid and all(name and principal and not any(c.isspace() for c in principal)
                              for name, principal in entries)
        valid = valid and len(principals) == len(set(principals))
        save.disabled = not valid or not entries

    def add_person(person: dict[str, Any] | None = None) -> dict[str, Any]:
        """Add a Secondary candidate to the group form."""
        person = person or {}
        name = widgets.Text(value=str(person.get("name") or ""), description="Name",
                            layout=widgets.Layout(width="100%"))
        principal = widgets.Text(value=str(person.get("principal_id") or ""),
                                 description="Fabric user ID", layout=widgets.Layout(width="100%"))
        remove = widgets.Button(description="Remove")
        entry = {"name": name, "principal_id": principal}
        def remove_person(_: Any) -> None:
            member_rows.remove(entry)
            member_list.children = tuple(row["container"] for row in member_rows)
            refresh_name()
        remove.on_click(remove_person)
        name.observe(refresh_name, names="value")
        principal.observe(refresh_name, names="value")
        entry["container"] = form_grid(widgets, [name, principal, remove])
        member_rows.append(entry)
        member_list.children = tuple(row["container"] for row in member_rows)
        refresh_name()
        return entry

    def add_sensitivity_rule(rule: dict[str, Any] | None = None) -> dict[str, Any]:
        """Add a simple pattern/classification guidance row."""
        rule = rule or {}
        pattern = widgets.Text(value=str(rule.get("pattern") or ""),
                               description="Column / pattern", layout=widgets.Layout(width="100%"))
        classification = widgets.Dropdown(
            options=classifications,
            value=rule.get("classification") if rule.get("classification") in
            classifications else classifications[0],
            description="Classification", layout=widgets.Layout(width="100%"),
        )
        remove = widgets.Button(description="Remove")
        entry = {"pattern": pattern, "classification": classification}
        def remove_rule(_: Any) -> None:
            rule_rows.remove(entry)
            rule_list.children = tuple(item["container"] for item in rule_rows)
        remove.on_click(remove_rule)
        entry["container"] = form_grid(widgets, [pattern, classification, remove])
        rule_rows.append(entry)
        rule_list.children = tuple(item["container"] for item in rule_rows)
        return entry

    def populate(change: dict[str, Any]) -> None:
        """Load the selected group without losing the stable underlying ID."""
        nonlocal loading
        loading = True
        record = lookup.get(change.get("new") or "", {})
        member_rows.clear()
        rule_rows.clear()
        member_list.children = ()
        rule_list.children = ()
        code.value = str(record.get("group_code") or "")
        description.value = str(record.get("description") or "")
        try:
            members = json.loads(record.get("members_json") or "{}")
            for person in members.get("members", []):
                add_person(person)
            primary.value = str(members.get("primary_principal_id") or "").casefold()
        except (ValueError, TypeError, KeyError):
            primary.value = ""
        try:
            rules = json.loads(record.get("sensitivity_rules_json") or "[]")
            for rule in rules:
                add_sensitivity_rule(rule)
        except (ValueError, TypeError):
            pass
        stored = deserialize_custom_fields(record.get("custom_fields_json"))
        for key, control in custom.items():
            value = stored.get(key, False if isinstance(control.value, bool) else "")
            control.value = value
        loading = False
        refresh_name()

    def refresh(selected_id: str | None = None) -> None:
        """Reload saved groups while retaining the requested selection."""
        current = list_data_stewards(config, workspace, spark_session=spark,
                                    active_only=False, missing_ok=True)
        lookup.clear()
        lookup.update({str(item["steward_id"]): item for item in current})
        selected.refresh_rows(current, selected_id if selected_id in lookup else "")

    def reset() -> None:
        """Clear the editor after save or discard."""
        selected.value = ""
        populate({"new": ""})

    def persist(_: Any) -> None:
        """Validate the form and write one complete group record."""
        save.disabled = True
        try:
            refresh_name()
            if loading or save.disabled:
                return
            people = [
                {"name": str(row["name"].value or "").strip(),
                 "principal_id": str(row["principal_id"].value or "").strip()}
                for row in member_rows
            ]
            rules = [
                {"pattern": str(row["pattern"].value or "").strip(),
                 "classification": row["classification"].value} for row in rule_rows
            ]
            values = {
                "steward_id": selected.value,
                "group_code": str(code.value or "").strip(),
                "description": str(description.value or "").strip(),
                "members_json": json.dumps({
                    "primary_principal_id": primary.value, "members": people,
                }),
                "sensitivity_rules_json": json.dumps(rules),
                "_expected_record": lookup.get(selected.value),
                "is_active": lookup.get(selected.value, {}).get("is_active", True),
            }
            extras = collect_custom_fields(widget_config, custom)
            saved = _create_or_update_data_steward(
                spark=spark, config=config, active_workspace_id=workspace,
                values=values, custom_fields=extras, runtime_context=runtime,
            )
        except Exception as exc:
            status.value = f'<span role="alert" style="color:#a4262c">Group not saved: {escape(str(exc))}</span>'
        else:
            warnings = []
            try:
                refresh(saved["steward_id"])
            except Exception as exc:
                warnings.append(str(exc))
            for callback in callbacks:
                try:
                    callback(saved)
                except Exception as exc:
                    warnings.append(str(exc))
            reset()
            suffix = f" Refresh warning: {escape('; '.join(warnings))}" if warnings else ""
            status.value = f'<span role="status">Stewardship group saved. Form cleared.{suffix}</span>'
        finally:
            refresh_name()

    selected.observe(populate, names="value")
    observers = getattr(selected, "callbacks", None)
    if isinstance(observers, list) and observers:
        observers.insert(0, observers.pop())
    code.observe(refresh_name, names="value")
    primary.observe(lambda _: refresh_name(), names="value")
    add_member.on_click(lambda _: add_person())
    add_rule.on_click(lambda _: add_sensitivity_rule())
    save.on_click(persist)
    def discard_form(_: Any) -> None:
        reset()
        status.value = '<span role="status">Unsaved changes discarded.</span>'
    discard.on_click(discard_form)
    refresh_name()

    parts = [
        form_section(widgets, title="Stewardship group", children=[
            selector["container"], form_grid(widgets, [code, description]), group_name,
        ]),
        form_section(widgets, title="Members", children=[
            primary, member_list, action_row(widgets, [add_member]),
        ]),
        form_section(widgets, title="Steward sensitivity rules", children=[
            widgets.HTML("<p>Optional column or name patterns to inform Data Contract sensitivity review.</p>"),
            rule_list, action_row(widgets, [add_rule]),
        ]),
    ]
    if custom:
        parts.append(form_section(widgets, title="Custom columns", children=[
            form_grid(widgets, custom.values()),
        ]))
    parts.append(form_section(widgets, title="Save group", children=[
        action_row(widgets, [discard, save]), status,
    ]))
    container = form_page(
        widgets, title="Data Steward", tone="governance",
        description="A stable stewardship group with one Primary and supporting members.",
        children=parts,
    )
    startup.display(container)
    return {
        "container": container, "existing_record": selected,
        "existing_record_search": selector["search"], "existing_records_by_id": lookup,
        "fields": {"group_code": code, "description": description},
        "group_display": group_name, "member_rows": member_rows,
        "add_member": add_person, "primary": primary,
        "rule_rows": rule_rows, "add_rule": add_sensitivity_rule,
        "custom_fields": custom, "refresh_existing_options": refresh,
        "after_save_callbacks": callbacks, "save_button": save,
        "discard_button": discard, "status": status,
    }
