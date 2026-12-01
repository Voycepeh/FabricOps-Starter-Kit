# Data Sensitivity and Classification

FabricOps starts with **Unclassified, Restricted and Confidential**. Governance can add more levels. Try the deterministic rules on a CSV or guided example; results are suggestions, not approvals.

<div class="sensitivity-calculator" data-sensitivity-calculator>
  <h2 id="sensitivity-policy-guide">Classification at a glance</h2>
  <div class="sensitivity-calculator__policy-scroll" role="region" aria-label="Classification levels and example rules" tabindex="0">
  <table class="sensitivity-calculator__table" aria-labelledby="sensitivity-policy-guide" data-policy-guide>
    <thead><tr><th scope="col">Level</th><th scope="col">What it means</th><th scope="col">Example</th></tr></thead>
    <tbody>
      <tr><th scope="row">Unclassified</th><td>Approved for public release.</td><td>Officially published information.</td></tr>
      <tr><th scope="row">Restricted</th><td>For authorised internal use, including unknown classifications.</td><td>Internal budgets and business contacts.</td></tr>
      <tr><th scope="row">Confidential</th><td>Sensitive personal or critical information.</td><td>Payroll, health records and personal identifiers.</td></tr>
    </tbody>
  </table>
  </div>
  <p class="sensitivity-calculator__policy-explainer">No match does <strong>not</strong> mean public. Unknown data receives at least Restricted handling. Names and value patterns are clues; the Data Steward confirms the classification.</p>
  <section class="sensitivity-calculator__try" aria-labelledby="sensitivity-try-title">
  <h2 id="sensitivity-try-title">Try an assessment</h2>
  <p>Upload a CSV or choose an example to see the recommended handling, evidence and review needs.</p>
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
          <small id="sensitivity-scenario-help">Choosing an example runs the assessment automatically.</small>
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
        <div data-results hidden></div>
        <section class="sensitivity-calculator__sample" aria-labelledby="sensitivity-sample-title" data-sample-data hidden>
          <h4 id="sensitivity-sample-title">Data preview</h4>
          <p class="sensitivity-calculator__preview-note">First 10 rows shown; uploaded CSV assessments use all rows.</p>
          <div class="sensitivity-calculator__sample-table" data-sample-rows></div>
        </section>
      </div>
      <p>Review and approve classification in the <a href="../../guided-demo/03-author-and-freeze-data-contract/">Data Contract widget in 01 Governance</a>. This calculator provides an advisory demonstration.</p>
    </section>
  </form>
  </section>
  <section class="sensitivity-calculator__how" aria-labelledby="sensitivity-how-it-works">
    <h2 id="sensitivity-how-it-works">How the assessment works</h2>
    <ol>
      <li><strong>Rules detect.</strong> FabricOps checks available column names and profiling evidence against deterministic Governance rules or defaults.</li>
      <li><strong>AI can assist.</strong> Reviewers may optionally use an approved AI service to identify possible gaps in the Data Contract widget; routine Read/Write never calls AI.</li>
      <li><strong>Data Stewards approve.</strong> Findings explain what was detected and what needs review. The Data Contract holds the approved classification.</li>
    </ol>
    <p><small>Findings are provisional, not confidence scores or automatic approvals.</small></p>
  </section>
  <noscript>Enable JavaScript to run the calculator.</noscript>
</div>

**Reading the result:** *Recommended handling* is the protective level to use now. *Assessed classification* is the level supported by confirmed evidence; it may still be unresolved. The Data Steward decides the approved classification in the Data Contract.

<details class="sensitivity-calculator__methodology" markdown="1">
<summary>How the rules work in FabricOps</summary>


Upload a CSV or choose an example to see the deterministic suggestion, supporting evidence and review flags. Uploaded column names do not confirm business categories; guided examples supply their stated business context. In FabricOps, use **01 Governance → Data Contract** to review and stage classification, or **Sensitivity Settings** to change and test the shared rules. The **Download review brief** button shares unresolved findings without column names or values.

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
| **Business meaning** | Uses business categories supplied by the guided example; uploaded CSVs have no confirmed category. | Uses supplied categories, applicable Contracts and verified lineage. |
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
