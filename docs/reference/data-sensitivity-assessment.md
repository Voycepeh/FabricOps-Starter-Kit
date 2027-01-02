# Data Sensitivity and Classification

Classify data by **meaning and disclosure risk**, not just column names. Record the reviewed classification in a [Data Contract](../governance/data-contracts.md); select [Sensitive Data treatments](sensitive-data-treatments.md) separately for the Write boundary.

| Level | Meaning |
| --- | --- |
| **Unclassified** | Approved for public release. |
| **Restricted** | Internal information or information still under review. |
| **Confidential** | Sensitive personal, financial, operational or proprietary information. |

Governance can configure additional classification levels.

## How the review works

![FabricOps Sensitivity Assessment Review Loop](../assets/FabricOps%20Sensitivity%20Assessment%20Loop.png)

The dataset and its Responsible Data Steward are assessed against the DMP 4.0 policy and applicable Steward Rules. AI suggests classifications for each column and the dataset as a whole. The Data Steward accepts or overrides each suggestion with a reason, establishing the **Final Classification**. **Past Reviews** retain decisions and reasons to inform future suggestions; Steward Rules remain separate guidance.

## Try it on your own data

1. Select a precomputed scenario or upload a CSV.
2. View the statistical profile.
3. Download the assessment prompt as a Markdown file.
4. Open it in your organisation-approved AI assistant.
5. Review the column classifications and highly sensitive business categories, the dataset summary and the downloadable JSON result.

**No Fabric workspace or FabricOps installation is required.**

<div class="sensitivity-calculator" data-sensitivity-calculator>
  <details class="sensitivity-calculator__examples">
    <summary>Explore precomputed scenarios</summary>
    <div class="sensitivity-calculator__policy-scroll" data-dataset-lessons></div>
  </details>
  <section class="sensitivity-calculator__try" aria-label="Try it on your own data">
  <form>
    <div class="sensitivity-calculator__source-options">
      <div class="sensitivity-calculator__source">
        <label for="sensitivity-dataset-file">Upload a CSV</label>
        <div>
          <input id="sensitivity-dataset-file" type="file" accept=".csv,text/csv" name="sensitivity-csv" aria-describedby="sensitivity-file-help sensitivity-privacy" data-dataset-file>
          <small id="sensitivity-file-help">UTF-8 CSV with headers, up to 2 MiB (2,097,152 bytes) and 500 columns. This is a browser safety limit imposed by this calculator, not a Microsoft Fabric limitation. There is no separate row-count limit; every row is profiled.</small>
        </div>
      </div>
    </div>
    <div id="sensitivity-privacy" class="sensitivity-calculator__privacy">
      <p><strong>Your data stays in your browser.</strong></p>
      <p>The CSV is processed locally using Python through Pyodide in a browser Web Worker. Your uploaded file is not sent to FabricOps, uploaded to a backend or stored by this calculator.</p>
      <p>Only column metadata and aggregate profiling statistics are included in the generated assessment prompt. Raw CSV rows and values are excluded.</p>
      <p>The calculator does not call an AI provider. You decide whether to share the downloaded prompt with your organisation-approved AI assistant.</p>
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
          <div class="sensitivity-calculator__sample-table" data-sample-rows tabindex="0" role="region" aria-label="CSV preview"></div>
        </section>
        <div data-results hidden></div>
        <div data-handling-summary hidden></div>
      </div>
      <aside class="sensitivity-calculator__ai" data-ai-prompt>
        <div><strong>Get your AI assessment</strong><p>Download the prompt and open it in your approved AI assistant. It asks for the same column-by-column assessment and dataset summary used in the Fabric experience, plus a downloadable JSON result.</p></div>
        <button type="button" class="md-button md-button--primary" data-download-ai-prompt disabled>Download assessment prompt (.md)</button>
        <small data-ai-download-status role="status" aria-live="polite">The prompt includes column names and profile statistics, not raw CSV rows or values.</small>
      </aside>
      <p class="sensitivity-calculator__approval">This calculator is for exploration only; it does not create or approve a Data Contract. Assess governed datasets in <strong>01 Governance → Data Contract</strong>.</p>
    </section>
  </form>
  </section>
  <noscript>Enable JavaScript to run the calculator.</noscript>
</div>

<details class="sensitivity-calculator__methodology" markdown="1">
<summary>CSV profiling and inferred types</summary>

The profile covers the complete uploaded file; the first 10 rows are only a display preview. Exact distinct counts require values in browser memory, so the byte and column limits remain in place. Oversize or malformed files are rejected, never truncated. See the [browser benchmark results](../maintainer/sensitivity-calculator-performance.md) for the limit rationale.

Types are **inferred from CSV values**, not recovered from an original native schema. Empty fields are null; whitespace and literal `NULL`, `NaN` or `Infinity` remain strings. Leading-zero identifiers and integers outside the signed 64-bit range remain strings. Other integers use `bigint`; fixed-point numbers use `decimal(precision,scale)` up to Spark’s 38-digit precision; scientific notation uses finite `double`. Mixed integers and decimals widen to a common decimal type; scientific notation widens compatible numerics to double. Unrepresentable or incompatible mixed columns remain strings. Names do not determine types. FabricOps technical/audit columns follow the canonical profiling exclusions.

Case-insensitive `true`/`false` values infer `boolean`. Valid ISO dates infer `date`. ISO timestamps with `T` or a space infer `timestamp_ntz` without a timezone or `timestamp` with a timezone (normalised to UTC). Mixing dates, timezone-aware timestamps or timezone-free timestamps with another type keeps the column as strings. CSV cannot distinguish native numeric identifiers or recover omitted precision, timezone or null-marker metadata.

The browser calculates a Full profile. Distinct counts exclude nulls. Null and distinct percentages divide by all rows and round to three decimal places. Numeric columns use mean and sample standard deviation. Strings, dates and timestamps have minimum/maximum values but no numeric statistics; Booleans have neither. String ordering uses Unicode values. Final numeric statistics use double precision; Python decimal intermediates can exceed Spark’s fixed-precision accumulator, so extreme decimal aggregates may succeed here where Spark reports overflow. Only column metadata and counts are sent to assessment-request generation; preview values and minimum/maximum values stay out of the prompt.

</details>

## Use sensitivity assessment in FabricOps

There are two routes, depending on what you are doing:

??? info "Assessment inputs and returned results"

    | Where | What to run | When to use it |
    | --- | --- | --- |
    | **01 Governance notebook** | `widget_data_contract()` | The primary route. Open **Data Sensitivity Assessment** from **Table** or **Columns**, review suggestions, accept or override with a reason, then save and freeze the Data Contract. The owning Data Steward (Lead) approves the frozen Contract. |
    | **02 Pipeline notebook** | `setup_pipeline(sensitivity_assessment_enabled=True)` or `assess_data_sensitivity(profile_result)` | Opt in to assess fresh Standard profiles and reuse the confirmed saved profile when profiling is not due, or manually reassess an existing profile. Pass the existing `profile_result` from `orchestrate_read()` or `orchestrate_write()`. It reuses the profile and returns provisional AI recommendations; it does not save or approve a Data Contract. |

    FabricOps attempts embedded Fabric AI automatically. If AI Functions are unavailable in the current Fabric runtime, the assessment reports the failure and remains incomplete. No fallback classification is generated. Sample-value sharing still requires `ai_allow_value_samples`; description sharing retains its own Governance permission. Existing saved `enabled` and `ai_endpoint_approved` preferences are ignored.

    For the Governance walkthrough, see [Step 3 — Author the Data Contracts](../guided-demo/03-author-and-freeze-data-contract.md#assess-sensitivity-of-the-02a-outputs). For exact function behaviour, see [`assess_data_sensitivity()`](../api/reference/assess_data_sensitivity.md) and [`widget_data_contract()`](../api/reference/widget_data_contract.md).

    Automatic assessment uses the newly completed Standard profile, or the confirmed saved snapshot from `METADATA_DATA_PROFILED` when profiling is skipped because its interval has not elapsed.

    By default, table profiles cover the complete physical source on Read and the complete persisted target after Write, including incremental operations. The incremental input batch is never substituted for the table profile. An explicit `profiling_max_rows` remains a bounded selection and is labelled accordingly.

    Standalone `assess_data_sensitivity(profile_result)` displays the dataset recommendation, justification and steward review disclaimer, followed by the always-visible **AI Suggested Sensitivity Assessment** table with **Column**, **Suggested classification** and **Assessment reason**. All column reasons remain complete and wrap naturally. Dataset and standalone column recommendations remain separate and provisional; the Data Steward (Lead) accepts or overrides them. The returned structured assessment retains full reasoning and diagnostics.

    Opt-in `orchestrate_read()` and `orchestrate_write()` retain the statistical profile alongside the AI assessment. Standalone assessment does not repeat the statistical table. Reused statistics retain their original snapshot and run identity and are labelled as historical, including for incremental Reads and Writes; they do not establish the current dataset state. Missing saved profiles leave assessment incomplete without triggering another source scan or changing the profiling schedule. The guided-demo variants opt in for teaching; the standard template keeps the feature off. Data Contract review and approval remain separate.

## Policy basis

FabricOps defaults use the **National University of Singapore (NUS) Data Management Policy v4.0**, effective 23 September 2024, as their design basis. Your organisation's configured policy takes precedence.

### Business contact information and personal contact details

??? info "Distinguish work and personal contact details"

    The NUS policy includes work contact details in business contact information (BCI) when they were “not provided by the individual solely for his personal purposes”. The same email or phone format can appear in a work directory and a private contact record. *Source: Appendix 1, p. 12.*

    | What the assessment can establish | FabricOps recommendation under the NUS-based defaults |
    | --- | --- |
    | Name, organisation, job title, work email, office number or business address supplied as professional contact information | **Restricted**. *Appendix 3, p. 28.* |
    | A home address, private email, personal emergency number or other contact detail supplied for personal use | **Confidential**. *Appendix 3, pp. 24–25.* |
    | The field looks like an email or phone number and its purpose is unclear | **Unknown** pending review. Ask how the contact information was supplied and what interim handling applies. |
    | A business directory also contains private contact details or other Confidential information | **Confidential** for the combined dataset. Assess the business contact columns on their own merits. *Appendix 3, p. 23.* |

    The policy classifies compilations by “the highest classification of the data included.” It also calls for escalation when the disclosure impact or sensitive identification meets its criteria. BCI's treatment under the PDPA and its classification under the NUS policy are separate. The policy lists BCI as NUS Restricted and applies its authorisation rules for sharing Restricted data. *Sources: §4.4 and Appendix 3, pp. 23–24, 28.*

### Highly sensitive business categories

??? info "Review sensitive categories and examples"

    The calculator prompt and the FabricOps assessment use the following business categories to explain what a column contains. Confirmed records in these categories ordinarily warrant **Confidential** handling under the NUS-based defaults. The categories support the assessment alongside the classification levels.

    | Category | Definition | Examples |
    | --- | --- | --- |
    | Payroll Data | Staff compensation information | Salaries, bonuses, tax and CPF contributions, payslips |
    | Performance Management | Staff performance information from appraisals | Performance ratings, appraisal comments and recommendations |
    | Donation Data | Donor information and contributions to the University | Donor details, donation amounts, payment methods, funding purposes and donor agreements |
    | Health & Wellbeing Data | Student physical, mental or emotional health information | Hearing or visual impairments, dyslexia, ADHD, OCD and support requirements |
    | Disciplinary Action Data | Student misconduct investigations and outcomes | Investigation reports, disciplinary hearing outcomes, sanctions and academic misconduct records |
    | Not Applicable | The available evidence shows that the field falls outside these five categories | An official work email. Other data in this category may still be Confidential for a different reason. |

    These categories describe FabricOps assessment guidance. The NUS policy places related payroll, donor, medical, appraisal, special-needs and student offence records under NUS Confidential. When the available context is insufficient, the assessment leaves the category unknown for review. *Sources: Appendix 3, pp. 26–27, and Appendix 5, p. 33.*
