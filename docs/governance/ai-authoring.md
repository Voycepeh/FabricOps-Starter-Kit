<div class="fabricops-product-page" markdown="1">

# AI-Assisted Authoring

Open a Data Contract and choose **Generate**, **Suggest** or **Re-run** to request a suggestion. Review the result before saving.

[![Table tab showing an example grain suggestion for sales orders](../assets/product/grain.png)](../assets/product/grain.png){ .fo-screenshot }

In this notebook example, select **Use grain wording** to apply the sample suggestion to the draft.

## Follow one column { #follow-one-column }

Suppose the HR table contains `employee_id`. Each action uses its own FabricOps prompt. The steward decides what to keep in the Data Contract.

| Action | What informs the suggestion | What to review |
| --- | --- | --- |
| Describe | Column name, profile and any permitted samples | Does “Unique employee identifier” describe the field? Confirm uniqueness separately. |
| Classify | Permitted descriptions, profiles and samples, organizational policy and applicable steward guidance | Review the proposed sensitivity against inherited protections. Saved decisions can inform later suggestions. They do not automatically rewrite policy. |
| Define a Data Quality rule | “Every employee must have an ID”, available columns, supported rule types and existing rules | Check that the proposed completeness rule targets `employee_id` with zero missing values allowed. Decide how to treat blanks. |

The code in the overview illustrates the check. FabricOps validates a structured rule proposal before the deterministic checks run. [Review the Contract lifecycle](data-contracts.md#data-contract-lifecycle) for approval and activation.

## Control AI requests and cost { #optional-ai-authoring-and-consumption }

AI is optional. **Open Data Contract** opens a manual-first editor without AI requests
or AI Functions initialization. Sidebar navigation, column changes, Save, Discard,
Review and Freeze also make no AI requests. Use contextual **Generate**, **Suggest**
or **Re-run** to request one suggestion explicitly; each requested inference consumes
Fabric AI capacity. Successful suggestions remain available during navigation until
reviewed and accepted.
Description, Grain and Row Key, Sensitive Data, Data Quality and all deterministic lifecycle
and Guardrail controls remain available. Use **Settings** in the Data Contract widget to customise AI prompts. Published preferences are applied when the widget opens. See the
[configuration exercise](../guided-demo/03-author-and-freeze-data-contract.md#choose-the-ai-settings-or-author-manually).

??? info "Built-in models, reasoning, billing and usage monitoring"

    FabricOps supports `gpt-5-mini` (default) and `gpt-5.1` through the built-in
    Microsoft Fabric AI Functions endpoint on Runtime 2.0. Availability depends on
    Microsoft's supported regions, tenant configuration and eligible paid capacity.
    The selector and editor show the effective configuration before opt-in.

    Microsoft's [PySpark configuration](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/pyspark/configuration)
    documents reasoning `None`, `minimal`, `low`, `medium`, `high` and verbosity
    `None`, `low`, `medium`, `high`. FabricOps defaults to low reasoning and
    provider-default verbosity. Widget arguments override configured values; omitted
    arguments use configuration, then package defaults. Stronger models and higher
    reasoning can increase consumption and latency; service support remains authoritative.

    Built-in model calls consume Fabric capacity under the **Copilot and AI** meter,
    reported as the **AI Functions** operation. **Spark execution is billed separately**
    through the Spark meter. The separate Copilot capacity allocation feature should
    not be confused with AI Functions billing. Azure AI Foundry is a future advanced
    integration with separate Azure billing; this widget does not support custom
    endpoints, API keys or Foundry credentials.

    Microsoft documents `result.ai.stats` for measured row and token statistics:
    successful, exception, unevaluated and harmful counts; input, output, cached and
    reasoning tokens; and model. FabricOps captures these per authoring request where
    available and shows them in the editor's usage disclosure. The one-row AI result
    is persisted while reading response and stats to avoid re-running inference for telemetry.
    Missing statistics are marked unavailable, never replaced with fabricated counts.

    The documented PySpark statistics do not expose measured per-request CU consumption.
    Token counts are displayed under their own names, without conversion to CU or pricing
    estimates. For exact consumption, open the [Fabric Capacity Metrics app](https://learn.microsoft.com/en-us/fabric/enterprise/metrics-app),
    filter by capacity, workspace and time, and inspect **AI Functions** separately from Spark.
    See [Microsoft's AI Functions billing guidance](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/billing)
    for current rates; no pricing figures are pinned here.

    Sources checked on **5 November 2026**: Microsoft's [overview](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/overview),
    [PySpark generate_response](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/pyspark/generate-response),
    [Runtime 2.0 setup](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/runtime-2-0-workarounds),
    configuration and billing pages. The MicrosoftDocs source was inspected; local mocked
    tests do not establish actual Fabric service compatibility.


## Check which sample is used { #shared-dataset-sample }

The Data Contract widget reads `METADATA_DATA_SAMPLE` from the configured Metadata Lakehouse. Engineering publishes it alongside Standard profiling; Governance does not query Bronze, Silver, Gold, Warehouse or Lakehouse Files to populate sample previews. Expand the existing dataset profile context for the row preview; column previews and Data Quality authoring reuse those same rows.

??? info "Sample selection and fallback"

    A sample must match the latest profile's physical asset, snapshot, Run and observed schema. Failed, partial, stale, mismatched or inaccessible captures show as unavailable. There is no fallback to an older sample or to an Engineering source. An eight-row preview cannot establish frequency, uniqueness, population coverage or the absence of sensitive information.

    FabricOps attempts embedded Fabric AI automatically. If AI Functions are unavailable in the current Fabric runtime, the assessment reports the failure and remains incomplete. No fallback classification is generated. Sample-value sharing still requires `ai_allow_value_samples`; description sharing retains its own Governance permission. Existing saved `enabled` and `ai_endpoint_approved` preferences are ignored.

    Engineering profiling remains deterministic. `setup_pipeline(sensitivity_assessment_enabled=True)` optionally adds provisional AI recommendations after newly completed Standard profiles, using existing statistics and a combined display; not-due or historical profiles are not reassessed. Approved Contract validation and sensitive-data treatments remain active. Use `assess_data_sensitivity(profile_result)` explicitly, or assess and approve through the Data Contract widget. There is no deterministic assessment fallback. AI sensitivity assessment and business-category suggestions reuse the matching Metadata sample when the value-use policy permits it. AI output remains provisional; the Data Steward approves classification through the existing Contract lifecycle. Sample access does not grant access to Engineering sources.

[Review Guardrails and Data Quality](guardrails.md)


**Next:** [Configure the Data Contract](data-contracts.md#what-can-i-configure-inside-the-contract) · [Data Quality rules](../reference/dq-rules/index.md) · [Sensitivity classification](../reference/data-sensitivity-assessment.md) · [Sensitive Data treatments](../reference/sensitive-data-treatments.md).

</div>
