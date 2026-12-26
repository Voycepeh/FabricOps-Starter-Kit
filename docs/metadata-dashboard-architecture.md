# FabricOps Metadata Dashboard Architecture

Call `generate_operations_dashboard()` in a Fabric notebook to publish a combined dashboard and one per eligible execution workspace ID. Each folder contains offline Operations and Pipeline views, JSON and CSV. This Preview replaces the notebook dashboard widget.

This Preview illustrates a reporting pattern specific to FabricOps. The Python package owns the Run metrics, workspace checks and HTML layout. It provides no general dashboard framework or runtime access control.

| Part | Responsibility | Result |
| --- | --- | --- |
| Assemble metadata | Spark reads the configured Metadata Lakehouse and combines records at Run level. | One combined dataset with execution workspace IDs |
| Generate the dashboard | Python renders an embedded snapshot with inline styles and JavaScript. | A locally openable dashboard with matching JSON and CSV |
| Split by one column | Python groups eligible Runs **before** rendering the files. | One set of files per distinct eligible value |

## Generate a snapshot

Install a build containing this Preview and configure the Metadata store in `00_env_config`. Run this example in a Fabric notebook with an active Spark session. In `01_governance`, setup has already run. Set `EXPORT_DASHBOARD = True` in section 9 to enable the optional export.

```python
from fabricops_kit import generate_operations_dashboard, setup_notebook

setup_notebook()
result = generate_operations_dashboard()
print(result["generation_id"])
```

### Choose one split column

| Call | Files produced in one generation |
| --- | --- |
| `generate_operations_dashboard()` | Combined plus one per eligible `workspace_id`. The dashboard displays workspace names. |
| `generate_operations_dashboard(split_by="workspace")` | Combined plus one per distinct recorded workspace name. Equal names group together, even across IDs. |
| `generate_operations_dashboard(split_by="execution_mode")` | Combined plus a group for each eligible mode present, such as governed and ungoverned. |
| `generate_operations_dashboard(split_by=None)` | Combined only. |

For example, if the workspace names are Faculty A through Faculty E, splitting by `workspace` creates **six dashboards**. Repeated occurrences of Faculty A contribute to the same dashboard. Prefer the default ID for stable routing when names change or repeat.

Choose a single scalar column in the exported Run dataset. Nested `operations` and `source_drift`, lists of columns and expressions are unsupported. Choose a column with few distinct values, since every group writes three files. For a composite or hierarchy, prepare a single grouping column upstream. The current generator uses a fixed Run projection. A custom field such as `faculty` would need to be included in that projection before it can be selected. The generator does not consult a role or membership table.

The default destination is `dashboards/operations` under the private Metadata Lakehouse’s `Files` area. Override `store` with a configured Lakehouse key, `relative_path` with a dedicated directory, and `days` with 1–90 calendar days including today (default 90). The optional `context` takes a runtime dictionary. Normal calls use the mapping registered by setup. Passing the setup result itself is invalid.

Invalid arguments raise `ValueError`. Setup, metadata and publication failures raise `RuntimeError` and stop the notebook. Only a successful call returns a generation ID and `outputs`, keyed by relative folder with `split_value`, `row_count` and file `paths`. The combined output has a null split value. Each invocation creates a new generation. The publisher needs Metadata read access and permission to create, read, rename and clean up staged files in the destination.

```text
Files/dashboards/operations/<generation_id>/
    all/                            dashboard.html  data.json  data.csv
    by/workspace_id/workspace-a/    dashboard.html  data.json  data.csv
    by/workspace_id/workspace-b/    dashboard.html  data.json  data.csv
```

The default layout above uses example IDs. For other columns, use the returned paths. The generator keeps simple IDs as folder names and adds a deterministic suffix to labels containing spaces or other unsupported characters. Distinct values that would collide on a case-insensitive filesystem stop publication.

The generator reads back each staged file in the Spark JVM and compares its SHA-256 digest with the original bytes before renaming the entire staging directory. Only the digest travels back to Python. It refuses an existing generation. Consume only paths returned by a successful call. An interrupted job can leave a private staging directory. Check for active writers before cleaning up abandoned stages or expired generations.

## Assemble one row per Run

Spark reads only the configured Metadata Lakehouse through FabricOps I/O. The output store can be different. The generator never reads business data.

- [METADATA_PIPELINE_RUN](reference/metadata.md) supplies governed and ungoverned Runs. The window uses Run start in the audit timezone. Metadata commit time descending, nulls last, then Run ID descending determines latest. Duplicate Run IDs stop generation.
- `METADATA_GUARDRAIL_RESULTS` is restricted to selected Run IDs. A bound result can have a null execution workspace. Its audit workspace and any recorded execution workspace must agree with the Run. Physical asset identity and operation key resolve the role. Older results without keys require an unambiguous match. The latest commit and then result ID win for each verified rule revision. The consolidated Source Drift decision is separate from Contract checks. Per-source diagnostics never add to counts.
- `METADATA_DATA_CONTRACT` supplies the exact frozen version identified by the operation, asset and payload digest. Only matching rule revisions and approved descriptions and classifications can appear. Missing evidence never counts as a pass. A check can allow continuation with violations. Counts across checks can describe the same rows.
- `METADATA_DATA_PROFILED` supplies selected column metrics for the same Run, physical asset, role and persisted standard profiling snapshot, committed by the Run metadata timestamp. Missing or future measurements stay unavailable. Sample capture status comes from the journal. Portable exports omit sample rows, AI assessments, frequency values, minimums and maximums.

## Explore the files offline

Open `dashboard.html` locally with JavaScript enabled. It needs no network connection or Fabric session. The overview counts unique workspace and pipeline pairs. Size uses each pipeline’s latest completed success for the period or day, requiring both byte measurements with provenance. A measured zero counts. An older measurement never substitutes for a missing one. Selecting a day shows health for the latest eligible attempt, including incomplete Runs. Split results describe only the eligible history in the file.

Use Quick jump or select a pipeline. Duration shows actual Run elapsed time. Volume separates Read rows, Write inputs, committed changes and measured bytes by operation and mode. Stage time groups exclusive phases within the operation boundary. Supporting work includes recorded parent self time. Operation timing describes recorded activity, not Spark engine utilisation. Operations can overlap or omit time. A failed Run can have a published target. Inspect publication status and stages before deciding how to recover.

Choose a historical Run and open a table or file for Guardrails, Classification, Data profile and Sample. Back to pipeline keeps the selected Run. Latest returns to the latest available Run.

The HTML embeds the same JSON as `data.json`. CSV repeats the generation details on each Run row, uses blank cells for nulls and stores the nested operation and Source Drift evidence as compact JSON with sorted keys. Formula-like text gets a leading apostrophe for spreadsheet safety. Empty scopes produce an empty dashboard, an empty JSON row list and a header-only CSV.

The snapshot fits in driver and browser memory only for modest volumes. Select a shorter period for larger estates. Each export reuses one materialized result, but the source tables have no shared transaction. Schedule after Run finalization for a consistent reporting boundary. Each journal, Contract or result JSON field is limited to 2 MiB before collection. Allow driver memory for selected Runs, matching records and serialized files. The generator sorts Run IDs on the driver and releases decoded journals as it builds the output rows. The browser holds the full scoped snapshot in memory.

## Review split files before distribution

!!! warning "Keep the entire Lakehouse output root private"
    Anyone with a file can inspect its full contents, including the embedded JSON. Splitting groups rows and grants no permissions. A split by a shared value can include multiple workspaces. Authorize each destination separately and never distribute `all/` as a workspace export.

- For `relative_path`, use slash-separated components of 1–128 ASCII letters, digits, underscores or hyphens, starting with a letter or digit. Reserve `Files`, `all` and `by` for the layout.
- The combined output includes every selected Run, even when the group value is missing or the Run spans workspaces. Nulls and empty labels create no group. With no eligible values, only `all/` is published.
- A Run stays in the combined output alone if audit or physical workspace identifiers conflict, a source cannot be matched to a local Read, or a linked result or profile has ambiguous ownership. Checks cover operations, lineage and profiling references, including operations that never started.
- Raw journals, rule payloads, samples and connection details stay out of the files. Treat names, IDs and failure codes as sensitive metadata. The publisher must trust the accuracy and content of recorded labels.

## Validate in Microsoft Fabric

1. In a test workspace, configure a Metadata Lakehouse distinct from the notebook default. Confirm all metadata reads and default writes resolve there.
2. Include two workspaces with the same pipeline ID, reruns, a missing byte measurement, a mixed-workspace Run and a missing workspace ID. Reconcile the combined totals against the source records for the same dates.
3. Check counts, generation IDs and Run IDs across all three files. Inspect the embedded HTML data for foreign workspace markers. Open a downloaded copy offline and exercise search, day selection and Run history.
4. Repeat with a denied write or rename in a test root. Verify the call raises, earlier generations remain intact and consumers see no partial generation. Confirm OneLake directory rename behavior and cleanup under the intended identity.
5. Test access with separate publisher and recipient accounts. Verify recipients cannot browse the private root or other groups’ files.

## Optional SharePoint delivery in Fabric

FabricOps finishes when it publishes the verified files to the configured Lakehouse. If you need SharePoint delivery, create and manage a Data Pipeline in your Fabric workspace. The steps below use the Fabric UI. FabricOps does not deploy a pipeline, handle SharePoint credentials or schedule runs.

### Set up the connection

1. In Fabric, open **Manage connections and gateways** and create a [SharePoint Online File (Preview)](https://learn.microsoft.com/en-us/fabric/data-factory/connector-sharepoint-online-file-overview) connection for the site. Select **Organizational account** and sign in with your work account. Signing in to Fabric alone does not authorize SharePoint writes. This approach needs no custom Graph app or secrets in the notebook.
2. Precreate a separate folder for each audience. Use the destination browser to confirm the paths relative to the connection. Check that the connection account can create and replace HTML, CSV and JSON files and that recipients can access only their own folder. Review inherited permissions.
3. Give the pipeline runner access to the connection, notebook, Environment and Lakehouse. The notebook needs the Metadata and publication permissions described above. The Copy activities need read access to the published files. Keep the whole Lakehouse output root private.

### Pass the generation ID to the pipeline

Create a dedicated Fabric notebook in the workspace with `00_env_config` and attach the Environment containing the generator. Use the [snapshot example](#generate-a-snapshot) with the default `split_by="workspace_id"`. Replace the final print with this line in a separate last cell.

```python
notebookutils.notebook.exit(result["generation_id"])
```

Let generation errors fail the notebook. In a new Data Pipeline, add a [Notebook activity](https://learn.microsoft.com/en-us/fabric/data-factory/notebook-activity) named **Generate dashboard** and select that notebook. A successful run returns the ID in `@activity('Generate dashboard').output.result.exitValue`. Using this ID prevents a run from picking up another run’s snapshot.

### Copy each audience’s three files

Add a sequential **ForEach** activity on the notebook’s **On success** path. Configure **Items** with only the workspace IDs approved for delivery. Replace these example IDs and destinations with your own. Keep this routing list in Fabric and limit who can edit it. Newly generated groups need explicit approval before distribution.

```text
@json('[{"workspace_id":"workspace-a","destination":"Shared Documents/Reports/Finance"},{"workspace_id":"workspace-b","destination":"Shared Documents/Reports/Logistics"}]')
```

Inside the loop, add three [Copy activities](https://learn.microsoft.com/en-us/fabric/data-factory/connector-sharepoint-online-file-copy-activity). Connect them with **On success** in the order `data.csv` → `data.json` → `dashboard.html`. Use the same explicit filename at both ends of each copy.

| Setting | Source | Destination |
| --- | --- | --- |
| Connection | Lakehouse selected by `store`, under **Files** | SharePoint Online File connection |
| Format | Binary | Binary |
| Folder | Use the expression below | `@item().destination` |
| File name | One of the three names above | Same name |

For the default `relative_path`, set the source folder to the following expression. If you change the generator's root, update the prefix in all three copies. Never use recursive copying or a wildcard over the generation root. That would risk distributing the private `all/` files.

```text
@concat('dashboards/operations/', activity('Generate dashboard').output.result.exitValue, '/by/workspace_id/', item().workspace_id)
```

For example, the Finance HTML moves from `Files/dashboards/operations/<generation_id>/by/workspace_id/workspace-a/dashboard.html` to `Shared Documents/Reports/Finance/dashboard.html`. Only the Lakehouse path contains the generation ID.

### Test and schedule

[Run the pipeline in Fabric](https://learn.microsoft.com/en-us/fabric/data-factory/pipeline-runs) twice in a restricted test location. Verify that the Preview connector is available, that the second run replaces the same three files per audience and that each recipient sees only their approved data. If SharePoint restricts JavaScript previews, download the HTML and open it locally.

**SharePoint updates are file by file.** A failure can leave different generations in the same folder. Check the failed activity, resolve the cause and rerun the pipeline. Verify matching generation IDs before relying on the set. A full rerun creates a fresh generation.

After validation, run manually or schedule the pipeline after metadata finalization. Avoid overlapping runs against the same destination. Renew the SharePoint connection if required by tenant policy.

See the [generator reference](api/reference/generate_operations_dashboard.md) for the Python contract.
