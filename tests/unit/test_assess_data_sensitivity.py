"""Data Sensitivity Assessment policy, evidence, and bounded inheritance tests."""

from datetime import UTC, datetime
from importlib import import_module
from itertools import product
from types import SimpleNamespace

import pytest

from tests.helpers import assessment_response
from fabricops_kit import GovernanceConfig
from tests.helpers import explicit_sensitivity_policy
from fabricops_kit.data_contract.shared import assess_sensitivity_profile
from fabricops_kit.data_contract import shared
from fabricops_kit.pipeline import shared as pipeline


def _profile(*names, **values):
    return {"profile": [{"COLUMN_NAME": name, "DATA_TYPE": "string", **values} for name in names],
            "profile_scope": "full_table"}


def _context(**options):
    """Use an explicitly authored example policy for policy-enforcement regressions."""
    if "classification_levels" not in options:
        options["sensitivity_assessment"] = explicit_sensitivity_policy(**options.get("sensitivity_assessment", {}))
    return {"scope_workspace_id": "dev", "config": SimpleNamespace(
        governance_config=GovernanceConfig(**options))}


def test_mixed_profile_snapshots_are_rejected_before_assessment():
    """Reject rows from different snapshots before policy evaluation."""
    profile = [{"COLUMN_NAME": name, "PROFILE_SNAPSHOT_ID": name} for name in ("first", "second")]
    with pytest.raises(ValueError, match="more than one snapshot"):
        assess_sensitivity_profile({"profile": profile})


def test_ai_is_one_sanitised_validated_request(monkeypatch):
    """Model input contains no raw value, schema identifier or unapproved description."""
    calls = []

    def invoke(prompt, **_):
        calls.append(prompt)
        return (assessment_response(prompt, '{"columns": [{"ref": "c0", "classification": "Unclassified", "personal": null, "rationale": "Review the business meaning of this column.", "sensitive": null}, {"ref": "c1", "classification": null, "personal": null, "sensitive": null, "rationale": "Business meaning is not established."}], "dataset_classification": null, "dataset_rationale": "Review the supplied evidence and unresolved business meaning."}'))

    monkeypatch.setattr(shared, "invoke_fabric_ai", invoke)
    context = _context(ai_enrichment={"enabled": True, "sensitive_data_prompt": "Generic policy"},
                       sensitivity_assessment={"ai_endpoint_approved": True})
    result = assess_sensitivity_profile(
        _profile("PRIVATE_NAME", "other", MIN_VALUE="private@example.test"),
        description="Unapproved free text", context=context,
    )
    assert len(calls) == 1 and "Generic policy" in calls[0]
    assert not any(secret in calls[0] for secret in ("PRIVATE_NAME", "private@example.test", "Unapproved free text"))
    assert result["columns"][0]["assessment_method"] == "ai_assisted"
    assert result["minimum_handling_classification"] == "Unclassified"
    assert result["human_review_required"]


def test_explicit_ai_reviews_resolved_columns_for_combined_disclosure(monkeypatch):
    """Resolved individual categories must not hide combined risk from requested AI."""
    import json
    calls = []
    def invoke(prompt, **_):
        calls.append(prompt)
        return assessment_response(prompt, {"columns": [{"ref": f"c{i}", "classification": "Restricted", "personal": None,
            "sensitive": None, "rationale": "Apply the explicit requirement."} for i in range(2)],
            "dataset_classification": "Confidential", "dataset_rationale": "Combining c0 and c1 needs additional review."})
    monkeypatch.setattr(shared, "invoke_fabric_ai", invoke)
    context = _context(ai_enrichment={"enabled": True}, sensitivity_assessment={"ai_endpoint_approved": True})
    result = assess_sensitivity_profile(_profile("contact", "budget"),
        column_definitions={"contact": {"category": "business_contact"}, "budget": {"category": "internal_budget"}},
        context=context)
    assert len(calls) == 1 and result["ai_status"] == "completed"
    assert result["minimum_handling_classification"] == "Confidential"
    assert len(result["columns"]) == 2 and result["human_review_required"]


@pytest.mark.parametrize("response", ["not json", '{"columns": [{"ref": "unknown", "rationale": "Review the business meaning of this column.", "sensitive": null}], "dataset_classification": null, "dataset_rationale": "Review the supplied evidence and unresolved business meaning."}'])
def test_malformed_ai_never_generates_a_fallback_classification(monkeypatch, response):
    """Validate the entire response before updating provisional findings."""
    monkeypatch.setattr(shared, "invoke_fabric_ai", lambda *_a, **_k: response)
    result = assess_sensitivity_profile(_profile("column"), context=_context(
        ai_enrichment={"enabled": True}, sensitivity_assessment={"ai_endpoint_approved": True}))
    assert result["ai_status"] == "invalid_response"
    assert result["classification"] is None
    assert result["minimum_handling_classification"] is None


def _graph(source, target, source_column, output_column):
    nodes = [
        {"node_id": "root", "node_type": "SOURCE_COLUMN", "table_id": source,
         "asset_workspace_id": "dev", "asset_type": "TABLE", "name": source_column,
         "column_id": f"{source}:{source_column}", "data_type": "bigint"},
        {"node_id": "alias", "node_type": "EXPRESSION", "operation": "Alias", "data_type": "bigint"},
        {"node_id": "column", "node_type": "COLUMN", "operation": "Project", "data_type": "bigint"},
    ]
    return {"version": 1, "scope": "write_input", "nodes": nodes,
            "outputs": [{"column_name": output_column, "column_id": f"{target}:{output_column}",
                         "node_id": "column", "status": "complete",
                         "sources": [{"node_id": "root", "dependency_types": ["VALUE"]}]}],
            "edges": [{"source_node_id": a, "target_node_id": b, "dependency_type": "VALUE"}
                      for a, b in (("root", "alias"), ("alias", "column"))]}


def test_captured_graph_accepts_consecutive_pyspark_steps(spark_session):
    """Trace filter, rename and deduplication through one analysed Spark graph."""
    tracker = pipeline.LineageTracker()
    source = spark_session.createDataFrame([(1, 10)], "staff_id long, salary long")
    tracker.register(source, {"table_id": "staff", "asset_workspace_id": "dev", "asset_type": "TABLE"})
    from pyspark.sql import functions as F
    transformed = (source.filter("salary > 0").withColumnRenamed("staff_id", "employee_id")
                   .dropDuplicates().withColumn("salary_band", F.col("salary") + 1))
    graph = pipeline._lineage_graph(tracker.analyse(transformed), transformed.columns, "output", "overwrite")
    index = shared._SensitivityGraph(graph)
    supported, direct, roots, population = index.column("employee_id", "bigint")
    assert supported and direct and population and roots[0]["name"] == "staff_id"
    assert not index.column("salary_band", "bigint")[1]


def test_bounded_verified_chain_reaches_last_approved_source(monkeypatch):
    """A published intermediate with no active label can inherit through a verified current link."""
    lineage = shared._SensitivityLineage({}, {"Restricted": 0, "Confidential": 1})
    start = datetime(2026, 1, 2, tzinfo=UTC)
    now = int(start.timestamp() * 1_000_000)

    def publication(run_id, source, target, a, b, stamp):
        op = {"operation_key": "target:" + target}
        read = {"asset_workspace_id": "dev", "table_id": source, "asset_type": "TABLE",
                "pipeline_role": "source", "status": "succeeded", "started_at": stamp, "destination": {}}
        return ({"run_id": run_id, "operations": [read]}, op,
                shared._SensitivityGraph(_graph(source, target, a, b)),
                int(stamp.timestamp() * 1_000_000) + 1_000)

    ab = publication("run-b", "a", "b", "id", "renamed", start.replace(day=1))
    bc = publication("run-c", "b", "c", "renamed", "employee_id", start)
    seen = []

    def approved(source, *_args):
        seen.append(source["table_id"])
        return ("Confidential", "Confidential", {"contract_version": 3}, False) if source["table_id"] == "a" else (
            None, None, None, False)

    monkeypatch.setattr(lineage, "approved_source", approved)
    monkeypatch.setattr(lineage, "publication", lambda *_: ab)
    monkeypatch.setattr(lineage, "history", lambda *_, **_kwargs: [{"instant": now - 50}])
    inherited = lineage.walk(bc, "employee_id", "bigint")
    assert inherited["classification"] == "Confidential"
    assert seen == ["b", "a"]
    computed = publication("run-computed", "b", "c", "renamed", "employee_id", start)
    computed[2].nodes["alias"]["operation"] = "Substring"
    derived = lineage.walk(computed, "employee_id", "bigint")
    assert derived["classification"] is None and derived["floor"] == "Confidential"
    assert derived["review"] == "transformed_upstream_information"
    monkeypatch.setattr(lineage, "history", lambda *_, **_kwargs: [{"instant": now + 2}, {"instant": now - 50}])
    unverified = lineage.walk(bc, "employee_id", "bigint")
    assert unverified["classification"] is None
    assert unverified["review"] == "upstream_approval_unverified"


def test_dry_run_and_skipped_profiles_have_explicit_scope():
    """A prepared input or missing activity cannot become a full output assessment."""
    dry = {**_profile("value"), "profile_scope": "supplied_dataframe",
           "assessment_reference": {"profile_subject": "prepared_input"}}
    assert assess_sensitivity_profile(dry)["scope"]["kind"] == "supplied_dataframe"
    skipped = {"status": "passed", "profile_scope": "full_table",
               "activities": {"standard": {"status": "skipped"}}}
    result = assess_sensitivity_profile(skipped)
    assert result["scope"]["kind"] == "unknown"
    assert "standard_profile_unavailable" in result["limitations"]


def test_scheduled_profile_reuses_exact_scoped_snapshot(spark_session, monkeypatch):
    """A result resolves its completed profile by Run, snapshot, physical asset and role."""
    time = datetime(2026, 1, 2, tzinfo=UTC)
    metadata = spark_session.createDataFrame([
        ("asset", "dev", "TABLE", "run", "wanted", "target", "selected", "string", "full_table", time),
        ("asset", "other", "TABLE", "run", "wanted", "target", "cross_workspace", "string", "full_table", time),
        ("asset", "dev", "TABLE", "run", "other", "target", "different_snapshot", "string", "full_table", time),
        ("asset", "dev", "TABLE", "run", "wanted", "source", "different_role", "string", "full_table", time),
    ], ["table_id", "asset_workspace_id", "asset_type", "run_id", "profile_snapshot_id", "pipeline_role",
        "column_name", "data_type", "profile_scope", "_committed_at"])
    requests = []

    def frame(table, _):
        requests.append(table)
        return metadata

    monkeypatch.setattr(shared, "_assessment_frame", frame)
    result = {"status": "passed", "profile_scope": "full_table", "assessment_reference": {
        "table_id": "asset", "asset_workspace_id": "dev", "asset_type": "TABLE",
        "run_id": "run", "operation": "write", "profile_subject": "persisted_output",
    }, "activities": {"standard": {"status": "passed", "profile_snapshot_id": "wanted",
                                   "executed_at": time.isoformat()}}}
    columns, scope, asset, one, limitations = shared.assessment_profile_evidence(result, {"config": {}})
    assert list(columns) == ["selected"]
    assert scope["profile_snapshot_id"] == "wanted" and scope["kind"] == "full_table"
    assert asset["asset_workspace_id"] == "dev" and not one and not limitations
    assert requests == ["METADATA_DATA_PROFILED"]


def test_publication_requires_exact_version_and_successful_treatment(monkeypatch):
    """A full profile and a successful Run are insufficient without the same pinned Delta version."""
    asset = {"table_id": "target", "asset_workspace_id": "dev", "asset_type": "TABLE"}
    event = {**asset, "profile_snapshot_id": "snapshot", "activity": "standard",
             "status": "passed", "results_persisted": True, "trigger": "write",
             "profile_scope": "full_table", "delta_version": 9}
    contract = {"contract_id": "contract", "contract_version": 2, "payload_sha256": "digest"}
    operation = {**contract, "write_mode": "overwrite", "stages": [
        {"stage": "Sensitive Data", "status": "passed"}]}
    monkeypatch.setattr(shared._SensitivityLineage, "history", lambda *_: [{"version": 9}])
    monkeypatch.setattr(shared._SensitivityLineage, "publication",
                        lambda *_, **_kwargs: ({"profiling": [event]}, operation))
    monkeypatch.setattr(shared._SensitivityLineage, "walk", lambda *args: {"floor": "Restricted"})
    scope = {"kind": "full_table", "operation": "write", "run_id": "run",
             "profile_snapshot_id": "snapshot"}
    stale = {**scope, "delta_version": 8}
    assert shared.assess_lineage_protection(asset, stale, {"email": {}}, {}, {}) == {}
    assert shared.assess_lineage_protection(asset, stale, {"email": {}}, {"configured": True}, {}) == {
        "email": {"review": "whole_output_lineage_unverified"}}
    assert shared.assess_lineage_protection(asset, scope, {"email": {}}, {"configured": True}, {}) == {
        "email": {"floor": "Restricted"}}
    assert scope["verified_treatment_contract"] == contract
    event.pop("delta_version")
    legacy = {"kind": "full_table", "operation": "write", "run_id": "run", "profile_snapshot_id": "snapshot"}
    shared.assess_lineage_protection(asset, legacy, {"email": {}}, {"configured": True}, {})
    assert "verified_treatment_contract" not in legacy


def test_delta_receipt_matches_accepted_processing_state(spark_session, monkeypatch):
    """Reuse the exact committed batch and reject a later commit carrying old receipt fields."""
    published = datetime(2026, 1, 1, 0, 0, 1, 123456, tzinfo=UTC)
    accepted = published.replace(second=2)
    frame = spark_session.createDataFrame([
        ("publication_receipt", "committed", "dev", "target", "run", "batch",
         "activity", published, accepted, 12, "overwrite"),
    ], ["record_type", "status", "workspace_id", "target_table_id", "run_id", "publication_batch_id",
        "publication_activity_id", "publication_at", "accepted_at", "publication_input_rows",
        "publication_strategy"])
    monkeypatch.setattr(pipeline, "read_processing_state", lambda **_: frame)
    receipt = {"batch_id": "batch", "activity_id": "activity", "committed_at": published.isoformat(),
               "input_rows": 12, "run_id": "run", "strategy": "overwrite"}
    exact = shared._assessment_instant(published)
    assert pipeline.matches_committed_publication("target", "dev", receipt, exact, context={})
    assert not pipeline.matches_committed_publication("target", "dev", {**receipt, "activity_id": "other"}, exact, context={})
    assert not pipeline.matches_committed_publication("target", "dev", receipt, shared._assessment_instant(accepted) + 1, context={})


def test_physical_profile_pins_the_delta_version(monkeypatch, spark_session):
    """Profile the same storage version that will be reported to assessment."""
    import sys
    from fabricops_kit import profile_table

    identity = {"table_id": "target", "store": "Silver", "schema": "dbo",
                "table_name": "target", "asset_workspace_id": "dev", "store_type": "lakehouse"}
    requests = []
    source = spark_session.createDataFrame([("sample",)], "value string")

    def read(**kwargs):
        requests.append(kwargs)
        return source

    history = SimpleNamespace(select=lambda *_: SimpleNamespace(first=lambda: {"version": 0}))
    delta = SimpleNamespace(forPath=lambda *_: SimpleNamespace(history=lambda _limit: history))
    monkeypatch.setitem(sys.modules, "delta", SimpleNamespace(tables=SimpleNamespace(DeltaTable=delta)))
    monkeypatch.setitem(sys.modules, "delta.tables", SimpleNamespace(DeltaTable=delta))
    monkeypatch.setattr(pipeline, "resolve_catalogue_table_identity", lambda *_a, **_k: identity)
    monkeypatch.setattr(pipeline, "resolve_configured_lakehouse_table", lambda *_a, **_k: (None, None, None, "path"))
    monkeypatch.setattr(pipeline, "read_lakehouse_table", read)
    monkeypatch.setattr(pipeline, "persistence_permitted", lambda *_: False)
    result = profile_table(table_id="target", context={**_context(), "_spark_session": spark_session}, verbose=False)
    assert result["delta_version"] == requests[0]["versionAsOf"] == 0
    assert result["assessment_reference"]["profile_subject"] == "physical_table"


def test_policy_consolidates_duplicate_combinations_and_rejects_conflicting_outcomes():
    """Ignore category order and equivalent unconditional flags for exact matches."""
    rule = {"categories": ["internal_budget", "business_contact"], "classification": "Restricted"}
    duplicate = {"categories": list(reversed(rule["categories"])), "classification": "Restricted",
                 "requires_linkage": False}
    policy = GovernanceConfig(sensitivity_assessment=explicit_sensitivity_policy(combinations=[rule, duplicate]))
    assert len(policy.sensitivity_assessment["combinations"]) == 1
    with pytest.raises(ValueError, match="Conflicting classifications"):
        GovernanceConfig(sensitivity_assessment=explicit_sensitivity_policy(combinations=[
            rule, {**duplicate, "classification": "Confidential"},
        ]))


def test_ai_sample_requires_explicit_governance_approval():
    """Metadata samples retain a separate endpoint and value-use approval gate."""
    with pytest.raises(ValueError, match="Governance approval"):
        assess_sensitivity_profile(_profile("sal_z"), ai_sample_values=True,
            context=_context(ai_enrichment={"enabled": True},
                             sensitivity_assessment={"ai_endpoint_approved": True}))


def test_ai_reuses_metadata_rows_without_source_collection(monkeypatch):
    """Reuse published complete rows, including nulls; never scan an Engineering source."""
    import json
    prompts = []
    sample_rows = [{"sal_z": "4100", "notes": None}, {"sal_z": "4200", "notes": "sensitive"}]
    from unittest.mock import Mock
    loader = Mock(return_value={"capture_status": "captured", "rows": sample_rows})
    monkeypatch.setattr(shared, "load_profile_sample", loader)
    monkeypatch.setattr(shared, "assessment_contract_evidence", lambda *_: {})
    monkeypatch.setattr(shared, "assess_lineage_protection", lambda *_: {})
    def model(prompt, **_kwargs):
        prompts.append(json.loads(prompt.rsplit("\n", 1)[-1]))
        return assessment_response(prompt, '{"columns": [{"ref": "c0", "classification": "Confidential", "personal": null, "business_category": "payroll", "rationale": "Review the business meaning of this column.", "sensitive": null}, {"ref": "c1", "classification": null, "personal": null, "sensitive": null, "rationale": "Business meaning is not established."}], "dataset_classification": null, "dataset_rationale": "Review the supplied evidence and unresolved business meaning."}')
    monkeypatch.setattr(shared, "invoke_fabric_ai", model)
    result = assess_sensitivity_profile(_profile("sal_z", "notes"), ai_sample_values=True,
        context=_context(ai_enrichment={"enabled": True}, sensitivity_assessment={
            "ai_endpoint_approved": True, "ai_allow_value_samples": True}))
    assert prompts[0]["sample_rows"] == [{"c0": "4100", "c1": None}, {"c0": "4200", "c1": "sensitive"}]
    assert result["ai_status"] == "completed" and result["ai_sample_status"] == "captured"
    assert result["columns"][0]["suggested_business_category"] == "payroll"
    assert "sensitive" not in repr(result["columns"][1].get("observations"))
    loader.assert_called_once()
