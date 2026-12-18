# Codex handoff: implement the approved operations dashboard

## Start here

Revise **PR #1941**, `feat/notebook-operations-dashboard`, to implement the approved dashboard. Read [the design contract](operations-dashboard-design.md), then open [the working HTML reference](../assets/operations-dashboard-approved.html). Use the HTML as the presentation/interaction source of truth, not as a telemetry implementation or production frontend.

Implement the complete flow and its missing measurement support. Keep the dashboard metadata-only. Do not stop at a reskin, invent measurements, deploy a release, or merge without the required checks and Fabric validation. Preserve the useful work in #1941; remove the explicitly superseded UX rather than adding compatibility views.

The reference/skill updates are prepared on `docs/dashboard-approved-design`, separately from #1941. If that change has not reached main, fetch the branch and bring its reviewed documentation/assets commit into the implementation checkout before following the relative links. Do not implement from an old mock-up or assume these new reference files already exist on the inspected #1941 head.

Approved HTML SHA-256: `6956d1c39a37b3143d40d898ed421fc30a48e6c196d34ea3e34450f59234fb33`.

## Verified repository and PR state

Inspected on 11 December 2026, Asia/Singapore:

| Item | Verified value |
| --- | --- |
| Repository | `Voycepeh/FabricOps-Starter-Kit` |
| Current main | `5197fc9ecc60c1f3b6890e6cfeffcc94da44b972` — release 0.5.3, PR #1942 |
| PR | https://github.com/Voycepeh/FabricOps-Starter-Kit/pull/1941 |
| PR branch | `feat/notebook-operations-dashboard` |
| Inspected head | `88e5ff65bb719333f79b430b70b5ea24ee2cad72` |
| PR base recorded by GitHub | `92c5c2b43a8939cd465f646d6c619d50da2a29ac` |
| State | Open, draft; GitHub reported non-mergeable at inspection |
| Latest inspected CI | https://github.com/Voycepeh/FabricOps-Starter-Kit/actions/runs/48615267393 — failure |

Resolve current `main` and the PR head again before editing. Use an isolated checkout/worktree, preserve other work, and bring the PR up to current main. Do not overwrite release 0.5.3 timing improvements or force-push over concurrent changes.

CI failures observed in the actual logs:

- Generated-artifact ownership validation reports drift in `docs/reference/_data/public-api-compatibility.json`.
- `tests/unit/test_widget_ui_layout.py::test_live_widget_inventory_uses_the_canonical_page_composer` fails its widget inventory assertion.
- `tests/unit/test_metadata.py::test_public_callable_list_uses_compact_contract_authoring_surface` fails its public callable list assertion.

Integration, contract and unit shard 1 passed at that inspected head. Re-evaluate after updating the base; fix the intended public/widget inventory and generated-owner changes, not by suppressing assertions or hand-editing generated JSON.

## Files and ownership

Read `AGENTS.md`, the widget UI skill, visual design skill, public-API skill and the targeted callable graph slice. Do not load the full generated call-flow JSON.

Primary PR owners:

- `src/fabricops_kit/widgets/widget_operations_dashboard.py` — loaders, aggregates, presentation, callback state and notebook widget.
- `tests/unit/test_widget_operations_dashboard.py` — existing dashboard coverage.
- `src/fabricops_kit/widgets/shared.py` — reuse supported layout/viewport/scroll mechanisms; change only genuinely shared behaviour.
- `src/fabricops_kit/config/metadata_schemas.py` — canonical persisted Run/operation, profile and Guardrail schemas.
- `src/fabricops_kit/pipeline/shared.py` — `ExecutionTiming`, `OperationObservation`, Run persistence and finalisation.
- `src/fabricops_kit/pipeline/orchestrate_read.py`, `orchestrate_write.py`, `finalize_pipeline.py` — existing execution timing/measurement owners.
- `src/fabricops_kit/io/shared.py`, relevant table/file Read/Write owners — attributable IO measurements.
- `templates/notebooks/01_governance.ipynb` — existing PR entrypoint; load notebook skill before changing it.
- Package/widget exports, `public_api.py`, reference generators and metadata are already changed in #1941. Preserve Preview lifecycle and regenerate only their owned outputs.

## What can be reused and what must change

| PR #1941 currently provides | Required final behaviour |
| --- | --- |
| Configured Metadata routing, bounded JSON decoding, names, calendar ranges | Retain and extend without source/target business queries. |
| Latest Run ranking, incomplete treated as failing | Retain semantics; count unique workspace/pipeline identities, and show selected-day pass/fail beside each workspace. |
| Usual-duration baseline, ratio/attention sorting | Remove performance ratings, recommendations and baseline comparisons. Incremental loads are not like-for-like benchmarks. |
| Global duration/workload matrix, daily governed/ungoverned charts | Replace with the newest-first daily size-group **count table**. No overview chart or duplicate daily-count disclosure. |
| Overview/Pipeline/Dataset tabs, Run and dataset selectors | Keep overview and pipeline context, shared timeframe and Latest reset; use clickable Run history and a separate Table details tab. Back to pipeline preserves the selected Run, filters and loaded evidence without another metadata read. Remove the old Dataset navigation and Run dropdown. |
| Shared-axis Gantt/timeline | Remove. Put a data bar, elapsed duration and percentage in each operation row. |
| Per-operation metric rendering and stages table | Use elapsed hover/focus/tap popovers, backed by actual persisted timing; keep the measured total if child timing is absent. |
| Catalogue/current Contract inventory and profile fallback | Join exact Contract/Guardrail results for the selected Run; separate Guardrails, Classification, Data profile and Sample tabs. Label historical fallback origin. |
| Saved-sample validator, loaded only on request | Retain. Sample is the last tab, never a new live data scan. |

Latest approved additions are mandatory: quick-jump search for a pipeline/table; date/Run navigation scrolls to the top; Run history appears before the selected Run's operation breakdown; all work/detail sections start expanded; workspace failures are clickable sort controls; and default pipeline sorting uses actual metadata `_committed_at` descending.

## Measurement feasibility: implement honestly

The approved HTML intentionally has synthetic timings, byte counters, commits, samples and Contract results. Several requested values do not yet exist in historical Run metadata.

| Requirement | Inspected source state | Implementation requirement |
| --- | --- | --- |
| Run elapsed and operation elapsed | Run and operation `started_at`/`completed_at` exist. | Reuse valid persisted intervals and document their boundaries. Do not substitute `_committed_at` as a start/finish measurement. |
| Default latest-committed ordering | `_committed_at` is in `AUDIT_SCHEMA_FIELDS`; #1941 `_RUN_COLUMNS` omits it and `_latest()` ranks `started_at`. | Project `_committed_at`, rank/order according to the agreed committed semantics, and add a deterministic `run_id` tie-breaker. Label Run-metadata commit distinctly from data publication. |
| Read rows/columns; Write input and committed rows | Operation metrics include `rows_read`, `columns`, `input_rows`, `input_columns`, `rows_committed` and individual merge-change metrics. | Reuse exact operation values. Display the selected role's row meaning once; never infer committed rows from Write input. |
| Read bytes | Current operation metrics have **no Read-byte field**. | Add attributable bounded measurement capture at the IO/execution owner where available, and persist a clearly defined optional field and source/scope. No DataFrame sizing scan or rows×columns estimate. |
| Write bytes | Current metrics have `output_bytes`; the inspected file writer captures resulting target size. Table writers do not provide a general Write-byte counter. | Audit attribution and meaning before using it. Entire target size after append/merge is not automatically bytes written by this Run. Extend capture where a reliable native receipt/commit provides it. |
| Historical stage-duration popover | Stages persist only `stage`, `status`, `evaluation_status`. `OperationObservation.complete()` strips timing. Main 0.5.3 `execution_timing` is explicitly **in memory only**. | Persist a bounded, versioned timing summary from the real monotonic execution tracker for new Runs. Keep status, inclusive/exclusive relationships and clock boundary; never reconstruct fractions from total elapsed. |
| Guardrail rules and results | `METADATA_GUARDRAIL_RESULTS` has exact Contract/version, Run, physical identity, continuation and `result_payload_json`. #1941 does not load these results. | Join exact Run/physical asset/Contract references, disambiguating operation/evaluation identity when needed. Use expected/observed aggregate outcomes, not fabricated failed rows. |
| Classification and column descriptions | Authored Enrichment/Guardrails are in exact `METADATA_DATA_CONTRACT.contract_payload_json`; #1941 loads Contract summaries. | Load the exact referenced immutable version and verify its hash. Show approved classifications from that Contract without its AI assessment history. If no exact Contract is verified, mark classification unverified and show a suggested value only when separately recorded. No “latest active” substitution for historical Runs. |
| Selected-Run profile and saved sample | Existing loaders prefer the selected Run and the sample uses `load_profile_sample`. | Preserve exact physical and snapshot association, bounded loading, provenance labels and permission boundaries. |

Do not backfill invented values into existing Runs. Preserve released schema decoders, payload hashes and finalisation behaviour. For any new fields, inspect the current Run version and add the smallest supported versioned contract; follow existing release-to-main migration rules rather than treating an unreleased PR schema as a release. Do not repurpose canonical metadata tables or create a dashboard-specific metadata store.

The requested no-“Unknown size” UI is an exclusion/presentation rule, not permission to guess: choose the latest successful Run first, then omit unmeasured selections from size statistics. Keep failures visible in health/history. Use a dash for unavailable scalar values and accessible coverage details, without KPI subtitles. Do not silently choose an older measured Run instead.

## Suggested execution order

1. Update #1941 to verified current main and inspect its changed-file list and existing test failures.
2. Trace `widget_operations_dashboard()` and execution/IO measurement owners with the repository's callable graph query. Confirm exact schemas, time semantics, identities and status rules.
3. Implement and test the minimum attributable byte/timing capture needed for new Runs. Prove no additional Spark scans or business-write retries are introduced. Preserve historical reads and hashes.
4. Implement the final state model and query aggregates: period-wide distinct count/latest-success bytes; selected-day latest-per-pipeline workspace health; measured successful daily size bands; committed-date ordering and workspace-local failure sort.
5. Port the approved hierarchy and interactions to native notebook widgets. Reuse existing composers; do not embed the demo application's synthetic data engine or inline scripting assumptions as the product implementation.
6. Add quick jump over bounded metadata names/participation, independent of visible-page pagination. Keep scope and physical identity in result labels. Add race guards and explicit empty/loading states.
7. Implement shared timeframe/Latest, newest-first expanded history above the operation rows, date/Run/quick-jump scroll-to-top, operation data bars, keyboard/touch timing popovers and the separate Table details tab.
8. Update Preview docs/tests/exports intentionally. The approved default window is seven days; honour explicitly supplied `days` and workspace parameters. Resolve any Preview default adjustment deliberately and document it; Latest restores the invocation's default recent window.
9. Regenerate affected outputs with their official generators, repeat generation and check for no new diff. Update the PR title/body to the final behaviour and remaining Fabric gates.

## Acceptance checklist

- [ ] Three equal overview cards: Unique pipelines, Read latest success, Write latest success; no global Run-outcomes card, “notebooks” label, cumulative duration/rows, or repeated subtitles.
- [ ] One latest successful Run per workspace/pipeline contributes to byte totals; 100 reruns do not inflate them. Missing measurements remain absent, not zero.
- [ ] Daily table is newest first, contains plain integer size-group counts and a Total column, and counts measured successful workspace/pipeline pairs once per day.
- [ ] Each workspace shows the selected day's latest unique-pipeline pass/fail counts. Earlier failures cleared by a pass do not inflate the current count. Incomplete still fails.
- [ ] Fail count sorts that workspace's results failures-first without filtering; actual committed timestamp is the default descending sort and visible in rows.
- [ ] Selecting a date or historical Run changes the result and scrolls to the widget/page start, respecting reduced motion and focus. Tab/tooltip changes remain stable.
- [ ] Timeframe and prominent icon+text Latest action appear on overview and pipeline; Latest recovers an empty historical range and retains workspace/pipeline.
- [ ] Quick-jump search opens the intended pipeline or its Table details tab directly, disambiguates duplicate names, handles keyboard input and respects query limits/scope.
- [ ] Run duration is a simple historical line without recommendations. Expanded Run history appears above the selected Run's read/write breakdown. No Run dropdown or Gantt.
- [ ] Operation rows show elapsed bars and % of actual pipeline elapsed, rows, columns and bytes. No repeated row-role suffixes or Supporting-work column.
- [ ] Hover/focus/tap elapsed shows actual timing and compact supporting details; old Runs without stage timings remain truthful.
- [ ] Table click opens the separate Table details tab with Guardrails → Classification → Data profile → Sample, using exact Run/Contract/profile identities.
- [ ] Detail sections start expanded; Back to pipeline preserves Run and filters without another metadata read; no old Dataset page, duplicated metadata page or parallel inspector workflow.
- [ ] Failure, empty, partial-measurement, missing Contract/profile/sample, long-name, overlapping-operation and stale-response cases are covered.
- [ ] Dashboard navigation performs no business-data scans, extra row counts, hidden profiling/assessment execution, or source permission expansion.

## Verification and delivery

Use existing fixtures to render the **actual widget**, not only this HTML reference. Review 1440 and 1024 px notebook panes and a 320 px reflow case. Verify mouse, keyboard, touch-equivalent activation, tooltips, state retention, scrolling and no outer overflow. Exercise the selected-day workspace counters with two Runs of the same pipeline and same-name pipelines in separate workspaces.

Target existing owner tests first, including dashboard tests, `test_widget_ui_layout.py`, `test_metadata.py`, profile/sample association and new persisted-measurement contracts. Run Ruff, syntax/import checks, `scripts/sync_brand_tokens.py --check` and the repository's selected generated-artifact ownership checks. When callable/schema changes own them, regenerate with:

```bash
PYTHONPATH=src python scripts/generate_public_function_call_flows_json.py
PYTHONPATH=src python scripts/generate_individual_function_reference_pages.py
PYTHONPATH=src python scripts/generate_public_api_compatibility.py
```

Confirm generator arguments and ownership against the current repository, then run the applicable generator again and check for no fresh diff. Do not regenerate the unrelated call-flow dashboard or release snapshots merely because validation ran.

Report exact source measurements implemented, old-Run limitations, targeted/full CI results, actual-widget visual states and widths, and signed-in Fabric checks still outstanding. The prototype's DOM tests do **not** establish Fabric widget compatibility or validate real telemetry. Keep the PR draft until those remaining gates are satisfied.
