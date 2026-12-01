"""Advisory assessment uses existing aggregates and exact, reusable provenance."""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fabricops_kit import GovernanceConfig
from fabricops_kit.config import shared as config
from fabricops_kit.config.metadata_schemas import decode_metadata_row, encode_metadata_row
from fabricops_kit.data_contract import shared as engine
from fabricops_kit.pipeline import shared


@pytest.fixture
def assessment_runtime(monkeypatch):
    """Use the real classifier with generic frozen Contract evidence and no services."""
    governance = GovernanceConfig()
    context = {"scope_workspace_id": "execution", "config": SimpleNamespace(governance_config=governance),
               "execution_plan": SimpleNamespace(plan_id="current-run", permits_persistence=True, evidence={})}
    contract = {"classification": "Restricted", "columns": {"amount": {"classification": "Restricted", "data_type": "long"}},
                "provenance": {"activation_id": "activation", "contract_id": "contract", "contract_version": 1,
                               "payload_sha256": "a" * 64}}
    monkeypatch.setattr(config, "read_governance_settings", lambda *a, **kw: None)
    monkeypatch.setattr(engine, "assessment_contract_evidence", lambda *a: deepcopy(contract))
    monkeypatch.setattr(engine, "assess_lineage_protection", lambda *a: {})
    previous = Mock(return_value=None)
    monkeypatch.setattr(shared, "_previous_sensitivity_assessment", previous)
    assess = Mock(wraps=engine.assess_sensitivity_profile)
    monkeypatch.setattr(engine, "assess_sensitivity_profile", assess)
    monkeypatch.setattr(engine, "invoke_assessment_ai", Mock(side_effect=AssertionError("AI must remain opt-in")))
    monkeypatch.setattr(engine, "_scan_sensitivity_values", Mock(side_effect=AssertionError("no additional value scan")))
    return context, contract, assess, previous


def profile_result(*, snapshot="snapshot", version=7):
    """Represent one complete aggregate snapshot, never business records."""
    return {"profile": [{"COLUMN_NAME": "amount", "DATA_TYPE": "long", "ROW_COUNT": 25,
                         "profile_snapshot_id": snapshot}],
            "profile_scope": "full_table", "profiling_max_rows": None,
            **({"delta_version": version, "delta_table_id": "delta-table"} if version is not None else {}),
            "assessment_reference": {"table_id": "orders", "asset_type": "TABLE", "asset_workspace_id": "physical",
                                     "physical": {"item_id": "lakehouse", "kind": "lakehouse", "asset_workspace_id": "physical"},
                                     "run_id": "current-run", "operation": "read", "profile_subject": "physical_source"}}


def test_assessment_collects_only_the_existing_aggregate_once(assessment_runtime):
    """Detach existing profile rows once; do not request a source DataFrame or AI."""
    context, _contract, assess, _previous = assessment_runtime
    result = profile_result()
    aggregate = Mock()
    aggregate.collect.return_value = result["profile"]
    result["profile"] = aggregate
    shared.assess_pipeline_profile(result, context=context)
    aggregate.collect.assert_called_once_with()
    assess.assert_called_once()
    assert isinstance(assess.call_args.args[0]["profile"], list)
    assert "dataframe" not in assess.call_args.kwargs and "use_ai" not in assess.call_args.kwargs
    assert result["profile"] is aggregate
    assessment = result["sensitivity_assessment"]
    assert assessment["classification"] == assessment["approved_classification"] == "Restricted"
    assert result["sensitivity_assessment_provenance"]["eligible_for_reuse"] is True


def test_exact_pinned_evidence_reuses_assessment_across_snapshots(assessment_runtime):
    """A new profile ID alone does not invalidate the same immutable Delta source."""
    context, _contract, assess, _previous = assessment_runtime
    first = shared.assess_pipeline_profile(profile_result(), context=context)
    second = shared.assess_pipeline_profile(profile_result(snapshot="new-snapshot"), context=context)
    assert assess.call_count == 1
    assert second["sensitivity_assessment_provenance"]["status"] == "reused"
    assert second["sensitivity_assessment_provenance"]["assessed_at"] == first["sensitivity_assessment_provenance"]["assessed_at"]
    assert second["sensitivity_assessment"]["scope"]["profile_snapshot_id"] == "snapshot"
    assert second["profile"][0]["profile_snapshot_id"] == "new-snapshot"


def test_persisted_advisory_can_be_reused_in_a_later_run(assessment_runtime):
    """Restore exact advisory provenance without changing approved Contract values."""
    context, contract, assess, previous = assessment_runtime
    original = deepcopy(contract)
    first = shared.assess_pipeline_profile(profile_result(), context=context)
    record = first["sensitivity_assessment_provenance"]
    context["execution_plan"].evidence.clear()
    context["execution_plan"].plan_id = "later-run"
    previous.return_value = record
    later = profile_result(snapshot="later-snapshot")
    later["assessment_reference"]["run_id"] = "later-run"
    shared.assess_pipeline_profile(later, context=context)
    assert assess.call_count == 1
    assert later["sensitivity_assessment_provenance"]["source_run_id"] == "current-run"
    assert later["sensitivity_assessment_provenance"]["status"] == "reused"
    assert contract == original


@pytest.mark.parametrize("change", ["contract", "policy", "version", "delta_table", "scope", "asset", "binding", "metrics", "write_run"])
def test_changed_assessment_inputs_force_reassessment(assessment_runtime, monkeypatch, change):
    """Contract, policy, data, scope and output execution changes invalidate reuse."""
    context, contract, assess, _previous = assessment_runtime
    shared.assess_pipeline_profile(profile_result(), context=context)
    changed = profile_result()
    if change == "contract":
        contract["provenance"]["payload_sha256"] = "b" * 64
    elif change == "policy":
        fingerprint = engine.sensitivity_policy_fingerprint
        monkeypatch.setattr(engine, "sensitivity_policy_fingerprint", lambda value: "changed-" + fingerprint(value))
    elif change == "version":
        changed["delta_version"] += 1
    elif change == "delta_table":
        changed["delta_table_id"] = "recreated-table"
    elif change == "scope":
        changed.update(profile_scope="bounded_selection", profiling_max_rows=25)
    elif change == "asset":
        changed["assessment_reference"]["asset_workspace_id"] = "other-physical"
    elif change == "binding":
        changed["assessment_reference"]["physical"]["item_id"] = "other-lakehouse"
    elif change == "metrics":
        changed["profile"][0]["ROW_COUNT"] += 1
    else:
        changed["assessment_reference"].update(operation="write", run_id="other-run", profile_subject="persisted_output")
    shared.assess_pipeline_profile(changed, context=context)
    assert assess.call_count == 2
    assert changed["sensitivity_assessment_provenance"]["status"] == "assessed"


def test_missing_immutable_evidence_never_reuses_even_identical_statistics(assessment_runtime):
    """Matching aggregates do not prove unchanged source data."""
    context, _contract, assess, previous = assessment_runtime
    for _ in range(2):
        result = profile_result(version=None)
        result["profile"][0].pop("profile_snapshot_id")
        shared.assess_pipeline_profile(result, context=context)
        assert result["sensitivity_assessment_provenance"]["eligible_for_reuse"] is False
    assert assess.call_count == 2
    previous.assert_not_called()


def test_unresolved_classification_keeps_confidential_handling_separate(assessment_runtime):
    """A suspected email does not become an approved or definitive Confidential label."""
    context, contract, assess, previous = assessment_runtime
    contract.clear()
    for _ in range(2):
        result = profile_result()
        result["profile"][0]["MIN_VALUE"] = "person@example.test"
        shared.assess_pipeline_profile(result, context=context)
        assessment = result["sensitivity_assessment"]
        assert assessment["classification"] is assessment["approved_classification"] is None
        assert assessment["minimum_handling_classification"] == "Confidential"
        assert assessment["columns"][0]["classification"] is None
        assert result["sensitivity_assessment_provenance"]["eligible_for_reuse"] is False
    assert assess.call_count == 2
    previous.assert_not_called()


def test_historical_reuse_is_explicitly_scoped_to_the_old_snapshot(assessment_runtime):
    """Retained results do not describe the current physical table state."""
    context, _contract, assess, _previous = assessment_runtime
    shared.assess_pipeline_profile(profile_result(), context=context)
    historical = profile_result()
    historical["historical_profile"] = True
    shared.assess_pipeline_profile(historical, context=context)
    assert assess.call_count == 1
    assert historical["sensitivity_assessment_provenance"]["status"] == "reused"
    assessment = historical["sensitivity_assessment"]
    assert "historical_profile" in assessment["limitations"]
    assert assessment["human_review_required"] is True
    assert historical["sensitivity_assessment_provenance"]["eligible_for_reuse"] is False
    assert "retained snapshot; not current table state" in shared.sensitivity_presentation(assessment)


def test_advisory_failure_does_not_fail_a_successful_profile(assessment_runtime):
    """Unavailable assessment is visible, unresolved and never eligible for reuse."""
    context, _contract, assess, _previous = assessment_runtime
    assess.side_effect = RuntimeError("assessment service unavailable")
    result = shared.assess_pipeline_profile(profile_result(), context=context)
    assert result["sensitivity_assessment_provenance"]["status"] == "unavailable"
    assert result["sensitivity_assessment"]["classification"] is None
    assert result["sensitivity_assessment"]["human_review_required"] is True
    assert result["sensitivity_assessment_provenance"]["eligible_for_reuse"] is False


def test_invalid_cached_result_requires_a_fresh_assessment(assessment_runtime):
    """A damaged cache is neither trusted nor allowed to hide valid current evidence."""
    context, _contract, assess, _previous = assessment_runtime
    shared.assess_pipeline_profile(profile_result(), context=context)
    cached = next(iter(context["execution_plan"].evidence["sensitivity_assessments"].values()))
    cached["result_json"] = "invalid JSON"
    result = shared.assess_pipeline_profile(profile_result(), context=context)
    assert assess.call_count == 2
    assert result["sensitivity_assessment_provenance"]["status"] == "assessed"


def test_advisory_failure_preserves_the_approved_handling_floor(assessment_runtime):
    """Failure leaves suggestion unresolved while retaining Confidential approved handling."""
    context, contract, assess, _previous = assessment_runtime
    contract["classification"] = "Confidential"
    assess.side_effect = RuntimeError("assessment unavailable")
    result = shared.assess_pipeline_profile(profile_result(), context=context)
    assessment = result["sensitivity_assessment"]
    assert assessment["classification"] is None
    assert assessment["approved_classification"] == "Confidential"
    assert assessment["minimum_handling_classification"] == "Confidential"
    assert assessment["human_review_required"] is True


def test_advisory_record_round_trips_without_changing_released_profiling_fields(assessment_runtime):
    """Advisory additions preserve retained Run field sets and result integrity."""
    context, _contract, _assess, _previous = assessment_runtime
    result = shared.assess_pipeline_profile(profile_result(), context=context)
    event = {"context_key": "context", "activity": "standard", "status": "passed"}
    old = {"run_schema_version": 4, "profiling": [event]}
    before = decode_metadata_row("METADATA_PIPELINE_RUN", old)
    assert "sensitivity_assessment" not in before["profiling"][0]
    event["sensitivity_assessment"] = result["sensitivity_assessment_provenance"]
    physical = encode_metadata_row("METADATA_PIPELINE_RUN", old)
    decoded = decode_metadata_row("METADATA_PIPELINE_RUN", physical)
    assert decoded["profiling"][0]["sensitivity_assessment"] == event["sensitivity_assessment"]
    event["sensitivity_assessment"]["result_json"] = "{}"
    with pytest.raises(ValueError, match="Invalid advisory"):
        encode_metadata_row("METADATA_PIPELINE_RUN", old)


@pytest.mark.parametrize("persistent", [True, False])
@pytest.mark.parametrize("operation", ["read", "write"])
def test_scheduler_carries_advisory_into_the_standard_run_event(assessment_runtime, monkeypatch, persistent, operation):
    """Persistent modes save typed advisory results; Dry Run retains only session records."""
    context, _contract, _assess, _previous = assessment_runtime
    context["execution_plan"].permits_persistence = persistent
    descriptor = {"asset_workspace_id": "physical", "table_id": "orders", "asset_type": "TABLE",
                  "workspace_id": "execution"}
    monkeypatch.setattr(shared, "profiling_context_key", lambda *a, **kw: ("context", descriptor))
    monkeypatch.setattr(shared, "profiling_completion_history", lambda *a, **kw: {})
    persisted = []

    def persist(plan, **kwargs):
        if plan.permits_persistence:
            persisted.append(deepcopy(plan.evidence.get("profiling", [])))

    def execute(**kwargs):
        runtime = kwargs["context"]
        value = profile_result(snapshot=runtime.get("_profile_snapshot_id", "diagnostic"))
        value["profile_scope"] = runtime["_profile_scope"]["profile_scope"]
        value["assessment_reference"].update(operation=operation)
        if not persistent and operation == "write":
            value["assessment_reference"]["profile_subject"] = "prepared_input"
        return shared.assess_pipeline_profile(value, context=runtime)

    monkeypatch.setattr(shared, "persist_pipeline_run", persist)
    monkeypatch.setattr(shared, "execute_table_profile", execute)
    result = shared.schedule_table_profiling("orders", operation, context=context,
        dataframe=Mock() if operation == "write" else None)
    journal = context["execution_plan"].evidence["profiling"]
    event = next(event for event in journal if event["activity"] == "standard" and event["status"] == "passed")
    assert event["results_persisted"] is persistent
    assert event["sensitivity_assessment"] == result["sensitivity_assessment_provenance"]
    assert result["sensitivity_assessment"]["approved_classification"] == "Restricted"
    assert bool(persisted) is persistent
    if persistent:
        assert any(item.get("sensitivity_assessment") == event["sensitivity_assessment"] for item in persisted[-1])
    assert decode_metadata_row("METADATA_PIPELINE_RUN", {
        "run_schema_version": 4, "profiling": [event]})["profiling"][0]["sensitivity_assessment"] == event["sensitivity_assessment"]


def test_prior_algorithm_assessment_remains_readable_but_is_not_reused(assessment_runtime):
    """A policy hash alone cannot authorize reuse across assessment algorithms."""
    context, _contract, assess, previous = assessment_runtime
    first = shared.assess_pipeline_profile(profile_result(), context=context)
    retained = deepcopy(first["sensitivity_assessment_provenance"])
    retained["version"] = 1
    record = {"run_schema_version": 4, "profiling": [{"context_key": "context", "activity": "standard",
        "status": "passed", "sensitivity_assessment": retained}]}
    decoded = decode_metadata_row("METADATA_PIPELINE_RUN", record)
    assert decoded["profiling"][0]["sensitivity_assessment"]["version"] == 1
    context["execution_plan"].evidence.clear()
    previous.return_value = retained
    again = shared.assess_pipeline_profile(profile_result(snapshot="current"), context=context)
    assert assess.call_count == 2
    assert again["sensitivity_assessment_provenance"]["version"] == 2
    assert again["sensitivity_assessment_provenance"]["status"] == "assessed"
