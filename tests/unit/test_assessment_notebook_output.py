"""Explicit assessment presentation, shared AI settings and approved sample boundaries."""

import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tests.helpers import assessment_response
from fabricops_kit import GovernanceConfig, assess_data_sensitivity
from fabricops_kit.data_contract import shared as engine
from fabricops_kit.pipeline import shared as presentation


@pytest.fixture
def assessment_runtime(monkeypatch):
    """Use the real assessment engine and replace only Metadata and AI transports."""
    profile = {"profile_scope": "full_table", "profile": [
        {"COLUMN_NAME": "opaque", "DATA_TYPE": "string", "ROW_COUNT": 8, "NULL_COUNT": 0,
         "profile_snapshot_id": "snapshot"},
        {"COLUMN_NAME": "amount", "DATA_TYPE": "double", "ROW_COUNT": 8, "NULL_COUNT": 1,
         "profile_snapshot_id": "snapshot"}],
        "assessment_reference": {"asset_workspace_id": "data", "asset_type": "TABLE", "table_id": "orders"}}
    def context(*, enabled=True, endpoint=True, samples=True):
        return {"scope_workspace_id": "governance", "metadata_workspace_id": "governance",
                "config": SimpleNamespace(governance_config=GovernanceConfig(
                    ai_enrichment={"enabled": enabled}, sensitivity_assessment={
                        "ai_endpoint_approved": endpoint, "ai_allow_value_samples": samples}))}
    loader = Mock(return_value={"capture_status": "captured", "reason": None,
                               "rows": [{"opaque": "PRIVATE_SAMPLE_SENTINEL", "amount": 42}]})
    monkeypatch.setattr(engine, "load_profile_sample", loader)
    monkeypatch.setattr(engine, "assessment_contract_evidence", lambda *_: {})
    monkeypatch.setattr(engine, "assess_lineage_protection", lambda *_: {})
    calls = []
    def provider(prompt, **kwargs):
        calls.append((json.loads(prompt.rsplit("\n", 1)[1]), kwargs))
        return assessment_response(prompt, {"columns": [
            {"ref": "c0", "classification": "Confidential", "personal": True, "sensitive": True,
             "rationale": "The supplied sample indicates personal information requiring review."},
            {"ref": "c1", "classification": "Restricted", "personal": False, "sensitive": None,
             "rationale": "The supplied amount needs its business purpose confirmed."}],
            "dataset_classification": "Confidential", "dataset_rationale": "Review the link between identifying and financial information."})
    monkeypatch.setattr(engine, "invoke_fabric_ai", provider)
    rendered = []
    monkeypatch.setattr("IPython.display.display", lambda value: rendered.append(value.data))
    return SimpleNamespace(profile=profile, context=context, loader=loader, calls=calls, rendered=rendered)


def test_default_ai_reuses_approved_matching_samples_and_widget_engine(assessment_runtime):
    """Default standalone assessment reaches the same AI engine and sample inputs as Governance."""
    state = assessment_runtime
    result = assess_data_sensitivity(state.profile, context=state.context())
    assert result["ai_status"] == result["assessment_status"] == "completed"
    assert result["ai_sample_status"] == "captured"
    state.loader.assert_called_once()
    assert state.loader.call_args.kwargs["profile_snapshot_id"] == "snapshot"
    assert state.loader.call_args.kwargs["active_workspace_id"] == "data"
    assert state.loader.call_args.kwargs["metadata_workspace_id"] == "governance"
    assert state.calls[0][1]["persist_usage"] is False
    assert state.calls[0][0]["sample_rows"] == [{"c0": "PRIVATE_SAMPLE_SENTINEL", "c1": 42}]
    assert all("column_name" not in column and "description" not in column for column in state.calls[0][0]["columns"])
    governance = engine.assess_sensitivity_profile(state.profile, context=state.context(), ai_sample_values=True)
    assert result["columns"] == governance["columns"]
    assert result["dataset_findings"] == governance["dataset_findings"]
    assert result["classification"] == governance["classification"]
    first, second = [json.loads(json.dumps(call[0])) for call in state.calls]
    assert first.pop("assessment_id") != second.pop("assessment_id")
    first["response_schema"]["properties"]["assessment_id"].pop("const")
    second["response_schema"]["properties"]["assessment_id"].pop("const")
    assert first == second


def test_ai_overrides_match_widget_names_and_preserve_configuration(assessment_runtime):
    """Per-call model options reach Fabric AI without mutating shared settings."""
    state = assessment_runtime
    context = state.context()
    before = deepcopy(context["config"].governance_config.ai_enrichment)
    result = assess_data_sensitivity(state.profile, context=context, ai_model="gpt-5.1",
                                    ai_reasoning_effort="high", ai_verbosity="low")
    supplied = state.calls[0][1]["ai_config"]
    assert (supplied["model_deployment_name"], supplied["reasoning_effort"], supplied["verbosity"]) == (
        "gpt-5.1", "high", "low")
    assert "enabled" not in supplied and result["ai_sample_status"] == "captured"
    assert context["config"].governance_config.ai_enrichment == before


@pytest.mark.parametrize("options", [
    {"ai_model": "unknown"}, {"ai_reasoning_effort": "extreme"}, {"ai_verbosity": "maximum"},
])
def test_invalid_ai_overrides_fail_before_sample_or_ai_work(assessment_runtime, options):
    """Validate through the same bounded AI settings validator as the widget."""
    state = assessment_runtime
    with pytest.raises(ValueError, match="ai_enrichment"):
        assess_data_sensitivity(state.profile, context=state.context(), **options)
    state.loader.assert_not_called()
    assert not state.calls


@pytest.mark.parametrize("settings,status", [
    ({"samples": False}, "not_permitted"), ({"endpoint": False}, "captured"),
    ({"enabled": False}, "captured"),
])
def test_auto_samples_depend_only_on_value_sharing_permission(assessment_runtime, settings, status):
    """Legacy switches do not affect AI or separately approved sample sharing."""
    state = assessment_runtime
    result = assess_data_sensitivity(state.profile, context=state.context(**settings), ai_model="gpt-5.1")
    assert result["ai_sample_status"] == status
    assert result["ai_status"] == "completed" and len(state.calls) == 1
    if status == "not_permitted":
        state.loader.assert_not_called()
        assert "sample_rows" not in state.calls[0][0]
    else:
        state.loader.assert_called_once()
        assert state.calls[0][0]["sample_rows"]


def test_sample_opt_out_and_diagnostics_do_not_load_values(assessment_runtime):
    """Explicit opt-out and use_ai=False remain independent caller choices."""
    state = assessment_runtime
    result = assess_data_sensitivity(state.profile, context=state.context(), ai_sample_values=False)
    assert result["ai_sample_status"] == "disabled"
    assert "sample_rows" not in state.calls[0][0]
    state.calls.clear()
    with pytest.raises(TypeError, match="use_ai"):
        assess_data_sensitivity(state.profile, context=state.context(), use_ai=False)
    state.loader.assert_not_called()
    assert not state.calls


def test_missing_or_stale_metadata_sample_is_visible_without_source_fallback(assessment_runtime):
    """Incomplete sample coverage stays visible while permitted metadata-only AI proceeds."""
    state = assessment_runtime
    state.loader.return_value = {"capture_status": "unavailable", "reason": "stale_profile_snapshot", "rows": []}
    result = assess_data_sensitivity(state.profile, context=state.context())
    assert result["ai_status"] == "completed" and result["ai_sample_status"] == "unavailable"
    assert result["ai_sample_reason"] == "stale_profile_snapshot"
    assert "sample_rows" not in state.calls[0][0]
    assert "no sample values were shared with AI" in state.rendered[0]


def test_standalone_displays_one_expanded_ai_table_without_statistics(assessment_runtime):
    """Show only recommendations in one stable display without exposing sample rows."""
    state = assessment_runtime
    before = deepcopy(state.profile)
    result = assess_data_sensitivity(state.profile, context=state.context())
    assert len(state.rendered) == 1
    html = state.rendered[0]
    assert "Dataset classification" in html
    assert "AI Suggested Sensitivity Assessment" in html
    assert all(name in html for name in ("opaque", "amount", "Suggested classification", "Assessment reason"))
    assert html.count("<th scope='col'>") == 3 and html.count("<table") == 1
    assert "<details" not in html and "<summary" not in html
    assert "<th scope='col'>Rows" not in html and "<th scope='col'>Nulls" not in html
    assert "PRIVATE_SAMPLE_SENTINEL" not in html
    assert result["columns"][0]["observations"]["row_count"] == 8
    assert state.profile == before


def test_reference_only_display_uses_returned_recommendations_without_reading(assessment_runtime, monkeypatch):
    """A display-only fallback never reopens Metadata or Engineering sources."""
    state = assessment_runtime
    result = assess_data_sensitivity(state.profile, context=state.context())
    state.rendered.clear()
    monkeypatch.setattr(engine, "_assessment_frame", Mock(side_effect=AssertionError("display-only Metadata read")))
    result["columns"][0]["column_name"] = "<untrusted>"
    presentation.display_sensitivity_assessment(result, {"assessment_reference": {"table_id": "orders"}})
    assert len(state.rendered) == 1
    assert "&lt;untrusted&gt;" in state.rendered[0] and "<untrusted>" not in state.rendered[0]
    assert "Suggested classification" in state.rendered[0]


def test_display_failure_returns_assessment_without_repeating_ai(assessment_runtime, monkeypatch):
    """A failed notebook renderer cannot invalidate or repeat a completed model request."""
    state = assessment_runtime
    monkeypatch.setattr("IPython.display.display", Mock(side_effect=RuntimeError("display unavailable")))
    result = assess_data_sensitivity(state.profile, context=state.context())
    assert result["assessment_status"] == "completed" and len(state.calls) == 1


def test_ai_table_keeps_all_columns_and_complete_reasons_without_profile_reads(monkeypatch):
    """Render the full assessment once without collecting even supplied lazy profiles."""
    from html import escape

    reason = "<review> & " + "Confirm disclosure impact. " * 80 + "FINAL_REASON_SENTINEL"
    result = {"classification": "Confidential", "dataset_rationale": "Linked dataset needs protection.",
              "human_review_required": True, "columns": [
                  {"column_name": f"column_{index}", "classification": "Restricted", "rationale": reason}
                  for index in range(105)]}
    before = deepcopy(result)
    profile = Mock()
    profile.collect.side_effect = AssertionError("display must not collect a profile")
    display = Mock()
    monkeypatch.setattr("IPython.display.display", display)
    presentation.display_sensitivity_assessment(result, {"profile": profile})
    display.assert_called_once()
    profile.collect.assert_not_called()
    html = display.call_args.args[0].data
    assert html.count(escape(reason)) == 105 and "column_104" in html
    assert "<details" not in html and "<script" not in html
    assert "table-layout:fixed" in html and "overflow-wrap:anywhere" in html
    assert "@container (max-width:600px)" in html
    assert "data-label='Assessment reason'" in html
    assert result == before


def test_standalone_inherits_published_widget_ai_settings(assessment_runtime, monkeypatch):
    """Both entrypoints follow the same published model settings before per-call overrides."""
    state = assessment_runtime
    settings = {"enabled": False, "model_deployment_name": "gpt-5.1",
                "reasoning_effort": "medium", "verbosity": "high"}
    published = Mock(side_effect=lambda key, **_: {"settings": settings} if key == "data_contract_widget" else None)
    monkeypatch.setattr(engine, "read_governance_settings", published)
    result = assess_data_sensitivity(state.profile, context=state.context(enabled=False), ai_verbosity="low")
    assert published.call_args_list[0].args[0] == "data_contract_widget"
    supplied = state.calls[0][1]["ai_config"]
    assert (supplied["model_deployment_name"], supplied["reasoning_effort"], supplied["verbosity"]) == (
        "gpt-5.1", "medium", "low")
    assert result["ai_status"] == "completed" and result["ai_sample_status"] == "captured"
    assert settings["verbosity"] == "high"


@pytest.mark.parametrize("failure,status,code", [
    (engine.AIConfigurationError("PRIVATE_SENTINEL", code="ai_functions_unavailable"),
     "runtime_unavailable", "ai_functions_unavailable"),
    (engine.AIConfigurationError("PRIVATE_SENTINEL"), "configuration_error", "runtime_configuration_error"),
    (engine.AIExecutionError("PRIVATE_SENTINEL"), "execution_failed", "execution_failed"),
    (engine.AIProviderError("PRIVATE_SENTINEL"), "provider_error", "provider_error"),
    (engine.AIProviderError("PRIVATE_SENTINEL", code="empty_response"), "empty_response", "empty_response"),
    (RuntimeError("PRIVATE_SENTINEL"), "execution_failed", "execution_failed"),
    (None, "invalid_response", "invalid_response"),
])
def test_failure_preserves_request_profile_and_safe_diagnostics(assessment_runtime, monkeypatch, failure, status, code):
    """Failures keep profile identity and approved floors without leaking provider contents."""
    state = assessment_runtime
    provider = Mock(side_effect=failure, return_value="PRIVATE_SENTINEL")
    monkeypatch.setattr(engine, "invoke_fabric_ai", provider)
    monkeypatch.setattr(engine, "assessment_contract_evidence", lambda *_: {
        "classification": "Confidential", "columns": {"opaque": {"classification": "Confidential"}}})
    before = deepcopy(state.profile)
    result = assess_data_sensitivity(state.profile, context=state.context(samples=False, enabled=False, endpoint=False))
    assert provider.call_count == (3 if status == "invalid_response" else 1)
    assert state.profile == before
    assert result["ai_status"] == status and result["ai_error_code"] == code
    assert result["assessment_status"] == "incomplete"
    assert result["assessment_id"] == result["assessment_request"]["assessment_id"]
    assert result["assessment_request"]["references"] == {"c0": "opaque", "c1": "amount"}
    assert "prompt" not in result["assessment_request"]
    assert "PRIVATE_SENTINEL" not in json.dumps(result)
    assert "PRIVATE_SENTINEL" not in "".join(state.rendered)
    assert result["ai_error_message"] in state.rendered[0]
    assert [column["column_name"] for column in result["columns"]] == ["opaque", "amount"]
    assert result["columns"][0]["observations"]["row_count"] == 8
    assert result["classification"] is None
    assert all(column["classification"] is None for column in result["columns"])
    assert result["minimum_handling_classification"] == "Confidential"
    assert result["human_review_required"]
    assert result["ai_sample_status"] == "not_permitted"
    state.loader.assert_not_called()


def test_unresolved_widget_stewardship_does_not_block_metadata_assessment(assessment_runtime, monkeypatch):
    """Missing ownership limits review memory, while AI can assess permitted profile statistics."""
    state = assessment_runtime
    context = {**state.context(samples=False), "_assessment_governed_review": True}
    monkeypatch.setattr(engine, "stewardship_actor", lambda: "reviewer")
    monkeypatch.setattr(engine, "require_dataset_steward", Mock(side_effect=AssertionError("review authority required too soon")))
    monkeypatch.setattr(engine, "assessment_review_memory", Mock(side_effect=AssertionError("unresolved review memory")))
    result = engine.assess_sensitivity_profile(state.profile, context=context, persist_ai_usage=False)
    assert len(state.calls) == 1 and result["ai_status"] == "completed"
    assert "stewardship_unresolved" in result["limitations"]
    assert result["human_review_required"] and result["memory_sources"] == []


def test_full_reasons_survive_annotation_and_both_html_views(assessment_runtime):
    """Keep the complete escaped explanation available even when Fabric shortens cells."""
    state = assessment_runtime
    result = assess_data_sensitivity(state.profile, context=state.context())
    reason = "<review> & " + "Context and disclosure impact require confirmation. " * 8 + "FINAL_REASON_SENTINEL"
    result["columns"][0]["rationale"] = reason
    view = presentation.build_profile_presentation_rows(state.profile["profile"], title="Profile")
    presentation.annotate_profile_sensitivity([view], result)
    assert view["rows"][0][2] == reason
    html = presentation.profile_presentation_html(view)
    assert "FINAL_REASON_SENTINEL" in html and "&lt;review&gt; &amp;" in html
    assert "white-space:normal;overflow-wrap:anywhere" in html
    summary = presentation.sensitivity_presentation(result)
    assert "AI Suggested Sensitivity Assessment" in summary and "FINAL_REASON_SENTINEL" in summary
    assert "<details" not in summary
    assert "&lt;review&gt; &amp;" in summary and "<review>" not in summary
    assert result["columns"][0]["rationale"] == reason


@pytest.mark.parametrize("samples", [True, False])
def test_successful_assessment_has_brief_evidence_note_without_duplicate_status(assessment_runtime, samples):
    """Keep evidence limits visible and diagnostics available without repetitive summary fields."""
    state = assessment_runtime
    result = assess_data_sensitivity(state.profile, context=state.context(samples=samples))
    result["scope"]["kind"] = "supplied_dataframe"
    result["limitations"] = ["whole_table_coverage_unverified", "stewardship_unresolved"]
    html = presentation.sensitivity_presentation(result)
    visible = html
    assert "<details" not in html
    assert "Based on profile statistics" in visible
    assert ("approved sample values" in visible) is samples
    assert ("no sample values were shared with AI" in visible) is not samples
    assert "Whole-table coverage is unverified." in visible and "Steward review is required" in visible
    assert "<dt>Assessment</dt>" not in html and "<dt>Status</dt>" not in html
    assert "<dt>AI status</dt>" not in html and "<dt>Value sample</dt>" not in html
    assert "whole table coverage unverified" not in html and "stewardship unresolved" not in html
    assert result["limitations"] == ["whole_table_coverage_unverified", "stewardship_unresolved"]
