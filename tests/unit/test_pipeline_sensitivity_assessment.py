"""Opt-in pipeline assessment reuses completed statistical profiles without approving classifications."""

import inspect
from unittest.mock import Mock

import pytest

from tests.helpers import assessment_response

from fabricops_kit import assess_data_sensitivity, profile_table
from fabricops_kit.pipeline import shared


@pytest.mark.parametrize("func", [
    shared.build_profile_dataframe,
    shared.execute_table_profile,
])
def test_profiling_kernels_remain_deterministic(func):
    """Keep profiling calculations independent of the opt-in assessment workflow."""
    code = inspect.getsource(func)
    assert "assess_pipeline_profile(" not in code
    assert "annotate_profile_sensitivity(" not in code
    assert "display_sensitivity_assessment(" not in code


def test_profile_table_no_longer_accepts_assessment_options():
    """Breaking cleanup intentionally removes the old combined API."""
    with pytest.raises(TypeError, match="assess_sensitivity"):
        profile_table(dataframe=Mock(), assess_sensitivity=True)


def test_explicit_assessment_validates_ai_switch_before_engine_call():
    """Verify the explicit assessment and documentation boundary."""
    with pytest.raises(TypeError, match="use_ai"):
        assess_data_sensitivity({"profile": []}, use_ai="True")
    with pytest.raises(TypeError, match="use_ai"):
        assess_data_sensitivity({"profile": []}, use_ai=False, ai_sample_values=True)


def test_assessment_is_public_separate_entrypoint():
    """Verify the explicit assessment and documentation boundary."""
    import fabricops_kit
    assert fabricops_kit.assess_data_sensitivity is assess_data_sensitivity
    assert "assess_sensitivity" not in inspect.signature(profile_table).parameters


@pytest.mark.parametrize("enabled,approved", [(False, True), (True, False), (False, False)])
def test_legacy_enablement_flags_do_not_suppress_ai(monkeypatch, enabled, approved):
    """Retired saved switches cannot suppress an actual runtime attempt."""
    from types import SimpleNamespace
    from fabricops_kit import GovernanceConfig
    from fabricops_kit.data_contract import shared as engine

    provider = Mock(side_effect=engine.AIExecutionError("unavailable"))
    monkeypatch.setattr(engine, "invoke_fabric_ai", provider)
    result = assess_data_sensitivity({"profile_scope": "full_table", "profile": [
        {"COLUMN_NAME": "amount", "DATA_TYPE": "double"}]},
        context={"scope_workspace_id": "test", "config": SimpleNamespace(governance_config=GovernanceConfig(
            ai_enrichment={"enabled": enabled}, sensitivity_assessment={"ai_endpoint_approved": approved}))})
    assert result["assessment_mode"] == "ai_only"
    assert result["assessment_status"] == "incomplete"
    assert result["ai_status"] == "execution_failed"
    assert result["assessment_id"] == result["assessment_request"]["assessment_id"]
    assert result["human_review_required"]
    assert any(f["code"] == "ai_assessment_incomplete" for f in result["dataset_findings"])
    provider.assert_called_once()


def test_standalone_reuses_aggregates_and_respects_sharing_and_approved_labels(monkeypatch):
    """Use the real skill engine with approved Metadata and a bounded mocked provider."""
    import json
    from types import SimpleNamespace
    from fabricops_kit import GovernanceConfig
    from fabricops_kit.data_contract import shared as engine

    aggregate = Mock()
    aggregate.collect.return_value = [{"COLUMN_NAME": "private_name", "DATA_TYPE": "string",
                                       "MIN_VALUE": "private-value-sentinel", "ROW_COUNT": 4}]
    profile = {"profile_scope": "full_table", "profile": aggregate}
    monkeypatch.setattr(shared, "execute_table_profile", Mock(side_effect=AssertionError("profiling scan")))
    monkeypatch.setattr(engine, "assessment_contract_evidence", lambda *_: {
        "classification": "Restricted", "columns": {"private_name": {"classification": "Restricted"}}})
    monkeypatch.setattr(engine, "assess_lineage_protection", lambda *_: {})
    prompts = []
    def provider(prompt, **_):
        prompts.append(prompt)
        return assessment_response(prompt, {"columns": [{"ref": "c0", "classification": "Confidential", "personal": None,
            "sensitive": None, "rationale": "The supplied observations require review."}],
            "dataset_classification": "Confidential", "dataset_rationale": "Review the disclosed business context."})
    monkeypatch.setattr(engine, "invoke_fabric_ai", provider)
    context = {"scope_workspace_id": "test", "config": SimpleNamespace(governance_config=GovernanceConfig(
        ai_enrichment={"enabled": True}, sensitivity_assessment={"ai_endpoint_approved": True}))}
    result = assess_data_sensitivity(profile, context=context, description="private-description-sentinel")
    aggregate.collect.assert_called_once_with()
    assert len(prompts) == 1
    assert "private_name" not in prompts[0] and "private-value-sentinel" not in prompts[0]
    assert "private-description-sentinel" not in prompts[0]
    assert engine.load_sensitivity_assessment_skill()["instructions"] in prompts[0]
    assert result["assessment_status"] == "completed"
    assert result["approved_classification"] == "Restricted"
    assert result["classification"] == "Confidential"
    assert result["minimum_handling_classification"] == "Confidential"
    assert result["human_review_required"]
    assert profile["profile"] is aggregate and "sensitivity_assessment" not in profile


def test_standalone_diagnostics_are_explicit_and_ai_failure_is_incomplete(monkeypatch):
    """Keep diagnostic success separate from failed semantic requests."""
    from types import SimpleNamespace
    from fabricops_kit import GovernanceConfig
    from fabricops_kit.data_contract import shared as engine

    profile = {"profile_scope": "full_table", "profile": [{"COLUMN_NAME": "amount", "DATA_TYPE": "double"}]}
    with pytest.raises(TypeError, match="use_ai"):
        assess_data_sensitivity(profile, use_ai=False)
    provider = Mock(side_effect=RuntimeError("Provider unavailable"))
    monkeypatch.setattr(engine, "invoke_fabric_ai", provider)
    result = assess_data_sensitivity(profile, context={"scope_workspace_id": "test", "config": SimpleNamespace(
        governance_config=GovernanceConfig(ai_enrichment={"enabled": True},
                                         sensitivity_assessment={"ai_endpoint_approved": True}))})
    provider.assert_called_once()
    assert result["ai_status"] != "completed" and result["assessment_status"] == "incomplete"
    assert result["human_review_required"]


@pytest.mark.parametrize("version", [1, 2])
def test_historical_advisory_metadata_remains_readable(version):
    """Retain typed historical payloads and their integrity checks without generating new ones."""
    import hashlib
    import json
    from fabricops_kit.config.metadata_schemas import decode_metadata_row, encode_metadata_row

    result = {"classification": None, "minimum_handling_classification": "Restricted",
              "human_review_required": True, "columns": [], "scope": {"kind": "full_table"}}
    payload = json.dumps(result, sort_keys=True, separators=(",", ":"))
    advisory = {"version": version, "status": "assessed", "assessed_at": "2026-12-01T00:00:00Z",
                "source_run_id": "historical", "evidence_hash": "a" * 64,
                "policy_fingerprint": "b" * 64, "eligible_for_reuse": False,
                "result_json": payload, "result_sha256": hashlib.sha256(payload.encode()).hexdigest()}
    event = {"context_key": "old", "activity": "standard", "status": "passed"}
    record = {"run_schema_version": 4, "profiling": [event]}
    assert "sensitivity_assessment" not in decode_metadata_row("METADATA_PIPELINE_RUN", record)["profiling"][0]
    event["sensitivity_assessment"] = advisory
    decoded = decode_metadata_row("METADATA_PIPELINE_RUN", encode_metadata_row("METADATA_PIPELINE_RUN", record))
    retained = decoded["profiling"][0]["sensitivity_assessment"]
    assert retained["version"] == version and retained["result_json"] == payload
    assert retained["result_sha256"] == advisory["result_sha256"]
    advisory["result_json"] = "{}"
    with pytest.raises(ValueError, match="Invalid advisory"):
        encode_metadata_row("METADATA_PIPELINE_RUN", record)


@pytest.mark.parametrize("classification", ["Confidential", None])
def test_assessment_summary_shows_actual_reason_once_without_disclosures(classification):
    """Retain useful AI reasoning, including specific unresolved facts, ahead of diagnostics."""
    from fabricops_kit.pipeline.shared import sensitivity_presentation

    reason = "Employee pay & identifiers disclose individual compensation."
    result = {"assessment_mode": "ai_only", "assessment_status": "completed", "ai_status": "completed",
              "classification": classification, "suggested_classification": classification,
              "dataset_rationale": reason, "human_review_required": True,
              "scope": {"kind": "full_table"}, "limitations": ["sample_unavailable"],
              "dataset_findings": [{"code": "ai_disclosure_assessment", "rationale": reason}]}
    html = sensitivity_presentation(result)
    assert html.count("Employee pay &amp; identifiers disclose individual compensation.") == 1
    assert "<details" not in html and "Assessment details" not in html
    assert "Data Steward (Lead) must accept or override" in html
    assert "Needs review" in html if classification is None else "Dataset classification: Confidential" in html


@pytest.mark.parametrize("activities", [
    {}, {"standard": {"status": "skipped", "reason": "interval_not_elapsed"}},
    {"standard": {"status": "failed"}}, {"grain": {"status": "passed"}}, ["grain", "frequency"],
])
def test_pipeline_never_calls_ai_without_an_eligible_standard_profile(monkeypatch, activities):
    """Missing saved profiles and independent profiling activities cannot incur AI requests."""
    from types import SimpleNamespace
    from fabricops_kit.data_contract import shared as engine
    provider = Mock()
    monkeypatch.setattr(engine, "assess_sensitivity_profile", provider)
    plan = SimpleNamespace(evidence={"profiling_configuration": {"sensitivity_assessment_enabled": True}})
    profile = {"profile": [{"COLUMN_NAME": "value"}], "activities": activities, "status": "completed"}
    shared.assess_pipeline_profile(profile, context={"execution_plan": plan}, presentations=[])
    provider.assert_not_called()
    if activities == {"standard": {"status": "skipped", "reason": "interval_not_elapsed"}}:
        assert profile["sensitivity_assessment"]["ai_error_code"] == "profile_unavailable"
    else:
        assert "sensitivity_assessment" not in profile


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("failure", [False, True])
@pytest.mark.parametrize("sharing", [False, True])
@pytest.mark.parametrize("asset_type", ["TABLE", "FILE"])
def test_pipeline_uses_real_assessment_engine_and_combined_statistics(monkeypatch, enabled, failure, sharing, asset_type):
    """Exercise permissions, request validation, safe failures and snapshot deduplication together."""
    from types import SimpleNamespace
    from fabricops_kit import GovernanceConfig
    from fabricops_kit.data_contract import shared as engine
    rows = [{"COLUMN_NAME": "amount", "DATA_TYPE": "double", "ROW_COUNT": 12, "NULL_COUNT": 1}]
    profile = {"profile": rows, "profile_scope": "full_table", "status": "passed",
        "activities": {"standard": {"status": "passed", "profile_snapshot_id": "snapshot"}},
        "assessment_reference": {"asset_workspace_id": "data", "table_id": "orders", "asset_type": "TABLE"}}
    if asset_type == "FILE":
        profile.update(status="completed", activities=["standard"], profile_snapshot_id="snapshot")
        profile["assessment_reference"].update(table_id="file:orders", asset_type="FILE")
    plan = SimpleNamespace(evidence={"profiling_configuration": {"sensitivity_assessment_enabled": enabled, "data_sample_enabled": True}})
    context = {"execution_plan": plan, "scope_workspace_id": "metadata",
        "config": SimpleNamespace(governance_config=GovernanceConfig(sensitivity_assessment={"ai_allow_value_samples": sharing}))}
    def provider(prompt, **kwargs):
        assert kwargs["persist_usage"] is False
        assert "sample_rows" not in prompt
        if failure:
            raise engine.AIProviderError("PRIVATE_VALUE_TOKEN_PROMPT")
        return assessment_response(prompt, {"columns": [{"ref": "c0", "classification": "Restricted", "personal": None,
            "sensitive": None, "rationale": "Review the business context."}],
            "dataset_classification": "Restricted", "dataset_rationale": "Confirm the purpose."})
    transport = Mock(side_effect=provider)
    monkeypatch.setattr(engine, "invoke_fabric_ai", transport)
    monkeypatch.setattr(engine, "assessment_contract_evidence", lambda *_: {})
    monkeypatch.setattr(engine, "assess_lineage_protection", lambda *_: {})
    loader = Mock(return_value={"capture_status": "unavailable", "reason": "sample_not_published", "rows": []})
    monkeypatch.setattr(engine, "load_profile_sample", loader)
    calculate = Mock(side_effect=AssertionError("Assessment cannot profile again"))
    monkeypatch.setattr(shared, "build_profile_dataframe", calculate)
    presentation = shared.build_profile_presentation_rows(rows, title="Existing statistics")
    shared.assess_pipeline_profile(profile, context=context, presentations=[presentation])
    if enabled:
        assessment = profile["sensitivity_assessment"]
        assert assessment["ai_status"] == ("provider_error" if failure else "completed")
        assert assessment["human_review_required"]
        assert assessment["scope"]["profile_snapshot_id"] == "snapshot"
        assert assessment["classification"] == (None if failure else "Restricted")
        assert presentation["sensitivity_assessment"] is assessment
        assert "Suggested classification" not in presentation["headers"]
        assert "AI Suggested Sensitivity Assessment" in shared.sensitivity_presentation(assessment)
        assert "12" in presentation["rows"][0]
        assert "PRIVATE_VALUE_TOKEN_PROMPT" not in str(presentation)
        assert profile["profile"] is rows
        # A second view or repeated caller cannot re-invoke AI for this snapshot.
        duplicate = dict(profile)
        shared.assess_pipeline_profile(duplicate, context=context, presentations=[presentation])
        transport.assert_called_once()
    else:
        transport.assert_not_called()
        assert "sensitivity_assessment" not in profile
        assert "Suggested classification" not in presentation["headers"]
    if sharing and enabled:
        loader.assert_called_once()
        assert loader.call_args.kwargs["profile_snapshot_id"] == "snapshot"
        assert profile["sensitivity_assessment"]["ai_sample_reason"] == "sample_not_published"
    else:
        loader.assert_not_called()
    calculate.assert_not_called()


def test_assessment_preparation_failure_is_nonfatal_and_value_free(monkeypatch):
    """Failures outside the provider boundary preserve statistics and cannot fail IO."""
    from types import SimpleNamespace
    from fabricops_kit.data_contract import shared as engine
    monkeypatch.setattr(engine, "assess_sensitivity_profile", Mock(side_effect=PermissionError("SECRET_PROMPT")))
    result = {"profile": object(), "activities": {"standard": {"status": "passed"}}}
    plan = SimpleNamespace(evidence={"profiling_configuration": {"sensitivity_assessment_enabled": True}})
    shared.assess_pipeline_profile(result, context={"execution_plan": plan}, presentations=[])
    assessment = result["sensitivity_assessment"]
    assert assessment["assessment_status"] == "incomplete" and assessment["classification"] is None
    assert assessment["ai_error_code"] == "assessment_preparation_failed"
    assert "SECRET_PROMPT" not in str(assessment)


@pytest.mark.parametrize("operation", ["read", "write"])
@pytest.mark.parametrize("enabled", [False, True])
def test_opt_in_assessment_reuses_saved_profile_with_original_provenance(monkeypatch, operation, enabled):
    """Assess retained aggregates without assigning them to the current incremental run."""
    import json
    from types import SimpleNamespace
    from fabricops_kit import GovernanceConfig
    from fabricops_kit.data_contract import shared as engine

    saved = {"profile": [{"column_name": "amount", "data_type": "double", "row_count": 12,
        "asset_workspace_id": "data", "table_id": "orders", "asset_type": "TABLE",
        "profile_snapshot_id": "saved-snapshot", "run_id": "original-run", "pipeline_role": "source",
        "profile_scope": "full_table"}], "profile_scope": "full_table", "profile_reused": True,
        "profile_snapshot_id": "saved-snapshot", "delta_version": 4}
    profile = {"activities": {"standard": {"status": "skipped", "reason": "interval_not_elapsed"}},
        "assessment_profile": saved, "profile_scope": "bounded_selection", "profiling_max_rows": 20,
        "assessment_reference": {"asset_workspace_id": "data", "table_id": "orders", "asset_type": "TABLE",
            "run_id": "current-run", "operation": operation, "profile_subject": "persisted_output"}}
    plan = SimpleNamespace(evidence={"profiling_configuration": {"sensitivity_assessment_enabled": enabled}})
    context = {"execution_plan": plan, "scope_workspace_id": "metadata",
        "config": SimpleNamespace(governance_config=GovernanceConfig(sensitivity_assessment={"ai_allow_value_samples": True}))}
    provider = Mock(side_effect=lambda prompt, **_: assessment_response(prompt, {
        "columns": [{"ref": "c0", "classification": "Restricted", "personal": None, "sensitive": None,
                     "rationale": "Review the business context for the saved profile."}],
        "dataset_classification": "Restricted", "dataset_rationale": "This assessment uses saved statistics."}))
    monkeypatch.setattr(engine, "invoke_fabric_ai", provider)
    monkeypatch.setattr(engine, "assessment_contract_evidence", lambda *_: {})
    monkeypatch.setattr(engine, "assess_lineage_protection", lambda *_: {})
    loader = Mock(return_value={"capture_status": "unavailable", "reason": "sample_not_published", "rows": []})
    monkeypatch.setattr(engine, "load_profile_sample", loader)
    scan = Mock(side_effect=AssertionError("must not scan source or recalculate profiles"))
    monkeypatch.setattr(shared, "execute_table_profile", scan)
    monkeypatch.setattr(shared, "build_profile_dataframe", scan)
    views = [shared.build_profile_presentation_rows(saved["profile"], title="Saved statistics")]
    shared.assess_pipeline_profile(profile, context=context, presentations=views)
    if enabled:
        assessment = profile["sensitivity_assessment"]
        assert assessment["assessment_status"] == "completed"
        assert "historical_profile" in assessment["limitations"]
        assert assessment["scope"]["profile_snapshot_id"] == "saved-snapshot"
        assert assessment["scope"]["run_id"] == "original-run"
        assert assessment["scope"]["operation"] == "read"
        assert assessment["scope"]["kind"] == "full_table"
        assert assessment["scope"]["delta_version"] == 4
        assert loader.call_args.kwargs["run_id"] == "original-run"
        assert loader.call_args.kwargs["profile_snapshot_id"] == "saved-snapshot"
        assert "retained snapshot" in shared.sensitivity_presentation(assessment)
        assert views[0]["sensitivity_assessment"] is assessment
        shared.assess_pipeline_profile(profile, context=context, presentations=views)
        provider.assert_called_once()
        assert provider.call_args.kwargs["persist_usage"] is False
        supplied = json.loads(provider.call_args.args[0].rsplit("\n", 1)[1])
        assert supplied["profile_scope"]["run_id"] == "original-run"
    else:
        provider.assert_not_called()
        loader.assert_not_called()
        assert "sensitivity_assessment" not in profile
    scan.assert_not_called()
    assert "assessment_reference" not in saved
    assert profile["activities"]["standard"]["status"] == "skipped"


def test_missing_saved_profile_renders_incomplete_assessment_without_ai(monkeypatch):
    """An opt-in request remains visible even when neither saved statistics nor a preview exists."""
    from types import SimpleNamespace
    from fabricops_kit.data_contract import shared as engine

    provider = Mock(side_effect=AssertionError("no AI call without a saved profile"))
    monkeypatch.setattr(engine, "assess_sensitivity_profile", provider)
    profile = {"activities": {"standard": {"status": "skipped", "reason": "interval_not_elapsed"}},
        "assessment_reference": {"asset_workspace_id": "data", "table_id": "orders", "asset_type": "TABLE"}}
    views = []
    shared.assess_pipeline_profile(profile, context={"execution_plan": SimpleNamespace(evidence={
        "profiling_configuration": {"sensitivity_assessment_enabled": True}})}, presentations=views)
    result = profile["sensitivity_assessment"]
    assert result["assessment_status"] == "incomplete" and result["classification"] is None
    assert result["ai_error_code"] == "profile_unavailable"
    assert "No saved Standard profile" in result["ai_error_message"]
    assert views[0]["sensitivity_assessment"] is result
    provider.assert_not_called()
