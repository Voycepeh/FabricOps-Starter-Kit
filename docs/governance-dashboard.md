# Governance Dashboard

Open **Data stewards** to find a group or search for a dataset. The offline dashboard shows approved use and recorded permissions at export time (Preview).

[![Invoices in the Gold FabricStore with its classification, latest run and contract version](assets/product/invoices.png)](assets/product/invoices.png){ .fo-screenshot }

In this example, the latest run failed. **Last published** shows when a Write last published data.

Use [Create and manage Data Contracts](governance/data-contracts.md) to author the definition and [Pipeline approval and enforcement](governance/pipeline-oversight.md) to understand how it is applied.

## Review a table

1. Select a group. Compare its table and file totals. The classification breakdown covers tables only.
2. Filter by type, FabricStore or sensitivity. Open a table and confirm its workspace. **Back** restores the filters.
3. Read the approved description and classification. Check the profile date and sample capture status. [Disclosure limits](#profile-disclosure) apply even when the table has a Data Contract.
4. Compare the Data Agreement with the [OneLake access inventory](solutions/effective-data-access.md). A recorded assignment cannot establish every effective permission. Missing evidence leaves access unknown.
5. Compare the latest attempted Run with the last published Write. Use the [Engineering Dashboard](metadata-dashboard-architecture.md) to investigate failures.

## Read the evidence

Each physical asset counts once. A table counts as classified only when its verified active Contract supplies a sensitivity label. **Unassigned** includes unresolved, conflicting, inactive and pending ownership decisions.

Compare the approved purpose in the Data Agreement with the principals, permissions, scope and timestamps shown on the dataset. **Unknown** means no attributable access observations were found. The OneLake role scanner maps registered tables only.

??? info "Metadata sources and limits"

    | Display | Authoritative Metadata and limits |
    | --- | --- |
    | Stewardship | `METADATA_DATA_STEWARD.steward_id` groups assets across workspaces. `members_json` identifies the Primary and supporting members. `group_code` and description supply the function and context. There is no separate domain field. The standard resolver checks `METADATA_DATA_OWNERSHIP`, approved transfers, and published `METADATA_DATA_LINEAGE` evidence. |
    | Identity and storage | `METADATA_DATA_CATALOGUE` supplies the physical workspace ID, table ID and asset type used for joins, plus item, workspace name, store, schema and table or file path and format. The FabricStore is the recorded `layer` key, such as Bronze, Silver or Gold. A dash means it was not recorded. The last observation and `columns_json` describe the recorded schema. |
    | Description and sensitivity | The active `METADATA_DATA_CONTRACT_ACTIVATION` selects the exact frozen `METADATA_DATA_CONTRACT`. Its hash-verified payload provides descriptions, classifications and Guardrail types. AI suggestions come separately from validated `METADATA_PIPELINE_RUN.profiling` assessments. They never count toward coverage. |
    | Agreements | The exact associated `METADATA_DATA_AGREEMENT` supplies purpose and approved usage only after digest, date and applicable ownership checks. This does not grant or prove access. |
    | Access | The most recently recorded attributable `METADATA_DATA_ACCESS` snapshot supplies principals, roles, actions, states, permission source, observed path scope, verification status and evidence commit time. It may omit inherited rights, files or unmatched paths. Empty scans cannot be inferred from missing rows. |
    | Sample | `METADATA_DATA_SAMPLE` supplies the latest dated capture status. The exporter validates the saved sample against the latest exact profile, schema, physical asset and Run evidence. Missing or inconsistent evidence leaves the sample unavailable. |
    | Profile | `METADATA_DATA_PROFILED` supplies the most recent attributable snapshot, scope, mode, row limit and commit time. Historical profiles do not establish current shape or volume. Tied snapshots and observations missing physical keys are excluded. |
    | Last updated | Target operations in `METADATA_PIPELINE_RUN` supply the latest attempted Run by start time and its outcome. A published write uses operation completion time, even if a later stage failed. Missing completion time leaves publication time uncertain. No exact storage commit time or live freshness guarantee is inferred. |

### Sample protection

Only a verified active Contract can release a matching column at the lowest configured public level (`Unclassified` in the default policy or `Public`). A missing classification is a separate state. Confidential, restricted, protected and unapproved values are replaced with a fixed mask before serialization. Opening the HTML does not run an assessment.

When a validated sample lacks column decisions, generation requests a Fabric AI assessment using profile metadata without sample values. This can incur AI usage. Suggestions are labelled separately and cannot unmask values. If assessment is unavailable, unresolved cells stay masked. The sample uses the current verified Contract, which may differ from historical Run evidence.

### Profile disclosure

Counts are withheld by default. Only after clearance for **all recipients**, pass a tuple of exact profile snapshot IDs in `released_profile_ids`. The latest snapshot must match the catalogue schema, with the dataset and every column explicitly classified `Public` by the verified Contract. Other labels remain withheld. Only row, null and distinct counts qualify. A recorded zero remains zero. Extrema, distribution values, frequencies, masked cell originals, assessment rationale, raw permission details and raw journals are excluded.

## Publish a private snapshot

Run section 10 of `01_governance` after setup, or use the following in a configured Fabric notebook.

```python
from fabricops_kit import generate_governance_dashboard, setup_notebook

setup_notebook()
path = generate_governance_dashboard()
print(path)
```

The export creates a new HTML file under `Metadata/Files/dashboards/governance` by default. Choose a private Lakehouse key and directory with `store` and `relative_path`. Keep the file and older copies accessible only to reviewers authorised for **every** dataset, location, team and principal in the snapshot. Search, filters and collapsed sections do not restrict access. Opening the file offline performs no scans, queries or network requests.

Regenerate after changes. Each export resolves the current Primary and supporting members. Existing files retain their original evidence, including approvals that can subsequently expire. Remove old files under your retention policy. Allow driver memory for the directory, lineage, active catalogue and evidence. Run journals are streamed during generation. Metadata sources are read independently, so publish between updates when a consistent review point matters.

For a private review, open [the API reference](api/reference/generate_governance_dashboard.md) for the export parameters. Microsoft Fabric runtime validation is pending.
