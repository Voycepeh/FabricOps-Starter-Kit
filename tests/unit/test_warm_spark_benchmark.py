"""Parity and safety gates for the synthetic benchmark only."""
import pandas as pd
import pytest

from scripts import benchmark_warm_spark as warm


def test_local_grain_order_and_duplicates():
    """Use exact complete tuples with the same deterministic tie break."""
    frame = pd.DataFrame({"b": [0, 1, 0, 1], "a": [0, 0, 1, 1], "constant": [1] * 4})
    assert warm._local_grain(frame)[0]["columns"] == ["a", "b"]
    assert warm._local_grain(pd.concat([frame, frame])) == []


@pytest.mark.parametrize("rows,width", [(10001, 4), (10000, 16)])
def test_local_budgets_before_transfer(spark_session, monkeypatch, rows, width):
    """Reject either exceeded budget before invoking toPandas."""
    def unexpected(*args):
        pytest.fail("no transfer allowed")
    monkeypatch.setattr(type(spark_session.range(1)), "toPandas", unexpected)
    result = warm.benchmark(spark_session, rows=rows, width=width, repeats=1, cases=["frequency"], pandas=True)
    assert not result["local_enabled"]
    assert "pandas_round_trip" not in result["results"]["frequency"]


def test_mismatch_restores_job_properties(spark_session):
    """Fail on discrepancies and leave the notebook job group untouched."""
    sc = spark_session.sparkContext
    previous = sc.getLocalProperty("spark.jobGroup.id")
    with pytest.raises(AssertionError, match="Output mismatch"):
        warm._measure(spark_session, {"baseline": lambda d: 1, "candidate": lambda d: 2}, 1)
    assert sc.getLocalProperty("spark.jobGroup.id") == previous
