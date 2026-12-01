"""Published governance settings and the standalone sensitivity workflow."""

import importlib
import sys
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fabricops_kit import GovernanceConfig
from fabricops_kit.data_contract.shared import assess_sensitivity_profile
from fabricops_kit.config import shared as config


def test_metadata_picker_uses_latest_exact_snapshot_per_physical_asset(monkeypatch, spark_session):
    """Select profile snapshots in Spark and load the one explicitly chosen."""
    from fabricops_kit.data_contract import shared as contracts

    frame = spark_session.createDataFrame([
        ("staff", "PROD", "TABLE", "old", datetime(2026, 11, 1), "old_fee"),
        ("staff", "prod", "TABLE", "current", datetime(2026, 11, 2), "fee"),
        ("staff", "dev", "TABLE", "dev-profile", datetime(2026, 11, 1), "dev_fee"),
        ("unprofiled", "prod", "TABLE", None, datetime(2026, 11, 2), "value"),
    ], "table_id string, asset_workspace_id string, asset_type string, profile_snapshot_id string, "
       "_committed_at timestamp, column_name string")
    monkeypatch.setattr(contracts, "_assessment_frame", lambda table, _: frame)
    choices = contracts.assessment_profile_choices({})
    assert choices == {("staff", "prod", "TABLE"): "current", ("staff", "dev", "TABLE"): "dev-profile"}

    profile, scope, _, _, limitations = contracts.assessment_profile_evidence({
        "assessment_reference": {"table_id": "staff", "asset_workspace_id": "prod", "asset_type": "TABLE"},
        "activities": {"standard": {"status": "passed", "profile_snapshot_id": choices[("staff", "prod", "TABLE")]}},
    }, {"config": {}})
    assert list(profile) == ["fee"]
    assert scope["profile_snapshot_id"] == "current"
    assert "historical_profile" not in limitations


def test_published_policy_takes_precedence_with_an_explicit_reset(monkeypatch):
    """Use one resolved policy for existing profiles and preserve one-call overrides."""
    legacy = GovernanceConfig(sensitivity_assessment={
        "categories": {"internal_budget": {"classification": "Confidential"}},
    })
    configured = {"governance_config": legacy}
    context = {"config": configured, "scope_workspace_id": "gov"}
    profile = {"profile_scope": "full_table", "profile": [{"COLUMN_NAME": "amount", "DATA_TYPE": "int"}]}
    definitions = {"amount": {"category": "internal_budget"}}
    state = {"row": None}
    read = Mock(side_effect=lambda *_, **__: state["row"])
    monkeypatch.setattr(config, "read_governance_settings", read)

    def run(**kwargs):
        return assess_sensitivity_profile(profile, column_definitions=definitions, context=context, **kwargs)

    assert run()["classification"] == "Confidential"
    assert run()["policy_source"] == "notebook"
    state["row"] = {"revision": 2, "settings": config.sensitivity_policy_settings(GovernanceConfig())}
    assert run()["classification"] is None
    assert run()["policy_version"] == 2
    state["row"] = {"revision": 3, "settings": None}
    assert run()["classification"] is None
    assert run()["policy_source"] == "default"
    calls = read.call_count
    assert run(policy_override=legacy)["classification"] == "Confidential"
    assert read.call_count == calls


def test_policy_store_failure_propagates_instead_of_using_defaults(monkeypatch):
    """Only missing settings can fall back to the established policy."""
    monkeypatch.setattr(config, "read_governance_settings", Mock(side_effect=PermissionError("access denied")))
    with pytest.raises(PermissionError, match="access denied"):
        config.resolve_sensitivity_policy(GovernanceConfig(), context={})


def test_stale_settings_publication_cannot_write(monkeypatch):
    """Reject the second publisher working from the same old revision."""
    from fabricops_kit.config import audit
    from fabricops_kit.io import shared as io

    monkeypatch.setattr(config, "_governance_settings_path", lambda _: "/tmp/governance/settings")
    monkeypatch.setattr(config, "_current_governance_settings", lambda *args, **kwargs: {"revision": 2, "publication_id": "earlier"})
    monkeypatch.setattr(audit, "build_runtime_audit_fields", lambda **_: {"_committed_by": "editor", "_committed_at": None})
    monkeypatch.setattr(io, "retry_delta_metadata", lambda action: action())
    create, open_table = Mock(), Mock()
    monkeypatch.setattr(io, "write_delta_path", create)
    monkeypatch.setitem(sys.modules, "delta.tables", SimpleNamespace(DeltaTable=SimpleNamespace(forPath=open_table)))
    with pytest.raises(ValueError, match="changed after this editor opened"):
        config.publish_governance_settings("sensitivity", {}, expected_revision=1,
            context={"config": {}, "scope_workspace_id": "gov"}, spark=Mock())
    create.assert_not_called()
    open_table.assert_not_called()


@pytest.mark.parametrize("settings", [{"roles": ["Owner"]}, None])
@pytest.mark.parametrize("existing_other_key", [False, True])
@pytest.mark.parametrize("outcome", ["success", "competing_publisher", "wrong_isolation"])
def test_settings_initialization_and_reset_use_configured_path(monkeypatch, settings, existing_other_key, outcome):
    """First publication and reset avoid the Fabric catalog and preserve other settings."""
    from fabricops_kit.config import audit
    from fabricops_kit.io import shared as io
    import json

    path = "/configured/metadata/misc/GOVERNANCE_WIDGET_SETTINGS"
    records = [{"settings_key": "other", "revision": 1, "publication_id": "existing"}] if existing_other_key else []
    initialized = existing_other_key
    spark = Mock()
    spark.sql.side_effect = RuntimeError("[SCHEMA_NOT_FOUND] spark_catalog.k")
    spark.createDataFrame.side_effect = lambda rows, schema: SimpleNamespace(alias=lambda _: rows)
    monkeypatch.setattr(config, "_governance_settings_path", lambda _: path)
    monkeypatch.setattr(audit, "build_runtime_audit_fields", lambda **_: {
        "_committed_by": "governance-author", "_committed_at": datetime(2026, 12, 1),
    })
    monkeypatch.setattr(io, "retry_delta_metadata", lambda action: action())

    def current(key, **kwargs):
        assert kwargs["path"] == path
        matches = [row for row in records if row["settings_key"] == key]
        return max(matches, key=lambda row: row["revision"]) if matches else None

    def initialize(frame, target, *, mode, options):
        nonlocal initialized
        assert target == path and mode == "ignore"
        assert options == {"delta.isolationLevel": "Serializable"}
        assert frame.alias("unused") == []
        initialized = True

    def insert(rows):
        def execute():
            for values in rows:
                row = dict(zip(("settings_key", "revision", "publication_id", "settings_json", "published_by", "published_at"), values))
                row["settings"] = json.loads(row["settings_json"]) if row["settings_json"] is not None else None
                if outcome == "competing_publisher":
                    row["publication_id"] = "another-publisher-won"
                if not any(old["settings_key"] == row["settings_key"] and old["revision"] == row["revision"] for old in records):
                    records.append(row)
        return SimpleNamespace(whenNotMatchedInsertAll=lambda: SimpleNamespace(execute=execute))

    table = Mock()
    table.detail.return_value.select.return_value.first.return_value = {"properties": {
        "delta.isolationLevel": "WriteSerializable" if outcome == "wrong_isolation" else "Serializable",
    }}
    table.alias.return_value.merge.side_effect = lambda rows, _: insert(rows)

    def for_path(session, target):
        assert initialized and session is spark and target == path
        return table

    monkeypatch.setattr(config, "_current_governance_settings", current)
    monkeypatch.setattr(io, "write_delta_path", initialize)
    monkeypatch.setitem(sys.modules, "delta.tables", SimpleNamespace(DeltaTable=SimpleNamespace(forPath=for_path)))
    context = {"config": {}, "scope_workspace_id": "gov"}
    if outcome != "success":
        message = "Serializable Delta isolation" if outcome == "wrong_isolation" else "changed during publication"
        with pytest.raises(ValueError, match=message):
            config.publish_governance_settings("sensitivity", settings, expected_revision=0, context=context, spark=spark)
        if outcome == "wrong_isolation":
            table.alias.assert_not_called()
        spark.sql.assert_not_called()
        return
    saved = config.publish_governance_settings("sensitivity", settings, expected_revision=0, context=context, spark=spark)
    assert saved["settings"] == settings and saved["revision"] == 1
    assert saved["published_by"] == "governance-author"
    config.publish_governance_settings("sensitivity", None, expected_revision=1, context=context, spark=spark)
    assert current("sensitivity", path=path)["revision"] == 2
    with pytest.raises(ValueError, match="changed after this editor opened"):
        config.publish_governance_settings("sensitivity", {}, expected_revision=1, context=context, spark=spark)
    assert len(records) == 2 + int(existing_other_key)
    spark.sql.assert_not_called()


def test_settings_disclosure_preserves_edits_and_updates_reset_provenance(monkeypatch):
    """Settings start hidden; disclosure preserves edits and reset records the publisher."""
    import ipywidgets as widgets
    from fabricops_kit.widgets import shared

    saved = {"revision": 1, "published_by": "governance-author", "published_at": "2026-12-01"}
    publish = Mock(return_value=saved)
    monkeypatch.setattr(config, "publish_governance_settings", publish)
    panel = shared.governance_settings_editor(widgets, key="example", context={}, spark=None,
        defaults={"roles_options": ["Owner"]}, current={"roles_options": ["Owner"]},
        publication={"source": "default"}, validate=lambda value: value)
    header, body = panel.children
    toggle, provenance = header.children
    assert toggle.description == "Using defaults"
    assert body.layout.display == "none" and provenance.layout.display == "none"
    toggle.value = True
    assert body.layout.display == ""
    control = body.children[0].children[0]
    control.value = "Steward"
    assert "*" in control.description and "Unsaved change" in control.description
    toggle.value = False
    toggle.value = True
    assert control.value == "Steward"
    reset_confirm, buttons, status = body.children[-3:]
    reset = buttons.children[1]
    reset.click()
    publish.assert_not_called()
    assert "Confirm the reset" in status.value
    reset_confirm.value = True
    reset.click()
    assert publish.call_args.args == ("example", None)
    assert toggle.description == "Using defaults"
    assert "Reset by governance-author" in provenance.value
    assert "2026-12-01" in provenance.value
    assert control.value == "Owner"
    assert "*" not in control.description


@pytest.mark.parametrize("condition,missing", [("PATH_NOT_FOUND", True), ("INSUFFICIENT_PERMISSIONS", False)])
def test_read_distinguishes_missing_settings_from_permission_failure(condition, missing):
    """Fallback is available only when Spark reports the table has never existed."""
    class ReadFailure(RuntimeError):
        def getErrorClass(self):
            """Expose the Spark error condition used by settings reads."""
            return condition

    spark = Mock()
    spark.read.format.return_value.load.side_effect = ReadFailure("read failed")
    if missing:
        assert config._current_governance_settings("sensitivity", spark=spark, path="unused") is None
    else:
        with pytest.raises(ReadFailure):
            config._current_governance_settings("sensitivity", spark=spark, path="unused")


def test_changed_field_labels_show_saved_publisher_and_distinguish_unsaved_edits(monkeypatch):
    """Place publication attribution beside the actual edited field instead of a diff view."""
    import ipywidgets as widgets
    from fabricops_kit.widgets import shared

    monkeypatch.setattr(config, "publish_governance_settings", Mock(return_value={
        "revision": 2, "published_by": "second-author", "published_at": "2026-12-01",
    }))
    panel = shared.governance_settings_editor(widgets, key="example", context={}, spark=None,
        defaults={"prompt": "Default"}, current={"prompt": "Custom"},
        publication={"source": "published", "revision": 1, "published_by": "first-author", "published_at": "2026-11-30"},
        validate=lambda values: values)
    body = panel.children[1]
    field = body.children[0].children[0]
    assert "*" in field.description and "Saved by first-author" in field.description
    assert "2026-11-30" in field.description
    field.value = "Revised"
    assert "Unsaved change" in field.description and "first-author" not in field.description
    body.children[-2].children[0].click()
    assert "Saved by second-author" in field.description and "2026-12-01" in field.description


@pytest.mark.parametrize("use_supplied_profile", [False, True])
def test_sensitivity_widget_tests_before_publishing_and_invalidates_edits(monkeypatch, use_supplied_profile):
    """A rule test uses existing profile evidence and a later edit requires a new test."""
    module = importlib.import_module("fabricops_kit.widgets.widget_sensitivity_settings")
    governance = GovernanceConfig()
    monkeypatch.setattr(module, "resolve_fabric_context", lambda **_: ({}, "gov", {}))
    monkeypatch.setattr(module, "resolve_sensitivity_policy", lambda *_, **__: (governance, {"source": "default"}))
    monkeypatch.setattr(module, "get_spark_session", lambda **_: object())
    monkeypatch.setattr(module.shared.WidgetStartup, "display", lambda *args: None)
    from fabricops_kit.activated_pipeline import shared as activation
    from fabricops_kit.data_contract import shared as contracts
    choices = Mock(return_value={("staff", "prod", "TABLE"): "snapshot-a"})
    monkeypatch.setattr(contracts, "assessment_profile_choices", choices)
    catalogue = Mock(return_value=[{
        "table_id": "staff", "asset_workspace_id": "prod", "asset_type": "TABLE", "table_name": "staff",
    }, {"table_id": "unprofiled", "asset_workspace_id": "prod", "asset_type": "TABLE", "table_name": "unprofiled"}])
    monkeypatch.setattr(activation, "metadata_records", catalogue)
    assess = Mock(return_value={
        "limitations": [], "columns": [{"column_name": "fee", "observations": {"row_count": 10}}],
        "minimum_handling_classification": "Confidential", "human_review_required": False, "dataset_findings": [],
    })
    monkeypatch.setattr(module, "assess_sensitivity_profile", assess)
    publish = Mock(return_value={"revision": 1, "published_by": "governance", "published_at": "2026-11-30"})
    monkeypatch.setattr(module, "publish_governance_settings", publish)
    profile = {"profile": [{"COLUMN_NAME": "fee", "ROW_COUNT": 10}]} if use_supplied_profile else None
    ui = module.widget_sensitivity_settings(profile_result=profile)
    controls, actions = ui["controls"], ui["actions"]
    assert ui["controls"]["authoring_view"].children[0].children[0].children[0].description == "Using defaults"
    assert controls["publish"].disabled
    publish.assert_not_called()
    actions["new"]()
    controls["name"].value = "Embargoed fees"
    controls["terms"].value = "fee"
    controls["explanation"].value = "Protect fees until the embargo is lifted."
    controls["requirement"].value = "Protect fees until the embargo is lifted."
    controls["classification"].value = "Confidential"
    if profile is None:
        assert [value for _, value in controls["dataset"].options] == [None, ("staff", "prod", "TABLE")]
        controls["dataset"].value = ("staff", "prod", "TABLE")
    else:
        choices.assert_not_called()
        catalogue.assert_not_called()
    actions["add"]()
    actions["test"]()
    if profile is None:
        assert assess.call_args.args[0]["activities"]["standard"] == {"status": "passed", "profile_snapshot_id": "snapshot-a"}
    else:
        assert assess.call_args.args[0] is profile
    assert not controls["publish"].disabled
    assert assess.call_args.kwargs["policy_override"].sensitivity_assessment["rules"][-1]["suggested_classification"] == "Confidential"
    controls["requirement"].value += " Review each year."
    assert controls["publish"].disabled
    with pytest.raises(ValueError, match="Test the candidate"):
        actions["publish"]()
    actions["test"]()
    actions["publish"]()
    assert publish.call_args.kwargs["expected_revision"] == 0
    assert "governance" in controls["authoring_view"].children[0].children[0].children[1].value
