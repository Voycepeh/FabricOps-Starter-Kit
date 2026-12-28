"""Shared internal IO utilities used by public IO owner files."""

from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
from time import sleep
from typing import Any, Mapping
import re
import json
import tempfile
from uuid import uuid4

from fabricops_kit.config import FabricStore
from fabricops_kit.config.shared import get_store, resolve_fabric_context

DEFAULT_STORE = "Source"


# ---------------------------------------------------------------------------
# Same-file private helpers for shared IO implementation details.
# ---------------------------------------------------------------------------


def _load_pandas() -> Any:
    """Return pandas for Excel/Parquet helpers that need it."""
    return import_module("pandas")


def _join_lakehouse_area_path(store: FabricStore, area: str, relative_path: str) -> str:
    """Return an ABFSS path under a lakehouse area."""
    return f"{store.root.rstrip('/')}/{area.strip('/')}/{relative_path.strip('/')}"


def _build_warehouse_object_name(warehouse_name: str, schema_name: str, table_name: str) -> str:
    """Return the connector warehouse object name."""
    return f"{warehouse_name}.{schema_name}.{table_name}"


def _normalize_table_name(table: str) -> str:
    """Return a safe table identifier."""
    value = str(table or "").strip()
    if not value:
        raise ValueError("table is required.")
    if any(separator in value for separator in ("/", "\\", ".")):
        raise ValueError("table must be a simple table name; pass schema separately and do not use paths or dots.")
    if not re.fullmatch(r"[A-Za-z0-9_]+", value):
        raise ValueError("table must contain only letters, numbers, and underscores.")
    return value


def _normalize_schema_name(schema: str | None) -> str | None:
    """Return a safe schema identifier, or None when omitted."""
    if schema is None:
        return None
    value = str(schema).strip()
    if not value:
        raise ValueError("schema must be a non-empty identifier when provided.")
    if any(separator in value for separator in ("/", "\\", ".")):
        raise ValueError("schema must be a simple schema name; do not use paths or dots.")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value):
        raise ValueError(
            "schema must contain only letters, numbers, and underscores, and must not start with a number."
        )
    return value


def _validate_lakehouse_store(configured_store: FabricStore, active_workspace_id: str, store: str) -> None:
    """Validate that a resolved store is a lakehouse."""
    if configured_store.kind != "lakehouse":
        raise ValueError(f"Store '{active_workspace_id}/{store}' is not a lakehouse store.")


def _validate_warehouse_store(configured_store: FabricStore, active_workspace_id: str, store: str) -> None:
    """Validate that a resolved store is a warehouse."""
    if configured_store.kind != "warehouse":
        raise ValueError(f"Store '{active_workspace_id}/{store}' is not a warehouse store.")


def _validate_relative_path(relative_path: str) -> str:
    """Return a normalized lakehouse file path fragment."""
    value = str(relative_path or "").strip().lstrip("/")
    if not value:
        raise ValueError("relative_path must be a non-empty string.")
    if value.startswith("Files/"):
        value = value[len("Files/") :]
    return value


def _resolve_lakehouse_schema(store: FabricStore, schema: str | None) -> str | None:
    """Resolve explicit or configured lakehouse schema names."""
    return _normalize_schema_name(schema if schema is not None else (store.schema if store.schema_enabled else None))


def _resolve_lakehouse_table_path(store: FabricStore, table_name: str, schema_name: str | None = None) -> str:
    """Return the physical OneLake Delta table path."""
    table_relative_path = f"{schema_name}/{table_name}" if schema_name else table_name
    return _join_lakehouse_area_path(store, "Tables", table_relative_path)


def _require_fabric_connector() -> Any:
    """Return Fabric connector constants or raise a runtime-specific error."""
    try:
        import com.microsoft.spark.fabric  # noqa: F401
        from com.microsoft.spark.fabric.Constants import Constants
    except Exception as exc:
        raise RuntimeError(
            "This function must run inside Microsoft Fabric Spark with com.microsoft.spark.fabric available."
        ) from exc
    return Constants


# ---------------------------------------------------------------------------
# Architecture-visible shared IO helpers used by public IO owner files.
# ---------------------------------------------------------------------------


def get_spark_session(spark_session=None, *, dataframe=None, context=None):
    """Reuse the operation's session, active PySpark, or Fabric notebook session.

    DataFrame ownership takes priority over internal injection and the current
    execution context. No session is created or cached. Explicit sessions and
    private context keys are reserved for implementation code and tests.
    """
    dataframe_session = getattr(dataframe, "sparkSession", None) if dataframe is not None else None
    if dataframe_session is not None:
        return dataframe_session
    if spark_session is not None:
        return spark_session
    for key in ("_spark_session", "_pipeline_spark"):
        candidate = (context or {}).get(key)
        if candidate is not None:
            return candidate

    try:
        spark_session_type = getattr(import_module("pyspark.sql"), "SparkSession")
        active_session = spark_session_type.getActiveSession()
    except (ImportError, AttributeError):
        active_session = None
    if active_session is not None:
        return active_session

    try:
        shell = import_module("IPython").get_ipython()
    except (ImportError, AttributeError):
        shell = None
    notebook_session = getattr(shell, "user_ns", {}).get("spark")
    if notebook_session is not None and callable(getattr(notebook_session, "sql", None)) and hasattr(notebook_session, "conf"):
        return notebook_session

    raise RuntimeError(
        "No active Spark session was found in PySpark or the Fabric notebook namespace. "
        "Run this Spark-dependent operation in a notebook with a running Spark session."
    )


def resolve_store(
    store: str, expected_kind: str, *, context: dict[str, Any] | None = None
) -> tuple[FabricStore, str]:
    """Resolve and validate a configured FabricStore."""
    config, active_workspace_id, _context = resolve_fabric_context(context=context)
    configured_store = get_store(config, active_workspace_id, store)
    if expected_kind == "lakehouse":
        _validate_lakehouse_store(configured_store, active_workspace_id, store)
    elif expected_kind == "warehouse":
        _validate_warehouse_store(configured_store, active_workspace_id, store)
    else:
        raise ValueError("expected_kind must be one of: lakehouse, warehouse.")
    return configured_store, active_workspace_id


def resolve_configured_file_path(
    store: str, relative_path: str, *, context: dict[str, Any] | None = None
) -> tuple[FabricStore, str, str]:
    """Resolve a logical store key and relative file path through Fabric config."""
    configured_store, _env = resolve_store(store, "lakehouse", context=context)
    normalized_relative_path, path = resolve_lakehouse_file_location(configured_store, relative_path)
    return configured_store, normalized_relative_path, path


def resolve_configured_lakehouse_table(
    store: str, table_name: str, schema: str | None, *, context: dict[str, Any] | None = None
) -> tuple[FabricStore, str, str | None, str]:
    """Resolve a logical store key and table through configured lakehouse metadata."""
    config, active_workspace_id, resolved_context = resolve_fabric_context(context=context)
    configured_store, _env = resolve_store(store, "lakehouse", context=resolved_context)
    if store == "Metadata":
        from fabricops_kit.config.metadata_schemas import METADATA_TABLE_OWNERSHIP, metadata_table_physical_schema

        if table_name in METADATA_TABLE_OWNERSHIP:
            schema = metadata_table_physical_schema(config, table_name)
    table_value, schema_value, path = resolve_lakehouse_table_location(configured_store, table_name, schema)
    return configured_store, table_value, schema_value, path


def resolve_configured_warehouse_table(
    store: str, schema: str, table_name: str, *, context: dict[str, Any] | None = None
) -> tuple[FabricStore, str, str, str]:
    """Resolve a logical store key and table through configured warehouse metadata."""
    configured_store, _env = resolve_store(store, "warehouse", context=context)
    schema_value, table_value, object_name = resolve_warehouse_table_location(
        configured_store, schema, table_name, warehouse_name=configured_store.key
    )
    return configured_store, schema_value, table_value, object_name


def resolve_configured_warehouse_query_store(store: str, *, context: dict[str, Any] | None = None) -> FabricStore:
    """Resolve a logical store key for Fabric warehouse query execution."""
    configured_store, _env = resolve_store(store, "warehouse", context=context)
    return configured_store


def resolve_lakehouse_table_location(
    store: FabricStore, table_name: str, schema: str | None
) -> tuple[str, str | None, str]:
    """Resolve a Lakehouse table to normalized table, schema, and ABFSS path."""
    table_value = _normalize_table_name(table_name)
    schema_value = _resolve_lakehouse_schema(store, schema)
    return table_value, schema_value, _resolve_lakehouse_table_path(store, table_value, schema_value)


def resolve_lakehouse_file_location(store: FabricStore, relative_path: str) -> tuple[str, str]:
    """Resolve a Lakehouse Files path to normalized relative and ABFSS paths."""
    normalized_relative_path = _validate_relative_path(relative_path)
    return normalized_relative_path, resolve_lakehouse_file_path(store, normalized_relative_path)


def resolve_lakehouse_file_path(store: FabricStore, relative_path: str) -> str:
    """Resolve a normalized Lakehouse Files relative path to an ABFSS path."""
    normalized_relative_path = _validate_relative_path(relative_path)
    return _join_lakehouse_area_path(store, "Files", normalized_relative_path)


def resolve_warehouse_name(store: FabricStore, fallback_name: str) -> str:
    """Return the physical SQL database name, retaining the legacy alias fallback."""
    return getattr(store, "name", None) or fallback_name


def resolve_warehouse_table_location(
    store: FabricStore, schema: str, table_name: str, *, warehouse_name: str
) -> tuple[str, str, str]:
    """Resolve a Warehouse table to normalized schema, table, and connector target."""
    schema_value = _normalize_schema_name(schema)
    table_value = _normalize_table_name(table_name)
    return schema_value, table_value, _build_warehouse_object_name(resolve_warehouse_name(store, warehouse_name), schema_value, table_value)


def normalize_write_mode(mode: str) -> str:
    """Return a supported Spark write mode."""
    value = str(mode or "").lower().strip()
    if value not in {"append", "overwrite", "errorifexists", "ignore"}:
        raise ValueError("mode must be one of append, overwrite, errorifexists, ignore.")
    return value


def validate_dataframe_writer(df) -> None:
    """Validate that an object exposes the Spark DataFrame write contract."""
    if not hasattr(df, "write"):
        raise ValueError("df must be a Spark DataFrame-like object with a write attribute.")


def validate_select_query(query: str) -> str:
    """Accept one SELECT/CTE, rejecting mutation tokens outside quoted values."""
    from sqlglot import Dialect, errors
    from sqlglot.tokens import TokenType

    sql = str(query or "").strip()
    if not sql:
        raise ValueError("query must be a non-empty SQL SELECT statement.")
    try:
        tokens = Dialect.get_or_raise("tsql").tokenize(sql)
    except errors.TokenError as exc:
        raise ValueError("query must be a valid read-only SQL SELECT statement.") from exc
    if tokens and tokens[-1].token_type == TokenType.SEMICOLON:
        tokens.pop()
    if not tokens or tokens[0].token_type not in {TokenType.SELECT, TokenType.WITH}:
        raise ValueError("query must be one SELECT statement or a CTE ending in SELECT.")
    forbidden = {
        "INSERT", "UPDATE", "DELETE", "MERGE", "INTO", "EXEC", "EXECUTE", "CREATE", "ALTER", "DROP",
        "TRUNCATE", "GRANT", "DENY", "REVOKE", "BACKUP", "RESTORE", "DBCC", "KILL",
        "DECLARE", "SET", "BEGIN", "COMMIT", "ROLLBACK", "WAITFOR", "NEXT VALUE FOR",
    }
    quoted = {TokenType.STRING, TokenType.NATIONAL_STRING, TokenType.IDENTIFIER}
    # Fabric read-only syntax includes OPENROWSET(BULK ...) and OPTION(USE
    # HINT(...)). Permit these keywords only in their owning call's parentheses.
    calls = []
    previous = ""
    for token in tokens:
        if token.token_type == TokenType.L_PAREN:
            calls.append(previous)
        elif token.token_type == TokenType.R_PAREN:
            if calls:
                calls.pop()
        elif token.token_type not in quoted:
            word = token.text.upper()
            if (word == "BULK" and (not calls or calls[-1] != "OPENROWSET")) or (word == "USE" and (not calls or calls[-1] != "OPTION")):
                raise ValueError("query must be one read-only SELECT.")
        previous = token.text.upper()
    words = [word for token in tokens if token.token_type not in quoted for word in token.text.upper().split()]
    if any(token.token_type in {TokenType.SEMICOLON, TokenType.COMMAND} for token in tokens) or forbidden.intersection(words) or "NEXT VALUE FOR" in " ".join(words):
        raise ValueError("query must be one read-only SELECT; mutations and sequence advancement are not supported.")
    depth, selects, set_operand = 0, 0, False
    for token in tokens:
        kind = token.token_type
        if kind == TokenType.L_PAREN:
            if depth == 0:
                set_operand = False
            depth += 1
        elif kind == TokenType.R_PAREN:
            depth -= 1
        elif depth == 0 and kind in {TokenType.UNION, TokenType.INTERSECT, TokenType.EXCEPT}:
            set_operand = True
        elif depth == 0 and kind == TokenType.SELECT:
            if selects and not set_operand:
                raise ValueError("query must contain only one read-only query.")
            selects += 1
            set_operand = False
    if not selects:
        raise ValueError("A CTE must end in a SELECT query.")
    return sql


def read_delta_path(spark_obj, path: str, *, options: dict[str, Any] | None = None):
    """Read a Delta path through Spark."""
    reader = spark_obj.read.format("delta")
    for key, value in (options or {}).items():
        reader = reader.option(key, value)
    return reader.load(path)


def read_csv_path(spark_obj, path: str, *, header: bool, options: dict[str, Any]):
    """Read a CSV path through Spark."""
    reader = spark_obj.read.option("header", header)
    for key, value in options.items():
        reader = reader.option(key, value)
    return reader.csv(path)


def read_json_path(spark_obj, path: str, *, options: dict[str, Any]):
    """Read a JSON path through Spark."""
    reader = spark_obj.read
    for key, value in options.items():
        reader = reader.option(key, value)
    return reader.json(path)


def repartition_dataframe_for_write(df, repartition_by):
    """Return ``df`` or a repartitioned DataFrame for a write operation."""
    count, columns = split_repartition(repartition_by)
    if not columns:
        return df if count is None else df.repartition(count)
    available = getattr(df, "columns", None)
    if available:
        missing = [column for column in columns if column not in available]
        if missing:
            raise ValueError(f"repartition_by column(s) do not exist in df: {', '.join(missing)}.")
    return df.repartition(count, *columns) if count is not None else df.repartition(*columns)


def split_repartition(repartition_by):
    """Separate the Spark count from column names for execution and Run records."""
    if repartition_by is None:
        return None, []
    if isinstance(repartition_by, bool):
        raise ValueError(
            "repartition_by must be a positive integer, column name, or non-empty list/tuple of column names."
        )
    if isinstance(repartition_by, int):
        if repartition_by <= 0:
            raise ValueError("repartition_by integer partition count must be greater than zero.")
        return repartition_by, []
    partition_count = None
    if isinstance(repartition_by, str):
        columns = [repartition_by]
    elif isinstance(repartition_by, (list, tuple)):
        if not repartition_by:
            raise ValueError("repartition_by column list or tuple must not be empty.")
        values = list(repartition_by)
        if isinstance(values[0], bool):
            raise ValueError("repartition_by partition count must be a positive integer when supplied.")
        if isinstance(values[0], int):
            partition_count = values.pop(0)
            if partition_count <= 0:
                raise ValueError("repartition_by integer partition count must be greater than zero.")
            if not values:
                return partition_count, []
        if not all(isinstance(column, str) for column in values):
            raise ValueError(
                "repartition_by list or tuple values must be column names, optionally preceded by a positive integer."
            )
        columns = values
    else:
        raise ValueError(
            "repartition_by must be a positive integer, column name, or non-empty list/tuple of column names."
        )

    normalized_columns = [column.strip() for column in columns]
    if any(not column for column in normalized_columns):
        raise ValueError("repartition_by column names must be non-empty strings.")
    return partition_count, normalized_columns


def retry_delta_metadata(action):
    """Retry only confirmed, aborted Delta metadata concurrency transactions.

    Each attempt must construct a fresh transaction from the same intended
    metadata input, or re-read and revalidate a conditional Governance mutation.
    Never wrap a business publication, a schema change, or a multi-step workflow.
    Unknown acknowledgements, permission failures and stale approvals propagate.
    """
    import random

    transient = {
        "ConcurrentAppendException", "ConcurrentWriteException",
        "ConcurrentDeleteReadException", "ConcurrentDeleteDeleteException",
        "ConcurrentTransactionException",
    }
    conditions = {
        "DELTA_CONCURRENT_APPEND", "DELTA_CONCURRENT_WRITE", "DELTA_CONCURRENT_DELETE_READ",
        "DELTA_CONCURRENT_DELETE_DELETE", "DELTA_CONCURRENT_TRANSACTION",
    }
    for attempt in range(32):
        try:
            return action()
        except Exception as exc:
            java = getattr(exc, "java_exception", None)
            name = java.getClass().getSimpleName() if java is not None else type(exc).__name__
            # Fabric may surface Delta conflicts as a captured Spark exception
            # with a structured error condition (including a sub-condition).
            condition = None
            getter = getattr(exc, "getCondition", None) or getattr(exc, "getErrorClass", None)
            if callable(getter):
                condition = getter()
            if (name not in transient and str(condition).split(".", 1)[0] not in conditions) or attempt == 31:
                raise
            sleep(random.uniform(0.1, min(8.0, 0.2 * 2 ** attempt)))


def validate_metadata_primary_key(table, frame, *, on_action=None, new_run_id=None):
    """Reject missing, null, blank or duplicate canonical row identities without exposing values."""
    from fabricops_kit.config.metadata_schemas import METADATA_PRIMARY_KEYS

    keys = METADATA_PRIMARY_KEYS[table]
    error = f"{table}: primary key ({', '.join(keys)}) must be non-null, non-blank and unique; existing data is preserved."
    if isinstance(frame, (list, tuple)):
        seen = set()
        for row in frame:
            key = tuple(row.get(name) for name in keys)
            if any(value is None or isinstance(value, str) and not value.strip() for value in key) or key in seen:
                raise ValueError(error)
            seen.add(key)
        return
    from functools import reduce
    from pyspark.sql import functions as F

    if any(name not in frame.columns for name in keys):
        raise ValueError(error)
    invalid = reduce(lambda a, b: a | b,
        (F.col(name).isNull() | (F.trim(F.col(name).cast("string")) == "") for name in keys))
    if on_action is not None:
        on_action("invalid_or_duplicate_key_count")
    # Grouping is already required for uniqueness. Validate the grouped keys in
    # that same action instead of scanning the input once more for invalid keys.
    rejected = invalid | (F.col("count") > 1)
    if new_run_id is not None:
        # The entire pinned key set must be valid AND exclude this new identity.
        # Compare a literal from the same Python record used to build the write.
        rejected = rejected | (F.col("run_id") == F.lit(new_run_id))
    if frame.groupBy(*keys).count().where(rejected).limit(1).count():
        raise ValueError(error)


def validate_metadata_merge(table, source, path, *, on_action=None, spark_session=None):
    """Fence native key-preserving Delta MERGEs with validated inputs and Serializable isolation."""
    spark = spark_session if spark_session is not None else source.sparkSession
    # Read fresh log metadata using the same Delta API as canonical appends.
    # DESCRIBE DETAIL also computes file statistics that this fence never uses.
    if on_action is not None:
        on_action("metadata_reads")
    log = spark._jvm.org.apache.spark.sql.delta.DeltaLog.forTable(spark._jsparkSession, path)
    properties = json.loads(log.startTransaction().metadata().json())["metaData"].get("configuration", {})
    if properties.get("delta.isolationLevel") != "Serializable":
        raise ValueError(f"{table}: primary key enforcement requires Serializable isolation; run setup_metadata_tables().")
    validate_metadata_primary_key(table, source, on_action=on_action)
    validate_metadata_primary_key(table, spark.read.format("delta").load(path), on_action=on_action)


def _commit_metadata_files(spark, txn, proposed, actions, mode, options, on_action):
    """Commit the proposed files and return only the acknowledged Delta result."""
    from py4j.protocol import Py4JError

    jvm = spark._jvm
    delta = jvm.org.apache.spark.sql.delta
    if on_action is not None:
        on_action("delta_write_files")
    added = txn.writeFiles(proposed._jdf)
    for index in range(added.size()):
        actions.add(added.apply(index))
    option = jvm.scala.Option
    if "txnAppId" in options:
        actions.add(delta.actions.SetTransaction(str(options["txnAppId"]), int(options["txnVersion"]),
            option.apply(jvm.java.lang.System.currentTimeMillis())))
    seq = jvm.scala.collection.JavaConverters.asScalaBufferConverter(actions).asScala().toSeq()
    args = (jvm.org.apache.spark.sql.SaveMode.Append if mode == "append" else jvm.org.apache.spark.sql.SaveMode.Overwrite,
            option.empty(), option.empty(), option.apply(str(options["userMetadata"])) if "userMetadata" in options else option.empty())
    try:
        operation = delta.DeltaOperations.Write(*args, option.empty(), option.empty(), option.empty())
    except Py4JError as exc:
        if "Constructor org.apache.spark.sql.delta.DeltaOperations$Write" not in str(exc) or "does not exist" not in str(exc):
            raise
        operation = delta.DeltaOperations.Write(*args)
    version = txn.commit(seq, operation)
    if on_action is not None:
        on_action("acknowledged_commits")
    return version, added


@dataclass(frozen=True, repr=False)
class _RunFile:
    """Private provenance of one key-validated, single-record Delta write."""

    path: str
    table_id: str
    version: int
    added: Any
    physical: dict


def _run_file(txn, path, version, added, record):
    """Only track consecutive singleton writes on plain, unpartitioned Delta.

    Writer protocol 3 includes setup's required-key CHECK constraint. Higher
    versions can have change data feeds, column mapping or deletion vectors.
    """
    try:
        if type(version) is not int or version != txn.readVersion() + 1 or added.size() != 1:
            return None
        metadata = txn.metadata()
        table_id = metadata.id()
        if (not isinstance(table_id, str) or not table_id or not metadata.partitionColumns().isEmpty()
                or txn.snapshot().protocol().minWriterVersion() > 3):
            return None
        action = added.apply(0)
        if json.loads(action.stats()).get("numRecords") != 1:
            return None
        return _RunFile(path, table_id, version, action, dict(record))
    except Exception:
        # Missing optional stats/protocol APIs must never turn an acknowledged
        # commit into a second write. The caller still confirms the entire row.
        return None


def committed_run_frame(spark, candidate: _RunFile):
    """Read the acknowledged AddFile through Delta only at its exact committed head.

    The transaction validated every key and published a single row. Verify the
    file against the persisted commit, never against the staged file alone.
    Missing evidence or unavailable Delta internals require a normal lookup.
    """
    from pyspark.sql import DataFrame

    try:
        jvm = spark._jvm
        log = jvm.org.apache.spark.sql.delta.DeltaLog.forTable(spark._jsparkSession, candidate.path)
        txn = log.startTransaction()
        if txn.readVersion() != candidate.version or txn.metadata().id() != candidate.table_id:
            return None
        # Delta exposes either the data-loss flag or the optional catalog table
        # as the second argument. Only the current commit is needed.
        second = getattr(log, "getChanges$default$2")()
        changes = (log.getChanges(candidate.version, True) if isinstance(second, bool)
                   else log.getChanges(candidate.version, second, True))
        entry = changes.next()
        if entry._1() != candidate.version:
            return None
        actions = entry._2()
        adds = [action for i in range(actions.size())
                if (action := actions.apply(i)).getClass().getSimpleName() == "AddFile"]
        if len(adds) != 1:
            return None
        committed = json.loads(adds[0].json())["add"]
        written = json.loads(candidate.added.json())["add"]
        # Delta may decode an omitted tags map as {}. Preserve all nonempty
        # tags and compare every other persisted action field exactly.
        for action in (committed, written):
            if action.get("tags") in (None, {}):
                action.pop("tags", None)
        if committed != written:
            return None
        files = jvm.scala.collection.JavaConverters.asScalaBufferConverter(adds).asScala().toSeq()
        frame = log.createDataFrame(txn.snapshot(), files, False, jvm.scala.Option.empty())
        return DataFrame(frame, spark)
    except Exception:
        # Only building this optional read plan may fall back. Collection and
        # content verification run outside this block and keep normal recovery.
        return None


def replace_confirmed_run_file(spark, path, previous, expected, record, schema, on_action) -> tuple[bool, _RunFile | None]:
    """Return (committed, next candidate). Only a pre-write miss permits MERGE.

    The previous transaction established global uniqueness. Its own one-row
    AddFile and byte-exact confirmation bind the old row to an immutable version.
    Register the whole table for Serializable conflict detection before writing.
    """
    if (path != previous.path or previous.physical != expected or record["run_id"] != expected["run_id"]
            or expected["completed_at"] is not None or expected["status"] != "incomplete"):
        return False, None
    delta = spark._jvm.org.apache.spark.sql.delta
    txn = delta.DeltaLog.forTable(spark._jsparkSession, path).startTransaction()
    if txn.readVersion() != previous.version or txn.metadata().id() != previous.table_id:
        return False, None
    properties = json.loads(txn.metadata().json())["metaData"].get("configuration", {})
    if (properties.get("delta.isolationLevel") != "Serializable"
            or properties.get("delta.appendOnly", "false").lower() != "false"):
        return False, None
    txn.readWholeTable()
    validate_metadata_primary_key("METADATA_PIPELINE_RUN", [record])
    frame = spark.createDataFrame([record], schema).coalesce(1)
    actions = spark._jvm.java.util.ArrayList()
    actions.add(previous.added.remove())
    on_action("delta_attempts")
    version, added = _commit_metadata_files(spark, txn, frame, actions, "overwrite", {}, on_action)
    return True, _run_file(txn, path, version, added, record)


def write_metadata_frame(df, path, table, *, mode="append", partition_by=None, options=None, on_action=None, spark_session=None):
    """Commit canonical keys and row writes in one Serializable Delta transaction.

    Append reads the pinned key set and writes only new files. Upsert is used for
    the small current Steward register. Overwrite validates the full replacement.
    Only confirmed aborted transactions are retried, including a fresh key read.
    A single encoded Pipeline Run dict is validated locally and bound to its
    transaction ID. Its collision check shares the pinned stored-key scan.
    Arbitrary writes outside FabricOps must use the same protocol for uniqueness.
    """
    from delta.tables import DeltaTable
    from fabricops_kit.config.metadata_schemas import METADATA_PRIMARY_KEYS

    options = dict(options or {})
    run_id = None
    if isinstance(df, dict):
        from fabricops_kit.config.metadata_schemas import metadata_table_schema_registry

        if table != "METADATA_PIPELINE_RUN" or mode != "append" or spark_session is None:
            raise ValueError("Only a single Pipeline Run append accepts an encoded record.")
        record = dict(df)
        validate_metadata_primary_key(table, [record])
        run_id = record["run_id"]
        if not isinstance(run_id, str) or options != {"txnAppId": "fabricops-pipeline-run:" + run_id, "txnVersion": 0}:
            raise ValueError("Pipeline Run transaction identity must match the new Run.")
        spark = spark_session
        frame = spark.createDataFrame([record], metadata_table_schema_registry()[table]).coalesce(1)
        owns_cache = False
    else:
        spark = df.sparkSession
        owns_cache = not df.is_cached
        frame = df.persist() if owns_cache else df
    try:
        # The grouped key check consumes every partition of a valid input,
        # materializing the persisted rows (including generated IDs) once.
        if run_id is None and (mode in {"errorifexists", "ignore"} or not DeltaTable.isDeltaTable(spark, path)):
            validate_metadata_primary_key(table, frame, on_action=on_action)
            # A missing-table check cannot authorize a blind append: another
            # writer may create the same table before this write reaches Delta.
            write_delta_path(frame, path, mode="ignore" if mode == "ignore" else "errorifexists",
                partition_by=partition_by, options={**options, "delta.isolationLevel": "Serializable"})
            return
        if mode not in {"append", "overwrite", "upsert"}:
            raise ValueError("Unsupported canonical metadata write mode.")
        # Schema changes belong to setup's explicit upgrade path. Do not silently
        # discard writer options when using the Delta transaction API.
        supported = {"txnAppId", "txnVersion", "userMetadata"}
        if set(options) - supported or partition_by:
            raise ValueError("Existing canonical metadata writes do not support schema, partition or arbitrary writer options; use setup_metadata_tables() for upgrades.")
        if ("txnAppId" in options) != ("txnVersion" in options):
            raise ValueError("Metadata transaction identity requires txnAppId and txnVersion together.")
        def attempt():
            # Only Spark inputs can change after cache invalidation.
            if run_id is None:
                validate_metadata_primary_key(table, frame, on_action=on_action)
            if on_action is not None:
                on_action("delta_attempts")
            jvm = spark._jvm
            delta = jvm.org.apache.spark.sql.delta
            txn = delta.DeltaLog.forTable(spark._jsparkSession, path).startTransaction()
            txn.readWholeTable()
            # Append already records a whole-table read for conflicts.
            # The pinned key scan does not need a driver list of every AddFile.
            files = txn.filterFiles() if mode != "append" else None
            properties = json.loads(txn.metadata().json())["metaData"].get("configuration", {})
            if properties.get("delta.isolationLevel") != "Serializable":
                raise ValueError(f"{table}: run setup_metadata_tables() to enable primary key enforcement.")
            if "txnAppId" in options:
                if "delta.setTransactionRetentionDuration" in properties:
                    raise ValueError("Metadata replay identities require unbounded transaction retention.")
                if int(txn.txnVersion(str(options["txnAppId"]))) >= int(options["txnVersion"]):
                    return
            previous = spark.read.format("delta").option("versionAsOf", int(txn.readVersion())).load(path)
            validate_metadata_primary_key(table, previous, on_action=on_action, new_run_id=run_id)
            keys = list(METADATA_PRIMARY_KEYS[table])
            if mode == "append" and run_id is None:
                if on_action is not None:
                    on_action("existing_key_count")
                if previous.join(frame.select(*keys), keys, "left_semi").limit(1).count():
                    raise ValueError(f"{table}: primary key ({', '.join(keys)}) already exists; no rows were written.")
            from pyspark.sql import functions as F

            fields = {field.name: field for field in previous.schema.fields}
            if any(field.name not in fields or field.dataType != fields[field.name].dataType for field in frame.schema.fields):
                raise ValueError(f"{table}: metadata schema differs; run setup_metadata_tables() before writing.")
            missing = [name for name in previous.columns if name not in frame.columns]
            if mode == "overwrite" and missing:
                raise ValueError(f"{table}: overwrite must retain all existing metadata columns.")
            # Append fills omitted extension fields with NULL. Steward edits retain
            # extension values belonging to the same key instead of erasing them.
            incoming = (frame.join(previous.select(*keys, *missing), keys, "left")
                        if mode == "upsert" and missing else frame)
            incoming = incoming.select(*(F.col(name) if name in incoming.columns else F.lit(None).cast(fields[name].dataType).alias(name)
                                         for name in previous.columns))
            proposed = (previous.join(frame.select(*keys), keys, "left_anti").select(*previous.columns).unionByName(incoming)
                        if mode == "upsert" else incoming)
            actions = jvm.java.util.ArrayList()
            if mode != "append":
                for index in range(files.size()):
                    actions.add(files.apply(index).remove())
            version, added = _commit_metadata_files(spark, txn, proposed, actions, mode, options, on_action)
            if run_id is not None and previous.columns == frame.columns:
                return _run_file(txn, path, version, added, record)
        return retry_delta_metadata(attempt)
    finally:
        if owns_cache:
            frame.unpersist()


def write_delta_path(df, path: str, *, mode: str, partition_by=None, options: dict[str, Any] | None = None) -> None:
    """Write a DataFrame to a Delta path through Spark."""
    writer = df.write.mode(mode).format("delta")
    if partition_by is not None:
        writer = (
            writer.partitionBy(*partition_by)
            if isinstance(partition_by, (list, tuple))
            else writer.partitionBy(partition_by)
        )
    for key, value in (options or {}).items():
        writer = writer.option(key, value)
    writer.save(path)



class DeltaCommitMetrics:
    """Read a tagged commit using bounded Hadoop metadata IO, never Spark jobs.

    Only the latest JSON commit is inspected. Concurrent commits, inaccessible
    logs, exhausted probe budgets, and runtimes without Hadoop access yield no
    measurement. A unique writer option binds metrics to this physical attempt.
    """

    def __init__(self, token=None):
        """Use an atomic publication receipt or create a metrics-only write tag."""
        self.token = token or f"fabricops-metrics:{uuid4()}"

    def read(self, spark, path):
        """Return exact WRITE output rows or None when attribution is unavailable."""
        metrics = self.read_metrics(spark, path, operation="WRITE")
        self.native_metrics = metrics
        return metrics.get("numOutputRows") if metrics is not None else None

    def read_metrics(self, spark, path, *, operation):
        """Return exact native metrics for one attributable WRITE or MERGE commit."""
        reader = None
        try:
            jvm = spark._jvm
            log = jvm.org.apache.hadoop.fs.Path(path.rstrip("/") + "/_delta_log")
            fs = log.getFileSystem(spark._jsc.hadoopConfiguration())
            # Exact path probes avoid Hadoop iterators that eagerly list the
            # entire directory. Checkpoints normally put us close to the head.
            checkpoint = jvm.org.apache.hadoop.fs.Path(path.rstrip("/") + "/_delta_log/_last_checkpoint")
            low = 0
            if fs.exists(checkpoint):
                checkpoint_reader = jvm.java.io.BufferedReader(jvm.java.io.InputStreamReader(fs.open(checkpoint), "UTF-8"))
                try:
                    line = checkpoint_reader.readLine()
                    if line is None or len(line) > 65536:
                        return None
                    version = json.loads(str(line)).get("version")
                    if type(version) is not int or version < 0:
                        return None
                    low = version
                finally:
                    checkpoint_reader.close()
            base = low
            distance = 1
            # At most 16 exponential and 16 binary probes, regardless of log size.
            for _ in range(16):
                high = base + distance
                candidate = jvm.org.apache.hadoop.fs.Path(path.rstrip("/") + f"/_delta_log/{high:020d}.json")
                if not fs.exists(candidate):
                    break
                low = high
                distance *= 2
            else:
                return None
            for _ in range(16):
                if high - low <= 1:
                    break
                middle = (low + high) // 2
                candidate = jvm.org.apache.hadoop.fs.Path(path.rstrip("/") + f"/_delta_log/{middle:020d}.json")
                if fs.exists(candidate):
                    low = middle
                else:
                    high = middle
            else:
                return None
            latest = jvm.org.apache.hadoop.fs.Path(path.rstrip("/") + f"/_delta_log/{low:020d}.json")
            reader = jvm.java.io.BufferedReader(jvm.java.io.InputStreamReader(fs.open(latest), "UTF-8"))
            # commitInfo normally precedes file actions. Bound remote reads.
            for _ in range(64):
                line = reader.readLine()
                if line is None or len(line) > 65536:
                    return None
                info = json.loads(str(line)).get("commitInfo")
                if info is None:
                    continue
                if info.get("userMetadata") != self.token or info.get("operation") != operation:
                    return None
                native = info.get("operationMetrics") or {}
                parsed = {}
                for name, value in native.items():
                    if isinstance(value, bool) or not re.fullmatch(r"[0-9]+", str(value)):
                        continue
                    parsed[str(name)] = int(value)
                required = "numOutputRows" if operation == "WRITE" else "numTargetRowsInserted"
                return parsed if required in parsed else None
        except Exception:
            # Observability must never turn a successful publication into failure.
            return None
        finally:
            if reader is not None:
                try:
                    reader.close()
                except Exception:
                    pass
        return None

def configured_lakehouse_schema(config: Any, active_workspace_id: str, store: str) -> str | None:
    """Return the configured schema for a schema-enabled Lakehouse store."""
    try:
        configured_store = get_store(config, active_workspace_id, store)
    except ValueError:
        return None
    if configured_store.kind != "lakehouse" or not getattr(configured_store, "schema_enabled", False):
        return None
    return _normalize_schema_name(getattr(configured_store, "schema", None))


def read_warehouse_synapsesql(
    spark_obj, store: FabricStore, synapsesql_target: str, *, database_name: str, options: dict[str, Any] | None = None
):
    """Read from Fabric Warehouse through the Spark connector."""
    constants = _require_fabric_connector()
    reader = (
        spark_obj.read.option(constants.WorkspaceId, store.workspace_id)
        .option(constants.DatawarehouseId, store.item_id)
        .option(constants.DatabaseName, resolve_warehouse_name(store, database_name))
    )
    for key, value in (options or {}).items():
        reader = reader.option(key, value)
    return reader.synapsesql(synapsesql_target)


def write_warehouse_synapsesql(
    df, store: FabricStore, synapsesql_target: str, *, mode: str, options: dict[str, Any] | None = None
) -> None:
    """Write to Fabric Warehouse through the Spark connector."""
    constants = _require_fabric_connector()
    writer = (
        df.write.mode(mode)
        .option(constants.WorkspaceId, store.workspace_id)
        .option(constants.DatawarehouseId, store.item_id)
    )
    for key, value in (options or {}).items():
        writer = writer.option(key, value)
    writer.synapsesql(synapsesql_target)


def execute_warehouse_sql(
    spark_obj, store: FabricStore, sql: str, *, database_name: str, options: dict[str, Any] | None = None
) -> list[Any]:
    """Execute a Warehouse T-SQL mutation batch through the configured connector."""
    return read_warehouse_synapsesql(
        spark_obj, store, sql, database_name=database_name, options=options
    ).collect()


def _quoted_warehouse_identifier(value: str) -> str:
    """Return a validated Warehouse identifier quoted for T-SQL."""
    return f"[{_normalize_table_name(value)}]"


def _warehouse_column_list(columns: list[str], *, alias: str | None = None) -> str:
    """Return a safe comma-separated T-SQL column list."""
    prefix = f"{alias}." if alias else ""
    return ", ".join(f"{prefix}{_quoted_warehouse_identifier(column)}" for column in columns)


def _warehouse_null_safe_difference(columns: list[str], left: str, right: str) -> str:
    """Return a null-safe T-SQL difference predicate."""
    if not columns:
        return "1 = 0"
    return " OR ".join(
        f"({left}.{_quoted_warehouse_identifier(column)} <> {right}.{_quoted_warehouse_identifier(column)} "
        f"OR ({left}.{_quoted_warehouse_identifier(column)} IS NULL AND "
        f"{right}.{_quoted_warehouse_identifier(column)} IS NOT NULL) "
        f"OR ({left}.{_quoted_warehouse_identifier(column)} IS NOT NULL AND "
        f"{right}.{_quoted_warehouse_identifier(column)} IS NULL))"
        for column in columns
    )


def _drop_warehouse_stage_best_effort(
    spark_obj,
    store: FabricStore,
    schema_name: str,
    stage_name: str,
    *,
    database_name: str,
    options: dict[str, Any] | None = None,
) -> None:
    """Try to remove a failed run's Warehouse staging table."""
    qstage = f"{_quoted_warehouse_identifier(schema_name)}.{_quoted_warehouse_identifier(stage_name)}"
    sql = f"""IF OBJECT_ID(N'{schema_name}.{stage_name}', N'U') IS NOT NULL DROP TABLE {qstage};
SELECT CAST(1 AS int) AS fabricops_stage_cleanup_attempted;"""
    try:
        execute_warehouse_sql(spark_obj, store, sql, database_name=database_name, options=options)
    except Exception:
        # Cleanup is deliberately secondary: callers must receive the original
        # staging or target-mutation error even when this attempt also fails.
        pass


def execute_warehouse_processing(
    df,
    *,
    schema: str,
    table_name: str,
    store: str,
    processing: Mapping[str, Any],
    context: Mapping[str, Any] | None = None,
    options: dict[str, Any] | None = None,
) -> None:
    """Apply a validated governed SCD definition to a Fabric Warehouse target."""
    from pyspark.sql import functions as F

    from fabricops_kit.pipeline.shared import (
        validated_processing,
        validate_processing_input,
        resolve_scd1_business_columns,
        resolve_scd2_tracked_columns,
        row_hash_expression,
    )

    definition = validated_processing(dict(processing))
    strategy = definition["load_strategy"]
    if strategy not in {"scd1", "scd2"}:
        raise ValueError("Warehouse governed processing requires scd1 or scd2.")
    columns = list(getattr(df, "columns", ()) or ())
    if not columns or len(columns) != len(set(columns)):
        raise ValueError("Incoming Warehouse SCD data must have unique named columns.")
    for column in columns:
        _normalize_table_name(column)
    keys = list(definition["key_columns"])
    missing = sorted(set(keys) - set(columns))
    if missing:
        raise ValueError(f"Incoming Warehouse SCD data is missing key columns: {', '.join(missing)}.")
    validate_processing_input(df, definition)
    tracked: list[str] = []
    if strategy == "scd2":
        required = {definition["effective_column"], "_effective_from", "_effective_to", "_is_current"}
        missing = sorted(required - set(columns))
        if missing:
            raise ValueError(f"Incoming Warehouse SCD2 data is missing required columns: {', '.join(missing)}.")
        tracked = resolve_scd2_tracked_columns(columns, definition)

    configured_store, schema_value, table_value, _object_name = resolve_configured_warehouse_table(
        store, schema, table_name, context=dict(context or {})
    )
    stage_name = f"_fabricops_scd_{uuid4().hex}"
    database_name = resolve_warehouse_name(configured_store, store)
    stage_object = _build_warehouse_object_name(database_name, schema_value, stage_name)

    qschema = _quoted_warehouse_identifier(schema_value)
    qtarget = f"{qschema}.{_quoted_warehouse_identifier(table_value)}"
    qstage = f"{qschema}.{_quoted_warehouse_identifier(stage_name)}"
    join = " AND ".join(
        f"target.{_quoted_warehouse_identifier(key)} = source.{_quoted_warehouse_identifier(key)}" for key in keys
    )
    incoming_columns = _warehouse_column_list(columns)
    source_columns = _warehouse_column_list(columns, alias="source")
    staged_df = df
    hash_stage_column = "_fabricops_unchanged_row_hash"
    auxiliary_hash = strategy == "scd2" and "_row_hash" in columns
    stage_filter = f" AND name <> '{hash_stage_column}'" if auxiliary_hash else ""
    create_columns = incoming_columns if auxiliary_hash else "*"
    if auxiliary_hash:
        from fabricops_kit.config.shared import is_table_not_found_error
        reserved = {hash_stage_column, "_fabricops_stored_effective", "_fabricops_stored_key"}
        if reserved & set(columns):
            raise ValueError("Incoming SCD2 data uses reserved hash preparation columns.")
        effective_name = str(definition["effective_column"])
        try:
            current = read_warehouse_synapsesql(df.sparkSession, configured_store,
                f"SELECT {_warehouse_column_list([*keys, effective_name])} FROM {qtarget} WHERE [_is_current] = 1",
                database_name=database_name)
        except Exception as exc:
            if not is_table_not_found_error(exc):
                raise
            current = None
        if current is None:
            staged_df = df.withColumn(hash_stage_column, F.col("_row_hash"))
        else:
            stored = current.select(*keys, F.col(effective_name).alias("_fabricops_stored_effective"),
                                    F.lit(True).alias("_fabricops_stored_key"))
            joined = df.join(stored, on=keys, how="left")
            unchanged_hash = row_hash_expression(df, values={effective_name: F.col("_fabricops_stored_effective")})
            staged_df = joined.withColumn(hash_stage_column,
                F.when(F.col("_fabricops_stored_key").isNotNull(), unchanged_hash).otherwise(F.col("_row_hash")))
            staged_df = staged_df.select(*columns, hash_stage_column)
    schema_checks = f"""
IF OBJECT_ID(N'{schema_value}.{table_value}', N'U') IS NOT NULL
AND (EXISTS (SELECT name, system_type_id, max_length, precision, scale, is_nullable
            FROM sys.columns WHERE object_id = OBJECT_ID(N'{schema_value}.{table_value}')
            EXCEPT SELECT name, system_type_id, max_length, precision, scale, is_nullable
            FROM sys.columns WHERE object_id = OBJECT_ID(N'{schema_value}.{stage_name}'){stage_filter})
 OR EXISTS (SELECT name, system_type_id, max_length, precision, scale, is_nullable
            FROM sys.columns WHERE object_id = OBJECT_ID(N'{schema_value}.{stage_name}'){stage_filter}
            EXCEPT SELECT name, system_type_id, max_length, precision, scale, is_nullable
            FROM sys.columns WHERE object_id = OBJECT_ID(N'{schema_value}.{table_value}')))
    THROW 50001, 'Warehouse SCD target and incoming schemas are incompatible.', 1;
"""
    if strategy == "scd1":
        business = resolve_scd1_business_columns(columns, keys)
        update_columns = [column for column in columns if column not in keys]
        updates = ", ".join(
            f"target.{_quoted_warehouse_identifier(column)} = source.{_quoted_warehouse_identifier(column)}"
            for column in update_columns
        )
        differences = _warehouse_null_safe_difference(business, "target", "source")
        matched = f"WHEN MATCHED AND ({differences}) THEN UPDATE SET {updates}" if business else ""
        technical = [column for column in update_columns if column not in business]
        technical_updates = ", ".join(
            f"target.{_quoted_warehouse_identifier(column)} = source.{_quoted_warehouse_identifier(column)}"
            for column in technical
        )
        unchanged_update = f"""
    UPDATE target SET {technical_updates}
    FROM {qtarget} target JOIN {qstage} source ON {join}
    WHERE NOT ({differences});
""" if technical and business else ""
        mutation = f"""
IF OBJECT_ID(N'{schema_value}.{table_value}', N'U') IS NULL
BEGIN
    SELECT {create_columns} INTO {qtarget} FROM {qstage};
    SET @rows_inserted = @@ROWCOUNT;
END
ELSE
BEGIN
    DECLARE @actions TABLE ([action] nvarchar(10));
    MERGE {qtarget} AS target
    USING {qstage} AS source ON {join}
    {matched}
    WHEN NOT MATCHED BY TARGET THEN INSERT ({incoming_columns}) VALUES ({source_columns})
    OUTPUT $action INTO @actions;
    SELECT @rows_inserted = COUNT_BIG(CASE WHEN [action] = 'INSERT' THEN 1 END),
           @rows_updated = COUNT_BIG(CASE WHEN [action] = 'UPDATE' THEN 1 END)
    FROM @actions;
{unchanged_update}
END;
"""
    else:
        effective = _quoted_warehouse_identifier(str(definition["effective_column"]))
        changed = _warehouse_null_safe_difference(tracked, "target", "source")
        technical = [column for column in columns if column not in {
            *keys, *tracked, definition["effective_column"], "_effective_from", "_effective_to", "_is_current", "_row_hash"
        }]
        technical_updates = ", ".join(
            f"target.{_quoted_warehouse_identifier(column)} = source.{_quoted_warehouse_identifier(column)}"
            for column in technical
        )
        if auxiliary_hash:
            technical_updates += (", " if technical_updates else "") + f"target.[_row_hash] = source.[{hash_stage_column}]"
        unchanged_update = f"""
    UPDATE target SET {technical_updates}
    FROM {qtarget} target JOIN {qstage} source ON {join}
    WHERE target.[_is_current] = 1 AND NOT ({changed});
""" if technical_updates else ""
        mutation = f"""
IF OBJECT_ID(N'{schema_value}.{table_value}', N'U') IS NULL
BEGIN
    SELECT {create_columns} INTO {qtarget} FROM {qstage};
    SET @rows_inserted = @@ROWCOUNT;
END
ELSE
BEGIN
    IF EXISTS (SELECT 1 FROM {qtarget} GROUP BY {_warehouse_column_list(keys)}
               HAVING SUM(CASE WHEN [_is_current] = 1 THEN 1 ELSE 0 END) > 1)
        THROW 50002, 'SCD2 target contains multiple current records for a business key.', 1;
    IF EXISTS (SELECT 1 FROM {qtarget} target JOIN {qstage} source ON {join}
               WHERE target.[_is_current] = 1 AND (source.{effective} IS NULL OR source.{effective} <= target.[_effective_from]) AND ({changed}))
        THROW 50003, 'Incoming SCD2 effective time moves backwards.', 1;

    UPDATE target SET target.[_effective_to] = source.{effective}, target.[_is_current] = 0
    FROM {qtarget} target JOIN {qstage} source ON {join}
    WHERE target.[_is_current] = 1 AND ({changed});
    SET @versions_expired = @@ROWCOUNT;
{unchanged_update}

    INSERT INTO {qtarget} ({incoming_columns})
    SELECT {source_columns} FROM {qstage} source
    WHERE NOT EXISTS (
        SELECT 1 FROM {qtarget} target WHERE {join} AND target.[_is_current] = 1
          AND NOT ({changed})
    );
    SET @rows_inserted = @@ROWCOUNT;
END;
"""
    sql = f"""SET XACT_ABORT ON;
DECLARE @rows_processed bigint = (SELECT COUNT_BIG(*) FROM {qstage});
DECLARE @rows_inserted bigint = 0;
DECLARE @rows_updated bigint = 0;
DECLARE @versions_expired bigint = 0;
BEGIN TRY
BEGIN TRANSACTION;
{schema_checks}
{mutation}
DROP TABLE {qstage};
COMMIT TRANSACTION;
SELECT @rows_processed AS input_rows,
       @rows_inserted AS rows_inserted,
       @rows_updated AS rows_updated,
       @versions_expired AS versions_expired;
END TRY
BEGIN CATCH
IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
IF OBJECT_ID(N'{schema_value}.{stage_name}', N'U') IS NOT NULL DROP TABLE {qstage};
THROW;
END CATCH;"""
    try:
        write_warehouse_synapsesql(staged_df, configured_store, stage_object, mode="overwrite", options=options)
        result = execute_warehouse_sql(
            df.sparkSession, configured_store, sql,
            database_name=database_name, options=options,
        )
        try:
            row = result[0] if isinstance(result, (list, tuple)) and result else None
            values = row.asDict(recursive=True) if hasattr(row, "asDict") else dict(row) if isinstance(row, Mapping) else {}
            metrics = (context or {}).get("_fabricops_write_metrics")
            if isinstance(metrics, dict) and values:
                processed = int(values["input_rows"])
                inserted = int(values["rows_inserted"])
                if strategy == "scd1":
                    updated = int(values["rows_updated"])
                    if min(processed, inserted, updated, processed - inserted - updated) < 0:
                        raise ValueError("Invalid Warehouse SCD1 transaction metrics.")
                    metrics.update(
                        input_rows=processed,
                        rows_inserted=inserted,
                        rows_updated=updated,
                        rows_unchanged=processed - inserted - updated,
                        rows_committed=inserted + updated,
                        measurement_source="warehouse_transaction",
                    )
                else:
                    expired = int(values["versions_expired"])
                    if min(processed, inserted, expired, processed - inserted) < 0:
                        raise ValueError("Invalid Warehouse SCD2 transaction metrics.")
                    metrics.update(
                        input_rows=processed,
                        versions_inserted=inserted,
                        versions_expired=expired,
                        rows_unchanged=processed - inserted,
                        rows_committed=inserted + expired,
                        measurement_source="warehouse_transaction",
                    )
        except (KeyError, TypeError, ValueError, OverflowError):
            # A successful target transaction remains authoritative when the
            # connector cannot return its optional metrics result set.
            pass
    except Exception:
        _drop_warehouse_stage_best_effort(
            df.sparkSession,
            configured_store,
            schema_value,
            stage_name,
            database_name=database_name,
            options=options,
        )
        raise


def read_excel_file(spark_obj, lakehouse_path: str, *, sheet_name, read_excel_kwargs: dict[str, Any]):
    """Read Excel binary content from Lakehouse Files and return a Spark DataFrame."""
    bin_df = spark_obj.read.format("binaryFile").option("recursiveFileLookup", "false").load(lakehouse_path)
    # Preserve first-match selection without transferring other workbooks.
    workbook = bin_df.select("content").first()
    if workbook is None:
        raise FileNotFoundError(f"No file found at path: {lakehouse_path}")
    content = workbook[0]
    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx")
    temp_file_path = temp_file.name
    try:
        with temp_file:
            temp_file.write(content)
        pandas_df = _load_pandas().read_excel(temp_file_path, sheet_name=sheet_name, **read_excel_kwargs)
    finally:
        from pathlib import Path

        Path(temp_file_path).unlink(missing_ok=True)
    return spark_obj.createDataFrame(pandas_df)


def convert_single_parquet_ns_to_us(local_in_path, local_out_path, verbose=True):
    """Convert one local Parquet file from nanosecond to microsecond timestamps."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    try:
        if verbose:
            print(f"Reading with pyarrow: {local_in_path}")
            print(f"Writing us timestamps to: {local_out_path}")
        pdf = import_module("pandas").read_parquet(local_in_path, engine="pyarrow")
        table = pa.Table.from_pandas(pdf, preserve_index=False)
        pq.write_table(table, local_out_path, coerce_timestamps="us", allow_truncated_timestamps=True)
        if verbose:
            print(f"done: {local_out_path}")
    except Exception as exc:
        print(f"FAILED converting ns to us for file {local_in_path}: {exc}")


def validate_file_write(relative_path, file_format, mode, write_options=None):
    """Validate an exact writable Files destination without reader selectors."""
    from fabricops_kit.data_contract.shared import file_source_identity
    file_source_identity(asset_workspace_id="validation", item_id="validation", relative_path=relative_path,
                         file_format=file_format)
    if file_format not in {"csv", "parquet", "json"}:
        raise ValueError("file_format must be csv, parquet or json.")
    if any(character in relative_path for character in '*?[]{}<>|"#') or any(
            part in {"", ".", ".."} or part.startswith((".", "_")) or part != part.strip() or part.endswith(".") for part in relative_path.split("/")):
        raise ValueError("relative_path must contain exact non-empty folder/file names, without wildcards or traversal.")
    if relative_path.startswith("Files/"):
        raise ValueError("relative_path is relative to Files; omit the Files/ prefix.")
    normalized = str(mode or "").strip().lower()
    if normalized not in {"overwrite", "append_all"}:
        raise ValueError("File write mode must be overwrite or append_all.")
    if normalized != "append_all" and not relative_path.endswith("." + file_format):
        raise ValueError("Export name must end with the selected format extension.")
    if write_options is not None and not isinstance(write_options, dict):
        raise ValueError("write_options must be a dict.")
    options = dict(write_options or {})
    if any(not isinstance(key, str) or not key.strip() for key in options):
        raise ValueError("write_options keys must be non-empty strings.")
    if any(str(key).lower() in {"path", "paths", "mode", "partitionby", "maxrecordsperfile"} for key in options):
        raise ValueError("write_options cannot override destination, mode or output layout.")
    if normalized != "append_all" and file_format in {"csv", "json"}:
        if any(str(value).lower() not in {"none", "uncompressed"} for key, value in options.items() if key.lower() == "compression"):
            raise ValueError("CSV/JSON overwrite exports require uncompressed output; append_all supports dataset compression.")
    if file_format == "json" and any(str(key).lower() == "linesep" and value != "\n" for key, value in options.items()):
        raise ValueError("JSON output requires newline-delimited records.")
    return normalized, options


def lakehouse_file_filesystem(dataframe, path, *, context=None):
    """Use the DataFrame-owned Spark Hadoop filesystem for the configured path."""
    spark = get_spark_session(dataframe=dataframe, context=context)
    location = spark._jvm.org.apache.hadoop.fs.Path(path)
    return location.getFileSystem(spark._jsc.hadoopConfiguration()), location, spark._jvm.org.apache.hadoop.fs.Path


def measure_selected_file_bytes(dataframe):
    """Report a single selected file's logical size without serial status requests.

    Multi-file footprint is unavailable without matching selection metadata.
    This metric does not describe bytes fetched by executors.
    """
    try:
        files = dataframe._jdf.inputFiles()
        if len(files) != 1:
            return {}
        spark = dataframe.sparkSession
        path = spark._jvm.org.apache.hadoop.fs.Path(files[0])
        stat = path.getFileSystem(spark._jsc.hadoopConfiguration()).getFileStatus(path)
        total = int(stat.getLen())
        if not stat.isFile() or not 0 <= total < 2**63:
            return {}
        return {"read_bytes": total, "byte_measurement_source": "hadoop_selected_input_files_v1",
                "byte_measurement_scope": "selected_source_files_stored_bytes"}
    except Exception:
        return {}
