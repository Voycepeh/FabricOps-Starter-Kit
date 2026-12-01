"""Notebook entry point for workspace sensitivity rulebook publishing."""

from dataclasses import replace
from html import escape
import json
from base64 import b64encode

from fabricops_kit.config.shared import (
    DEFAULT_AI_ENRICHMENT, GovernanceConfig, publish_governance_settings, read_governance_settings,
    resolve_fabric_context, resolve_sensitivity_policy, sensitivity_policy_settings, validate_ai_enrichment,
    validate_sensitivity_rule, sensitivity_rule_description, SENSITIVITY_VALUE_CHOICES, SENSITIVITY_RISK_CHOICES,
)
from fabricops_kit.data_contract.shared import assess_sensitivity_profile, classification_levels_in_use
from fabricops_kit.io.shared import get_spark_session
from fabricops_kit.widgets import shared
from fabricops_kit.widgets.enrichment_shared import suggest_sensitivity_rule, render_ai_usage, ai_failure_diagnostic


def widget_sensitivity_settings(*, profile_result=None, context=None,
    ai_model: str | None = None, ai_reasoning_effort: str | None = None,
    ai_verbosity: str | None = None,
) -> dict:
    """Review defaults, author sensitivity requirements, test and explicitly publish.

    Manual, imported and optional AI drafts use the same safe validator. Names
    and patterns suggest handling; the Data Steward approves the Data Contract.
    Advanced settings retain published category policies and ranked levels.

    Parameters
    ----------
    profile_result : dict or pyspark.sql.Row, optional
        Existing profile evidence; otherwise select a Metadata profile snapshot.
    context : dict, optional
        Fabric notebook configuration and Metadata routing.

    ai_model : str, optional
        Built-in Fabric model override, as in ``widget_data_contract``.
    ai_reasoning_effort : str, optional
        Reasoning effort override, as in ``widget_data_contract``.
    ai_verbosity : str, optional
        Verbosity override. Omitted overrides use saved Data Contract AI settings,
        then ``GOVERNANCE_CONFIG.ai_enrichment`` and package defaults.

    Returns
    -------
    dict
        Rendered widget, editable controls and explicit authoring actions.
        Retain this instance for ``ai_settings``, ``ai_usage`` and ``_ai_diagnostics``.
        Opening the widget makes no AI requests. Logs shows measured usage.

    Examples
    --------
    >>> settings = widget_sensitivity_settings()

    """
    from fabricops_kit.activated_pipeline.shared import metadata_records
    from fabricops_kit.data_contract.shared import assessment_profile_choices, dataset_display_name

    config, _, runtime = resolve_fabric_context(context=context)
    spark = get_spark_session(context=runtime)
    active, publication = resolve_sensitivity_policy(config, context=runtime, spark=spark)
    draft_policy = active
    authoring = read_governance_settings("data_contract_widget", context=runtime, spark=spark)
    configured_ai = dict((authoring["settings"] or DEFAULT_AI_ENRICHMENT) if authoring else active.ai_enrichment)
    for key, override in (("model_deployment_name", ai_model),
                          ("reasoning_effort", ai_reasoning_effort), ("verbosity", ai_verbosity)):
        if override is not None:
            configured_ai[key] = override
    ai_config = validate_ai_enrichment(configured_ai)
    ai_usage, ai_diagnostics = [], {}
    widgets = shared.require_ipywidgets()
    snapshots, labels = {}, {}
    if profile_result is None:
        snapshots = assessment_profile_choices({**runtime, "_spark_session": spark})
        labels = {(row.get("table_id"), str(row.get("asset_workspace_id") or "").lower(), row.get("asset_type")):
                  dataset_display_name(row) for row in metadata_records(
                      "METADATA_DATA_CATALOGUE", context=runtime, spark_session=spark)}
    revision = publication.get("revision", 0)
    tested = None
    editing = None
    rows = widgets.VBox(layout=widgets.Layout(width="100%", height="320px", max_height="460px", overflow="auto"))
    status = widgets.HTML()
    changes = widgets.HTML()
    defaults_view = widgets.HTML()
    ai_usage_view = widgets.HTML(value=render_ai_usage(ai_usage))
    name = widgets.Text(description="Rule name", placeholder="Salary information")
    signal = widgets.Dropdown(description="What should this rule check?", options=[("Column names", "column_name"),
        ("Value patterns", "value_detector"), ("Information combined across columns", "dataset_risk")])
    matcher = widgets.Dropdown(description="How should the name match?", options=[("Matches the full name", "exact"),
        ("Contains a whole word", "contains_token"), ("Starts with", "prefix"), ("Ends with", "suffix")])
    terms = widgets.Text(description="Names or words to look for", placeholder="salary, payroll")
    condition_choices = {key: widgets.Checkbox(value=False, description=label, indent=False,
        layout=widgets.Layout(width="100%")) for key, label in {**SENSITIVITY_VALUE_CHOICES, **SENSITIVITY_RISK_CHOICES}.items()}
    conditions = widgets.VBox(list(condition_choices.values()), layout=widgets.Layout(display="none", width="100%"))
    match_help = widgets.HTML()
    classification = widgets.Dropdown(description="Suggest this classification", options=list(active.classification_levels))
    explanation = widgets.Textarea(description="Explain why this needs protection", rows=2,
        placeholder="Salary details are private employee information.")
    enabled = widgets.Checkbox(value=True, description="Enable this rule", indent=False)
    add = widgets.Button(description="Add rule", button_style="primary")
    cancel = widgets.Button(description="Cancel")
    editor = shared.form_section(widgets, title="Rule", children=[
        shared.form_grid(widgets, [name, signal, matcher, terms, classification]), match_help, conditions, explanation,
        enabled, shared.action_row(widgets, [add, cancel])])
    editor.layout.display = "none"
    new = widgets.Button(description="Add Manually", button_style="primary")
    describe = widgets.Button(description="Draft via AI")
    download_prompt = widgets.Button(description="Download Prompt")
    import_button = widgets.Button(description="Import rule")
    requirement = widgets.Textarea(description="Describe the rule", rows=2,
        placeholder="Suggest Confidential handling for column names containing salary.")
    copy_prompt = widgets.Button(description="Prepare Prompt")
    prompt_download = widgets.HTML()
    prompt = widgets.Textarea(description="Prompt preview", rows=7, disabled=True)
    prompt.layout.display = "none"
    imported = widgets.Textarea(description="Paste rule JSON", rows=6)
    validate = widgets.Button(description="Validate draft")
    adopt = widgets.Button(description="Add validated draft", disabled=True, button_style="primary")
    validated = None
    ai = widgets.Button(description="Generate draft", button_style="primary", disabled=not ai_config["enabled"])
    import_panel = shared.form_section(widgets, title="Rule authoring", children=[requirement,
        shared.action_row(widgets, [copy_prompt, ai]), prompt_download, prompt, imported,
        shared.action_row(widgets, [validate, adopt, widgets.Button(description="Back to rules")])])
    import_panel.layout.display = "none"
    dataset = widgets.Dropdown(description="Dataset", options=[("Select a profiled dataset", None), *sorted(
        (f"{labels.get(identity, identity[0])} · {identity[1]}", identity) for identity in snapshots)])
    profile_control = dataset if profile_result is None else widgets.HTML("<p>Using the supplied profile result.</p>")
    test = widgets.Button(description="Test policy", button_style="primary")
    publish = widgets.Button(description="Publish tested policy", disabled=True)
    # Legacy policy remains auditable, editable and testable without defining the normal authoring flow.
    legacy = widgets.Textarea(description="Retained category and combination policy", rows=7,
        value=json.dumps({key: active.sensitivity_assessment[key] for key in ("categories", "combinations")}, indent=2))
    apply_legacy = widgets.Button(description="Apply legacy policy edits")
    mappings = widgets.Textarea(description="Test legacy column categories", placeholder="column=category", rows=2)
    level = widgets.Dropdown(description="Classification level", options=list(active.classification_levels))
    level_name = widgets.Text(description="Label", value=level.value)
    level_description = widgets.Textarea(description="Description", value=active.classification_levels[level.value], rows=2)
    migration = widgets.Dropdown(description="Replacement when retiring", options=list(active.classification_levels))
    reviewed = widgets.Checkbox(description="I reviewed the protective order migration", indent=False)
    level_add = widgets.Button(description="Add level")
    level_save = widgets.Button(description="Save label and description")
    up, down, retire = (widgets.Button(description=text) for text in ("Move up", "Move down", "Retire level"))
    reset = widgets.Button(description="Reset to defaults")
    confirm_reset = widgets.Checkbox(description="Confirm restoring FabricOps defaults", indent=False)

    def invalidate(_change=None):
        nonlocal tested
        tested = None
        publish.disabled = True

    def refresh():
        invalidate()
        old = {rule["rule_id"]: rule for rule in active.sensitivity_assessment["rules"]}
        current = {rule["rule_id"]: rule for rule in draft_policy.sensitivity_assessment["rules"]}
        added = len(current.keys() - old.keys())
        removed = len(old.keys() - current.keys())
        edited = sum(current[key] != old[key] for key in current.keys() & old.keys())
        level_changes = list(active.classification_levels.items()) != list(draft_policy.classification_levels.items())
        changes.value = (f"<p>Published version {revision} · Draft: {added} added, {edited} edited, {removed} deleted."
            + (" Classification levels changed (least to most protective): "
               + escape(" → ".join(draft_policy.classification_levels)) + "." if level_changes else "") + "</p>")
        using_defaults = sensitivity_policy_settings(active) == sensitivity_policy_settings(GovernanceConfig())
        label = "Default classifications" if using_defaults else "Current classifications"
        levels_html = "".join(f"<li><b>{escape(level)}</b>: {escape(meaning)}</li>"
                              for level, meaning in active.classification_levels.items())
        strongest = next(reversed(active.classification_levels))
        defaults_view.value = (
            f"<p><b>{label}</b></p><ul>{levels_html}</ul>"
            '<p><a href="https://voycepeh.github.io/FabricOps-Starter-Kit/reference/data-sensitivity-assessment/#sensitivity-policy-guide" '
            'target="_blank" rel="noopener">Read the classification guidance and examples</a></p>'
            "<p><b>Example rule — not active</b><br>"
            f"If a column name contains the whole word <b>embargo</b>, suggest <b>{escape(strongest)}</b>. "
            "<b>Why:</b> Protect unpublished information until its release is reviewed.</p>")
        rows.layout.height = "320px" if current else "auto"
        items = [widgets.HTML("<p>These rules express organization-specific Governance requirements. "
            "The AI assessment skill uses teaching examples to reason about unfamiliar data; examples are not rules.</p>"
            + ("<p>No organization-specific rules have been added.</p>" if not current else ""))]
        for rule in current.values():
            caption = widgets.HTML(f"<b>{escape(rule['name'])}</b><br>"
                f"{escape(sensitivity_rule_description(rule, draft_policy.sensitivity_assessment['small_group_minimum']))}"
                f"<br>Why: {escape(rule['explanation'])}")
            toggle = widgets.Checkbox(value=rule["enabled"], description="Enabled", indent=False,
                layout=widgets.Layout(width="auto"))
            edit, delete = widgets.Button(description="Edit"), widgets.Button(description="Delete")
            toggle.observe(lambda change, key=rule["rule_id"]: toggle_rule(key, change["new"]), names="value")
            edit.on_click(lambda _, key=rule["rule_id"]: edit_rule(key))
            delete.on_click(lambda _, key=rule["rule_id"]: delete_rule(key))
            caption.layout = widgets.Layout(flex="1 1 300px", min_width="0")
            items.append(widgets.GridBox([caption, shared.action_row(widgets, [toggle, edit, delete])],
                layout=widgets.Layout(width="100%", align_items="center", grid_gap="8px 16px",
                    grid_template_columns="repeat(auto-fit, minmax(min(100%, 360px), 1fr))")))
        rows.children = items
        options = list(draft_policy.classification_levels)
        for control in (classification, level, migration):
            selected = control.value
            control.options = options
            if selected in options:
                control.value = selected
        legacy.value = json.dumps({key: draft_policy.sensitivity_assessment[key]
                                   for key in ("categories", "combinations")}, indent=2)

    def rules_changed(rules):
        nonlocal draft_policy
        draft_policy = replace(draft_policy, sensitivity_assessment={**draft_policy.sensitivity_assessment, "rules": rules})
        refresh()

    def toggle_rule(key, value):
        rules_changed([{**rule, "enabled": value} if rule["rule_id"] == key else rule
                       for rule in draft_policy.sensitivity_assessment["rules"]])

    def delete_rule(key):
        rules_changed([rule for rule in draft_policy.sensitivity_assessment["rules"] if rule["rule_id"] != key])

    def edit_rule(key=None):
        nonlocal editing
        editing = key
        rule = next((rule for rule in draft_policy.sensitivity_assessment["rules"] if rule["rule_id"] == key), None)
        name.value = rule["name"] if rule else ""
        signal.value = rule["signal_type"] if rule else "column_name"
        matcher.value = rule["match_type"] if rule else "contains_token"
        terms.value = ", ".join(rule["terms"]) if rule else ""
        for condition, choice in condition_choices.items():
            choice.value = bool(rule and condition in rule["terms"])
        explanation.value = rule["explanation"] if rule else ""
        enabled.value = rule["enabled"] if rule else True
        if rule:
            classification.value = rule["suggested_classification"]
        add.description = "Update rule" if key else "Add rule"
        rulebook.layout.display = "none"
        editor.layout.display = ""
        import_panel.layout.display = "none"
        signal_changed()

    def add_rule():
        nonlocal draft_policy
        selected_terms = ([item.strip() for item in terms.value.split(",") if item.strip()] if signal.value == "column_name"
            else [key for key, choice in condition_choices.items() if choice.value and key in
                  (SENSITIVITY_VALUE_CHOICES if signal.value == "value_detector" else SENSITIVITY_RISK_CHOICES)])
        if not selected_terms:
            raise ValueError("Enter a column name or word." if signal.value == "column_name" else "Choose at least one condition for this rule.")
        candidate = {"name": name.value, "signal_type": signal.value, "match_type": matcher.value,
            "terms": selected_terms, "enabled": enabled.value,
            "suggested_classification": classification.value, "explanation": explanation.value}
        if editing:
            candidate["rule_id"] = editing
        draft_policy = draft_policy.with_sensitivity_rule(candidate, requirement=explanation.value, replace_existing=bool(editing))
        editor.layout.display = "none"
        rulebook.layout.display = ""
        refresh()

    def signal_changed(_change=None):
        previous_match = matcher.value
        matcher.options = ({"column_name": [("Matches the full name", "exact"), ("Contains a whole word", "contains_token"),
            ("Starts with", "prefix"), ("Ends with", "suffix")], "value_detector": [("Matches a value pattern", "detector")],
            "dataset_risk": [("Matches a combined-data condition", "risk_signal")]}[signal.value])
        if previous_match in [value for _, value in matcher.options]:
            matcher.value = previous_match
        names_selected = signal.value == "column_name"
        matcher.layout.display = terms.layout.display = "" if names_selected else "none"
        conditions.layout.display = "none" if names_selected else ""
        allowed = SENSITIVITY_VALUE_CHOICES if signal.value == "value_detector" else SENSITIVITY_RISK_CHOICES
        for key, choice in condition_choices.items():
            choice.layout.display = "" if key in allowed else "none"
        match_help.value = "<p>" + {
            "column_name": "Separate names or words with commas. Capital letters do not matter. For example, the whole word salary matches monthly_salary, but not salaryband.",
            "value_detector": "Choose the patterns to look for in existing profile values. This adds no source scan. A pattern cannot tell whether an email address is personal or used for work.",
            "dataset_risk": "Choose the conditions that need review when columns are considered together. Any selected condition can match. Missing information is uncertainty, not proof that someone can be identified. Small groups need review; larger groups do not prove anonymity.",
        }[signal.value] + "</p>"

    def validate_import():
        nonlocal validated
        rule = validate_sensitivity_rule(imported.value, draft_policy.classification_levels)
        draft_policy.with_sensitivity_rule(rule, requirement=rule["explanation"])
        validated = rule
        adopt.disabled = False
        status.value = f"<p>Validated: {escape(rule['name'])} → {escape(rule['suggested_classification'])}. Add, test, then publish.</p>"
        return rule

    def invalidate_import(_change=None):
        nonlocal validated
        validated = None
        adopt.disabled = True
        invalidate()

    def adopt_import():
        nonlocal draft_policy
        if validated is None:
            raise ValueError("Validate the draft before adding it.")
        draft_policy = draft_policy.with_sensitivity_rule(validated, requirement=validated["explanation"])
        invalidate_import()
        import_panel.layout.display = "none"
        rulebook.layout.display = ""
        refresh()

    def show_import(mode="import"):
        rulebook.layout.display = "none"
        import_panel.layout.display = ""
        editor.layout.display = "none"
        requirement.layout.display = "none" if mode == "import" else ""
        ai.layout.display = "" if mode == "ai" else "none"
        copy_prompt.layout.display = "" if mode == "prompt" else "none"
        prompt_download.layout.display = "" if mode == "prompt" else "none"
        prompt.layout.display = "none"
        imported.layout.display = validate.layout.display = adopt.layout.display = "none" if mode == "prompt" else ""
        if mode == "prompt":
            make_prompt()

    def make_prompt():
        prompt.value = draft_policy.sensitivity_rule_prompt(requirement.value or
            "Replace this sentence with your organization-specific sensitivity requirement before drafting a rule.")
        encoded = b64encode(prompt.value.encode("utf-8")).decode("ascii")
        prompt_download.value = (f'<a download="fabricops-sensitivity-rule-prompt.txt" '
            f'href="data:text/plain;charset=utf-8;base64,{encoded}">Download sensitivity rule prompt (.txt)</a>')
        prompt.layout.display = ""
        return prompt.value

    def suggest():
        if not ai_config["enabled"]:
            raise ValueError("Enable AI authoring in the notebook configuration before generating a draft.")
        invalidate_import()
        try:
            imported.value = suggest_sensitivity_rule(draft_policy, requirement=requirement.value,
                ai_config=ai_config, spark_session=spark, usage=ai_usage,
                runtime_context=runtime, operation="sensitivity_rule_ai")
            validate_import()
        except Exception as exc:
            ai_diagnostics["sensitivity_rule_ai"] = ai_failure_diagnostic(exc)
            raise ValueError("AI drafting could not complete. Try again or add the rule manually; see Logs for usage.") from exc
        finally:
            ai_usage_view.value = render_ai_usage(ai_usage)

    def apply_legacy_edits():
        nonlocal draft_policy
        values = json.loads(legacy.value)
        if not isinstance(values, dict) or set(values) != {"categories", "combinations"}:
            raise ValueError("Keep the explicit categories and combinations objects.")
        draft_policy = replace(draft_policy, sensitivity_assessment={**draft_policy.sensitivity_assessment,
            **values, "include_default_categories": False})
        refresh()

    def selected_level(_change=None):
        if level.value:
            level_name.value = level.value
            level_description.value = draft_policy.classification_levels[level.value]

    def change_level(action):
        nonlocal draft_policy
        levels = dict(draft_policy.classification_levels)
        renames = {}
        selected = level.value
        if action == "add":
            if level_name.value in levels:
                raise ValueError("Choose a new label before adding a level.")
            levels[level_name.value] = level_description.value
        elif action == "save":
            if level_name.value != selected:
                renames[selected] = level_name.value
                if level_name.value in levels:
                    raise ValueError("The replacement label already exists.")
            levels = {level_name.value if key == selected else key:
                      level_description.value if key == selected else value for key, value in levels.items()}
        elif action == "retire":
            renames[selected] = migration.value
            del levels[selected]
        else:
            keys = list(levels)
            index = keys.index(selected)
            destination = index + (-1 if action == "up" else 1)
            if not 0 <= destination < len(keys):
                return
            keys[index], keys[destination] = keys[destination], keys[index]
            levels = {key: levels[key] for key in keys}
        unsafe = bool(set(draft_policy.classification_levels) - levels.keys()) or action in {"up", "down"}
        in_use = classification_levels_in_use(runtime, spark_session=spark) if unsafe else ()
        draft_policy = draft_policy.with_classification_levels(levels, renames=renames, in_use=in_use,
            review_reordering=reviewed.value)
        refresh()
        selected_level()
        status.value = "<p>Level changes are in the draft. Test before publishing. First level is least protective.</p>"

    def test_policy():
        nonlocal tested
        invalidate()
        if editor.layout.display != "none":
            raise ValueError("Add or cancel the open rule before testing.")
        if profile_result is None and dataset.value is None:
            raise ValueError("Select a profiled dataset.")
        definitions = {}
        for line in mappings.value.splitlines():
            if not line.strip():
                continue
            column, separator, code = map(str.strip, line.partition("="))
            if not separator or not column or not code or column in definitions:
                raise ValueError("Enter each test column once using column=category.")
            definitions[column] = {"category": code}
        policy = draft_policy
        evidence = profile_result
        if evidence is None:
            table_id, workspace, asset_type = dataset.value
            evidence = {"assessment_reference": {"table_id": table_id, "asset_type": asset_type,
                "asset_workspace_id": workspace}, "activities": {"standard": {
                    "status": "passed", "profile_snapshot_id": snapshots[dataset.value]}}}
        result = assess_sensitivity_profile(evidence, column_definitions=definitions,
            policy_override=policy, context={**runtime, "_spark_session": spark})
        if {"standard_profile_unavailable", "historical_profile"} & set(result["limitations"]):
            raise ValueError("Refresh the selected dataset's profile before testing the policy.")
        available = {item["column_name"] for item in result["columns"] if item.get("observations", {}).get("row_count") is not None}
        if definitions.keys() - available:
            raise ValueError("Test column names must match the selected dataset profile.")
        tested = policy
        publish.disabled = False
        preview = "".join(
            f"<li><b>{escape(item['column_name'])}</b>: "
            f"{escape(str(item.get('suggested_classification') or item.get('minimum_handling_classification') or 'Unresolved'))}"
            + (f" — {escape(item['rationale'])}" if item.get("rationale") else "") + "</li>"
            for item in result["columns"][:16])
        status.value = (f"<p>Suggested handling <b>{escape(str(result['minimum_handling_classification']))}</b>"
            f"{' · Review required' if result['human_review_required'] else ''}. Policy tested; publication is separate.</p>"
            + (f"<ul>{preview}</ul>" if preview else ""))
        return result

    def save(use_defaults=False):
        nonlocal active, draft_policy, revision
        if use_defaults and not confirm_reset.value:
            raise ValueError("Confirm the reset before publishing defaults.")
        if not use_defaults and tested is None:
            raise ValueError("Test the candidate policy before publishing.")
        candidate = GovernanceConfig() if use_defaults else tested
        # A reset must obey the same retained-label guard as manual retirement.
        if set(active.classification_levels) - candidate.classification_levels.keys():
            removed = set(active.classification_levels) - candidate.classification_levels.keys()
            if removed & classification_levels_in_use(runtime, spark_session=spark):
                raise ValueError("A retained Data Contract uses a removed level. Migrate its Contract versions first.")
        values = sensitivity_policy_settings(candidate)
        saved = publish_governance_settings("sensitivity", None if use_defaults else values,
            expected_revision=revision, context=runtime, spark=spark)
        active = draft_policy = candidate
        revision = saved["revision"]
        update_publication({**saved, "source": "default" if use_defaults else "published"})
        confirm_reset.value = False
        refresh()
        status.value = "<p role='status'>Policy published. Reopen current Data Contract widgets to use the new version.</p>"
        return saved

    def run(action, button):
        button.disabled = True
        try:
            action()
        except Exception as exc:
            status.value = f"<p role='alert'>{escape(str(exc))}</p>"
        finally:
            button.disabled = tested is None if button is publish else validated is None if button is adopt else False
            ai.disabled = not ai_config["enabled"]

    signal.observe(signal_changed, names="value")
    level.observe(selected_level, names="value")
    imported.observe(invalidate_import, names="value")
    for control in (name, signal, matcher, terms, *condition_choices.values(), classification, explanation, enabled, requirement, dataset,
                    mappings, legacy, level_name, level_description, reviewed, migration):
        control.observe(invalidate, names="value")
    def cancel_edit():
        editor.layout.display = import_panel.layout.display = "none"
        rulebook.layout.display = ""

    bindings = [(new, edit_rule), (add, add_rule), (cancel, cancel_edit),
        (describe, lambda: show_import("ai")), (download_prompt, lambda: show_import("prompt")), (import_button, show_import),
        (import_panel.children[-1].children[-1], cancel_edit), (copy_prompt, make_prompt), (ai, suggest),
        (validate, validate_import), (adopt, adopt_import), (test, test_policy), (publish, save),
        (apply_legacy, apply_legacy_edits), (reset, lambda: save(True))]
    for button, action in [(level_add, "add"), (level_save, "save"), (up, "up"), (down, "down"), (retire, "retire")]:
        bindings.append((button, lambda action=action: change_level(action)))
    for button, action in bindings:
        button.on_click(lambda _, action=action, button=button: run(action, button))
    advanced, update_publication = shared.governance_settings_panel(widgets, publication=publication, children=[
        shared.form_section(widgets, title="Classification levels (least to most protective)", children=[
            shared.form_grid(widgets, [level, level_name]), level_description,
            shared.action_row(widgets, [level_add, level_save, up, down]), reviewed, migration, retire]),
        shared.form_section(widgets, title="Category requirements", children=[legacy, apply_legacy, mappings,
            confirm_reset, reset])])
    rulebook = shared.form_section(widgets, title="Rulebook", children=[changes,
        shared.action_row(widgets, [describe, new, download_prompt, import_button]), defaults_view, rows])
    refresh()
    signal_changed()
    authoring_view = widgets.VBox([advanced, rulebook, editor, import_panel,
        shared.form_section(widgets, title="Test and publish", children=[profile_control,
            shared.action_row(widgets, [test, publish]), status])], layout=widgets.Layout(width="100%"))
    logs_view = shared.form_section(widgets, title="Logs", children=[ai_usage_view])
    logs_view.layout.display = "none"
    nav = widgets.ToggleButtons(options=("Rulebook", "Logs"), value="Rulebook", layout=widgets.Layout(width="100%"))
    nav.add_class("fabricops-contract-nav")
    def change_view(_change):
        authoring_view.layout.display = "none" if nav.value == "Logs" else ""
        logs_view.layout.display = "" if nav.value == "Logs" else "none"
    nav.observe(change_view, names="value")
    root = shared.form_page(widgets, title="Sensitivity Settings", tone="governance",
        description="Rules suggest handling from existing Metadata. The Data Steward approves classification in the Data Contract.",
        children=[nav, authoring_view, logs_view])
    shared.WidgetStartup("Sensitivity Settings", tone="governance").display(root)
    return {"widget": root, "ai_settings": {key: ai_config[key] for key in
        ("model_deployment_name", "reasoning_effort", "verbosity")}, "ai_usage": ai_usage,
        "_ai_diagnostics": ai_diagnostics, "controls": {"dataset": dataset, "test": test, "publish": publish, "reset": reset,
        "requirement": requirement, "name": name, "signal": signal, "matcher": matcher, "terms": terms,
        "condition_choices": condition_choices,
        "classification": classification, "explanation": explanation, "enabled": enabled, "imported": imported,
        "prompt": prompt, "prompt_download": prompt_download, "defaults": defaults_view,
        "top_nav": nav, "ai_usage": ai_usage_view, "authoring_view": authoring_view, "logs_view": logs_view,
        "authoring_actions": (describe, new, download_prompt, import_button), "adopt": adopt, "ai": ai, "mappings": mappings, "confirm_reset": confirm_reset,
        "level": level, "level_name": level_name, "level_description": level_description, "migration": migration,
        "reviewed": reviewed, "status": status, "changes": changes}, "actions": {
            "test": test_policy, "publish": save, "new": edit_rule, "edit": edit_rule, "add": add_rule,
            "delete": delete_rule, "validate": validate_import, "adopt": adopt_import, "prompt": make_prompt,
            "suggest": suggest, "level": change_level}}
