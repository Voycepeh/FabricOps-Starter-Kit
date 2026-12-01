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
  <summary>Explore classification principles and 58 examples</summary>
  <h2 id="sensitivity-policy-guide">Classification reference</h2>
  <p>These cases illustrate common questions; they are not automatic rules or a classification answer key.</p>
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
<details><summary>Public release (3 examples)</summary><p>Consider actual release authorization and disclosure impact; a public-looking name is insufficient.</p><ul>
<li data-assessment-example="C14"><strong>Approved public campus map</strong>. Consider actual release authorization and disclosure impact; a public-looking name is insufficient.</li>
<li data-assessment-example="C15"><strong>Campus map with unknown release status</strong>. Consider actual release authorization and disclosure impact; a public-looking name is insufficient.</li>
<li data-assessment-example="C32"><strong>General-release university newsletter</strong>. Consider actual release authorization and disclosure impact; a public-looking name is insufficient.</li>
</ul></details>
<details><summary>Internal business information (12 examples)</summary><p>Consider purpose, audience, obligations and the consequences of disclosure.</p><ul>
<li data-assessment-example="C04"><strong>Same amount name used for internal budget</strong>. Consider purpose, audience, obligations and the consequences of disclosure.</li>
<li data-assessment-example="C06"><strong>Institutional email solely for business use</strong>. Consider purpose, audience, obligations and the consequences of disclosure.</li>
<li data-assessment-example="C08"><strong>Staff number in isolation</strong>. Consider purpose, audience, obligations and the consequences of disclosure.</li>
<li data-assessment-example="C09"><strong>Student number in isolation</strong>. Consider purpose, audience, obligations and the consequences of disclosure.</li>
<li data-assessment-example="C16"><strong>De-identified salary band</strong>. Consider purpose, audience, obligations and the consequences of disclosure.</li>
<li data-assessment-example="C17"><strong>Vendor bank account with explicit category</strong>. Consider purpose, audience, obligations and the consequences of disclosure.</li>
<li data-assessment-example="C21"><strong>Internal staff circular with explicit category</strong>. Consider purpose, audience, obligations and the consequences of disclosure.</li>
<li data-assessment-example="C23"><strong>Business phone explicitly tagged</strong>. Consider purpose, audience, obligations and the consequences of disclosure.</li>
<li data-assessment-example="C28"><strong>Routine internal investment review</strong>. Consider purpose, audience, obligations and the consequences of disclosure.</li>
<li data-assessment-example="C29"><strong>Internal management accounting record</strong>. Consider purpose, audience, obligations and the consequences of disclosure.</li>
<li data-assessment-example="C33"><strong>Routine employment training record</strong>. Consider purpose, audience, obligations and the consequences of disclosure.</li>
<li data-assessment-example="C38"><strong>Accidental equipment damage</strong>. Fraud or accidental damage alone does not establish disclosure impact. Assess the actual investigation, personal information, obligations and consequences before choosing a level.</li>
</ul></details>
<details><summary>Personal and sensitive information (19 examples)</summary><p>Consider who can be identified and what private, sensitive or proprietary facts could be disclosed.</p><ul>
<li data-assessment-example="C03"><strong>Payroll with explicit category</strong>. Consider who can be identified and what private, sensitive or proprietary facts could be disclosed.</li>
<li data-assessment-example="C05"><strong>Personal email, category supplied</strong>. Consider who can be identified and what private, sensitive or proprietary facts could be disclosed.</li>
<li data-assessment-example="C10"><strong>Government-issued identifier, category supplied</strong>. Consider who can be identified and what private, sensitive or proprietary facts could be disclosed.</li>
<li data-assessment-example="C11"><strong>Student mark</strong>. Consider who can be identified and what private, sensitive or proprietary facts could be disclosed.</li>
<li data-assessment-example="C12"><strong>Exam paper</strong>. Consider who can be identified and what private, sensitive or proprietary facts could be disclosed.</li>
<li data-assessment-example="C13"><strong>Medical diagnosis</strong>. Consider who can be identified and what private, sensitive or proprietary facts could be disclosed.</li>
<li data-assessment-example="C18"><strong>Employee bank account with explicit category</strong>. Consider who can be identified and what private, sensitive or proprietary facts could be disclosed.</li>
<li data-assessment-example="C19"><strong>Admissions decision with explicit category</strong>. Consider who can be identified and what private, sensitive or proprietary facts could be disclosed.</li>
<li data-assessment-example="C20"><strong>Appraisal comments with explicit category</strong>. Consider who can be identified and what private, sensitive or proprietary facts could be disclosed.</li>
<li data-assessment-example="C22"><strong>Significant legal or financial impact explicitly tagged</strong>. Consider who can be identified and what private, sensitive or proprietary facts could be disclosed.</li>
<li data-assessment-example="C25"><strong>Confidential individual alumni record</strong>. Consider who can be identified and what private, sensitive or proprietary facts could be disclosed.</li>
<li data-assessment-example="C26"><strong>Confidential donor record</strong>. Consider who can be identified and what private, sensitive or proprietary facts could be disclosed.</li>
<li data-assessment-example="C27"><strong>Investment covered by a confidentiality obligation</strong>. Consider who can be identified and what private, sensitive or proprietary facts could be disclosed.</li>
<li data-assessment-example="C30"><strong>Student bank account</strong>. Consider who can be identified and what private, sensitive or proprietary facts could be disclosed.</li>
<li data-assessment-example="C31"><strong>Payment card with business category</strong>. Consider who can be identified and what private, sensitive or proprietary facts could be disclosed.</li>
<li data-assessment-example="C34"><strong>Student offence case outcome</strong>. Consider who can be identified and what private, sensitive or proprietary facts could be disclosed.</li>
<li data-assessment-example="C35"><strong>Sensitive inquiry findings</strong>. Consider who can be identified and what private, sensitive or proprietary facts could be disclosed.</li>
<li data-assessment-example="C36"><strong>Data leak involving protected records</strong>. Consider who can be identified and what private, sensitive or proprietary facts could be disclosed.</li>
<li data-assessment-example="C37"><strong>Fraudulent loss of equipment</strong>. Fraud or accidental damage alone does not establish disclosure impact. Assess the actual investigation, personal information, obligations and consequences before choosing a level.</li>
</ul></details>
<details><summary>Column names and value patterns (3 examples)</summary><p>Names and formats are clues, not reliable evidence of meaning or a complete classification.</p><ul>
<li data-assessment-example="C01"><strong>Unlabelled numeric amount</strong>. Names and formats are clues, not reliable evidence of meaning or a complete classification.</li>
<li data-assessment-example="C07"><strong>Email-shaped value of unknown business use</strong>. Names and formats are clues, not reliable evidence of meaning or a complete classification.</li>
<li data-assessment-example="C24"><strong>Payment-card pattern from synthetic test number</strong>. Names and formats are clues, not reliable evidence of meaning or a complete classification.</li>
</ul></details>
<details><summary>Information combined across columns (20 examples)</summary><p>Assess relationships and possible sensitive inference, without requiring particular category names.</p><ul>
<li data-assessment-example="T01"><strong>Approved public map and approved press release</strong>. Assess relationships and possible sensitive inference, without requiring particular category names.</li>
<li data-assessment-example="T02"><strong>Public map and internal operating budget</strong>. Assess relationships and possible sensitive inference, without requiring particular category names.</li>
<li data-assessment-example="T03"><strong>Public programme name and identifiable exam marks</strong>. Assess relationships and possible sensitive inference, without requiring particular category names.</li>
<li data-assessment-example="T04"><strong>Staff number linked to employment salary band</strong>. Assess relationships and possible sensitive inference, without requiring particular category names.</li>
<li data-assessment-example="T05"><strong>Business directory with institution ID and work email only</strong>. Assess relationships and possible sensitive inference, without requiring particular category names.</li>
<li data-assessment-example="T06"><strong>Staff number linked to sensitive individual training outcomes</strong>. Assess relationships and possible sensitive inference, without requiring particular category names.</li>
<li data-assessment-example="T07"><strong>Approved map and unknown free-text notes</strong>. Assess relationships and possible sensitive inference, without requiring particular category names.</li>
<li data-assessment-example="T08"><strong>Restricted operating budget and unknown comments</strong>. Assess relationships and possible sensitive inference, without requiring particular category names.</li>
<li data-assessment-example="T09"><strong>Incompatible join granularity: contact for aggregate report plus unrelated large-cohort salary band</strong>. Do not infer a sensitive relationship from co-occurrence or a category pair. Check granularity, actual linkage and remaining inference risk. A group-size threshold never proves anonymity.</li>
<li data-assessment-example="T10"><strong>Age band and department, group sizes unavailable; review</strong>. Do not infer a sensitive relationship from co-occurrence or a category pair. Check granularity, actual linkage and remaining inference risk. A group-size threshold never proves anonymity.</li>
<li data-assessment-example="T11"><strong>Student number linked to sensitive support status</strong>. Assess relationships and possible sensitive inference, without requiring particular category names.</li>
<li data-assessment-example="T12"><strong>Sample with a release tag but unknown remaining coverage</strong>. Assess relationships and possible sensitive inference, without requiring particular category names.</li>
<li data-assessment-example="T13"><strong>Internal programme fields without any individual linkage</strong>. Assess relationships and possible sensitive inference, without requiring particular category names.</li>
<li data-assessment-example="T14"><strong>Employee values removed from a complete output; remaining operating budget</strong>. Assess relationships and possible sensitive inference, without requiring particular category names.</li>
<li data-assessment-example="T15"><strong>Email shape conflicts with a public release tag</strong>. A public-release claim that conflicts with personal-looking values needs review. Preserve an applicable approved Contract but do not treat an unverified release tag as approval.</li>
<li data-assessment-example="T16"><strong>Work contact actually links people to a sensitive salary band</strong>. Assess relationships and possible sensitive inference, without requiring particular category names.</li>
<li data-assessment-example="T17"><strong>Two restricted fields with linkability still unknown</strong>. Do not infer a sensitive relationship from co-occurrence or a category pair. Check granularity, actual linkage and remaining inference risk. A group-size threshold never proves anonymity.</li>
<li data-assessment-example="T18"><strong>Previously verified age band and department link people to sensitive details</strong>. Assess relationships and possible sensitive inference, without requiring particular category names.</li>
<li data-assessment-example="S01"><strong>Joint group sizes below the Spark threshold</strong>. Do not infer a sensitive relationship from co-occurrence or a category pair. Check granularity, actual linkage and remaining inference risk. A group-size threshold never proves anonymity.</li>
<li data-assessment-example="S02"><strong>Joint group sizes meet the Spark threshold</strong>. Do not infer a sensitive relationship from co-occurrence or a category pair. Check granularity, actual linkage and remaining inference risk. A group-size threshold never proves anonymity.</li>
</ul></details>
<details><summary>Missing and ambiguous information (1 examples)</summary><p>Keep uncertainty explicit and retain protective handling while a reviewer resolves it.</p><ul>
<li data-assessment-example="C02"><strong>Salary described without a category code</strong>. A meaningful description can support an AI assessment even without a category code. Confirm that the amounts represent individual employee pay; exact matching the word payroll is unnecessary.</li>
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
