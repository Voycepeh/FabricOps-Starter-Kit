# `assess_data_sensitivity`

<p class="reference-catalogue-item-meta reference-catalogue-item-badges reference-lifecycle-badges">
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-preview reference-lifecycle-chip-prominent">Preview</span>
</p>

> This function is available for evaluation but is not part of the supported Live release contract. It may change without backward-compatibility guarantees.

Explicitly assess an existing profile with the shared sensitivity skill.


## Usage notes

Request AI-assisted sensitivity recommendations, or deterministic policy diagnostics, without profiling again.


## Example usage

<div class="reference-example-usage" markdown="1">

```python
profile = profile_table(dataframe=orders_df)
assessment = assess_data_sensitivity(profile, use_ai=True)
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
    use_ai=True,
    sensitive_linkage=None,
    ai_sample_values=False,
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
| `column_definitions` | `mapping` | No | `None` | Column names mapped to descriptions or objects with ``description`` and ``category``. Categories describe meaning; only configured policy mappings establish deterministic classification requirements. |
| `target_classification` | `str` | No | `None` | Configured label to check against the recommended protective handling. |
| `use_ai` | `bool` | No | `True` | Request semantic assessment through the configured, approved Fabric AI endpoint. Unavailable, denied or invalid AI responses produce explicit ``ai_status`` and review findings; they never count as completed AI assessment. False returns deterministic policy diagnostics only. |
| `sensitive_linkage` | `bool or None` | No | `None` | Whether columns describe the same identifiable people. None leaves this business fact unverified. Applies to dataset assessments only. |
| `ai_sample_values` | `bool` | No | `False` | Include only an existing matching Metadata sample, with separate Governance permission for endpoint and value sharing. Requires use_ai. Never collects source rows. Names and descriptions respect the existing Governance sharing restrictions independently of this switch. |
| `context` | `dict` | No | `None` | Existing FabricOps context and approved AI configuration. Uses the active notebook context when omitted. Metadata reads use its configured target. |

</div>

## Advanced examples

<div class="reference-example-usage" markdown="1">

Reuse a profile without another profiling scan:

```python
profile = profile_table(store="Bronze", schema="demo", table_name="employees")
assessment = assess_data_sensitivity(profile, use_ai=True)
assessment["ai_status"]
```

```text
'completed'
```

Run explicit policy diagnostics without AI:

```python
diagnostics = assess_data_sensitivity(profile, use_ai=False)
diagnostics["assessment_mode"]
```

```text
'policy_diagnostics'
```

</div>

## Returns

dict
    Structured column and dataset recommendations, explanations, review
    flags, approved classifications, minimum handling, scope and limitations.
    ``assessment_mode`` distinguishes ``ai_assisted`` requests from
    ``policy_diagnostics``. ``assessment_status`` is ``completed`` only when
    the requested AI assessment completed, ``incomplete`` otherwise, or
    ``diagnostics_only`` for deterministic diagnostics. Always inspect
    ``ai_status``, ``human_review_required`` and ``limitations`` before use.
    Recommendations remain provisional and require Data Steward review.

## Raises / Errors

TypeError
    If the profile is not a canonical row or result mapping.
ValueError
    If switches, business context, profile identities or policy settings are
    invalid, or sample sharing lacks the required Governance permissions.

## Behavior and scope

<div class="reference-docstring-intro" markdown="1">

This explicit Preview workflow reuses the canonical sensitivity assessment
skill and shared Governance engine. It never calls a profiler, scans an
Engineering source, approves a Data Contract, or changes approved labels.
Routine Read, Write and ``profile_table()`` only collect profile metrics;
contract validation and protective treatments remain active in Engineering.

</div>

## See also

No related guides documented.

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/pipeline/assess_data_sensitivity.py:10`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/pipeline/assess_data_sensitivity.py#L10-L130">View on GitHub</a>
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


</details>
