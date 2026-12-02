# Step 1. Establish Governance context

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

### Assign dataset stewardship and domain guidance

After Engineering has registered the datasets, reopen Data Steward in `01_governance`. Initialize Governance ownership once, register each domain and its authorised Fabric user IDs, then inspect a dataset using its physical workspace, Table ID and asset type. Assign source dataset owners explicitly. Complete published lineage carries the same steward through standard pipelines. Only a steward change or mixed-steward conflict requires a Data Agreement.

In **Data Agreement → Steward change**, propose IT as the accountable domain for an HR + Finance output, explain the benefit and record continuing contributor responsibilities. HR, Finance and IT each record their own approval. The accountable steward then reviews the output's Data Contract. Missing or stale ownership blocks freeze. Existing sharing agreements do not automatically establish dataset ownership.

Use **Suggest guidance improvements** to review lessons from saved Data Contract assessments. Publish a consolidated domain prompt only after resolving conflicts and reviewing evaluation cases. See [sensitivity assessment and stewardship](../reference/data-sensitivity-assessment.md#stewardship-review-and-prompt-guidance) for storage, permissions and the feedback lifecycle.
