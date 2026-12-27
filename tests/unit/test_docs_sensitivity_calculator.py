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
    assert SAVED["canonical_skill_version"] == skill["version"] == 5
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


def test_download_prompt_excludes_uploaded_rows_and_uses_response_contract():
    """The downloaded pack carries aggregates and canonical instructions, not raw values."""
    script = (ASSETS.parent / "javascripts" / "sensitivity-calculator.js").read_text()
    assert 'action: "prepare_assessment"' in script
    assert 'action: "import_assessment"' not in script
    assert "responseInput.value" not in script
    assert "data-import-ai-response" not in script
    assert 'link.download = "sensitivity-assessment-prompt.md"' in script
    assert "clipboard" not in script.lower()
    assert "text/markdown;charset=utf-8" in script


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


@pytest.mark.parametrize("text, expected", [
    ("a\n001\n002\n", "string"),
    ("a\n9223372036854775808\n", "string"),
    ("a\n1\n2.50\n", "decimal(3,2)"),
    ("a\n1e2\n2.50\n", "double"),
    ("a\ntrue\nFALSE\n", "boolean"),
    ("a\n2024-02-29\n2025-01-01\n", "date"),
    ("a\n2024-02-30\n2025-01-01\n", "string"),
    ("a\n2024-01-01T12:00:00\n", "timestamp_ntz"),
    ("a\n2024-01-01T12:00:00+08:00\n2024-01-01T04:00:00Z\n", "timestamp"),
    ("a\n2024-01-01T12:00:00\n2024-01-01T12:00:00Z\n", "string"),
    ("a\n1\nx\n", "string"),
    ("a\nNULL\nNaN\nInfinity\n \n", "string"),
    ("a\n" + "9" * 38 + ".1\n", "string"),
    ('a\n""\n', "string"),
])
def test_csv_type_inference_is_conservative(text, expected):
    """Infer Spark names without discarding identifier formatting or mixed values."""
    row = message(action="dataset", text=text)["profile"]["profile"][0]
    assert row["data_type"] == expected


def test_prompt_contains_complete_canonical_exchange_and_no_uploaded_values():
    """Request generation excludes preview rows and string/date extrema."""
    text = "secret,date_col\nRAW_UNIQUE_MARKER_871,2037-04-23\nOTHER_SECRET_672,2038-05-24\n"
    loaded = message(action="dataset", text=text)
    exchange = message(action="prepare_assessment", profile=loaded["profile"])
    prompt = exchange["prompt"]
    for value in ("RAW_UNIQUE_MARKER_871", "OTHER_SECRET_672", "2037-04-23", "2038-05-24"):
        assert value not in prompt
    for instruction in ("response_schema", "schema_version", "assessment_id", "Markdown table",
                        "dataset classification summary", "sensitivity-assessment-response.json",
                        "json code block", "Do not ask the user to paste"):
        assert instruction in prompt
    assert "secret" in prompt and "date_col" in prompt


def test_download_prompt_includes_contact_guidance_and_highly_sensitive_categories():
    """The calculator uses the shared policy and exposes its category in the readable result."""
    loaded = message(action="dataset", text="email,amount\nwork@example.test,5000\n")
    exchange = message(action="prepare_assessment", profile=loaded["profile"])
    prompt = exchange["prompt"]
    reference = (ASSETS.parent / "reference" / "data-sensitivity-assessment.md").read_text()
    for category in (
        "Payroll Data", "Performance Management", "Donation Data", "Health & Wellbeing Data",
        "Disciplinary Action Data", "Not Applicable",
    ):
        assert category in prompt and category in reference
    assert "propose Restricted for contact details supplied in a professional capacity" in prompt
    assert "Propose Confidential for personal contact details" in prompt
    assert "leave the standalone classification unresolved (null)" in prompt
    assert "render an omitted category or null classification as Unknown" in prompt
    assert "Highly sensitive business category" in prompt
    assert "work@example.test" not in prompt
    response_fields = exchange["response_schema"]["properties"]["columns"]["items"]["properties"]
    assert response_fields["business_category"]["type"] == "string"


@pytest.mark.parametrize("count", [89, 100, 101, 150, 500])
def test_wide_upload_assessment_column_limit(count):
    """Assess all columns together, bounded by prompt size rather than count."""
    text = ",".join(f"column_{i}" for i in range(count)) + "\n" + ",".join(["1"] * count) + "\n"
    loaded = message(action="dataset", text=text)
    assert len(loaded["columns"]) == count
    if count == 500:
        with pytest.raises(ValueError, match="200,000-character request limit. No columns were assessed"):
            message(action="prepare_assessment", profile=loaded["profile"])
    else:
        exchange = message(action="prepare_assessment", profile=loaded["profile"])
        assert len(exchange["references"]) == count
        for name in exchange["references"].values():
            assert f'"column_name": "{name}"' in exchange["prompt"]


def test_complete_file_statistics_are_not_preview_statistics():
    """Rows after the tenth must affect counts, mean and maximum."""
    loaded = message(action="dataset", text="value\n" + "1\n" * 10 + "1001\n")
    row = loaded["profile"]["profile"][0]
    assert len(loaded["exampleRows"]) == 10
    assert row["row_count"] == 11 and row["mean_value"] == pytest.approx(1011 / 11)
    assert row["profiling_mode"] == "full" and row["distinct_method"] == "exact"
    assert "median_value" not in row
    assert row["max_value"] == "1001" and row["distinct_count"] == 2
    assert loaded["profile"]["profile_scope"] == "full_table"


def test_byte_limit_applies_to_python_boundary_and_multibyte_text():
    """The worker cannot bypass the UI's byte budget, even for Unicode input."""
    from docs._tools.sensitivity_calculator import MAX_UPLOAD_BYTES
    exact = "a\n" + "x" * (MAX_UPLOAD_BYTES - 3) + "\n"
    assert message(action="dataset", text=exact)["columns"][0]["row_count"] == 1
    for text in (exact + "x", "a\n" + "é" * (MAX_UPLOAD_BYTES // 2)):
        with pytest.raises(ValueError, match="2 MiB"):
            message(action="dataset", text=text)


def test_column_limit_rejects_without_partial_profile():
    """Keep 500 supported columns and reject 501."""
    for count in (500, 501):
        text = ",".join(f"c{i}" for i in range(count)) + "\n" + ",".join("1" for _ in range(count)) + "\n"
        if count == 500:
            loaded = message(action="dataset", text=text)
            assert len(loaded["columns"]) == count
            presentation = message(action="prepare_prompt", profile=loaded["profile"])["profile_presentation"]
            assert len(presentation["rows"]) == count
        else:
            with pytest.raises(ValueError, match="500 columns"):
                message(action="dataset", text=text)


def test_privacy_copy_and_calculator_have_no_storage_or_remote_upload():
    """Keep the local processing disclosure beside the upload control."""
    page = (ASSETS.parent / "reference" / "data-sensitivity-assessment.md").read_text()
    assert "Your data stays in your browser." in page
    assert "Pyodide in a browser Web Worker" in page
    assert "not sent to FabricOps, uploaded to a backend or stored" in page
    assert "does not call an AI provider" in page
    for filename in ("sensitivity-calculator.js", "sensitivity-calculator-worker.js"):
        source = (ASSETS.parent / "javascripts" / filename).read_text()
        for forbidden in ("clipboard", "localStorage", "sessionStorage", "indexedDB", "sendBeacon", "XMLHttpRequest"):
            assert forbidden not in source


def test_non_finite_numeric_statistics_fail_without_partial_profile():
    """Finite input doubles can still overflow sample standard deviation."""
    with pytest.raises(ValueError, match="finite double precision"):
        message(action="dataset", text="amount\n-1.7e308\n1.7e308\n")


def test_preview_stays_aligned_after_canonical_technical_column_exclusions():
    """The shared eligibility rule must not shift values under the wrong heading."""
    loaded = message(action="dataset", text="_fabricops_state,account\nhidden,001\n")
    assert [column["column_name"] for column in loaded["columns"]] == ["account"]
    assert loaded["exampleRows"] == [["001"]]
