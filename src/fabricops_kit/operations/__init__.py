"""FabricOps operational reporting."""

from .generate_governance_dashboard import generate_governance_dashboard
from .generate_operations_dashboard import generate_operations_dashboard

__all__ = ["generate_operations_dashboard", "generate_governance_dashboard"]
