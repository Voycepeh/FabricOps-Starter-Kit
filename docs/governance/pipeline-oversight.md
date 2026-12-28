<div class="fabricops-product-page" markdown="1">

# Pipeline Approval and Monitoring

[Review the approval and deployment steps](data-contracts.md#data-contract-lifecycle) before checking which controls apply to a pipeline run. For reporting, see [Metadata Tables](../reference/metadata.md).

## How does this govern Engineering pipelines?

| Engineering mode | Governance effect |
| --- | --- |
| Dry Run | Engineering can select frozen candidates and see real validation results without publication or metadata commits. |
| Ungoverned | The pipeline can publish without contract-dependent checks, but it cannot write a Table ID or physical destination already protected by an activation. |
| Governed | Resolves activated Contracts, an approved submission and the deployed notebook identity. It currently fails closed pending signed-in Fabric acceptance. |

Governance therefore controls dataset definitions, protected physical destinations and independent approval without pretending that approval deploys code. Engineering Processing changes, contract mappings, source selectors, table roles, destinations, source relationships and transformation settings require fresh validation and approval. Engineering separately deploys the exact accepted snapshot and owns schedule rebinding.

## What can I monitor in Power BI?

The Metadata Lakehouse can feed a Power BI semantic model that answers governance questions such as:

- Which governed tables have a frozen contract, and which exact version is activated in each workspace?
- Who is accountable, and which Data Agreement supports the approved use?
- Which Guardrails passed, warned or blocked, and why?
- Which tables are overdue for Standard, Grain or Frequency profiling?
- Which pipelines read or write a governed table, and what was the latest complete run outcome?
- Where are Source Drift, schema, quality or Sensitive Data failures concentrated over time?

This repository does **not** currently ship a `.pbix`, `.pbit` or Power BI project. The source evidence is available, but a maintained Governance dashboard remains a product/documentation gap rather than a Live advertised capability.

??? info "Under the Hood — reporting sources"

    A report developer can model the exact documented sources:

    | Governance question | Exact source |
    | --- | --- |
    | Accountability and approved use | [`METADATA_DATA_STEWARD`](../reference/metadata/metadata_data_steward.md), [`METADATA_DATA_AGREEMENT`](../reference/metadata/metadata_data_agreement.md) |
    | Frozen contract coverage and content | [`METADATA_DATA_CONTRACT`](../reference/metadata/metadata_data_contract.md) |
    | Active Contract and Agreement selections | [`METADATA_DATA_CONTRACT_ACTIVATION`](../reference/metadata/metadata_data_contract_activation.md) |
    | Pipeline decisions and accepted submissions | [`METADATA_PIPELINE_ACTIVATION`](../reference/metadata/metadata_pipeline_activation.md) |
    | Deployed pipeline versions and notebook identity | [`METADATA_PIPELINE_REGISTRY`](../reference/metadata/metadata_pipeline_registry.md) |
    | Table identity and observed processing context (table sources) | [`METADATA_DATA_CATALOGUE`](../reference/metadata/metadata_data_catalogue.md) |
    | Profiling trends | [`METADATA_DATA_PROFILED`](../reference/metadata/metadata_data_profiled.md), [`METADATA_DATA_PROFILED_FREQUENCY`](../reference/metadata/metadata_data_profiled_frequency.md) |
    | Pipeline participation and outcomes | [`METADATA_PIPELINE_RUN`](../reference/metadata/metadata_pipeline_run.md) |
    | Guardrail status and continuation | [`METADATA_GUARDRAIL_RESULTS`](../reference/metadata/metadata_guardrail_results.md) |
    | Accepted checkpoints and Source Drift baselines | [Processing State](../maintainer/processing-state.md) |

    A Power BI model should use those stable relationships and timestamps rather than parse widget screenshots.

    The [Metadata Tables reference](../reference/metadata.md) exists for the report developer who needs exact fields. Governance users do not need to understand the physical table architecture to author or approve a Data Contract.

</div>
