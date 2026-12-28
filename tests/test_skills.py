"""The skills act on lines the installer prints; both sides must match."""

from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SKILLS = REPO / "plugins" / "schoinig" / "skills"
MARKERS = [
    "everything up to date",
    "Offer: language",
    "Restart needed",
    "Note:",
    "First install:",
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
