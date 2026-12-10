"""Compare exact grain discovery on synthetic local Spark data, never Fabric."""
import argparse
import ast
import json
import statistics
import subprocess
import time
from unittest.mock import patch

from pyspark.sql import SparkSession
from fabricops_kit.pipeline import shared


def main():
    """Report outputs, actual action invocations and cold/warm local timings."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', default='06e4a5691ea6129f2bb07b50e696305a0d30b5fe')
    parser.add_argument('--repeats', type=int, default=2)
    args = parser.parse_args()
    source = subprocess.check_output(['git', 'show', args.baseline + ':src/fabricops_kit/pipeline/shared.py'], text=True)
    node = next(node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef) and node.name == '_spark_profile_key_candidates')
    node.decorator_list = []
    namespace = dict(vars(shared))
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<baseline>', 'exec'), namespace)
    spark = (SparkSession.builder.master('local[2]').appName('grain-benchmark')
        .config('spark.ui.enabled', 'false').config('spark.sql.shuffle.partitions', '2').getOrCreate())
    spark.sparkContext.setLogLevel('ERROR')
    DataFrame = type(spark.range(1))
    results = {'environment': 'synthetic local Spark; not Fabric measurements', 'cases': {}}
    try:
        no_key = spark.range(4096).selectExpr(*[f'cast(floor(id / {2 ** i}) % 2 as long) as c{i}' for i in range(6)])
        early = spark.range(4096).selectExpr('id % 64 as a', 'cast(floor(id / 64) as long) as b', 'id % 2 as c', 'id % 3 as d', 'id % 5 as e', 'id % 7 as f')
        for case, frame in [('no_key', no_key), ('early_pair', early)]:
            results['cases'][case] = {}
            expected = None
            for label, function in [('before', namespace['_spark_profile_key_candidates']), ('after', shared._spark_profile_key_candidates)]:
                elapsed, counts = [], []
                for _ in range(args.repeats + 1):
                    calls = []
                    count, first = DataFrame.count, DataFrame.first
                    def measured_count(self):
                        calls.append('count')
                        return count(self)
                    def measured_first(self):
                        calls.append('first')
                        return first(self)
                    started = time.perf_counter()
                    with patch.object(DataFrame, 'count', measured_count), patch.object(DataFrame, 'first', measured_first):
                        value = function(frame, None, max_columns=3, max_candidates=1)
                    elapsed.append(time.perf_counter() - started)
                    counts.append(len(calls))
                    if expected is None:
                        expected = value
                    assert value == expected, 'Candidate result changed'
                results['cases'][case][label] = {'actions': counts, 'cold_seconds': elapsed[0],
                    'warm_median_seconds': statistics.median(elapsed[1:]), 'candidates': value}
        print(json.dumps(results, indent=2))
    finally:
        spark.stop()


if __name__ == '__main__':
    main()
