"""Synthetic warm Spark acceptance harness. No production reads or writes.

Run with PYTHONPATH=src python scripts/benchmark_warm_spark.py --output /tmp/warm.json
or import benchmark(spark, ...) in an isolated Fabric notebook. Use the existing
session there. For a direct comparison run with the profiling changes installed
and pass the original shared.py text from the trusted baseline as baseline_source.
Never pass untrusted Python. Compare separate checkouts if git is unavailable.

Example for a signed-in isolated Fabric notebook with the script on sys.path::

    from benchmark_warm_spark import benchmark
    results = benchmark(spark, rows=10000, shape="pair", cached=True, pandas=True,
                        cases=("grain", "frequency", "profile", "mixed", "append"))
    large = benchmark(spark, rows=1000000, width=64, shape="single",
                      cases=("frequency", "profile"))

Capture Spark UI plans and task metrics by reported job group in Fabric. The
CLI extracts them from a private local event log. Compare equal pool settings,
partitioning, cache state and concurrency. Report each repeat. The first
action is the first probe of this invocation, not proof of executor coldness.
The append case times frozen input preparation only. Use the Delta publication
integration suite for physical Write, retry and receipt verification. For
end-to-end acceptance, compare matched synthetic Runs on isolated targets,
including disabled, due Essential and unchanged scheduling. Inspect exclusive
ExecutionTiming phases and capacity telemetry separately from these kernels.

The only pandas input is generated here, fixed-width non-null integers. No
caller-supplied frame, inferred cardinality, sample or optimizer estimate can
authorize collection. This is not a production routing policy.
"""
import argparse
import ast
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from itertools import combinations
import hashlib
import inspect
import json
import math
from pathlib import Path
import resource
import statistics
import subprocess
import tempfile
import time
from uuid import uuid4

from pyspark import StorageLevel
from pyspark.sql import SparkSession, Window, functions as F
from fabricops_kit.pipeline import shared

BASE = "47fb9d5bbd5fa9ef3c845c828d28e20c6885d80e"


def _baseline(source):
    """Load only the original Grain kernel, as in benchmark_grain_candidates."""
    # The notebook entrypoint accepts text. Verify the pinned source before
    # compiling any decorators, defaults or function body supplied by a caller.
    digest = hashlib.sha256(source.replace("\r\n", "\n").encode()).hexdigest()
    if digest != "89c9ab183b93d92926781c6319a43e1f385eea578d45d5109e72aaa03a62abbc":
        raise ValueError(f"Expected pipeline/shared.py from {BASE}")
    node = next(n for n in ast.parse(source).body if getattr(n, "name", "") == "_spark_profile_key_candidates")
    namespace = vars(shared).copy()
    exec(compile(ast.Module(body=[node], type_ignores=[]), "<baseline>", "exec"), namespace)
    return namespace[node.name]


def _local_grain(pdf):
    """Exact search on the complete generated int64 fixture, including ties."""
    counts = pdf.nunique()
    names = sorted(pdf.columns, key=lambda name: (-int(counts[name]), name.casefold()))
    for width in range(1, 4):
        for group in combinations(names, width):
            if not pdf.duplicated(subset=list(group)).any():
                return [shared._key_candidate_payload(group, row_count=len(pdf))]
    return []


def _labelled_frequency(df, rows):
    """Compare a single labelled aggregation with native per-column branches."""
    pairs = [F.struct(F.lit(c).alias("name"), F.col(c).cast("string").alias("value")) for c in df.columns]
    grouped = (df.select(F.explode(F.array(*pairs)).alias("pair")).select("pair.*")
               .groupBy("name", "value").count())
    ranking = Window.partitionBy("name").orderBy(F.desc("count"), F.asc_nulls_first("value"))
    return (grouped.withColumn("rank", F.row_number().over(ranking)).where("rank <= 5")
            .select("name", F.lit("bigint"), "value", "count", F.round(F.col("count") / rows * 100, 3),
                    "rank", F.lit(rows), F.lit(rows)))


def _local_frequency(projected, rows, schema, details):
    """Include conversion both ways and consumption for the fixed integer fixture."""
    started = time.perf_counter()
    pdf = projected.toPandas()
    details["collection_seconds"] = time.perf_counter() - started
    if len(pdf) != rows or not all(dtype == "int64" for dtype in pdf.dtypes):
        raise AssertionError("Unexpected fixture conversion")
    details["pandas_bytes"] = int(pdf.memory_usage(deep=True).sum())
    started = time.perf_counter()
    output = []
    for name in pdf.columns:
        counts = pdf[name].value_counts()
        ordered = sorted(counts.items(), key=lambda item: (-int(item[1]), str(item[0])))
        for rank, (value, count) in enumerate(ordered[:5], 1):
            percent = Decimal(str(int(count) / rows * 100)).quantize(Decimal(".001"), rounding=ROUND_HALF_UP)
            output.append((name, "bigint", str(value), int(count), float(percent), rank, rows, rows))
    details["calculation_seconds"] = time.perf_counter() - started
    started = time.perf_counter()
    result = projected.sparkSession.createDataFrame(output, schema)
    details["creation_seconds"] = time.perf_counter() - started
    return sorted(result.collect())


def _measure(spark, methods, repeats):
    """Alternate methods and compare every consumed output against the first."""
    sc = spark.sparkContext
    tracker = sc.statusTracker()
    records = {name: [] for name in methods}
    keys = ["spark.jobGroup.id", "spark.job.description", "spark.job.interruptOnCancel"]
    previous = {key: sc.getLocalProperty(key) for key in keys}
    sentinel = expected = object()
    try:
        for iteration in range(repeats + 1):
            order = list(methods)
            if iteration % 2:
                order.reverse()
            for name in order:
                group = f"warm-{uuid4().hex}"
                sc.setJobGroup(group, name)
                details = {}
                with shared.ExecutionTiming(name) as timing:
                    started = time.perf_counter()
                    value = methods[name](details)
                    elapsed = time.perf_counter() - started
                if expected is sentinel:
                    expected = value
                if value != expected:
                    raise AssertionError(f"Output mismatch in {name} at iteration {iteration}")
                jobs = tracker.getJobIdsForGroup(group)
                phases = timing.snapshot()["phases"]
                records[name].append(dict(group=group, seconds=elapsed, jobs=len(jobs),
                    python_process_high_water_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                    exclusive=[(p["name"], p["exclusive_seconds"], p["counts"]) for p in phases], **details))
    finally:
        for key, value in previous.items():
            sc.setLocalProperty(key, value)
    result = {}
    for name, runs in records.items():
        warm = sorted(r["seconds"] for r in runs[1:])
        result[name] = dict(warmup=runs[0], samples=runs[1:], n=len(warm),
            median=statistics.median(warm), p95=warm[math.ceil(.95 * len(warm)) - 1])
    return result


def _events(directory, results):
    """Attribute actual tasks by stage submission, excluding reused skipped stages."""
    groups = {row["group"]: row for methods in results.values() for item in methods.values()
              for row in [item["warmup"], *item["samples"]]}
    stages = {}
    executions = {}
    for path in sorted(directory.rglob("*")):
        if not path.is_file() or path.name.startswith((".", "appstatus")):
            continue
        with path.open() as stream:
            for line in stream:
                event = json.loads(line)
                if event["Event"].endswith("SparkListenerSQLExecutionStart"):
                    group = event.get("jobGroupId")
                    if group in groups:
                        row = groups[group]
                        row["sql_executions"] = row.get("sql_executions", 0) + 1
                        # Retain plans for one representative repeat only.
                        if any(row is item["warmup"] for methods in results.values() for item in methods.values()):
                            plan = {"initial": event["physicalPlanDescription"]}
                            row.setdefault("plans", []).append(plan)
                            executions[event["executionId"]] = plan
                if event["Event"].endswith("SparkListenerSQLAdaptiveExecutionUpdate"):
                    if event["executionId"] in executions:
                        executions[event["executionId"]]["adaptive"] = event["physicalPlanDescription"]
                if event["Event"] == "SparkListenerStageSubmitted":
                    group = (event.get("Properties") or {}).get("spark.jobGroup.id")
                    if group in groups:
                        totals = groups[group].setdefault("metrics", Counter())
                        stages[event["Stage Info"]["Stage ID"]] = totals
                        totals["stages"] += 1
                if event["Event"] == "SparkListenerTaskEnd" and event["Stage ID"] in stages:
                    totals = stages[event["Stage ID"]]
                    m = event["Task Metrics"]
                    totals["tasks"] += 1
                    totals["input_bytes"] += m["Input Metrics"]["Bytes Read"]
                    totals["input_rows"] += m["Input Metrics"]["Records Read"]
                    totals["shuffle_written"] += m["Shuffle Write Metrics"]["Shuffle Bytes Written"]
                    totals["memory_spill"] += m["Memory Bytes Spilled"]
                    totals["disk_spill"] += m["Disk Bytes Spilled"]
                    totals["peak_task_execution_bytes"] = max(totals["peak_task_execution_bytes"], m["Peak Execution Memory"])


def benchmark(spark, *, rows=1000, width=4, repeats=5, shape="none", cached=False,
              baseline_source=None, cases=("grain", "frequency", "append"), pandas=False):
    """Use only synthetic frames. Leave Fabric session settings and lifecycle intact."""
    if rows < 1 or width < 2 or repeats < 1:
        raise ValueError("Use positive rows and repeats with at least two columns")
    if width > 16 and shape != "single" and "grain" in cases and baseline_source:
        raise ValueError("Exhaustive wide baseline would submit thousands of jobs. Use --shape single or omit Grain.")
    sc = spark.sparkContext
    started = time.perf_counter()
    spark.range(1).count()
    report = dict(spark=spark.version, first_action_seconds=time.perf_counter()-started,
        rows=rows, width=width, shape=shape, cached=cached,
        dynamic_allocation=sc.getConf().get("spark.dynamicAllocation.enabled", "unset"),
        executors_including_driver=sc._jsc.sc().getExecutorMemoryStatus().size(),
        settings={key: spark.conf.get(key) for key in ("spark.sql.adaptive.enabled",
            "spark.sql.shuffle.partitions", "spark.sql.execution.arrow.pyspark.enabled")},
        results={})
    results = report["results"]
    started = time.perf_counter()
    expressions = [f"cast(floor(id / {2 ** (i % 16)}) % 2 as bigint)" for i in range(width)]
    if shape == "single":
        expressions[0] = "id"
    elif shape == "pair":
        expressions[-2:] = ["id % 100", "cast(floor(id/100) as bigint)"]
    elif shape == "skew":
        expressions[0] = "if(id % 100 = 0, id, cast(0 as bigint))"
    elif shape != "none":
        raise ValueError("Unknown shape")
    df = spark.range(rows).selectExpr(*(f"{expr} as c{i}" for i, expr in enumerate(expressions)))
    report["planning_seconds"] = time.perf_counter() - started
    report["input_plan"] = df._jdf.queryExecution().executedPlan().toString()
    # Allow for Python row objects and multiple temporary copies before transfer.
    bound = rows * (256 + 96 * width)
    report["local_budget_estimate"] = bound
    eligible = pandas and rows <= 10000 and bound <= 10 * 1024**2 and bool({"grain", "frequency"}.intersection(cases))
    report["local_enabled"] = eligible
    report["local_requested"] = pandas
    report["installed_grain_pruning"] = hasattr(shared, "_possible_grain_keys")
    # is_cached tracks just this Python object. Spark can already have an
    # equivalent plan cached by another DataFrame in the notebook.
    report["preexisting_cache"] = df.storageLevel != StorageLevel.NONE
    owned = cached and not report["preexisting_cache"]
    try:
        if owned:
            started = time.perf_counter()
            df.cache().count()
            report["cache_fill_seconds"] = time.perf_counter() - started
        if "grain" in cases:
            def discover(fn):
                return lambda details: fn(df, None, max_columns=3, max_candidates=1)
            methods = {}
            if baseline_source:
                methods["baseline"] = discover(_baseline(baseline_source))
            methods["installed"] = discover(shared._spark_profile_key_candidates)
            if eligible:
                started = time.perf_counter()
                resident = df.toPandas()
                report["resident_setup_seconds"] = time.perf_counter() - started

                def local(details, collect):
                    started = time.perf_counter()
                    pdf = df.toPandas() if collect else resident
                    details["collection_seconds"] = time.perf_counter() - started
                    details["pandas_bytes"] = int(pdf.memory_usage(deep=True).sum())
                    if len(pdf) != rows or not all(dtype == "int64" for dtype in pdf.dtypes):
                        raise AssertionError("Unexpected fixture conversion")
                    return _local_grain(pdf)

                methods["pandas_including_transfer"] = lambda d: local(d, True)
                methods["already_local"] = lambda d: local(d, False)
            results["grain"] = _measure(spark, methods, repeats)
        if "frequency" in cases:
            selected = df.columns[:2]
            projected = df.select(*selected)
            def frequency(known):
                def consume(details):
                    frame = shared.build_frequency_distribution_dataframe(projected, columns=selected, top_n=5, **known)
                    return sorted(frame.collect())
                return consume
            methods = {"native": frequency({})}
            if "pinned_rows" in inspect.signature(shared.build_frequency_distribution_dataframe).parameters:
                # Exact denominators are known by construction on this fixture.
                known = tuple(dict(COLUMN_NAME=name, DATA_TYPE="bigint", ROW_COUNT=rows,
                                   NON_NULL_COUNT=rows) for name in selected)
                methods["known_counts"] = frequency({"pinned_rows": known})
            methods["labelled"] = lambda d: sorted(_labelled_frequency(projected, rows).collect())
            if eligible:
                schema = shared.build_frequency_distribution_dataframe(projected, columns=selected, top_n=5).schema
                methods["pandas_round_trip"] = lambda d: _local_frequency(projected, rows, schema, d)
            results["frequency"] = _measure(spark, methods, repeats)
        if "mixed" in cases:
            # A small output over an expensive input. Keep variable-width,
            # nested and floating-point semantics entirely in Spark.
            mixed = (spark.range(rows).selectExpr("id % 1000 as k", "sha2(cast(id as string),256) as token")
                     .groupBy("k").agg(F.max("token").alias("token")).selectExpr(
                         "k", "if(k%3=0,null,repeat(token,16)) as payload",
                         "cast(k / 10 as decimal(18,3)) as amount",
                         "timestamp_seconds(1615705200+k) as observed",
                         "if(k%5=0,cast('NaN' as double),-0.0D) as reading",
                         "array(token, cast(null as string)) as nested"))

            def mixed_profile(details, detach):
                frame = shared.build_profile_dataframe(mixed, profiling_mode="full")
                if detach:
                    frame = spark.createDataFrame(frame.collect(), frame.schema)
                return [tuple("NaN" if isinstance(v, float) and math.isnan(v) else v for v in row)
                        for row in frame.collect()]

            results["mixed_full"] = _measure(spark, {
                "detach": lambda d: mixed_profile(d, True), "direct": lambda d: mixed_profile(d, False)}, repeats)
        if "profile" in cases:
            # Compare the original driver round trip with direct consumption of
            # compact results. Include the business aggregate in both timings.
            for mode in ("essential", "full"):
                def profile(details, detach):
                    frame = shared.build_profile_dataframe(df, profiling_mode=mode)
                    if detach:
                        frame = spark.createDataFrame(frame.collect(), frame.schema)
                    return frame.collect()
                results[mode] = _measure(spark, {
                    "detach": lambda d: profile(d, True), "direct": lambda d: profile(d, False)}, repeats)
        if "append" in cases:
            distinct = max(1, rows // 10)
            source = spark.range(rows).select(F.sha2((F.col("id") % distinct).cast("string"), 256).alias("_row_hash"))
            for unseen in sorted({0, distinct // 100, distinct}):
                target = spark.range(unseen, unseen + 10 * rows).selectExpr("sha2(cast(id as string),256) _row_hash")

                def checkpoint(details, observe):
                    # Rebuild both anti-joins. Reusing an executed AQE plan on just
                    # one side incorrectly amortizes its exchange across repeats.
                    filtered = shared.filter_unpublished_rows(source, {}, context={}, target_hashes=target)
                    name = "trial_" + uuid4().hex
                    if observe:
                        try:
                            filtered = filtered.observe(name, F.count("*").alias("rows"))
                        except Exception:
                            details["unsupported"] = True
                    frozen = shared.materialize_pipeline_write_snapshot(filtered)
                    try:
                        count = None
                        if observe and not details.get("unsupported"):
                            try:
                                count = filtered._jdf.queryExecution().observedMetrics().apply(name).getAs("rows")
                            except Exception:
                                count = None
                            if type(count) is not int or count < 0:
                                details["unsupported"] = True
                                count = None
                        if count is None:
                            count = frozen.count()
                        if count != unseen:
                            raise AssertionError("Unexpected post-filter count")
                        return count
                    finally:
                        frozen.unpersist()

                results[f"unseen_{unseen}"] = _measure(spark, {
                    "count": lambda d: checkpoint(d, False), "observe": lambda d: checkpoint(d, True)}, repeats)
    finally:
        if owned:
            df.unpersist(blocking=True)
    return report


def main():
    """Start one local session and parse the completed event log after shutdown."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rows", type=int, default=1000)
    parser.add_argument("--width", type=int, choices=[4, 16, 64], default=4)
    parser.add_argument("--shape", choices=["none", "single", "pair", "skew"], default="none")
    parser.add_argument("--cached", action="store_true")
    parser.add_argument("--pandas", action="store_true")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--cases", nargs="+", choices=["grain", "frequency", "append", "profile", "mixed"],
                        default=["grain", "frequency", "append"])
    args = parser.parse_args()
    source = (subprocess.check_output(["git", "show", BASE + ":src/fabricops_kit/pipeline/shared.py"], text=True)
              if "grain" in args.cases else None)
    with tempfile.TemporaryDirectory() as root:
        started = time.perf_counter()
        spark = (SparkSession.builder.master("local[2]").appName("synthetic-warm")
            .config("spark.sql.shuffle.partitions", "2").config("spark.ui.enabled", "false")
            .config("spark.eventLog.enabled", "true").config("spark.eventLog.compress", "false")
            .config("spark.eventLog.dir", root).getOrCreate())
        acquisition = time.perf_counter() - started
        try:
            report = benchmark(spark, baseline_source=source, rows=args.rows, width=args.width,
                shape=args.shape, repeats=args.repeats, cached=args.cached, pandas=args.pandas, cases=args.cases)
        finally:
            spark.stop()
        report["baseline_revision"] = BASE if source else None
        report["session_seconds"] = acquisition
        _events(Path(root), report["results"])
        args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
