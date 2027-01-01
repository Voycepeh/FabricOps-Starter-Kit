"""Check the export boundary before rendering or serializing saved samples."""

import json
from types import SimpleNamespace

import pytest

from fabricops_kit.config import shared as config
from fabricops_kit.data_contract import shared as contracts
from fabricops_kit.operations.shared import dashboard_sample


@pytest.fixture
def sample_case(monkeypatch):
    """Supply exact metadata evidence with private values that must never be serialized."""
    asset = dict(asset_workspace_id="north", table_id="orders", asset_type="TABLE")
    version = dict(contract_id="terms", contract_version=1, payload_sha256="digest")
    names = ["region", "customer", "reference", "remarks"]
    profiles = [
        dict(
            **asset,
            column_name=name,
            data_type="string",
            profile_snapshot_id="snapshot",
            run_id="run",
            min_value="PRIVATE",
            row_count=3,
        )
        for name in names
    ]
    sample = dict(
        sample_id="sample",
        capture_status="captured",
        run_id="run",
        profile_snapshot_id="snapshot",
        columns=[dict(name=n, data_type="string") for n in names],
        rows=[dict(region="North", customer="PRIVATE", reference="PRIVATE", remarks="PRIVATE")],
    )
    current = dict(
        provenance=version,
        columns={
            "region": dict(classification="Unclassified", data_type="string"),
            "customer": dict(classification="Confidential", data_type="string"),
            "reference": dict(classification="Unclassified", data_type="string", treatment="mask"),
        },
    )
    monkeypatch.setattr(config, "resolve_sensitivity_policy", lambda *a, **kw: (config.GovernanceConfig(), {}))
    monkeypatch.setattr(contracts, "assessment_contract_evidence", lambda *a: current)
    monkeypatch.setattr(contracts, "load_profile_sample", lambda **kw: sample)
    calls = []

    def assess(profile, **kwargs):
        calls.append((profile, kwargs))
        return dict(
            ai_status="completed",
            columns=[
                dict(column_name=n, ai_suggested_classification="Confidential", rationale="PRIVATE") for n in names
            ],
        )

    monkeypatch.setattr(contracts, "assess_sensitivity_profile", assess)
    return SimpleNamespace(asset={**asset, **version}, current=current, profiles=profiles, sample=sample, calls=calls)


def test_mixed_sample(sample_case):
    """Assess only when needed and never serialize unapproved values or AI prompts."""
    c = sample_case
    result = dashboard_sample(c.asset, c.profiles, "sample", {"config": {}})
    assert result["rows"] == [["North", "••••", "••••", "••••"]]
    assert result["columns"][-1]["source"] == "AI suggestion"
    assert result["columns"][1]["source"] == "Approved"
    assert len(c.calls) == 1 and c.calls[0][1]["ai_sample_values"] is False
    assert "PRIVATE" not in json.dumps([result, c.calls])
    c.current["columns"]["remarks"] = dict(classification="Restricted", data_type="string")
    assert dashboard_sample(c.asset, c.profiles, "sample", {"config": {}})["rows"] == result["rows"]
    assert len(c.calls) == 1


def test_no_contract_or_stale_version(sample_case, monkeypatch):
    """Never downgrade a mask on missing authority, AI failure or a mismatched sample."""
    c = sample_case
    c.asset["contract_version"] = 2
    result = dashboard_sample(c.asset, c.profiles, "sample", {"config": {}}, historical=True)
    assert all(col["masked"] for col in result["columns"])
    c.current.clear()

    def offline(*args, **kwargs):
        raise RuntimeError("PRIVATE")

    monkeypatch.setattr(contracts, "assess_sensitivity_profile", offline)
    result = dashboard_sample(c.asset, c.profiles, "sample", {"config": {}})
    assert "No verified active Data Contract" in result["notice"]
    assert "AI assessment unavailable" in result["notice"] and "PRIVATE" not in json.dumps(result)
    assert dashboard_sample(c.asset, c.profiles, "wrong", {"config": {}}) is None
    c.sample["columns"][0]["data_type"] = "long"
    assert dashboard_sample(c.asset, c.profiles, "sample", {"config": {}}) is None


def test_sample_integer_precision(sample_case):
    """Preserve public Spark long IDs without exposing confidential IDs."""
    c = sample_case
    for name in ("region", "customer"):
        next(r for r in c.profiles if r["column_name"] == name)["data_type"] = "bigint"
        next(r for r in c.sample["columns"] if r["name"] == name)["data_type"] = "bigint"
        c.current["columns"][name]["data_type"] = "bigint"
    c.sample["rows"][0].update(region=9223372036854775807, customer=9223372036854775806)
    result = dashboard_sample(c.asset, c.profiles, "sample", {"config": {}})
    assert result["rows"][0][:2] == ["9223372036854775807", "••••"]
    assert "9223372036854775806" not in json.dumps(result)
