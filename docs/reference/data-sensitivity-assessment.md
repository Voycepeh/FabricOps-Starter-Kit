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
        <small data-ai-copy-status role="status" aria-live="polite">Raw CSV rows and values are excluded. Check what you share externally.</small>
      </aside>
      <p class="sensitivity-calculator__approval">Data Stewards approve classifications using the <a href="../../guided-demo/03-author-and-freeze-data-contract/">Data Contract widget in 01 Governance</a>.</p>
    </section>
  </form>
  </section>
  <section class="sensitivity-calculator__how" aria-labelledby="sensitivity-how-it-works">
    <h2 id="sensitivity-how-it-works">How it works</h2>
    <p><strong>Examples are assessed once.</strong> The 8 synthetic datasets show saved AI-assisted classifications and explanations using the canonical sensitivity skill. They illustrate reasoning; they are not executable policy or Governance approvals.</p>
    <p><strong>Your CSV is profiled locally.</strong> Copy its prompt pack to your approved GPT or AI assistant for assessment. The browser makes no external AI request. Raw uploaded rows and values are excluded from the copied pack.</p>
    <p><strong>Data Stewards approve</strong> classifications for real data in the Data Contract.</p>
  </section>
  <details class="sensitivity-calculator__examples">
    <summary>Explore the 8 example datasets</summary>
    <p>Each story matches a dataset in the calculator. Select one to inspect its columns and saved assessment.</p>
    <div class="sensitivity-calculator__dataset-stories" data-dataset-stories></div>
  </details>
  <noscript>Enable JavaScript to run the calculator.</noscript>
</div>

**Demo results are illustrative.** A precautionary label identifies specific missing context, such as an unverified payment reference. Real data still requires Governance review and approval.

<details class="sensitivity-calculator__methodology" markdown="1">
<summary>Advanced: FabricOps implementation and policy configuration</summary>

FabricOps Read/Write and `profile_table()` collect statistical profiles without advisory sensitivity assessment. Approved Contract requirements and sensitive-data treatments remain enforced. Use the Data Contract widget for Governance assessment and approval, or explicitly assess an existing profile without another profiling scan. Historical advisory records remain readable; new pipeline runs do not publish them.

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
# Check assessment["ai_status"], assessment["assessment_status"] and review flags.

```

If Read or Write already returned a suitable `profile_result`, pass that result directly to `assess_data_sensitivity()` and skip Step 1. For example, after an existing Read in `02A`:

```python
assessment = assess_data_sensitivity(sources["orders"]["profile_result"])
```

Pass the orchestration result's `profile_result`, which contains statistical results and their reference; its `dataframe` contains business rows and is not the input to this assessment API. To assess newly transformed data before writing, create its profile first as shown above. Assessment automatically displays a dataset summary and a column table with recommendations, explanations and available statistics; the returned dictionary retains the full result. Its optional `ai_model`, `ai_reasoning_effort` and `ai_verbosity` arguments match `widget_data_contract()`.

AI is enabled by default for this explicit call. With the default `ai_sample_values=None`, it automatically includes an existing matching Metadata sample when endpoint and value-sharing permissions allow it, using the same assessment engine as the Data Contract widget. Set `ai_sample_values=False` to exclude values. Check `ai_sample_status` and `ai_sample_reason`; missing, stale or unapproved samples are reported rather than fetched from Engineering sources.

To create samples for subsequent explicit assessment, opt in to bounded Metadata sample publication with `setup_pipeline(data_sample_enabled=True)` before Read/Write, subject to Metadata access and workload verification. A DataFrame-only `profile_table(dataframe=...)` result provides statistics without publishing a Metadata sample. The optional inspection cells in `02_pipeline`, `02A`, both `02B` flows and `02C` show both paths.

AI assessment requires enabled Fabric AI and Governance approval for the endpoint. Unavailable AI produces an explicit incomplete status and review findings. Names, descriptions and Metadata samples follow existing sharing permissions; source rows are never collected for this call. Recommendations and AI usage stay in-session; this assessment writes no FabricOps Metadata and never stages, approves or updates a Data Contract. Review the output, adjust the supplied descriptions or column definitions if needed, and apply any agreed decision separately through the Data Contract widget.

### Stewardship, review and prompt guidance

**Data Steward owns domain guidance; Data Contract captures assessment feedback.** Engineering uses the AI-only [`assess_data_sensitivity()`](../api/reference/assess_data_sensitivity.md#signature) function and has no feedback widget. An unavailable, denied or invalid AI response leaves assessment incomplete, without heuristic classification or a deterministic fallback.

In **01 Governance → Data Steward**, register domain stewards and their authorised Fabric principal IDs. Assign a dataset directly or inspect its published lineage: complete sources with one accountable steward inherit that owner; several owners require a dataset stewardship agreement. Record source tables/columns, continuing restrictions, the proposed final steward and why that domain benefits from the result. Each contributor and the final steward approve independently. HR and Finance can contribute to an IT-owned reporting dataset without losing their source responsibilities. Changed source ownership or lineage requires review rather than silently reassigning an approved owner.

The authoritative registry, agreements and domain guidance use the `dataset_stewardship` key in versioned `GOVERNANCE_WIDGET_SETTINGS`; sharing agreements remain in `METADATA_DATA_AGREEMENT`. Existing sharing parties are not automatically treated as dataset owners. Review and explicitly register ownership when adopting this workflow. Sharing agreements remain optional for ownership and required wherever existing sharing controls require them.

**A dataset stewardship agreement supports any number of contributors and one final accountable steward.** It is stored under `settings_json.agreements[agreement_id]` in that registry publication; no `steward_1`, `steward_2` or extra physical steward columns are added. The existing `METADATA_DATA_AGREEMENT.provider_steward_id` and `recipient_steward_id` continue to describe a sharing relationship.

| Ownership agreement field | Meaning |
| --- | --- |
| `asset` | Output physical workspace, Table ID and asset type. |
| `contributors` | List of upstream steward IDs; HR and Finance can both contribute. |
| `contributions` | Source steward/domain, source physical dataset and column, target column, dependency type and coverage for each captured contribution. |
| `domain`, `steward_id` | One final accountable domain and steward, such as IT. |
| `required_stewards` | Unique list of all contributors plus the final steward. |
| `approvals` | Map from each required steward ID to their approving actor and timestamp. |
| `responsibilities`, `rationale` | Continuing contributor restrictions/responsibilities and the reason for final ownership. Responsibilities are recorded as reviewed text, not structured per-steward rules. |
| `lineage_fingerprint`, `status` | Reviewed contribution/coverage fingerprint and proposal/approval state. |
| `self_source_owner` | For a direct self-read, the retained target owner and Run ID used as an input contribution. |

All required stewards approve independently before ownership changes. Incomplete lineage or a changed final domain steward blocks approval and requires a fresh proposal. Self-reads retain the previously assigned target owner as a contributor for that publication; they do not grant authority to an unowned dataset or resolve cycles across datasets. Registry publications retain prior revisions rather than replacing agreement history.

In **Data Contract → Assess sensitivity**, review dataset-level reasoning separately from the column table. The table compares AI suggestions, explanations, existing approved labels and reviewer decisions. Only the authorised accountable steward or central Governance can **Save review**; overrides require rationale. Saving appends to `METADATA_SENSITIVITY_FEEDBACK`, without raw sample rows and without changing the Contract. **Stage reviewed classifications**, then save and freeze through the existing Contract lifecycle. Freezing requires resolved ownership and an authorised reviewer. Approved classifications remain in `METADATA_DATA_CONTRACT`.

In **Data Steward → Suggest guidance improvements**, AI considers the selected domain's recent saved feedback and current guidance. It proposes a consolidated replacement: add contextual lessons, edit or retire existing items, merge duplicates and flag conflicts. Review the proposal against organisation policy, the eight demos and the 58 teaching cases; record conflict resolution and evaluation rationale before publishing. Published guidance versions are retained. Re-publish a reviewed previous set to roll back. Saving feedback never changes guidance automatically and never trains model weights.

Organisation-wide mandatory requirements take precedence over domain guidance. The receiving domain's guidance applies to the output; contributing domains' guidance is supplied with source-contribution scope. Existing explicit requirements are supplied to AI as Governance requirements; retired name/pattern matchers no longer execute as a fallback classifier. Approved Contracts and runtime protective treatments remain enforced. AI endpoint, description and sample-sharing permissions remain independent and centrally controlled.

!!! important "Governance storage permissions"
    Bootstrap the registry from a Governance notebook with protected Metadata write access. The first publisher becomes its administrator. Later mutations check the live Fabric identity against published administrator/steward memberships; notebook context overrides cannot impersonate that identity. Fabric/OneLake permissions remain the security boundary: Engineering identities must not have write access to Governance settings, Contracts or feedback. Python widget checks alone cannot protect a Lakehouse from an identity with direct write privileges.

### Contextual classification example

The policy-specific NUS teaching case uses aggregate profile counts only: College 3, Degree Type 4, Gender 2, Programme 59, Residency 3, Student ID 13,889 and Year 1 distinct values. It illustrates **six standalone Restricted proposals and a potentially Unclassified Year**, while an identifiable student-level dataset may be **Confidential** because of combined disclosure. The dataset label must not be copied onto every column. Unknown linkage or release authority stays explicit; marginal distinct counts do not establish actual joint group sizes or anonymity.

This case cites the task-supplied excerpts of NUS Data Management Policy v4.0 Appendix 3 (pages 22–23, 25 and 28). The controlled policy text was not independently retrieved; the [official policy index](https://libguides.nus.edu.sg/rdm/policies) identifies the policy source. These are contextual teaching examples, not universal classification rules or a claim of NUS compliance.

The eight synthetic browser examples were reassessed by an AI assistant using the updated versioned pack and saved for demonstration. They are not live Fabric AI results or Governance approvals. Uploaded CSVs are profiled locally; copy the metadata-only prompt pack to an approved assistant for assessment.

### Review treatment before release { #assess-treat-and-review }

In the Data Contract widget, **Table → Data Sensitivity Assessment** assesses the table description and all columns. **Columns → Data Sensitivity Assessment** assesses the selected column and its existing description. The tab determines scope; there are no separate scope, business-meaning, sensitivity-linkage or target-classification inputs. Describe the data and any relevant relationships in the existing descriptions, then review the classification, reasons and unresolved findings. Switching tabs clears a prior assessment before it can be staged in the new context. Select **Stage assessed classification** for Data Steward review. An automated suggestion never becomes approved merely because it was detected.

If lowering protection is appropriate, apply a [sensitive data treatment](sensitive-data-treatments.md), reassess the **actual transformed output**, and obtain Governance approval before wider release. See [Author and freeze a Data Contract](../guided-demo/03-author-and-freeze-data-contract.md).

</details>
