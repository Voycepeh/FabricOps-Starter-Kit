"""Build and serve the settings declared in the 00_env_config notebook."""

import json
from collections.abc import Mapping
from dataclasses import asdict
from typing import Any

from .setup_metadata_tables import setup_metadata_tables
from .shared import DEFAULT_AUDIT_TIMEZONE, FabricStore, FrameworkConfig, PathConfig


def _required_value(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or value.strip().startswith("<"):
        raise ValueError(f"Set {label} to the actual Fabric value; replace placeholders.")
    return value.strip()


def setup_environment_config(
    *,
    governance_workspace_id: str,
    governance_metadata_lakehouse_id: str,
    governance_metadata_lakehouse_name: str,
    stores: Mapping[str, Mapping[str, Any]],
    caller_workspace_id: str = "",
    audit_timezone: str = DEFAULT_AUDIT_TIMEZONE,
    initialize_metadata: bool = True,
) -> FrameworkConfig:
    """Validate and serve the deployment settings from 00_env_config.

    Each Engineering business store requires its physical workspace ID and
    item ID, plus its physical name and kind. Fabric supplies the caller
    workspace ID. The Governance workspace resolves only its Metadata store.

    When setup_notebook calls this notebook, return the configuration through
    Fabric's notebook exit payload for the caller workspace. A direct run can
    initialize Metadata tables and returns its configuration to the notebook.

    Parameters
    ----------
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

    Returns
    -------
    FrameworkConfig
        The compiled configuration for a direct run.

    """
    import notebookutils

    governance_id = _required_value(governance_workspace_id, "GOVERNANCE_WORKSPACE_ID").lower()
    metadata = FabricStore(
        workspace_id=governance_id,
        item_id=_required_value(governance_metadata_lakehouse_id, "GOVERNANCE_METADATA_LAKEHOUSE_ID"),
        name=_required_value(governance_metadata_lakehouse_name, "GOVERNANCE_METADATA_LAKEHOUSE_NAME"),
        kind="lakehouse",
        schema_enabled=True,
        schema="governance",
    )
    runtime = notebookutils.runtime.context
    workspace_id = _required_value(
        caller_workspace_id or runtime.get("currentWorkspaceId"), "Fabric caller workspace ID"
    ).lower()
    paths = {governance_id: {"Metadata": metadata}}
    if workspace_id != governance_id:
        caller_stores = {"Metadata": metadata}
        for alias, item in stores.items():
            if alias.casefold() == "metadata":
                raise ValueError("Metadata is the central reserved store.")
            caller_stores[alias] = FabricStore(
                workspace_id=_required_value(item.get("workspace_id"), f"{alias}.workspace_id").lower(),
                item_id=_required_value(item.get("item_id"), f"{alias}.item_id"),
                name=_required_value(item.get("name"), f"{alias}.name"),
                workspace_name=item.get("workspace_name"),
                kind=item["kind"],
                schema_enabled=True,
                schema="dbo",
            )
        paths[workspace_id] = caller_stores

    config = FrameworkConfig(path_config=PathConfig(paths=paths), audit_timezone=audit_timezone)
    if caller_workspace_id:
        notebookutils.notebook.exit(json.dumps({
            "workspace_id": workspace_id,
            "config_workspace_name": runtime.get("currentWorkspaceName"),
            "config": asdict(config),
        }))
    elif initialize_metadata:
        setup_metadata_tables(config=config, workspace_id=workspace_id, require_active_steward=False)
    return config
