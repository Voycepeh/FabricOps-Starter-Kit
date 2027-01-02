---
hide:
  - navigation
  - toc
---

<div class="fabricops-home-page" markdown="1">

# FabricOps Starter Kit

Build data pipelines and manage Data Contracts in Microsoft Fabric.

<video class="fabricops-page-video" poster="assets/FabricOps_Overview_poster.jpg" controls playsinline preload="metadata" aria-label="FabricOps Starter Kit overview video">
  <source src="assets/FabricOps_Overview_Video_web.mp4?v=33" type="video/mp4">
  Your browser does not support embedded video. <a href="assets/FabricOps_Overview_Video_web.mp4?v=33">Open the FabricOps overview video</a>.
</video>

<div class="fabricops-home-actions" markdown="1">

[Build data pipelines](engineering.md){ .md-button .md-button--primary }
[Manage Data Contracts](governance.md){ .md-button .md-button--primary }

</div>

Engineering records what a pipeline reads and writes. Governance uses that evidence to define a Data Contract, which Engineering validates and applies at pipeline boundaries.

<div class="fo-paths" markdown="1">

<section markdown="1">

## [Engineering](engineering.md)

<div class="fo-topics fo-engineering" markdown="1">

[:material-database-cog-outline: **Build a pipeline** <span>Explore the 02 notebook, configure stores and start building.</span>](engineering/pipeline-lifecycle.md)

[:material-swap-horizontal: **Read, transform and write** <span>Choose sources, processing strategies and targets.</span>](engineering/read-write.md)

[:material-code-tags: **Pipeline Builder skill** <span>Generate a project-specific notebook using a coding agent.</span>](pipeline-builder.md)

[:material-chart-timeline-variant: **Engineering Dashboard** <span>Check run times, volumes and failures.</span>](metadata-dashboard-architecture.md)

</div>

</section>

<section markdown="1">

## [Governance](governance.md)

<div class="fo-topics fo-governance" markdown="1">

[:material-file-document-outline: **Create a Data Contract** <span>Connect stewardship, schema, descriptions and Guardrails.</span>](governance/data-contracts.md)

[:material-clipboard-check-outline: **Define Guardrails** <span>Set Data Quality rules, sensitivity and treatments with optional AI assistance.</span>](governance/guardrails.md)

[:material-shield-check-outline: **Validate and approve pipelines** <span>See how contracts return to Engineering for enforcement.</span>](governance/pipeline-oversight.md)

[:material-account-search-outline: **Governance Dashboard** <span>Review ownership, classification and access.</span>](governance-dashboard.md)

</div>

</section>

</div>

<div class="fo-supporting-links" markdown="1">

## Explore FabricOps in more depth

[**Guided Demo**](guided-demo.md) · Run the complete workflow with the demo notebooks and data.

[**Download FabricOps**](releases/index.md) · Get the Python package; browse [notebook templates](https://github.com/Voycepeh/FabricOps-Starter-Kit/tree/main/templates/notebooks) and [demo assets](https://github.com/Voycepeh/FabricOps-Starter-Kit/tree/main/templates/DemoData).

[**Architecture**](architecture.md) · See how Governance, Engineering and Consumption workspaces connect.

[**Metadata Tables**](reference/metadata.md) · Explore the interactive map, relationships and schemas.

[**Reference Documentation**](reference/resources.md) · Look up functions, processing modes, rules and terminology.

[**Maintainer documentation**](maintainer/public-api-architecture.md) · Understand the implementation, call flows and release workflow.

</div>

</div>
