(() => {
  const workerURL = new URL("sensitivity-calculator-worker.js", document.currentScript.src);
  const scenariosURL = new URL("../assets/sensitivity-scenarios.json", workerURL);
  const policyURL = new URL("../assets/sensitivity-policy.json", workerURL);
  const datasets = new WeakSet();

  function element(tag, text) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function label(code) {
    return code.replaceAll("_", " ").replace(/^./, (first) => first.toUpperCase());
  }

  function syncOptions(select, choices, placeholder, selected = select.value) {
    select.replaceChildren(new Option(placeholder, ""));
    for (const [value, text] of choices) select.add(new Option(text, value));
    select.value = choices.some(([value]) => value === selected) ? selected : "";
  }

  function downloadJSON(filename, data) {
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2) + "\n"], { type: "application/json" }));
    const link = element("a");
    link.href = url;
    link.download = filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function renderPolicyGuide(table, guide, levels) {
    const body = table.tBodies[0];
    const classifications = new Set(levels);
    body.replaceChildren();
    for (const [decision, guidance] of guide) {
      // The reference table lists classifications only, not separate review conditions.
      if (!classifications.has(decision)) continue;
      const row = body.insertRow();
      const heading = element("th", decision);
      heading.scope = "row";
      row.append(heading);
      const cell = row.insertCell();
      cell.textContent = guidance;
      const classificationExamples = {
        Unclassified: "Explicit authorised public release. No column-name hint alone grants this level.",
        Restricted: "Internal budgets, staff/student IDs, vendor bank accounts, work contacts, internal financial records. Header hints: internal_budget, staff_id, student_number, vendor_bank_account, work_email.",
        Confidential: "Personal identifiers, payroll, health, academic/admissions records, payment cards. Header hints: nric, passport_number, salary, exam_grade, medical_diagnosis, credit_card_number.",
      };
      const evidence = row.insertCell();
      evidence.textContent = classificationExamples[decision] ?? "See your published Governance policy for the applicable category rules.";
    }
    table.hidden = false;
  }

  function columnEvidence(column) {
    const source = {
      approved: "Approved Data Contract",
      inherited: "Verified upstream lineage",
      deterministic: column.category ? `Business category: ${label(column.category)}` : "Configured rule",
      corroborated_name_pattern: "Column name corroborated by value pattern",
      deterministic_pattern: "Validated sensitive value pattern",
      inconclusive: "Business meaning not yet established",
    }[column.assessment_method] ?? "Classification evidence unavailable";
    const evidence = column.evidence ?? [];
    const patterns = evidence.filter((code) => code.startsWith("pattern_match:"))
      .map((code) => label(code.slice("pattern_match:".length)));
    const reasons = [source];
    if (patterns.length) reasons.push(`Value pattern: ${patterns.join(", ")}`);
    if (column.guardrail_input_pii_type) reasons.push(`Contract PII: ${column.guardrail_input_pii_type}`);
    if (column.category === "quasi_identifier") reasons.push("Indirect identification needs context");
    const review = evidence.filter((code) => !code.startsWith("pattern_match:"));
    if (review.length) reasons.push(`Review: ${review.map(label).join(", ")}`);
    return reasons.join(" · ");
  }

  function assessmentSummary(assessment) {
    const assessed = assessment.classification;
    const handling = assessment.suggested_classification ??
      assessment.minimum_handling_classification ?? assessed;
    const columns = assessment.columns ?? [assessment];
    const businessContact = (column) => (
      column.category === "business_contact" ||
      (column.header_category_hint === "business_contact" &&
       column.assessment_method === "corroborated_name_pattern")
    ) && column.is_personal_data === false && column.evidence.every((code) =>
        !code.startsWith("pattern_match:") || ["pattern_match:email", "pattern_match:phone"].includes(code));
    const evidence = columns.filter((column) => !businessContact(column)).flatMap((column) => column.evidence);
    const patterns = [...new Set(evidence.filter((code) => code.startsWith("pattern_match:")))]
      .map((code) => {
        const detector = code.slice("pattern_match:".length);
        return detector === "nric_fin" ? "NRIC/FIN" : detector.replaceAll("_", " ");
      });
    const classified = assessment.is_personal_data ?? assessment.contains_personal_data;
    const explicitPII = columns.find((column) => column.guardrail_input_pii_type)?.guardrail_input_pii_type;
    const personalData = explicitPII ? `Contract PII type: ${explicitPII}`
      : classified === true ? "Personal data indicated by category"
      : patterns.length ? `Possible PII (${patterns.join(", ")})`
        : columns.length && columns.every(businessContact) ? "Business contact information"
          : classified === false ? "Category indicates non-personal data" : "PII status unknown";
    const findings = assessment.dataset_findings?.map(({ code }) => code) ?? [];
    const review = assessment.human_review_required || !assessed;
    let reason;
    if (review) {
      if (findings.includes("conflicting_combination_rules")) {
        reason = "The applicable dataset rules disagree. Review both rules and use the more protective handling.";
      } else if (findings.includes("limited_dataset_coverage")) {
        reason = "Check coverage of the full dataset before lowering handling.";
      } else if (patterns.length && assessed !== handling) {
        reason = "Keep this level until the business use of the matched values is confirmed.";
      } else if (findings.includes("sensitive_linkage_unverified")) {
        reason = "Confirm whether the fields link people to sensitive information.";
      } else if (findings.includes("identifiable_sensitive_information")) {
        reason = "The linked fields can identify people in sensitive information.";
      } else if (!assessed) {
        reason = "Confirm the business use and choose the appropriate category.";
      }
    }
    return { handling, assessed, personalData, review, reason };
  }

  function renderExampleRows(rows, columns, container) {
    container.replaceChildren();
    if (!rows) return;
    const table = element("table");
    table.className = "sensitivity-calculator__table";
    const header = table.createTHead().insertRow();
    for (const column of columns) {
      const heading = element("th", column.column_name);
      heading.scope = "col";
      header.append(heading);
    }
    const body = table.createTBody();
    for (const values of rows) {
      const row = body.insertRow();
      for (const value of values) row.insertCell().textContent = value;
    }
    container.append(table);
  }

  function renderHandling(assessment, destination, context = destination) {
    const { handling, assessed, personalData, review, reason } = assessmentSummary(assessment);
    const verdict = element("div");
    verdict.className = "sensitivity-calculator__verdict";
    verdict.append(element("strong", handling ?? "Review"));
    if (review && handling) {
      const status = element("small", "Human review required");
      status.className = "sensitivity-calculator__review";
      verdict.append(status);
    }
    destination.append(verdict);
    context.append(element("small", personalData));
    if (reason) context.append(element("small", reason));
    else if (review) context.append(element("small", "Human review required to resolve incomplete evidence."));
  }

  function renderResults(result, summary, container, reviewedColumns = []) {
    const title = result.scope.column_only ? "Suggested column classification" : "Suggested dataset classification";
    const recommendation = element("div");
    recommendation.append(element("h4", title));
    const context = element("div");
    context.className = "sensitivity-calculator__summary-context";
    renderHandling(result, recommendation, context);
    const scope = result.scope.kind === "full_table" ? "Full input" : label(result.scope.kind);
    const policy = element("p", `FabricOps default policy · ${scope}`);
    policy.className = "sensitivity-calculator__policy-note";
    context.append(policy);
    summary.replaceChildren(recommendation, context);
    summary.hidden = false;

    container.replaceChildren();
    if (result.scope.column_only && result.columns?.[0]) {
      context.append(element("small", columnEvidence(result.columns[0])));
    }
    if (!result.scope.column_only) {
      const table = element("table");
      table.className = "sensitivity-calculator__table";
      const headings = table.createTHead().insertRow();
      for (const title of ["Column", "Suggested classification", "Evidence / rule"]) {
        const head = element("th", title);
        head.scope = "col";
        headings.append(head);
      }
      const body = table.createTBody();
      for (const column of result.columns) {
        const row = body.insertRow();
        const heading = element("th", column.column_name);
        heading.scope = "row";
        row.append(heading);
        renderHandling(column, row.insertCell());
        const detail = row.insertCell();
        const hint = reviewedColumns.find((item) => item.name === column.column_name && item.autoSuggested);
        detail.textContent = hint
          ? `Provisional column-name hint: ${label(hint.category.value)} · ${columnEvidence(column)}`
          : columnEvidence(column);
      }
      const tableRegion = element("div");
      tableRegion.className = "sensitivity-calculator__results-table";
      tableRegion.tabIndex = 0;
      tableRegion.setAttribute("role", "region");
      tableRegion.setAttribute("aria-label", "Column results");
      tableRegion.append(table);
      container.append(element("h4", "Column results"), tableRegion);
    }

    const reasons = [
      ...result.dataset_findings.map((finding) => {
        if (finding.code === "conflicting_combination_rules") {
          return "Rules disagree: " + finding.rules.map((rule) => {
            const condition = rule.requires_linkage ? " with confirmed linkage" : "";
            return rule.categories.map(label).join(" + ") + condition + " → " + rule.classification;
          }).join(" / ");
        }
        const categories = finding.categories?.map(label).join(" + ");
        return categories ? `${label(finding.code)} (${categories})` : label(finding.code);
      }),
      ...result.limitations.map(label),
      ...result.columns.flatMap((column) => column.evidence.map(
        (code) => `${column.column_name} — ${label(code)}`,
      )),
    ];
    if (reasons.length) {
      const findings = element("details");
      findings.className = "sensitivity-calculator__findings";
      const list = element("ul");
      for (const reason of reasons) list.append(element("li", reason));
      findings.append(element("summary", "Assessment findings"), list);
      container.append(findings);
    }
    if (result.recommended_treatments.length || result.residual_risks.length) {
      const list = element("ul");
      for (const item of result.recommended_treatments) {
        list.append(element("li", `${label(item.parameters.treatment)} ${item.column_name}. ${item.rationale}`));
      }
      for (const risk of result.residual_risks) list.append(element("li", risk));
      container.append(element("h4", "Treatment suggestions"), list);
    }
    const reviewColumns = result.columns.flatMap((column, index) => column.human_review_required ? [{
      ref: `c${index + 1}`,
      classification: column.classification,
      minimum_handling: column.minimum_handling_classification,
      evidence: column.evidence,
    }] : []);
    const reviewFindings = result.dataset_findings.map(({ code }) => code);
    if (reviewColumns.length || reviewFindings.some((code) =>
      code === "conflicting_combination_rules" || code === "sensitive_linkage_unverified")) {
      const download = element("button", "Download review brief");
      download.type = "button";
      download.className = "md-button";
      download.addEventListener("click", () => downloadJSON("fabricops-review-brief.json", {
        scope: result.scope.kind,
        minimum_handling: result.minimum_handling_classification,
        columns: reviewColumns,
        dataset_findings: reviewFindings,
      }));
      const review = element("details");
      review.append(element("summary", "Get help with review"),
        element("p", "Share the brief with a reviewer to confirm business use and linkage. It excludes column names, descriptions, and values."),
        download);
      container.append(review);
    }
    container.hidden = !container.childElementCount;
  }

  function initialize() {
    const root = document.querySelector("[data-sensitivity-calculator]");
    if (!root || datasets.has(root)) return;
    datasets.add(root);

    const form = root.querySelector("form");
    const file = root.querySelector("[data-dataset-file]");
    const dictionary = root.querySelector("[data-dictionary-file]");
    const picker = root.querySelector("[data-scenario]");
    const sparkReference = root.querySelector("[data-spark-reference]");
    const inputs = root.querySelector("[data-calculator-inputs]");
    const fields = root.querySelector("[data-column-fields]");
    const exportDictionary = root.querySelector("[data-export-dictionary]");
    const profileName = root.querySelector("[data-profile-name]");
    const sampleData = root.querySelector("[data-sample-data]");
    const sampleRows = sampleData.querySelector("[data-sample-rows]");
    const policyGuide = root.querySelector("[data-policy-guide]");
    const target = root.querySelector("[data-target]");
    const linkage = root.querySelector("[data-linkage]");
    const summary = root.querySelector("[data-handling-summary]");
    const results = root.querySelector("[data-results]");
    const refine = root.querySelector("[data-refine]");
    const editor = root.querySelector("[data-editor]");
    const status = root.querySelector("[role=status]");
    let worker;
    let profile;
    let defaultPolicy;
    let columns = [];
    const scenarios = new Map();

    function send(message) {
      worker ??= new Worker(workerURL);
      return new Promise((resolve, reject) => {
        const stop = () => {
          worker.terminate();
          worker = undefined;
          reject(new Error("The calculator timed out or stopped. Try again."));
        };
        const timeout = setTimeout(stop, 90000);
        worker.onmessage = ({ data }) => {
          clearTimeout(timeout);
          if (data.error) reject(new Error(data.error));
          else resolve(data);
        };
        worker.onerror = () => {
          clearTimeout(timeout);
          stop();
        };
        worker.postMessage(message);
      });
    }

    async function perform(message, action) {
      const previousFocus = document.activeElement;
      form.inert = true;
      form.setAttribute("aria-busy", "true");
      status.classList.remove("sensitivity-calculator__sr-only");
      status.textContent = message;
      try {
        return await action();
      } catch (error) {
        status.textContent = error.message;
      } finally {
        form.inert = false;
        form.removeAttribute("aria-busy");
        if (document.activeElement === document.body && previousFocus?.matches("button")) {
          previousFocus.focus({ preventScroll: true });
        }
      }
    }

    function updateOptions() {
      const categories = defaultPolicy.categoryCodes
        .map((key) => [key, label(key)])
        .sort((left, right) => left[1].localeCompare(right[1]));
      for (const column of columns) {
        const suggested = column.headerHint && defaultPolicy.categoryCodes.includes(column.headerHint)
          ? column.headerHint : "";
        const selected = column.initial || suggested;
        syncOptions(column.category, categories, "Business meaning unknown", selected);
        column.autoSuggested = !column.initial && Boolean(suggested);
        column.suggestion.textContent = column.autoSuggested
          ? `Suggested category: ${label(suggested)} (column-name hint, verify business meaning).`
          : column.initial ? `Business category supplied: ${label(column.initial)}.`
            : "No reliable category hint. Classification may remain unresolved.";
        column.suggestion.hidden = false;
        column.initial = "";
      }
      syncOptions(target, defaultPolicy.classificationLevels.map((level) => [level, level]),
        "No target");
    }

    function reviewedDefinitions() {
      const definitions = [];
      for (const { name, description, category, suggestedDescription } of columns) {
        const reviewed = description.value.trim() === suggestedDescription ? "" : description.value.trim();
        if (reviewed || category.value) {
          definitions.push([name, { description: reviewed, ...(category.value ? { category: category.value } : {}) }]);
        }
      }
      return definitions;
    }

    function addColumns(rows, definitions, suggestDescriptions) {
      columns = rows.map(({ column_name: name, data_type: type, row_count, null_count, distinct_count }) => {
        const row = element("fieldset");
        row.append(element("legend", type ? `${name} (${type})` : name));
        const description = element("input");
        description.type = "text";
        const initial = Object.hasOwn(definitions, name) ? definitions[name] : {};
        description.value = initial.description ?? "";
        const category = element("select");
        const summary = element("div", "Assessment pending");
        summary.className = "sensitivity-calculator__column-assessment";
        row.append(summary);
        const advanced = element("details");
        advanced.className = "sensitivity-calculator__category-advanced";
        advanced.append(element("summary", "Advanced: change business category"));
        for (const [title, control] of [["Description (optional)", description], ["Business category", category]]) {
          const wrapper = element("label", title);
          wrapper.append(control);
          advanced.append(wrapper);
        }
        row.append(advanced);
        const counts = [];
        if (row_count != null) counts.push(`${row_count} rows`);
        if (null_count != null) counts.push(`${null_count} blank`);
        if (distinct_count != null) counts.push(`${distinct_count} distinct`);
        const hint = initial.headerHint;
        const suggestion = element("small");
        suggestion.className = "sensitivity-calculator__column-detail";
        const column = { name, row, description, category, suggestion, summary, headerHint: hint,
          suggestedDescription: suggestDescriptions ? description.value.trim() : null, initial: initial.category ?? "",
          autoSuggested: false };
        category.addEventListener("change", () => {
          column.autoSuggested = false;
          suggestion.textContent = category.value ? `Category selected: ${label(category.value)}.`
            : "Business meaning unknown. Classification may remain unresolved.";
        });
        if (counts.length) {
          const stats = element("small", counts.join(" · "));
          stats.className = "sensitivity-calculator__column-detail";
          row.append(stats);
        }
        row.insertBefore(suggestion, advanced);
        return column;
      });
      fields.replaceChildren(...columns.map(({ row }) => row));
      updateOptions();
    }

    async function assess() {
      exportDictionary.disabled = reviewedDefinitions().length === 0;
      const definitions = Object.fromEntries(columns.map(({ name, description, category }) => [
        name, { description: description.value, category: category.value || null },
      ]));
      const result = await send({
        action: "assess", profile, definitions, target: target.value || null,
        sensitiveLinkage: linkage.value ? linkage.value === "yes" : null,
      });
      renderResults(result, summary, results, columns);
      for (const column of columns) {
        const finding = result.columns?.find((item) => item.column_name === column.name);
        if (!finding) continue;
        const handling = finding.minimum_handling_classification || "Review";
        const proposed = finding.classification || "Unresolved";
        const source = finding.assessment_method === "approved" ? "approved Data Contract"
          : finding.assessment_method === "inherited" ? "verified lineage"
            : column.autoSuggested && column.category.value ? "column-name category hint"
              : column.category.value ? "supplied business category"
                : "available value patterns and profile evidence";
        const caution = finding.human_review_required ? " · Human review required" : "";
        column.summary.textContent = `Suggested classification: ${proposed} · Handling: ${handling} · Based on ${source}${caution}.`;
      }
      status.textContent = `Assessment ready for ${profileName.textContent}.`;
      status.classList.add("sensitivity-calculator__sr-only");
      return true;
    }

    function showAssessment() {
      inputs.focus({ preventScroll: true });
      inputs.scrollIntoView({ block: "start" });
    }

    function showDefaultPolicy(policy) {
      defaultPolicy = policy;
      renderPolicyGuide(policyGuide, policy.policyGuide, policy.classificationLevels);
    }

    async function loadProfile({ upload, scenario }) {
      const loaded = await perform(upload ? "Profiling the CSV and starting the calculator…" : "Loading scenario…", async () => {
        if (upload?.size > 2 * 1024 * 1024) throw new Error("Choose a CSV file up to 2 MB.");
        const data = await send(upload ? {
          action: "dataset", text: await upload.text(),
        } : {
          action: "sample", text: scenario.csv, profileScope: scenario.profileScope, columnOnly: scenario.columnOnly,
        });
        profile = data.profile;
        if (!defaultPolicy) showDefaultPolicy(data.defaultPolicy);
        addColumns(data.columns, scenario?.definitions ?? data.definitions, !scenario?.definitions);
        linkage.closest("label").hidden = data.columnOnly;
        linkage.value = scenario?.sensitiveLinkage == null ? "" : scenario.sensitiveLinkage ? "yes" : "no";
        inputs.hidden = false;
        editor.hidden = true;
        refine.setAttribute("aria-expanded", "false");
        summary.hidden = true;
        results.hidden = true;
        profileName.textContent = upload ? upload.name : scenario.title;
        sampleData.hidden = !data.exampleRows;
        renderExampleRows(data.exampleRows, data.columns, sampleRows);
        sparkReference.hidden = !scenario?.spark;
        if (scenario?.spark) {
          const { classification, handling } = scenario.spark.expected;
          sparkReference.textContent = `With the default policy and a Spark scan, this scenario assessed as ${classification}, with ${handling} handling. The browser assesses the CSV using the available profile evidence.`;
        }
        if (upload) picker.value = "";
        return assess();
      });
      file.value = "";
      if (loaded) showAssessment();
    }

    refine.addEventListener("click", () => {
      editor.hidden = !editor.hidden;
      refine.setAttribute("aria-expanded", String(!editor.hidden));
      if (!editor.hidden) {
        const heading = editor.querySelector("h4");
        heading.focus({ preventScroll: true });
        editor.scrollIntoView({ block: "start" });
      }
    });

    fetch(policyURL).then(async (response) => {
      if (response.ok && !defaultPolicy) showDefaultPolicy(await response.json());
    }).catch(() => {
      // The worker provides the same guide when a dataset or scenario is loaded.
    });

    fetch(scenariosURL).then(async (response) => {
      if (!response.ok) throw new Error("Scenario library is unavailable.");
      const examples = {
        "Three classifications": [
          ["C14", "Unclassified: approved public map"],
          ["C04", "Restricted: internal budget"],
          ["C03", "Confidential: payroll"],
        ],
        "Detect sensitive values": [
          ["C07", "Email pattern, business use unknown"],
          ["C24", "Payment-card pattern"],
        ],
        "Combined and indirect identification": [
          ["T04", "Staff number linked to salary band"],
          ["T10", "Age band + department: group sizes unavailable"],
        ],
        "Conflicts needing review": [
          ["T15", "Public release tag contradicts email pattern"],
        ],
      };
      for (const scenario of await response.json()) scenarios.set(scenario.id, scenario);
      const choices = Object.entries(examples).map(([heading, entries]) => {
        const group = element("optgroup");
        group.label = heading;
        for (const [id, title] of entries) {
          if (!scenarios.has(id)) throw new Error(`Missing sensitivity demo: ${id}`);
          group.append(new Option(title, id));
        }
        return group;
      });
      picker.replaceChildren(new Option("Choose a learning example", ""), ...choices);
      picker.disabled = false;
    }).catch(() => {
      picker.replaceChildren(new Option("Scenarios unavailable", ""));
    });

    picker.addEventListener("change", () => {
      if (scenarios.has(picker.value)) loadProfile({ scenario: scenarios.get(picker.value) });
    });
    file.addEventListener("change", () => {
      if (file.files[0]) loadProfile({ upload: file.files[0] });
    });
    dictionary.addEventListener("change", async () => {
      const upload = dictionary.files[0];
      if (!upload || !profile) return;
      await perform("Applying data dictionary…", async () => {
        if (upload.size > 2 * 1024 * 1024) throw new Error("Choose a dictionary file up to 2 MB.");
        const { definitions } = await send({
          action: "dictionary",
          text: await upload.text(),
          csv: /\.csv$/i.test(upload.name),
          columns: columns.map(({ name }) => name),
        });
        for (const column of columns) {
          if (!Object.hasOwn(definitions, column.name)) continue;
          const definition = definitions[column.name];
          column.description.value = definition.description;
          column.suggestedDescription = null;
          if (definition.category) {
            column.category.value = definition.category;
            column.autoSuggested = false;
            column.suggestion.textContent = `Category supplied by data dictionary: ${label(definition.category)}.`;
          }
        }
        await assess();
      });
      dictionary.value = "";
    });
    form.addEventListener("input", (event) => {
      if (![picker, file, dictionary].includes(event.target) && !summary.hidden) {
        exportDictionary.disabled = reviewedDefinitions().length === 0;
        status.textContent = "Run another assessment to update the results.";
      }
    });
    exportDictionary.addEventListener("click", () =>
      downloadJSON("fabricops-data-dictionary.json", Object.fromEntries(reviewedDefinitions())));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (profile && await perform("Assessing profile…", assess)) showAssessment();
    });
  }

  if (typeof document$ !== "undefined") document$.subscribe(initialize);
  else document.addEventListener("DOMContentLoaded", initialize);
})();
