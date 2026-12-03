# Data Sensitivity and Classification

Classify data by **meaning and disclosure risk**, not just column names.

| Level | Meaning |
| --- | --- |
| **Unclassified** | Approved for public release. |
| **Restricted** | Internal information or information still under review. |
| **Confidential** | Sensitive personal, financial, operational or proprietary information. |

Governance can add more classification levels.

## Policy basis

FabricOps defaults use **National University of Singapore (NUS) Data Management Policy v4.0** as their design and policy reference basis. NUS classification principles inform the independently authored synthetic teaching examples, including student-data scenarios. For NUS deployments, apply relevant NUS policy requirements. Other organisations' configured policies, regulatory obligations and approval authority take precedence. FabricOps is independently developed and is not NUS-certified or officially endorsed. No restricted policy PDF or extensive policy extracts are distributed.

## The review loop in FabricOps

AI suggests a classification for each column and for the table as a whole. The Data Steward accepts or overrides the suggestions, giving a reason for overrides. **Apply to draft → Save draft → Freeze** retains the final classifications and assessment reasoning in the Data Contract; Freeze requires the Data Steward (Lead).

Past frozen Contract reviews can inform improved steward guidance, which is reviewed and published separately. This is a human-governed improvement loop. Organisation requirements take precedence over supplemental guidance. The calculator below demonstrates the AI assessment step; it does not save or approve a Contract.

## Standalone demonstration

Upload a CSV, review its profile and metadata, copy the assessment prompt, then use ChatGPT, Claude, Copilot or another organisation-approved assistant. Paste the returned JSON below to validate and display provisional dataset and column results. Prompt generation supports up to 80 columns per assessment. The JSON transports AI recommendations for review; it is not an approved classification. The public calculator makes no AI provider API calls.

<div class="sensitivity-calculator" data-sensitivity-calculator>
  <details class="sensitivity-calculator__examples">
    <summary>Compare classification patterns</summary>
    <div class="sensitivity-calculator__policy-scroll" data-dataset-lessons></div>
  </details>
  <section class="sensitivity-calculator__try" aria-labelledby="sensitivity-try-title">
  <h2 id="sensitivity-try-title">Try an assessment</h2>
  <p>Use “View example” in the comparison above to explore column and table classifications, or upload a CSV below. Review the profile, then copy the prompt for assessment in your AI assistant.</p>
  <form>
    <div class="sensitivity-calculator__source-options">
      <div class="sensitivity-calculator__source">
        <label for="sensitivity-dataset-file">Upload a CSV</label>
        <div>
          <input id="sensitivity-dataset-file" type="file" accept=".csv,text/csv" aria-describedby="sensitivity-file-help" data-dataset-file>
          <small id="sensitivity-file-help">UTF-8 CSV with headers, up to 2 MB and 500 columns.</small>
        </div>
      </div>
    </div>
    <p role="status" class="sensitivity-calculator__status" aria-live="polite"></p>
    <section class="sensitivity-calculator__assessment" aria-labelledby="sensitivity-assessment-title" data-calculator-inputs tabindex="-1" hidden>
      <header class="sensitivity-calculator__assessment-header">
        <h3 id="sensitivity-assessment-title" data-profile-name></h3>
      </header>
      <p data-dataset-description></p>
      <div class="sensitivity-calculator__workspace">
        <section class="sensitivity-calculator__sample" aria-labelledby="sensitivity-sample-title" data-sample-data hidden>
          <h4 id="sensitivity-sample-title">Data preview</h4>
          <p class="sensitivity-calculator__preview-note">Up to 10 rows are shown. The statistical profile covers the complete CSV.</p>
          <div class="sensitivity-calculator__sample-table" data-sample-rows></div>
        </section>
        <div data-results hidden></div>
        <div data-handling-summary hidden></div>
      </div>
      <aside class="sensitivity-calculator__ai" data-ai-prompt>
        <div><strong>Assess with your AI assistant</strong><p>Copy the FabricOps assessment skill with this dataset's metadata and findings. Paste the prompt pack into ChatGPT, Claude, Copilot or another organisation-approved assistant.</p></div>
        <button type="button" class="md-button md-button--primary" data-copy-ai-prompt disabled>Copy AI assessment prompt</button>
        <small data-ai-copy-status role="status" aria-live="polite">The prompt includes column names and statistics; raw rows and values stay in your browser.</small>
      </aside>
      <section aria-labelledby="sensitivity-import-title">
        <h4 id="sensitivity-import-title">Validate the AI response</h4>
        <label for="sensitivity-ai-response">Paste external AI JSON</label>
        <textarea id="sensitivity-ai-response" name="assessment-response" rows="8" autocomplete="off" spellcheck="false" style="width:100%;box-sizing:border-box" data-ai-response></textarea>
        <button type="button" class="md-button md-button--primary" data-import-ai-response disabled>Validate and import</button>
        <button type="button" class="md-button" data-download-ai-response disabled>Download resulting JSON</button>
        <p role="status" aria-live="polite" data-ai-import-status></p>
      </section>
      <p class="sensitivity-calculator__approval">This is a standalone demonstration. It does not create or approve a Data Contract. For a governed dataset, generate a fresh prompt in the <a href="../../guided-demo/03-author-and-freeze-data-contract/">Data Contract widget</a>; this CSV assessment cannot be imported into an unrelated Contract assessment.</p>
    </section>
  </form>
  </section>
  <noscript>Enable JavaScript to run the calculator.</noscript>
</div>

## Use in FabricOps

Assess an existing profile:

```python
from fabricops_kit import profile_table, assess_data_sensitivity

profile = profile_table(store="Bronze", schema="demo", table_name="orders")
assessment = assess_data_sensitivity(profile)
```

The result shows a table classification, each column's classification, and the reasons. If Read or Write already returned a `profile_result`, pass that directly to skip profiling again.

In **01 Governance → Data Contract**:

1. Run **Data Sensitivity Assessment** from **Table** for all columns or **Columns** for the selected column.
2. Keep the assessed classification or override the same field with a reason.
3. Select **Apply to draft**, then **Save draft** to persist and **Freeze** for Data Steward (Lead) approval.

After applying a [sensitive data treatment](sensitive-data-treatments.md), reassess the transformed output.

[Assessment API and settings](../api/reference/assess_data_sensitivity.md) · [Author and freeze a Data Contract](../guided-demo/03-author-and-freeze-data-contract.md)

### Stewardship and approval

**Data Steward maintains Lead-led stewardship teams; Data Contract selects the owning team and captures assessment feedback.** Engineering uses the AI-only [`assess_data_sensitivity()`](../api/reference/assess_data_sensitivity.md#signature) function and has no feedback widget. An unavailable, denied or invalid AI response leaves assessment incomplete, without heuristic classification or a deterministic fallback.

In **01 Governance → Data Steward**, register stewards and their authorised Fabric principal IDs, then select the team for each source dataset in Data Contract. Every registered dataset must resolve to one accountable steward before Contract review or freeze. Complete published lineage carries that steward from A to B to C. Combining several inputs with the same steward needs no Agreement.

Open **Data Agreement** only when changing the steward or combining different stewards. Record the final accountable steward, why ownership changes and continuing contributor responsibilities. Each affected source/current team and the proposed accountable team approves independently through its Data Steward (Lead). Replaced Lead approvals cannot finish a pending Agreement; completed approval history is retained. HR and Finance can contribute to one IT-owned output; subsequent IT-owned outputs inherit IT without additional Agreements. Incomplete lineage, changed source owners or a changed final steward prevents approval. Self-reads retain the prior target owner for that publication; unknown ownership and cycles across datasets remain unresolved.

Ownership uses a small Governance-owned link table and the existing Data Agreement lifecycle:

| Metadata | Simple fields and meaning |
| --- | --- |
| `METADATA_DATA_STEWARD.team_json` | One accountable Data Steward (Lead) and Members acting as Data Managers. Delegation is restricted to access/sharing requests; Contracts, classifications and transfers require the Lead. Identities use exact Fabric principal IDs; role labels alone grant no approvals. Older individual rows remain linked but need a Lead identity before new approvals. |
| `METADATA_DATA_OWNERSHIP` | `asset_workspace_id`, `table_id`, `asset_type`, `steward_id`, `ownership_json`, plus standard audit fields. One current explicit dataset link; the JSON retains the rationale, the reviewed lineage fingerprint and any approving Agreement reference. Downstream datasets resolve their steward through lineage. |
| `METADATA_DATA_AGREEMENT.participants_json` | Any number of participating steward IDs, roles and optional display names. Replaces fixed provider/recipient columns. |
| `METADATA_DATA_AGREEMENT.ownership_json` | For a transfer/conflict: output dataset, previous and final owner, source table/column contributions, continuing responsibilities, lineage fingerprint and each party's approval. Ordinary sharing terms can leave it empty. |
| `GOVERNANCE_WIDGET_SETTINGS` | Governance administrators and optional reviewed prompt guidance; team authority is defined in METADATA_DATA_STEWARD.team_json; dataset assignments and Agreements are not stored here. |

Each approval appends a new immutable Data Agreement version. Final approval updates the dataset link to the agreed steward; an incomplete proposal never changes it. The two Metadata tables commit independently: if linking fails after approval, ownership remains unresolved and Governance retries **Finish ownership transfer** without collecting approvals again. Continuing responsibilities are reviewed text, while source table/column contributions are structured. Existing sharing controls still apply where they already require terms; routine ownership inheritance does not create extra Agreements.

`setup_metadata_tables()` automatically converts released v0.5.0 provider/recipient columns into two participants, preserving names, roles, dates, authored JSON, audit history and existing frozen Agreement hashes. Mixed old/new layouts fail without changing the source table. Repeated setup is safe. Before new-format agreements are authored, restore the pre-upgrade Delta version to roll back; after new writes, retain and use the new schema. Existing sharing parties are not automatically treated as dataset owners: explicitly register source stewardship when adopting ownership enforcement.

## One review and Contract history

In **Data Contract → Data Sensitivity Assessment**, choose **Embedded AI** to use the configured Fabric AI, or **External AI** to generate a prompt from the current Table or Columns assessment. External AI needs no API key or provider integration. Download or copy the prompt, use an organisation-approved assistant, then paste its JSON and select **Validate and import**. Endpoint approval for Fabric AI does not authorise third-party sharing. Governance description-sharing settings continue to control current profile names and descriptions; authorised Past Reviews are included independently of that setting. No raw sample rows or values are exported.

Both methods use the same versioned response schema and review editor. The assessment ID binds the response to the current context; changed profiles, policy, descriptions or scope require a fresh prompt. Every supplied column reference must appear exactly once. Unknown remains null, distinct from Unclassified. A known dataset classification must retain the highest included column classification. Existing approved and inherited protections cannot be silently lowered.

Review dataset reasoning separately from the column table. The table shows actual column names, suggestions, rationales and existing approved labels. Keep a suggestion or override it with a reason. **Apply to draft** stages classifications and assessment provenance only. **Save draft** persists them in `METADATA_DATA_CONTRACT.contract_payload_json`; **Freeze** approves that immutable version and requires the owning team's Data Steward (Lead). Members may prepare the review but cannot give final approval.

Governed Data Contract assessment and external prompt generation require one resolved active stewardship team and an authorised team member, Lead or Governance administrator. Standalone profile assessment and the CSV demonstration remain usable without a dataset assignment.

Final approved classifications remain in Contract Enrichment. The optional versioned `sensitivity_assessment` history retains recommendations, column and dataset reasoning, skill version/hash, provider/model where known, policy fingerprint/revision, Profile snapshot and Run references, review identity/time and override rationales. New reviews also retain the actual assessment operator separately from the reviewer, explicit reviewed decisions and references to selected frozen memory. It excludes raw samples. Frozen versions without this optional section remain readable.

## Retired sensitivity feedback table

`METADATA_SENSITIVITY_FEEDBACK` is retired. Active assessment, review, guidance and fresh metadata setup no longer read, write or create it. Existing physical tables and historical rows remain intact; setup does not drop them. Historical rows lack reliable Contract ID/version references, so FabricOps does not guess associations or migrate them into Contract history.

Assessment prompts reuse up to 12 relevant frozen reviews within a 24,000-character record budget, selecting from at most 20 recent same-dataset and 80 recent current-team frozen versions. Carried-forward assessment IDs are deduplicated. Dataset history can predate a transfer; other-dataset examples require matching column names and both original and current ownership by the current team. Matching names alone do not establish matching business meaning. History remains contextual, subject to current policy and approved protection; missing historical decisions are not inferred. Authorised historical names, classifications, decisions and rationales are included regardless of `ai_allow_descriptions`; this setting continues to govern unrelated current-profile context. Historical memory excludes raw sample values and operator/reviewer identities. Use only an organisation-authorised AI service, including when exporting prompts. The selected history participates in the context hash for both assessment methods, so changed memory requires a fresh response.

Optional steward guidance draws only on reviewed frozen Contract history for datasets still owned by that steward, and is published separately after human review. Unapproved drafts and legacy feedback are excluded. Organisation requirements remain authoritative.
