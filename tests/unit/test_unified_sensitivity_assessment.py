"""Exercise the shared transport boundary, protection floors and Contract provenance."""

from copy import deepcopy
from types import SimpleNamespace
import json

import pytest

from fabricops_kit import GovernanceConfig
from fabricops_kit.data_contract import shared as service
from fabricops_kit.config.metadata_schemas import CANONICAL_METADATA_TABLES, metadata_table_schema_registry
from docs._tools.sensitivity_calculator import handle_message
from tests.helpers import assessment_response
from tests.unit.test_dataset_stewardship import review_runtime as _review_runtime_fixture


@pytest.fixture
def review_runtime(monkeypatch):
    """Reuse the storage-free review service fixture."""
    return _review_runtime_fixture.__wrapped__(monkeypatch)


def profile():
    """Use existing aggregate metadata with no raw values."""
    return {"profile_scope": "full_table", "profile": [
        {"column_name": "student_ref", "data_type": "string", "row_count": 10, "distinct_count": 10},
        {"column_name": "faculty", "data_type": "string", "row_count": 10, "distinct_count": 3}]}


def runtime(*, external=True, descriptions=True):
    """External exchange does not require an enabled endpoint or credentials."""
    policy = GovernanceConfig(ai_enrichment={"enabled": not external}, sensitivity_assessment={
        "ai_endpoint_approved": not external, "ai_allow_descriptions": descriptions})
    return {"config": SimpleNamespace(governance_config=policy), "scope_workspace_id": "test",
        "_assessment_method": "external_ai" if external else "embedded_ai"}


def response(request):
    """Return recommendations using exact request references."""
    return {"schema_version": 1, "assessment_id": request["assessment_id"], "columns": [
        {"ref": ref, "classification": "Restricted", "personal": None, "sensitive": False,
            "rationale": f"{ref} describes an internal attribute with limited standalone disclosure."}
        for ref in request["references"]], "dataset_classification": "Confidential",
        "dataset_rationale": "Linking these attributes may identify a student and disclose affiliation."}


def prepared():
    """Prepare an external review using the actual shared service."""
    return service.assess_sensitivity_profile(profile(), description="Student reporting",
        column_definitions={"student_ref": {"description": "Assigned student reference"}}, context=runtime())


def test_embedded_and_external_validate_the_same_response_and_map_names(monkeypatch):
    """Both transports reach the same validator and produce identical named recommendations."""
    pending = prepared()
    request = pending["assessment_request"]
    imported = service.import_sensitivity_assessment(json.dumps(response(request)), pending, current_request=prepared()["assessment_request"])
    calls = []
    def provider(prompt, **kwargs):
        context = json.loads(prompt.rsplit("\n", 1)[1])
        calls.append(context)
        return assessment_response(prompt, response(request))
    monkeypatch.setattr(service, "invoke_fabric_ai", provider)
    embedded = service.assess_sensitivity_profile(profile(), context=runtime(external=False))
    assert embedded["ai_status"] == imported["ai_status"] == "completed"
    assert embedded["columns"] == imported["columns"]
    assert imported["dataset_rationale"] == embedded["dataset_rationale"]
    assert imported["columns"][0]["rationale"].startswith("student_ref describes")
    assert "prompt" not in embedded["assessment_request"]
    assert calls[0]["response_schema"]["properties"]["schema_version"]["const"] == 1


@pytest.mark.parametrize("fault", ["version", "stale", "missing", "duplicate", "unexpected", "label", "boolean", "dataset_floor", "raw_field", "malformed"])
def test_external_import_rejects_invalid_responses_atomically(fault):
    """Validation rejects all invalid assignments before mutating the pending review."""
    pending = prepared()
    before = deepcopy(pending)
    answer = response(pending["assessment_request"])
    if fault == "version": answer["schema_version"] = 2
    if fault == "stale": answer["assessment_id"] = "another-assessment"
    if fault == "missing": answer["columns"].pop()
    if fault == "duplicate": answer["columns"][1]["ref"] = "c0"
    if fault == "unexpected": answer["columns"][1]["ref"] = "c99"
    if fault == "label": answer["columns"][0]["classification"] = "Invented"
    if fault == "boolean": answer["columns"][0]["personal"] = 1
    if fault == "dataset_floor": answer["dataset_classification"] = "Unclassified"
    if fault == "raw_field": answer["columns"][0]["sample_values"] = ["RAW_SENTINEL"]
    raw = '{ "schema_version": 1, \\ }' if fault == "malformed" else json.dumps(answer)
    with pytest.raises(ValueError) as error:
        service.import_sensitivity_assessment(raw, pending, current_request=pending["assessment_request"])
    if fault == "malformed":
        assert "line" in str(error.value) and "column" in str(error.value)
    assert pending == before


def test_stale_profile_or_description_requires_a_fresh_prompt():
    """An unchanged assessment ID cannot authorize changed aggregate evidence."""
    pending = prepared()
    changed = profile()
    changed["profile"][0]["distinct_count"] = 9
    fresh = service.assess_sensitivity_profile(changed, description="Student reporting", context=runtime())
    with pytest.raises(ValueError, match="context changed"):
        service.import_sensitivity_assessment(json.dumps(response(pending["assessment_request"])), pending,
            current_request=fresh["assessment_request"])


def test_null_remains_unknown_and_column_scope_excludes_dataset():
    """Unknown and Unclassified remain distinct; single columns have no dataset assessment."""
    pending = prepared()
    request = pending["assessment_request"]
    answer = response(request)
    answer["columns"][0]["classification"] = None
    answer["columns"][1]["classification"] = "Unclassified"
    imported = service.import_sensitivity_assessment(json.dumps(answer), pending, current_request=request)
    assert [c["classification"] for c in imported["columns"]] == [None, "Unclassified"]
    single = service.assess_sensitivity_profile({"kind": "column", "profile": profile()["profile"][0]}, context=runtime())
    req = single["assessment_request"]
    answer = {"schema_version": 1, "assessment_id": req["assessment_id"], "columns": response(req)["columns"]}
    assert service.validate_assessment_response(json.dumps(answer), req) == answer
    answer["dataset_classification"] = "Restricted"
    with pytest.raises(ValueError): service.validate_assessment_response(json.dumps(answer), req)


def test_external_prompt_contains_canonical_skill_schema_examples_and_no_samples(monkeypatch):
    """External mode never loads samples or invokes an AI endpoint, even when embedded sharing is approved."""
    monkeypatch.setattr(service, "load_profile_sample", lambda **_: pytest.fail("No sample reads for exports"))
    monkeypatch.setattr(service, "invoke_fabric_ai", lambda *a, **k: pytest.fail("No external provider calls"))
    policy = GovernanceConfig(ai_enrichment={"enabled": True}, sensitivity_assessment={
        "ai_allow_descriptions": True, "ai_allow_value_samples": True, "ai_endpoint_approved": True})
    pending = service.assess_sensitivity_profile(profile(), ai_sample_values=True,
        context={**runtime(), "config": SimpleNamespace(governance_config=policy)})
    request = pending["assessment_request"]
    prompt = request["prompt"]
    supplied = json.loads(prompt.rsplit("\n", 1)[1])
    assert service.load_sensitivity_assessment_skill()["instructions"] in prompt
    assert request["response_schema"] == supplied["response_schema"]
    assert sum(len(group["examples"]) for group in supplied["teaching_examples"]) == 58
    assert supplied["columns"][0]["column_name"] == "student_ref"
    assert "sample_rows" not in supplied and "sample_values" not in prompt
    assert "observations" in supplied["columns"][0]
    hidden = service.assess_sensitivity_profile(profile(), description="DESCRIPTION_SENTINEL", context=runtime(descriptions=False))
    assert "DESCRIPTION_SENTINEL" not in hidden["assessment_request"]["prompt"]
    assert "student_ref" not in hidden["assessment_request"]["prompt"]


def test_review_rejects_approved_downgrade_without_writing(review_runtime):
    """An override rationale cannot authorize weakening an approved classification."""
    state = review_runtime
    state["assessment"]["columns"][0]["approved_classification"] = "Confidential"
    with pytest.raises(ValueError, match="approved protection"):
        service.review_sensitivity_assessment(state["assessment"], state["decisions"], context={"config": {}}, spark_session=None)
    assert not state["rows"]


def test_optional_history_survives_assembly_and_freeze(review_runtime):
    """The existing Contract payload preserves history; old payloads remain readable."""
    state = review_runtime
    provenance = service.review_sensitivity_assessment(state["assessment"], state["decisions"], context={"config": {}}, spark_session=None)
    section = {"schema_version": 1, "history": [provenance]}
    payload = {"table": {"table_id": "orders", "columns": []}, "enrichment": {"table": [], "columns": []}, "guardrails": [], "sensitivity_assessment": section}
    draft = {"contract_id": "contract-orders", "contract_version": 1, "table_id": "orders", "status": "draft", "contract_payload_json": json.dumps(payload)}
    assembled, _ = service.assemble_contract_payload(draft=draft, catalogue_rows=[{"table_id": "orders", "metadata_level": "table"}],
        enrichment_rows=[], guardrail_rows=[], workspace_id="ws")
    assert assembled["sensitivity_assessment"] == section
    frozen = service.freeze_contract_record(draft={**draft, "contract_payload_json": json.dumps(assembled)}, audit={})
    assert json.loads(frozen["contract_payload_json"])["sensitivity_assessment"] == section
    assert "enrichment" in json.loads(frozen["contract_payload_json"])
    payload.pop("sensitivity_assessment")
    old = service.freeze_contract_record(draft={**draft, "contract_payload_json": json.dumps(payload)}, audit={})
    assert "sensitivity_assessment" not in json.loads(old["contract_payload_json"])
    section["history"][0]["sample_rows"] = [{"raw": "SENTINEL"}]
    with pytest.raises(ValueError): service.validate_contract_assessment(section)


def test_metadata_retirement_removes_registration_without_any_physical_mutation():
    """The retired table is excluded from setup and schema registries."""
    assert "METADATA_SENSITIVITY_FEEDBACK" not in CANONICAL_METADATA_TABLES
    assert "METADATA_SENSITIVITY_FEEDBACK" not in metadata_table_schema_registry()


def test_calculator_generates_a_readable_external_assessment_and_json_file_prompt():
    """The standalone calculator is a prompt generator; the AI returns the table and JSON artifact."""
    def message(**request):
        return json.loads(handle_message(json.dumps(request)))
    data = message(action="dataset", text="student_ref,faculty\nref-one,Science\nref-two,Arts\n")
    request = message(action="prepare_assessment", profile=data["profile"], dataset="Synthetic CSV")
    prompt = request["prompt"]
    context = json.loads(prompt.rsplit("\\n", 1)[1])
    assert context["response_schema"] == request["response_schema"]
    assert "readable Markdown table" in prompt
    assert "dataset classification summary" in prompt
    assert "downloadable file named sensitivity-assessment-response.json" in prompt
    assert "Do not ask the user to paste the JSON back into this calculator" in prompt
    assert "Return JSON only matching response_schema" not in prompt
    assert "ref-one" not in prompt
    result = message(action="prepare_prompt", profile=data["profile"])
    assert result["assessment_mode"] == "unassessed_upload"
    with pytest.raises(ValueError, match="Unsupported calculator action"):
        message(action="import_assessment", assessment_request=request, profile=data["profile"], response=json.dumps(response(request)))


def test_external_summary_matches_imported_personal_and_sensitive_indicators():
    """Imported dataset summaries must describe their validated column findings."""
    pending = prepared()
    request = pending["assessment_request"]
    answer = response(request)
    answer["columns"][0].update(personal=True, sensitive=True)
    imported = service.import_sensitivity_assessment(json.dumps(answer), pending, current_request=request)
    assert imported["contains_personal_data"] is True
    assert imported["contains_sensitive_data"] is True
    assert imported["suggestion_reasons"] == [answer["dataset_rationale"]]


def test_metadata_freshness_hash_is_sample_independent_and_preserves_approved_floors(monkeypatch):
    """Embedded staging can detect changed approvals without loading samples again."""
    policy = GovernanceConfig(ai_enrichment={"enabled": True}, sensitivity_assessment={
        "ai_endpoint_approved": True, "ai_allow_value_samples": True})
    context = {**runtime(external=False), "config": SimpleNamespace(governance_config=policy)}
    monkeypatch.setattr(service, "load_profile_sample", lambda **_: {"capture_status": "captured", "rows": [{"student_ref": "PRIVATE_SAMPLE_SENTINEL"}]})
    def provider(prompt, **_):
        supplied = json.loads(prompt.rsplit("\n", 1)[1])
        return assessment_response(prompt, response({"assessment_id": supplied["assessment_id"], "references": {c["ref"]: None for c in supplied["columns"]}}))
    monkeypatch.setattr(service, "invoke_fabric_ai", provider)
    completed = service.assess_sensitivity_profile(profile(), context=context)
    assert completed["ai_status"] == "completed"
    fresh = service.assess_sensitivity_profile(profile(), ai_sample_values=False, context={**context, "_assessment_method": "external_ai"})
    assert fresh["assessment_request"]["context_hash"] == completed["assessment_request"]["context_hash"]
    monkeypatch.setattr(service, "assessment_contract_evidence", lambda *_: {"classification": "Confidential", "columns": {"student_ref": {"classification": "Confidential"}}})
    changed = service.assess_sensitivity_profile(profile(), ai_sample_values=False, context={**context, "_assessment_method": "external_ai"})
    assert changed["scope"] == completed["scope"]
    assert changed["assessment_request"]["context_hash"] != completed["assessment_request"]["context_hash"]
