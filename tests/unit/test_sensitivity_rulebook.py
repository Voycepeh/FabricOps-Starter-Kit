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
