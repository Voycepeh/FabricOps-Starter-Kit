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
  <p>Choose an example to see its saved AI-assisted demo assessment. Upload your own CSV to profile it locally and copy a prompt pack for assessment in GPT.</p>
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
          <small id="sensitivity-dataset-select-help">Synthetic datasets include their business meanings. Selecting one shows its saved assessment.</small>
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
        <div><strong>Assess with your AI assistant</strong><p>Copy the FabricOps assessment skill with this dataset's metadata and findings. Paste the prompt pack into GPT, ChatGPT, Copilot or another approved assistant.</p></div>
        <button type="button" class="md-button md-button--primary" data-copy-ai-prompt disabled>Copy AI assessment prompt</button>
        <small data-ai-copy-status role="status" aria-live="polite">The prompt includes column names and statistics; raw rows and values stay in your browser.</small>
      </aside>
      <p class="sensitivity-calculator__approval">Keep the assessment or override its classification with a reason in the <a href="../../guided-demo/03-author-and-freeze-data-contract/">Data Contract widget in 01 Governance</a>.</p>
    </section>
  </form>
  </section>
  <section class="sensitivity-calculator__how" aria-labelledby="sensitivity-how-it-works">
    <h2 id="sensitivity-how-it-works">How it works</h2>
    <p><strong>Examples are assessed once.</strong> The 8 synthetic datasets show saved AI-assisted classifications and explanations using the canonical sensitivity skill. Each result explains the column meanings and combined disclosure risk.</p>
    <p><strong>Your CSV is profiled locally.</strong> Copy its prompt pack to your approved GPT or AI assistant for assessment. The browser makes no external AI request. Raw uploaded rows and values are excluded from the copied pack.</p>
  </section>
  <details class="sensitivity-calculator__examples">
    <summary>Explore the 8 example datasets</summary>
    <p>Each story matches a dataset in the calculator. Select one to inspect its columns and saved assessment.</p>
    <div class="sensitivity-calculator__dataset-stories" data-dataset-stories></div>
  </details>
  <noscript>Enable JavaScript to run the calculator.</noscript>
</div>

<details class="sensitivity-calculator__methodology" markdown="1">
<summary>Advanced: FabricOps implementation and policy configuration</summary>

### Notebook assessment

**Profile first, then assess.** [`profile_table()`](../api/reference/profile_table.md#signature) calculates statistics. [`assess_data_sensitivity()`](../api/reference/assess_data_sensitivity.md#signature) interprets an existing profile; it does not profile data itself. Both links open the function's exact signature.


```python
from fabricops_kit import profile_table, assess_data_sensitivity

# Step 1: calculate and display statistics.
profile = profile_table(store="Bronze", schema="demo", table_name="orders")

# Step 2: reuse those statistics and display sensitivity recommendations.
assessment = assess_data_sensitivity(
    profile,
    # ai_model="gpt-5.1",
    # ai_reasoning_effort="high",
    # ai_verbosity="low",
)
# The result displays dataset and column classifications with reasons.

```

If Read or Write already returned a suitable `profile_result`, pass that result directly to `assess_data_sensitivity()` and skip Step 1. For example, after an existing Read in `02A`:

```python
assessment = assess_data_sensitivity(sources["orders"]["profile_result"])
```

Pass the orchestration result's `profile_result`, which contains statistical results and their reference; its `dataframe` contains business rows and is not the input to this assessment API. To assess newly transformed data before writing, create its profile first as shown above. Assessment automatically displays a dataset summary and a column table with recommendations, explanations and available statistics; the returned dictionary retains the full result. Its optional `ai_model`, `ai_reasoning_effort` and `ai_verbosity` arguments match `widget_data_contract()`.

AI is enabled by default for this explicit call. With the default `ai_sample_values=None`, it automatically includes an existing matching Metadata sample when endpoint and value-sharing permissions allow it, using the same assessment engine as the Data Contract widget. Set `ai_sample_values=False` to exclude values. Check `ai_sample_status` and `ai_sample_reason`; missing, stale or unapproved samples are reported rather than fetched from Engineering sources.

To create samples for subsequent explicit assessment, opt in to bounded Metadata sample publication with `setup_pipeline(data_sample_enabled=True)` before Read/Write, subject to Metadata access and workload verification. A DataFrame-only `profile_table(dataframe=...)` result provides statistics without publishing a Metadata sample. The optional inspection cells in `02_pipeline`, `02A`, both `02B` flows and `02C` show both paths.

### Review in the Data Contract

The assessment returns **one classification and a reason** for the dataset and each column. In **01 Governance → Data Contract**, run **Data Sensitivity Assessment**, keep the assessed labels or change them in the same Classification fields. Enter a rationale only for an override.

Select **Save review → Apply to draft**, then save and freeze the Contract to approve the classifications. Review history is retained in `METADATA_SENSITIVITY_FEEDBACK`; the final classifications use the existing Enrichment fields in `METADATA_DATA_CONTRACT.contract_payload_json`. Approval does not add another classification column.

The accountable Data Steward or central Governance reviews the Contract. Domain guidance and dataset ownership are maintained in **Data Steward**; see [Author and freeze a Data Contract](../guided-demo/03-author-and-freeze-data-contract.md). Engineering can use the notebook assessment directly without a feedback form.

Fabric AI must be enabled with an approved endpoint. If it cannot complete an assessment, the result reports the failure so you can correct it and retry. The explicit notebook call displays and returns results in-session; applying them to a Contract uses the workflow above.

### Contextual classification example

The policy-specific NUS teaching case uses aggregate profile counts only: College 3, Degree Type 4, Gender 2, Programme 59, Residency 3, Student ID 13,889 and Year 1 distinct values. It illustrates **six standalone Restricted proposals and a potentially Unclassified Year**, while an identifiable student-level dataset may be **Confidential** because of combined disclosure. The dataset label must not be copied onto every column. Unknown linkage or release authority stays explicit; marginal distinct counts do not establish actual joint group sizes or anonymity.

This case cites the task-supplied excerpts of NUS Data Management Policy v4.0 Appendix 3 (pages 22–23, 25 and 28). The controlled policy text was not independently retrieved; the [official policy index](https://libguides.nus.edu.sg/rdm/policies) identifies the policy source. The classification labels in this example follow that policy context.

### Review treatment before release { #assess-treat-and-review }

In the Data Contract widget, **Table → Data Sensitivity Assessment** assesses the table description and all columns. **Columns → Data Sensitivity Assessment** assesses the selected column and its existing description. The tab determines scope; there are no separate scope, business-meaning, sensitivity-linkage or target-classification inputs. Describe the data and any relevant relationships in the existing descriptions, then review the classification and its reason. Switching tabs clears a prior assessment before it can be staged in the new context. Use **Save review → Apply to draft** to apply the reviewed classification.

If lowering protection is appropriate, apply a [sensitive data treatment](sensitive-data-treatments.md), reassess the **actual transformed output**, and obtain Governance approval before wider release. See [Author and freeze a Data Contract](../guided-demo/03-author-and-freeze-data-contract.md).

</details>
