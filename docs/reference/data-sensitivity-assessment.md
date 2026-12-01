# Data Sensitivity and Classification

FabricOps proposes one of **three classifications**: Unclassified, Restricted or Confidential. It separates a **suggested classification** from the **minimum handling required while evidence is uncertain**. Only a Data Steward can approve a classification through a Data Contract in 01 Governance.

## Try the classification calculator

Upload a CSV or choose a scenario. **Column-name hints are not confirmed classifications**: review the suggested business category under **Refine assessment**. The calculator uses FabricOps default rules and keeps uploaded data in your browser.

<div class="sensitivity-calculator" data-sensitivity-calculator>
  <h3 id="sensitivity-policy-guide">The three classification levels</h3>
  <table class="sensitivity-calculator__table" aria-labelledby="sensitivity-policy-guide" data-policy-guide hidden>
    <thead><tr><th scope="col">Classification</th><th scope="col">Meaning</th></tr></thead>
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



A data dictionary can supply the business category and meaning of each column. Under **Refine assessment**, upload a CSV with `column_name`, `description` and optional `category`, or a JSON dictionary. The **Download review brief** button shares unresolved findings without column names or values.

## How FabricOps classifies data

| Evidence | What the rule actually does |
| --- | --- |
| **Approved Data Contract** | Uses its applicable approved classification, subject to identity and treatment checks. Conflicts are flagged rather than silently ignored. |
| **Business category or verified lineage** | With no applicable approval, applies the policy mapping (for example, `payroll` → **Confidential**, `internal_budget` → **Restricted**, `authorised_public_release` → **Unclassified**). Verified lineage can retain an upstream classification. |
| **Missing or conflicting evidence** | Leaves the classification unresolved where it cannot be justified. Requires at least **Restricted** handling by default; suspected sensitive evidence may require **Confidential** handling pending review. |

**Unclassified is not the default for data with no detected PII.** A category indicating authorised public release or an applicable approved classification is needed.

### What gets inspected?

| Check | Calculator (uploaded CSV) | Standard Read / Write |
| --- | --- | --- |
| **Column names** | Offers token/abbreviation-based *hints* (not automatically selected categories). | Does not classify by column name alone. |
| **Business meaning** | Uses the category you select or supply in a dictionary. | Uses supplied categories, applicable Contracts and verified lineage. |
| **Sampled values and PII patterns** | Checks **all uploaded CSV rows**, looking for email, phone and validated payment-card patterns under the default policy. | Reuses existing profile statistics and available value evidence, such as minima/maxima; **does not** automatically rescan all values. |
| **Indirect identification** | Checks configured category combinations and declared linkage. | Checks category combinations and linkage; with an explicitly supplied matching Spark DataFrame, it can also check small quasi-identifier groups. |

**Direct vs indirect PII:** A recognised email or identifier pattern is a *signal*, not proof of personal use. Contract `pii_type` can record **direct** or **indirect** PII, but the deterministic engine does not comprehensively infer that distinction from arbitrary data. For example, age band plus department can indirectly identify a person in a small group, even when neither column is a direct identifier. NRIC/FIN validation is supported but **not enabled in the seeded detector list**.

**Dataset rules:** The dataset inherits the most protective applicable column classification and may be raised by combinations or confirmed sensitive linkage. Low coverage or contradictory observations require review. The results show *assessed classification*, *minimum handling* and *why* separately.

## Assessment in Fabric { #how-fabricops-assesses-a-column }

`orchestrate_read()` and `orchestrate_write()` show advisory classifications from their existing standard profiling evidence, **without an additional source scan or AI call**. Persistent runs retain them in `METADATA_PIPELINE_RUN.profiling[].sensitivity_assessment`; Dry Runs keep them in-session.

### Assess a table or file from a notebook

```python
from fabricops_kit import profile_table

result = profile_table(
    store="Bronze", schema="demo", table_name="orders",
    assess_sensitivity=True,
)
assessment = result["sensitivity_assessment"]
```

For files, replace `schema` and `table_name` with `relative_path` and `file_format`. Supply business categories through `sensitivity_options={"column_definitions": ...}`. Opt into a full supplied-DataFrame value check with `scan_values=True`. AI suggestions require a separately approved endpoint and explicit opt-in.

### Change the shared policy in Fabric

In **01 Governance → Sensitivity Settings**, draft a category or combination rule, **Test rule** against profile evidence, then **Publish tested policy**. This browser calculator always uses the package defaults rather than your organization's published settings.

## Review treatment before release { #assess-treat-and-review }

In **Columns → Data Sensitivity Assessment** in the Data Contract widget, confirm the business category, value evidence, PII/linkage context and any unresolved findings. Select **Stage assessed classification** for Data Steward review. An automated suggestion never becomes approved merely because it was detected.

If lowering protection is appropriate, apply a [sensitive data treatment](sensitive-data-treatments.md), reassess the **actual transformed output**, and obtain Governance approval before wider release. See [Author and freeze a Data Contract](../guided-demo/03-author-and-freeze-data-contract.md).
