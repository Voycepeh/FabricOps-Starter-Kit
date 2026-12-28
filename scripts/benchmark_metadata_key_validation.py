"""Compare local Spark metadata-key actions/latency with a chosen git baseline.

This uses synthetic local data, not Fabric or Delta transactions. Cold/warm timings
are reported separately; fewer actions do not imply a universal latency win.
"""
import argparse
import ast
import json
import statistics
import subprocess
import time
from unittest.mock import patch

from pyspark.sql import SparkSession
from fabricops_kit.io import shared


def main():
    """Run equivalent validators against valid and invalid synthetic inputs."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', default='f73610501b619b387139298de378480e40f2d18b')
    parser.add_argument('--rows', type=int, default=10000)
    parser.add_argument('--repeats', type=int, default=3)
    args = parser.parse_args()
    source = subprocess.check_output(['git', 'show', args.baseline + ':src/fabricops_kit/io/shared.py'], text=True)
    node = next(node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef) and node.name == 'validate_metadata_primary_key')
    namespace = dict(vars(shared))
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<baseline>', 'exec'), namespace)
    spark = (SparkSession.builder.master('local[2]').appName('metadata-key-benchmark')
        .config('spark.ui.enabled', 'false').config('spark.sql.shuffle.partitions', '2').getOrCreate())
    spark.sparkContext.setLogLevel('ERROR')
    DataFrame = type(spark.range(1))
    output = {'environment': 'synthetic local Spark; no Fabric/Delta measurements', 'rows': args.rows, 'cases': {}}
    try:
        valid = spark.range(args.rows).selectExpr('cast(id as string) as run_id')
        invalid = valid.selectExpr("case when run_id = '0' then cast(null as string) else run_id end as run_id")
        for name, frame in [('valid', valid), ('null_key', invalid)]:
            output['cases'][name] = {}
            for label, function in [('before', namespace['validate_metadata_primary_key']), ('after', shared.validate_metadata_primary_key)]:
                elapsed, counts, outcomes = [], [], []
                for _ in range(args.repeats + 1):
                    calls = []
                    original = DataFrame.count
                    def count(self):
                        calls.append(1)
                        return original(self)
                    started = time.perf_counter()
                    with patch.object(DataFrame, 'count', count):
                        try:
                            function('METADATA_PIPELINE_RUN', frame)
                            outcomes.append('accepted')
                        except ValueError:
                            outcomes.append('rejected')
                    elapsed.append(time.perf_counter() - started)
                    counts.append(len(calls))
                output['cases'][name][label] = {'cold_seconds': elapsed[0], 'warm_median_seconds': statistics.median(elapsed[1:]),
                    'actions': counts, 'outcomes': outcomes}
        print(json.dumps(output, indent=2))
    finally:
        spark.stop()


if __name__ == '__main__':
    main()
