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
