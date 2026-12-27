"""Notebook promotion authority, exact Contracts and retained publication coordination.

Canonical Registry rows contain only immutable pipeline versions. Pipelines own
their target tables exclusively; scheduling prevents overlapping target writes.
"""
from __future__ import annotations

from fabricops_kit.config.metadata_schemas import migrate_asset_references, operation_physical_binding

from fabricops_kit.io.shared import retry_delta_metadata

import hashlib
import json
from copy import deepcopy
from datetime import date, datetime, UTC
from uuid import uuid4

from fabricops_kit.config.audit import build_runtime_audit_fields
from fabricops_kit.config.metadata_schemas import (
    coerce_metadata_row_types, metadata_table_physical_schema, metadata_table_schema_registry, parse_metadata_json,
)
from fabricops_kit.config.shared import resolve_fabric_context
from fabricops_kit.io import read_lakehouse_table
from fabricops_kit.io.shared import get_spark_session, resolve_configured_lakehouse_table
from fabricops_kit.pipeline.shared import participant_id, file_binding_source, resolve_file_participant, canonical_pipeline_json, pipeline_record_content, validate_pipeline_id, validate_pipeline_run

REGISTRY_TABLE = "METADATA_PIPELINE_REGISTRY"
ACTIVATION_TABLE = "METADATA_DATA_CONTRACT_ACTIVATION"
FABRIC_VALIDATION_PENDING = "Governed execution is unavailable: signed-in Fabric notebook identity, permissions, scheduling and concurrent publication validation are pending."
# Release gate, not a caller-configurable bypass. See the integration checklist.
FABRIC_GOVERNED_VALIDATED = False
OPERATION_FIELDS = (
    "operation_key", "table_id", "asset_workspace_id", "pipeline_role", "destination", "read_mode", "write_mode",
    "query_sha256", "incremental_target_table_id", "source_assets", "asset_type", "requested_schema", "write_parameters", "read_parameters", "repartition_by",
)
RUN_PROVENANCE_FIELDS = (
    "pipeline_version", "promotion_id", "governed_notebook_id", "execution_identity", "run_schema_version",
)

def manifest_digest(value):
    """Hash canonical, timestamp-normalized retained metadata."""
    return hashlib.sha256(canonical_pipeline_json(pipeline_record_content(value)).encode("utf-8")).hexdigest()

def metadata_records(table, *, context, spark_session=None, run_id=None, all_workspaces=False):
    """Read metadata through its configured central owner, preserving execution scope."""
    config, workspace, runtime = resolve_fabric_context(context=context)
    routed = {**runtime, "config": config, "scope_workspace_id": str(runtime.get("metadata_workspace_id") or workspace)}
    frame = read_lakehouse_table(table, store="Metadata", schema=metadata_table_physical_schema(config, table),
        context={**routed, "_spark_session": spark_session, "_fabricops_suppress_io_log": True})
    if table == "METADATA_PIPELINE_RUN":
        from pyspark.sql import functions as F
        if not all_workspaces:
            frame = frame.filter(F.col("workspace_id") == workspace)
        if run_id is not None:
            frame = frame.filter(F.col("run_id") == run_id)
    rows = [row.asDict(recursive=True) if hasattr(row, "asDict") else dict(row) for row in frame.collect()]
    return [validate_pipeline_run(row) for row in rows] if table == "METADATA_PIPELINE_RUN" else [migrate_asset_references(row) for row in rows]

def exact_record(rows, **identity):
    """Reject missing or duplicated exact metadata identities."""
    matches = [row for row in rows if all(row.get(key) == value for key, value in identity.items())]
    if len(matches) != 1:
        raise ValueError("Required exact metadata identity is missing or duplicated: " + ", ".join(identity))
    return matches[0]

def agreement_definition(row):
    """Exclude mutable audit fields from frozen Agreement content."""
    definition = {key: value.isoformat() if isinstance(value, date) else value for key, value in row.items() if not key.startswith("_")}
    archive = json.loads(row.get("custom_fields_json") or "{}")
    if "_retired_domain" in archive and "_retired_custom_fields_json" in archive:
        definition["domain"] = archive["_retired_domain"]
        definition["custom_fields_json"] = archive["_retired_custom_fields_json"]
    retained = json.loads(row.get("ownership_json") or "{}")
    if "migrated_parties" in retained:
        definition.pop("participants_json", None)
        definition.pop("ownership_json", None)
        definition.update(retained["migrated_parties"])
    return definition

def validate_agreement(row):
    """Preserve exact currently effective Agreement safeguards."""
    ownership = json.loads(row.get("ownership_json") or "{}")
    if "asset" in ownership and ownership.get("status") != "approved":
        raise ValueError("The dataset Data Agreement requires every affected steward's approval.")
    start, end = (date.fromisoformat(str(row[key])[:10]) for key in ("start_date", "expiry_date"))
    if not start <= date.today() <= end:
        raise ValueError("The exact Data Agreement version is not currently effective.")

def normalized_destination(destination):
    """Compare physical aliases independently of logical Table ID and case."""
    if isinstance(destination, dict) and destination.get("asset_type") == "FILE":
        from fabricops_kit.data_contract.shared import validate_contract_source
        destination = file_binding_source(destination)
        validate_contract_source({"source": destination, "table": {}})
        return ("file", destination["asset_workspace_id"], destination["item_id"], destination["relative_path"],
                destination["file_format"], canonical_pipeline_json(destination["reader_options"]))
    if not isinstance(destination, dict) or set(destination) != {"asset_workspace_id", "item_id", "kind", "schema", "table_name"}:
        raise ValueError("A complete exact physical destination is required.")
    if any(not isinstance(destination.get(key), str) or not destination[key].strip()
           for key in ("asset_workspace_id", "item_id", "kind", "table_name")):
        raise ValueError("Physical destination identifiers must be nonblank strings.")
    if destination["kind"] not in {"lakehouse", "warehouse"} or destination["schema"] is not None and not isinstance(destination["schema"], str):
        raise ValueError("Unsupported physical destination.")
    return tuple(str(destination.get(key) or "").strip().casefold()
        for key in ("asset_workspace_id", "item_id", "kind", "schema", "table_name"))

def operation_activation_identity(operation):
    """Select Contract Activation by its typed physical participant identity."""
    return {"asset_workspace_id": operation["asset_workspace_id"],
            "table_id": operation["table_id"], "asset_type": operation.get("asset_type", "TABLE")}


def operation_configuration(operation):
    """Copy retained behavior and typed participation without altering historical manifests."""
    operation = migrate_asset_references(operation)
    return {key: operation[key] for key in OPERATION_FIELDS
            if key != "requested_schema" and key in operation}


def validate_file_execution_authorizations(package):
    """Bind every file operation to exact approved selector, reader settings and Contract.

    File authorizations without a matching orchestrated source operation cannot
    admit execution. The separate signed-in Fabric release gate remains closed.
    """
    package = migrate_asset_references(package)
    operations = package["manifest"].get("operations", [])
    files = {op["table_id"]: op for op in operations if op.get("asset_type") == "FILE"}
    authorizations = package["manifest"].get("file_authorizations", [])
    if len(authorizations) != len(files):
        raise RuntimeError("The file orchestration boundary requires exact approved file operations and authorizations.")
    for authorization in authorizations:
        source = authorization["source"]
        op = files.get(source["table_id"])
        contract = package.get("contracts", {}).get(source["table_id"])
        if (op is None or file_binding_source(operation_physical_binding(op)) != source or not contract
                or op["pipeline_role"] != "source" or op["read_mode"] != "full"
                or op["operation_key"] != "source:" + authorization["store"] + "/Files/" + source["relative_path"]
                or contract["contract_id"] != authorization["contract_id"]
                or contract["contract_version"] != authorization["contract_version"]
                or hashlib.sha256(contract["contract_payload_json"].encode()).hexdigest() != authorization["payload_sha256"]):
            raise ValueError("Governed file source is not authorized by the exact approved pipeline plan.")


def activation_operations(value):
    """Validate the supported operation manifest, without inventing write scopes."""
    operations = migrate_asset_references(deepcopy(value) if isinstance(value, list) else parse_metadata_json(value, field="operations_json"))
    if not isinstance(operations, list) or not operations:
        raise ValueError("Pipeline activation requires nonempty operation configuration.")
    keys, roles = set(), set()
    for operation in operations:
        if not isinstance(operation, dict) or set(operation) != set(OPERATION_FIELDS):
            raise ValueError("Unexpected or incomplete activated operation fields; write scopes are not supported.")
        key = operation["operation_key"]
        role, table_id = operation["pipeline_role"], participant_id(operation)
        if role not in {"source", "target"} or not isinstance(table_id, str) or not table_id or not isinstance(key, str) or not key.startswith(role + ":"):
            raise ValueError("Invalid activated table, role or operation key.")
        if key in keys or (table_id, role) in roles:
            raise ValueError("Duplicate activated operation membership.")
        keys.add(key)
        roles.add((table_id, role))
        normalized_destination(operation_physical_binding(operation))
        if operation.get("asset_type") == "FILE":
            if (role != "source" or operation["read_mode"] != "full"
                    or operation.get("query_sha256") is not None or operation.get("incremental_target_table_id") is not None):
                raise ValueError("File authorization requires a full Read with a Source ID and exact file destination.")
        elif operation.get("asset_type") != "TABLE" or operation["destination"].get("asset_type") == "FILE":
            raise ValueError("File source must be an explicitly typed operation.")
        requested_schema = operation["requested_schema"]
        if requested_schema is not None and (not isinstance(requested_schema, str) or not requested_schema.strip()):
            raise ValueError("An operation schema must be an explicit nonblank name or None for its configured default.")
        read, write = operation["read_mode"], operation["write_mode"]
        if (role == "source" and (read not in {"full", "incremental"} or write is not None)
                or role == "target" and (write not in {"append_all", "append_new_only", "overwrite", "scd1", "scd2"} or read is not None)):
            raise ValueError("Unsupported activated read/write strategy.")
        from fabricops_kit.pipeline.shared import validated_pipeline_processing
        validated_pipeline_processing(role=role, **{key: operation[key] for key in
            ("read_mode", "write_mode", "read_parameters", "write_parameters", "repartition_by")})
        sources = operation["source_assets"]
        if (not isinstance(sources, list) or any(not isinstance(item, dict) or set(item) != {"table_id", "asset_type"}
                or not item["table_id"] or item["asset_type"] not in {"TABLE", "FILE"} for item in sources)
                or len(sources) != len({(item["table_id"], item["asset_type"]) for item in sources})):
            raise ValueError("Invalid activated source associations.")
        query = operation["query_sha256"]
        if query is not None and (not isinstance(query, str) or len(query) != 64 or any(ch not in "0123456789abcdef" for ch in query)):
            raise ValueError("Invalid activated query SHA256.")
    sources = {(op["table_id"], op["asset_type"]) for op in operations if op["pipeline_role"] == "source"}
    if any((ref["table_id"], ref["asset_type"]) not in sources for op in operations for ref in op["source_assets"]):
        raise ValueError("Activated write references a source outside its pipeline.")
    return operations

def resolve_activation_contract(activation, *, context, spark_session=None):
    """Resolve a separately frozen exact Contract; never copy its payload into Registry."""
    rows = metadata_records("METADATA_DATA_CONTRACT", context=context, spark_session=spark_session)
    return _contract_from_rows(activation, rows)


def _contract_from_rows(activation, rows):
    """Check one selection against the Contract rows read for this verification."""
    row = exact_record(rows, contract_id=activation["contract_id"], contract_version=activation["contract_version"])
    return {**row, "contract_payload": validate_activation_contract_payload(row, activation)}


def validate_activation_contract_payload(row, activation):
    """Check the immutable Contract against the exact Governance selection."""
    if (row.get("table_id") != activation.get("table_id") or row.get("asset_type") != activation.get("asset_type")
            or row["status"] != "frozen"
            or hashlib.sha256(row["contract_payload_json"].encode("utf-8")).hexdigest() != activation["payload_sha256"]):
        raise ValueError("Activated frozen Data Contract changed or does not match its Table ID.")
    return migrate_asset_references(parse_metadata_json(row["contract_payload_json"], field="contract_payload_json"))


def metadata_path(table, *, context, physical_table=None):
    """Resolve canonical metadata independently of the execution workspace."""
    config, workspace, runtime = resolve_fabric_context(context=context)
    routed = {**runtime, "config": config, "scope_workspace_id": str(runtime.get("metadata_workspace_id") or workspace)}
    return resolve_configured_lakehouse_table("Metadata", physical_table or table,
        metadata_table_physical_schema(config, table), context=routed)[3]


def validate_registry(rows):
    """Reject duplicate identities, active versions and incomplete frozen provenance."""
    identities, active, promotions, notebooks = set(), set(), set(), set()
    physical_identities = {}
    for row in rows:
        required = ("execution_workspace_id", "pipeline_id", "pipeline_version", "promotion_id", "status",
            "source_workspace_id", "source_notebook_id", "governed_notebook_id", "snapshot_uri", "snapshot_sha256",
            "source_snapshot_uri", "source_snapshot_sha256", "executable_sha256", "operations_json",
            "bindings_sha256", "parameters_json", "approval_id", "submission_id", "submission_sha256", "_committed_by", "promoted_at")
        if any(row.get(key) in (None, "") for key in required) or "record_type" in row:
            raise ValueError("Incompatible Pipeline Promotion Registry: complete immutable version and snapshot fields are required. Existing metadata is preserved.")
        validate_pipeline_id(row["pipeline_id"])
        for workspace_key, notebook_key in (
            ("source_workspace_id", "source_notebook_id"),
            ("execution_workspace_id", "governed_notebook_id"),
        ):
            physical_key = (row[workspace_key], row[notebook_key])
            existing_pipeline = physical_identities.get(physical_key)
            if existing_pipeline is not None and existing_pipeline != row["pipeline_id"]:
                raise ValueError("One Fabric notebook is mapped to multiple logical Pipeline IDs.")
            physical_identities[physical_key] = row["pipeline_id"]
        if type(row["pipeline_version"]) is not int or row["pipeline_version"] < 1:
            raise ValueError("Pipeline version must be a positive integer.")
        key = row["execution_workspace_id"], row["pipeline_id"], row["pipeline_version"]
        notebook = row["execution_workspace_id"], row["governed_notebook_id"]
        if key in identities or row["promotion_id"] in promotions or notebook in notebooks:
            raise ValueError("Duplicate immutable Pipeline Promotion identity.")
        identities.add(key); promotions.add(row["promotion_id"]); notebooks.add(notebook)
        if row["status"] not in {"active", "superseded", "retired"}:
            raise ValueError("Unsupported Pipeline Promotion status.")
        if row["status"] == "active":
            if key[:2] in active:
                raise ValueError("Multiple active versions for one workspace/Pipeline ID.")
            active.add(key[:2])
        activation_operations(row["operations_json"])
        if manifest_digest(parse_metadata_json(row["operations_json"], field="operations_json")) != row["bindings_sha256"]:
            raise ValueError("Pipeline Promotion operation binding digest changed.")
        parameters = parse_metadata_json(row["parameters_json"], field="parameters_json")
        if not isinstance(parameters, dict):
            raise ValueError("Pipeline parameters must be an exact object.")
        for field in ("snapshot_sha256", "source_snapshot_sha256", "executable_sha256", "bindings_sha256"):
            digest = row[field]
            if not isinstance(digest, str) or len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
                raise ValueError("Invalid Pipeline Promotion digest: " + field)
        if row["source_workspace_id"] == row["execution_workspace_id"] and row["source_notebook_id"] == row["governed_notebook_id"]:
            raise ValueError("Promotion requires a separate Governed notebook.")
    return rows


def validate_activations(rows):
    """Enforce one frozen Contract per physical workspace/Table ID, including aliases."""
    identities, bindings, ids, revisions = set(), set(), set(), set()
    for row in rows:
        identity = row.get("asset_workspace_id"), row.get("table_id"), row.get("asset_type")
        destination = migrate_asset_references(parse_metadata_json(row.get("destination_json"), field="destination_json"))
        physical = normalized_destination(destination)
        if row.get("asset_type") not in {"TABLE", "FILE"}:
            raise ValueError("Contract Activation requires an explicit asset_type.")
        if ((row["asset_type"] == "FILE") != (destination.get("asset_type") == "FILE")
                or row["asset_type"] != ("FILE" if str(row.get("table_id")).startswith("file:") else "TABLE")
                or destination.get("asset_type") == "FILE" and row.get("table_id") != destination["table_id"]):
            raise ValueError("File Activation must retain its common asset identity.")
        if (not all(identity) or row.get("status") not in {"active", "superseded"} or type(row.get("revision")) is not int
                or row["revision"] < 1 or not row.get("activation_id") or not row.get("contract_id")
                or type(row.get("contract_version")) is not int or row["contract_version"] < 1
                or not row.get("payload_sha256") or not row.get("_committed_by") or not row.get("activated_at")):
            raise ValueError("Incomplete active Data Contract identity.")
        if str(destination["asset_workspace_id"]).casefold() != str(identity[0]).casefold():
            raise ValueError("Contract Activation must use the physical table workspace.")
        if (row["activation_id"] in ids or (*identity, row["revision"]) in revisions or
                row["status"] == "active" and (identity in identities or physical in bindings)):
            raise ValueError("Ambiguous Data Contract Activation identity or physical alias.")
        refs = [row.get(key) for key in ("agreement_id", "agreement_version", "agreement_sha256")]
        if any(refs) and not all(refs):
            raise ValueError("Incomplete Governance-owned Agreement–Contract association.")
        if row["status"] == "active":
            identities.add(identity); bindings.add(physical)
        ids.add(row["activation_id"]); revisions.add((*identity, row["revision"]))
    return rows


def read_registry(*, context, spark_session=None):
    """Read only validated per-version Pipeline Promotions; empty setup is valid."""
    return validate_registry(metadata_records(REGISTRY_TABLE, context=context, spark_session=spark_session))


def resolve_pipeline_identity(*, context, spark_session=None):
    """Resolve the current Fabric notebook to its original logical Pipeline ID.

    A new source notebook uses its own Fabric Notebook ID. Once promoted, the
    existing Registry source/governed notebook bindings resolve every physical
    copy back to that same logical identity. No registration row is created.
    """
    _config, workspace, runtime = resolve_fabric_context(context=context)
    notebook_id = runtime.get("notebook_id")
    if not notebook_id:
        raise RuntimeError("Pipeline identity requires Fabric currentNotebookId.")
    notebook_id = validate_pipeline_id(str(notebook_id))
    rows = read_registry(context=context, spark_session=spark_session)
    source_rows = [row for row in rows
        if row["source_workspace_id"] == workspace and row["source_notebook_id"] == notebook_id]
    governed_rows = [row for row in rows
        if row["execution_workspace_id"] == workspace and row["governed_notebook_id"] == notebook_id]
    matches = source_rows + governed_rows
    if not matches:
        return notebook_id, {"role": "source", "row": None}
    identities = {row["pipeline_id"] for row in matches}
    if len(identities) != 1:
        raise RuntimeError("Fabric notebook identity has conflicting Pipeline Registry mappings.")
    if len(governed_rows) > 1:
        raise RuntimeError("Fabric notebook is bound to multiple immutable Governed versions.")
    if governed_rows:
        return next(iter(identities)), {"role": "governed", "row": governed_rows[0]}
    return next(iter(identities)), {"role": "source", "row": source_rows[0]}


def read_activations(*, context, spark_session=None):
    """Read independent Governance-owned physical Contract activations."""
    return [row for row in read_activation_history(context=context, spark_session=spark_session) if row["status"] == "active"]


def read_activation_history(*, context, spark_session=None):
    """Read immutable activation identities and retained superseded selections."""
    return validate_activations(metadata_records(ACTIVATION_TABLE, context=context, spark_session=spark_session))


def replace_metadata_transaction(txn, source_files, rows, *, schema, spark_session, path, marker, expected_rows=None):
    """Replace selected files under the pinned read set and verify the complete committed version.

    Reuse the existing Delta optimistic transaction protocol. Never retry a stale
    human approval. Lost acknowledgements are resolved against a unique commit
    marker and exact versioned readback, never against a mutable latest snapshot.
    """
    from py4j.protocol import Py4JError
    spark, jvm = spark_session, spark_session._jvm
    delta = jvm.org.apache.spark.sql.delta
    frame = spark.createDataFrame(rows, schema)
    actions = jvm.java.util.ArrayList()
    added = txn.writeFiles(frame._jdf)
    for index in range(source_files.size()):
        actions.add(source_files.apply(index).remove())
    for index in range(added.size()):
        actions.add(added.apply(index))
    seq = jvm.scala.collection.JavaConverters.asScalaBufferConverter(actions).asScala().toSeq()
    option = jvm.scala.Option
    args = (jvm.org.apache.spark.sql.SaveMode.Overwrite, option.empty(), option.empty(), option.apply(canonical_pipeline_json(marker)))
    try:
        operation = delta.DeltaOperations.Write(*args, option.empty(), option.empty(), option.empty())
    except Py4JError as exc:
        if "Constructor org.apache.spark.sql.delta.DeltaOperations$Write" not in str(exc) or "does not exist" not in str(exc):
            raise
        operation = delta.DeltaOperations.Write(*args)
    try:
        version = int(txn.commit(seq, operation))
    except Exception:
        from delta.tables import DeltaTable
        matches = [row.version for row in DeltaTable.forPath(spark, path).history().select("version", "userMetadata").collect()
            if row.userMetadata == canonical_pipeline_json(marker)]
        if len(matches) != 1:
            raise
        version = matches[0]
    actual = spark.read.format("delta").option("versionAsOf", version).load(path)
    expected = frame if expected_rows is None else spark.createDataFrame(expected_rows, schema)
    if actual.schema.simpleString() != expected.schema.simpleString() or sorted(
            canonical_pipeline_json(pipeline_record_content(row.asDict(recursive=True))) for row in actual.collect()) != sorted(
            canonical_pipeline_json(pipeline_record_content(row.asDict(recursive=True))) for row in expected.collect()):
        raise RuntimeError("Metadata transaction committed but exact readback failed; inspect the committed version.")
    return version


def mutate_metadata(table, mutation, *, context, spark_session=None, operation_id=None, physical_table=None):
    """Validate global Governance invariants while rewriting only files with changed rows.

    The whole-table read set intentionally retains phantom detection for global
    notebook, physical-alias and operation-ID uniqueness. Unchanged history files
    remain in place; appending a decision or first promotion writes new files only.
    """
    spark = get_spark_session(spark_session, context=context)
    path = metadata_path(table, context=context, physical_table=physical_table) if physical_table else metadata_path(table, context=context)
    schema = metadata_table_schema_registry()[table]
    from fabricops_kit.io.shared import validate_metadata_primary_key
    from fabricops_kit.config.metadata_schemas import METADATA_PRIMARY_KEYS
    from pyspark.sql import functions as F
    from urllib.parse import unquote, urlsplit

    def attempt():
        log = spark._jvm.org.apache.spark.sql.delta.DeltaLog.forTable(spark._jsparkSession, path)
        txn = log.startTransaction()
        txn.readWholeTable()
        files = txn.filterFiles()
        if json.loads(txn.metadata().json())["metaData"]["configuration"].get("delta.isolationLevel") != "Serializable":
            raise ValueError("Governance mutations require Serializable Delta isolation; run fresh setup.")
        pinned = spark.read.format("delta").option("versionAsOf", int(txn.readVersion())).load(path)
        physical_rows = [row.asDict(recursive=True) for row in
                         pinned.withColumn("_fabricops_file", F.input_file_name()).collect()]
        keys = METADATA_PRIMARY_KEYS[table]
        root = unquote(urlsplit(path).path).rstrip("/") + "/"
        locations, previous = {}, []
        for row in physical_rows:
            filename = unquote(urlsplit(row.pop("_fabricops_file")).path)
            if not filename.startswith(root):
                raise RuntimeError("Governance row is outside the pinned Delta table; mutation refused.")
            locations[tuple(row[name] for name in keys)] = filename[len(root):]
            previous.append(row)
        validate_metadata_primary_key(table, previous)
        if table == REGISTRY_TABLE:
            validate_registry(previous)
        elif table == ACTIVATION_TABLE:
            validate_activations(previous)
        proposed, result = mutation(deepcopy(previous))
        validate_metadata_primary_key(table, proposed)
        if table == REGISTRY_TABLE:
            validate_registry(proposed)
        elif table == ACTIVATION_TABLE:
            validate_activations(proposed)
        if proposed == previous:
            return result
        rows = [coerce_metadata_row_types(table, row) for row in proposed] if table else proposed
        validate_metadata_primary_key(table, rows)
        before = {tuple(row[name] for name in keys): row for row in previous}
        after = {tuple(row[name] for name in keys): row for row in rows}
        changed_files = {locations[key] for key in before if before[key] != after.get(key)}
        available = {str(files.apply(index).path()) for index in range(files.size())}
        if not changed_files <= available:
            raise RuntimeError("Governance changed files are outside the transaction read set; mutation refused.")
        selected = spark._jvm.java.util.ArrayList()
        for index in range(files.size()):
            if str(files.apply(index).path()) in changed_files:
                selected.add(files.apply(index))
        selected = spark._jvm.scala.collection.JavaConverters.asScalaBufferConverter(selected).asScala().toSeq()
        replacement = [row for key, row in after.items() if key not in before or locations[key] in changed_files]
        replace_metadata_transaction(txn, selected, replacement, schema=schema, spark_session=spark, path=path,
            marker={"fabricops_operation_id": operation_id or str(uuid4()), "content_sha256": manifest_digest(rows)},
            expected_rows=rows)
        return result

    return retry_delta_metadata(attempt)


def guard_ungoverned_write(plan, table_id, destination, *, spark_session=None):
    """Reject protected Table IDs and physical aliases before an Ungoverned write.

    Target ownership and non-overlapping scheduling are deployment requirements.
    Contract Activation must be performed while that target's pipeline is stopped.
    """
    rows = read_activations(context=plan.runtime_context, spark_session=spark_session)
    for row in rows:
        protected = migrate_asset_references(parse_metadata_json(row["destination_json"], field="destination_json"))
        if destination.get("asset_type") == "FILE" and protected.get("asset_type") == "FILE":
            # Protection follows physical path membership, independent of format/options.
            # Wildcard selectors conservatively protect their containing folder.
            def prefix(path):
                parts = path.split("/")
                for index, part in enumerate(parts):
                    if any(character in part for character in "*?["):
                        return "/".join(parts[:index])
                return path.rstrip("/")
            left, right = prefix(destination["relative_path"]), prefix(protected["relative_path"])
            same_item = all(destination[key].casefold() == protected[key].casefold() for key in ("asset_workspace_id", "item_id"))
            overlap = not left or not right or left == right or left.startswith(right + "/") or right.startswith(left + "/")
            if same_item and overlap:
                raise ValueError("Ungoverned cannot write a protected file destination or overlapping folder.")
        if ((row["asset_workspace_id"].casefold() == destination["asset_workspace_id"].casefold() and row.get("table_id") == table_id)
                or normalized_destination(protected) == normalized_destination(destination)):
            raise ValueError("Ungoverned cannot write a protected Table ID or physical destination alias.")



def set_table_contract_activation(table_id, contract_id, contract_version, *, expected_activation_id, activation_id,
                                  governance_confirmed, context, spark_session=None,
                                  expected_destination=None, expected_payload_sha256=None,
                                  agreement_id=None, agreement_version=None, expected_agreement_sha256=None,
                                  file_source=None, file_store=None, file_configuration_workspace_id=None):
    """Activate an exact frozen Contract with replay-safe CAS and physical protection."""
    if governance_confirmed is not True:
        raise ValueError("Explicit Governance confirmation is required; actual storage permissions authorize the mutation.")
    if not isinstance(activation_id, str) or not activation_id.strip():
        raise ValueError("A replay-safe activation_id is required.")
    config, workspace, runtime = resolve_fabric_context(context=context)
    contract = exact_record(metadata_records("METADATA_DATA_CONTRACT", context=context, spark_session=spark_session),
        contract_id=contract_id, contract_version=contract_version)
    if file_source is not None:
        if table_id != file_source["table_id"]:
            raise ValueError("File activation asset identity differs from the selection.")
        table_id = file_source["table_id"]
    if contract["status"] != "frozen" or contract.get("table_id") != table_id or type(contract_version) is not int or contract_version < 1:
        raise ValueError("Activation requires the exact frozen Contract for this Table ID.")
    from fabricops_kit.pipeline.shared import resolve_catalogue_table_identity, pipeline_physical_bindings
    payload = migrate_asset_references(parse_metadata_json(contract["contract_payload_json"], field="contract_payload_json"))
    from fabricops_kit.data_contract.shared import validate_contract_definitions
    validate_contract_definitions(payload)
    if file_source is not None:
        from fabricops_kit.io.shared import resolve_configured_file_path
        if payload.get("source") != file_source or contract.get("table_id") != file_source.get("table_id"):
            raise ValueError("File Activation requires the exact frozen file source identity and reader configuration.")
        configured, relative_path, _path = resolve_configured_file_path(file_store, file_source["relative_path"],
            context={**context, "scope_workspace_id": file_configuration_workspace_id} if file_configuration_workspace_id else context)
        if (configured.workspace_id.lower(), configured.item_id.lower(), relative_path) != (file_source["asset_workspace_id"], file_source["item_id"], file_source["relative_path"]):
            raise ValueError("Configured file source differs from the reviewed physical authorization.")
        destination = dict(file_source)
    else:
        if not table_id or payload.get("source", {}).get("asset_type") == "FILE" or payload.get("table", {}).get("table_id") != table_id:
            raise ValueError("Frozen payload Table ID does not match.")
        identity = resolve_catalogue_table_identity(config, workspace, table_id,
            context={**runtime, "scope_workspace_id": runtime.get("metadata_workspace_id") or workspace},
            spark_session=spark_session, physical_workspace_id=workspace)
        destination = pipeline_physical_bindings({table_id: identity}, config=config, workspace_id=workspace)[table_id]
    if str(destination["asset_workspace_id"]).casefold() != workspace.casefold():
        raise ValueError("Select the physical table workspace for Contract Activation.")
    if expected_destination is not None and normalized_destination(expected_destination) != normalized_destination(destination):
        raise ValueError("Physical Contract binding changed after review; refresh and review again.")
    payload_sha256 = hashlib.sha256(contract["contract_payload_json"].encode()).hexdigest()
    if expected_payload_sha256 is not None and payload_sha256 != expected_payload_sha256:
        raise ValueError("Frozen Contract payload changed after review; activation rejected.")
    audit = build_runtime_audit_fields(config=config, active_workspace_id=workspace, runtime_context=runtime)
    record = dict(asset_workspace_id=workspace, table_id=table_id, asset_type="FILE" if file_source else "TABLE", contract_id=contract_id, contract_version=contract_version,
        payload_sha256=payload_sha256, activation_id=activation_id,
        status="active", destination_json=canonical_pipeline_json(destination),         activated_at=datetime.now(UTC).replace(tzinfo=None), **audit)
    record.update(agreement_id=agreement_id, agreement_version=agreement_version, agreement_sha256=None)
    if agreement_id is not None or agreement_version is not None:
        agreement = exact_record(metadata_records("METADATA_DATA_AGREEMENT", context=context, spark_session=spark_session),
            agreement_id=agreement_id, agreement_version=agreement_version)
        validate_agreement(agreement)
        record["agreement_sha256"] = manifest_digest(agreement_definition(agreement))
        if record["agreement_sha256"] != expected_agreement_sha256:
            raise ValueError("Agreement changed after Contract review; refresh before activation.")
    check_contract_agreement(record, execution_workspace_id=workspace, context=context, spark_session=spark_session)
    def mutate(rows):
        matches = [row for row in rows if (row["asset_workspace_id"], row.get("table_id"), row.get("asset_type")) == (workspace, table_id, record["asset_type"]) and row["status"] == "active"]
        current = matches[0] if matches else None
        replay = [row for row in rows if row["activation_id"] == activation_id]
        if replay:
            if any(replay[0].get(key) != record.get(key) for key in ("asset_workspace_id", "table_id", "asset_type", "contract_id", "contract_version", "payload_sha256", "destination_json", "agreement_id", "agreement_version", "agreement_sha256")):
                raise ValueError("Activation operation ID was reused with different content.")
            return rows, replay[0]
        if (current["activation_id"] if current else None) != expected_activation_id:
            raise ValueError("Stale Contract Activation; refresh and review again.")
        record["revision"] = current["revision"] + 1 if current else 1
        if current:
            current["status"] = "superseded"
        result = rows + [record]
        validate_activations(result)
        return result, record
    return mutate_metadata(ACTIVATION_TABLE, mutate, context=context, spark_session=spark_session, operation_id=activation_id)


class FabricNotebookClient:
    """Signed-in Fabric notebook definitions with bounded long-running-operation polling."""

    def __init__(self):
        """Use the current Fabric identity; never accept a caller-supplied identity claim."""
        import notebookutils
        self.token = notebookutils.credentials.getToken("https://api.fabric.microsoft.com")
        if not self.token:
            raise RuntimeError("Fabric notebook verifier unavailable: no signed-in identity.")

    def request(self, method, path, body=None):
        """Call the fixed Fabric API, resolving documented operation result resources."""
        import time
        from urllib.request import Request, urlopen
        from urllib.parse import urlparse
        root = "https://api.fabric.microsoft.com/v1"
        def call(method, path, body=None):
            url = path if path.startswith("https://") else root + path
            parsed = urlparse(url)
            if parsed.scheme != "https" or parsed.netloc != "api.fabric.microsoft.com" or not parsed.path.startswith("/v1/"):
                raise RuntimeError("Unexpected Fabric operation URL.")
            request = Request(url, data=json.dumps(body).encode() if body is not None else None, method=method,
                headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
            with urlopen(request, timeout=30) as response:
                raw = response.read()
                return response.status, dict(response.headers.items()), json.loads(raw) if raw else {}
        status, headers, payload = call(method, path, body)
        if status in {200, 201, 204}:
            return payload
        if status != 202:
            raise RuntimeError("Fabric API returned unexpected status.")
        def header(headers, name):
            return next((value for key, value in headers.items() if key.lower() == name.lower()), None)
        location = header(headers, "Location")
        operation_id = header(headers, "x-ms-operation-id")
        operation = "/operations/" + operation_id if operation_id else location
        if not operation:
            raise RuntimeError("Fabric API accepted without an operation identity; inspect staged artifacts.")
        for _ in range(90):
            delay = float(header(headers, "Retry-After") or 2)
            time.sleep(min(max(delay, 0), 10))
            status, headers, payload = call("GET", operation)
            if status != 200 or not isinstance(payload, dict):
                raise RuntimeError("Fabric operation verifier unavailable.")
            if payload.get("status") in {"Succeeded", "Completed"}:
                _, _, result = call("GET", operation.rstrip("/") + "/result")
                return result
            if payload.get("status") in {"Failed", "Cancelled"}:
                raise RuntimeError("Fabric notebook operation failed; inspect staged artifacts.")
        raise RuntimeError("Fabric notebook operation timed out; inspect staged artifacts before retrying.")

    def definition(self, workspace, notebook):
        """Retrieve the complete saved ipynb definition, rejecting ambiguous parts."""
        import base64
        from uuid import UUID
        workspace, notebook = str(UUID(workspace)), str(UUID(notebook))
        result = self.request("POST", f"/workspaces/{workspace}/notebooks/{notebook}/getDefinition?format=ipynb")
        parts = result.get("definition", {}).get("parts", [])
        notebooks = [part for part in parts if part.get("path") == "notebook-content.ipynb" and part.get("payloadType") == "InlineBase64"]
        if len(notebooks) != 1 or any(part.get("path") not in {"notebook-content.ipynb", ".platform"} for part in parts):
            raise RuntimeError("Fabric notebook definition missing or unsupported; verifier unavailable.")
        raw = base64.b64decode(notebooks[0]["payload"], validate=True)
        notebook_executable_digest(raw)
        return raw

    def find_named(self, workspace, name):
        """Recover a lost create acknowledgement by the unique immutable deployment name."""
        from uuid import UUID
        path, matches = f"/workspaces/{UUID(workspace)}/items?type=Notebook", []
        for _ in range(100):
            payload = self.request("GET", path)
            matches.extend(row["id"] for row in payload.get("value", []) if row.get("displayName") == name)
            path = payload.get("continuationUri")
            if not path:
                break
        else:
            raise RuntimeError("Notebook listing did not complete; deployment cannot safely retry.")
        if len(matches) > 1:
            raise RuntimeError("Duplicate staged deployment identities; reconcile before retrying.")
        return matches[0] if matches else None

    def create(self, workspace, name, snapshot, *, folder_id=None):
        """Create a distinct versioned notebook, optionally under the Governed folder."""
        import base64
        from uuid import UUID
        workspace = str(UUID(workspace))
        body = {"displayName": name, "definition": {"format": "ipynb", "parts": [{"path": "notebook-content.ipynb",
            "payload": base64.b64encode(snapshot).decode(), "payloadType": "InlineBase64"}]}}
        if folder_id:
            body["folderId"] = str(UUID(folder_id))
        result = self.request("POST", f"/workspaces/{workspace}/notebooks", body)
        if not result.get("id"):
            raise RuntimeError("Fabric created no identifiable Governed notebook; inspect staged artifacts.")
        return str(UUID(result["id"]))

    def update(self, workspace, notebook, snapshot):
        """Replace a definition only for an explicitly requested exact restoration."""
        import base64
        from uuid import UUID
        self.request("POST", f"/workspaces/{UUID(workspace)}/notebooks/{UUID(notebook)}/updateDefinition", {
            "definition": {"format": "ipynb", "parts": [{"path": "notebook-content.ipynb",
                "payload": base64.b64encode(snapshot).decode(), "payloadType": "InlineBase64"}]}})

    def governed_folder(self, workspace):
        """Find or create an organizational folder; it confers no permissions."""
        from uuid import UUID
        workspace = str(UUID(workspace))
        folders, path = [], f"/workspaces/{workspace}/folders"
        for _ in range(100):
            payload = self.request("GET", path)
            folders.extend(payload.get("value", []))
            path = payload.get("continuationUri")
            if not path:
                break
        else:
            raise RuntimeError("Fabric folder pagination did not complete.")
        matches = [row for row in folders if row.get("displayName") == "Governed" and not row.get("parentFolderId")]
        if len(matches) > 1:
            raise RuntimeError("Ambiguous Governed folder; reconcile before promotion.")
        if matches:
            return matches[0]["id"]
        result = self.request("POST", f"/workspaces/{workspace}/folders", {"displayName": "Governed"})
        if not result.get("id"):
            raise RuntimeError("Fabric did not return a Governed folder ID.")
        return result["id"]


def notebook_executable_digest(raw):
    """Hash canonical code and behavior metadata, ignoring Markdown and execution outputs.

    Conservatively retain all notebook and code-cell metadata except execution
    timing and output UI state. Parameter-cell source and tags remain hashed.
    Markdown/raw documentation cells and code-cell IDs are excluded.
    Imported packages and referenced notebooks are deliberately not frozen.
    """
    notebook = _strict_package_json(raw)
    if notebook.get("nbformat") != 4 or not isinstance(notebook.get("cells"), list):
        raise ValueError("A complete nbformat 4 ipynb snapshot is required.")
    code = []
    for cell in notebook["cells"]:
        if cell.get("cell_type") not in {"code", "markdown", "raw"}:
            raise ValueError("Unsupported notebook cell type.")
        if cell["cell_type"] == "code":
            source = cell.get("source")
            if isinstance(source, list) and all(isinstance(line, str) for line in source):
                source = "".join(source)
            if not isinstance(source, str):
                raise ValueError("Notebook code requires text source.")
            metadata = {key: value for key, value in cell.get("metadata", {}).items()
                if key not in {"execution", "collapsed", "scrolled", "ExecuteTime"}}
            code.append({"source": source.replace("\r\n", "\n"), "metadata": metadata})
    if not code:
        raise ValueError("Notebook snapshot requires executable code.")
    metadata = {key: value for key, value in notebook.get("metadata", {}).items() if key not in {"widgets", "signature"}}
    return manifest_digest({"code": code, "metadata": metadata, "nbformat": notebook["nbformat"]})


def promoted_notebook(raw):
    """Freeze one saved Dry Run setup call, resolving preceding literal notebook constants.

    The logical Pipeline ID is resolved from the original Fabric notebook ID
    and retained Registry mapping; it is never written into notebook source.
    The frozen copy changes only the execution mode.
    Arbitrary expressions and conditional/nested setup calls remain unsupported.
    """
    import ast
    notebook = _strict_package_json(raw)
    found, parameters, constants = 0, None, {}
    for cell in notebook["cells"]:
        if cell.get("cell_type") != "code":
            continue
        source = "".join(cell["source"]) if isinstance(cell["source"], list) else cell["source"]
        if source.lstrip().startswith(("%%", "%", "!")):
            continue
        replacements = []
        for statement in ast.parse(source).body:
            calls = [node for node in ast.walk(statement) if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name) and node.func.id == "setup_pipeline"]
            for call in calls:
                if call is not getattr(statement, "value", None):
                    raise ValueError("Promotion requires one unconditional module-level setup_pipeline call.")
                found += 1
                values = {kw.arg: kw.value for kw in call.keywords}
                if call.args or None in values or set(values) - {"pipeline_mode", "source_drift_enabled", "source_drift_interval_days", "source_drift_block", "profiling_enabled", "profiling_interval_days", "profiling_max_rows", "grain_discovery_enabled", "frequency_enabled", "data_sample_enabled", "sensitivity_assessment_enabled"}:
                    raise ValueError("Promotion requires literal setup_pipeline parameters without argument overrides.")
                try:
                    literal = {key: constants[node.id] if isinstance(node, ast.Name) else ast.literal_eval(node)
                        for key, node in values.items()}
                except (KeyError, ValueError, TypeError):
                    raise ValueError("Promotion requires literal setup_pipeline parameters or preceding saved literal constants.") from None
                if literal.get("pipeline_mode") != "Dry Run":
                    raise ValueError("Save the manually tested source notebook with literal Dry Run mode.")
                from fabricops_kit.pipeline.shared import validate_pipeline_profiling

                profiling = validate_pipeline_profiling({key: value for key, value in literal.items()
                    if key in {"profiling_enabled", "profiling_interval_days", "profiling_max_rows", "grain_discovery_enabled", "frequency_enabled", "data_sample_enabled", "sensitivity_assessment_enabled"}})
                from fabricops_kit.pipeline.shared import validate_source_drift_configuration

                drift = validate_source_drift_configuration({key: value for key, value in literal.items()
                    if key in {"source_drift_enabled", "source_drift_interval_days", "source_drift_block"}})
                parameters = {**profiling, **drift}
                for key, node in values.items():
                    if key == "pipeline_mode":
                        replacements.append((node, '"Governed"'))
            # Only preceding module-level literal assignments can resolve names.
            targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target] if isinstance(statement, ast.AnnAssign) else []
            for target in targets:
                if isinstance(target, ast.Name):
                    try:
                        constants[target.id] = ast.literal_eval(statement.value)
                    except (ValueError, TypeError):
                        constants.pop(target.id, None)
        encoded = source.encode()
        lines = encoded.splitlines(keepends=True)
        spans = [(sum(map(len, lines[:node.lineno-1])) + node.col_offset,
                  sum(map(len, lines[:node.end_lineno-1])) + node.end_col_offset, text.encode()) for node, text in replacements]
        for start, end, replacement in sorted(spans, reverse=True):
            encoded = encoded[:start] + replacement + encoded[end:]
        cell["source"] = encoded.decode()
    if found != 1:
        raise ValueError("Promotion requires exactly one literal setup_pipeline call.")
    return canonical_pipeline_json(notebook).encode(), parameters



def snapshot_file(uri, *, spark_session, content=None):
    """Read notebook bytes or write once and verify the exact archived bytes."""
    jvm = spark_session._jvm
    path = jvm.org.apache.hadoop.fs.Path(uri)
    fs = path.getFileSystem(spark_session._jsc.hadoopConfiguration())
    if content is not None:
        fs.mkdirs(path.getParent())
        stream = fs.create(path, False)
        try:
            stream.write(bytearray(content))
        finally:
            stream.close()
    output = jvm.java.io.ByteArrayOutputStream()
    stream = fs.open(path)
    try:
        jvm.org.apache.hadoop.io.IOUtils.copyBytes(stream, output, spark_session._jsc.hadoopConfiguration(), False)
        raw = bytes((int(value) & 255 for value in output.toByteArray()))
    finally:
        stream.close(); output.close()
    if content is not None and raw != content:
        raise RuntimeError("Notebook snapshot readback failed.")
    return raw


def resolve_promoted_operations(operations, *, context, spark_session=None):
    """Resolve original schema choices and operation references using destination configuration."""
    from fabricops_kit.pipeline.shared import resolve_physical_table_identity, pipeline_physical_bindings
    config, workspace, _ = resolve_fabric_context(context=context)
    resolved, table_ids = [], {}
    for op in activation_operations(operations):
        logical = op["operation_key"].split(":", 1)[1]
        if "/" not in logical:
            raise ValueError("Promotion requires a logical store/table operation key.")
        store, table = logical.split("/", 1)
        identity = (resolve_file_participant(store=store, relative_path=op["destination"]["relative_path"],
            file_format=op["destination"]["file_format"], read_options=file_binding_source(operation_physical_binding(op))["reader_options"], context=context)
            if op.get("asset_type") == "FILE" else
            resolve_physical_table_identity(config, workspace, store=store, schema=op["requested_schema"], table_name=table))
        destination_id = participant_id(identity)
        previous = table_ids.setdefault(participant_id(op), destination_id)
        if previous != destination_id:
            raise ValueError("Different destination schema choices split one participant identity; review separate participants.")
        binding = pipeline_physical_bindings({destination_id: identity}, config=config, workspace_id=workspace)[destination_id]
        resolved.append(migrate_asset_references({**op, "table_id": destination_id,
            "asset_workspace_id": binding["asset_workspace_id"], "destination": binding}))
    for op in resolved:
        op["source_assets"] = sorted(
            [{**ref, "table_id": table_ids[ref["table_id"]]} for ref in op["source_assets"]], key=lambda ref: ref["table_id"])
        target = op["incremental_target_table_id"]
        if target is not None:
            if target not in table_ids:
                raise ValueError("Incremental target must be a reviewed pipeline participant.")
            op["incremental_target_table_id"] = table_ids[target]
    return resolved


def reviewed_contracts(operations, *, context, spark_session=None):
    """Resolve every source and target Contract in its physical workspace, with exact bindings."""
    from fabricops_kit.pipeline.shared import contract_guardrail_rows
    from fabricops_kit.data_contract.shared import validate_contract_definitions
    activations = read_activations(context=context, spark_session=spark_session)
    rows = metadata_records("METADATA_DATA_CONTRACT", context=context, spark_session=spark_session) if operations else []
    contracts = {}
    for op in operations:
        active = exact_record(activations, **operation_activation_identity(op))
        if normalized_destination(migrate_asset_references(parse_metadata_json(active["destination_json"], field="destination_json"))) != normalized_destination(operation_physical_binding(op)):
            raise ValueError("Contract physical binding differs from the reviewed operation.")
        contract = _contract_from_rows(active, rows)
        validate_contract_definitions(contract["contract_payload"])
        contract_guardrail_rows(contract, workspace_id=active["asset_workspace_id"], table_id=participant_id(op))
        _, execution_workspace, _ = resolve_fabric_context(context=context)
        check_contract_agreement(active, execution_workspace_id=execution_workspace, context=context, spark_session=spark_session)
        contracts[participant_id(op)] = contract
    return contracts


def commit_pipeline_promotion(candidate, *, expected_active_version, context, spark_session=None):
    """Atomically select a deployed version only under independently verified Governance approval."""
    verify_promotion_integrity(candidate, context=context, spark_session=spark_session)
    def mutate(rows):
        verify_registry_approval(candidate, context=context, spark_session=spark_session)
        replay = [row for row in rows if row["promotion_id"] == candidate["promotion_id"]]
        if replay:
            original = replay[0]
            if any(original.get(key) != value for key, value in candidate.items() if key != "status" and not key.startswith("_") and key != "promoted_at"):
                raise ValueError("Promotion operation ID was reused with different content.")
            return rows, original
        scoped = [row for row in rows if (row["execution_workspace_id"], row["pipeline_id"]) ==
            (candidate["execution_workspace_id"], candidate["pipeline_id"])]
        active = [row for row in scoped if row["status"] == "active"]
        if (active[0]["pipeline_version"] if active else None) != expected_active_version:
            raise ValueError("Stale Pipeline Promotion; refresh and review again.")
        version = max((row["pipeline_version"] for row in scoped), default=0) + 1
        if candidate["pipeline_version"] != version:
            raise ValueError("Stale candidate version; stage and review a fresh promotion.")
        for row in active:
            row["status"] = "superseded"
        return rows + [candidate], candidate
    return mutate_metadata(REGISTRY_TABLE, mutate, context=context, spark_session=spark_session, operation_id=candidate["promotion_id"])


# Submission packages carry content identity, never an attestation that testing was truthful.
PIPELINE_ACTIVATION_TABLE = "METADATA_PIPELINE_ACTIVATION"
SUBMISSION_FIELDS = {
    "format_version", "submission_id", "pipeline_id", "source_workspace_id", "source_notebook_id",
    "execution_workspace_id", "source_snapshot_sha256", "executed_snapshot_sha256", "source_executable_sha256",
    "snapshot_sha256", "executable_sha256", "executed_executable_sha256", "operations", "tested_operations", "parameters", "dry_run_id",
    "created_by", "created_at", "expected_active_version", "intent", "retained_promotion_id", "retained_version",
}


def _strict_package_json(raw):
    """Reject duplicate keys and nonfinite numbers before interpreting untrusted JSON."""
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate submission JSON key: " + key)
            result[key] = value
        return result
    def invalid(value):
        raise ValueError("Nonfinite submission number: " + value)
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)


def validate_submission(package):
    """Verify the complete portable saved/executed/submitted record without remote access.

    All claimed test outcomes and creator fields remain engineer-provided claims.
    Governance separately reviews those claims and authoritative active policies.
    """
    import base64
    from uuid import UUID
    package = _strict_package_json(package) if isinstance(package, (str, bytes)) else deepcopy(package)
    if not isinstance(package, dict) or set(package) != {
            "manifest", "source_notebook_base64", "executed_notebook_base64", "notebook_base64", "dry_run", "contracts", "submission_sha256"}:
        raise ValueError("Incomplete or unsupported portable submission package.")
    manifest = package["manifest"]
    if not isinstance(manifest, dict) or set(manifest) - {"file_authorizations"} != SUBMISSION_FIELDS or manifest["format_version"] not in {1, 2}:
        raise ValueError("Unsupported submission manifest fields or version.")
    retained_package = deepcopy(package)
    if manifest_digest({key: value for key, value in package.items() if key != "submission_sha256"}) != package["submission_sha256"]:
        raise ValueError("Complete submission canonical digest mismatch.")
    # Verify original authority first. Interpret retained asset fields only in a
    # temporary semantic copy; return the exact approved package and digest.
    package = migrate_asset_references(package)
    package["manifest"]["format_version"] = 2
    manifest = package["manifest"]
    package["submission_sha256"] = manifest_digest({key: value for key, value in package.items() if key != "submission_sha256"})
    UUID(manifest["submission_id"])
    validate_pipeline_id(manifest["pipeline_id"])
    validate_pipeline_id(manifest["source_notebook_id"])
    for key in ("source_workspace_id", "source_notebook_id", "execution_workspace_id", "created_by", "created_at", "dry_run_id"):
        if not isinstance(manifest[key], str) or not manifest[key].strip():
            raise ValueError("Submission requires " + key)
    datetime.fromisoformat(manifest["created_at"].replace("Z", "+00:00"))
    if manifest["intent"] not in {"deploy", "rollback", "restore"}:
        raise ValueError("Unsupported submission intent.")
    expected = manifest["expected_active_version"]
    if expected is not None and (type(expected) is not int or expected < 1):
        raise ValueError("Invalid expected active version.")
    if manifest["intent"] != "deploy" and (not manifest["retained_promotion_id"] or
            type(manifest["retained_version"]) is not int or manifest["retained_version"] < 1):
        raise ValueError("Rollback/restoration requires exact retained promotion lineage.")
    source = base64.b64decode(package["source_notebook_base64"], validate=True)
    snapshot = base64.b64decode(package["notebook_base64"], validate=True)
    executed = base64.b64decode(package["executed_notebook_base64"], validate=True)
    if (hashlib.sha256(source).hexdigest() != manifest["source_snapshot_sha256"] or
            hashlib.sha256(executed).hexdigest() != manifest["executed_snapshot_sha256"] or
            notebook_executable_digest(executed) != manifest["executed_executable_sha256"] or
            manifest["executed_executable_sha256"] != manifest["source_executable_sha256"] or
            notebook_executable_digest(source) != manifest["source_executable_sha256"] or
            hashlib.sha256(snapshot).hexdigest() != manifest["snapshot_sha256"] or
            notebook_executable_digest(snapshot) != manifest["executable_sha256"]):
        raise ValueError("Submitted saved/executed notebook identity or digest mismatch.")
    promoted, parameters = promoted_notebook(source)
    if promoted != snapshot or parameters != manifest["parameters"]:
        raise ValueError("Promoted snapshot or behavior parameters differ from the saved candidate.")
    operations = activation_operations(manifest["operations"])
    tested = activation_operations(manifest["tested_operations"])
    if len(operations) != len(tested):
        raise ValueError("Submitted and executed operation membership differ.")
    mappings = {}
    by_key = {op["operation_key"]: op for op in operations}
    for op in tested:
        approved = by_key.get(op["operation_key"])
        fields = {"operation_key", "pipeline_role", "read_mode", "write_mode", "query_sha256", "requested_schema", "write_parameters", "read_parameters", "repartition_by"}
        if approved is None or any(op[key] != approved[key] for key in fields):
            raise ValueError("Submitted behavior differs from recorded Dry Run operations.")
        if participant_id(op) in mappings and mappings[participant_id(op)] != participant_id(approved):
            raise ValueError("Ambiguous destination Table ID mapping.")
        mappings[participant_id(op)] = participant_id(approved)
    for op in tested:
        approved = by_key[op["operation_key"]]
        if (sorted((mappings[ref["table_id"]], ref["asset_type"]) for ref in op["source_assets"]) != sorted((ref["table_id"], ref["asset_type"]) for ref in approved["source_assets"]) or
                (mappings.get(op["incremental_target_table_id"]) if op["incremental_target_table_id"] else None)
                != approved["incremental_target_table_id"]):
            raise ValueError("Submitted source/target associations differ from testing.")
    run = migrate_asset_references(validate_pipeline_run(package["dry_run"]))
    if (run["status"] != "dry_run_completed" or run["execution_mode"] != "dry_run" or
            run["run_id"] != manifest["dry_run_id"] or run["pipeline_id"] != manifest["pipeline_id"] or
            run["workspace_id"] != manifest["source_workspace_id"] or run["boundary_completed"] is not True or
            not run["completed_at"] or run["failures"] or len(run["operations"]) != len(tested)):
        raise ValueError("Submission requires a complete, consistent recorded manual Dry Run.")
    tested_by_key = {op["operation_key"]: op for op in tested}
    for op in run["operations"]:
        if (op["status"] != "succeeded" or not op["stages"] or
                any(stage["status"] not in {"passed", "warning", "skipped"} or
                    stage.get("evaluation_status") == "not_fully_evaluated" for stage in op["stages"]) or
                any(op.get(key) != tested_by_key.get(op["operation_key"], {}).get(key)
                    for key in OPERATION_FIELDS if key != "requested_schema")):
            raise ValueError("Dry Run contains incomplete or inconsistent operation evidence.")
        if op["contract_id"] is not None:
            contract = package["contracts"].get(participant_id(op))
            if (not contract or contract["contract_id"] != op["contract_id"] or
                    contract["contract_version"] != op["contract_version"] or
                    hashlib.sha256(contract["contract_payload_json"].encode()).hexdigest() != op["payload_sha256"]):
                raise ValueError("Dry Run Contract evidence is missing or inconsistent.")
    file_authorizations = manifest.get("file_authorizations", [])
    if not isinstance(file_authorizations, list):
        raise ValueError("file_authorizations must be a list.")
    seen_files = set()
    for authorization in file_authorizations:
        if not isinstance(authorization, dict) or set(authorization) != {"source", "store", "contract_id", "contract_version", "payload_sha256"}:
            raise ValueError("Incomplete file source authorization.")
        if (not isinstance(authorization["store"], str) or not authorization["store"].strip()
                or not isinstance(authorization["contract_id"], str) or not authorization["contract_id"].strip()
                or type(authorization["contract_version"]) is not int or authorization["contract_version"] < 1):
            raise ValueError("File authorization requires a store and exact positive Contract version.")
        source = authorization["source"]
        normalized_destination(source)
        if source.get("asset_type") != "FILE" or source["table_id"] in seen_files:
            raise ValueError("Duplicate or invalid file source authorization.")
        seen_files.add(source["table_id"])
        contract = package["contracts"].get(source["table_id"])
        if (not contract or contract.get("table_id") != source["table_id"] or contract.get("asset_type") != "FILE"
                or contract.get("status") not in {"draft", "frozen"} or any(contract.get(key) != authorization[key] for key in ("contract_id", "contract_version"))
                or hashlib.sha256(contract["contract_payload_json"].encode()).hexdigest() != authorization["payload_sha256"]):
            raise ValueError("File authorization requires an exact frozen file Contract.")
        from fabricops_kit.data_contract.shared import validate_contract_definitions
        payload = migrate_asset_references(parse_metadata_json(contract["contract_payload_json"], field="contract_payload_json"))
        validate_contract_definitions(payload)
        if contract["status"] == "draft" and (
            payload.get("contract", {}).get("status") != "frozen" or not any(
                participant_id(op) == source["table_id"] and op["pipeline_role"] == "source"
                and all(op[key] == authorization[key] for key in ("contract_id", "contract_version", "payload_sha256"))
                for op in run["operations"]
            )
        ):
            raise ValueError("File draft authorization must match the completed Dry Run snapshot.")
        if payload.get("source") != source:
            raise ValueError("File selector or reader configuration differs from its frozen Contract.")
    content = {key: value for key, value in package.items() if key != "submission_sha256"}
    if manifest_digest(content) != package["submission_sha256"]:
        raise ValueError("Complete submission canonical digest mismatch.")
    return retained_package


def export_pipeline_submission(dry_run, *, destination_workspace_id, file_authorizations=None, context=None, spark_session=None):
    """Persist Engineering-owned complete evidence and return a portable JSON package."""
    import base64
    from fabricops_kit.pipeline.shared import PipelineSession
    if not isinstance(dry_run, PipelineSession) or dry_run.plan.execution_mode != "dry_run":
        raise ValueError("Engineering export requires a completed manual Dry Run.")
    plan = dry_run.plan
    if not plan.evidence.get("sealed") or plan.evidence["final_result"]["status"] != "dry_run_completed":
        raise ValueError("Complete and finalize the manual Dry Run before submission.")
    if plan.evidence.get("submission_persistence_failed"):
        plan.evidence["dry_run_evidence_uri"] = persist_engineering_dry_run(plan, spark_session=spark_session)
        plan.evidence.pop("submission_persistence_failed", None)
    raw = plan.evidence.get("notebook_snapshot")
    if raw is None:
        raise RuntimeError("No saved notebook was captured before execution; save and repeat the Dry Run.")
    current = FabricNotebookClient().definition(plan.workspace_id, plan.notebook_id)
    if notebook_executable_digest(current) != notebook_executable_digest(raw):
        raise ValueError("Saved executable notebook changed since execution; save and repeat the Dry Run.")
    executed, raw = raw, current
    snapshot, parameters = promoted_notebook(raw)
    if parameters != plan.evidence.get("pipeline_parameters"):
        raise ValueError("Executed parameter overrides differ from the saved definition.")
    config, _, runtime = resolve_fabric_context(context=context or plan.runtime_context)
    routed = {**runtime, "config": config, "scope_workspace_id": destination_workspace_id,
        "metadata_workspace_id": runtime.get("metadata_workspace_id") or plan.workspace_id}
    from fabricops_kit.config.metadata_schemas import decode_metadata_row
    run = decode_metadata_row("METADATA_PIPELINE_RUN", plan.evidence["final_result"])
    tested = [{**operation_configuration(op),
        "requested_schema": plan.evidence["operations"][op["operation_key"]]["requested_schema"]} for op in run["operations"]]
    rows = read_registry(context=routed, spark_session=spark_session)
    active = [row for row in rows if row["execution_workspace_id"] == destination_workspace_id
        and row["pipeline_id"] == plan.pipeline_id and row["status"] == "active"]
    audit = build_runtime_audit_fields(config=config, active_workspace_id=plan.workspace_id, runtime_context=runtime)
    manifest = dict(format_version=2, submission_id=str(uuid4()), pipeline_id=plan.pipeline_id,
        source_workspace_id=plan.workspace_id, source_notebook_id=plan.notebook_id,
        execution_workspace_id=destination_workspace_id, source_snapshot_sha256=hashlib.sha256(raw).hexdigest(),
        executed_snapshot_sha256=hashlib.sha256(executed).hexdigest(), executed_executable_sha256=notebook_executable_digest(executed),
        source_executable_sha256=notebook_executable_digest(raw),
        snapshot_sha256=hashlib.sha256(snapshot).hexdigest(), executable_sha256=notebook_executable_digest(snapshot),
        operations=resolve_promoted_operations(tested, context=routed, spark_session=spark_session), tested_operations=tested,
        parameters=parameters, dry_run_id=plan.plan_id, created_by=audit["_committed_by"], created_at=datetime.now(UTC).isoformat(),
        expected_active_version=active[0]["pipeline_version"] if active else None,
        intent="deploy", retained_promotion_id=None, retained_version=None,
        file_authorizations=deepcopy(file_authorizations or []))
    recorded_contracts = json.loads(plan.contracts_json)
    if file_authorizations is None:
        manifest["file_authorizations"] = []
        for op in manifest["operations"]:
            if op.get("asset_type") != "FILE":
                continue
            contract = recorded_contracts.get(op["table_id"])
            if not contract:
                raise ValueError("Run the file source with an exact saved Data Contract before submission.")
            manifest["file_authorizations"].append({"source": file_binding_source(operation_physical_binding(op)),
                "store": op["operation_key"].split(":", 1)[1].split("/", 1)[0],
                "contract_id": contract["contract_id"], "contract_version": contract["contract_version"],
                "payload_sha256": hashlib.sha256(contract["contract_payload_json"].encode()).hexdigest()})
    package = dict(manifest=manifest, source_notebook_base64=base64.b64encode(raw).decode(),
        executed_notebook_base64=base64.b64encode(executed).decode(),
        notebook_base64=base64.b64encode(snapshot).decode(), dry_run=run, contracts=recorded_contracts)
    for authorization in manifest["file_authorizations"]:
        source = authorization["source"]
        if source["table_id"] in recorded_contracts and recorded_contracts[source["table_id"]] is not None:
            continue
        activation = exact_record(read_activations(context=routed, spark_session=spark_session),
            asset_workspace_id=source["asset_workspace_id"], table_id=source["table_id"], asset_type="FILE")
        package["contracts"][source["table_id"]] = resolve_activation_contract(activation, context=routed, spark_session=spark_session)
    package["submission_sha256"] = manifest_digest(package)
    package = validate_submission(canonical_pipeline_json(package))
    persist_engineering_submission(package, context=routed, spark_session=spark_session)
    return package


def persist_engineering_submission(package, *, context, spark_session=None):
    """Save once in Engineering Files for Governance discovery; this grants no approval."""
    package = validate_submission(package)
    root = metadata_path(REGISTRY_TABLE, context=context).split("/Tables/", 1)[0]
    uri = root + "/Files/fabricops/engineering/submissions/" + package["manifest"]["submission_id"] + ".json"
    spark = get_spark_session(spark_session, context=context)
    content = canonical_pipeline_json(package).encode()
    path = spark._jvm.org.apache.hadoop.fs.Path(uri)
    exists = path.getFileSystem(spark._jsc.hadoopConfiguration()).exists(path)
    if snapshot_file(uri, spark_session=spark, content=None if exists else content) != content:
        raise ValueError("Submission identity already contains different immutable content.")
    return uri



def read_pipeline_submission(submission_id, *, expected_sha256=None, context, spark_session=None):
    """Read a saved Engineering package; reject changed content after selection."""
    from uuid import UUID
    if str(UUID(submission_id)) != submission_id:
        raise ValueError("Select a canonical saved submission identity.")
    root = metadata_path(REGISTRY_TABLE, context=context).split("/Tables/", 1)[0]
    uri = root + "/Files/fabricops/engineering/submissions/" + submission_id + ".json"
    package = validate_submission(snapshot_file(uri, spark_session=get_spark_session(spark_session, context=context)))
    if package["manifest"]["submission_id"] != submission_id:
        raise ValueError("Saved submission filename and package identity differ.")
    if expected_sha256 is not None and package["submission_sha256"] != expected_sha256:
        raise ValueError("Saved submission changed after refresh; refresh and review it again.")
    return package


def list_pipeline_submissions(*, context, spark_session=None):
    """Discover saved packages in configured Metadata Files without importing/approving.

    Malformed individual packages are reported separately; they cannot become
    candidates or hide other valid packages and retained Governance decisions.
    """
    root = metadata_path(REGISTRY_TABLE, context=context).split("/Tables/", 1)[0]
    uri = root + "/Files/fabricops/engineering/submissions"
    spark = get_spark_session(spark_session, context=context)
    result = {"submissions": [], "errors": []}
    try:
        directory = spark._jvm.org.apache.hadoop.fs.Path(uri)
        filesystem = directory.getFileSystem(spark._jsc.hadoopConfiguration())
        if not filesystem.exists(directory):
            return result
        statuses = filesystem.listStatus(directory)
    except Exception as exc:
        result["errors"].append({"file": "submission store", "error": type(exc).__name__,
            "message": "Saved submissions are unavailable; retained Governance decisions remain accessible."})
        return result
    for status in statuses:
        name = str(status.getPath().getName())
        if not status.isFile() or not name.endswith(".json"):
            continue
        try:
            result["submissions"].append(read_pipeline_submission(name[:-5], context=context, spark_session=spark))
        except Exception as exc:
            result["errors"].append({"file": name, "error": type(exc).__name__,
                "message": "Saved submission could not be read or validated; Engineering must correct it."})
    result["submissions"].sort(key=lambda package: (package["manifest"]["created_at"], package["manifest"]["submission_id"]))
    return result


def validate_approvals(rows):
    """Reject ambiguous histories and mismatches between decisions and accepted packages."""
    ids, revisions, submissions = set(), set(), {}
    for row in rows:
        package = validate_submission(row["package_json"])
        manifest = package["manifest"]
        key = row["execution_workspace_id"], row["pipeline_id"], row["revision"]
        if (not row["approval_id"] or row["approval_id"] in ids or key in revisions or
                type(row["revision"]) is not int or row["revision"] < 1 or
                row["status"] not in {"imported", "approved", "rejected", "revoked"} or
                row["decision_kind"] != manifest["intent"] or
                any(row[key] != manifest[key] for key in ("submission_id", "pipeline_id", "execution_workspace_id", "expected_active_version")) or
                row["submission_sha256"] != package["submission_sha256"] or
                row.get("restores_promotion_id") != (manifest["retained_promotion_id"] if manifest["intent"] == "restore" else None) or
                not row["_committed_by"] or not row["decided_at"]):
            raise ValueError("Invalid or ambiguous authoritative Governance decision history.")
        previous = submissions.setdefault(row["submission_id"], row["submission_sha256"])
        if previous != row["submission_sha256"]:
            raise ValueError("Accepted submission identity changed content.")
        policy = parse_metadata_json(row["policy_json"], field="policy_json")
        if not isinstance(policy, dict):
            raise ValueError("Review policy evidence must be an object.")
        ids.add(row["approval_id"]); revisions.add(key)
    for submission_id in submissions:
        events = sorted((row for row in rows if row["submission_id"] == submission_id), key=lambda row: row["revision"])
        if events[0]["status"] != "imported" or sum(row["status"] == "imported" for row in events) != 1:
            raise ValueError("Every decision requires one prior immutable Governance import.")
    return rows


def read_approvals(*, context, spark_session=None):
    """Read only Governance-controlled decisions; Registry status cannot grant approval."""
    return validate_approvals(metadata_records(PIPELINE_ACTIVATION_TABLE, context=context, spark_session=spark_session))


def import_pipeline_submission(package, *, context, spark_session=None):
    """Accept an immutable review copy using Governance's storage identity, without deployment."""
    package = validate_submission(package)
    manifest = package["manifest"]
    config, workspace, runtime = resolve_fabric_context(context=context)
    audit = build_runtime_audit_fields(config=config, active_workspace_id=workspace, runtime_context=runtime)
    def mutate(rows):
        validate_approvals(rows)
        matches = [row for row in rows if row["submission_id"] == manifest["submission_id"]]
        if matches:
            if any(row["submission_sha256"] != package["submission_sha256"] for row in matches):
                raise ValueError("An accepted submission is immutable; export a new submission identity.")
            return rows, min(matches, key=lambda row: row["revision"])
        revision = max((row["revision"] for row in rows if row["execution_workspace_id"] == manifest["execution_workspace_id"]
            and row["pipeline_id"] == manifest["pipeline_id"]), default=0) + 1
        row = dict(approval_id=str(uuid4()), submission_id=manifest["submission_id"], submission_sha256=package["submission_sha256"],
            execution_workspace_id=manifest["execution_workspace_id"], pipeline_id=manifest["pipeline_id"], revision=revision,
            status="imported", decision_kind=manifest["intent"], package_json=canonical_pipeline_json(package), policy_json="{}",
            expected_active_version=manifest["expected_active_version"],
            restores_promotion_id=manifest["retained_promotion_id"] if manifest["intent"] == "restore" else None,
            expires_at=None, decided_at=datetime.now(UTC).replace(tzinfo=None),
            review_note="Untrusted Engineering claims; integrity verified, testing outcomes require independent review.", **audit)
        validate_approvals(rows + [row])
        return rows + [row], row
    return mutate_metadata(PIPELINE_ACTIVATION_TABLE, mutate, context=context, spark_session=spark_session)


def review_submission_policy(package, *, context, spark_session=None):
    """Independently verify configured bindings, frozen Contracts and Agreement associations."""
    package = validate_submission(package)
    manifest = migrate_asset_references(package["manifest"])
    routed = {**context, "scope_workspace_id": manifest["execution_workspace_id"]}
    operations = manifest["operations"]
    if resolve_promoted_operations(operations, context=routed, spark_session=spark_session) != operations:
        raise ValueError("Submitted physical bindings differ from Governance's configured destination.")
    if manifest["intent"] in {"rollback", "restore"}:
        retained = exact_record(read_registry(context=routed, spark_session=spark_session),
            execution_workspace_id=manifest["execution_workspace_id"], pipeline_id=manifest["pipeline_id"],
            pipeline_version=manifest["retained_version"], promotion_id=manifest["retained_promotion_id"])
        verify_registry_approval(retained, context=routed, spark_session=spark_session, captured=True)
        if (any(retained[key] != manifest[key] for key in ("snapshot_sha256", "source_snapshot_sha256", "executable_sha256",
                "source_workspace_id", "source_notebook_id")) or
                activation_operations(retained["operations_json"]) != operations or
                parse_metadata_json(retained["parameters_json"], field="parameters_json") != manifest["parameters"] or
                manifest["intent"] == "restore" and (retained["status"] != "active" or
                    manifest["expected_active_version"] != retained["pipeline_version"])):
            raise ValueError("Recovery submission differs from the exact retained approved implementation.")
    contracts = reviewed_contracts(operations, context=routed, spark_session=spark_session)
    tested = {op["operation_key"]: op for op in package["dry_run"]["operations"]}
    policy = {}
    for operation in operations:
        activation = exact_record(read_activations(context=routed, spark_session=spark_session),
            **operation_activation_identity(operation))
        tested_contract = tested[operation["operation_key"]]
        if tested_contract.get("contract_id") is not None and any(
            activation.get(key) != tested_contract.get(key) for key in ("contract_id", "contract_version", "payload_sha256")
        ):
            raise ValueError("The active Data Contract differs from the tested revision. Repeat Dry Run before approval.")
        check_contract_agreement(activation, execution_workspace_id=manifest["execution_workspace_id"],
            context=routed, spark_session=spark_session)
        contract = contracts[participant_id(operation)]
        policy[operation["operation_key"]] = {key: activation.get(key) for key in
            ("activation_id", "contract_id", "contract_version", "payload_sha256", "agreement_id", "agreement_version", "agreement_sha256")}
        if contract["contract_id"] != activation["contract_id"]:
            raise ValueError("Contract changed during policy review.")
    for authorization in manifest.get("file_authorizations", []):
        from fabricops_kit.io.shared import resolve_configured_file_path
        source = authorization["source"]
        configured, relative_path, _path = resolve_configured_file_path(authorization["store"], source["relative_path"], context=routed)
        if (configured.workspace_id.lower(), configured.item_id.lower(), relative_path) != (source["asset_workspace_id"], source["item_id"], source["relative_path"]):
            raise ValueError("File physical authorization changed after submission.")
        activation = exact_record(read_activations(context=routed, spark_session=spark_session),
            asset_workspace_id=source["asset_workspace_id"], table_id=source["table_id"], asset_type="FILE")
        if any(activation.get(key) != authorization[key] for key in ("contract_id", "contract_version", "payload_sha256")):
            raise ValueError("File Contract selection changed after submission.")
        if normalized_destination(migrate_asset_references(parse_metadata_json(activation["destination_json"], field="destination_json"))) != normalized_destination(source):
            raise ValueError("File selector or reader authorization differs from its activation.")
        resolve_activation_contract(activation, context=routed, spark_session=spark_session)
        check_contract_agreement(activation, execution_workspace_id=manifest["execution_workspace_id"], context=routed, spark_session=spark_session)
        policy[source["table_id"]] = {key: activation.get(key) for key in
            ("activation_id", "contract_id", "contract_version", "payload_sha256", "agreement_id", "agreement_version", "agreement_sha256")}
    return policy


def decide_pipeline_submission(submission_id, *, status, expected_revision, policy, review_note,
                               context, governance_confirmed=False, expires_at=None, spark_session=None):
    """Append a conditional Governance decision; never create or update Engineering notebooks."""
    if type(expected_revision) is not int or expected_revision < 1:
        raise ValueError("An exact positive Governance review revision is required.")
    if governance_confirmed is not True or status not in {"approved", "rejected", "revoked"} or not str(review_note).strip():
        raise ValueError("Review, supply a decision note and explicitly confirm the Governance decision.")
    rows = read_approvals(context=context, spark_session=spark_session)
    matches = [row for row in rows if row["submission_id"] == submission_id]
    if not matches:
        raise ValueError("Import the submission into Governance-controlled metadata first.")
    imported = min(matches, key=lambda row: row["revision"])
    if status == "approved" and review_submission_policy(imported["package_json"], context=context, spark_session=spark_session) != policy:
        raise ValueError("Policy changed after review; review the current Contracts and Agreements again.")
    if expires_at is not None:
        expires_at = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00")) if not isinstance(expires_at, datetime) else expires_at
        expires_at = expires_at.astimezone(UTC).replace(tzinfo=None) if expires_at.tzinfo else expires_at
        if expires_at <= datetime.now(UTC).replace(tzinfo=None):
            raise ValueError("Approval expiration must be in the future.")
    config, workspace, runtime = resolve_fabric_context(context=context)
    audit = build_runtime_audit_fields(config=config, active_workspace_id=workspace, runtime_context=runtime)
    if status == "approved" and audit["_committed_by"] == validate_submission(imported["package_json"])["manifest"]["created_by"]:
        raise ValueError("An independent Governance reviewer must approve the submission; self-approval is prohibited.")
    def mutate(current):
        validate_approvals(current)
        scoped = [row for row in current if row["execution_workspace_id"] == imported["execution_workspace_id"] and row["pipeline_id"] == imported["pipeline_id"]]
        if max(row["revision"] for row in scoped) != expected_revision:
            raise ValueError("Stale or conflicting Governance review; refresh before deciding.")
        latest = max((row for row in scoped if row["submission_id"] == submission_id), key=lambda row: row["revision"])
        if status == "revoked" and latest["status"] != "approved":
            raise ValueError("Only an approved submission can be revoked.")
        row = {**imported, **audit, "approval_id": str(uuid4()), "revision": expected_revision + 1,
            "status": status, "policy_json": canonical_pipeline_json(policy), "expires_at": expires_at,
            "decided_at": datetime.now(UTC).replace(tzinfo=None), "review_note": str(review_note).strip()}
        validate_approvals(current + [row])
        return current + [row], row
    return mutate_metadata(PIPELINE_ACTIVATION_TABLE, mutate, context=context, spark_session=spark_session)


def authoritative_approval(approval_id, *, context, spark_session=None, captured=False):
    """Resolve an exact effective Governance authority; never trust an Engineering row."""
    rows = read_approvals(context=context, spark_session=spark_session)
    approval = exact_record(rows, approval_id=approval_id, status="approved")
    latest = max((row for row in rows if row["submission_id"] == approval["submission_id"]), key=lambda row: row["revision"])
    if latest["approval_id"] != approval_id:
        raise ValueError("Approval was revoked or replaced by a later decision.")
    expires = approval.get("expires_at")
    if expires is not None:
        expires = datetime.fromisoformat(expires.replace("Z", "+00:00")) if isinstance(expires, str) else expires
        expires = expires.astimezone(UTC).replace(tzinfo=None) if expires.tzinfo else expires
        if expires <= datetime.now(UTC).replace(tzinfo=None):
            raise ValueError("Governance approval has expired.")
    if not captured and approval["decision_kind"] != "restore":
        approved = [row for row in rows if row["execution_workspace_id"] == approval["execution_workspace_id"]
            and row["pipeline_id"] == approval["pipeline_id"] and row["status"] == "approved" and row["decision_kind"] != "restore"]
        if max(approved, key=lambda row: row["revision"])["approval_id"] != approval_id:
            raise ValueError("Approval was superseded by a newer approved implementation.")
    return approval


def verify_registry_approval(row, *, context, spark_session=None, captured=False):
    """Bind all deployment authority to the exact package retained by Governance."""
    approval = authoritative_approval(row["approval_id"], context=context, spark_session=spark_session, captured=captured)
    package = validate_submission(approval["package_json"])
    manifest = migrate_asset_references(package["manifest"])
    if (approval["decision_kind"] == "restore" or row["submission_id"] != manifest["submission_id"] or
            row["submission_sha256"] != package["submission_sha256"] or
            any(row[key] != manifest[key] for key in ("pipeline_id", "execution_workspace_id", "source_workspace_id", "source_notebook_id",
                "snapshot_sha256", "source_snapshot_sha256", "executable_sha256")) or
            activation_operations(row["operations_json"]) != manifest["operations"] or
            parse_metadata_json(row["parameters_json"], field="parameters_json") != manifest["parameters"] or
            row["bindings_sha256"] != manifest_digest(parse_metadata_json(row["operations_json"], field="operations_json"))):
        raise ValueError("Engineering deployment differs from authoritative Governance approval.")
    return approval, package


def export_retained_submission(promotion_id, *, intent, context, spark_session=None):
    """Submit rollback or exact restoration of a retained version for a new Governance decision."""
    if intent not in {"rollback", "restore"}:
        raise ValueError("Select rollback or restoration.")
    config, workspace, runtime = resolve_fabric_context(context=context)
    rows = read_registry(context=context, spark_session=spark_session)
    row = exact_record(rows, promotion_id=promotion_id, execution_workspace_id=workspace)
    _, package = verify_registry_approval(row, context=context, spark_session=spark_session, captured=True)
    active = exact_record(rows, execution_workspace_id=workspace, pipeline_id=row["pipeline_id"], status="active")
    if intent == "restore" and active["promotion_id"] != promotion_id:
        raise ValueError("Restoration targets the currently intended active version only.")
    audit = build_runtime_audit_fields(config=config, active_workspace_id=workspace, runtime_context=runtime)
    manifest = migrate_asset_references(package["manifest"])
    package["manifest"] = manifest
    manifest["format_version"] = 2
    package["contracts"] = {key: migrate_asset_references(value) for key, value in package["contracts"].items()}
    manifest.update(submission_id=str(uuid4()), created_by=audit["_committed_by"], created_at=datetime.now(UTC).isoformat(),
        expected_active_version=active["pipeline_version"], intent=intent, retained_promotion_id=promotion_id, retained_version=row["pipeline_version"])
    package["submission_sha256"] = manifest_digest({key: value for key, value in package.items() if key != "submission_sha256"})
    persist_engineering_submission(package, context=context, spark_session=spark_session)
    return package


def deploy_approved_submission(approval_id, *, context, spark_session=None):
    """Engineering clones the exact approved snapshot, verifies it and conditionally selects a new version."""
    import base64
    from uuid import NAMESPACE_URL, uuid5
    approval = authoritative_approval(approval_id, context=context, spark_session=spark_session)
    package = validate_submission(approval["package_json"])
    manifest = migrate_asset_references(package["manifest"])
    _, workspace, runtime = resolve_fabric_context(context=context)
    if workspace != manifest["execution_workspace_id"]:
        raise ValueError("Deploy from the exact authorized Engineering execution workspace.")
    if manifest["intent"] == "restore":
        return restore_promoted_notebook(manifest["pipeline_id"], workspace_id=workspace,
            expected_active_version=manifest["expected_active_version"], approval_id=approval_id,
            context=context, spark_session=spark_session)
    review_submission_policy(package, context=context, spark_session=spark_session)
    validate_file_execution_authorizations(package)
    rows = read_registry(context=context, spark_session=spark_session)
    promotion_id = str(uuid5(NAMESPACE_URL, "fabricops:deployment:" + approval_id))
    replay = [row for row in rows if row["promotion_id"] == promotion_id]
    if replay:
        verify_registry_approval(replay[0], context=context, spark_session=spark_session)
        verify_promotion_integrity(replay[0], context=context, spark_session=spark_session)
        return replay[0]
    scoped = [row for row in rows if row["pipeline_id"] == manifest["pipeline_id"] and row["execution_workspace_id"] == workspace]
    active = [row for row in scoped if row["status"] == "active"]
    if (active[0]["pipeline_version"] if active else None) != manifest["expected_active_version"]:
        raise ValueError("Stale approved deployment; submit the current expected version for a new review.")
    version = max((row["pipeline_version"] for row in scoped), default=0) + 1
    if manifest["intent"] == "rollback":
        retained = exact_record(rows, promotion_id=manifest["retained_promotion_id"], pipeline_version=manifest["retained_version"],
            execution_workspace_id=workspace, pipeline_id=manifest["pipeline_id"])
        if any(retained[key] != manifest[key] for key in ("snapshot_sha256", "executable_sha256")):
            raise ValueError("Rollback must match the exact retained approved implementation.")
    source = base64.b64decode(package["source_notebook_base64"], validate=True)
    snapshot = base64.b64decode(package["notebook_base64"], validate=True)
    spark = get_spark_session(spark_session, context=context)
    root = metadata_path(REGISTRY_TABLE, context=context).split("/Tables/", 1)[0]
    root += "/Files/fabricops/engineering/pipeline_snapshots/" + promotion_id
    candidate = {key: manifest[key] for key in ("execution_workspace_id", "pipeline_id", "source_workspace_id", "source_notebook_id",
        "source_snapshot_sha256", "snapshot_sha256", "executable_sha256", "submission_id")}
    candidate.update(pipeline_version=version, promotion_id=promotion_id, status="active", approval_id=approval_id,
        submission_sha256=package["submission_sha256"], operations_json=canonical_pipeline_json(manifest["operations"]),
        bindings_sha256=manifest_digest(manifest["operations"]), parameters_json=canonical_pipeline_json(manifest["parameters"]),
        restored_from_version=manifest["retained_version"] if manifest["intent"] == "rollback" else None)
    for field, content, name in (("source_snapshot_uri", source, "source.ipynb"), ("snapshot_uri", snapshot, "notebook.ipynb")):
        uri = root + "/" + name
        path = spark._jvm.org.apache.hadoop.fs.Path(uri)
        exists = path.getFileSystem(spark._jsc.hadoopConfiguration()).exists(path)
        if snapshot_file(uri, spark_session=spark, content=None if exists else content) != content:
            raise ValueError("Existing immutable Engineering snapshot changed.")
        candidate[field] = uri
    client = FabricNotebookClient()
    name = f'Governed {manifest["pipeline_id"]} {promotion_id}'
    staged_id = client.find_named(workspace, name)
    if not staged_id:
        staged_id = client.create(workspace, name, snapshot, folder_id=client.governed_folder(workspace))
    candidate["governed_notebook_id"] = staged_id
    if client.definition(workspace, staged_id) != snapshot:
        raise RuntimeError("Complete deployed notebook definition differs from the approved snapshot; previous version remains active.")
    audit = build_runtime_audit_fields(config=runtime["config"], active_workspace_id=workspace, runtime_context=runtime)
    candidate.update(promoted_at=datetime.now(UTC).replace(tzinfo=None), **audit)
    verify_registry_approval(candidate, context=context, spark_session=spark)
    return commit_pipeline_promotion(candidate, expected_active_version=manifest["expected_active_version"], context=context, spark_session=spark)


def check_contract_agreement(activation, *, execution_workspace_id, context, spark_session=None):
    """Enforce Governance's Agreement association for the exact active physical Contract."""
    refs = [activation.get(key) for key in ("agreement_id", "agreement_version", "agreement_sha256")]
    if not any(refs):
        if activation["asset_workspace_id"] != execution_workspace_id:
            raise ValueError("Cross-workspace operations require an effective Agreement associated with the active Contract.")
        return
    if not all(refs):
        raise ValueError("Incomplete Governance-owned Agreement–Contract association.")
    row = exact_record(metadata_records("METADATA_DATA_AGREEMENT", context=context, spark_session=spark_session),
        agreement_id=refs[0], agreement_version=refs[1])
    validate_agreement(row)
    decision = json.loads(row.get("ownership_json") or "{}")
    if "asset" in decision:
        from fabricops_kit.data_contract.shared import stewardship_asset_key
        if stewardship_asset_key(decision["asset"]) != stewardship_asset_key(activation):
            raise ValueError("This Data Agreement approves ownership for a different dataset.")
    if manifest_digest(agreement_definition(row)) != refs[2]:
        raise ValueError("Associated Agreement content changed.")


def verify_promotion_integrity(row, *, context, spark_session=None, captured=False):
    """Verify archive, saved notebook, exact bindings and Agreement before managed work.

    Saved-definition verification is subject to TOCTOU. It cannot attest the
    executing kernel or prevent privileged direct Spark bypass. The release gate
    remains closed until the signed-in integration checklist has been completed.
    """
    _, approved_package = verify_registry_approval(row, context=context, spark_session=spark_session, captured=captured)
    validate_file_execution_authorizations(approved_package)
    import base64
    spark = get_spark_session(spark_session, context=context)
    try:
        raw = snapshot_file(row["snapshot_uri"], spark_session=spark)
        source = snapshot_file(row["source_snapshot_uri"], spark_session=spark)
    except Exception as exc:
        raise RuntimeError("Governed notebook archive is missing or unreadable; restore the exact retained files before retrying.") from exc
    if (raw != base64.b64decode(approved_package["notebook_base64"], validate=True) or
            source != base64.b64decode(approved_package["source_notebook_base64"], validate=True) or
            hashlib.sha256(raw).hexdigest() != row["snapshot_sha256"]
            or hashlib.sha256(source).hexdigest() != row["source_snapshot_sha256"]
            or notebook_executable_digest(raw) != row["executable_sha256"]):
        raise RuntimeError("Governed integrity mismatch: immutable notebook snapshot is missing or corrupt.")
    try:
        saved = FabricNotebookClient().definition(row["execution_workspace_id"], row["governed_notebook_id"])
    except Exception as exc:
        raise RuntimeError("Governed notebook verifier unavailable: cannot read the saved definition.") from exc
    if notebook_executable_digest(saved) != row["executable_sha256"]:
        raise RuntimeError("Governed integrity mismatch: saved code or parameters changed. Restore the exact snapshot or Dry Run and promote a new version.")
    operations = activation_operations(row["operations_json"])
    if manifest_digest(parse_metadata_json(row["operations_json"], field="operations_json")) != row["bindings_sha256"] or resolve_promoted_operations(operations, context=context, spark_session=spark) != operations:
        raise RuntimeError("Governed integrity mismatch: physical binding or destination configuration drift.")
    return operations


def build_governed_pipeline_plan(*, pipeline_id, context=None, spark_session=None):
    """Admit only the active physical notebook, pinning version and exact current Contracts."""
    validate_pipeline_id(pipeline_id)
    if not FABRIC_GOVERNED_VALIDATED:
        raise RuntimeError(FABRIC_VALIDATION_PENDING)
    from types import MappingProxyType
    from fabricops_kit.pipeline.shared import PipelineExecutionPlan, resolve_pipeline_participants, pipeline_physical_bindings
    config, workspace, runtime = resolve_fabric_context(context=context)
    principal = runtime.get("user_id") or runtime.get("user_name")
    if not principal or principal == "unknown":
        raise RuntimeError("Governed admission requires an actual runtime execution identity.")
    rows = read_registry(context=context, spark_session=spark_session)
    row = exact_record(rows, execution_workspace_id=workspace, pipeline_id=pipeline_id, status="active")
    if row["governed_notebook_id"] != runtime.get("notebook_id"):
        raise RuntimeError("Governed start rejected: stale schedule or superseded notebook version.")
    operations = verify_promotion_integrity(row, context=context, spark_session=spark_session, captured=True)
    contracts = reviewed_contracts(operations, context=context, spark_session=spark_session)
    participants = {"source": [], "target": []}
    for op in operations:
        store, table = op["operation_key"].split(":", 1)[1].split("/", 1)
        if op.get("asset_type") == "FILE":
            participants["source"].append(dict(store=store, relative_path=op["destination"]["relative_path"],
                file_format=op["destination"]["file_format"], read_options=file_binding_source(operation_physical_binding(op))["reader_options"]))
        else:
            participants[op["pipeline_role"]].append(dict(store=store, table_name=table, schema=op["requested_schema"],
                logical_id=op["operation_key"].split(":", 1)[1], table_id=participant_id(op)))
    identities = resolve_pipeline_participants(config, workspace, sources=participants["source"], targets=participants["target"],
        context=context, spark_session=spark_session)
    bindings = pipeline_physical_bindings(identities, config=config, workspace_id=workspace)
    if any(bindings[participant_id(op)] != operation_physical_binding(op) for op in operations):
        raise RuntimeError("Governed integrity mismatch: ambiguous physical participants.")
    run_context = MappingProxyType({**runtime, "config": config, "scope_workspace_id": workspace,
        "_pipeline_spark": spark_session, "_pipeline_bindings": bindings})
    selections = {key: {"contract_id": value["contract_id"], "contract_version": value["contract_version"]} for key, value in contracts.items()}
    plan = PipelineExecutionPlan("governed", workspace, row["governed_notebook_id"], str(uuid4()),
        canonical_pipeline_json(identities), canonical_pipeline_json(selections), canonical_pipeline_json(contracts), run_context,
        pipeline_id=pipeline_id, pipeline_version=row["pipeline_version"], promotion_id=row["promotion_id"],
        governed_notebook_id=row["governed_notebook_id"], activated_operations_json=canonical_pipeline_json(operations))
    plan.evidence["promotion"] = deepcopy(row)
    plan.evidence["governance_approval"] = deepcopy(verify_registry_approval(row, context=context, spark_session=spark_session, captured=True)[0])
    activations = read_activations(context=context, spark_session=spark_session)
    plan.evidence["contract_activations"] = [exact_record(activations, **operation_activation_identity(op)) for op in operations]
    plan.evidence["approved_parameters"] = parse_metadata_json(row["parameters_json"], field="parameters_json")
    return plan


def verify_governed_plan(plan, *, spark_session=None):
    """Reverify the captured immutable version, allowing already admitted superseded runs to finish."""
    if not FABRIC_GOVERNED_VALIDATED:
        raise RuntimeError(FABRIC_VALIDATION_PENDING)
    from fabricops_kit.pipeline.shared import PipelineExecutionPlan
    if not isinstance(plan, PipelineExecutionPlan) or not plan.promotion_id or not plan.evidence.get("promotion"):
        raise RuntimeError("Governed managed operation has no captured Pipeline Promotion.")
    rows = read_registry(context=plan.runtime_context, spark_session=spark_session)
    row = exact_record(rows, execution_workspace_id=plan.workspace_id, pipeline_id=plan.pipeline_id,
        pipeline_version=plan.pipeline_version, promotion_id=plan.promotion_id, governed_notebook_id=plan.notebook_id)
    retained = plan.evidence["promotion"]
    if row["status"] not in {"active", "superseded"} or any(row.get(key) != value for key, value in retained.items() if key != "status"):
        raise RuntimeError("Governed captured immutable approval changed or was retired.")
    verify_promotion_integrity(row, context=plan.runtime_context, spark_session=spark_session, captured=True)
    for activation in plan.evidence["contract_activations"]:
        check_contract_agreement(activation, execution_workspace_id=plan.workspace_id, context=plan.runtime_context, spark_session=spark_session)
    contracts = json.loads(plan.contracts_json)
    if contracts:
        rows = metadata_records("METADATA_DATA_CONTRACT", context=plan.runtime_context, spark_session=spark_session)
        for contract in contracts.values():
            digest = hashlib.sha256(contract["contract_payload_json"].encode()).hexdigest()
            _contract_from_rows({**contract, "payload_sha256": digest}, rows)


def restore_promoted_notebook(pipeline_id, *, workspace_id, expected_active_version, approval_id,
                              context, spark_session=None):
    """Preserve the changed copy, restore the exact active archive, and verify saved readback."""
    import base64
    approval = authoritative_approval(approval_id, context=context, spark_session=spark_session)
    package = validate_submission(approval["package_json"])
    manifest = migrate_asset_references(package["manifest"])
    if approval["decision_kind"] != "restore":
        raise ValueError("A separate exact Governance restoration authorization is required.")
    row = exact_record(read_registry(context=context, spark_session=spark_session), execution_workspace_id=workspace_id,
        pipeline_id=pipeline_id, pipeline_version=expected_active_version, status="active")
    verify_registry_approval(row, context=context, spark_session=spark_session, captured=True)
    if (manifest["retained_promotion_id"] != row["promotion_id"] or manifest["retained_version"] != row["pipeline_version"] or
            manifest["execution_workspace_id"] != workspace_id or
            any(row[key] != manifest[key] for key in ("snapshot_sha256", "source_snapshot_sha256", "executable_sha256")) or
            activation_operations(row["operations_json"]) != manifest["operations"] or
            parse_metadata_json(row["parameters_json"], field="parameters_json") != manifest["parameters"]):
        raise ValueError("Restoration authorization does not cover this exact active deployment.")
    spark = get_spark_session(spark_session, context=context)
    try:
        raw = snapshot_file(row["snapshot_uri"], spark_session=spark)
        source = snapshot_file(row["source_snapshot_uri"], spark_session=spark)
    except Exception as exc:
        raise RuntimeError("Governed notebook archive is missing or unreadable; restore the exact retained files before retrying.") from exc
    if (hashlib.sha256(raw).hexdigest() != row["snapshot_sha256"]
            or hashlib.sha256(source).hexdigest() != row["source_snapshot_sha256"]
            or notebook_executable_digest(raw) != row["executable_sha256"]):
        raise RuntimeError("Cannot restore a missing or corrupt archived snapshot.")
    operations = activation_operations(row["operations_json"])
    if resolve_promoted_operations(operations, context=context, spark_session=spark) != operations:
        raise RuntimeError("Resolve destination configuration drift before exact restoration.")
    review_submission_policy(package, context=context, spark_session=spark)
    client = FabricNotebookClient()
    changed = client.definition(workspace_id, row["governed_notebook_id"])
    uri = row["snapshot_uri"].rsplit("/", 1)[0] + "/repairs/" + approval_id + ".modified.ipynb"
    receipt_uri = uri.removesuffix(".modified.ipynb") + ".json"
    def exists(location):
        path = spark._jvm.org.apache.hadoop.fs.Path(location)
        return path.getFileSystem(spark._jsc.hadoopConfiguration()).exists(path)
    if exists(receipt_uri):
        receipt = _strict_package_json(snapshot_file(receipt_uri, spark_session=spark))
        if (receipt["restoration_approval_id"] != approval_id or receipt["promotion_id"] != row["promotion_id"] or
                receipt["pipeline_version"] != row["pipeline_version"] or receipt["snapshot_sha256"] != row["snapshot_sha256"]):
            raise ValueError("Restoration receipt differs from the authorized implementation.")
        if notebook_executable_digest(changed) != notebook_executable_digest(raw):
            raise ValueError("Restoration authorization was already used; request a fresh decision for new modifications.")
        verify_promotion_integrity(row, context=context, spark_session=spark, captured=True)
        return receipt
    if exists(uri):
        preserved = snapshot_file(uri, spark_session=spark)
        if changed not in (preserved, raw):
            raise ValueError("Notebook changed after recovery staging; request a fresh restoration decision.")
    else:
        snapshot_file(uri, spark_session=spark, content=changed)
    # An intervening promotion cancels repair before updating any physical notebook.
    exact_record(read_registry(context=context, spark_session=spark), execution_workspace_id=workspace_id,
        pipeline_id=pipeline_id, pipeline_version=expected_active_version, status="active")
    authoritative_approval(approval_id, context=context, spark_session=spark)
    verify_registry_approval(row, context=context, spark_session=spark, captured=True)
    client.update(workspace_id, row["governed_notebook_id"], raw)
    actual = client.definition(workspace_id, row["governed_notebook_id"])
    if actual != raw or notebook_executable_digest(actual) != row["executable_sha256"]:
        raise RuntimeError("Restoration readback failed; Governed remains blocked by integrity mismatch.")
    verify_promotion_integrity(row, context=context, spark_session=spark, captured=True)
    _, _, runtime = resolve_fabric_context(context=context)
    audit = build_runtime_audit_fields(config=runtime["config"], active_workspace_id=workspace_id, runtime_context=runtime)
    receipt = {"restoration_approval_id": approval_id, "promotion_id": row["promotion_id"], "pipeline_version": row["pipeline_version"],
        "preserved_copy_uri": uri, "receipt_uri": receipt_uri, "snapshot_sha256": row["snapshot_sha256"],
        "restored_by": audit["_committed_by"], "restored_at": datetime.now(UTC).isoformat(),
        "ready": FABRIC_GOVERNED_VALIDATED, "blocking_reason": None if FABRIC_GOVERNED_VALIDATED else FABRIC_VALIDATION_PENDING}
    snapshot_file(receipt_uri, spark_session=spark, content=canonical_pipeline_json(receipt).encode())
    return receipt


def resolve_active_consumer_contract(config, active_workspace_id, table_id, *, spark_session=None, destination=None):
    """Require one approved physical consumer binding and its exact effective Agreement."""
    from fabricops_kit.pipeline.shared import resolve_catalogue_table_identity, pipeline_physical_bindings
    context = {"config": config, "scope_workspace_id": active_workspace_id}
    if destination is None:
        identity = resolve_catalogue_table_identity(config, active_workspace_id, table_id, context=context, spark_session=spark_session)
        destination = pipeline_physical_bindings({table_id: identity}, config=config, workspace_id=active_workspace_id)[table_id]
    physical = normalized_destination(destination)
    activation = exact_record(read_activations(context=context, spark_session=spark_session),
        asset_workspace_id=destination["asset_workspace_id"], table_id=table_id, asset_type="TABLE")
    if normalized_destination(migrate_asset_references(parse_metadata_json(activation["destination_json"], field="destination_json"))) != physical:
        raise ValueError("Consumer physical binding differs from the activated Contract; review the configured table before provisioning.")
    contract = resolve_activation_contract(activation, context=context, spark_session=spark_session)
    check_contract_agreement(activation, execution_workspace_id=active_workspace_id, context=context, spark_session=spark_session)
    if not activation.get("agreement_id"):
        raise ValueError("Consumer provisioning requires an effective Governance-owned Agreement–Contract association.")
    return {**contract, "agreement_id": activation["agreement_id"], "agreement_version": activation["agreement_version"]}


def persist_engineering_dry_run(plan, *, spark_session=None):
    """Retain serializable Engineering test claims before the notebook session ends.

    The saved definition is captured at plan creation. Export separately verifies
    it still equals the current saved source; neither record attests kernel code.
    """
    import base64
    from uuid import NAMESPACE_URL, uuid5
    raw = plan.evidence.get("notebook_snapshot")
    if raw is None:
        raise RuntimeError("Dry Run has no saved definition; portable submission is unavailable.")
    from fabricops_kit.config.metadata_schemas import decode_metadata_row
    run = decode_metadata_row("METADATA_PIPELINE_RUN", plan.evidence["final_result"])
    record = dict(format_version=2, submission_id=str(uuid5(NAMESPACE_URL, "fabricops:dry-run:" + plan.plan_id)),
        pipeline_id=plan.pipeline_id, source_workspace_id=plan.workspace_id, source_notebook_id=plan.notebook_id,
        source_notebook_base64=base64.b64encode(raw).decode(), source_snapshot_sha256=hashlib.sha256(raw).hexdigest(),
        executable_sha256=notebook_executable_digest(raw), dry_run=run, contracts=json.loads(plan.contracts_json),
        operations=[{**operation_configuration(op),
            "requested_schema": plan.evidence["operations"][op["operation_key"]]["requested_schema"]} for op in run["operations"]],
        parameters=plan.evidence["pipeline_parameters"],
        created_by=plan.runtime_context.get("user_id") or plan.runtime_context.get("user_name"),
        created_at=run["completed_at"])
    if not record["created_by"]:
        raise ValueError("Persistent Dry Run evidence requires a signed-in creator identity.")
    record["manifest_sha256"] = manifest_digest(record)
    uri = metadata_path(REGISTRY_TABLE, context=plan.runtime_context).split("/Tables/", 1)[0]
    uri += "/Files/fabricops/engineering/dry_runs/" + record["submission_id"] + ".json"
    spark = get_spark_session(spark_session, context=plan.runtime_context)
    path = spark._jvm.org.apache.hadoop.fs.Path(uri)
    exists = path.getFileSystem(spark._jsc.hadoopConfiguration()).exists(path)
    content = canonical_pipeline_json(record).encode()
    if snapshot_file(uri, spark_session=spark, content=None if exists else content) != content:
        raise RuntimeError("Persisted Engineering Dry Run identity changed content.")
    return uri


def display_pipeline_handoff(*, pipeline_id=None, dry_run=None, context=None):
    """Display Finalize's Engineering submission, deployment and recovery controls.

    Persist a completed Dry Run package before rendering. Repeated finalization
    reuses that package; only explicit deployment/recovery actions mutate notebooks.
    """
    import html
    from fabricops_kit.widgets import shared as widget_shared

    package = None
    if dry_run is not None:
        package = dry_run.plan.evidence.get("submission_package")
        if package is None:
            _, workspace, _ = resolve_fabric_context(context=context)
            package = export_pipeline_submission(dry_run, destination_workspace_id=workspace,
                context=context, spark_session=dry_run.spark)
            dry_run.plan.evidence["submission_package"] = package
        print("Dry Run submission saved. Governance can select it directly in widget_activate_pipeline().")
        print("After approval, refresh these controls; deploy explicitly, then update your schedule target.")
    startup = widget_shared.WidgetStartup("Engineering deployment", tone="engineering", reserved_height="560px")
    config, workspace, runtime = resolve_fabric_context(context=context)
    routed = {**runtime, "config": config, "scope_workspace_id": workspace}
    spark = get_spark_session(context=runtime)
    widgets = widget_shared.require_ipywidgets()
    if pipeline_id is None and dry_run is not None:
        pipeline_id = dry_run.plan.pipeline_id
    approval = widgets.Dropdown(options=[], layout=widgets.Layout(width="100%"))
    retained = widgets.Dropdown(options=[], layout=widgets.Layout(width="100%"))
    intent = widgets.Dropdown(options=[("Rollback through a new version", "rollback"), ("Restore the active notebook", "restore")], layout=widgets.Layout(width="100%"))
    retained_button = widgets.Button(description="Submit recovery request")
    review_button = widgets.Button(description="Review approved deployment")
    refresh_button = widgets.Button(description="Refresh approvals")
    deploy_button = widgets.Button(description="Deploy approved notebook", button_style="primary", disabled=True)
    confirm = widgets.Checkbox(description="Deploy this exact approved notebook in this workspace", indent=False)
    report, submission_status = widgets.HTML(), widgets.HTML()
    state = {"package": None, "approval_id": None, "result": None}
    def invalidate(_event=None):
        state["approval_id"] = None
        confirm.value = False
        deploy_button.disabled = True
    def refresh():
        rows = read_approvals(context=routed, spark_session=spark)
        options = []
        for row in rows:
            if row["status"] != "approved" or row["execution_workspace_id"] != workspace or pipeline_id and row["pipeline_id"] != pipeline_id:
                continue
            try:
                authoritative_approval(row["approval_id"], context=routed, spark_session=spark)
            except ValueError:
                continue
            options.append((f'{row["pipeline_id"]} / {row["submission_id"]} · {row["decision_kind"]}', row["approval_id"]))
        approval.options = [("Select a Governance approval", None)] + options
        records = [row for row in read_registry(context=routed, spark_session=spark)
            if row["execution_workspace_id"] == workspace and (not pipeline_id or row["pipeline_id"] == pipeline_id)]
        retained.options = [(f'{row["pipeline_id"]} v{row["pipeline_version"]} · {row["status"]}', row["promotion_id"]) for row in records]
        retained_button.disabled = not records
        invalidate()
        return rows
    def show_package(package):
        state["package"] = package
        identity = html.escape(package["manifest"]["submission_id"])
        submission_status.value = f"<p>Submission <code>{identity}</code> saved in the Metadata Lakehouse. Governance can select it in Pipeline activation. No download or file transfer is needed.</p>"
        return package
    def export_recovery():
        return show_package(export_retained_submission(retained.value, intent=intent.value, context=routed, spark_session=spark))
    def review():
        result = authoritative_approval(approval.value, context=routed, spark_session=spark)
        if result["execution_workspace_id"] != workspace:
            raise ValueError("Select an approval for this Engineering workspace.")
        state["approval_id"] = result["approval_id"]
        state["result"] = None
        confirm.value = False
        report.value = "<pre style='white-space:pre-wrap;max-height:480px;overflow:auto'>" + html.escape(json.dumps(result, indent=2, default=str)) + "</pre>"
        return result
    def deploy():
        if not confirm.value or state["approval_id"] != approval.value or state["approval_id"] is None:
            raise ValueError("Review and explicitly confirm an authoritative Governance approval first.")
        result = deploy_approved_submission(state["approval_id"], context=routed, spark_session=spark)
        state["result"] = result
        deploy_button.disabled = True
        report.value += "<p>Approved operation completed. Governed execution remains gated pending signed-in Fabric acceptance. Update engineer-owned schedule targets explicitly.</p>"
        return result
    def run(action, button):
        button.disabled = True
        try:
            action()
        except Exception as exc:
            report.value += "<p role='alert'>" + html.escape(str(exc)) + "</p>"
        finally:
            button.disabled = False
            deploy_button.disabled = not confirm.value or state["approval_id"] is None or state["result"] is not None
    approval.observe(invalidate, names="value")
    confirm.observe(lambda _event: setattr(deploy_button, "disabled", not confirm.value or state["approval_id"] is None or state["result"] is not None), names="value")
    for button, action in ((retained_button, export_recovery), (review_button, review), (refresh_button, refresh), (deploy_button, deploy)):
        button.on_click(lambda _button, action=action, button=button: run(action, button))
    if dry_run is not None:
        show_package(package)
    with startup.phase("metadata_loading", "Loading read-only Governance approvals and retained Engineering deployments…"):
        refresh()
    root = widget_shared.form_page(widgets, title="Pipeline submission and deployment" if dry_run is not None else "Pipeline deployment and recovery", tone="engineering",
        description="Governance reviews saved submissions directly. After approval, refresh and deploy the approved snapshot.", children=[
            submission_status,
            widgets.HTML("<label>Retained implementation</label>"), retained,
            widgets.HTML("<label>Recovery operation to request</label>"), intent, retained_button,
            widgets.HTML("<label>Authoritative Governance approval for this workspace</label>"), approval,
            refresh_button, review_button, report, confirm, deploy_button])
    startup.display(root)
    return {"widget": root, "state": state, "controls": {"approval": approval, "retained": retained,
        "intent": intent, "submission": submission_status, "confirm": confirm, "deploy": deploy_button},
        "actions": {"export_retained": export_recovery, "review": review, "deploy": deploy, "refresh": refresh}}
