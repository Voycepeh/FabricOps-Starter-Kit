"""Bundle the checkout's FabricOps source for browser assessments."""

import json
from pathlib import Path
from runpy import run_path
from zipfile import ZIP_DEFLATED, ZipFile


def on_post_build(config):
    """Package the current source alongside the generated site."""
    root = Path(__file__).resolve().parent.parent
    package = root / "src" / "fabricops_kit"
    output = Path(config.site_dir) / "assets" / "sensitivity-calculator.zip"
    output.parent.mkdir(parents=True, exist_ok=True)
    browser_source = root / "docs" / "_tools" / "sensitivity_calculator.py"
    defaults = run_path(str(browser_source))["default_policy_payload"]()
    skill_root = package / "data_contract" / "skills" / "sensitivity_assessment"
    output.with_name("sensitivity-assessment-skill.txt").write_text((skill_root / "SKILL.md").read_text(), encoding="utf-8")
    output.with_name("sensitivity-assessment-response.schema.json").write_text((skill_root / "response.schema.json").read_text(), encoding="utf-8")
    output.with_name("sensitivity-policy.json").write_text(json.dumps(defaults), encoding="utf-8")
    with ZipFile(output, "w", ZIP_DEFLATED) as bundle:
        for source in sorted(path for path in package.rglob("*") if path.suffix in {".py", ".md", ".json"}):
            bundle.write(source, source.relative_to(root).as_posix())
        bundle.write(root / "pyproject.toml", "pyproject.toml")
        bundle.write(browser_source, "sensitivity_calculator.py")
