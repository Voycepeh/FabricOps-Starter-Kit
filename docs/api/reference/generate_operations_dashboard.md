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

Export a central snapshot and separate workspace audiences for offline review.


## Example usage

<div class="reference-example-usage" markdown="1">

```python
result = generate_operations_dashboard(audiences=approved_workspaces)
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
    audiences: dict[str, str],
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
| `store` | `str` | No | `'Metadata'` | Configured private Lakehouse key for all outputs, including the internal snapshot. Source tables always come from the configured Metadata store. |
| `audiences` | `dict[str, str]` | Yes | `—` | Nonempty mapping of exact execution workspace IDs to unique folder names. |
| `days` | `int` | No | `90` | Recent calendar days including today in the audit timezone, from 1 to 90. |
| `context` | `dict \| None` | No | `None` | Explicit runtime mapping. Defaults to the active mapping registered by setup_notebook(). |

</div>

## Returns

dict
    Generation ID and outputs keyed by relative folder with paths and row counts.

## Raises / Errors

ValueError
    Invalid audience, destination, period or runtime argument.
RuntimeError
    Setup, snapshot assembly, staged verification or publication failed.

## Notes

<div class="reference-docstring-notes" markdown="1">

Preview. Requires an existing Spark session. Each invocation creates a new
generation. Only single-workspace Runs enter audience snapshots. Keep the
entire output root private. The snapshot must fit in driver memory.

</div>

## See also

- [FabricOps Metadata Dashboard Architecture](../../metadata-dashboard-architecture.md)

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/operations/generate_operations_dashboard.py:358`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/operations/generate_operations_dashboard.py#L358-L445">View on GitHub</a>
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
