"""Validate the shared presentation contract for Featured Solution pages."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

FEATURED_SOLUTION_PAGES = (
    ROOT / "docs/solutions/production-table-to-data-agent.md",
    ROOT / "docs/solutions/effective-data-access.md",
)

ABSORBED_SOLUTION_REDIRECTS = {
    ROOT / "docs/solutions/plug-and-play-data-pipelines.md": "../../engineering/#plug-and-play-pipelines-and-orchestration",
    ROOT / "docs/solutions/ai-assisted-data-contract-authoring.md": "../../governance/guardrails/#sensitive-data-discovery-classification-and-treatment",
    ROOT / "docs/solutions/business-rules-to-data-quality.md": "../../governance/guardrails/#business-rules-and-data-quality",
}

REQUIRED_HEADINGS = (
    "## The problem",
    "## The solution",
    "## How it works",
    "## Go deeper",
)


def test_featured_solution_pages_follow_shared_presentation_contract():
    """Ensure all end-user Featured Solution pages keep the shared visual template."""
    for page in FEATURED_SOLUTION_PAGES:
        text = page.read_text(encoding="utf-8")

        heading_positions = [text.index(heading) for heading in REQUIRED_HEADINGS]
        assert heading_positions == sorted(heading_positions), page

        assert any(
            f"fabricops-release-status--{status}" in text
            for status in ("preview", "live")
        ), page
        assert "{ .fabricops-solution-hero }" in text, page
        assert "??? example" not in text, page

        if "## Under the hood" in text and "## Example" in text:
            under_hood = text[text.index("## Under the hood") : text.index("## Example")]
            example = text[text.index("## Example") : text.index("## Go deeper")]
            assert "`"+"``mermaid" not in under_hood, page
            assert '??? info "' in under_hood, page
            assert '??? info "' in example, page
            assert "<details" not in under_hood, page
            assert "<details" not in example, page
            if page.name == "effective-data-access.md":
                # The consolidated inventory replaces the old SQL/effective-access
                # diagrams with the actual observation and persistence contract.
                assert "permission_details_json" in under_hood
                assert "UNVERIFIED" in under_hood
                assert "scan_onelake_role_members" in example
                assert "persist=True" in example
            else:
                assert ".svg){ .fabricops-solution-diagram }" in under_hood, page


def test_absorbed_solution_pages_redirect_to_canonical_capability_sections():
    """Keep old solution URLs working without restoring duplicate content."""
    for page, target in ABSORBED_SOLUTION_REDIRECTS.items():
        text = page.read_text(encoding="utf-8")

        assert f'content="0; url={target}"' in text, page
        assert f'href="{target}"' in text, page
        assert "# This page moved" in text, page
        assert "## The problem" not in text, page
