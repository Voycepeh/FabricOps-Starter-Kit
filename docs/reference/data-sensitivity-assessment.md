# Data Sensitivity and Classification

FabricOps starts with **three ordered classification levels**, which Governance can extend. Try its rules on your own CSV or one of eight guided examples. Results are suggestions until a Data Steward approves them in a Data Contract.

<div class="sensitivity-calculator" data-sensitivity-calculator>
  <h2 id="sensitivity-policy-guide">Default classification levels</h2>
  <table class="sensitivity-calculator__table" aria-labelledby="sensitivity-policy-guide" data-policy-guide>
    <thead><tr><th scope="col">Classification</th><th scope="col">Meaning</th><th scope="col">Default rules and column-name hints</th></tr></thead>
    <tbody>
      <tr><th scope="row">Unclassified</th><td>Approved for general or public release with minimal disclosure impact.</td><td>Explicit authorised public release; no column name alone grants public classification.</td></tr>
      <tr><th scope="row">Restricted</th><td>For authorised internal use, including uncertain classifications.</td><td>Internal budgets, staff/student IDs, vendor bank accounts, work contacts and internal financial records. Header hints include <code>internal_budget</code>, <code>staff_id</code>, <code>student_number</code>, <code>vendor_bank_account</code>, <code>work_email</code>.</td></tr>
      <tr><th scope="row">Confidential</th><td>Sensitive or critical personal, proprietary or high-impact information.</td><td>Personal identifiers, payroll, health, academic/admissions records and payment cards. Header hints include <code>nric</code>, <code>passport_number</code>, <code>salary</code>, <code>exam_grade</code>, <code>medical_diagnosis</code>, <code>credit_card_number</code>.</td></tr>
    </tbody>
  </table>
  <p><small>Header patterns are hints, not automatic classification. The CSV calculator also tests value patterns (email, phone and validated payment cards by default; NRIC/FIN is optional). Standard Read/Write uses existing profile evidence without an extra source scan. When evidence is insufficient, classification remains unresolved with at least Restricted handling; suspected sensitive evidence can require Confidential handling.</small></p>
  <section aria-labelledby="sensitivity-how-it-works">
    <h2 id="sensitivity-how-it-works">How FabricOps classifies data</h2>
    <ol>
      <li><strong>Deterministic rules first.</strong> <code>profile_table(assess_sensitivity=True)</code> and <code>orchestrate_read()/write()</code> evaluate available metadata and profiling evidence against your Governance rules or FabricOps defaults.</li>
      <li><strong>Optional AI assessment.</strong> In the Data Contract widget, reviewers can enable AI assistance and click <strong>Assess sensitivity</strong>. AI examines bounded metadata and deterministic rule findings to identify potential gaps or missed sensitivities. Normal Read/Write does not invoke AI.</li>
      <li><strong>Human approval.</strong> FabricOps suggests a classification and explains why. Clear results can be reviewed quickly, while incomplete or conflicting evidence is flagged for closer review. The Data Steward approves the final classification in the Data Contract.</li>
    </ol>
    <p><small>Review flags indicate uncertainty; they are not numerical confidence scores or automatic approvals.</small></p>
  </section>
  <section class="sensitivity-calculator__try" aria-labelledby="sensitivity-try-title">
  <h2 id="sensitivity-try-title">Try an assessment</h2>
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
      <button type="button" class="md-button sensitivity-calculator__refine" aria-expanded="false" aria-controls="sensitivity-editor" data-refine>Review classification</button>
      <section class="sensitivity-calculator__editor" id="sensitivity-editor" aria-labelledby="sensitivity-editor-title" data-editor hidden>
        <h4 id="sensitivity-editor-title" tabindex="-1">Refine assessment</h4>
        <p>Review the suggested classifications and their reasons. Column-name categories are provisional hints, not approved classifications. Open Advanced on a column to change its business category or description.</p>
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
  </section>
  <noscript>Enable JavaScript to run the calculator.</noscript>
</div>

**How to read the result:** The calculator recommends the most protective classification supported by its rules. **Human review required** means that business meaning, linkage or evidence coverage remains uncertain. The Data Steward still approves the final Data Contract.

<details class="sensitivity-calculator__methodology" markdown="1">
<summary>How the rules work in FabricOps</summary>


Under **Review classification**, review suggested classifications and their evidence. Recognised column names supply provisional category hints; use **Advanced: change business category** or a data dictionary to correct them. The **Download review brief** button shares unresolved findings without column names or values.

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

**Dataset rules:** The dataset retains the highest included classification; retained category policies and verified linkage preserve protective floors. Disclosure-risk findings suggest additional handling separately. Low coverage or contradictory observations require review. The results show *assessed classification*, *minimum handling* and *why* separately.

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

In **01 Governance → Sensitivity Settings**, use **Add rule** to enter a name, matcher, terms, suggested level and short explanation. For example: “Salary information”, **Contains token**, `salary, payroll`, **Confidential**. Add the rule to the draft, **Test policy** against an existing Metadata profile, then **Publish tested policy**. Editing a rule invalidates its test; publication checks the revision to reject a stale editor. The version and added/edited/deleted counts identify the draft being reviewed.

Name matchers support exact names, whole tokens, prefixes and suffixes, normalized for case, underscores and camel case. Fixed value detectors inspect existing profile evidence; they do not add an ordinary source scan. Matching rules produce provisional suggestions with explanations. Overlapping suggestions use the most protective level and flag conflicts; they never silently change approved Contract classifications. Supplied legacy business categories can refine name hints and retain their established mappings.

**Describe with AI** is optional. **Copy prompt** displays a prompt containing the supported JSON schema, configured labels, generic example terms and your requirement; copy it to your approved assistant. Paste its output under **Import rule**, validate it, explicitly add it, test and publish. Fabric AI requires published endpoint approval and enabled AI authoring, and runs only when requested. All three authoring paths share the same bounded validator; arbitrary regex, SQL and Python are unsupported. No source rows are included in the drafting prompt.

Open **Advanced** using the settings gear for **Classification levels**, ranked from least to most protective. Add a label and description; move levels only after reviewing their protective order. A rename or retirement maps policy references to an explicit protective replacement. Labels referenced by retained Data Contracts cannot be removed: migrate those Contract versions first. Adding a fourth or later level flows into rules, Data Contract dropdowns, handling and published settings. Customized labels describe your policy, not a universal compliance guarantee. Legacy categories and combinations remain editable and auditable here; they are separate from the normal short rule form.

Dataset disclosure risk reports identifiability, possible sensitive inference, group-size evidence and unknowns separately from the highest included classification. A small group is a possible risk signal. Meeting a configured group-size review threshold never proves anonymity; unavailable group evidence remains unverified. Retained category-combination protections continue to apply and are marked as legacy policy, not proof of disclosure.

Published rules and levels reuse the existing versioned Governance settings in the Metadata Lakehouse; no new policy table is introduced. Governance reads only Metadata profiles, Contracts and matching `METADATA_DATA_SAMPLE` snapshots, never Engineering sources. Ordinary Read/Write incurs no new mandatory Spark action or AI call for rule evaluation. Name matching is bounded by the schema and at most 256 rules; imported rule payloads are limited to 16 KiB.

This browser calculator always uses the package defaults rather than your organization's published settings.

### Review treatment before release { #assess-treat-and-review }

In **Columns → Data Sensitivity Assessment** in the Data Contract widget, confirm the business category, value evidence, PII/linkage context and any unresolved findings. Select **Stage assessed classification** for Data Steward review. An automated suggestion never becomes approved merely because it was detected.

If lowering protection is appropriate, apply a [sensitive data treatment](sensitive-data-treatments.md), reassess the **actual transformed output**, and obtain Governance approval before wider release. See [Author and freeze a Data Contract](../guided-demo/03-author-and-freeze-data-contract.md).

</details>
