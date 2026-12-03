# Step 7. Consume and productize governed data

### Before you begin

- Activate one frozen Production Data Contract linked to an exact Data Agreement version.
- Identify the consumer user or group and the specific Production tables or folders they need.
- Have a Workspace Admin or Member available to configure OneLake Security and run the access inventory.
- Ensure the scanner runner can read the shared Catalogue and has the scoped write permission needed to publish to `METADATA_DATA_ACCESS`.

FabricOps acquires the Fabric API token from `notebookutils`; do not paste or persist bearer tokens.

<div class="fabricops-section-banner" markdown="1">
<img src="/FabricOps-Starter-Kit/assets/mascots/robot-pointing.png" alt="" loading="lazy">
<div class="fabricops-section-content" markdown="1">

## Grant consumer access with OneLake Security

Configure the data access the consumer needs, then verify it using a separate consumer identity.

</div>
</div>

### Configure a OneLake Security role

1. Open the Production Lakehouse in Fabric and select **Manage OneLake security**.
2. Create a **Grant** role with **Read** permission. Choose **Selected data** and select only the tables or folders the consumer needs. Configure row-level or column-level restrictions on a table when required.
3. Add the consumer's Microsoft Entra user or security group as a member, then create the role.
4. Review the Lakehouse's `DefaultReader` role. Its automatic membership can grant broader read access than a custom role; adjust or remove it when that broader access is not intended.
5. Give the consumer the necessary base item access. For a narrowly scoped consumer, use the Viewer workspace role or share only the Lakehouse item with Read permission. Add any additional item or SQL permissions required by the chosen access path. SQL analytics endpoint access depends on its security mode; OneLake Security roles govern data-plane access, not every endpoint's connection permissions.

!!! warning "Workspace roles can bypass the intended data restriction"

    Workspace Admins, Members, and Contributors already have broad data access through their workspace permissions. OneLake Security does not narrow that access. Use a Viewer or item-level Read consumer when you need OneLake Security to scope which data they can read. OneLake Security roles are grants, not deny rules.

Test the intended table or folder access by signing in as the consumer and using the actual interface they will use. Do not use the Workspace Admin account as the access test.

See Microsoft's [OneLake security role guide](https://learn.microsoft.com/en-us/fabric/onelake/security/create-manage-roles) and [OneLake data security overview](https://learn.microsoft.com/en-us/fabric/onelake/get-started-security).

<div class="fabricops-section-banner" markdown="1">
<img src="/FabricOps-Starter-Kit/assets/mascots/robot-pointing.png" alt="" loading="lazy">
<div class="fabricops-section-content" markdown="1">

## Inspect who has access with FabricOps

Run the standard Access Scan helper as a Workspace Admin to inventory observable assignments and publish them for Governance review.

</div>
</div>

### Run the Access Scan helper

1. Import [`03_access_scan.ipynb`](https://raw.githubusercontent.com/Voycepeh/FabricOps-Starter-Kit/main/templates/notebooks/03_access_scan.ipynb) into the Engineering workspace and attach its configured Fabric Environment.
2. Confirm that `00_env_config` includes the current workspace and the shared Metadata Lakehouse. The notebook scans all configured Lakehouse targets by default; set `SCAN_TARGETS` to narrow the scan.
3. Set `PORTAL_BASE_URL` to the exact HTTPS WABI origin observed in the browser Network panel for the `metadata/access/artifacts` request. Do not copy a bearer token. Optional `GROUP_MEMBERSHIPS` values are caller-supplied and unverified.
4. Run all cells. Repeat in each Engineering workspace that needs an inventory.
5. Review source `coverage`, mapped `access`, and `unmatched` observations. Each run appends a new snapshot to `METADATA_DATA_ACCESS`; it does not change permissions.

The scanner is Preview and does not establish effective access. A failed source or missing row is not evidence of no access. See the [OneLake access inventory reference](../solutions/effective-data-access.md) for prerequisites, limitations, and interpretation.

<div class="fabricops-section-banner" markdown="1">
<img src="/FabricOps-Starter-Kit/assets/mascots/robot-pointing.png" alt="" loading="lazy">
<div class="fabricops-section-content" markdown="1">

## Review the governed context

Review the approved Production table and its governance context before creating a Data Agent.

</div>
</div>


The consumer should be able to select approved Production table(s) and see the useful context FabricOps already captured: purpose, grain/key evidence, column meaning, business rules, Data Quality expectations, sensitivity/classification decisions, lineage, freshness, observed access inventory from `METADATA_DATA_ACCESS`, and known limitations. Access inventory rows are observations, not proof of effective access.



This is derived from authoritative FabricOps metadata rather than maintained again in the consumption notebook.

<div class="fabricops-section-banner" markdown="1">
<img src="/FabricOps-Starter-Kit/assets/mascots/robot-pointing.png" alt="" loading="lazy">
<div class="fabricops-section-content" markdown="1">

## Create a single-table Data Agent

Before creating a Data Agent:

- Use a Fabric capacity that supports Data Agents.
- Give the caller access to the governed Production Lakehouse or Warehouse and permission to create and configure items in the target workspace.
- Configure the physical source identifiers through `00_env_config`; the flow does not infer a default Lakehouse.
- Review the current [Fabric Data Agent REST APIs](https://learn.microsoft.com/rest/api/fabric/data-agent/items) and their limitations.

FabricOps V1 exposes a thin programmatic handoff:

</div>
</div>



```python
from fabricops_kit import create_data_agent

result = create_data_agent(
    table_id=production_table_id,
    target_workspace_id=consumer_workspace_id,
    display_name="Governed orders",
)
display(result)
```

[`create_data_agent()`](../api/reference/create_data_agent.md) internally derives governed context from the active [Activated Pipeline](../reference/metadata/metadata_pipeline_registry.md) manifest and its exact frozen [Data Contract](../reference/metadata/metadata_data_contract.md), [`METADATA_DATA_CATALOGUE`](../reference/metadata/metadata_data_catalogue.md), Enrichment, Guardrails, and configured Production store. It excludes credentials, tokens, profile samples, and raw sensitive values. The function converts that context into instructions, creates a native Data Agent, adds its staging Lakehouse or Warehouse datasource, selects the governed table, and applies separate agent and datasource instructions.

The target flow is:

```text
Approved Production table
        +
FabricOps governed context
        |
        v
Native Fabric interface or project-specific consumer notebook
        |
        +--> create_data_agent()
                |
                +--> build governed context
                +--> render instructions
                +--> create/configure Data Agent
        |
        v
Test and consume
```

!!! note "Feature implementation status"

    The single-table API is Preview. Multi-table agents, relationship authoring, product registration and overlap detection, evaluation, and automatic publication remain deliberately out of scope.

### Multi-table extension

The same handoff later supports multiple governed tables. An analytics engineer selects tables, confirms explicit relationships using deterministic evidence from FabricOps, and reuses those relationships as consumption context.

That context can ground a multi-table Data Agent without turning FabricOps into a general-purpose semantic-modelling engine.

### Other consumption paths

A Data Agent is the first automated consumption accelerator, not the definition of Step 7.

Consumers can continue using notebooks, SQL, Lakehouses, Warehouses, and other native Fabric interfaces through the access established in Step 6. Power BI, reporting, and future consumption products can reuse the same governed context as parallel paths.

The maintainer-facing product direction is recorded in the [FabricOps product definition](../maintainer/product-definition.md).

### Expected result

Approved Production data can be consumed through the documented Fabric interfaces, with FabricOps governance context available for downstream use.

**Complete:** return to the [Guided Demo overview](../guided-demo.md).
