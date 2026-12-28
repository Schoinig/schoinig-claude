"""The skills act on lines the installer prints; both sides must match."""

import json
from pathlib import Path

import pytest

import guide

REPO = Path(__file__).resolve().parent.parent
SKILLS = REPO / "plugins" / "schoinig" / "skills"
MARKERS = [
    "everything up to date",
    "Offer: language",
    "Restart needed",
    "Note:",
    "First install:",
    "What this changes for you:",
    "Technical details:",
    "Language:",
]


@pytest.mark.parametrize("marker", MARKERS)
def test_markers_in_the_install_skill_exist_in_the_installer(marker):
    code = (REPO / "install.py").read_text() + (REPO / "guide.py").read_text()
    assert marker in (SKILLS / "install" / "SKILL.md").read_text()
    assert marker in code


def test_guide_skill_is_user_invoked():
    _, frontmatter, body = (SKILLS / "guide" / "SKILL.md").read_text().split("---", 2)
    assert "disable-model-invocation: true" in frontmatter
    assert "--guide" in body


def test_every_shared_building_block_has_a_description():
    fragments = {f.stem for f in (REPO / "fragments").glob("*.json")}
    plugins = {p.name for p in (REPO / "plugins").iterdir() if p.is_dir()}
    external = {
        entry["id"].split("@")[0]
        for entry in json.loads((REPO / "external.json").read_text())
    }

    assert set(guide.BLOCK_DESCRIPTIONS) == (fragments | plugins | external) - {
        "schoinig"
    }


def test_install_skill_asks_for_the_language_before_it_shows_the_plan():
    text = (SKILLS / "install" / "SKILL.md").read_text()

    assert "AskUserQuestion" in text
    assert text.index("**Language.**") < text.index("**Show the plan.**")
