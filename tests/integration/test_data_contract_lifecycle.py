"""One stored payload through real authoring, hydration, both orchestrators and activation.

Spark, widget/service logic, resolution, checks, Coverage, and publication logic
are real. Only Fabric storage/Delta transport, schedule discovery, and profiling
are replaced with local boundaries. These tests do not access a live Lakehouse.
"""

from tests.helpers import call_with_spark

from copy import deepcopy
from datetime import datetime, timedelta
import importlib
import json
import re
import sys
from types import SimpleNamespace

import pytest

from fabricops_kit import orchestrate_read, orchestrate_write
from fabricops_kit.config.metadata_schemas import metadata_table_schema_registry, coerce_metadata_row_types, encode_metadata_row
from fabricops_kit.data_contract import shared as contracts
from fabricops_kit.pipeline import shared as runtime
from tests.helpers import framework_config
from tests.helpers import run_pipeline_operation

pytestmark = pytest.mark.integration


class _DeltaTransport:
    """Execute domain-authored metadata merges against the local transport's rows."""

    def __init__(self, boundary, name):
        self.boundary, self.name = boundary, name
        self.update_all, self.insert, self.updates, self.update_condition = False, False, None, None

    def toDF(self):
        """Expose the physical schema used by publication receipt checks."""
        if self.name.startswith("METADATA_"):
            return self.boundary.spark.createDataFrame([], metadata_table_schema_registry()[self.name])
        return self.boundary.business[self.name]

    def history(self):
        """Expose transaction receipts retained by the local Delta transport."""
        if str(self.name).rsplit("/", 1)[-1] in self.boundary.business:
            return self.boundary.spark.createDataFrame(
                [("WRITE", 1, datetime.now())],
                "operation string, version long, timestamp timestamp",
            )
        return self.boundary.spark.createDataFrame(self.boundary.commits.get(self.name, []), "userMetadata string")

    def alias(self, name):
        return self

    def merge(self, source, condition):
        self.source = [row.asDict(recursive=True) for row in source.collect()]
        self.condition = condition
        return self

    def whenMatchedUpdateAll(self, condition=None):
        self.update_all, self.update_condition = True, condition
        return self

    def whenNotMatchedInsertAll(self):
        self.insert = True
        return self

    def whenNotMatchedInsert(self, values):
        self.insert = True
        return self

    def whenMatchedUpdate(self, set=None, condition=None):
        self.updates, self.update_condition = set, condition
        return self

    def execute(self):
        rows = self.boundary.metadata[self.name]
        pairs = re.findall(r"target\.(\w+)\s*=\s*source\.(\w+)", self.condition)
        literals = re.findall(r"target\.(\w+)\s*=\s*'([^']*)'", self.condition)
        for source in self.source:
            matches = [row for row in rows if
                all(row.get(left) == source.get(right) for left, right in pairs)
                and all(row.get(key) == value for key, value in literals)
                and ("target.column_id IS NULL" not in self.condition or row.get("column_id") is None)]
            for target in matches:
                if self.update_condition == "target.status = 'draft'" and target.get("status") != "draft":
                    continue
                if self.update_all:
                    target.update(deepcopy(source))
                elif self.updates:
                    for key, expression in self.updates.items():
                        match = re.search(r"source\.`?(\w+)", expression)
                        assert match or expression in {"true", "false"}, expression
                        value = source.get(match.group(1)) if match else expression == "true"
                        if expression.startswith("coalesce(target.") and target.get(key) is not None:
                            continue
                        if expression.startswith(("CASE ", "greatest(")) and value is None:
                            continue
                        if value is not None or not expression.startswith("coalesce("):
                            target[key] = value
            if not matches and self.insert:
                rows.append(deepcopy(source))


@pytest.fixture
def lifecycle(monkeypatch, spark_session, tmp_path):
    """Share one configured local metadata store across every real workflow phase."""
    from importlib import metadata
    from fabricops_kit.config import shared as config_shared
    monkeypatch.setattr(config_shared, "read_governance_settings", lambda *a, **kw: None)
    installed_version = metadata.version
    monkeypatch.setattr(metadata, "version", lambda name: "test-delta-runtime" if name == "delta-spark" else installed_version(name))
    modules = [importlib.import_module(name) for name in (
        "fabricops_kit.widgets.widget_data_contract", "fabricops_kit.pipeline.setup_pipeline",
        "fabricops_kit.widgets.widget_activate_pipeline", "fabricops_kit.data_contract.scheduled_refresh",
        "fabricops_kit.pipeline.orchestrate_read", "fabricops_kit.pipeline.orchestrate_write",
        "fabricops_kit.pipeline.pipeline_read", "fabricops_kit.pipeline.pipeline_write",
    )]
    monkeypatch.setattr(modules[0], "read_governance_settings", lambda *a, **kw: None)
    config = framework_config()
    config.path_config.paths["prod"] = dict(config.path_config.paths["dev"])
    now = datetime.now()
    context = {"config": config, "scope_workspace_id": "dev", "activity_id": "authoring", "notebook_id": "pipeline-id",
               "notebook_name": "pipeline", "workspace_id": "workspace-id", "workspace_name": "workspace"}
    audit = {"_committed_at": now, "_committed_by": "test@example.test", "_workspace_id": "workspace-id",
             "_workspace_name": "workspace", "_notebook_id": "pipeline-id", "_notebook_name": "pipeline",
             "_metadata_lakehouse_name": "Metadata", "_activity_id": "authoring"}
    registry = metadata_table_schema_registry()
    state = SimpleNamespace(config=config, context=context, metadata={name: [] for name in registry}, business={}, reads=[], commits={})

    from fabricops_kit.activated_pipeline import shared as activation
    state.metadata["METADATA_PIPELINE_REGISTRY"] = []
    activity_times = {}
    def audit_fields(**kwargs):
        activity = context["activity_id"]
        activity_times.setdefault(activity, now + timedelta(microseconds=len(activity_times)))
        return {**audit, "_activity_id": activity, "_committed_at": activity_times[activity]}

    def read(name, **kwargs):
        state.reads.append(name)
        if not name.startswith("METADATA_"):
            if name not in state.business:
                raise RuntimeError("[TABLE_OR_VIEW_NOT_FOUND] Table does not exist")
            return state.business[name]
        assert name in registry, f"Unexpected metadata dependency: {name}"
        assert kwargs.get("store") == "Metadata"
        values = []
        for row in state.metadata[name]:
            value = coerce_metadata_row_types(name, {**audit_fields(), **row})
            for field in registry[name]:
                if value.get(field.name) is None and not field.nullable:
                    value[field.name] = {"StringType": "unused", "IntegerType": 1, "LongType": 0,
                                         "BooleanType": False, "TimestampType": now, "DateType": now.date(), "DoubleType": 0.0}.get(type(field.dataType).__name__)
            values.append(encode_metadata_row(name, value))
        return spark_session.createDataFrame(values, registry[name])

    def write(frame, name, **kwargs):
        if name.startswith("METADATA_"):
            assert name in registry
            state.metadata[name].extend(row.asDict(recursive=True) for row in frame.collect())
        else:
            state.business[name] = frame
            state.commits.setdefault(name, []).append(((kwargs.get("options") or {}).get("userMetadata"),))

    def resolve(context=None, **kwargs):
        selected = context if context is not None else state.context
        return config, selected.get("scope_workspace_id", "dev"), selected

    def path(store, name, schema=None, **kwargs):
        return store, name, schema, name

    # Patch imported infrastructure references, retaining all domain implementations.
    for module in list(sys.modules.values()):
        if module is None or not getattr(module, "__name__", "").startswith("fabricops_kit"):
            continue
        for name, replacement in (("read_lakehouse_table", read), ("write_lakehouse_table", write),
                                  ("validate_metadata_merge", lambda *a, **kw: None),
                                  ("resolve_asset_workspace_name", lambda workspace, **_kw: workspace.title()),
                                  ("resolve_fabric_context", resolve), ("build_runtime_audit_fields", audit_fields),
                                  ("get_spark_session", lambda *a, **k: spark_session),
                                  ("resolve_configured_lakehouse_table", path),
                                  ("get_default_fabric_context", lambda: context)):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, replacement)
    monkeypatch.setitem(sys.modules, "delta.tables", SimpleNamespace(DeltaTable=SimpleNamespace(
        forPath=lambda spark, name: _DeltaTransport(state, name),
        isDeltaTable=lambda spark, name: name in state.business)))
    def persist_run(plan, row, **kwargs):
        record = runtime.validate_pipeline_run(row)
        state.metadata['METADATA_PIPELINE_RUN'] = [item for item in state.metadata['METADATA_PIPELINE_RUN']
            if item['run_id'] != plan.plan_id] + [record]
    monkeypatch.setattr(runtime, '_merge_pipeline_run_row', persist_run)
    schedule = importlib.import_module("fabricops_kit.data_contract.scheduled_refresh")
    monkeypatch.setattr(schedule, "discover_scheduled_refresh", lambda **kwargs: {"status": "not_configured", "schedules": []})
    for name in ("_CURRENT_FRESHNESS_EVIDENCE", "_PENDING_SOURCE_OBSERVATIONS",
                 "_INCREMENTAL_SOURCE_SCOPES", "_CURRENT_TABLE_IDENTITIES"):
        monkeypatch.setattr(runtime, name, {})
    for module in modules:
        if module.__name__.endswith(("orchestrate_read", "orchestrate_write")):
            monkeypatch.setattr(module, "schedule_table_profiling", lambda *args, **kwargs: {"row_count": 2})
    monkeypatch.setattr(importlib.import_module("fabricops_kit.widgets.shared"), "pipeline_active_context", lambda: None)
    monkeypatch.setattr(importlib.import_module("IPython.display"), "display", lambda *a, **k: None)
    for layer, name in (("Bronze", "orders"), ("Bronze", "products"), ("Silver", "curated_orders")):
        identity = runtime.resolve_physical_table_identity(config, "dev", store=layer, schema="dbo", table_name=name)
        table_id = identity["table_id"]
        setattr(state, "source_id" if name == "orders" else "schema_source_id" if name == "products" else "target_id", table_id)
        table = {"table_id": table_id, "table_name": name, "asset_workspace_id": "dev", "asset_type": "TABLE",
                 "asset_workspace_name": "Development", "store_type": "lakehouse", "layer": layer, "schema_name": "dbo",
                 "is_active": True, "load_strategy": "overwrite", "load_strategy_parameters_json": {},
                 "scheduled_refresh_json": {'status': 'not_configured', 'schedules': []}, **audit}
        table["columns_json"] = [
            {"column_id": f"{table_id}/{column}", "column_name": column, "data_type": dtype}
            for column, dtype in (("id", "bigint"), ("email", "string"), ("modified_at", "timestamp"), ("day", "string"))
        ]
        state.metadata["METADATA_DATA_CATALOGUE"].append(table)
    state.business["orders"] = spark_session.createDataFrame([
        (1, "one@example.test", now - timedelta(hours=1), str(now.date())),
        (2, "two@example.test", now - timedelta(hours=1), str(now.date())),
    ], "id long, email string, modified_at timestamp, day string")
    state.business["products"] = state.business["orders"]
    state.metadata["METADATA_DATA_AGREEMENT"] = [{"agreement_id": "agreement", "agreement_version": "1", "agreement_name": "Demo", "start_date": "2020-01-01", "expiry_date": "2099-01-01", **audit}]
    ownership = {"administrators": [], "_active_stewards": ["domain-steward"], "teams": {"domain-steward": {"name": "Demo", "lead": {"name": "Reviewer", "principal_id": "reviewer"}, "members": []}}, "assignments": {}, "agreements": {}, "guidance": {}}
    for asset in state.metadata["METADATA_DATA_CATALOGUE"]:
        fingerprint = contracts.resolve_dataset_steward(asset, registry=ownership, lineage=[])["lineage_fingerprint"]
        ownership["assignments"][contracts.stewardship_asset_key(asset)] = {
            "domain": "Demo", "steward_id": "domain-steward", "lineage_fingerprint": fingerprint}
    state.metadata["METADATA_DATA_STEWARD"] = [{"steward_id": "domain-steward", "is_active": True}]
    monkeypatch.setattr(contracts, "stewardship_registry", lambda **_: (ownership, {"revision": 1}))
    monkeypatch.setattr(contracts, "stewardship_lineage", lambda **_: [])
    monkeypatch.setattr(contracts, "stewardship_actor", lambda: "reviewer")
    state.spark, state.read, state.write = spark_session, read, write
    return state


def _author_and_freeze(state, table_id, *, source, schema_only=False):
    """Persist authored definitions, hydrate the real widget, edit, save, reopen and freeze."""
    draft = contracts.create_contract_draft(table_id=table_id, config=state.config, active_workspace_id="dev", spark_session=state.spark)
    payload = json.loads(draft["contract_payload_json"])
    specs = [("schema", "required_columns", "", {"required_columns": [f"{table_id}/id"]}),
             ("grain", "uniqueness", "", {"columns": ["id"]}),
             ("data_quality", "completeness", f"{table_id}/id", {"columns": ["id"], "maximum_missing_percent": 0, "treat_blank_as_missing": False})]
    if source:
        specs += [("freshness", "freshness", "", {"evidence_method": "metadata", "evaluation_scope": "full_dataset", "maximum_age": 2, "maximum_age_unit": "days"})]
    else:
        specs += [("sensitive_data", "mask", f"{table_id}/email", {"scope": "column", "treatment": "mask", "preserve_start": 0, "preserve_end": 0, "mask_character": "*"})]
    if schema_only:
        specs = specs[:1]
    payload["guardrails"] = [{"guardrail_rule_id": f"{table_id}:{kind}", "guardrail_version": 1,
        "contract_id": draft["contract_id"], "contract_version": 1, "guardrail_type": kind, "rule_id": rule_type,
        "rule_type": rule_type, "column_id": column, "rule_parameters": params, "is_active": True, "action": "Block"}
        for kind, rule_type, column, params in specs]
    payload["enrichment"]["columns"] = [{"enrichment_id": f"{table_id}:description", "enrichment_level": "column",
        "column_id": f"{table_id}/email", "enrichment_type": "Description", "value": "Contact email"}]
    contracts.save_contract_draft(draft=draft, payload=payload, config=state.config, active_workspace_id="dev", spark_session=state.spark)
    widget_module = importlib.import_module("fabricops_kit.widgets.widget_data_contract")
    widget = call_with_spark(state.spark, widget_module.widget_data_contract, table_id=table_id, contract_version=1,  context=state.context)
    widget["_controls"]["workspace_select"].value = "dev"
    widget["_controls"]["store_select"].value = payload["table"]["layer"]
    widget["_controls"]["open"].click()
    assert widget["current"] is not None, widget.get("message")
    assert widget["_controls"]["grain_enabled"].value is (not schema_only)
    if not schema_only:
        assert widget["_controls"]["row_key_columns"].value == ("id",)
    assert len(widget["current"]["guardrails"]) == (1 if schema_only else 4)
    widget["_controls"]["table_description"].value = "Authored and hydrated"
    widget["save_data_contract"](return_to_selector_after=False)
    widget = call_with_spark(state.spark, widget_module.widget_data_contract, table_id=table_id, contract_version=1,  context=state.context)
    widget["_controls"]["workspace_select"].value = "dev"
    widget["_controls"]["store_select"].value = payload["table"]["layer"]
    widget["_controls"]["open"].click()
    assert widget["current"] is not None, widget.get("message")
    assert widget["_controls"]["table_description"].value == "Authored and hydrated"
    assert any(row.get("value") == "Contact email" for row in widget["current"]["enrichment"])
    frozen = widget["freeze"]()["contract"]
    assert frozen["status"] == "frozen" and "is_active" not in frozen
    return frozen


def _activation(state):
    """Inspect protected decisions and deployments with the real Governance widget."""
    module = importlib.import_module("fabricops_kit.widgets.widget_activate_pipeline")
    return call_with_spark(state.spark, module.widget_activate_pipeline, pipeline_id="8f32a471-6c91-4b7e-9d13-2f0c947eab52",
         context=state.context)


def test_authored_payload_lifecycle_and_both_orchestrators(lifecycle):
    """Authored/frozen payloads validate transformations without granting deployment authority."""
    state = lifecycle
    source = _author_and_freeze(state, state.source_id, source=True)
    schema_source = _author_and_freeze(state, state.schema_source_id, source=True, schema_only=True)
    target = _author_and_freeze(state, state.target_id, source=False)
    frozen_json = {row["contract_id"]: row["contract_payload_json"] for row in (source, schema_source, target)}
    before = _activation(state)
    assert not before["state"]["rows"] and not before["state"]["deployments"]
    assert before["ready"] is False
    assert "signed-in Fabric" in before["reason"]
    assert state.metadata["METADATA_DATA_LINEAGE"] == []
    coordinates = {"pipeline_id": "8f32a471-6c91-4b7e-9d13-2f0c947eab52", "sources": [
        {"store": "Bronze", "schema": "dbo", "table_name": "orders"},
        {"store": "Bronze", "schema": "dbo", "table_name": "products"}],
        "targets": [{"store": "Silver", "schema": "dbo", "table_name": "curated_orders"}]}
    choices = {row["table_id"]: {"contract_id": row["contract_id"], "contract_version": 1}
               for row in (source, schema_source, target)}
    snapshot = deepcopy(state.metadata)
    state.context["activity_id"] = "testing"
    plan = runtime.build_pipeline_execution_plan(**coordinates, execution_mode="dry_run", selections=choices,
        spark_session=state.spark, context=state.context)
    def reads(plan):
        return [run_pipeline_operation(orchestrate_read, plan=plan, **coords, spark_session=state.spark, verbose=False)
                for coords in coordinates["sources"]]
    inputs = reads(plan)
    from pyspark.sql import functions as F
    invalid = inputs[0]["dataframe"].withColumn("id", F.lit(None).cast("long"))
    failed = run_pipeline_operation(orchestrate_write, invalid, plan=plan, sources=inputs, **coordinates["targets"][0],
        write_mode="overwrite", spark_session=state.spark, verbose=False)
    assert not failed["validation_passed"] and not failed["published"]
    assert failed["dq_result"]["can_continue"] is False
    assert_ordinary_metadata_unchanged(state.metadata, snapshot)
    assert "curated_orders" not in state.business
    from fabricops_kit.pipeline.shared import finalize_pipeline_run
    assert finalize_pipeline_run(plan, spark_session=state.spark)["status"] == "failed"
    gate = _activation(state)
    assert not gate["state"]["rows"] and not gate["state"]["deployments"]
    assert gate["ready"] is False
    assert state.metadata == snapshot
    plan = runtime.build_pipeline_execution_plan(**coordinates, execution_mode="dry_run", selections=choices,
        spark_session=state.spark, context=state.context)
    with plan:
        inputs = reads(plan)
        tested = run_pipeline_operation(orchestrate_write, inputs[0]["dataframe"], plan=plan, sources=inputs,
            **coordinates["targets"][0], write_mode="overwrite", spark_session=state.spark, verbose=False)
    assert tested["validation_passed"] and not tested["published"], {
        "source_freshness": [source.get("freshness_result") for source in inputs],
        "source_schema": [source.get("schema_result") for source in inputs],
        "source_dq": [source.get("dq_result") for source in inputs],
        "write_dq": tested.get("dq_result"),
        "results": plan.results,
    }
    assert tested["validation_passed"]
    assert tested["dataframe"].first().email == "****************"
    assert_ordinary_metadata_unchanged(state.metadata, snapshot)
    completed = plan.run_result
    assert completed["status"] == "dry_run_completed"
    assert all(row["run_id"] == plan.plan_id for row in plan.results)
    assert all(row["rule_type"] != "contract_validation" for row in plan.results)
    widget = _activation(state)
    assert not widget["state"]["rows"] and not widget["state"]["deployments"]
    assert widget["ready"] is False
    assert state.metadata == snapshot
    from fabricops_kit.activated_pipeline.shared import build_governed_pipeline_plan
    with pytest.raises(RuntimeError, match="signed-in Fabric"):
        build_governed_pipeline_plan(pipeline_id=coordinates["pipeline_id"], context=state.context,
            spark_session=state.spark)
    assert state.metadata["METADATA_PIPELINE_RUN"] == []
    assert state.metadata["METADATA_GUARDRAIL_RESULTS"] == []
    assert all(row["contract_payload_json"] == frozen_json[row["contract_id"]]
               for row in state.metadata["METADATA_DATA_CONTRACT"])


def assert_ordinary_metadata_unchanged(current, before):
    """Allow run evidence and Guardrail diagnostics while protecting ordinary metadata."""
    for name, rows in before.items():
        if name not in {"METADATA_PIPELINE_RUN", "METADATA_GUARDRAIL_RESULTS"}:
            assert current[name] == rows


def test_sensitivity_history_survives_real_save_reload_and_freeze(lifecycle):
    """Use the actual authoring lifecycle with only physical transport substituted."""
    state = lifecycle
    kwargs = dict(config=state.config, active_workspace_id="dev", spark_session=state.spark)
    draft = contracts.create_contract_draft(table_id=state.source_id, **kwargs)
    payload = json.loads(draft["contract_payload_json"])
    provenance = {"assessment_id": "contract-assessment", "schema_version": 1, "method": "external_ai",
        "provider": "external_manual", "model": None,
        "skill": {"name": "sensitivity-assessment", "version": 3, "sha256": "skill-hash"},
        "assessed_at": "2026-12-03T00:00:00+00:00", "policy_fingerprint": "policy-hash", "policy_revision": 1,
        "operator_id": "assessment-operator", "decisions": {"dataset": "Restricted", "column:email": "Restricted"},
        "memory_sources": [{"contract_id": "older-contract", "contract_version": 1, "assessment_id": "earlier-review", "sha256": "memory-hash"}],
        "context_hash": "context-hash", "scope": {"kind": "full_table", "profile_snapshot_id": "profile-1", "run_id": "run-1"},
        "ownership": {"steward_id": "domain-steward", "agreement_id": None, "lineage_fingerprint": None},
        "recommendations": {"dataset_classification": "Restricted", "dataset_rationale": "Internal contact dataset.", "columns": [
            {"column_name": "email", "ai_suggested_classification": "Restricted", "rationale": "Internal business contact.",
             "is_personal_data": True, "is_sensitive_data": False}]},
        "review": {"reviewer_id": "reviewer", "reviewed_at": "2026-12-03T00:01:00+00:00",
                   "override_rationales": {"column:email": "Retain existing approved protection."}},
        "external_provenance": {"transport": "manual_prompt_json", "assessment_id": "contract-assessment"}}
    section = {"schema_version": 1, "history": [provenance]}
    payload["sensitivity_assessment"] = section
    saved = contracts.save_contract_draft(draft=draft, payload=payload, **kwargs)
    loaded = contracts.get_contract_authoring_state(contract_id=draft["contract_id"], contract_version=1, **kwargs)
    assert loaded["payload"]["sensitivity_assessment"] == section
    frozen = contracts.freeze_contract(draft=saved, **kwargs)
    reloaded = contracts.get_contract_authoring_state(contract_id=draft["contract_id"], contract_version=1, **kwargs)
    assert reloaded["payload"]["sensitivity_assessment"] == section
    assert reloaded["contract"]["status"] == frozen["contract"]["status"] == "frozen"
    assert "METADATA_SENSITIVITY_FEEDBACK" not in state.reads
    assert set(state.metadata) == set(metadata_table_schema_registry())
