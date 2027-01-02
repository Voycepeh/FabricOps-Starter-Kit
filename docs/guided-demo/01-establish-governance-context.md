# Step 1. Establish Governance context

For the role of stewards and agreements in the broader contract workflow, see [Create and manage Data Contracts](../governance/data-contracts.md).

### Before you begin

Complete [Step 0C](00C-prepare-demo-data-with-fabricops-io.md) and open `01_governance`.

### Load the shared 00_env_config notebook that is in the same workspace via our helper function 

![Load the shared 00_env_config notebook](../assets/01/SetupNotebook.png)

<div class="fabricops-section-banner" markdown="1">
<img src="/FabricOps-Starter-Kit/assets/mascots/robot-writing.png" alt="" loading="lazy">
<div class="fabricops-section-content" markdown="1">

## Create the Data Stewards

Use the widget to register accountable stewards independently of sharing agreements. Producer and consumer stewards can also participate in sharing agreements.

</div>
</div>





- The dropdown lists are configurable and come from the `00_env_config` notebook.
- To update a record, edit the data and press save again.
- The widget writes to the underlying metadata table. In the example below, I created myself as a Data Owner and later updated the record to Data Custodian.

![Steward](../assets/01/Widget_Steward.png)
 
 -

![Steward3](../assets/01/Recorded_Steward.png)

<div class="fabricops-section-banner" markdown="1">
<img src="/FabricOps-Starter-Kit/assets/mascots/robot-pointing.png" alt="" loading="lazy">
<div class="fabricops-section-content" markdown="1">

## Create the Data Agreement

Use the Data Agreement widget to define the relationship between the accountable producer and consumer stewards, including the purpose, scope, permitted use, and validity.

</div>
</div>





- Capture the supporting information and other governance context required by your organisation.

![Agreement](../assets/01/Widget_Agreement.png)


### Expected result

At the end of Step 1 you should have:

- producer and consumer Data Steward records,
- one Data Agreement between them,
- visible persisted rows in the metadata tables.

**Next:** [Plug-and-Play 02: Pipeline Template](02-build-and-run-etl.md)

### Assign dataset stewardship

After Engineering registers a dataset, open its Data Contract and select its Data Steward. Complete lineage from sources with the same steward inherits that steward automatically. No domain setup or Agreement is needed. In Data Steward, create a team with its accountable Lead and members. Enter exact Fabric user IDs for each person. There are two roles: **Data Steward (Lead)** and **Members**. Members act as Data Managers and prepare work; only the Lead gives final approval for Contracts, classifications and stewardship transfers. **Approve access / sharing** records a narrowly scoped delegation to a Member and does not grant those approvals. The current Lead or Governance maintains the roster. Supporting one team does not grant access to another; add shared support members to each applicable team. Table ownership stays on the same team ID when staff change.

Open **Data Agreement** for an ownership transfer or mixed-steward conflict. Select the dataset and its new steward, explain the decision and record continuing responsibilities. Review lists all involved stewards and datasets. Each affected team is approved independently by its Data Steward (Lead) before ownership changes. Governance administrators cannot substitute for a team approval. Optional sharing terms stay collapsed unless needed.
