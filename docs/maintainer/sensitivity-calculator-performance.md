# Standalone sensitivity calculator performance

**Retain the 2 MiB (2,097,152-byte) upload limit and 500-column safeguard.** These are application-imposed browser safety limits, not Microsoft Fabric limits. There is no separate row-count limit, sampling or silent truncation. The 10-row preview does not bound profiling.

## Reproduce

Install the project’s docs/test dependencies, Playwright and Chromium, then run from the repository root:

```bash
PYTHONPATH=src python scripts/benchmark_sensitivity_calculator.py --output work/sensitivity-benchmark.json
```

Use `--browser /path/to/chromium` if Chromium is not on PATH. `--sizes 2 4 8` selects the target input sizes in MiB. The harness constructs complete synthetic records, serves a temporary local source bundle and runs the actual Pyodide Web Worker. Only its temporary benchmark worker overrides the Python byte budget to 16 MiB to explore larger inputs; production checks are unchanged. It checks that every case profiles all input rows. Inputs and the temporary site are not committed.

## Recorded results

Exploratory local Linux/Chromium 154.0.8037.57 measurements with Pyodide 0.27.7. Each case uses a fresh worker after runtime initialisation; static runtime downloads are cached. These are individual observations, not medians or portable latency guarantees. Timing includes Python parsing, inference, conversion, exact metrics and response creation, but excludes runtime startup and page rendering. The retained JSON also records browser-to-worker round-trip time and exact file bytes.

Memory is the WebAssembly linear-memory size after profiling. It grows without shrinking during the measurement, so it reveals allocator growth, but it is **not total browser memory or peak resident memory**: JavaScript strings, structured clones, the DOM and browser overhead are additional. The initial Wasm allocation was 41.56 MiB.

| Shape | Target MiB | Rows × columns | Worker seconds | Wasm MiB after |
| --- | ---: | ---: | ---: | ---: |
| tall | 2 | 1,048,573 × 1 | 2.868 | 59.88 |
| wide | 2 | 1,396 × 500 | 1.975 | 59.88 |
| mixed | 2 | 74,897 × 4 | 1.150 | 49.88 |
| high-cardinality | 2 | 123,361 × 1 | 0.424 | 49.88 |
| long-string | 2 | 20 × 1 | 0.276 | 59.88 |
| tall | 4 | 2,097,149 × 1 | 6.159 | 103.75 |
| wide | 4 | 2,794 × 500 | 3.878 | 103.50 |
| mixed | 4 | 149,795 × 4 | 2.784 | 71.88 |
| high-cardinality | 4 | 246,723 × 1 | 0.837 | 71.88 |
| long-string | 4 | 41 × 1 | 0.399 | 71.88 |
| tall | 8 | 4,194,301 × 1 | 12.127 | 131.38 |
| wide | 8 | 5,590 × 500 | 10.657 | 180.88 |
| mixed | 8 | 299,592 × 4 | 4.640 | 126.00 |
| high-cardinality | 8 | 493,446 × 1 | 1.717 | 105.25 |
| long-string | 8 | 83 × 1 | 1.180 | 104.06 |

[Recorded bytes, dimensions and measurements](benchmarks/sensitivity-calculator-local-results.json).

Tall inputs contain one numeric column with many short records; wide inputs contain 500 two-digit integer columns. Mixed inputs combine leading-zero identifiers, fixed-point balances, Booleans and dates. High-cardinality strings are unique fixed-width identifiers. Long-string inputs contain approximately 100 kB fields. Files end at complete record boundaries, so some are below their target byte size.

## Why keep the cap

The accepted 2 MiB cases completed in a few seconds on this machine, including over one million rows and 500-column inputs. Larger files completed too, but increased processing time and memory materially: 8 MiB wide input used about 181 MiB of Wasm memory alone. A fast desktop result does not establish a safe larger allowance for lower-memory browsers, multiple tabs or mobile devices. Keep the tested conservative cap rather than treating successful desktop processing as evidence of universal safety.

The profiler converts and sorts one column in place and releases each completed column. It avoids simultaneously retaining raw, converted and sorted copies of that column. Exact distinct counts still need a temporary set, and exact percentiles still need sorting. No frequency distribution is calculated. The JavaScript byte check runs before reading the file, the Python boundary repeats the byte check, and Python retains the 500-column guard. The worker’s existing 90-second timeout remains a recovery safeguard. Errors reject the whole profile.

## Consistency checks

`tests/integration/test_docs_sensitivity_profile_spark.py` compares every browser metric with `build_profile_dataframe()` for an explicitly typed equivalent of `tests/fixtures/sensitivity-profile.csv`, plus percentage rounding ties, decimal mean rounding, scientific notation and precision-38 decimals. The browser does not initialise Spark. Canonical metric semantics remain unchanged in the package.

CSV inference is deliberately conservative: leading-zero identifiers, oversized integers and incompatible mixed types remain strings. Empty fields are null; literal null-like tokens and whitespace remain strings. ISO date/timestamp parsing cannot recover a native source schema. Temporal offsets normalise to UTC; naive and aware timestamp types remain distinct. These choices are documented on the calculator page. Python’s wider decimal intermediates can succeed where Spark’s fixed-precision aggregate accumulator overflows; floating-point reductions can also differ in their last bits. Tests use justified floating tolerances rather than string equality for numeric metrics.

The Chromium test exercises the actual worker, keyboard download, complete prompt/schema, download and preparation failure recovery, stale-request invalidation, preview scope, local-only requests and 320-pixel reflow. It allows static runtime/asset GET requests and checks that uploaded content is absent from outbound requests and the downloaded prompt. Production upload boundaries are tested separately from the benchmark override.
