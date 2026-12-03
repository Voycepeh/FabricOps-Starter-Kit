<!-- GENERATED FILE: edit docs/reference/_data/glossary.json or scripts/generate_glossary_page.py -->

# FabricOps glossary

This glossary is the canonical terminology source for FabricOps documentation. When a term is repeated elsewhere in the repository, its meaning should come from `docs/reference/_data/glossary.json` rather than being independently redefined.

Terms are grouped by where their meaning comes from: FabricOps, Microsoft Fabric, Data Governance, or Data Engineering.

<details>
<summary>
<strong>FabricOps concepts</strong><br>
<span>Terms that describe how FabricOps implements its governed engineering practice. These definitions are the FabricOps meaning used throughout this repository.</span>
</summary>

<details id="fabricops-starter-kit">
<summary><strong>FabricOps Starter Kit</strong> — A lightweight governed engineering framework for Microsoft Fabric.</summary>
<p>FabricOps packages reusable notebooks, governed read/write orchestration, Data Contracts, Data Agreements, and shared metadata so teams can run governed Fabric pipelines without rebuilding the same engineering and governance plumbing.</p>
</details>

<details id="data-agreement">
<summary><strong>Data Agreement</strong> — A versioned agreement among affected Data Stewards covering sharing terms, ownership transfers or multi-steward resolution.</summary>
<p>Every dataset resolves to one accountable Data Steward. Complete same-steward lineage inherits that owner without an Agreement. A change of steward or a combination of different stewards requires a Data Agreement in METADATA_DATA_AGREEMENT, recording all participants, their source table/column contributions, responsibilities and independent approvals, and one final accountable steward. Existing sharing terms and exact Contract Activation associations remain supported.</p>
<p><strong>Also known as:</strong> data agreements, dataset stewardship agreement</p>
</details>

<details id="data-contract">
<summary><strong>Data Contract</strong> — A versioned set of governed expectations for one table or file-backed dataset.</summary>
<p>A Data Contract references exactly one registered Catalogue asset through asset_workspace_id, table_id and asset_type, and freezes Schema, descriptive Enrichment and executable Guardrails in METADATA_DATA_CONTRACT.contract_payload_json. Physical tables preserve canonical Table IDs; file-backed datasets use a stable file source identity. Draft becomes Frozen and stays immutable. METADATA_DATA_CONTRACT_ACTIVATION retains exact physical selections. Pipeline Activation separately approves Engineering read/write processing parameters and source authorizations; processing is not authored in a Data Contract.</p>
<p><strong>Also known as:</strong> data contracts</p>
</details>

<details id="pipeline-promotion">
<summary><strong>Pipeline Promotion</strong> — A reviewed immutable notebook implementation and separate Governed item for one execution workspace.</summary>
<p>Finalize displays the saved Dry Run submission and explicit Engineering deployment/recovery controls. Engineering deploys a complete notebook snapshot independently approved in METADATA_PIPELINE_ACTIVATION, then conditionally selects a new immutable version in METADATA_PIPELINE_REGISTRY. Runtime freeze binds executable code, parameter cells and behavior configuration; Markdown, outputs, execution counts and transient execution metadata may change. Rollback creates a newly approved version; restoration repairs the active implementation after explicit Governance authorization and preservation of modified content. Active Contracts resolve independently per physical operation. Governed admission remains blocked pending signed-in Fabric acceptance.</p>
</details>

<details id="pipeline-submission">
<summary><strong>Pipeline Submission</strong> — A complete saved-notebook and Dry Run package automatically saved by Engineering.</summary>
<p>A canonical digest binds the source notebook, exact promoted snapshot, tested and approved physical operations, setup parameters, Contract evidence and recorded Dry Run. A digest establishes identity, not the truth of testing claims. Governance selects the saved submission directly from Metadata Lakehouse Files; Review retains an immutable copy under its own identity. No file transfer is required.</p>
</details>

<details id="pipeline-approval">
<summary><strong>Pipeline Approval</strong> — An independent Governance decision binding one exact Pipeline Submission.</summary>
<p>METADATA_PIPELINE_ACTIVATION records immutable imports and append-only conditional decisions, reviewer identity, policy review evidence, revisions, expiration and recovery intent. Approval and Engineering deployment are distinct records and identities.</p>
</details>

<details id="pipeline-registry">
<summary><strong>Pipeline Registry</strong> — Immutable per-workspace Pipeline Promotion versions with at most one active version per workspace/Pipeline ID.</summary>
<p>METADATA_PIPELINE_REGISTRY retains Engineering deployment versions, complete snapshot references, physical operation bindings and exact Governance approval/submission identities. Registry status is not authorization. Current Contract Activations resolve independently for each new run. Governance owns all metadata and Engineering has scoped write permissions.</p>
</details>

<details id="pipeline-execution-plan">
<summary><strong>pipeline execution plan</strong> — The validated execution decisions shared by every Read and Write in one pipeline run.</summary>
<p>Internal run authority fixes the execution mode, stable pipeline identity and workspace destinations. Dry Run and Ungoverned discover participants from operations; Governed pins activated contracts and a workspace revision. Public Read and Write calls use the execution session automatically.</p>
</details>

<details id="dry-run">
<summary><strong>Dry Run</strong> — A real-data preview that never persists target or operational state.</summary>
<p>Dry Run performs real source reads, transformations, profiling and applicable validation. A frozen Data Contract may be selected for validation, but target data, processing state, lineage, profiles and execution metadata are not persisted.</p>
</details>

<details id="ungoverned">
<summary><strong>Ungoverned</strong> — Pipeline execution with real writes and no Data Contract requirement.</summary>
<p>Ungoverned performs real reads and writes while retaining profiling, lineage and operational metadata. Contract-dependent checks are skipped. Writes to a table already governed in the current environment are blocked so activated protections cannot be bypassed.</p>
</details>

<details id="governed">
<summary><strong>Governed</strong> — Pipeline execution with real writes and activated Data Contracts enforced.</summary>
<p>Governed requires independently activated workspace/Table ID Data Contracts, a Governance-approved saved submission and the exact Engineering-deployed notebook snapshot. Runtime admission and publication currently fail closed pending signed-in Fabric acceptance; saved-definition checks cannot prove the identity of code already executing, and imported dependencies are not frozen.</p>
</details>

<details id="enrichment">
<summary><strong>Enrichment</strong> — Descriptive business and governance metadata added to a governed table or column.</summary>
<p>FabricOps Enrichment stores descriptions, Grain description, and information classifications inside METADATA_DATA_CONTRACT.contract_payload_json for an exact Data Contract version. It adds context but does not enforce pipeline behaviour; runtime requirements belong in Guardrails.</p>
<p><strong>Also known as:</strong> metadata enrichment, enrich metadata</p>
</details>

<details id="guardrails">
<summary><strong>Guardrails</strong> — Versioned rules that FabricOps checks during governed pipeline execution.</summary>
<p>Executable definitions in METADATA_DATA_CONTRACT.contract_payload_json enforce Schema, Freshness, Data Quality and Sensitive Data treatment as applicable. Grain enforcement is a managed Data Quality uniqueness rule with non-null keys. Read evaluates Freshness, Schema and DQ; Write evaluates Schema, Sensitive Data and DQ after the independent pipeline Source Drift decision. Schema and Sensitive Data failures block; Grain, Freshness and other DQ rules follow Warn/Block policy. Source Drift policy belongs to setup_pipeline().</p>
<p><strong>Also known as:</strong> guardrail</p>
</details>

<details id="enforcement">
<summary><strong>Enforcement</strong> — Evaluating active Guardrails during a pipeline run and applying their configured action.</summary>
<p>FabricOps orchestrate_read() and orchestrate_write() resolve the selected Data Contract and run its Guardrails at the relevant boundary. Schema violations and Sensitive Data treatment failures block; Grain, Freshness and Data Quality follow their saved Warn or Block action. Source Drift follows the independent setup_pipeline() policy. Live stops when an applicable configured Guardrail blocks or cannot execute; disabled optional checks do not impose additional requirements.</p>
<p><strong>Also known as:</strong> runtime enforcement, enforce</p>
</details>

<details id="guardrail-result">
<summary><strong>Guardrail Result</strong> — The outcome of a Guardrail evaluation during a pipeline run.</summary>
<p>FabricOps persists summary outcomes in METADATA_GUARDRAIL_RESULTS and returns stage results through orchestrate_read() and orchestrate_write(), so Engineering can inspect what passed, warned, or blocked.</p>
<p><strong>Also known as:</strong> guardrail results</p>
</details>

<details id="governance-as-code">
<summary><strong>Governance as Code</strong> — Representing governance decisions as structured metadata that engineering can directly use.</summary>
<p>FabricOps stores Data Agreements, Data Contracts, Enrichment, and Guardrails as structured metadata. Governed pipelines resolve that same metadata during validation and execution instead of relying only on separate prose documentation.</p>
</details>

<details id="configuration-driven-engineering">
<summary><strong>Configuration-driven Engineering</strong> — Keeping reusable pipeline logic separate from workspace-specific Fabric configuration.</summary>
<p>00_env_config maps logical stores to the Fabric items for the active workspace. The same 02_pipeline can therefore move between workspaces without hard-coded workspace IDs, item IDs, paths, or endpoints throughout the notebook.</p>
<p><strong>Also known as:</strong> config-driven engineering</p>
</details>

<details id="read-transform-write">
<summary><strong>Read / Transform / Write</strong> — The three user-facing stages of the standard 02_pipeline: Read, Transform, and Write.</summary>
<p>Read uses FabricOps governed read orchestration, Transform contains project-owned PySpark logic, and Write uses governed write orchestration. Source and target describe dataset roles, not additional notebook stages.</p>
<p><strong>Also known as:</strong> Read → Transform → Write, RTW</p>
</details>

<details id="full-dataset">
<summary><strong>Full Dataset</strong> — A read that loads the complete selected source dataset for the run.</summary>
<p>FabricOps returns the complete selected source without a project-owned source filter or incremental scope.</p>
</details>

<details id="load-strategy">
<summary><strong>Load Strategy</strong> — The governed method used to write a target table.</summary>
<p>FabricOps supports five write strategies: overwrite, append_all, append_new_only, scd1 and scd2. Engineering selects read mode independently; business keys are needed only for SCD.</p>
<p><strong>Also known as:</strong> write strategy</p>
</details>

<details id="source-drift">
<summary><strong>Source Drift</strong> — Pipeline-owned complete-source change observation against confirmed physical-source history.</summary>
<p>setup_pipeline independently configures Source Drift enablement, interval and blocking. Due Reads capture complete physical-source SHA256 hash multiplicities, regardless of profiling limits or query/incremental scope. Authored validated keys permit exact modified-row counts; unkeyed comparisons retain content multiplicities without pairing unrelated rows. Pure additions do not block normal incremental ETL. Configured blocking applies to removals, modifications, typed-schema changes and unavailable observations. All source decisions precede Write. the operational Processing State table accepts shared physical-source snapshots only after successful finalization and verified required publications under a Serializable conditional update. Data Contracts do not own Source Drift execution policy.</p>
</details>

<details id="writer-ownership">
<summary><strong>Writer Ownership</strong> — The rule that one governed target table_id has one owning notebook writer.</summary>
<p>FabricOps records the logical writer notebook for a governed target. Pipeline execution rejects a conflicting writer so independent pipelines do not write the same governed table with different assumptions.</p>
<p><strong>Also known as:</strong> single writer</p>
</details>

<details id="data-catalogue">
<summary><strong>Data Catalogue</strong> — The canonical metadata registry for table and file assets and their columns.</summary>
<p>The FabricOps Data Catalogue keeps one current entry per physical workspace, Table ID and asset type. It stores asset location, the latest observed column definitions and Engineering processing information used by profiling and Contract authoring.</p>
<p><strong>Also known as:</strong> Data Catalogue</p>
</details>

<details id="freshness">
<summary><strong>Freshness</strong> — A Guardrail that checks whether source data is current enough for the governed expectation.</summary>
<p>Freshness explicitly uses physical update metadata or a configured timestamp column with an age threshold and Warn/Block policy. Metadata describes the full physical dataset; file selectors use the oldest modification time across resolved data files, while supported table metadata uses physical data-update history. Column aggregation may scan data and explicitly targets the full dataset or incremental batch. Empty, inaccessible, unsupported and invalid evidence is reported without switching methods. Historical profiles never authorize freshness. File modification time is not business-event time.</p>
<p><strong>Also known as:</strong> Freshness Guardrail</p>
</details>

<details id="grain">
<summary><strong>Grain</strong> — The column or column combination that uniquely identifies a row at the table's intended level of detail.</summary>
<p>Grain description and row-key selection are authored in the Table tab. Enabling enforcement adds one managed GRAIN — Uniqueness rule to Data Quality, defaulting to Block. The DQ uniqueness engine rejects null key components and duplicate combinations within returned Read rows or prepared Write input. Discovery does not enable enforcement. Grain is evaluated and recorded once through DQ, without a standalone Grain result. Resulting-table uniqueness for Append or SCD is not guaranteed; SCD2 history needs a version-aware row key.</p>
<p><strong>Also known as:</strong> row grain</p>
</details>

<details id="orchestrate-read">
<summary><strong>orchestrate_read()</strong> — The FabricOps orchestrator for reading a source and running the configured read-side governance checks.</summary>
<p>orchestrate_read() resolves the source, reads it through the appropriate FabricOps I/O path, and runs the applicable read-side checks before returning data and inspection outputs to the notebook.</p>
<p><strong>Also known as:</strong> governed read, read orchestrator</p>
</details>

<details id="orchestrate-write">
<summary><strong>orchestrate_write()</strong> — The FabricOps orchestrator for validating and writing one governed target.</summary>
<p>orchestrate_write() runs the applicable write-side checks, applies the governed load strategy, writes the target through FabricOps I/O, and records the resulting metadata only after the write succeeds.</p>
<p><strong>Also known as:</strong> governed write, write orchestrator</p>
</details>

<details id="contract-status">
<summary><strong>Contract Status</strong> — The lifecycle state of a Data Contract version: Draft, Frozen, or Activated.</summary>
<p>A Draft can be edited, a Frozen version is immutable and ready for validation, and an Activated frozen version is approved for Live use and linked to a Data Agreement version.</p>
<p><strong>Also known as:</strong> Draft, Frozen, Activated</p>
</details>

<details id="business-rule">
<summary><strong>Business Rule</strong> — A human-readable requirement that describes how governed data should behave.</summary>
<p>FabricOps can translate a Business Rule into the smallest deterministic Data Quality rules it can resolve, falling back to a custom PySpark boolean expression when needed.</p>
<p><strong>Also known as:</strong> business rules</p>
</details>

<details id="information-classification">
<summary><strong>Information Classification</strong> — A descriptive label that records the sensitivity or governance meaning of a table or column.</summary>
<p>FabricOps stores Information Classification as Enrichment. It provides governance context but does not apply masking, tokenization, bucketing, removal, or other runtime treatment by itself.</p>
<p><strong>Also known as:</strong> classification</p>
</details>

<details id="data-sensitivity-assessment">
<summary><strong>Data Sensitivity Assessment</strong> — AI-only advisory classification of column meaning and combined dataset disclosure risk from existing profile context.</summary>
<p>Data Sensitivity Assessment uses one versioned AI skill and response schema for embedded Fabric AI and manual external prompt/JSON assessment. It reuses existing profiles and permitted context without scanning Engineering sources. The same Data Contract editor reviews both methods; assessment identity binds external results to the current review. Apply to draft stages final descriptive Enrichment and sample-free assessment provenance; Save draft persists both inside the Contract payload and Freeze requires its accountable Data Steward (Lead). Only reviewed frozen Contract history supports supplemental steward guidance. Missing AI remains incomplete; routine Read, Write and profile_table do not run advisory classification.</p>
</details>

<details id="processing-state">
<summary><strong>Processing State</strong> — Typed source observations, accepted checkpoints, Source Drift baselines and publication receipts.</summary>
<p>The operational Processing State table holds incremental source observations/checkpoints and target-specific publication receipts, plus immutable source_snapshot manifests, distributed source_row_evidence hash multiplicities, shared source_drift_baseline heads and immutable source_snapshot_acceptance history. Checkpoints follow verified target publication; Source Drift heads wait for successful whole-run finalization and all required verified publications. Historical rows remain retained.</p>
</details>

<details id="source-observation">
<summary><strong>Source Observation</strong> — Captured source state for incremental execution, Source Drift or full physical-source comparison.</summary>
<p>Source Observation captures incremental source state or complete physical-source hash evidence for pipeline-owned Source Drift. Disabled Source Drift adds no observation scan. Complete-source observation is independent of profiling limits and SQL/incremental predicates. the operational Processing State table retains source_snapshot manifests, source_row_evidence multiplicities, source_drift_baseline heads and immutable source_snapshot_acceptance history. Source Drift acceptance waits for successful finalization and verified required publications; incremental checkpoint acceptance remains tied to publication receipts.</p>
<p><strong>Also known as:</strong> source observations</p>
</details>

<details id="table-profiling-policy">
<summary><strong>table profiling policy</strong> — Engineering-owned pipeline settings for independent Standard Profiling, Grain Discovery and Frequency Profiling.</summary>
<p>setup_pipeline configures Standard enablement and interval, optional bounded selection, and opt-in first-completion Grain Discovery and Frequency Profiling. Approved notebook packages retain these settings. METADATA_PIPELINE_RUN records shared physical-table completion history linked to METADATA_DATA_PROFILED and METADATA_DATA_PROFILED_FREQUENCY snapshots. Saved bounded results identify their sample scope and never drive Guardrails, Source Observation or checkpoints. Data Contracts contain governance definitions without profiling schedules.</p>
</details>

<details id="data-sample">
<summary><strong>data sample</strong> — A bounded set of up to eight intact rows published into METADATA_DATA_SAMPLE for one Standard profile snapshot.</summary>
<p>Engineering can capture at most 32 candidates only when Standard profiling runs, then select up to eight diverse complete rows locally. Governance reuses the exact matching Metadata sample for previews, Data Quality authoring and reviewer-triggered AI. Samples may contain sensitive raw values and require scoped Metadata access. They are previews, never population statistics.</p>
<p><strong>Also known as:</strong> dataset sample</p>
</details>

<details id="lineage">
<summary><strong>Lineage</strong> — Source-to-output dependencies captured for each prepared Write within a pipeline Run.</summary>
<p>FabricOps stores automatic Spark column dependencies and expression/operator steps in METADATA_PIPELINE_RUN.operations[].lineage. Each output records complete, partial or unknown coverage and explicit gaps. The graph describes the Write input; operation publication status determines whether it was published. Typed table/file participation remains separate in operations and source_assets. Finalization materializes scalar dependency facts in METADATA_DATA_LINEAGE for reporting; lineage_version=1 distinguishes them from unchanged historical participation rows.</p>
<p><strong>Also known as:</strong> data lineage</p>
</details>

<details id="table-id">
<summary><strong>table_id</strong> — The shared FabricOps identifier for a table or file asset, distinguished by asset_type.</summary>
<p>Operational metadata uses table_id for both TABLE and FILE assets. Tables preserve their existing IDs; files reuse their stable physical selector identity. Column IDs derive from the asset identity and normalized column name. Contracts, activations and new Pipeline Run operations use the same table_id and asset_type fields, with asset_workspace_id in physical bindings and file selectors. Released JSON keeps its original bytes and hashes and is interpreted when read.</p>
<p><strong>Also known as:</strong> table ID</p>
</details>

<details id="effective-data-access">
<summary><strong>Effective Data Access</strong> — The resolved access people have to Fabric data after combining supported access paths.</summary>
<p>Effective data access requires validating applicable item access, data permissions and identity membership. The OneLake scanner inventories observed assignments and supplied memberships; its UNVERIFIED rows do not establish effective access.</p>
<p><strong>Also known as:</strong> effective access</p>
</details>

</details>

<details>
<summary>
<strong>Microsoft Fabric concepts</strong><br>
<span>Microsoft Fabric terms. Definitions follow Microsoft terminology where possible and link to the relevant Microsoft Learn documentation.</span>
</summary>

<details id="microsoft-fabric">
<summary><strong>Microsoft Fabric</strong> — Microsoft's end-to-end analytics platform for data ingestion, transformation, real-time processing, analytics, and reporting.</summary>
<p>Microsoft Fabric is an end-to-end analytics platform that brings together data ingestion, transformation, real-time processing, analytics, and reporting through integrated Fabric workloads over a shared data and compute foundation.</p>
<p><strong>Microsoft Learn:</strong> <a href="https://learn.microsoft.com/en-us/fabric/fundamentals/microsoft-fabric-overview">Official documentation</a></p>
</details>

<details id="workspace">
<summary><strong>Workspace</strong> — A collaborative container that brings related Fabric items together and controls access to them.</summary>
<p>A Microsoft Fabric Workspace is a collection of items in a shared environment designed for collaboration. It acts as a container for items such as lakehouses, warehouses, notebooks, semantic models, and reports, and provides controls for who can access them. FabricOps stores the physical table or file workspace as asset_workspace_id and uses separate workspace fields for execution, Contract authoring evidence and notebook audit. Names are labels; global Data Contract identity does not include workspace.</p>
<p><strong>Microsoft Learn:</strong> <a href="https://learn.microsoft.com/en-us/fabric/fundamentals/workspaces">Official documentation</a></p>
<p><strong>Also known as:</strong> workspaces</p>
</details>

<details id="lakehouse">
<summary><strong>Lakehouse</strong> — A Fabric data item that combines data-lake storage with warehouse-style querying for structured and unstructured data.</summary>
<p>A Lakehouse in Microsoft Fabric stores structured and unstructured data in one location using Delta Lake and supports analysis through both Apache Spark and SQL without requiring the data to be moved between separate systems.</p>
<p><strong>Microsoft Learn:</strong> <a href="https://learn.microsoft.com/en-us/fabric/data-engineering/lakehouse-overview">Official documentation</a></p>
<p><strong>Also known as:</strong> Lakehouses</p>
</details>

<details id="warehouse">
<summary><strong>Warehouse</strong> — A Fabric relational warehouse item for structured data with full transactional T-SQL capabilities.</summary>
<p>A Warehouse in Microsoft Fabric is an enterprise-scale relational warehouse on a data-lake foundation. It is designed for structured analytics and SQL-first data warehousing workloads and supports full transactional T-SQL capabilities.</p>
<p><strong>Microsoft Learn:</strong> <a href="https://learn.microsoft.com/en-us/fabric/data-warehouse/data-warehousing">Official documentation</a></p>
<p><strong>Also known as:</strong> Warehouses</p>
</details>

<details id="notebook">
<summary><strong>Notebook</strong> — A Fabric code item and web-based interactive surface for developing and running data, Spark, and machine-learning workloads.</summary>
<p>A Microsoft Fabric Notebook is a primary code item and web-based interactive surface used to write and execute code, combine code with Markdown and visualizations, and develop data engineering, Apache Spark, and machine-learning workloads.</p>
<p><strong>Microsoft Learn:</strong> <a href="https://learn.microsoft.com/en-us/fabric/data-engineering/how-to-use-notebook">Official documentation</a></p>
<p><strong>Also known as:</strong> notebooks, Fabric notebook</p>
</details>

<details id="scheduled-refresh">
<summary><strong>scheduled refresh</strong> — The Microsoft Fabric schedule configured to run a notebook.</summary>
<p>FabricOps reads notebook schedule metadata from Fabric. It is operational metadata, not a Data Contract setting, and is separate from the Freshness expectation for source data.</p>
<p><strong>Microsoft Learn:</strong> <a href="https://learn.microsoft.com/en-us/rest/api/fabric/core/job-scheduler/list-item-schedules">Official documentation</a></p>
<p><strong>Also known as:</strong> notebook schedule</p>
</details>

<details id="medallion-architecture">
<summary><strong>Medallion Architecture</strong> — A layered data architecture that progressively improves data from Bronze raw data through Silver validated and enriched data to Gold curated data.</summary>
<p>In Microsoft Fabric, Medallion Architecture organizes data into Bronze, Silver, and Gold layers so data becomes progressively more reliable and useful as it moves from raw ingestion through validation and enrichment to curated consumption. Fabric implementations can use Lakehouses, Warehouses, or a combination of Fabric data stores for these layers.</p>
<p><strong>Microsoft Learn:</strong> <a href="https://learn.microsoft.com/en-us/fabric/onelake/onelake-medallion-lakehouse-architecture">Official documentation</a></p>
<p><strong>Also known as:</strong> medallion architecture design</p>
</details>

</details>

<details>
<summary>
<strong>Data Governance concepts</strong><br>
<span>Established governance terms used by FabricOps. The definitions keep their broader governance meaning and describe FabricOps usage only where relevant.</span>
</summary>

<details id="metadata">
<summary><strong>Metadata</strong> — Information that describes data and its technical, business, governance, or operational context.</summary>
<p>FabricOps metadata includes table and column structure, profiles, lineage, stewardship, agreements, contracts, enrichment, guardrails, and pipeline observations.</p>
</details>

<details id="data-steward">
<summary><strong>Data Steward</strong> — A person or role responsible for maintaining the meaning, quality expectations, governance rules, classification, and appropriate use of data.</summary>
<p>An accountable business lead responsible for governance, quality and management of data. FabricOps assigns datasets to a stable stewardship team ID led by a Data Steward (Lead). Members act as Data Managers and prepare work. Only the Lead approves Contracts, classifications and stewardship transfers; explicit Member delegation is restricted to access/sharing requests. The organisation remains the Data Owner.</p>
<p><strong>Also known as:</strong> data stewards</p>
</details>

<details id="stewardship-team">
<summary><strong>Stewardship Team</strong> — A stable team with one Data Steward (Lead) and supporting Members.</summary>
<p>A stable steward_id links datasets to one accountable Data Steward (Lead) and Members acting as Data Managers. Membership permits preparation; only the Lead approves Contracts, classifications and stewardship transfers. Members may receive explicit access/sharing delegation. Roster changes keep dataset links intact and do not require a transfer Agreement. The current Lead or Governance maintains the roster. No domain setup is required.</p>
<p><strong>Also known as:</strong> data steward team</p>
</details>

<details id="data-sensitivity">
<summary><strong>Data Sensitivity</strong> — How carefully data should be handled based on its confidentiality, privacy, business risk, or regulatory impact.</summary>
<p>Data Sensitivity describes the level of care and protection data requires based on confidentiality, privacy, business risk, or regulatory requirements. It can influence access, masking, sharing, retention, and other governance controls.</p>
<p><strong>Also known as:</strong> sensitivity</p>
</details>

<details id="sensitive-data">
<summary><strong>sensitive data</strong> — A Guardrail that applies an explicit treatment to a governed column before write.</summary>
<p>FabricOps Sensitive Data rules apply one configured treatment to a column before a governed write: tokenize, mask, bucket, or remove. Information Classification remains descriptive and does not trigger treatment by itself.</p>
<p><strong>Also known as:</strong> Sensitive Data Guardrail</p>
</details>

<details id="pii">
<summary><strong>PII</strong> — Information that can identify an individual directly or indirectly, on its own or when combined with other information.</summary>
<p>PII, or personally identifiable information, is information that can identify or be linked to an individual. Depending on the context and applicable policy, it may require controls such as restricted access, masking, minimization, or stricter handling.</p>
<p><strong>Also known as:</strong> personally identifiable information</p>
</details>

<details id="data-access">
<summary><strong>Data Access</strong> — The governed definition of who is allowed to access data and under what conditions.</summary>
<p>Data Access describes who is permitted to use governed data, what level of access is appropriate, and what conditions or restrictions apply. Those requirements can be implemented through platform security controls such as permissions, RLS, OLS, or other mechanisms.</p>
</details>

<details id="data-quality">
<summary><strong>Data Quality</strong> — Whether data meets the expectations required for its intended use.</summary>
<p>In FabricOps, Data Quality Guardrails define deterministic checks such as completeness, allowed values, blocked values, ranges, uniqueness, and business-rule expressions.</p>
<p><strong>Also known as:</strong> DQ</p>
</details>

<details id="access-control">
<summary><strong>Access Control</strong> — The rules and mechanisms that determine who can access data or system resources and what actions they can perform.</summary>
<p>Access Control is the broader set of rules and technical mechanisms used to determine who can access datasets, tables, columns, workspaces, files, or other resources and what actions they are allowed to perform.</p>
</details>

<details id="row-level-security">
<summary><strong>Row-Level Security (RLS)</strong> — A security method that controls which rows of data a user can see.</summary>
<p>Row-Level Security limits the rows available to a user based on identity, role, or access rules while allowing the same table or semantic model to serve different audiences.</p>
<p><strong>Also known as:</strong> RLS</p>
</details>

<details id="object-level-security">
<summary><strong>Object-Level Security (OLS)</strong> — A security method that controls whether a user can access specific data objects such as tables or columns.</summary>
<p>Object-Level Security restricts access to specific data objects, such as tables or columns, so unauthorized users cannot access those objects even when they can access the wider semantic model or resource.</p>
<p><strong>Also known as:</strong> OLS</p>
</details>

</details>

<details>
<summary>
<strong>Data Engineering concepts</strong><br>
<span>Established engineering terms used by FabricOps. The definitions keep their broader engineering meaning and call out FabricOps behaviour only where it materially matters.</span>
</summary>

<details id="configuration">
<summary><strong>Configuration</strong> — Named settings that control system or pipeline behaviour without changing the underlying implementation.</summary>
<p>FabricOps uses configuration to resolve workspace-specific Fabric items and repeatable pipeline settings without embedding them throughout project logic.</p>
<p><strong>Also known as:</strong> config</p>
</details>

<details id="pipeline">
<summary><strong>Pipeline</strong> — A repeatable sequence of steps that moves, transforms, validates, or writes data.</summary>
<p>In FabricOps, 02_pipeline provides the standard Read → Transform → Write flow, with governed orchestration around project-owned transformation logic.</p>
<p><strong>Also known as:</strong> pipelines</p>
</details>

<details id="pipeline-run">
<summary><strong>pipeline run</strong> — One logical pipeline execution across every declared Read and Write.</summary>
<p>METADATA_PIPELINE_RUN stores one authoritative row per execution with JSON STRING Read/Write operations, exact Contract references, physical destinations, strategies, stages, profiling and failures. Explicit finalize_pipeline records whole-run completion. Version 4 uses asset_workspace_id directly on each operation beside table_id and asset_type; it records execution workspace, Pipeline version, promotion ID, Governed notebook and actual execution identity. Setup preserves retained Run content/hash semantics and adds compatible provenance without deleting history.</p>
</details>

<details id="pyspark">
<summary><strong>PySpark</strong> — The Python API for Apache Spark.</summary>
<p>PySpark lets Python code use Apache Spark for distributed data processing. FabricOps uses PySpark in Fabric notebooks for repeatable data engineering and transformation workloads.</p>
</details>

<details id="profile">
<summary><strong>Profile</strong> — A measured summary of a dataset at a point in time.</summary>
<p>FabricOps profiling records characteristics such as row count, data types, nulls, distinct values, ranges, frequencies, and key candidates in metadata.</p>
<p><strong>Also known as:</strong> profiles, profiling</p>
</details>

<details id="schema">
<summary><strong>Schema</strong> — The defined structure of data, including its fields or columns and their data types.</summary>
<p>FabricOps uses schema expectations to compare the structure of governed data, including column names and data types, at the relevant read or write boundary.</p>
<p><strong>Also known as:</strong> schemas</p>
</details>

<details id="watermark">
<summary><strong>Watermark</strong> — A saved progress value used to identify data after the last successful incremental boundary.</summary>
<p>A watermark marks target-specific incremental progress. After successful target publication, later FabricOps incremental reads return rows strictly after the committed value.</p>
</details>

<details id="parallel-processing">
<summary><strong>Parallel Processing</strong> — Processing multiple independent parts of a workload at the same time.</summary>
<p>Parallel Processing divides a workload so multiple tasks, partitions, or units of work can execute concurrently, which can reduce elapsed time when the workload and available compute support it.</p>
</details>

<details id="data-modelling">
<summary><strong>Data Modelling</strong> — Designing data structures and relationships so data can be stored, understood, and used effectively.</summary>
<p>Data Modelling is the practice of designing tables, fields, keys, relationships, and structures so data supports its intended analytical, operational, or reporting use.</p>
<p><strong>Also known as:</strong> data modeling</p>
</details>

<details id="partition">
<summary><strong>Partition</strong> — A subdivision of data or workload used to organize storage or processing.</summary>
<p>A Partition groups part of a dataset or workload so it can be stored, scanned, processed, or managed independently. The term can refer to logical processing groups or physical storage organization depending on context.</p>
</details>

<details id="physical-partitioning">
<summary><strong>Physical Partitioning</strong> — Organizing stored data physically by one or more partition columns to improve management or data skipping.</summary>
<p>Physical Partitioning controls how data files are organized by partition values in storage. It is a target storage and performance concern, distinct from project-owned source filtering.</p>
<p><strong>Also known as:</strong> partition_by</p>
</details>

<details id="append-all">
<summary><strong>Append All</strong> — A write strategy that appends every incoming row, including duplicates.</summary>
<p>append_all appends all prepared rows. A new execution appends identical data again; an interrupted publication retains receipt-based recovery.</p>
</details>

<details id="append-new-only">
<summary><strong>Append New Only</strong> — A write strategy that appends previously unpublished row hashes.</summary>
<p>append_new_only deduplicates incoming hashes and uses a distributed comparison against target _row_hash values. A changed hash is an additional row, never an update or inferred deletion.</p>
</details>

<details id="overwrite">
<summary><strong>Overwrite</strong> — A load strategy that replaces the target data in the write scope.</summary>
<p>FabricOps replaces existing target data with the prepared output for the configured write scope.</p>
</details>

<details id="slowly-changing-dimensions">
<summary><strong>Slowly Changing Dimensions (SCD)</strong> — Patterns for updating records while either replacing or preserving historical values.</summary>
<p>SCD1 updates the matched record in place. SCD2 preserves history by closing the previous version and writing a new version.</p>
<p><strong>Also known as:</strong> SCD, slowly changing dimension</p>
</details>

</details>
