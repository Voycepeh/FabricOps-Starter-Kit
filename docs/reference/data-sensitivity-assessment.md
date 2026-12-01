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
      <p class="sensitivity-calculator__approval">Data Stewards approve classifications in the <a href="../../guided-demo/03-author-and-freeze-data-contract/">Data Contract</a>.</p>
    </section>
  </form>
  </section>
  <section class="sensitivity-calculator__how" aria-labelledby="sensitivity-how-it-works">
    <h2 id="sensitivity-how-it-works">How it works</h2>
    <p><strong>Rules identify signals.</strong> AI can interpret business context. <strong>Data Stewards approve</strong> classification in the Data Contract.</p>
  </section>
  <details class="sensitivity-calculator__examples">
  <summary>Explore 58 real-world classification stories</summary>
  <h2 id="sensitivity-policy-guide">Classification reference</h2>
  <p>Explore how context, relationships and disclosure risk change classification decisions. These stories are not automatic rules or a classification answer key.</p>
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
<li data-assessment-example="C14"><strong>Approved public campus map</strong><p>A university has approved its campus maps for visitors. Their locations and routes are intended for public use, so the release decision—not the word 'map'—provides the key context.</p></li>
<li data-assessment-example="C15"><strong>Campus map with unknown release status</strong><p>A campus map looks like ordinary visitor information, but nobody has confirmed whether this version can be shared. Check release approval before treating it as public.</p></li>
<li data-assessment-example="C32"><strong>General-release university newsletter</strong><p>A university newsletter has been cleared for general circulation. Its published audience supports release, although a draft newsletter could require different handling.</p></li>
</ul></details>
<details><summary>Internal business information (12 examples)</summary><p>Consider purpose, audience, obligations and the consequences of disclosure.</p><ul>
<li data-assessment-example="C04"><strong>Same amount name used for internal budget</strong><p>A spreadsheet contains an amount column used for an internal operating budget. Those numbers are not automatically payroll or public finance figures; purpose and audience change the decision.</p></li>
<li data-assessment-example="C06"><strong>Institutional email solely for business use</strong><p>An email column belongs to an institutional business directory. Work contact information may have a different disclosure impact from personal email even when both look identical.</p></li>
<li data-assessment-example="C08"><strong>Staff number in isolation</strong><p>A staff number appears on its own in a lookup table. Find out who can resolve that number to a person and what other information could be joined to it.</p></li>
<li data-assessment-example="C09"><strong>Student number in isolation</strong><p>A table lists student numbers without grades or other attributes. The identifiers may still resolve to real students elsewhere, so assess access and possible linkage.</p></li>
<li data-assessment-example="C16"><strong>De-identified salary band</strong><p>A report contains salary ranges rather than exact salaries. Removing precise amounts can reduce exposure, but the intended use and ability to link ranges back to people still matter.</p></li>
<li data-assessment-example="C17"><strong>Vendor bank account with explicit category</strong><p>An accounts-payable table records bank accounts belonging to vendors. The field deserves protection appropriate to financial operations, without assuming it is an employee payroll account.</p></li>
<li data-assessment-example="C21"><strong>Internal staff circular with explicit category</strong><p>A circular reminds staff about leave plans, room changes and equipment requests. It is internal correspondence, but its ordinary administrative content differs from sensitive personnel decisions.</p></li>
<li data-assessment-example="C23"><strong>Business phone explicitly tagged</strong><p>A phone number is explicitly described as an office contact. Its digits alone do not reveal whether it is a personal mobile number or an approved business listing.</p></li>
<li data-assessment-example="C28"><strong>Routine internal investment review</strong><p>A team records routine investment reviews for internal planning. Review its audience and any confidentiality obligations rather than treating every finance-related document alike.</p></li>
<li data-assessment-example="C29"><strong>Internal management accounting record</strong><p>A management ledger tracks equipment renewals and operating expenses. The information is for internal accounting, so its sensitivity depends on the financial context and intended recipients.</p></li>
<li data-assessment-example="C33"><strong>Routine employment training record</strong><p>A training record lists ordinary staff courses. It may be a routine internal record, unlike an individual disciplinary or medical assessment hidden under the same generic label.</p></li>
<li data-assessment-example="C38"><strong>Accidental equipment damage</strong><p>A projector was accidentally damaged during transit. The loss itself does not prove a sensitive investigation; check whether personal allegations, liabilities or restricted findings are recorded.</p></li>
</ul></details>
<details><summary>Personal and sensitive information (19 examples)</summary><p>Consider who can be identified and what private, sensitive or proprietary facts could be disclosed.</p><ul>
<li data-assessment-example="C03"><strong>Payroll with explicit category</strong><p>The column is called amount, but its business description says it records individual monthly salaries. This meaning changes the risk even though the values look like ordinary numbers.</p></li>
<li data-assessment-example="C05"><strong>Personal email, category supplied</strong><p>An email field is explicitly described as a person's private contact address. Its format resembles a work address, but the stated purpose and personal linkage matter.</p></li>
<li data-assessment-example="C10"><strong>Government-issued identifier, category supplied</strong><p>A government-issued identifier is stored in a personnel record. Even without a name in the same column, it can identify a person and deserves context-aware protection.</p></li>
<li data-assessment-example="C11"><strong>Student mark</strong><p>A column holds student marks. Determine whether the values are attributable to individual students rather than assuming isolated numeric grades are harmless.</p></li>
<li data-assessment-example="C12"><strong>Exam paper</strong><p>A table contains examination papers before release. An exam title or question set can require protection even without identifying a student.</p></li>
<li data-assessment-example="C13"><strong>Medical diagnosis</strong><p>A dataset records medical diagnoses. The potential link to individuals and the consequences of disclosing health information are central to the assessment.</p></li>
<li data-assessment-example="C18"><strong>Employee bank account with explicit category</strong><p>The same account-number format used for vendors now refers to employees' bank details. The business meaning changes the potential privacy and financial impact.</p></li>
<li data-assessment-example="C19"><strong>Admissions decision with explicit category</strong><p>An admissions table records individual application outcomes. A short value such as 'Admitted' only becomes meaningful when connected to an applicant and the admissions process.</p></li>
<li data-assessment-example="C20"><strong>Appraisal comments with explicit category</strong><p>A column of appraisal comments records employee performance. Generic-looking free text can reveal sensitive employment evaluations when tied to a person.</p></li>
<li data-assessment-example="C22"><strong>Significant legal or financial impact explicitly tagged</strong><p>A record is explicitly linked to a significant legal or financial consequence. Evaluate the actual decision, obligations and potential harm rather than relying on a generic text field.</p></li>
<li data-assessment-example="C25"><strong>Confidential individual alumni record</strong><p>An alumni record contains details about an identifiable individual. Consider what it reveals beyond ordinary published alumni-directory information.</p></li>
<li data-assessment-example="C26"><strong>Confidential donor record</strong><p>A donor record contains private giving information. Identity, contribution details and donor expectations together can make disclosure consequential.</p></li>
<li data-assessment-example="C27"><strong>Investment covered by a confidentiality obligation</strong><p>An investment document is subject to a confidentiality obligation. Even if its values resemble routine investment data, that obligation changes permitted disclosure.</p></li>
<li data-assessment-example="C30"><strong>Student bank account</strong><p>A student bank account appears in a payment workflow. Financial account details can become sensitive when associated with an identifiable student.</p></li>
<li data-assessment-example="C31"><strong>Payment card with business category</strong><p>A payment-card field is described as business payment information. Confirm whether it contains actual card credentials or synthetic examples before drawing conclusions from the number format.</p></li>
<li data-assessment-example="C34"><strong>Student offence case outcome</strong><p>A student offence case records an individual outcome. Its disciplinary meaning and ability to identify the student matter more than the generic name 'outcome'.</p></li>
<li data-assessment-example="C35"><strong>Sensitive inquiry findings</strong><p>An inquiry report contains sensitive findings. Assess the people, allegations and implications described rather than interpreting the column as ordinary report text.</p></li>
<li data-assessment-example="C36"><strong>Data leak involving protected records</strong><p>A breach log describes exposure of protected records. Determine what personal or confidential information the incident details themselves might disclose.</p></li>
<li data-assessment-example="C37"><strong>Fraudulent loss of equipment</strong><p>An equipment loss is associated with suspected fraud. The investigation may reveal allegations or confidential findings, but the word 'fraud' alone does not settle the classification.</p></li>
</ul></details>
<details><summary>Column names and value patterns (3 examples)</summary><p>Names and formats are clues, not reliable evidence of meaning or a complete classification.</p><ul>
<li data-assessment-example="C01"><strong>Unlabelled numeric amount</strong><p>A column called amount contains three numbers without any business explanation. It might represent a public total, an internal budget or someone's pay; more context is needed.</p></li>
<li data-assessment-example="C07"><strong>Email-shaped value of unknown business use</strong><p>A value looks like an email address, but its business use is unknown. Ask whether it belongs to a person, a shared mailbox or a synthetic test record.</p></li>
<li data-assessment-example="C24"><strong>Payment-card pattern from synthetic test number</strong><p>A string matches the shape of a payment-card number, yet the dataset is a test fixture. Format detection is a clue; confirm whether the values are live credentials.</p></li>
</ul></details>
<details><summary>Information combined across columns (20 examples)</summary><p>Assess relationships and possible sensitive inference, without requiring particular category names.</p><ul>
<li data-assessment-example="T01"><strong>Approved public map and approved press release</strong><p>A public campus map is combined with an approved press release. Combining two approved public materials does not automatically create a new sensitive disclosure.</p></li>
<li data-assessment-example="T02"><strong>Public map and internal operating budget</strong><p>A public map is joined to an internal operating budget. The public component does not make the unpublished financial information suitable for general release.</p></li>
<li data-assessment-example="T03"><strong>Public programme name and identifiable exam marks</strong><p>A public programme name is paired with identifiable examination marks. The programme label may be public, but the joined records can expose individual academic performance.</p></li>
<li data-assessment-example="T04"><strong>Staff number linked to employment salary band</strong><p>An HR table links staff numbers to salary bands. The same salary band that looks aggregated in isolation may reveal someone's pay when linked to a resolvable identifier.</p></li>
<li data-assessment-example="T05"><strong>Business directory with institution ID and work email only</strong><p>A business directory contains work emails and institutional IDs. Check whether the directory is intended for internal use and whether either field links to more sensitive records.</p></li>
<li data-assessment-example="T06"><strong>Staff number linked to sensitive individual training outcomes</strong><p>Staff identifiers are paired with individual training outcomes. An ordinary course name can reveal sensitive employment information when connected to a person's result.</p></li>
<li data-assessment-example="T07"><strong>Approved map and unknown free-text notes</strong><p>An approved campus map is accompanied by free-text notes of unknown origin. The map's public status says nothing about whether the notes disclose restricted details.</p></li>
<li data-assessment-example="T08"><strong>Restricted operating budget and unknown comments</strong><p>An internal budget has an additional comments column. Free text might contain routine explanations or sensitive negotiations; review it before assuming the budget's label covers everything.</p></li>
<li data-assessment-example="T09"><strong>Incompatible join granularity: contact for aggregate report plus unrelated large-cohort salary band</strong><p>A contact field exists in an aggregate report, while salary bands describe unrelated large groups. Their presence together is not proof that any named person can be linked to a salary.</p></li>
<li data-assessment-example="T10"><strong>Age band and department, group sizes unavailable; review</strong><p>A dataset groups people by age band and department, but group sizes are unavailable. Some combinations could be identifying; review group sizes and linkage instead of guessing.</p></li>
<li data-assessment-example="T11"><strong>Student number linked to sensitive support status</strong><p>A student number is linked to a sensitive support status. The identifier allows an otherwise brief status value to reveal private information about a student.</p></li>
<li data-assessment-example="T12"><strong>Sample with a release tag but unknown remaining coverage</strong><p>A sample includes a public-release tag, but the rest of the dataset has not been checked. Approval for a sampled record does not establish approval for all remaining content.</p></li>
<li data-assessment-example="T13"><strong>Internal programme fields without any individual linkage</strong><p>A dataset describes internal programmes without identifying participants. Do not invent a personal-data relationship that the columns and context do not support.</p></li>
<li data-assessment-example="T14"><strong>Employee values removed from a complete output; remaining operating budget</strong><p>A transformed output removes employee-level fields and retains only an operating budget. Reassess what actually remains instead of automatically inheriting every risk from the source.</p></li>
<li data-assessment-example="T15"><strong>Email shape conflicts with a public release tag</strong><p>A dataset is tagged for public release, yet one field appears to contain personal email addresses. The conflict calls for checking the claimed approval and actual business use.</p></li>
<li data-assessment-example="T16"><strong>Work contact actually links people to a sensitive salary band</strong><p>A work contact links an employee to a salary band. An ordinary business address can become an effective identifier once it connects to sensitive compensation information.</p></li>
<li data-assessment-example="T17"><strong>Two restricted fields with linkability still unknown</strong><p>Two columns are labelled Restricted, but nobody knows whether they identify the same individuals. Co-occurrence is not proof of linkage; ask how records relate.</p></li>
<li data-assessment-example="T18"><strong>Previously verified age band and department link people to sensitive details</strong><p>Age bands and departments have been verified as linkable to individual sensitive facts. The disclosure risk comes from that demonstrated relationship, not simply the two field names.</p></li>
<li data-assessment-example="S01"><strong>Joint group sizes below the Spark threshold</strong><p>A combination of demographic attributes produces very small groups. A person may be easier to infer within those groups, especially if other information is available.</p></li>
<li data-assessment-example="S02"><strong>Joint group sizes meet the Spark threshold</strong><p>The same attributes produce groups above the configured review threshold. This reduces one warning signal, but it does not prove that no individual can be identified.</p></li>
</ul></details>
<details><summary>Missing and ambiguous information (1 examples)</summary><p>Keep uncertainty explicit and retain protective handling while a reviewer resolves it.</p><ul>
<li data-assessment-example="C02"><strong>Salary described without a category code</strong><p>A column is labelled salary and described as employee pay, but its formal category code is missing. The description is meaningful evidence; confirm whether values represent individual compensation before deciding.</p></li>
</ul></details>
  </div></div>
  </details>
  <noscript>Enable JavaScript to run the calculator.</noscript>
</div>

**Needs review** means the classification is unresolved. The handling level shown is precautionary, not an approval.

<details class="sensitivity-calculator__methodology" markdown="1">
<summary>Advanced: FabricOps implementation and policy configuration</summary>

FabricOps Read/Write reuses standard profile evidence, without another source scan or AI call. Persistent runs store advisory results in `METADATA_PIPELINE_RUN.profiling[].sensitivity_assessment`.

### Notebook assessment

```python
from fabricops_kit import profile_table
result = profile_table(store="Bronze", schema="demo", table_name="orders", assess_sensitivity=True)
assessment = result["sensitivity_assessment"]
```

### Governance configuration

In **01 Governance → Sensitivity Settings**, add, test and publish rules and extra classification levels. Published requirements and approved Data Contracts remain authoritative. Teaching examples are not executable rules.

[Review sensitive-data treatments](sensitive-data-treatments.md) or [author a Data Contract](../guided-demo/03-author-and-freeze-data-contract.md).

</details>
