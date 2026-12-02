"""Governance authority, lineage inheritance and explicit review boundaries."""

import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fabricops_kit import GovernanceConfig
from fabricops_kit.data_contract import shared


A = {"asset_workspace_id": "physical", "table_id": "hr", "asset_type": "TABLE"}
B = {**A, "table_id": "finance"}
C = {**A, "table_id": "combined"}


def registry():
    """Provide authoritative domains independent of any sharing agreement."""
    root = {"format_version": 1, "administrators": ["governor"],
        "memberships": {"hr": ["alice"], "finance": ["bob"], "it": ["carol"]},
        "domains": {"HR": "hr", "Finance": "finance", "IT": "it"},
        "assignments": {}, "agreements": {}, "guidance": {}}
    empty = shared.resolve_dataset_steward(A, registry=root, lineage=[])["lineage_fingerprint"]
    for asset, domain, owner in ((A, "HR", "hr"), (B, "Finance", "finance")):
        root["assignments"][shared.stewardship_asset_key(asset)] = {
            "domain": domain, "steward_id": owner, "lineage_fingerprint": empty}
    return root


def dependency(source=A, target=C, **updates):
    """Represent real published column-lineage facts, not activity participation."""
    return {"lineage_version": 1, "record_type": "COLUMN_DEPENDENCY", "publication_status": "published",
        "run_id": "run-1", "coverage": "complete", "_committed_at": "2026-12-01T00:00:00",
        **{"source_" + key: value for key, value in source.items()},
        **{"target_" + key: value for key, value in target.items()},
        "source_column_name": "id", "target_column_name": "id", "dependency_type": "VALUE", **updates}


def test_stewardship_exists_without_a_sharing_agreement():
    """Direct ownership is meaningful before any sharing contract exists."""
    result = shared.resolve_dataset_steward(A, registry=registry(), lineage=[])
    assert result["status"] == "resolved" and result["steward_id"] == "hr"
    assert result["source"] == "explicit"


def test_single_steward_inherits_through_multiple_lineage_hops():
    """Same-owner transformations retain domain authority transitively."""
    result = shared.resolve_dataset_steward(B, registry={**registry(), "assignments": {
        shared.stewardship_asset_key(A): registry()["assignments"][shared.stewardship_asset_key(A)]}},
        lineage=[dependency(A, C), dependency(C, B)])
    assert (result["status"], result["steward_id"], result["domain"]) == ("resolved", "hr", "HR")


def test_mixed_stewards_do_not_guess_the_biggest_beneficiary():
    """HR plus Finance needs an explicit accountability decision."""
    result = shared.resolve_dataset_steward(C, registry=registry(), lineage=[dependency(A), dependency(B)])
    assert result["status"] == "conflict" and result["contributors"] == ["finance", "hr"]
    assert len(result["contributions"]) == 2 and "steward_id" not in result


@pytest.mark.parametrize("extra", [
    {"coverage": "partial"}, {"record_type": "CAPTURE_GAP", "source_table_id": None},
])
def test_incomplete_lineage_cannot_grant_inherited_authority(extra):
    """A known upstream owner does not fill gaps in dependency capture."""
    result = shared.resolve_dataset_steward(C, registry=registry(), lineage=[dependency(**extra)])
    assert result["status"] != "resolved"


def test_unpublished_and_legacy_activity_rows_never_assign_ownership():
    """Failed writes and pre-lineage observations are not ownership evidence."""
    for updates in ({"publication_status": "failed"}, {"lineage_version": None}):
        assert shared.resolve_dataset_steward(C, registry=registry(), lineage=[dependency(**updates)])["status"] == "unresolved"


def test_latest_run_replaces_old_dependencies():
    """A removed Finance source must not keep governing a later HR-only output."""
    lineage = [dependency(B), dependency(A, run_id="run-2", _committed_at="2026-12-02T00:00:00")]
    result = shared.resolve_dataset_steward(C, registry=registry(), lineage=lineage)
    assert result["status"] == "resolved" and result["steward_id"] == "hr"


def test_approved_assignment_is_flagged_when_sources_change():
    """Lineage changes never silently reassign the accountable steward."""
    root = registry()
    before = shared.resolve_dataset_steward(C, registry=root, lineage=[dependency(A)])
    root["assignments"][shared.stewardship_asset_key(C)] = {
        "domain": "IT", "steward_id": "it", "lineage_fingerprint": before["lineage_fingerprint"]}
    result = shared.resolve_dataset_steward(C, registry=root, lineage=[dependency(A), dependency(B)])
    assert result["status"] == "review_required" and result["steward_id"] == "it"


def test_lineage_cycle_fails_closed():
    """Cycles without explicit source authority cannot manufacture an owner."""
    root = registry()
    root["assignments"] = {}
    assert shared.resolve_dataset_steward(A, registry=root, lineage=[dependency(A, B), dependency(B, A)])["status"] == "unresolved"


@pytest.fixture
def governed(monkeypatch):
    """Use real Governance decisions with in-memory physical services."""
    state = {"registry": registry(), "revision": 1, "actor": "governor", "lineage": [dependency(A), dependency(B)]}
    def read(**_):
        return deepcopy(state["registry"]), {"revision": state["revision"]}
    def publish(key, values, *, expected_revision, **_):
        assert key == shared.STEWARDSHIP_SETTINGS_KEY and expected_revision == state["revision"]
        assert "assignments" not in values and "agreements" not in values
        state.update(registry={**deepcopy(values), "assignments": state["registry"]["assignments"],
            "agreements": state["registry"]["agreements"]}, revision=state["revision"] + 1)
        return {"revision": state["revision"], "settings": values}
    def commit(table, row, *, expected, **_):
        if table == "METADATA_DATA_OWNERSHIP":
            state["registry"]["assignments"][shared.stewardship_asset_key(row)] = {
                **json.loads(row["ownership_json"]), "steward_id": row["steward_id"], "_record": deepcopy(row)}
        else:
            decision = json.loads(row["ownership_json"])
            state["registry"]["agreements"][row["agreement_id"]] = {
                **decision, "agreement_version": row["agreement_version"], "_record": deepcopy(row)}
            if decision["status"] == "approved":
                state["registry"]["assignments"][shared.stewardship_asset_key(decision["asset"])] = {
                    **{key: decision[key] for key in ("domain", "steward_id", "lineage_fingerprint", "rationale", "self_source_owner")},
                    "agreement_id": row["agreement_id"], "_record": deepcopy(row)}
        return row
    monkeypatch.setattr(shared, "commit_stewardship_record", commit)
    monkeypatch.setattr(shared, "stewardship_registry", read)
    monkeypatch.setattr(shared, "stewardship_actor", lambda: state["actor"])
    monkeypatch.setattr(shared, "active_registered_stewards", lambda **_: {"hr", "finance", "it"})
    monkeypatch.setattr(shared, "stewardship_lineage", lambda **_: state["lineage"])
    monkeypatch.setattr("fabricops_kit.config.shared.publish_governance_settings", publish)
    return state


def change(state, action, **values):
    """Run the mutation seam, retaining its permission and concurrency checks."""
    return shared.publish_stewardship_change(action, values, expected_revision=state["revision"], context={}, spark_session=Mock())


def test_agreement_requires_each_party_then_assigns_final_it_steward(governed):
    """Contributors retain responsibility while IT becomes accountable for the result."""
    change(governed, "propose_agreement", asset=C, domain="IT", rationale="IT owns the cross-domain reporting service.",
        responsibilities="HR and Finance retain source restrictions and source quality responsibility.")
    agreement_id = next(iter(governed["registry"]["agreements"]))
    with pytest.raises(PermissionError):
        change(governed, "approve_agreement", agreement_id=agreement_id, confirmed=True, steward_id="hr")
    for actor, steward in (("alice", "hr"), ("bob", "finance")):
        governed["actor"] = actor
        change(governed, "approve_agreement", agreement_id=agreement_id, confirmed=True, steward_id=steward)
        assert shared.stewardship_asset_key(C) not in governed["registry"]["assignments"]
    governed["actor"] = "carol"
    change(governed, "approve_agreement", agreement_id=agreement_id, confirmed=True, steward_id="it")
    result = shared.resolve_dataset_steward(C, registry=governed["registry"], lineage=governed["lineage"])
    assert result["status"] == "resolved" and result["steward_id"] == "it"
    assert result["contributors"] == ["finance", "hr"] and result["agreement_id"] == agreement_id


def test_manual_assignment_cannot_bypass_multi_steward_agreement(governed):
    """Central Governance must obtain contributor approval for a mixed dataset."""
    with pytest.raises(ValueError, match="Agreement"):
        change(governed, "assign", asset=C, domain="IT", rationale="Reporting")


def test_stale_agreement_and_stale_editor_are_rejected(governed):
    """Never approve a different set of source contributions after review."""
    change(governed, "propose_agreement", asset=C, domain="IT", rationale="Reporting", responsibilities="Keep source restrictions")
    identity = next(iter(governed["registry"]["agreements"]))
    governed.update(actor="alice", lineage=[dependency(A)])
    with pytest.raises(ValueError, match="changed"):
        change(governed, "approve_agreement", agreement_id=identity, confirmed=True, steward_id="hr")
    with pytest.raises(ValueError, match="changed"):
        shared.publish_stewardship_change("bootstrap", {}, expected_revision=0, context={}, spark_session=Mock())


@pytest.mark.parametrize("gap", [
    {"record_type": "CAPTURE_GAP", "source_table_id": None, "coverage": "unknown"},
    {"record_type": "OUTPUT", "coverage": "partial"},
])
def test_new_coverage_gaps_invalidate_pending_and_existing_approvals(governed, gap):
    """Missing source identities and output coverage must both invalidate ownership."""
    change(governed, "propose_agreement", asset=C, domain="IT", rationale="Reporting", responsibilities="Keep source restrictions")
    identity = next(iter(governed["registry"]["agreements"]))
    before = shared.resolve_dataset_steward(C, registry=governed["registry"], lineage=governed["lineage"])
    governed["lineage"].append(dependency(**gap))
    governed["actor"] = "alice"
    with pytest.raises(ValueError, match="incomplete"):
        change(governed, "approve_agreement", agreement_id=identity, confirmed=True, steward_id="hr")
    assert governed["registry"]["agreements"][identity]["approvals"] == {}
    governed["registry"]["assignments"][shared.stewardship_asset_key(C)] = {
        "domain": "IT", "steward_id": "it", "lineage_fingerprint": before["lineage_fingerprint"]}
    current = shared.resolve_dataset_steward(C, registry=governed["registry"], lineage=governed["lineage"])
    assert current["lineage_fingerprint"] != before["lineage_fingerprint"]
    assert current["status"] == "review_required" and not current["lineage_complete"]
    # Even a manually assigned matching fingerprint cannot authorize incomplete coverage.
    governed["registry"]["assignments"][shared.stewardship_asset_key(C)]["lineage_fingerprint"] = current["lineage_fingerprint"]
    assert shared.resolve_dataset_steward(C, registry=governed["registry"], lineage=governed["lineage"])["status"] == "review_required"


def test_changed_final_domain_steward_invalidates_pending_agreement(governed, monkeypatch):
    """An active former owner cannot approve on behalf of a reassigned domain."""
    change(governed, "propose_agreement", asset=C, domain="IT", rationale="Reporting", responsibilities="Keep source restrictions")
    identity = next(iter(governed["registry"]["agreements"]))
    governed["actor"] = "alice"
    change(governed, "approve_agreement", agreement_id=identity, confirmed=True, steward_id="hr")
    governed["actor"] = "governor"
    monkeypatch.setattr(shared, "resolve_fabric_context", lambda **_: ({}, "gov", {}))
    monkeypatch.setattr(shared, "read_lakehouse_table", lambda *a, **k: [{"steward_id": "new-it", "is_active": True}])
    change(governed, "domain", domain="IT", steward_id="new-it", principals=["dave"])
    for actor, steward in (("bob", "finance"), ("carol", "it")):
        governed["actor"] = actor
        with pytest.raises(ValueError, match="final domain steward changed"):
            change(governed, "approve_agreement", agreement_id=identity, confirmed=True, steward_id=steward)
    assert governed["registry"]["agreements"][identity]["status"] == "proposed"
    assert shared.stewardship_asset_key(C) not in governed["registry"]["assignments"]


@pytest.mark.parametrize("domain, final_steward", [("IT", "it"), ("HR", "hr")])
def test_self_read_can_be_reviewed_without_losing_prior_target_owner(governed, domain, final_steward):
    """Three-party review can retain or replace the owner of a read-modify-write target."""
    before = shared.resolve_dataset_steward(C, registry=governed["registry"], lineage=governed["lineage"])
    governed["registry"]["assignments"][shared.stewardship_asset_key(C)] = {
        "domain": "IT", "steward_id": "it", "lineage_fingerprint": before["lineage_fingerprint"]}
    governed["lineage"].append(dependency(C))
    current = shared.resolve_dataset_steward(C, registry=governed["registry"], lineage=governed["lineage"])
    assert current["status"] == "review_required" and current["lineage_complete"]
    assert current["contributors"] == ["finance", "hr", "it"]
    change(governed, "propose_agreement", asset=C, domain=domain, rationale="Reviewed target ownership", responsibilities="Keep prior target and source restrictions")
    identity = next(iter(governed["registry"]["agreements"]))
    for actor, steward in (("alice", "hr"), ("bob", "finance"), ("carol", "it")):
        governed["actor"] = actor
        change(governed, "approve_agreement", agreement_id=identity, confirmed=True, steward_id=steward)
    current = shared.resolve_dataset_steward(C, registry=governed["registry"], lineage=governed["lineage"])
    assert current["status"] == "resolved" and current["steward_id"] == final_steward
    assert current["self_source_owner"]["steward_id"] == "it"
    # The next publication reads the newly assigned target, not its older owner.
    governed["lineage"] = [dependency(source, run_id="run-2", _committed_at="2026-12-02T00:00:00") for source in (A, B, C)]
    current = shared.resolve_dataset_steward(C, registry=governed["registry"], lineage=governed["lineage"])
    assert current["self_source_owner"]["steward_id"] == final_steward
    assert current["lineage_complete"]


@pytest.mark.parametrize("owner", [None, "inactive"])
def test_self_read_cannot_invent_or_reactivate_an_owner(owner):
    """Only an active retained explicit assignment can anchor a self-read."""
    root = registry()
    if owner:
        root["assignments"][shared.stewardship_asset_key(C)] = {
            "domain": "IT", "steward_id": owner, "lineage_fingerprint": "old"}
    result = shared.resolve_dataset_steward(C, registry=root, lineage=[dependency(C)])
    assert result["status"] != "resolved" and not result["lineage_complete"]


def test_engineer_and_wrong_domain_cannot_publish_guidance(governed):
    """Permissions are checked at publication even if a hidden button is invoked."""
    for actor in ("engineer", "bob"):
        governed["actor"] = actor
        with pytest.raises(PermissionError):
            change(governed, "guidance", domain="HR", items=[], review_confirmed=True, review_rationale="Reviewed")


def test_reviewed_guidance_is_versioned_and_duplicates_are_rejected(governed):
    """One consolidated guidance set replaces the previous set in a retained revision."""
    governed["actor"] = "alice"
    item = {"id": "context", "guidance": "Check identifier linkage in context.", "rationale": "IDs differ by use."}
    with pytest.raises(ValueError, match="duplicate"):
        change(governed, "guidance", domain="HR", items=[item, item], review_confirmed=True, review_rationale="Reviewed")
    change(governed, "guidance", domain="HR", items=[item], review_confirmed=True, review_rationale="Reviewed all teaching cases")
    change(governed, "guidance", domain="HR", items=[], review_confirmed=True, review_rationale="Retire this contextual lesson")
    assert governed["registry"]["guidance"]["HR"]["version"] == 2


def test_actor_does_not_accept_notebook_context_impersonation(monkeypatch):
    """An absent live Fabric identity cannot be replaced by a context dictionary."""
    from fabricops_kit.config import shared as config
    monkeypatch.setattr(config, "_get_fabric_runtime_context", lambda: (None, "offline"))
    monkeypatch.setattr(config, "get_default_fabric_context", lambda: {"user_id": "governor"})
    with pytest.raises(PermissionError):
        shared.stewardship_actor()


@pytest.fixture
def review_runtime(monkeypatch):
    """Use the real review validator and append function with storage-only substitutions."""
    from fabricops_kit.activated_pipeline import shared as activation
    policy = GovernanceConfig()
    state = {"rows": []}
    monkeypatch.setattr(shared, "require_dataset_steward", lambda *a, **k: {"steward_id": "hr", "domain": "HR"})
    monkeypatch.setattr(shared, "stewardship_registry", lambda **_: (registry(), {"revision": 1}))
    monkeypatch.setattr(shared, "stewardship_actor", lambda: "alice")
    monkeypatch.setattr(shared, "resolve_sensitivity_policy", lambda *a, **k: (policy, {"source": "default"}))
    monkeypatch.setattr(shared, "resolve_fabric_context", lambda **_: ({}, "gov", {}))
    monkeypatch.setattr("fabricops_kit.config.audit.build_runtime_audit_fields", lambda **_: {})
    def append(table, mutation, **_):
        assert table == "METADATA_SENSITIVITY_FEEDBACK"
        state["rows"], result = mutation(state["rows"])
        return result
    monkeypatch.setattr(activation, "mutate_metadata", append)
    state["assessment"] = {"ai_status": "completed", "asset": A, "stewardship_revision": 1,
        "policy_fingerprint": shared.sensitivity_policy_fingerprint(policy), "scope": {"kind": "full_table"},
        "columns": [{"column_name": "identifier", "ai_suggested_classification": "Restricted", "rationale": "Context matters."}],
        "ai_dataset_classification": "Confidential", "dataset_rationale": "Review the combination.",
        "prompt_identity": {"sha256": "prompt-hash", "version": 2}, "guidance_version": 3, "model": "gpt-5.1",
        "raw_sample_rows": [{"identifier": "DO_NOT_PERSIST_SAMPLE"}]}
    state["decisions"] = {"dataset": {"classification": "Confidential", "rationale": ""},
        "column:identifier": {"classification": "Restricted", "rationale": ""}}
    return state


def test_review_requires_override_rationale_and_preserves_provenance(review_runtime):
    """Explicit feedback stores decisions, version provenance and no raw sample dictionaries."""
    state = review_runtime
    state["decisions"]["column:identifier"]["classification"] = "Confidential"
    arguments = {"context": {"config": {}}, "spark_session": Mock(), "review_id": "00000000-0000-0000-0000-000000000001"}
    with pytest.raises(ValueError, match="rationale"):
        shared.save_sensitivity_review(state["assessment"], state["decisions"], **arguments)
    assert state["rows"] == []
    state["decisions"]["column:identifier"]["rationale"] = "These identifiers link directly to named individuals."
    shared.save_sensitivity_review(state["assessment"], state["decisions"], **arguments)
    shared.save_sensitivity_review(state["assessment"], state["decisions"], **arguments)
    assert len(state["rows"]) == 1
    saved = json.loads(state["rows"][0]["review_json"])
    assert saved["prompt"]["sha256"] == "prompt-hash" and saved["guidance_version"] == 3
    assert "DO_NOT_PERSIST_SAMPLE" not in json.dumps(state["rows"])
    assert saved["decisions"] == state["decisions"]


def test_changed_policy_or_incomplete_ai_cannot_save_a_review(review_runtime):
    """Saved feedback must describe the exact policy and a completed assessment."""
    state = review_runtime
    for updates in ({"ai_status": "provider_unavailable"}, {"stewardship_revision": 0}, {"policy_fingerprint": "old"}):
        with pytest.raises(ValueError):
            shared.save_sensitivity_review({**state["assessment"], **updates}, state["decisions"],
                context={"config": {}}, spark_session=Mock(), review_id="00000000-0000-0000-0000-000000000001")
    assert not state["rows"]


def test_data_contract_review_controls_save_before_staging_and_invalidate_edits(review_runtime, monkeypatch):
    """Exercise native widget callbacks while keeping Governance persistence separate from staging."""
    import ipywidgets as widgets
    from fabricops_kit.widgets import shared as ui
    state = review_runtime
    staged = []
    editor = ui.sensitivity_review_editor(widgets, state["assessment"], context={"config": {}}, spark=Mock(), stage=staged.append)
    assert not state["rows"] and not staged and editor["stage"].disabled
    control = editor["editors"]["column:identifier"]
    assert control["classification"].value == "Restricted"
    assert control["rationale"].layout.display == "none"
    control["classification"].value = "Confidential"
    assert control["rationale"].layout.display == ""
    editor["save"].click()
    assert not state["rows"] and "rationale" in editor["status"].value
    control["rationale"].value = "The identifier links to named individuals."
    editor["save"].click()
    assert len(state["rows"]) == 1 and not staged and not editor["stage"].disabled
    editor["save"].click()
    assert len(state["rows"]) == 1  # Repeated unchanged saves reuse the same review identity.
    editor["stage"].click()
    assert staged[0]["column:identifier"]["classification"] == "Confidential"
    control["rationale"].value = "Updated context"
    assert editor["stage"].disabled
    control["classification"].value = "Restricted"
    assert control["rationale"].layout.display == "none"
    assert control["rationale"].value == "Updated context"


def test_review_controls_are_read_only_for_engineering_identity(review_runtime, monkeypatch):
    """A renderable assessment does not grant review permissions."""
    import ipywidgets as widgets
    from fabricops_kit.widgets import shared as ui
    monkeypatch.setattr(shared, "require_dataset_steward", Mock(side_effect=PermissionError("Wrong scope")))
    editor = ui.sensitivity_review_editor(widgets, review_runtime["assessment"], context={"config": {}}, spark=Mock(), stage=Mock())
    assert editor["save"].disabled and editor["stage"].disabled
    assert all(control.disabled for row in editor["editors"].values() for control in row.values())


@pytest.mark.parametrize("active", [True, False])
def test_review_permission_checks_current_steward_registration(monkeypatch, active):
    """Disabling a registered steward prevents approval even if membership remains published."""
    monkeypatch.setattr(shared, "dataset_stewardship", lambda *a, **k: {
        "status": "resolved", "steward_id": "hr", "domain": "HR", "registry_revision": 1})
    monkeypatch.setattr(shared, "stewardship_registry", lambda **_: (registry(), {"revision": 1}))
    monkeypatch.setattr(shared, "resolve_fabric_context", lambda **_: ({}, "gov", {}))
    monkeypatch.setattr(shared, "read_lakehouse_table", lambda *a, **k: [{"steward_id": "hr", "is_active": active}])
    monkeypatch.setattr(shared, "stewardship_actor", lambda: "alice")
    if active:
        assert shared.require_dataset_steward(A, context={}, spark_session=Mock())["steward_id"] == "hr"
    else:
        with pytest.raises(ValueError, match="inactive"):
            shared.require_dataset_steward(A, context={}, spark_session=Mock())


def test_review_cannot_discard_inherited_or_included_protection(review_runtime):
    """AI-only suggestions do not bypass mandatory handling or compilation requirements."""
    state = review_runtime
    state["assessment"]["columns"][0]["inherited_handling_classification"] = "Confidential"
    arguments = {"context": {"config": {}}, "spark_session": Mock(), "review_id": "00000000-0000-0000-0000-000000000001"}
    with pytest.raises(ValueError, match="inherited"):
        shared.save_sensitivity_review(state["assessment"], state["decisions"], **arguments)
    state["decisions"]["column:identifier"] = {"classification": "Confidential", "rationale": "Retain upstream protection."}
    state["decisions"]["dataset"] = {"classification": "Unclassified", "rationale": "Release requested."}
    with pytest.raises(ValueError, match="highest included"):
        shared.save_sensitivity_review(state["assessment"], state["decisions"], **arguments)
    assert not state["rows"]


def test_ai_guidance_uses_only_saved_domain_feedback_and_does_not_publish(monkeypatch, spark_session):
    """Guidance generation excludes other domains and cannot change the published registry."""
    from datetime import datetime
    from fabricops_kit.config import shared as config
    root = registry()
    root["guidance"]["HR"] = {"version": 1, "items": [{"id": "linkage", "guidance": "Check linkage.", "rationale": "Context matters."}]}
    before = deepcopy(root)
    policy = GovernanceConfig(ai_enrichment={"enabled": True}, sensitivity_assessment={
        "ai_endpoint_approved": True, "ai_allow_descriptions": True})
    monkeypatch.setattr(shared, "stewardship_registry", lambda **_: (root, {"revision": 1}))
    monkeypatch.setattr(shared, "stewardship_actor", lambda: "alice")
    monkeypatch.setattr(shared, "resolve_fabric_context", lambda **_: ({}, "gov", {}))
    monkeypatch.setattr(shared, "resolve_sensitivity_policy", lambda *a, **k: (policy, {"source": "published"}))
    monkeypatch.setattr(shared, "read_governance_settings", lambda *a, **k: None)
    reviews = spark_session.createDataFrame([
        ("HR", "hr-review", json.dumps({"decisions": {"identifier": "Restricted"}}), datetime(2026, 12, 1)),
        ("Finance", "finance-review", json.dumps({"rationale": "OTHER_DOMAIN_SENTINEL"}), datetime(2026, 12, 1)),
    ], "domain string, review_id string, review_json string, _committed_at timestamp")
    monkeypatch.setattr(shared, "read_lakehouse_table", lambda name, **k: [{"steward_id": "hr", "is_active": True}] if name == "METADATA_DATA_STEWARD" else reviews)
    provider = Mock(return_value=json.dumps({"items": root["guidance"]["HR"]["items"], "conflicts": [],
        "summary": "Existing guidance covers this correction; avoid a duplicate lesson."}))
    publication = Mock()
    monkeypatch.setattr(shared, "invoke_fabric_ai", provider)
    monkeypatch.setattr(config, "publish_governance_settings", publication)
    proposal = shared.suggest_steward_guidance("HR", "Consider this correction", context={}, spark_session=spark_session)
    assert proposal["review_ids"] == ["hr-review"] and proposal["registry_revision"] == 1
    assert "OTHER_DOMAIN_SENTINEL" not in provider.call_args.args[0]
    assert "Check linkage." in provider.call_args.args[0]
    assert root == before
    publication.assert_not_called()


def test_inactive_steward_cannot_publish_guidance_or_approve_agreements(governed, monkeypatch):
    """Retained membership cannot reactivate a steward whose registration was disabled."""
    monkeypatch.setattr(shared, "active_registered_stewards", lambda **_: {"finance", "it"})
    change(governed, "propose_agreement", asset=C, domain="IT", rationale="Reporting", responsibilities="Keep source restrictions")
    agreement = next(iter(governed["registry"]["agreements"]))
    governed["actor"] = "alice"
    with pytest.raises(PermissionError, match="inactive"):
        change(governed, "approve_agreement", agreement_id=agreement, steward_id="hr", confirmed=True)
    with pytest.raises(PermissionError, match="inactive"):
        change(governed, "guidance", domain="HR", items=[], review_confirmed=True, review_rationale="Reviewed")


def test_stewardship_refresh_loads_new_people_and_handles_inactive_domain_owner(monkeypatch):
    """New steward intake becomes selectable on refresh without reopening the notebook widget."""
    import ipywidgets as widgets
    from fabricops_kit.widgets import shared as ui
    root = registry()
    people = []
    monkeypatch.setattr(ui.config_shared, "resolve_fabric_context", lambda **_: ({}, "gov", {}))
    monkeypatch.setattr(ui, "list_data_stewards", lambda *a, **k: list(people))
    monkeypatch.setattr(shared, "stewardship_registry", lambda **_: (root, {"revision": 1}))
    editor = ui.stewardship_editor(widgets, context={"config": {}}, spark=Mock())
    assert "hr" not in {value for _, value in editor["steward"].options}
    people.append({"steward_id": "hr", "steward_name": "Domain steward"})
    people.append({"steward_id": "finance", "steward_name": "Domain steward"})
    editor["controls"]["refresh"].click()
    assert "hr" in {value for _, value in editor["steward"].options}
    editor["domain"].value = "HR"
    assert editor["steward"].value == "hr"
    people.clear()
    editor["controls"]["refresh"].click()
    editor["domain"].value = "Finance"
    editor["domain"].value = "HR"
    assert editor["steward"].value == "" and editor["principals"].value == "alice"


def test_review_rejects_changed_ownership_without_a_domain_settings_revision(review_runtime):
    """Dataset transfers are Metadata decisions independent of prompt-settings revisions."""
    state = review_runtime
    state["assessment"]["stewardship"] = {"steward_id": "it", "domain": "IT"}
    with pytest.raises(ValueError, match="ownership or lineage changed"):
        shared.save_sensitivity_review(state["assessment"], state["decisions"], context={"config": {}},
            spark_session=Mock(), review_id="00000000-0000-0000-0000-000000000001")
    assert not state["rows"]
