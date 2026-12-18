---
name: fabricops-widget-ui
description: Design, polish, and visually verify FabricOps ipywidgets, including form alignment, responsive layouts, and expanded states.
---

# FabricOps Widget UI

Read [Frontend Design](../frontend-design/SKILL.md) and [FabricOps Visual Design](../fabricops-visual-design/SKILL.md) first. Apply its design planning and screenshot critique to the existing Microsoft Fabric notebook product. Follow `AGENTS.md` and use [Public API Change](../fabricops-public-api-change/SKILL.md) for callable source changes.

## Brief and design direction

The audience is data engineers and governance authors completing governed notebook workflows. Prioritize task clarity, stable form geometry, and readable data over decorative novelty. Keep native ipywidgets and Fabric-native DataFrame display. Do not replace the runtime with a web framework or require external fonts or assets.

Design primarily for landscape desktop and laptop notebook panes. Mobile use is exceptional. Use the available horizontal space for related fields, comparisons, and editing/review panes; do not impose a narrow mobile-style column on a wide notebook. Keep labels readable above their fields and let long settings use the full available width. Choose column widths for the actual content rather than splitting every row equally.

Treat narrow panes as a fallback that must remain usable, not the starting point for layout decisions. Stack related columns only when their content no longer fits. Put secondary settings behind a compact status/gear control at the top right, collapsed by default, showing defaults or custom settings and saved publisher/time when available.

The editable controls are the current settings view. Do not add separate effective-settings, JSON summaries, or diff views. Mark non-default fields with `*` and saved publisher/time beside their labels when known; distinguish unsaved edits and notebook-provided values without inventing attribution. Avoid duplicating controls already provided as callable parameters. Give every checkbox an explicit action or policy meaning, hide conditional controls until relevant, and retain confirmation only for consequential shared changes. Use single-line controls for short scalar values and larger editors for prompts or structured content. Combine related help and settings in one disclosure, avoid nested expandables and inline setup examples, and keep rare customization out of the main workflow.

Before editing, inventory exported widgets and embedded notebook widget flows. Inspect shared composers, owner layouts, and relevant tests. Write a compact design plan covering tokens, typography, alignment, and expansion behavior. Critique it against the actual workflows before coding.

Use the canonical semantic roles in `design/brand.json` as the design identity. Preserve native widget geometry, focus and light surfaces; module-specific pastel backgrounds may remain where they aid readability. The table below describes existing widget surface treatments, not a competing global brand palette:

Use a restrained Fabric-inspired palette:

| Token | Value | Purpose |
| --- | --- | --- |
| Canvas | `#f6f8fb` | Quiet notebook form background |
| Surface | `#ffffff` | Editable sections |
| Text | `#243449` | Headings, labels, values |
| Border | `#dce4ed` | Meaningful section and input boundaries |
| Engineering | `#0f6cbd` / `#eaf3fb` | Blue accent / pastel header |
| Governance | `#6750a4` / `#f1edf8` | Purple accent / pastel header |

Use governance styling for Data Contract authoring, activation, Data Agreement, and Data Steward. Use engineering styling for pipeline setup. Preserve text titles so color is never the only distinction. Treat this as a product palette, not a claim of official Microsoft design tokens.

Use Segoe UI with system fallbacks for a native Fabric feel. Use sentence case, a small type scale (21px page title, 14–15px section heading, 13px controls), and visible keyboard focus. Use status colors only for actual status or action meaning. Favor clear borders over shadows and nested decorative cards.

## Approved operational dashboard pattern

Read [the approved dashboard design](references/operations-dashboard-design.md) and [its HTML reference](assets/operations-dashboard-approved.html) before building or revising an operational dashboard. Read [the source-grounded PR #1941 handoff](references/pr-1941-handoff.md) when implementing that widget. Treat the approved hierarchy and interactions as the brief; exploratory Frontend Design guidance must not replace an approved design.

- Start with the engineering lead's questions: scope, unique pipelines, latest successful size, workspace failures, then a particular Run and table. Use compact exact-count tables before charts.
- Align peer KPI labels and values with equal fonts and baselines. Keep copy concise and do not repeat units, role labels, control lists or data in parallel views.
- Define every metric's grain and selection before rendering it. Distinguish unique pipeline identities from Run attempts, latest successful footprint from cumulative traffic, metadata commits from business publication, and rows/columns from bytes.
- Keep workspace and Run-history sections expanded by default. Put Run history before the selected Run breakdown; open table-specific inspection in the separate Table details tab, with Guardrails, Classification, Data profile and Sample tabs. Back to pipeline retains the selected Run and filters.
- Put concise timings on elapsed hover/focus/tap popovers. Make data bars show the operation's percentage of actual pipeline time. Use check/cross outcomes with accessible labels. Avoid a second Gantt, standalone operation page, unexplained baseline comparison or “slower” recommendation.
- Share timeframe context across overview and pipeline. Provide a prominent Latest reset and overview quick jump. After an explicit date/Run/jump selection, update the result and scroll to the widget start while respecting reduced motion and focus; preserve normal scroll safeguards on all other updates.
- Never invent missing persisted timings, byte counts, classifications, profile/sample provenance or Guardrail results to match a mock. Keep the dashboard metadata-only and record necessary new measurements at their true owner.
- Keep the approved HTML as a synthetic design fixture. Reuse native runtime controls, supported icons and canonical brand roles; do not ship its demo data model, host assumptions or alternative palette as production infrastructure.

## Form geometry

- Put labels above full-width controls. Keep controls and section headings on common left edges.
- Use a consistent input height, border, radius, and section padding. Textareas and multi-selects need enough height for their content plus labels.
- Keep checkbox captions next to their checkbox, left aligned; hide only their unused description spacer. Group related toggles explicitly.
- Keep amounts and units in equal, adjacent cells beneath one label. Keep parameter options grouped below the field they modify.
- Use shared composers and shared CSS for common behavior. Keep owner CSS limited to workflow-specific layout. Remove competing global layout CSS rather than accumulating overrides.
- Use `Layout.grid_gap` for GridBox and actual CSS classes for flex gaps; do not rely on unsupported `Layout(gap=...)` arguments.
- Give HTML widgets their own block layout. Never apply the input grid to headers, HTML summaries, or tables.
- Let narrow notebook containers stack panels based on container width. Avoid fixed minimum widths that force horizontal overflow.

## Calls to action

Use a solid workflow accent for the main action in each task area: Generate, Add/Update, Save, or final activation. Use outlined accent buttons for alternate or preparatory actions such as opening with AI or initiating freeze. Keep cancel, refresh, and navigation neutral. Use outlined red for destructive requests and solid red only for the final destructive confirmation. Green communicates success status rather than generic action emphasis. Disabled actions need legible neutral styling, not faded saturated fills.

## Expansion and interaction

- Expanding controls must not change the width or position of neighboring panels. Keep disclosure titles stable; expose state with the toggle, chevron, and tooltip.
- Contain long navigation in a bounded sidebar with a stable scrollbar gutter. Keep main form sections in the shared notebook viewport.
- Let expanded details wrap naturally inside their region. Tables and JSON must remain reachable without stretching the overall page.
- Keep AI authoring and review panes at matching heights, with scrollable bodies and anchored action footers. Long results, errors, and Engineering review fields must stay inside those bodies. Use one active reviewer that switches between generated proposals and current draft rules instead of stacking both flows.
- Show a busy state during generation, prevent duplicate generation clicks, and restore the CTA after success or failure. Review generated results before adding them to the draft.
- Preserve unsaved edits, selected values, disabled states, confirmation flows, save behavior, and all persisted data contracts.
- Preserve the notebook scroll safeguard while retaining normal keyboard operation and visible focus. The approved date/Run/quick-jump navigation is an explicit scroll-to-start action, not an incidental rerender jump.

## Verification and critique

Render the actual widget controls with generic, in-memory service fixtures when Fabric is unavailable. Mock I/O services, not widget rendering. Do not write preview data to Fabric. Review every exported widget and embedded pipeline setup flow, not only the landing state.

Capture and inspect the primary flow at landscape desktop and laptop notebook widths (for example, 1440 and 1024 CSS pixels). Optimize alignment, density, editing space, and side-by-side comparisons there first. Perform a secondary narrow-pane reflow check for clipping and overflow without redesigning the desktop flow around mobile. Exercise populated and empty views, alternate tabs, conditional fields, disclosures, repeated rows, and confirmation states where relevant. Confirm controls fit their cells, labels do not overlap, sections share edges, and expansion does not move adjacent panels. Check mouse and keyboard interaction.

Run focused widget tests, lint, and syntax checks. Update assertions for intentional layout changes while preserving behavioral coverage. Follow repository rules for generated source references and call-flow data. Report what was previewed, what was verified with tests, and any Fabric-only limitations. Keep screenshots outside package source unless specifically requested as documentation assets.
