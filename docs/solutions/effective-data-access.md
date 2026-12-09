# OneLake access inventory

Use the standard `03_access_scan` helper notebook to discover workspace Lakehouses and inventory observed OneLake roles and workspace assignments.

<span class="fabricops-release-status fabricops-release-status--preview">Preview</span>

![OneLake access inventory](../assets/EffectiveAccessScan.png){ .fabricops-solution-hero }

## The problem

Workspace roles, item permissions, and OneLake Security roles describe different access surfaces. Governance needs visibility into those assignments without requiring direct access to Engineering Lakehouses or asking Governance users to run an elevated scanner.

## The solution

**A Workspace Admin runs one standard helper notebook in each Engineering workspace.** The notebook discovers the current workspace’s Lakehouses and displays assignments and coverage. Optional single-Lakehouse Catalogue mapping can append observations to `METADATA_DATA_ACCESS`.

The scanner is an observation tool. It does not grant, revoke, or verify effective data access.

## How it works

| Stage | Responsibility |
| --- | --- |
| Configure access | Engineering uses native Fabric permissions and OneLake Security roles to grant consumers the required data access. |
| Run the scan | A Workspace Admin imports and runs `03_access_scan.ipynb` in the Engineering workspace being scanned. |
| Collect observations | FabricOps reads OneLake role assignments, workspace role assignments, visible item-access names, and optional caller-supplied group membership. |
| Map and publish | Optionally map observed paths to active registered Catalogue TABLE assets and append them to `METADATA_DATA_ACCESS`. |
| Review | Inspect the inventory and source coverage; optional mapped scans also provide unmatched observations. |

## Under the hood

??? info "Scanner permissions, identity resolution, and snapshot behaviour"

    Workspace assignment listing requires Member or Admin permissions and the appropriate Workspace API scope; Contributor is insufficient. OneLake role listing requires item Read permission and the appropriate OneLake API scope. The portal item-access endpoint is undocumented and its minimum permissions and stability are unverified. The Workspace Admin identity running the notebook is used; the scanner does not elevate permissions.

    The scanner reconciles principal types across visible sources. Object ID mappings take precedence over names. Ambiguous names and conflicting identity types remain unresolved. Group membership is not automatically enumerated: optional `GROUP_MEMBERSHIPS` values are caller-supplied direct membership, not directory-verified. Nested groups are not expanded.

    Automatic selectors such as `DefaultReader` remain selectors. Raw portal permission bitmasks are preserved without decoding them into data grants. Item Read alone does not establish permission to read table data. SQL endpoint permissions are outside the scanner's scope.

    With the active Catalogue and a configured target, only active registered TABLE assets for the scanned physical workspace and Lakehouse are mapped. Files paths and unregistered paths remain in `unmatched`. The shared Metadata Lakehouse must already contain the Catalogue and Access tables; the runner needs Catalogue read access and scoped write access to `METADATA_DATA_ACCESS`.

    Every new row has `access_verification_status = "UNVERIFIED"`. The scanner records observations, not effective-access conclusions. The original assignment, matched permission path, group mapping source, and complete OneLake role rules are retained in `permission_details_json`. A missing row or unavailable source is not evidence that access is absent. Each run appends a new snapshot; it does not replace prior history or change Fabric permissions.

## Example

??? info "Run the standard helper notebook"

    The recommended route is the standard helper rather than a manually assembled scanner call:

    1. Import [`03_access_scan.ipynb`](https://raw.githubusercontent.com/Voycepeh/FabricOps-Starter-Kit/main/templates/notebooks/03_access_scan.ipynb) into the Engineering workspace.
    2. Attach a Fabric Environment with the package installed and run the notebook.
    3. Review assignments and source coverage. The default call does not persist observations.

    ```python
    from fabricops_kit import scan_onelake_role_members

    result = scan_onelake_role_members()
    ```

    To include item access, pass `portal_base_url` with the HTTPS WABI origin observed in the browser Network panel for `metadata/access/artifacts`. Do not copy a bearer token. For optional Catalogue mapping and persistence, provide a specific Lakehouse ID, configured target, and Catalogue DataFrame as described in the function reference.

!!! warning "Preview workaround"

    Name resolution uses an undocumented Power BI portal item-access endpoint. Its contract, minimum permissions, and availability can change. A successful scan does not prove that all permission sources were available or that a user can read the data. Verify access separately using the intended consumer identity and access path.

## Go deeper

- [Guided Demo Step 7 — configure, inspect, and consume](../guided-demo/07-consume-governed-data.md)
- [Notebook templates](https://github.com/Voycepeh/FabricOps-Starter-Kit/tree/main/templates/notebooks)
- [Function reference: `scan_onelake_role_members`](../api/reference/scan_onelake_role_members.md)
- [`METADATA_DATA_ACCESS` schema](../reference/metadata/metadata_data_access.md)
- [Microsoft Learn: Create and manage OneLake security roles](https://learn.microsoft.com/en-us/fabric/onelake/security/create-manage-roles)
- [Microsoft Learn: Data security in OneLake](https://learn.microsoft.com/en-us/fabric/onelake/get-started-security)
- [Workspace assignment API permissions](https://learn.microsoft.com/rest/api/fabric/core/workspaces/list-workspace-role-assignments)
- [OneLake role API permissions](https://learn.microsoft.com/rest/api/fabric/core/onelake-data-access-security/list-data-access-roles)
