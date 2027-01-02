# Step 4. Validate the saved Data Contracts in Dry Run

[Pipeline approval and enforcement](../governance/pipeline-oversight.md) explains how Dry Run evidence, contract activation and independent pipeline approval fit together.

Return to the same `02A_full_refresh_demo` notebook you ran in [Step 02A](02A-full-refresh-demo.md). Use the five saved Contracts from [Step 03](03-author-and-freeze-data-contract.md) to validate the orders pipeline before submitting it for activation.

## Run the two table writes in Dry Run

1. Set `PIPELINE_MODE = "Dry Run"`. Keep the three Reads, the transformation, and both table Writes.
2. Remove the optional **WRITE 3 — Silver Lakehouse Files CSV** code cell from the notebook before Setup, then save it. The two table Writes are the operations you will submit for approval. File targets currently have no Governed promotion support.
3. In Setup Pipeline, select the exact saved versions for **orders.csv — Bronze / demo — File**, `products`, `order_history`, `curated_orders`, and `customer_summary`. Keep the original Orders CSV path and reader options. You can select a saved draft or a frozen version. A Dry Run checks the selected definition without freezing it.
4. Run **Read → Transform → Write → Finalize** using the existing cells. Run `pipeline_result = finalize_pipeline(pipeline)` after both Writes finish.

## Check the results

| Check | Expected result |
| --- | --- |
| Schema and Freshness | The selected Contracts validate the observed schemas. Review the Orders file Freshness result against the threshold you set. |
| Sensitive Data | The prepared `curated_orders` output shows both `customer_id` and `customer_personal_email` masked. Inspect `writes["curated_orders_lakehouse"]["dataframe"]`. |
| Data Quality | Review the rule results on the prepared orders output. The clean baseline should pass the rules from Step 03. |
| Finalize and publication | Finalize reports `dry_run_completed` for three Reads and two table Writes. Both Write results report `published=False`. |

Dry Run does not register a new pipeline or commit target rows, checkpoints, profiles, Lineage, or operational Run records. In a signed-in Fabric notebook, Finalize can retain a separate Dry Run submission for Governance review.

A blocked or stopped run is incomplete. If you need to change a Contract, return to Step 03, save the changes, and repeat the Dry Run. If the version was already frozen, create a new draft first. If you change an operation, save the notebook and rerun it so the submission reflects the exact implementation you tested.

**Next:** [Step 5. Activate the Contracts, approve the submission, and deploy](05-activate-contracts-and-deploy.md).
