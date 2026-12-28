# Dataset sample performance verification

The original measurements below predate Essential and Full. Repeat the comparison on the current build before making a capacity estimate. Standalone `profile_table(data_sample_enabled=True, ...)` requests samples. Pipeline sample publication has been removed. Sample publication remains **disabled by default**. Enable it only for a measured workload after checking the separately protected `METADATA_DATA_SAMPLE` permissions.

## Reproduction and measurement scope

```bash
PYTHONPATH=src PYSPARK_PYTHON="$(pwd)/.venv/bin/python" .venv/bin/python scripts/benchmark_data_samples.py --output work/data-sample-benchmark.json --repeats 3
```

The current harness compares Essential, Full, bounded sampling and frequency requests on uncached synthetic Parquet sources: 1,000 × 8 (small), 1,000,000 × 8 (large), and 10,000 × 64 (wide). It alternates execution order across three repetitions and records elapsed time, explicit actions, Spark jobs/stages, actual task input metrics and Metadata write proxies. OS cache and JIT warm-up remain visible; this is exploratory local evidence rather than a Fabric capacity claim.

One Parquet write represents a profile Metadata publication; a second represents sample or frequency Metadata. Actual Fabric Delta publication also enforces canonical keys, checks the active Catalogue parent and retries aborted Metadata conflicts. Those service costs and effective permissions require a signed-in Fabric run before enabling the feature. The local proxy does not establish a latency bound for them.

The first exploratory run exhausted the default 1 GiB JVM heap during Standard aggregation, before sampling that measurement. The harness uses an explicit 4 GiB driver heap and limits retained SQL execution history for the recorded run. Completed measurements are written incrementally to a `.jsonl` sibling so an interrupted run retains evidence.

## Recorded results

Medians of three repetitions, measured locally on 1 December 2026. The source contains modular integers and is highly compressible; elapsed times are workload-specific. [All repetitions and task metrics](../reference/_data/data-sample-benchmark.json) are retained.

| Dataset | Standard (s) | Standard + sample (s) | Frequency (s) | Sampling overhead |
| --- | ---: | ---: | ---: | ---: |
| small | 2.406 | 2.812 | 5.562 | 16.9% |
| large | 3.506 | 3.581 | 7.321 | 2.1% |
| wide | 42.360 | 42.403 | 71.318 | 0.1% |

Sampling adds **one candidate collection action and one sample-write proxy**: +2 jobs, +2 stages and +1 source-read stage in all three cases. Standard uses two explicit actions and one Metadata write proxy; each other mode uses four explicit actions and two write proxies. Source schema discovery can also create implicit Spark jobs.

| Dataset / mode | Jobs | Stages | Source-read stages | Task input records | Metadata write proxies |
| --- | ---: | ---: | ---: | ---: | ---: |
| small / standard | 19 | 43 | 8 | 8,000 | 1 |
| small / standard plus sample | 21 | 45 | 9 | 8,500 | 2 |
| small / frequency | 45 | 85 | 24 | 24,000 | 2 |
| large / standard | 19 | 43 | 8 | 8,000,000 | 1 |
| large / standard plus sample | 21 | 45 | 9 | 8,004,096 | 2 |
| large / frequency | 45 | 85 | 24 | 24,000,000 | 2 |
| wide / standard | 131 | 323 | 64 | 640,000 | 1 |
| wide / standard plus sample | 133 | 325 | 65 | 644,096 | 2 |
| wide / frequency | 325 | 645 | 192 | 1,920,000 | 2 |

Task input records count repeated column scans, not distinct source rows. The bounded sample still physically read 500 rows in the small case and 4,096 in the large/wide cases, while returning at most 32 candidates. No extra source count was used. Full input-byte metrics are in the JSON.

The sample increment is materially lighter than frequency profiling in jobs, stages and source reads; both modes use four explicit driver actions. Small-dataset relative overhead (16.9%) is material, and actual Fabric Delta validation/publication was not measured. Therefore **default remains False**. Use the omission fallback for unsupported paths; do not enable publication for a workload until its end-to-end service measurements are acceptable.

## Failure behavior and rollout gates

Oversize rows, unsupported/wide schemas, unversioned sources, missing permissions and sample publication failures produce omitted/failed references without replaying business writes. No partial capture is displayed as valid. A stale profile, replaced schema, mismatched Run or a failed retry reference makes an earlier payload unavailable. Unversioned file reads, append file Writes and Warehouse sources use the documented omission fallback without a source-sampling action.

Before merging/enabling a workload, run the same three modes on its Fabric capacity using the actual configured Metadata path and capture Spark UI/event-log jobs, stages, source input and Metadata transaction counts. Include small, large and wide datasets, Read, committed Write output, retry conflicts, denied sample-table access and capture failures. Confirm that the Governance reviewer can read the sample and Run references while Engineering sources remain inaccessible. Retain measured latency and access evidence in the PR; do not infer Fabric acceptance from local tests or Parquet write proxies.

## Fabric acceptance harness

Use a signed-in **isolated Engineering workspace** with its own Metadata and a
separate test Lakehouse. Run the normal Demo setup and `setup_notebook()` once.
Only use this cell where Ungoverned execution is explicitly permitted. The
fixture is a nonempty, immutable synthetic Warehouse table in the dedicated
`perf_test` schema with simple business column names and no audit columns.
Pre-create the same schema in the test Lakehouse. Review both configured
aliases against the physical workspace before running. Each call creates a
new table. Nothing is dropped, truncated or replayed.

```python
from time import perf_counter
from uuid import uuid4
import fabricops_kit as kit


def measure_append(*, warehouse, lakehouse, fixture, case):
    if case not in ("native", "disabled", "essential", "full"):
        raise ValueError("Choose a benchmark case")
    if not fixture.startswith("perf_") or not fixture.replace("_", "").isalnum():
        raise ValueError("Use a synthetic perf_ table")
    schema = "perf_test"
    target = "perf_" + uuid4().hex
    print("Test target", target)
    start = perf_counter()
    if case == "native":
        source = kit.read_warehouse_table(schema, fixture, store=warehouse)
        read_end = perf_counter()
        kit.write_lakehouse_table(source, target, schema=schema, store=lakehouse, mode="append")
        end = write_end = perf_counter()
        run_id = profile = written = outcome = None
    else:
        run = kit.setup_pipeline(profiling_mode=None if case == "disabled" else case)
        result = None
        try:
            try:
                read = kit.orchestrate_read(store=warehouse, schema=schema, table_name=fixture)
                source = read["dataframe"]
                read_end = perf_counter()
                result = kit.orchestrate_write(source, store=lakehouse, schema=schema,
                                                table_name=target, write_mode="append_all")
                write_end = perf_counter()
            except Exception:
                kit.finalize_pipeline(run, failed=True)
                raise
            final = kit.finalize_pipeline(run)
            end = perf_counter()
            run_id = run.plan.plan_id
            outcome = result["publication_status"]
            if final["status"] != "ungoverned_completed" or outcome != "published":
                raise RuntimeError("Inspect Run and publication evidence before continuing")
            profile = (read.get("profile_result") or {}).get("status")
            written = result["write_metrics"].get("rows_committed")
        finally:
            if result is not None:
                result["dataframe"].unpersist()

    # Separate verification jobs from the timed workload. Check multiplicity too.
    expected = kit.read_warehouse_table(schema, fixture, store=warehouse)
    physical = kit.read_lakehouse_table(target, store=lakehouse, schema=schema)
    actual = physical.select(*expected.columns)
    if expected.exceptAll(actual).take(1) or actual.exceptAll(expected).take(1):
        raise AssertionError("Business row mismatch")
    if case != "native" and physical.where(
        "_row_hash IS NULL OR NOT (_row_hash RLIKE '^[0-9a-f]{64}$')"
    ).take(1):
        raise AssertionError("Missing or invalid physical hash")
    rows = actual.count()
    if rows == 0 or (written is not None and written != rows):
        raise AssertionError("Unexpected publication total")
    return dict(case=case, target=target, run_id=run_id, profile=profile,
                published=outcome, rows=rows, reported_rows=written,
                setup_and_read_s=read_end-start, write_s=write_end-read_end,
                finalize_s=end-write_end, elapsed_s=end-start)
```

For the pre-change build use its own setup cell with `profiling_enabled=False`
for disabled and `profiling_enabled=True` for the original profile. Keep the
other settings equal. Start with 100K rows and four nullable columns. Repeat
with 1M and 10M+, 16 and 64 columns, low and high cardinality, skew, strings,
dates and numerics. Warm up once, then alternate case order at least five
times. Use distinct identical fixture copies for due profiles and the same
fixture within the interval for a skip. Check actual profile decisions in
Run evidence. Keep fresh, skipped and failed results separate.

Record raw rows returned by the harness and medians with commit, capacity,
runtime, input version, partitioning and cache state. Export Spark monitoring
jobs and stages for the timed interval, excluding verification. Record scan
branches, input records and bytes, shuffle, spill and checkpoint size. Record
connector, hash, freeze, Metadata retry and publication timings where exposed.
Leave missing counters unavailable. The Read can be lazy. Compare elapsed
through finalization and avoid adding nested operation durations. Native I/O
omits managed hashes, receipts and Metadata.

Separately use seeded, isolated targets for growing history, incremental and
projected Reads, multiple consumers, files and strategy-specific comparisons.
Verify exact checks and approved policies, physical audit columns, receipt and
accepted progress. Interrupt between sink commit and Metadata confirmation,
recover once, then verify that a fresh Full append adds a second copy. Never
repeat a successful append to a production table. Compare SCD and deduplicating
writes only against equivalent semantics. Run protected samples, Grain and
frequency separately under their required permissions.
