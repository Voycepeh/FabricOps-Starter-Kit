# FabricOps Metadata Dashboard Architecture

Call `generate_operations_dashboard()` in a Fabric notebook to publish offline Operations and Pipeline views, JSON and CSV for each approved workspace. This Preview replaces the notebook dashboard widget.

This Preview illustrates a reporting pattern specific to FabricOps. The Python package owns the Run metrics, workspace checks and HTML layout. It provides no general dashboard framework or runtime access control.

| Part | Responsibility | Result |
| --- | --- | --- |
| Assemble metadata | Spark reads the configured Metadata Lakehouse and combines records at Run level. | One internal dataset with execution workspace IDs |
| Generate the dashboard | Python renders an embedded snapshot with inline styles and JavaScript. | A locally openable dashboard with matching JSON and CSV |
| Separate audiences | Python selects eligible Runs **before** rendering each workspace’s files. | An independent set of files per approved mapping |

## Generate a snapshot

Install a build containing this Preview and configure the Metadata store in `00_env_config`. Run this example in a Fabric notebook with an active Spark session. Replace the example keys with exact execution workspace IDs from your approved mapping. The optional export cell in `01_governance` uses its existing setup context and skips publication until you supply a mapping.

```python
from fabricops_kit import generate_operations_dashboard, setup_notebook

context = setup_notebook()
result = generate_operations_dashboard(
    audiences={"workspace-a": "finance", "workspace-b": "logistics"},
    relative_path="dashboards/operations",
    store="Metadata",
    context=context,
    days=7,
)
if result["errors"]:
    raise RuntimeError(result["errors"])

print(result["generation_id"])
for folder, output in result["outputs"].items():
    print(folder, output["row_count"], output["paths"]["dashboard.html"])
```

The `store` argument selects a configured Lakehouse key. It defaults to `Metadata`. The `relative_path` starts below that Lakehouse’s `Files` area. Changing the output store leaves both source reads on Metadata. Only use a private destination because it will contain the central dataset. The publisher needs read access to both source tables and permission to create, read, rename and clean up staged files. Each invocation writes a new generation.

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
- `METADATA_GUARDRAIL_RESULTS` supplies stored result counts and counts where `can_continue` is false. Spark groups them by execution workspace and Run ID **before** a left join. Three recorded results for a Run still produce one dashboard row. These counts can include retries. The generator does not verify rules against exact Contract versions.

The window covers 1–90 calendar days using Run start time in the configured audit timezone. The newest metadata commit wins, with Run ID breaking ties. Incomplete Runs count as failing. A pipeline is unique within its execution workspace. Byte totals use each pipeline’s latest successful completed Run only when both measurements exist. A measured zero counts. Missing bytes stay unavailable even if an older Run had measurements.

## Explore the files offline

Open `dashboard.html` in a browser with JavaScript enabled. Choose a workspace or day, search for a pipeline or table, then select a pipeline to compare Run durations. Select a commit time to see that Run’s operations. Reset returns to the full exported period. The embedded data needs no network connection, Fabric session, OAuth flow or web server.

The HTML embeds the same JSON as `data.json`. CSV repeats the generation details on each Run row, uses blank cells for nulls and stores the ordered operations array as compact JSON with sorted keys. Formula-like text gets a leading apostrophe for spreadsheet safety. Empty scopes produce an empty dashboard, an empty JSON row list and a header-only CSV.

The snapshot fits in driver and browser memory only for modest volumes. Select a shorter period for larger estates. Each export reuses one materialized result, but the two source tables have no shared transaction. Schedule after Run finalization for a consistent reporting boundary. The export omits the former widget’s detailed Contract, classification, profile and saved sample views.

## Keep workspace exports separate

!!! warning "Keep the entire Lakehouse output root private"
    Anyone with a file can inspect its full contents, including the embedded JSON. Browser filters only change the view. Folder names grant no permissions. Restrict Lakehouse access separately and review the workspace mapping and destination permissions before distribution.

- A missing or empty mapping, duplicate destinations or workspace IDs ignoring case, and unsafe paths stop publication. Use 1–128 ASCII letters, digits, underscores or hyphens per component, beginning with a letter or digit. Only the root may contain slash-separated components. Reserve `Files`, `internal` and `audiences` for the layout.
- Each audience receives only exact execution workspace matches. Missing or unmapped IDs stay internal. A mapped workspace without eligible Runs still gets an empty set.
- The generator excludes the whole Run from audiences when audit or physical workspace identifiers conflict, a source reference cannot be matched to a local Read, or a linked Guardrail Result lacks local asset ownership. It checks operation, lineage and profiling references, including operations that never started. A shared-source pipeline can therefore appear only in the internal view.
- Raw journals, rule payloads, samples and connection details stay out of the files. Treat names, IDs and failure codes as sensitive metadata. The publisher must trust the accuracy and content of recorded labels.

## Validate in Microsoft Fabric

1. In a test workspace, configure a Metadata Lakehouse distinct from the notebook default. Confirm both reads and all writes resolve there.
2. Include two workspaces with the same pipeline ID, reruns, a missing byte measurement, a mixed-workspace Run and an unmapped workspace. Reconcile the internal totals against the source records for the same dates.
3. Check counts, generation IDs and Run IDs across all three files. Inspect the embedded HTML data for foreign workspace markers. Open a downloaded copy offline and exercise search, day selection and Run history.
4. Repeat with a denied write or rename in a test root. Verify the call reports errors, earlier generations remain intact and consumers see no partial generation. Confirm OneLake directory rename behavior and cleanup under the intended identity.
5. Test access with separate publisher and recipient accounts. Verify recipients cannot browse the private root or other audiences’ files.

## Trigger generation and delivery in Fabric

FabricOps finishes when the verified generation is in Lakehouse Files. A separate Fabric Data Pipeline can orchestrate both steps. The package does not install a pipeline, manage external credentials or upload files.

1. Put the setup and generation example in a dedicated notebook. Keep the error check so a failed export fails the notebook. For a pipeline run, replace the print statements with `notebookutils.notebook.exit(result["generation_id"])` in a final cell. Only the ID needs to leave the notebook.
2. Add a [Notebook activity](https://learn.microsoft.com/en-us/fabric/data-factory/notebook-activity). Connect the distribution step using **On success**. Use the returned generation ID and an approved mapping to select exactly the three files in each `audiences/<folder>` directory. Never copy the generation root. Retry delivery against the same generation.
3. [Run the pipeline in Fabric](https://learn.microsoft.com/en-us/fabric/data-factory/pipeline-runs) manually, on a schedule, or from an upstream event. Keep triggers away from generated files to prevent repeated runs. Another authorized Fabric notebook can also [start a pipeline job through the Fabric REST API](https://learn.microsoft.com/en-us/fabric/data-factory/pipeline-rest-api-capabilities).

| Destination | Delivery option to validate |
| --- | --- |
| SharePoint | Microsoft documents [SharePoint Online File (Preview)](https://learn.microsoft.com/en-us/fabric/data-factory/connector-sharepoint-online-file-copy-activity) as a Copy activity destination with binary format support. Check tenant availability, file policies and folder permissions. Preserve file names and bytes. |
| Dropbox | Use an authenticated delivery notebook or service that calls the Dropbox API. Verify upload permissions and retries before enabling the pipeline. Native Copy destination support remains unconfirmed. |

Download the HTML to open it locally if the destination blocks JavaScript previews. Test each destination with a recipient identity before scheduling delivery.

See the [generator reference](api/reference/generate_operations_dashboard.md) for the Python contract.
