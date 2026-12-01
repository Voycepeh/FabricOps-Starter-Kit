# Data Sensitivity and Classification

FabricOps suggests how to protect columns and datasets. **Suggestions are advisory; Data Stewards approve classifications through Data Contracts in 01 Governance.**

## Try the classification calculator

Upload a CSV or choose an example. The calculator uses the default FabricOps policy and keeps uploaded data in your browser.

<div class="sensitivity-calculator" data-sensitivity-calculator>
  <h3 id="sensitivity-policy-guide">Classification principles</h3>
  <table class="sensitivity-calculator__table" aria-labelledby="sensitivity-policy-guide" data-policy-guide hidden>
    <thead><tr><th scope="col">Decision</th><th scope="col">What to do</th></tr></thead>
    <tbody></tbody>
  </table>
  <p role="status"></p>
  <form>
    <div class="sensitivity-calculator__source-options">
      <div class="sensitivity-calculator__source">
        <label for="sensitivity-dataset-file">Upload a CSV dataset</label>
        <div>
          <input id="sensitivity-dataset-file" type="file" accept=".csv,text/csv" aria-describedby="sensitivity-file-help" data-dataset-file>
          <small id="sensitivity-file-help">UTF-8 CSV with headers, up to 2 MB and 500 columns.</small>
        </div>
      </div>
      <div class="sensitivity-calculator__source">
        <label for="sensitivity-scenario">Try a scenario</label>
        <div>
          <div class="sensitivity-calculator__scenario-picker">
            <select id="sensitivity-scenario" data-scenario aria-describedby="sensitivity-scenario-help" disabled>
              <option value="">Loading scenarios…</option>
            </select>
            <button type="button" class="md-button" data-load-scenario disabled>Load and assess</button>
          </div>
          <small id="sensitivity-scenario-help">58 column, dataset, and Spark scenarios.</small>
        </div>
      </div>
    </div>
    <section class="sensitivity-calculator__assessment" aria-labelledby="sensitivity-assessment-title" data-calculator-inputs tabindex="-1" hidden>
      <header class="sensitivity-calculator__assessment-header">
        <h3 id="sensitivity-assessment-title" data-profile-name></h3>
        <button type="button" class="md-button" aria-expanded="false" aria-controls="sensitivity-editor" data-refine>Refine assessment</button>
      </header>
      <div data-handling-summary hidden></div>
      <p class="sensitivity-calculator__spark-reference" data-spark-reference hidden></p>
      <div class="sensitivity-calculator__workspace">
        <section class="sensitivity-calculator__sample" aria-labelledby="sensitivity-sample-title" data-sample-data hidden>
          <h4 id="sensitivity-sample-title">Example rows</h4>
          <div class="sensitivity-calculator__sample-table" data-sample-rows></div>
          <details>
            <summary>View the example CSV</summary>
            <pre><code></code></pre>
          </details>
        </section>
        <div data-results hidden></div>
      </div>
      <section class="sensitivity-calculator__editor" id="sensitivity-editor" aria-labelledby="sensitivity-editor-title" data-editor hidden>
        <h4 id="sensitivity-editor-title" tabindex="-1">Refine assessment</h4>
        <p>Edit column descriptions and categories, or supply your own data dictionary.</p>
        <label for="sensitivity-dictionary-file">Upload a data dictionary (optional)
          <input id="sensitivity-dictionary-file" type="file" accept=".csv,.json" aria-describedby="sensitivity-dictionary-help" data-dictionary-file>
        </label>
        <small id="sensitivity-dictionary-help">Use CSV with <code>column_name</code> and <code>description</code> headers, or JSON mapping column names to descriptions.</small>
        <div data-column-fields></div>
        <button type="button" class="md-button" data-export-dictionary disabled>Download reviewed definitions</button>
        <small>Check the descriptions and categories before saving. Reuse the dictionary when the columns still have the same business meaning.</small>
        <label for="sensitivity-linkage">Can sensitive information in this dataset identify people or a sensitive group?
          <select id="sensitivity-linkage" data-linkage>
            <option value="">Unknown</option>
            <option value="yes">Yes, linkage is confirmed</option>
            <option value="no">No, the information cannot be linked</option>
          </select>
        </label>
        <details>
          <summary>Explore treatment suggestions</summary>
          <label for="sensitivity-target">Target classification
            <select id="sensitivity-target" data-target></select>
          </label>
        </details>
        <div class="sensitivity-calculator__actions">
          <button type="submit" class="md-button md-button--primary">Run assessment</button>
        </div>
      </section>
    </section>
    <section class="sensitivity-calculator__showcase" aria-labelledby="sensitivity-showcase-title" aria-roledescription="carousel" data-scenario-showcase>
      <div class="sensitivity-calculator__showcase-header">
        <h3 id="sensitivity-showcase-title">Examples under the default policy</h3>
        <div class="sensitivity-calculator__showcase-nav" data-showcase-nav hidden>
          <button type="button" class="md-button" aria-label="Previous example" data-showcase-previous>Previous</button>
          <span aria-live="polite" aria-atomic="true" data-showcase-position>1 of 3</span>
          <button type="button" class="md-button" aria-label="Next example" data-showcase-next>Next</button>
        </div>
      </div>
      <figure data-slide>
        <img src="../../assets/sensitivity/email-signal.svg" width="720" height="288" alt="Three example.org email addresses flag possible PII. Suggested handling is Confidential pending review of their business use.">
        <figcaption>
          <strong>Email with unknown business use</strong>
          <p>If these are work addresses, choose <strong>Business contact</strong> and reassess.</p>
          <button type="button" class="md-button" data-showcase-scenario="C07" hidden>Try email example</button>
        </figcaption>
      </figure>
      <figure data-slide hidden>
        <img src="../../assets/sensitivity/linked-salary.svg" width="720" height="288" loading="lazy" alt="Three staff numbers are paired with salary bands. Each column is Restricted, and the confirmed linkage makes the dataset Confidential.">
        <figcaption>
          <strong>Staff numbers linked to salary bands</strong>
          <p>Set linkage to <strong>Unknown</strong> to see how an unverified connection changes the result.</p>
          <button type="button" class="md-button" data-showcase-scenario="T04" hidden>Try linkage example</button>
        </figcaption>
      </figure>
      <figure data-slide hidden>
        <img src="../../assets/sensitivity/public-sample.svg" width="720" height="288" loading="lazy" alt="The sample contains a campus map, library hours, and a visitor guide. The sampled column is Unclassified. Review the full dataset and use Restricted handling in the meantime.">
        <figcaption>
          <strong>Three public titles from a larger table</strong>
          <p>Compare the sampled column’s suggested handling with the dataset recommendation.</p>
          <button type="button" class="md-button" data-showcase-scenario="T12" hidden>Try sampled data example</button>
        </figcaption>
      </figure>
      <small>The calculator assesses the synthetic rows shown here.</small>
    </section>
  </form>
  <noscript>Enable JavaScript to run the calculator.</noscript>
</div>


A data dictionary can clarify business meaning. In **Refine assessment**, edit categories or upload CSV (`column_name`, `description`, optional `category`) or JSON definitions. Export reviewed definitions for reuse. **Download review brief** shares unresolved decisions without column names or values.

## Classification decision flow

1. **Identify:** Use column categories, profiling evidence, and optional value patterns to suggest sensitivity.
2. **Combine:** A dataset inherits its strongest applicable column handling; linkage and small-group risks may raise it.
3. **Review uncertainty:** Missing categories, incomplete coverage, or conflicting rules trigger a review and protective handling.
4. **Approve:** Governance reviews the suggestion in the Data Contract. Automated assessment does not approve or downgrade data.

For example, `amount` tagged **Payroll** is **Confidential** by default; tagged **Internal budget**, it is **Restricted**.

## Assessment in Fabric { #how-fabricops-assesses-a-column }

`orchestrate_read()` and `orchestrate_write()` automatically assess existing profile aggregates and display suggested classification, reasons, approved classification, and minimum handling **without another scan or AI call**. An applicable approved Data Contract takes precedence. Otherwise, verified lineage and configured categories guide the suggestion; transformations may require reassessment.

Persistent runs retain advisory evidence and provenance in `METADATA_PIPELINE_RUN.profiling[].sensitivity_assessment`. Dry Runs keep results in-session. Conclusive assessments may be reused when their contract, policy, and evidence still match.

### Assess a table or file from a notebook

For a standalone assessment:

```python
from fabricops_kit import profile_table

result = profile_table(
    store="Bronze", schema="demo", table_name="orders",
    assess_sensitivity=True,
)
assessment = result["sensitivity_assessment"]
```

For files, use `relative_path` and `file_format` instead of `schema` and `table_name`. Pass business definitions using `sensitivity_options={"column_definitions": ...}`. Optional value scanning uses `scan_values=True`; optional AI requires explicit opt-in and an approved endpoint.

### Change the shared policy in Fabric

In **01 Governance → Sensitivity Settings**:

1. Draft a column-category or dataset-combination rule.
2. **Test rule** against saved profiling evidence.
3. **Publish tested policy** for future assessments.

The active rules are stored in Governance widget settings. The calculator on this page always uses package defaults.

## When the dataset needs more protection

Confirmed linkage, potential personal data, or small groups of quasi-identifiers can increase handling. Conflicting policy rules require review. A dataset's classification should not be reduced merely because a sample did not reveal sensitive values.

## Review treatment before release { #assess-treat-and-review }

In the Data Contract widget, open **Columns → Data Sensitivity Assessment**, review the evidence, then choose **Stage assessed classification**. The Data Steward approves the contract.

To publish at a lower classification, apply a suitable [sensitive data treatment](sensitive-data-treatments.md), reassess the **actual output**, and obtain Governance approval before broader sharing. See [Author and freeze a Data Contract](../guided-demo/03-author-and-freeze-data-contract.md).
