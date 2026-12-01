# `widget_sensitivity_settings`

<p class="reference-catalogue-item-meta reference-catalogue-item-badges reference-lifecycle-badges">
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-preview reference-lifecycle-chip-prominent">Preview</span>
</p>

> This function is available for evaluation but is not part of the supported Live release contract. It may change without backward-compatibility guarantees.

Review, test, and publish the shared sensitivity policy.

<p class="reference-catalogue-item-meta reference-catalogue-item-badges">
<span class="reference-chip">01_governance</span>
</p>

## Usage notes

Open in Governance to inspect the defaults or edit and test a shared policy.


## Example usage

<div class="reference-example-usage" markdown="1">

```python
settings = widget_sensitivity_settings()
```

</div>

<details class="reference-signature-details" markdown="1">
<summary>Signature</summary>

## Signature

<div class="reference-api-definition" markdown="1">

```python
def widget_sensitivity_settings(
    *,
    profile_result=None,
    context=None,
    ai_model: str | None=None,
    ai_reasoning_effort: str | None=None,
    ai_verbosity: str | None=None,
) -> dict:
```

</div>

</details>

## Parameters

Required describes the Python signature. An optional parameter may still be needed for the selected mode or identity form; see its description. `—` means no signature default.

<div class="reference-input-table" markdown="1">

| Parameter | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `profile_result` | `dict or pyspark.sql.Row` | No | `None` | Existing profile evidence; otherwise select a Metadata profile snapshot. |
| `context` | `dict` | No | `None` | Fabric notebook configuration and Metadata routing. |
| `ai_model` | `str \| None` | No | `None` | Built-in Fabric model override, as in ``widget_data_contract``. |
| `ai_reasoning_effort` | `str \| None` | No | `None` | Reasoning effort override, as in ``widget_data_contract``. |
| `ai_verbosity` | `str \| None` | No | `None` | Verbosity override. Omitted overrides use saved Data Contract AI settings, then ``GOVERNANCE_CONFIG.ai_enrichment`` and package defaults. |

</div>

## Returns

dict
    Rendered widget, editable controls and explicit authoring actions.
    Retain this instance for ``ai_settings``, ``ai_usage`` and ``_ai_diagnostics``.
    Opening the widget makes no AI requests. Logs shows measured usage.

## Raises / Errors

Not documented yet

## Behavior and scope

<div class="reference-docstring-intro" markdown="1">

Manual, imported and optional AI drafts use the same safe validator. Names
and patterns suggest handling; the Data Steward approves the Data Contract.
Advanced settings retain published category policies and ranked levels.

</div>

## See also

No related guides documented.

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/widgets/widget_sensitivity_settings.py:19`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/widgets/widget_sensitivity_settings.py#L19-L512">View on GitHub</a>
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
