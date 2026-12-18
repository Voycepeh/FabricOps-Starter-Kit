<div class="fabricops-product-page" markdown="1">

# Guardrails and Data Quality

[Data Quality rules](../reference/dq-rules/index.md) · [Data Sensitivity and Classification](../reference/data-sensitivity-assessment.md) · [Sensitive Data Treatments](../reference/sensitive-data-treatments.md)

## How do Guardrails protect pipeline data?

FabricOps applies the checks at the boundary where the decision matters:

| Boundary | Applicable protection |
| --- | --- |
| Read | Freshness, Schema, Grain and Data Quality against the source DataFrame |
| Before Write | Pipeline-owned Source Drift decision, then target Schema, Sensitive Data treatment, Grain and Data Quality |
| After successful publication | Accepted incremental checkpoints, profiles, lineage and run evidence; Source Drift baselines wait for successful finalization |

Warn/Block is authored policy. [`METADATA_GUARDRAIL_RESULTS`](../reference/metadata/metadata_guardrail_results.md) records aggregate outcomes and whether execution can continue; full failing business rows are not automatically copied into governance storage.

## How does metadata-only Freshness work?

Freshness compares the age of **physical update evidence** with the frozen maximum age (minutes, hours or days), over the **full physical dataset**. It does not inspect date/timestamp columns or infer business-event timeliness:

| Source | Evidence used |
| --- | --- |
| Lakehouse Delta table | Latest qualifying data-changing commit in Delta transaction history at the configured physical table path. |
| Warehouse table | The same Delta transaction-history check at the resolved Warehouse table path; metadata must actually be readable. |
| Lakehouse file selector | Modification timestamps of all resolved data-file members; the **oldest** member governs the selected collection. |

The implementation filters table commits to data-changing operations rather than treating any metadata inspection as a refresh. For file folders and wildcards, it resolves the selected members and excludes hidden/control files. Missing or invalid metadata is **unavailable/invalid evidence**, not proof of freshness; configured **Warn** or **Block** determines continuation. No row scan or timestamp-column fallback is performed. Governance authors a separate Data Quality rule when the requirement concerns dates *inside* the data. See [Engineering's Under the Hood explanation](../engineering/governance.md#how-does-metadata-driven-freshness-detect-changes) for exact operations and evidence limitations.

## Business rules and Data Quality

![Business rules become approved deterministic Data Quality checks](../assets/business-rules-data-quality.svg){ .fabricops-section-evidence }

Governance can author supported Data Quality rules directly or ask AI to translate a business requirement into explicit proposals. A person reviews every proposal. Approved rules run deterministically through internal [`check_dq()`](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/pipeline/check_dq.py#L13); AI is not involved during pipeline execution.

??? info "Under the Hood — rule grammar and results"

    AI receives the requirement, governed schema, optional profile evidence, existing rules and the supported rule grammar. Structured rules are preferred; constrained Custom Expression is used only when the requirement cannot be represented faithfully. Returned rule types, columns, parameters and expression grammar are validated before staging.

    The orchestrator can return `_dq_failed_rules`, `_dq_check_status` and bounded or full `failed_values` diagnostics to Engineering. Persisted Guardrail Results keep aggregate status, continuation, reason and result JSON rather than duplicating all violating rows.

    Use the [Data Quality Rules reference](../reference/dq-rules/index.md) for supported rule types and parameters.

## Sensitive data decisions { #sensitive-data-discovery-classification-and-treatment }

![Sensitive Data governance from classification to deterministic treatment](../assets/sensitive-data-governance.svg){ .fabricops-section-evidence }

Use **Data Sensitivity Assessment** in the Data Contract widget to assess a Table or selected Column with embedded Fabric AI or a manual external AI prompt/JSON exchange. Both methods share one versioned response schema and Steward review. Apply to draft stages recommendations and provenance; Save draft persists them and Freeze requires the owning team's Data Steward (Lead). Final classifications and review history live in `METADATA_DATA_CONTRACT.contract_payload_json`. Column meaning and combined dataset disclosure risk are assessed separately. Defaults use NUS Data Management Policy v4.0 as a design reference; the adopting organisation's policies and approval authority take precedence. FabricOps is independently developed, without NUS certification or endorsement. [Data Sensitivity and Classification](../reference/data-sensitivity-assessment.md)

??? info "Under the Hood — sensitive-data authoring and enforcement"

    The AI authoring path sends a compact single-row `fabricops_prompt` DataFrame to Fabric AI Functions with [`ai.generate_response()`](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/pyspark/generate-response). It does not send the full business table. Returned structured JSON is checked against supported values before it can be staged.

    The approved rule is stored in [`METADATA_DATA_CONTRACT`](../reference/metadata/metadata_data_contract.md). During Write orchestration, internal [`check_sensitive_data()`](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/pipeline/check_sensitive_data.py#L20) prepares the DataFrame before `_row_hash` calculation and publication. Treatment failures always block. Token support mappings remain caller-owned unless a restricted mapping store is configured.

    Use the [Sensitive Data Treatments reference](../reference/sensitive-data-treatments.md) for exact parameters.

</div>
