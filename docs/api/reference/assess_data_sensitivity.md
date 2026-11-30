# `assess_data_sensitivity`

<p class="reference-catalogue-item-meta reference-catalogue-item-badges reference-lifecycle-badges">
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-preview reference-lifecycle-chip-prominent">Preview</span>
</p>

> This function is available for evaluation but is not part of the supported Live release contract. It may change without backward-compatibility guarantees.

Assess personal and non-personal data sensitivity using profile and verified governance evidence.


## Usage notes

Use with a configured table or file selection, after profiling, or during Data Contract authoring.


## Example usage

<div class="reference-example-usage" markdown="1">

```python
assessment = assess_data_sensitivity(profile_result, column_definitions={'salary': {'category': 'payroll'}})
```

</div>


<details class="reference-signature-details" markdown="1">
<summary>Signature</summary>

## Signature

<div class="reference-api-definition" markdown="1">

```python
def assess_data_sensitivity(
    profile_result=None,
    description=None,
    column_definitions=None,
    target_classification=None,
    use_ai=False,
    *,
    dataframe=None,
    store: str | None=None,
    schema: str | None=None,
    table_name: str | None=None,
    table_id: str | None=None,
    relative_path: str | None=None,
    file_format: str | None=None,
    read_options: dict | None=None,
    sensitive_linkage=None,
    show_policy=False,
    policy_override=None,
    context=None,
) -> dict:
```

</div>

</details>

## Parameters

Required describes the Python signature. An optional parameter may still be needed for the selected mode or identity form; see its description. `—` means no signature default.

<div class="reference-input-table" markdown="1">

| Parameter | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `profile_result` | `dict or pyspark.sql.Row` | No | `None` | A canonical column profile, a profile_table() result, or the profile_result from an orchestrated Read or Write. Omit when supplying a direct source. |
| `description` | `str` | No | `None` | Current business description of the selected column or dataset. |
| `column_definitions` | `mapping` | No | `None` | Column names mapped to draft descriptions or objects with a description and a configured category. |
| `target_classification` | `str` | No | `None` | A configured label. A lower target can produce treatment recommendations. |
| `use_ai` | `bool` | No | `False` | Request optional assistance when the configured Fabric AI endpoint is approved. |
| `dataframe` | `pyspark.sql.DataFrame` | No | `None` | Data within the scope of a supplied profile for explicit local detector and group checks. |
| `store` | `str \| None` | No | `None` | Configured store key for a direct table or file source. |
| `schema` | `str \| None` | No | `None` | Physical schema for a direct table when the store uses schemas. |
| `table_name` | `str \| None` | No | `None` | Physical table name. Supply with ``store`` and optional ``schema``. |
| `table_id` | `str \| None` | No | `None` | Canonical governed table identity. Supply instead of physical coordinates. |
| `relative_path` | `str \| None` | No | `None` | File, folder, or wildcard selector beneath the configured Lakehouse Files root. |
| `file_format` | `str \| None` | No | `None` | Required with ``relative_path`` and ``store``. |
| `read_options` | `dict \| None` | No | `None` | Format-specific reader options for the file selection. |
| `sensitive_linkage` | `bool` | No | `None` | Dataset evidence that sensitive information can (True) or cannot (False) be attributed to individuals or a sensitive group. Omit when unknown. A negative declaration does not override scan findings. |
| `show_policy` | `bool` | No | `False` | Print the active classification and review table before assessment. |
| `policy_override` | `GovernanceConfig` | No | `None` | Test an explicit candidate policy for this call. This does not adopt or save the policy. |
| `context` | `dict` | No | `None` | Existing FabricOps notebook configuration and Metadata routing. |

</div>

## Advanced examples

<div class="reference-example-usage" markdown="1">

```python
assess_data_sensitivity(
    {"COLUMN_NAME": "amount", "DATA_TYPE": "decimal(12,2)"},
    description="Monthly staff base salary",
)["human_review_required"]
```

```text
True
```

</div>

## Returns

dict
    Findings include observed scope, nullable classification, approved
    dataset classification, minimum handling, review flags, provenance,
    and conditional treatments. The assessed classification describes the
    observed data. The approved classification remains a handling floor.

## Raises / Errors

ValueError
    If definitions, target classification, profile coverage, or scan scope are invalid.

## Behavior and scope

<div class="reference-docstring-intro" markdown="1">

Reuse an existing profile or run standard profiling on a configured table
or Lakehouse file selection. Direct table profiling can write normal Catalogue
and profile metadata. File profiling returns an in-memory profile. Column
definitions can be descriptions or objects with
``description`` and a policy-defined ``category``. An optional Spark DataFrame
supplies explicit local scan evidence and must represent the assessed scope.
AI assistance requires opt-in and configured access. The returned findings
are advisory and preserve applicable minimum handling. Assessment does not
modify data, Contracts or classifications.

</div>

## See also

- [Sensitive data decisions](../../governance.md#sensitive-data-discovery-classification-and-treatment)

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/data_contract/assess_data_sensitivity.py:75`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/data_contract/assess_data_sensitivity.py#L75-L482">View on GitHub</a>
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
