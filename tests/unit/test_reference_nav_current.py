"""Navigation contract tests for the current public documentation structure."""

from pathlib import Path


ROOT = Path(__file__).parents[2]


def test_resources_reference_nav_matches_current_structure() -> None:
    """Verify download/use assets and reference docs remain clearly grouped."""
    mkdocs_text = (ROOT / "mkdocs.yml").read_text(encoding="utf-8")

    assert "  - Download FabricOps:" in mkdocs_text
    assert "      - Releases (Python package): releases/index.md" in mkdocs_text
    assert (
        "      - Notebook Templates: "
        "https://github.com/Voycepeh/FabricOps-Starter-Kit/tree/main/templates/notebooks"
        in mkdocs_text
    )
    assert (
        "      - Demo Assets: "
        "https://github.com/Voycepeh/FabricOps-Starter-Kit/tree/main/templates/DemoData"
        in mkdocs_text
    )
    assert "  - Reference Documentation:" in mkdocs_text
    assert "      - Function Reference: reference/index.md" in mkdocs_text
    assert "      - Data Quality Rules: reference/dq-rules/index.md" in mkdocs_text
    assert "      - Metadata Tables: reference/metadata.md" in mkdocs_text
    assert "      - Glossary: glossary.md" in mkdocs_text
    assert "      - Call Flow: function-call-graph.md" not in mkdocs_text
    assert "      - FabricOps Engineering: reference/engineering-cheat-sheet.md" not in mkdocs_text
    assert "      - Function Call Graph & Architecture Explorer: function-call-graph.md" in mkdocs_text
    assert "      - Functions:" not in mkdocs_text
    assert "Call Flow Dashboard: assets/public-function-call-flows-dashboard.html" not in mkdocs_text
    assert "api/reference/" not in mkdocs_text


def test_homepage_video_and_role_guides() -> None:
    """Keep the overview playable and both user journeys directly accessible."""
    home = (ROOT / "docs/index.md").read_text(encoding="utf-8")
    assert home.count("<video ") == 1
    assert "FabricOps_Overview_Video_web.mp4" in home
    for area, topics in {
        "engineering": (
            "engineering/pipeline-lifecycle.md", "engineering/read-write.md",
            "pipeline-builder.md", "metadata-dashboard-architecture.md",
        ),
        "governance": (
            "governance/data-contracts.md", "governance/guardrails.md",
            "governance/pipeline-oversight.md", "governance-dashboard.md",
        ),
    }.items():
        section = home.split(f'class="fo-topics fo-{area}"', 1)[1].split("</div>", 1)[0]
        for topic in topics:
            assert f"]({topic}" in section
            assert (ROOT / "docs" / topic).is_file()


def test_navigation_follows_user_journeys() -> None:
    """Keep canonical pages in their task area without duplicating navigation entries."""
    navigation = (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    engineering = navigation.split("  - Engineering:\n", 1)[1].split("  - Governance:\n", 1)[0]
    governance = navigation.split("  - Governance:\n", 1)[1].split("  - Architecture:", 1)[0]
    for section, paths in (
        (engineering, (
            "engineering.md", "engineering/pipeline-lifecycle.md", "pipeline-builder.md",
            "engineering/read-write.md", "reference/read-and-load-strategies.md",
            "reference/pyspark-transformation.md", "engineering/governance.md",
            "engineering/observability.md", "metadata-dashboard-architecture.md",
        )),
        (governance, (
            "governance.md", "governance/data-contracts.md", "governance/ai-authoring.md",
            "governance/guardrails.md", "reference/dq-rules/index.md",
            "reference/data-sensitivity-assessment.md", "reference/sensitive-data-treatments.md",
            "governance/pipeline-oversight.md", "governance-dashboard.md",
        )),
    ):
        positions = [section.index(f": {path}\n") for path in paths]
        assert positions == sorted(positions)
        for path in paths:
            assert navigation.count(f": {path}\n") == 1
            assert (ROOT / "docs" / path).is_file()


def test_homepage_exposes_supporting_documentation() -> None:
    home = (ROOT / "docs/index.md").read_text(encoding="utf-8")
    for path in (
        "engineering.md", "governance.md", "architecture.md",
        "reference/metadata.md", "reference/resources.md",
        "maintainer/public-api-architecture.md", "guided-demo.md", "releases/index.md",
    ):
        assert f"]({path})" in home
        assert (ROOT / "docs" / path).is_file()
