# `generate_operations_dashboard`

<p class="reference-catalogue-item-meta reference-catalogue-item-badges reference-lifecycle-badges">
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-preview reference-lifecycle-chip-prominent">Preview</span>
</p>

> This function is available for evaluation but is not part of the supported Live release contract. It may change without backward-compatibility guarantees.

Publish standalone FabricOps Engineering Dashboard snapshots to a configured Lakehouse.

<p class="reference-catalogue-item-meta reference-catalogue-item-badges">
<span class="reference-chip">01_governance</span>
</p>

## Usage notes

Export a dated HTML dashboard with offline CSV and JSON downloads. Optionally save separate files or split by workspace.


## Example usage

<div class="reference-example-usage" markdown="1">

```python
result = generate_operations_dashboard()
reports = generate_operations_dashboard(split_by="workspace_id", export_csv=True)
```

</div>

<details class="reference-signature-details" markdown="1">
<summary>Signature</summary>

## Signature

<div class="reference-api-definition" markdown="1">

```python
def generate_operations_dashboard(
    relative_path: str='dashboards',
    *,
    store: str='Metadata',
    split_by: str | None=None,
    export_csv: bool=False,
    export_json: bool=False,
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
| `relative_path` | `str` | No | `'dashboards'` | Dedicated output directory relative to the selected Lakehouse Files area. |
| `store` | `str` | No | `'Metadata'` | Configured private Lakehouse key for all outputs, including the combined snapshot. Source tables always come from the configured Metadata store. |
| `split_by` | `str \| None` | No | `None` | Add one subfolder per eligible scalar value, e.g. "workspace" for recorded names or "workspace_id" for distinct IDs. By default only publish combined HTML. |
| `export_csv` | `bool` | No | `False` | Also write CSV to the Lakehouse. CSV is always downloadable from HTML. |
| `export_json` | `bool` | No | `False` | Also write JSON to the Lakehouse. JSON is always downloadable from HTML. |
| `days` | `int` | No | `90` | Recent calendar days including today in the audit timezone, from 1 to 90. |
| `context` | `dict \| None` | No | `None` | Explicit runtime mapping. Defaults to the active mapping registered by setup_notebook(). |

</div>

## Returns

dict
    Generation ID and outputs keyed by "all" or split folder with split values,
    paths and row counts. Use `outputs["all"]["paths"]["dashboard.html"]` for the combined file.

## Raises / Errors

ValueError
    Invalid split column, destination, period or runtime argument.
RuntimeError
    Setup, snapshot assembly, staged verification or publication failed.

## Notes

<div class="reference-docstring-notes" markdown="1">

Preview. Requires an existing Spark session. Files use the inclusive date suffix
_YYYY-MM-DD_YYYY-MM-DD. Reruns replace only requested files for that range.
Publication is file by file. Avoid concurrent readers during replacement.
All Runs enter the combined dashboard. Only verified single-workspace
Runs with a nonempty group value enter splits. Other columns can group several
workspaces together. Keep the root private. The snapshot must fit in driver memory.
Saved samples are masked before export. Missing classifications trigger AI
assessment without sample values. Suggestions never authorise disclosure.

</div>

## See also

- [FabricOps Engineering Dashboard Architecture](../../metadata-dashboard-architecture.md)

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/operations/generate_operations_dashboard.py:493`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/operations/generate_operations_dashboard.py#L493-L594">View on GitHub</a>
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
