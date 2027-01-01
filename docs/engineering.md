<div class="fabricops-product-page" markdown="1">

# Engineering

**Technical reference for maintaining FabricOps pipeline execution, configuration and operational controls.**

<div class="fabricops-status-row">
  <span class="fabricops-release-status fabricops-release-status--live">Core pipeline: Live</span>
  <span class="fabricops-release-status fabricops-release-status--preview">Governed execution: gated</span>
</div>

<span id="plug-and-play-pipelines-and-orchestration"></span>

FabricOps provides the **Setup → Read → Transform → Write → Finalize** lifecycle. FabricOps manages the repeatable execution boundaries, physical-store resolution, processing state and operational evidence; projects own their PySpark transformations.

![Setup, Read, Transform, Write, and Finalize with project-owned PySpark.](assets/engineering/pipeline-lifecycle.svg){ .fabricops-section-evidence }

## Maintainer topics

| Reference | What it covers |
| --- | --- |
| [Pipeline Lifecycle and Configuration](engineering/pipeline-lifecycle.md) | Environment configuration, setup, identity, workspace promotion, execution and metadata coordination. |
| [Read and Write Internals](engineering/read-write.md) | Source resolution, SQL, write modes, files, idempotency and publication boundaries. |
| <span id="how-does-metadata-driven-freshness-detect-changes"></span>[Governance and Source Evaluation](engineering/governance.md) | Freshness, Source Drift, Data Contracts and enforcement. |
| <span id="how-is-file-metadata-persisted"></span>[Observability and Operational Evidence](engineering/observability.md) | Profiling, run records, lineage-related evidence, file metadata and samples. |
| [Engineering Dashboard](metadata-dashboard-architecture.md) | Compare Run duration and volume, then open the affected table for Guardrails and classification. |

## Execution contract

```python
context = setup_notebook()
pipeline = setup_pipeline(pipeline_mode="Ungoverned")

source = orchestrate_read(store="Bronze", schema="demo", table_name="orders")
prepared = transform(source["dataframe"])

result = orchestrate_write(
    prepared, store="Gold", schema="demo",
    table_name="customer_summary", write_mode="overwrite",
)
finalize_pipeline(pipeline)
```

An execution may register multiple Reads and Writes. The logical Pipeline ID follows the originating Fabric Notebook identity; each operation is recorded separately. Successful individual Writes do not complete the Run until finalization.

The framework supports Lakehouse and Warehouse tables, Lakehouse file Reads and Preview Lakehouse file Writes. Governed execution is gated, including Governed file-target publication. For current public signatures and lifecycle statuses use the [Function Reference](reference/index.md), not this high-level description.

## Configuration in 0.5.4

The Live [`setup_environment_config()`](api/reference/setup_environment_config.md) validates the flat `STORES` definitions and central Governance Metadata configuration in `00_env_config`. Fabric supplies the caller workspace identity. Running `00_env_config` directly with `INITIALIZE_METADATA = True` creates, validates or upgrades Metadata tables. Routine `setup_notebook()` calls load configuration without repeating Metadata initialization.

For behavior and failure semantics, use the subsystem pages above. For runnable training material, see the separate [Guided Demo](guided-demo.md).

</div>
