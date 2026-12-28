<!-- Generated file. Edit docs/releases/manifests/0.5.4.yml or the authoritative source metadata and regenerate. -->

# `setup_environment_config`

<span class="fabricops-release-status fabricops-release-status--live">Live</span>

Package version: `0.5.4`

Qualified callable: `fabricops_kit.config.setup_environment_config.setup_environment_config`

Source path: `src/fabricops_kit/config/setup_environment_config.py`

Frozen source ref: `v0.5.4`

[View frozen source](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/v0.5.4/src/fabricops_kit/config/setup_environment_config.py)

Signature: `setup_environment_config(*, governance_workspace_id: str, governance_metadata_lakehouse_id: str, governance_metadata_lakehouse_name: str, stores: collections.abc.Mapping[str, collections.abc.Mapping[str, typing.Any]], caller_workspace_id: str = '', audit_timezone: str = 'UTC', initialize_metadata: bool = True) -> fabricops_kit.config.shared.FrameworkConfig`

## Description

Validate and serve the deployment settings from 00_env_config.

## Parameters

governance_workspace_id : str
    Physical workspace containing the central Metadata Lakehouse.
governance_metadata_lakehouse_id : str
    Item ID of the central Metadata Lakehouse.
governance_metadata_lakehouse_name : str
    Physical name of the central Metadata Lakehouse.
stores : mapping
    Store aliases mapped to physical Lakehouse or Warehouse settings.
caller_workspace_id : str, optional
    Fabric notebook parameter supplied by setup_notebook.
audit_timezone : str, optional
    IANA timezone used for audit timestamps.
initialize_metadata : bool, optional
    Initialize Metadata tables on direct execution when enabled.

## Return value

FrameworkConfig
    The compiled configuration for a direct run.

## Usage notes

Not documented in the source docstring.

[Back to release overview](../index.md)
