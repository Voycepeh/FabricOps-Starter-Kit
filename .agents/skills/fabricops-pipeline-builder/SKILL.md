---
name: fabricops-pipeline-builder
description: Build or update a Microsoft Fabric notebook pipeline in a consumer repository using an installed FabricOps Starter Kit release, from /start or a natural-language request.
---

# FabricOps Pipeline Builder

## Discover the project

Use this workflow when the agent supports `/start` for the skill, or when asked in natural language to build a FabricOps pipeline. On `/start` without a requirement, inspect the project and ask what the pipeline should do.

- Read the consumer's `AGENTS.md`, dependency declarations and lockfiles, existing pipeline items, and deployment instructions. Find the directory connected to Fabric Git and the intended development workspace. Check the installed version with `python -c "from importlib.metadata import version; print(version('fabricops-kit'))"` in the consumer's Python environment. Reuse the project's pin and Environment. If FabricOps is absent, use the team's approved wheel source and pin the version in its existing dependency workflow. The bundled example uses v0.5.0.
- Discover configured aliases, store types, schema conventions and the `00_env_config` deployment from existing configuration or the maintainer. Use only non-sensitive information in committed files, prompts and validation output. Fabric resolves physical workspace and item IDs in the runtime configuration. Confirm what each alias maps to and whether different aliases could refer to the same location.
- Match the [released 02_pipeline template and API reference](https://voycepeh.github.io/FabricOps-Starter-Kit/releases/) to the installed version. Treat the bundled example as a structural scaffold, not as the consumer's package-version baseline. Other releases need compatible behavior as well as signatures. If the installed release uses different authoring conventions for the requested behavior, explain the gap and ask for a supported alternative or an approved version change. Use the [current canonical notebook](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/templates/notebooks/02_pipeline.ipynb) to understand the structure.

## Resolve missing decisions

Ask only for information discovery and the request did not answer. Group related questions.

- **Source and destination.** Get the configured store aliases, physical table schemas and names, or Lakehouse Files paths and formats. For tables in schemaless stores use `schema=None`. For multiple targets, confirm one owning pipeline per target and whether independent publication is acceptable. Confirm the notebook name and Git folder when discovery leaves them ambiguous.
- **Transform and keys.** Confirm input/output columns, filters, joins, grain, and null handling where relevant. For latest-row deduplication, confirm the business key and an order that breaks ties deterministically. Distinguish transformation keys, incremental watermarks, and SCD processing keys.
- **Read and Write modes.** Confirm Full or Incremental Read per table source and a Write strategy per target. Use the installed release's [Read & Write Modes](https://voycepeh.github.io/FabricOps-Starter-Kit/reference/read-and-load-strategies/) and callable docs. For the current Incremental API, require `read_mode="incremental"`, `read_parameters={"watermark_column": "..."}`, and explicit target store/schema/table coordinates that match one table Write exactly. Caller-owned `query` SQL cannot be combined with Incremental; Files use Full Read only. Without a manual seed, the first read without an accepted source-to-target checkpoint is a full bootstrap, and progress is committed only after the matching target publication succeeds. Choose Append All for immutable append-only events, SCD1 with stable business keys for mutable current-state records, and Append New Only only for whole-row hash deduplication (not business-key updates). Append All bootstrap requires a new or empty target. Use a populated, reliable watermark that advances for every new or changed source record; event/received time is safe for append-only sources only when late arrivals cannot occur.
- **Execution mode.** Default the review candidate to `Dry Run`. Use `Ungoverned` only when explicitly requested for an approved ungoverned target. For a Governed requirement, author a Dry Run candidate and document the existing Governance and Pipeline Promotion steps. Preserve the release's runtime admission gate. Git approval and an edited mode string cannot grant Governed authority.

If an essential alias, target, key, or mode choice remains unknown, show the missing decisions before producing a PR-ready notebook.

## Incremental Read pattern

Use Incremental only for a governed table source with a reliable source watermark and one explicit target. It is not a caller-authored SQL filter.

```python
source = orchestrate_read(
    store="Bronze",
    schema="demo",
    table_name="order_events",
    read_mode="incremental",
    read_parameters={"watermark_column": "ingested_at"},
    target_store="Silver",
    target_schema="demo",
    target_table_name="orders",
)

transformed_df = transform(source["dataframe"])

writes["orders"] = orchestrate_write(
    transformed_df,
    store="Silver",
    schema="demo",
    table_name="orders",
    write_mode="scd1",
    write_parameters={"key_columns": ["order_id"]},
)
```

- Keep `query=None`; put supported row transformations in the Transform section. If source-side filtering is essential, use a physical source view/table whose watermark still represents every eligible new or changed row.
- Without a seed, the first Incremental Read with no accepted checkpoint for this exact source-to-target pair reads the full eligible source as a bootstrap. Later reads return rows after that target's accepted watermark. Reading alone never advances progress; the matching successful `orchestrate_write()` commits it. A failed publication leaves the batch eligible for retry. The first Append All bootstrap requires a new or empty target.
- Choose a watermark that exists in the source and advances for every new or changed row. For append-only data, use an ingestion timestamp or increasing source sequence when available. A received/event timestamp can miss late-arriving records; use it only when that cannot happen. A mutable source needs a last-modified value updated on every change.
- `orchestrate_write()` adds `_row_hash` and its standard target audit columns automatically: `_committed_at`, `_committed_by`, `_activity_id`, `_workspace_id`, `_notebook_id`, and `_notebook_name`. Do not add these again. These are target-write fields, not automatically available on every source. The lower-level `write_lakehouse_table()` does not inject them; use `_committed_at` as a source watermark only when it is already present and genuinely records source ingestion.
- Do not promise that Incremental eliminates every full-source scan. Current Lakehouse source observation aggregates the physical source before applying the incremental DataFrame filter; Warehouse observation uses a source-wide watermark aggregate. Due Standard profiling can also inspect the physical source. Incremental limits the batch passed to transformations and publication, but the observation and profiling costs still need to be measured.
- Verify the installed runtime supports both options before using them. After a manual Full backfill through a complete business day, use `read_parameters={"watermark_column": "updated_at", "initial_watermark": "2025-12-31"}` only with a populated target and a second-precision timestamp in the intended business clock. The first batch starts strictly after 23:59:59 that day. Existing accepted checkpoints take precedence. Missing or empty targets fail. Empty or failed batches never advance progress. Verify backfill coverage separately because a row probe cannot prove completeness. Keep the backfill separate and never replay it automatically.
- Do not add custom checkpoint tables, new audit columns, Delta Change Data Feed, or another incremental mechanism when the installed public API does not expose it. Use the supported watermark contract and explain its limits.

### High-volume performance

For large incremental sources, prefer the Warehouse reader when the source is in a Warehouse: FabricOps generates the watermark predicate as SQL and pushes the batch extraction into Warehouse. Incremental does not accept caller-owned `query`; when projection, business filters or a historical lower bound must execute in SQL, expose them through a Warehouse view and read that view. Keep the watermark column in the view and do not filter out records that must remain eligible for later processing.

Be explicit about the remaining costs: Warehouse incremental observation currently aggregates the source/view to establish its watermark (including MAX, COUNT_BIG and MIN); Lakehouse incremental currently reads the complete physical table before applying its Spark watermark filter. Profiling, Source Drift or other configured physical-source checks can add further full-source work. Do not promise that an incremental batch means no full-source scan.

For throughput-focused pipelines, disable optional work that is not required: `profiling_enabled=False`, `data_sample_enabled=False`, `sensitivity_assessment_enabled=False`, `grain_discovery_enabled=False`, `frequency_enabled=False`, and `source_drift_enabled=False`. Set `dq_diagnostics="none"` to omit failed-row samples while retaining applicable Guardrail checks. Avoid extra `count()`, `display()`, manual `profile_table()`, and forced `repartition_by` actions unless they serve a specific need; repartitioning triggers a shuffle. If profiling is requested, prefer one deliberate profile after the final Write rather than profiling every large Read and Write. Use `orchestrate_write(repartition_by=64)` to request parallel Spark partitions for a large simple Append All/Overwrite publication; this adds a shuffle. Reduce the count or omit it for small recurring batches. For a large simple Lakehouse table write, `partition_by="event_date"` controls physical Delta layout and `repartition_by=(64, "event_date")` shuffles Spark rows by key. A single date can concentrate work in one task. Omit the shuffle for small daily batches. Keep the same ordered physical columns across loads. Use an existing DATE column for daily partitions. A string or list/tuple of distinct column names is supported for Append All, Append New Only and Overwrite. Reject incompatible existing layouts, Warehouse, Files and SCD partitioning. The keyed SCD1/SCD2 merges do not use this simple-write repartition path.

## Generate the Fabric item

Use the [Bronze-to-Silver example](examples/bronze_to_silver.Notebook/notebook-content.py) as a source scaffold. Preserve its five section headings for the validator, the Fabric cell headers and PySpark metadata, and the canonical lifecycle.

1. **Setup.** Import the five public entry points from `fabricops_kit`. Call `setup_notebook()` before `setup_pipeline(pipeline_mode=...)`, with the mode explicit. Use the workspace's configured `00_env_config`. Keep cross-workspace configuration and Environment attachment in the existing deployment workflow.
2. **Read.** Use a separate `orchestrate_read()` call for each source and retain each result, with the DataFrame available under `["dataframe"]`. Make store, coordinates and Read Mode explicit in the call. For SQL, confirm the read-only query and its physical source against the installed release. Register additional sources with their own Read calls.
3. **Transform.** Keep business logic in dedicated PySpark cells. For reviewability, keep operation settings literal in the Read and Write calls. Retain project-owned transformation logic when editing an existing pipeline.
4. **Write.** Pass the transformed DataFrame to `orchestrate_write()` with the explicit target, strategy and any required processing parameters. Route business I/O through the orchestrators. Use supported contract and processing settings as supplied and reviewed by the project. Keep raw storage writes and Governance mutations out of the notebook.
5. **Finalize.** Call `finalize_pipeline(pipeline)` after the operations, passing the session from Setup.

Use `<name>.Notebook/notebook-content.py` and a version 2 [`.platform` descriptor](examples/bronze_to_silver.Notebook/.platform) within the Fabric-connected folder. For a new item set `metadata.displayName` and create a new UUID for `config.logicalId` with `python -c "import uuid; print(uuid.uuid4())"`. Check uniqueness among the repository's Fabric items. Preserve the directory, logical ID and supported dependency metadata when updating an existing item. The Git logical ID is Fabric item metadata. FabricOps derives the Pipeline ID at runtime. Keep the actual configuration bindings in approved deployment resources. See [Microsoft's notebook Git guide](https://learn.microsoft.com/en-us/fabric/data-engineering/notebook-source-control-deployment).

## Validate and prepare a PR

Run from the consumer root in its dependency environment. Supply every used store alias confirmed in the intended workspace, including any that appear only as Incremental target coordinates.

```sh
python .agents/skills/fabricops-pipeline-builder/scripts/validate.py \
  path/to/<name>.Notebook --store Bronze --store Silver --fabricops-version 0.5.0
```

Use the actual aliases and installed release in the command. Resolve failures before describing the result as PR-ready. Review the diff for real IDs, credentials, physical alias overlap, destructive writes, SQL scope, transformation assumptions and dependency changes. Static validation checks source code and declared aliases. Fabric validates actual store bindings, permissions, data, contracts and execution.

Report the artifact path, FabricOps version, sources and targets, Read and Write strategies, transformation/key decisions, execution mode, local validation command and result, and outstanding Fabric configuration or approval steps. Prepare the PR description and open a PR when requested. Use the consumer's normal review process before merging or syncing to Fabric.
