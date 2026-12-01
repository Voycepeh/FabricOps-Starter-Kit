"""Standalone data sensitivity assessment of existing profile evidence."""

from __future__ import annotations

from collections.abc import Mapping

from fabricops_kit.data_contract.shared import assess_sensitivity_profile


def assess_data_sensitivity(
    profile_result,
    *,
    description=None,
    column_definitions=None,
    target_classification=None,
    use_ai=True,
    sensitive_linkage=None,
    ai_sample_values=False,
    context=None,
):
    """Recommend sensitivity classifications from an existing statistical profile.

    This explicit Preview workflow reuses the canonical sensitivity assessment
    skill and shared Governance engine. It never calls a profiler, scans an
    Engineering source, approves a Data Contract, or changes approved labels.
    Routine Read, Write and ``profile_table()`` only collect profile metrics;
    contract validation and protective treatments remain active in Engineering.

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
        ``category``. Categories describe meaning; only configured policy
        mappings establish deterministic classification requirements.
    target_classification : str, optional
        Configured label to check against the recommended protective handling.
    use_ai : bool, default=True
        Request semantic assessment through the configured, approved Fabric AI
        endpoint. Unavailable, denied or invalid AI responses produce explicit
        ``ai_status`` and review findings; they never count as completed AI
        assessment. False returns deterministic policy diagnostics only.
    sensitive_linkage : bool or None, optional
        Whether columns describe the same identifiable people. None leaves this
        business fact unverified. Applies to dataset assessments only.
    ai_sample_values : bool, default=False
        Include only an existing matching Metadata sample, with separate
        Governance permission for endpoint and value sharing. Requires use_ai.
        Never collects source rows. Names and descriptions respect the existing
        Governance sharing restrictions independently of this switch.
    context : dict, optional
        Existing FabricOps context and approved AI configuration. Uses the active
        notebook context when omitted. Metadata reads use its configured target.

    Returns
    -------
    dict
        Structured column and dataset recommendations, explanations, review
        flags, approved classifications, minimum handling, scope and limitations.
        ``assessment_mode`` distinguishes ``ai_assisted`` requests from
        ``policy_diagnostics``. ``assessment_status`` is ``completed`` only when
        the requested AI assessment completed, ``incomplete`` otherwise, or
        ``diagnostics_only`` for deterministic diagnostics. Always inspect
        ``ai_status``, ``human_review_required`` and ``limitations`` before use.
        Recommendations remain provisional and require Data Steward review.

    Raises
    ------
    TypeError
        If the profile is not a canonical row or result mapping.
    ValueError
        If switches, business context, profile identities or policy settings are
        invalid, or sample sharing lacks the required Governance permissions.

    Examples
    --------
    Reuse a profile without another profiling scan:

    >>> profile = profile_table(store="Bronze", schema="demo", table_name="employees")
    >>> assessment = assess_data_sensitivity(profile, use_ai=True)
    >>> assessment["ai_status"]
    'completed'

    Run explicit policy diagnostics without AI:

    >>> diagnostics = assess_data_sensitivity(profile, use_ai=False)
    >>> diagnostics["assessment_mode"]
    'policy_diagnostics'

    See Also
    --------
    profile_table, widget_data_contract, widget_sensitivity_settings

    """
    if type(use_ai) is not bool:
        raise ValueError("use_ai must be a boolean.")
    if type(ai_sample_values) is not bool:
        raise ValueError("ai_sample_values must be a boolean.")
    if ai_sample_values and not use_ai:
        raise ValueError("ai_sample_values requires use_ai=True.")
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
        use_ai=use_ai,
        sensitive_linkage=sensitive_linkage,
        ai_sample_values=ai_sample_values,
        context=context,
    )
    if deferred_frequency:
        result = {**result, "limitations": [*result.get("limitations", []), "lazy_frequency_values_not_reused"]}
    return {**result, "assessment_mode": "ai_assisted" if use_ai else "policy_diagnostics",
            "assessment_status": ("completed" if result.get("ai_status") == "completed" else "incomplete")
            if use_ai else "diagnostics_only"}
