<div class="fabricops-product-page" markdown="1">

# Governance

Manage Data Contracts: record who is accountable for a dataset, define its meaning and Guardrails, then validate the contract against the Engineering pipeline.

[![Review tab showing changes to a sample orders contract before freezing](assets/product/contract.png)](assets/product/contract.png){ .fo-screenshot }

<span id="governance-lifecycle"></span>

![Governance lifecycle from accountability to approved deployment](assets/governance-lifecycle.svg){ .fabricops-section-evidence }

## Create a Data Contract

<span id="governance-topics"></span>

<div class="fo-topics fo-governance" markdown="1">

<span id="what-is-a-data-contract"></span><span id="is-it-one-contract-per-workspace-pipeline-or-dataset"></span><span id="what-can-i-configure-inside-the-contract"></span><span id="how-do-file-backed-data-contracts-work"></span><span id="data-contract-lifecycle"></span><span id="which-governance-tools-do-i-use"></span>[:material-file-document-outline: **Data Contracts** <span>Choose a dataset, establish accountability, configure the contract and freeze a version.</span>](governance/data-contracts.md)

<span id="optional-ai-authoring-and-consumption"></span><span id="shared-dataset-sample"></span>[:material-creation: **AI-assisted authoring** <span>Suggest descriptions, Grain, classifications and Data Quality rules for steward review.</span>](governance/ai-authoring.md)

</div>

## Define data protections

<div class="fo-topics fo-governance" markdown="1">

<span id="how-do-guardrails-protect-pipeline-data"></span><span id="how-does-metadata-only-freshness-work"></span><span id="business-rules-and-data-quality"></span><span id="sensitive-data-discovery-classification-and-treatment"></span>[:material-clipboard-check-outline: **Guardrails and Data Quality** <span>Set Schema, Grain, Freshness and Data Quality checks at the Read and Write boundaries.</span>](governance/guardrails.md)

[:material-file-document-outline: **Data Quality rules** <span>Explore the supported deterministic rule types, parameters and examples.</span>](reference/dq-rules/index.md)

[:material-shield-search: **Sensitivity classification** <span>Assess disclosure risk and use the sensitivity calculator.</span>](reference/data-sensitivity-assessment.md)

[:material-shield-lock-outline: **Sensitive Data treatments** <span>Select treatments for sensitive columns before a Write.</span>](reference/sensitive-data-treatments.md)

</div>

## Validate, approve and monitor

<div class="fo-topics fo-governance" markdown="1">

<span id="how-does-this-govern-engineering-pipelines"></span><span id="what-can-i-monitor-in-power-bi"></span>[:material-shield-check-outline: **Pipeline approval and enforcement** <span>Review Dry Run evidence, activate contracts and approve the exact pipeline submission.</span>](governance/pipeline-oversight.md)

[:material-account-search-outline: **Governance Dashboard** <span>Inspect ownership, classification and recorded access.</span>](governance-dashboard.md)

</div>

Governed admission and publication remain gated pending [signed-in Fabric acceptance](maintainer/governed-pipeline-fabric-acceptance.md).

## Continue exploring

Follow the [Governance tutorial](guided-demo/01-establish-governance-context.md) to establish stewards and agreements, or [author a contract](guided-demo/03-author-and-freeze-data-contract.md) using real pipeline observations.

Read [Architecture](architecture.md) to understand how Governance and Engineering share [Metadata Tables](reference/metadata.md). Use the [Function Reference](reference/index.md) for the Governance widgets and other APIs.

</div>
