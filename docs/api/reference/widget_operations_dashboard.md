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

Review latest successful byte footprint and selected-day workspace health, then drill through a pipeline Run to its dedicated Table details tab with Guardrails, Classification, Data profile and Sample sections.


## Example usage

Example usage not documented yet.

<details class="reference-signature-details" markdown="1">
<summary>Signature</summary>

## Signature

<div class="reference-api-definition" markdown="1">

```python
def widget_operations_dashboard(
    *,
    days: int=7,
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
| `days` | `int` | No | `7` | Initial recent calendar-day window, from 1 to 90. Latest restores this invocation's window. All dates follow configured audit_timezone. |
| `workspace_id` | `str \| None` | No | `None` | Exact execution workspace scope; controls show searchable names. |
| `row_limit` | `int` | No | `25` | Pipeline/Run page size, from 1 to 100; full-scope aggregates are separate. |
| `context` | `dict \| None` | No | `None` | setup_notebook context with the configured Metadata store. |

</div>

## Returns

dict
    Displayed widget, controls, snapshot state and refresh action.

## Raises / Errors

Not documented yet

## Notes

<div class="reference-docstring-notes" markdown="1">

Preview API. Dashboard navigation only reads configured Metadata tables and
explicitly requested validated saved samples. No business-data scans, new
profiling, assessments or estimates are triggered. Calendar membership uses
Run start instants. Latest metadata commits rank Runs, with run_id tie-breaks;
metadata commits do not assert successful data publication.
Unique pipelines are execution workspace + pipeline identity in the period.
Bytes select one latest successful completed-boundary Run first, then exclude
unmeasured selections; reruns do not multiply totals. Daily size counts require
both Read/Write byte measurements and count each measured successful pipeline
once/day; the daily Total excludes successful pipelines with missing bytes.
Historical and unsupported bytes remain unavailable, not zero. Stored selected
source-file footprint and newly published file bytes have explicit recorded
sources/scopes; these are not executor/network traffic counters.
Selected-day workspace health uses each pipeline's latest Run; incomplete
counts as failing. Workspace failure controls sort without filtering.
Timing bars compare actual operation elapsed with Run elapsed; overlap may
make percentages sum above 100. Versioned child timings exclude final Run
persistence and rendering. Old Runs retain totals without fabricated splits.
Exact immutable Contract versions/hashes and Guardrail association are checked.
Profiles match the operation role and prefer the selected Run, then label any
latest-snapshot fallback. Saved historical samples retain snapshot validation.
Workspace failure groups count each latest failing pipeline once by its first
recorded failure code. Run summaries deduplicate physical tables, expose
conflicting exact-Contract classifications, use measured exclusive timings
without reconciling overlap/outside-boundary time to elapsed, and count exact
operation/rule outcomes before limiting previews. Profiling coverage uses the
least-covered participating role; fallbacks never borrow future snapshots.
Quick jump filters scope/name/table before selecting up to 100 latest matching
pipelines/1000 entries; reruns cannot crowd out other pipelines. Metadata plans,
scoped evidence and decoded measurements are reused within a refresh.
Duration history covers up to 500 Runs. Table clicks open a separate Table
details tab with Guardrails, Classification, Data profile and Sample sections.
Back to pipeline preserves the selected Run without reloading metadata.
Explicit date/Run/search navigation scrolls to the widget start. Tab/popover
updates preserve position. Errors replace old details and retain scope.

</div>

## See also

No related guides documented.

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/widgets/widget_operations_dashboard.py:758`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/widgets/widget_operations_dashboard.py#L758-L1186">View on GitHub</a>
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
| Preview | 0.5.5 |


</details>
