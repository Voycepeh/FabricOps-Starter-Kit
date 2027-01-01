# `generate_governance_dashboard`

<p class="reference-catalogue-item-meta reference-catalogue-item-badges reference-lifecycle-badges">
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-preview reference-lifecycle-chip-prominent">Preview</span>
</p>

> This function is available for evaluation but is not part of the supported Live release contract. It may change without backward-compatibility guarantees.

Publish a private catalogue of stewardship groups, datasets and recorded Governance evidence.

<p class="reference-catalogue-item-meta reference-catalogue-item-badges">
<span class="reference-chip">01_governance</span>
</p>

## Usage notes

Review ownership and approved classifications across workspaces in a standalone HTML snapshot.


## Example usage

<div class="reference-example-usage" markdown="1">

```python
path = generate_governance_dashboard()
```

</div>

<details class="reference-signature-details" markdown="1">
<summary>Signature</summary>

## Signature

<div class="reference-api-definition" markdown="1">

```python
def generate_governance_dashboard(
    relative_path: str='dashboards/governance',
    *,
    store: str='Metadata',
    released_profile_ids: tuple[str, ...]=(),
    context: dict | None=None,
) -> str:
```

</div>

</details>

## Parameters

Required describes the Python signature. An optional parameter may still be needed for the selected mode or identity form; see its description. `—` means no signature default.

<div class="reference-input-table" markdown="1">

| Parameter | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `relative_path` | `str` | No | `'dashboards/governance'` | Private directory beneath the configured Lakehouse Files root. |
| `store` | `str` | No | `'Metadata'` | Destination Lakehouse key. The source is always configured Metadata. |
| `released_profile_ids` | `tuple[str, ...]` | No | `()` | Exact profile snapshot IDs explicitly cleared for count disclosure to all recipients. Only fully Public, schema-matched profiles qualify. |
| `context` | `dict \| None` | No | `None` | Fabric runtime context. Omit after setup_notebook(). |

</div>

## Returns

str
    Path of the new standalone HTML snapshot.

## Raises / Errors

Not documented yet

## Notes

<div class="reference-docstring-notes" markdown="1">

Each file includes identities, locations and access evidence for the entire
catalogue. Restrict the destination to authorised Governance reviewers.
Saved samples are masked before export. Missing classifications trigger AI
assessment without sample values. Suggestions never authorise disclosure.

</div>

## See also

- [Governance Dashboard](../../governance-dashboard.md)

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/operations/generate_governance_dashboard.py:420`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/operations/generate_governance_dashboard.py#L420-L493">View on GitHub</a>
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
