# Governance Dashboard

Find a dataset by steward or search for it directly. This offline dashboard shows recorded permissions and approved use as of the export date (Preview).

[![Invoices table with its classification, owner, latest run and contract version](assets/product/invoices.png)](assets/product/invoices.png){ .fo-screenshot }

In this example, Invoices has a Confidential classification and an active contract.

## Review a table

1. Select the stewardship group and open a table. Check its workspace and store before comparing tables that share a name.
2. Read the approved description and classification. Check the profile date and sample capture status. [Disclosure limits](#profile-disclosure) apply even when the table has a Data Contract.
3. Compare the Data Agreement with the [OneLake access inventory](solutions/effective-data-access.md). A recorded assignment cannot establish every effective permission. Missing evidence leaves access unknown.
4. Compare the latest attempted Run with the last published Write. Use the [Engineering Dashboard](metadata-dashboard-architecture.md) to investigate failures.

## Read the evidence

Coverage uses all active catalogue datasets in the current overview or group. Each physical asset counts once. Classification, verified active Contract and effective associated Agreement counts are independent. Unassigned includes unresolved, conflicting, inactive and pending ownership decisions. Inventory filters leave scope totals unchanged.

| Display | Authoritative Metadata and limits |
| --- | --- |
| Stewardship | `METADATA_DATA_STEWARD.steward_id` groups assets across workspaces. `members_json` identifies the Primary and supporting members. `group_code` and description supply the function and context. There is no separate domain field. The standard resolver checks `METADATA_DATA_OWNERSHIP`, approved transfers, and published `METADATA_DATA_LINEAGE` evidence. |
| Identity and storage | `METADATA_DATA_CATALOGUE` supplies the physical workspace ID, table ID and asset type used for joins, plus item, workspace name, store, schema and table or file path and format. The last observation and `columns_json` describe the recorded schema. |
| Description and sensitivity | The active `METADATA_DATA_CONTRACT_ACTIVATION` selects the exact frozen `METADATA_DATA_CONTRACT`. Its hash-verified payload provides descriptions, classifications and Guardrail types. AI suggestions come separately from validated `METADATA_PIPELINE_RUN.profiling` assessments. They never count toward coverage. |
| Agreements | The exact associated `METADATA_DATA_AGREEMENT` supplies purpose and approved usage only after digest, date and applicable ownership checks. This does not grant or prove access. |
| Access | The most recently recorded attributable `METADATA_DATA_ACCESS` snapshot supplies principals, roles, actions, states, permission source, observed path scope, verification status and evidence commit time. It may omit inherited rights, files or unmatched paths. Empty scans cannot be inferred from missing rows. |
| Sample | `METADATA_DATA_SAMPLE` supplies the latest dated capture status. There is no persisted permission to redistribute samples offline. Row contents are never selected. |
| Profile | `METADATA_DATA_PROFILED` supplies the most recent attributable snapshot, scope, mode, row limit and commit time. Historical profiles do not establish current shape or volume. Tied snapshots and observations missing physical keys are excluded. |
| Last updated | Target operations in `METADATA_PIPELINE_RUN` supply the latest attempted Run by start time and its outcome. A published write uses operation completion time, even if a later stage failed. Missing completion time leaves publication time uncertain. No exact storage commit time or live freshness guarantee is inferred. |

### Profile disclosure

The dashboard withholds counts by default. To release row, null and distinct counts only, verify all three conditions.

1. Every recipient has clearance.
2. The latest snapshot matches the catalogue schema. The verified Contract classifies the dataset and every column as `Public`.
3. You supply a tuple of exact snapshot IDs in `released_profile_ids`.

A recorded zero remains zero. The export excludes sample rows, extrema, distributions, frequencies, assessment rationale, raw permissions and journals.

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
