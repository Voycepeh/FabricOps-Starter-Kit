<div class="fabricops-product-page" markdown="1">

# Governance

**Define what trustworthy data means, record the decision in a Data Contract, validate it against the real pipeline, and control where that exact version can be used.**

<div class="fabricops-status-row">
  <span class="fabricops-release-status fabricops-release-status--live">Stewards and Agreements: Live</span>
  <span class="fabricops-release-status fabricops-release-status--preview">Contract authoring and activation: Preview</span>
  <span class="fabricops-release-status fabricops-release-status--preview">Governed execution: gated</span>
</div>

## Governance topics

| Topic | Decisions and controls |
| --- | --- |
| [Data Contracts and Activation](governance/data-contracts.md) | <span id="what-is-a-data-contract"></span>[Contract definition](governance/data-contracts.md#what-is-a-data-contract) · <span id="is-it-one-contract-per-workspace-pipeline-or-dataset"></span>[Dataset and workspace scope](governance/data-contracts.md#is-it-one-contract-per-workspace-pipeline-or-dataset) · <span id="what-can-i-configure-inside-the-contract"></span>[Contract settings](governance/data-contracts.md#what-can-i-configure-inside-the-contract) · <span id="how-do-file-backed-data-contracts-work"></span>[File-backed contracts](governance/data-contracts.md#how-do-file-backed-data-contracts-work) · <span id="data-contract-lifecycle"></span>[Freeze, validate and activate](governance/data-contracts.md#data-contract-lifecycle) · <span id="which-governance-tools-do-i-use"></span>[Governance widgets](governance/data-contracts.md#which-governance-tools-do-i-use) |
| [Guardrails and Data Quality](governance/guardrails.md) | <span id="how-do-guardrails-protect-pipeline-data"></span>[Read and Write checks](governance/guardrails.md#how-do-guardrails-protect-pipeline-data) · <span id="how-does-metadata-only-freshness-work"></span>[Freshness](governance/guardrails.md#how-does-metadata-only-freshness-work) · <span id="business-rules-and-data-quality"></span>[Business rules and Data Quality](governance/guardrails.md#business-rules-and-data-quality) · <span id="sensitive-data-discovery-classification-and-treatment"></span>[Sensitive data decisions](governance/guardrails.md#sensitive-data-discovery-classification-and-treatment) |
| [Data Sensitivity and Classification](reference/data-sensitivity-assessment.md) | Assess disclosure risk and use the sensitivity calculator. |
| [Sensitive Data Treatments](reference/sensitive-data-treatments.md) | Choose a treatment and check how it affects a governed Write. |
| [AI-Assisted Authoring](governance/ai-authoring.md) | <span id="optional-ai-authoring-and-consumption"></span>[AI setup, costs and review](governance/ai-authoring.md#optional-ai-authoring-and-consumption) · <span id="shared-dataset-sample"></span>[Shared dataset samples](governance/ai-authoring.md#shared-dataset-sample) |
| [Pipeline Approval and Monitoring](governance/pipeline-oversight.md) | <span id="how-does-this-govern-engineering-pipelines"></span>[Pipeline modes](governance/pipeline-oversight.md#how-does-this-govern-engineering-pipelines) · <span id="what-can-i-monitor-in-power-bi"></span>[Power BI monitoring](governance/pipeline-oversight.md#what-can-i-monitor-in-power-bi) |
| [Governance Dashboard](governance-dashboard.md) | Find a stewardship group, inspect its tables and compare approved use with observed access. |

## Governance lifecycle

Governance freezes a Data Contract for a dataset. Engineering validates the frozen version in Dry Run. Governance then activates the selected version and reviews the saved pipeline submission. Engineering deploys the approved notebook.

Governed execution remains gated pending [signed-in Fabric acceptance](maintainer/governed-pipeline-fabric-acceptance.md).

![Governance lifecycle from accountability to approved deployment](assets/governance-lifecycle.svg){ .fabricops-section-evidence }

For a walkthrough, start with [Establish Governance Context](guided-demo/01-establish-governance-context.md). For pipeline behavior, see [Governance and Source Evaluation](engineering/governance.md).

</div>
