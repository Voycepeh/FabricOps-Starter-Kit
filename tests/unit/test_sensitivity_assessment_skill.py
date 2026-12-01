"""Principle-led assessment boundaries; mocked providers do not measure AI accuracy."""

import json
from types import SimpleNamespace

import pytest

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
    assert "not an executable rule" in skill["instructions"]
    policy = GovernanceConfig().sensitivity_assessment
    assert policy["categories"] == {} and policy["combinations"] == [] and policy["rules"] == []


@pytest.mark.parametrize("name", ["amount", "salary", "private_salary", "c_014", "Student ID"])
@pytest.mark.parametrize("meaning", ["Published public totals", "Internal planning budget", "Individual employee pay"])
def test_names_and_descriptions_alone_do_not_establish_a_classification(name, meaning, monkeypatch):
    """Identical names can mean different things and renaming changes no authority."""
    monkeypatch.setattr(shared, "invoke_fabric_ai", lambda *_, **__: pytest.fail("AI must be explicit"))
    result = shared.assess_sensitivity_profile(evidence(name), column_definitions={name: {
        "description": meaning, "category": "new business meaning"}})
    assert result["classification"] is None and result["columns"][0]["classification"] is None
    assert result["human_review_required"] and result["ai_status"] == "disabled"
    assert result["suggested_classification"] == "Restricted"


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
        return json.dumps(answer)
    monkeypatch.setattr(shared, "invoke_fabric_ai", provider)
    result = shared.assess_sensitivity_profile(evidence("c_014", "reference"), use_ai=True,
        column_definitions={"c_014": {"description": "Individual employee compensation", "category": "unfamiliar meaning"}},
        context=context(ai_allow_descriptions=True))
    supplied = json.loads(calls[0].rsplit("\n", 1)[1])
    assert len(calls) == 1 and sum(len(g["examples"]) for g in supplied["teaching_examples"]) == 58
    assert supplied["columns"][0]["column_name"] == "c_014"
    assert supplied["columns"][0]["description"] == "Individual employee compensation"
    assert result["ai_status"] == "completed" and result["human_review_required"]
    assert result["columns"][0]["suggested_business_category"] == "employee compensation in another language"
    assert result["columns"][0]["rationale"].startswith("The described compensation")
    assert result["dataset_risk"]["identifiability"] == "identified"
    finding = next(f for f in result["dataset_findings"] if f["code"] == "ai_disclosure_assessment")
    assert finding["skill"]["sha256"] == shared.load_sensitivity_assessment_skill()["sha256"]


def test_requested_ai_reviews_approved_columns_but_cannot_change_the_approval(monkeypatch):
    """Resolved columns remain context for a dataset-level AI risk assessment."""
    monkeypatch.setattr(shared, "assessment_contract_evidence", lambda *_: {"classification": "Restricted",
        "columns": {name: {"classification": "Restricted"} for name in ("alpha", "beta")}})
    calls = []
    def provider(prompt, **_):
        calls.append(prompt)
        return json.dumps(reply("Confidential", "Unclassified", dataset="Confidential"))
    monkeypatch.setattr(shared, "invoke_fabric_ai", provider)
    result = shared.assess_sensitivity_profile(evidence("alpha", "beta"), use_ai=True, context=context())
    assert len(json.loads(calls[0].rsplit("\n", 1)[1])["columns"]) == 2
    assert result["classification"] == result["approved_classification"] == "Restricted"
    assert all(c["classification"] == c["approved_classification"] == "Restricted" for c in result["columns"])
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
    result = shared.assess_sensitivity_profile(evidence("one", "two"), use_ai=True, context=context())
    assert result["ai_status"] == "invalid_response" and result["classification"] is None
    assert all(c["classification"] is None and c["assessment_method"] == "inconclusive" for c in result["columns"])


def test_permission_boundary_hides_freeform_meanings_and_descriptions(monkeypatch):
    """A freeform category must not bypass description-sharing approval."""
    calls = []
    def provider(prompt, **_):
        calls.append(prompt)
        return json.dumps(reply(None))
    monkeypatch.setattr(shared, "invoke_fabric_ai", provider)
    result = shared.assess_sensitivity_profile(evidence("private_schema_sentinel"), use_ai=True,
        column_definitions={"private_schema_sentinel": {"description": "private_description_sentinel",
                                                       "category": "private_category_sentinel"}}, context=context())
    assert not any(value in calls[0] for value in ("private_schema_sentinel", "private_description_sentinel", "private_category_sentinel"))
    assert result["ai_status"] == "completed" and result["classification"] is None


def test_provider_failure_leaves_classification_unknown_and_preserves_handling(monkeypatch):
    """An unavailable provider cannot turn a failed call into a semantic conclusion."""
    def provider(*_, **__):
        raise RuntimeError("unavailable")
    monkeypatch.setattr(shared, "invoke_fabric_ai", provider)
    result = shared.assess_sensitivity_profile(evidence("opaque"), use_ai=True, context=context())
    assert result["ai_status"] == "provider_unavailable" and result["classification"] is None
    assert result["minimum_handling_classification"] == "Restricted" and result["human_review_required"]


def test_wide_requested_assessment_reports_its_limit_without_calling_the_provider(monkeypatch):
    """A skipped wide-table AI request must not look like a complete assessment."""
    monkeypatch.setattr(shared, "invoke_fabric_ai", lambda *_, **__: pytest.fail("Wide AI request was not bounded"))
    result = shared.assess_sensitivity_profile(evidence(*(f"field_{i}" for i in range(81))), use_ai=True, context=context())
    assert result["ai_status"] == "request_limit" and result["human_review_required"]
    assert any(f["code"] == "ai_assessment_incomplete" for f in result["dataset_findings"])


def test_sample_values_cannot_be_echoed_as_ai_reasoning(monkeypatch):
    """Validate explanations before mutating a result, including dataset reasoning."""
    monkeypatch.setattr(shared, "load_profile_sample", lambda **_: {"capture_status": "captured", "rows": [{"opaque": "private@example.test"}]})
    answer = reply("Confidential", reason="private@example.test identifies a person.")
    monkeypatch.setattr(shared, "invoke_fabric_ai", lambda *_, **__: json.dumps(answer))
    result = shared.assess_sensitivity_profile(evidence("opaque"), use_ai=True, ai_sample_values=True,
        context=context(ai_allow_value_samples=True))
    assert result["ai_status"] == "invalid_response" and result["classification"] is None
    assert "private@example.test" not in json.dumps(result)


@pytest.mark.parametrize("meaning", ["public release", "new business meaning"])
def test_freeform_meaning_cannot_bypass_an_explicit_name_requirement(meaning):
    """An unverified description is context, not permission to ignore policy."""
    policy = GovernanceConfig().with_sensitivity_rule({"name": "Embargo requirement", "signal_type": "column_name",
        "match_type": "exact", "terms": ["embargo"], "suggested_classification": "Confidential",
        "explanation": "Protect this named field until its embargo is reviewed."}, requirement="Organization requirement")
    result = shared.assess_sensitivity_profile(evidence("embargo"), column_definitions={"embargo": {"category": meaning}},
        policy_override=policy)
    assert result["minimum_handling_classification"] == "Confidential"
    assert result["columns"][0]["rule_findings"] and result["classification"] is None


def test_explicit_value_requirement_is_not_overridden_by_a_lower_category_rule():
    """Both explicit requirements are evaluated; the stronger floor wins."""
    policy = GovernanceConfig(sensitivity_assessment={"categories": {
        "business_contact": {"classification": "Restricted", "personal": False}}}).with_sensitivity_rule({
        "name": "Email requirement", "signal_type": "value_detector", "match_type": "detector", "terms": ["email"],
        "suggested_classification": "Confidential", "explanation": "All matching values require this protection."},
        requirement="Explicit organization requirement")
    profile = evidence("contact")
    profile["profile"][0]["MIN_VALUE"] = "team@example.test"
    result = shared.assess_sensitivity_profile(profile, column_definitions={"contact": {"category": "business_contact"}},
        policy_override=policy)
    assert result["classification"] == "Restricted" and result["minimum_handling_classification"] == "Confidential"
    assert result["human_review_required"]


def test_ai_receives_a_reviewers_explicit_linkage_fact(monkeypatch):
    """Ruled-out linkage must not disappear into an absence of positive signals."""
    calls = []
    def provider(prompt, **_):
        calls.append(prompt)
        return json.dumps(reply(None, None))
    monkeypatch.setattr(shared, "invoke_fabric_ai", provider)
    shared.assess_sensitivity_profile(evidence("one", "two"), use_ai=True, sensitive_linkage=False, context=context())
    assert json.loads(calls[0].rsplit("\n", 1)[1])["sensitive_linkage"] is False


def test_individually_known_columns_do_not_claim_combined_meaning_was_reviewed():
    """A maximum of column labels is a lower bound, not semantic analysis of a dataset."""
    policy = GovernanceConfig(sensitivity_assessment={"categories": {"organization-defined": {
        "classification": "Restricted", "personal": False}}})
    result = shared.assess_sensitivity_profile(evidence("first", "second"), policy_override=policy,
        column_definitions={name: {"category": "organization-defined"} for name in ("first", "second")})
    assert result["highest_included_classification"] == "Restricted"
    assert result["human_review_required"]
    assert any(f["code"] == "combined_meaning_not_assessed" for f in result["dataset_findings"])
