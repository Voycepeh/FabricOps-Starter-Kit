"""Principle-led assessment boundaries; mocked providers do not measure AI accuracy."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tests.helpers import assessment_response
from fabricops_kit import GovernanceConfig
from fabricops_kit.data_contract import shared


def evidence(*names):
    """Build complete aggregate evidence with no business values."""
    return {"profile_scope": "full_table", "profile": [
        {"COLUMN_NAME": name, "DATA_TYPE": "string", "ROW_COUNT": 3} for name in names]}


def context(**policy):
    """Authorize a mocked endpoint independently of the example catalogue."""
    return {"scope_workspace_id": "test", "config": SimpleNamespace(governance_config=GovernanceConfig(
        ai_enrichment={"enabled": True}, sensitivity_assessment={"ai_endpoint_approved": True, **policy}))}


def reply(*labels, dataset=None, reason="The evidence needs reviewer confirmation."):
    """Return the exact bounded response contract without invented model execution."""
    return {"columns": [{"ref": f"c{i}", "classification": label, "personal": None, "sensitive": None,
                          "rationale": reason} for i, label in enumerate(labels)],
            "dataset_classification": dataset, "dataset_rationale": reason}


def test_grouped_skill_preserves_all_58_cases_without_an_executable_answer_key():
    """Keep cases complete, packaged and explicitly illustrative."""
    skill = shared.load_sensitivity_assessment_skill()
    cases = [case for group in skill["groups"] for case in group["examples"]]
    assert len(cases) == len({case["id"] for case in cases}) == 58
    assert {case["id"] for case in cases} == {
        *(f"C{i:02}" for i in range(1, 39)), *(f"T{i:02}" for i in range(1, 19)), "S01", "S02"}
    assert len(skill["groups"]) == 6 and len(skill["sha256"]) == 64
    assert all("expected" not in case and "classification" not in case for case in cases)
    assert "not executable" in skill["instructions"]
    policy = GovernanceConfig().sensitivity_assessment
    assert policy["categories"] == {} and policy["combinations"] == [] and policy["rules"] == []


@pytest.mark.parametrize("name", ["amount", "salary", "private_salary", "c_014", "Student ID"])
@pytest.mark.parametrize("meaning", ["Published public totals", "Internal planning budget", "Individual employee pay"])
def test_names_and_descriptions_alone_do_not_establish_a_classification(name, meaning, monkeypatch):
    """Identical names can mean different things and renaming changes no authority."""
    monkeypatch.setattr(shared, "invoke_fabric_ai", Mock(side_effect=shared.AIExecutionError("unavailable")))
    result = shared.assess_sensitivity_profile(evidence(name), column_definitions={name: {
        "description": meaning, "category": "new business meaning"}})
    assert result["classification"] is None and result["columns"][0]["classification"] is None
    assert result["human_review_required"] and result["ai_status"] == "execution_failed"
    assert result["suggested_classification"] is None


def test_former_category_pair_is_not_a_default_disclosure_rule():
    """An illustrative staff-ID/statistics pair is not evidence of actual linkage."""
    result = shared.assess_sensitivity_profile(evidence("staff", "band"), column_definitions={
        "staff": {"category": "institutional_identifier"}, "band": {"category": "deidentified_employment_statistics"}})
    assert result["classification"] is None
    assert not any(item["code"] == "sensitive_combination" for item in result["dataset_findings"])


def test_ai_uses_grouped_skill_and_permitted_semantics_for_unfamiliar_categories(monkeypatch):
    """Assess all supplied context rather than matching the example vocabulary."""
    calls = []
    def provider(prompt, **_):
        calls.append(prompt)
        answer = reply("Confidential", "Restricted", dataset="Confidential",
                       reason="The described compensation can be linked to a staff reference.")
        answer["columns"][0].update(business_category="employee compensation in another language", personal=True, sensitive=True)
        return assessment_response(prompt, answer)
    monkeypatch.setattr(shared, "invoke_fabric_ai", provider)
    result = shared.assess_sensitivity_profile(evidence("c_014", "reference"),
        column_definitions={"c_014": {"description": "Individual employee compensation", "category": "unfamiliar meaning"}},
        context=context(ai_allow_descriptions=True))
    supplied = json.loads(calls[0].rsplit("\n", 1)[1])
    assert len(calls) == 1 and sum(len(g["examples"]) for g in supplied["teaching_examples"]) == 58
    assert supplied["columns"][0]["column_name"] == "c_014"
    assert supplied["columns"][0]["description"] == "Individual employee compensation"
    assert result["ai_status"] == "completed" and result["human_review_required"]
    assert result["columns"][0]["suggested_business_category"] == "employee compensation in another language"
    assert result["columns"][0]["rationale"].startswith("The described compensation")
    assert result["dataset_rationale"] == "The described compensation can be linked to a staff reference."
    finding = next(f for f in result["dataset_findings"] if f["code"] == "ai_disclosure_assessment")
    assert finding["skill"]["sha256"] == shared.load_sensitivity_assessment_skill()["sha256"]


def test_requested_ai_reviews_approved_columns_but_cannot_change_the_approval(monkeypatch):
    """Resolved columns remain context for a dataset-level AI risk assessment."""
    monkeypatch.setattr(shared, "assessment_contract_evidence", lambda *_: {"classification": "Restricted",
        "columns": {name: {"classification": "Restricted"} for name in ("alpha", "beta")}})
    calls = []
    def provider(prompt, **_):
        calls.append(prompt)
        return assessment_response(prompt, reply("Confidential", "Unclassified", dataset="Confidential"))
    monkeypatch.setattr(shared, "invoke_fabric_ai", provider)
    result = shared.assess_sensitivity_profile(evidence("alpha", "beta"), context=context())
    assert len(json.loads(calls[0].rsplit("\n", 1)[1])["columns"]) == 2
    assert result["classification"] == "Confidential"
    assert result["approved_classification"] == "Restricted"
    assert all(c["approved_classification"] == "Restricted" for c in result["columns"])
    assert [c["classification"] for c in result["columns"]] == ["Confidential", "Unclassified"]
    assert result["minimum_handling_classification"] == "Confidential" and result["human_review_required"]


@pytest.mark.parametrize("malformation", ["missing_column", "unknown_ref", "duplicate", "bad_label", "no_reason", "oversized"])
def test_invalid_or_partial_ai_response_never_becomes_a_valid_assessment(monkeypatch, malformation):
    """Validate the entire response before mutating any column."""
    answer = reply("Confidential", "Restricted")
    if malformation == "missing_column":
        answer["columns"].pop()
    elif malformation == "unknown_ref":
        answer["columns"][1]["ref"] = "not_supplied"
    elif malformation == "duplicate":
        answer["columns"][1]["ref"] = "c0"
    elif malformation == "bad_label":
        answer["columns"][1]["classification"] = "made up"
    elif malformation == "no_reason":
        answer["columns"][1]["rationale"] = ""
    raw = " " * 64001 if malformation == "oversized" else json.dumps(answer)
    monkeypatch.setattr(shared, "invoke_fabric_ai", lambda *_, **__: raw)
    result = shared.assess_sensitivity_profile(evidence("one", "two"), context=context())
    assert result["ai_status"] == "invalid_response" and result["classification"] is None
    assert all(c["classification"] is None and c["assessment_method"] == "incomplete" for c in result["columns"])


def test_permission_boundary_hides_freeform_meanings_and_descriptions(monkeypatch):
    """A freeform category must not bypass description-sharing approval."""
    calls = []
    def provider(prompt, **_):
        calls.append(prompt)
        return assessment_response(prompt, reply(None))
    monkeypatch.setattr(shared, "invoke_fabric_ai", provider)
    result = shared.assess_sensitivity_profile(evidence("private_schema_sentinel"),
        column_definitions={"private_schema_sentinel": {"description": "private_description_sentinel",
                                                       "category": "private_category_sentinel"}}, context=context())
    assert not any(value in calls[0] for value in ("private_schema_sentinel", "private_description_sentinel", "private_category_sentinel"))
    assert result["ai_status"] == "completed" and result["classification"] is None


def test_provider_failure_leaves_classification_unknown_and_preserves_handling(monkeypatch):
    """An unavailable provider cannot turn a failed call into a semantic conclusion."""
    def provider(*_, **__):
        raise RuntimeError("unavailable")
    monkeypatch.setattr(shared, "invoke_fabric_ai", provider)
    result = shared.assess_sensitivity_profile(evidence("opaque"), context=context())
    assert result["ai_status"] == "execution_failed" and result["classification"] is None
    assert result["minimum_handling_classification"] is None and result["human_review_required"]


def test_wide_requested_assessment_reports_its_limit_without_calling_the_provider(monkeypatch):
    """An oversized prompt must report its budget without partial assessment."""
    monkeypatch.setattr(shared, "invoke_fabric_ai", lambda *_, **__: pytest.fail("Wide AI request was not bounded"))
    result = shared.assess_sensitivity_profile(evidence(*(f"field_{i}" for i in range(1000))), context=context())
    assert result["ai_status"] == "request_limit" and result["human_review_required"]
    assert any(f["code"] == "ai_assessment_incomplete" for f in result["dataset_findings"])
    assert "1000 eligible columns" in result["ai_error_message"]
    assert "200,000-character request limit" in result["ai_error_message"]
    assert "No columns were assessed" in result["ai_error_message"]
    assert len(result["columns"]) == 1000
    from fabricops_kit.pipeline.shared import sensitivity_presentation
    assert result["ai_error_message"] in sensitivity_presentation(result)


def test_all_business_columns_are_assessed_together_without_technical_fields(monkeypatch):
    """Keep combination context beyond 100 columns and reuse profiling exclusions."""
    business = [*(f"business_{i}" for i in range(150)), "job_id", "source_system", "_business_note"]
    technical = ["_committed_at", "_WORKSPACE_ID", "_pipeline_run_id", "_fabricops_custom", "_dq_custom"]
    calls = []

    def provider(prompt, **_):
        calls.append(prompt)
        return assessment_response(prompt, reply(*(["Restricted"] * len(business)), dataset="Confidential"))

    monkeypatch.setattr(shared, "invoke_fabric_ai", provider)
    result = shared.assess_sensitivity_profile(evidence(*business, *technical),
        column_definitions={**{name: {"description": name} for name in technical},
                            "_fabricops_definition_only": {"description": "Excluded"}}, context=context(ai_allow_descriptions=True))
    assert len(calls) == 1
    assert result["ai_status"] == "completed"
    assert [column["column_name"] for column in result["columns"]] == business
    assert result["classification"] == "Confidential"
    prompt_context = json.loads(calls[0].splitlines()[-1])
    assert [column["column_name"] for column in prompt_context["columns"]] == business
    assert all(name not in calls[0] for name in technical)


def test_sample_values_cannot_be_echoed_as_ai_reasoning(monkeypatch):
    """Validate explanations before mutating a result, including dataset reasoning."""
    monkeypatch.setattr(shared, "load_profile_sample", lambda **_: {"capture_status": "captured", "rows": [{"opaque": "private@example.test"}]})
    answer = reply("Confidential", reason="private@example.test identifies a person.")
    monkeypatch.setattr(shared, "invoke_fabric_ai", lambda prompt, **__: assessment_response(prompt, answer))
    result = shared.assess_sensitivity_profile(evidence("opaque"), ai_sample_values=True,
        context=context(ai_allow_value_samples=True))
    assert result["ai_status"] == "invalid_response" and result["classification"] is None
    assert "private@example.test" not in json.dumps(result)


def test_ai_receives_a_reviewers_explicit_linkage_fact(monkeypatch):
    """Ruled-out linkage must not disappear into an absence of positive signals."""
    calls = []
    def provider(prompt, **_):
        calls.append(prompt)
        return assessment_response(prompt, reply(None, None))
    monkeypatch.setattr(shared, "invoke_fabric_ai", provider)
    shared.assess_sensitivity_profile(evidence("one", "two"), sensitive_linkage=False, context=context())
    assert json.loads(calls[0].rsplit("\n", 1)[1])["sensitive_linkage"] is False


@pytest.mark.parametrize("failures", [1, 2, 3])
@pytest.mark.parametrize("fault", ["json", "schema", "semantics"])
def test_invalid_assessment_retries_same_request_without_replaying_evidence(monkeypatch, failures, fault):
    """Retry bounded invalid replies atomically using the same permitted request."""
    loader = Mock(return_value={"capture_status": "unavailable", "reason": "sample_not_published", "rows": []})
    monkeypatch.setattr(shared, "load_profile_sample", loader)
    prompts = []
    def provider(prompt, **kwargs):
        prompts.append(prompt)
        assert kwargs["persist_usage"] is False
        answer = reply("Restricted", "Restricted", dataset="Restricted")
        if len(prompts) <= failures:
            if fault == "json":
                return "BROKEN_PRIVATE_RESPONSE"
            if fault == "schema":
                answer["columns"][0]["personal"] = "not a boolean"
            else:
                answer["columns"][1]["ref"] = "c0"
        return assessment_response(prompt, answer)
    monkeypatch.setattr(shared, "invoke_fabric_ai", provider)
    result = shared.assess_sensitivity_profile(evidence("one", "two"),
        context=context(ai_allow_value_samples=True), persist_ai_usage=False)
    assert len(prompts) == min(failures + 1, 3)
    loader.assert_called_once()
    assert len({json.loads(p.rsplit("\n", 1)[1])["assessment_id"] for p in prompts}) == 1
    assert all("BROKEN_PRIVATE_RESPONSE" not in p for p in prompts)
    assert all(p.endswith(prompts[0]) for p in prompts)
    if failures < 3:
        assert result["ai_status"] == "completed" and result["classification"] == "Restricted"
        assert result["ai_error_code"] is None
    else:
        assert result["ai_status"] == "invalid_response" and result["classification"] is None
        assert "3 attempts" in result["ai_error_message"]
        assert all(c["classification"] is None for c in result["columns"])


def test_retry_stops_on_configuration_failure(monkeypatch):
    """A configuration failure after invalid JSON is surfaced without further retries."""
    provider = Mock(side_effect=["bad JSON", shared.AIConfigurationError("PRIVATE_DETAIL")])
    monkeypatch.setattr(shared, "invoke_fabric_ai", provider)
    result = shared.assess_sensitivity_profile(evidence("one"), context=context())
    assert provider.call_count == 2
    assert result["ai_status"] == "configuration_error" and result["classification"] is None
    assert "PRIVATE_DETAIL" not in json.dumps(result)
