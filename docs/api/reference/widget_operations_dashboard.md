# `widget_operations_dashboard`

<p class="reference-catalogue-item-meta reference-catalogue-item-badges reference-lifecycle-badges">
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-preview reference-lifecycle-chip-prominent">Preview</span>
</p>

> This function is available for evaluation but is not part of the supported Live release contract. It may change without backward-compatibility guarantees.

Display a read-only operational overview in a Fabric notebook.

<p class="reference-catalogue-item-meta reference-catalogue-item-badges">
<span class="reference-chip">01_governance</span>
</p>

## Usage notes

Review pipeline duration and recorded Read/Write rows, then open Catalogue, profile, saved sample and Contract details.


## Example usage

<div class="reference-example-usage" markdown="1">

```python
dashboard = widget_operations_dashboard(context=context)
dashboard["refresh"]()
```

</div>

<details class="reference-signature-details" markdown="1">
<summary>Signature</summary>

## Signature

<div class="reference-api-definition" markdown="1">

```python
def widget_operations_dashboard(
    *,
    days: int=1,
    workspace_id: str | None=None,
    row_limit: int=25,
    context: dict | None=None,
) -> dict:
```

</div>

</details>

## Parameters

Required describes the Python signature. An optional parameter may still be needed for the selected mode or identity form; see its description. `—` means no signature default.

<div class="reference-input-table" markdown="1">

| Parameter | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `days` | `int` | No | `1` | Initial calendar-day window, from 1 to 90 days; 1 means Today. Dates, daily buckets and labels follow the configured audit_timezone. Controls also allow a custom inclusive date range up to 366 days. |
| `workspace_id` | `str \| None` | No | `None` | Exact execution workspace filter. None includes accessible workspaces. |
| `row_limit` | `int` | No | `25` | Pipelines and Runs per page, from 1 to 100. Aggregates cover the full selected timeframe independently of pagination. |
| `context` | `dict \| None` | No | `None` | Context from setup_notebook, including the configured Metadata store. |

</div>

## Returns

dict
    Displayed widget, controls, current snapshot state and refresh action.
    Click a pipeline, select a Run and open a dataset for additional detail.

## Raises / Errors

ValueError
    If arguments or the selected date range are invalid.
RuntimeError
    If configuration, Spark or notebook widget support is unavailable.

## Notes

<div class="reference-docstring-notes" markdown="1">

Preview API. Reads existing Metadata tables without creating reporting
tables or scanning business data. Run start time determines timeframe
membership. Each date uses midnight boundaries in the configured timezone.
Latest Run per execution workspace/Pipeline ID determines Passing/Failing;
incomplete and failed are Failing. A later pass clears earlier failures.
The Today KPI counts each pipeline once, independently of the history dates
and status toggle, but respects workspace and pipeline selections.
Governed and Ungoverned use separate daily lines. Duration statistics retain
all attempts of the selected pipelines. Missing measurements stay unavailable.
The overview charts count latest Passing/Failing pipelines and group latest
Run durations by recorded workload: Read rows plus Write input rows, or
distinct Read/Write dataset counts. Repeated rows count again across operations;
missing measurements have an Unknown bin, never an estimated zero.
Distinct TABLE/FILE counts use started operations in the latest matching Run.
Per-operation rows follow Finalize: returned rows for Reads, committed rows
for Writes, or explicitly labelled input rows when commits are unavailable.
Catalogue, Contracts, activations and latest profile are current metadata,
displayed separately from the historical Contract pinned to an operation.
Saved sample values load only on request, using the existing exact-snapshot
sample validator. Never queries the underlying dataset or captures new data.
Optional source failures are labelled unavailable. Refresh clears old details.
Share saved notebook output only with the intended metadata/sample audience.

</div>

## See also

No related guides documented.

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/widgets/widget_operations_dashboard.py:559`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/widgets/widget_operations_dashboard.py#L559-L919">View on GitHub</a>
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
