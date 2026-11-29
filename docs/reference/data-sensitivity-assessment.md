# Data Sensitivity and Classification

Use Data Sensitivity Assessment to decide how to handle a column or dataset before approving its classification in a Data Contract.

## Try the classification calculator

Upload a CSV or try a scenario to see suggested handling and personal data (PII) findings. [See the decision flow](#classification-decision-flow).

<div class="sensitivity-calculator" data-sensitivity-calculator>
  <h3 id="sensitivity-policy-guide">Classification principles</h3>
  <table class="sensitivity-calculator__table" aria-labelledby="sensitivity-policy-guide" data-policy-guide hidden>
    <thead><tr><th scope="col">Decision</th><th scope="col">What to do</th></tr></thead>
    <tbody></tbody>
  </table>
  <p role="status"></p>
  <form>
    <details>
      <summary>Policy settings</summary>
      <p>Edit the prefilled rules and apply them to update the guide and assessment.</p>
      <div data-rule-editor inert>
        <details data-business-rule>
          <summary>Draft from a business requirement</summary>
          <p>Describe an approved policy rule in plain language. Use a general example without identifiable records.</p>
          <label>Business requirement
            <textarea data-rule-requirement name="business_requirement" rows="3" maxlength="2000" autocomplete="off" placeholder="When staff identifiers can be linked to salary bands, classify the dataset as Confidential…"></textarea>
          </label>
          <button type="button" class="md-button" data-prepare-rule>Prepare AI prompt</button>
          <div data-rule-prompt-panel hidden>
            <label>Prompt for your AI assistant
              <textarea data-rule-prompt readonly></textarea>
            </label>
            <div class="sensitivity-calculator__actions">
              <button type="button" class="md-button" data-copy-rule-prompt>Copy prompt</button>
              <a href="https://chatgpt.com/" target="_blank" rel="noopener noreferrer">Open ChatGPT (new tab)</a>
            </div>
          </div>
          <label>Draft rule JSON
            <textarea data-rule-draft name="draft_rule" rows="4" spellcheck="false" autocomplete="off"></textarea>
          </label>
          <button type="button" class="md-button" data-stage-rule>Validate and add to rule rows</button>
          <p data-rule-feedback aria-live="polite"></p>
        </details>
        <details>
          <summary>Business category rules</summary>
          <div data-category-rules></div>
          <button type="button" class="md-button" data-add-category>Add category</button>
        </details>
        <details>
          <summary>Dataset combination rules</summary>
          <p>Enter at least two category codes separated by commas. Select confirmed linkage when the rule applies only if the fields identify a person or sensitive group.</p>
          <div data-combination-rules></div>
          <button type="button" class="md-button" data-add-combination>Add combination</button>
        </details>
      </div>
      <details>
        <summary>Advanced policy JSON</summary>
        <label for="sensitivity-policy">GovernanceConfig settings
          <textarea id="sensitivity-policy" data-policy spellcheck="false" autocomplete="off"></textarea>
        </label>
      </details>
      <p data-policy-feedback aria-live="polite"></p>
      <div class="sensitivity-calculator__actions">
        <button type="button" class="md-button" data-apply disabled>Apply policy</button>
        <button type="button" class="md-button" data-reset disabled>Reset to defaults</button>
        <button type="button" class="md-button" data-export-policy disabled>Download applied policy</button>
      </div>
    </details>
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

Your CSV, dictionary, and policy edits stay in the browser. The calculator checks all rows in the uploaded file. Open **Refine assessment** to see inferred types and counts of blank and distinct values.

A data dictionary can cover any subset of columns. Use exact column names. CSV accepts an optional `category` header, and JSON accepts entries such as `{"amount": {"description": "Monthly base salary", "category": "payroll"}}`. Choose a category from the active policy.

## Classification decision flow

The calculator uses **deterministic rules and configurable policy**. The same inputs and policy produce the same result.

Value patterns and checksums flag possible personal data even when the column name is generic. Select business categories in **Refine assessment** or supply them in a data dictionary. Header hints recognise common terms and abbreviations such as `base_sal` and can help you choose. Descriptions supply context for review. The browser calculator uses no machine learning.

<figure class="sensitivity-flow" aria-label="How the calculator decides suggested handling">
  <ol class="sensitivity-flow__steps">
    <li>
      <div class="sensitivity-flow__node sensitivity-flow__endpoint">
        <strong>Read the CSV and active policy</strong>
        <span>Profile the rows, scan values, and read the business categories you supplied.</span>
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
        <div><dt>No</dt><dd>Keep the level supported by the evidence.</dd></div>
      </dl>
    </li>
    <li>
      <div class="sensitivity-flow__node sensitivity-flow__endpoint">
        <strong>Show suggested handling and explain any Review</strong>
        <span>Suggested handling is the minimum protection to apply now. Review flags business use, linkage, or coverage that needs confirmation.</span>
      </div>
    </li>
  </ol>
</figure>

The same `amount` column is **Confidential** when tagged **Payroll** and **Restricted** when tagged **Internal budget**. When the assessed class and handling level differ, the calculator shows both. Governance approves the official classification.

## Assessment in Fabric { #how-fabricops-assesses-a-column }

In Fabric, an applicable approved Data Contract supplies the assessed class. Otherwise, the engine takes the more protective class supported by verified lineage or the configured business category. Conflicting evidence can raise minimum handling and require review. A rename or filter can preserve the values and their classification. A calculation or other change can require a fresh assessment while the upstream handling floor still applies. An applicable approved dataset class can establish handling even with limited profile coverage. For a published Lakehouse target, automatic inheritance requires a profile pinned to the assessed Delta version and a matching committed publication.

Engineering can supply the matching Spark DataFrame for local checks that profile statistics might miss. Optional AI requires an approved endpoint and explicit opt-in. It receives evidence codes and temporary column references. Frequency values and profile extrema stay local. Governance can explicitly opt in to sending business descriptions.

Pass `show_policy=True` to print the same guide as the calculator using the active Fabric policy.

For an unclear category, linkage question, or rule conflict, the calculator can **download a review brief**. Bring it to your reviewer or an approved AI assistant to draft questions about the missing business context. The brief excludes column names, descriptions, and values. Treat the answers as draft context and apply a confirmed category or policy edit before running the deterministic assessment again.

The defaults distinguish vendor bank accounts (Restricted) from employee or other personal bank accounts (Confidential), and accidental asset loss (Restricted) from fraud-related asset loss (Confidential). Confirmed business contact details are Restricted. A contact pattern alone leaves the business use open and can require Confidential handling.

## When the dataset needs more protection

A combination rule matches when all its listed categories are present. If it specifies `requires_linkage`, confirm that the sensitive information can identify a person or a sensitive group. For example, a report owner’s email and unrelated aggregate salary bands have no linkage. Use the calculator’s linkage field or pass `sensitive_linkage=True` when the link is confirmed. Identical rules are consolidated. Rules with identical conditions and different classifications block policy application. If different conditions match the same dataset and assign different levels, the assessment uses the more protective level and flags both rules for review.

For two or more columns tagged `quasi_identifier`, a matching Spark DataFrame lets FabricOps count rows in each group. A group below `small_group_minimum` raises the dataset assessment to the configured suspected-sensitive level even if linkage was declared absent. The default threshold is five, and larger groups can still be identifiable using other data. Without a matching DataFrame, group sizes go to review.

## Configure your organisation's policy

Open **Policy settings**, edit the prefilled rules, and choose **Apply policy**. Use **Advanced policy JSON** to change level names, handling floors, and detectors. Choose **Download applied policy** to save the validated rules. Keep that JSON under Governance review and load it in Fabric with `GovernanceConfig(**json.loads(policy_json))`.

### Turn a business requirement into a rule

Use **Business category rules** or **Dataset combination rules** to write the rule yourself. For AI help, open **Draft from a business requirement**, describe the desired outcome, and prepare a prompt. Review the prompt before sharing it because it includes your policy’s category codes and classification levels. Copy it to ChatGPT or your approved assistant, paste the returned JSON into **Draft rule JSON**, and choose **Validate and add to rule rows**. The calculator keeps the draft editable until you choose **Apply policy**.

For example, a rule for staff identifiers and salary bands can require confirmed linkage before assigning **Confidential**. The draft uses the existing `institutional_identifier` and `deidentified_employment_statistics` categories. When linkage is unknown, the engine requests review. The original business requirement is saved with the rule for future review.

In Fabric, use the same prompt in your notebook's [Copilot chat pane](https://learn.microsoft.com/en-us/fabric/data-engineering/copilot-notebooks-chat-pane). Review the JSON and validate it against the policy before adopting the candidate configuration.

```python
requirement = "Classify student offence case records as Confidential."
print(GOVERNANCE_CONFIG.sensitivity_rule_prompt(requirement))

# Paste the reviewed Copilot reply as a JSON string in rule_json.
candidate = GOVERNANCE_CONFIG.with_sensitivity_rule(rule_json, requirement=requirement)
# Review the candidate's sensitivity_assessment before using it as Governance policy.
```

### Reuse reviewed definitions

After confirming the business use of your columns, choose **Download reviewed definitions** under **Refine assessment**. The JSON contains the selected categories and descriptions. Save it with the dataset identity, version, policy version, and review record in your governed repository. Re-upload it for the same dataset when the column meanings still apply, or load it in Fabric with `column_definitions=json.loads(dictionary_json)`. Review any changes in business meaning before reusing a definition, even when its column name stays the same.

| Setting | What to enter |
| --- | --- |
| `classification_levels` | An ordered mapping of labels and their meanings, from lowest to highest protection. Keep existing labels in the configured order until Governance reviews any changes to saved classifications. |
| `sensitivity_assessment["categories"]` | Business categories mapped to a classification, with optional personal and sensitive data indicators. Entries override matching defaults. Set `include_default_categories` to `false` to use only the supplied categories, as calculator downloads do. |
| `sensitivity_assessment["combinations"]` | Combination rules that can raise the dataset classification. Providing the list replaces the default combinations. |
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

## Review treatment before release { #assess-treat-and-review }

1. In the Data Contract widget, open **Columns → Data Sensitivity Assessment**, choose a category for each relevant column and select **All columns** to assess the dataset. Engineering can pass the table profile or orchestration `profile_result` and set categories through `column_definitions`. Review the result's scope before applying its findings to the whole table. [Assessment function reference](../api/reference/assess_data_sensitivity.md)
2. If you want to assess a lower target, enter it explicitly. For an internal budget extract with a personal email column, removing the email could support a Restricted output if the remaining data cannot be linked back to individuals. If the remaining information stays sensitive, the higher protection still applies.
3. Stage the reviewed treatment through the Data Contract and verify that it ran on the actual published output. Reassess that output and obtain Governance approval before lowering its handling or sharing it more broadly. [Sensitive Data Treatments](sensitive-data-treatments.md) · [Author and freeze a Data Contract](../guided-demo/03-author-and-freeze-data-contract.md)
