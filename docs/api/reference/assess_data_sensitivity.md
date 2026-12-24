# `assess_data_sensitivity`

<p class="reference-catalogue-item-meta reference-catalogue-item-badges reference-lifecycle-badges">
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-preview reference-lifecycle-chip-prominent">Preview</span>
</p>

> This function is available for evaluation but is not part of the supported Live release contract. It may change without backward-compatibility guarantees.

Explicitly assess an existing profile with the shared sensitivity skill.


## Usage notes

Request AI-assisted sensitivity recommendations, without profiling again.


## Example usage

<div class="reference-example-usage" markdown="1">

```python
profile = profile_table(dataframe=orders_df)
assessment = assess_data_sensitivity(profile)
```

</div>


<details class="reference-signature-details" markdown="1">
<summary>Signature</summary>

## Signature

<div class="reference-api-definition" markdown="1">

```python
def assess_data_sensitivity(
    profile_result,
    *,
    description=None,
    column_definitions=None,
    target_classification=None,
    sensitive_linkage=None,
    ai_sample_values: bool | None=None,
    ai_model: str | None=None,
    ai_reasoning_effort: str | None=None,
    ai_verbosity: str | None=None,
    context=None,
):
```

</div>

</details>

## Parameters

Required describes the Python signature. An optional parameter may still be needed for the selected mode or identity form; see its description. `—` means no signature default.

<div class="reference-input-table" markdown="1">

| Parameter | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `profile_result` | `mapping` | Yes | `—` | A result from ``profile_table()`` or an orchestration ``profile_result``, or one canonical profile row. Supplied aggregate rows are reused. When only a governed asset reference is available, existing Metadata profiles may be read; missing profiles remain unavailable and are never regenerated. Statistical rows from profiling are detached from the source. Lazy Spark frequency DataFrames are excluded with a limitation to prevent source scans; detached frequency records supplied as lists may be reused. |
| `description` | `str` | No | `None` | Business purpose of the dataset. Uses the applicable Contract description when omitted. Sharing descriptions with AI requires Governance permission. |
| `column_definitions` | `mapping` | No | `None` | Column names mapped to descriptions or objects with ``description`` and ``category``. Categories describe meaning. Published Governance requirements guide AI assessment; no local category matcher classifies data. |
| `target_classification` | `str` | No | `None` | Configured label to check against the recommended protective handling. |
| `sensitive_linkage` | `bool or None` | No | `None` | Whether columns describe the same identifiable people. None leaves this business fact unverified. Applies to dataset assessments only. |
| `ai_sample_values` | `bool \| None` | No | `None` | Automatically include an existing matching Metadata sample when Governance permits value sharing. True requires that permission explicitly; False opts out. Missing or stale samples are reported through ai_sample_status and ai_sample_reason. Samples are never collected from Engineering sources by this function. Names and descriptions retain their independent Governance sharing restrictions. |
| `ai_model` | `str \| None` | No | `None` | Per-call Fabric AI deployment override, matching widget_data_contract: ``gpt-5-mini`` or ``gpt-5.1``. None keeps the configured model. |
| `ai_reasoning_effort` | `str \| None` | No | `None` | Per-call reasoning override: ``minimal``, ``low``, ``medium`` or ``high``. None keeps the configured setting, as in widget_data_contract. |
| `ai_verbosity` | `str \| None` | No | `None` | Per-call verbosity override: ``low``, ``medium`` or ``high``. None keeps the configured setting. These options do not grant description or sample-sharing permission. |
| `context` | `dict` | No | `None` | Existing FabricOps context and approved AI configuration. Uses the active notebook context when omitted. Metadata reads use its configured target. |

</div>

## Advanced examples

<div class="reference-example-usage" markdown="1">

Reuse a profile without another profiling scan. The assessment output shows
the dataset recommendation and AI column table; statistics stay in the profile:

```python
profile = profile_table(store="Bronze", schema="demo", table_name="employees")
assessment = assess_data_sensitivity(profile)
assessment["ai_status"]
```

```text
'completed'
```

</div>

## Returns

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

## Raises / Errors

TypeError
    If the profile is not a canonical row or result mapping.
ValueError
    If switches, business context, profile identities or policy settings are
    invalid, or sample sharing lacks the required Governance permissions.

## Notes

<div class="reference-docstring-notes" markdown="1">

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

</div>

## Behavior and scope

<div class="reference-docstring-intro" markdown="1">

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

</div>

## See also

No related guides documented.

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/pipeline/assess_data_sensitivity.py:11`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/pipeline/assess_data_sensitivity.py#L11-L165">View on GitHub</a>
</div>


<details class="reference-implementation-details" markdown="1">
<summary>Maintainer architecture details</summary>

## Contract impact

| Property | Value |
| --- | --- |
| Lifecycle | <span class="reference-chip reference-lifecycle-chip reference-lifecycle-preview">Preview</span> |
| Live since | — |
| Discontinued in | — |
| Contract classification | Preview public function |
| Contract risk | Preview |
| Live-critical dependencies | 0 |

### Release history

| Status | Version |
| --- | --- |
| Preview | 0.5.2 |
| Preview | 0.5.3 |
| Preview | 0.5.4 |
| Preview | 0.5.5 |


</details>
