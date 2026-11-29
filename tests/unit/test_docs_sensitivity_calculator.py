"""Check the browser file and policy inputs against the FabricOps engine."""

import csv
import io
import json
from pathlib import Path
from xml.etree import ElementTree

import pytest

from docs._tools.sensitivity_calculator import handle_message
from fabricops_kit import GovernanceConfig, assess_data_sensitivity


ASSETS = Path(__file__).resolve().parents[2] / "docs" / "assets"
SCENARIOS = json.loads((ASSETS / "sensitivity-scenarios.json").read_text())


def _message(**request):
    return json.loads(handle_message(json.dumps(request)))


def _load_scenario(case):
    return _message(action="sample", text=case["csv"], columnOnly=case.get("columnOnly", False),
                    profileScope=case.get("profileScope", "full_table"))


def test_applied_policy_replaces_the_default_assessment():
    """Apply one policy at a time to the same profile and definitions."""
    scenario = next(case for case in SCENARIOS if case["id"] == "T04")
    loaded = _load_scenario(scenario)
    request = {"action": "assess", "profile": loaded["profile"], "definitions": scenario["definitions"],
               "sensitiveLinkage": scenario["sensitiveLinkage"]}
    default = _message(**request, policy=json.dumps(loaded["defaultPolicy"]))
    edited = loaded["defaultPolicy"]
    edited["sensitivity_assessment"]["combinations"] = []
    edited["sensitivity_assessment"]["suspected_handling"] = "Restricted"
    applied = _message(**request, policy=json.dumps(edited))
    assert default["classification"] == "Confidential"
    assert applied["classification"] == "Restricted"
    assert applied["columns"] == default["columns"]
    assert {column["classification"] for column in applied["columns"]} == {"Restricted"}


def test_json_snapshot_retains_engine_selected_frequency_and_scope():
    """Pass the same profile evidence as the notebook callable."""
    profile = {
        "profile_scope": "full_table",
        "profile": [{"COLUMN_NAME": "contact", "DATA_TYPE": "string", "PROFILE_SNAPSHOT_ID": "selected"}],
        "frequency_profile": [
            {"COLUMN_NAME": "contact", "VALUE": "person@example.com", "PROFILE_SNAPSHOT_ID": "selected"},
            {"COLUMN_NAME": "contact", "TABLE_ID": "table", "VALUE": "4111111111111111",
             "PROFILE_SNAPSHOT_ID": "other"},
        ],
    }
    definitions = {"contact": {"description": "Personal email"}}
    loaded = _message(action="load", text=json.dumps(profile), csv=False)
    result = _message(action="assess", profile=loaded["profile"], definitions=definitions,
                      policy=json.dumps(loaded["defaultPolicy"]))
    expected = assess_data_sensitivity(profile, column_definitions=definitions)
    assert result == expected
    assert expected["classification"] is None
    assert expected["minimum_handling_classification"] == "Confidential"
    assert expected["columns"][0]["evidence"] == ["pattern_match:email"]


def test_csv_profiles_rows_and_scans_values_beyond_the_first_five():
    """Build deterministic statistics and apply the engine to rare value matches."""
    rows = [f"{index},record-{index}," for index in range(1, 10)]
    rows.append('10,"Synthetic note, contact person@example.org",2000-01-01')
    csv_text = "\ufeffmonthly_salary,remarks,start_date\n" + "\n".join(rows)
    loaded = _message(action="dataset", text=csv_text)
    assert loaded["exampleRows"] is None
    assert loaded["columns"] == [
        {"column_name": "monthly_salary", "data_type": "long", "row_count": 10, "null_count": 0, "distinct_count": 10},
        {"column_name": "remarks", "data_type": "string", "row_count": 10, "null_count": 0, "distinct_count": 10},
        {"column_name": "start_date", "data_type": "date", "row_count": 10, "null_count": 9, "distinct_count": 1},
    ]
    definitions = loaded["definitions"]
    assert definitions["monthly_salary"]["headerHint"] == "payroll"
    assert definitions["remarks"]["headerHint"] is None
    assert all("category" not in definition for definition in definitions.values())
    result = _message(action="assess", profile=loaded["profile"], definitions=definitions,
                      policy=json.dumps(loaded["defaultPolicy"]))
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
    request = {"action": "assess", "profile": loaded["profile"], "definitions": definitions,
               "policy": json.dumps(loaded["defaultPolicy"])}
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
    definitions = _message(action="dictionary", text=text, csv=csv_input, columns=["email"],
                           categories=["business_contact"])["definitions"]
    result = _message(action="assess", profile=loaded["profile"], definitions=definitions,
                      policy=json.dumps(loaded["defaultPolicy"]))
    assert result["classification"] == "Restricted"
    assert result["columns"][0]["is_personal_data"] is False


def test_dictionary_requires_matching_columns_and_categories():
    """Reject stale dictionary names and unsupported policy categories."""
    request = {"action": "dictionary", "csv": False, "columns": ["email"], "categories": ["business_contact"]}
    with pytest.raises(ValueError, match="does not match"):
        _message(**request, text='{"contact": "Official address"}')
    with pytest.raises(ValueError, match="configured business category"):
        _message(**request, text='{"email": {"description": "Business email", "category": "unknown"}}')
    with pytest.raises(ValueError, match="Duplicate JSON"):
        _message(**request, text='{"email": "Official address", "email": "Personal address"}')


def test_policy_guide_reflects_applied_settings_and_rejects_duplicate_json():
    """Use the edited handling floor in the same guide emitted in Fabric."""
    loaded = _message(action="dataset", text="amount\n140\n")
    default_guide = dict(loaded["policyGuide"])
    assert "Restricted" in default_guide["Unclear business use"]
    policy = loaded["defaultPolicy"]
    policy["sensitivity_assessment"]["unresolved_handling"] = "Confidential"
    del policy["sensitivity_assessment"]["categories"]["internal_budget"]
    applied = _message(action="policy", policy=json.dumps(policy))
    assert "Confidential" in dict(applied["guide"])["Unclear business use"]
    assert applied["policy"] == policy
    with pytest.raises(ValueError, match="Duplicate JSON"):
        _message(action="policy", policy='{"sensitivity_assessment": {}, "sensitivity_assessment": {}}')


def test_business_requirement_draft_round_trips_to_the_notebook_engine():
    """Keep a validated draft separate until it is used as the assessment policy."""
    loaded = _message(action="dataset", text="licence_fee\n240\n")
    active_policy = loaded["defaultPolicy"]
    requirement = "Treat licence fee schedules under an embargo as Confidential."
    prompt = _message(action="rule_prompt", policy=json.dumps(active_policy), requirement=requirement)["prompt"]
    assert requirement in prompt and "classification_levels" in prompt
    draft = {"rule_type": "category", "category": "embargoed_licence_fees", "classification": "Confidential",
             "personal": False, "sensitive": True}
    staged = _message(action="stage_rule", policy=json.dumps(active_policy),
                      requirement=requirement, draft=json.dumps(draft))["policy"]
    assert "embargoed_licence_fees" not in active_policy["sensitivity_assessment"]["categories"]
    assert staged["sensitivity_assessment"]["categories"]["embargoed_licence_fees"]["requirement"] == requirement
    definitions = {"licence_fee": {"category": "embargoed_licence_fees"}}
    result = _message(action="assess", profile=loaded["profile"], definitions=definitions, policy=json.dumps(staged))
    assert result["classification"] == "Confidential"
    assert requirement not in json.dumps(result)
    assert GovernanceConfig(**active_policy).with_sensitivity_rule(
        json.dumps(draft), requirement=requirement,
    ).sensitivity_assessment == GovernanceConfig(**staged).sensitivity_assessment


def test_business_requirement_can_document_an_existing_linkage_rule():
    """Retain the business requirement without duplicating a seeded combination."""
    policy = GovernanceConfig()
    requirement = "Protect identifiable employment statistics."
    draft = {"rule_type": "combination", "categories": ["institutional_identifier",
                                                        "deidentified_employment_statistics"],
             "classification": "Confidential", "requires_linkage": True}
    candidate = policy.with_sensitivity_rule(draft, requirement=requirement)
    combinations = candidate.sensitivity_assessment["combinations"]
    assert len(combinations) == len(policy.sensitivity_assessment["combinations"])
    assert [rule["classification"] for rule in combinations if rule.get("requirement") == requirement] == ["Confidential"]


@pytest.mark.parametrize(("draft", "message"), [
    (None, "could not express"),
    ('{"rule_type":"category","classification":"Restricted","classification":"Confidential"}', "Duplicate JSON"),
    ({"rule_type": "category", "category": "new_category", "classification": "Invented"}, "configured classification"),
    ({"rule_type": "category", "category": "payroll", "classification": "Restricted"}, "already has a different rule"),
    ({"rule_type": "category", "category": "payroll", "classification": "Confidential", "sql": "SELECT 1"},
     "category draft supports"),
    ({"rule_type": "combination", "categories": ["institutional_identifier", "deidentified_employment_statistics"],
      "classification": "Restricted", "requires_linkage": True}, "Conflicting classifications"),
])
def test_sensitivity_rule_drafts_reject_invalid_or_conflicting_proposals(draft, message):
    """Use the same policy checks for AI drafts and handwritten rules."""
    policy = GovernanceConfig()
    with pytest.raises(ValueError, match=message):
        policy.with_sensitivity_rule(draft, requirement="Example requirement.")


def test_mixed_profile_snapshots_are_rejected_before_assessment():
    """Reject rows from different snapshots before policy evaluation."""
    profile = [{"COLUMN_NAME": name, "PROFILE_SNAPSHOT_ID": name} for name in ("first", "second")]
    with pytest.raises(ValueError, match="more than one snapshot"):
        _message(action="load", text=json.dumps(profile), csv=False)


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
                      policy=json.dumps(loaded["defaultPolicy"]), sensitiveLinkage=case.get("sensitiveLinkage"))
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
    result = assess_data_sensitivity(
        json.loads(_load_scenario(case)["profile"]), column_definitions=case["definitions"], dataframe=dataframe,
    )
    assert result["classification"] == spark["expected"]["classification"]
    assert result["minimum_handling_classification"] == spark["expected"]["handling"]


@pytest.mark.parametrize(("case_id", "image"), [
    ("C07", "email-signal.svg"),
    ("T04", "linked-salary.svg"),
    ("T12", "public-sample.svg"),
])
def test_showcase_rows_match_the_assessed_csv(case_id, image):
    """Render the same synthetic values the calculator profiles for each featured example."""
    case = next(case for case in SCENARIOS if case["id"] == case_id)
    rows = list(csv.reader(io.StringIO(case["csv"])))
    drawing = ElementTree.parse(ASSETS / "sensitivity" / image).getroot()
    labels = {label.text for label in drawing.iter("{http://www.w3.org/2000/svg}text")}
    assert {value for row in rows[1:] for value in row} <= labels
    loaded = _load_scenario(case)
    assert loaded["columnOnly"] is case.get("columnOnly", False)
    assert all(column["row_count"] == len(rows) - 1 for column in loaded["columns"])
    assert json.loads(loaded["profile"])["profile_scope"] == case.get("profileScope", "full_table")
