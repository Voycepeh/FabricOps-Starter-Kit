"""Run metrics for the notebook and standalone Operations Dashboards."""


def dashboard_operation_counts(operations):
    """Count distinct participating assets by role and kind."""

    def count(role, kind):
        return len(
            {
                dashboard_asset_identity(op)
                for op in operations
                if op.get("pipeline_role") == role and op.get("asset_type") == kind
            }
        )

    return {
        "tables_read": count("source", "TABLE"),
        "tables_written": count("target", "TABLE"),
        "files_read": count("source", "FILE"),
        "files_written": count("target", "FILE"),
    }


def dashboard_asset_identity(asset):
    """Identify a physical asset across repeated operations."""
    return str(asset.get("asset_workspace_id") or "").lower(), asset.get("table_id"), asset.get("asset_type")


def dashboard_operation_bytes(ops):
    """Sum only fully measured roles with recorded provenance."""
    values = []
    for role, key in (("source", "read_bytes"), ("target", "write_bytes")):
        current = [o.get("metrics") or {} for o in ops if o["pipeline_role"] == role]
        known = bool(current) and all(
            type(m.get(key)) is int
            and m[key] >= 0
            and m.get("byte_measurement_source")
            and m.get("byte_measurement_scope")
            for m in current
        )
        value = sum(m[key] for m in current) if known else None
        values.append(value if value is None or value < 2**63 else None)
    return tuple(values)


def dashboard_outcome(run):
    """Treat incomplete Runs as failing even with a success status."""
    return (
        "Passing"
        if run.get("status") in {"succeeded", "ungoverned_completed"}
        and run.get("boundary_completed")
        and run.get("completed_at") is not None
        else "Failing"
    )
