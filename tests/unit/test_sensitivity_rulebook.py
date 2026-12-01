"""Safe generic rule authoring, ranked levels and advisory assessment semantics."""

from dataclasses import replace
import importlib
import json
from unittest.mock import Mock

import pytest

from fabricops_kit import GovernanceConfig
from tests.helpers import explicit_sensitivity_policy
from fabricops_kit.config.shared import (
    sensitivity_name_matches, sensitivity_policy_settings, validate_sensitivity_rule,
)
from fabricops_kit.data_contract import shared as contracts


def rule(**changes):
    """Return one generic non-sensitive authoring fixture."""
    return {"name": "Embargoed information", "signal_type": "column_name", "match_type": "contains_token",
        "terms": ["embargo"], "suggested_classification": "Confidential",
        "explanation": "Review access before publication.", **changes}


def profile(*names):
    """Build existing statistical evidence without a source DataFrame."""
    return {"profile_scope": "full_table", "profile": [{"COLUMN_NAME": name, "DATA_TYPE": "string",
        "ROW_COUNT": 10} for name in names]}


@pytest.mark.parametrize("matcher,term,yes,no", [
    ("exact", "annualSalary", "Annual_Salary", "annual_salary_code"),
    ("contains_token", "salary", "monthlySalaryBand", "salaryman"),
    ("prefix", "salary", "salary_code", "monthly_salary"),
    ("suffix", "salary", "monthly_salary", "salary_code"),
])
def test_safe_matchers_normalize_case_separators_and_boundaries(matcher, term, yes, no):
    """Safe matchers normalize case separators and boundaries."""
    assert sensitivity_name_matches(yes, matcher, [term])
    assert not sensitivity_name_matches(no, matcher, [term])


@pytest.mark.parametrize("changes", [
    {"match_type": "regex"}, {"signal_type": "python"}, {"sql": "SELECT * FROM source"},
    {"terms": ["x"]}, {"terms": ["salary", "Salary"]}, {"terms": [".*"]},
    {"enabled": "true"}, {"suggested_classification": "invented"},
    {"signal_type": "dataset_risk", "match_type": "risk_signal", "terms": ["salary"]},
    {"signal_type": "value_detector", "match_type": "detector", "terms": ["eval"]},
    {"scope": "dataset"}, {"explanation": "x" * 1001}, {"terms": ["a" * 129]},
])
def test_one_parser_rejects_unsafe_ambiguous_and_unsupported_drafts(changes):
    """One parser rejects unsafe ambiguous and unsupported drafts."""
    with pytest.raises(ValueError):
        validate_sensitivity_rule(rule(**changes), GovernanceConfig().classification_levels)


def test_json_import_bounds_duplicates_and_rule_identity():
    """Json import bounds duplicates and rule identity."""
    config = GovernanceConfig()
    with pytest.raises(ValueError, match="duplicate|Duplicate"):
        validate_sensitivity_rule('{"name":"a","name":"b"}', config.classification_levels)
    with pytest.raises(ValueError, match="16 KiB"):
        validate_sensitivity_rule(" " * 16385, config.classification_levels)
    first = config.with_sensitivity_rule(json.dumps(rule()), requirement="Protect embargoed data")
    identifier = first.sensitivity_assessment["rules"][-1]["rule_id"]
    with pytest.raises(ValueError, match="already exists"):
        first.with_sensitivity_rule(rule(), requirement="Duplicate")
    with pytest.raises(ValueError, match="duplicate|Duplicate"):
        first.with_sensitivity_rule(rule(name="Different title"), requirement="Same matcher")
    edited = first.with_sensitivity_rule(rule(rule_id=identifier, terms=["private_material"]),
        requirement="Revise matcher", replace_existing=True)
    assert edited.sensitivity_assessment["rules"][-1]["rule_id"] == identifier
    assert len(first.sensitivity_assessment["rules"]) == len(edited.sensitivity_assessment["rules"])


def test_four_plus_levels_roundtrip_rules_conflicts_and_approved_precedence(monkeypatch):
    """Four plus levels roundtrip rules conflicts and approved precedence."""
    config = GovernanceConfig().with_classification_levels({**GovernanceConfig().classification_levels,
        "Secret": "Additional organizational controls", "Critical": "Highest organizational protection"})
    config = config.with_sensitivity_rule(rule(suggested_classification="Secret"), requirement="Embargo review")
    config = config.with_sensitivity_rule(rule(name="Overlapping exact rule", match_type="exact",
        terms=["embargo_report"], suggested_classification="Critical"), requirement="Critical review")
    config = GovernanceConfig(**sensitivity_policy_settings(config))
    monkeypatch.setattr(contracts, "assessment_contract_evidence", lambda *_: {
        "classification": "Restricted", "columns": {"embargo_report": {"classification": "Restricted"}}})
    result = contracts.assess_sensitivity_profile(profile("embargo_report"), policy_override=config)
    assert result["classification"] == "Restricted"
    assert result["highest_included_classification"] == "Restricted"
    assert result["suggested_classification"] == "Critical"
    assert result["columns"][0]["approved_classification"] == "Restricted"
    assert "conflicting_rule_suggestions" in result["columns"][0]["evidence"]
    assert result["human_review_required"]


def test_rule_names_and_patterns_stay_provisional_without_ai_or_source_actions(monkeypatch):
    """Rule names and patterns stay provisional without ai or source actions."""
    monkeypatch.setattr(contracts, "invoke_fabric_ai", Mock(side_effect=AssertionError("Unexpected AI")))
    monkeypatch.setattr(contracts, "_scan_sensitivity_values", Mock(side_effect=AssertionError("Unexpected scan")))
    evidence = profile("monthlySalary", "opaque")
    evidence["profile"][1]["MIN_VALUE"] = "4111111111111111"
    result = contracts.assess_sensitivity_profile(evidence)
    assert result["classification"] is None
    assert result["suggested_classification"] == "Confidential"
    assert all(column["classification"] is None and column["category"] is None for column in result["columns"])
    assert all(column["human_review_required"] for column in result["columns"])
    assert result["dataset_risk"]["identifiability"] == "not_verified"


def test_levels_require_explicit_protective_migrations_and_preserve_retained_contracts():
    """Levels require explicit protective migrations and preserve retained contracts."""
    config = GovernanceConfig(sensitivity_assessment=explicit_sensitivity_policy(include_signal_rules=True))
    renamed = {"Public": "Approved release", "Restricted": "Internal", "Confidential": "Sensitive"}
    with pytest.raises(ValueError, match="explicit protective replacement"):
        config.with_classification_levels(renamed)
    with pytest.raises(ValueError, match="retained Data Contract"):
        config.with_classification_levels(renamed, renames={"Unclassified": "Public"}, in_use={"Unclassified"})
    candidate = config.with_classification_levels(renamed, renames={"Unclassified": "Public"})
    assert candidate.sensitivity_assessment["categories"]["authorised_public_release"]["classification"] == "Public"
    reordered = dict(reversed(list(config.classification_levels.items())))
    with pytest.raises(ValueError, match="protective order"):
        config.with_classification_levels(reordered)
    assert list(config.with_classification_levels(reordered, review_reordering=True).classification_levels) == list(reordered)
    with pytest.raises(ValueError, match="downgrade"):
        config.with_classification_levels({"Unclassified": "Public", "Restricted": "Internal"},
            renames={"Confidential": "Restricted"})


def test_group_threshold_does_not_establish_safety_and_compilation_is_separate():
    """Group threshold does not establish safety and compilation is separate."""
    result = contracts.assess_dataset_disclosure_risk({"count": {"is_personal_data": False,
        "is_sensitive_data": False}}, [{"code": "group_size_not_anonymity_proof"}])
    assert result["human_review_required"]
    assert result["identifiability"] == "not_verified"
    assert result["group_size_evidence"] == "measured_not_proof_of_anonymity"
    assert result["signals"] == []


def test_retained_contract_levels_use_metadata_only_and_fail_closed(monkeypatch):
    """Retained contract levels use metadata only and fail closed."""
    read = Mock(return_value=[{"contract_payload_json": json.dumps({"enrichment": [{
        "enrichment_type": "Classification", "value": "Secret"}]})}])
    monkeypatch.setattr(contracts, "_assessment_frame", read)
    assert contracts.classification_levels_in_use({}, spark_session=object()) == {"Secret"}
    assert read.call_args.args[0] == "METADATA_DATA_CONTRACT"
    read.return_value = [{"contract_payload_json": "invalid"}]
    with pytest.raises(ValueError, match="retained Data Contract"):
        contracts.classification_levels_in_use({}, spark_session=object())


def test_widget_manual_edit_delete_import_test_publish_and_custom_levels(monkeypatch):
    """Widget manual edit delete import test publish and custom levels."""
    module = importlib.import_module("fabricops_kit.widgets.widget_sensitivity_settings")
    governance = GovernanceConfig()
    monkeypatch.setattr(module, "resolve_fabric_context", lambda **_: ({}, "gov", {}))
    monkeypatch.setattr(module, "resolve_sensitivity_policy", lambda *_, **__: (governance, {"source": "default"}))
    monkeypatch.setattr(module, "read_governance_settings", lambda *_, **__: None)
    monkeypatch.setattr(module, "get_spark_session", lambda **_: object())
    monkeypatch.setattr(module.shared.WidgetStartup, "display", lambda *args: None)
    monkeypatch.setattr(module, "classification_levels_in_use", lambda *_, **__: {"Confidential"})
    assess = Mock(return_value={"limitations": [], "columns": [], "minimum_handling_classification": "Secret",
        "human_review_required": True, "dataset_findings": []})
    monkeypatch.setattr(module, "assess_sensitivity_profile", assess)
    publish = Mock(return_value={"revision": 1})
    monkeypatch.setattr(module, "publish_governance_settings", publish)
    ai = Mock(side_effect=AssertionError("AI must remain explicit"))
    monkeypatch.setattr(module, "suggest_sensitivity_rule", ai)
    ui = module.widget_sensitivity_settings(profile_result=profile("embargo"))
    c, a = ui["controls"], ui["actions"]
    c["level_name"].value = "Secret"
    c["level_description"].value = "Special organizational protection"
    a["level"]("add")
    assert "Secret" in c["classification"].options
    a["new"]()
    for key, value in (("name", "Embargo"), ("terms", "embargo"), ("classification", "Secret"),
                       ("explanation", "Review before publication.")):
        c[key].value = value
    a["add"]()
    a["test"]()
    draft = assess.call_args.kwargs["policy_override"]
    identifier = draft.sensitivity_assessment["rules"][-1]["rule_id"]
    assert draft.sensitivity_assessment["rules"][-1]["suggested_classification"] == "Secret"
    a["edit"](identifier)
    c["terms"].value = "embargo, nonpublic"
    assert c["publish"].disabled
    a["add"]()
    a["delete"](identifier)
    c["imported"].value = json.dumps(rule(name="Imported embargo", suggested_classification="Secret"))
    a["validate"]()
    assert not c["adopt"].disabled
    publish.assert_not_called()
    a["adopt"]()
    c["requirement"].value = "Protect embargoed information"
    prompt = a["prompt"]()
    assert "Secret" in prompt and "schema" in prompt and "observed_values" not in prompt
    with pytest.raises(ValueError, match="Enable AI authoring"):
        a["suggest"]()
    ai.assert_not_called()
    a["test"]()
    a["publish"]()
    assert publish.call_count == 1
    assert publish.call_args.kwargs["expected_revision"] == 0
    assert "Secret" in publish.call_args.args[1]["classification_levels"]
    c["level"].value = "Confidential"
    c["migration"].value = "Secret"
    with pytest.raises(ValueError, match="retained Data Contract"):
        a["level"]("retire")
    ui["widget"].close()


def test_disabled_rule_has_no_name_effect():
    """Disabled rule has no name effect."""
    config = GovernanceConfig(sensitivity_assessment={"rules": [rule(enabled=False)]})
    result = contracts.assess_sensitivity_profile(profile("embargo"), policy_override=config)
    assert result["suggested_classification"] == "Restricted"
    assert result["columns"][0]["rule_findings"] == []
    assert replace(config).sensitivity_assessment["rulebook_version"] == 1


def test_format_observations_are_separate_from_explicit_classification_rules():
    """Disabling an authored rule does not assert that a value format is absent."""
    config = GovernanceConfig(sensitivity_assessment={"detectors": ["email"]})
    assert config.sensitivity_assessment["rules"] == []
    evidence = profile("opaque")
    evidence["profile"][0]["MIN_VALUE"] = "member@example.test"
    result = contracts.assess_sensitivity_profile(evidence, policy_override=config)
    assert result["columns"][0]["value_signals"] == ["email"]
    assert result["classification"] is None and result["suggested_classification"] == "Confidential"
    assert result["columns"][0]["rule_findings"] == []
    evidence["profile"][0]["MIN_VALUE"] = "4111111111111111"
    result = contracts.assess_sensitivity_profile(evidence, policy_override=config)
    assert result["columns"][0]["value_signals"] == [] and result["classification"] is None


def test_dataset_risk_does_not_overwrite_an_approved_dataset_label(monkeypatch):
    """Keep an approval and the separate higher handling recommendation visible."""
    monkeypatch.setattr(contracts, "assessment_contract_evidence", lambda *_: {
        "classification": "Restricted", "columns": {"amount": {"classification": "Restricted"}}})
    result = contracts.assess_sensitivity_profile(profile("amount"), sensitive_linkage=True)
    assert result["classification"] == result["approved_classification"] == "Restricted"
    assert result["suggested_classification"] == "Confidential"
    assert result["dataset_risk"]["identifiability"] == "identified"
    assert result["human_review_required"]


def test_integrated_ai_draft_uses_the_same_validator_without_publication(monkeypatch):
    """Untrusted AI output never bypasses the manual/import validation path."""
    from fabricops_kit.widgets import enrichment_shared
    invoke = Mock(return_value=json.dumps(rule()))
    monkeypatch.setattr(enrichment_shared, "invoke_fabric_ai", invoke)
    result = enrichment_shared.suggest_sensitivity_rule(GovernanceConfig(), requirement="Protect embargoed names")
    assert validate_sensitivity_rule(result, GovernanceConfig().classification_levels)["name"] == rule()["name"]
    assert "raw rows" in invoke.call_args.args[0]
    invoke.return_value = json.dumps(rule(match_type="regex"))
    with pytest.raises(ValueError, match="supported matcher"):
        enrichment_shared.suggest_sensitivity_rule(GovernanceConfig(), requirement="Protect embargoed names")


@pytest.mark.parametrize(("match", "terms", "text"), [
    ("exact", ["work_email"], "a column name matches any of ‘work_email’"),
    ("contains_token", ["salary"], "contains any of these whole words"),
    ("prefix", ["private"], "starts with"),
    ("suffix", ["private"], "ends with"),
    ("detector", ["payment_card", "nric_fin"], "payment card numbers, singapore nric or fin identifiers"),
    ("risk_signal", ["unknown_identifiability"], "it is unclear whether sensitive information can be linked to a person"),
    ("risk_signal", ["small_groups"], "fewer than 7 people"),
])
def test_rule_descriptions_explain_conditions_without_internal_codes(match, terms, text):
    """Readable conditions retain custom labels and the configured group threshold."""
    from fabricops_kit.config.shared import sensitivity_rule_description
    description = sensitivity_rule_description({"match_type": match, "terms": terms,
        "suggested_classification": "Secret"}, small_group_minimum=7)
    assert text in description and "suggest Secret." in description
    if match in {"detector", "risk_signal"}:
        assert all(term not in description for term in terms if "_" in term)
    if "small_groups" in terms:
        assert "not proof of anonymity" in description


def test_widget_readable_choices_round_trip_codes_and_invalidate_test(monkeypatch):
    """Checkbox labels remain readable while persisted rules keep validated codes."""
    module = importlib.import_module("fabricops_kit.widgets.widget_sensitivity_settings")
    monkeypatch.setattr(module, "resolve_fabric_context", lambda **_: ({}, "gov", {}))
    monkeypatch.setattr(module, "resolve_sensitivity_policy", lambda *_, **__: (GovernanceConfig(sensitivity_assessment=explicit_sensitivity_policy(include_signal_rules=True)), {"source": "notebook"}))
    monkeypatch.setattr(module, "read_governance_settings", lambda *_, **__: None)
    monkeypatch.setattr(module, "get_spark_session", lambda **_: object())
    monkeypatch.setattr(module.shared.WidgetStartup, "display", lambda *args: None)
    assess = Mock(return_value={"limitations": [], "columns": [], "minimum_handling_classification": "Confidential",
        "human_review_required": True, "dataset_findings": []})
    monkeypatch.setattr(module, "assess_sensitivity_profile", assess)
    ui = module.widget_sensitivity_settings(profile_result=profile("work_email"))
    c, a = ui["controls"], ui["actions"]
    a["edit"]("default_salary")
    assert c["matcher"].value == "contains_token"
    a["edit"]("default_email")
    choices = c["condition_choices"]
    assert choices["email"].value and choices["email"].description == "Email addresses"
    assert c["terms"].layout.display == "none" and c["matcher"].layout.display == "none"
    choices["payment_card"].value = True
    a["add"]()
    a["test"]()
    draft = assess.call_args.kwargs["policy_override"]
    updated = next(rule for rule in draft.sensitivity_assessment["rules"] if rule["rule_id"] == "default_email")
    assert updated["terms"] == ["email", "payment_card"]
    assert not c["publish"].disabled
    a["edit"]("default_unknown_identifiability")
    assert choices["unknown_identifiability"].value and c["publish"].disabled
    assert choices["email"].layout.display == "none"
    assert "unknown_identifiability" not in choices["unknown_identifiability"].description
    choices["unknown_identifiability"].value = False
    with pytest.raises(ValueError, match="Choose at least one"):
        a["add"]()
    choices["unknown_identifiability"].value = True
    choices["small_groups"].value = True
    a["add"]()
    a["test"]()
    draft = assess.call_args.kwargs["policy_override"]
    updated = next(rule for rule in draft.sensitivity_assessment["rules"] if rule["rule_id"] == "default_unknown_identifiability")
    assert updated["terms"] == ["unknown_identifiability", "small_groups"]


def test_rulebook_defaults_actions_and_prompt_download_are_readable_and_do_not_call_ai(monkeypatch):
    """Expose real defaults, a labelled example and four separate authoring choices."""
    import base64
    import re
    module = importlib.import_module("fabricops_kit.widgets.widget_sensitivity_settings")
    monkeypatch.setattr(module, "resolve_fabric_context", lambda **_: ({}, "gov", {}))
    monkeypatch.setattr(module, "resolve_sensitivity_policy", lambda *_, **__: (GovernanceConfig(), {"source": "default"}))
    monkeypatch.setattr(module, "read_governance_settings", lambda *_, **__: None)
    monkeypatch.setattr(module, "get_spark_session", lambda **_: object())
    monkeypatch.setattr(module.shared.WidgetStartup, "display", lambda *args: None)
    ai = Mock(side_effect=AssertionError("Preparing a prompt must not call AI"))
    monkeypatch.setattr(module, "suggest_sensitivity_rule", ai)
    ui = module.widget_sensitivity_settings(profile_result=profile("opaque"))
    c = ui["controls"]
    assert [button.description for button in c["authoring_actions"]] == [
        "Draft via AI", "Add Manually", "Download Prompt", "Import rule"]
    defaults = c["defaults"].value
    assert "Default classifications" in defaults and "Example rule — not active" in defaults
    assert "<b>Confidential</b>" in defaults and "classification guidance and examples" in defaults
    assert not any(text in defaults for text in ("AI endpoint", "AI descriptions", "AI sample", "Assessment skill", "category mappings"))
    c["authoring_actions"][2].click()
    href = re.search(r'base64,([^\"]+)', c["prompt_download"].value)[1]
    text = base64.b64decode(href).decode("utf-8")
    assert "schema" in text and "Confidential" in text and "organization-specific" in text
    assert 'download="fabricops-sensitivity-rule-prompt.txt"' in c["prompt_download"].value
    c["requirement"].value = "Protect unpublished procurement bids until the embargo ends."
    assert "procurement bids" in ui["actions"]["prompt"]()
    c["authoring_actions"][3].click()
    assert c["requirement"].layout.display == "none" and c["imported"].layout.display != "none"
    ai.assert_not_called()
    assert c["publish"].disabled


def test_rule_drafting_reuses_ai_parameters_and_usage_logs_without_policy_approval(monkeypatch):
    """Explicit rule drafting shares the Contract AI settings and measured usage renderer."""
    module = importlib.import_module("fabricops_kit.widgets.widget_sensitivity_settings")
    governance = GovernanceConfig(ai_enrichment={"enabled": True})
    monkeypatch.setattr(module, "resolve_fabric_context", lambda **_: ({}, "gov", {}))
    monkeypatch.setattr(module, "resolve_sensitivity_policy", lambda *_, **__: (governance, {"source": "default"}))
    monkeypatch.setattr(module, "read_governance_settings", lambda *_, **__: None)
    monkeypatch.setattr(module, "get_spark_session", lambda **_: object())
    monkeypatch.setattr(module.shared.WidgetStartup, "display", lambda *args: None)
    publish = Mock()
    monkeypatch.setattr(module, "publish_governance_settings", publish)
    def draft(_policy, **request):
        assert request["ai_config"]["model_deployment_name"] == "gpt-5.1"
        assert request["ai_config"]["reasoning_effort"] == "low"
        assert request["ai_config"]["verbosity"] == "high"
        assert request["requirement"] == "Protect unpublished bids"
        request["usage"].append({"operation": "sensitivity_rule_ai", "model": "gpt-5.1",
            "statistics": [{"model": "gpt-5.1", "input_tokens": 100, "output_tokens": 20}]})
        return json.dumps(rule())
    ai = Mock(side_effect=draft)
    monkeypatch.setattr(module, "suggest_sensitivity_rule", ai)
    ui = module.widget_sensitivity_settings(profile_result=profile("opaque"),
        ai_model="gpt-5.1", ai_reasoning_effort="low", ai_verbosity="high")
    c = ui["controls"]
    ai.assert_not_called()
    assert not governance.sensitivity_assessment["ai_endpoint_approved"]
    assert ui["ai_usage"] == [] and "No AI requests" in c["ai_usage"].value
    c["requirement"].value = "Protect unpublished bids"
    c["ai"].click()
    assert len(ui["ai_usage"]) == 1 and not c["adopt"].disabled
    assert "100" in c["ai_usage"].value and "Sensitivity rule draft" in c["ai_usage"].value
    c["top_nav"].value = "Logs"
    assert c["authoring_view"].layout.display == "none" and c["logs_view"].layout.display == ""
    ai.side_effect = RuntimeError("private provider detail")
    c["ai"].click()
    assert "Try again or add the rule manually" in c["status"].value
    assert "private provider detail" not in c["status"].value
    assert ui["_ai_diagnostics"]["sensitivity_rule_ai"]
    assert not c["ai"].disabled and c["adopt"].disabled and len(ui["ai_usage"]) == 1
    publish.assert_not_called()
