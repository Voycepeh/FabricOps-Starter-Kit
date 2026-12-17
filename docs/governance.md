<div class="fabricops-product-page" markdown="1">

# Governance

**Define what trustworthy data means, record the decision in a Data Contract, validate it against the real pipeline, and control where that exact version can be used.**

[Data Contract approval and activation](#data-contract-lifecycle) · [Guardrail enforcement](#how-do-guardrails-protect-pipeline-data) · [Data Quality rules](reference/dq-rules/index.md) · [Classification](reference/data-sensitivity-assessment.md) · [Sensitive data treatments](reference/sensitive-data-treatments.md) · [Metadata and lineage](reference/metadata.md)

<div class="fabricops-status-row">
  <span class="fabricops-release-status fabricops-release-status--live">Stewards and Agreements: Live</span>
  <span class="fabricops-release-status fabricops-release-status--preview">Contract authoring and activation: Preview</span>
  <span class="fabricops-release-status fabricops-release-status--preview">Governed execution: gated</span>
</div>

![Governance lifecycle from accountability to approved deployment](assets/governance-lifecycle.svg){ .fabricops-section-evidence }

## What is a Data Contract?

![Anatomy of a frozen Data Contract](assets/data-contract-anatomy.svg){ .fabricops-section-evidence }

A FabricOps Data Contract is a versioned definition for one governed dataset: a physical table or Lakehouse Files source identified by `table_id` and `asset_type`. It combines observed schema evidence with the decisions Governance owns:

- business descriptions and information classification;
- the expected schema and required columns;
- managed Grain uniqueness and the expected structure of the dataset;
- Grain, Freshness, Data Quality and Sensitive Data Guardrails.

Saving keeps a draft editable. **Freezing creates an immutable version.** Engineering can select that exact frozen payload in Dry Run and validate it against real reads, transformations and prepared writes. Later profile observations never silently rewrite the frozen contract.

??? info "Under the Hood — contract identity and immutable payload"

    [`widget_data_contract()`](api/reference/widget_data_contract.md) assembles `contract_payload_json` from the selected physical table or file observation, authored Enrichment and Guardrails. Processing and profiling settings remain outside new frozen Contract payloads. Internal [`freeze_contract()`](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/data_contract/shared.py#L1447) validates the saved payload and changes the version to an immutable frozen candidate.

    [`METADATA_DATA_CONTRACT`](reference/metadata/metadata_data_contract.md) stores the `contract_id`, `contract_version`, dataset identity, authoring provenance and exact JSON payload. Both table and file contracts use `table_id` and `asset_type`; files retain their stable physical selector hash. Freezing does not deploy a notebook, grant access, activate a pipeline or prove that deployed code matches reviewed code.

## Is it one contract per workspace, pipeline or dataset?

**The version history belongs to the physical dataset identity, not to a workspace or notebook.**

| Scope | What FabricOps does |
| --- | --- |
| Table or file source | One contract history belongs to the stable `table_id` and `asset_type` for a table or file selector. |
| Workspace | Each physical workspace can independently activate an exact frozen version for a dataset. Development and Production can therefore reference different versions during a controlled change. |
| Pipeline | A pipeline uses the exact contracts for every participating source and target. A contract is not copied into the pipeline. |
| Authoring evidence | The selected physical workspace supplies observed schema and available profiling evidence for authoring; Processing remains Engineering-owned. It does not own global contract version history. |

An independently activated table contract protects the relevant physical Table ID or destination from Ungoverned publication in the selected workspace. File-source activation governs its physical file selector and approved Read configuration. Pipeline approval is a separate decision because it also covers participating sources, readers and writers, destinations, Engineering-owned Processing and an effective Data Agreement.

??? info "Under the Hood — workspace activation"

    [`widget_activate_data_contract()`](api/reference/widget_activate_data_contract.md) reviews and activates one exact frozen `contract_id` and `contract_version` for the selected physical table or file source in its `workspace_id`. The reviewer also selects the applicable exact Data Agreement. The append-only decision is stored in [`METADATA_DATA_CONTRACT_ACTIVATION`](reference/metadata/metadata_data_contract_activation.md), separately from the global contract definition.

    This action does not activate a pipeline or enable Governed execution. It creates an immutable activation record, prevents casual Ungoverned writes to that protected identity, and leaves historical Pipeline Runs unchanged.

## How do I author, freeze and activate one? { #data-contract-lifecycle }

1. **Record accountability.** Use [`widget_data_steward()`](api/reference/widget_data_steward.md), then create the versioned Data Agreement with [`widget_data_agreement()`](api/reference/widget_data_agreement.md) to explain ownership, purpose and approved use.
2. **Collect real Engineering evidence.** Run the pipeline in Ungoverned mode so the Catalogue (for tables), available profiles and pipeline participation describe the physical source or target. Engineering owns the processing definition.
3. **Author the draft.** In [`widget_data_contract()`](api/reference/widget_data_contract.md), select the physical table or Lakehouse file selector and its workspace. Configure descriptions, Grain and the applicable Guardrails; do not configure pipeline Processing or profiling here.
4. **Save and freeze.** Save until the definition is ready, then freeze the exact immutable candidate.
5. **Validate with Engineering.** Engineering selects the frozen version in Dry Run. FabricOps exercises the real Read → Transform → Write preparation without publishing target rows or committing operational state.
6. **Review the evidence.** Confirm that every participating table used the intended version and that Schema, Grain, Freshness, Data Quality and Sensitive Data outcomes allow continuation.
7. **Activate the physical dataset contracts.** Use [`widget_activate_data_contract()`](api/reference/widget_activate_data_contract.md) for each relevant physical table or file source in its workspace, selecting the applicable Agreement.
8. **Approve the saved pipeline submission.** Engineering finalizes a saved Dry Run submission. Governance uses [`widget_activate_pipeline()`](api/reference/widget_activate_pipeline.md) to inspect that exact notebook, its recorded checks and resolved bindings, then approve, reject or revoke it. The decision is stored in [`METADATA_PIPELINE_ACTIVATION`](reference/metadata/metadata_pipeline_activation.md).
9. **Let Engineering deploy the approval.** Engineering uses the controls beneath [`finalize_pipeline()`](api/reference/finalize_pipeline.md) to deploy the exact approved snapshot as a separate Governed notebook, then explicitly rebinds the Fabric schedule. Governance approval alone never creates or deploys a notebook.

!!! warning "Current Governed execution boundary"
    FabricOps can activate exact Contracts, record an independent pipeline decision, and deploy the exact approved notebook snapshot. Governed pipeline admission and publication still fail closed pending the [signed-in Fabric acceptance checklist](maintainer/governed-pipeline-fabric-acceptance.md). Saved-code and hash checks cannot prove the identity of code already executing, and imported dependencies are not frozen.

## What can I configure inside the contract?

| Contract area | Governance decision | Runtime effect |
| --- | --- | --- |
| Dataset and columns | Stable table or file-source identity, observed columns, data types and required/optional presence | Schema checks compare the real DataFrame with the frozen definition. |
| Enrichment | Table and column descriptions plus governed classification | Supplies business context to reviewers and downstream consumers. |
| Grain | Author the physical row key and opt into managed uniqueness enforcement | The managed Grain rule is evaluated with Data Quality; profile-based Grain discovery is a separate optional Engineering activity. |
| Guardrails | Schema, Grain, Freshness, Data Quality and Sensitive Data | Evaluates the real Read or prepared Write and returns a continuation decision. |

Engineering owns Full/Incremental Read behavior, Write strategies (Overwrite, Append All, Append New Only, SCD1 and SCD2), and Standard, Grain discovery and Frequency execution through `setup_pipeline()` and per-operation parameters. See [Shared table profiling](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/templates/notebooks/README.md#shared-table-profiling) for defaults and scope. Data Contracts can be authored, frozen and activated without saved profiles; missing measurements display **Not yet profiled**. Profiling controls never enable, disable or weaken Guardrails.

??? info "Under the Hood — payload structure and profiling state"

    New frozen payloads contain dataset information (`table`, and `source` for file-backed contracts), `enrichment` and `guardrails`. Source Drift enablement, interval and blocking are Engineering notebook settings reviewed with Pipeline Activation/Promotion; historical Source Drift Contract rules have no execution authority and new versions omit them. **New contracts remove `table.processing` and profiling settings.** Historical frozen records retain their original bytes; legacy Processing/profiling fields have no authority over current Engineering settings. Pipeline profiling settings are reviewed and retained in the approved notebook package. Bounded measurements are labelled as sampled and do not establish full-table uniqueness or counts.

    [`orchestrate_read()`](api/reference/orchestrate_read.md) and [`orchestrate_write()`](api/reference/orchestrate_write.md) call the profiling scheduler. Standard results are stored in [`METADATA_DATA_PROFILED`](reference/metadata/metadata_data_profiled.md), Frequency results in [`METADATA_DATA_PROFILED_FREQUENCY`](reference/metadata/metadata_data_profiled_frequency.md), and independent activity events in [`METADATA_PIPELINE_RUN`](reference/metadata/metadata_pipeline_run.md) record when each table, workspace, physical destination, activity and trigger completed. Concurrent runs can both find profiling due, so duplicate snapshots are possible; only a successfully journaled completion advances the schedule.

## How do Guardrails protect pipeline data?

FabricOps applies the checks at the boundary where the decision matters:

| Boundary | Applicable protection |
| --- | --- |
| Read | Freshness, Schema, Grain and Data Quality against the source DataFrame |
| Before Write | Pipeline-owned Source Drift decision, then target Schema, Sensitive Data treatment, Grain and Data Quality |
| After successful publication | Accepted incremental checkpoints, profiles, lineage and run evidence; Source Drift baselines wait for successful finalization |

Warn/Block is authored policy. [`METADATA_GUARDRAIL_RESULTS`](reference/metadata/metadata_guardrail_results.md) records aggregate outcomes and whether execution can continue; full failing business rows are not automatically copied into governance storage.

### Optional AI authoring and consumption

| Party | Responsibility |
| --- | --- |
| Human Governance | Makes and approves governance decisions |
| Fabric AI Functions | Suggests descriptions, assessments and Data Quality rules |
| FabricOps | Validates suggestions, stages changes and deterministically enforces approved Guardrails |

AI is optional. **Open Data Contract** opens a manual-first editor without AI requests
or AI Functions initialization. Sidebar navigation, column changes, Save, Discard,
Review and Freeze also make no AI requests. Use contextual **Generate**, **Suggest**
or **Re-run** to request one suggestion explicitly; each requested inference consumes
Fabric AI capacity. Successful suggestions remain available during navigation until
reviewed and accepted.
Description, Grain and Row Key, Sensitive Data, Data Quality and all deterministic lifecycle
and Guardrail controls remain available. Use **Settings** in the Data Contract widget to customise AI prompts. Published preferences are applied when the widget opens. See the
[configuration exercise](guided-demo/03-author-and-freeze-data-contract.md#choose-the-ai-settings-or-author-manually).

??? info "Built-in models, reasoning, billing and usage monitoring"

    FabricOps supports `gpt-5-mini` (default) and `gpt-5.1` through the built-in
    Microsoft Fabric AI Functions endpoint on Runtime 2.0. Availability depends on
    Microsoft's supported regions, tenant configuration and eligible paid capacity.
    The selector and editor show the effective configuration before opt-in.

    Microsoft's [PySpark configuration](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/pyspark/configuration)
    documents reasoning `None`, `minimal`, `low`, `medium`, `high` and verbosity
    `None`, `low`, `medium`, `high`. FabricOps defaults to low reasoning and
    provider-default verbosity. Widget arguments override configured values; omitted
    arguments use configuration, then package defaults. Stronger models and higher
    reasoning can increase consumption and latency; service support remains authoritative.

    Built-in model calls consume Fabric capacity under the **Copilot and AI** meter,
    reported as the **AI Functions** operation. **Spark execution is billed separately**
    through the Spark meter. The separate Copilot capacity allocation feature should
    not be confused with AI Functions billing. Azure AI Foundry is a future advanced
    integration with separate Azure billing; this widget does not support custom
    endpoints, API keys or Foundry credentials.

    Microsoft documents `result.ai.stats` for measured row and token statistics:
    successful, exception, unevaluated and harmful counts; input, output, cached and
    reasoning tokens; and model. FabricOps captures these per authoring request where
    available and shows them in the editor's usage disclosure. The one-row AI result
    is persisted while reading response and stats to avoid re-running inference for telemetry.
    Missing statistics are marked unavailable, never replaced with fabricated counts.

    The documented PySpark statistics do not expose measured per-request CU consumption.
    Token counts are displayed under their own names, without conversion to CU or pricing
    estimates. For exact consumption, open the [Fabric Capacity Metrics app](https://learn.microsoft.com/en-us/fabric/enterprise/metrics-app),
    filter by capacity, workspace and time, and inspect **AI Functions** separately from Spark.
    See [Microsoft's AI Functions billing guidance](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/billing)
    for current rates; no pricing figures are pinned here.

    Sources checked on **5 November 2026**: Microsoft's [overview](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/overview),
    [PySpark generate_response](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/pyspark/generate-response),
    [Runtime 2.0 setup](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/runtime-2-0-workarounds),
    configuration and billing pages. The MicrosoftDocs source was inspected; local mocked
    tests do not establish actual Fabric service compatibility.

### Sensitive data decisions { #sensitive-data-discovery-classification-and-treatment }

![Sensitive Data governance from classification to deterministic treatment](assets/sensitive-data-governance.svg){ .fabricops-section-evidence }

Use **Data Sensitivity Assessment** in the Data Contract widget to assess a Table or selected Column with embedded Fabric AI or a manual external AI prompt/JSON exchange. Both methods share one versioned response schema and Steward review. Apply to draft stages recommendations and provenance; Save draft persists them and Freeze requires the owning team's Data Steward (Lead). Final classifications and review history live in `METADATA_DATA_CONTRACT.contract_payload_json`. Column meaning and combined dataset disclosure risk are assessed separately. Defaults use NUS Data Management Policy v4.0 as a design reference; the adopting organisation's policies and approval authority take precedence. FabricOps is independently developed, without NUS certification or endorsement. [Data Sensitivity and Classification](reference/data-sensitivity-assessment.md)

??? info "Under the Hood — sensitive-data authoring and enforcement"

    The AI authoring path sends a compact single-row `fabricops_prompt` DataFrame to Fabric AI Functions with [`ai.generate_response()`](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/pyspark/generate-response). It does not send the full business table. Returned structured JSON is checked against supported values before it can be staged.

    The approved rule is stored in [`METADATA_DATA_CONTRACT`](reference/metadata/metadata_data_contract.md). During Write orchestration, internal [`check_sensitive_data()`](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/pipeline/check_sensitive_data.py#L20) prepares the DataFrame before `_row_hash` calculation and publication. Treatment failures always block. Token support mappings remain caller-owned unless a restricted mapping store is configured.

    Use the [Sensitive Data Treatments reference](reference/sensitive-data-treatments.md) for exact parameters.

### Business rules and Data Quality

![Business rules become approved deterministic Data Quality checks](assets/business-rules-data-quality.svg){ .fabricops-section-evidence }

Governance can author supported Data Quality rules directly or ask AI to translate a business requirement into explicit proposals. A person reviews every proposal. Approved rules run deterministically through internal [`check_dq()`](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/pipeline/check_dq.py#L13); AI is not involved during pipeline execution.

??? info "Under the Hood — rule grammar and results"

    AI receives the requirement, governed schema, optional profile evidence, existing rules and the supported rule grammar. Structured rules are preferred; constrained Custom Expression is used only when the requirement cannot be represented faithfully. Returned rule types, columns, parameters and expression grammar are validated before staging.

    The orchestrator can return `_dq_failed_rules`, `_dq_check_status` and bounded or full `failed_values` diagnostics to Engineering. Persisted Guardrail Results keep aggregate status, continuation, reason and result JSON rather than duplicating all violating rows.

    Use the [Data Quality Rules reference](reference/dq-rules/index.md) for supported rule types and parameters.

## Which Governance tools do I use?

| Tool | What you decide | What it records |
| --- | --- | --- |
| [`widget_data_steward()`](api/reference/widget_data_steward.md) | Accountable people and steward responsibilities | Versioned [`METADATA_DATA_STEWARD`](reference/metadata/metadata_data_steward.md) records |
| [`widget_data_agreement()`](api/reference/widget_data_agreement.md) | Provider/recipient purpose, approved use and Agreement version | Versioned [`METADATA_DATA_AGREEMENT`](reference/metadata/metadata_data_agreement.md) records |
| [`widget_data_contract()`](api/reference/widget_data_contract.md) | Dataset meaning, Grain, Freshness, Data Quality and Sensitive Data Guardrails | Editable drafts and immutable frozen [`METADATA_DATA_CONTRACT`](reference/metadata/metadata_data_contract.md) versions |
| [`widget_activate_data_contract()`](api/reference/widget_activate_data_contract.md) | Select one frozen Contract and applicable Agreement for one physical workspace/table | Reviewed activation history in [`METADATA_DATA_CONTRACT_ACTIVATION`](reference/metadata/metadata_data_contract_activation.md) |
| [`widget_activate_pipeline()`](api/reference/widget_activate_pipeline.md) | Review an exact saved Engineering submission and approve, reject or revoke it independently | Protected decision history and accepted package in [`METADATA_PIPELINE_ACTIVATION`](reference/metadata/metadata_pipeline_activation.md); approval does not deploy |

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
    | Accountability and approved use | [`METADATA_DATA_STEWARD`](reference/metadata/metadata_data_steward.md), [`METADATA_DATA_AGREEMENT`](reference/metadata/metadata_data_agreement.md) |
    | Frozen contract coverage and content | [`METADATA_DATA_CONTRACT`](reference/metadata/metadata_data_contract.md) |
    | Active Contract and Agreement selections | [`METADATA_DATA_CONTRACT_ACTIVATION`](reference/metadata/metadata_data_contract_activation.md) |
    | Pipeline decisions and accepted submissions | [`METADATA_PIPELINE_ACTIVATION`](reference/metadata/metadata_pipeline_activation.md) |
    | Deployed pipeline versions and notebook identity | [`METADATA_PIPELINE_REGISTRY`](reference/metadata/metadata_pipeline_registry.md) |
    | Table identity and observed processing context (table sources) | [`METADATA_DATA_CATALOGUE`](reference/metadata/metadata_data_catalogue.md) |
    | Profiling trends | [`METADATA_DATA_PROFILED`](reference/metadata/metadata_data_profiled.md), [`METADATA_DATA_PROFILED_FREQUENCY`](reference/metadata/metadata_data_profiled_frequency.md) |
    | Pipeline participation and outcomes | [`METADATA_PIPELINE_RUN`](reference/metadata/metadata_pipeline_run.md) |
    | Guardrail status and continuation | [`METADATA_GUARDRAIL_RESULTS`](reference/metadata/metadata_guardrail_results.md) |
    | Accepted checkpoints and Source Drift baselines | [Processing State](maintainer/processing-state.md) |

    A Power BI model should use those stable relationships and timestamps rather than parse widget screenshots.

    The [Metadata Tables reference](reference/metadata.md) exists for the report developer who needs exact fields. Governance users do not need to understand the physical table architecture to author or approve a Data Contract.

## How do file-backed Data Contracts work?

The existing Data Contract editor selects human-readable table and file datasets. Files not yet authored can be selected by configured store and validated relative Files path, with explicit format and reader options. Schema is observed through the foundational reader; no synthetic Catalogue table or Table ID is created. Frozen file contracts and Contract Activation use the existing Source ID model, preserving the same Schema, Data Quality, managed Grain uniqueness, Freshness and descriptive Enrichment semantics. Sensitive Data treatment stays at the target Write boundary.

Governed file Reads require the exact approved pipeline operation, physical selector, format, reader settings and frozen Contract. Changing any approved configuration requires review. File operation support does not open the separate signed-in Fabric Governed-release gate.

### How does metadata-only Freshness work?

Freshness compares the age of **physical update evidence** with the frozen maximum age (minutes, hours or days), over the **full physical dataset**. It does not inspect date/timestamp columns or infer business-event timeliness:

| Source | Evidence used |
| --- | --- |
| Lakehouse Delta table | Latest qualifying data-changing commit in Delta transaction history at the configured physical table path. |
| Warehouse table | The same Delta transaction-history check at the resolved Warehouse table path; metadata must actually be readable. |
| Lakehouse file selector | Modification timestamps of all resolved data-file members; the **oldest** member governs the selected collection. |

The implementation filters table commits to data-changing operations rather than treating any metadata inspection as a refresh. For file folders and wildcards, it resolves the selected members and excludes hidden/control files. Missing or invalid metadata is **unavailable/invalid evidence**, not proof of freshness; configured **Warn** or **Block** determines continuation. No row scan or timestamp-column fallback is performed. Governance authors a separate Data Quality rule when the requirement concerns dates *inside* the data. See [Engineering's Under the Hood explanation](engineering.md#how-does-metadata-driven-freshness-detect-changes) for exact operations and evidence limitations.

</div>

## Shared dataset sample

The Data Contract widget reads `METADATA_DATA_SAMPLE` from the configured Metadata Lakehouse. Engineering publishes it alongside Standard profiling; Governance does not query Bronze, Silver, Gold, Warehouse or Lakehouse Files to populate sample previews. Expand the existing dataset profile context for the row preview; column previews and Data Quality authoring reuse those same rows.

A sample must match the latest profile's physical asset, snapshot, Run and observed schema. Failed, partial, stale, mismatched or inaccessible captures show as unavailable. There is no fallback to an older sample or to an Engineering source. An eight-row preview cannot establish frequency, uniqueness, population coverage or the absence of sensitive information.

FabricOps attempts embedded Fabric AI automatically. If AI Functions are unavailable in the current Fabric runtime, the assessment reports the failure and remains incomplete. No fallback classification is generated. Sample-value sharing still requires `ai_allow_value_samples`; description sharing retains its own Governance permission. Existing saved `enabled` and `ai_endpoint_approved` preferences are ignored.

Engineering profiling remains deterministic. `setup_pipeline(sensitivity_assessment_enabled=True)` optionally adds provisional AI recommendations after newly completed Standard profiles, using existing statistics and a combined display; not-due or historical profiles are not reassessed. Approved Contract validation and sensitive-data treatments remain active. Use `assess_data_sensitivity(profile_result)` explicitly, or assess and approve through the Data Contract widget. There is no deterministic assessment fallback. AI sensitivity assessment and business-category suggestions reuse the matching Metadata sample when the value-use policy permits it. AI output remains provisional; the Data Steward approves classification through the existing Contract lifecycle. Sample access does not grant access to Engineering sources.
