# `setup_environment_config`

<p class="reference-catalogue-item-meta reference-catalogue-item-badges reference-lifecycle-badges">
<span class="reference-chip reference-lifecycle-chip reference-lifecycle-preview reference-lifecycle-chip-prominent">Preview</span>
</p>

> This function is available for evaluation but is not part of the supported Live release contract. It may change without backward-compatibility guarantees.

Validate and serve deployment settings declared in 00_env_config.

<p class="reference-catalogue-item-meta reference-catalogue-item-badges">
<span class="reference-chip">00_env_config</span>
</p>

## Usage notes

Call from 00_env_config after declaring deployment settings.


## Example usage

Example usage not documented yet.

<details class="reference-signature-details" markdown="1">
<summary>Signature</summary>

## Signature

<div class="reference-api-definition" markdown="1">

```python
def setup_environment_config(
    *,
    governance_workspace_id: str,
    governance_metadata_lakehouse_id: str,
    governance_metadata_lakehouse_name: str,
    stores: Mapping[str, Mapping[str, Any]],
    caller_workspace_id: str='',
    audit_timezone: str=DEFAULT_AUDIT_TIMEZONE,
    initialize_metadata: bool=True,
) -> FrameworkConfig:
```

</div>

</details>

## Parameters

Required describes the Python signature. An optional parameter may still be needed for the selected mode or identity form; see its description. `—` means no signature default.

<div class="reference-input-table" markdown="1">

| Parameter | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `governance_workspace_id` | `str` | Yes | `—` | Physical workspace containing the central Metadata Lakehouse. |
| `governance_metadata_lakehouse_id` | `str` | Yes | `—` | Item ID of the central Metadata Lakehouse. |
| `governance_metadata_lakehouse_name` | `str` | Yes | `—` | Physical name of the central Metadata Lakehouse. |
| `stores` | `Mapping[str, Mapping[str, Any]]` | Yes | `—` | Store aliases mapped to physical Lakehouse or Warehouse settings. |
| `caller_workspace_id` | `str` | No | `''` | Fabric notebook parameter supplied by setup_notebook. |
| `audit_timezone` | `str` | No | `DEFAULT_AUDIT_TIMEZONE` | IANA timezone used for audit timestamps. |
| `initialize_metadata` | `bool` | No | `True` | Initialize Metadata tables on direct execution when enabled. |

</div>

## Returns

FrameworkConfig
    The compiled configuration for a direct run.

## Raises / Errors

ValueError for missing store IDs, unfilled placeholders, or a missing caller workspace ID.

## Behavior and scope

<div class="reference-docstring-intro" markdown="1">

Each Engineering business store requires its physical workspace ID and
item ID, plus its physical name and kind. Fabric supplies the caller
workspace ID. The Governance workspace resolves only its Metadata store.

When setup_notebook calls this notebook, return the configuration through
Fabric's notebook exit payload for the caller workspace. A direct run can
initialize Metadata tables and returns its configuration to the notebook.

</div>

## See also

No related guides documented.

<div class="reference-source-card" markdown="1">
**Source**

`fabricops_kit/config/setup_environment_config.py:18`

<a class="reference-source-link" href="https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/config/setup_environment_config.py#L18-L102">View on GitHub</a>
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
| Preview | 0.5.4 |


</details>
