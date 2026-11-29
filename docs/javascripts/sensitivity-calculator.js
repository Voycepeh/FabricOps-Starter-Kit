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

  function renderPolicyGuide(table, guide) {
    const body = table.tBodies[0];
    body.replaceChildren();
    for (const [decision, guidance] of guide) {
      const row = body.insertRow();
      const heading = element("th", decision);
      heading.scope = "row";
      row.append(heading);
      row.insertCell().textContent = guidance;
    }
    table.hidden = false;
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
    const personalData = classified === true ? "PII indicated by category"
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
      context.append(element("small", `Assessed as ${assessed}.`));
    }
    context.append(element("small", personalData));
    if (reason) context.append(element("small", reason));
  }

  function renderResults(result, summary, container, policyLabel) {
    const title = result.scope.column_only ? "Suggested column handling" : "Suggested dataset handling";
    const recommendation = element("div");
    recommendation.append(element("h4", title));
    const context = element("div");
    context.className = "sensitivity-calculator__summary-context";
    renderHandling(result, recommendation, context);
    const scope = result.scope.kind === "full_table" ? "Full input" : label(result.scope.kind);
    const policy = element("p", `${policyLabel} · ${scope}`);
    policy.className = "sensitivity-calculator__policy-note";
    context.append(policy);
    summary.replaceChildren(recommendation, context);
    summary.hidden = false;

    container.replaceChildren();
    if (!result.scope.column_only) {
      const table = element("table");
      table.className = "sensitivity-calculator__table";
      const headings = table.createTHead().insertRow();
      for (const title of ["Column", "Suggested handling"]) {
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
        task: "Draft questions for a reviewer to confirm business use and linkage. Keep the current handling pending review.",
        scope: result.scope.kind,
        minimum_handling: result.minimum_handling_classification,
        columns: reviewColumns,
        dataset_findings: reviewFindings,
      }));
      const review = element("details");
      review.append(element("summary", "Get help with review"),
        element("p", "Share the brief with a reviewer or an approved AI assistant to draft follow-up questions. It excludes column names, descriptions, and values."),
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
    const policy = root.querySelector("[data-policy]");
    const policyGuide = root.querySelector("[data-policy-guide]");
    const policyFeedback = root.querySelector("[data-policy-feedback]");
    const ruleEditor = root.querySelector("[data-rule-editor]");
    const businessRule = root.querySelector("[data-business-rule]");
    const ruleRequirement = root.querySelector("[data-rule-requirement]");
    const ruleDraft = root.querySelector("[data-rule-draft]");
    const rulePrompt = root.querySelector("[data-rule-prompt]");
    const rulePromptPanel = root.querySelector("[data-rule-prompt-panel]");
    const ruleFeedback = root.querySelector("[data-rule-feedback]");
    const categoryRules = root.querySelector("[data-category-rules]");
    const combinationRules = root.querySelector("[data-combination-rules]");
    const apply = root.querySelector("[data-apply]");
    const reset = root.querySelector("[data-reset]");
    const exportPolicy = root.querySelector("[data-export-policy]");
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
    let defaultGuide;
    let currentPolicy;
    let activePolicyText;
    let advancedBaseline;
    let usingDefaults = true;
    let columns = [];
    const categoryRows = new Map();
    const combinationRows = new Map();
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
      const categories = Object.keys(currentPolicy.sensitivity_assessment.categories)
        .map((key) => [key, label(key)])
        .sort((left, right) => left[1].localeCompare(right[1]));
      for (const column of columns) {
        syncOptions(column.category, categories, "Choose a category", column.category.value || column.initial);
        column.suggestion.hidden = !column.headerHint ||
          !Object.hasOwn(currentPolicy.sensitivity_assessment.categories, column.headerHint);
        column.initial = "";
      }
      syncOptions(target, Object.keys(currentPolicy.classification_levels).map((level) => [level, level]),
        "No target");
    }

    function addRuleRow(kind, values, seeded = false) {
      const isCategory = kind === "category";
      const section = isCategory ? categoryRules : combinationRules;
      const rows = isCategory ? categoryRows : combinationRows;
      const row = element("fieldset");
      row.append(element("legend", isCategory && seeded ? label(values.name) : isCategory ? "Custom category" : "Combination"));
      function field(title, control, value) {
        const wrapper = element("label", title);
        wrapper.append(control);
        row.append(wrapper);
        control.value = value;
        return control;
      }
      const names = field(isCategory ? "Category code" : "Category codes", element("input"), values.name);
      names.spellcheck = false;
      names.readOnly = seeded;
      const classification = element("select");
      for (const level of Object.keys(currentPolicy.classification_levels)) classification.add(new Option(level));
      field("Classification", classification, values.classification);
      function indicator(title, value) {
        const select = element("select");
        select.add(new Option("Unspecified", ""));
        select.add(new Option("Yes", "true"));
        select.add(new Option("No", "false"));
        return field(title, select, value == null ? "" : String(value));
      }
      const personal = isCategory ? indicator("Personal data", values.personal) : null;
      const sensitive = isCategory ? indicator("Sensitive data", values.sensitive) : null;
      const linkage = isCategory ? null : element("select");
      if (linkage) {
        linkage.add(new Option("Any", ""));
        linkage.add(new Option("Confirmed only", "yes"));
        field("Linkage", linkage, values.requires_linkage ? "yes" : "");
      }
      const requirement = values.requirement || !values.name
        ? field("Business requirement (optional)", element("input"), values.requirement ?? "") : null;
      if (requirement) requirement.maxLength = 2000;
      const remove = element("button", "Remove");
      remove.type = "button";
      remove.className = "md-button";
      remove.setAttribute("aria-label", isCategory && seeded ? `Remove ${label(values.name)} rule` : `Remove ${kind}`);
      remove.addEventListener("click", () => {
        rows.delete(row);
        row.remove();
        section.nextElementSibling.focus();
        policyFeedback.textContent = "Apply policy to use your changes.";
      });
      row.append(remove);
      section.append(row);
      rows.set(row, { names, classification, personal, sensitive, linkage, requirement });
      return names;
    }

    function renderRuleRows(settings) {
      categoryRows.clear();
      combinationRows.clear();
      categoryRules.replaceChildren();
      combinationRules.replaceChildren();
      for (const [name, rule] of Object.entries(settings.sensitivity_assessment.categories)) {
        addRuleRow("category", { name, ...rule }, Object.hasOwn(defaultPolicy.sensitivity_assessment.categories, name));
      }
      for (const rule of settings.sensitivity_assessment.combinations) {
        addRuleRow("combination", { ...rule, name: rule.categories.join(", ") });
      }
    }

    function setActivePolicy(settings, guide, isDefault) {
      currentPolicy = settings;
      activePolicyText = JSON.stringify(settings, null, 2);
      policy.value = activePolicyText;
      advancedBaseline = activePolicyText;
      usingDefaults = isDefault;
      ruleEditor.inert = false;
      rulePromptPanel.hidden = true;
      ruleFeedback.textContent = "";
      renderRuleRows(settings);
      apply.disabled = reset.disabled = exportPolicy.disabled = false;
      renderPolicyGuide(policyGuide, guide);
      updateOptions();
    }

    function serializeRows() {
      const categoryEntries = new Map();
      for (const { names, classification, personal, sensitive, requirement } of categoryRows.values()) {
        const name = names.value.trim();
        if (!name) throw new Error("Enter a code for every business category.");
        if (categoryEntries.has(name)) throw new Error(`Duplicate category “${name}”. Keep one definition.`);
        categoryEntries.set(name, {
          classification: classification.value,
          personal: personal.value === "" ? null : personal.value === "true",
          sensitive: sensitive.value === "" ? null : sensitive.value === "true",
          ...(requirement?.value.trim() ? { requirement: requirement.value.trim() } : {}),
        });
      }
      const combinations = [...combinationRows.values()].map(({ names, classification, linkage, requirement }) => ({
        categories: names.value.split(",").map((name) => name.trim()).filter(Boolean),
        classification: classification.value,
        ...(linkage.value ? { requires_linkage: true } : {}),
        ...(requirement?.value.trim() ? { requirement: requirement.value.trim() } : {}),
      }));
      return JSON.stringify({
        ...currentPolicy,
        sensitivity_assessment: {
          ...currentPolicy.sensitivity_assessment,
          categories: Object.fromEntries(categoryEntries),
          combinations,
        },
      }, null, 2);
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
        action: "assess", profile, definitions, policy: activePolicyText, target: target.value || null,
        sensitiveLinkage: linkage.value ? linkage.value === "yes" : null,
      });
      const policyLabel = usingDefaults ? "FabricOps default policy" : "Applied policy";
      renderResults(result, summary, results, policyLabel);
      const scope = label(result.scope.kind).toLowerCase();
      status.textContent = `Assessment complete for ${profileName.textContent}. Profile scope is ${scope}.`;
      return true;
    }

    function showAssessment() {
      inputs.focus({ preventScroll: true });
      inputs.scrollIntoView({ block: "start" });
    }

    function restoreDefaultPolicy() {
      setActivePolicy(defaultPolicy, defaultGuide, true);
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
        defaultPolicy ??= data.defaultPolicy;
        defaultGuide ??= data.policyGuide;
        if (!currentPolicy) restoreDefaultPolicy();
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
          sparkReference.textContent = `With the default policy and a Spark scan, this scenario assessed as ${classification}, with ${handling} handling. The browser uses your active policy and the profile evidence available here.`;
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
      if (!response.ok) throw new Error("The policy guide could not be loaded.");
      const { defaultPolicy: settings, policyGuide: guide } = await response.json();
      if (!currentPolicy) {
        defaultPolicy = settings;
        defaultGuide = guide;
        restoreDefaultPolicy();
      }
    }).catch(() => {
      if (!currentPolicy) policyFeedback.textContent = "Open a dataset or scenario to load the default policy.";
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
          categories: Object.keys(currentPolicy.sensitivity_assessment.categories),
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
      if (businessRule.contains(event.target)) {
        if (event.target === ruleRequirement) rulePromptPanel.hidden = true;
        ruleFeedback.textContent = "";
      } else if (event.target === policy || ruleEditor.contains(event.target)) {
        ruleEditor.inert = policy.value !== advancedBaseline;
        policyFeedback.textContent = ruleEditor.inert ? "Apply the JSON changes to refresh the rule rows."
          : "Apply policy to use your changes.";
      } else if (![picker, file, dictionary].includes(event.target) && !summary.hidden) {
        exportDictionary.disabled = reviewedDefinitions().length === 0;
        status.textContent = "Run another assessment to update the results.";
      }
    });
    policy.closest("details").addEventListener("toggle", () => {
      if (policy.closest("details").open && currentPolicy && policy.value === advancedBaseline) {
        try {
          policy.value = advancedBaseline = serializeRows();
        } catch (error) {
          policyFeedback.textContent = error.message;
        }
      }
    });
    for (const kind of ["category", "combination"]) {
      root.querySelector(`[data-add-${kind}]`).addEventListener("click", () => {
        const name = addRuleRow(kind, { name: "", classification: currentPolicy.sensitivity_assessment.unresolved_handling });
        name.focus();
        policyFeedback.textContent = "Apply policy to use your changes.";
      });
    }
    async function authorRule(action, message) {
      await perform(message, async () => {
        try {
          const reply = await send({
            action, policy: serializeRows(), requirement: ruleRequirement.value, draft: ruleDraft.value,
          });
          if (action === "rule_prompt") {
            rulePrompt.value = reply.prompt;
            rulePromptPanel.hidden = false;
            ruleFeedback.textContent = "The prompt is ready to copy.";
          } else {
            renderRuleRows(reply.policy);
            ruleFeedback.textContent = "Validated rule draft. Review the rule rows and choose Apply policy when ready.";
            policyFeedback.textContent = "Apply policy to use your changes.";
          }
        } catch (error) {
          ruleFeedback.textContent = error.message;
        }
        status.textContent = "";
      });
    }
    root.querySelector("[data-prepare-rule]").addEventListener("click", () =>
      authorRule("rule_prompt", "Preparing rule prompt…"));
    root.querySelector("[data-stage-rule]").addEventListener("click", () =>
      authorRule("stage_rule", "Validating draft rule…"));
    root.querySelector("[data-copy-rule-prompt]").addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(rulePrompt.value);
        ruleFeedback.textContent = "Prompt copied.";
      } catch {
        rulePrompt.focus();
        rulePrompt.select();
        ruleFeedback.textContent = "Use your browser’s copy command to copy the selected prompt.";
      }
    });
    apply.addEventListener("click", () => perform("Checking policy…", async () => {
      let response;
      try {
        const draft = policy.value === advancedBaseline ? serializeRows() : policy.value;
        response = await send({ action: "policy", policy: draft });
      } catch (error) {
        policyFeedback.textContent = `${error.message} The previously applied policy is still active.`;
        status.textContent = "";
        return;
      }
      const { policy: settings, guide } = response;
      setActivePolicy(settings, guide, JSON.stringify(settings) === JSON.stringify(defaultPolicy));
      policyFeedback.textContent = usingDefaults ? "Default policy applied." : "Edited policy applied.";
      if (profile) await assess();
      else status.textContent = "";
    }));
    reset.addEventListener("click", () => perform("Restoring default policy…", async () => {
      restoreDefaultPolicy();
      policyFeedback.textContent = "Default policy restored.";
      if (profile) await assess();
      else status.textContent = "";
    }));
    exportPolicy.addEventListener("click", () => downloadJSON("fabricops-policy.json", currentPolicy));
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
