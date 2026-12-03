# Data Sensitivity and Classification

Classify data by **meaning and disclosure risk**, not just column names.

| Level | Meaning |
| --- | --- |
| **Unclassified** | Approved for public release. |
| **Restricted** | Internal information or information still under review. |
| **Confidential** | Sensitive personal, financial, operational or proprietary information. |

Governance can add more classification levels.

## Policy basis

FabricOps defaults use **National University of Singapore (NUS) Data Management Policy v4.0** as their design and policy reference basis. NUS classification principles inform the independently authored synthetic teaching examples, including student-data scenarios.

## The review loop in FabricOps

![FabricOps Sensitivity Assessment Review Loop](../assets/FabricOps%20Sensitivity%20Assessment%20Loop.png)

A dataset and its Responsible Data Steward enter the review. The DMP 4.0 policy and organisation- or domain-specific Steward Rules guide AI suggestions for each column and for the table as a whole.

The Data Steward reviews each suggestion, accepting it or overriding it with a reason. The result is the **Final Classification** for every column and the dataset overall.

**Past Reviews** retain review decisions and reasons. They inform future AI suggestions; Steward Rules remain separate guidance alongside the policy.

## Try it on your own data

Choose a precomputed scenario or upload a CSV. Generate an assessment prompt for an organisation-approved AI assistant, then paste its JSON response to review provisional classifications. This demonstration does not approve a Data Contract.

<div class="sensitivity-calculator" data-sensitivity-calculator>
  <details class="sensitivity-calculator__examples">
    <summary>Compare classification patterns or pick a precomputed scenario</summary>
    <div class="sensitivity-calculator__policy-scroll" data-dataset-lessons></div>
  </details>
  <section class="sensitivity-calculator__try" aria-label="Try it on your own data">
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

Run an AI assessment against an existing profile:

```python
from fabricops_kit import profile_table, assess_data_sensitivity

profile = profile_table(store="Bronze", schema="demo", table_name="orders")
assessment = assess_data_sensitivity(profile)
```

The result contains a dataset classification, column classifications and supporting reasons. Reuse an existing `profile_result` from Read or Write to avoid profiling twice.

In **01 Governance → Data Contract**, assess the table or selected columns, accept or override each suggestion with a reason, then **Apply to draft → Save draft → Freeze**. Freeze requires the owning Data Steward (Lead).

After applying a [sensitive data treatment](sensitive-data-treatments.md), reassess the transformed output.

[Assessment API and settings](../api/reference/assess_data_sensitivity.md) · [Author and freeze a Data Contract](../guided-demo/03-author-and-freeze-data-contract.md)

## Further reading

For stewardship and ownership workflows, see [Establish Governance context](../guided-demo/01-establish-governance-context.md), [Data Steward](../api/reference/widget_data_steward.md) and [Data Agreement](../api/reference/widget_data_agreement.md).

For metadata storage details, see [METADATA_DATA_CONTRACT](metadata/metadata_data_contract.md) and [METADATA_DATA_OWNERSHIP](metadata/metadata_data_ownership.md).
