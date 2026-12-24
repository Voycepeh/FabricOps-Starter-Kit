# FabricOps Metadata Dashboard Architecture

A Governance notebook can publish the FabricOps Operations Dashboard as a set of offline snapshots for separate workspace audiences.

This Preview illustrates a reporting pattern specific to FabricOps. The Python package owns the Run metrics, workspace checks and HTML layout. It provides no general dashboard framework or runtime access control.

| Part | Responsibility | Result |
| --- | --- | --- |
| Assemble metadata | Spark reads the configured Metadata Lakehouse and combines records at Run level. | One internal dataset with execution workspace IDs |
| Generate the dashboard | Python renders an embedded snapshot with inline styles and JavaScript. | A locally openable dashboard with matching JSON and CSV |
| Separate audiences | Python selects eligible Runs **before** rendering each workspace’s files. | An independent set of files per approved mapping |

## Generate a snapshot

Run notebook setup with the configured Metadata store and an active Spark session. Install a build containing this Preview. Replace the example keys with exact execution workspace IDs from your approved mapping.

```python
from fabricops_kit import generate_operations_dashboard

result = generate_operations_dashboard(
    audiences={"workspace-a": "finance", "workspace-b": "logistics"},
    output_root="dashboards/operations",
    days=7,
)
if result["errors"]:
    raise RuntimeError(result["errors"])

print(result["generation_id"])
for folder, output in result["outputs"].items():
    print(folder, output["row_count"], output["paths"]["dashboard.html"])
```

The root is relative to the Metadata Lakehouse’s `Files` area. The publisher needs read access to both source tables and permission to create, read, rename and clean up staged files. Each invocation writes a new generation.

```text
Files/dashboards/operations/<generation_id>/
    internal/              dashboard.html  data.json  data.csv
    audiences/finance/     dashboard.html  data.json  data.csv
    audiences/logistics/   dashboard.html  data.json  data.csv
```

The generator reads back each staged file and checks its bytes before renaming the entire staging directory. It refuses an existing generation. Consume only paths returned by a successful call. An interrupted job can leave a private staging directory. Check for active writers before cleaning up abandoned stages or expired generations.

## Assemble one row per Run

The pattern can combine one or several Lakehouses when their identifiers and snapshot boundaries agree. This implementation reads two tables from **one configured Metadata Lakehouse** through FabricOps I/O.

- [METADATA_PIPELINE_RUN](reference/metadata.md) supplies governed and ungoverned Runs, execution workspace, pipeline identity, status, timings and operation measurements. The generator decodes the journals and exports selected operation fields. It never scans business data.
- `METADATA_GUARDRAIL_RESULTS` supplies stored result counts and counts where `can_continue` is false. Spark groups them by execution workspace and Run ID **before** a left join. Three recorded results for a Run still produce one dashboard row. These counts can include retries. Use the notebook widget for verified rules against exact Contract versions.

The window covers 1–90 calendar days using Run start time in the configured audit timezone. The newest metadata commit wins, with Run ID breaking ties. Incomplete Runs count as failing. A pipeline is unique within its execution workspace. Byte totals use each pipeline’s latest successful completed Run only when both measurements exist. A measured zero counts. Missing bytes stay unavailable even if an older Run had measurements.

## Explore the files offline

Open `dashboard.html` in a browser with JavaScript enabled. Choose a workspace or day, search for a pipeline or table, then select a pipeline to compare Run durations. Select a commit time to see that Run’s operations. Reset returns to the full exported period. The embedded data needs no network connection, Fabric session, OAuth flow or web server.

The HTML embeds the same JSON as `data.json`. CSV repeats the generation details on each Run row, uses blank cells for nulls and stores the ordered operations array as compact JSON with sorted keys. Formula-like text gets a leading apostrophe for spreadsheet safety. Empty scopes produce an empty dashboard, an empty JSON row list and a header-only CSV.

The snapshot fits in driver and browser memory only for modest volumes. Select a shorter period for larger estates. Each export reuses one materialized result, but the two source tables have no shared transaction. Schedule after Run finalization for a consistent reporting boundary. Use [the notebook widget](api/reference/widget_operations_dashboard.md) for live navigation, Contract verification, classification, profiles and saved samples.

## Keep workspace exports separate

!!! warning "Keep the entire Lakehouse output root private"
    Anyone with a file can inspect its full contents, including the embedded JSON. Browser filters only change the view. Folder names grant no permissions. Restrict Lakehouse access separately and review the workspace mapping and destination permissions before distribution.

- A missing or empty mapping, duplicate destinations or workspace IDs ignoring case, and unsafe paths stop publication. Use 1–128 ASCII letters, digits, underscores or hyphens per component, beginning with a letter or digit. Only the root may contain slash-separated components. Reserve `Files`, `internal` and `audiences` for the layout.
- Each audience receives only exact execution workspace matches. Missing or unmapped IDs stay internal. A mapped workspace without eligible Runs still gets an empty set.
- The generator excludes the whole Run from audiences when audit or physical workspace identifiers conflict, a source reference cannot be matched to a local Read, or a linked Guardrail Result lacks local asset ownership. It checks operation, lineage and profiling references, including operations that never started. A shared-source pipeline can therefore appear only in the internal view.
- Raw journals, rule payloads, samples and connection details stay out of the files. Treat names, IDs and failure codes as sensitive metadata. The publisher must trust the accuracy and content of recorded labels.

## Validate in Microsoft Fabric

1. In a test workspace, configure a Metadata Lakehouse distinct from the notebook default. Confirm both reads and all writes resolve there.
2. Include two workspaces with the same pipeline ID, reruns, a missing byte measurement, a mixed-workspace Run and an unmapped workspace. Compare the internal totals to the widget for the same dates.
3. Check counts, generation IDs and Run IDs across all three files. Inspect the embedded HTML data for foreign workspace markers. Open a downloaded copy offline and exercise search, day selection and Run history.
4. Repeat with a denied write or rename in a test root. Verify the call reports errors, earlier generations remain intact and consumers see no partial generation. Confirm OneLake directory rename behavior and cleanup under the intended identity.
5. Test access with separate publisher and recipient accounts. Verify recipients cannot browse the private root or other audiences’ files.

## Distribute in a future pipeline

A future Fabric Data Pipeline could run the notebook, stop on errors, then use authenticated distribution to copy only each approved audience’s JSON, CSV and HTML to its access-controlled SharePoint or Dropbox folder. Verify connector support and permissions for each destination before selecting a transfer mechanism. Fabric Copy activity support is unconfirmed. Pipeline orchestration and external publication remain future work.

See the [generator reference](api/reference/generate_operations_dashboard.md) for the Python contract.
