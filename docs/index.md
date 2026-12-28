<div class="fabricops-product-page fabricops-home-page" markdown="1">

# Microsoft Fabric gives you the platform.

**Build, govern and monitor Microsoft Fabric notebook pipelines with FabricOps Starter Kit.**

[Download FabricOps](releases/index.md) · [Notebook templates](https://github.com/Voycepeh/FabricOps-Starter-Kit/tree/main/templates/notebooks) · [Guided Demo](guided-demo.md) · [Pipeline Builder](pipeline-builder.md) · [Function Reference](reference/index.md)

## Explore FabricOps features { #features }

Start with the demo orders pipeline. Engineering runs it and captures Metadata. Governance uses the observed schema and profiles to author a Data Contract. Engineering then previews that exact version in the same notebook. [Start the Guided Demo](guided-demo.md)

<div class="grid cards" markdown>

-   **Run reusable pipelines** · Live

    Run full or incremental Reads and choose overwrite, append, SCD1 or SCD2 for table Writes. Keep your project’s PySpark transformation between Read and Write.

    [Watch the notebook walkthrough](guided-demo/02-build-and-run-etl.md#watch-pipeline-template-walkthrough) · [Run Full Refresh](guided-demo/02A-full-refresh-demo.md) · [Try Incremental Append](guided-demo/02B-build-and-run-incremental-append-etl.md) · [Try SCD1 and SCD2](guided-demo/02C-build-and-run-scd-etl.md)

-   **Inspect Metadata, profiles and audit columns** · Live

    Review Pipeline Run records, catalogue entries, profiles and lineage. Inspect the audit columns and row hashes on prepared or stored outputs in the notebook examples.

    [Inspect demo Metadata](guided-demo/02A-full-refresh-demo.md#metadata-saved-by-fabricops) · [Inspect audit columns and row hashes](guided-demo/02-build-and-run-etl.md#prepared-dataframe-and-audit-columns)

-   **Assign Data Stewards and record Agreements** · Live

    Set up stewardship groups, assign accountable owners to datasets and record multi-party sharing and ownership decisions.

    [Create Stewards and an Agreement](guided-demo/01-establish-governance-context.md)

-   **Author and validate Data Contracts** · Preview

    Document what a table and its columns mean, record sensitivity, and define schema, Freshness and Data Quality Guardrails. Preview a saved Contract against the same pipeline in Dry Run.

    [Author a Contract](guided-demo/03-author-and-freeze-data-contract.md#table) · [Run the Guardrails in Dry Run](guided-demo/04-validate-frozen-data-contract.md)

-   **Assess data sensitivity with AI** · Preview

    Use profile evidence to suggest classifications for the Data Steward to review. The approved classification is recorded in the Data Contract.

    [Try a sensitivity assessment](guided-demo/03-author-and-freeze-data-contract.md#assess-sensitivity-of-the-02a-outputs)

-   **Turn business rules into PySpark Data Quality checks** · Preview

    Draft a rule from a plain-language requirement, review the proposed configuration, and see the check evaluate against demo data in Dry Run.

    [Generate a Data Quality rule](guided-demo/03-author-and-freeze-data-contract.md#data-quality-generate-rules-with-ai) · [Inspect Guardrail Results](guided-demo/04-validate-frozen-data-contract.md#check-the-results)

-   **Export an HTML Operations Dashboard** · Preview

    Generate a snapshot of Pipeline Run history from the Metadata Lakehouse and open the HTML offline. The export includes JSON and CSV.

    [Generate a dashboard snapshot](metadata-dashboard-architecture.md#generate-a-snapshot)

</div>

### Release status and work in progress

**Live** features are covered by the supported release. **Preview** features are available for evaluation. Check your installed version for availability. [Browse releases](releases/index.md)

- **Governed pipeline execution is gated** pending signed-in Fabric validation. You can try the Contract workflow through Dry Run. [See the activation boundary](guided-demo/05-activate-contracts-and-deploy.md)
- **OneLake access inventory is Preview.** The scan helps inspect access records. [Try the access inventory](solutions/effective-data-access.md)
- **The single-table Data Agent is Preview.** Multi-table support is planned. [Explore the Data Agent example](solutions/production-table-to-data-agent.md)

## Watch the FabricOps overview

See how Engineering, Governance and consumption fit together. For a runnable notebook example, [watch the Pipeline Template walkthrough](guided-demo/02-build-and-run-etl.md#watch-pipeline-template-walkthrough).

<video class="fabricops-page-video" controls preload="metadata" aria-label="FabricOps Starter Kit overview video">
  <source src="assets/FabricOps_Overview_Video_web.mp4" type="video/mp4">
  Your browser does not support embedded video. <a href="assets/FabricOps_Overview_Video_web.mp4">Open the FabricOps overview video</a>.
</video>

![Governance and Engineering working in a continuous FabricOps cycle](assets/fabricops-roles.png){ .fabricops-home-loop }

FabricOps keeps project-specific PySpark visible between governed boundaries. Governance can work from Engineering observations and profiles; Engineering can trace expectations to exact contract versions and Guardrail Results.

<div class="fabricops-foundations">
  <a class="fabricops-card fabricops-card--governance" href="governance/">
    <strong>Governance</strong>
    <small>Turn steward decisions, Data Contracts, Enrichment and Guardrails into structured metadata connected to the real engineering flow.</small>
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
    <span class="fabricops-metadata-preview__description">Prepare Microsoft Fabric, run the demo pipeline and validate Data Contracts in Dry Run. The final steps explain the gated Production workflow and consumption.</span>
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
