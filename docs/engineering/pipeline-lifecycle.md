# Build and configure a pipeline

Start with FabricOps' reusable `02_pipeline` notebook. It connects configured stores, runs your PySpark transformation and records each operation.

![Setup, Read, Transform, Write and Finalize](../assets/engineering/pipeline-lifecycle.svg){ .fabricops-section-evidence }

[![Successful 02A pipeline run with three Reads and two Writes](../assets/2a/Finalize.png)](../assets/2a/Finalize.png){ .fo-screenshot }

[Explore the 02 notebook and walkthrough](../guided-demo/02-build-and-run-etl.md) · [Download notebook templates](https://github.com/Voycepeh/FabricOps-Starter-Kit/tree/main/templates/notebooks) · [Build with an AI agent](../pipeline-builder.md)

## Follow a pipeline across stores { #follow-a-pipeline-across-stores }

A notebook can attach multiple Lakehouses, but only one is the default for local paths. To read an HR source and publish to a different store, put workspace and item identifiers in the configured store mappings. Initialise the environment with `00_env_config`, then use logical store keys in the pipeline. Changing a mapping does not confer Fabric permissions.

[![Setup Notebook output in the Fabric demo](../assets/02/Setup.png)](../assets/02/Setup.png){ .fo-screenshot }

## Configure the notebook { #what-do-i-configure-in-my-notebook }

1. In `00_env_config`, map each store key to its workspace ID, item ID, name and kind. Set the central Governance Metadata target. Fabric supplies the caller workspace ID.
2. Set `INITIALIZE_METADATA = True` when you need to initialize or upgrade Metadata tables. Run `00_env_config` to apply the settings through [`setup_environment_config()`](../api/reference/setup_environment_config.md).
3. In `02_pipeline`, call [`setup_notebook()`](../api/reference/setup_notebook.md) to load the configuration. Choose a [pipeline mode](../governance/pipeline-oversight.md#how-does-this-govern-engineering-pipelines) before you call [`setup_pipeline()`](../api/reference/setup_pipeline.md).

For workspace preparation and package installation, follow [Prepare Fabric artifacts](../guided-demo/00A-prepare-fabric-artifacts.md) and [Configure the environment](../guided-demo/00B-configure-environment-and-load-assets.md). For multi-team deployments, see the [Architecture](../architecture.md).

### Read Bronze and write Silver { #execution-contract }

This example follows the [02 notebook](../guided-demo/02-build-and-run-etl.md). Replace the sample table names before running it. **Ungoverned mode overwrites the Silver target.** Choose `"Dry Run"` to test without publishing.

```python
from fabricops_kit import (
    setup_notebook, setup_pipeline, orchestrate_read,
    orchestrate_write, finalize_pipeline,
)

context = setup_notebook()
pipeline = setup_pipeline(pipeline_mode="Ungoverned", profiling_mode="essential")

source = orchestrate_read(store="Bronze", schema="demo", table_name="source_table")
transformed_df = source["dataframe"].select("*")  # Replace with your PySpark transformation.

result = orchestrate_write(
    transformed_df, store="Silver", schema="demo",
    table_name="target_table", write_mode="overwrite",
)
pipeline_result = finalize_pipeline(pipeline)
```

Choose your [Read and Write modes](../reference/read-and-load-strategies.md), use [PySpark transformation patterns](../reference/pyspark-transformation.md) and learn about [SQL and store routing](read-write.md). Once the pipeline is ready, use [pipeline approval and enforcement](../governance/pipeline-oversight.md) to apply Data Contracts.

Check the [finalized Run](../guided-demo/02-build-and-run-etl.md#successful-pipeline-run) in the notebook. Each Read and Write is recorded separately under the originating notebook’s Pipeline ID. If execution stops after publication, check the target and reconcile the incomplete Run before retrying.

??? info "Configure multiple sources and targets"

    Choose [Read and Write modes](read-write.md#how-do-full-incremental-append-and-scd-processing-work) per operation. Configure watermark parameters for incremental Reads, keys and effective columns for SCD Writes, and repartitioning where required. Files support Full Read only. Lakehouse file Writes are in Preview. Governed file Writes remain blocked.

    Configure [profiling](observability.md#how-is-profiling-scheduled-without-a-data-contract), Grain discovery, Frequency and [Source Drift](governance.md#how-does-fabricops-detect-source-drift) at setup. After all operations, [finalize the pipeline](../api/reference/finalize_pipeline.md). If you catch an exception, pass `failed=True`.

## Promote a pipeline to production { #how-do-i-move-the-same-pipeline-between-development-and-production }

Keep the same notebook flow and stable Pipeline ID, but give each workspace its own `00_env_config` mapping. The logical names—such as Bronze, Silver and Gold—stay in the notebook while each workspace resolves its own Fabric items.

![Preview notebook promotion and independent review/deployment.](../assets/engineering/pipeline-promotion.svg){ .fabricops-section-evidence }

1. Save the Development notebook with `PIPELINE_MODE = "Dry Run"`. Run through [`finalize_pipeline(pipeline)`](../api/reference/finalize_pipeline.md) to save the submission in the Metadata Lakehouse.
2. Have Governance review the saved submission in [`widget_activate_pipeline()`](../api/reference/widget_activate_pipeline.md).
3. After approval, use the controls below **Finalize** to deploy the accepted snapshot as a separate Governed notebook. [Governed execution requirements](../governance/pipeline-oversight.md) still apply.

The same stable Pipeline ID spans environments while every promoted version receives its own physical Governed notebook ID. FabricOps does not copy permissions or move schedules: Engineering must explicitly rebind the Fabric schedule or notebook activity to the returned notebook. Git and Fabric deployment history remain useful for project source and environment assets outside the captured notebook.

### Can FabricOps freeze or recover the notebook itself?

The Preview promotion workflow archives the complete submitted and promoted notebook snapshots, deploys the exact approved snapshot, and records an immutable per-workspace version in [`METADATA_PIPELINE_REGISTRY`](../reference/metadata/metadata_pipeline_registry.md). Engineering can submit a reviewed recovery request to restore the active notebook or roll back through a new auditable version; Governance independently approves the request before Engineering applies it.

This is not generic notebook time travel. Only the notebook is frozen—imported dependencies are not—and saved-definition checks have a time-of-check/time-of-use limit. The `Governed/` folder is organizational rather than a permission boundary. Governed admission and publication remain blocked pending the [signed-in Fabric acceptance checklist](../maintainer/governed-pipeline-fabric-acceptance.md).

??? info "Under the Hood — submission, approval and deployment"

    Finalizing a captured Dry Run saves the complete pre-execution, submitted and promoted notebook definitions, their distinct hashes, recorded test claims, physical and deployment bindings, operation settings and exact applicable Contract payloads. Governance reads the saved submission directly; there is no package download, upload or JSON paste.

    [`METADATA_PIPELINE_ACTIVATION`](../reference/metadata/metadata_pipeline_activation.md) holds Governance decisions and the protected accepted package. [`METADATA_PIPELINE_REGISTRY`](../reference/metadata/metadata_pipeline_registry.md) separately holds Engineering deployment versions, snapshot pointers and active notebook identity. Approval alone never creates a notebook; deployment never creates Governance authority.

    To reopen controls in the same kernel, rerun `finalize_pipeline(pipeline)`. After a restart, run [`setup_notebook()`](../api/reference/setup_notebook.md) and call `finalize_pipeline()`; this does not rerun the Dry Run or deploy automatically.

## Handle concurrent metadata writes { #what-happens-when-pipelines-write-to-the-same-metadata-table }

**Pipelines across engineers and workspaces share the configured Governance-owned Metadata Lakehouse. Confirmed aborted metadata conflicts are retried automatically.** Even when business targets differ, updates to shared tables such as [`METADATA_PIPELINE_RUN`](../reference/metadata/metadata_pipeline_run.md), [`METADATA_DATA_CATALOGUE`](../reference/metadata/metadata_data_catalogue.md) and [`METADATA_DATA_PROFILED`](../reference/metadata/metadata_data_profiled.md) can touch the same Delta files.

Delta checks for conflicts at commit. If another writer's change causes a recognized aborted concurrency exception, FabricOps waits briefly and retries that metadata mutation against a fresh transaction. The intended rows and workspace scope stay fixed. Conditional Governance decisions and Pipeline Promotion updates re-read current state and recheck their expected revision; an outdated approval cannot overwrite a newer decision.

!!! important "Recover metadata without repeating a business write"

    Retrying an aborted metadata transaction does not replay the business publication. Existing publication receipts and physical target markers govern recovery. An uncertain target commit requires reconciliation; exhausting the metadata retry budget surfaces a failure even if an earlier business publication succeeded.

### How many attempts, and how long between them?

??? info "Retry timing and limits"

    **Each metadata mutation gets up to 32 total attempts: one initial attempt and at most 31 retries.** This is a per-mutation retry budget, not a limit of 32 parallel pipelines or a request to run the whole pipeline 32 times. The first attempt starts immediately. After each retryable failure, a fresh random delay spreads competing writers apart:

    | Failed attempt | Delay before the next attempt |
    | --- | --- |
    | 1 | 0.1–0.2 seconds |
    | 2 | 0.1–0.4 seconds |
    | 3 | 0.1–0.8 seconds |
    | 4 | 0.1–1.6 seconds |
    | 5 | 0.1–3.2 seconds |
    | 6 | 0.1–6.4 seconds |
    | 7–31 | 0.1–8.0 seconds each |
    | 32 | Propagate the failure; no further retry or delay |

    The delay ceiling doubles until it reaches eight seconds; the randomly selected delay itself can be shorter than the previous one. Permission errors, stale approvals, schema/protocol changes and unknown commit outcomes are not retried by this policy. Business-table publication, SCD processing, Sensitive Data mapping writes and complete workflows are outside the metadata retry boundary.

### Why can otherwise similar runs have different durations?

Elapsed time includes metadata work and any retry waits within the measured operation. With no conflict there is no backoff. One conflict adds 0.1–0.2 seconds of waiting plus the cost of another metadata attempt; two conflicts add 0.2–0.6 seconds of waiting plus two additional attempts. Different writers can encounter different numbers of conflicts and draw different delays, so they need not finish together.

Across all 31 possible waits, the scheduled waiting budget is **3.1–212.6 seconds per metadata mutation**, excluding transaction execution and storage latency. This is not a pipeline timeout: a run can perform several metadata mutations, and reads, transformations, target writes, profiling and Spark scheduling add their own time. A longer run alone does not establish a metadata conflict; these are policy-derived timing ranges, not measured Fabric performance results.

??? info "Under the Hood — retry implementation and validation"

    Internal [`retry_delta_metadata()`](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/io/shared.py) recognizes five aborted Delta concurrency exception classes and structured Fabric error conditions, including `DELTA_CONCURRENT_APPEND.WITHOUT_HINT`. It does not infer retryability from message text. After failed attempt `n` (1–31), it samples `uniform(0.1, min(8.0, 0.2 * 2 ** (n - 1)))` seconds. Metadata setup and schema evolution must finish before concurrent execution.

    Local Delta workloads passed at 5, 10 and 20 simultaneous synthetic workspace/user identities; the earlier 12-attempt budget was insufficient at width 20. These results do not establish a supported maximum concurrency or signed-in Fabric acceptance. See [Shared Metadata Lakehouse concurrency](../maintainer/concurrent-metadata-reliability-plan.md) for writer coverage, retained record checks and the outstanding Fabric acceptance procedure.

## Choose a pipeline operation { #what-does-fabricops-add-to-microsoft-fabric }

Microsoft Fabric provides notebooks, Spark, Lakehouses, Warehouses and deployment tooling. A project still has to wire together locations, table identities, incremental bounds, Write strategies, retries, profiling, lineage and governance checks. FabricOps provides one configuration and orchestration pattern for that work.

| Daily engineering concern | FabricOps support |
| --- | --- |
| Read several tables in one notebook | Call [`orchestrate_read()`](../api/reference/orchestrate_read.md) for each configured table; each result carries its DataFrame and stable table identity. |
| Write several targets | Call [`orchestrate_write()`](../api/reference/orchestrate_write.md) independently for each prepared DataFrame and destination. |
| Move between Lakehouses and Warehouses | Use logical store keys; FabricOps selects the configured OneLake or Warehouse connector path. |
| Run Full or Incremental | Choose `read_mode` per source. |
| Overwrite, append or retain history | Choose `write_mode` per target: Overwrite, Append All, Append New Only, SCD1 or SCD2. |
| Preview safely | Dry Run uses real reads and transformations but publishes no target or operational state. |
| Capture operational evidence | Profiling, pipeline participation, run outcomes and Guardrail results are produced at the normal boundaries. |

**Next:** [Read, transform and write](read-write.md) · [Build a pipeline with an agent](../pipeline-builder.md) · [Function Reference](../reference/index.md).
