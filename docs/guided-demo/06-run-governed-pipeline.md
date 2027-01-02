# Step 6. Run the governed pipeline

See [Guardrails and Data Quality](../governance/guardrails.md) for the Read and Write checks and [Pipeline approval and enforcement](../governance/pipeline-oversight.md) for the current release boundary.

!!! important "Governed admission remains blocked"
    Complete the signed-in Fabric acceptance checklist before enabling Governed execution. The workflow below describes the intended validated runtime. A promoted Registry row does not override this gate. Imported dependencies are not frozen; saved-definition verification has TOCTOU limits.

### Before you begin

Complete [Step 5](05-activate-contracts-and-deploy.md) and use the separately deployed Governed notebook in the approved Engineering workspace.

### Load the Engineering workspace configuration

The Governed notebook calls `setup_notebook()`, which loads the current Engineering workspace's `00_env_config` automatically. To use a shared deployment, pass its workspace ID as `config_workspace_id` in the Setup Notebook block. The following `setup_pipeline(pipeline_mode="Governed")` reuses this configuration and resolves the approved pipeline. One Engineering workspace can host both the Dry Run and separately deployed Governed notebooks. A cloned pipeline in another workspace requires its own configuration, Step 4 validation, workspace-scoped Contract activations and Step 5 pipeline approval.

Logical store names resolve to the Lakehouses, Warehouses, schemas, paths, and SQL endpoints configured for that Engineering workspace.

<div class="fabricops-section-banner" markdown="1">
<img src="/FabricOps-Starter-Kit/assets/mascots/robot-prod.png" alt="" loading="lazy">
<div class="fabricops-section-content" markdown="1">

## Run the promoted pipeline

Run the deployed Governed version of the same 02A orders pipeline validated in Step 04.

</div>
</div>






The governed execution runs the reviewed workflow in its configured Engineering workspace:

```text
Read → Transform → Write
```

Source reads, transformations, Guardrail checks, governed write logic, profiling, [Run participation](../reference/metadata/metadata_pipeline_run.md), and [Processing State](../maintainer/processing-state.md) run against the configured resources.

Governed uses the **same pipeline workflow in its approved Engineering workspace**, with Contracts resolved exclusively from activated workspace authority. It verifies the exact effective Agreement, Data Contract versions, active approval and configured physical bindings before execution. Read and Write behavior must match the activated operation configuration.

Run the **separate deployed Governed notebook** returned by Step 5, after tenant validation is complete. Do not switch the Dry Run notebook to Governed manually. Its frozen setup mode and exact behavior parameters are verified; ordinary parameter overrides cannot change approved behavior.

Use the same public calls: `setup_pipeline()`, `orchestrate_read()`, `orchestrate_write()` and `finalize_pipeline()`. A new start must use the currently active notebook version. Already admitted older versions may finish with their captured version and Contracts; each target table has one owning pipeline, and schedules must prevent overlapping runs. Stop that pipeline before changing its Contract Activation. Engineers explicitly rebind their schedules to the intended active item. Schedule timing alone may change without promotion.

### Check the two independent publications

Confirm both `writes["curated_orders_lakehouse"]["published"]` and `writes["customer_summary_warehouse"]["published"]` are true. Review the applicable Guardrail Results and inspect the persisted target values, including the masks on `customer_id` and `customer_personal_email` in `curated_orders`.

If approval or a manifest Contract is missing, return to Governance and resolve the exact pipeline version; do not bypass enforcement or create an unapproved clone to continue. If a blocking Guardrail fails, resolve the data or implementation issue and rerun. The two Writes are independent: if the second fails, the first target may already be published. See [Step 2A's publication boundary](02A-full-refresh-demo.md#configure-the-writes).

### Expected result

The approved Engineering workspace completes the validated pipeline workflow and publishes governed outputs using the reviewed Pipeline Promotion.

**Next:** [Step 7. Grant, inspect and consume governed data](07-consume-governed-data.md)
