<div class="fabricops-product-page fabricops-home-page" markdown="1">

# Microsoft Fabric gives you the platform.

**FabricOps gives you the Plug-and-play Data Engineering and Data Governance foundations.**

[Download FabricOps](releases/index.md) · [Notebook templates](https://github.com/Voycepeh/FabricOps-Starter-Kit/tree/main/templates/notebooks) · [Guided Demo](guided-demo.md) · [Pipeline Builder](pipeline-builder.md) · [Function Reference](reference/index.md)

<video class="fabricops-page-video" controls preload="metadata" aria-label="FabricOps Starter Kit overview video">
  <source src="assets/FabricOps_Overview_Video_web.mp4" type="video/mp4">
  Your browser does not support embedded video. <a href="assets/FabricOps_Overview_Video_web.mp4">Open the FabricOps overview video</a>.
</video>

![Governance and Engineering working in a continuous FabricOps cycle](assets/fabricops-roles.png){ .fabricops-home-loop }

FabricOps keeps project-specific PySpark visible between governed boundaries. Governance can work from Engineering observations and profiles; Engineering can trace expectations to exact contract versions and Guardrail Results.

**Follow the overview** · [Configure stores and pipeline modes](engineering/pipeline-lifecycle.md#what-do-i-configure-in-my-notebook) · [Review AI suggestions](governance/ai-authoring.md#follow-one-column) · [Check approval requirements](governance/pipeline-oversight.md) · [Engineering Dashboard](metadata-dashboard-architecture.md) · [Governance Dashboard](governance-dashboard.md)

The film shows the intended workflow. Governed execution still requires [signed-in Fabric validation](maintainer/governed-pipeline-fabric-acceptance.md). The offline dashboards show recorded evidence. The Governance Dashboard withholds sample rows and restricts profile counts.

<div class="fabricops-foundations">
  <a class="fabricops-card fabricops-card--governance" href="governance/">
    <strong>Governance</strong>
    <small>Turn steward decisions, Data Contracts, Enrichment and Guardrails into structured metadata connected to the real engineering flow.</small>
    <span class="fabricops-card-media fabricops-card-media--placeholder" aria-hidden="true">Governance walkthrough coming soon</span>
    <span class="fabricops-card-video-action fabricops-card-video-action--governance">Explore Governance →</span>
  </a>
  <a class="fabricops-card fabricops-card--engineering" href="engineering/">
    <strong>Engineering</strong>
    <small>Build portable Read → Transform → Write pipelines across Lakehouses and Warehouses, with incremental processing, recovery, profiling and lineage.</small>
    <span class="fabricops-card-media" aria-hidden="true">
      <video autoplay muted loop playsinline preload="metadata">
        <source src="assets/plug-and-play-pipeline-preview.mp4" type="video/mp4">
      </video>
    </span>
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
    <span class="fabricops-metadata-preview__description">Prepare Microsoft Fabric, build the pipeline, author and preview Data Contracts, then follow the Production and consumption hand-offs.</span>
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
    <strong class="fabricops-metadata-preview__title" id="reference-documentation-title">Inspect the implemented FabricOps contracts</strong>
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
