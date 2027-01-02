<div class="fabricops-product-page" markdown="1">

# Engineering

Build reusable Microsoft Fabric pipelines across configured data stores. FabricOps handles setup, Read and Write orchestration, and run evidence; you own the PySpark transformation.

<span id="plug-and-play-pipelines-and-orchestration"></span>
<span id="execution-contract"></span>
<span id="configuration-in-054"></span>
<span id="maintainer-topics"></span>

![Setup, Read, Transform, Write, and Finalize with project-owned PySpark.](assets/engineering/pipeline-lifecycle.svg){ .fabricops-section-evidence }

[![Fabric notebook showing the completed 02A pipeline with three Reads and two Writes](assets/2a/Finalize.png)](assets/2a/Finalize.png){ .fo-screenshot }

[02A full refresh](guided-demo/02-build-and-run-etl.md#successful-pipeline-run) · Three Reads and two Writes succeeded in 4 minutes 44 seconds.

## Build a pipeline

<div class="fo-topics fo-engineering" markdown="1">

[:material-database-cog-outline: **Build and configure a pipeline** <span>Explore the 02 template, connect stores in 00_env_config and select the execution mode.</span>](engineering/pipeline-lifecycle.md)

[:material-code-tags: **Pipeline Builder skill** <span>Give an AI coding agent your source, transformation and target requirements to generate a notebook.</span>](pipeline-builder.md)

[:material-swap-horizontal: **Read, transform and write** <span>Work across Lakehouses, Warehouses and supported files; execute SQL and write PySpark transformations.</span>](engineering/read-write.md)

[:material-database-cog-outline: **Read & Write modes** <span>Choose Full or Incremental Reads, then Overwrite, Append All, Append New Only, SCD1 or SCD2.</span>](reference/read-and-load-strategies.md)

</div>

## Run and monitor

<div class="fo-topics fo-engineering" markdown="1">

[:material-shield-check-outline: **Execution modes and approval** <span>Understand Ungoverned, Dry Run and Governed execution with Data Contracts.</span>](governance/pipeline-oversight.md)

<span id="how-does-metadata-driven-freshness-detect-changes"></span>[:material-database-search-outline: **Source evaluation** <span>Check metadata-based freshness and detect Source Drift.</span>](engineering/governance.md)

<span id="how-is-file-metadata-persisted"></span>[:material-list-status: **Profiling and run evidence** <span>Understand lineage, profiles, samples and operation records.</span>](engineering/observability.md)

[:material-chart-timeline-variant: **Engineering Dashboard** <span>Investigate duration, volume, failures and affected tables.</span>](metadata-dashboard-architecture.md)

</div>

## Continue exploring

Follow the [hands-on pipeline examples](guided-demo/02-build-and-run-etl.md#explore-the-available-examples) or look up [public functions](reference/index.md), [PySpark transformations](reference/pyspark-transformation.md) and [Metadata Tables](reference/metadata.md).

See [Architecture](architecture.md) for the workspace model and [Governance](governance.md) to use the observations from your pipeline to author a Data Contract.

</div>
