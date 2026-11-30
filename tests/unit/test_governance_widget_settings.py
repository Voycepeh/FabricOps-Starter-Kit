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
    assert run()["classification"] == "Restricted"
    assert run()["policy_version"] == 2
    state["row"] = {"revision": 3, "settings": None}
    assert run()["classification"] == "Restricted"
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
    create = Mock()
    monkeypatch.setitem(sys.modules, "delta.tables", SimpleNamespace(DeltaTable=SimpleNamespace(createIfNotExists=create)))
    with pytest.raises(ValueError, match="changed after this editor opened"):
        config.publish_governance_settings("sensitivity", {}, expected_revision=1,
            context={"config": {}, "scope_workspace_id": "gov"}, spark=Mock())
    create.assert_not_called()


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
    assert "Using FabricOps defaults" in controls["summary"].value
    assert controls["publish"].disabled
    publish.assert_not_called()
    controls["category"].value = "embargoed_fees"
    controls["requirement"].value = "Protect fees until the embargo is lifted."
    controls["classification"].value = "Confidential"
    if profile is None:
        assert [value for _, value in controls["dataset"].options] == [None, ("staff", "prod", "TABLE")]
        controls["dataset"].value = ("staff", "prod", "TABLE")
    else:
        choices.assert_not_called()
        catalogue.assert_not_called()
    controls["mappings"].value = "fee=embargoed_fees"
    actions["test"]()
    if profile is None:
        assert assess.call_args.args[0]["activities"]["standard"] == {"status": "passed", "profile_snapshot_id": "snapshot-a"}
    else:
        assert assess.call_args.args[0] is profile
    assert not controls["publish"].disabled
    assert assess.call_args.kwargs["policy_override"].sensitivity_assessment["categories"]["embargoed_fees"]["classification"] == "Confidential"
    controls["requirement"].value += " Review each year."
    assert controls["publish"].disabled
    with pytest.raises(ValueError, match="Test the candidate"):
        actions["publish"]()
    actions["test"]()
    actions["publish"]()
    assert publish.call_args.kwargs["expected_revision"] == 0
    assert "governance" in controls["summary"].value
