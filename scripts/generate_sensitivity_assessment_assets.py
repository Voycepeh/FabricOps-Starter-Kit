"""Synchronize portable sensitivity instructions and reviewed synthetic demo identities."""

from __future__ import annotations

import json
from pathlib import Path

from fabricops_kit.data_contract.shared import load_sensitivity_assessment_skill


ROOT = Path(__file__).resolve().parents[1]


def main():
    """Copy canonical instructions and bind unchanged teaching examples to their current pack."""
    skill = load_sensitivity_assessment_skill()
    assets = ROOT / "docs" / "assets"
    (assets / "sensitivity-assessment-skill.txt").write_text(skill["instructions"], encoding="utf-8")
    path = assets / "sensitivity-demo-assessments.json"
    content = path.read_text(encoding="utf-8")
    library = json.loads(content)
    if library["teaching_examples"] != skill["groups"]:
        raise ValueError("Teaching examples changed: review the synthetic demonstrations before synchronizing assets.")
    content = content.replace(library["canonical_skill_sha256"], skill["sha256"])
    content = content.replace('"canonical_skill_version": ' + str(library["canonical_skill_version"]),
        '"canonical_skill_version": ' + str(skill["version"]))
    path.write_text(content, encoding="utf-8")


if __name__ == "__main__":
    main()
