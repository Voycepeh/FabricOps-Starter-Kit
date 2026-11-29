# Data Sensitivity and Classification

Use Data Sensitivity Assessment to decide how to handle a column or dataset before approving its classification in a Data Contract.

## Try the classification calculator

Upload a CSV dataset for a suggested classification and personal data (PII) assessment. You can also load one of 53 scenarios to see example rows and their suggested handling. [See the decision flow](#classification-decision-flow).

<div class="sensitivity-calculator" data-sensitivity-calculator>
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
          <small id="sensitivity-scenario-help">53 column, dataset, and Spark scenarios.</small>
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
        <label for="sensitivity-linkage">Can sensitive information in this dataset identify people or a sensitive group?
          <select id="sensitivity-linkage" data-linkage>
            <option value="">Unknown</option>
            <option value="yes">Yes, linkage is confirmed</option>
            <option value="no">No, the information cannot be linked</option>
          </select>
        </label>
        <details>
          <summary>Policy settings</summary>
          <label for="sensitivity-policy">GovernanceConfig settings (JSON)
            <textarea id="sensitivity-policy" data-policy spellcheck="false"></textarea>
          </label>
          <div class="sensitivity-calculator__actions">
            <button type="button" class="md-button" data-apply>Apply policy and assess</button>
            <button type="button" class="md-button" data-reset>Reset to defaults</button>
          </div>
          <small>Apply your edits to use that policy for the assessment. Reset to defaults to restore the FabricOps policy.</small>
        </details>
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
          <p>All three addresses match the email pattern. Confirm how the addresses are used before lowering handling.</p>
          <button type="button" class="md-button" data-showcase-scenario="C07" hidden>Try email example</button>
        </figcaption>
      </figure>
      <figure data-slide hidden>
        <img src="../../assets/sensitivity/linked-salary.svg" width="720" height="288" loading="lazy" alt="Three staff numbers are paired with salary bands. Each column is Restricted, and the confirmed linkage makes the dataset Confidential.">
        <figcaption>
          <strong>Staff numbers linked to salary bands</strong>
          <p>Each column is Restricted. The paired values make individual salary bands identifiable.</p>
          <button type="button" class="md-button" data-showcase-scenario="T04" hidden>Try linkage example</button>
        </figcaption>
      </figure>
      <figure data-slide hidden>
        <img src="../../assets/sensitivity/public-sample.svg" width="720" height="288" loading="lazy" alt="The sample contains a campus map, library hours, and a visitor guide. The sampled column is Unclassified. Review the full dataset and use Restricted handling in the meantime.">
        <figcaption>
          <strong>Three public titles from a larger table</strong>
          <p>The sample contains public material. Keep Restricted handling until the full dataset is reviewed.</p>
          <button type="button" class="md-button" data-showcase-scenario="T12" hidden>Try sampled data example</button>
        </figcaption>
      </figure>
      <small>These examples use synthetic rows. Try one to assess the same CSV data.</small>
    </section>
  </form>
  <noscript>Enable JavaScript to run the calculator.</noscript>
</div>

The calculator profiles the entire uploaded CSV and scans each column using the FabricOps value detectors. It shows inferred types and counts of blank and distinct values. Exact header matches can suggest business categories, such as Payroll for `monthly_salary`. Review those suggestions against the actual business use. Pattern matches flag possible PII and can raise the suggested handling. A **Review** label asks you to confirm the evidence or business use before changing it. The table result applies to the rows in the uploaded file.

A data dictionary can cover any subset of the columns. Use exact column names. CSV also accepts an optional `category` header. For JSON, a description can be a string or an object such as `{"description": "Monthly base salary", "category": "payroll"}`. A category must exist in the active policy. Choose **Refine assessment** to edit descriptions, choose business categories, or upload a dictionary. To use your own rules, edit **Policy settings** and select **Apply policy and assess**.

The calculator runs deterministic Python in your browser. It loads the Python runtime on first use and keeps your CSV, dictionary, and policy edits in the tab. Use Fabric for approved Data Contracts, verified lineage, Spark group-size checks, and optional AI.

## Classification decision flow

The calculator uses **deterministic rules and configurable policy**. The same data, business categories, and policy produce the same result. FabricOps ships default rules such as Payroll → Confidential. Apply your own policy to change the category mappings, risk thresholds, or handling levels.

The browser uses two built-in heuristics as evidence. Exact header matches can suggest a business category, and value patterns or checksums can flag possible personal data. A free-text description supplies review context. The calculator uses no machine learning. Fabric separately supports optional AI assistance when the caller opts in.

<figure class="sensitivity-flow" aria-label="How the calculator decides suggested handling">
  <ol class="sensitivity-flow__steps">
    <li>
      <div class="sensitivity-flow__node sensitivity-flow__endpoint">
        <strong>Read the CSV and active policy</strong>
        <span>Profile the rows, scan values, and collect chosen or suggested business categories.</span>
      </div>
    </li>
    <li>
      <div class="sensitivity-flow__node sensitivity-flow__question">
        <strong>Is a business category available for the column?</strong>
      </div>
      <dl class="sensitivity-flow__branches">
        <div><dt>Yes</dt><dd>Use its configured classification. Payroll maps to Confidential under the defaults.</dd></div>
        <div><dt>No</dt><dd>Leave the assessed class open. Use at least the uncertain-data handling level, Restricted by default.</dd></div>
      </dl>
    </li>
    <li>
      <div class="sensitivity-flow__node">
        <strong>For a dataset, start with the strongest column classification</strong>
        <span>Carry any stricter column handling into the dataset recommendation.</span>
      </div>
    </li>
    <li>
      <div class="sensitivity-flow__node sensitivity-flow__question">
        <strong>Do risk or coverage checks call for stronger protection?</strong>
      </div>
      <dl class="sensitivity-flow__branches">
        <div><dt>Yes</dt><dd>Apply the relevant policy rule. Possible personal data can raise handling. Confirmed linkage can raise the dataset class. Incomplete coverage can prevent a new Unclassified result.</dd></div>
        <div><dt>No</dt><dd>Keep the level supported by the evidence. Mark Review if business use, linkage, or coverage still needs confirmation.</dd></div>
      </dl>
    </li>
    <li>
      <div class="sensitivity-flow__node sensitivity-flow__endpoint">
        <strong>Show suggested handling and explain any Review</strong>
        <span>For example, an email-shaped value with unknown use gets Confidential handling and Review under the defaults.</span>
      </div>
    </li>
  </ol>
</figure>

## Default policy rules

FabricOps bases its defaults on three governance principles. Data approved for general release may be handled as Unclassified. Data with uncertain classification needs at least Restricted handling. Combining data can increase the impact of disclosure or make sensitive information identifiable.

| Level | When to use it | Example |
| --- | --- | --- |
| **Unclassified** | General or public release has been authorised and disclosure has minimal impact. | Approved catalogue prices |
| **Restricted** | Access is limited to authorised internal users, or classification is still uncertain. | Internal budget or business contact details |
| **Confidential** | Information is sensitive or critical, or disclosure could have significant consequences. | Identifiable payroll, examination material, or business information with significant disclosure impact |

The calculator leads with **suggested handling**, the minimum protection to apply now. **Review** marks results that need more evidence or human confirmation. If the assessed classification differs from the handling level, the calculator shows it separately. Governance approves the official classification. For example, when an email-shaped value could be personal, the calculator suggests **Confidential** handling and asks you to review its business use.

## How FabricOps assesses a column

In Fabric, an applicable approved Data Contract supplies the assessed class. Otherwise, the engine takes the more protective class supported by verified lineage or the configured business category. Conflicting evidence can raise minimum handling and require review. A rename or filter can preserve the values and their classification. A calculation or other change can require a fresh assessment while the upstream handling floor still applies. For a whole published Lakehouse target, automatic inheritance requires a profile pinned to the assessed Delta version and a matching committed publication.

Choose a business category in the widget or pass one in `column_definitions`. The policy reads that category directly. For example, the same `amount` column is Confidential when tagged **Payroll** and Restricted when tagged **Internal budget** under the defaults.

Configured detectors recognise patterns such as email addresses and validate some identifiers with checksums. Positive evidence can raise minimum handling and trigger review. Profile statistics can miss rare values. Engineering can explicitly supply the same Spark DataFrame for local value checks. Optional AI assists with unresolved evidence when the endpoint is approved and the caller opts in. The request uses evidence codes and temporary column references. Frequency values and profile extrema stay local. Governance can explicitly opt in to sending business descriptions.

The defaults distinguish vendor bank accounts (Restricted) from employee or other personal bank accounts (Confidential), and internal programme information (Restricted) from individual grades or admissions records (Confidential). Select the category that describes the business use. A limited or sampled profile cannot establish a new Unclassified classification for the whole dataset. Apply at least the uncertain-data handling level unless an applicable approved dataset classification establishes its handling.

## When the dataset needs more protection

A compilation takes at least the highest applicable class of anything it contains. The combination can warrant a higher class even when the individual columns keep their original labels.

| Evidence | Individual columns | Dataset finding |
| --- | --- | --- |
| An approved catalogue price and an internal budget | Unclassified and Restricted | Restricted |
| An institutional identifier and de-identified employment statistics | Restricted and Restricted | Confirmed linkage makes the dataset Confidential. An unverified link calls for review. |
| Department and age band, both tagged as indirect identifiers, alongside a salary band | Each can be Restricted in isolation | A small group can make a salary band attributable to an individual. Review the combined dataset and apply the higher handling where identification is possible. |

A rule in `combinations` first checks whether all its categories are present. Rules with `requires_linkage: true` also need confirmation that the sensitive information identifies a person or a sensitive group. For example, a report owner's email does not identify the people in a separate salary summary. Use the calculator's linkage field or pass `sensitive_linkage=True` to record confirmed linkage. The default raises the dataset to Confidential while retaining the individual column labels. If linkage is unknown, a matching rule requests review. Spark group-size findings still apply when linkage is declared absent. For a table with at least two columns tagged `quasi_identifier`, you can supply its Spark DataFrame to count rows that share the same combination. A group smaller than `small_group_minimum` raises the dataset assessment to the configured suspected-sensitive level. The default of five is a review threshold. Even a larger group may be identifiable using other available information. Without a matching DataFrame, the assessment flags joint group sizes for review.

## Configure your organisation's policy

In **00 Environment Config**, edit the `GovernanceConfig` settings. You can save the calculator policy as JSON and load it with `GovernanceConfig(**json.loads(policy_json))`. Keep the existing settings for other governance workflows.

| Setting | What to enter |
| --- | --- |
| `classification_levels` | An ordered mapping of labels and their meanings, from lowest to highest protection. Keep existing labels in the configured order until Governance reviews any changes to saved classifications. |
| `sensitivity_assessment["categories"]` | Business categories mapped to a classification. Each category may also record whether it generally describes personal or sensitive data. A category supplied here can replace a built-in rule with the same key. |
| `sensitivity_assessment["combinations"]` | A list of categories that together warrant a dataset classification. Set `requires_linkage` to true for a rule that needs confirmed linkage. Providing the list replaces the default combinations. |
| `sensitivity_assessment["unresolved_handling"]` and `["suspected_handling"]` | The minimum handling for uncertain data and the level to apply when evidence suggests higher sensitivity. |
| `sensitivity_assessment["detectors"]` and `["small_group_minimum"]` | The value patterns to check and the threshold for local group-size review. |

For example, an organisation with its own three labels can adapt the following settings. The example defines the categories it uses. When renaming levels, map the categories, combinations, and handling floors to the new label strings.

```python
from fabricops_kit import GovernanceConfig

GOVERNANCE_CONFIG = GovernanceConfig(
    classification_levels={
        "Release approved": "Authorised for general release.",
        "Internal": "Limited to authorised internal users.",
        "Protected": "Sensitive information or high disclosure impact.",
    },
    sensitivity_assessment={
        "categories": {
            "institutional_identifier": {
                "classification": "Internal",
                "sensitive": True,
            },
            "deidentified_employment_statistics": {
                "classification": "Internal",
                "personal": False,
                "sensitive": True,
            },
        },
        "combinations": [{
            "categories": ["institutional_identifier", "deidentified_employment_statistics"],
            "classification": "Protected",
            "requires_linkage": True,
        }],
        "unresolved_handling": "Internal",
        "suspected_handling": "Protected",
        "detectors": ["email", "phone", "payment_card"],
        "small_group_minimum": 5,
    },
)
```

## Assess, treat and review

1. In the Data Contract widget, open **Columns → Data Sensitivity Assessment**, choose a category for each relevant column and select **All columns** to assess the dataset. Engineering can also pass an existing table profile or orchestration `profile_result` to the callable. Review the result's scope before applying its findings to the whole table. [Assessment function reference](../api/reference/assess_data_sensitivity.md)
2. If you want to assess a lower target, enter it explicitly. For an internal budget extract with a personal email column, removing the email could support a Restricted output if the remaining data cannot be linked back to individuals. If the remaining information stays sensitive, the higher protection still applies.
3. Stage the reviewed treatment through the Data Contract and verify that it ran on the actual published output. Reassess that output and obtain Governance approval before lowering its handling or sharing it more broadly. [Sensitive Data Treatments](sensitive-data-treatments.md) · [Author and freeze a Data Contract](../guided-demo/03-author-and-freeze-data-contract.md)
