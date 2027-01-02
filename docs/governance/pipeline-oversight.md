<div class="fabricops-product-page" markdown="1">

# Pipeline approval and enforcement

Engineering and Governance meet at the Read and Write boundaries. [Create and freeze the contract](data-contracts.md), validate it in Dry Run, activate the relevant contract versions, then approve the exact saved pipeline submission.

[![Pipeline setup in the 02 Fabric notebook](../assets/02/Setup.png)](../assets/02/Setup.png){ .fo-screenshot }

[Validate contracts in Dry Run](../guided-demo/04-validate-frozen-data-contract.md) · [Activate contracts and deploy](../guided-demo/05-activate-contracts-and-deploy.md) · [Review Guardrails](guardrails.md)

## Compare pipeline modes { #how-does-this-govern-engineering-pipelines }

| Engineering mode | Governance effect |
| --- | --- |
| Ungoverned | Publishes without enforcing Data Contracts. Activation still protects the registered Table ID and destination from Ungoverned Writes. |
| Dry Run | Tests selected frozen versions at Read and Write without publishing data or committing operational state. A [promotion submission](../engineering/pipeline-lifecycle.md#how-do-i-move-the-same-pipeline-between-development-and-production) can still save review evidence. |
| Governed | Requires activated contracts, an approved submission and the deployed notebook identity. Execution remains blocked pending [Fabric validation](../maintainer/governed-pipeline-fabric-acceptance.md). |

Engineering deploys the approved snapshot and rebinds its schedule. Repeat validation and approval if processing settings, contract mappings, sources, roles, destinations, relationships or transformations change.

## Monitor governance evidence { #what-can-i-monitor-in-power-bi }

Use the [Governance Dashboard](../governance-dashboard.md) (Preview) to explore accountable stewards, dataset classifications, approved use and recorded access. Use the [Engineering Dashboard](../metadata-dashboard-architecture.md) (Preview) to investigate specific pipeline runs and affected tables.

The Metadata Lakehouse can also feed a custom Power BI semantic model. This repository does **not** ship a `.pbix`, `.pbit` or Power BI project.

??? info "Questions to answer from the Metadata Lakehouse"

    - Which governed tables have a frozen contract, and which exact version is activated in each workspace?
    - Who is accountable, and which Data Agreement supports the approved use?
    - Which Guardrails passed, warned or blocked, and why?
    - Which tables are overdue for Standard, Grain or Frequency profiling?
    - Which pipelines read or write a governed table, and what was the latest complete run outcome?
    - Where are Source Drift, schema, quality or Sensitive Data failures concentrated over time?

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


**Next:** [Governance Dashboard](../governance-dashboard.md) · [Engineering promotion and deployment](../engineering/pipeline-lifecycle.md#how-do-i-move-the-same-pipeline-between-development-and-production) · [Metadata Tables](../reference/metadata.md).

</div>
