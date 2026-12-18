# Approved operations dashboard design

Use [the approved HTML](../assets/operations-dashboard-approved.html) as the presentation and interaction reference. The owner approved the final design on 11 December 2026. The later quick-jump, scroll-to-top and Run-history ordering requests are included. Use [the PR #1941 handoff](pr-1941-handoff.md) for the source-grounded implementation work.

## Contents

- Authority and limits
- Visual language
- Overview and workspace results
- Pipeline investigation
- Timing and table details
- Navigation and state
- Measurements and unavailable data
- Acceptance scenarios

## Authority and limits

Preserve this design's information hierarchy, density, labels, navigation and metric meanings. Do not reintroduce an abandoned intermediate mock-up. Adapt colours and typography to `design/brand.json` and native notebook constraints; do not copy the reference's local palette as another brand system.

Treat all HTML records, dates, bytes, timings, classifications, contracts and samples as synthetic fixtures. In particular, the mock derives commit times from start plus elapsed, splits stage times by fixed proportions, generates byte/row measurements and supplies example Contract/Guardrail results. These are demonstrations, not production algorithms. Never ship those calculations as measurement collection.

Preserve the existing metadata-only dashboard boundary. Add missing measurements at their real execution owner, not by scanning business datasets from the dashboard. Do not add a web framework or rely on a CDN or ChatGPT-host runtime in Fabric.

## Visual language

- Use a restrained, native Fabric appearance: Segoe UI, pale surfaces, dark readable text, thin borders, consistent padding and visible focus.
- Align all KPI labels and values. Keep the same value size, weight, line height and baseline across peer cards. Use concise labels, including **Unique pipelines**; do not append “notebooks”.
- Show compact tables with aligned numeric columns and tabular figures. Show explicit units without repeated prose under each cell.
- Use check/cross icons for actual outcomes, with accessible text equivalents. Keep colour supplementary.
- Use tables for exact counts. A chart must answer an additional question. Do not decorate a table with a second display of the same data.
- Keep workspaces, Run history and detail disclosures expanded by default. Preserve the user's ability to collapse them. Rare configuration can retain its separate compact settings behaviour.

## Overview and workspace results

Show three equal KPI cards:

| Card | Definition |
| --- | --- |
| Unique pipelines | Distinct execution-workspace ID + pipeline ID in the selected period. Never count Run attempts as separate pipelines. |
| Read · latest success | Sum measured Read bytes from exactly one latest successful Run per pipeline in the selected period. |
| Write · latest success | Sum measured Write bytes from the same measured successful-Run selections. |

Do not sum bytes across all attempts or days. A pipeline rerunning 100 times must not multiply its byte footprint by 100. Select the latest successful Run first; do not silently substitute an older measured Run if the latest successful Run lacks measurements. Do not treat missing measurements as zero. Exclude unmeasured selections from size totals and expose measurement coverage in an accessible tooltip, without adding KPI subtitles or an “Unknown size” category.

Show **Daily pipelines by data size** as a plain table, newest day first:

| Day | Under 100 MB | 100 MB–less than 1 GB | 1–less than 10 GB | 10 GB+ | Total |
| --- | --- | --- | --- | --- | --- |

Count each execution-workspace/pipeline pair once per local day, using its latest successful Run that day, only if its Read and Write byte measurements are both available. Use decimal byte thresholds consistently. Size means the selected Run's Read bytes + Write bytes. Failed/incomplete Runs do not enter this table. A valid measured zero remains a real zero. Total is the sum of that day's groups; never sum daily unique counts into a period unique total.

Use plain integer cells: no area/line chart, directional tooltip values, second “Daily counts” disclosure, or cumulative row totals. Clicking a date selects that day, updates the workspace lists and returns to the top.

For each workspace, show **pass and fail counts beside its heading**, based on the latest Run of each unique pipeline on the selected day. Include failed and incomplete Runs in these outcome counts and investigation lists. A later successful Run replaces an earlier failure for the same pipeline. Do not show a global fail/all-attempts card.

Clicking the fail count sorts that workspace's pipelines with failures first without filtering or hiding passing pipelines. Default ordering is actual latest committed Run-metadata timestamp descending, with a deterministic identity tie-breaker. Show the timestamp. Allow the date heading or repeated failure-count click to restore date order. Never derive `_committed_at` from Run start plus elapsed or confuse metadata commit time with successful business publication.

## Pipeline investigation

Keep the timeframe control and prominent **Latest** reset available on the pipeline page. Preserve workspace and pipeline context. Latest clears a historical selection, restores the default latest window and selects the latest available Run. Do not reintroduce a Run dropdown.

Use this order:

1. Pipeline title, selected date/time, timeframe and Latest action.
2. Compact selected-Run status, mode, elapsed, bytes in and bytes out.
3. A simple Run-duration history line, with no “usual”, “slower”, anomaly or performance recommendations.
4. Expanded Run-history table, newest first.
5. **Latest Pipeline · N reads – M writes** and the selected Run's table list. Use “Pipeline run” for a deliberately selected historical Run rather than mislabelling it latest.
6. A table selection opens the separate Table details tab.

Make the elapsed cell a data bar whose width is operation elapsed / pipeline elapsed, labelled with both the human duration and percentage. Keep actual elapsed values; do not normalise percentages against the sum of operation durations. Overlapping work and uncovered Run time must not be double-counted or disguised as a fully reconciled allocation.

Retain Table, Result, Elapsed/% of pipeline time, Rows, Columns and Bytes. Identify Read/Write and mode beside the table name. Do not repeat “read” or “write input” beneath every row count. The backing data must still distinguish returned Read rows, Write input rows and committed changes. Do not add a Supporting-work column, duplicated inspector link, Gantt or standalone operation page.

## Timing and table details

Hovering an elapsed data bar shows a compact timing popover. Also support keyboard focus, Escape, click/tap to pin and an explicit close action. Show the operation total, percentage and actually recorded main activity, Guardrails, profiling, sample and supporting durations. Keep supporting details visible within the popover. Omit activities that did not run. Group small preparation, metadata recording and reporting activities. Format durations as hours/minutes/seconds; a measured duration below one second reads **Under 1 second**.

Persisted measurements must support any historical timing breakdown. Never reconstruct measured stage durations from fixed fractions, console text, operation totals, or the latest notebook session's in-memory timers. For older Runs without stage durations, show the measured operation total and a short “Stage timing not recorded for this Run” state.

Clicking a table opens the separate top-level **Table details** tab. Keep the selected Run, timeframe, filters and loaded evidence when returning with **Back to pipeline**, without another metadata read. Use exactly this tab order within Table details:

1. **Guardrails** — exact rules used, expected/observed values, pass/fail outcomes and continuation/blocking action for this Run.
2. **Classification** — show dataset and column classifications and descriptions recorded in the exact verified Data Contract version used by the Run. Label recorded classifications as verified under that Contract. Do not show retained AI assessment history beside approved values. When no exact Contract can be verified, show an unverified state. Show a suggested classification only when a separately recorded suggestion is available, and label it **Suggested · unverified · no verified Data Contract**. Never infer a suggestion from the current table or another Contract version.
3. **Data profile** — selected-Run snapshot, scope, row limit, metrics and origin/timestamp. Label any permitted historical fallback prominently.
4. **Sample** — existing validated saved sample, loaded on request. Never scan a source dataset to manufacture a preview.

Use `METADATA_DATA_CONTRACT`, `METADATA_GUARDRAIL_RESULTS`, `METADATA_DATA_PROFILED` and existing sample validation. A configured/current Contract is not automatically the Contract used by a historical operation. Do not duplicate a “Schema & context” tab, generic Catalogue page or metadata-ID table in the main flow.

## Navigation and state

- Put a quick-jump search on the overview, matching pipeline and table names within the selected workspace/time scope. Disambiguate results with workspace and pipeline names; open the chosen pipeline or its Table details tab directly.
- Use metadata and retained Run participation for search. Do not read source/target data or search only a paginated visible slice while claiming complete results. Bound server queries and disclose limits.
- Share date/workspace scope between overview and pipeline. Selecting a date or historical Run updates the result, returns to the widget/page start and makes the chosen date visible. Respect reduced motion and preserve focus. Ordinary tab switches and tooltip updates must not trigger scroll jumps.
- Make Latest prominent when away from the default current view. Include a reset icon and visible text. Reset must recover an empty historical range without changing the pipeline or workspace.
- Retain the notebook's normal scroll safeguards except for these explicit user-triggered navigation actions.
- Keep search usable with Enter, Arrow Down, Tab and Escape. Keep loading, empty and unavailable states concise; prevent stale async responses from replacing a newer selection.

## Measurements and unavailable data

Use these distinctions throughout:

- A pipeline identity is execution workspace + pipeline ID, not its display name or a table asset ID.
- Run admission uses the existing authoritative successful status plus completed-boundary semantics. Incomplete remains failing for health.
- Day boundaries follow configured `audit_timezone`, not Spark session or browser timezone.
- Rows × columns describes shape; it does not establish bytes. Historical schema/profile values may differ from the selected Run.
- Read bytes must represent the relevant read workload, not the entire current table's storage footprint after an incremental read. Write bytes must be attributed to this Run/operation rather than another writer or total target size.
- Keep operation totals and child timings under the same documented clock boundary. Do not add parent-inclusive and child durations together.
- Use a dash for unavailable scalar values. Remove unavailable/failed selections from size groups while retaining failure history; never fabricate zeroes or hide the underlying failure.

## Acceptance scenarios

Verify: 100 reruns do not inflate unique counts or latest-success bytes; failed-only pipelines remain in workspace failures but not size groups; a later pass clears an earlier failure; same-name pipelines in different workspaces remain distinct; midnight/DST respect the audit timezone; newest committed sorting and failure-first sorting work independently per workspace; selecting historical data and pressing Latest preserves context; date/Run selections scroll to the top; quick jump opens the correct physical table/Run; Table details and Back to pipeline preserve the selected Run and filters without another metadata read; timing popovers work with mouse, keyboard and touch; sections begin expanded; and no source-data reads are caused by dashboard navigation.
