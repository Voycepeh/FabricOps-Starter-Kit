"""Standalone data sensitivity assessment of existing profile evidence."""

from __future__ import annotations

from collections.abc import Mapping

from fabricops_kit.data_contract.shared import assess_sensitivity_profile
from fabricops_kit.pipeline.shared import display_sensitivity_assessment


def assess_data_sensitivity(
    profile_result,
    *,
    description=None,
    column_definitions=None,
    target_classification=None,
    sensitive_linkage=None,
    ai_sample_values: bool | None = None,
    ai_model: str | None = None,
    ai_reasoning_effort: str | None = None,
    ai_verbosity: str | None = None,
    context=None,
):
    """Recommend sensitivity classifications from an existing statistical profile.

    Reuse a profile to display one dataset classification and a classification
    with a reason for each column. This Preview workflow uses the shared
    Governance AI engine and reads existing Metadata profiles and permitted
    samples. Results stay in-session. Manual assessment does not require the
    setup_pipeline sensitivity toggle. Opt-in orchestration uses this same engine
    after newly completed Standard profiles, or reuses the confirmed saved snapshot
    when profiling is not due. In the Data Contract, a steward can keep the assessment
    or override it with a rationale, then save and freeze.
    AI settings follow published authoring settings or notebook configuration,
    with the validated per-call overrides below. FabricOps attempts embedded
    Fabric AI automatically, without an enablement or endpoint approval switch.

    Parameters
    ----------
    profile_result : mapping
        A result from ``profile_table()`` or an orchestration ``profile_result``,
        or one canonical profile row. Supplied aggregate rows are reused. When
        only a governed asset reference is available, existing Metadata profiles
        may be read; missing profiles remain unavailable and are never regenerated.
        Statistical rows from profiling are detached from the source. Lazy Spark
        frequency DataFrames are excluded with a limitation to prevent source
        scans; detached frequency records supplied as lists may be reused.
    description : str, optional
        Business purpose of the dataset. Uses the applicable Contract description
        when omitted. Sharing descriptions with AI requires Governance permission.
    column_definitions : mapping, optional
        Column names mapped to descriptions or objects with ``description`` and
        ``category``. Categories describe meaning. Published Governance requirements
        guide AI assessment; no local category matcher classifies data.
    target_classification : str, optional
        Configured label to check against the recommended protective handling.
    sensitive_linkage : bool or None, optional
        Whether columns describe the same identifiable people. None leaves this
        business fact unverified. Applies to dataset assessments only.
    ai_sample_values : bool or None, default=None
        Automatically include an existing matching Metadata sample when Governance permits value sharing. True requires
        that permission explicitly; False opts out. Missing or stale samples are
        reported through ai_sample_status and ai_sample_reason. Samples are never
        collected from Engineering sources by this function. Names and descriptions
        retain their independent Governance sharing restrictions.
    ai_model : str, optional
        Per-call Fabric AI deployment override, matching widget_data_contract:
        ``gpt-5-mini`` or ``gpt-5.1``. None keeps the configured model.
    ai_reasoning_effort : str, optional
        Per-call reasoning override: ``minimal``, ``low``, ``medium`` or ``high``.
        None keeps the configured setting, as in widget_data_contract.
    ai_verbosity : str, optional
        Per-call verbosity override: ``low``, ``medium`` or ``high``. None keeps
        the configured setting. These options do not grant
        description or sample-sharing permission.
    context : dict, optional
        Existing FabricOps context and approved AI configuration. Uses the active
        notebook context when omitted. Metadata reads use its configured target.

    Returns
    -------
    dict
        Structured column and dataset recommendations, explanations, review
        flags, approved classifications, minimum handling, scope and limitations.
        Invalid AI JSON or assessment schemas are retried automatically, with
        at most three AI attempts. Every response must pass the same validation.
        ``schema_version`` is 1; ``assessment_id`` binds the validated AI response
        to this request. Recommendations remain provisional until Contract approval.
        ``assessment_mode`` is ``ai_only``. ``assessment_status`` is ``completed``
        when AI finishes or ``incomplete`` otherwise; ``ai_status`` identifies
        failures and ``limitations`` records missing context. ``ai_error_code`` and
        ``ai_error_message`` give a sanitised failure reason. Provider failures retain
        the assessment request and identity; no fallback classification is generated.
        ``ai_sample_status`` and ``ai_sample_reason`` report whether matching
        Metadata samples were used. The existing approved labels remain in
        the returned dictionary for Contract review.

    Notes
    -----
    All supplied eligible columns are assessed together, without a fixed column
    cap. Canonical profiling exclusions remove FabricOps technical/audit fields.
    The complete prompt must fit the 200,000-character request budget; exceeding
    it returns an explicit incomplete assessment without assessing a subset.
    The call displays the dataset recommendation, justification and steward review
    disclaimer, followed by the always-visible AI Suggested Sensitivity Assessment.
    Its three columns are Column, Suggested classification and Assessment reason.
    All column recommendations and complete reasons wrap naturally without
    truncation. Standalone assessment does not display statistical profiling;
    orchestration retains a separate statistical profile alongside the AI assessment.
    Rendering uses returned recommendations without another display-only read.
    Incomplete AI requests show their status and sanitised failure details.
    The returned assessment remains complete. Display failures never rerun assessment or prevent its return.
    Use the Data Contract's Classification fields to accept or override results.
    Only overrides need a rationale. Apply to draft, then Save draft and Freeze
    with the owning Data Steward (Lead) to approve. Embedded and manual external
    AI share a versioned response schema and review editor in Data Contract.
    Assessment provenance is retained inside the Contract payload. This function does not write Metadata or Contracts.

    Raises
    ------
    TypeError
        If the profile is not a canonical row or result mapping.
    ValueError
        If switches, business context, profile identities or policy settings are
        invalid, or sample sharing lacks the required Governance permissions.

    Examples
    --------
    Reuse a profile without another profiling scan. The assessment output shows
    the dataset recommendation and AI column table; statistics stay in the profile:

    >>> profile = profile_table(store="Bronze", schema="demo", table_name="employees")
    >>> assessment = assess_data_sensitivity(profile)
    >>> assessment["ai_status"]
    'completed'

    See Also
    --------
    profile_table, widget_data_contract, widget_data_steward

    """
    if ai_sample_values is not None and type(ai_sample_values) is not bool:
        raise ValueError("ai_sample_values must be a boolean or None.")
    # Frequency DataFrames may retain a lazy Engineering source query. Only
    # detached frequency records are safe to reuse in this standalone workflow.
    frequency = profile_result.get("frequency_profile") if isinstance(profile_result, Mapping) else None
    deferred_frequency = frequency is not None and hasattr(frequency, "sparkSession")
    evidence = {**profile_result, "frequency_profile": None} if deferred_frequency else profile_result
    result = assess_sensitivity_profile(
        evidence,
        description=description,
        column_definitions=column_definitions,
        target_classification=target_classification,
        sensitive_linkage=sensitive_linkage,
        ai_sample_values=ai_sample_values,
        ai_model=ai_model,
        ai_reasoning_effort=ai_reasoning_effort,
        ai_verbosity=ai_verbosity,
        persist_ai_usage=False,
        context=context,
    )
    if deferred_frequency:
        result = {**result, "limitations": [*result.get("limitations", []), "lazy_frequency_values_not_reused"]}
    display_sensitivity_assessment(result, evidence)
    return result
