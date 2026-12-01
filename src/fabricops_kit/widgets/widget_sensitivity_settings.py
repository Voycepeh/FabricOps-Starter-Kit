"""Notebook entry point for workspace sensitivity policy publishing."""

from html import escape
import json

from fabricops_kit.config.shared import (
    DEFAULT_AI_ENRICHMENT, GovernanceConfig, publish_governance_settings, read_governance_settings,
    resolve_fabric_context, resolve_sensitivity_policy, sensitivity_policy_settings, validate_ai_enrichment,
)
from fabricops_kit.data_contract.shared import assess_sensitivity_profile
from fabricops_kit.io.shared import get_spark_session
from fabricops_kit.widgets import shared
from fabricops_kit.widgets.enrichment_shared import suggest_sensitivity_rule


def widget_sensitivity_settings(*, profile_result=None, context=None) -> dict:
    """Edit, test and publish the sensitivity policy for the Governance Lakehouse.

    The package defaults work before the first publication. Select an existing
    snapshot from METADATA_DATA_PROFILED or supply a profile result directly.
    Settings start collapsed behind the top-right gear/status control, which
    shows the active settings source and saved publisher/time when available.
    Testing evaluates the candidate against that profile without AI.
    Publish stores the exact tested version and records the signed-in publisher.

    Parameters
    ----------
    profile_result : dict or pyspark.sql.Row, optional
        Existing profile evidence, such as the complete result of profile_table().
        When supplied, the widget uses it in place of the Metadata picker.
    context : dict, optional
        Fabric notebook configuration and Metadata routing.

    Returns
    -------
    dict
        Rendered widget, controls and notebook actions for testing and publishing.

    Examples
    --------
    >>> settings = widget_sensitivity_settings()

    """
    from dataclasses import replace
    from fabricops_kit.activated_pipeline.shared import metadata_records
    from fabricops_kit.data_contract.shared import assessment_profile_choices, dataset_display_name

    config, _, runtime = resolve_fabric_context(context=context)
    spark = get_spark_session(context=runtime)
    active, publication = resolve_sensitivity_policy(config, context=runtime, spark=spark)
    authoring = read_governance_settings("data_contract_widget", context=runtime, spark=spark)
    ai_config = validate_ai_enrichment((authoring["settings"] or DEFAULT_AI_ENRICHMENT) if authoring else active.ai_enrichment)
    defaults = sensitivity_policy_settings(GovernanceConfig())
    widgets = shared.require_ipywidgets()
    snapshots, labels = {}, {}
    if profile_result is None:
        snapshots = assessment_profile_choices({**runtime, "_spark_session": spark})
        labels = {
            (row.get("table_id"), str(row.get("asset_workspace_id") or "").lower(), row.get("asset_type")):
            dataset_display_name(row)
            for row in metadata_records("METADATA_DATA_CATALOGUE", context=runtime, spark_session=spark)
        }
    summary = widgets.HTML(value=shared.governance_settings_summary(
        publication, sensitivity_policy_settings(active), defaults))
    kind = widgets.Dropdown(description="Rule type", options=[("Column category", "category"), ("Dataset combination", "combination")])
    category = widgets.Text(description="Category code")
    combination = widgets.Text(description="Category codes", placeholder="payroll, institutional_identifier")
    classification = widgets.Dropdown(description="Classification", options=list(active.classification_levels))
    personal = widgets.Checkbox(description="This category contains personal data", indent=False,
        tooltip="Mark findings for this category as containing personal data.")
    sensitive = widgets.Checkbox(description="This category contains sensitive data", indent=False,
        tooltip="Mark findings for this category as sensitive, including non-personal sensitive information.")
    linkage = widgets.Checkbox(description="Apply only when these records can be linked", indent=False,
        tooltip="Require confirmed linkage before this combination changes the classification.")
    revise = widgets.Checkbox(description="Replace the existing rule for this category or combination", indent=False)
    requirement = widgets.Textarea(description="Business requirement", rows=2)
    allow_ai = widgets.Checkbox(value=active.sensitivity_assessment["ai_endpoint_approved"],
        description="Approve the Fabric AI endpoint for sensitivity rule drafting", indent=False,
        tooltip="Allows optional AI drafting; testing the policy uses the selected profile without AI.")
    ai_draft = widgets.Button(description="Suggest rule with Fabric AI",
        disabled=not (allow_ai.value and ai_config["enabled"]))
    advanced = widgets.Textarea(description="Rule JSON", rows=4)
    advanced_panel = widgets.Accordion([widgets.VBox([advanced])], selected_index=None)
    advanced_panel.set_title(0, "Review or edit rule JSON")
    dataset = widgets.Dropdown(description="Dataset", options=[("Select a profiled dataset", None), *sorted(
        (f"{labels.get(identity, identity[0])} · {identity[1]}", identity) for identity in snapshots
    )])
    profile_control = dataset if profile_result is None else widgets.HTML("<p>Using the supplied profile result.</p>")
    mappings = widgets.Textarea(description="Test column categories", placeholder="annual_pay=payroll", rows=3)
    linked = widgets.Dropdown(description="Sensitive linkage", options=[("Unknown", None), ("Yes", True), ("No", False)])
    test = widgets.Button(description="Test rule", button_style="primary")
    publish = widgets.Button(description="Publish tested policy", disabled=True)
    reset = widgets.Button(description="Reset to defaults")
    confirm_reset = widgets.Checkbox(description="Confirm restoring FabricOps defaults", indent=False)
    status = widgets.HTML()
    tested = None
    revision = publication.get("revision", 0)

    def update_controls(_change=None):
        category.layout.display = personal.layout.display = sensitive.layout.display = "" if kind.value == "category" else "none"
        combination.layout.display = linkage.layout.display = "" if kind.value == "combination" else "none"
        categories = {item.strip() for item in combination.value.split(",") if item.strip()}
        existing = (category.value.strip() in active.sensitivity_assessment["categories"] if kind.value == "category"
                    else any(set(rule["categories"]) == categories for rule in active.sensitivity_assessment["combinations"]))
        revise.layout.display = "" if existing else "none"

    def invalidate(_change=None):
        nonlocal tested
        tested = None
        publish.disabled = True
        update_controls()

    def candidate():
        if advanced.value.strip():
            draft = advanced.value
        elif kind.value == "category":
            draft = {"rule_type": "category", "category": category.value.strip(), "classification": classification.value,
                     "personal": personal.value, "sensitive": sensitive.value}
        else:
            draft = {"rule_type": "combination", "categories": [item.strip() for item in combination.value.split(",") if item.strip()],
                     "classification": classification.value, "requires_linkage": linkage.value}
        if not advanced.value.strip() and not category.value.strip() and not combination.value.strip():
            policy = active
        else:
            policy = active.with_sensitivity_rule(draft, requirement=requirement.value, replace_existing=revise.value)
        return replace(policy, sensitivity_assessment={**policy.sensitivity_assessment,
                                                       "ai_endpoint_approved": allow_ai.value})

    def test_policy():
        nonlocal tested
        invalidate()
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
        policy = candidate()
        if any(item["category"] not in policy.sensitivity_assessment["categories"] for item in definitions.values()):
            raise ValueError("Use category codes from the candidate policy.")
        evidence = profile_result
        if evidence is None:
            table_id, workspace, asset_type = dataset.value
            evidence = {
                "assessment_reference": {"table_id": table_id, "asset_type": asset_type, "asset_workspace_id": workspace},
                "activities": {"standard": {"status": "passed", "profile_snapshot_id": snapshots[dataset.value]}},
            }
        result = assess_sensitivity_profile(evidence, column_definitions=definitions,
            sensitive_linkage=linked.value, policy_override=policy, context={**runtime, "_spark_session": spark})
        if "standard_profile_unavailable" in result["limitations"] or "historical_profile" in result["limitations"]:
            raise ValueError("Refresh the selected dataset's profile before testing the policy.")
        available = {item["column_name"] for item in result["columns"] if item.get("observations", {}).get("row_count") is not None}
        if definitions.keys() - available:
            raise ValueError("Test column names must match the selected dataset profile.")
        tested = policy
        publish.disabled = False
        findings = "; ".join(item.get("code", "") for item in result["dataset_findings"])
        status.value = (f"<p>Suggested handling <b>{escape(str(result['minimum_handling_classification']))}</b>"
                        f"{' · Review required' if result['human_review_required'] else ''}</p>"
                        f"<p>{escape(findings)}</p>"
                        + shared.governance_settings_summary({"source": "candidate"}, sensitivity_policy_settings(policy), defaults))
        return result

    def save(use_defaults=False):
        nonlocal active, revision
        if use_defaults and not confirm_reset.value:
            raise ValueError("Confirm the reset before publishing defaults.")
        if not use_defaults and tested is None:
            raise ValueError("Test the candidate policy before publishing.")
        values = None if use_defaults else sensitivity_policy_settings(tested)
        saved = publish_governance_settings("sensitivity", values, expected_revision=revision, context=runtime, spark=spark)
        active = replace(active, sensitivity_rules={}, **(defaults if use_defaults else values))
        revision = saved["revision"]
        summary.value = shared.governance_settings_summary({**saved, "source": "default" if use_defaults else "published"},
                                                           sensitivity_policy_settings(active), defaults)
        update_publication({**saved, "source": "default" if use_defaults else "published"})
        confirm_reset.value = False
        invalidate()
        status.value = "<p role='status'>Policy published. Reopen current Data Contract widgets to use the new version.</p>"
        return saved

    def suggest():
        if not (active.sensitivity_assessment["ai_endpoint_approved"] and ai_config["enabled"]):
            raise ValueError("Fabric AI rule drafting requires an approved endpoint and enabled AI authoring.")
        advanced.value = suggest_sensitivity_rule(active, requirement=requirement.value, replace_existing=revise.value,
            ai_config=ai_config, spark_session=spark, usage=[], runtime_context=runtime,
            operation="sensitivity_rule_ai")
        advanced_panel.selected_index = 0

    def run(action, button):
        button.disabled = True
        try:
            action()
        except Exception as exc:
            status.value = f"<p role='alert'>{escape(str(exc))}</p>"
        finally:
            button.disabled = tested is None if button is publish else not (
                active.sensitivity_assessment["ai_endpoint_approved"] and ai_config["enabled"]
            ) if button is ai_draft else False

    for control in (kind, category, combination, classification, personal, sensitive, linkage, revise, requirement,
                    allow_ai, advanced, dataset, mappings, linked):
        control.observe(invalidate, names="value")
    for button, action in ((ai_draft, suggest), (test, test_policy), (publish, save), (reset, lambda: save(True))):
        button.on_click(lambda _, action=action, button=button: run(action, button))
    update_controls()
    settings_panel, update_publication = shared.governance_settings_panel(widgets, publication=publication, children=[
            summary, shared.form_section(widgets, title="Edit a rule", children=[requirement,
                shared.form_grid(widgets, [kind, category, combination, classification]),
                shared.form_grid(widgets, [personal, sensitive, linkage, revise, allow_ai]), ai_draft, advanced_panel]),
            shared.form_section(widgets, title="Test and publish", children=[profile_control,
                shared.form_grid(widgets, [mappings, linked]), test, status,
                shared.action_row(widgets, [publish]), confirm_reset, shared.action_row(widgets, [reset])]),
        ])
    root = shared.form_page(widgets, title="Sensitivity Settings", tone="governance",
        description="Defaults apply automatically. Open settings to review, test, or publish a sensitivity policy.",
        children=[settings_panel])
    shared.WidgetStartup("Sensitivity Settings", tone="governance").display(root)
    return {"widget": root, "controls": {"dataset": dataset, "test": test, "publish": publish, "reset": reset,
        "requirement": requirement, "category": category, "classification": classification, "mappings": mappings,
        "confirm_reset": confirm_reset, "summary": summary}, "actions": {"test": test_policy, "publish": save}}
