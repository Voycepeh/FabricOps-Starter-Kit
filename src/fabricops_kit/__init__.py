"""Package-level notebook-friendly entrypoints for FabricOps Starter Kit."""

import pathlib
import tomllib
from importlib import import_module
from importlib.metadata import PackageNotFoundError, version

from .access_scanner import scan_onelake_role_members
from .config import (
    ConfigSmokeCheckResult,
    DataAgreementConfig,
    FabricStore,
    FrameworkConfig,
    GovernanceConfig,
    NotebookSetupContext,
    PathConfig,
    setup_environment_config,
    setup_metadata_tables,
    orchestrate_demo_reset,
    setup_notebook,
)
from .data_agent import create_data_agent

from .io import (
    read_lakehouse_csv,
    read_lakehouse_excel,
    read_lakehouse_json,
    read_lakehouse_parquet,
    read_lakehouse_table,
    read_lakehouse_query,
    read_warehouse_query,
    read_warehouse_table,
    write_lakehouse_file,
    write_lakehouse_table,
    write_warehouse_table,
)
from .operations import generate_governance_dashboard, generate_operations_dashboard
from .pipeline import (
    finalize_pipeline,
    setup_pipeline,
    profile_table,
    assess_data_sensitivity,
    orchestrate_read,
    orchestrate_write,
)

ACCESS_EXPORTS = (
    "scan_onelake_role_members",
)

CONFIG_EXPORTS = (
    "FabricStore",
    "PathConfig",
    "GovernanceConfig",
    "DataAgreementConfig",
    "FrameworkConfig",
    "ConfigSmokeCheckResult",
    "NotebookSetupContext",
    "setup_environment_config",
    "setup_notebook",
    "setup_metadata_tables",
    "orchestrate_demo_reset",
)

DATA_AGENT_EXPORTS = (
    "create_data_agent",
)

IO_EXPORTS = (
    "read_lakehouse_table",
    "read_lakehouse_query",
    "write_lakehouse_file",
    "write_lakehouse_table",
    "read_lakehouse_csv",
    "read_lakehouse_json",
    "read_lakehouse_parquet",
    "read_lakehouse_excel",
    "read_warehouse_table",
    "read_warehouse_query",
    "write_warehouse_table",
)

OPERATIONS_EXPORTS = ("generate_operations_dashboard", "generate_governance_dashboard",)

PIPELINE_EXPORTS = (
    "finalize_pipeline",
    "setup_pipeline",
    "profile_table",
    "assess_data_sensitivity",
    "orchestrate_read",
    "orchestrate_write",
)

WIDGET_EXPORTS = (
    "widget_data_contract",
    "widget_activate_pipeline",
    "widget_activate_data_contract",
    "widget_data_steward",
    "widget_data_agreement",
)

_LAZY_WIDGET_MODULES = {name: f"fabricops_kit.widgets.{name}" for name in WIDGET_EXPORTS}


def __getattr__(name: str):
    """Lazily load package-root widget exports."""
    if name not in _LAZY_WIDGET_MODULES:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    module = import_module(_LAZY_WIDGET_MODULES[name])
    value = getattr(module, name)
    widgets_package = import_module("fabricops_kit.widgets")
    setattr(widgets_package, name, value)
    globals()[name] = value
    return value


def _load_package_version() -> str:
    try:
        return version("fabricops-kit")
    except PackageNotFoundError:
        pyproject_path = pathlib.Path(__file__).resolve().parents[2] / "pyproject.toml"
        try:
            with open(pyproject_path, "rb") as f:
                pyproject_data = tomllib.load(f)
            return pyproject_data["project"]["version"]
        except (OSError, KeyError, tomllib.TOMLDecodeError):
            return "unknown"


__version__ = _load_package_version()

__all__ = [*ACCESS_EXPORTS, *CONFIG_EXPORTS, *DATA_AGENT_EXPORTS, *IO_EXPORTS, *OPERATIONS_EXPORTS, *PIPELINE_EXPORTS, *WIDGET_EXPORTS]
