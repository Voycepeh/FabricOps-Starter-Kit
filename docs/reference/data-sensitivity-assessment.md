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
  <p>Choose an example or upload a CSV to see the assessment and copy a prompt for AI review.</p>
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
        <label for="sensitivity-dataset-select">Or choose a dataset</label>
        <div>
          <div class="sensitivity-calculator__dataset-picker">
            <select id="sensitivity-dataset-select" data-dataset-select aria-describedby="sensitivity-dataset-select-help" disabled>
              <option value="">Loading datasets…</option>
            </select>
          </div>
          <small id="sensitivity-dataset-select-help">Synthetic datasets include their business meanings. Selecting one runs the assessment.</small>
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
        <div><strong>Assess with AI</strong><p>Copy the FabricOps assessment skill with this dataset's metadata and findings. Paste it into ChatGPT, Copilot or another approved assistant.</p></div>
        <button type="button" class="md-button md-button--primary" data-copy-ai-prompt disabled>Copy AI assessment prompt</button>
        <small data-ai-copy-status role="status" aria-live="polite">Raw CSV rows and values are excluded. Check what you share externally.</small>
      </aside>
      <p class="sensitivity-calculator__approval">Data Stewards approve classifications in the <a href="../../guided-demo/03-author-and-freeze-data-contract/">Data Contract</a>.</p>
    </section>
  </form>
  </section>
  <section class="sensitivity-calculator__how" aria-labelledby="sensitivity-how-it-works">
    <h2 id="sensitivity-how-it-works">How it works</h2>
    <p><strong>Rules identify signals.</strong> AI can interpret business context. <strong>Data Stewards approve</strong> classification in the Data Contract.</p>
  </section>
  <details class="sensitivity-calculator__examples">
    <summary>Explore the 8 example datasets</summary>
    <p>Each story matches a dataset in the calculator. Select one to inspect its columns and assessment.</p>
    <div class="sensitivity-calculator__dataset-stories" data-dataset-stories></div>
  </details>
  <noscript>Enable JavaScript to run the calculator.</noscript>
</div>

**Needs review** means the classification is unresolved. The handling level shown is precautionary, not an approval.

<details class="sensitivity-calculator__methodology" markdown="1">
<summary>Advanced: FabricOps implementation and policy configuration</summary>

FabricOps Read/Write reuses standard profile evidence, without another source scan or AI call. Persistent runs store advisory results in `METADATA_PIPELINE_RUN.profiling[].sensitivity_assessment`.

### Notebook assessment

```python
from fabricops_kit import profile_table
result = profile_table(store="Bronze", schema="demo", table_name="orders", assess_sensitivity=True)
assessment = result["sensitivity_assessment"]
```

### Governance configuration

In **01 Governance → Sensitivity Settings**, add, test and publish rules and extra classification levels. Published requirements and approved Data Contracts remain authoritative. Teaching examples are not executable rules.

[Review sensitive-data treatments](sensitive-data-treatments.md) or [author a Data Contract](../guided-demo/03-author-and-freeze-data-contract.md).

</details>
