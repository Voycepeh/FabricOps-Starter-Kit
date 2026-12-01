# Data Sensitivity and Classification

Classify data by **meaning and disclosure risk**, not just column names.

| Level | Meaning |
| --- | --- |
| **Unclassified** | Approved for public release. |
| **Restricted** | Internal information or information still under review. |
| **Confidential** | Sensitive personal, financial, operational or proprietary information. |

Governance can add more classification levels.

<div class="sensitivity-calculator" data-sensitivity-calculator>
  <section class="sensitivity-calculator__try" aria-labelledby="sensitivity-try-title">
  <h2 id="sensitivity-try-title">Try an assessment</h2>
  <p>Choose an example or upload a CSV to see the assessment and copy a prompt for AI review.</p>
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
      <aside class="sensitivity-calculator__ai" data-ai-prompt>
        <div><strong>Assess with AI</strong><p>Copy the FabricOps assessment skill with this dataset's metadata and findings. Paste it into ChatGPT, Copilot or another approved assistant.</p></div>
        <button type="button" class="md-button md-button--primary" data-copy-ai-prompt disabled>Copy AI assessment prompt</button>
        <small data-ai-copy-status role="status" aria-live="polite">Raw CSV rows and values are excluded. Check what you share externally.</small>
      </aside>
      <p class="sensitivity-calculator__approval">Data Stewards approve classifications using the <a href="../../guided-demo/03-author-and-freeze-data-contract/">Data Contract widget in 01 Governance</a>.</p>
    </section>
  </form>
  </section>
  <section class="sensitivity-calculator__how" aria-labelledby="sensitivity-how-it-works">
    <h2 id="sensitivity-how-it-works">How it works</h2>
    <p><strong>Rules identify signals.</strong> AI can interpret business context. <strong>Data Stewards approve</strong> classification in the Data Contract.</p>
  </section>
  <details class="sensitivity-calculator__examples">
    <summary>Explore the 8 example datasets</summary>
    <p>Each story matches a dataset in the calculator. Select one to inspect its columns and assessment.</p>
    <div class="sensitivity-calculator__dataset-stories" data-dataset-stories></div>
  </details>
  <noscript>Enable JavaScript to run the calculator.</noscript>
</div>

**Needs review** means the classification is unresolved. The handling level shown is precautionary, not an approval.

<details class="sensitivity-calculator__methodology" markdown="1">
<summary>Advanced: FabricOps implementation and policy configuration</summary>

FabricOps Read/Write and `profile_table()` collect statistical profiles without advisory sensitivity assessment. Approved Contract requirements and sensitive-data treatments remain enforced. Use the Data Contract widget for Governance assessment and approval, or explicitly assess an existing profile without another profiling scan. Historical advisory records remain readable; new pipeline runs do not publish them.

### Notebook assessment

```python
from fabricops_kit import profile_table, assess_data_sensitivity

profile = profile_table(store="Bronze", schema="demo", table_name="orders")
assessment = assess_data_sensitivity(profile, use_ai=True)
# Check assessment["ai_status"], assessment["assessment_status"] and review flags.

# Optional deterministic policy diagnostics; this is not semantic AI assessment.
diagnostics = assess_data_sensitivity(profile, use_ai=False)
```

AI assessment requires enabled Fabric AI and Governance approval for the endpoint. Unavailable AI produces an explicit incomplete status and review findings. Names, descriptions and Metadata samples follow existing sharing permissions; source rows are never collected for this call. Recommendations do not approve or update a Data Contract.

### Governance configuration

In **01 Governance → Sensitivity Settings**, add, test and publish rules and extra classification levels. Published requirements and approved Data Contracts remain authoritative. Teaching examples are not executable rules.

[Review sensitive-data treatments](sensitive-data-treatments.md) or [author a Data Contract](../guided-demo/03-author-and-freeze-data-contract.md).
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
