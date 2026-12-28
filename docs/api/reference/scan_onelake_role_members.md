# `scan_onelake_role_members`

<p class="reference-catalogue-item-meta reference-catalogue-item-badges reference-lifecycle-badges">
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-preview reference-lifecycle-chip-prominent">Preview</span>
</p>

> This function is available for evaluation but is not part of the supported Live release contract. It may change without backward-compatibility guarantees.

Preview workspace Lakehouse access inventory.


## Usage notes

UNSTABLE WORKAROUND: name resolution uses an undocumented regional Power BI portal endpoint. Its contract, minimum permissions, and availability can change. Item access requires an explicitly observed portal origin. Group membership is caller-supplied and unverified; automatic selectors remain unresolved.


## Example usage

<div class="reference-example-usage" markdown="1">

```python
result = scan_onelake_role_members()
```

</div>


<details class="reference-signature-details" markdown="1">
<summary>Signature</summary>

## Signature

<div class="reference-api-definition" markdown="1">

```python
def scan_onelake_role_members(
    workspace_id: str | None=None,
    item_id: str | None=None,
    *,
    portal_base_url: str | None=None,
    group_memberships: dict[str, list[str]] | None=None,
    access_token: str | None=None,
    catalogue_df=None,
    target: str | None=None,
    persist: bool=False,
    access_snapshot_id: str | None=None,
    context: dict[str, Any] | None=None,
) -> dict[str, Any]:
```

</div>

</details>

## Parameters

Required describes the Python signature. An optional parameter may still be needed for the selected mode or identity form; see its description. `—` means no signature default.

<div class="reference-input-table" markdown="1">

| Parameter | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `workspace_id` | `str \| None` | No | `None` | Workspace UUID; defaults to the current Fabric notebook workspace. |
| `item_id` | `str \| None` | No | `None` | Inspect one Lakehouse instead of discovering the workspace. Required for optional Catalogue mapping and snapshot persistence. |
| `portal_base_url` | `str \| None` | No | `None` | Observed HTTPS wabi-*.analysis.windows.net origin for the undocumented item access endpoint. Never supply a browser bearer token. |
| `group_memberships` | `dict[str, list[str]] \| None` | No | `None` | Caller-supplied, unverified group to user mappings. |
| `access_token` | `str \| None` | No | `None` | Fabric API token; defaults to the notebook identity. |
| `catalogue_df` | `pyspark.sql.DataFrame` | No | `None` | Catalogue rows for single-item mapping. |
| `target` | `str \| None` | No | `None` | Configured Lakehouse alias for single-item Catalogue mapping. |
| `persist` | `bool` | No | `False` | Persist mapped observations to METADATA_DATA_ACCESS. |
| `access_snapshot_id` | `str \| None` | No | `None` | Snapshot identity for a single-item scan. |
| `context` | `dict[str, Any] \| None` | No | `None` | Metadata routing context for single-item mapping. |

</div>

## Advanced examples

<div class="reference-example-usage" markdown="1">

```python
scan_onelake_role_members()  # Run in a Fabric notebook.
```

</div>

## Returns

dict
    Workspace discovery returns lakehouses, assignments and coverage.
    Each Lakehouse result retains the source observations and coverage.
    A single-item scan returns its observations and optional mapped frames.

## Raises / Errors

Not documented yet

## Behavior and scope

<div class="reference-docstring-intro" markdown="1">

With no arguments, discover all workspace Lakehouses and display the observed
workspace, item and OneLake role assignments and source coverage. The item
access source requires the optional observed regional portal origin; without
it, coverage records that item permissions were not read. Group membership
and effective access are not verified. No permissions are changed.

</div>

## See also

No related guides documented.

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/access_scanner/scan_onelake_role_members.py:634`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/access_scanner/scan_onelake_role_members.py#L634-L756">View on GitHub</a>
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
| Preview | 0.5.1 |
| Preview | 0.5.2 |
| Preview | 0.5.3 |
| Preview | 0.5.4 |
| Preview | 0.5.5 |


</details>
