# Data Sensitivity and Classification

FabricOps starts with **Unclassified, Restricted and Confidential**. Governance can add more levels. Choose a dataset or upload a CSV to see its rows, column classifications, overall classification and reasons. Results remain advisory until Data Steward approval.

<div class="sensitivity-calculator" data-sensitivity-calculator>
  <section class="sensitivity-calculator__try" aria-labelledby="sensitivity-try-title">
  <h2 id="sensitivity-try-title">Try an assessment</h2>
  <p>Upload your CSV or choose a synthetic dataset. See what the data looks like, how each column is classified, and why the dataset needs that level of handling.</p>
  <p><small>Uses the same profile columns, classification annotations and assessment renderer as <code>profile_table(assess_sensitivity=True)</code>. This browser runs without AI, so unfamiliar business meaning remains Needs review. CSV statistics and types are calculated locally; Fabric uses its input DataFrame schema. No Fabric job or Metadata write is performed. Sensitivity uses standard profile evidence, with no extra value scan or frequency profile.</small></p>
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
      <li><strong>Rules detect.</strong> FabricOps checks available column names and profiling evidence against explicit Governance requirements. Name and value patterns provide clues; they do not establish business meaning.</li>
      <li><strong>AI can assist.</strong> Reviewers may optionally use an approved AI service to identify possible gaps in the Data Contract widget; routine Read/Write never calls AI.</li>
      <li><strong>Data Stewards approve.</strong> Findings explain what was detected and what needs review. The Data Contract holds the approved classification.</li>
    </ol>
    <p><small>Findings are provisional, not confidence scores or automatic approvals.</small></p>
  </section>
  <h2 id="sensitivity-policy-guide">Assessment principles and teaching examples</h2>
  <p><strong>Meaning and context determine sensitivity.</strong> A column name, value format or category pair cannot reliably establish classification. AI assesses the available context; the Data Steward reviews and approves the Data Contract.</p>
  <p>The 58 cases below illustrate questions to investigate. They are not automatic rules or a classification answer key. The AI assessment skill groups them by principle and applies the same reasoning to unfamiliar datasets.</p>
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

**Dataset assessment:** Approved Contract classifications, verified inheritance and explicit Governance requirements remain deterministic. Semantic interpretation and combined disclosure risk require contextual assessment; the AI skill supports reviewer-triggered assessment. Missing or conflicting information stays flagged for review. Without AI or authoritative evidence, FabricOps leaves classification unresolved and reports precautionary handling separately.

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

In **01 Governance → Sensitivity Settings**, use **Add Manually** to enter a name, matcher, terms, suggested level and short explanation. For example: “Salary information”, **Column names**, **Contains a whole word**, `salary, payroll`, **Confidential**. For **Value patterns** and **Information combined across columns**, choose readable checkboxes instead of entering internal codes. Each saved rule explains “If …, suggest …” and why protection is needed. Add the rule to the draft, **Test policy** against an existing Metadata profile, then **Publish tested policy**. Editing a rule invalidates its test; publication checks the revision to reject a stale editor. The version and added/edited/deleted counts identify the draft being reviewed.

Name matchers support exact names, whole tokens, prefixes and suffixes, normalized for case, underscores and camel case. Fixed value detectors inspect existing profile evidence; they do not add an ordinary source scan. Matching rules produce provisional suggestions with explanations. Overlapping suggestions use the most protective level and flag conflicts; they never silently change approved Contract classifications. Business categories describe meaning; they receive no built-in classification. Only explicitly configured Governance category mappings or combinations impose policy protection. Previously published requirements remain active until a Data Steward reviews and revises them; changing package examples does not rewrite published policy or historical assessments. The packaged examples are never evaluated as rules.

The rulebook shows the **default or current classification meanings**, a link to the classification guidance, and a readable example rule clearly marked **not active**. Organization rules appear in the same rulebook for review and editing.

Choose **Draft via AI**, **Add Manually**, **Download Prompt** or **Import rule**. AI drafting uses the same notebook AI configuration and optional `ai_model`, `ai_reasoning_effort` and `ai_verbosity` overrides as `widget_data_contract()`. Choose **Generate draft** explicitly; opening the widget makes no AI request. The **Logs** tab shows measured tokens and estimated capacity using the same renderer as Data Contract authoring; the returned `ai_usage` and `_ai_diagnostics` retain request records and failure diagnostics. Drafting a rule includes your requirement and rule schema, not dataset rows, and does not change the separate permissions for AI dataset assessment. **Download Prompt** prepares a text file containing the supported schema, configured labels and your optional requirement for an approved assistant; it makes no AI call. **Import rule** accepts the returned JSON for validation and explicit addition. Every path uses the same bounded validator and requires testing before publication; arbitrary regex, SQL and Python are unsupported. No source rows are included in the drafting prompt.

Open **Advanced** using the settings gear for **Classification levels**, ranked from least to most protective. Add a label and description; move levels only after reviewing their protective order. A rename or retirement maps policy references to an explicit protective replacement. Labels referenced by retained Data Contracts cannot be removed: migrate those Contract versions first. Adding a fourth or later level flows into rules, Data Contract dropdowns, handling and published settings. Customized labels describe your policy, not a universal compliance guarantee. Explicit organization-authored categories and combinations remain editable and auditable here; they are separate from the normal short rule form.

Dataset disclosure risk reports identifiability, possible sensitive inference, group-size evidence and unknowns separately from the highest included classification. A small group is a possible risk signal. Meeting a configured group-size review threshold never proves anonymity; unavailable group evidence remains unverified. Explicitly configured category-combination requirements remain enforceable; their co-occurrence is not proof of disclosure. Built-in teaching cases do not impose those requirements.

Published rules and levels reuse the existing versioned Governance settings in the Metadata Lakehouse; no new policy table is introduced. Governance reads only Metadata profiles, Contracts and matching `METADATA_DATA_SAMPLE` snapshots, never Engineering sources. Ordinary Read/Write incurs no new mandatory Spark action or AI call for rule evaluation. Name matching is bounded by the schema and at most 256 rules; imported rule payloads are limited to 16 KiB.

This browser calculator uses the package defaults and never calls AI. It does not load your organization's published requirements or claim to reproduce AI semantic assessment.

### Review treatment before release { #assess-treat-and-review }

In the Data Contract widget, **Table → Data Sensitivity Assessment** assesses the table description and all columns. **Columns → Data Sensitivity Assessment** assesses the selected column and its existing description. The tab determines scope; there are no separate scope, business-meaning, sensitivity-linkage or target-classification inputs. Describe the data and any relevant relationships in the existing descriptions, then review the classification, reasons and unresolved findings. Switching tabs clears a prior assessment before it can be staged in the new context. Select **Stage assessed classification** for Data Steward review. An automated suggestion never becomes approved merely because it was detected.

If lowering protection is appropriate, apply a [sensitive data treatment](sensitive-data-treatments.md), reassess the **actual transformed output**, and obtain Governance approval before wider release. See [Author and freeze a Data Contract](../guided-demo/03-author-and-freeze-data-contract.md).

</details>

### What exact matching can and cannot establish

Exact matching is appropriate for enforcing an explicit Governance requirement, applying an approved Contract classification or retaining verified inherited protection. A detector can also establish that an observed value matches a supported format. None of these proves the business meaning of an unfamiliar column or the absence of sensitive information.

The same `amount` column can represent public published totals, an internal budget or individual employee pay. Renaming that column does not change its meaning. A name-only classifier cannot distinguish those situations reliably; no universal accuracy claim is justified. The browser deliberately returns **Needs review** when it lacks authority to determine classification.

The packaged [assessment skill](https://github.com/Voycepeh/FabricOps-Starter-Kit/blob/main/src/fabricops_kit/data_contract/skills/sensitivity_assessment/SKILL.md) supplies the reasoning process and grouped examples to explicit AI assessment. It uses permitted Metadata evidence, explains its conclusions and records its version and content hash. AI requests include at most 80 columns and 200,000 prompt characters; responses are limited to 64,000 characters and require an explanation for every supplied column and the dataset. Unavailable, incomplete or invalid AI output stays flagged for review. Output is validated before any provisional finding is accepted, never approves Contracts, and cannot lower approved or explicit policy protection. Ordinary Read/Write still makes no AI calls.

AI quality must be measured on a separately reviewed, labelled dataset covering unfamiliar names, ambiguous meanings and combinations. Unit tests and illustrative examples do not establish model accuracy. A live model evaluation requires the approved Fabric endpoint and permitted Metadata inputs.
