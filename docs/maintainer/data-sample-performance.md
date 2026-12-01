# Dataset sample performance verification

Sample publication remains **disabled by default**. Enable it only for a measured workload after checking the separately protected `METADATA_DATA_SAMPLE` permissions.

## Reproduction and measurement scope

```bash
PYTHONPATH=src PYSPARK_PYTHON="$(pwd)/.venv/bin/python" .venv/bin/python scripts/benchmark_data_samples.py --output work/data-sample-benchmark.json --repeats 3
```

The harness compares canonical Standard profile kernels, Standard plus bounded sampling, and frequency-enabled profile kernels on uncached synthetic Parquet sources: 1,000 × 8 (small), 1,000,000 × 8 (large), and 10,000 × 64 (wide). It alternates execution order across three repetitions and records elapsed time, explicit actions, Spark jobs/stages, actual task input metrics and Metadata write proxies. OS cache and JIT warm-up remain visible; this is exploratory local evidence rather than a Fabric capacity claim.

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
