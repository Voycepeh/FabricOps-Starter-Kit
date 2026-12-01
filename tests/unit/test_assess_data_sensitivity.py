"""Data Sensitivity Assessment policy, evidence, and bounded inheritance tests."""

from datetime import UTC, datetime
from importlib import import_module
from itertools import product
from types import SimpleNamespace

import pytest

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


def test_frequency_evidence_must_match_the_profile_snapshot():
    """Ignore frequency values from a different physical profile snapshot."""
    profile = {
        "profile_scope": "full_table",
        "profile": [{"COLUMN_NAME": "contact", "DATA_TYPE": "string", "PROFILE_SNAPSHOT_ID": "selected"}],
        "frequency_profile": [
            {"COLUMN_NAME": "contact", "VALUE": "person@example.com", "PROFILE_SNAPSHOT_ID": "selected"},
            {"COLUMN_NAME": "contact", "TABLE_ID": "table", "VALUE": "4111111111111111",
             "PROFILE_SNAPSHOT_ID": "other"},
        ],
    }
    result = assess_sensitivity_profile(profile)
    assert result["scope"]["kind"] == "full_table"
    assert result["classification"] is None
    assert result["minimum_handling_classification"] == "Confidential"
    assert result["columns"][0]["evidence"] == ["pattern_match:email"]


def test_mixed_profile_snapshots_are_rejected_before_assessment():
    """Reject rows from different snapshots before policy evaluation."""
    profile = [{"COLUMN_NAME": name, "PROFILE_SNAPSHOT_ID": name} for name in ("first", "second")]
    with pytest.raises(ValueError, match="more than one snapshot"):
        assess_sensitivity_profile({"profile": profile})


def test_no_contract_and_no_ai_defaults(monkeypatch):
    """Aggregate evidence leaves undefined business meaning unresolved."""
    monkeypatch.setattr(shared, "invoke_fabric_ai", lambda *a, **k: pytest.fail("AI ran without opt-in"))
    value = assess_sensitivity_profile({"COLUMN_NAME": "amount", "DATA_TYPE": "long"})
    assert value["classification"] is None
    assert value["suggested_classification"] == "Restricted"
    assert value["minimum_handling_classification"] == "Restricted"
    assert "classification_unresolved" in value["suggestion_reasons"]
    assert value["human_review_required"] and value["contains_personal_data"] is None


def test_notebook_prints_active_policy_guide(capsys):
    """Use the current policy and preserve the callable's result."""
    arguments = {"context": _context(sensitivity_assessment={"unresolved_handling": "Confidential"})}
    profile = _profile("reference")
    quiet = assess_sensitivity_profile(profile, **arguments)
    assert capsys.readouterr().out == ""
    assert assess_sensitivity_profile(profile, show_policy=True, **arguments) == quiet
    output = capsys.readouterr().out
    assert "Decision" in output and "Compiled datasets" in output
    assert "Use at least Confidential handling and request review." in output


@pytest.mark.parametrize("target, expected", [(None, False), ("Unclassified", True),
                                              ("Restricted", True), ("Confidential", False)])
def test_conditional_treatments_for_nonpersonal_sensitive_information(target, expected):
    """Non-personal Confidential material can need treatment when lowering the target."""
    value = assess_sensitivity_profile(
        _profile("exam"), column_definitions={"exam": {"category": "examination_material"}},
        target_classification=target, context=_context())
    assert value["classification"] == "Confidential"
    assert value["contains_personal_data"] is False and value["contains_sensitive_data"] is True
    assert bool(value["recommended_treatments"]) is expected
    if expected:
        assert value["recommended_treatments"][0]["parameters"]["treatment"] == "remove"


def test_pattern_positive_is_precautionary_and_excluded_from_result():
    """Positive value evidence raises handling without guessing business context."""
    evidence = "employee@example.test"
    value = assess_sensitivity_profile(_profile("contact", MIN_VALUE=evidence), target_classification="Unclassified")
    assert value["classification"] is None
    assert value["minimum_handling_classification"] == "Confidential"
    assert "pattern_match:email" in value["columns"][0]["evidence"]
    assert evidence not in repr(value)
    assert value["recommended_treatments"] == []
    business = assess_sensitivity_profile(
        _profile("contact", MIN_VALUE=evidence),
        column_definitions={"contact": {"category": "business_contact"}}, context=_context())
    assert business["classification"] == business["minimum_handling_classification"] == "Restricted"


def test_draft_category_cannot_lower_approved_labels(monkeypatch):
    """New evidence is reported without replacing the active classification."""
    module = __import__(assess_sensitivity_profile.__module__, fromlist=["assessment_contract_evidence"])
    monkeypatch.setattr(module, "assessment_contract_evidence", lambda *_: {
        "classification": "Confidential", "columns": {
            "amount": {"classification": "Confidential", "description": "Previous description"},
        },
    })
    result = assess_sensitivity_profile(_profile("amount"), column_definitions={
        "amount": {"description": "New draft", "category": "internal_budget"},
    }, context=_context())
    assert result["classification"] == "Confidential"
    assert result["columns"][0]["approved_classification"] == "Confidential"
    assert "conflicting_classification" in result["columns"][0]["evidence"]


def test_ai_is_one_sanitised_validated_request(monkeypatch):
    """Model input contains no raw value, schema identifier or unapproved description."""
    calls = []

    def invoke(prompt, **_):
        calls.append(prompt)
        return ('{"columns": [{"ref": "c0", "classification": "Unclassified", "personal": null, "rationale": "Review the business meaning of this column.", "sensitive": null}, {"ref": "c1", "classification": null, "personal": null, "sensitive": null, "rationale": "Business meaning is not established."}], "dataset_classification": null, "dataset_rationale": "Review the supplied evidence and unresolved business meaning."}')

    monkeypatch.setattr(shared, "invoke_fabric_ai", invoke)
    context = _context(ai_enrichment={"enabled": True, "sensitive_data_prompt": "Generic policy"},
                       sensitivity_assessment={"ai_endpoint_approved": True})
    result = assess_sensitivity_profile(
        _profile("PRIVATE_NAME", "other", MIN_VALUE="private@example.test"),
        description="Unapproved free text", use_ai=True, context=context,
    )
    assert len(calls) == 1 and "Generic policy" in calls[0]
    assert not any(secret in calls[0] for secret in ("PRIVATE_NAME", "private@example.test", "Unapproved free text"))
    assert result["columns"][0]["assessment_method"] == "ai_assisted"
    assert result["minimum_handling_classification"] == "Confidential"
    assert result["human_review_required"]


def test_explicit_ai_reviews_resolved_columns_for_combined_disclosure(monkeypatch):
    """Resolved individual categories must not hide combined risk from requested AI."""
    import json
    calls = []
    def invoke(prompt, **_):
        calls.append(prompt)
        return json.dumps({"columns": [{"ref": f"c{i}", "classification": "Restricted", "personal": None,
            "sensitive": None, "rationale": "Apply the explicit requirement."} for i in range(2)],
            "dataset_classification": "Confidential", "dataset_rationale": "Combining c0 and c1 needs additional review."})
    monkeypatch.setattr(shared, "invoke_fabric_ai", invoke)
    context = _context(ai_enrichment={"enabled": True}, sensitivity_assessment={"ai_endpoint_approved": True})
    result = assess_sensitivity_profile(_profile("contact", "budget"),
        column_definitions={"contact": {"category": "business_contact"}, "budget": {"category": "internal_budget"}},
        use_ai=True, context=context)
    assert len(calls) == 1 and result["ai_status"] == "completed"
    assert result["minimum_handling_classification"] == "Confidential"
    assert len(result["columns"]) == 2 and result["human_review_required"]


@pytest.mark.parametrize("response", ["not json", '{"columns": [{"ref": "unknown", "rationale": "Review the business meaning of this column.", "sensitive": null}], "dataset_classification": null, "dataset_rationale": "Review the supplied evidence and unresolved business meaning."}'])
def test_malformed_ai_does_not_erase_deterministic_evidence(monkeypatch, response):
    """Validate the entire response before updating provisional findings."""
    monkeypatch.setattr(shared, "invoke_fabric_ai", lambda *_a, **_k: response)
    result = assess_sensitivity_profile(_profile("column"), use_ai=True, context=_context(
        ai_enrichment={"enabled": True}, sensitivity_assessment={"ai_endpoint_approved": True}))
    assert result["ai_status"] == "invalid_response"
    assert result["classification"] is None
    assert result["minimum_handling_classification"] == "Restricted"


def test_explicit_local_scan_finds_rare_matches_and_reports_counts_only(spark_session):
    """Use Spark to find matches omitted from aggregate stats or frequency tops."""
    frame = spark_session.createDataFrame([("ordinary",), ("rare@example.test",),
        ("4111111111111112 and 4111-1111-1111-1111",), ("s0000000j",), (None,)], "contact string")
    context = _context(sensitivity_assessment={"detectors": ["email", "payment_card", "nric_fin"]})
    result = assess_sensitivity_profile(_profile("contact", ROW_COUNT=5), dataframe=frame, context=context)
    assert result["columns"][0]["local_detector_counts"]["email"] == 1
    assert result["columns"][0]["local_detector_counts"]["payment_card"] == 1
    assert result["columns"][0]["local_detector_counts"]["nric_fin"] == 1
    assert "rare@example.test" not in repr(result)
    with pytest.raises(ValueError, match="different row counts"):
        assess_sensitivity_profile(_profile("contact", ROW_COUNT=10), dataframe=frame)


def test_joint_small_groups_escalate_context(spark_session):
    """Two columns classified individually can warrant a higher dataset classification."""
    frame = spark_session.createDataFrame([(2001, "A"), (2001, "B")], "birth_year int, group string")
    categories = {name: {"category": "quasi_identifier"} for name in frame.columns}
    result = assess_sensitivity_profile(_profile(*frame.columns, ROW_COUNT=2), dataframe=frame,
                                     column_definitions=categories, context=_context())
    assert result["classification"] == "Confidential"
    assert {finding["code"] for finding in result["dataset_findings"]} >= {"small_joint_groups"}
    assert {column["classification"] for column in result["columns"]} == {"Restricted"}
    finding = result["dataset_findings"][0]
    assert finding["columns"] == ["birth_year", "group"]
    assert finding["minimum_group_size"] == 1 and finding["threshold"] == 5
    assert result["suggested_classification"] == "Confidential"
    assert result["human_review_required"]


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


def test_validated_identifier_is_provisional_confidential():
    """Checksum-validated government identifiers support a Confidential suggestion."""
    result = assess_sensitivity_profile(_profile("identifier", MIN_VALUE="S0000000J"))
    assert "pattern_match:nric_fin" in result["columns"][0]["evidence"]
    assert result["minimum_handling_classification"] == "Confidential"
    assert result["suggested_classification"] == "Confidential"
    assert result["classification"] is None
    assert result["columns"][0]["assessment_method"] == "inconclusive"
    assert result["human_review_required"]
    assert "S0000000J" not in repr(result)


def test_changed_upstream_approval_keeps_stricter_handling(monkeypatch):
    """An activated reduction on the upstream asset cannot reduce historical protection."""
    before = datetime(2026, 1, 1, tzinfo=UTC)
    after = datetime(2026, 1, 3, tzinfo=UTC)
    read = {"contract_id": "contract", "contract_version": 1, "payload_sha256": "first"}
    source = {"asset_workspace_id": "dev", "table_id": "staff", "asset_type": "TABLE",
              "name": "id", "column_id": "id", "data_type": "string"}
    monkeypatch.setattr(shared, "_assessment_contracts", lambda *_: [
        {**read, "activation_id": "old", "revision": 1, "status": "superseded", "activated_at": before},
        {**read, "contract_version": 2, "payload_sha256": "second",
         "activation_id": "new", "revision": 2, "status": "active", "activated_at": after},
    ])
    monkeypatch.setattr(shared, "_assessment_contract_payload", lambda _asset, activation, _runtime: {
        "provenance": {"activation_id": activation["activation_id"]},
        "columns": {"id": {"column_id": "id", "data_type": "string",
                           "classification": "Confidential" if activation["revision"] == 1 else "Restricted"}},
    })
    lineage = shared._SensitivityLineage({}, {"Restricted": 0, "Confidential": 1})
    result = lineage.approved_source(source, read, shared._assessment_instant(before.replace(day=2)))
    assert result == ("Confidential", "Confidential", {"activation_id": "old"}, True)


def test_output_assessment_does_not_reintroduce_removed_contract_columns(monkeypatch):
    """A removed field stays out of output findings and the approved label still sets handling."""
    module = __import__(assess_sensitivity_profile.__module__, fromlist=["assessment_contract_evidence"])
    monkeypatch.setattr(module, "assessment_contract_evidence", lambda *_: {
        "classification": "Confidential", "columns": {
            "email": {"classification": "Confidential", "treatment": "remove"},
            "budget": {"classification": "Restricted"},
        },
    })
    result = assess_sensitivity_profile(_profile("budget"), target_classification="Restricted",
        column_definitions={"email": {"category": "personal_contact"}}, context=_context())
    assert [column["column_name"] for column in result["columns"]] == ["budget"]
    assert result["classification"] == "Restricted"
    assert result["approved_classification"] == result["minimum_handling_classification"] == "Confidential"
    assert not result["recommended_treatments"] and result["human_review_required"]


def test_treatment_label_requires_evidence_from_exact_applied_contract(monkeypatch):
    """An approved output label becomes applicable after its exact treatment executes."""
    module = __import__(assess_sensitivity_profile.__module__, fromlist=["assessment_contract_evidence"])
    proof = {"contract_id": "contract", "contract_version": 2, "payload_sha256": "digest"}
    monkeypatch.setattr(module, "assessment_contract_evidence", lambda *_: {
        "classification": "Restricted", "provenance": proof,
        "columns": {"email": {"classification": "Restricted", "treatment": "mask", "pii_type": "direct"}},
    })
    profile = _profile("email", MIN_VALUE="****************")
    unverified = assess_sensitivity_profile(profile)
    assert unverified["classification"] is None
    assert unverified["minimum_handling_classification"] == "Confidential"
    assert "treatment_execution_unverified" in unverified["columns"][0]["evidence"]

    def verify(_asset, scope, *_):
        scope["verified_treatment_contract"] = proof
        return {}

    monkeypatch.setattr(module, "assess_lineage_protection", verify)
    verified = assess_sensitivity_profile(profile)
    assert verified["classification"] == verified["minimum_handling_classification"] == "Restricted"
    assert not verified["human_review_required"]


@pytest.mark.parametrize("target, expected", [
    ("Restricted", ["email"]), ("Confidential", []),
])
def test_known_treatment_is_available_while_other_columns_need_review(target, expected):
    """Known findings can be treated while target feasibility remains provisional."""
    result = assess_sensitivity_profile(_profile("email", "notes"),
        column_definitions={"email": {"category": "personal_contact"}}, target_classification=target, context=_context())
    assert [item["column_name"] for item in result["recommended_treatments"]] == expected
    assert any("undetermined" in item for item in result["residual_risks"]) == bool(expected)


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


def test_default_levels_and_highest_class_for_mixed_dataset():
    """The default uses three tiers and gives a compilation its highest label."""
    assert tuple(GovernanceConfig().classification_levels) == ("Unclassified", "Restricted", "Confidential")
    definitions = {"catalogue": {"category": "authorised_public_release"},
                   "budget": {"category": "internal_budget"},
                   "exams": {"category": "examination_material"}}
    result = assess_sensitivity_profile(_profile(*definitions), column_definitions=definitions, context=_context())
    assert [column["classification"] for column in result["columns"]] == [
        "Unclassified", "Restricted", "Confidential",
    ]
    assert result["classification"] == result["minimum_handling_classification"] == "Confidential"


def test_default_combination_escalates_two_restricted_columns():
    """Linkable employment information escalates the dataset for Governance review."""
    definitions = {"staff_number": {"category": "institutional_identifier"},
                   "salary_band": {"category": "deidentified_employment_statistics"}}
    result = assess_sensitivity_profile(_profile(*definitions), column_definitions=definitions, sensitive_linkage=True, context=_context())
    assert {column["classification"] for column in result["columns"]} == {"Restricted"}
    assert result["classification"] == result["minimum_handling_classification"] == "Confidential"
    assert result["human_review_required"]
    assert result["dataset_findings"][0]["code"] == "sensitive_combination"


def test_unresolved_column_prevents_unclassified_dataset():
    """Authorised content cannot establish a release label for an unknown companion column."""
    result = assess_sensitivity_profile(_profile("catalogue", "unknown"), column_definitions={
        "catalogue": {"category": "authorised_public_release"},
    }, context=_context())
    assert result["columns"][0]["classification"] == "Unclassified"
    assert result["classification"] is None
    assert result["minimum_handling_classification"] == "Restricted"
    assert result["human_review_required"]


def test_existing_custom_label_can_still_be_configured():
    """Deployments can retain their established classification order."""
    context = _context(classification_levels={
        "Public": "External", "Restricted": "Internal",
        "Confidential": "Sensitive", "Highly Sensitive": "Extra controls",
    }, sensitivity_assessment={"categories": {
        "critical_material": {"classification": "Highly Sensitive"},
    }})
    result = assess_sensitivity_profile(_profile("record"), context=context, column_definitions={
        "record": {"category": "critical_material"},
    })
    assert result["classification"] == "Highly Sensitive"


@pytest.mark.parametrize(("linkage", "label", "finding"), [
    (None, "Restricted", "sensitive_linkage_unverified"),
    (False, "Restricted", None),
    (True, "Confidential", "sensitive_combination"),
])
def test_report_contact_and_salary_band_require_confirmed_linkage(linkage, label, finding):
    """Distinguish a report contact from an identifier of people in the salary data."""
    definitions = {"work_email": {"category": "business_contact"},
                   "salary_band": {"category": "deidentified_employment_statistics"}}
    result = assess_sensitivity_profile(_profile(*definitions), column_definitions=definitions,
                                     sensitive_linkage=linkage, context=_context())
    assert result["classification"] == label
    assert result["minimum_handling_classification"] == (
        "Confidential" if linkage is None else label
    )
    assert {column["classification"] for column in result["columns"]} == {"Restricted"}
    assert result["human_review_required"] is (linkage is not False)
    assert (result["dataset_findings"][0]["code"] if result["dataset_findings"] else None) == finding


def test_linkage_can_escalate_a_sensitive_record_without_a_configured_pair():
    """Apply confirmed linkage without depending on a fixed list of category pairs."""
    definitions = {"staff_number": {"category": "institutional_identifier"},
                   "training_outcome": {"category": "routine_employment_record"}}
    result = assess_sensitivity_profile(_profile(*definitions), column_definitions=definitions,
                                     sensitive_linkage=True, context=_context())
    assert result["classification"] == result["minimum_handling_classification"] == "Confidential"
    assert {column["classification"] for column in result["columns"]} == {"Restricted"}
    assert result["dataset_findings"][0]["code"] == "identifiable_sensitive_information"


@pytest.mark.parametrize(("scope", "approval"), list(product(
    ("bounded_selection", "unknown", "full_table"), (None, "Unclassified"),
)))
def test_partial_scope_cannot_establish_a_new_public_dataset_label(scope, approval, monkeypatch):
    """Keep applicable Governance approval and protect a new assessment with limited coverage."""
    if approval:
        monkeypatch.setattr(
            import_module("fabricops_kit.data_contract.shared"),
            "assessment_contract_evidence", lambda *_: {"classification": approval},
        )
    profile = {**_profile("public_title"), "profile_scope": scope}
    result = assess_sensitivity_profile(profile, column_definitions={
        "public_title": {"category": "authorised_public_release"},
    }, context=_context())
    limited = scope != "full_table" and approval is None
    assert result["classification"] == (None if limited else "Unclassified")
    assert result["minimum_handling_classification"] == ("Restricted" if limited else "Unclassified")
    assert result["columns"][0]["classification"] == "Unclassified"


def test_category_only_custom_combination_still_applies():
    """Respect organisation rules that use the presence of categories as evidence."""
    definitions = {"email": {"category": "business_contact"}, "budget": {"category": "internal_budget"}}
    context = _context(sensitivity_assessment={"combinations": [
        {"categories": ["business_contact", "internal_budget"], "classification": "Confidential"},
    ]})
    result = assess_sensitivity_profile(_profile(*definitions), column_definitions=definitions,
                                     sensitive_linkage=False, context=context)
    assert result["classification"] == "Confidential"
    assert result["dataset_findings"][0]["code"] == "sensitive_combination"


def test_policy_override_applies_only_to_one_assessment():
    """An explicit policy changes the assessed class without replacing the defaults."""
    candidate = GovernanceConfig(sensitivity_assessment={
        "categories": {"internal_budget": {"classification": "Confidential"}},
    })
    definitions = {"amount": {"category": "internal_budget"}}
    result = assess_sensitivity_profile(_profile("amount"), column_definitions=definitions, policy_override=candidate)
    assert result["classification"] == "Confidential"
    assert assess_sensitivity_profile(_profile("amount"), column_definitions=definitions, context=_context())["classification"] == "Restricted"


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


def test_overlapping_combination_outcomes_keep_stronger_protection_and_flag_review():
    """Show both rules only when both conditions matched the dataset."""
    definitions = {"email": {"category": "business_contact"}, "budget": {"category": "internal_budget"}}
    context = _context(sensitivity_assessment={"combinations": [
        {"categories": ["business_contact", "internal_budget"], "classification": "Restricted"},
        {"categories": ["business_contact", "internal_budget"], "classification": "Confidential",
         "requires_linkage": True},
    ]})
    request = {"context": context, "column_definitions": definitions}
    unlinked = assess_sensitivity_profile(_profile(*definitions), sensitive_linkage=False, **request)
    assert unlinked["classification"] == "Restricted"
    assert not any(finding["code"] == "conflicting_combination_rules" for finding in unlinked["dataset_findings"])
    linked = assess_sensitivity_profile(_profile(*definitions), sensitive_linkage=True, **request)
    conflict = next(finding for finding in linked["dataset_findings"] if finding["code"] == "conflicting_combination_rules")
    assert linked["minimum_handling_classification"] == "Confidential"
    assert conflict["classification"] == "Confidential" and conflict["human_review_required"]
    assert len(conflict["rules"]) == 2


@pytest.mark.parametrize(("category", "label"), [
    ("vendor_bank_account", "Restricted"),
    ("employee_bank_account", "Confidential"),
    ("individual_bank_account", "Confidential"),
    ("internal_programme_information", "Restricted"),
    ("academic_record", "Confidential"),
    ("admissions_record", "Confidential"),
    ("internal_staff_communication", "Restricted"),
    ("routine_employment_record", "Restricted"),
    ("employee_appraisal", "Confidential"),
    ("alumni_personal_record", "Confidential"),
    ("donation_record", "Confidential"),
    ("payment_card", "Confidential"),
    ("internal_financial_record", "Restricted"),
    ("internal_investment_record", "Restricted"),
    ("investment_under_confidentiality", "Confidential"),
])
def test_explicit_policy_distinguishes_declared_business_uses(category, label):
    """Resolve the documented business category even when no values are scanned."""
    result = assess_sensitivity_profile(
        {"COLUMN_NAME": "value", "DATA_TYPE": "string", "PROFILE_SCOPE": "full_table"},
        column_definitions={"value": {"category": category}}, context=_context())
    assert result["classification"] == result["minimum_handling_classification"] == label
    assert not result["human_review_required"]


@pytest.mark.parametrize(("name", "value", "expected", "review"), [
    ("personal_email", "person@example.test", "Confidential", True),
    ("work_email", "office@example.test", "Confidential", True),
    ("credit_card_number", "4111111111111111", "Confidential", True),
    ("monthly_salary", "4200", "Restricted", True),
    ("amount", "4200", "Restricted", True),
])
def test_header_and_pattern_suggestions_are_explainable(name, value, expected, review):
    """Names and pattern matches remain provisional and request Steward review."""
    result = assess_sensitivity_profile(_profile(name, MIN_VALUE=value))
    column = result["columns"][0]
    assert column["suggested_classification"] == expected
    assert result["suggested_classification"] == expected
    assert result["human_review_required"] is review
    assert bool(result["suggestion_reasons"])


def test_stronger_suggestion_does_not_overwrite_approved_contract(monkeypatch):
    """Review a contradictory value pattern without changing the approved class."""
    monkeypatch.setattr(shared, "assessment_contract_evidence", lambda *_: {
        "classification": "Restricted",
        "columns": {"payment_reference": {"classification": "Restricted"}},
    })
    result = assess_sensitivity_profile(_profile("payment_reference", MIN_VALUE="4111111111111111"))
    assert result["approved_classification"] == "Restricted"
    assert result["classification"] == "Restricted"
    assert result["suggested_classification"] == "Confidential"
    assert result["human_review_required"]


def test_default_detectors_include_validated_government_identifiers():
    """Enable checksum-validated NRIC/FIN evidence in default policy."""
    assert "nric_fin" in GovernanceConfig().sensitivity_assessment["detectors"]


def test_ai_sample_requires_explicit_governance_approval():
    """Metadata samples retain a separate endpoint and value-use approval gate."""
    with pytest.raises(ValueError, match="Governance approval"):
        assess_sensitivity_profile(_profile("sal_z"), use_ai=True, ai_sample_values=True,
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
    monkeypatch.setattr(shared, "_scan_sensitivity_values", lambda *_: pytest.fail("source scan"))
    def model(prompt, **_kwargs):
        prompts.append(json.loads(prompt.rsplit("\n", 1)[-1]))
        return '{"columns": [{"ref": "c0", "classification": "Confidential", "personal": null, "business_category": "payroll", "rationale": "Review the business meaning of this column.", "sensitive": null}, {"ref": "c1", "classification": null, "personal": null, "sensitive": null, "rationale": "Business meaning is not established."}], "dataset_classification": null, "dataset_rationale": "Review the supplied evidence and unresolved business meaning."}'
    monkeypatch.setattr(shared, "invoke_fabric_ai", model)
    result = assess_sensitivity_profile(_profile("sal_z", "notes"), use_ai=True, ai_sample_values=True,
        context=_context(ai_enrichment={"enabled": True}, sensitivity_assessment={
            "ai_endpoint_approved": True, "ai_allow_value_samples": True}))
    assert prompts[0]["sample_rows"] == [{"c0": "4100", "c1": None}, {"c0": "4200", "c1": "sensitive"}]
    assert result["ai_status"] == "completed" and result["ai_sample_status"] == "captured"
    assert result["columns"][0]["suggested_business_category"] == "payroll"
    assert "sensitive" not in repr(result["columns"][1].get("observations"))
    loader.assert_called_once()
