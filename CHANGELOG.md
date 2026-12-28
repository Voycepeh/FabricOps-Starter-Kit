# Changelog

All notable changes to **FabricOps Starter Kit** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and releases use semantic versioning across the formal FabricOps release surface: public Python functions and metadata schemas.

## [Unreleased]

## [0.5.5] - 2026-12-27

### Added

- After verifying a full backfill into a populated target, set `initial_watermark` alongside `watermark_column` in `orchestrate_read(read_parameters=...)`. Incremental reads start strictly after 23:59:59 on that `YYYY-MM-DD` date. Use second-precision timestamps in the intended business clock. An accepted checkpoint takes precedence.
- In `orchestrate_write()`, use the optional keyword `partition_by` for physical Delta layout on Lakehouse table writes with `append_all`, `append_new_only` or `overwrite`. Existing layouts must match. For Spark repartitioning, `repartition_by` still accepts a positive count and now accepts column names, optionally preceded by a count such as `(64, "day")`. Pass both options directly to the function.
- Pipeline Run operations can record phase timing from acceptance until just before persistence, with complete or partial coverage. Measured bytes cover selected source files, published replacement files or new Delta data files where available. Missing measurements, including historical gaps, remain unknown.
- In Fabric notebooks, Read and Write progress updates at stage changes. Expand the final timing summary to see which activities took the most time. Concurrent work counts once. Time between tracked operations is shown separately.

### Changed

- Ordinary Reads stay lazy until Spark needs the data. A row count can be unavailable, and a connector error can surface during a later action. A short Read time can mean that a later Write performed the scan.
- Append All and Overwrite now calculate the row count and hash totals needed for retries while Spark freezes the Write input. If Spark cannot return complete totals, FabricOps reads the frozen input again.
- Lakehouse Writes can reuse a previous Run’s `_row_hash` format check when the Delta table, version and committed Processing State receipt match. If verification fails, FabricOps checks the historical hashes again. Both Overwrite and Append All keep the same `_row_hash` format, so you can switch to Append New Only without rebuilding hashes. Append New Only still compares incoming rows with the target.
- Metadata appends skip unnecessary file listings, SCD2 checks effective dates in the existing join, and Source Drift reuses comparison results for sampling.
- Standard profiling in `setup_pipeline()` and `profile_table()` defaults to `profiling_mode="full"`. Full computes exact scalar distinct counts and can take longer on wide tables. Choose `"essential"` for estimated Spark distinct ranges. Warehouse Essential leaves unsupported estimates unavailable. Query and incremental Reads defer physical-table profiling to an explicit `profile_table()` call.
- Grain discovery skips candidates that cannot uniquely identify rows and reuses compatible counts. Append New Only counts unseen hashes during checkpointing when supported.

### Fixed

- Empty incremental results skip physical publication and leave the checkpoint unchanged. Only successful nonempty publication advances it to the observed maximum.

### Preview

- `generate_operations_dashboard()` replaced `widget_operations_dashboard()` before the 0.5.5 release. It exports a standalone HTML Operations Dashboard to Lakehouse Files. By default it creates a combined dashboard and workspace-specific copies. Successful Runs show a duration comparison against the median of up to five earlier successful Runs with matching operations and modes in the selected timeframe.
- Sensitivity review flags unresolved classifications for follow-up and identifies where to add context before reassessment.

### Documentation

- The Pipeline Builder skill and guides clarify backfills, partitioning and performance measurement. Sensitivity guidance distinguishes contact details from highly sensitive data. These resources evolve separately from the package contract.

### Breaking changes

- `setup_pipeline()` no longer accepts `profiling_enabled`. Replace `False` with `profiling_mode=None`. For `True`, omit the argument for Full or choose `profiling_mode="essential"` for lower-cost estimates.
- If you used `profiling_mode="minimal"` in a development build, replace it with `"essential"` before running the notebook.
- Move `grain_discovery_enabled`, `frequency_enabled` and `data_sample_enabled` from `setup_pipeline()` to explicit `profile_table()` calls. Guardrails remain independent of profiling.

### Upgrade instructions

- Install the 0.5.5 wheel and restart the Fabric session. Run `setup_metadata_tables(config=CONFIG, workspace_id=WORKSPACE_ID, raise_on_failure=True)` against the configured Metadata Lakehouse before profiling. It adds `profiling_mode`, `distinct_method` and `distinct_range` to `METADATA_DATA_PROFILED`. Keep existing tables and Run history.
- Update any affected notebook calls before running the pipeline. The additional timing and measurement fields in Run operations JSON are optional.
- The corrected registry and manifest record `setup_environment_config()` as Live since 0.5.4. Its calling convention is unchanged.

### Validation limits

- Validate notebook progress, Warehouse timestamp boundaries, Delta partitioning and recovery in a signed-in Fabric workspace. Compare equivalent runs on the same capacity to measure runtime changes. Incremental recovery can trade a Spark shuffle for fewer records collected by the driver.

## [0.5.4] - 2026-12-16

### Fixed

- Accept table names beginning with digits, such as `2530_module`, in the table routing used by Reads and Writes. Continue validating schema names and rejecting qualified names, paths, and unsupported characters.
- Clean up the staging output after a Lakehouse Files write has published, even if the previous output backup cannot be deleted. Report the retained backup so the write can be inspected without replaying publication.

### Changed

- Simplify `00_env_config` to a flat list of stores. Fabric supplies the caller workspace ID. Each store declares the workspace and item IDs of its physical Lakehouse or Warehouse.
- Move configuration validation and handoff into the Live `setup_environment_config()` helper. Run `00_env_config` directly with `INITIALIZE_METADATA = True` to create, validate, or upgrade the Metadata tables. When `02_pipeline` calls `setup_notebook()`, it only loads configuration. The direct run guard already existed in the 0.5.3 template and is now enforced by the package.
- Restore the default Read and Write outcome table in `finalize_pipeline()`. It appears above the timing table and uses recorded operation data without extra Spark jobs.

### Upgrade instructions

- Install the 0.5.4 wheel, restart the Fabric session, and import the matching `00_env_config.ipynb` snapshot if adopting the new settings format.
- Move the previous settings into `STORES` and supply the physical workspace ID for each store, including local stores. Run `00_env_config` directly for initial Metadata setup or after a Metadata upgrade. Routine pipeline runs can use the initialized tables.

## [0.5.3] - 2026-12-10

### Changed

- Reduce repeated orchestrator metadata work: coalesce inactive profiling decisions into the required operation outcome, skip unchanged Run mutations, share eligible profiling-history queries, and remove redundant Spark actions from metadata validation, profiling and Grain checks. Operation start/outcome confirmation, fresh profiling transitions and write/replay safeguards remain durable.
- Batch observational table Catalogue updates at pipeline finalization. A single Read mainly moves this work; repeated Reads can share one final Catalogue MERGE. Write dependencies and new profiling parent records remain immediate.
- Replace verbose timing output with compact notebook summaries showing executed actions, elapsed time and available row/column counts. Hide inactive actions and duplicate progress messages; retain precise timing, call and retry data in returned results, with a plaintext fallback outside rich notebooks.

### Fixed

- Confirm sparse column-lineage coverage-gap records against Spark's NULL-filled physical schema, avoiding false finalization failures after a successful lineage append. Keep exact missing, duplicate and changed-record checks and allow projection retries without replaying business Writes.
- Preserve primary operation errors and completed-write outcomes through cleanup failures. Use reliable write checkpoints when a shared Spark checkpoint directory is configured, and keep failure/recovery guidance visible.
- Suppress raw configuration JSON during direct `00_env_config` runs while retaining the child-notebook configuration handoff. Keep finalization examples assigned without printing the full Run dictionary.

### Upgrade instructions

- Install the 0.5.3 wheel and restart the Fabric session. When replacing an earlier 0.5.3 test wheel, force reinstall it.
- Import the matching `00_env_config.ipynb` and `02_pipeline.ipynb` release snapshots, or apply their cell changes to existing notebooks. Package installation does not edit notebook source. Keep `pipeline_result = finalize_pipeline(pipeline)` and remove any full-result print.
- Always finalize the pipeline, including failed runs, to flush pending Catalogue observations. A hard kernel loss before finalization can lose those queued observations; essential Run and write-publication records remain durable. Without a configured shared checkpoint directory, executor-local write snapshots can still be lost with their executor.
- If business Writes committed but a prior finalization failed during lineage confirmation, retry finalization with the retained session or rebuild lineage from the saved finalized Run as documented in the maintainer recovery guide. Do not replay business Writes to repair a projection.

### Validation limits

- Local regression tests cover native Delta confirmation, retry and batching behavior. Mocked timing benchmarks are diagnostic only; this release does not claim a measured end-to-end Microsoft Fabric speedup. Compare whole-pipeline time, including finalization, in your workspace.

## [0.5.2] - 2026-12-10

### Fixed

- Fix HTTP 403 during cross-workspace Catalogue registration when the executing identity can access a Lakehouse or Warehouse but cannot read workspace details. Use the configured workspace name or physical workspace ID without calling the workspace-details REST API, and preserve an existing readable Catalogue workspace name when only the ID is available.

### Added

- Unify embedded Fabric AI and manual external AI assessment with a versioned response schema, assessment IDs, prompt download/copy and JSON validation. Both methods use one Data Contract review editor. Apply to draft stages provenance; Save draft and Freeze retain it alongside authoritative Enrichment. Retain all 58 teaching examples and document NUS Policy v4.0 as the design basis with organisation policy precedence.

- Add independent domain/dataset stewardship, published-lineage inheritance and multi-steward dataset agreements in Data Steward. Data Contract retains reviewed sensitivity assessment history in its versioned payload; reviewed steward prompt improvements publish as retained Governance settings revisions.

- Add Preview `assess_data_sensitivity(profile_result)` to reuse an existing profile and the canonical sensitivity skill. Results display a dataset summary and column recommendations with supplied statistics, AI/sample status and review flags; Assessment is AI-only and incomplete AI never invokes a heuristic fallback. The `ai_model`, `ai_reasoning_effort` and `ai_verbosity` options match Data Contract authoring. Approved matching Metadata samples are included automatically unless opted out. Assessment results and AI usage remain in-session without FabricOps Metadata writes; maintained 02 pipeline variants include optional review cells.
- Simplify the sensitivity guide and calculator, with eight selectable dataset stories and a portable AI prompt that excludes raw CSV rows and values. Preserve all 58 maintained assessment cases.

### Engineering changes

Configure the optional assessment and sample snapshots through `setup_pipeline()`.

| Previously | In 0.5.2 |
| --- | --- |
| Read/Write show the newly produced statistical profile. | They can also show a saved profile, labelled historical, when profiling is not due. |
| No orchestrator AI assessment opt-in. | `sensitivity_assessment_enabled=True` optionally assesses the profile after Read/Write. |
| No sample snapshot opt-in. | `data_sample_enabled=True` can create bounded sample snapshots in `METADATA_DATA_SAMPLE`. Sample capture remains separate from AI value-sharing permission. |
| Reported timings do not account clearly for all work inside the orchestrator. | Read/Write and finalization have a fuller timing breakdown and revised summaries. |

### Breaking changes

- Retire `METADATA_SENSITIVITY_FEEDBACK` from active setup, reads and writes. Existing physical historical data remains untouched and is not linked speculatively to Contract versions. Supplemental guidance now uses owned frozen Contract history. AI providers must return response schema version 1 and echo the current assessment ID; older response JSON must be regenerated.

- Remove the assessment `use_ai` switch and standalone `widget_sensitivity_settings`; manage reviewed sensitivity prompt guidance in Data Steward. Contract classification changes and freeze require resolved ownership and an authorised Governance reviewer. Existing sharing parties do not automatically establish dataset ownership.

- Remove `assess_sensitivity` and `sensitivity_options` from `profile_table()`. Replace combined calls with `profile = profile_table(...)` followed by `assessment = assess_data_sensitivity(profile)`.
- Automatic AI sensitivity assessment is separate from deterministic statistics and runs only when `setup_pipeline(sensitivity_assessment_enabled=True)` opts in. It does not approve Contracts or persist assessment payloads; AI failure leaves recommendations incomplete without failing I/O.


## [0.5.1] - 2026-11-23

### Changed

- Use physical workspace, Table ID and asset type to identify table and file assets consistently across Catalogue, Contracts, profiling and Pipeline Runs. Keep each file's selector identity and latest observed columns in `METADATA_DATA_CATALOGUE`.
- Store Pipeline participation in typed `METADATA_PIPELINE_RUN.operations` and project versioned column lineage to `METADATA_DATA_LINEAGE` at finalization.
- Move Processing State to `misc.PROCESSING_STATE` in the configured shared Lakehouse; metadata setup initializes that operational table.
- Remove redundant approval fields and legacy workspace placeholders from current metadata schemas while preserving supported v0.5.0 rows through the automatic setup upgrade.
- Consolidate preview OneLake role membership scanning in `scan_onelake_role_members()` and persist its access snapshots in `METADATA_DATA_ACCESS`.

### Fixed

- Preserve file Catalogue and profile metadata through governed reads and writes, including file write row counts and profile stage ordering.
- Retry confirmed metadata write conflicts, and correct Pipeline Run confirmation for retained Governance columns and differing driver timezones.

### Upgrade instructions

- Upgrade the package and run `setup_metadata_tables()` against the configured Metadata Lakehouse. The supported v0.5.0 upgrade preserves retained rows while applying the current schema and initializing `misc.PROCESSING_STATE`.

## [0.5.0] - 2026-11-18

### Added

- Promote `write_lakehouse_file()` to Live for configured Lakehouse Files exports in CSV, Parquet, and newline-delimited JSON, with bounded single-file output and automatic dataset-folder overflow handling.
- Promote `orchestrate_demo_reset()` to Live for previewing and restoring the dedicated Guided Demo environment with preflight checks and post-reset verification.
- Add `read_lakehouse_query()` as the Lakehouse SQL counterpart to `read_warehouse_query()`.

### Changed

- Use `orchestrate_read()` for governed table, Lakehouse Files, and SQL-query sources, and `orchestrate_write()` for governed table and Lakehouse Files targets. The standard pipeline keeps one Read, Transform, Write flow.
- Simplify incremental Read configuration: `orchestrate_read()` resolves the target Table ID from `target_store`, `target_schema` and `target_table_name` instead of accepting `target_table_id`.
- Enable standard profiling by default in `setup_pipeline()`, with Grain discovery and frequency profiling off until selected. Show statistical profile tables by default after Read and Write, including when verbose diagnostics are off.
- Improve notebook display clarity across setup, Governance, and pipeline workflows.

### Removed

- Remove `pipeline_read()` and `resolve_table_id()` from the supported public API. Use `orchestrate_read()` with physical source and target coordinates.

### Upgrade instructions

- Upgrade the package and use the matching v0.5.0 `00_env_config.ipynb` and `02_pipeline.ipynb` release snapshots. Update incremental `orchestrate_read()` calls to supply target store, schema and table name.
- The current `00_env_config.ipynb`, `01_governance.ipynb`, and `02_pipeline.ipynb` templates were maintainer-tested with v0.5.0 in Microsoft Fabric on 18 Nov 2026.

## [0.4.1] - 2026-11-07

### Fixed

- Retry confirmed Delta conflicts in Catalogue, profiling, and configured metadata authoring mutations without replaying business writes.

### Upgrade instructions

- Upgrade the package. This release does not change metadata schemas, so existing v0.4.0 metadata tables require no schema migration.

## [0.4.0] - 2026-11-05

### Added

- Add Live `METADATA_DATA_CONTRACT_ACTIVATION` and `METADATA_PIPELINE_ACTIVATION` contracts so Data Contract selection, accepted pipeline submissions, and Governance decisions no longer share the Pipeline Registry structure.
- Restore `widget_activate_data_contract()` as a Live Governance entry point for exact frozen Data Contract selections and scoped Agreement associations.

### Changed

- Store nested `METADATA_DATA_CATALOGUE` processing definitions and `METADATA_PIPELINE_RUN` operations, profiling, and failures as validated SQL-compatible JSON strings so the physical tables can be opened in native Microsoft Fabric viewers. FabricOps continues to expose typed logical values to package workflows.
- Record immutable per-workspace Pipeline Promotion versions in `METADATA_PIPELINE_REGISTRY`, with exact Governance approval references from `METADATA_PIPELINE_ACTIVATION` and execution provenance in version 3 Pipeline Run records.
- Apply compatible metadata evolution directly in `setup_metadata_tables()`, preserving Catalogue values, retained Pipeline Run content and hashes, Processing State checkpoints, and publication receipts. Incompatible schemas fail without deleting data.
- Preserve reviewed notebook promotion archives, saved-code and binding verification, preserved-copy integrity repair, retry-safe target claims, configured write strategies, profiling, lineage, and publication receipts.

### Fixed

- Correct unified Read and Write execution metrics, retained failure details, prepared publication inputs, and input-snapshot lifecycle logging.
- Resolve destination schemas through configured workspace bindings and validate consumer physical bindings before Data Agent provisioning.

### Upgrade instructions

- Upgrade the package and use the matching v0.4.0 `00_env_config.ipynb` and `02_pipeline.ipynb` release snapshots.
- Run `setup_metadata_tables()` against the configured Metadata Lakehouse to apply the supported automatic metadata evolution. Existing rows are preserved; incompatible schemas fail without deleting data.
- Validate governed execution in signed-in Microsoft Fabric before enabling Production admission.

## [0.3.1] - 2026-10-31

### Fixed

- Allow pipeline Reads and Writes to use configured Lakehouse and Warehouse stores in Fabric workspaces other than the execution workspace, while preserving each participant's frozen physical binding for the run.

### Upgrade instructions

- Upgrade the package and use the matching v0.3.1 `00_env_config.ipynb` and `02_pipeline.ipynb` release snapshots. The environment template accepts an explicit workspace ID for each configured store.

## [0.3.0] - 2026-10-30

### Breaking changes

- Establish workspace-ID-based configuration and routing as the new architectural baseline. Earlier package versions (v0.2.5 and before) are superseded and must not be combined with v0.3.0 notebook templates.
- Existing legacy environment-keyed metadata layouts are not automatically migrated. Use a fresh workspace-model metadata installation; preserve existing Live metadata until an explicit migration is approved.
- Replace environment-keyed configuration with workspace-keyed paths. `FabricStore.env`, `setup_notebook(env=...)`, `setup_metadata_tables(env=...)`, scanner `environment_name` arguments and returned environment fields are removed/replaced. Ordinary no-argument setup and orchestration calls retain their calling patterns.
- Replace the Live `pipeline_write()` public entry point with `orchestrate_write()`. The orchestration entry point owns contract selection, Guardrail execution, publication, and final execution evidence.
- Remove the separate Coverage Gate stage and `coverage_result` return field from `orchestrate_write()`. Both orchestrators use selected Data Contract Guardrails; no minimum active-check count is required.
- Contract column definitions enforce required presence by default, explicit optional presence, and exact normalized data types. Unexpected columns block, and structural Schema checking is mandatory.

### Metadata lifecycle

- Promote `METADATA_DATA_CONTRACT`, `METADATA_GUARDRAIL_RESULTS`, `METADATA_PIPELINE_REGISTRY`, `METADATA_PIPELINE_RUN`, and `METADATA_PROCESSING_STATE` to Live in v0.3.0. These form supported governance, guardrail-result, registration, execution, and processing-state persistence contracts. `METADATA_DATA_ACCESS` remains Preview. Live schemas may evolve additively; breaking structural changes require an explicit migration.
- Discontinue the Preview `METADATA_ENRICHMENT` and `METADATA_GUARDRAIL` contracts in favor of authored Enrichment and executable Guardrails in `METADATA_DATA_CONTRACT.contract_payload_json`.
- Discontinue the Preview `METADATA_SOURCE_OBSERVATION` contract in favor of typed source observations, accepted progress, Source Drift baselines, and publication receipts in `METADATA_PROCESSING_STATE`.

### Pipeline execution

- Introduce Dry Run, Ungoverned, and Governed execution paths, with Live `setup_pipeline()` and `finalize_pipeline()` lifecycle entry points and workspace-scoped governance behaviour.
- Freeze matching `00_env_config` and `02_pipeline` notebook templates for this release.

### Removed

- Remove the standalone `check_schema()`, `check_freshness()`, `check_source_drift()`, `check_dq()`, `check_sensitive_data()`, and `check_guardrail_coverage()` public surfaces. The applicable checks remain internal execution stages of `orchestrate_read()` and `orchestrate_write()`.
- Remove the Preview `widget_activate_data_contract()` and `widget_select_data_contract()` surfaces in favor of pipeline setup, Data Contract selection, and pipeline activation workflows.
- Remove the Preview Data Catalogue Viewer widget and the optional exploration notebook template. Query centralized metadata directly through PySpark or SQL, and use native Fabric interfaces or project-specific notebooks for consumption.

### Changed

- **Observe locally → Govern globally → Test locally → Activate locally.** Data Contract histories remain global per table ID. Governance selects workspace evidence; different workspaces can independently activate different frozen versions. New profiles never alter contracts.
- Data Contract and Pipeline Activation selectors filter Table/Pipeline and Workspace in either order. Workspace appears at the far right; optional selections have no arbitrary defaults. New drafts capture current observation columns once and keep profile evidence separate.
- Configured blocking failures and checks that cannot execute prevent Live publication. Warn decisions, intentionally disabled checks, contract integrity, writer ownership, SCD and incremental safeguards remain enforced. Testing retains diagnostics without persistent data or metadata writes.
- Living Pipeline 02 and 02A–02C demos, contract inspection, glossary and current API guidance reflect contract-driven Guardrails. Frozen release references and notebook snapshots retain historical behavior.

### Upgrade instructions

- Upgrade the package and both notebook templates together. Do not mix v0.3.0 notebooks with v0.2.5 or earlier packages.
- Use a fresh workspace-model metadata installation; no automatic migration or compatibility aliases are supplied for legacy environment-keyed metadata.
- Replace direct `pipeline_write()` calls with `orchestrate_write()` and consume the orchestrator's stage and finalization results.
- Validate full refresh, incremental append, and SCD demo workflows in Microsoft Fabric before publishing.

## [0.2.5] - 2026-10-17

### Added

- Promoted `orchestrate_read()` and `orchestrate_write()` to the Live public API after validating full refresh, incremental append, and SCD write flows in Microsoft Fabric.

### Changed

- `profile_table()` enables frequency profiling by default (`frequency_enabled=True`) and limits each eligible column to five ranked values by default (`frequency_top_n=5`). Set `frequency_enabled=False` to disable profiling or `frequency_top_n=None` to retain all values.
- `setup_metadata_tables()` additively adds missing canonical metadata columns while preserving existing rows and extra columns.

### Fixed

- Corrected SCD2 effective-time validation, reused-activity reconciliation, and incremental target probing across governed writes.

### Metadata model

- Added identity and descriptive columns to metadata schemas, including readable table, column, and steward names. `setup_metadata_tables()` adds missing canonical columns while retaining existing rows and extra columns; incompatible canonical types and known legacy schemas still require explicit remediation.

### Notebook templates

- The full refresh, incremental append, and SCD demo flows passed manual Microsoft Fabric validation.

### Upgrade instructions

- Upgrade the Fabric Environment custom library to the v0.2.5 wheel and restart notebook sessions. Run `setup_metadata_tables()` against the configured metadata target to add missing canonical columns; existing rows and extra columns are preserved. Review `profile_table()` frequency defaults if your workflow expects frequency profiling to be disabled or a different top-N limit.

## [0.2.0] - 2026-09-22

### Added

- Expanded the supported FabricOps workflow from notebook setup and Fabric data movement to metadata setup, dataframe profiling, catalogue registration, normalized frequency evidence, and profiling lineage.

### Changed

- Promoted `setup_metadata_tables()` to the supported Live public API.
- Promoted `profile_table()` to the supported Live public API as the consolidated profiling entry point for ad hoc and governed table workflows.
- Promoted `read_lakehouse_json()` to the supported Live public API.
- Promoted `pipeline_read()`, `pipeline_write()`, and `resolve_table_id()` to the supported Live public API after Fabric validation of the current governed pipeline flow.
- Promoted `widget_render_data_steward()` and `widget_render_data_agreement()` to the supported Live public API after Fabric validation of the governance setup flow.
- Promoted Steward, Agreement, Catalogue, Profiled, Profiled Frequency, and Lineage metadata schemas to Live.

### Deprecated

### Removed

### Fixed

### Security

### Python package

### Notebook templates

### Metadata model

- `METADATA_DATA_STEWARD`, `METADATA_DATA_AGREEMENT`, `METADATA_DATA_CATALOGUE`, `METADATA_DATA_PROFILED`, `METADATA_DATA_PROFILED_FREQUENCY`, and `METADATA_DATA_LINEAGE` are Live in v0.2.0.
- Data Contract, access, enrichment, guardrail, guardrail-results, and source-observation metadata schemas remain Preview.

### Documentation

### Breaking changes

### Known limitations

- Data Contract, access, enrichment, guardrail, guardrail-results, and source-observation schemas remain Preview.
- Data Contract authoring/selection/activation, catalogue exploration, access scanning, and Guardrail check surfaces remain Preview.
- Notebook templates, skills, samples, guided demos, DQ assets, and environment resources remain independently maintained outside the formal package release contract.
- `setup_metadata_tables()` does not automatically migrate, overwrite, or delete incompatible existing metadata tables.
- Existing metadata environments using the legacy `frequency_json` design may require recreation or an explicit migration before using the normalized frequency schema.

- Append pipeline behavior has been manually validated in Fabric. Other incremental strategies remain subject to compatible bug fixes within the supported `pipeline_write()` contract.

### Upgrade instructions

- Upgrade the Fabric Environment custom library to the v0.2.0 wheel.
- Restart notebook sessions after the Environment library update.
- Existing v0.1.0 Live read/write calls should remain compatible.
- Run `setup_metadata_tables()` in a development metadata Lakehouse after upgrading.
- Review failed-table results before recreating or migrating an incompatible existing table.
- Do not silently destroy existing metadata records.

## [0.1.0] - 2026-07-11

### Added

- Established the configuration-driven engineering starter workflow through the `00_env_config` notebook template, centralizing environment and Fabric item configuration used by the supported I/O functions.
- Stable Fabric lakehouse and warehouse read/write helpers as the only Live v0.1.0 public API surface.
- Notebook templates, samples, skills, and DQ assets remain manually maintained outside the formal package release contract.
- Generated lifecycle-aware release contracts and reference material.
- Formalized the GitHub-only release workflow for tagged FabricOps releases.
- Added CI expectations for locked dependency installation, linting, tests, strict documentation builds, distribution builds, distribution validation, and wheel import smoke tests.
- Added build-time release traceability documentation for package version, Mike documentation version, and Git commit SHA.

### Changed

- Before v1.0.0, FabricOps simplified the notebook sequence to match the intended delivery flow: Agreement → Pipeline → Review. Explore remains available as optional support and is now placed at `99_explore`.

### Deprecated

### Removed

### Fixed

### Security

### Python package

### Notebook templates

### Metadata model

### Documentation

- Added the release management guide and standardized documentation versioning guidance for Mike `latest`, `stable`, and `dev` aliases.

### Breaking changes

### Known limitations

- Notebook templates are manually maintained living applications and are not frozen or packaged by v0.1.0.
- Metadata contracts remain Preview for v0.1.0.
- Dataframe profiling remains Preview for v0.1.0.
- Pipeline execution remains Preview for v0.1.0.
- Governance review remains Preview for v0.1.0.
- DQ rule authoring and enforcement are not part of the formal v0.1.0 release contract.
- Pipeline lineage and run-summary evidence remain Preview for v0.1.0.
- The notebook registry remains Preview for v0.1.0.
- Interactive widget APIs remain Preview for v0.1.0.

### Upgrade instructions

- This is the first supported FabricOps Starter Kit release; no prior supported-version migration is required.

## Historical notes

A standardized changelog was not maintained before this file. Do not invent historical release entries; add released sections only from reviewed release notes and repository history.
