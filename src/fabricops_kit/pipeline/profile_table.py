"""Public owner for notebook-facing statistical and frequency profiling."""

from __future__ import annotations

from typing import Any

from fabricops_kit.pipeline.shared import (
    ExecutionSummary, annotate_profile_sensitivity, display_sensitivity_assessment,
    display_profile_presentations, execute_table_profile,
)


def profile_table(
    *,
    dataframe=None,
    store: str | None = None,
    schema: str | None = None,
    table_name: str | None = None,
    table_id: str | None = None,
    relative_path: str | None = None,
    file_format: str | None = None,
    read_options: dict[str, Any] | None = None,
    grain_discovery_enabled: bool = False,
    grain_discovery_max_columns: int = 3,
    grain_discovery_max_candidates: int = 8,
    frequency_columns=None,
    data_sample_enabled: bool = False,
    frequency_enabled: bool = False, frequency_top_n: int | None = 5,
    frequency_max_distinct_percent: float | None = 80.0,
    assess_sensitivity: bool = False,
    sensitivity_options: dict[str, Any] | None = None,
    context=None,
    verbose: bool = True,
):
    """Profile a Spark DataFrame, a governed physical table, or Lakehouse files.

    Spark is resolved automatically from the existing execution session (or the
    supplied DataFrame). No session is created; Spark-dependent work raises
    ``RuntimeError`` when no session is available.

    FabricOps calculates the canonical statistical profile and, when enabled,
    frequency distribution close to the data. Supplied DataFrames and physical
    Lakehouse tables use PySpark; physical Warehouse tables use SQL pushdown for
    the calculations while normalizing reported ``DATA_TYPE`` values to the
    canonical PySpark schema vocabulary used by downstream schema and Guardrail
    checks. An identity may be supplied as a
    canonical ``table_id`` or as ``store``, optional ``schema``, and
    ``table_name``. When an identity is present, FabricOps associates the
    result with that governed table and persists Catalogue, profile, and
    frequency metadata. A Lakehouse file selection uses the configured Files
    root and returns the file asset identity without writing Catalogue or profile
    metadata. A DataFrame supplied on its own is profiled without metadata writes.
    Enable sensitivity assessment to evaluate the same profile using the current
    policy and applicable Data Contract evidence. The assessment is advisory.

    Parameters
    ----------
    dataframe : pyspark.sql.DataFrame, optional
        Supply a Spark DataFrame, a physical table identity, or a file selection.
        A DataFrame supplied with a table identity replaces the physical table read.
    store : str, optional
        Configured physical store key. Supply with ``table_name`` and optional
        ``schema``, or with ``relative_path`` and ``file_format`` for Lakehouse files.
    schema : str, optional
        Physical schema when the configured store uses schemas.
    table_name : str, optional
        Physical table name. Required with ``store`` when ``table_id`` is
        omitted.
    table_id : str, optional
        Canonical governed table identity, mutually exclusive with physical
        coordinates.
    relative_path : str, optional
        File, folder, or wildcard selector beneath the configured Lakehouse Files
        root. File inputs are mutually exclusive with a DataFrame or table identity.
    file_format : {"csv", "json", "parquet", "excel"}, optional
        Required with ``relative_path``. Uses the corresponding Lakehouse reader.
    read_options : dict, optional
        Format-specific reader options. The configured file location and context
        cannot be overridden.
    grain_discovery_enabled : bool, default=False
        Whether to discover candidate Grain keys for a governed table. False
        skips discovery queries and preserves saved Catalogue candidates.
        The caller controls when to enable discovery; no scheduling is applied.
        This option does not disable contract Grain checks. DataFrame-only
        profiling does not discover or persist candidates.
    grain_discovery_max_columns : int, default=3
        Maximum columns in a candidate key. 1 checks single columns only; 2
        also checks pairs. Must be a positive integer. Wider searches can be costly.
    grain_discovery_max_candidates : int, default=8
        Maximum candidate keys to retain at the smallest valid key width.
        Must be a positive integer. Discovery stops after enough keys are found;
        this limit does not cap work when no valid key exists.
    frequency_columns : sequence of str, optional
        Columns to frequency profile. ``None`` automatically selects eligible
        scalar columns; an empty sequence skips frequency profiling.
    data_sample_enabled : bool, default=False
        Publish a bounded eight-row Metadata sample with a successful Standard
        profile when snapshot identity is safe. Disabled pending workload verification.
        Unsupported paths record an omission; no sample-size setting is exposed.
        Raw sensitive values may be retained in METADATA_DATA_SAMPLE. Configure
        scoped sample-table access before opting in. Capture failures are isolated.
    frequency_enabled : bool, default=False
        Whether to calculate frequency distributions for this call. False skips all
        frequency columns. The caller controls when to enable frequency profiling.
    frequency_top_n : int or None, default=5
        Ranked values to retain per frequency column. ``None`` retains all.
    frequency_max_distinct_percent : float or None, default=80.0
        Maximum distinct-per-non-null percentage for automatically selected
        columns. ``None`` disables the cardinality filter.
    assess_sensitivity : bool, default=False
        Include advisory column and dataset classifications, PII findings, minimum
        handling and any review flags. Uses the profile from this call.
    sensitivity_options : dict, optional
        Optional assessment settings. Supported keys are ``description``,
        ``column_definitions``, ``target_classification``, ``sensitive_linkage``,
        ``show_policy``, ``use_ai``, ``scan_values``, and ``ai_sample_values``.
        Column definitions map names to descriptions or objects with a description
        and category. Categories describe meaning; only explicit Governance mappings
        assign protection. Without authority or AI, unfamiliar meanings remain
        unresolved. ``scan_values=True`` uses a supplied DataFrame for extra local
        checks. ``use_ai=True`` applies the versioned assessment skill and requires an approved
        and configured endpoint. Teaching examples are not classification rules.
        ``ai_sample_values=True`` requires explicit Governance permission for the
        AI endpoint and value use. It reads the exact matching Metadata sample;
        it never collects source rows for AI. Never enabled by default.
    context : dict, optional
        Explicit pipeline context; Dry Run returns profiles without persistence.
    verbose : bool, optional
        Expand the PROFILE execution summary when True. Statistical results display
        automatically even when False. With sensitivity assessment enabled, show
        the dataset classification and its reasons first, then add classifications,
        minimum handling and assessment reasons to the statistical table.

    Returns
    -------
    dict
        ``profile`` contains the canonical statistical Spark DataFrame and
        ``frequency_profile`` contains the applicable canonical frequency
        Spark DataFrame, or ``None`` when no columns were selected. Governed
        ``profile`` rows additionally contain persisted snapshot identities
        and audit fields. When a table identity or file selector is supplied, ``profile_scope``,
        ``profiling_max_rows`` and ``assessment_reference`` identify the coverage,
        limit and subject for Data Sensitivity Assessment. When a physical
        Lakehouse read can be pinned, ``delta_version`` identifies the version
    used to calculate the profile. ``delta_table_id`` additionally identifies
    the Delta table when available, distinguishing a recreated table from its
    predecessor even when version numbers match.
        ``sensitivity_assessment`` is present when requested.
        With sample publication enabled, ``data_sample`` contains only its Metadata
        reference, status and omission/failure reason; raw rows are stored separately.

    Notes
    -----
    Statistical results display automatically using native Fabric notebook display
    when available, with an HTML table fallback. Sensitivity assessment adds
    column classifications to the statistical preview after an advisory summary;
    no manual display call is needed. The preview contains at most 100
    column rows and 120 characters per text cell; returned DataFrames are complete.
    Coverage is labelled as a complete table, supplied DataFrame, or bounded
    selection, with Dry Run identified separately. Display failures do not fail
    successful profiling. Grain discovery and frequency remain opt-in.

    The result also includes ``row_count``, reused from an existing aggregate
    when available (None otherwise). No additional Spark job is run for this
    metric. It describes the profiled dataset, not rows committed by a writer.

    Raises
    ------
    ValueError
        If identity inputs conflict or are incomplete, neither a DataFrame nor
        identity is supplied, frequency settings or discovery limits are invalid, or the resolved
        store is unsupported.
    RuntimeError
        If a governed metadata write requires unavailable Delta support.

    Maintainer Notes
    ----------------
    The orchestration performs these mechanical steps:

    1. Validate and resolve the optional canonical governed identity.
    2. Use the supplied DataFrame exactly, read a physical Lakehouse table into
       Spark, or keep physical Warehouse aggregation in Warehouse SQL.
    3. Calculate canonical statistical metrics with the selected backend.
    4. Select eligible frequency columns and calculate exact grouped counts,
       including null as a frequency value.
    5. When governed, create stable table and column identities, replace rows
       in ``METADATA_DATA_PROFILED`` and
       ``METADATA_DATA_PROFILED_FREQUENCY`` idempotently for the current
       Fabric activity, then update
       ``METADATA_DATA_CATALOGUE``.
    6. Return both profiling outputs. DataFrame-only mode performs no metadata
       writes and never invents a ``table_id``.

    A retry in the same Fabric activity reuses the snapshot and row identities
    and replaces that snapshot rather than appending duplicates. Catalogue is
    updated only after both profile components succeed; its table-level
    ``_activity_id`` and non-null ``last_profiled_at`` identify the completed
    snapshot for readers. A same-activity retry first clears that completion
    marker. If a later stage fails, snapshot removal is best-effort hygiene:
    Catalogue remains authoritative even if cleanup also fails, and the
    original profiling error is preserved. A later activity receives a
    distinct snapshot identity.

    Examples
    --------
    Profile an arbitrary DataFrame without persistence:

    >>> result = profile_table(dataframe=raw_df)
    >>> statistical_profile = result["profile"]
    >>> frequencies = result["frequency_profile"]

    Profile a governed complete physical table without knowing its store kind:

    >>> result = profile_table(store="Bronze", schema="dbo", table_name="orders")

    Profile a CSV selection without writing profiling metadata:

    >>> result = profile_table(store="Bronze", relative_path="incoming/orders.csv", file_format="csv")

    Profile and assess a table in the same call:

    >>> result = profile_table(store="Bronze", schema="dbo", table_name="orders", assess_sensitivity=True)
    >>> assessment = result["sensitivity_assessment"]

    Profile a transformed DataFrame against an explicit governed identity:

    >>> result = profile_table(dataframe=transformed_df, table_id=target_table_id)

    Limit discovery to single columns and pairs, retaining up to two candidates:

    >>> result = profile_table(
    ...     table_id=target_table_id,
    ...     grain_discovery_enabled=True,
    ...     grain_discovery_max_columns=2, grain_discovery_max_candidates=2,
    ... )

    Refresh statistics while retaining saved key candidates and skipping frequency:

    >>> result = profile_table(
    ...     table_id=target_table_id,
    ...     grain_discovery_enabled=False, frequency_enabled=False,
    ... )

    See Also
    --------
    orchestrate_read, orchestrate_write, read_lakehouse_csv, read_lakehouse_excel,
    read_lakehouse_json, read_lakehouse_parquet

    """
    if not isinstance(assess_sensitivity, bool):
        raise ValueError("assess_sensitivity must be a boolean.")
    if sensitivity_options is not None and (not assess_sensitivity or not isinstance(sensitivity_options, dict)):
        raise ValueError("sensitivity_options must be a dict and requires assess_sensitivity=True.")
    options = dict(sensitivity_options or {})
    allowed = {"description", "column_definitions", "target_classification", "sensitive_linkage",
               "show_policy", "use_ai", "ai_sample_values"}
    scan_values = options.pop("scan_values", False)
    if options.keys() - allowed:
        raise ValueError("Unsupported sensitivity_options. See profile_table for the supported settings.")
    if any(not isinstance(options.get(name, False), bool) for name in ("show_policy", "use_ai")):
        raise ValueError("show_policy and use_ai must be booleans.")
    if not isinstance(scan_values, bool) or (scan_values and dataframe is None):
        raise ValueError("scan_values must be a boolean and requires a supplied DataFrame when enabled.")
    if type(options.get("ai_sample_values", False)) is not bool or (
            options.get("ai_sample_values") and not options.get("use_ai")):
        raise ValueError("ai_sample_values requires use_ai=True; value evidence is loaded only from Metadata.")
    summary = ExecutionSummary("PROFILE", verbose=verbose)
    presentations = []
    result = execute_table_profile(
        dataframe=dataframe,
        store=store,
        schema=schema,
        table_name=table_name,
        table_id=table_id,
        relative_path=relative_path,
        file_format=file_format,
        read_options=read_options,
        grain_discovery_enabled=grain_discovery_enabled,
        grain_discovery_max_columns=grain_discovery_max_columns,
        grain_discovery_max_candidates=grain_discovery_max_candidates,
        frequency_columns=frequency_columns,
        data_sample_enabled=data_sample_enabled,
        frequency_enabled=frequency_enabled,
        frequency_top_n=frequency_top_n,
        frequency_max_distinct_percent=frequency_max_distinct_percent,
        context=context,
        verbose=False,
        presentations=presentations,
        include_presentation=True,
    )
    if assess_sensitivity:
        from fabricops_kit.data_contract.shared import assess_sensitivity_profile

        evidence = result if "profile_scope" in result else {"profile_scope": "supplied_dataframe", **result}
        result["sensitivity_assessment"] = assess_sensitivity_profile(
            evidence, dataframe=dataframe if scan_values else None,
            context=context, **options,
        )
    summary.finish([
        ("Input", table_id or ".".join(str(value) for value in (store, schema, table_name) if value)
         or relative_path or "Supplied DataFrame"),
        ("Statistical profile", "Calculated"),
        ("Frequency profile", "Calculated" if result.get("frequency_profile") is not None else "Skipped"),
        ("Sensitivity assessment", "Calculated · advisory" if assess_sensitivity else "Not requested"),
    ])
    if assess_sensitivity:
        display_sensitivity_assessment(result["sensitivity_assessment"])
        annotate_profile_sensitivity(presentations, result["sensitivity_assessment"])
    display_profile_presentations(presentations)
    return result
