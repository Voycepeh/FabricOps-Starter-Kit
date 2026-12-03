# Data Sensitivity and Classification

Classify data by **meaning and disclosure risk**, not just column names.

| Level | Meaning |
| --- | --- |
| **Unclassified** | Approved for public release. |
| **Restricted** | Internal information or information still under review. |
| **Confidential** | Sensitive personal, financial, operational or proprietary information. |

Governance can configure additional classification levels.

## Policy basis

FabricOps defaults use **National University of Singapore (NUS) Data Management Policy v4.0** as their design and policy reference basis. NUS classification principles inform the independently authored synthetic teaching examples, including student-data scenarios.

## How the review works

![FabricOps Sensitivity Assessment Review Loop](../assets/FabricOps%20Sensitivity%20Assessment%20Loop.png)

The dataset and its Responsible Data Steward are assessed against the DMP 4.0 policy and applicable Steward Rules. AI suggests classifications for each column and the dataset as a whole. The Data Steward accepts or overrides each suggestion with a reason, establishing the **Final Classification**. **Past Reviews** retain decisions and reasons to inform future suggestions; Steward Rules remain separate guidance.

## Try it on your own data

Explore a precomputed scenario or upload a CSV. The calculator prepares an assessment prompt for an AI assistant you choose; paste the returned JSON to inspect provisional column and dataset classifications.

**No Fabric workspace or FabricOps installation is required.** The calculator runs in your browser and does not call an AI provider. Raw CSV rows and values are not included in the prompt.

<div class="sensitivity-calculator" data-sensitivity-calculator>
  <details class="sensitivity-calculator__examples">
    <summary>Explore precomputed scenarios</summary>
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
      <p class="sensitivity-calculator__approval">This calculator is for exploration only; it does not create or approve a Data Contract. Assess governed datasets in **01 Governance → Data Contract**.</p>
    </section>
  </form>
  </section>
  <noscript>Enable JavaScript to run the calculator.</noscript>
</div>

## Use sensitivity assessment in FabricOps

There are two routes, depending on what you are doing:

| Where | What to run | When to use it |
| --- | --- | --- |
| **01 Governance notebook** | `widget_data_contract()` | The primary route. Open **Data Sensitivity Assessment** from **Table** or **Columns**, review suggestions, accept or override with a reason, then save and freeze the Data Contract. The owning Data Steward (Lead) approves the frozen Contract. |
| **02 Pipeline notebook** | `setup_pipeline(sensitivity_assessment_enabled=True)` or `assess_data_sensitivity(profile_result)` | Opt in to automatically assess newly completed Standard profiles, or manually reassess an existing profile. Pass the existing `profile_result` from `orchestrate_read()` or `orchestrate_write()`. It reuses the profile and returns provisional AI recommendations; it does not save or approve a Data Contract. |

FabricOps attempts embedded Fabric AI automatically. If AI Functions are unavailable in the current Fabric runtime, the assessment reports the failure and remains incomplete. No fallback classification is generated. Sample-value sharing still requires `ai_allow_value_samples`; description sharing retains its own Governance permission. Existing saved `enabled` and `ai_endpoint_approved` preferences are ignored.

For the Governance walkthrough, see [Step 3 — Author the Data Contracts](../guided-demo/03-author-and-freeze-data-contract.md#assess-sensitivity-of-the-02a-outputs). For exact function behaviour, see [`assess_data_sensitivity()`](../api/reference/assess_data_sensitivity.md) and [`widget_data_contract()`](../api/reference/widget_data_contract.md).

Automatic assessment reuses the exact newly completed Standard profile and combines statistics, recommendations and AI execution status in one display. Historical or not-due profiles are not reassessed. The guided-demo variants opt in for teaching; the standard template keeps the feature off. Data Contract review and approval remain separate.
