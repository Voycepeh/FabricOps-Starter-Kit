"""Check the browser calculator against the seeded FabricOps policy."""

import csv
import io
import json
from pathlib import Path

import pytest

from docs._tools.sensitivity_calculator import handle_message
from fabricops_kit import GovernanceConfig
from fabricops_kit.data_contract.shared import assess_sensitivity_profile


ASSETS = Path(__file__).resolve().parents[2] / "docs" / "assets"
SCENARIOS = json.loads((ASSETS / "sensitivity-scenarios.json").read_text())


def _message(**request):
    return json.loads(handle_message(json.dumps(request)))


def _load_scenario(case):
    return _message(action="sample", text=case["csv"], columnOnly=case.get("columnOnly", False),
                    profileScope=case.get("profileScope", "full_table"))


def test_calculator_uses_seeded_policy_for_all_requests():
    """Keep the seeded policy even if a request supplies its own settings."""
    scenario = next(case for case in SCENARIOS if case["id"] == "T04")
    loaded = _load_scenario(scenario)
    request = {"action": "assess", "profile": loaded["profile"], "definitions": scenario["definitions"],
               "sensitiveLinkage": scenario["sensitiveLinkage"]}
    default = _message(**request)
    assert default["classification"] == "Confidential"
    assert _message(**request, policy='{"sensitivity_assessment":{"combinations":[]}}') == default


def test_csv_profiles_rows_and_scans_values_beyond_the_first_five():
    """Build deterministic statistics and apply the engine to rare value matches."""
    rows = [f"{index},record-{index}," for index in range(1, 10)]
    rows.append('10,"Synthetic note, contact person@example.org",2000-01-01')
    csv_text = "\ufeffmonthly_salary,remarks,start_date\n" + "\n".join(rows)
    loaded = _message(action="dataset", text=csv_text)
    assert loaded["exampleRows"] == list(csv.reader(io.StringIO(csv_text.removeprefix("\ufeff"))))[1:11]
    assert loaded["columns"] == [
        {"column_name": "monthly_salary", "data_type": "long", "row_count": 10, "null_count": 0, "distinct_count": 10},
        {"column_name": "remarks", "data_type": "string", "row_count": 10, "null_count": 0, "distinct_count": 10},
        {"column_name": "start_date", "data_type": "date", "row_count": 10, "null_count": 9, "distinct_count": 1},
    ]
    definitions = loaded["definitions"]
    assert definitions["monthly_salary"]["headerHint"] == "payroll"
    assert definitions["remarks"]["headerHint"] is None
    assert all("category" not in definition for definition in definitions.values())
    result = _message(action="assess", profile=loaded["profile"], definitions=definitions)
    assert result["classification"] is None
    assert result["minimum_handling_classification"] == "Confidential"
    assert result["scope"]["kind"] == "full_table"
    assert result["columns"][0]["is_personal_data"] is None
    remarks = result["columns"][1]
    assert remarks["evidence"] == ["pattern_match:email"]
    assert remarks["classification"] is None
    assert remarks["minimum_handling_classification"] == "Confidential"
    assert remarks["is_personal_data"] is None
    assert "person@example.org" not in json.dumps(result)


@pytest.mark.parametrize(("header", "category"), [
    ("hr_emp_base_sal_sgd", "payroll"),
    ("hrEmployeeBaseSalarySgd", "payroll"),
    ("AP_supplier_bank_acct_no", "vendor_bank_account"),
    ("hr_emp_bank_acct_no", "employee_bank_account"),
    ("EMP_NRIC_NO", "personal_identifier"),
    ("StudentAssessmentScorePct", "academic_record"),
    ("monthly_salary_budget", None),
    ("employee_vendor_bank_account", None),
    ("personal_work_email", None),
    ("student_id_format", None),
    ("c_014", None),
])
def test_header_hints_handle_variants_and_leave_ambiguity_open(header, category):
    """Suggest recognisable terms without assigning any column category."""
    loaded = _message(action="dataset", text=f"{header}\n100\n")
    assert loaded["definitions"][header]["headerHint"] == category
    assert "category" not in loaded["definitions"][header]


def test_value_evidence_drives_handling_independently_of_header_hints():
    """Preserve the PII signal for an opaque header and a business-contact hint."""
    loaded = _message(action="dataset", text="workEmailAddress,c_014\nperson@example.org,person@example.org\n")
    definitions = loaded["definitions"]
    request = {"action": "assess", "profile": loaded["profile"], "definitions": definitions}
    result = _message(**request)
    assert definitions["workEmailAddress"]["headerHint"] == "business_contact"
    for column in result["columns"]:
        assert column["classification"] is None
        assert column["minimum_handling_classification"] == "Confidential"
        assert column["evidence"] == ["pattern_match:email"]
    definitions["workEmailAddress"]["category"] = "business_contact"
    confirmed = _message(**request)
    assert confirmed["columns"][0]["minimum_handling_classification"] == "Restricted"
    assert confirmed["columns"][1]["minimum_handling_classification"] == "Confidential"


def test_csv_profiling_preserves_identifier_strings_and_mixed_numeric_types():
    """Count distinct input values without coercing leading zeroes."""
    loaded = _message(action="dataset", text="account,balance,empty\n001,50, \n001,12.50,\n002,-8,\n")
    assert [row["data_type"] for row in loaded["columns"]] == ["string", "decimal", "unknown"]
    assert [row["distinct_count"] for row in loaded["columns"]] == [2, 3, 0]


@pytest.mark.parametrize(("text", "match"), [
    ("name,name\na,b", "unique column names"),
    ("name,email\na", "Expected 2"),
    ("name,email", "one data row"),
])
def test_dataset_rejects_malformed_csv(text, match):
    """Keep missing data, duplicate columns, and uneven rows out of assessment."""
    with pytest.raises(ValueError, match=match):
        _message(action="dataset", text=text)


@pytest.mark.parametrize(("text", "csv_input"), [
    ('{"email": {"description": "Official address", "category": "business_contact"}}', False),
    ("column_name,description,category\nemail,Official address,business_contact", True),
])
def test_dictionary_applies_explicit_definitions_to_the_dataset(text, csv_input):
    """Use user-supplied context to distinguish work contact and possible PII."""
    loaded = _message(action="dataset", text="email\nperson@example.org\n")
    definitions = _message(action="dictionary", text=text, csv=csv_input, columns=["email"])["definitions"]
    result = _message(action="assess", profile=loaded["profile"], definitions=definitions)
    assert result["classification"] == "Restricted"
    assert result["columns"][0]["is_personal_data"] is False


def test_dictionary_requires_matching_columns_and_categories():
    """Reject stale dictionary names and unsupported policy categories."""
    request = {"action": "dictionary", "csv": False, "columns": ["email"]}
    with pytest.raises(ValueError, match="does not match"):
        _message(**request, text='{"contact": "Official address"}')
    with pytest.raises(ValueError, match="configured business category"):
        _message(**request, text='{"email": {"description": "Business email", "category": "unknown"}}')
    with pytest.raises(ValueError, match="Duplicate JSON"):
        _message(**request, text='{"email": "Official address", "email": "Personal address"}')


def test_policy_guide_and_choices_are_seeded():
    """Use the FabricOps defaults for both the display and available definitions."""
    loaded = _message(action="dataset", text="amount\n140\n")
    policy = loaded["defaultPolicy"]
    assert "Restricted" in dict(policy["policyGuide"])["Unclear business use"]
    default = GovernanceConfig()
    assert policy["classificationLevels"] == list(default.classification_levels)
    assert policy["categoryCodes"] == list(default.sensitivity_assessment["categories"])


def test_library_includes_each_validation_case_and_all_default_categories():
    """Keep the selectable library complete and categories covered."""
    assert [case["id"] for case in SCENARIOS] == [
        *(f"C{number:02}" for number in range(1, 39)),
        *(f"T{number:02}" for number in range(1, 19)),
        "S01", "S02",
    ]
    categories = {definition["category"] for case in SCENARIOS
                  for definition in case["definitions"].values() if "category" in definition}
    assert set(GovernanceConfig().sensitivity_assessment["categories"]) == categories


@pytest.mark.parametrize("case", SCENARIOS, ids=[case["id"] for case in SCENARIOS])
def test_selectable_scenario_matches_browser_result(case):
    """Check each shipped profile with the same calculator entry points as the page."""
    loaded = _load_scenario(case)
    result = _message(action="assess", profile=loaded["profile"], definitions=case["definitions"],
                      sensitiveLinkage=case.get("sensitiveLinkage"))
    records = list(csv.reader(io.StringIO(case["csv"])))
    assert loaded["exampleRows"] == records[1:]
    assert result["classification"] == case["expected"]["classification"]
    assert result["minimum_handling_classification"] == case["expected"]["handling"]
    if "spark" in case:
        assert result["human_review_required"]
        assert result["dataset_findings"][0]["code"] == "joint_group_sizes_unverified"


@pytest.mark.parametrize("case", [case for case in SCENARIOS if "spark" in case], ids=["S01", "S02"])
def test_scenario_spark_reference_matches_fabricops(case, spark_session):
    """Check that the displayed Spark reference comes from the same engine."""
    spark = case["spark"]
    columns, *rows = csv.reader(io.StringIO(case["csv"]))
    dataframe = spark_session.createDataFrame(rows, columns)
    result = assess_sensitivity_profile(
        _load_scenario(case)["profile"], column_definitions=case["definitions"], dataframe=dataframe,
    )
    assert result["classification"] == spark["expected"]["classification"]
    assert result["minimum_handling_classification"] == spark["expected"]["handling"]


@pytest.mark.parametrize("case_id", ["C07", "T04", "T12"])
def test_scenario_preview_matches_assessed_rows(case_id):
    """Use one data preview rather than duplicated example CSVs or a showcase."""
    case = next(case for case in SCENARIOS if case["id"] == case_id)
    rows = list(csv.reader(io.StringIO(case["csv"])))
    loaded = _load_scenario(case)
    assert loaded["exampleRows"] == rows[1:11]
    assert loaded["columnOnly"] is case.get("columnOnly", False)
    assert all(column["row_count"] == len(rows) - 1 for column in loaded["columns"])
    assert loaded["profile"]["profile_scope"] == case.get("profileScope", "full_table")


def test_upload_preview_is_bounded_but_assessment_covers_all_rows():
    """Uploading shows only ten preview rows without shortening profiling coverage."""
    uploaded = _message(action="dataset", text="amount\n" + "\n".join(str(i) for i in range(15)))
    assert uploaded["exampleRows"] == [[str(i)] for i in range(10)]
    assert uploaded["columns"][0]["row_count"] == 15


def test_calculator_has_one_preview_and_no_svg_showcase():
    """Keep the main reader journey compact and avoid redundant demo display."""
    page = (ASSETS.parent / "reference" / "data-sensitivity-assessment.md").read_text()
    script = (ASSETS.parent / "javascripts" / "sensitivity-calculator.js").read_text()
    assert "data-sample-rows" in page
    assert "View the example CSV" not in page
    assert "data-scenario-showcase" not in page
    assert "data-load-scenario" not in page
    assert "showcaseButtons" not in script


def test_guided_examples_are_distinct_lessons_not_the_full_regression_library():
    """Keep the public selector concise while retaining all 58 regression fixtures."""
    script = (ASSETS.parent / "javascripts" / "sensitivity-calculator.js").read_text()
    guided_source = script.split("fetch(scenariosURL).then(", 1)[1]
    guided = guided_source.split("const examples = {", 1)[1].split("\n      };", 1)[0]
    choices = [line.split('"')[1] for line in guided.splitlines()
               if line.strip().startswith('["')]
    assert len(choices) == len(set(choices)) == 8
    assert set(choices) <= {case["id"] for case in SCENARIOS}
    assert len(SCENARIOS) == 58


def test_calculator_category_ui_keeps_rules_and_review_separate():
    """The browser makes provisional header hints visible without changing the engine."""
    page = (ASSETS.parent / "reference" / "data-sensitivity-assessment.md").read_text()
    script = (ASSETS.parent / "javascripts" / "sensitivity-calculator.js").read_text()
    styles = (ASSETS.parent / "stylesheets" / "sensitivity-calculator.css").read_text()
    assert "Review classification" in page
    assert "Advanced: change business category" in script
    assert 'const selected = column.initial || ""' in script
    assert "column.initial || suggested" not in script
    assert "column.autoSuggested = !column.initial && Boolean(suggested)" in script
    assert "column.autoSuggested = false" in script
    assert "finding.suggested_classification || handling" in script
    assert "finding.minimum_handling_classification" in script
    assert ".sensitivity-calculator__category-advanced" in styles


def test_policy_guide_examples_follow_configured_levels(monkeypatch):
    """Generate examples for arbitrary labels instead of a three-label browser map."""
    from docs._tools import sensitivity_calculator as calculator
    custom = GovernanceConfig().with_classification_levels({**GovernanceConfig().classification_levels,
        "Secret": "Additional organizational controls"})
    custom = custom.with_sensitivity_rule({"name": "Embargoed material", "signal_type": "column_name",
        "match_type": "contains_token", "terms": ["embargo"], "suggested_classification": "Secret",
        "explanation": "Review the embargo before release."}, requirement="Protect embargoed material")
    monkeypatch.setattr(calculator, "DEFAULT", custom)
    payload = calculator.default_policy_payload()
    assert list(payload["ruleExamples"]) == list(custom.classification_levels)
    assert payload["ruleExamples"]["Secret"] == ["Name contains token: embargo"]
