<div class="fabricops-product-page fabricops-home-page" markdown="1">

# FabricOps Starter Kit

Build PySpark pipelines in Microsoft Fabric and use Data Contracts to define how teams can share and use data.

<video class="fabricops-page-video" poster="assets/FabricOps_Overview_poster.jpg" controls playsinline preload="metadata" aria-label="FabricOps Starter Kit overview video">
  <source src="assets/FabricOps_Overview_Video_web.mp4?v=33" type="video/mp4">
  Your browser does not support embedded video. <a href="assets/FabricOps_Overview_Video_web.mp4?v=33">Open the FabricOps overview video</a>.
</video>

[Download FabricOps](releases/index.md) · [Guided Demo](guided-demo.md) · [Pipeline Builder](pipeline-builder.md)

**Follow the overview** · [Configure stores and pipeline modes](engineering/pipeline-lifecycle.md#what-do-i-configure-in-my-notebook) · [Review AI suggestions](governance/ai-authoring.md#follow-one-column) · [Check approval requirements](governance/pipeline-oversight.md) · [Engineering Dashboard](metadata-dashboard-architecture.md) · [Governance Dashboard](governance-dashboard.md)

The film shows the intended workflow. Governed execution still requires [signed-in Fabric validation](maintainer/governed-pipeline-fabric-acceptance.md). The offline dashboards show recorded evidence. The Governance Dashboard withholds sample rows and restricts profile counts.

<div class="fabricops-foundations">
  <a class="fabricops-card fabricops-card--governance" href="governance/">
    <strong>Governance</strong>
    <small>Assign data stewards, review AI suggestions and define Guardrails in a Data Contract.</small>
    <span class="fabricops-card-video-action fabricops-card-video-action--governance">Explore Governance →</span>
  </a>
  <a class="fabricops-card fabricops-card--engineering" href="engineering/">
    <strong>Engineering</strong>
    <small>Read from Lakehouses and Warehouses, transform data in PySpark and track each pipeline run.</small>
    <span class="fabricops-card-video-action">Explore Engineering →</span>
  </a>
</div>

<div class="fabricops-home-preview-grid">

<a class="fabricops-metadata-preview fabricops-architecture-preview" href="architecture/" aria-label="Explore the FabricOps Architecture">
  <span class="fabricops-metadata-preview__body">
    <span class="fabricops-metadata-preview__eyebrow">Architecture</span>
    <strong class="fabricops-metadata-preview__title">See how FabricOps fits together</strong>
    <span class="fabricops-metadata-preview__description">Explore central Governance, connected Engineering workspaces, project-specific Fabric Consumption, and external data flows.</span>
    <span class="fabricops-metadata-preview__action">Explore Architecture <span aria-hidden="true">→</span></span>
  </span>
  <span class="fabricops-metadata-preview__image" aria-hidden="true">
    <img src="assets/fabricops-workspace-operating-model.svg" alt="" loading="eager" decoding="async">
  </span>
</a>

<a class="fabricops-metadata-preview" href="reference/metadata/" aria-label="Explore the interactive FabricOps metadata tables map">
  <span class="fabricops-metadata-preview__body">
    <span class="fabricops-metadata-preview__eyebrow">Interactive reference</span>
    <strong class="fabricops-metadata-preview__title">Explore the Metadata Tables map</strong>
    <span class="fabricops-metadata-preview__description">See how Governance and Engineering tables connect, then inspect their keys, relationships and schemas.</span>
    <span class="fabricops-metadata-preview__action">Open interactive map <span aria-hidden="true">→</span></span>
  </span>
  <span class="fabricops-metadata-preview__image" aria-hidden="true">
    <img src="assets/fabricops-metadata-approved.svg" alt="" loading="lazy" decoding="async">
  </span>
</a>

<a class="fabricops-metadata-preview fabricops-guided-preview" href="guided-demo/" aria-label="Start the seven-step FabricOps Guided Demo">
  <span class="fabricops-metadata-preview__body">
    <span class="fabricops-metadata-preview__eyebrow">Guided Demo</span>
    <strong class="fabricops-metadata-preview__title">Run the seven-step FabricOps workflow</strong>
    <span class="fabricops-metadata-preview__description">Set up a workspace, run a pipeline and create a Data Contract using the demo data.</span>
    <span class="fabricops-metadata-preview__action">Start Guided Demo <span aria-hidden="true">→</span></span>
  </span>
  <span class="fabricops-metadata-preview__image" aria-hidden="true">
    <img src="assets/fabricops-seven-step-lifecycle.png" alt="" loading="eager" decoding="async">
  </span>
</a>

</div>

<section class="fabricops-metadata-preview fabricops-resource-preview" aria-labelledby="download-fabricops-title">
  <span class="fabricops-metadata-preview__body">
    <span class="fabricops-metadata-preview__eyebrow">Download FabricOps</span>
    <strong class="fabricops-metadata-preview__title" id="download-fabricops-title">Get the package, notebooks, and demo assets</strong>
    <span class="fabricops-metadata-preview__description">Install the Python package, reuse the notebook templates, and download the demo data used by the Guided Demo.</span>
  </span>
  <nav class="fabricops-preview-menu" aria-label="Download FabricOps resources">
    <a href="releases/">Releases <small>Python package</small></a>
    <a href="https://github.com/Voycepeh/FabricOps-Starter-Kit/tree/main/templates/notebooks">Notebook Templates</a>
    <a href="https://github.com/Voycepeh/FabricOps-Starter-Kit/tree/main/templates/DemoData">Demo Assets</a>
  </nav>
</section>

<section class="fabricops-metadata-preview fabricops-resource-preview" aria-labelledby="reference-documentation-title">
  <span class="fabricops-metadata-preview__body">
    <span class="fabricops-metadata-preview__eyebrow">Reference Documentation</span>
    <strong class="fabricops-metadata-preview__title" id="reference-documentation-title">Look up functions and Guardrails</strong>
    <span class="fabricops-metadata-preview__description">Explore public functions, Data Quality rules, PySpark guidance, canonical terminology, and the maintainer Call Flow Dashboard.</span>
  </span>
  <nav class="fabricops-preview-menu" aria-label="FabricOps reference documentation">
    <a href="reference/">Function Reference</a>
    <a href="reference/dq-rules/">Data Quality Rules</a>
    <a href="reference/pyspark-transformation/">PySpark Transformation</a>
    <a href="glossary/">Glossary</a>
    <a href="assets/public-function-call-flows-dashboard.html">Call Flow Dashboard <small>Maintainer</small></a>
  </nav>
</section>

</div>
