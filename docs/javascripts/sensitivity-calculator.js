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
      row.insertCell().textContent = guidance;
    }
    table.hidden = false;
  }

  function columnEvidence(column) {
    const source = {
      approved: "Approved Data Contract",
      inherited: "Verified upstream lineage",
      deterministic: column.category ? `Business category: ${label(column.category)}` : "Configured rule",
      inconclusive: "No supported classification yet",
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
    const handling = assessment.minimum_handling_classification ?? assessed;
    const columns = assessment.columns ?? [assessment];
    const businessContact = (column) => column.category === "business_contact" &&
      column.is_personal_data === false && column.evidence.every((code) =>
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
      const status = element("small", "Review");
      status.className = "sensitivity-calculator__review";
      verdict.append(status);
    }
    destination.append(verdict);
    if (assessed && assessed !== handling) {
      context.append(element("small", `Assessed as ${assessed}; handling is stricter pending review.`));
    } else if (!assessed && handling) {
      context.append(element("small", "Classification unresolved; handling is precautionary.");
    }
    context.append(element("small", personalData));
    if (reason) context.append(element("small", reason));
  }

  function renderResults(result, summary, container) {
    const title = result.scope.column_only ? "Suggested column handling" : "Suggested dataset handling";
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
    if (!result.scope.column_only) {
      const table = element("table");
      table.className = "sensitivity-calculator__table";
      const headings = table.createTHead().insertRow();
      for (const title of ["Column", "Suggested handling", "Evidence / rule"]) {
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
        row.insertCell().textContent = columnEvidence(column);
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
    const loadScenario = root.querySelector("[data-load-scenario]");
    const sparkReference = root.querySelector("[data-spark-reference]");
    const showcase = root.querySelector("[data-scenario-showcase]");
    const slides = [...showcase.querySelectorAll("[data-slide]")];
    const showcaseButtons = showcase.querySelectorAll("[data-showcase-scenario]");
    const inputs = root.querySelector("[data-calculator-inputs]");
    const fields = root.querySelector("[data-column-fields]");
    const exportDictionary = root.querySelector("[data-export-dictionary]");
    const profileName = root.querySelector("[data-profile-name]");
    const sampleData = root.querySelector("[data-sample-data]");
    const sampleCSV = sampleData.querySelector("code");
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
        syncOptions(column.category, categories, "Choose a category", column.category.value || column.initial);
        column.suggestion.hidden = !column.headerHint ||
          !defaultPolicy.categoryCodes.includes(column.headerHint);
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
        for (const [title, control] of [["Description", description], ["Business category", category]]) {
          const wrapper = element("label", title);
          wrapper.append(control);
          row.append(wrapper);
        }
        const counts = [];
        if (row_count != null) counts.push(`${row_count} rows`);
        if (null_count != null) counts.push(`${null_count} blank`);
        if (distinct_count != null) counts.push(`${distinct_count} distinct`);
        const hint = initial.headerHint;
        const suggestion = element("small", hint
          ? `Header suggests ${label(hint)}. Select it if it matches the business use.` : "");
        suggestion.className = "sensitivity-calculator__column-detail";
        const column = { name, row, description, category, suggestion, headerHint: hint,
          suggestedDescription: suggestDescriptions ? description.value.trim() : null, initial: initial.category ?? "" };
        category.addEventListener("change", () => {
          column.headerHint = null;
          suggestion.hidden = true;
        });
        if (counts.length) {
          const stats = element("small", counts.join(" · "));
          stats.className = "sensitivity-calculator__column-detail";
          row.append(stats);
        }
        row.append(suggestion);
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
      renderResults(result, summary, results);
      const scope = label(result.scope.kind).toLowerCase();
      status.textContent = `Assessment complete for ${profileName.textContent}. Profile scope is ${scope}.`;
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
        sampleCSV.textContent = scenario?.csv ?? "";
        renderExampleRows(data.exampleRows, data.columns, sampleRows);
        sparkReference.hidden = !scenario?.spark;
        if (scenario?.spark) {
          const { classification, handling } = scenario.spark.expected;
          sparkReference.textContent = `With the default policy and a Spark scan, this scenario assessed as ${classification}, with ${handling} handling. The browser assesses the CSV using the available profile evidence.`;
        }
        if (upload) {
          picker.value = "";
          loadScenario.disabled = true;
        }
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

    let currentSlide = 0;
    const showcasePosition = showcase.querySelector("[data-showcase-position]");

    function moveShowcase(offset) {
      slides[currentSlide].hidden = true;
      currentSlide = (currentSlide + offset + slides.length) % slides.length;
      const slide = slides[currentSlide];
      slide.hidden = false;
      const title = slide.querySelector("figcaption strong").textContent;
      showcasePosition.textContent = `${currentSlide + 1} of ${slides.length}`;
      showcasePosition.setAttribute("aria-label", `${currentSlide + 1} of ${slides.length}. ${title}`);
    }

    showcase.querySelector("[data-showcase-previous]").addEventListener("click", () => moveShowcase(-1));
    showcase.querySelector("[data-showcase-next]").addEventListener("click", () => moveShowcase(1));
    showcase.querySelector("[data-showcase-nav]").hidden = false;
    for (const button of showcaseButtons) {
      button.addEventListener("click", () => {
        picker.value = button.dataset.showcaseScenario;
        loadScenario.disabled = false;
        loadProfile({ scenario: scenarios.get(picker.value) });
      });
    }

    fetch(policyURL).then(async (response) => {
      if (response.ok && !defaultPolicy) showDefaultPolicy(await response.json());
    }).catch(() => {
      // The worker provides the same guide when a dataset or scenario is loaded.
    });

    fetch(scenariosURL).then(async (response) => {
      if (!response.ok) throw new Error("Scenario library is unavailable.");
      const groups = { C: "Single columns", T: "Datasets", S: "Spark group-size checks" };
      const options = Object.fromEntries(Object.entries(groups).map(([prefix, title]) => {
        const group = element("optgroup");
        group.label = title;
        return [prefix, group];
      }));
      for (const scenario of await response.json()) {
        scenarios.set(scenario.id, scenario);
        options[scenario.id[0]].append(new Option(scenario.title, scenario.id));
      }
      picker.replaceChildren(new Option("Choose a scenario", ""), ...Object.values(options));
      picker.disabled = false;
      for (const button of showcaseButtons) {
        button.hidden = !scenarios.has(button.dataset.showcaseScenario);
      }
    }).catch(() => {
      picker.replaceChildren(new Option("Scenarios unavailable", ""));
    });

    picker.addEventListener("change", () => {
      loadScenario.disabled = !scenarios.has(picker.value);
    });
    loadScenario.addEventListener("click", () => loadProfile({ scenario: scenarios.get(picker.value) }));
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
            column.headerHint = null;
            column.suggestion.hidden = true;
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
