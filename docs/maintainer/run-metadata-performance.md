# Run metadata timing (0.5.3 patch)

A reported Ungoverned READ took 99.084 seconds: 71.031 seconds in Run metadata and
7.172 seconds in physical Read. This aggregate does not identify a slow Delta
transaction, read-back, key validation, retry, or Spark startup. No signed-in
Fabric measurements were available during this change.

## Persistence boundaries and costs

The authoritative record remains `METADATA_PIPELINE_RUN`, routed through the
configured Metadata store. Admission persists an incomplete operation before
business work. Operation exit persists its outcome. Fresh profiling retains its
running and completed/failed transitions immediately. Finalization and publication
recovery keep their existing ordering, conditional comparisons and read-backs.

For a successful call to `persist_pipeline_run`:

| Path | Mutation | Explicit Spark actions surrounding the mutation |
| --- | --- | --- |
| Initial publication | One idempotent append invocation | Identity read-back, Delta properties, append key validation, confirmation read-back |
| Changed snapshot | One conditional merge, plus confirmed-aborted retries | Three merge-validation actions (properties and two stored-table key checks), then one confirmation collect |
| Unchanged snapshot | No mutation or merge validation | One authoritative confirmation collect |
| Dry Run | None | None from Run persistence |
| Exception recovery | No business replay | Additional Run read-back; unknown outcomes close the plan |

Delta append records its materialization, key checks, transaction attempts, file
writes and acknowledged commits. Its transaction reads may perform additional
Spark work internally. Spark jobs and
Delta transaction-internal scans are distinct from explicit Python Spark actions.
Do not interpret invocation counters as Spark job counts or attempted transactions
as confirmed commits. A failed validation can stop before all three actions. The exact incoming Python
row used to construct the merge DataFrame now receives local primary-key
validation, removing two Spark actions per changed Run snapshot without removing
either stored-table key check.

`execution_timing.phases` retains monotonic inclusive and exclusive seconds,
parent IDs, actual statuses, one call per span, and counters. Run serialization,
publication, validation, Delta properties/append/merge and read-back have separate
spans. Merge retries count actual attempts; merge-validation counters increment
before each actual explicit action. `confirmed_changed_publications` increments
only after successful confirmation. Retry backoff remains in publication's
exclusive time. The full operation retains all spans, including failed calls.

Three precomputed skipped profiling decisions now persist as one snapshot,
including the fully disabled scheduling path. Disabled activities in mixed
schedules also commit together before history lookup and active profiling. If publication fails, all newly
added decisions roll back together. Fresh profiling transitions are not batched.
An otherwise identical snapshot preserves its original `_committed_at` and skips
the merge, but still confirms the stored content; a changed or missing stored row
fails confirmation. Other audit values remain part of the comparison.

Profiling scheduling now shares one completion-history query among the enabled
activities within a call. With all three enabled, this reduces three aggregate
collects to one and five table-read invocations to three. With grain and frequency
enabled, it reduces two collects to one and three table-read invocations to two.
Single-activity lookups remain restricted to that activity; no history is cached
across operations. The history phase exposes actual lookup and collect counts.
These are source-path counts, not measured Fabric latency improvements. Spark
may still scan shared logical branches more than once; inspect the physical plan
and Fabric job history before equating fewer read invocations with fewer scans.

## Presentation

READ, WRITE, setup and finalization use native HTML details in a notebook kernel,
with a terminal fallback. Presentation uses Python facts only. Pipeline operation
rows no longer create or display a Spark DataFrame. Failed phases and failure
codes remain visible without expansion. Names and values are HTML escaped.

Group times are exclusive. Detailed phase times are inclusive and must not be
summed. Exact seconds remain in structured results; rounded human labels are not
an accounting ledger. Sub-second work displays as `Under 1s`. Reused, not-due,
disabled and skipped outcomes remain distinct in data and display as `Skipped`.
Pipeline Run duration and finalization call duration have different boundaries;
the former excludes subsequent publication and cleanup.

## Repeatable verification

Run:

```bash
PYTHONPATH=src python scripts/benchmark_run_metadata.py --iterations 20 --latency-ms 1
```

This compares the baseline skipped-profiling function at `92c5c2b` with the patch,
using mocked persistence and an explicit 1 ms simulated commit delay. One local
run measured 3 versus 1 persistence invocations and median 3.306 versus 1.121 ms.
These are **simulated measurements, not Delta or Fabric latency improvements**.
The unchanged-snapshot regression test also verifies 1 versus 0 merge invocations
with one confirmation read retained. Tests exercise conflict retry and changed
read-back rejection, as well as failed batch rollback and HTML/text rendering.

For real Fabric validation, run the same declared single and repeated READ/WRITE
pipeline before and after, with the same session warmth, data, profiling policy,
Guardrails and execution mode. Save returned timing data for fresh, reused,
not-due and disabled profiles; include Dry Run, Ungoverned and admitted Governed
runs. Compare phase invocation counts and exclusive time, then inspect Spark/Delta
history for actual committed transactions, jobs, scans and retries. Validate failed
and partial publication recovery without replaying business writes. Report cold
and warm distributions separately. Full unchanged/changed snapshot read-backs,
full-target key validation, append internals and Fabric-specific connector/session
costs remain candidates for measurement; this patch does not establish which
caused the observed 71.031 seconds.
