# `generate_operations_dashboard`

<p class="reference-catalogue-item-meta reference-catalogue-item-badges reference-lifecycle-badges">
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-preview reference-lifecycle-chip-prominent">Preview</span>
</p>

> This function is available for evaluation but is not part of the supported Live release contract. It may change without backward-compatibility guarantees.

Publish standalone Operations Dashboard snapshots to a configured Lakehouse.

<p class="reference-catalogue-item-meta reference-catalogue-item-badges">
<span class="reference-chip">01_governance</span>
</p>

## Usage notes

Export one combined snapshot and one per workspace ID by default. Use split_by=None for the combined snapshot alone.


## Example usage

<div class="reference-example-usage" markdown="1">

```python
result = generate_operations_dashboard()
combined_only = generate_operations_dashboard(split_by=None)
```

</div>

<details class="reference-signature-details" markdown="1">
<summary>Signature</summary>

## Signature

<div class="reference-api-definition" markdown="1">

```python
def generate_operations_dashboard(
    relative_path: str='dashboards/operations',
    *,
    store: str='Metadata',
    split_by: str | None='workspace_id',
    days: int=90,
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
| `relative_path` | `str` | No | `'dashboards/operations'` | Dedicated output directory relative to the selected Lakehouse Files area. |
| `store` | `str` | No | `'Metadata'` | Configured private Lakehouse key for all outputs, including the combined snapshot. Source tables always come from the configured Metadata store. |
| `split_by` | `str \| None` | No | `'workspace_id'` | One scalar Run column from the dashboard dataset. The default adds one bundle per eligible execution workspace ID. Use "workspace" for the recorded name or None for the combined dashboard only. |
| `days` | `int` | No | `90` | Recent calendar days including today in the audit timezone, from 1 to 90. |
| `context` | `dict \| None` | No | `None` | Explicit runtime mapping. Defaults to the active mapping registered by setup_notebook(). |

</div>

## Returns

dict
    Generation ID and outputs keyed by relative folder with split values, paths and row counts.

## Raises / Errors

ValueError
    Invalid split column, destination, period or runtime argument.
RuntimeError
    Setup, snapshot assembly, staged verification or publication failed.

## Notes

<div class="reference-docstring-notes" markdown="1">

Preview. Requires an existing Spark session. Each invocation creates a new
generation. All Runs enter the combined dashboard. Only verified single-workspace
Runs with a nonempty group value enter splits. Other columns can group several
workspaces together. Keep the root private. The snapshot must fit in driver memory.

</div>

## See also

- [FabricOps Metadata Dashboard Architecture](../../metadata-dashboard-architecture.md)

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/operations/generate_operations_dashboard.py:406`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/operations/generate_operations_dashboard.py#L406-L495">View on GitHub</a>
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
