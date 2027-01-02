# Reference Documentation

Look up the FabricOps implementation, data model and supported configuration options. Begin with [Engineering](../engineering.md) or [Governance](../governance.md) when learning how to use the framework.

## Engineering

* [Function Reference](index.md): Public notebook-facing APIs, parameters and examples.
* [Read & Write Modes](read-and-load-strategies.md): Full, Incremental, Overwrite, Append All, Append New Only, SCD1 and SCD2.
* [PySpark Transformation](pyspark-transformation.md): Practical transformation patterns between the Read and Write boundaries.

## Governance

* [Data Quality Rules](dq-rules/index.md): Supported rule types and parameters.
* [Data Sensitivity and Classification](data-sensitivity-assessment.md): Classification guidance and the sensitivity calculator.
* [Sensitive Data Treatments](sensitive-data-treatments.md): Treatment rules, datatype constraints and enforcement behavior.
* [OneLake Access Inventory](../solutions/effective-data-access.md): Recorded access evidence.

## Architecture and implementation

* [Architecture](../architecture.md): Workspace operating model and the Governance–Engineering cycle.
* [Metadata Tables](metadata.md): Interactive relationship map and exact schemas.
* [Glossary](../glossary.md): Canonical FabricOps terminology.
* [Public API & Architecture](../maintainer/public-api-architecture.md): Implementation boundaries for maintainers.
* [Function Call Graph & Architecture Explorer](../function-call-graph.md): Trace callable relationships.
* [Processing State setup](../maintainer/processing-state.md): Configure and operate durable processing state.
* [Release Guide](../maintainer/index.md): Maintain and release FabricOps.
