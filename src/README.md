# Source package guide (`src/fabricops_kit`)

This package keeps runtime logic in `src/fabricops_kit/` and publishes user-facing callables through `fabricops_kit.__all__` in `src/fabricops_kit/__init__.py`.

## Public callable catalogue sources

- **Public callable source of truth:** `__all__` in `src/fabricops_kit/__init__.py`.
- **Generated docs outputs:**
  - Step-first reference: `docs/reference/index.md`

## Spark session discovery

Notebook-facing APIs resolve Spark automatically. Remove the former `spark` and
`spark_session` arguments from metadata setup, readers, Governance widgets,
profiling, access scanning, and Data Agent calls. This is a breaking API cleanup;
there are no compatibility aliases.

FabricOps prefers an existing DataFrame's session, then an internally supplied
operation session, then PySpark's active session. If PySpark does not expose the
Fabric session, FabricOps checks `spark` in the IPython notebook namespace. It
never creates a session. Spark-dependent operations raise a clear error when
none is available. `setup_notebook()` still validates explicit local configuration
without Spark and reports that Spark-dependent operations are unavailable. Setup
uses the same detected session for readiness and the configured audit timezone.
Tests inject sessions at internal discovery boundaries or through private runtime
context; notebook code does not need session plumbing.

## Dedicated Guided Demo reset

After `setup_notebook()`, call the public Preview API `orchestrate_demo_reset()`
to inspect the reset scope. `orchestrate_demo_reset(reset=True)` opts into clearing
all metadata and saved lifecycle artifacts in the dedicated `demo_metadata`
Lakehouse, restoring five Day 1 sources and removing six demo outputs. Stop all
demo writers first; never use shared or production Metadata. The orchestrator
owns preflight and verification, so 00C imports no internal reset foundations.
See the [Guided Demo](../docs/guided-demo/00C-prepare-demo-data-with-fabricops-io.md).

## Regenerate the function reference

```bash
PYTHONPATH=src python scripts/generate_public_function_call_flows_json.py
PYTHONPATH=src python scripts/generate_individual_function_reference_pages.py
```

Run the generator whenever public exports change (add/remove/rename) so GitHub Pages stays aligned with the package surface.

## Governed pipeline execution

Use `orchestrate_read()` and `orchestrate_write()` for governed pipeline execution. The orchestrators own the Read/Write stages, Guardrail evaluation, Sensitive Data treatment, result persistence, and failure decisions.

The standalone `pipeline_read()`, `resolve_table_id()`, `pipeline_write()`, `check_schema()`, `check_freshness()`, `check_source_drift()`, `check_dq()`, `check_sensitive_data()` entrypoints have been removed from the public API. Current owner modules contain internal implementation stages; the obsolete Contract Source Drift evaluator has been removed. These names are not supported notebook imports.

Use the orchestrator calls in `templates/notebooks/02_pipeline.ipynb`. Keep transformations between Read and Write. Read check results come back under `freshness_result`, `schema_result`, `grain_result`, and `dq_result`; Write also returns `sensitive_result`, `source_drift_results` and `source_guardrail_results`. Governed execution stops on Block before publication. Dry Run returns blocking outcomes for inspection without publishing, while Ungoverned skips contract-dependent checks and refuses writes to governed targets.

`orchestrate_write()` returns the final prepared Write input as `result["dataframe"]`, including Sensitive Data treatment, `_row_hash`, target audit columns and applicable SCD2 lifecycle columns. Preview it with `display(result["dataframe"].limit(10))`. Append New Only returns only rows submitted for insertion; SCD1/SCD2 show processing input rather than a reconstructed post-merge destination. Dry Run returns the prepared input available at that stage without publication.

`write_metrics["rows_committed"]` (Rows loaded) measures commits in the current attempt. Native Delta metrics take priority; Warehouse overwrite/append use the PublicationBatch receipt count only after successful publication and confirmation. Already loaded reports zero new commits. SCD change counts stay unavailable unless reliably measured. `input_rows` describes the incoming batch; `total_target_rows` describes the destination total where profiling provides it. These metrics require no extra reporting counts.

For token mapping reuse, pass the persisted mapping as `orchestrate_write(existing_mapping=...)` and retain `result["sensitive_result"]["support_mapping"]` for later runs. Persisting modes can reuse and insert assignments in a separately configured restricted token vault. Dry Run never inserts mapping assignments.

Schema presence/datatype violations and configured Sensitive Data treatment failures block. Grain, Freshness, Source Drift, and DQ retain their authored Warn/Block policies. Each configured Guardrail owns its continuation decision; intentionally disabled checks do not impose additional requirements. Foundational physical I/O and `profile_table()` remain public standalone utilities.

`Ungoverned` is the default execution mode. FabricOps derives the logical Pipeline ID from the current Fabric Notebook ID and resolves promoted copies through `METADATA_PIPELINE_REGISTRY`. Dry Run supports optional frozen Contract selection for preview validation. Governed resolves its exact activated configuration from authority.

Call `setup_notebook()` first, then `setup_pipeline(pipeline_mode=...)`. Run Read → Transform → Write → `finalize_pipeline(pipeline)`. FabricOps resolves notebook identity internally; notebook-level Pipeline ID declarations are not required. Dry Run previews business changes and persists available saved-definition/test claims in Engineering Files; Governed enforces activated Data Contracts. Runtime authority, source participation and reporting remain internal. See the [execution modes and completion limits](../templates/notebooks/README.md#pipeline-execution-mode).

Until immutable mapping-dependency identity is supported, caller-owned/configured token-mapping candidates remain diagnostic-only and cannot be activated. For internal caller-owned mapping management, after consuming the prepared DataFrame and persisting a returned mapping, release its cache with `result["sensitive_result"]["support_mapping"].unpersist()`. Failed orchestration releases token caches automatically.

### Execution timing and notebook reports

Read and Write emit one final result and execution breakdown after their exit metadata and profile/AI rendering. `verbose=True` also shows live stage progress. `result["execution_timing"]` retains precise monotonic intervals, statuses, inclusive phase durations and mutually exclusive durations; `total_duration_seconds` measures the full orchestration call. Nested profiling and metadata work is counted once. Disabled, not-due, reused, incomplete and failed activities remain distinct. Reporting adds no data scans, counts, AI calls or persistence.

`finalize_pipeline()` shows a six-column operation table: Operation, Dataset, Mode, Rows, Status and Duration. Read rows describe the returned scope; Write rows describe committed rows or explicitly labelled processed rows. Detailed strategy metrics, file layout and stage records stay in the returned result.

The pipeline clock retains the existing `METADATA_PIPELINE_RUN.started_at` / `completed_at` boundary: plan creation through the Run completion timestamp. Its in-memory `execution_timing` reconciles Read/Write interval unions, overlapping calls, setup/finalization inside that boundary, and **Time outside tracked FabricOps operations**. This last category can include user code, Spark execution, Python processing or idle time; it is not automatically attributed to transformations or performance waste. Setup before Run start and final metadata publication/cleanup after completion are measured and labelled as excluded. Historical records use their original audit intervals and cannot reconstruct missing phases. Millisecond display rounding preserves the measured total; precise durations remain available in memory. Final text-summary printing is outside the measured execution interval. Pipeline report rendering has its own measured duration outside the Run clock.

### Contract-driven Guardrails

Data Contract → Configured Guardrails → Governed execution → Results.

`orchestrate_write()` no longer returns `coverage_result` or runs a separate Coverage Gate stage. Read and Write use the context-local execution established by setup. Source Read rules must produce exact-plan, exact-contract results before a Governed Write can consume them. Empty rule lists and `is_active=False` optional definitions are valid; they do not require a minimum number of checks. Existing Schema and Sensitive Data Block policies and all Warn/Block actions are unchanged.

Frozen Contracts contain canonical executable Guardrails and descriptive Enrichment. Unsupported Coverage Gate keys fail validation instead of being silently ignored. Frozen payloads are immutable. Dry Run writes no business data, checkpoints or published operational tables. Explicit finalization returns its summary and saves available saved-definition/test claims in Engineering Files. For a completed captured Dry Run, `finalize_pipeline()` automatically saves the submission and displays its status, approval refresh, explicit deployment and recovery controls; `widget_activate_pipeline()` lists saved submissions directly and lets Governance review and decide them. No file download, upload or JSON paste is required. No Python session crosses that boundary.

Expand the Data Contract selector's sections to inspect columns/types, Grain keys, individual DQ rules and all saved policies and states. After running its plan, call `CONTRACTS["refresh"]()` to inspect available exact-version results. Saved definitions alone are not execution results.

### Pipeline profiling configuration

`setup_pipeline(profiling_mode="full", profiling_interval_days=1, profiling_max_rows=None)` configures statistics for the session. Both `setup_pipeline()` and `profile_table()` default to exact scalar distinct counts. Choose `profiling_mode="essential"` for estimated ranges on expensive Spark pipelines or `profiling_mode=None` for Catalogue observation without statistics. Guardrails and Source Observation use their required scope independently. Request Frequency, candidate Grain discovery and protected samples explicitly with `profile_table()`.

Full Reads and fresh Overwrites can profile the available complete input when due. Query and incremental Reads, append, SCD and recovered Writes defer separate table scans to `profile_table()`. File statistics describe the supplied selection. A positive row limit describes only that bounded selection. It can still require more physical I/O. A bounded completion cannot satisfy an unrestricted request, and Essential cannot satisfy Full. Changed settings require a new validated promotion.

`profiling_max_rows` selects at most that many rows before profiling computation (Spark limit; Warehouse TOP plus Spark). Physical reads may exceed this bound. Saved snapshots and Data Contract Authoring identify bounded results as sampled; counts and uniqueness are selection-only facts. Full-table row metrics stay unknown when only a sample is measured. Guardrails, Source Observation, publication and checkpoints use their own required inputs. Contracts no longer own profiling schedules and need no saved profiles to freeze or activate. Standalone `profile_table()` defaults Grain discovery and Frequency to False; explicit opt-in parameters remain available.

### Pipeline-owned Source Drift

`setup_pipeline(source_drift_enabled=False, source_drift_interval_days=1, source_drift_block=True)` controls automatic complete-source observation, independently of every profiling setting. Read all sources before any Write; the first Write closes the Read set and consolidates source decisions. Source hashes and duplicate multiplicities remain distributed. Validated authored keys permit exact modified-row counts; unkeyed comparisons report content additions/removals with modifications unknown. Additions alone never block normal incremental ETL; configured blocking applies to removals, modifications, typed-schema changes and unavailable observations. The first successful observation establishes history without invented prior changes.

Confirmed acceptance history is shared by execution workspace and exact physical workspace/item/table. Successful finalization and all required verified publications precede an atomic conditional head update; failed, blocked, incomplete or nonpublishing work cannot advance it. Nonblocking mode retains warnings and the same acceptance boundary. Dry Run persists neither baselines nor publication state. `finalize_pipeline()` adds a `source_drift` diagnostic summary when enabled, separately from immutable Run content. Acceptance failures require investigation/new execution. If acknowledgement and read-back both fail, `acceptance_unknown` requires inspecting immutable acceptance history before retrying; do not assume rollback. Engineering settings are retained in saved approval/promotion identity; new Contracts omit Source Drift rules while historical frozen records remain unchanged. The former `observe_source` and `source_observation_days` parameters have no aliases.

## Lakehouse Files output

Use `write_lakehouse_file()` (Preview) for standalone CSV, Parquet or newline-delimited
JSON output without profiling or metadata persistence:

```python
write_lakehouse_file(
    dataframe=final_df,
    relative_path="Exports/orders.csv",
    store="Silver",
    file_format="csv",
    write_options={"header": True},
)
```

For pipeline participation, use `orchestrate_write()` after `setup_pipeline()`:

```python
result = orchestrate_write(
    dataframe=final_df,
    store="Silver",
    relative_path="Exports/orders.parquet",
    file_format="parquet",
    write_mode="overwrite",
)
```

Supply either table coordinates (`store`, `schema`, `table_name`) or file coordinates
(`store`, `relative_path`, `file_format`). File modes are `overwrite` (the
foundational default) and `append_all`; orchestration requires an explicit
`write_mode`. Files do not support Append New Only, SCD1 or SCD2.
Overwrite automatically attempts one physical file with a matching format
extension. If either internal safety limit is exceeded, it writes every input row
as a **distributed dataset folder at the exact requested path**, including its
extension. No `_parts` destination is created. There is no public layout selector
or size-limit parameter. `append_all` always selects dataset-folder output and
rejects an existing physical file. `repartition_by` is applied before writing:
small exports then coalesce to one part; overflow and append batches retain the
requested repartitioning. CSV/JSON overwrite exports require uncompressed output;
append batches support compression, and Parquet supports internal compression.

Single-file output uses one executor, stages one part and renames it into place. It
checks at most 1,000,001 rows before staging (internal threshold: 1,000,000 rows)
and skips single-partition staging entirely when that row limit is exceeded.
It checks encoded output size before publication (internal threshold: 100,000,000 bytes / 100 MB).
Byte overflow discards the unsuccessful staging and rewrites the full input in
distributed form. Neither route truncates or samples business data. Only these
limit checks trigger overflow; permissions, filesystem failures and executor
out-of-memory errors propagate without retrying as distributed output. These limits
do not bound executor working memory, especially for wide rows. No business rows
are collected on the driver. Use stable, deterministic input during the count,
staging and fallback actions: byte overflow re-executes the original DataFrame.
The thresholds are FabricOps implementation policy, not a universal Microsoft
OneLake file-size limit.
Temporary paths are
removed after successful publication or failures before publication begins. Dataset
overwrite also stages the complete output before moving the original destination,
so lazy reads from the same destination finish safely. Overwrites first rename the
old file or folder to a unique backup and attempt restoration if publication fails while
the target is absent. Publication failures retain recovery copies and expose their
locations through the exception's `recovery_paths`; inspect these before deleting
anything. Overwrite and rename remain nontransactional: serialize writers to each
destination and validate recovery behavior in Fabric.

The result includes the actual `resolved_path`, `output_layout` (`single_file` or
`dataset_folder`), publication status, `overflow_occurred`, `overflow_reason`
(`row_limit`, `byte_limit` or `None`), and available filesystem metrics. `file_count` and `output_bytes` describe the resulting target,
including prior dataset parts after append. `rows_committed` remains unknown.
Paths must be exact,
nested paths beneath the configured `Files/` root; absolute paths, traversal, reader
wildcards and destination/layout overrides in `write_options` are rejected.

File writes support Dry Run and Ungoverned. Dry Run validates arguments and profiles
the supplied DataFrame when due, but never stages or publishes files and cannot verify
permissions, collisions or output-size limits. Its actual `output_layout` and
overflow fields are `None`, and publication status is `not_published`. Governed file targets fail closed:
the current Pipeline Promotion authorization supports file Reads only. Ungoverned
still rejects protected file destinations and overlapping folders. File results and shared metadata use
the existing physical file selector identity as `table_id` with `asset_type=FILE` and registers stable Column IDs. File targets do not use table
contracts, table audit columns or row hashes. They persist FILE participation in `METADATA_PIPELINE_RUN.operations`. Full Read sources can
participate; incremental checkpoint publication remains table-only.

Pipeline profiling honors `setup_pipeline()` settings and profiles the supplied
DataFrame. Persistent operations save typed file Profile and Frequency snapshots by Source ID; eligibility remains per execution.
File overwrite profiles its input before publication so a lazy read of the destination
is evaluated while the original source files still exist.
It does not reread the published destination. `METADATA_PIPELINE_RUN` operations retain
source participation, destination, writer options, mode, output path,
publication status and available metrics. `file_write_parameters_json` retains
requested options together with actual `output_layout`, `overflow_occurred` and
`overflow_reason`; inspect the returned operation for the actual layout. Call `finalize_pipeline()` at the normal
notebook boundary; successful publication does not finalize the pipeline.

Configured paths may traverse shortcuts. Fabric must support the underlying write,
delete and rename operations; read-only or unsupported shortcuts raise an error.
SharePoint shortcuts are not assumed writable. There is no Graph upload or redirected
publication. Test permissions, rename behavior and cleanup against the real Fabric
Lakehouse before relying on single-file publication.


Concurrent writers to the same physical path or overlapping folders are unsupported,
including aliases through different configured stores. There is no distributed
lock, lease or atomic compare-and-swap for Files. Serialize these writes externally.
Readers may observe a temporary gap between replacement renames; coordinate consumers
or start them after successful publication. An uncertain rename outcome requires
inspection of the target and reported recovery paths before retrying.

**File output remains Preview and is not production-ready until signed-in Fabric
validation is complete.** Local Spark tests do not establish OneLake behavior.
Validate all supported formats and layouts against real configured Lakehouses,
including cross-workspace permissions, writable and read-only shortcuts, staging and
backup rename failures, lost acknowledgements, rollback, cleanup, recovery and
serialized writer/reader coordination. No further metadata tables or columns are
needed for this validation.

### Pipeline and manual sensitivity assessment

Routine Read/Write and `profile_table()` gather statistical profiles and continue to enforce approved Contracts. Opt in to automatic assessment with `setup_pipeline(sensitivity_assessment_enabled=True)` after newly completed Standard profiles. It reuses the exact aggregate profile and shows provisional AI recommendations alongside a separate statistical profile. When profiling is not due, assessment reuses the confirmed saved snapshot; AI failures do not fail IO. Both sample publication and automatic assessment default to False. Standard profiling must stay enabled. Manual assessment remains a separate Preview API:

```python
from fabricops_kit import profile_table, assess_data_sensitivity

profile = profile_table(store="Bronze", schema="demo", table_name="employees")
assessment = assess_data_sensitivity(profile)
```

FabricOps attempts embedded Fabric AI automatically. If AI Functions are unavailable in the current Fabric runtime, the assessment reports the failure and remains incomplete. No fallback classification is generated. Sample-value sharing still requires `ai_allow_value_samples`; description sharing retains its own Governance permission. Existing saved `enabled` and `ai_endpoint_approved` preferences are ignored.

The standalone call reuses supplied profiles and existing Metadata without another profiling scan. It attempts Fabric AI with the configured model and automatic use of approved matching Metadata samples (`ai_sample_values=None`). Check `ai_sample_status` and `ai_sample_reason`; sample capture is a separate profiling opt-in and the assessment never scans source rows. The `ai_model`, `ai_reasoning_effort` and `ai_verbosity` overrides match `widget_data_contract()`. The call automatically displays the dataset recommendation, justification and steward review disclaimer, followed by the always-visible **AI Suggested Sensitivity Assessment** table: Column, Suggested classification and Assessment reason. Complete reasons wrap without truncation. Statistical profiling is displayed separately by orchestration and is omitted from standalone assessment output. Check `assessment_status`, `ai_status` and review flags; unavailable AI remains incomplete. Assessment is AI-only, without a deterministic fallback. Recommendations and AI usage remain in-session; the assessment writes no FabricOps Metadata and never stages, approves or updates a Data Contract; use `widget_data_contract()` for Governance review. The former `profile_table(assess_sensitivity=..., sensitivity_options=...)` arguments are removed and raise `TypeError`.

Sensitivity assessment supports embedded Fabric AI and manual external AI through one Data Contract review. Apply to draft, Save draft and Freeze retain reviewed provenance in the Contract payload. See [Data Sensitivity and Classification](../docs/reference/data-sensitivity-assessment.md) for the NUS Policy v4.0 design basis, organisation policy precedence and prompt/JSON workflow.
