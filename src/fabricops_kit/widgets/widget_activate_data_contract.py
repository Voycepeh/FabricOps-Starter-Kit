"""Governance selection and conditional activation of exact physical Contracts."""
from __future__ import annotations

from fabricops_kit.config.metadata_schemas import migrate_asset_references

import hashlib
import html
import json
from uuid import uuid4

from fabricops_kit.activated_pipeline.shared import (
    agreement_definition, exact_record, manifest_digest, metadata_records,
    read_activation_history, set_table_contract_activation, validate_agreement,
)
from fabricops_kit.config.shared import resolve_fabric_context
from fabricops_kit.io.shared import get_spark_session
from fabricops_kit.widgets import shared


def widget_activate_data_contract(table_id: str | None = None, contract_id: str | None = None,
                                  contract_version: int | None = None, *,
                                  workspace_id: str | None = None, context=None) -> dict:
    """Review and activate a saved Data Contract and applicable Agreement.

    The existing selector lists readable table and file names with physical
    context. File Activation uses its exact frozen Source ID and reader settings,
    without a Table ID. Opening and reviewing never activate a dataset.

    Parameters
    ----------
    table_id, contract_id : str | None, optional
        Preselect an exact logical table and saved Contract. With no arguments,
        select from named physical tables/files and exact saved versions.
    contract_version : int | None, optional
        Exact positive saved version to preselect.
    workspace_id : str | None, optional
        Physical table workspace. With a supplied table, defaults to the current
        configured scope. Governance metadata stays in its central Lakehouse.
    context : dict | None, optional
        Configured Governance notebook context.

    Returns
    -------
    dict
        Widget, selection/review state, controls and review/activate/refresh actions.
        Opening changes no metadata. Backend mutation independently revalidates
        exact bindings, policy hashes and the reviewed current activation ID.

    Notes
    -----
    Governance owns all central metadata, so selection uses Catalogue records
    without opening Engineering workspaces. Actual Fabric permissions authorize
    writes. Confirming a saved draft freezes the reviewed revision before activation.
    Each physical activation selects one frozen Contract and at most one
    Agreement; cross-workspace execution requires effective associated terms.
    Retained revisions provide history independently of notebook promotion.

    Examples
    --------
    >>> ui = widget_activate_data_contract()
    >>> ui = widget_activate_data_contract(TABLE_ID, CONTRACT_ID, 1,
    ...     workspace_id=PHYSICAL_WORKSPACE_ID)

    """
    from fabricops_kit.pipeline.shared import resolve_catalogue_table_identity, pipeline_physical_bindings, participant_id
    from fabricops_kit.data_contract.shared import contract_file_datasets, dataset_display_name, freeze_contract, freeze_contract_record
    startup = shared.WidgetStartup("Data Contract Activation", tone="governance", reserved_height="560px")
    config, current_workspace, runtime = resolve_fabric_context(context=context)
    metadata_workspace = runtime.get("metadata_workspace_id") or current_workspace
    base = {**runtime, "config": config, "scope_workspace_id": current_workspace, "metadata_workspace_id": metadata_workspace}
    spark = get_spark_session(context=runtime)
    selected_workspace = workspace_id or (current_workspace if table_id is not None else None)
    with startup.phase("metadata_loading", "Loading datasets, saved Contracts and Governance history…"):
        catalogue = metadata_records("METADATA_DATA_CATALOGUE", context=base, spark_session=spark)
        contracts = metadata_records("METADATA_DATA_CONTRACT", context=base, spark_session=spark)
        agreements = metadata_records("METADATA_DATA_AGREEMENT", context=base, spark_session=spark)
        initial_context = {**base, "scope_workspace_id": selected_workspace or current_workspace}
        history_rows = read_activation_history(context=initial_context, spark_session=spark)
    tables = [row for row in catalogue if row.get("asset_type") == "TABLE" and row.get("is_active") is not False]
    files = contract_file_datasets(contracts, config=config, workspace_id=current_workspace)
    datasets = [*tables, *files]
    saved = [row for row in contracts if row.get("status") in {"draft", "frozen"}]
    widgets = shared.require_ipywidgets()
    workspaces = sorted({row["asset_workspace_id"] for row in datasets} | ({selected_workspace} if selected_workspace else set()))
    workspace = widgets.Dropdown(options=[("Select physical workspace", None)] + [(value, value) for value in workspaces],
        value=selected_workspace, layout=widgets.Layout(width="100%"))
    table = widgets.Dropdown(options=[], layout=widgets.Layout(width="100%"))
    contract = widgets.Dropdown(options=[], layout=widgets.Layout(width="100%"))
    agreement = widgets.Dropdown(options=[("No Agreement association", None)] + [
        (str(row["agreement_id"]) + " / " + str(row["agreement_version"]), (row["agreement_id"], row["agreement_version"]))
        for row in agreements], layout=widgets.Layout(width="100%"))
    confirm = widgets.Checkbox(description="I reviewed this exact physical Contract and Agreement selection", indent=False)
    review_button = widgets.Button(description="Review selection")
    activate_button = widgets.Button(description="Activate Contract", button_style="primary", disabled=True)
    refresh_button = widgets.Button(description="Refresh history")
    report, history = widgets.HTML(), widgets.HTML()
    state = {"review": None, "result": None, "destination": None, "history": history_rows, "changing": False}
    result = {}
    def routed():
        if not workspace.value:
            raise ValueError("Select the physical table workspace.")
        return {**base, "scope_workspace_id": workspace.value}
    def invalidate(_event=None):
        state["review"] = None
        state["result"] = None
        confirm.value = False
        activate_button.disabled = True
        activate_button.description = "Activate Contract"
    def contract_choices(_event=None):
        if state["changing"]:
            return
        invalidate()
        options = [(f'{row["contract_id"]} / v{row["contract_version"]} · {row["status"].title()}', (row["contract_id"], row["contract_version"]))
            for row in saved if participant_id(row) == table.value]
        contract.options = [("Select saved Contract/version", None)] + options
        wanted = (contract_id, contract_version)
        if wanted in [value for _label, value in options]:
            contract.value = wanted
    def table_choices(_event=None):
        state["changing"] = True
        try:
            values = {participant_id(row) for row in datasets if row["asset_workspace_id"] == workspace.value}
            if table_id is not None and workspace.value == selected_workspace:
                values.add(table_id)
            labels = {participant_id(row): dataset_display_name(row) for row in datasets}
            table.options = [("Select dataset", None)] + [(labels.get(value, value), value) for value in sorted(values)]
            if table_id in values:
                table.value = table_id
        finally:
            state["changing"] = False
        contract_choices()
    def refresh():
        state["history"] = read_activation_history(context=routed() if workspace.value else base, spark_session=spark)
        return render_history()
    def render_history():
        scoped = [row for row in state["history"] if (not workspace.value or row["asset_workspace_id"] == workspace.value)
            and (not table.value or (row.get("table_id")) == table.value)]
        history.value = "<details><summary>Contract Activation history and current state</summary><pre style='white-space:pre-wrap'>" + html.escape(json.dumps(scoped, indent=2, default=str)) + "</pre></details>"
        return scoped
    def selection_binding():
        if not table.value or not contract.value:
            raise ValueError("Select an exact dataset and saved Contract/version.")
        row = exact_record(metadata_records("METADATA_DATA_CONTRACT", context=routed(), spark_session=spark),
            table_id=table.value,
            contract_id=contract.value[0], contract_version=contract.value[1])
        if row.get("status") not in {"draft", "frozen"}:
            raise ValueError("Select a saved Draft or Frozen Data Contract.")
        if row.get("asset_type") == "FILE":
            destination = migrate_asset_references(json.loads(row["contract_payload_json"]))["source"]
        else:
            identity = resolve_catalogue_table_identity(config, current_workspace, table.value, context=base,
                spark_session=spark, physical_workspace_id=workspace.value)
            destination = pipeline_physical_bindings({table.value: identity}, config=config, workspace_id=workspace.value)[table.value]
        if str(destination["asset_workspace_id"]).casefold() != workspace.value.casefold():
            raise ValueError("Select the physical table workspace before review.")
        state["destination"] = destination
        result["destination"] = destination
        return row, destination
    def review():
        invalidate()
        row, destination = selection_binding()
        history_values = refresh()
        current = [item for item in history_values if item["status"] == "active"]
        reference = agreement.value
        terms = exact_record(metadata_records("METADATA_DATA_AGREEMENT", context=routed(), spark_session=spark),
            agreement_id=reference[0], agreement_version=reference[1]) if reference else None
        if terms:
            validate_agreement(terms)
        draft = row["status"] == "draft"
        proposed = freeze_contract_record(draft=row, audit={}) if draft else row
        state["review"] = {"workspace_id": workspace.value, "dataset_id": table.value,
            "table_id": row.get("table_id"), "asset_type": row.get("asset_type"), "contract": contract.value,
            "reference": reference, "agreement_sha256": manifest_digest(agreement_definition(terms)) if terms else None,
            "destination": destination, "payload_sha256": hashlib.sha256(proposed["contract_payload_json"].encode()).hexdigest(),
            "draft": draft,
            "expected_activation_id": current[0]["activation_id"] if current else None, "activation_id": str(uuid4())}
        report.value = "<pre style='white-space:pre-wrap;max-height:360px;overflow:auto'>" + html.escape(json.dumps(
            {"destination": destination, "contract": row, "agreement": terms, "previous_activation_id": state["review"]["expected_activation_id"]}, indent=2, default=str)) + "</pre>"
        if draft:
            report.value = "<p>Activation makes this saved revision immutable.</p>" + report.value
            activate_button.description = "Freeze and activate"
        return state["review"]
    def activate():
        reviewed = state["review"]
        if not reviewed or not confirm.value:
            raise ValueError("Review and explicitly confirm the exact saved Contract first.")
        if reviewed["draft"]:
            row, destination = selection_binding()
            draft = row["status"] == "draft"
            proposed = freeze_contract_record(draft=row, audit={}) if draft else row
            if (destination != reviewed["destination"]
                    or hashlib.sha256(proposed["contract_payload_json"].encode()).hexdigest() != reviewed["payload_sha256"]):
                invalidate()
                raise ValueError("The saved Contract changed after review. Review the selection again.")
            if draft:
                freeze_contract(draft=row, config=config, active_workspace_id=current_workspace, spark_session=spark,
                                context=routed(), metadata_workspace_id=metadata_workspace)
                report.value += "<p>The reviewed draft is now frozen. Saving activation…</p>"
        terms = reviewed["reference"]
        is_file = reviewed["destination"].get("asset_type") == "FILE"
        file_dataset = next((item for item in files if item["table_id"] == reviewed["table_id"]), {}) if is_file else {}
        file_store = file_dataset.get("store")
        state["result"] = set_table_contract_activation(reviewed["table_id"], *reviewed["contract"],
            **({"file_source": reviewed["destination"], "file_store": file_store,
                "file_configuration_workspace_id": file_dataset.get("configuration_workspace_id", reviewed["workspace_id"])} if is_file else {}),
            expected_activation_id=reviewed["expected_activation_id"], activation_id=reviewed["activation_id"], governance_confirmed=True,
            context=routed(), spark_session=spark, expected_destination=reviewed["destination"],
            expected_payload_sha256=reviewed["payload_sha256"], agreement_id=terms[0] if terms else None,
            agreement_version=terms[1] if terms else None, expected_agreement_sha256=reviewed["agreement_sha256"])
        activate_button.disabled = True
        report.value += "<p>Contract selection saved independently of notebook promotion.</p>"
        refresh()
        return state["result"]
    def run(action, button):
        button.disabled = True
        try:
            action()
        except Exception as exc:
            report.value += "<p role='alert'>" + html.escape(str(exc)) + "</p>"
        finally:
            button.disabled = False
            activate_button.disabled = not confirm.value or state["review"] is None or state["result"] is not None
    workspace.observe(table_choices, names="value")
    table.observe(contract_choices, names="value")
    contract.observe(invalidate, names="value")
    agreement.observe(invalidate, names="value")
    confirm.observe(lambda _event: setattr(activate_button, "disabled", not confirm.value or state["review"] is None or state["result"] is not None), names="value")
    for button, action in ((review_button, review), (activate_button, activate), (refresh_button, refresh)):
        button.on_click(lambda _button, action=action, button=button: run(action, button))
    table_choices()
    if table.value and contract.value:
        selection_binding()
    render_history()
    root = shared.form_page(widgets, title="Data Contract Activation", tone="governance",
        description="Review and activate a saved Contract and applicable Agreement for a physical dataset.", children=[
            widgets.HTML("<label>Physical table workspace</label>"), workspace,
            widgets.HTML("<label>Physical Table ID</label>"), table,
            widgets.HTML("<label>Saved Contract and version</label>"), contract,
            widgets.HTML("<label>Agreement governing this physical Contract selection</label>"), agreement,
            review_button, report, confirm, activate_button, refresh_button, history])
    startup.display(root)
    result.update(widget=root, state=state, destination=state["destination"], controls={"workspace": workspace, "table": table,
        "contract": contract, "agreement": agreement, "review": review_button, "confirm": confirm, "activate": activate_button},
        actions={"review": review, "activate": activate, "refresh": refresh})
    return result
