# Run metadata timing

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
| Initial publication | One idempotent append invocation | One grouped stored-key and collision check on the pinned snapshot, then one confirmation read-back |
| Changed Run with a confirmed single-row file at the current version | One atomic file replacement | Validate the incoming key locally and confirm the full stored row once. The unchanged snapshot retains the previous key validation. |
| Other changed Runs | One conditional merge, plus confirmed-aborted retries | One grouped stored-key check and one confirmation collect. Isolation comes from fresh Delta log metadata. |
| Unchanged snapshot | No mutation or merge validation | One authoritative confirmation collect |
| Dry Run | None | None from Run persistence |
| Exception recovery | No business replay | Additional Run read-back; unknown outcomes close the plan |

For a new Run, the writer validates a single encoded Python record and binds
its ID to the Delta transaction identity before constructing the Spark frame.
The same transaction checks Serializable isolation and unbounded transaction
retention. Its pinned snapshot supplies both the global key check and the
collision check in one action. The transaction registers a whole-table read
for conflict detection. It no longer requests a separate driver-side list of
all active files just to test for an empty Run table. A confirmed conflict
starts a fresh transaction and repeats those checks.
A replay still requires exact row confirmation. Other DataFrame appends keep
their distributed input validation and collision join.

After a successful append, the plan can retain the Delta file action for the
single row it just wrote. The commit must immediately follow the validated
version, and the complete physical row must match the read-back, including
audit fields and encoded JSON. The plan retains no file action after a lost
acknowledgement. A copied plan starts without one.

For a changed, incomplete Run, a fresh Serializable transaction checks the
configured path, Delta table ID, version, expected physical row and Run ID.
If all match, the previous key validation still covers every file. The
transaction registers a whole-table read for conflict detection and atomically
removes only its own single-row file and adds the new row. The Delta history
shows a WRITE in Overwrite mode. All other Runs stay in their existing files.
The normal full-row confirmation still runs before returning.

Look for `Run Delta replacement` in `execution_timing.phases`. An
`acknowledged_commits` count of one identifies this path. A `snapshot_misses`
count of one means that the transaction could not reuse the previous proof.
An intervening commit, including compaction, forces normal validation and
conditional MERGE. Tables with retained extra columns, partitioning, writer
protocol above 3 or missing single-row statistics use the normal path. The
required-key CHECK constraint installed by setup is supported. An uncertain
commit goes directly to confirmation. Only confirmed aborted conflicts retry.

### Confirmation and concurrent writers

Both admission and completion read back the full stored Run. When a single-row
write was acknowledged, a fresh Delta transaction checks its table ID and
version. If the head still matches, the reader verifies that the committed
version has exactly one added file matching the writer's action. Delta can
then read that file directly using the pinned snapshot. The same timestamp,
audit, JSON and complete row comparisons still apply.

Under `Run read-back`, `committed_file_reads` counts this route and
`table_lookups` counts ordinary Run ID lookups. An intervening commit, an
unavailable Delta API or incomplete file evidence requires the ordinary
lookup. Unchanged snapshots, conditional MERGEs and recovery after an uncertain
write also use the ordinary lookup. A staged file alone cannot confirm a Run.

History size still matters for the initial key scan. A different writer can
also advance the shared table between admission and completion, requiring
another key scan and a conditional MERGE. This cost can appear without a
transaction retry. Inspect `snapshot_misses` separately from `retries`.

Delta append records key checks, transaction attempts, file writes and acknowledged commits. Its transaction reads may perform additional
Spark work internally. Spark jobs and
Delta transaction-internal scans are distinct from explicit Python Spark actions.
Do not interpret invocation counters as Spark job counts or attempted transactions
as confirmed commits. A failed validation can stop before confirmation. The exact incoming Python
row used to construct the merge DataFrame receives local primary-key validation.
Fallback MERGE validates the stored keys again.

`execution_timing.phases` retains monotonic inclusive and exclusive seconds,
parent IDs, actual statuses, one call per span, and counters. Run serialization,
publication, validation, Delta append, replacement, merge and read-back have separate
spans. Merge retries count actual attempts; merge-validation counters increment
before each actual explicit action. `confirmed_changed_publications` increments
only after successful confirmation. Retry backoff remains in publication's
exclusive time. The full operation retains all spans, including failed calls.

Three precomputed skipped profiling decisions now persist as one snapshot,
including the fully disabled scheduling path. During an admitted operation,
inactive decisions are included in the mandatory operation-exit snapshot, before
the orchestrator returns or propagates a later-stage failure. This removes both
intermediate publications for a disabled grain/frequency plus not-due Standard
profile: four Run publications become two (start and operation outcome).
These decisions describe work that never started. Fresh profiling still persists
running and completed/failed transitions immediately, before work continues.
Standalone scheduling persists decisions immediately and rolls back failed
publications. Operation-exit persistence failure still raises and closes the plan;
no successful return can leave its decisions unconfirmed. This does not defer
operation evidence to pipeline finalization.

Catalogue single-row source keys are validated from the already encoded Python
row, removing one Spark validation action per catalogue merge. Stored-key checks,
Serializable isolation, catalogue timestamps and retry behavior remain intact.

`PYTHONPATH=src python scripts/benchmark_run_metadata.py` also compares the inactive
operation boundary with and without coalescing. With an injected 1 ms persistence
delay, ten local repetitions measured median 4.38 ms / four invocations versus
2.19 ms / two invocations. These are mocked persistence invocations, not measured
Fabric transactions or latency. Catalogue commits, Run read-backs and profiling
history queries remain real costs that require signed-in Fabric measurement.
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

## Why the remaining actions exist

A small metadata payload still triggers distributed Spark execution, Delta
validation/commit work and storage access. A returned Spark read DataFrame can
also be lazy; its construction time is not the same boundary as an orchestrator
that waits for durable execution records. The phase timers identify the expensive
calls but cannot separate scheduler delays, file work and storage latency without
Fabric job/stage evidence. Do not interpret a large runtime share as proof of
waste or extrapolate mocked timings to Fabric.

| Action | Reason to retain it | Cheaper path used |
| --- | --- | --- |
| Record operation start | Preserve the admitted attempt before work and reject replay in the same plan. | One start snapshot; unchanged writes already avoid a merge. |
| Record operation outcome | Confirm success/failure and its decisions before returning. | Inactive profiling decisions share this snapshot instead of two additional publications. |
| Verify the stored Run | A conditional MERGE can affect zero rows if the Run vanished; acknowledgement alone does not prove the requested content exists. Also recover lost commit acknowledgements. | Keep the targeted Run read-back; do not claim a successful publication from an unchecked acknowledgement. |
| Update table catalogue | Maintain physical identity, observed schema and observation timestamps. | Table Read observations wait for one finalization batch. Write processing metadata and parent records required by profiling remain immediate. Source keys are validated in Python; target-key/isolation checks remain. |
| Check profiling history | Decide whether profiling is due using confirmed completions and retained snapshots for the physical context. | One shared query per call, restricted to eligible activities; skip it when every activity is disabled. No cross-operation cache of mutable authority. |
| Record fresh profiling transitions | Distinguish work that started, completed, failed or committed only partial results. | Keep immediate running/completed/failed evidence; only inactive decisions are coalesced. |

For the observed no-scan Read, the implemented reduction is four to two Run
publications and their normal verification reads, plus one removed catalogue
source-validation action. Two Run publications and the eligible profiling-history lookup remain in the
Read path; observational Catalogue updates move to finalization. Further reductions need evidence that
an action is redundant, or an explicitly reviewed change to the persistence
protocol; removing confirmation or observation timestamps would change correctness.

## Pipeline performance review

For two Reads and two Writes, a successful Run without fresh profiling still
needs nine changed Run snapshots after setup. Each operation records admission
and outcome, and finalization records completion. Each changed snapshot reads
the isolation setting from the current Delta log through the same JVM API used
for metadata appends. This avoids nine explicit Spark `detail().first()` calls
in this example. The log read itself can still involve storage or Spark work.
The MERGE also includes a literal Run ID to let Delta skip unrelated files
where statistics permit. The previous-row comparison and exact read-back remain.

For small Processing State batches, a target-only record ID filter lets Delta
skip unrelated files while preserving the source equality and committed-state
protection. Single-row Run and Catalogue inputs and small receipt batches use
one Spark partition. Successful schedule lookups are shared only within the
same execution plan, workspace and notebook. Failed discovery remains retryable.

| Path | Reduction | Checks retained |
| --- | --- | --- |
| Governed verification | One Contracts read per verification for all participants | Each operation rechecks current authority, exact versions, frozen payloads and Agreements. The Fabric validation gate remains in place. |
| Exact Write recovery | Skip the staging MERGE when the original publication members are already durable | Validate receipt membership, confirm physical publication and accept the original members together. A new Write still stages before publication. |
| Processing State | Inspect the schema directly instead of collecting an empty DataFrame | Reject incompatible columns before merging. |
| Source Drift | Commit the evidence and manifest in one append. Compute all change counts together and request samples only for nonempty categories. | Retain the hash format, multiplicities, bounded samples and separate conditional baseline acceptance after success. |
| File profiling | Reuse detached column statistics for row count and preview | File profile publication still waits for operation success. |

For an unchanged keyed source, comparison drops from six explicit actions to
one. An input with all three kinds of changes needs four actions. Key validation
and evidence totals each take one action for valid keys. Null keys may cost
more because the grouped check also examines duplicates before falling back to
multiset comparison. Full-scope guardrails and checkpoint confirmation still
run independently of presentation and profiling limits.

## Deferred table observations

Within an admitted pipeline operation, table Reads queue captured Catalogue
observations. Finalization publishes the authoritative Run first, then applies
one Catalogue MERGE for all pending table observations. Standalone reads retain
immediate publication. Original observation/audit timestamps are preserved;
deferred observations cannot revert newer schema observations or audit stamps,
and physical item conflicts still fail. Observation and profile/audit timestamps
are fenced independently, so profile-only metadata updates do not suppress a
valid deferred schema observation. An immediate profile/write update that fully
supersedes a queued observation removes it after successful publication.
Write processing settings, file metadata dependencies, guardrail results, fresh
profiling transitions and Run start/outcome records remain on the execution path.

The visibility boundary intentionally changes for observational metadata: the
Catalogue is refreshed at finalization (including failure finalization), rather
than after each Read. A hard kernel loss before finalization can lose pending
Catalogue observations; essential durable Run and committed-write evidence is
not deferred. No newly accepted profiling/checkpoint evidence is postponed.

A failed Catalogue projection leaves the committed Run immutable and retains the
batch in the session. `finalize_pipeline(pipeline)` can retry it, even after the
session closes, without replaying business IO or publishing another Run outcome.
Do not report a failed projection as a rolled-back business write. The returned
`catalogue_projection` reports successful or failed projection state when present.

For N pending table observations, N per-Read Catalogue MERGEs become one final
MERGE with one set of validation checks. With one table this mainly moves work;
it does not establish an end-to-end speedup. The operation summaries show less
metadata latency, and finalization shows the shifted work. Structured timing adds
`end_to_end_duration_seconds` through final metadata/lineage projection, and the
pipeline summary uses it when available. The immutable Run audit duration retains
its original completion boundary; compare end-to-end pipeline time, not just Read
time, when measuring this change. Native Delta/Fabric latency remains unverified. The repeatable command
`PYTHONPATH=src python scripts/benchmark_run_metadata.py --observations 10`
also measures this batching with mocked I/O. Ten repetitions with an injected
1 ms merge delay measured ten versus one simulated merge calls, median 10.80 ms
versus 1.14 ms. These are not actual Delta transactions or Fabric speedups.

## Presentation

READ, WRITE, setup and finalization use HTML stage tables in a notebook kernel,
with a terminal fallback. The default view shows total time and a compact table
of relevant actions, ordered by their first execution. Repeated actions are
combined; each configured job and Contract guardrail stage can appear separately. These durations are not a performance benchmark.
The notebook shows the strategy, load status and Standard profiling decision when available. Expand **Operation details** for recorded counts, measurement sources, watermark bounds and Guardrail outcomes. Nested phase timings and counters remain in the returned `execution_timing` data. Action labels come from actual execution
boundaries: each configured Contract
stage (Freshness, Schema, Data Quality, Sensitive Data), Standard profiling,
Frequency profiling, Grain discovery, Source Observation/Source Drift and
sensitivity assessment can appear independently. Source checks are not DQ rules.
There is no central renderer list that future jobs must be added to. Stages run
through `run_orchestration_stage()` automatically declare their actual names;
other user-facing jobs use `@ExecutionTiming.activity("Job name", action=True)`
or an explicit action label. Internal helpers inherit the nearest declared action.
Exclusive attribution prevents nested actions being counted twice. Catalogue
writes now belong to metadata recording rather than Read/Write; compare total
time and underlying phase counters when comparing older category labels. Wholly
inactive stages are omitted from presentation. History lookup remains
visible as Checking profiling history when no profiling scan ran. Run and
catalogue updates share Recording run and table details. Preparation and reporting
includes Python bookkeeping, in-operation rendering and unattributed execution
time; rendering the final summary occurs outside the measured operation interval.
Presentation uses Python facts only. Pipeline operation
rows no longer create or display a Spark DataFrame. Failed phases and failure
codes remain visible without expansion. Names and values are HTML escaped.

Group times are exclusive. Detailed phase times are inclusive and must not be
summed. Exact seconds remain in structured results; rounded human labels are not
an accounting ledger. Sub-second work displays as `Under 1s`. Reused, not-due,
disabled and skipped outcomes remain distinct in data and are omitted from the
normal action table.
Pipeline Run duration and finalization call duration have different boundaries;
the former excludes subsequent publication and cleanup.

## Sampling visibility

Setting `data_sample_enabled=True` in `setup_pipeline()` or `profile_table()` opts into bounded review/assessment sample capture for
a newly executed Standard profile. It does not reduce the orchestrator's returned
Read DataFrame, change Data Quality scope, or force a Standard profile that is not
due. `profiling_max_rows` is the separate opt-in setting for bounded profiling.
When sampling actually runs, its capture and publication share a Data sampling
action in the timing table, with exclusive attribution so nested time is counted
once. The timing data contains row/action counts, never sampled values. Attempts
that perform work but omit oversized payloads remain timed; no-work omissions
are hidden. Sample failures stay visible and retain best-effort business behavior.
A call showing only Checking profiling history may therefore have sampling
enabled but no new sample capture. Inspect the Standard activity's returned
reason and any `data_sample.capture_status`/reason to distinguish not-due,
unversioned-source omissions and capture/publication failures.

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

## Follow-up cleanup

The Spark primary-key validator now checks invalid keys and duplicate keys in
one grouped action. It retains local validation for Python rows, rejects the
same invalid keys, and keeps the same error. Grouping was already required for
valid inputs. Invalid input can be slower because it no longer exits after an
early invalid-row scan. Stored-table validation and transactional concurrency
fences remain required.

Run this synthetic **local Spark**, non-Delta benchmark against the first PR
commit (not a Fabric baseline):

```bash
PYTHONPATH=src python scripts/benchmark_metadata_key_validation.py --rows 10000 --repeats 3
```

One local run produced these warm medians (three repetitions; baseline first):

| Case | Before | After | Explicit actions |
| --- | --- | --- | --- |
| Valid unique keys | 0.546 s | 0.204 s | 2 → 1 |
| Invalid null key | 0.116 s | 0.204 s | 1 → 1 |

These small synthetic measurements demonstrate the action reduction and invalid
input tradeoff, not a Fabric latency guarantee. The script reports cold and warm
results separately. Recheck realistic table sizes and session warmth in Fabric.

Completion history now joins a union of retained snapshot references to a single
Run-event branch. The previous implementation repeated the Run branch for markers,
Standard and Frequency. The regression test checks the optimized local Spark plan
contains one Run source and verifies the same results for all activity selections,
missing snapshots and bounded scopes. No eager cache or extra materialization is
introduced for history. Delta's physical plan still needs Fabric validation.

A plan retains at most one detached, bounded historical preview. Exact snapshot,
physical asset, scope, completion time and timezone must match to reuse it. A hit
avoids the preview metadata read/collect and uses the existing HTML table renderer
without constructing a Spark display DataFrame. The cache excludes Spark objects
and precedes UI annotations; callers receive independent copies. It never caches
history or assessment DataFrames: scheduling still confirms current history and
assessment requests resolve a fresh metadata frame. Failed preview loads are not
cached. A different key replaces the sole cached preview.


## Profiling and SCD action cleanup

| Path | Before | After |
| --- | --- | --- |
| Automatic frequency selection | Two profile collects | One collect; scalar eligibility comes from source schema |
| Profile materialization with unknown row count | Full cache count plus first-row action | One full aggregate that counts profile rows and extracts row count |
| Profile materialization with known row count | One full cache count | Same |
| SCD input validation | Two actions for valid input | One grouped aggregate, preserving null-before-duplicate errors |
| Exhaustive grain search in the benchmark below | 36 actions | 12 actions |
| First composite candidate is a key | Two actions | Same two-action fast path |

Explicit frequency selections still return directly without collecting a profile.
Profile materialization still fills every cached partition before publication,
freezing generated IDs; a bare first-row read would not preserve that property.
A successful profile stays cached until its existing caller detaches the rows;
failure cleanup and ownership are unchanged. SCD validation still runs before
staging and again on staged input. No checkpoint, publication or failure-recovery
boundary is removed. Grouping before invalid-input rejection can be slower than
an early null scan; the validation action reduction applies to valid input.

Grain discovery retains exact distinct checks within the configured profiling scope, null-free eligibility,
smallest-key-width selection, ordering and result limits. It checks the first
candidate at each width individually, then checks at most four remaining sets
per aggregate. This bounds distinct-state expansion without eagerly evaluating
batches before the strongest candidate. Timings expose the statistics action,
candidate-check actions and number of candidate sets attempted.

Reproduce the synthetic local Spark comparison against commit `06e4a56`:

```bash
PYTHONPATH=src python scripts/benchmark_grain_candidates.py --repeats 2
```

For 4,096 synthetic rows and six columns, one run measured these warm medians
(two repetitions, baseline first; cold timings are reported separately):

| Case | Before | After | Explicit actions |
| --- | --- | --- | --- |
| No unique key up to three columns | 3.785 s | 1.581 s | 36 → 12 |
| First pair is unique | 0.213 s | 0.248 s | 2 → 2 |

The benchmark asserts identical candidate results. The early-pair timing did not
improve despite identical action shape; these small ordered samples cannot
establish stable latency distributions. This is synthetic local Spark data,
not Fabric performance evidence. On large or wide production data, four exact
distinct sets can increase per-action shuffle/state compared with one set;
measure memory, spill, physical scans and end-to-end latency in Fabric. Grain
batching is used only when Grain discovery is enabled. No approximation or
sampling replaces exact key checks.

## Cache ownership and detached presentation

Token-mapping validation releases only a cache that it created. A caller-owned
cache and its storage level survive both successful validation and each conflict
failure. The null and both directional mapping-conflict checks remain unchanged.
This prevents forced recomputation of caller-owned lookups; it does not cache
new authority or remove freshness checks.

Standard profiling already collects complete aggregate rows before releasing its
owned cache, so later assessment cannot replay lazy source work. Presentation now
formats those detached rows directly: one fewer preview collect, and no Spark
display DataFrame on that path. The returned assessment DataFrame still contains
all rows and the original schema. The preview retains its independent 100-row,
120-character cell limits and exact column identifiers; empty and truncated
previews keep the same labels. DataFrame-only preview callers still use a bounded
Spark projection when detached rows are unavailable.

Regression action counters patch the concrete Spark DataFrame class so they
exercise the actual methods on both Spark 3 and Spark 4. Compatibility validation
also pins its recorded release-tag set as well as its main revision, preventing
unrelated release snapshots from entering ordinary source PRs; the working-tree
source digest and generated-content diff remain checked.

## Failed cells and retained Write snapshots

A registered IPython `post_run_cell` hook attempts failed Run finalization when
execution fails; successful cells never imply whole-pipeline completion. A hard
kernel termination or a display error outside IPython's execution-error signal
cannot be guaranteed to invoke this hook. Essential operation records remain
persisted, but deferred Catalogue observations require finalization.

Cache-release, hook-removal and report-refresh failures no longer stop the
remaining session cleanup. They are reported separately and cannot replace a
Run-publication exception or change a completed Write's publication outcome.
Failed automatic finalization displays the Run ID and recovery guidance. A sealed
Run can retry pending Catalogue/lineage projections through the retained session.
A closed session whose Run finalization was not confirmed cannot flush projections
or claim success; inspect `METADATA_PIPELINE_RUN` before recovery. Never rerun
completed business Writes merely to repair a display or metadata projection.

Write snapshots prefer Spark's reliable `checkpoint(eager=True)` when
`spark.sparkContext.setCheckpointDir(...)` has configured a directory. That
location must be shared filesystem storage accessible to executors, authorized
for the business data, with retention long enough for returned DataFrames. Spark
owns checkpoint-file cleanup; `unpersist()` releases caches without deleting the
reliable checkpoint. This adds filesystem I/O, not Delta transactions. The
repository does not configure a checkpoint directory. Without one, existing
executor-local checkpoints remain in use and remain vulnerable to lost blocks;
this patch does not claim to eliminate executor-loss failures in that mode.
FabricOps does not copy business rows into the Metadata Lakehouse implicitly.
After losing a local snapshot, re-read a confirmed committed target for inspection.

The recovery regression uses local Spark: it freezes a Parquet input with a
reliable checkpoint, overwrites the source, releases the snapshot's caches, and
verifies the original rows remain available. It is not a Fabric executor-loss test.

## Review fixes before the 0.5.3 test build

Repeated Read observations for the same physical asset retain the earliest
`first_observed_at` while keeping the latest schema and last-observed timestamp.
Conflicting Fabric item IDs are rejected before queue replacement, so batching
cannot hide an earlier physical-binding conflict. Both checks use Python values
and add no Spark actions or Delta transactions.

SQL-cache cleanup and local-checkpoint cleanup are attempted independently;
secondary release failures cannot mask the original error. Live widget refresh
is best effort and reports failures without changing operation publication or
Run completion. Exact Grain checks quote literal column names consistently in
both early-exit and batched branches, including dots and backticks.

Six native Delta regressions also passed locally on Spark 3.5.3/Delta 3.2.1:
stale Run replacement rejection, lost-acknowledgement recovery with immutable
finalization, concurrent Catalogue key preservation, repeated-Read/query
coalescing, exact-batch retry after physical publication, and rejection of
unconfirmed physical writes before checkpoint advancement. These executed actual
Delta transactions, with Fabric routing isolated; they are correctness checks,
not Fabric latency or executor-loss measurements. The native selection is:

```bash
PYTHONPATH=src pytest -q \
  tests/integration/test_pipeline_run_delta.py::test_stale_writer_cannot_replace_a_newer_run_or_operation_array \
  tests/integration/test_pipeline_run_delta.py::test_lost_acknowledgement_recovers_complete_snapshot_and_final_is_immutable \
  tests/integration/test_metadata_primary_keys_delta.py::test_native_catalogue_merge_preserves_composite_key_under_contention \
  tests/integration/test_metadata_primary_keys_delta.py::test_coalesced_read_observations_keep_earliest_time_and_latest_physical_schema \
  tests/integration/test_publication_batches.py::test_exact_batch_retry_finalizes_after_physical_success \
  tests/integration/test_publication_batches.py::test_silent_physical_skip_cannot_advance_checkpoint
```

Run with matching Spark/Delta jars, `DeltaSparkSessionExtension` and
`DeltaCatalog` enabled; otherwise these tests skip. Local executors also require
an advertised driver address matching its bind address (`127.0.0.1` here).

The repeated-Read/query regression compares actual Delta history: three
per-Read Catalogue MERGE commits versus one coalesced MERGE, with identical
final physical schema and first/last observation times. This measures local
transaction counts, not Fabric latency.

## Workload alongside duration

Read/Write timing tables include available rows and columns beside duration.
Write input and committed rows are shown separately when available, so
SCD, filtered append and replay do not imply all input rows were published.
Fresh profiling shows its actual profiled rows/columns and full-table or bounded
scope. Profile column counts use the complete detached statistics, independently
of the 100-column presentation limit. Frequency uses selected column counts;
Grain uses the scalar columns actually considered. Unknown measurements stay
unknown, and inactive/reused profiling does not claim a new scan.

`execution_timing.phases[].workload` retains these logical dataset measurements;
`action_workloads` associates them with the displayed actions without summing
nested inclusive counts. These are dataset cardinalities, not Spark physical
row visits across repeated scans. No count, collect or metadata query is added
for presentation. Existing operation metrics, detached profile rows and already
computed eligibility/aggregate results supply the values.

Rich notebooks show one final operation summary plus the statistical profile
preview, suppressing routine banners and running/passed/skipped console lines,
even with `verbose=True`. Guardrail warnings and failures remain visible, and
exceptions retain their publication/recovery attributes. Outside rich notebooks,
`verbose` retains its console-progress behavior; rich-display failure falls back
to a text summary with the same workload counts. The 3-column table was rendered
at 1120 and 320 pixels without horizontal page overflow.

## Lineage confirmation and recovery

A reproduced confirmation defect affected sparse `CAPTURE_GAP` facts, emitted
when column tracing hits a capture limit or cannot inspect a plan. Their omitted
optional fields become SQL NULL in Spark, but the previous comparison retained
absent Python keys. A successful append could therefore fail exact read-back.
The fix fills the canonical physical row shape before writing/comparing; fact
identities and the immutable Run remain unchanged. Unknown lineage coverage
remains unknown, rather than being presented as a complete dependency graph.

Missing, duplicate, unexpected or changed facts still fail confirmation. Error
diagnostics now include row counts and differing field names, without values,
in the chained exception and `pipeline.plan.evidence['lineage_projection']`.
No Spark action is added to calculate these diagnostics.

Native Delta reproduced the capture-gap failure before the fix. Five lineage
regressions passed after it, covering complete/unknown graphs, capture gaps,
lost acknowledgements, projection retries and idempotency. The capture-gap
regression verifies repeated repair leaves only one append after table creation.
Unit checks also reject wrong rows, unexpected non-null source fields and
metadata permission failures. These are local Spark/Delta checks, not Fabric
acceptance results.

With patched code loaded and the original session retained, retry
`finalize_pipeline(pipeline)`. Installing a replacement wheel and restarting
Python discards that session. After restarting, rerun the notebook's existing
`setup_notebook(...)` configuration cell, then rebuild only the derived lineage
projection from the saved Run using this maintainer recovery recipe. Do not
rerun `setup_pipeline`, business Reads or Writes for this repair:

```python
from pyspark.sql import functions as F
from fabricops_kit import read_lakehouse_table
from fabricops_kit.config.shared import get_default_fabric_context
from fabricops_kit.config.metadata_schemas import metadata_table_physical_schema
from fabricops_kit.pipeline.shared import (
    _collect_pipeline_metadata_rows,
    publish_column_lineage,
)

finalized_run_id = "replace-with-finalized-run-id"
runtime_context = get_default_fabric_context(require_notebook_setup=True)
run_frame = read_lakehouse_table(
    "METADATA_PIPELINE_RUN", store="Metadata",
    schema=metadata_table_physical_schema(runtime_context["config"], "METADATA_PIPELINE_RUN"),
    context=runtime_context,
)
run_rows = _collect_pipeline_metadata_rows(
    run_frame.where(F.col("run_id") == finalized_run_id).limit(2)
)
if len(run_rows) != 1:
    raise RuntimeError("Expected one authoritative saved Run; no repair was attempted.")
lineage_repair = publish_column_lineage(run_rows[0], context=runtime_context)
print(lineage_repair)
```

The publisher requires an exact finalized Run, confirms it against shared
storage, and uses the existing idempotent transaction identity. It never
replays a business Write or modifies the saved Run's execution status. A genuine
stored-row mismatch still requires inspection; do not delete metadata or change
transaction identities to force confirmation.
