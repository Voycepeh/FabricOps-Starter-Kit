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


def test_unverified_baseline_is_never_executed():
    """Reject a substituted kernel before even evaluating its defaults."""
    with pytest.raises(ValueError, match="Expected pipeline/shared.py"):
        warm._baseline("def _spark_profile_key_candidates(value=1/0): pass")


def test_existing_equivalent_cache_survives_benchmark(spark_session):
    """A different Python DataFrame can own a matching Spark cache entry."""
    from pyspark import StorageLevel

    original = spark_session.range(37).selectExpr(
        "cast(floor(id / 1) % 2 as bigint) as c0", "cast(floor(id / 2) % 2 as bigint) as c1").cache()
    try:
        original.count()
        report = warm.benchmark(spark_session, rows=37, width=2, cached=True, cases=())
        assert report["preexisting_cache"]
        assert original.storageLevel != StorageLevel.NONE
    finally:
        original.unpersist(blocking=True)
