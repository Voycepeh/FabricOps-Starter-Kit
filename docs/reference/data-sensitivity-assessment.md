# Data Sensitivity and Classification

FabricOps has **three classifications**. Try its rules on your own CSV or one of eight guided examples. Results are suggestions until a Data Steward approves them in a Data Contract.

<div class="sensitivity-calculator" data-sensitivity-calculator>
  <h2 id="sensitivity-policy-guide">Three classifications</h2>
  <table class="sensitivity-calculator__table" aria-labelledby="sensitivity-policy-guide" data-policy-guide hidden>
    <thead><tr><th scope="col">Classification</th><th scope="col">Meaning</th></tr></thead>
    <tbody></tbody>
  </table>
  <section aria-labelledby="sensitivity-how-it-works">
    <h2 id="sensitivity-how-it-works">How it works in FabricOps</h2>
    <ol>
      <li><strong>Automatic rules:</strong> <code>profile_table(assess_sensitivity=True)</code>, <code>orchestrate_read()</code> and <code>orchestrate_write()</code> assess available metadata and profiling evidence using published Governance rules, or FabricOps defaults. They look for sensitive categories, value patterns, lineage and risky column combinations.</li>
      <li><strong>Optional Fabric AI:</strong> When explicitly requested and approved, AI reviews selected profile evidence, categories, rule findings and permitted descriptions under the configured prompt. It may suggest missed sensitivity, but does not receive raw records or replace deterministic checks. Orchestrated Read/Write do not invoke AI automatically today.</li>
      <li><strong>Prioritised human review:</strong> FabricOps shows one suggested classification and its reasons. Clear evidence can be confirmed quickly; incomplete, conflicting or uncertain evidence gets a <strong>Human review required</strong> flag and more scrutiny.</li>
      <li><strong>Data Steward approval:</strong> Suggestions never approve or override a Data Contract. The Data Steward remains responsible for the governed classification.</li>
    </ol>
    <p><small>Review priority is based on evidence and review flags, not a numerical confidence score.</small></p>
  </section>
  <h2>Try an assessment</h2>
  <p>Upload your CSV or choose a seeded demo. The result and data preview appear below.</p>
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
        <label for="sensitivity-scenario">Or choose a learning example</label>
        <div>
          <div class="sensitivity-calculator__scenario-picker">
            <select id="sensitivity-scenario" data-scenario aria-describedby="sensitivity-scenario-help" disabled>
              <option value="">Loading scenarios…</option>
            </select>
          </div>
          <small id="sensitivity-scenario-help">Eight examples illustrate distinct rules. Selection runs the assessment.</small>
        </div>
      </div>
    </div>
    <p role="status" class="sensitivity-calculator__status" aria-live="polite"></p>
    <section class="sensitivity-calculator__assessment" aria-labelledby="sensitivity-assessment-title" data-calculator-inputs tabindex="-1" hidden>
      <header class="sensitivity-calculator__assessment-header">
        <h3 id="sensitivity-assessment-title" data-profile-name></h3>
      </header>
      <div data-handling-summary hidden></div>
      <p class="sensitivity-calculator__spark-reference" data-spark-reference hidden></p>
      <div class="sensitivity-calculator__workspace">
        <section class="sensitivity-calculator__sample" aria-labelledby="sensitivity-sample-title" data-sample-data hidden>
          <h4 id="sensitivity-sample-title">Data preview</h4>
          <p class="sensitivity-calculator__preview-note">Up to 10 rows are shown. Uploaded CSVs are assessed in full.</p>
          <div class="sensitivity-calculator__sample-table" data-sample-rows></div>
        </section>
        <div data-results hidden></div>
      </div>
      <button type="button" class="md-button sensitivity-calculator__refine" aria-expanded="false" aria-controls="sensitivity-editor" data-refine>Review or adjust categories</button>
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
  </form>
  <noscript>Enable JavaScript to run the calculator.</noscript>
</div>

**How to read the result:** The calculator recommends the most protective classification supported by its rules. **Human review required** means that business meaning, linkage or evidence coverage remains uncertain. The Data Steward still approves the final Data Contract.

<details class="sensitivity-calculator__methodology" markdown="1">
<summary>How the rules work in FabricOps</summary>


Under **Review or adjust categories**, optionally supply business definitions using a data dictionary or edit categories directly. The **Download review brief** button shares unresolved findings without column names or values.

### How FabricOps classifies data

| Evidence | What the rule actually does |
| --- | --- |
| **Approved Data Contract** | Uses its applicable approved classification, subject to identity and treatment checks. Conflicts are flagged rather than silently ignored. |
| **Business category or verified lineage** | With no applicable approval, applies the policy mapping (for example, `payroll` → **Confidential**, `internal_budget` → **Restricted**, `authorised_public_release` → **Unclassified**). Verified lineage can retain an upstream classification. |
| **Missing or conflicting evidence** | Leaves the classification unresolved where it cannot be justified. Requires at least **Restricted** handling by default; suspected sensitive evidence may require **Confidential** handling pending review. |

**Unclassified is not the default for data with no detected PII.** A category indicating authorised public release or an applicable approved classification is needed.

#### What gets inspected?

| Check | Calculator (uploaded CSV) | Standard Read / Write |
| --- | --- | --- |
| **Column names** | Offers token/abbreviation-based *hints* (not automatically selected categories). | Does not classify by column name alone. |
| **Business meaning** | Uses the category you select or supply in a dictionary. | Uses supplied categories, applicable Contracts and verified lineage. |
| **Sampled values and PII patterns** | Checks **all uploaded CSV rows**, looking for email, phone, payment-card and any other detectors enabled by the active default policy. | Reuses existing profile statistics and available value evidence, such as minima/maxima; **does not** automatically rescan all values. |
| **Indirect identification** | Checks configured category combinations and declared linkage. | Checks category combinations and linkage; with an explicitly supplied matching Spark DataFrame, it can also check small quasi-identifier groups. |

**Direct vs indirect PII:** A recognised email or identifier pattern is a *signal*, not proof of personal use. Contract `pii_type` can record **direct** or **indirect** PII, but the deterministic engine does not comprehensively infer that distinction from arbitrary data. For example, age band plus department can indirectly identify a person in a small group, even when neither column is a direct identifier. NRIC/FIN checksum validation is available; whether it runs depends on the active detector policy.

**Dataset rules:** The dataset inherits the most protective applicable column classification and may be raised by combinations or confirmed sensitive linkage. Low coverage or contradictory observations require review. The results show *assessed classification*, *minimum handling* and *why* separately.

### Assessment in Fabric { #how-fabricops-assesses-a-column }

`orchestrate_read()` and `orchestrate_write()` show advisory classifications from their existing standard profiling evidence, **without an additional source scan or AI call**. Persistent runs retain them in `METADATA_PIPELINE_RUN.profiling[].sensitivity_assessment`; Dry Runs keep them in-session.

#### Assess a table or file from a notebook

```python
from fabricops_kit import profile_table

result = profile_table(
    store="Bronze", schema="demo", table_name="orders",
    assess_sensitivity=True,
)
assessment = result["sensitivity_assessment"]
```

For files, replace `schema` and `table_name` with `relative_path` and `file_format`. Supply business categories through `sensitivity_options={"column_definitions": ...}`. Opt into a full supplied-DataFrame value check with `scan_values=True`. Optional AI is explicitly opt-in and uses an approved endpoint. It receives bounded evidence and only descriptions allowed by Governance, not raw rows.

#### Change the shared policy in Fabric

In **01 Governance → Sensitivity Settings**, draft a category or combination rule, **Test rule** against profile evidence, then **Publish tested policy**. This browser calculator always uses the package defaults rather than your organization's published settings.

### Review treatment before release { #assess-treat-and-review }

In **Columns → Data Sensitivity Assessment** in the Data Contract widget, confirm the business category, value evidence, PII/linkage context and any unresolved findings. Select **Stage assessed classification** for Data Steward review. An automated suggestion never becomes approved merely because it was detected.

If lowering protection is appropriate, apply a [sensitive data treatment](sensitive-data-treatments.md), reassess the **actual transformed output**, and obtain Governance approval before wider release. See [Author and freeze a Data Contract](../guided-demo/03-author-and-freeze-data-contract.md).

</details>
