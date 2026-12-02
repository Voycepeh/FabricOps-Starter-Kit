# Data Sensitivity and Classification

Classify data by **meaning and disclosure risk**, not just column names.

| Level | Meaning |
| --- | --- |
| **Unclassified** | Approved for public release. |
| **Restricted** | Internal information or information still under review. |
| **Confidential** | Sensitive personal, financial, operational or proprietary information. |

Governance can add more classification levels.

<div class="sensitivity-calculator" data-sensitivity-calculator>
  <section class="sensitivity-calculator__try" aria-labelledby="sensitivity-try-title">
  <h2 id="sensitivity-try-title">Try an assessment</h2>
  <p>Choose a classification pattern to see why the columns and table receive their labels. Or upload a CSV and copy its profile for assessment in your AI assistant.</p>
  <form>
    <div class="sensitivity-calculator__source-options">
      <div class="sensitivity-calculator__source">
        <label for="sensitivity-dataset-file">Upload a CSV</label>
        <div>
          <input id="sensitivity-dataset-file" type="file" accept=".csv,text/csv" aria-describedby="sensitivity-file-help" data-dataset-file>
          <small id="sensitivity-file-help">UTF-8 CSV with headers, up to 2 MB and 500 columns.</small>
        </div>
      </div>
      <div class="sensitivity-calculator__source">
        <label for="sensitivity-dataset-select">Or choose a classification pattern</label>
        <div>
          <div class="sensitivity-calculator__dataset-picker">
            <select id="sensitivity-dataset-select" data-dataset-select aria-describedby="sensitivity-dataset-select-help" disabled>
              <option value="">Loading datasets…</option>
            </select>
          </div>
          <small id="sensitivity-dataset-select-help">Each example illustrates a different relationship between column and table classifications.</small>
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
        <div data-handling-summary hidden></div>
        <div data-results hidden></div>
      </div>
      <aside class="sensitivity-calculator__ai" data-ai-prompt>
        <div><strong>Assess with your AI assistant</strong><p>Copy the FabricOps assessment skill with this dataset's metadata and findings. Paste the prompt pack into GPT, ChatGPT, Copilot or another approved assistant.</p></div>
        <button type="button" class="md-button md-button--primary" data-copy-ai-prompt disabled>Copy AI assessment prompt</button>
        <small data-ai-copy-status role="status" aria-live="polite">The prompt includes column names and statistics; raw rows and values stay in your browser.</small>
      </aside>
      <p class="sensitivity-calculator__approval">Keep the assessment or override its classification with a reason in the <a href="../../guided-demo/03-author-and-freeze-data-contract/">Data Contract widget in 01 Governance</a>.</p>
    </section>
  </form>
  </section>
  <details class="sensitivity-calculator__examples">
    <summary>Compare classification patterns</summary>
    <div class="sensitivity-calculator__policy-scroll" data-dataset-lessons></div>
  </details>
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
3. Select **Save review → Apply to draft**, then save and freeze the Contract to approve.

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

In **Data Contract → Assess sensitivity**, review dataset-level reasoning separately from the column table. The table compares AI suggestions, explanations, existing approved labels and reviewer decisions. Authorised team members or central Governance can **Save review**; overrides require rationale. Saving appends to `METADATA_SENSITIVITY_FEEDBACK`, without raw sample rows and without changing the Contract. **Apply to draft**, then save and freeze through the existing Contract lifecycle. Freezing requires resolved ownership and the owning team's Data Steward (Lead). Members can prepare reviews and drafts. Approved classifications remain in `METADATA_DATA_CONTRACT`.

Sensitivity feedback remains retained and does not change prompts automatically. Optional contextual guidance is scoped directly to a steward. Old domain settings remain archived and are no longer applied to new assessments. Organisation-wide requirements and exact Contract classifications continue to take precedence. AI endpoint, description and sample-sharing permissions remain centrally controlled through sensitivity policy settings.
