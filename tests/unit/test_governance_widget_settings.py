"""Published governance settings and the standalone sensitivity workflow."""

import importlib
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fabricops_kit import GovernanceConfig, assess_data_sensitivity
from fabricops_kit.config import shared as config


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
        return assess_data_sensitivity(profile, column_definitions=definitions, context=context, **kwargs)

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


def test_sensitivity_widget_tests_before_publishing_and_invalidates_edits(monkeypatch):
    """A rule test uses existing profile evidence and a later edit requires a new test."""
    module = importlib.import_module("fabricops_kit.widgets.widget_sensitivity_settings")
    governance = GovernanceConfig()
    monkeypatch.setattr(module, "resolve_fabric_context", lambda **_: ({}, "gov", {}))
    monkeypatch.setattr(module, "resolve_sensitivity_policy", lambda *_, **__: (governance, {"source": "default"}))
    monkeypatch.setattr(module, "get_spark_session", lambda **_: object())
    monkeypatch.setattr(module.shared.WidgetStartup, "display", lambda *args: None)
    from fabricops_kit.activated_pipeline import shared as activation
    monkeypatch.setattr(activation, "metadata_records", lambda *_, **__: [{
        "table_id": "staff", "asset_workspace_id": "prod", "asset_type": "TABLE", "table_name": "staff",
    }])
    assess = Mock(return_value={
        "limitations": [], "columns": [{"column_name": "fee", "observations": {"row_count": 10}}],
        "minimum_handling_classification": "Confidential", "human_review_required": False, "dataset_findings": [],
    })
    monkeypatch.setattr(module, "assess_data_sensitivity", assess)
    publish = Mock(return_value={"revision": 1, "published_by": "governance", "published_at": "2026-11-30"})
    monkeypatch.setattr(module, "publish_governance_settings", publish)
    ui = module.widget_sensitivity_settings()
    controls, actions = ui["controls"], ui["actions"]
    assert "Using FabricOps defaults" in controls["summary"].value
    assert controls["publish"].disabled
    publish.assert_not_called()
    controls["category"].value = "embargoed_fees"
    controls["requirement"].value = "Protect fees until the embargo is lifted."
    controls["classification"].value = "Confidential"
    controls["dataset"].value = ("staff", "prod", "TABLE")
    controls["mappings"].value = "fee=embargoed_fees"
    actions["test"]()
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
