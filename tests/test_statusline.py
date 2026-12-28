"""Tests for statusline.sh (statusLine JSON in, one line out) and the mod that
draws the line below the mode line."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
MOD = REPO / "plugins" / "statusline"
SCRIPT = MOD / "statusline.sh"
GIT_ENV = {
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.invalid",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.invalid",
    "GIT_CONFIG_NOSYSTEM": "1",
}
LIMITS = {
    "five_hour": {"used_percentage": 23.5, "resets_at": 1738425600},
    "seven_day": {"used_percentage": 41.2, "resets_at": 1738857600},
}


def env(home):
    clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return {**clean, **GIT_ENV, "HOME": str(home)}


def git(cwd, *args):
    subprocess.run(
        ["git", *args], cwd=cwd, env=env(cwd), capture_output=True, check=True
    )


def raw_status(directory, run_from, **extra):
    """The script's output with its colours."""
    data = {
        "cwd": str(directory),
        "workspace": {"current_dir": str(directory)},
        "model": {"id": "claude-opus-5-6", "display_name": "Opus 5.6"},
        "cost": {"total_cost_usd": 0.01234},
        "context_window": {
            "total_input_tokens": 15500,
            "context_window_size": 200000,
            "used_percentage": 8,
            "current_usage": {"input_tokens": 8500},
        },
        **extra,
    }
    result = subprocess.run(
        [str(SCRIPT)],
        cwd=run_from,
        env=env(run_from),
        input=json.dumps(data),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert "null" not in result.stdout
    return result.stdout


def status(directory, run_from, **extra):
    """The line without colours."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", raw_status(directory, run_from, **extra))
    lines = text.splitlines()
    assert len(lines) == 1, text
    return lines[0]


@pytest.fixture(autouse=True)
def unknown_width(monkeypatch):
    """Without COLUMNS the parts just follow each other."""
    monkeypatch.delenv("COLUMNS", raising=False)


@pytest.fixture
def outside(tmp_path):
    d = tmp_path / "plain"
    d.mkdir()
    return d


@pytest.fixture
def elsewhere(tmp_path):
    d = tmp_path / "elsewhere"
    d.mkdir()
    return d


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "myrepo"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    for name in ("a", "b", "c"):
        (r / name).write_text("1\n")
    git(r, "add", "a", "b", "c")
    git(r, "commit", "-q", "-m", "init")
    return r


def test_starts_with_model_folder_and_cost(outside, elsewhere):
    line = status(outside, elsewhere)

    assert line.startswith("◆ Opus 5.6   📁 plain   $0.01   Context ")


def test_shows_context_as_bar_percent_and_tokens(outside, elsewhere):
    line = status(outside, elsewhere)

    assert line.endswith("   Context █░░░░░░░░░ 8% (15.5k/200k)")


def test_shows_limits_when_present(outside, elsewhere):
    line = status(outside, elsewhere, rate_limits=LIMITS)

    assert "5h ██░░░░░░░░ 24%" in line
    assert "Week ████░░░░░░ 41%" in line


def test_five_hour_limit_shows_its_reset_time_in_local_time(
    outside, elsewhere, monkeypatch
):
    monkeypatch.setenv("TZ", "UTC-2")

    line = status(outside, elsewhere, rate_limits=LIMITS)

    # 1738425600 is 16:00 UTC
    assert "24% ↻18:00" in line


def test_weekly_limit_shows_its_reset_date(outside, elsewhere, monkeypatch):
    monkeypatch.setenv("TZ", "UTC-2")

    line = status(outside, elsewhere, rate_limits=LIMITS)

    # 1738857600 is 16:00 UTC on 6 February
    assert "Week ████░░░░░░ 41% ↻6 Feb" in line


def test_unreadable_reset_time_only_drops_the_time(outside, elsewhere):
    limits = {"five_hour": {"used_percentage": 24, "resets_at": "soon"}}

    line = status(outside, elsewhere, rate_limits=limits)

    assert line.endswith("5h ██░░░░░░░░ 24%")


def test_shows_only_the_limits_that_are_present(outside, elsewhere):
    line = status(outside, elsewhere, rate_limits={"seven_day": LIMITS["seven_day"]})

    assert "5h" not in line
    assert "Week" in line


def test_no_limits_without_rate_limits(outside, elsewhere):
    line = status(outside, elsewhere)

    assert "5h" not in line
    assert "Week" not in line
    assert "Spend" not in line


def test_shows_the_spend_limit_when_present(outside, elsewhere):
    line = status(
        outside, elsewhere, rate_limits={"spend_limit": {"used_percentage": 62.8}}
    )

    assert "Spend ██████░░░░ 63%" in line


@pytest.mark.parametrize(
    ("percent", "colour"),
    [(49, "32"), (50, "33"), (80, "33"), (81, "31"), (130, "31")],
)
def test_gauge_colour_follows_the_level(outside, elsewhere, percent, colour):
    limits = {"seven_day": {"used_percentage": percent}}

    text = raw_status(outside, elsewhere, rate_limits=limits)

    bar = "█" * min(10, (percent + 5) // 10)
    assert f"Week \x1b[{colour}m{bar:░<10} {percent}%\x1b[0m" in text


def test_early_session_without_values_still_prints_a_line(outside, elsewhere):
    line = status(
        outside,
        elsewhere,
        cost={},
        context_window={
            "total_input_tokens": 0,
            "context_window_size": 200000,
            "used_percentage": None,
            "current_usage": None,
        },
    )

    assert "$0.00" in line
    assert line.endswith("Context ░░░░░░░░░░ 0% (0/200k)")


def test_outside_a_repo_shows_no_git_part(outside, elsewhere):
    line = status(outside, elsewhere)

    assert "⎇" not in line
    assert "clean" not in line


def test_repo_shows_name_branch_and_changes_in_words(repo, elsewhere):
    # staged: a and c; modified: b and c (c counts in both); new: 3
    (repo / "a").write_text("2\n")
    (repo / "c").write_text("2\n")
    git(repo, "add", "a", "c")
    (repo / "b").write_text("2\n")
    (repo / "c").write_text("3\n")
    for name in ("x", "y", "z"):
        (repo / name).write_text("new\n")

    line = status(repo, elsewhere)

    assert "📁 myrepo   ⎇ main   2 staged, 2 modified, 3 new   $" in line


def test_only_the_kinds_of_changes_that_exist_are_named(repo, elsewhere):
    (repo / "x").write_text("new\n")

    line = status(repo, elsewhere)

    assert "⎇ main   1 new   $" in line


def test_conflicts_are_named_as_such(repo, elsewhere):
    git(repo, "checkout", "-q", "-b", "other")
    (repo / "a").write_text("other\n")
    git(repo, "commit", "-q", "-am", "other")
    git(repo, "checkout", "-q", "main")
    (repo / "a").write_text("main\n")
    git(repo, "commit", "-q", "-am", "main")
    with pytest.raises(subprocess.CalledProcessError):
        git(repo, "merge", "-q", "other")

    line = status(repo, elsewhere)

    assert "⎇ main   1 conflicted   $" in line


def test_repo_without_changes_is_clean(repo, elsewhere):
    line = status(repo, elsewhere)

    assert "📁 myrepo   ⎇ main   clean   $" in line


def test_worktree_shows_the_main_repo_name(repo, tmp_path, elsewhere):
    tree = tmp_path / "feature-tree"
    git(repo, "worktree", "add", "-q", "-b", "feature", str(tree))

    line = status(tree, elsewhere)

    assert "📁 myrepo   ⎇ feature   clean" in line


def test_detached_head_shows_the_short_commit(repo, elsewhere):
    git(repo, "checkout", "-q", "--detach")

    line = status(repo, elsewhere)

    assert re.search(r"📁 myrepo   ⎇ @[0-9a-f]{7,}   clean", line)


def test_tokens_just_below_a_million_round_to_1m(outside, elsewhere):
    line = status(
        outside,
        elsewhere,
        context_window={
            "total_input_tokens": 999990,
            "context_window_size": 1000000,
            "used_percentage": 100,
        },
    )

    assert "(1M/1M)" in line


def test_ends_with_the_cost_without_anything_to_measure(outside, elsewhere):
    line = status(outside, elsewhere, context_window=None)

    assert line == "◆ Opus 5.6   📁 plain   $0.01"


def test_no_model_part_without_a_model(outside, elsewhere):
    line = status(outside, elsewhere, model=None)

    assert line.startswith("📁 plain")


def columns(text):
    """Terminal columns a text takes; the folder emoji is two wide."""
    return len(text) + text.count("📁")


@pytest.mark.parametrize("width", [130, 200])
def test_gauges_end_at_the_right_edge(outside, elsewhere, monkeypatch, width):
    monkeypatch.setenv("COLUMNS", str(width))

    line = status(outside, elsewhere, rate_limits=LIMITS)

    assert line.startswith("◆ Opus 5.6   📁 plain   $0.01    ")
    assert line.endswith("41% ↻6 Feb")
    # Claude Code needs four columns for its own spacing
    assert columns(line) == width - 4


def test_right_edge_does_not_depend_on_the_locale(outside, elsewhere, monkeypatch):
    monkeypatch.setenv("COLUMNS", "120")
    monkeypatch.setenv("LC_ALL", "C")

    assert columns(status(outside, elsewhere)) == 116


def test_gauges_move_to_the_next_line_when_the_window_is_too_narrow(
    outside, elsewhere, monkeypatch
):
    monkeypatch.setenv("COLUMNS", "60")

    text = raw_status(outside, elsewhere)

    first, second = text.splitlines()
    assert "$0.01" in first
    assert second.startswith("Context ")


@pytest.mark.cli
@pytest.mark.skipif(shutil.which("claude") is None, reason="needs `claude`")
@pytest.mark.parametrize("command", ["test", "validate"])
def test_mod_passes(command):
    result = subprocess.run(
        ["claude", "plugin", command, str(MOD)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
