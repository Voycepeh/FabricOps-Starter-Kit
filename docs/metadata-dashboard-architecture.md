# Engineering Dashboard

Use the offline Engineering Dashboard to investigate a pipeline run and trace its effects on tables. This feature is in Preview. Anyone with the HTML file can access the entire embedded snapshot.

[![Billing merge pipeline with a failed run and earlier attempts](assets/product/pipeline.png)](assets/product/pipeline.png){ .fo-screenshot }

In this example, the latest Billing merge run failed. Open **Run history** to compare attempts.

For the notebook that produces these run records, see [Build and configure a pipeline](engineering/pipeline-lifecycle.md). [Profiling and run evidence](engineering/observability.md) explains the metadata captured at each operation.

## Investigate a pipeline

1. Select the workspace and day. Start with a failing pipeline and check whether the latest attempt completed.
2. Open **Pipeline** and compare elapsed time, rows and measured bytes for comparable modes. A missing measurement is different from zero.
3. Select the Run and open **Table details**. Compare Guardrails and Classification against the Contract used for that operation. A failed Run can still have published a target.

To check who owns the table or which permissions were observed, open the [Governance Dashboard](governance-dashboard.md).

## Generate a snapshot

Install a build containing this Preview and configure the Metadata store in `00_env_config`. Run this example in a Fabric notebook with an active Spark session. In `01_governance`, setup has already run. Set `EXPORT_DASHBOARD = True` in section 9 to enable the optional export.

```python
from fabricops_kit import generate_operations_dashboard, setup_notebook

setup_notebook()
result = generate_operations_dashboard()
print(result["outputs"]["all"]["paths"]["dashboard.html"])
```

### Choose one split column

| Call | Files produced in one generation |
| --- | --- |
| `generate_operations_dashboard()` | One combined HTML file. |
| `generate_operations_dashboard(split_by="workspace")` | Combined plus one per distinct recorded workspace name. Equal names group together, even across IDs. |
| `generate_operations_dashboard(split_by="execution_mode")` | Combined plus a group for each eligible mode present, such as governed and ungoverned. |
| `generate_operations_dashboard(split_by="workspace_id")` | Combined plus one folder per eligible workspace ID. |
| `generate_operations_dashboard(export_csv=True, export_json=True)` | Combined HTML plus separate CSV and JSON files. Either option works independently. |

For example, if the workspace names are Faculty A through Faculty E, splitting by `workspace` creates **six dashboards**. Repeated occurrences of Faculty A contribute to the same dashboard. Prefer `workspace_id` for stable routing when names change or repeat.

Choose a single scalar column in the exported Run dataset. Nested `operations` and `source_drift`, lists of columns and expressions are unsupported. Choose a column with few distinct values, since each group writes its own files. For a composite or hierarchy, prepare a single grouping column upstream. The current generator uses a fixed Run projection. A custom field such as `faculty` would need to be included in that projection before it can be selected. The generator does not consult a role or membership table.

??? info "Output paths, reruns and verification"

    The default destination is `dashboards` under the private Metadata Lakehouse’s `Files` area. Override `store` with a configured Lakehouse key, `relative_path` with a dedicated directory, and `days` with 1–90 calendar days including today (default 90). The optional `context` takes a runtime dictionary. Normal calls use the mapping registered by setup. Passing the setup result itself is invalid.

    Invalid arguments raise `ValueError`. Setup, metadata and publication failures raise `RuntimeError` and stop the notebook. The returned `outputs` maps `all` and each split folder to `split_value`, `row_count` and `paths`. The path keys are `dashboard.html` and, when requested, `data.csv` and `data.json`. The generation ID identifies matching files in metadata.

    For example, a seven-day export ending on 7 January with `split_by="workspace_id"` creates this layout for one eligible workspace.

    ```text
    Files/dashboards/
        fabricops_dashboard_2026-01-01_2026-01-07.html
        workspace_id-workspace-a/
            fabricops_dashboard_2026-01-01_2026-01-07.html
    ```

    Optional files use the same date suffix, for example `fabricops_dashboard_2026-01-01_2026-01-07.csv`. Split folders include the column and a safe value. Unsupported characters trigger a deterministic suffix. Case-insensitive collisions within a split stop publication.

    A rerun replaces only the requested files for that inclusive date range. Other dates, omitted formats and groups absent from this run remain on disk. Only distribute paths returned by this invocation. The publisher needs Metadata read access and create, read, rename and delete permissions in the output directory.

    The generator verifies staged files by SHA-256 in the Spark JVM before replacing files individually under a date-range lock. It attempts to restore previous files after failure. Schedule readers after successful publication. If a job stops abruptly, check for active writers and recover any backups in `.staging-*` before clearing abandoned staging directories or `.publishing-*` locks.

## Explore the files offline

[![Engineering Dashboard with sample run volumes for the Reporting workspace](assets/product/engineering.png)](assets/product/engineering.png){ .fo-screenshot }

Open the dated HTML file with JavaScript enabled. You can work offline.

| To check | Select |
| --- | --- |
| Daily status | A date. Only the latest eligible attempt for each pipeline determines its status, including incomplete runs. |
| Publication | A Read or Write in **Run history**. Check whether the target changed before retrying. |
| Counts and timing | **Run performance**. Compare operations with the same mode. |
| A previous run | **Back to pipeline** keeps your selection. **Latest** resets it. |

??? info "Interpret elapsed time, stage time and volume"

    The overview counts unique workspace and pipeline pairs. Each direction uses the latest successful Run and requires a complete measurement. Daily size buckets require both measurements. Zero counts as measured. Missing values stay missing. Split files show only their own history.

    Duration shows actual Run elapsed time. Volume separates Read rows, Write inputs, committed changes and measured bytes by operation and mode. Stage time groups exclusive phases within the operation boundary. Supporting work includes recorded parent self time. Operation timing describes recorded activity, not Spark engine utilisation. Operations can overlap or omit time. A failed Run can have a published target. Inspect publication status and stages before deciding how to recover.

??? info "HTML, CSV and JSON contents"

    The HTML embeds the same JSON as the optional JSON file. CSV repeats the generation details on each Run row, uses blank cells for nulls and stores the nested operation and Source Drift evidence as compact JSON with sorted keys. Formula-like text gets a leading apostrophe for spreadsheet safety. Empty scopes produce an empty dashboard, an empty JSON row list and a header-only CSV.

??? info "Plan for snapshot size and export timing"

    The snapshot fits in driver and browser memory only for modest volumes. Select a shorter period for larger estates. Each export reuses one materialized result, but the source tables have no shared transaction. Schedule after Run finalization for a consistent reporting boundary. Each journal, Contract or result JSON field is limited to 2 MiB before collection. Allow driver memory for selected Runs, matching records and serialized files. The generator sorts Run IDs on the driver and releases decoded journals as it builds the output rows. The browser holds the full scoped snapshot in memory.

## Review split files before distribution

Check the **Sample** tab before sharing. Only eligible public columns from a matching sample and verified active Contract can be shown. Protected and undecided values stay masked. Missing classifications can trigger a Fabric AI request during export using profile metadata, without sample values. Suggestions cannot release values.

!!! warning "Keep the entire Lakehouse output root private"
    Anyone with a file can inspect its full contents, including the embedded JSON. Splitting groups rows and grants no permissions. A split by a shared value can include multiple workspaces. Authorize each destination separately and never distribute the combined file as a workspace export.

- For `relative_path`, use slash-separated components of 1–128 ASCII letters, digits, underscores or hyphens, starting with a letter or digit. Reserve `Files`, `all` and `by` for the layout.
- The combined output includes every selected Run, even when the group value is missing or the Run spans workspaces. Nulls and empty labels create no group. With no eligible values, only the combined snapshot is published.
- A Run stays in the combined output alone if audit or physical workspace identifiers conflict, a source cannot be matched to a local Read, or a linked result or profile has ambiguous ownership. Checks cover operations, lineage and profiling references, including operations that never started.
- Raw journals, rule payloads, protected sample values and connection details stay out of the files. Treat names, IDs and failure codes as sensitive metadata. The publisher must trust the accuracy and content of recorded labels.

## Validate in Microsoft Fabric

1. In a test workspace, configure a Metadata Lakehouse distinct from the notebook default. Confirm all metadata reads and default writes resolve there.
2. Include two workspaces with the same pipeline ID, reruns, a missing byte measurement, a mixed-workspace Run and a missing workspace ID. Reconcile the combined totals against the source records for the same dates.
3. Enable both optional formats and check counts, generation IDs and Run IDs across all three files. Inspect the embedded HTML data for foreign workspace markers. Open a downloaded copy offline and exercise search, day selection and Run history.
4. Repeat with a denied write or rename in a test root. Verify the call raises, previous files are restored and other dates remain intact. Confirm OneLake file rename behavior and cleanup under the intended identity.
5. Test access with separate publisher and recipient accounts. Verify recipients cannot browse the private root or other groups’ files.

## Assemble one row per Run

??? info "Metadata sources and joins"

    Spark reads only the configured Metadata Lakehouse through FabricOps I/O. The output store can be different. The generator never reads business data.

    - [METADATA_PIPELINE_RUN](reference/metadata.md) supplies governed and ungoverned Runs. The window uses Run start in the audit timezone. Metadata commit time descending, nulls last, then Run ID descending determines latest. Duplicate Run IDs stop generation.
    - `METADATA_GUARDRAIL_RESULTS` is restricted to selected Run IDs. A bound result can have a null execution workspace. Its audit workspace and any recorded execution workspace must agree with the Run. Physical asset identity and operation key resolve the role. Older results without keys require an unambiguous match. The latest commit and then result ID win for each verified rule revision. The consolidated Source Drift decision is separate from Contract checks. Per-source diagnostics never add to counts.
    - `METADATA_DATA_CONTRACT` supplies the exact frozen version identified by the operation, asset and payload digest. Only matching rule revisions and approved descriptions and classifications can appear. Missing evidence never counts as a pass. A check can allow continuation with violations. Counts across checks can describe the same rows.
    - `METADATA_DATA_PROFILED` supplies selected column metrics for the same Run, physical asset, role and persisted standard profiling snapshot, committed by the Run metadata timestamp. Missing or future measurements stay unavailable. Sample capture status comes from the journal. The Sample tab uses only an exact validated saved sample for the selected operation and Run. Public-release columns require the Run’s verified Contract to remain active and the column type to match. Only the lowest configured label (`Unclassified` by default or `Public`) can qualify. Confidential, restricted, protected and undecided values become a fixed mask before HTML, CSV or JSON serialization.
    - For missing column decisions the exporter requests a Fabric AI assessment from profile metadata without sample values. This can incur AI usage. Suggestions never release values. Missing or unverifiable sample evidence stays unavailable. No assessment runs when opening the file.

## Optional SharePoint delivery in Fabric

FabricOps finishes when it publishes the verified files to the configured Lakehouse. If you need SharePoint delivery, create and manage a Data Pipeline in your Fabric workspace. The steps below use the Fabric UI. FabricOps does not deploy a pipeline, handle SharePoint credentials or schedule runs.

### Set up the connection

1. In Fabric, open **Manage connections and gateways** and create a [SharePoint Online File (Preview)](https://learn.microsoft.com/en-us/fabric/data-factory/connector-sharepoint-online-file-overview) connection for the site. Select **Organizational account** and sign in with your work account. Signing in to Fabric alone does not authorize SharePoint writes. This approach needs no custom Graph app or secrets in the notebook.
2. Precreate a separate folder for each audience. Use the destination browser to confirm the paths relative to the connection. Check that the connection account can create and replace HTML, CSV and JSON files and that recipients can access only their own folder. Review inherited permissions.
3. Give the pipeline runner access to the connection, notebook, Environment and Lakehouse. The notebook needs the Metadata and publication permissions described above. The Copy activities need read access to the published files. Keep the whole Lakehouse output root private.

### Pass the published paths to the pipeline

Use a dedicated notebook with `setup_notebook()` and a restricted delivery list. Return only files produced in this invocation. A missing approved workspace stops delivery so the pipeline cannot pick up stale exports.

```python
import json

result = generate_operations_dashboard(split_by="workspace_id")
destinations = {
    "workspace-a": "Shared Documents/Reports/Finance",
    "workspace-b": "Shared Documents/Reports/Logistics",
}
deliveries = []
for workspace_id, destination in destinations.items():
    folder = f"workspace_id-{workspace_id}"
    path = result["outputs"][folder]["paths"]["dashboard.html"]
    deliveries.append({
        "folder": f"dashboards/{folder}",
        "filename": path.rsplit("/", 1)[-1],
        "destination": destination,
    })
notebookutils.notebook.exit(json.dumps(deliveries))
```

Use simple workspace IDs and the default output root for this example. Restrict who can edit the delivery list. Add a [Notebook activity](https://learn.microsoft.com/en-us/fabric/data-factory/notebook-activity) named **Generate dashboard**. On success, run a sequential **ForEach** with Items set to `@json(activity('Generate dashboard').output.result.exitValue)`.

Inside the loop use a [Copy activity](https://learn.microsoft.com/en-us/fabric/data-factory/connector-sharepoint-online-file-copy-activity) with binary format. Read from Lakehouse Files using `@item().folder` and `@item().filename`. Write to the SharePoint folder `@item().destination` as `dashboard.html`. Avoid wildcards and overlapping publishing jobs. Recipients can download both data formats from the HTML.

### Test and schedule

[Run the pipeline in Fabric](https://learn.microsoft.com/en-us/fabric/data-factory/pipeline-runs) twice in a restricted test location. Verify that the Preview connector is available, that the second run replaces the same HTML file per audience and that each recipient sees only their approved data. If SharePoint restricts JavaScript previews, download the HTML and open it locally.

If delivery fails, check the failed activity and verify each audience’s publication timestamp after retrying.

See the [generator reference](api/reference/generate_operations_dashboard.md) for the Python contract.
