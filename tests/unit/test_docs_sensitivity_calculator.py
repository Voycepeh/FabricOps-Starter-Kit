"""Check the browser calculator against the seeded FabricOps policy."""

import csv
import io
import json
from pathlib import Path

import pytest

from docs._tools.sensitivity_calculator import handle_message
from fabricops_kit import GovernanceConfig
from fabricops_kit.data_contract.shared import load_sensitivity_assessment_skill
from fabricops_kit.data_contract.shared import assess_sensitivity_profile


ASSETS = Path(__file__).resolve().parents[2] / "docs" / "assets"
SCENARIOS = sorted([{**case, "definitions": case["column_definitions"], **case["context"]}
    for group in load_sensitivity_assessment_skill()["groups"] for case in group["examples"]], key=lambda case: case["id"])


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
    assert default["classification"] == "Confidential"  # Explicitly confirmed sensitive linkage, not a category matcher.
    assert _message(**request, policy='{"sensitivity_assessment":{"combinations":[]}}') == default


def test_standard_profile_does_not_add_a_full_value_detector_scan():
    """A pattern between min/max values must not get hidden frequency evidence."""
    loaded = _message(action="dataset", text="monthly_salary,remarks\n4200,000-clear\n5100,person@example.org\n4700,zzz-clear\n")
    assert "frequency_profile" not in loaded["profile"]
    assert loaded["definitions"] == {}
    result = _message(action="assess", profile=loaded["profile"], definitions={})
    assert result["suggested_classification"] == "Restricted"
    remarks = result["columns"][1]
    assert remarks["classification"] is None
    assert remarks["minimum_handling_classification"] == "Restricted"
    assert remarks["value_signals"] == []
    assert "person@example.org" not in json.dumps(result)


@pytest.mark.parametrize("header,handling", [
    ("monthly_salary", "Restricted"), ("work_email", "Restricted"), ("c_014", "Restricted"),
])
def test_uploaded_names_use_only_the_shared_rulebook(header, handling):
    """Do not keep a separate calculator-only header/category inference path."""
    loaded = _message(action="dataset", text=f"{header}\n100\n")
    result = _message(action="assess", profile=loaded["profile"], definitions={})
    assert result["columns"][0]["category"] is None
    assert result["classification"] is None
    assert result["suggested_classification"] == handling


def test_csv_profiling_preserves_identifier_strings_and_mixed_numeric_types():
    """Count distinct input values without coercing leading zeroes."""
    loaded = _message(action="dataset", text="account,balance,empty\n001,50, \n001,12.50,\n002,-8,\n")
    assert [row["data_type"] for row in loaded["columns"]] == ["string", "double", "string"]
    assert [row["distinct_count"] for row in loaded["columns"]] == [2, 3, 1]


@pytest.mark.parametrize(("text", "match"), [
    ("name,name\na,b", "unique column names"),
    ("name,email\na", "Expected 2"),
    ("name,email", "one data row"),
])
def test_dataset_rejects_malformed_csv(text, match):
    """Keep missing data, duplicate columns, and uneven rows out of assessment."""
    with pytest.raises(ValueError, match=match):
        _message(action="dataset", text=text)


def test_policy_guide_and_choices_are_seeded():
    """Use the FabricOps defaults for both the display and available definitions."""
    loaded = _message(action="dataset", text="amount\n140\n")
    policy = loaded["defaultPolicy"]
    assert "Restricted" in dict(policy["policyGuide"])["Unclear business use"]
    default = GovernanceConfig()
    assert policy["classificationLevels"] == list(default.classification_levels)
    assert sum(len(group["examples"]) for group in policy["exampleGroups"]) == 58


def test_library_includes_each_validation_case_and_all_default_categories():
    """Keep the selectable library complete and categories covered."""
    assert {case["id"] for case in SCENARIOS} == {
        *(f"C{number:02}" for number in range(1, 39)),
        *(f"T{number:02}" for number in range(1, 19)),
        "S01", "S02",
    }
    categories = {definition["category"] for case in SCENARIOS
                  for definition in case["definitions"].values() if "category" in definition}
    assert len(categories) == 32
    assert GovernanceConfig().sensitivity_assessment["categories"] == {}


@pytest.mark.parametrize("case", SCENARIOS, ids=[case["id"] for case in SCENARIOS])
def test_selectable_scenario_matches_browser_result(case):
    """Check each shipped profile with the same calculator entry points as the page."""
    loaded = _load_scenario(case)
    result = _message(action="assess", profile=loaded["profile"], definitions=case["definitions"],
                      sensitiveLinkage=case.get("sensitiveLinkage"))
    records = list(csv.reader(io.StringIO(case["csv"])))
    assert loaded["exampleRows"] == records[1:]
    assert result["classification"] == ("Confidential" if case.get("sensitiveLinkage") is True else None)
    assert result["human_review_required"]
    assert result["ai_status"] == "disabled"
    assert all(column["deterministic_classification"] is None for column in result["columns"])


@pytest.mark.parametrize("case", [case for case in SCENARIOS if case["id"].startswith("S")], ids=["S01", "S02"])
def test_teaching_categories_do_not_trigger_a_distributed_group_scan(case, spark_session):
    """A teaching example must not become an implicit policy or source scan."""
    columns, *rows = csv.reader(io.StringIO(case["csv"]))
    dataframe = spark_session.createDataFrame(rows, columns)
    result = assess_sensitivity_profile(_load_scenario(case)["profile"],
        column_definitions=case["definitions"], dataframe=dataframe)
    assert result["classification"] is None
    assert not any(finding["code"] in {"small_joint_groups", "sensitive_combination"} for finding in result["dataset_findings"])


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


DATASETS = json.loads((ASSETS / "sensitivity-datasets.json").read_text())
DATASET_EXPECTATIONS = {
    "public-facilities": ("Unclassified", "Unclassified"),
    "office-budget": ("Restricted", "Restricted"),
    "staff-directory": ("Restricted", "Restricted"),
    "employee-payroll": ("Confidential", "Confidential"),
    "customer-orders": ("Confidential", "Confidential"),
    "payment-transactions": ("Restricted", "Confidential"),
    "wellbeing-survey": ("Confidential", "Confidential"),
    "warehouse-inventory": ("Restricted", "Restricted"),
}


@pytest.mark.parametrize("dataset", DATASETS, ids=lambda dataset: dataset["id"])
def test_named_datasets_show_complete_rows_column_classifications_and_overall_reasons(dataset):
    """Use realistic datasets with stated meanings and genuine engine results."""
    loaded = _message(action="sample", text=dataset["csv"])
    result = _message(action="assess", profile=loaded["profile"], definitions=dataset["definitions"],
                      sensitiveLinkage=dataset["sensitiveLinkage"])
    rows = list(csv.reader(io.StringIO(dataset["csv"])))
    assert len(rows[0]) >= 4 and len(rows) >= 4
    assert loaded["exampleRows"] == rows[1:]
    assert set(dataset["definitions"]) == set(rows[0])
    assert {column["column_name"] for column in result["columns"]} == set(rows[0])
    for column in result["columns"]:
        assert dataset["definitions"][column["column_name"]]["description"]
        assert column["suggested_classification"] and column["rationale"]
    assert result["classification"] == ("Confidential" if dataset["sensitiveLinkage"] else None)
    assert result["human_review_required"]
    assert result["suggestion_reasons"]
    assert {item["id"] for item in DATASETS} == set(DATASET_EXPECTATIONS)
    assert len(SCENARIOS) == 58  # Retained engine regression cases are not the dataset picker.


def test_calculator_points_to_contract_review_without_a_refinement_workflow():
    """Keep the calculator advisory and put classification approval in Governance."""
    page = (ASSETS.parent / "reference" / "data-sensitivity-assessment.md").read_text()
    script = (ASSETS.parent / "javascripts" / "sensitivity-calculator.js").read_text()
    assert "Data Contract widget in 01 Governance" in page
    assert "data-handling-summary" in page and "data-results" in page
    for removed in ("data-refine", "data-editor", "data-dictionary-file", "data-export-dictionary"):
        assert removed not in page and removed not in script


def test_teaching_examples_are_complete_and_not_executable_defaults():
    """All 58 cases remain readable while defaults impose no category/name mapping."""
    from docs._tools.sensitivity_calculator import default_policy_payload
    policy = default_policy_payload()
    cases = [case for group in policy["exampleGroups"] for case in group["examples"]]
    assert len(cases) == len({case["id"] for case in cases}) == 58
    defaults = GovernanceConfig().sensitivity_assessment
    assert defaults["rules"] == [] and defaults["categories"] == {} and defaults["combinations"] == []
    assert all("expected" not in case and case["lesson"] for case in cases)


def test_static_guide_contains_curated_teaching_stories():
    """The reader sees a concise subset; the full scenario library stays in the skill."""
    from html import unescape
    import re
    page = (ASSETS.parent / "reference" / "data-sensitivity-assessment.md").read_text()
    items = dict(re.findall(r'data-assessment-example="([^"]+)"><strong>(.*?)</strong>', page))
    featured = {"C15", "C01", "C03", "C06", "T04", "T09", "T10", "S01", "T14", "T15"}
    assert {key: unescape(title) for key, title in items.items()} == {
        case["id"]: case["title"] for case in SCENARIOS if case["id"] in featured
    }
    assert "not automatic rules or a classification answer key" in page


@pytest.mark.parametrize("dataset", DATASETS, ids=lambda dataset: dataset["id"])
def test_calculator_display_matches_actual_profile_table(dataset, spark_session, monkeypatch):
    """Compare canonical profile_table rows, classifications and summary formatting."""
    import importlib
    from datetime import date
    from pyspark.sql import types as T
    from fabricops_kit import profile_table
    from fabricops_kit.pipeline import shared
    from fabricops_kit.data_contract.shared import assess_sensitivity_profile
    from types import SimpleNamespace
    loaded = _message(action="sample", text=dataset["csv"])
    browser = _message(action="assess", profile=loaded["profile"], definitions=dataset["definitions"],
                       sensitiveLinkage=dataset["sensitiveLinkage"])
    converters = {"bigint": int, "double": float, "date": date.fromisoformat,
                  "boolean": lambda value: value.lower() == "true", "string": str}
    types = {"bigint": T.LongType(), "double": T.DoubleType(), "date": T.DateType(),
             "boolean": T.BooleanType(), "string": T.StringType()}
    columns = loaded["columns"]
    records = list(csv.reader(io.StringIO(dataset["csv"])))[1:]
    values = [tuple(converters[column["data_type"]](value) if value != "" else None
                    for column, value in zip(columns, row, strict=True)) for row in records]
    frame = spark_session.createDataFrame(values, T.StructType([
        T.StructField(column["column_name"], types[column["data_type"]], True) for column in columns]))
    module = importlib.import_module("fabricops_kit.pipeline.profile_table")
    displayed = []
    monkeypatch.setattr(module, "display_profile_presentations", lambda presentations: displayed.extend(presentations))
    monkeypatch.setattr(module, "display_sensitivity_assessment", lambda assessment: None)
    actual = profile_table(dataframe=frame, assess_sensitivity=True, verbose=False,
        sensitivity_options={"column_definitions": dataset["definitions"], "sensitive_linkage": dataset["sensitiveLinkage"]},
        context={"config": SimpleNamespace(governance_config=GovernanceConfig()), "scope_workspace_id": "docs"})
    assert actual["frequency_profile"] is None
    assert browser["profile_presentation"]["headers"] == displayed[0]["headers"]
    assert browser["profile_presentation"]["rows"] == [list(row) for row in displayed[0]["rows"]]
    # A supplied DataFrame has unverified whole-table coverage; the browser knows the complete CSV.
    # Compare the same explicit complete-input scope for the overall assessment.
    full = assess_sensitivity_profile({"profile": actual["profile"], "profile_scope": "full_table"},
        column_definitions=dataset["definitions"], sensitive_linkage=dataset["sensitiveLinkage"])
    assert browser["suggested_classification"] == full["suggested_classification"]
    assert browser["classification"] == full["classification"]
    assert browser["sensitivity_presentation_html"] == shared.sensitivity_presentation(full)


def test_calculator_readability_separates_assessed_from_handling():
    """Preserve the distinction using the actual shared profiling renderer."""
    from fabricops_kit.pipeline.shared import sensitivity_presentation
    page = (ASSETS.parent / "reference" / "data-sensitivity-assessment.md").read_text()
    styles = (ASSETS.parent / "stylesheets" / "sensitivity-calculator.css").read_text()
    assert page.index("data-sample-data hidden") < page.index("data-handling-summary hidden") < page.index("data-results hidden")
    assert page.index("sensitivity-calculator__try") < page.index("sensitivity-calculator__how")
    rendered = sensitivity_presentation({"classification": "Restricted", "suggested_classification": "Confidential",
        "minimum_handling_classification": "Confidential", "columns": [], "human_review_required": True})
    assert "Assessed classification" in rendered and "Restricted" in rendered
    assert "Confidential" in rendered
    assert "Approved classification" not in rendered and "Minimum handling" not in rendered
    assert ".sensitivity-calculator__policy-scroll" in styles


def test_docs_ai_copy_prompt_reuses_packaged_skill_without_rows():
    """The website uses the canonical skill and keeps raw values out of the prompt."""
    from fabricops_kit.data_contract.shared import load_sensitivity_assessment_skill
    page = (ASSETS.parent / "reference" / "data-sensitivity-assessment.md").read_text()
    script = (ASSETS.parent / "javascripts" / "sensitivity-calculator.js").read_text()
    exported = (ASSETS / "sensitivity-assessment-skill.md").read_text()
    assert exported == load_sensitivity_assessment_skill()["instructions"]
    assert "data-copy-ai-prompt" in page
    assert "navigator.clipboard.writeText(prompt)" in script
    prompt_builder = script.split("function buildPrompt(instructions)", 1)[1].split('copyButton.addEventListener', 1)[0]
    assert "column_evidence" in prompt_builder
    assert "deterministic_assessment" in prompt_builder
    assert "exampleRows" not in prompt_builder
    assert "min_value" not in prompt_builder
    assert "max_value" not in prompt_builder
    assert "Findings are provisional, not confidence scores or automatic approvals." not in page


def test_docs_explanation_follows_assessment_and_teaching_cases_are_collapsible():
    page = (ASSETS.parent / "reference" / "data-sensitivity-assessment.md").read_text()
    assert page.index("data-sensitivity-calculator") < page.index('sensitivity-calculator__how')
    assert '<details class="sensitivity-calculator__examples">' in page
    assert page.index("Classification reference") > page.index('sensitivity-calculator__how')
    assert "data-assessment-example=\"S01\"" in page

def test_all_teaching_examples_have_readable_stories():
    import re
    page = (ASSETS.parent / "reference" / "data-sensitivity-assessment.md").read_text()
    js = (ASSETS.parent / "javascripts" / "sensitivity-calculator.js").read_text()
    stories = re.findall(r'<li data-assessment-example="([^"]+)"><strong>.*?</strong><p>(.*?)</p></li>', page)
    assert len(stories) == 10
    assert all(len(text) > 75 for _, text in stories)
    assert "exampleStories[example.id]" in js
    assert "Explore 10 classification stories" in page

def test_featured_stories_are_distinct_from_complete_test_library():
    """The documentation is curated without pruning the maintained 58 regression scenarios."""
    from fabricops_kit.data_contract.shared import load_sensitivity_assessment_skill
    page = (ASSETS.parent / "reference" / "data-sensitivity-assessment.md").read_text()
    script = (ASSETS.parent / "javascripts" / "sensitivity-calculator.js").read_text()
    featured = {"C15", "C01", "C03", "C06", "T04", "T09", "T10", "S01", "T14", "T15"}
    import re
    assert set(re.findall(r'data-assessment-example="([^"]+)"', page)) == featured
    assert 'featuredExamples.has(example.id)' in script
    assert sum(len(group["examples"]) for group in load_sensitivity_assessment_skill()["groups"]) == 58
