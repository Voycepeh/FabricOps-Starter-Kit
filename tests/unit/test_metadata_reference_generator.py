"""Tests for the generated metadata reference model."""

from __future__ import annotations

from fabricops_kit.config.metadata_schemas import (
    CANONICAL_METADATA_TABLES,
    metadata_table_schema_registry,
)
from scripts import generate_individual_function_reference_pages as generator
from scripts.reference_docs_metadata import METADATA_REFERENCE_ORDER, METADATA_TABLE_MODELS


VALID_CARDINALITIES = {"1:1", "1:N", "N:1", "N:M", "N:0..1", "0..1:N"}


def _schema_fields() -> dict[str, set[str]]:
    def paths(schema, prefix=""):
        result = set()
        for field in getattr(schema, "fields", []):
            path = prefix + field.name
            result.add(path)
            dtype = field.dataType
            if hasattr(dtype, "elementType"):
                result.update(paths(dtype.elementType, path + "[]."))
            elif hasattr(dtype, "fields"):
                result.update(paths(dtype, path + "."))
        return result
    return {name: paths(schema) for name, schema in metadata_table_schema_registry(logical=True).items()}



def test_metadata_model_contract_matches_implemented_schema() -> None:
    """Ensure configured model keys and relationships match implemented schemas."""
    canonical = list(CANONICAL_METADATA_TABLES)
    fields = _schema_fields()
    assert set(METADATA_TABLE_MODELS) == set(canonical)
    assert len(METADATA_REFERENCE_ORDER) == len(canonical)
    assert set(METADATA_REFERENCE_ORDER) == set(canonical)

    for table_name in canonical:
        model = METADATA_TABLE_MODELS[table_name]
        assert model["purpose"].strip()
        assert model["grain"].strip()
        for field_name in model["primary_key"]:
            assert field_name in fields[table_name]
        for foreign_key in model["foreign_keys"]:
            assert foreign_key["local_field"] in fields[table_name]
            assert foreign_key["referenced_table"] in fields
            assert foreign_key["referenced_field"] in fields[foreign_key["referenced_table"]]
            assert foreign_key["cardinality"] in VALID_CARDINALITIES
            assert foreign_key["statement"].strip()
        for relationship in model["relationships"]:
            assert relationship["cardinality"] in VALID_CARDINALITIES
            assert relationship["statement"].strip()
            if related_table := relationship.get("related_table"):
                assert related_table in fields
                assert set(relationship.get("fields", [])) <= fields[table_name]


def test_metadata_reference_generation_uses_model_and_is_deterministic(tmp_path, monkeypatch) -> None:
    """Ensure generated metadata docs use the model and remain deterministic."""
    metadata_dir = tmp_path / "metadata"
    landing = tmp_path / "metadata.md"
    monkeypatch.setattr(generator, "METADATA_REFERENCE_DIR", metadata_dir)
    monkeypatch.setattr(generator, "METADATA_REFERENCE_INDEX_PATH", landing)

    generator.generate_metadata_reference_pages()
    first_landing = landing.read_text(encoding="utf-8")
    first_pages = {
        path.name: path.read_text(encoding="utf-8")
        for path in sorted(metadata_dir.glob("*.md"))
    }

    assert '<div class="grid cards"' not in first_landing
    assert '<div class="metadata-table-grid">' not in first_landing
    assert 'data-metadata-explorer' in first_landing
    assert '<nav class="metadata-explorer-fallback"' in first_landing
    assert first_landing.startswith("# List of Metadata Tables\n\n")
    assert "Composite keys apply to the complete combination" in first_landing
    assert "before using upgraded writers" not in first_landing
    assert "retains one row per" not in first_landing
    assert "## Workspace columns" not in first_landing
    assert "Look up the physical workspace display name" not in first_landing
    assert "profiling is configured by setup_pipeline" not in first_landing
    assert "## Metadata relationships" in first_landing
    assert "View full schema" not in first_landing
    assert "## Data Agreement versus Data Contract" not in first_landing
    for table_name in CANONICAL_METADATA_TABLES:
        slug = table_name.lower()
        assert first_landing.count(f'href="{slug}/"') == 1
        assert f">{table_name}</a>" in first_landing
        page = first_pages[f"{slug}.md"]
        assert "## Writer functions" in page
        writer_section = page.split("## Writer functions", 1)[1].split(
            "## Used in Workflow Template", 1
        )[0]
        assert "No public writer function" not in writer_section
        assert "../../api/reference/" in writer_section
        assert page.index("## Writer functions") < page.index("## Model")
        assert "## Used in Workflow Template" in page
        assert page.index("## Used in Workflow Template") < page.index("## Model")
        assert "## Model" in page
        assert "**Grain:**" in page
        assert "**Primary key:**" in page
        if table_name == "METADATA_DATA_CATALOGUE":
            assert "**Primary key:** composite (`asset_workspace_id` + `table_id` + `asset_type`)" in page
        elif table_name in {
            "METADATA_DATA_PROFILED", "METADATA_DATA_PROFILED_FREQUENCY",
            "METADATA_DATA_ACCESS",
        }:
            assert ("**Composite foreign key (checked by FabricOps):** "
                    "(`asset_workspace_id` + `table_id` + `asset_type`) "
                    "→ [METADATA_DATA_CATALOGUE](metadata_data_catalogue.md) "
                    "(`asset_workspace_id` + `table_id` + `asset_type`).") in page
        assert "**Relationships:**" in page
        assert "## Column summary" in page
        assert '<div class="metadata-column-kpis" aria-label="Column counts by responsibility">' in page
        for category, label in (
            ("total", "Total columns"),
            ("engineering", "Engineering columns"),
            ("governance", "Governance columns"),
            ("audit", "Standard audit columns"),
        ):
            assert f'class="metadata-column-kpi metadata-column-kpi--{category}"' in page
            assert f'<span class="metadata-column-kpi__label">{label}</span>' in page
        assert "## Implemented schema" in page
        assert '<table class="metadata-schema-table"><thead><tr><th scope="col">Column</th>' in page
        assert "Managed by" not in page
        assert "captured" in page.lower()

    run_page = first_pages["metadata_pipeline_run.md"]
    assert 'operations[].contract_id' in run_page
    assert '<code>operations</code></td><td><code>string</code>' in run_page
    assert 'Fields in operations' in run_page
    contract_page = first_pages["metadata_data_contract.md"]
    assert "[`widget_data_contract`](../../api/reference/widget_data_contract.md)" in contract_page
    assert "widget_register_data_contract.md" not in contract_page
    assert "[`01_governance`](https://github.com/Voycepeh/FabricOps-Starter-Kit/tree/main/templates/notebooks) — Data Contract authoring" in contract_page
    assert "`METADATA_DATA_AGREEMENT` **(N → 1)**" not in contract_page
    activated_page = first_pages["metadata_pipeline_registry.md"]
    for column in ("execution_workspace_id", "pipeline_id", "pipeline_version", "promotion_id", "snapshot_uri"):
        assert f'<tr class="metadata-column--engineering"><td><code>{column}</code>' in activated_page
    assert '<tr class="metadata-column--audit"><td><code>_committed_by</code>' in activated_page
    assert "Serializable" in activated_page
    activation_page = first_pages["metadata_data_contract_activation.md"]
    for column in ("asset_workspace_id", "table_id", "contract_version", "revision", "activation_id"):
        assert f'<tr class="metadata-column--governance"><td><code>{column}</code>' in activation_page
    assert '<div class="metadata-schema-table">' in activated_page
    assert "markdown=\"1\"" not in activated_page
    assert "{: .metadata-schema-table }" not in activated_page
    assert 'aria-label="Fields in registrations"' not in activated_page
    assert "<code>operations_json</code>" in activated_page
    assert "`array<struct<" not in activated_page
    assert "via `approval_id`" in activated_page
    assert "`METADATA_DATA_CATALOGUE` **(N → 1)**" in contract_page
    assert "asset_workspace_id, table_id and asset_type reference exactly one Catalogue asset" in contract_page
    assert "via `asset_workspace_id` + `table_id` + `asset_type`" in contract_page
    assert "METADATA_DATA_AGREEMENT.agreement_id" not in contract_page
    assert "monotonically increasing" not in contract_page

    generator.generate_metadata_reference_pages()
    assert landing.read_text(encoding="utf-8") == first_landing
    assert {
        path.name: path.read_text(encoding="utf-8")
        for path in sorted(metadata_dir.glob("*.md"))
    } == first_pages
    assert len(first_pages) == len(CANONICAL_METADATA_TABLES)



def test_workspace_id_descriptions_follow_the_persisted_roles() -> None:
    """Identify every top-level workspace ID and use the same physical asset identity for Contracts."""
    from fabricops_kit.config.metadata_schemas import metadata_table_schema_registry

    registry = metadata_table_schema_registry()
    assert set(generator.ASSET_WORKSPACE_DESCRIPTIONS) == {
        name for name, schema in registry.items() if "asset_workspace_id" in schema.fieldNames()
    }
    describe = generator._metadata_field_description
    assert "required Catalogue reference" in describe("METADATA_DATA_CONTRACT", "asset_workspace_id")
    assert "physical asset" in describe("METADATA_DATA_CONTRACT_ACTIVATION", "asset_workspace_id")
    assert "operations[].asset_workspace_id" in describe("METADATA_PIPELINE_RUN", "workspace_id")
    assert "executing notebook" in describe("METADATA_DATA_CATALOGUE", "_workspace_name")


def test_metadata_nested_types_are_rendered_as_field_tables() -> None:
    """Deep structs remain readable without losing Spark field identities."""
    schema_type = (
        "array<struct<name:string,amount:decimal(18,2),"
        "destination:struct<workspace_id:string,item_id:string>,"
        "records:array<struct<record_id:string>>,tags:array<string>>>"
    )
    rendered = generator._metadata_type_cell(schema_type, column="registrations")
    assert 'class="metadata-nested-type"' in rendered
    assert 'aria-label="Fields in registrations"' in rendered
    assert "<summary><code>Array</code></summary>" in rendered
    assert '<details class="metadata-structured-type">' in rendered
    assert "<code>amount</code></td><td><code>decimal(18,2)</code>" in rendered
    assert "<code>destination.workspace_id</code>" in rendered
    assert "<code>records.record_id</code>" in rendered
    assert "<code>array&lt;string&gt;</code>" in rendered
    assert rendered.count("<tr>") == 9
    assert generator._metadata_type_cell("timestamp", column="_committed_at") == "<code>timestamp</code>"



def test_metadata_explorer_details_never_overlay_table_nodes() -> None:
    """Keep the diagram in its own scrollable region and the details panel below it."""
    from pathlib import Path

    root = Path(__file__).parents[2]
    script = (root / "docs/javascripts/metadata-explorer.js").read_text(encoding="utf-8")
    styles = (root / "docs/stylesheets/metadata-explorer.css").read_text(encoding="utf-8")
    assert 'class="metadata-explorer-viewport"' in script
    assert script.index('class="metadata-explorer-viewport"') < script.index('class="metadata-explorer-details"')
    assert '.metadata-explorer-layout{display:block' in styles
    assert '.metadata-explorer-viewport{max-width:100%;width:100%;overflow-x:auto' in styles
    assert '.metadata-explorer-details{position:static' in styles
    assert 'position:sticky' not in styles

def test_metadata_explorer_keeps_keys_readable_and_loads_canonical_details() -> None:
    """Selected nodes surface real cardinalities and reuse generated schema details."""
    from pathlib import Path

    root = Path(__file__).parents[2]
    js = (root / "docs/javascripts/metadata-explorer.js").read_text(encoding="utf-8")
    css = (root / "docs/stylesheets/metadata-explorer.css").read_text(encoding="utf-8")
    assert "cardinalityFrom" in js
    # The approved SVG replaces the former generated grid and floating labels.
    import xml.etree.ElementTree as ET

    diagram = root / "docs/assets/fabricops-metadata-approved.svg"
    svg_source = diagram.read_text(encoding="utf-8")
    svg = ET.fromstring(svg_source)
    links = svg.findall(".//{http://www.w3.org/2000/svg}a")
    assert len(links) == 15
    assert len({link.get("{http://www.w3.org/1999/xlink}href") for link in links}) == 15
    assert "metadata-explorer-approved-svg" in js
    assert "fabricops-metadata-approved.svg" in js
    table_titles = [link.find("{http://www.w3.org/2000/svg}title").text for link in links]
    assert {title.removeprefix("Open metadata documentation: ") for title in table_titles} == {
        name.removeprefix("METADATA_") for name in CANONICAL_METADATA_TABLES
    }
    assert ".metadata-explorer-approved-svg a.selected > rect" in css
    assert "const layoutOrder" not in js
    assert 'class: "metadata-explorer-cardinality"' not in js
    assert "white-space: normal" in css
    assert "overflow-wrap: anywhere" in css
    assert "DOMParser" in js and "fetch(url)" in js
    assert 'sectionDetails(implemented, "metadata-explorer-implemented-schema")' in js
    assert 'document.createElement("section")' in js
    assert "metadata-explorer-viewport" in js
    assert "metadata-explorer-details" in js
    assert "scrollIntoView" in js
    assert "data-reference-content" in js
    assert 'status && title === "ACTIVATED_PIPELINE"' not in js
    assert '["ACTIVATED_PIPELINE", "governance"' not in js
    assert "metadata-explorer-reference-label" in js
    assert '"metadata_pipeline_registry/"' in js
    assert "Proposed table; not yet implemented" not in js


def test_metadata_explorer_payload_matches_canonical_model(tmp_path, monkeypatch) -> None:
    """The on-page hover/relationship data is generated, never hand-authored."""
    import json
    import re

    landing = tmp_path / "metadata.md"
    monkeypatch.setattr(generator, "METADATA_REFERENCE_DIR", tmp_path / "metadata")
    monkeypatch.setattr(generator, "METADATA_REFERENCE_INDEX_PATH", landing)
    generator.generate_metadata_reference_pages()
    text = landing.read_text(encoding="utf-8")
    match = re.search(
        r'<script type="application/json" class="metadata-explorer-model">\s*(.*?)\s*</script>',
        text,
        re.DOTALL,
    )
    assert match is not None
    payload = json.loads(match.group(1))
    assert set(payload) == {name.removeprefix("METADATA_") for name in CANONICAL_METADATA_TABLES}
    public_names = generator.public_callable_names()
    for name, model in METADATA_TABLE_MODELS.items():
        entry = payload[name.removeprefix("METADATA_")]
        assert entry["purpose"] == model["purpose"]
        assert entry["grain"] == model["grain"]
        assert entry["primary_key"] == model["primary_key"]
        assert entry["write_entrypoints"]
        assert all(name in public_names for name in entry["write_entrypoints"])
        assert [
            (fk["local_field"], fk["referenced_table"], fk["referenced_field"])
            for fk in entry["foreign_keys"]
        ] == [
            (fk["local_field"], fk["referenced_table"], fk["referenced_field"])
            for fk in model["foreign_keys"]
        ]
    assert payload["DATA_CONTRACT"]["asset_identity_fields"] == ["asset_workspace_id", "table_id", "asset_type"]
    assert payload["DATA_CONTRACT"]["foreign_keys"] == []
    assert payload["DATA_CONTRACT"]["catalogue_reference_fields"] == [
        "asset_workspace_id", "table_id", "asset_type"
    ]
    assert payload["DATA_PROFILED"]["asset_identity_fields"] == ["asset_workspace_id", "table_id", "asset_type"]
    for table in ("DATA_PROFILED", "DATA_PROFILED_FREQUENCY", "DATA_ACCESS"):
        assert payload[table]["catalogue_reference_fields"] == ["asset_workspace_id", "table_id", "asset_type"]
    assert "catalogue_authoring_fields" not in payload["DATA_CONTRACT"]
    assert "catalogue_optional_fields" not in payload["GUARDRAIL_RESULTS"]
    assert payload["PIPELINE_RUN"]["asset_identity_fields"] == [
        "operations[].asset_workspace_id", "operations[].table_id", "operations[].asset_type"
    ]
    agreement_fk = payload["DATA_AGREEMENT"]["foreign_keys"]
    assert agreement_fk == []
    assert payload["DATA_OWNERSHIP"]["primary_key"] == ["asset_workspace_id", "table_id", "asset_type"]


def test_metadata_explorer_compact_details_and_hover_summary() -> None:
    """Ensure the explorer does not regress to oversized admonitions or key-only lists."""
    from pathlib import Path

    root = Path(__file__).parents[2]
    js = (root / "docs/javascripts/metadata-explorer.js").read_text(encoding="utf-8")
    css = (root / "docs/stylesheets/metadata-explorer.css").read_text(encoding="utf-8")
    assert "canonicalModels = JSON.parse" in js
    assert "metadata-explorer-model" in js
    assert "mouseenter" in js and "focus" in js and "showTooltip" in js
    assert "model.grain" in js and "model.purpose" in js
    assert "keyJoinRows" in js and "fk.referenced_field" in js
    assert "model.catalogue_reference_fields" in js
    assert "model.asset_identity_fields" in js
    assert "metadata-explorer-related-joins" in js
    assert "metadata-explorer-detail-quick" not in js
    assert "metadata-explorer-tooltip[hidden]" in css
    assert ".metadata-explorer-implemented-schema" in css
    assert "metadata-explorer-detail-facts" in css
    assert "font-size: 14px;" in css


def test_metadata_explorer_writer_and_schema_display() -> None:
    """Ensure table click focuses scan-first summary and shows the full schema."""
    from pathlib import Path

    root = Path(__file__).parents[2]
    js = (root / "docs/javascripts/metadata-explorer.js").read_text(encoding="utf-8")
    css = (root / "docs/stylesheets/metadata-explorer.css").read_text(encoding="utf-8")
    assert 'section.heading === "Column summary"' in js
    assert 'section.heading === "Implemented schema"' in js
    assert 'sectionDetails(summary, "metadata-explorer-column-summary")' in js
    assert 'sectionDetails(implemented, "metadata-explorer-implemented-schema")' in js
    assert js.index('content.appendChild(sectionDetails(summary,') < js.index('content.appendChild(sectionDetails(implemented,')
    assert 'detail.scrollIntoView({' in js
    assert 'detail.focus({ preventScroll: true })' in js
    assert 'select("DATA_AGREEMENT")' in js
    assert 'select(name, { focusDetails: true })' in js
    assert "model.write_entrypoints" in js
    assert "Written via" in js
    assert "Used in Workflow Template" not in js
    assert "metadata-explorer-summary" in js
    assert "metadata-explorer-detail-facts" in css
    assert ".metadata-explorer-implemented-schema" in css
    assert ".metadata-explorer-column-summary" in css
    assert ".metadata-explorer-reference-content" in css
    assert 'document.createElement("details")' not in js


def test_audited_metadata_writers_cover_all_tables() -> None:
    """Entry points are public and do not confuse read-only effective access with persistence."""
    from scripts.reference_docs_metadata import METADATA_EXPLORER_WRITE_ENTRYPOINTS

    assert set(METADATA_EXPLORER_WRITE_ENTRYPOINTS) == set(CANONICAL_METADATA_TABLES)
    assert all(METADATA_EXPLORER_WRITE_ENTRYPOINTS.values())
    assert set(METADATA_EXPLORER_WRITE_ENTRYPOINTS["METADATA_DATA_PROFILED"]) >= {
        "orchestrate_read", "orchestrate_write", "profile_table"
    }
    assert "finalize_pipeline" in METADATA_EXPLORER_WRITE_ENTRYPOINTS["METADATA_PIPELINE_RUN"]
    assert "widget_activate_data_contract" in METADATA_EXPLORER_WRITE_ENTRYPOINTS["METADATA_DATA_CONTRACT_ACTIVATION"]
    assert "finalize_pipeline" in METADATA_EXPLORER_WRITE_ENTRYPOINTS["METADATA_PIPELINE_REGISTRY"]
    assert "orchestrate_write" not in METADATA_EXPLORER_WRITE_ENTRYPOINTS["METADATA_PIPELINE_REGISTRY"]
    assert "orchestrate_read" not in METADATA_EXPLORER_WRITE_ENTRYPOINTS["METADATA_PIPELINE_REGISTRY"]
    assert "profile_table" not in METADATA_EXPLORER_WRITE_ENTRYPOINTS["METADATA_PIPELINE_REGISTRY"]
    assert "profile_table" in METADATA_EXPLORER_WRITE_ENTRYPOINTS["METADATA_DATA_PROFILED"]
    assert "scan_effective_access" not in METADATA_EXPLORER_WRITE_ENTRYPOINTS["METADATA_DATA_ACCESS"]
    assert set(METADATA_EXPLORER_WRITE_ENTRYPOINTS["METADATA_DATA_ACCESS"]) == {
        "scan_onelake_role_members"
    }


def test_metadata_explorer_full_text_and_prominent_navigation() -> None:
    """Full table descriptions remain readable and the architecture map is discoverable."""
    from pathlib import Path

    root = Path(__file__).parents[2]
    script = (root / "docs/javascripts/metadata-explorer.js").read_text(encoding="utf-8")
    styles = (root / "docs/stylesheets/metadata-explorer.css").read_text(encoding="utf-8")
    homepage = (root / "docs/index.md").read_text(encoding="utf-8")
    architecture = (root / "docs/architecture.md").read_text(encoding="utf-8")
    how_it_works = (root / "docs/how-fabricops-works.md").read_text(encoding="utf-8")

    assert 'description.textContent = model.purpose' in script
    assert 'escapeHtml(model.purpose || status || "")' in script
    assert 'brief(model.purpose' not in script
    assert 'One row represents' in script
    assert 'overflow-wrap: anywhere;' in styles
    assert 'width: min(430px' in styles
    assert 'class="fabricops-metadata-preview" href="reference/metadata/"' in homepage
    assert 'src="assets/fabricops-metadata-approved.svg"' in homepage
    assert 'class="fabricops-metadata-preview fabricops-metadata-preview--compact"' in architecture
    assert 'href="../reference/metadata/"' in architecture
    assert 'src="../assets/fabricops-metadata-approved.svg"' in architecture
    assert ".fabricops-metadata-preview__image" in styles
    assert architecture.index('class="fabricops-metadata-preview') > architecture.index(
        "## Governance ↔ Engineering cycle"
    )
    assert architecture.index('class="fabricops-metadata-preview') < architecture.index("## What's next")
    assert 'content="0; url=../architecture/"' in how_it_works


def test_metadata_table_summaries_remain_human_readable_and_detailed_notes_preserved() -> None:
    """Reader-facing summaries should be concise without losing technical reference detail."""
    from pathlib import Path

    root = Path(__file__).parents[2]
    for table_name, model in METADATA_TABLE_MODELS.items():
        purpose = model["purpose"]
        grain = model["grain"]
        assert len(purpose) <= 190, (table_name, purpose)
        assert len(grain) <= 125, (table_name, grain)
        assert "immutable frozen table definition" not in purpose.lower()
        page = (root / "docs/reference/metadata" / f"{table_name.lower()}.md").read_text(
            encoding="utf-8"
        )
        assert f"\n\n{purpose}\n\n## Writer functions" in page
        assert f"**Grain:** {grain}" in page
        notes = model.get("implementation_notes")
        if notes:
            assert f"**Implementation details:** {notes}" in page
        else:
            assert "**Implementation details:**" not in page


def test_generated_svg_preserves_layout_and_has_explicit_cardinality_for_all_relationships() -> None:
    """Show actual table-to-table relationships, not arrowheads or phantom self-links."""
    from pathlib import Path
    import xml.etree.ElementTree as ET

    root = Path(__file__).parents[2]
    svg = root / "docs/assets/fabricops-metadata-approved.svg"
    layout = root / "docs/assets/fabricops-metadata-layout.svg"
    generator_script = root / "scripts/generate_metadata_erd_svg.mjs"
    assert svg.is_file() and layout.is_file() and generator_script.is_file()
    svg_tree = ET.parse(svg)
    namespace = "{http://www.w3.org/2000/svg}"
    titles = [
        node.text
        for node in svg_tree.findall(f".//{namespace}a/{namespace}title")
    ]
    assert len(titles) == len(CANONICAL_METADATA_TABLES) == 15
    assert set(titles) == {
        f"Open metadata documentation: {name.removeprefix('METADATA_')}"
        for name in CANONICAL_METADATA_TABLES
    }

    for name in ("DATA_PROFILED", "DATA_PROFILED_FREQUENCY", "DATA_ACCESS", "GUARDRAIL_RESULTS"):
        box = next(node for node in svg_tree.findall(f".//{namespace}a")
                   if node.find(f"{namespace}title").text == f"Open metadata documentation: {name}")
        assert "table_id" in {node.text for node in box.findall(f"{namespace}text")}

    expected_key = "asset_workspace_id,table_id,asset_type"
    for name, role in (("DATA_CATALOGUE", "PK"), ("DATA_PROFILED", "FK"),
                       ("DATA_PROFILED_FREQUENCY", "FK"),
                       ("DATA_ACCESS", "FK")):
        box = next(node for node in svg_tree.findall(f".//{namespace}a")
                   if node.find(f"{namespace}title").text == f"Open metadata documentation: {name}")
        key = box.find(f"{namespace}g[@data-key-role='{role}']")
        assert key is not None and key.get("data-key-fields") == expected_key
        assert key.find(f"{namespace}path") is not None

    run = next(node for node in svg_tree.findall(f".//{namespace}a")
               if node.find(f"{namespace}title").text == "Open metadata documentation: PIPELINE_RUN")
    operation_key = run.find(f"{namespace}g[@data-key-role='FK']")
    assert operation_key is not None
    assert operation_key.get("data-key-fields") == "operations[].asset_workspace_id,operations[].table_id,operations[].asset_type"
    assert operation_key.find(f"{namespace}path") is not None
    assert operation_key.find(f"{namespace}text").text == "FK"
    assert "each operations[] entry" in operation_key.find(f"{namespace}title").text

    contract = next(node for node in svg_tree.findall(f".//{namespace}a")
                    if node.find(f"{namespace}title").text == "Open metadata documentation: DATA_CONTRACT")
    assert {"table_id", "asset_type"} <= {node.text for node in contract.findall(f"{namespace}text")}
    for role, fields in (("PK", "contract_id,contract_version"), ("FK", "asset_workspace_id,table_id,asset_type")):
        assert contract.find(f"{namespace}g[@data-key-role='{role}']").get("data-key-fields") == fields
    assert contract.find(f"{namespace}g[@data-key-role='REF']") is None

    connectors = svg_tree.findall(
        f".//{namespace}g[@id='metadata-er-relationships']/{namespace}g"
    )
    assert len(connectors) == 18
    actual = {
        (edge.get("data-from"), edge.get("data-to")): edge
        for edge in connectors
    }
    assert len(actual) == len(connectors)
    assert all(source != target for source, target in actual)
    assert all(edge.get("data-cardinality") in {"1-N", "N-1", "N-N", "0..1-N", "1-0..1", ""} for edge in connectors)
    assert all(edge.find(f"{namespace}path") is not None for edge in connectors)
    for omitted in (("PIPELINE_REGISTRY", "PIPELINE_RUN"), ("PIPELINE_RUN", "DATA_CONTRACT"),
                    ("PIPELINE_REGISTRY", "DATA_CONTRACT_ACTIVATION")):
        assert omitted not in actual
    assert actual[("DATA_CATALOGUE", "DATA_CONTRACT")].get("data-kind") == "physical"
    assert actual[("DATA_CATALOGUE", "DATA_CONTRACT")].get("data-cardinality") == "1-N"
    assert "must exist before draft creation" in actual[("DATA_CATALOGUE", "DATA_CONTRACT")].find(f"{namespace}title").text
    assert actual[("DATA_CATALOGUE", "PIPELINE_RUN")].get("data-kind") == "nested"
    assert actual[("DATA_CATALOGUE", "PIPELINE_RUN")].get("data-cardinality") == "N-N"
    for table in ("GUARDRAIL_RESULTS", "DATA_LINEAGE"):
        reference = actual[("DATA_CATALOGUE", table)]
        assert reference.get("data-kind") == "reference"
        assert reference.find(f"{namespace}path").get("stroke-dasharray") == "1 6"
        assert reference.find(f"{namespace}path").get("stroke") == "#7C3AED"
    assert actual[("DATA_CATALOGUE", "GUARDRAIL_RESULTS")].get("data-cardinality") == "1-N"
    assert actual[("DATA_CATALOGUE", "DATA_LINEAGE")].get("data-cardinality") == "1-N"
    assert actual[("DATA_CATALOGUE", "DATA_PROFILED_FREQUENCY")].get("data-cardinality") == "1-N"
    lineage_reference = actual[("DATA_CATALOGUE", "DATA_LINEAGE")].find(f"{namespace}title").text
    assert "source_asset_workspace_id + source_table_id + source_asset_type" in lineage_reference
    assert "target_asset_workspace_id + target_table_id + target_asset_type" in lineage_reference
    assert ("DATA_CONTRACT", "GUARDRAIL_RESULTS") in actual
    assert ("PIPELINE_RUN", "GUARDRAIL_RESULTS") in actual
    guardrail = next(node for node in svg_tree.findall(f".//{namespace}a")
                     if node.find(f"{namespace}title").text == "Open metadata documentation: GUARDRAIL_RESULTS")
    assert guardrail.find(f"{namespace}g[@data-key-role='FK']") is None
    assert guardrail.find(f"{namespace}g[@data-key-role='REF']").get("data-key-fields") == expected_key
    lineage = next(node for node in svg_tree.findall(f"{namespace}a")
                   if node.find(f"{namespace}title").text == "Open metadata documentation: DATA_LINEAGE")
    assert [group.get("data-key-fields") for group in lineage.findall(f"{namespace}g[@data-key-role='REF']")] == [
        "source_asset_workspace_id,source_table_id,source_asset_type",
        "target_asset_workspace_id,target_table_id,target_asset_type"]
    assert {"target_asset_workspace_id", "target_table_id", "target_asset_type"} <= {node.text for node in lineage.findall(f"{namespace}text")}
    for name, x in (("DATA_CATALOGUE", "425"), ("PIPELINE_RUN", "815"), ("GUARDRAIL_RESULTS", "1205")):
        box = next(node for node in svg_tree.findall(f".//{namespace}a")
                   if node.find(f"{namespace}title").text == f"Open metadata documentation: {name}")
        assert box.find(f"{namespace}rect").get("x") == x
    for table in ("DATA_PROFILED", "DATA_PROFILED_FREQUENCY", "DATA_ACCESS"):
        edge = actual[("DATA_CATALOGUE", table)]
        assert edge.get("data-kind") == "physical"
        assert edge.get("data-cardinality") == "1-N"

    assert actual[("DATA_AGREEMENT", "DATA_CONTRACT_ACTIVATION")].get("data-cardinality") == "1-N"
    assert actual[("DATA_CONTRACT_ACTIVATION", "DATA_CONTRACT")].get("data-cardinality") == "N-1"
    assert all(edge.get("data-cardinality") in {"1-N", "N-1", "N-N", "1-0..1"} for edge in connectors if edge.get("data-kind") == "physical")
    assert all("arrow" not in (edge.find(f"{namespace}title").text or "").lower() for edge in connectors)
    registry = next(a for a in svg_tree.findall(f".//{namespace}a")
                    if a.find(f"{namespace}title").text.endswith("PIPELINE_REGISTRY"))
    assert registry.get("transform") is None
    assert registry.find(f"{namespace}rect").get("y") == "653"
    boxes = {a.find(f"{namespace}title").text.removeprefix("Open metadata documentation: "):
        a.find(f"{namespace}rect") for a in svg_tree.findall(f".//{namespace}a")}
    expected_rows = [
        ["DATA_CONTRACT", "DATA_CONTRACT_ACTIVATION", "DATA_AGREEMENT", "DATA_STEWARD", "PIPELINE_ACTIVATION"],
        [None, "DATA_CATALOGUE", "PIPELINE_RUN", "GUARDRAIL_RESULTS", "PIPELINE_REGISTRY"],
        ["DATA_PROFILED", "DATA_PROFILED_FREQUENCY", "DATA_LINEAGE", "DATA_SAMPLE", "DATA_ACCESS"],
    ]
    for names in expected_rows:
        for column, name in enumerate(names):
            if name is not None:
                assert float(boxes[name].get("x")) == 35 + 390 * column
    assert boxes["PIPELINE_ACTIVATION"].get("x") == "1595"
    assert boxes["DATA_CONTRACT_ACTIVATION"].get("x") == "425"
    assert "Engineering deployment evidence" in svg.read_text(encoding="utf-8")
    # Keep design asset, generated output and canonical reference in sync.
    script = generator_script.read_text(encoding="utf-8")
    assert "renderMetadataSvg(layout, models)" in script
    assert "--check" in script
    assert "Missing FK connector" in script
    assert "Unexpected approved diagram table count" not in script


def test_generated_svg_check_ignores_windows_line_endings_but_detects_real_drift(tmp_path) -> None:
    """A Windows CRLF checkout must validate without concealing actual SVG differences."""
    import shutil
    import subprocess
    from pathlib import Path

    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to execute the SVG generator")

    source_root = Path(__file__).parents[2]
    paths = (
        "scripts/generate_metadata_erd_svg.mjs",
        "docs/assets/fabricops-metadata-layout.svg",
        "docs/assets/fabricops-metadata-approved.svg",
        "docs/reference/metadata.md",
    )
    for relative in paths:
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        raw = (source_root / relative).read_bytes().replace(b"\r\n", b"\n")
        target.write_bytes(raw.replace(b"\n", b"\r\n"))

    command = [node, str(tmp_path / paths[0]), "--check"]
    first = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True)
    assert first.returncode == 0, first.stdout + first.stderr

    target = tmp_path / "docs/assets/fabricops-metadata-approved.svg"
    corrupted = target.read_bytes().replace(b"DATA_AGREEMENT", b"DATA_AGREEMENX", 1)
    target.write_bytes(corrupted)
    second = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True)
    assert second.returncode != 0
    assert "diagram drift" in second.stderr


def test_metadata_relationship_reference_label_does_not_overlap_table_name() -> None:
    """Identity references are plain labels with enough room at all widths."""
    from pathlib import Path

    root = Path(__file__).parents[2]
    js = (root / "docs/javascripts/metadata-explorer.js").read_text(encoding="utf-8")
    css = (root / "docs/stylesheets/metadata-explorer.css").read_text(encoding="utf-8")

    assert "const referenceOnly = !edge[2];" in js
    assert "metadata-explorer-reference-label" in js
    assert "Application-enforced identity reference" in js
    assert "grid-template-columns: 94px minmax(140px, 195px)" in css
    assert "grid-template-columns: 94px minmax(0,1fr)" in css
    assert ".metadata-explorer-reference-label {" in css
    assert "justify-self: start;" in css
    assert "max-width: 100%;" in css


def test_metadata_explorer_navigation_matches_canonical_svg() -> None:
    """Removed tables and stale relationship counts must not disable the interactive SVG."""
    import re
    import xml.etree.ElementTree as ET
    from pathlib import Path

    root = Path(__file__).parents[2]
    js = (root / "docs/javascripts/metadata-explorer.js").read_text(encoding="utf-8")
    definitions = js.split("const definitions = [", 1)[1].split("\n  ];", 1)[0]
    names = re.findall(r'^    \["([A-Z_]+)"', definitions, re.MULTILINE)
    assert len(names) == len(set(names)) == len(CANONICAL_METADATA_TABLES)
    assert set(names) == {name.removeprefix("METADATA_") for name in CANONICAL_METADATA_TABLES}
    svg = ET.parse(root / "docs/assets/fabricops-metadata-approved.svg")
    edges = svg.findall(".//{http://www.w3.org/2000/svg}g[@class='metadata-er-relationship']")
    assert len(edges) == 18
    assert {edge.get("data-from") for edge in edges} | {edge.get("data-to") for edge in edges} <= set(names)
    assert 'Array.from(svg.querySelectorAll(".metadata-er-relationship")' in js
    assert "const links = [" not in js
    assert "Object.keys(buttons).length !== definitions.length" in js
    assert "ACTIVATION_STATE" not in js


def test_schema_html_describes_json_as_scalar_cells() -> None:
    """Catalogue JSON keeps its physical string type and logical field table."""
    from pathlib import Path

    page = Path("docs/reference/metadata/metadata_data_catalogue.md").read_text()
    assert '<table class="metadata-schema-table"><thead><tr>' in page
    assert (
        '<td><code>load_strategy_parameters_json</code></td>'
        '<td><code>string</code>'
    ) in page
    assert 'aria-label="Fields in load_strategy_parameters_json"' in page
    assert "| Column | Data type | Description |" not in page


def test_json_metadata_documents_all_logical_fields_and_valid_examples(tmp_path, monkeypatch) -> None:
    """All six physical strings expose canonical logical children and useful JSON."""
    import html
    import json
    import re

    from fabricops_kit.config.metadata_schemas import METADATA_JSON_COLUMNS, validate_metadata_value

    monkeypatch.setattr(generator, "METADATA_REFERENCE_DIR", tmp_path / "metadata")
    monkeypatch.setattr(generator, "METADATA_REFERENCE_INDEX_PATH", tmp_path / "metadata.md")
    generator.generate_metadata_reference_pages()
    schemas = metadata_table_schema_registry(logical=True)
    documented = set()

    def fields(kind, prefix=""):
        if hasattr(kind, "elementType"):
            yield from fields(kind.elementType, prefix)
        for field in getattr(kind, "fields", []):
            path = prefix + field.name
            label = generator._metadata_nested_struct(field.dataType.simpleString())
            yield path, label[0] if label else field.dataType.simpleString()
            yield from fields(field.dataType, path + ".")

    for table, columns in METADATA_JSON_COLUMNS.items():
        page = (tmp_path / "metadata" / f"{table.lower()}.md").read_text()
        assert "Native Spark struct" not in page
        assert "Native Read/Write" not in page
        assert "Native safe failure" not in page
        assert "explode(operations)" not in page
        for column in columns:
            assert f'<td><code>{column}</code></td><td><code>string</code>' in page
            nested = page.split(f'aria-label="Fields in {column}"', 1)[1].split("</details>", 1)[0]
            kind = next(field.dataType for field in schemas[table].fields if field.name == column)
            for path, label in fields(kind):
                assert f'<code>{html.escape(path)}</code></td><td><code>{html.escape(label)}</code>' in nested
            example_text = re.search(r'<code class="language-json">(.*?)</code>', nested, re.S).group(1)
            example = json.loads(html.unescape(example_text))
            assert example
            validate_metadata_value(example, kind, field=column)
            documented.add((table, column))
        assert page.count("Logical JSON schema:") == len(columns)
    assert len(documented) == 7


def test_json_metadata_logical_schema_follows_registry_changes(tmp_path, monkeypatch) -> None:
    """New deeper logical fields come from the registry, without generator edits."""
    from copy import deepcopy

    from fabricops_kit.config import metadata_schemas

    registry = metadata_schemas.metadata_table_schema_registry
    logical = deepcopy(registry(logical=True))
    operation = next(field.dataType.elementType for field in logical["METADATA_PIPELINE_RUN"].fields
        if field.name == "operations")
    destination = next(field.dataType for field in operation.fields if field.name == "destination")
    destination.fields.extend(metadata_schemas.build_metadata_schema("example", [
        ("verification", {"struct": [("checks", [("code", "string")])]})]).fields)
    monkeypatch.setattr(metadata_schemas, "metadata_table_schema_registry",
        lambda **kwargs: logical if kwargs.get("logical") else registry())
    monkeypatch.setattr(generator, "METADATA_REFERENCE_DIR", tmp_path / "metadata")
    monkeypatch.setattr(generator, "METADATA_REFERENCE_INDEX_PATH", tmp_path / "metadata.md")
    generator.generate_metadata_reference_pages()
    page = (tmp_path / "metadata" / "metadata_pipeline_run.md").read_text()
    assert '<code>destination.verification.checks.code</code></td><td><code>string</code>' in page
