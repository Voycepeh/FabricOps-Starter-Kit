# 0A. Prepare the Fabric environment object

### Before you begin

You need access to Microsoft Fabric to complete this walkthrough.

### Open Microsoft Fabric

Open [Microsoft Fabric](https://app.fabric.microsoft.com/) and sign in with your Microsoft account.

If your organisation does not provide Fabric capacity, you can use a Fabric trial where available.

<div class="fabricops-section-banner" markdown="1">
<img src="/FabricOps-Starter-Kit/assets/mascots/robot-pointing.png" alt="" loading="lazy">
<div class="fabricops-section-content" markdown="1">

## Create the workspaces

Only **Governance** and **Engineering** workspaces are needed for the standard walkthrough. A second Engineering workspace or a Consumption workspace is optional.

</div>
</div>


![Fabric workspaces for the Guided Demo](../assets/00A/Workspace.png)


<div class="fabricops-section-banner" markdown="1">
<img src="/FabricOps-Starter-Kit/assets/mascots/robot-writing.png" alt="" loading="lazy">
<div class="fabricops-section-content" markdown="1">

## Create the dedicated demo Metadata Lakehouse

Inside the demo **Governance** workspace, **manually create** a schema-enabled Lakehouse named **demo_metadata**, exclusively for this seven-step walkthrough.

</div>
</div>




All demo workspaces share this one isolated lakehouse through the existing logical store key `Metadata`. Set its physical name and item ID in the demo `00_env_config`; do not point the demo at an existing production or project Metadata Lakehouse. The logical key remains case-sensitive `Metadata`.

Reserve `demo_metadata` exclusively for this walkthrough. To restart, stop current and earlier demo executions and use the 00C reset cell with `RESET_DEMO = True`. This resets the reserved business tables and their processing progress and profile snapshots, while preserving Contracts, activations and history.

The business stores may already exist: reuse only the eleven tables reserved by this walkthrough in their `demo` schemas. Other schemas and tables are outside 00C’s scope. Use demo-specific notebook workspaces/configuration so unrelated notebooks keep their original Metadata mapping.



![Create the Governance metadata Lakehouse](../assets/00A/Create_Lakehouse.png)

<div class="fabricops-section-banner" markdown="1">
<img src="/FabricOps-Starter-Kit/assets/mascots/robot-dev.png" alt="" loading="lazy">
<div class="fabricops-section-content" markdown="1">

## Create the Engineering stores

Open the **Engineering** workspace and create the source, operations, analytics and release stores described below.

</div>
</div>






![Engineering Fabric items](../assets/00A/engineering-workspace-items.png)

??? info "Optional: use another Engineering or Consumption workspace"


The Engineering workspace is sufficient for the full walkthrough. A separate Engineering workspace is optional.


    If you want a separate Engineering workspace, create its Fabric items and Environment when you clone `02_pipeline` there. Configure its own `00_env_config`; repeat Step 4 validation and Step 5 Contract activation and pipeline approval for that workspace before running Step 6. A Consumption workspace is optional and can host consumer notebooks or analysis.

    A separate **Consumption** workspace does not need its own Fabric store for this Guided Demo.

<div class="fabricops-section-banner" markdown="1">
<img src="/FabricOps-Starter-Kit/assets/mascots/robot-carrying.png" alt="" loading="lazy">
<div class="fabricops-section-content" markdown="1">

## Get FabricOps

Download the packaged FabricOps wheel from the [FabricOps Releases page](https://github.com/Voycepeh/FabricOps-Starter-Kit/releases).

</div>
</div>




Download the `.whl` file from the release you want to use, please check that you do not download the release version than is earlier than what was declared on the demo files you want to run, else the demo may not run correctly.



If you prefer to build FabricOps yourself, clone the repository locally and run:

```bash
uv build
```

The built wheel will be available under `dist/`.

<div class="fabricops-section-banner" markdown="1">
<img src="/FabricOps-Starter-Kit/assets/mascots/robot-carrying.png" alt="" loading="lazy">
<div class="fabricops-section-content" markdown="1">

## Create Fabric Environments and install FabricOps

Fabric Environments can be created in one workspace and shared across all workspaces.

</div>
</div>


A Fabric Environment belongs to a workspace but it can be shared to different users across the organization. An Environment created in Governance is not automatically available in Engineering or another workspace unless explicitly shared with the user.

Start in the **Governance** workspace and create a Fabric **Environment**. Then:

1. Open **Custom libraries**.
2. Upload the FabricOps `.whl` file.
3. Confirm the wheel appears in the custom library list.
4. **Publish** the Environment.

Publishing is required before the installed FabricOps package is available to notebooks that use this Environment.

![Install the FabricOps wheel as a custom library](../assets/00A/install-custom-whl.png)

After you are done publishing you can share this environment with anyone in your organization where deem fit. 

![Share the Fabric Environment](../assets/00A/ShareEnvironment.png)

??? info "Optional: enable Fabric AI Functions for AI-assisted Governance"

    FabricOps does not require AI to author or enforce Data Contracts. The AI-assisted authoring controls in Step 3 are optional.

    If you want to use them, ask your Fabric administrator to confirm **Users can use Copilot and other features powered by Azure OpenAI** is enabled for the relevant users or capacity. Fabric AI Functions also require a supported Fabric region, **Fabric Runtime 2.0** for FabricOps, and an eligible paid capacity (Microsoft documents F2 or higher, or any P edition). Depending on the capacity region, your organisation might also need to allow cross-geo processing.

    See [AI Functions prerequisites](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/overview) and [Copilot and Agent tenant settings](https://learn.microsoft.com/en-us/fabric/admin/service-admin-portal-copilot).

    Use a fresh Runtime 2.0 Spark session with the built-in PySpark module `synapse.ml.spark.aifunc`.
    FabricOps applies Microsoft's [Runtime 2.0 PySpark initialization](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/runtime-2-0-workarounds#configure-pyspark-ai-functions)
    centrally before each request; no custom endpoint or API key is needed. Confirm the
    [available regions and cross-geo settings](https://learn.microsoft.com/en-us/fabric/fundamentals/copilot-fabric-overview#available-regions-for-azure-openai-service)
    with your administrator. A trial used for the manual demo does not establish eligibility for AI Functions.

    FabricOps attempts embedded AI when you request a suggestion or assessment. No FabricOps enablement or endpoint approval setting is required. If the runtime or tenant cannot execute the request, the assessment reports the failure and remains incomplete.

### Expected result

You now have:

- a Governance workspace with the dedicated `demo_metadata` Lakehouse and a published Fabric Environment containing FabricOps;
- an Engineering workspace with its source, operations, analytics and release stores, plus a published Fabric Environment containing FabricOps;
- optionally, a second Engineering workspace with its own configured stores and Environment for a cloned governed pipeline; and
- optionally, a Consumer workspace for Step 7, with its own Environment when you are ready to run project-specific consumer notebooks.

The physical Fabric foundation is ready. The next step imports the FabricOps notebook templates and demo data.

**Next:** [0B. Configure the environment notebook and load demo data](00B-configure-environment-and-load-assets.md)
