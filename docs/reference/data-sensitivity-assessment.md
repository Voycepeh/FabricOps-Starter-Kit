# Data Sensitivity and Classification

FabricOps starts with **Unclassified, Restricted and Confidential**. Governance can add more levels. Choose a dataset or upload a CSV to see its rows, column classifications, overall classification and reasons. Results remain advisory until Data Steward approval.

<div class="sensitivity-calculator" data-sensitivity-calculator>
  <section class="sensitivity-calculator__try" aria-labelledby="sensitivity-try-title">
  <h2 id="sensitivity-try-title">Try an assessment</h2>
  <p>Upload your CSV or choose a synthetic dataset. See what the data looks like, how each column is classified, and why the dataset needs that level of handling.</p>
  <p><small>Uses the same profile columns, classification annotations and assessment renderer as <code>profile_table(assess_sensitivity=True)</code>. CSV statistics and types are calculated locally; Fabric uses its input DataFrame schema. No Fabric job or Metadata write is performed. Sensitivity uses standard profile evidence, with no extra value scan or frequency profile.</small></p>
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
  <h2 id="sensitivity-policy-guide">Complete default classification rules</h2>
  <p>A business category describes what a column means, such as <strong>Payroll</strong> or <strong>Business contact</strong>. Supply it in the column definition; a name or value pattern alone does not confirm that meaning. The categories below show their default classifications.</p>
  <p><strong>Institutional identifier</strong> means an identifier such as a staff or student number. <strong>Quasi identifier</strong> means information, such as age and department, that could help identify someone when combined with other information. <strong>Deidentified employment statistics</strong> means staff statistics with direct personal identifiers removed; this does not by itself guarantee anonymity.</p>
  <div data-policy-guide>
  <div class="sensitivity-calculator__policy-scroll" role="region" aria-label="Default classification meanings" tabindex="0">
  <table class="sensitivity-calculator__table" aria-labelledby="sensitivity-policy-guide">
    <thead><tr><th scope="col">Classification</th><th scope="col">Meaning</th></tr></thead>
    <tbody>
<tr><th scope="row">Unclassified</th><td>Approved for general or public release with minimal disclosure impact.</td></tr>
<tr><th scope="row">Restricted</th><td>For authorised internal use, including information whose classification is still uncertain.</td></tr>
<tr><th scope="row">Confidential</th><td>Sensitive or critical information, including personal or proprietary information and high-impact disclosures.</td></tr>
    </tbody>
  </table>
  </div>
  <div data-policy-details>
<section>
<h3>Unclassified</h3>
<ul>
<li>When a column is described as one of these categories, its default classification is Unclassified: <ul><li><strong data-default-category="authorised_public_release">Authorised public release</strong></li></ul></li>
</ul>
</section>
<section>
<h3>Restricted</h3>
<ul>
<li data-default-rule="default_business_contact">If a column name matches any of ‘work_email’, ‘business_email’, ‘office_phone’, suggest Restricted.</li>
<li data-default-rule="default_budget">If a column name matches any of ‘internal_budget’, suggest Restricted.</li>
<li>If there is not enough information to classify the data, use at least Restricted until reviewed.</li>
<li>When a column is described as one of these categories, its default classification is Restricted: <ul><li><strong data-default-category="business_contact">Business contact</strong></li><li><strong data-default-category="internal_budget">Internal budget</strong></li><li><strong data-default-category="vendor_bank_account">Vendor bank account</strong></li><li><strong data-default-category="internal_financial_record">Internal financial record</strong></li><li><strong data-default-category="nonfraudulent_asset_loss">Nonfraudulent asset loss</strong></li><li><strong data-default-category="internal_investment_record">Internal investment record</strong></li><li><strong data-default-category="internal_programme_information">Internal programme information</strong></li><li><strong data-default-category="internal_staff_communication">Internal staff communication</strong></li><li><strong data-default-category="routine_employment_record">Routine employment record</strong></li><li><strong data-default-category="deidentified_employment_statistics">Deidentified employment statistics</strong></li><li><strong data-default-category="institutional_identifier">Institutional identifier</strong></li><li><strong data-default-category="quasi_identifier">Quasi identifier</strong></li></ul></li>
</ul>
</section>
<section>
<h3>Confidential</h3>
<ul>
<li data-default-rule="default_salary">If a column name contains any of these whole words: ‘salary’, ‘payroll’, ‘wage’, suggest Confidential.</li>
<li data-default-rule="default_personal_id">If a column name matches any of ‘nric’, ‘fin’, ‘national_identifier’, suggest Confidential.</li>
<li data-default-rule="default_personal_contact">If a column name matches any of ‘personal_email’, ‘personal_phone’, suggest Confidential.</li>
<li data-default-rule="default_health">If a column name contains any of these whole words: ‘diagnosis’, ‘medical’, ‘health’, suggest Confidential.</li>
<li data-default-rule="default_email">If available profile values look like email addresses, suggest Confidential. A matching pattern alone does not establish what the data is used for.</li>
<li data-default-rule="default_phone">If available profile values look like phone numbers, suggest Confidential. A matching pattern alone does not establish what the data is used for.</li>
<li data-default-rule="default_payment_card">If available profile values look like payment card numbers, suggest Confidential. A matching pattern alone does not establish what the data is used for.</li>
<li data-default-rule="default_nric_fin">If available profile values look like singapore nric or fin identifiers, suggest Confidential. A matching pattern alone does not establish what the data is used for.</li>
<li data-default-rule="default_identifiable_sensitive">If sensitive information can be linked to a person, suggest Confidential.</li>
<li data-default-rule="default_unknown_identifiability">If it is unclear whether sensitive information can be linked to a person, suggest Confidential.</li>
<li data-default-rule="default_small_groups">If observed groups contain very few people, suggest Confidential. Review groups with fewer than 5 people; larger groups are not proof of anonymity.</li>
<li>If the evidence suggests sensitive information, use at least Confidential until reviewed.</li>
<li>When a column is described as one of these categories, its default classification is Confidential: <ul><li><strong data-default-category="personal_identifier">Personal identifier</strong></li><li><strong data-default-category="personal_contact">Personal contact</strong></li><li><strong data-default-category="payroll">Payroll</strong></li><li><strong data-default-category="academic_record">Academic record</strong></li><li><strong data-default-category="student_offence_record">Student offence record</strong></li><li><strong data-default-category="admissions_record">Admissions record</strong></li><li><strong data-default-category="alumni_personal_record">Alumni personal record</strong></li><li><strong data-default-category="employee_appraisal">Employee appraisal</strong></li><li><strong data-default-category="employee_bank_account">Employee bank account</strong></li><li><strong data-default-category="individual_bank_account">Individual bank account</strong></li><li><strong data-default-category="payment_card">Payment card</strong></li><li><strong data-default-category="donation_record">Donation record</strong></li><li><strong data-default-category="investment_under_confidentiality">Investment under confidentiality</strong></li><li><strong data-default-category="health_record">Health record</strong></li><li><strong data-default-category="examination_material">Examination material</strong></li><li><strong data-default-category="sensitive_governance_proceedings">Sensitive governance proceedings</strong></li><li><strong data-default-category="sensitive_data_leak_incident">Sensitive data leak incident</strong></li><li><strong data-default-category="fraudulent_asset_loss">Fraudulent asset loss</strong></li><li><strong data-default-category="significant_disclosure_impact">Significant disclosure impact</strong></li></ul></li>
<li>Keep at least Confidential when the dataset contains both <strong>Payroll</strong> and <strong>Personal identifier</strong>.</li>
<li>Keep at least Confidential when the dataset contains both <strong>Academic record</strong> and <strong>Personal identifier</strong>.</li>
<li>Keep at least Confidential when the dataset contains both <strong>Health record</strong> and <strong>Personal identifier</strong>.</li>
<li>Keep at least Confidential when the dataset contains both <strong>Institutional identifier</strong> and <strong>Payroll</strong>.</li>
<li>Keep at least Confidential when the dataset contains both <strong>Academic record</strong> and <strong>Institutional identifier</strong>.</li>
<li>Keep at least Confidential when the dataset contains both <strong>Health record</strong> and <strong>Institutional identifier</strong>.</li>
<li>Keep at least Confidential when the dataset contains both <strong>Payroll</strong> and <strong>Quasi identifier</strong>.</li>
<li>Keep at least Confidential when the dataset contains both <strong>Academic record</strong> and <strong>Quasi identifier</strong>.</li>
<li>Keep at least Confidential when the dataset contains both <strong>Health record</strong> and <strong>Quasi identifier</strong>.</li>
<li>Keep at least Confidential when the dataset contains both <strong>Deidentified employment statistics</strong> and <strong>Personal identifier</strong>, and the records are confirmed to be linked to the same people.</li>
<li>Keep at least Confidential when the dataset contains both <strong>Deidentified employment statistics</strong> and <strong>Institutional identifier</strong>, and the records are confirmed to be linked to the same people.</li>
<li>Keep at least Confidential when the dataset contains both <strong>Business contact</strong> and <strong>Deidentified employment statistics</strong>, and the records are confirmed to be linked to the same people.</li>
</ul>
</section>
  </div>
  </div>
  <noscript>Enable JavaScript to run the calculator.</noscript>
</div>

**Reading the result:** **Needs review** means the classification has not been determined. The temporary handling level (for example, **Restricted**) is a precaution, not a confirmed classification. Describe what the flagged columns contain. For classified data, the suggested classification is the protective level to use. Review flags explain unresolved or conflicting evidence. The Data Steward approves classification in the Data Contract.

<details class="sensitivity-calculator__methodology" markdown="1">
<summary>How the rules work in FabricOps</summary>


Upload a CSV or choose a dataset to see the deterministic suggestion, supporting evidence and review flags. Uploaded column names do not confirm business categories; the synthetic datasets supply their stated business context. In FabricOps, use **01 Governance → Data Contract** to review and stage classification, or **Sensitivity Settings** to change and test the shared rules.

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
| **Business meaning** | Uses business categories supplied with the selected dataset; uploaded CSVs have no confirmed category. | Uses supplied categories, applicable Contracts and verified lineage. |
| **Sampled values and PII patterns** | Uses the standard profile's minimum/maximum values; does not add a full-value detector scan. | Reuses existing profile statistics and available value evidence, such as minima/maxima; **does not** automatically rescan all values. |
| **Indirect identification** | Checks configured category combinations and declared linkage. | Checks category combinations and linkage; with an explicitly supplied matching Spark DataFrame, it can also check small quasi-identifier groups. |

**Direct vs indirect PII:** A recognised email or identifier pattern is a *signal*, not proof of personal use. Contract `pii_type` can record **direct** or **indirect** PII, but the deterministic engine does not comprehensively infer that distinction from arbitrary data. For example, age band plus department can indirectly identify a person in a small group, even when neither column is a direct identifier. NRIC/FIN checksum validation is available; whether it runs depends on the active detector policy.

**Dataset rules:** The dataset keeps the most protective classification of its columns. The category combinations above can require additional protection. Missing or conflicting information is flagged for review, with an explanation.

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

In **01 Governance → Sensitivity Settings**, use **Add rule** to enter a name, matcher, terms, suggested level and short explanation. For example: “Salary information”, **Column names**, **Contains a whole word**, `salary, payroll`, **Confidential**. For **Value patterns** and **Information combined across columns**, choose readable checkboxes instead of entering internal codes. Each saved rule explains “If …, suggest …” and why protection is needed. Add the rule to the draft, **Test policy** against an existing Metadata profile, then **Publish tested policy**. Editing a rule invalidates its test; publication checks the revision to reject a stale editor. The version and added/edited/deleted counts identify the draft being reviewed.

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
