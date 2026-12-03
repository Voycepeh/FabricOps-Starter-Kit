# FabricOps Starter Kit

**Plug-and-play Data Engineering and Governance for Microsoft Fabric.**

<div align="center">

[![Documentation Home](https://img.shields.io/badge/Documentation-Home-blue?style=for-the-badge)](https://voycepeh.github.io/FabricOps-Starter-Kit/)

</div>

FabricOps (Fabric Operations) is an open-source starter kit that helps data teams build, govern, and operate reliable data pipelines in Microsoft Fabric.

It combines reusable PySpark pipelines, executable Data Contracts, and centralized metadata management into one integrated engineering workflow.

Rather than building governance and engineering processes separately, FabricOps brings them together so teams can deliver trusted data faster and more consistently.

## What FabricOps provides

| Capability | What it provides |
| --- | --- |
| **Plug-and-play data pipelines** | Reusable, environment-aware PySpark orchestration for full and incremental reads, plus overwrite, append, SCD1, and SCD2 writes. |
| **Governance as code** | Versioned Data Contracts with validation and enforcement integrated into engineering workflows. |
| **Data quality and guardrails** | Freshness, schema, and Data Quality checks, alongside sensitive data treatment before writes. |
| **AI-assisted governance** | Optional suggestions for sensitive data classification and translating business rules into executable Data Quality rules. |
| **Centralized metadata** | Shared catalogue, profiling, lineage, contract, and validation metadata. |
| **Effective data access** | Visibility into effective access across Fabric workspace roles, SQL permissions, and OneLake security. |

FabricOps includes reusable Python functions, notebook templates, metadata schemas, and guided examples.

## Get started

**[Explore the documentation](https://voycepeh.github.io/FabricOps-Starter-Kit/)** to learn about the capabilities and how they work.

**[Follow the guided demo](https://voycepeh.github.io/FabricOps-Starter-Kit/guided-demo/)** to set up FabricOps and try the engineering and governance workflows.

**[Download FabricOps](https://voycepeh.github.io/FabricOps-Starter-Kit/releases/)** or browse the [notebook templates](https://github.com/Voycepeh/FabricOps-Starter-Kit/tree/main/templates/notebooks).

For bugs, questions, or feature requests, use [GitHub Issues](https://github.com/Voycepeh/FabricOps-Starter-Kit/issues).

Sensitivity assessment supports embedded Fabric AI and manual external AI through one Data Contract review. Apply to draft, Save draft and Freeze retain reviewed provenance in the Contract payload. See [Data Sensitivity and Classification](docs/reference/data-sensitivity-assessment.md) for the NUS Policy v4.0 design basis, organisation policy precedence and prompt/JSON workflow.
