# Source evaluation and Data Contracts

Choose which physical source observations your pipeline needs. Governance owns Freshness and other Data Contract Guardrails; Engineering owns Source Drift and processing configuration. [Create a Data Contract](../governance/data-contracts.md) or [compare execution modes](../governance/pipeline-oversight.md).

## Check source freshness { #how-does-metadata-driven-freshness-detect-changes }

Set a maximum age and choose **Warn** or **Block** in the Data Contract. Freshness checks the entire physical source, even for a filtered Read. Use a separate Data Quality rule to check business dates.

| Source | Physical evidence | How the age is determined |
| --- | --- | --- |
| Lakehouse Delta table | Delta transaction history at the resolved OneLake table path | Take the timestamp of the most recent qualifying data-changing commit by version. |
| Warehouse table | Delta transaction history at the configured Warehouse table's resolved physical path | Use the same data-changing transaction-history check; this is **not** a query against a user-defined timestamp column or a claim that a generic SQL `last_modified` field exists. |
| Lakehouse file, folder or wildcard | Filesystem modification metadata for the resolved data-file members | Recursively expand matching files, exclude hidden/control files and evaluate the **oldest** member's modification time. A newly arrived file cannot disguise an older member in the selected set. |

The table check reads Delta history fields `operation`, `version` and `timestamp`, selecting the highest version among `WRITE`, `MERGE`, `UPDATE`, `DELETE`, `STREAMING UPDATE`, `CREATE TABLE AS SELECT`, `CREATE OR REPLACE TABLE AS SELECT` and `RESTORE`. Merely reading or inspecting a table does not reset Freshness. For files, the implementation records file membership and modification evidence; it does not infer the business event time inside the files.

??? info "Under the Hood — Freshness evidence and enforcement"

    The source is resolved via `00_env_config` and its physical identity. Internal [`collect_freshness_evidence()`](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/pipeline/shared.py) obtains the metadata. Table Reads reuse the **current run's Source Observation** evidence; file Reads evaluate the resolved file membership. [`check_freshness()`](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/pipeline/check_freshness.py) compares that evidence with the frozen Contract rule and records the guardrail outcome in [`METADATA_GUARDRAIL_RESULTS`](../reference/metadata/metadata_guardrail_results.md) when persistence is permitted.

    The observed timestamp is compared with execution time minus the configured maximum age, in UTC. Missing paths, inaccessible or insufficient history, no matching data files, invalid/future timestamps and unsupported file-selection options produce unavailable/invalid evidence, **not** a silently invented refresh time. The configured Warn or Block policy then determines continuation. No fallback reads a timestamp column or scans business rows to guess Freshness. In particular, Warehouse metadata access must actually resolve and be readable in the Fabric runtime; the Warehouse label alone does not guarantee evidence is available.

    File selection options that can change which members the reader consumes (such as `pathGlobFilter`, `modifiedBefore`, `modifiedAfter`, `recursiveFileLookup`, `ignoreMissingFiles` or `ignoreCorruptFiles`) make reliable membership-based Freshness unavailable rather than risking a mismatch. File content may change without a meaningful business-data update, and a table's write time is not the same as a record's event time.

## Detect Source Drift { #how-does-fabricops-detect-source-drift }

Engineering opts in through `setup_pipeline(source_drift_enabled=True, source_drift_interval_days=1, source_drift_block=True)`. Source Drift is independent of Standard profiling, Grain discovery, Frequency and the profiling row limit. An enabled due Read observes its **complete physical source**, including rows outside a SQL query or incremental watermark scope.

1. Read every source before the first Write. Later Reads require a new run.
2. Review changes. Additions alone can proceed. Removals, modifications, typed schema changes or missing evidence block publication unless you set `source_drift_block=False`.
3. Verify each required publication and finalize the run to accept the baseline.

??? info "Compare snapshots with and without unique keys"

    The first successful exact snapshot establishes history; changes before it are unknown. Distributed SHA256 identity/content hashes preserve row multiplicities without storing historical business values. Validated authored unique keys support exact modified-row counts. Without trustworthy keys, added/missing content is measurable but modifications remain unknown; unrelated rows are never paired. Diagnostics retain at most ten hash-only examples per category.

??? info "Snapshot storage"

    Processing State stores immutable snapshot manifests, distributed hash rows and acceptance history, plus one current head per physical source context. Different pipelines share confirmed acceptance history and apply their own configured intervals. Serializable conditional acceptance rejects stale parents across all candidates atomically. Failed, incomplete, blocked and nonpublishing executions do not consume eligibility. Dry Run never persists source baselines or publication state. Data Contracts retain Schema, Grain, Data Quality, Freshness and Sensitive Data requirements; **Processing mode, profiling and Source Drift execution policy are Engineering-owned**, outside the frozen Data Contract.

??? info "Scope, cost and recovery"

    A SQL result of 100 rows and a profiling cap of 100,000 rows do not restrict Source Drift observation. Due complete-source hashing scans the full source and uses distributed aggregation/shuffles. For a billion-row table with mostly distinct content, each due snapshot can retain close to a billion hash-evidence records. Repeated snapshots accumulate; automatic retention/pruning is not provided. Validate Fabric capacity, metadata storage and a retention policy before enabling this at that scale. Disabled Source Drift performs no additional observation scan. Freshness and incremental Processing retain their independent required scopes.

    A candidate becomes accepted only after successful finalization and verified required target publications. Warning mode does not bypass that boundary. Baseline acceptance failure is reported separately from already completed publications. If acknowledgement cannot be verified, `acceptance_unknown` means the transaction may already have committed; inspect immutable acceptance history before retrying. For a confirmed failure, repeat from Read and inspect retained `METADATA_GUARDRAIL_RESULTS` and Processing State before relying on the next interval. See [pipeline configuration and Source Drift boundaries](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/templates/notebooks/README.md#read--write-modes).

## Apply a Data Contract to a pipeline { #how-does-a-governance-data-contract-affect-my-etl }

Engineering can select an exact frozen contract in Dry Run and exercise the real pipeline without publication. The contract supplies dataset-level expectations and Guardrails; Engineering separately owns Read/Write processing choices, profiling schedules and Source Drift policy:

![Contract checks at pipeline boundaries and execution-mode distinctions.](../assets/engineering/data-contract-boundaries.svg){ .fabricops-section-evidence }

| Pipeline boundary | Contract effect |
| --- | --- |
| Setup | Selects the exact frozen Contract version for relevant sources and targets; configures processing and profiling independently in Engineering. |
| Read | Applies Freshness, Schema, Grain and Data Quality where configured. |
| Transform | Leaves project PySpark visible and project-owned. |
| Write preparation | Consolidates pipeline Source Drift, then applies target Schema, Sensitive Data treatment, Grain and Data Quality. |
| Publication | Uses the explicitly configured Engineering Write strategy and parameters; any applicable activated Contract Guardrails still govern the prepared data. |
| Profiling | Follows `setup_pipeline()` settings, not a frozen Data Contract schedule: Standard is enabled by default; Grain discovery and Frequency are opt-in. |

Dry Run returns stage outcomes, prepared DataFrames, profiles and Guardrail diagnostics in the session but commits no target rows, [`METADATA_DATA_PROFILED`](../reference/metadata/metadata_data_profiled.md) snapshots, [`METADATA_GUARDRAIL_RESULTS`](../reference/metadata/metadata_guardrail_results.md) or [Processing State](../maintainer/processing-state.md) progress.

See [pipeline approval](../governance/pipeline-oversight.md#how-does-this-govern-engineering-pipelines) for what each execution mode checks and publishes.

**Next:** [Inspect profiling and run evidence](observability.md) · [Define Guardrails](../governance/guardrails.md).
