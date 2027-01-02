<div class="fabricops-product-page" markdown="1">

# Create and manage Data Contracts

Create a contract for a dataset using real Engineering observations. Define its meaning and requirements, freeze a version, validate it in Dry Run and activate it before pipeline approval.

[![Review tab showing changes to a sample orders contract before freezing](../assets/product/contract.png)](../assets/product/contract.png){ .fo-screenshot }

[Author a contract in the Guided Demo](../guided-demo/03-author-and-freeze-data-contract.md) · [Establish stewardship and agreements](../guided-demo/01-establish-governance-context.md)

## Define a Data Contract { #what-is-a-data-contract }

![Anatomy of a frozen Data Contract](../assets/data-contract-anatomy.svg){ .fabricops-section-evidence }

A FabricOps Data Contract is a versioned definition for one governed dataset: a physical table or Lakehouse Files source identified by `table_id` and `asset_type`. It combines observed schema evidence with the decisions Governance owns:

- business descriptions and information classification;
- the expected schema and required columns;
- managed Grain uniqueness and the expected structure of the dataset;
- Grain, Freshness, Data Quality and Sensitive Data Guardrails.

Saving keeps a draft editable. **Freezing creates an immutable version.** Engineering can select that exact frozen payload in Dry Run and validate it against real reads, transformations and prepared writes. Later profile observations never silently rewrite the frozen contract.

??? info "Under the Hood — contract identity and immutable payload"

    [`widget_data_contract()`](../api/reference/widget_data_contract.md) assembles `contract_payload_json` from the selected physical table or file observation, authored Enrichment and Guardrails. Processing and profiling settings remain outside new frozen Contract payloads. Internal [`freeze_contract()`](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/data_contract/shared.py#L1447) validates the saved payload and changes the version to an immutable frozen candidate.

    [`METADATA_DATA_CONTRACT`](../reference/metadata/metadata_data_contract.md) stores the `contract_id`, `contract_version`, dataset identity, authoring provenance and exact JSON payload. Both table and file contracts use `table_id` and `asset_type`; files retain their stable physical selector hash. Freezing does not deploy a notebook, grant access, activate a pipeline or prove that deployed code matches reviewed code.

## Choose the dataset and workspace { #is-it-one-contract-per-workspace-pipeline-or-dataset }

**The version history belongs to the physical dataset identity, not to a workspace or notebook.**

| Scope | What FabricOps does |
| --- | --- |
| Table or file source | One contract history belongs to the stable `table_id` and `asset_type` for a table or file selector. |
| Workspace | Each physical workspace can independently activate an exact frozen version for a dataset. Development and Production can therefore reference different versions during a controlled change. |
| Pipeline | A pipeline uses the exact contracts for every participating source and target. A contract is not copied into the pipeline. |
| Authoring evidence | The selected physical workspace supplies observed schema and available profiling evidence for authoring; Processing remains Engineering-owned. It does not own global contract version history. |

An independently activated table contract protects the relevant physical Table ID or destination from Ungoverned publication in the selected workspace. File-source activation governs its physical file selector and approved Read configuration. Pipeline approval is a separate decision because it also covers participating sources, readers and writers, destinations, Engineering-owned Processing and an effective Data Agreement.

??? info "Under the Hood — workspace activation"

    [`widget_activate_data_contract()`](../api/reference/widget_activate_data_contract.md) reviews and activates one exact frozen `contract_id` and `contract_version` for the selected physical table or file source in its `workspace_id`. The reviewer also selects the applicable exact Data Agreement. The append-only decision is stored in [`METADATA_DATA_CONTRACT_ACTIVATION`](../reference/metadata/metadata_data_contract_activation.md), separately from the global contract definition.

    This action does not activate a pipeline or enable Governed execution. It creates an immutable activation record, prevents casual Ungoverned writes to that protected identity, and leaves historical Pipeline Runs unchanged.

## Configure the contract { #what-can-i-configure-inside-the-contract }

| Contract area | Governance decision | Runtime effect |
| --- | --- | --- |
| Dataset and columns | Stable table or file-source identity, observed columns, data types and required/optional presence | Schema checks compare the real DataFrame with the frozen definition. |
| Enrichment | Table and column descriptions plus governed classification | Supplies business context to reviewers and downstream consumers. |
| Grain | Author the physical row key and opt into managed uniqueness enforcement | The managed Grain rule is evaluated with Data Quality; profile-based Grain discovery is a separate optional Engineering activity. |
| Guardrails | Schema, Grain, Freshness, Data Quality and Sensitive Data | Evaluates the real Read or prepared Write and returns a continuation decision. |

Engineering chooses [read and write modes](../engineering/read-write.md) and [profiling settings](../engineering/observability.md#how-is-profiling-scheduled-without-a-data-contract). Missing profiles display **Not yet profiled**. You can still freeze and activate the contract. Guardrails remain independent of profiling.

??? info "Under the Hood — payload structure and profiling state"

    New frozen payloads contain dataset information (`table`, and `source` for file-backed contracts), `enrichment` and `guardrails`. Source Drift enablement, interval and blocking are Engineering notebook settings reviewed with Pipeline Activation/Promotion; historical Source Drift Contract rules have no execution authority and new versions omit them. **New contracts remove `table.processing` and profiling settings.** Historical frozen records retain their original bytes; legacy Processing/profiling fields have no authority over current Engineering settings. Pipeline profiling settings are reviewed and retained in the approved notebook package. Bounded measurements are labelled as sampled and do not establish full-table uniqueness or counts.

    [`orchestrate_read()`](../api/reference/orchestrate_read.md) and [`orchestrate_write()`](../api/reference/orchestrate_write.md) call the profiling scheduler. Standard results are stored in [`METADATA_DATA_PROFILED`](../reference/metadata/metadata_data_profiled.md), Frequency results in [`METADATA_DATA_PROFILED_FREQUENCY`](../reference/metadata/metadata_data_profiled_frequency.md), and independent activity events in [`METADATA_PIPELINE_RUN`](../reference/metadata/metadata_pipeline_run.md) record when each table, workspace, physical destination, activity and trigger completed. Concurrent runs can both find profiling due, so duplicate snapshots are possible; only a successfully journaled completion advances the schedule.

Choose the applicable [Guardrails](guardrails.md), [Data Quality rules](../reference/dq-rules/index.md), [sensitivity classifications](../reference/data-sensitivity-assessment.md) and [Sensitive Data treatments](../reference/sensitive-data-treatments.md). Use [AI-assisted authoring](ai-authoring.md) for optional suggestions; the steward reviews the final saved choices.

## Freeze, validate and activate a contract { #data-contract-lifecycle }

1. **Record accountability.** Use [`widget_data_steward()`](../api/reference/widget_data_steward.md), then create the versioned Data Agreement with [`widget_data_agreement()`](../api/reference/widget_data_agreement.md) to explain ownership, purpose and approved use.
2. **Collect real Engineering evidence.** Run the pipeline in Ungoverned mode so the Catalogue (for tables), available profiles and pipeline participation describe the physical source or target. Engineering owns the processing definition.
3. **Author the draft.** In [`widget_data_contract()`](../api/reference/widget_data_contract.md), select the physical table or Lakehouse file selector and its workspace. Configure descriptions, Grain and the applicable Guardrails; do not configure pipeline Processing or profiling here.
4. **Save and freeze.** Save until the definition is ready, then freeze the exact immutable candidate.
5. **Validate with Engineering.** Engineering selects the frozen version in Dry Run. FabricOps exercises the real Read → Transform → Write preparation without publishing target rows or committing operational state.
6. **Review the evidence.** Confirm that every participating table used the intended version and that Schema, Grain, Freshness, Data Quality and Sensitive Data outcomes allow continuation.
7. **Activate the physical dataset contracts.** Use [`widget_activate_data_contract()`](../api/reference/widget_activate_data_contract.md) for each relevant physical table or file source in its workspace, selecting the applicable Agreement.
8. **Approve the saved pipeline submission.** Engineering finalizes a saved Dry Run submission. Governance uses [`widget_activate_pipeline()`](../api/reference/widget_activate_pipeline.md) to inspect that exact notebook, its recorded checks and resolved bindings, then approve, reject or revoke it. The decision is stored in [`METADATA_PIPELINE_ACTIVATION`](../reference/metadata/metadata_pipeline_activation.md).
9. **Let Engineering deploy the approval.** Engineering uses the controls beneath [`finalize_pipeline()`](../api/reference/finalize_pipeline.md) to deploy the exact approved snapshot as a separate Governed notebook, then explicitly rebinds the Fabric schedule. Governance approval alone never creates or deploys a notebook.

!!! warning "Current Governed execution boundary"
    FabricOps can activate exact Contracts, record an independent pipeline decision, and deploy the exact approved notebook snapshot. Governed pipeline admission and publication still fail closed pending the [signed-in Fabric acceptance checklist](../maintainer/governed-pipeline-fabric-acceptance.md). Saved-code and hash checks cannot prove the identity of code already executing, and imported dependencies are not frozen.

## Set up file contracts { #how-do-file-backed-data-contracts-work }

??? info "File selection and approval requirements"

    The existing Data Contract editor selects human-readable table and file datasets. Files not yet authored can be selected by configured store and validated relative Files path, with explicit format and reader options. Schema is observed through the foundational reader; no synthetic Catalogue table or Table ID is created. Frozen file contracts and Contract Activation use the existing Source ID model, preserving the same Schema, Data Quality, managed Grain uniqueness, Freshness and descriptive Enrichment semantics. Sensitive Data treatment stays at the target Write boundary.

    Governed file Reads require the exact approved pipeline operation, physical selector, format, reader settings and frozen Contract. Changing any approved configuration requires review. File operation support does not open the separate signed-in Fabric Governed-release gate.

## Choose a governance widget { #which-governance-tools-do-i-use }

| Tool | What you decide | What it records |
| --- | --- | --- |
| [`widget_data_steward()`](../api/reference/widget_data_steward.md) | Accountable people and steward responsibilities | Versioned [`METADATA_DATA_STEWARD`](../reference/metadata/metadata_data_steward.md) records |
| [`widget_data_agreement()`](../api/reference/widget_data_agreement.md) | Provider/recipient purpose, approved use and Agreement version | Versioned [`METADATA_DATA_AGREEMENT`](../reference/metadata/metadata_data_agreement.md) records |
| [`widget_data_contract()`](../api/reference/widget_data_contract.md) | Dataset meaning, Grain, Freshness, Data Quality and Sensitive Data Guardrails | Editable drafts and immutable frozen [`METADATA_DATA_CONTRACT`](../reference/metadata/metadata_data_contract.md) versions |
| [`widget_activate_data_contract()`](../api/reference/widget_activate_data_contract.md) | Select one frozen Contract and applicable Agreement for one physical workspace/table | Reviewed activation history in [`METADATA_DATA_CONTRACT_ACTIVATION`](../reference/metadata/metadata_data_contract_activation.md) |
| [`widget_activate_pipeline()`](../api/reference/widget_activate_pipeline.md) | Review an exact saved Engineering submission and approve, reject or revoke it independently | Protected decision history and accepted package in [`METADATA_PIPELINE_ACTIVATION`](../reference/metadata/metadata_pipeline_activation.md); approval does not deploy |


**Next:** [Validate and approve the pipeline](pipeline-oversight.md) · [Governance Dashboard](../governance-dashboard.md) · [Metadata Tables](../reference/metadata.md).

</div>
