"""Compare local CSV aggregates with the unchanged canonical Spark profiler."""

import csv
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from docs._tools.sensitivity_calculator import handle_message
from fabricops_kit.pipeline.shared import build_profile_dataframe

pytestmark = pytest.mark.spark
FIXTURE = Path(__file__).parents[1] / "fixtures" / "sensitivity-profile.csv"


def test_browser_csv_metrics_match_equivalent_native_spark_profile(spark_session):
    """Use an explicit equivalent schema so CSV inference cannot mask metric drift."""
    from pyspark.sql.types import (
        StructType, StructField, LongType, DecimalType, DoubleType, StringType,
        DateType, TimestampNTZType, TimestampType, BooleanType,
    )
    records = list(csv.reader(FIXTURE.read_text().splitlines()))
    kinds = [LongType(), DecimalType(3, 2), DoubleType(), StringType(), DateType(),
             TimestampNTZType(), TimestampType(), BooleanType(), StringType(), StringType(),
             LongType(), StringType(), StringType()]
    converters = [int, Decimal, float, str, date.fromisoformat, datetime.fromisoformat,
                  lambda v: datetime.fromisoformat(v.replace("Z", "+00:00")).astimezone(timezone.utc),
                  lambda v: v.lower() == "true", str, str, int, str, str]
    rows = [tuple(convert(value) if value else None for convert, value in zip(converters, row, strict=True))
            for row in records[1:]]
    schema = StructType([StructField(name, kind, True) for name, kind in zip(records[0], kinds, strict=True)])
    spark_session.conf.set("spark.sql.session.timeZone", "UTC")
    canonical = {row.COLUMN_NAME: row.asDict() for row in build_profile_dataframe(
        spark_session.createDataFrame(rows, schema)).collect()}
    actual = json.loads(handle_message(json.dumps({"action": "dataset", "text": FIXTURE.read_text()})))["profile"]["profile"]
    aliases = {"mean_value": "MEAN", "stddev_value": "STDDEV", "percentile_25_value": "PERCENTILE_25",
               "median_value": "MEDIAN", "percentile_75_value": "PERCENTILE_75"}
    for row in actual:
        expected = canonical[row["column_name"]]
        assert len(row) == len(expected)
        for key, value in row.items():
            reference = expected[aliases.get(key, key.upper())]
            if isinstance(value, float):
                assert value == pytest.approx(reference, rel=1e-12, abs=1e-12), (row["column_name"], key)
            else:
                assert value == reference, (row["column_name"], key)


@pytest.mark.parametrize("text, schema, rows", [
    ('value\n' + '1\n' * 63 + '""\n', "value bigint", [(1,)] * 63 + [(None,)]),
    ('value\n1e20\n2e20\n-1e-8\n', "value double", [(1e20,), (2e20,), (-1e-8,)]),
    ('value\n-0.00\n0.00\n', "value decimal(2,2)", [(Decimal("-0.00"),), (Decimal("0.00"),)]),
    ('value\n0.01\n0.00\n0.00\n', "value decimal(2,2)", [(Decimal("0.01"),), (Decimal("0.00"),), (Decimal("0.00"),)]),
    ('value\n0.11111111111111111111111111111111111111\n0.00000000000000000000000000000000000000\n', "value decimal(38,38)",
     [(Decimal("0.11111111111111111111111111111111111111"),), (Decimal("0.00000000000000000000000000000000000000"),)]),
])
def test_rounding_and_decimal_edges_match_spark(spark_session, text, schema, rows):
    """Exercise half-up percentage ties, rounded decimal means and precision 38."""
    expected = build_profile_dataframe(spark_session.createDataFrame(rows, schema)).first().asDict()
    actual = json.loads(handle_message(json.dumps({"action": "dataset", "text": text})))["profile"]["profile"][0]
    aliases = {"mean_value": "MEAN", "stddev_value": "STDDEV", "percentile_25_value": "PERCENTILE_25",
               "median_value": "MEDIAN", "percentile_75_value": "PERCENTILE_75"}
    for key, value in actual.items():
        reference = expected[aliases.get(key, key.upper())]
        if isinstance(value, float):
            assert value == pytest.approx(reference, rel=1e-12, abs=1e-12), key
        else:
            assert value == reference, key
