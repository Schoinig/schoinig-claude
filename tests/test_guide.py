"""Tests for the text of the guide: it says only what is in effect."""

import json
from pathlib import Path

import pytest

import guide

REPO = Path(__file__).resolve().parent.parent
LEAN = json.loads((REPO / "fragments" / "lean.json").read_text())
ALL = {"mattpocock-skills", "git-guardrails", "project-status"}


def test_full_setup_shows_the_three_routes():
    text = guide.render(LEAN, ALL)
    for word in ("Small task", "Larger feature", "/wayfinder", guide.SKILL_NOTE):
        assert word in text


@pytest.mark.parametrize(
    ("key", "mine", "text"),
    [
        ("disableBundledSkills", False, "Built-in skills"),
        ("disableWorkflows", False, "Built-in workflows"),
        ("autoMemoryEnabled", True, "does not remember"),
    ],
)
def test_scalar_hint_follows_the_users_value(key, mine, text):
    assert text in guide.render(LEAN, ALL)
    assert text not in guide.render({**LEAN, key: mine}, ALL)


@pytest.mark.parametrize(
    ("tools", "text"),
    [
        (["EnterPlanMode"], "plan mode"),
        (["AskUserQuestion"], "selection dialog"),
        (["CronCreate", "ScheduleWakeup", "RemoteTrigger"], "schedule recurring"),
    ],
)
def test_deny_hint_follows_the_list(tools, text):
    deny = [t for t in LEAN["permissions"]["deny"] if t not in tools]
    assert text in guide.render(LEAN, ALL)
    assert text not in guide.render({**LEAN, "permissions": {"deny": deny}}, ALL)


def test_schedule_undo_names_exactly_the_denied_tools():
    text = guide.render({"permissions": {"deny": ["CronList", "CronCreate"]}}, set())
    assert "Undo: remove CronCreate, CronList from permissions.deny" in text


def test_without_mattpocock_no_routes_and_git_fully_blocked():
    text = guide.render(LEAN, {"git-guardrails"})
    assert (
        "/grill-with-docs" not in text and "mattpocock-skills:code-review" not in text
    )
    assert "Every git command" in text and "cannot push" not in text


def test_without_guardrails_no_push_hint():
    assert "cannot push" not in guide.render(LEAN, {"mattpocock-skills"})


@pytest.mark.parametrize(
    ("plugins", "guard_ready", "text"),
    [
        # disabled mattpocock-skills: guard.sh still finds its script
        ({"git-guardrails"}, True, "cannot push"),
        # synced only: active, but guard.sh does not find it
        ({"git-guardrails", "mattpocock-skills"}, False, "Every git command"),
    ],
)
def test_git_hint_follows_what_the_guard_finds(plugins, guard_ready, text):
    other = {"cannot push", "Every git command"} - {text}
    shown = guide.render({}, plugins, guard_ready=guard_ready)
    assert text in shown and other.pop() not in shown


@pytest.mark.parametrize(
    "permissions", [None, [], {"deny": None}, {"deny": "Bash"}, {"deny": [{}, []]}]
)
def test_odd_permissions_do_not_break(permissions):
    assert "plan mode" not in guide.render({"permissions": permissions}, ALL)


@pytest.mark.parametrize(
    ("status_line", "shown"),
    [
        ({"command": "/repo/fragments/statusline/statusline.sh"}, True),
        ({"command": "'/my repo/fragments/statusline/statusline.sh'"}, True),
        ({"command": "~/mine.sh"}, False),
        ({"command": None}, False),
        ("text", False),
        (None, False),
    ],
)
def test_status_line_only_if_it_is_ours(status_line, shown):
    text = guide.render({"statusLine": status_line}, {"project-status"})
    assert ("The status line shows" in text) is shown
    assert "project-status shows open tickets" in text


@pytest.mark.parametrize(
    ("settings", "shown"), [({"disableWorkflows": True}, True), ({}, False)]
)
def test_settings_path_only_with_a_settings_entry(settings, shown):
    text = guide.render(settings, {"git-guardrails"}, settings_path="/c/settings.json")
    assert ("Settings are in /c/settings.json." in text) is shown


def test_nothing_active():
    assert guide.render({}, set()).startswith("Nothing from this configuration")


def test_project_status_hint_names_the_kind_of_tickets_it_shows():
    text = guide.render({}, {"project-status"})

    assert ".scratch" not in text
    assert "local files" in text
    assert "GitHub or GitLab" in text
    assert "local files" in guide.BLOCK_DESCRIPTIONS["project-status"]


@pytest.mark.parametrize(
    ("deny", "shown"),
    [(["EnterPlanMode", "ExitPlanMode"], True), (["EnterPlanMode"], False)],
)
def test_plan_mode_hint_explains_shift_tab_without_the_dialog(deny, shown):
    text = guide.render({"permissions": {"deny": deny}}, set())

    assert "does not enter plan mode" in text
    assert ("Shift+Tab" in text) is shown
