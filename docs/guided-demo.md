# FabricOps Guided Demo

**Run the FabricOps operating model in Microsoft Fabric, from initial setup through governed execution and consumption.**

If you just want to understand a capability before running the demo, explore [Engineering](engineering.md) for building pipelines or [Governance](governance.md) for managing Data Contracts. Use [Reference Documentation](reference/resources.md) for exact configuration and supported behavior.

`00A`, `00B`, and `00C` prepare the Fabric environment, configure the notebooks, exercise the FabricOps I/O helpers, and seed the managed demo tables. Use a dedicated, initially empty Metadata Lakehouse shared only by these demo workspaces. The seven numbered steps then walk you through the implementation. For a data restart, stop demo jobs and run the single reset cell in 00C with `RESET_DEMO = True`; this restores Day 1 and clears only demo processing progress and profile snapshots. Contracts, approvals and execution history are retained.

!!! info "Want the conceptual operating model first?"

    Read [Architecture](architecture.md) for workspace relationships, the Governance ↔ Engineering cycle and shared metadata. This page focuses on the practical lifecycle you will run.

!!! tip "New to Microsoft Fabric?"

    Start with [Microsoft Learn: Fabric fundamentals](https://learn.microsoft.com/en-us/fabric/fundamentals/) for the platform concepts used throughout the demo. When you reach the engineering parts, continue with [Microsoft Learn: Fabric Data Engineering](https://learn.microsoft.com/en-us/fabric/data-engineering/) for Lakehouse, notebooks, Spark, and Data Engineering workflows.

    **Useful visual reference:** [Microsoft Fabric Visual Notes](https://www.slideshare.net/slideshow/microsoft-fabric-complete-handwritten-notes-pdf/289496813) — a visual community reference covering Fabric architecture, PySpark, pipelines, incremental loading, data quality, CI/CD, monitoring, and related concepts.

    FabricOps documentation remains the source of truth for how this starter kit is designed and used.

<div class="fabricops-section-banner" markdown="1">
<img src="/FabricOps-Starter-Kit/assets/mascots/robot-pointing.png" alt="" loading="lazy">
<div class="fabricops-section-content" markdown="1">

## Foundation setup

Start with <strong>0A–0C</strong> to prepare your Fabric environment, configure the notebooks, and load the demo data before running the governed pipeline.

</div>
</div>





| Setup | What you do | Why it matters |
| --- | --- | --- |
| [0A. Prepare Fabric artifacts](guided-demo/00A-prepare-fabric-artifacts.md) | Create Governance and Engineering workspaces, stores, and Fabric Environments, then install the FabricOps wheel. | The physical Fabric foundation exists. |
| [0B. Load and configure the Guided Demo assets](guided-demo/00B-configure-environment-and-load-assets.md) | Import the core notebooks, attach their Fabric Environments, configure `00_env_config`, create empty tables in the dedicated demo Metadata Lakehouse, and upload the packaged demo files to Bronze `Files/demo`. | Every notebook can resolve the configured Fabric stores and the raw demo assets are in place. |
| [0C. Prepare the demo data with FabricOps I/O](guided-demo/00C-prepare-demo-data-with-fabricops-io.md) | Run `00C_demo_setup` in Engineering to demonstrate file, Lakehouse, and Warehouse I/O and seed the original managed source tables. | The Full Refresh demo starts from real managed tables prepared through the public FabricOps I/O helpers. |

<div class="fabricops-section-banner" markdown="1">
<img src="/FabricOps-Starter-Kit/assets/mascots/robot-carrying.png" alt="" loading="lazy">
<div class="fabricops-section-content" markdown="1">

## The seven-step FabricOps workflow

Follow <strong>Steps 1–7</strong> from Governance through Engineering, validation, governed execution, and consumption. One Engineering workspace is the default; a second workspace is optional. Steps <strong>2A–2C</strong> are hands-on pipeline examples within Step 2.

</div>
</div>

![Seven-step FabricOps lifecycle from Governance context to governed consumption](assets/fabricops-seven-step-lifecycle.png){ .fabricops-section-evidence }

The lifecycle is a hand-off, not a one-way checklist. Steps 3 and 4 repeat until the immutable Contract candidate and the real pipeline agree. If you clone `02_pipeline` into another Engineering workspace, configure that workspace's `00_env_config`, repeat Step 4 there, repeat the workspace-scoped Contract activations and pipeline submission approval in Step 5, then run the approved clone in Step 6.

1. **Establish Governance context.** Record accountable Data Stewards and the versioned Data Agreement that explains why the data is shared.
2. **Build and observe the pipeline.** Engineering runs real sources and targets in Development, creating Catalogue, profiling, lineage and processing observations.
3. **Author and save Data Contracts.** Governance uses the saved 02A profiles to author table and column Enrichment and Guardrails, assess sensitivity, and add Data Quality rules.
4. **Preview the saved versions.** Engineering reruns the same 02A notebook in Dry Run with the saved Contracts for its three Reads and two table Writes.
5. **Activate, approve and deploy.** Governance activates each physical table Contract, independently approves the saved Dry Run submission, and Engineering deploys that exact snapshot as a separate Governed notebook.
6. **Run the governed pipeline.** Execute the reviewed workflow in its approved Engineering workspace and publish the governed outputs. Governed execution remains fail-closed pending signed-in Fabric acceptance.
7. **Grant, inspect and consume.** Engineering configures OneLake Security for consumers, a Workspace Admin runs the Access Scan helper to publish observed assignments to `METADATA_DATA_ACCESS`, and consumers use native Fabric interfaces or project-specific accelerators.

??? info "Under the Hood — why Steps 3 and 4 iterate"

    A frozen Data Contract never changes in place. If a rule is wrong or the implementation cannot meet it, Governance authors the next version and Engineering previews that new exact payload. Dry Run uses real data but sets `permits_persistence=False`, so target rows, checkpoints, profiles, lineage and run metadata are not committed.

    The stable `table_id` joins the observed table to its contract history. Workspace-specific evidence remains separate from the global version history. See [Governance](governance/data-contracts.md#data-contract-lifecycle) for contract mechanics and [Engineering](engineering.md#plug-and-play-pipelines-and-orchestration) for the execution boundaries.






| Step | Notebook | What you do |
| --- | --- | --- |
| [1. Establish Governance context](guided-demo/01-establish-governance-context.md) | `01_governance` | Create Data Stewards and a Data Agreement. |
| [Plug-and-Play 02: Pipeline Template](guided-demo/02-build-and-run-etl.md) | `02_pipeline` | Watch the walkthrough and understand the reusable Environment → Data Contract → Read → Transform → Write scaffold. |
| [2A. Run the Full Refresh Demo](guided-demo/02A-full-refresh-demo.md) | `02A_full_refresh_demo` | Run the completed Orders, Products, and Order History Full → Overwrite example. |
| [2B. Compare Incremental Append and Full Hash Append](guided-demo/02B-build-and-run-incremental-append-etl.md) | `02B_incremental_append_demo` | Compare Incremental Read + Append All with Full Read + Append New Only; both targets finish at 12 rows. |
| [2C. Run the SCD1 and SCD2 Demo](guided-demo/02C-build-and-run-scd-etl.md) | `02C_scd_demo` | Run three complete Product Master snapshots and compare current state with retained history. |
| [3. Author the Data Contracts](guided-demo/03-author-and-freeze-data-contract.md) | `01_governance` | Author table and column Guardrails, sensitivity classifications, and Data Quality rules for the 02A datasets. |
| [4. Validate the saved Data Contracts in Dry Run](guided-demo/04-validate-frozen-data-contract.md) | Same `02A_full_refresh_demo` | Test the saved Contracts and inspect the prepared results before activation. |
| [5. Activate Data Contracts and deploy](guided-demo/05-activate-contracts-and-deploy.md) | `01_governance` + Engineering notebook | Activate exact Contract versions for physical tables, approve the exact pipeline submission, then deploy the reviewed notebook. |
| [6. Run the governed pipeline](guided-demo/06-run-governed-pipeline.md) | Governed pipeline | Run the approved workflow in its configured Engineering workspace and publish governed outputs. |
| [7. Grant, inspect and consume governed data](guided-demo/07-consume-governed-data.md) | OneLake Security + `03_access_scan` + native Fabric interfaces | Configure consumer data access, inventory observed assignments into `METADATA_DATA_ACCESS`, then review governed context and consume the approved data. |

### Choose Read Mode and Write Mode

Read Mode and Write Mode are independent decisions. SCD1 and SCD2 manage state by business key; append modes insert rows. Use the runnable demos above and the [Read & Write Modes reference](reference/read-and-load-strategies.md) for parameter and recovery details.

| Read → Write | Choose it when | Main trade-off |
| --- | --- | --- |
| Full → Overwrite | Input is the complete authoritative target state. | Replaces the entire target every new execution; unsuitable for partial input. |
| Incremental → Append All | Large append-only sources have reliable watermarks or change tracking. | Limits processing scans, but depends on correct checkpoints/replay handling; new-work replays can duplicate rows. |
| Full → Append New Only | Duplicate prevention matters or reliable incremental extraction is unavailable. | Full scan and distributed hash comparison; inserts unseen rows, including changed hashes for existing keys. |
| Incremental → Append New Only | Limit extraction and also prevent repeated eligible hashes. | Hash comparison covers only the extracted scope; watermark correctness still matters. |
| Full / Incremental → SCD1 | Only latest business-key values matter. | Updates existing keys and inserts new ones without retaining historical versions. |
| Full / Incremental → SCD2 | Audit, historical reporting or time-based analysis needs prior values. | Tracks versions using business keys, effective dates and tracked columns; unchanged tracked values do not add versions. |
