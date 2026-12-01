"""Focused tests for the consolidated profiling API."""

from __future__ import annotations

from tests.helpers import call_with_spark

import importlib
import inspect
import json
from unittest.mock import Mock

import pytest

from fabricops_kit import profile_table
from fabricops_kit.pipeline import shared as presentation
from fabricops_kit.data_contract.shared import assess_sensitivity_profile


def _rows(dataframe):
    return {row["COLUMN_NAME"]: row.asDict() for row in dataframe.collect()}


def test_opt_in_adds_assessment_without_reprofiling(monkeypatch):
    """Keep default profiling independent and reuse its one result when opted in."""
    profiler = importlib.import_module("fabricops_kit.pipeline.profile_table")
    engine = importlib.import_module("fabricops_kit.data_contract.shared")
    profile = {"profile": [{"COLUMN_NAME": "salary", "DATA_TYPE": "decimal(12,2)"}], "profile_scope": "full_table"}
    execute = Mock(side_effect=lambda **_: dict(profile))
    assess = Mock(wraps=engine.assess_sensitivity_profile)
    monkeypatch.setattr(profiler, "execute_table_profile", execute)
    monkeypatch.setattr(engine, "assess_sensitivity_profile", assess)
    display_assessment = Mock()
    monkeypatch.setattr(profiler, "display_sensitivity_assessment", display_assessment)
    source = {"store": "Bronze", "schema": "demo", "table_name": "staff"}
    assert profile_table(**source) == profile
    assess.assert_not_called()
    display_assessment.assert_not_called()
    execute.reset_mock()

    result = profile_table(**source, assess_sensitivity=True,
                           sensitivity_options={"column_definitions": {"salary": {"category": "payroll"}}})
    execute.assert_called_once()
    assess.assert_called_once()
    assert result["profile"] is profile["profile"]
    assert result["sensitivity_assessment"]["classification"] is None
    assert result["sensitivity_assessment"]["human_review_required"]
    assert execute.call_args.kwargs["include_presentation"] is True
    assert execute.call_args.kwargs["verbose"] is False
    display_assessment.assert_called_once_with(result["sensitivity_assessment"])


def test_assessment_presentation_keeps_unknowns_and_escapes_content():
    """Render review and coverage explicitly without leaking statistical values."""
    assessment = {
        "classification": None, "minimum_handling_classification": "Confidential",
        "human_review_required": True, "scope": {"kind": "supplied_dataframe"},
        "columns": [{"column_name": "<script>alert(1)</script>", "classification": None,
                     "human_review_required": True, "MIN_VALUE": "private@example.test"}],
        "limitations": ["unverified_lineage"],
    }
    markup = presentation.sensitivity_presentation(assessment)
    assert "Dataset classification: <strong>Needs review</strong>" in markup
    assert "Use at least Confidential until reviewed" in markup
    assert "Confidential" in markup  # The protective suggestion stays visible without a handling field.
    assert "Needs review" in markup
    assert "Supplied DataFrame" in markup
    assert "unverified lineage" in markup
    assert "&lt;script&gt;" in markup and "<script>" not in markup
    assert "private@example.test" not in markup
    assert "Dataset classification: <strong>Needs review</strong>" in presentation.sensitivity_presentation({})


def test_dataset_reason_counts_classified_columns_without_confusing_handling():
    """Explain inherited classification, keeping precautionary handling separate."""
    assessment = {"classification": "Confidential", "columns": [
        {"column_name": name, "classification": "Confidential"} for name in ("email", "phone", "address")
    ]}
    reasons = " ".join(presentation._sensitivity_reasons(assessment))
    assert "3 columns are assessed as Confidential: email, phone, address" in reasons
    assessment["classification"] = None
    assessment["minimum_handling_classification"] = "Confidential"
    assessment["columns"][0]["classification"] = None
    reasons = " ".join(presentation._sensitivity_reasons(assessment))
    assert "unresolved" in reasons and "email" in reasons
    assert "inherits" not in reasons


def test_dataset_reason_names_only_the_columns_in_a_matched_combination():
    """Explain the actual rule match without inventing an identification claim."""
    assessment = {
        "classification": "Confidential",
        "columns": [
            {"column_name": "staff_number", "category": "institutional_identifier", "classification": "Restricted"},
            {"column_name": "salary_band", "category": "employment_statistics", "classification": "Restricted"},
            {"column_name": "region", "category": "public", "classification": "Unclassified"},
        ],
        "dataset_findings": [{"code": "sensitive_combination", "classification": "Confidential",
                              "categories": ["institutional_identifier", "employment_statistics"]}],
    }
    reasons = " ".join(presentation._sensitivity_reasons(assessment))
    assert "staff_number, salary_band" in reasons
    assert "configured Confidential rule" in reasons
    assert "region" not in reasons
    assert "identifiable person" not in reasons
    assessment["dataset_findings"].append({"code": "identifiable_sensitive_information"})
    assert "identifiable person" in " ".join(presentation._sensitivity_reasons(assessment))


def test_combined_profile_joins_by_exact_column_name_and_preserves_statistics():
    """Long display names cannot mix classifications, and all metrics stay intact."""
    prefix = "x" * 120
    preview = {"headers": ["Column", "Type", "Rows", "Nulls"],
               "column_names": [prefix + "A", prefix + "B"],
               "rows": [(prefix, "string", "10", "2"), (prefix, "string", "30", "4")]}
    assessment = {"columns": [
        {"column_name": prefix + "B", "classification": "Confidential"},
        {"column_name": prefix + "A", "classification": "Restricted"},
    ]}
    presentation.annotate_profile_sensitivity([None, preview], assessment)
    assert preview["headers"] == ["Column", "Suggested classification", "Assessment reason", "Type", "Rows", "Nulls"]
    assert preview["rows"][0][1] == "Restricted"
    assert preview["rows"][1][1] == "Confidential"
    assert preview["rows"][0][-2:] == ("10", "2")
    assert preview["rows"][1][-2:] == ("30", "4")


def test_dataset_summary_precedes_the_annotated_statistical_table(monkeypatch):
    """Show one dataset explanation, then the existing metrics with assessment columns."""
    profiler = importlib.import_module("fabricops_kit.pipeline.profile_table")
    events = []
    preview = {"headers": ["Column", "Type", "Rows"], "column_names": ["salary"],
               "rows": [("salary", "double", "25")]}

    def execute(**kwargs):
        kwargs["presentations"].append(preview)
        return {"profile": [{"COLUMN_NAME": "salary", "DATA_TYPE": "double"}], "profile_scope": "full_table"}

    monkeypatch.setattr(profiler, "execute_table_profile", execute)
    monkeypatch.setattr(profiler, "display_sensitivity_assessment", lambda _: events.append("summary"))
    monkeypatch.setattr(profiler, "display_profile_presentations", lambda _: events.append("table"))
    result = profile_table(dataframe=Mock(), assess_sensitivity=True,
                           sensitivity_options={"column_definitions": {"salary": {"category": "payroll"}}})
    assert events == ["summary", "table"]
    assert preview["rows"][0][1] == "Needs review"
    assert preview["rows"][0][-1] == "25"
    assert result["profile"] == [{"COLUMN_NAME": "salary", "DATA_TYPE": "double"}]


def test_assessment_display_failure_preserves_profile_result(monkeypatch, capsys):
    """A notebook renderer failure must not fail successful profiling or assessment."""
    from IPython import display as ip

    profiler = importlib.import_module("fabricops_kit.pipeline.profile_table")
    monkeypatch.setattr(profiler, "execute_table_profile", Mock(return_value={
        "profile": [{"COLUMN_NAME": "amount", "DATA_TYPE": "double"}],
    }))
    monkeypatch.setattr(ip, "display", Mock(side_effect=RuntimeError("renderer unavailable")))
    result = profile_table(dataframe=Mock(), assess_sensitivity=True, verbose=False)
    assert "sensitivity_assessment" in result
    output = capsys.readouterr().out
    assert "FabricOps PROFILE Summary" in output
    assert "Formatted display unavailable" in output


@pytest.mark.parametrize("options", [
    {"assess_sensitivity": False, "sensitivity_options": {"show_policy": True}},
    {"assess_sensitivity": True, "sensitivity_options": {"scan_values": True}},
    {"assess_sensitivity": True, "sensitivity_options": {"use_ai": "false"}},
])
def test_invalid_sensitivity_options_fail_before_profiling(monkeypatch, options):
    """Reject conflicting options before dispatching a Spark job."""
    profiler = importlib.import_module("fabricops_kit.pipeline.profile_table")
    execute = Mock()
    monkeypatch.setattr(profiler, "execute_table_profile", execute)
    with pytest.raises(ValueError):
        profile_table(store="Bronze", table_name="orders", **options)
    execute.assert_not_called()


def test_profile_table_public_signature_and_removed_symbols():
    """Expose only the consolidated signature."""
    import fabricops_kit
    import fabricops_kit.pipeline as pipeline
    assert not hasattr(fabricops_kit, "assess_data_sensitivity")

    assert str(inspect.signature(profile_table)) == (
        "(*, dataframe=None, store: 'str | None' = None, schema: 'str | None' = None, "
        "table_name: 'str | None' = None, table_id: 'str | None' = None, relative_path: 'str | None' = None, "
        "file_format: 'str | None' = None, read_options: 'dict[str, Any] | None' = None, "
        "grain_discovery_enabled: 'bool' = False, grain_discovery_max_columns: 'int' = 3, grain_discovery_max_candidates: 'int' = 8, frequency_columns=None, "
        "data_sample_enabled: 'bool' = False, frequency_enabled: 'bool' = False, frequency_top_n: 'int | None' = 5, frequency_max_distinct_percent: 'float | None' = 80.0, "
        "assess_sensitivity: 'bool' = False, sensitivity_options: 'dict[str, Any] | None' = None, context=None, verbose: 'bool' = True)"
    )
    for name in ("profile_dataframe", "profile_frequency_distribution", "profile_and_register_table"):
        assert not hasattr(fabricops_kit, name)
        assert not hasattr(pipeline, name)


def test_dataframe_only_profiles_without_metadata_writes_and_prints(spark_session, monkeypatch, capsys):
    """Keep identity-free profiling entirely non-persistent."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    source = spark_session.createDataFrame([(1, "A"), (2, "A"), (None, None)], ["amount", "status"])
    monkeypatch.setattr(module, "resolve_fabric_context", lambda: pytest.fail("must not resolve metadata"))
    monkeypatch.setattr(module, "write_lakehouse_table", lambda *a, **k: pytest.fail("must not write"))

    result = profile_table(dataframe=source, frequency_enabled=True, frequency_columns=["status"])

    assert set(result) == {"profile", "frequency_profile", "row_count"}
    assert _rows(result["profile"])["amount"]["ROW_COUNT"] == 3
    frequency = result["frequency_profile"].collect()
    assert {(row.VALUE, row.FREQUENCY_COUNT) for row in frequency} == {(None, 1), ("A", 2)}
    output = capsys.readouterr().out
    assert "FabricOps PROFILE Summary" in output
    assert "Supplied DataFrame" in output
    assert "Statistical profile" in output and "Calculated" in output
    assert "Frequency profile" in output
    assert "does not invent a table_id" not in output


def test_dataframe_only_raw_file_shape_does_not_invent_identity(spark_session):
    """Return canonical statistics without identity columns for raw file data."""
    source = spark_session.createDataFrame([("file-row",)], ["raw_value"])
    result = profile_table(dataframe=source, frequency_columns=[])
    assert result["profile"].columns == [
        "COLUMN_NAME", "DATA_TYPE", "ROW_COUNT", "NON_NULL_COUNT", "NULL_COUNT", "NULL_PERCENT",
        "DISTINCT_COUNT", "DISTINCT_PERCENT", "MEAN", "STDDEV", "MIN_VALUE", "PERCENTILE_25",
        "MEDIAN", "PERCENTILE_75", "MAX_VALUE",
    ]
    assert result["frequency_profile"] is None


def test_profile_and_assess_lakehouse_file_with_the_same_coordinates(spark_session, monkeypatch, tmp_path, capsys):
    """Use the Spark CSV reader and preserve a FILE selection without metadata writes."""
    pipeline = importlib.import_module("fabricops_kit.pipeline.shared")
    assessment = importlib.import_module("fabricops_kit.data_contract.shared")
    csv_reader = importlib.import_module("fabricops_kit.io.read_lakehouse_csv")
    io = importlib.import_module("fabricops_kit.io.shared")
    source = tmp_path / "orders.csv"
    source.write_text("contact;amount\ncustomer@example.test;20\n", encoding="utf-8")

    def resolve_file(store, path, *, context):
        assert (store, path) == ("Bronze", "incoming/orders.csv")
        return Mock(kind="lakehouse", workspace_id="source-workspace", item_id="lakehouse"), path, str(source)

    monkeypatch.setattr(io, "resolve_configured_file_path", resolve_file)
    monkeypatch.setattr(csv_reader, "resolve_configured_file_path", resolve_file)
    monkeypatch.setattr(pipeline, "write_lakehouse_table", lambda *a, **k: pytest.fail("must not write"))
    monkeypatch.setattr(assessment, "assessment_contract_evidence", lambda *a: {})
    context = {"config": Mock(governance_config=None), "scope_workspace_id": "dev", "_spark_session": spark_session}
    coordinates = {"store": "Bronze", "relative_path": "incoming/orders.csv", "file_format": "csv",
                   "read_options": {"sep": ";", "inferSchema": True}}
    profile = profile_table(**coordinates, frequency_enabled=True, frequency_columns=["contact"], context=context)
    assert _rows(profile["profile"])["amount"]["DATA_TYPE"] == "int"
    assert profile["frequency_profile"].first().VALUE == "customer@example.test"
    assert profile["assessment_reference"]["table_id"].startswith("file:")
    capsys.readouterr()

    direct = profile_table(**coordinates, assess_sensitivity=True, context=context)["sensitivity_assessment"]
    reused = assess_sensitivity_profile(profile, context=context)
    assert "customer@example.test" not in capsys.readouterr().out
    assert direct["asset"] == reused["asset"] == {
        "table_id": profile["assessment_reference"]["table_id"],
        "asset_type": "FILE",
        "asset_workspace_id": "source-workspace",
    }
    assert direct["scope"]["profile_subject"] == "file_selection"
    assert direct["scope"]["kind"] == "supplied_dataframe"
    assert direct["minimum_handling_classification"] == reused["minimum_handling_classification"] == "Confidential"


@pytest.mark.parametrize(
    "kwargs,message",
    [
        ({}, "Provide dataframe"),
        ({"table_id": "x", "store": "source", "table_name": "orders"}, "cannot be combined"),
        ({"store": "source"}, "both store and table_name"),
        ({"store": "source", "relative_path": "orders.csv"}, "store, relative_path, and file_format"),
        ({"store": "source", "relative_path": "orders.csv", "file_format": "csv", "table_name": "orders"},
         "cannot be combined"),
        ({"store": "source", "relative_path": "orders.csv", "file_format": "csv", "dataframe": object()},
         "cannot be combined"),
    ],
)
def test_profile_table_rejects_invalid_identity_forms(kwargs, message):
    """Reject conflicting, incomplete, or absent inputs."""
    with pytest.raises(ValueError, match=message):
        profile_table(**kwargs)


def test_dataframe_plus_identity_does_not_reread(spark_session, monkeypatch, capsys):
    """Associate the supplied frame with identity without a physical read."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    source = spark_session.createDataFrame([(1,)], ["value"])
    identity = {"table_id": "lakehouse||source||dbo||orders", "store": "source", "schema": "dbo", "table_name": "orders", "store_kind": "lakehouse"}
    monkeypatch.setattr(module, "resolve_fabric_context", lambda: ({}, "dev", {}))
    monkeypatch.setattr(module, "resolve_catalogue_table_identity", lambda *a, **k: dict(identity))
    monkeypatch.setattr(module, "read_lakehouse_table", lambda *a, **k: pytest.fail("must not reread"))
    canonical = Mock(side_effect=lambda profile, **kwargs: profile)
    monkeypatch.setattr(module, "_canonical_profiled_dataframe", canonical)
    monkeypatch.setattr(module, "_profile_snapshot_id", lambda **k: "snapshot-activity-1")
    monkeypatch.setattr(module, "_frequency_metadata_dataframe", lambda frequency, **k: frequency)
    monkeypatch.setattr(module, "write_lakehouse_table", lambda *a, **k: None)
    monkeypatch.setattr(module, "metadata_table_physical_schema", lambda *a: None)
    monkeypatch.setattr(module, "_replace_frequency_rows", lambda **k: None)
    monkeypatch.setattr(module, "_replace_snapshot_rows", lambda **k: None)
    monkeypatch.setattr(module, "_stage_catalogue_profile_retry", lambda **k: None)
    monkeypatch.setattr(module, "table_catalogue_observation", lambda *a, **kw: {"_committed_at": None})
    monkeypatch.setattr(module, "get_store", lambda *a, **kw: Mock(workspace_id="remote", item_id="item"))
    monkeypatch.setattr(module, "merge_catalogue_asset", lambda *a, **k: None)

    result = profile_table(dataframe=source, table_id=identity["table_id"], frequency_columns=[])

    assert result["profile"].count() == 1
    assert result["profile_scope"] == "supplied_dataframe"
    assert result["assessment_reference"] == {
        "profile_subject": "supplied_dataframe",
        "table_id": identity["table_id"],
        "asset_type": "TABLE",
        "asset_workspace_id": "remote",
    }
    assert canonical.call_args.kwargs["workspace_id"] == "remote"
    assert canonical.call_args.kwargs["active_workspace_id"] == "dev"
    output = capsys.readouterr().out
    assert "source.dbo.orders" in output
    assert "FabricOps PROFILE Summary" in output


def test_physical_warehouse_uses_compact_sql_profilers(spark_session, monkeypatch, capsys):
    """Push physical Warehouse statistics and frequencies into SQL, never a full table read."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    identity = {"table_id": "warehouse||source||dbo||orders", "store": "source", "schema": "dbo", "table_name": "orders", "store_kind": "warehouse"}
    schema_rows = spark_session.createDataFrame(
        [("amount", "int", 10, 0), ("status", "varchar", None, None)],
        ["COLUMN_NAME", "DATA_TYPE", "NUMERIC_PRECISION", "NUMERIC_SCALE"],
    )
    profile_rows = spark_session.createDataFrame(
        [(3, 2, 2, 2.0, 1.414, "1", "3", 2, 1, 0.0, 0.0, "A", "A")],
        [
            "ROW_COUNT", "C0_NON_NULL_COUNT", "C0_DISTINCT_COUNT", "C0_MEAN", "C0_STDDEV",
            "C0_MIN_VALUE", "C0_MAX_VALUE",
            "C1_NON_NULL_COUNT", "C1_DISTINCT_COUNT", "C1_MEAN", "C1_STDDEV",
            "C1_MIN_VALUE", "C1_MAX_VALUE",
        ],
    )
    percentile_rows = spark_session.createDataFrame(
        [(1.0, 2.0, 3.0)],
        ["C0_P25", "C0_P50", "C0_P75"],
    )
    frequency_rows = spark_session.createDataFrame(
        [("status", "string", "A", 2, 66.667, 1, 3, 2), ("status", "string", None, 1, 33.333, 2, 3, 2)],
        ["COLUMN_NAME", "DATA_TYPE", "VALUE", "FREQUENCY_COUNT", "FREQUENCY_PERCENT", "FREQUENCY_RANK", "PROFILED_ROW_COUNT", "PROFILED_NON_NULL_COUNT"],
    )
    queries = []
    query_contexts = []

    def execute(query, **kwargs):
        queries.append(query)
        query_contexts.append(kwargs.get("context"))
        if "INFORMATION_SCHEMA.COLUMNS" in query:
            return schema_rows
        if "FREQUENCY_RANK" in query:
            return frequency_rows
        if "PERCENTILE_CONT" in query:
            return percentile_rows
        return profile_rows

    monkeypatch.setattr(module, "resolve_fabric_context", lambda: ({}, "dev", {}))
    monkeypatch.setattr(module, "resolve_catalogue_table_identity", lambda *a, **k: dict(identity))
    monkeypatch.setattr(module, "get_spark_session", lambda *_args, **_kwargs: spark_session)
    monkeypatch.setattr(module, "read_warehouse_query", execute)
    monkeypatch.setattr(module, "read_lakehouse_table", lambda *a, **k: pytest.fail("must not use Spark table reader"))
    monkeypatch.setattr(module, "_canonical_profiled_dataframe", lambda profile, **k: profile)
    monkeypatch.setattr(module, "_profile_snapshot_id", lambda **k: "snapshot-activity-1")
    monkeypatch.setattr(module, "_frequency_metadata_dataframe", lambda frequency, **k: frequency)
    monkeypatch.setattr(module, "write_lakehouse_table", lambda *a, **k: None)
    monkeypatch.setattr(module, "metadata_table_physical_schema", lambda *a: None)
    monkeypatch.setattr(module, "_replace_frequency_rows", lambda **k: None)
    monkeypatch.setattr(module, "_replace_snapshot_rows", lambda **k: None)
    monkeypatch.setattr(module, "_stage_catalogue_profile_retry", lambda **k: None)
    monkeypatch.setattr(module, "table_catalogue_observation", lambda *a, **kw: {"_committed_at": None})
    monkeypatch.setattr(module, "get_store", lambda *a, **kw: Mock(workspace_id="dev", item_id="item"))
    monkeypatch.setattr(module, "merge_catalogue_asset", lambda *a, **k: None)

    result = profile_table(table_id=identity["table_id"], frequency_enabled=True, frequency_columns=["status"], frequency_top_n=2)

    assert result["row_count"] == 3
    assert _rows(result["profile"])["amount"]["NULL_COUNT"] == 1
    assert {(row.VALUE, row.FREQUENCY_RANK) for row in result["frequency_profile"].collect()} == {("A", 1), (None, 2)}
    assert len(queries) == 4
    assert all(context and context.get("_fabricops_suppress_io_log") is True for context in query_contexts)
    assert all("SELECT *" not in query.upper() for query in queries)
    assert "ORDINAL_POSITION" not in queries[0]
    assert "ORDER BY" not in queries[0].upper()
    assert "PERCENTILE_CONT" not in queries[1]
    assert "PERCENTILE_CONT(0.5)" in queries[2]
    assert queries[2].count("FROM [dbo].[orders]") == 1
    assert "UNION ALL" not in queries[2]
    assert "FREQUENCY_RANK <= 2" in queries[3]
    assert "NVARCHAR" not in queries[1].upper()
    assert "NVARCHAR" not in queries[2].upper()
    assert "NVARCHAR" not in queries[3].upper()
    assert "CONVERT(VARCHAR(MAX)" in queries[1].upper()
    assert "CONVERT(VARCHAR(MAX)" in queries[3].upper()
    output = capsys.readouterr().out
    assert "FabricOps PROFILE Summary" in output
    assert "Statistical profile" in output and "Calculated" in output
    assert "Frequency profile" in output and "Calculated" in output



def test_profile_key_candidates_prefer_smallest_unique_single_column(spark_session):
    """Return proven single-column keys without testing wider combinations."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    shared = importlib.import_module("fabricops_kit.pipeline.shared")
    source = spark_session.createDataFrame(
        [(1, "A"), (2, "A"), (3, "B")],
        ["order_line_id", "status"],
    )

    candidates = module._spark_profile_key_candidates(
        source, shared.build_profile_dataframe(source)
    )

    assert candidates == [{
        "columns": ["order_line_id"],
        "column_count": 1,
        "row_count": 3,
        "distinct_count": 3,
        "uniqueness_percent": 100.0,
        "null_count": 0,
    }]


def test_profile_key_candidates_find_smallest_composite_key(spark_session):
    """Test pairs only when no single column is unique and stop at the first valid width."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    shared = importlib.import_module("fabricops_kit.pipeline.shared")
    source = spark_session.createDataFrame(
        [(1, "A"), (1, "B"), (2, "A"), (2, "B")],
        ["order_id", "product_id"],
    )

    candidates = module._spark_profile_key_candidates(
        source, shared.build_profile_dataframe(source)
    )

    assert candidates == [{
        "columns": ["order_id", "product_id"],
        "column_count": 2,
        "row_count": 4,
        "distinct_count": 4,
        "uniqueness_percent": 100.0,
        "null_count": 0,
    }]


def test_profile_key_candidates_allow_snapshot_metadata_in_composite_key(spark_session):
    """Allow technical snapshot columns when the data proves they form the row grain."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    shared = importlib.import_module("fabricops_kit.pipeline.shared")
    source = spark_session.createDataFrame(
        [
            (1, "2026-10-01", "batch"),
            (1, "2026-10-02", "batch"),
            (2, "2026-10-01", "batch"),
            (2, "2026-10-02", "batch"),
        ],
        ["product_id", "_committed_at", "_activity_id"],
    )

    candidates = module._spark_profile_key_candidates(
        source, shared.build_profile_dataframe(source)
    )

    assert candidates[0]["columns"] == ["_committed_at", "product_id"]
    assert candidates[0]["uniqueness_percent"] == 100.0



def test_profile_key_candidates_do_not_use_an_arbitrary_top_eight_shortlist(spark_session):
    """Evaluate all eligible columns rather than limiting discovery to a shortlist."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    shared = importlib.import_module("fabricops_kit.pipeline.shared")
    rows = [
        ("A", "B", "C", "D", "E", "F", "G", "H", 1, 1),
        ("A2", "B2", "C2", "D2", "E2", "F2", "G2", "H2", 1, 2),
        ("A3", "B3", "C3", "D3", "E3", "F3", "G3", "H3", 2, 1),
        ("A", "B", "C", "D", "E", "F", "G", "H", 2, 2),
    ]
    source = spark_session.createDataFrame(
        rows,
        [
            "description_a", "description_b", "description_c", "description_d",
            "description_e", "description_f", "description_g", "description_h",
            "order_id", "line_number",
        ],
    )

    candidates = module._spark_profile_key_candidates(
        source, shared.build_profile_dataframe(source)
    )

    assert candidates
    assert candidates[0]["column_count"] == 2
    assert candidates[0]["uniqueness_percent"] == 100.0


def test_profile_key_candidates_use_data_not_column_name_heuristics(spark_session):
    """Test arbitrary null-free columns instead of requiring identifier-like names."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    shared = importlib.import_module("fabricops_kit.pipeline.shared")
    source = spark_session.createDataFrame(
        [
            ("A", "X"),
            ("A", "Y"),
            ("B", "X"),
            ("B", "Y"),
        ],
        ["product_category", "product_name"],
    )

    candidates = module._spark_profile_key_candidates(
        source, shared.build_profile_dataframe(source)
    )

    assert candidates == [{
        "columns": ["product_category", "product_name"],
        "column_count": 2,
        "row_count": 4,
        "distinct_count": 4,
        "uniqueness_percent": 100.0,
        "null_count": 0,
    }]


def test_key_candidate_evidence_distinguishes_resolved_and_unresolved():
    """Persist explicit discovery status instead of overloading an empty JSON array."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    resolved = module._key_candidate_evidence([
        {
            "columns": ["order_id", "line_number"],
            "column_count": 2,
            "row_count": 4,
            "distinct_count": 4,
            "uniqueness_percent": 100.0,
            "null_count": 0,
        }
    ])
    unresolved = module._key_candidate_evidence([])

    assert resolved["status"] == "resolved"
    assert resolved["max_combination_width"] == 3
    assert resolved["candidates"][0]["columns"] == ["order_id", "line_number"]
    assert unresolved == {
        "status": "unresolved",
        "max_combination_width": 3,
        "candidates": [],
    }


def test_warehouse_percentile_query_isolated_per_numeric_column():
    """Keep each ordered percentile scope isolated for Fabric Warehouse compatibility."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    identity = {"store": "Gold", "schema": "demo", "table_name": "customer_summary"}

    query = module._warehouse_percentile_query(
        identity,
        column_name="total_order_net_amount",
        prefix="C2",
    )

    assert query.count("PERCENTILE_CONT") == 3
    assert query.count("ORDER BY CONVERT(float, [total_order_net_amount])") == 3
    assert "SELECT TOP (1)" in query
    assert "C2_P25" in query
    assert "C2_P50" in query
    assert "C2_P75" in query
    assert "CROSS JOIN" not in query
    assert "FROM [demo].[customer_summary]" in query


def test_spark_and_warehouse_profile_backends_produce_equivalent_canonical_metrics(spark_session):
    """Keep canonical profile values equivalent across Spark and Warehouse SQL backends."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    shared = importlib.import_module("fabricops_kit.pipeline.shared")
    source = spark_session.createDataFrame(
        [(1, "A"), (2, "A"), (3, "B"), (4, "C"), (None, None)],
        "amount int, status string",
    )

    spark_profile = {
        row["COLUMN_NAME"]: row.asDict()
        for row in shared.build_profile_dataframe(source).collect()
    }

    warehouse_wide = spark_session.createDataFrame(
        [(
            5,
            4, 4, 2.5, 1.2909944487358056, "1", "4", 1.75, 2.5, 3.25,
            4, 3, None, None, "A", "C",
        )],
        (
            "ROW_COUNT long, "
            "C0_NON_NULL_COUNT long, C0_DISTINCT_COUNT long, C0_MEAN double, C0_STDDEV double, "
            "C0_MIN_VALUE string, C0_MAX_VALUE string, C0_P25 double, C0_P50 double, C0_P75 double, "
            "C1_NON_NULL_COUNT long, C1_DISTINCT_COUNT long, C1_MEAN double, C1_STDDEV double, "
            "C1_MIN_VALUE string, C1_MAX_VALUE string"
        ),
    )
    warehouse_profile = {
        row["COLUMN_NAME"]: row.asDict()
        for row in module._warehouse_statistical_dataframe(
            warehouse_wide,
            [("amount", "int", "int"), ("status", "string", "varchar")],
            spark_session=spark_session,
            percentile_values={"C0_P25": 1.75, "C0_P50": 2.5, "C0_P75": 3.25},
        ).collect()
    }

    assert set(spark_profile) == set(warehouse_profile)
    for column_name in spark_profile:
        spark_row = spark_profile[column_name]
        warehouse_row = warehouse_profile[column_name]
        assert spark_row.keys() == warehouse_row.keys()
        for metric, spark_value in spark_row.items():
            warehouse_value = warehouse_row[metric]
            if isinstance(spark_value, float) and spark_value is not None:
                assert warehouse_value == pytest.approx(spark_value)
            else:
                assert warehouse_value == spark_value


@pytest.mark.parametrize(
    ("sql_type", "precision", "scale", "expected"),
    [
        ("bit", None, None, "boolean"),
        ("smallint", None, None, "smallint"),
        ("int", None, None, "int"),
        ("bigint", None, None, "bigint"),
        ("tinyint", None, None, "smallint"),
        ("real", None, None, "float"),
        ("float", None, None, "double"),
        ("decimal", 18, 2, "decimal(18,2)"),
        ("numeric", 38, 10, "decimal(38,10)"),
        ("date", None, None, "date"),
        ("datetime2", None, None, "timestamp"),
        ("datetimeoffset", None, None, "timestamp"),
        ("varchar", None, None, "string"),
        ("nvarchar", None, None, "string"),
        ("time", None, None, "string"),
        ("varbinary", None, None, "binary"),
        ("uniqueidentifier", None, None, "binary"),
    ],
)
def test_warehouse_type_name_uses_pyspark_canonical_types(
    sql_type, precision, scale, expected
):
    """Normalize Warehouse physical types to the PySpark schema vocabulary."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    row = {
        "DATA_TYPE": sql_type,
        "NUMERIC_PRECISION": precision,
        "NUMERIC_SCALE": scale,
    }

    assert module._warehouse_type_name(row) == expected


def test_supplied_dataframe_with_warehouse_identity_stays_in_spark(spark_session, monkeypatch):
    """Treat a custom or incremental Warehouse query result as the exact supplied Spark batch."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    source = spark_session.createDataFrame([(10,), (None,)], ["amount"])
    identity = {"table_id": "warehouse||source||dbo||orders", "store": "source", "schema": "dbo", "table_name": "orders", "store_kind": "warehouse"}
    monkeypatch.setattr(module, "resolve_fabric_context", lambda: ({}, "dev", {}))
    monkeypatch.setattr(module, "resolve_catalogue_table_identity", lambda *a, **k: dict(identity))
    monkeypatch.setattr(module, "read_warehouse_query", lambda *a, **k: pytest.fail("must profile supplied batch in Spark"))
    monkeypatch.setattr(module, "_canonical_profiled_dataframe", lambda profile, **k: profile)
    monkeypatch.setattr(module, "_profile_snapshot_id", lambda **k: "snapshot-activity-1")
    monkeypatch.setattr(module, "write_lakehouse_table", lambda *a, **k: None)
    monkeypatch.setattr(module, "metadata_table_physical_schema", lambda *a: None)
    monkeypatch.setattr(module, "_replace_frequency_rows", lambda **k: None)
    monkeypatch.setattr(module, "_replace_snapshot_rows", lambda **k: None)
    monkeypatch.setattr(module, "_stage_catalogue_profile_retry", lambda **k: None)
    monkeypatch.setattr(module, "table_catalogue_observation", lambda *a, **kw: {"_committed_at": None})
    monkeypatch.setattr(module, "get_store", lambda *a, **kw: Mock(workspace_id="dev", item_id="item"))
    monkeypatch.setattr(module, "merge_catalogue_asset", lambda *a, **k: None)

    result = profile_table(dataframe=source, table_id=identity["table_id"], frequency_columns=[])

    assert _rows(result["profile"])["amount"]["ROW_COUNT"] == 2


def test_profile_catalogue_refresh_preserves_target_processing(monkeypatch):
    """Keep table processing fields when structural profiling supplies null values."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    monkeypatch.setattr(module, "validate_metadata_merge", lambda *a, **kw: None)
    updates = []

    class Merge:
        def alias(self, _name):
            return self

        def merge(self, *_args):
            return self

        def whenMatchedUpdate(self, *, set):
            updates.append(set)
            return self

        def whenNotMatchedInsert(self, *, values):
            return self

        def whenNotMatchedBySourceUpdate(self, **_kwargs):
            return self

        def execute(self):
            return None

    class Catalogue:
        def select(self, *_columns):
            return self

        def first(self):
            return {"asset_workspace_id": "dev", "table_id": "target-id"}

        def alias(self, _name):
            return self

    import sys
    import types

    delta_module = types.ModuleType("delta")
    tables_module = types.ModuleType("delta.tables")
    tables_module.DeltaTable = type("DeltaTable", (), {"forPath": staticmethod(lambda *_args: Merge())})
    monkeypatch.setitem(sys.modules, "delta", delta_module)
    monkeypatch.setitem(sys.modules, "delta.tables", tables_module)
    monkeypatch.setattr(module, "resolve_configured_lakehouse_table", lambda *_a, **_k: (None, None, None, "/metadata/catalogue"))
    monkeypatch.setattr(module, "metadata_table_physical_schema", lambda *_a: None)

    spark = Mock()
    spark.createDataFrame.return_value = Catalogue()
    module.merge_catalogue_asset(
        {"asset_workspace_id": "dev", "table_id": "target-id", "asset_type": "TABLE",
         "columns_json": [], "last_observed_at": None}, context={"config": {}}, spark_session=spark,
    )
    assert "load_strategy" not in updates[0]
    assert "load_strategy_parameters_json" not in updates[0]
    assert "profile_key_candidates_json" not in updates[0]
    assert "source.columns_json" in updates[0]["columns_json"]


def test_profile_registration_rejects_partition_processing_parameter():
    """Target registration no longer authors partition-based incremental processing."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")

    with pytest.raises(ValueError, match="partition_column"):
        module.validated_processing({"load_strategy": "overwrite", "partition_column": "business_date"})


def test_profile_snapshot_identity_is_stable_per_activity_and_distinct_between_activities(monkeypatch):
    """Use the existing Fabric activity identity as the retry boundary."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    activity = {"value": "activity-1"}
    monkeypatch.setattr(
        module,
        "build_runtime_audit_fields",
        lambda **_kwargs: {"_activity_id": activity["value"]},
    )

    first = module._profile_snapshot_id(config={}, active_workspace_id="dev", context={}, table_id="table-1")
    retry = module._profile_snapshot_id(config={}, active_workspace_id="dev", context={}, table_id="table-1")
    activity["value"] = "activity-2"
    later = module._profile_snapshot_id(config={}, active_workspace_id="dev", context={}, table_id="table-1")
    other_table = module._profile_snapshot_id(config={}, active_workspace_id="dev", context={}, table_id="table-2")

    assert retry == first
    assert later != first
    assert other_table != later


def test_same_activity_retry_clears_catalogue_completion_before_replacement(
    spark_session, monkeypatch
):
    """Detect a same-activity retry before clearing its Catalogue completion marker."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    updates = []
    catalogue = spark_session.createDataFrame(
        [("dev", "table-1", "activity-1")],
        ["asset_workspace_id", "table_id", "_activity_id"],
    )

    class Merge:
        def toDF(self):
            from pyspark.sql import functions as F
            return (catalogue.withColumn("asset_type", F.lit("TABLE"))
                    .withColumn("item_id", F.lit("item"))
                    .withColumn("is_active", F.lit(True)))

        def update(self, *, condition, set):
            assert "_activity_id" in str(condition)
            updates.append(set)

    import sys
    import types

    delta_module = types.ModuleType("delta")
    tables_module = types.ModuleType("delta.tables")
    tables_module.DeltaTable = type("DeltaTable", (), {"forPath": staticmethod(lambda *_args: Merge())})
    monkeypatch.setitem(sys.modules, "delta", delta_module)
    monkeypatch.setitem(sys.modules, "delta.tables", tables_module)
    monkeypatch.setattr(module, "resolve_configured_lakehouse_table", lambda *_a, **_k: (None, None, None, "/catalogue"))
    monkeypatch.setattr(module, "metadata_table_physical_schema", lambda *_a: None)

    is_retry = module._stage_catalogue_profile_retry(
        catalogue_asset={"asset_workspace_id": "dev", "table_id": "table-1", "item_id": "item", "_activity_id": "activity-1"},
        context={"config": {}}, spark_session=spark_session,
    )

    assert is_retry is True
    assert len(updates) == 1 and set(updates[0]) == {"last_profiled_at"}


@pytest.mark.parametrize("parent_exists", [True, False])
def test_first_profile_activity_is_not_reported_as_retry(spark_session, monkeypatch, parent_exists):
    """Distinguish a new profiling activity from an idempotent same-activity retry."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    catalogue = spark_session.createDataFrame(
        [("dev", "table-1", "activity-1")] if parent_exists else [],
        "asset_workspace_id string, table_id string, _activity_id string",
    )

    class Merge:
        def toDF(self):
            from pyspark.sql import functions as F
            return (catalogue.withColumn("asset_type", F.lit("TABLE"))
                    .withColumn("item_id", F.lit("item"))
                    .withColumn("is_active", F.lit(True)))

    import sys
    import types

    delta_module = types.ModuleType("delta")
    tables_module = types.ModuleType("delta.tables")
    tables_module.DeltaTable = type("DeltaTable", (), {"forPath": staticmethod(lambda *_args: Merge())})
    monkeypatch.setitem(sys.modules, "delta", delta_module)
    monkeypatch.setitem(sys.modules, "delta.tables", tables_module)
    monkeypatch.setattr(module, "resolve_configured_lakehouse_table", lambda *_a, **_k: (None, None, None, "/catalogue"))
    monkeypatch.setattr(module, "metadata_table_physical_schema", lambda *_a: None)

    register = Mock()
    monkeypatch.setattr(module, "merge_catalogue_asset", register)
    is_retry = module._stage_catalogue_profile_retry(
        catalogue_asset={"asset_workspace_id": "dev", "table_id": "table-1", "item_id": "item", "_activity_id": "activity-2"},
        context={"config": {}}, spark_session=spark_session,
    )

    assert is_retry is False
    assert register.called is (not parent_exists)



@pytest.mark.parametrize(
    ("failure_stage", "cleanup_fails"),
    [("frequency", False), ("catalogue", False), ("frequency", True)],
)
def test_failed_governed_profile_removes_uncommitted_snapshot(
    spark_session, monkeypatch, capsys, failure_stage, cleanup_fails
):
    """Do not leave summary rows that could expose a partially persisted snapshot."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    source = spark_session.createDataFrame([(1,)], ["value"])
    identity = {
        "table_id": "lakehouse||source||dbo||orders", "store": "source",
        "schema": "dbo", "table_name": "orders", "store_kind": "lakehouse",
    }
    events = []
    cached = []

    def canonical(profile, **kwargs):
        cached.append(profile)
        return profile

    monkeypatch.setattr(module, "resolve_fabric_context", lambda: ({}, "dev", {}))
    monkeypatch.setattr(module, "resolve_catalogue_table_identity", lambda *a, **k: dict(identity))
    monkeypatch.setattr(module, "_profile_snapshot_id", lambda **k: "snapshot-activity-1")
    monkeypatch.setattr(module, "_canonical_profiled_dataframe", canonical)
    monkeypatch.setattr(module, "_frequency_metadata_dataframe", lambda frequency, **k: frequency)
    monkeypatch.setattr(module, "_replace_snapshot_rows", lambda **k: events.append("summary"))
    monkeypatch.setattr(module, "_stage_catalogue_profile_retry", lambda **k: events.append("stage"))
    monkeypatch.setattr(
        module,
        "_replace_frequency_rows",
        lambda **k: (_ for _ in ()).throw(RuntimeError("frequency failed"))
        if failure_stage == "frequency" else events.append("frequency"),
    )
    monkeypatch.setattr(module, "table_catalogue_observation", lambda *a, **kw: {"_committed_at": None})
    monkeypatch.setattr(module, "get_store", lambda *a, **kw: Mock(workspace_id="dev", item_id="item"))
    monkeypatch.setattr(
        module,
        "merge_catalogue_asset",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("catalogue failed"))
        if failure_stage == "catalogue" else events.append("catalogue"),
    )
    def cleanup(**_kwargs):
        events.append("cleanup")
        if cleanup_fails:
            raise RuntimeError("cleanup failed")

    monkeypatch.setattr(module, "_delete_profile_snapshot", cleanup)

    with pytest.raises(RuntimeError, match=failure_stage):
        profile_table(dataframe=source, table_id=identity["table_id"], frequency_columns=["value"])

    assert cached and not cached[0].is_cached
    assert events[-1] == "cleanup"
    assert "summary" in events
    assert ("frequency" in events) is (failure_stage == "catalogue")
    assert ("cleanup failed" in capsys.readouterr().out) is cleanup_fails


def test_cleanup_failure_reports_diagnostic_without_replacing_primary_error(monkeypatch, capsys):
    """Exercise cleanup diagnostics independently of local Spark availability."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    profiled = Mock()
    profiled.cache.return_value = profiled
    monkeypatch.setattr(module, "get_store", lambda *a, **kw: Mock(workspace_id="dev"))
    monkeypatch.setattr(module, "_profile_snapshot_id", lambda **kw: "snapshot")
    monkeypatch.setattr(module, "_canonical_profiled_dataframe", lambda *a, **kw: profiled)
    monkeypatch.setattr(module, "table_catalogue_observation", lambda *a, **kw: {})
    monkeypatch.setattr(module, "_stage_catalogue_profile_retry", lambda **kw: False)
    monkeypatch.setattr(module, "_replace_snapshot_rows", Mock())
    monkeypatch.setattr(module, "_replace_frequency_rows", Mock(side_effect=RuntimeError("frequency failed")))
    monkeypatch.setattr(module, "_delete_profile_snapshot", Mock(side_effect=RuntimeError("cleanup failed")))
    observation = {"identity": {"store": "Metadata", "table_id": "example"},
        "profile": profiled, "frequency_profile": None, "grain_candidates": [], "row_count": 1,
        "activities": {"standard"}, "grain_discovery_max_columns": 2, "source_df": None,
        "source_fields": [], "replace_frequency": True}
    with pytest.raises(RuntimeError, match="^frequency failed$"):
        module._persist_profile_observation(observation, context={"config": {}, "scope_workspace_id": "dev"},
                                            spark_session=None, emit=Mock())
    assert "cleanup failed" in capsys.readouterr().out
    profiled.unpersist.assert_called_once()


def test_profile_table_frequency_top_n_defaults_to_five():
    """Ensure profiling entry points default to Top 5 frequencies."""
    import inspect
    from fabricops_kit.pipeline.profile_table import profile_table
    from fabricops_kit.pipeline.orchestrate_read import orchestrate_read
    from fabricops_kit.pipeline.orchestrate_write import orchestrate_write

    for function in (profile_table,):
        assert inspect.signature(function).parameters["frequency_top_n"].default == 5
        assert inspect.signature(function).parameters["frequency_enabled"].default is False
        assert inspect.signature(function).parameters["grain_discovery_enabled"].default is False
        assert inspect.signature(function).parameters["grain_discovery_max_columns"].default == 3
        assert inspect.signature(function).parameters["grain_discovery_max_candidates"].default == 8


def test_profile_table_frequency_disabled_skips_column_selection():
    """Ensure table-wide frequency profiling can be disabled."""
    import inspect
    from fabricops_kit.pipeline.profile_table import profile_table

    assert "frequency_enabled" in inspect.signature(profile_table).parameters


@pytest.mark.parametrize("backend", ["lakehouse", "warehouse"])
@pytest.mark.parametrize("frequency_enabled", [False, True])
def test_grain_discovery_can_be_disabled_and_reenabled_independently(
    monkeypatch, backend, frequency_enabled
):
    """Skip discovery work while retaining candidates and ordinary profiling."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    identity = {"table_id": "table-id", "store": "source", "schema": "dbo",
                "table_name": "orders", "store_kind": backend}
    frame, profile = Mock(), Mock()
    profile.cache.return_value = profile
    profile.first.return_value = None
    profile.select.return_value.first.return_value = {"row_count": 2}
    monkeypatch.setattr(module, "resolve_fabric_context", lambda: ({}, "dev", {}))
    monkeypatch.setattr(module, "resolve_catalogue_table_identity", lambda *a, **k: dict(identity))
    monkeypatch.setattr(module, "build_profile_dataframe", Mock(return_value=profile))
    selection = Mock(side_effect=lambda df, stats, columns, threshold: ["status"] if columns is None else columns)
    monkeypatch.setattr(module, "_selected_frequency_columns", selection)
    frequency = Mock(return_value=Mock())
    monkeypatch.setattr(module, "build_frequency_distribution_dataframe", frequency)
    warehouse = Mock(return_value=(profile, None, [("id", "long", "bigint")]))
    monkeypatch.setattr(module, "_warehouse_profile_dataframes", warehouse)
    candidates = [{"columns": ["id"], "row_count": 2}]
    spark_discovery, warehouse_discovery = Mock(return_value=candidates), Mock(return_value=candidates)
    monkeypatch.setattr(module, "_spark_profile_key_candidates", spark_discovery)
    monkeypatch.setattr(module, "_warehouse_profile_key_candidates", warehouse_discovery)
    monkeypatch.setattr(module, "_canonical_profiled_dataframe", lambda *a, **k: profile)
    monkeypatch.setattr(module, "_profile_snapshot_id", lambda **k: "snapshot")
    for name in ("_stage_catalogue_profile_retry", "_replace_snapshot_rows",
                 "_replace_frequency_rows", "_frequency_metadata_dataframe", "merge_catalogue_asset"):
        monkeypatch.setattr(module, name, Mock())
    monkeypatch.setattr(module, "get_store", lambda *a, **k: Mock(workspace_id="dev", item_id="item"))
    monkeypatch.setattr(module, "table_catalogue_observation", lambda *args, **kwargs: {"_committed_at": None})
    discovery = warehouse_discovery if backend == "warehouse" else spark_discovery
    kwargs = {} if backend == "warehouse" else {"dataframe": frame}
    for enabled in (True, False, True):
        discovery.reset_mock()
        result = call_with_spark(object(), profile_table, table_id="table-id",
                               grain_discovery_enabled=enabled, grain_discovery_max_columns=2,
                               grain_discovery_max_candidates=1, frequency_enabled=frequency_enabled, **kwargs)
        assert result["profile"] is profile
        assert discovery.call_count == int(enabled)
        evidence = module.merge_catalogue_asset.call_args.args[0].get("profile_key_candidates_json")
        if enabled:
            assert evidence["candidates"] == candidates
            assert evidence["status"] == "resolved"
            assert evidence["max_combination_width"] == 2
            assert discovery.call_args.kwargs["max_columns"] == 2
            assert discovery.call_args.kwargs["max_candidates"] == 1
        else:
            assert evidence is None  # Catalogue merge preserves the previous result.
    if backend == "warehouse":
        assert warehouse.call_args.kwargs["frequency_columns"] == (None if frequency_enabled else [])
        spark_discovery.assert_not_called()
    else:
        assert frequency.call_count == (3 if frequency_enabled else 0)
        warehouse_discovery.assert_not_called()


@pytest.mark.parametrize("max_columns", [1, 2, 3])
def test_spark_discovery_respects_maximum_key_width(spark_session, max_columns):
    """A triple-only key stays unresolved when the caller limits the search to pairs."""
    from itertools import product

    module = importlib.import_module("fabricops_kit.pipeline.shared")
    frame = spark_session.createDataFrame(list(product(range(2), repeat=3)), ["a", "b", "c"])
    candidates = module._spark_profile_key_candidates(frame, None, max_columns=max_columns)
    assert [candidate["columns"] for candidate in candidates] == ([["a", "b", "c"]] if max_columns == 3 else [])


@pytest.mark.parametrize("single_column_keys", [False, True])
def test_spark_discovery_respects_candidate_limit(spark_session, single_column_keys):
    """Limit suggestions for both single and composite keys at the smallest valid width."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    rows = [(0, 0, 0), (1, 1, 1)] if single_column_keys else [(0, 0, 0), (0, 1, 1), (1, 0, 1), (1, 1, 0)]
    frame = spark_session.createDataFrame(rows, ["a", "b", "c"])
    candidates = module._spark_profile_key_candidates(frame, None, max_candidates=1)
    assert len(candidates) == 1
    assert candidates[0]["columns"] == (["a"] if single_column_keys else ["a", "b"])


@pytest.mark.parametrize("max_columns,expected_queries", [(1, 1), (2, 4), (3, 5)])
def test_warehouse_discovery_respects_maximum_key_width(monkeypatch, max_columns, expected_queries):
    """Do not issue SQL for combinations wider than the caller's limit."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    summary = {"ROW_COUNT": 8, **{f"C{i}_{metric}": value for i in range(3)
               for metric, value in [("NON_NULL_COUNT", 8), ("DISTINCT_COUNT", 2)]}}
    responses = [summary, *[{"DISTINCT_COUNT": 4}] * 3, {"DISTINCT_COUNT": 8}]
    query = Mock(side_effect=[Mock(collect=Mock(return_value=[row])) for row in responses])
    monkeypatch.setattr(module, "read_warehouse_query", query)
    candidates = module._warehouse_profile_key_candidates(
        {"store": "Gold", "schema": "dbo", "table_name": "orders"}, None,
        spark_session=object(), context={}, warehouse_columns=[(col, "long", "bigint") for col in "abc"],
        max_columns=max_columns,
    )
    assert query.call_count == expected_queries
    assert [candidate["columns"] for candidate in candidates] == ([["a", "b", "c"]] if max_columns == 3 else [])


@pytest.mark.parametrize("single_column_keys", [False, True])
def test_warehouse_discovery_stops_after_candidate_limit(monkeypatch, single_column_keys):
    """Stop querying once enough valid smallest-width candidates have been found."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    summary = {"ROW_COUNT": 4, **{f"C{i}_{metric}": value for i in range(3)
               for metric, value in [("NON_NULL_COUNT", 4), ("DISTINCT_COUNT", 4 if single_column_keys else 2)]}}
    responses = [summary] if single_column_keys else [summary, {"DISTINCT_COUNT": 4}]
    query = Mock(side_effect=[Mock(collect=Mock(return_value=[row])) for row in responses])
    monkeypatch.setattr(module, "read_warehouse_query", query)
    candidates = module._warehouse_profile_key_candidates(
        {"store": "Gold", "schema": "dbo", "table_name": "orders"}, None,
        spark_session=object(), context={}, warehouse_columns=[(col, "long", "bigint") for col in "abc"],
        max_columns=3, max_candidates=1,
    )
    assert len(candidates) == 1
    assert candidates[0]["columns"] == (["a"] if single_column_keys else ["a", "b"])
    assert query.call_count == len(responses)


@pytest.mark.parametrize("entrypoint", ["profile_table"])
@pytest.mark.parametrize("parameter", ["grain_discovery_max_columns", "grain_discovery_max_candidates"])
@pytest.mark.parametrize("value", [0, -1, True, 1.5, "2", None])
def test_discovery_limits_are_validated_before_any_work(monkeypatch, entrypoint, parameter, value):
    """Reject invalid limits even when discovery is disabled, before metadata or data I/O."""
    from types import SimpleNamespace
    module = importlib.import_module("fabricops_kit.pipeline.shared" if entrypoint == "profile_table" else f"fabricops_kit.pipeline.{entrypoint}")
    boundary = "resolve_fabric_context" if entrypoint == "profile_table" else "prepare_pipeline_execution"
    prepare = Mock(side_effect=AssertionError("must validate before work"))
    monkeypatch.setattr(module, boundary, prepare)
    kwargs = dict(store="Silver", schema="dbo", table_name="orders", grain_discovery_enabled=False)
    if entrypoint.startswith("orchestrate_"):
        from contextlib import nullcontext
        monkeypatch.setattr(module, "PipelineOperation", lambda _plan, _role, arguments: nullcontext(Mock(arguments=arguments)))
        monkeypatch.setattr(module, "current_pipeline_session", lambda: SimpleNamespace(spark=None, sources=[], operation_plan=lambda *args: None))
    if entrypoint == "orchestrate_write":
        kwargs.update(dataframe=object(), write_mode="overwrite")
    with pytest.raises(ValueError, match=f"{parameter} must be a positive integer"):
        (profile_table if entrypoint == "profile_table" else getattr(module, entrypoint))(**kwargs, **{parameter: value})
    prepare.assert_not_called()


@pytest.mark.parametrize("max_columns,expected_count", [(3, 0), (4, 1)])
def test_warehouse_discovery_can_search_beyond_previous_width_limit(monkeypatch, max_columns, expected_count):
    """A caller can explicitly opt into a four-column search."""
    module = importlib.import_module("fabricops_kit.pipeline.shared")
    summary = {"ROW_COUNT": 16, **{f"C{i}_{metric}": value for i in range(4)
               for metric, value in [("NON_NULL_COUNT", 16), ("DISTINCT_COUNT", 2)]}}
    responses = [summary, *[{"DISTINCT_COUNT": 4}] * 6, *[{"DISTINCT_COUNT": 8}] * 4, {"DISTINCT_COUNT": 16}]
    query = Mock(side_effect=[Mock(collect=Mock(return_value=[row])) for row in responses])
    monkeypatch.setattr(module, "read_warehouse_query", query)
    candidates = module._warehouse_profile_key_candidates(
        {"store": "Gold", "schema": "dbo", "table_name": "orders"}, None,
        spark_session=object(), context={}, warehouse_columns=[(col, "long", "bigint") for col in "abcd"],
        max_columns=max_columns,
    )
    assert len(candidates) == expected_count
    assert query.call_count == 11 + expected_count
    if candidates:
        assert candidates[0]["columns"] == ["a", "b", "c", "d"]


@pytest.mark.parametrize("failure", ["conflict", "permission", "acknowledgement"])
def test_grain_catalogue_update_retries_only_aborted_conflicts(spark_session, monkeypatch, failure):
    """Retry the Grain Discovery update with a fresh target and stable metadata input."""
    import sys
    from types import SimpleNamespace

    module = importlib.import_module("fabricops_kit.pipeline.shared")
    targets, updates = [], []
    conflict = Exception("wrapped Delta conflict")
    conflict.java_exception = SimpleNamespace(
        getClass=lambda: SimpleNamespace(getSimpleName=lambda: "ConcurrentAppendException")
    )
    error = {"conflict": conflict, "permission": PermissionError("403"),
             "acknowledgement": OSError("lost acknowledgement")}[failure]

    def update(**kwargs):
        updates.append(kwargs)
        if len(updates) == 1:
            raise error

    def for_path(session, path):
        assert session is spark_session and path == "/metadata/catalogue"
        target = Mock()
        target.toDF.return_value.where.return_value.limit.return_value.count.return_value = 1
        target.update.side_effect = update
        targets.append(target)
        return target

    monkeypatch.setitem(sys.modules, "delta.tables", SimpleNamespace(DeltaTable=SimpleNamespace(forPath=for_path)))
    monkeypatch.setattr("fabricops_kit.io.shared.sleep", lambda _: None)
    monkeypatch.setattr(module, "resolve_configured_lakehouse_table", lambda *a, **kw: (None, None, None, "/metadata/catalogue"))
    monkeypatch.setattr(module, "metadata_table_physical_schema", lambda *a: "engineering")
    monkeypatch.setattr(module, "build_runtime_audit_fields", lambda **kw: {"_activity_id": "activity"})
    monkeypatch.setattr(module, "_key_candidate_evidence", lambda *a, **kw: {"candidates": []})
    monkeypatch.setattr(module, "encode_metadata_row", lambda table, row: {"profile_key_candidates_json": json.dumps(row)})

    monkeypatch.setattr(module, "get_store", lambda *a, **kw: Mock(workspace_id="dev", item_id="item"))

    def persist():
        module._persist_grain_candidates({"table_id": "orders", "store": "Silver"}, [], max_columns=3,
            config={}, active_workspace_id="dev", context={}, spark_session=spark_session)

    if failure == "conflict":
        persist()
        assert len(updates) == 2
        assert updates[0]["condition"] is updates[1]["condition"]
        assert updates[0]["set"]["profile_key_candidates_json"] is updates[1]["set"]["profile_key_candidates_json"]
        assert targets[-1] is not targets[-2]
    else:
        with pytest.raises(type(error)):
            persist()
        assert len(updates) == 1


def test_assessment_displays_one_suggested_classification():
    """Advisory suggested handling is visible even when source classification is unresolved."""
    evidence = {"classification": None, "suggested_classification": "Restricted",
                "minimum_handling_classification": "Restricted", "human_review_required": True,
                "scope": {"kind": "full_table"}, "columns": [
                    {"column_name": "amount", "classification": None,
                     "suggested_classification": "Restricted", "human_review_required": True},
                ]}
    html = presentation.sensitivity_presentation(evidence)
    assert "Dataset classification: <strong>Needs review</strong>" in html
    assert "Use at least Restricted until reviewed" in html
    preview = {"column_names": ["amount"], "headers": ["Column", "Type"],
               "rows": [("amount", "long")]}
    presentation.annotate_profile_sensitivity([preview], evidence)
    assert preview["rows"][0][1] == "Needs review"
    assert "Use at least Restricted until reviewed" in preview["rows"][0][2]


def test_ai_value_preview_does_not_enable_full_detector_scan(monkeypatch):
    """AI consumes Metadata samples without receiving the supplied source DataFrame."""
    profiler = importlib.import_module("fabricops_kit.pipeline.profile_table")
    engine = importlib.import_module("fabricops_kit.data_contract.shared")
    frame = Mock()
    monkeypatch.setattr(profiler, "execute_table_profile", Mock(return_value={
        "profile": [{"COLUMN_NAME": "sal_z", "DATA_TYPE": "string"}],
        "profile_scope": "supplied_dataframe",
    }))
    assess = Mock(return_value={"columns": [], "suggested_classification": "Restricted"})
    monkeypatch.setattr(engine, "assess_sensitivity_profile", assess)
    monkeypatch.setattr(profiler, "display_sensitivity_assessment", Mock())
    monkeypatch.setattr(profiler, "display_profile_presentations", Mock())
    profile_table(
        dataframe=frame, assess_sensitivity=True,
        sensitivity_options={"use_ai": True, "ai_sample_values": True},
    )
    assert assess.call_args.kwargs["dataframe"] is None
    assert "sample_dataframe" not in assess.call_args.kwargs
    assert assess.call_args.kwargs["ai_sample_values"] is True


def test_clear_dataset_summary_is_one_classification_and_one_reason():
    """Do not repeat approval, handling, coverage or review metadata for a clear result."""
    evidence = {"classification": "Unclassified", "suggested_classification": "Unclassified",
        "minimum_handling_classification": "Unclassified", "approved_classification": None,
        "human_review_required": False, "scope": {"kind": "full_table"},
        "columns": [{"column_name": name, "classification": "Unclassified"}
                    for name in ("code", "name", "hours", "notes")]}
    rendered = presentation.sensitivity_presentation(evidence)
    assert "Suggested dataset classification: Unclassified" in rendered
    assert "All 4 profiled columns are Unclassified." in rendered
    for redundant in ("<dl>", "Approved classification", "Minimum handling", "No review flags", "Not assigned"):
        assert redundant not in rendered
    assert evidence["minimum_handling_classification"] == "Unclassified"


def test_compact_summary_keeps_conflicting_assessment_and_limited_coverage():
    """Keep material uncertainty visible without repeating protection metadata."""
    evidence = {"classification": "Restricted", "suggested_classification": "Confidential",
        "minimum_handling_classification": "Confidential", "approved_classification": "Restricted",
        "human_review_required": True, "scope": {"kind": "bounded_selection"},
        "columns": [{"column_name": "amount", "classification": "Restricted"}]}
    rendered = presentation.sensitivity_presentation(evidence)
    assert "Suggested dataset classification: Confidential" in rendered
    assert "Assessed classification" in rendered and "Restricted" in rendered
    assert "Bounded selection" in rendered and "Review required" in rendered
    assert "Approved classification" not in rendered and "Minimum handling" not in rendered
    assert evidence["approved_classification"] == "Restricted"


def test_compact_profile_keeps_conflicting_approval_in_the_reason():
    """Removing duplicate columns must not conceal a conflicting approved label."""
    preview = {"headers": ["Column", "Type"], "column_names": ["contact"], "rows": [("contact", "string")]}
    evidence = {"columns": [{"column_name": "contact", "classification": "Restricted",
        "approved_classification": "Restricted", "suggested_classification": "Confidential",
        "minimum_handling_classification": "Confidential", "human_review_required": True,
        "rationale": "A sensitive value pattern needs review."}]}
    presentation.annotate_profile_sensitivity([preview], evidence)
    assert preview["headers"] == ["Column", "Suggested classification", "Assessment reason", "Type"]
    assert preview["rows"][0][1] == "Confidential"
    assert preview["rows"][0][2].startswith("Approved Restricted.")
    assert evidence["columns"][0]["approved_classification"] == "Restricted"
    assert evidence["columns"][0]["minimum_handling_classification"] == "Confidential"


def test_compact_profile_preserves_a_retained_handling_floor_without_a_suggestion():
    """Older retained assessments must keep their protective level visible."""
    preview = {"headers": ["Column", "Type"], "column_names": ["reference"], "rows": [("reference", "string")]}
    presentation.annotate_profile_sensitivity([preview], {"columns": [{"column_name": "reference",
        "classification": None, "minimum_handling_classification": "Confidential", "human_review_required": True}]})
    assert preview["rows"][0][1] == "Needs review"
    assert "Use at least Confidential until reviewed" in preview["rows"][0][2]


def test_unknown_columns_show_readable_status_and_every_escaped_name():
    """Unknown meaning must not look like seven confirmed Restricted columns."""
    names = ["College", "Degree Type", "Gender", "Programme", "Residency", "Student ID", "<Year>"]
    evidence = {"classification": None, "suggested_classification": "Restricted",
        "human_review_required": True, "scope": {"kind": "full_table"},
        "columns": [{"column_name": name, "classification": None} for name in names]}
    html = presentation.sensitivity_presentation(evidence)
    assert "Dataset classification: <strong>Needs review</strong>" in html
    assert "<strong>Use at least Restricted until reviewed.</strong>" in html
    assert "<strong>Columns needing review (7):</strong>" in html
    assert "<li><strong>&lt;Year&gt;</strong></li>" in html and "<Year>" not in html
    assert all(f"<li><strong>{name}</strong></li>" in html for name in names[:-1])
    assert "and 1 more" not in html and "<dl>" not in html
    assert evidence["suggested_classification"] == "Restricted" and evidence["classification"] is None
