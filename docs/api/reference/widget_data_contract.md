# `widget_data_contract`

<p class="reference-catalogue-item-meta reference-catalogue-item-badges reference-lifecycle-badges">
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-preview reference-lifecycle-chip-prominent">Preview</span>
</p>

> This function is available for evaluation but is not part of the supported Live release contract. It may change without backward-compatibility guarantees.

Create or reopen and author one agreement-free, table-centric Data Contract draft.

<p class="reference-catalogue-item-meta reference-catalogue-item-badges">
<span class="reference-chip">01_governance</span>
</p>

## Usage notes

Use as the primary UX for preparing and freezing one governed table’s next Data Contract version.


## Example usage

<div class="reference-example-usage" markdown="1">

```python
state = widget_data_contract(table_id="table-orders", ai_model="gpt-5.1", ai_reasoning_effort="high")
state["refresh_manifest"]()
```

</div>

<details class="reference-signature-details" markdown="1">
<summary>Signature</summary>

## Signature

<div class="reference-api-definition" markdown="1">

```python
def widget_data_contract(
    *,
    table_id: str | None=None,
    contract_version: int | None=None,
    context: Any=None,
    ai_model: str | None=None,
    ai_reasoning_effort: str | None=None,
    ai_verbosity: str | None=None,
) -> dict[str, Any]:
```

</div>

</details>

## Parameters

Required describes the Python signature. An optional parameter may still be needed for the selected mode or identity form; see its description. `—` means no signature default.

<div class="reference-input-table" markdown="1">

| Parameter | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `table_id` | `str \| None` | No | `None` | Initial canonical governed dataset identity, applied after Workspace and Store selection. |
| `contract_version` | `int \| None` | No | `None` | Initial exact lifecycle version. If omitted, choose a version or New draft explicitly. |
| `context` | `Any` | No | `None` | FabricOps runtime context normally established by ``00_env_config``. |
| `ai_model` | `str \| None` | No | `None` | Built-in Fabric model: ``gpt-5-mini`` or ``gpt-5.1``. Overrides configuration. |
| `ai_reasoning_effort` | `str \| None` | No | `None` | ``minimal``, ``low``, ``medium``, or ``high``. Overrides configuration. |
| `ai_verbosity` | `str \| None` | No | `None` | ``low``, ``medium``, or ``high``. Overrides configuration. None uses configuration. Omitted overrides use ``GOVERNANCE_CONFIG.ai_enrichment``, then package defaults. |

</div>

## Returns

dict
    Current selector, editor, lifecycle state, and callable authoring actions.
    Retain this exact instance for ``ai_settings``, ``ai_usage``, and
    ``_ai_diagnostics`` (keyed by contract/version and operation). Raw exception
    chains in diagnostics are for maintainers and can include provider context;
    review before sharing. Opening makes no AI requests.

### Return interpretation

The returned state remains pinned to the draft created or reopened for the requested table_id and active workspace; saves delegate to contract-authoring services.

## Raises / Errors

ValueError
    If an identity, authored record, or lifecycle action is invalid.
RuntimeError
    If configured metadata routing or a lifecycle mutation fails.

### Common failure causes

- The table_id has no active Catalogue row.
- The metadata target cannot be read or written.
- A subtype-specific Guardrail value is invalid.

## Notes

<div class="reference-docstring-notes" markdown="1">

Authoring, review, and freezing route through the configured central Governance
Metadata Lakehouse even when the notebook workspace is not a pipeline environment.
Tables retain their selected Catalogue observation. Named file datasets share
the selector; enter a validated configured Files path and reader settings to
observe a new file schema without registering a table. File contracts preserve
common Table ID, asset type and exact format/options through Save, Freeze and Activation.
Returned state uses table_id and asset_type for either kind;
dataset_id identifies either selection. File column profiles load by the shared asset and Column IDs from the configured Metadata Lakehouse when available.
Activation and governed execution still require configured environment mapping.
Save overwrites the complete canonical JSON for the selected draft version, then reloads
that exact version. A new draft is seeded from the previous frozen version when one exists.
Engineering processing is reviewed through Pipeline Activation and is not authored in contracts.
Profile context remains read-only and is never added
to the canonical payload. Immutable versions are review-only. Grain description, selected key combination, and
optional enforcement are independent. Enabling Grain defaults to Block.
Review includes collapsible read-only summaries of configured Read and Write
rules. These summaries do not execute validation or navigate authoring controls.
The Data Quality section is the single DQ authoring surface. Governance can add
any supported deterministic rule manually, or generate transient proposals
from business language using Fabric AI. Proposals require explicit review
and addition. Both paths create the same editable Guardrail records; the
Columns section contains column metadata and non-DQ settings only.
Open Data Contract loads a manual-first editor without AI inference or AI-only
profile reads. Top navigation keeps Table (File for file sources), Columns, Data Quality, Review,
and Logs above one full-height scrolling work pane; lifecycle actions remain in a compact header.
Table or File context appears at the top of Table or File and Review only. Logs combines
kernel performance timings, AI configuration, and AI usage.
Entry selects Workspace, Store, dataset, then version. Upstream changes clear dependent
selections. Searchable dropdowns wrap long dataset names. Optional profile and
participation context loads when expanded.
Every AI request requires an explicit Generate, Suggest or Re-run action.
Suggestions persist during navigation and require explicit acceptance.
Switching columns reuses cached profile reads and suggestions.
Long operations show an animated progress indicator and record elapsed seconds in
``_operation_timings``. Spark stays on the notebook thread. Text authoring updates
on blur or Enter, while searches remain live. Full Review content is built on demand.
Save validates pending editor input. Freeze is part of Governance activation.
Optional AI request failures do not block valid manually authored contracts.
Manual Completeness, Uniqueness, Value Set, Range, and Pattern authoring can
stage the same configuration as one independent rule per selected column.
Uniqueness can instead treat selected columns as one composite key.
DQ authoring uses Warn/Block and accepted failure rate percent.
Completeness counts missing rows; Uniqueness counts all duplicate-group rows.
Legacy distinct-key limits retain their runtime meaning and require an explicit
failure rate when edited.
Allowed values, range, pattern, relationship, and custom row rules can use
maximum failure percent. Conditional rules use matching applicable rows;
null values ignored by value checks are not counted as passing rows.
Prohibited-value lists remain strict. Required/Schema, Grain, Sensitive
Data and Freshness do not gain a DQ row-percentage setting.
Actual violation counts remain visible even when within the authored limit.
Embedded Fabric AI is attempted on request without an enablement or endpoint
approval switch. Invalid model preferences disable AI actions while manual
authoring remains available. Execution and provider failures show a
retryable message. Technical failure details are retained in the returned
state rather than shown in the editor.
Data Sensitivity Assessment follows the active Table or Columns tab and uses
the existing table or selected-column description with governed Metadata evidence. Governance can stage a reviewed column or table classification from
this assessment, including a table result raised by combined evidence. Draft
labels and treatments follow the existing save, freeze, and activation workflow.
Embedded Fabric AI and manual external AI share a versioned schema and review
editor. External prompts exclude sample values and respect description sharing.
Apply to draft stages classifications and provenance without writing Metadata;
Save draft persists optional sensitivity_assessment history inside the payload,
and Freeze requires the owning Data Steward (Lead).
Sensitive Data offers Mask for categorical/text columns, Bucket for numeric
columns, and Tokenize/Remove for either. Dates offer Tokenize/Remove; complex
types offer Remove. Text defaults to full masking; partial preservation is optional.
Numeric buckets use approved fixed ranges or an anchored interval width.
Text grouping and distribution-derived boundaries belong in Engineering
exploration and transformations. Description and grain suggestions use governed
schema, contract metadata, and available profile summaries.
Treatment failures always block.

FabricOps AI helper requests automatically append measured token usage to
``misc.AI_TOKEN_USAGE`` in the configured Metadata Lakehouse. This standalone
widget telemetry table is created on its first write; it is excluded from
``setup_metadata_tables()`` and the canonical Metadata model.
``gpt-5-mini`` is the default; ``ai_model`` can explicitly select ``gpt-5.1``.
Prompts and generated text are not stored. Missing usage statistics remain
unavailable. Audit write failures are shown in AI usage without replaying requests.

</div>

## Behavior and scope

<div class="reference-docstring-intro" markdown="1">

Spark is resolved automatically from the existing execution session.
No session is created; Spark-dependent work raises
``RuntimeError`` when no session is available.

</div>

## See also

No related guides documented.

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/widgets/widget_data_contract.py:869`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/widgets/widget_data_contract.py#L869-L7369">View on GitHub</a>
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
| Preview | 0.2.5 |
| Preview | 0.3.0 |
| Preview | 0.3.1 |
| Preview | 0.4.0 |
| Preview | 0.4.1 |
| Preview | 0.5.0 |
| Preview | 0.5.1 |
| Preview | 0.5.2 |
| Preview | 0.5.3 |
| Preview | 0.5.4 |
| Preview | 0.5.5 |


</details>
