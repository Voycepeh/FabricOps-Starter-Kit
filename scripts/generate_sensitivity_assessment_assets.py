"""Synchronize portable sensitivity instructions and reviewed synthetic demo identities."""

from __future__ import annotations

import json
import runpy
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
    library = json.loads(content)
    handle_message = runpy.run_path(str(ROOT / "docs" / "_tools" / "sensitivity_calculator.py"))["handle_message"]
    for example in library["datasets"].values():
        # Only re-render the profile panel. Keep reviewed assessments and source data intact.
        result = json.loads(handle_message(json.dumps({
            "action": "demo_assessment", "profile": example["preview"]["profile"],
            "assessment": example["assessment"],
        })))
        example["rendered"]["profile_presentation"] = result["profile_presentation"]
    path.write_text(json.dumps(library, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
