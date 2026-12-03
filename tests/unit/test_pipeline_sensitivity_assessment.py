"""Routine pipeline profiling is evidence-only; sensitivity is an explicit review."""

import inspect
from unittest.mock import Mock

import pytest

from tests.helpers import assessment_response

from fabricops_kit import assess_data_sensitivity, profile_table
from fabricops_kit.pipeline import shared


@pytest.mark.parametrize("func", [
    shared.schedule_table_profiling,
    shared.schedule_file_profiling,
    shared.execute_table_profile,
])
def test_scheduled_profiling_has_no_automatic_classification(func):
    """Prevent reintroducing advisory sensitivity processing during Read/Write."""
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
def test_assessment_summary_shows_actual_reason_once_with_diagnostics_collapsed(classification):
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
    assert html.index("Employee pay &amp;") < html.index("<details>")
    assert "<details><summary>Assessment details</summary>" in html
    assert "sample unavailable" in html and "Review required." not in html
    assert "Needs review" in html if classification is None else "Dataset classification: Confidential" in html
