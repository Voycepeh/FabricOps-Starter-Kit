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
  <summary>Explore 10 classification stories</summary>
  <h2 id="sensitivity-policy-guide">Classification reference</h2>
  <p>Ten different situations show why meaning, linkage and release approval matter more than column names. These are learning examples, not automatic rules.</p>
  <div data-policy-guide>
  <div class="sensitivity-calculator__policy-scroll" role="region" aria-label="Configured classification meanings" tabindex="0">
  <table class="sensitivity-calculator__table" aria-labelledby="sensitivity-policy-guide">
  <thead><tr><th scope="col">Classification</th><th scope="col">Meaning</th></tr></thead>
  <tbody>
<tr><th scope="row">Unclassified</th><td>Approved for general or public release with minimal disclosure impact.</td></tr>
<tr><th scope="row">Restricted</th><td>For authorised internal use, including information whose classification is still uncertain.</td></tr>
<tr><th scope="row">Confidential</th><td>Sensitive or critical information, including personal or proprietary information and high-impact disclosures.</td></tr>
  </tbody></table></div>
  <div data-policy-details>
<details><summary>Public release (1 stories)</summary><ul>
<li data-assessment-example="C15"><strong>Campus map with unknown release status</strong><p>A campus map looks like ordinary visitor information, but nobody has confirmed whether this version can be shared. Check release approval before treating it as public.</p></li>
</ul></details>
<details><summary>Internal business information (1 stories)</summary><ul>
<li data-assessment-example="C06"><strong>Institutional email solely for business use</strong><p>An email column belongs to an institutional business directory. Work contact information may have a different disclosure impact from personal email even when both look identical.</p></li>
</ul></details>
<details><summary>Personal and sensitive information (1 stories)</summary><ul>
<li data-assessment-example="C03"><strong>Payroll with explicit category</strong><p>The column is called amount, but its business description says it records individual monthly salaries. This meaning changes the risk even though the values look like ordinary numbers.</p></li>
</ul></details>
<details><summary>Column names and value patterns (1 stories)</summary><ul>
<li data-assessment-example="C01"><strong>Unlabelled numeric amount</strong><p>A column called amount contains three numbers without any business explanation. It might represent a public total, an internal budget or someone's pay; more context is needed.</p></li>
</ul></details>
<details><summary>Information combined across columns (6 stories)</summary><ul>
<li data-assessment-example="T04"><strong>Staff number linked to employment salary band</strong><p>An HR table links staff numbers to salary bands. The same salary band that looks aggregated in isolation may reveal someone's pay when linked to a resolvable identifier.</p></li>
<li data-assessment-example="T09"><strong>Incompatible join granularity: contact for aggregate report plus unrelated large-cohort salary band</strong><p>A contact field exists in an aggregate report, while salary bands describe unrelated large groups. Their presence together is not proof that any named person can be linked to a salary.</p></li>
<li data-assessment-example="T10"><strong>Age band and department, group sizes unavailable; review</strong><p>A dataset groups people by age band and department, but group sizes are unavailable. Some combinations could be identifying; review group sizes and linkage instead of guessing.</p></li>
<li data-assessment-example="T14"><strong>Employee values removed from a complete output; remaining operating budget</strong><p>A transformed output removes employee-level fields and retains only an operating budget. Reassess what actually remains instead of automatically inheriting every risk from the source.</p></li>
<li data-assessment-example="T15"><strong>Email shape conflicts with a public release tag</strong><p>A dataset is tagged for public release, yet one field appears to contain personal email addresses. The conflict calls for checking the claimed approval and actual business use.</p></li>
<li data-assessment-example="S01"><strong>Joint group sizes below the Spark threshold</strong><p>A combination of demographic attributes produces very small groups. A person may be easier to infer within those groups, especially if other information is available.</p></li>
</ul></details>
  </div></div>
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
