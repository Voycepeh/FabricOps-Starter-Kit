<div class="fabricops-product-page" markdown="1">

# Guardrails and Data Quality

Use the [Data Contract](data-contracts.md) to choose which checks warn and which block publication. Review the [rule catalogue](../reference/dq-rules/index.md), [sensitivity classification](../reference/data-sensitivity-assessment.md) and [treatment options](../reference/sensitive-data-treatments.md) as you author the contract.

## Check data at Read and Write { #how-do-guardrails-protect-pipeline-data }

FabricOps applies the checks at the boundary where the decision matters:

| Boundary | Applicable protection |
| --- | --- |
| Read | Freshness, Schema, Grain and Data Quality against the source DataFrame |
| Before Write | Pipeline-owned Source Drift decision, then target Schema, Sensitive Data treatment, Grain and Data Quality |
| After successful publication | Accepted incremental checkpoints, profiles, lineage and run evidence; Source Drift baselines wait for successful finalization |

Warn/Block is authored policy. [`METADATA_GUARDRAIL_RESULTS`](../reference/metadata/metadata_guardrail_results.md) records aggregate outcomes and whether execution can continue; full failing business rows are not automatically copied into governance storage.

## Set a freshness limit { #how-does-metadata-only-freshness-work }

Set the maximum age in minutes, hours or days. FabricOps checks the full source, even for an incremental Read. For files, the oldest selected member determines freshness. Missing evidence cannot prove freshness. Choose Warn or Block for missing evidence. Use a Data Quality rule to check dates inside the data.

See [how Engineering measures freshness](../engineering/governance.md#how-does-metadata-driven-freshness-detect-changes) for the evidence used by each store.

## Define Data Quality rules { #business-rules-and-data-quality }

![Business rules become approved deterministic Data Quality checks](../assets/business-rules-data-quality.svg){ .fabricops-section-evidence }

[![Data Quality tab showing a sample rule list and authoring options](../assets/product/quality.png)](../assets/product/quality.png){ .fo-screenshot }

Choose a [Data Quality rule](../reference/dq-rules/index.md) and set its threshold in the Data Contract. [AI suggestions](ai-authoring.md#follow-one-column) require steward review. Approved checks run deterministically without AI.

??? info "Under the Hood — rule grammar and results"

    AI receives the requirement, governed schema, optional profile evidence, existing rules and the supported rule grammar. Structured rules are preferred; constrained Custom Expression is used only when the requirement cannot be represented faithfully. Returned rule types, columns, parameters and expression grammar are validated before staging.

    The orchestrator can return `_dq_failed_rules`, `_dq_check_status` and bounded or full `failed_values` diagnostics to Engineering. Persisted Guardrail Results keep aggregate status, continuation, reason and result JSON rather than duplicating all violating rows.

    Use the [Data Quality Rules reference](../reference/dq-rules/index.md) for supported rule types and parameters.

## Protect sensitive data { #sensitive-data-discovery-classification-and-treatment }

![Sensitive Data governance from classification to deterministic treatment](../assets/sensitive-data-governance.svg){ .fabricops-section-evidence }

1. In **Data Sensitivity Assessment**, select a table or column. Use Fabric AI or the manual prompt and JSON exchange.
2. Review the [classification](../reference/data-sensitivity-assessment.md) against your organisation’s policy. Check each column and the combined dataset.
3. Select **Apply to draft**, then **Save draft**. The owning team's lead steward freezes the contract.

FabricOps records the final classification and review history in `METADATA_DATA_CONTRACT.contract_payload_json`.

??? info "Under the Hood — sensitive-data authoring and enforcement"

    The AI authoring path sends a compact single-row `fabricops_prompt` DataFrame to Fabric AI Functions with [`ai.generate_response()`](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/pyspark/generate-response). It does not send the full business table. Returned structured JSON is checked against supported values before it can be staged.

    The approved rule is stored in [`METADATA_DATA_CONTRACT`](../reference/metadata/metadata_data_contract.md). During Write orchestration, internal [`check_sensitive_data()`](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/pipeline/check_sensitive_data.py#L20) prepares the DataFrame before `_row_hash` calculation and publication. Treatment failures always block. Token support mappings remain caller-owned unless a restricted mapping store is configured.

    Use the [Sensitive Data Treatments reference](../reference/sensitive-data-treatments.md) for exact parameters.


**Next:** [Validate and approve the pipeline](pipeline-oversight.md) · [Inspect source evaluation](../engineering/governance.md).

</div>
