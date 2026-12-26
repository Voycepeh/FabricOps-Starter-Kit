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

setup_notebook()
approved_workspaces = {"workspace-a": "finance", "workspace-b": "logistics"}
result = generate_operations_dashboard(audiences=approved_workspaces)
print(result["generation_id"])
```

The default destination is `dashboards/operations` under the private Metadata Lakehouse’s `Files` area. Override `store` with a configured Lakehouse key, `relative_path` with a dedicated directory, and `days` with 1–90 calendar days including today (default 7). The optional `context` takes a runtime dictionary. Normal calls use the mapping registered by setup. Passing the setup result itself is invalid.

Invalid arguments raise `ValueError`. Setup, metadata and publication failures raise `RuntimeError` and stop the notebook. Only a successful call returns a generation ID and `outputs`, keyed by relative folder with `row_count` and file `paths`. Each invocation creates a new generation. The publisher needs Metadata read access and permission to create, read, rename and clean up staged files in the destination.

```text
Files/dashboards/operations/<generation_id>/
    internal/              dashboard.html  data.json  data.csv
    audiences/finance/     dashboard.html  data.json  data.csv
    audiences/logistics/   dashboard.html  data.json  data.csv
```

The generator reads back each staged file and checks its bytes before renaming the entire staging directory. It refuses an existing generation. Consume only paths returned by a successful call. An interrupted job can leave a private staging directory. Check for active writers before cleaning up abandoned stages or expired generations.

## Assemble one row per Run

Spark reads only the configured Metadata Lakehouse through FabricOps I/O. The output store can be different. The generator never reads business data.

- [METADATA_PIPELINE_RUN](reference/metadata.md) supplies governed and ungoverned Runs. The window uses Run start in the audit timezone. Metadata commit time descending, nulls last, then Run ID descending determines latest. Duplicate Run IDs stop generation.
- `METADATA_GUARDRAIL_RESULTS` is restricted to selected Run IDs. A bound result can have a null execution workspace. Its audit workspace and any recorded execution workspace must agree with the Run. Physical asset identity and operation key resolve the role. Older results without keys require an unambiguous match. The latest commit and then result ID win for each verified rule revision. The consolidated Source Drift decision is separate from Contract checks. Per-source diagnostics never add to counts.
- `METADATA_DATA_CONTRACT` supplies the exact frozen version identified by the operation, asset and payload digest. Only matching rule revisions and approved descriptions and classifications can appear. Missing evidence never counts as a pass. A check can allow continuation with violations. Counts across checks can describe the same rows.
- `METADATA_DATA_PROFILED` supplies selected column metrics for the same Run, physical asset, role and persisted standard profiling snapshot, committed by the Run metadata timestamp. Missing or future measurements stay unavailable. Sample capture status comes from the journal. Portable exports omit sample rows, AI assessments, frequency values, minimums and maximums.

## Explore the files offline

Open `dashboard.html` locally with JavaScript enabled. It needs no network connection or Fabric session. The overview counts unique workspace and pipeline pairs. Size uses each pipeline’s latest completed success for the period or day, requiring both byte measurements with provenance. A measured zero counts. An older measurement never substitutes for a missing one. Selecting a day shows health for the latest eligible attempt, including incomplete Runs. Audience results describe only the eligible history in the file.

Use Quick jump or select a pipeline. Duration shows actual Run elapsed time. Volume separates Read rows, Write inputs, committed changes and measured bytes by operation and mode. Stage time groups exclusive phases within the operation boundary. Supporting work includes recorded parent self time. Operation timing describes recorded activity, not Spark engine utilisation. Operations can overlap or omit time. A failed Run can have a published target. Inspect publication status and stages before deciding how to recover.

Choose a historical Run and open a table or file for Guardrails, Classification, Data profile and Sample. Back to pipeline keeps the selected Run. Latest returns to the latest available Run.

The HTML embeds the same JSON as `data.json`. CSV repeats the generation details on each Run row, uses blank cells for nulls and stores the nested operation and Source Drift evidence as compact JSON with sorted keys. Formula-like text gets a leading apostrophe for spreadsheet safety. Empty scopes produce an empty dashboard, an empty JSON row list and a header-only CSV.

The snapshot fits in driver and browser memory only for modest volumes. Select a shorter period for larger estates. Each export reuses one materialized result, but the source tables have no shared transaction. Schedule after Run finalization for a consistent reporting boundary. Each journal, Contract or result JSON field is limited to 2 MiB before collection. Allow driver memory for selected Runs, matching evidence and serialized files, including readback. The browser holds the full scoped snapshot in memory.

## Keep workspace exports separate

!!! warning "Keep the entire Lakehouse output root private"
    Anyone with a file can inspect its full contents, including the embedded JSON. Browser filters only change the view. Folder names grant no permissions. Restrict Lakehouse access separately and review the workspace mapping and destination permissions before distribution.

- A missing or empty mapping, duplicate destinations or workspace IDs ignoring case, and unsafe paths stop publication. Use 1–128 ASCII letters, digits, underscores or hyphens per component, beginning with a letter or digit. Only the root may contain slash-separated components. Reserve `Files`, `internal` and `audiences` for the layout.
- Each audience receives only exact execution workspace matches. Missing or unmapped IDs stay internal. A mapped workspace without eligible Runs still gets an empty set.
- The generator excludes the whole Run from audiences when audit or physical workspace identifiers conflict, a source reference cannot be matched to a local Read, or a linked result or profile has ambiguous ownership. It checks operation, lineage and profiling references, including operations that never started. A shared-source pipeline can therefore appear only in the internal view.
- Raw journals, rule payloads, samples and connection details stay out of the files. Treat names, IDs and failure codes as sensitive metadata. The publisher must trust the accuracy and content of recorded labels.

## Validate in Microsoft Fabric

1. In a test workspace, configure a Metadata Lakehouse distinct from the notebook default. Confirm all metadata reads and default writes resolve there.
2. Include two workspaces with the same pipeline ID, reruns, a missing byte measurement, a mixed-workspace Run and an unmapped workspace. Reconcile the internal totals against the source records for the same dates.
3. Check counts, generation IDs and Run IDs across all three files. Inspect the embedded HTML data for foreign workspace markers. Open a downloaded copy offline and exercise search, day selection and Run history.
4. Repeat with a denied write or rename in a test root. Verify the call raises, earlier generations remain intact and consumers see no partial generation. Confirm OneLake directory rename behavior and cleanup under the intended identity.
5. Test access with separate publisher and recipient accounts. Verify recipients cannot browse the private root or other audiences’ files.

## Trigger generation and delivery in Fabric

FabricOps finishes when the verified generation is in Lakehouse Files. A separate Fabric Data Pipeline can orchestrate both steps. The package does not install a pipeline, manage external credentials or upload files.

1. Put the setup and generation example in a dedicated notebook. Let generation exceptions fail the activity. For a pipeline run, replace the print statement with `notebookutils.notebook.exit(result["generation_id"])` in a final cell. Only the ID needs to leave the notebook.
2. Add a [Notebook activity](https://learn.microsoft.com/en-us/fabric/data-factory/notebook-activity). Connect the distribution step using **On success**. Use the returned generation ID and an approved mapping to select exactly the three files in each `audiences/<folder>` directory. Never copy the generation root. Retry delivery against the same generation.
3. [Run the pipeline in Fabric](https://learn.microsoft.com/en-us/fabric/data-factory/pipeline-runs) manually, on a schedule, or from an upstream event. Keep triggers away from generated files to prevent repeated runs. Another authorized Fabric notebook can also [start a pipeline job through the Fabric REST API](https://learn.microsoft.com/en-us/fabric/data-factory/pipeline-rest-api-capabilities).

| Destination | Delivery option to validate |
| --- | --- |
| SharePoint | Microsoft documents [SharePoint Online File (Preview)](https://learn.microsoft.com/en-us/fabric/data-factory/connector-sharepoint-online-file-copy-activity) as a Copy activity destination with binary format support. Check tenant availability, file policies and folder permissions. Preserve file names and bytes. |
| Dropbox | Use an authenticated delivery notebook or service that calls the Dropbox API. Verify upload permissions and retries before enabling the pipeline. Native Copy destination support remains unconfirmed. |

Download the HTML to open it locally if the destination blocks JavaScript previews. Test each destination with a recipient identity before scheduling delivery.

See the [generator reference](api/reference/generate_operations_dashboard.md) for the Python contract.
