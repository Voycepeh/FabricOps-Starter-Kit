"""Frozen Contract examples respect current ownership, sharing and review provenance."""

from copy import deepcopy
import json

import pytest

from fabricops_kit.data_contract import shared as service
from tests.unit.test_unified_sensitivity_assessment import profile, runtime, response
from tests.unit.test_dataset_stewardship import review_runtime as _review_runtime_fixture


@pytest.fixture
def review_runtime(monkeypatch):
    """Reuse the storage-free review validator fixture."""
    return _review_runtime_fixture.__wrapped__(monkeypatch)


ASSET = {"asset_workspace_id": "workspace", "table_id": "orders", "asset_type": "TABLE"}
OWNER = {"status": "resolved", "steward_id": "hr", "registry_revision": 1}


def history_entry(state, identity="assessment"):
    """Use the actual staging validator to construct persisted review records."""
    state["assessment"]["assessment_id"] = identity
    state["assessment"]["operator_id"] = "operator"
    return service.review_sensitivity_assessment(state["assessment"], state["decisions"],
        context={"config": {}}, spark_session=None)


def frozen(entry, *, table="orders", version=1, status="frozen", team="hr"):
    """Construct an exact physical frozen Contract without external storage."""
    return {**ASSET, "table_id": table, "contract_id": "contract-" + table,
        "contract_version": version, "status": status, "_committed_at": f"2026-12-{version:02}T00:00:00Z",
        "contract_payload_json": json.dumps({"stewardship": {"steward_id": team},
            "sensitivity_assessment": {"schema_version": 1, "history": [entry]},
            "raw_sample_rows": [{"identifier": "RAW_SENTINEL"}]})}


def setup_memory(monkeypatch, spark_session, rows):
    """Mock physical metadata reads while retaining actual Spark filtering."""
    frame = spark_session.createDataFrame(rows)
    monkeypatch.setattr(service, "_assessment_frame", lambda *a: frame)
    monkeypatch.setattr(service, "require_dataset_steward", lambda *a, **k: OWNER)
    monkeypatch.setattr(service, "dataset_stewardship", lambda asset, **k: (
        {"status": "resolved", "steward_id": "other"} if asset["table_id"] == "transferred" else OWNER))
    return {"config": {}, "scope_workspace_id": "workspace", "_spark_session": spark_session}


@pytest.mark.parametrize("descriptions", [True, False])
def test_memory_scopes_transfers_relevance_frozen_status_and_dedup(review_runtime, monkeypatch, spark_session, descriptions):
    """Keep dataset history across transfers while excluding unrelated or unauthorised examples."""
    entry = history_entry(review_runtime)
    old = deepcopy(entry)
    old["ownership"]["steward_id"] = "previous-team"
    legacy = deepcopy(entry)
    legacy["assessment_id"] = "legacy"
    for key in ("operator_id", "memory_sources", "decisions"):
        legacy.pop(key)
    irrelevant = deepcopy(entry)
    irrelevant["recommendations"]["columns"][0]["column_name"] = "unrelated"
    irrelevant["decisions"]["column:unrelated"] = irrelevant["decisions"].pop("column:identifier")
    rows = [frozen(old, version=1), frozen(old, version=2), frozen(entry, table="similar"),
        frozen(entry, table="transferred"), frozen(entry, table="draft", status="draft"),
        frozen(irrelevant, table="irrelevant"), frozen(old, table="old-team"),
        frozen(legacy, table="legacy")]
    for row in rows:
        if row["table_id"] not in {"orders", "legacy"}:
            payload = json.loads(row["contract_payload_json"])
            payload["sensitivity_assessment"]["history"][0]["assessment_id"] = row["table_id"]
            row["contract_payload_json"] = json.dumps(payload)
    runtime_context = setup_memory(monkeypatch, spark_session, rows)
    runtime_context["config"] = runtime(descriptions=descriptions)["config"]
    memory = service.assessment_review_memory(ASSET, {"identifier": {}}, OWNER, runtime_context)
    assert memory["records"][0]["recommendations"][0]["rationale"] == old["recommendations"]["columns"][0]["rationale"]
    assert [source["assessment_id"] for source in memory["sources"]] == ["assessment", "legacy", "similar"]
    assert memory["sources"][0]["contract_version"] == 2
    assert memory["records"][0]["scope"] == "same_dataset"
    assert memory["records"][0]["original_steward_id"] == "previous-team"
    assert memory["records"][1]["reviewed_classifications"] == {}
    assert "RAW_SENTINEL" not in json.dumps(memory)
    assert "operator" not in json.dumps(memory) and "reviewer_id" not in json.dumps(memory)
    assert memory == service.assessment_review_memory(ASSET, {"identifier": {}}, OWNER, runtime_context)


def test_memory_accepts_relevant_current_team_examples_and_bounds_context(review_runtime, monkeypatch, spark_session):
    """Cap relevant current-team examples by record count and character budget."""
    rows = []
    for number in range(18):
        entry = history_entry(review_runtime, "example-" + str(number))
        entry["recommendations"]["columns"][0]["rationale"] = "Reason " * 200
        rows.append(frozen(entry, table=f"similar-{number:02}"))
    runtime_context = setup_memory(monkeypatch, spark_session, rows)
    memory = service.assessment_review_memory(ASSET, {"identifier": {}}, OWNER, runtime_context)
    assert len(memory["records"]) == len(memory["sources"]) == 12
    assert all(record["scope"] == "current_team_example" for record in memory["records"])
    assert all("dataset_recommendation" not in record for record in memory["records"])
    assert sum(len(json.dumps(record, sort_keys=True)) for record in memory["records"]) <= 24000
    assert all(len(record["recommendations"][0]["rationale"]) == 500 for record in memory["records"])


def test_memory_authorization_precedes_history_reads(monkeypatch):
    """Removing the sharing gate never bypasses the operator's access check."""
    def denied(*a, **k):
        raise PermissionError("No access to the accountable team")
    monkeypatch.setattr(service, "require_dataset_steward", denied)
    monkeypatch.setattr(service, "_assessment_frame", lambda *a: pytest.fail("No history reads before authorization"))
    with pytest.raises(PermissionError, match="accountable team"):
        service.assessment_review_memory(ASSET, {}, OWNER, {})


@pytest.mark.parametrize("method", ["embedded_ai", "external_ai"])
def test_resolved_owner_requires_authority_before_ai_samples_or_prompt(monkeypatch, method):
    """Reject unauthorised operators before preparing either assessment method."""
    def denied(*a, **k):
        raise PermissionError("Not an authorised stewardship team member")
    monkeypatch.setattr(service, "require_dataset_steward", denied)
    monkeypatch.setattr(service, "load_profile_sample", lambda **k: pytest.fail("No samples before authority"))
    monkeypatch.setattr(service, "invoke_fabric_ai", lambda *a, **k: pytest.fail("No AI before authority"))
    monkeypatch.setattr(service, "stewardship_actor", lambda: "actual-operator")
    monkeypatch.setattr(service, "dataset_stewardship", lambda *a, **k: OWNER)
    monkeypatch.setattr(service, "stewardship_registry", lambda **k: ({}, {"revision": 1}))
    value = {**profile(), "assessment_reference": ASSET}
    with pytest.raises(PermissionError, match="team member"):
        service.assess_sensitivity_profile(value, context={**runtime(), "_assessment_method": method, "_assessment_governed_review": True})


@pytest.mark.parametrize("descriptions", [True, False])
def test_governed_prompt_parity_operator_and_memory_freshness(monkeypatch, descriptions):
    """Both transports bind identical memory and reject changed frozen history."""
    memory = {"status": "available", "records": [{"scope": "same_dataset", "lesson": "Context changed"}], "sources": []}
    monkeypatch.setattr(service, "require_dataset_steward", lambda *a, **k: OWNER)
    monkeypatch.setattr(service, "dataset_stewardship", lambda *a, **k: OWNER)
    monkeypatch.setattr(service, "stewardship_registry", lambda **k: ({}, {"revision": 1}))
    monkeypatch.setattr(service, "stewardship_actor", lambda: "actual-operator")
    monkeypatch.setattr(service, "assessment_review_memory", lambda *a, **k: deepcopy(memory))
    monkeypatch.setattr(service, "assessment_contract_evidence", lambda *a: {})
    monkeypatch.setattr(service, "assess_lineage_protection", lambda *a: {})
    def provider(prompt, **k):
        supplied = json.loads(prompt.rsplit("\n", 1)[1])
        return json.dumps(response({"assessment_id": supplied["assessment_id"], "references": {item["ref"]: None for item in supplied["columns"]}}))
    monkeypatch.setattr(service, "invoke_fabric_ai", provider)
    value = {**profile(), "assessment_reference": ASSET}
    context = {**runtime(external=False, descriptions=descriptions), "_assessment_governed_review": True}
    embedded = service.assess_sensitivity_profile(value, context=context)
    external = service.assess_sensitivity_profile(value, context={**context, "_assessment_method": "external_ai"})
    assert embedded["ai_status"] == "completed"
    assert embedded["assessment_request"]["context_hash"] == external["assessment_request"]["context_hash"]
    assert external["operator_id"] == "actual-operator"
    assert "actual-operator" not in external["assessment_request"]["prompt"]
    assert json.loads(external["assessment_request"]["prompt"].rsplit("\n", 1)[1])["frozen_review_memory"] == memory
    memory["records"][0]["lesson"] = "New frozen decision"
    fresh = service.assess_sensitivity_profile(value, context={**context, "_assessment_method": "external_ai"})
    with pytest.raises(ValueError, match="context changed"):
        service.import_sensitivity_assessment(json.dumps(response(external["assessment_request"])), external,
            current_request=fresh["assessment_request"])


def test_operator_reviewer_decisions_and_legacy_history_are_separate(review_runtime):
    """Preserve actual operator and explicit decisions without rewriting older history."""
    entry = history_entry(review_runtime)
    assert entry["operator_id"] == "operator"
    assert entry["review"]["reviewer_id"] == "alice"
    assert entry["decisions"] == {key: value["classification"] for key, value in review_runtime["decisions"].items()}
    service.validate_contract_assessment({"schema_version": 1, "history": [entry]})
    for key in ("operator_id", "memory_sources", "decisions"):
        entry.pop(key)
    service.validate_contract_assessment({"schema_version": 1, "history": [entry]})
    entry["memory_sources"] = [{"sample_rows": ["RAW_SENTINEL"]}]
    with pytest.raises(ValueError, match="memory source"):
        service.validate_contract_assessment({"schema_version": 1, "history": [entry]})
