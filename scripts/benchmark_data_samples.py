"""Benchmark canonical profile kernels and bounded sampling on local Parquet sources.

Metadata transport is a Parquet write proxy, not a Fabric Delta transaction. Keep
sampling disabled until representative Fabric runs validate the complete path.
"""
from __future__ import annotations

import argparse
import json
import tempfile
import time
from pathlib import Path

from pyspark.sql import SparkSession, functions as F

from fabricops_kit.pipeline.shared import (
    build_frequency_distribution_dataframe, build_profile_dataframe, capture_data_sample,
)


def benchmark(spark, root, *, name, rows, width, repeats, progress):
    """Measure identical uncached sources and retain job/stage attribution."""
    source_path = str(root / name / 'source')
    spark.range(rows).select(*[(F.col('id') % (index + 7)).alias(f'c{index}')
                              for index in range(width)]).write.parquet(source_path)
    measurements = []
    tracker = spark.sparkContext.statusTracker()
    for repeat in range(repeats):
        # Alternate order to expose warm-up and filesystem-cache effects.
        modes = ['essential', 'full', 'essential_plus_sample', 'frequency']
        if repeat % 2:
            modes.reverse()
        for mode in modes:
            group = f'{name}-{repeat}-{mode}'
            spark.sparkContext.setJobGroup(group, group)
            began = time.perf_counter()
            source = spark.read.parquet(source_path)
            profile = build_profile_dataframe(source, profiling_mode='full' if mode == 'full' else 'essential')
            profile_rows = profile.collect()
            frequency = None
            if mode == 'frequency':
                frequency = build_frequency_distribution_dataframe(source, columns=source.columns, top_n=5)
                frequency_rows = frequency.collect()
            sample = capture_data_sample(source) if mode == 'essential_plus_sample' else None
            kernel_seconds = time.perf_counter() - began
            output = root / name / group
            spark.createDataFrame(profile_rows, profile.schema).write.parquet(str(output / 'profile'))
            if frequency is not None:
                spark.createDataFrame(frequency_rows, frequency.schema).write.parquet(str(output / 'frequency'))
            if sample is not None:
                spark.createDataFrame([(json.dumps(sample),)], ['sample_json']).write.parquet(str(output / 'sample'))
            elapsed = time.perf_counter() - began
            jobs = sorted(tracker.getJobIdsForGroup(group))
            stages = sorted({int(stage) for job in jobs for stage in tracker.getJobInfo(job).stageIds})
            measurements.append({'status': 'passed', 'dataset': name, 'rows': rows, 'columns': width, 'repeat': repeat,
                'mode': mode, 'elapsed_seconds': round(elapsed, 4), 'kernel_seconds': round(kernel_seconds, 4),
                'spark_jobs': len(jobs), 'spark_stages': len(stages), 'stage_ids': stages,
                'actions': (2 + (width + 3) // 4 + 1 if mode == 'full' and width > 4
                            else 5 if mode in {'frequency', 'essential_plus_sample'} else 3),
                'metadata_write_proxies': 1 if mode in {'essential', 'full'} else 2,
                'sample_status': sample['capture_status'] if sample else None})
            with progress.open('a') as stream:
                stream.write(json.dumps(measurements[-1]) + '\n')
            print(group, round(elapsed, 3), flush=True)
    spark.sparkContext.setLocalProperty('spark.jobGroup.id', None)
    return measurements


def attach_source_metrics(event_root, measurements):
    """Read actual task input metrics from Spark's uncompressed event log."""
    stages = {}
    for path in event_root.rglob('*'):
        if not path.is_file() or path.name.startswith('.'):
            continue
        for line in path.read_text(errors='ignore').splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get('Event') != 'SparkListenerTaskEnd':
                continue
            metrics = event.get('Task Metrics', {}).get('Input Metrics', {})
            item = stages.setdefault(event['Stage ID'], {'bytes': 0, 'records': 0, 'tasks': 0})
            item['bytes'] += metrics.get('Bytes Read', 0)
            item['records'] += metrics.get('Records Read', 0)
            item['tasks'] += int(metrics.get('Records Read', 0) > 0)
    for row in measurements:
        relevant = [stages.get(stage, {}) for stage in row.pop('stage_ids')]
        row['source_input_bytes'] = sum(item.get('bytes', 0) for item in relevant)
        row['source_input_records'] = sum(item.get('records', 0) for item in relevant)
        row['source_read_tasks'] = sum(item.get('tasks', 0) for item in relevant)
        row['source_read_stages'] = sum(item.get('records', 0) > 0 for item in relevant)


def main():
    """Write measurements with explicit scope and failure behavior."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--repeats', type=int, default=3)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='fabricops-samples-') as directory:
        root = Path(directory)
        events = root / 'events'
        events.mkdir()
        spark = (SparkSession.builder.master('local[2]').appName('data-sample-benchmark')
            .config('spark.driver.host', '127.0.0.1').config('spark.driver.bindAddress', '127.0.0.1')
            .config('spark.ui.enabled', 'false').config('spark.sql.shuffle.partitions', '4')
            .config('spark.driver.memory', '4g').config('spark.sql.ui.retainedExecutions', '5')
            .config('spark.eventLog.enabled', 'true').config('spark.eventLog.compress', 'false')
            .config('spark.eventLog.dir', str(events)).getOrCreate())
        spark.sparkContext.setLogLevel('ERROR')
        args.output.parent.mkdir(parents=True, exist_ok=True)
        progress = args.output.with_suffix('.jsonl')
        progress.write_text('')
        output = {'runtime': f'local Spark {spark.version}, Java 21, two workers, 4 GiB driver heap',
            'limitations': 'Canonical profile/frequency kernels; uncached synthetic Parquet sources. OS cache and JIT warm-up retained. One/two Parquet metadata write proxies; excludes Fabric Delta key enforcement, Catalogue checks, network, identity/permission and transaction latency. This is not Fabric acceptance evidence.',
            'measurements': [], 'default_enabled': False}
        try:
            for name, rows, width in [('small', 1000, 8), ('large', 1000000, 8), ('wide', 10000, 64)]:
                output['measurements'].extend(benchmark(spark, root, name=name, rows=rows, width=width, repeats=args.repeats, progress=progress))
            output['failure_behavior'] = {
                'oversize_row': capture_data_sample(spark.range(1).select(F.repeat(F.lit('x'), 20000).alias('value')))['capture_status'],
                'too_wide': capture_data_sample(spark.range(1).select(*[F.lit(1).alias(f'c{i}') for i in range(257)]))['capture_status'],
                'metadata_failure': 'Unit-tested: failed reference only; no business write replay or pipeline failure.'}
        finally:
            spark.stop()
        attach_source_metrics(events, output['measurements'])
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(output, indent=2) + '\n')
        print(str(args.output))


if __name__ == '__main__':
    main()
