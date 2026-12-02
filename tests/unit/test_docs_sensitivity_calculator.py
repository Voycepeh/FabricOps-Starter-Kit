"""Local CSV profiling and versioned illustrative assessments, without a classifier fallback."""

import hashlib
import json
from pathlib import Path

import pytest

from docs._tools.sensitivity_calculator import handle_message
from fabricops_kit.data_contract.shared import load_sensitivity_assessment_skill

ASSETS = Path(__file__).resolve().parents[2] / "docs" / "assets"
DATASETS = json.loads((ASSETS / "sensitivity-datasets.json").read_text())
SAVED = json.loads((ASSETS / "sensitivity-demo-assessments.json").read_text())


def message(**request):
    """Use exactly the JSON boundary invoked by the browser worker."""
    return json.loads(handle_message(json.dumps(request)))


def test_uploaded_csv_is_profiled_without_any_classification():
    """Headers and identifier-like values must never trigger a heuristic label."""
    loaded = message(action="dataset", text="salary,email\n4200,person@example.test\n5100,other@example.test\n")
    result = message(action="prepare_prompt", profile=loaded["profile"])
    assert result["assessment_mode"] == "unassessed_upload" and result["assessment_status"] == "not_assessed"
    assert "classification" not in result and "columns" not in result
    assert "No sensitivity classification" in result["sensitivity_presentation_html"]
    assert "frequency_profile" not in loaded["profile"]


@pytest.mark.parametrize("dataset", DATASETS, ids=lambda value: value["id"])
def test_saved_demo_matches_dataset_and_updated_prompt_pack(dataset):
    """Each teaching example identifies the exact synthetic source and canonical prompt."""
    skill = load_sensitivity_assessment_skill()
    assert SAVED["canonical_skill_sha256"] == skill["sha256"]
    assert SAVED["canonical_skill_version"] == skill["version"] == 2
    item = SAVED["datasets"][dataset["id"]]
    fingerprint = hashlib.sha256(json.dumps(dataset, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert item["source_sha256"] == fingerprint
    result = message(action="demo_assessment", profile=item["preview"]["profile"], assessment=item["assessment"])
    assert result["governance_approval"] is False and result["assessment_mode"] == "illustrative_demo"
    assert len(result["columns"]) == len(item["preview"]["columns"])
    assert result["profile_presentation"] == item["rendered"]["profile_presentation"]
    assert all(column["rationale"] for column in result["columns"])
    assert result["approved_classification"] is None


def test_demo_does_not_require_a_python_worker_and_upload_does_not_call_ai():
    """Saved demos load directly; uploaded CSVs only prepare a prompt."""
    script = (ASSETS.parent / "javascripts" / "sensitivity-calculator.js").read_text()
    assert 'demoAssessments[dataset.id].preview' in script
    assert 'dataset ? saved : await send({ action: "prepare_prompt", profile })' in script
    assert 'action: "assess"' not in script
    assert {dataset["id"] for dataset in DATASETS} == set(SAVED["datasets"])


def test_prompt_pack_preserves_all_cases_and_aggregate_only_contextual_example():
    """Retain 58 teaching cases, with no fabricated student records for T18."""
    cases = [case for group in load_sensitivity_assessment_skill()["groups"] for case in group["examples"]]
    assert len(cases) == len({case["id"] for case in cases}) == 58
    case = next(case for case in cases if case["id"] == "T18")
    assert "csv" not in case and case["context"] == {}
    assert [row["distinct_count"] for row in case["profile"]["profile"]] == [3, 4, 2, 59, 3, 13889, 1]
    assert "conditional" in json.dumps(case).lower()
    assert (ASSETS / "sensitivity-assessment-skill.txt").read_text() == load_sensitivity_assessment_skill()["instructions"]


@pytest.mark.parametrize("text,match", [
    ("a,a\n1,2\n", "unique"), ("a,b\n1\n", "Expected 2"), ("a\n", "at least one"),
])
def test_invalid_csv_is_rejected_without_partial_results(text, match):
    """Malformed uploads can be corrected and retried without classification side effects."""
    with pytest.raises(ValueError, match=match):
        message(action="dataset", text=text)


def test_csv_profiling_preserves_identifier_strings_and_bounded_preview():
    """Profile the complete input while limiting preview rows."""
    loaded = message(action="dataset", text="account,balance\n" + "001,12.50\n" * 20)
    assert loaded["columns"][0]["data_type"] == "string"
    assert loaded["columns"][0]["row_count"] == 20
    assert len(loaded["exampleRows"]) == 10
    assert loaded["definitions"] == {}


def test_copy_prompt_excludes_uploaded_rows_and_uses_response_contract():
    """The copied pack carries aggregates and canonical instructions, not raw values."""
    script = (ASSETS.parent / "javascripts" / "sensitivity-calculator.js").read_text()
    prompt = script.split('function buildPrompt(instructions)', 1)[1].split('copyButton.addEventListener', 1)[0]
    assert "sample_rows" not in prompt and "exampleRows" not in prompt
    assert "min_value" not in prompt and "max_value" not in prompt
    assert "dataset_classification" in prompt and 'ref: `c${rows.indexOf(row)}`' in prompt
    assert "sensitivity-assessment-skill.txt" in script


def test_examples_cover_distinct_column_to_table_classification_patterns():
    """Demonstrate distinct outcomes rather than adding scenarios with duplicate lessons."""
    patterns = {dataset["lesson"]["pattern"]: dataset for dataset in DATASETS}
    assert len(patterns) == len(DATASETS)
    assert set(patterns) == {"public_release", "internal_only", "confidential_column",
                             "combined_disclosure", "missing_meaning"}
    for pattern, column_labels, table_label in (
        ("public_release", {"Unclassified"}, "Unclassified"),
        ("internal_only", {"Restricted"}, "Restricted"),
        ("confidential_column", {"Restricted", "Confidential"}, "Confidential"),
        ("combined_disclosure", {"Restricted"}, "Confidential"),
        ("missing_meaning", {"Restricted", None}, None),
    ):
        dataset = patterns[pattern]
        assessment = SAVED["datasets"][dataset["id"]]["assessment"]
        assert {column["classification"] for column in assessment["columns"]} == column_labels
        assert assessment["classification"] == table_label
        assert dataset["lesson"]["explanation"]
    combination = patterns["combined_disclosure"]
    assert combination["sensitiveLinkage"] is True
    assert set(combination["definitions"]) == {"staff_number", "salary_band"}
    unknown = SAVED["datasets"][patterns["missing_meaning"]["id"]]["assessment"]
    assert unknown["suggested_classification"] == "Confidential" and unknown["unresolved_questions"]
