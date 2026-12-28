"""Tests for fragments/statusline/statusline.sh: statusLine JSON in, one line out."""

import json
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = (
    Path(__file__).resolve().parent.parent
    / "fragments"
    / "statusline"
    / "statusline.sh"
)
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


def status(directory, run_from, **extra):
    data = {
        "cwd": str(directory),
        "workspace": {"current_dir": str(directory)},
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
    lines = result.stdout.splitlines()
    assert len(lines) == 1, result.stdout
    assert "null" not in lines[0]
    return lines[0]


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


def test_shows_context_tokens_and_cost(outside, elsewhere):
    line = status(outside, elsewhere)

    assert "8%" in line
    assert "15.5k/200k" in line
    assert "$0.01" in line


def test_shows_limits_when_present(outside, elsewhere):
    line = status(outside, elsewhere, rate_limits=LIMITS)

    assert "5h 24%" in line
    assert "7d 41%" in line


def test_shows_only_the_limits_that_are_present(outside, elsewhere):
    line = status(outside, elsewhere, rate_limits={"seven_day": LIMITS["seven_day"]})

    assert "5h" not in line
    assert "7d 41%" in line


def test_no_limits_without_rate_limits(outside, elsewhere):
    line = status(outside, elsewhere)

    assert "5h" not in line
    assert "7d" not in line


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

    assert "0/200k" in line
    assert "$0.00" in line


def test_outside_a_repo_shows_no_git_part(outside, elsewhere):
    line = status(outside, elsewhere)

    assert "+" not in line
    assert "?" not in line


def test_repo_shows_name_branch_and_counts(repo, elsewhere):
    # staged: a and c; unstaged: b and c (c counts in both); untracked: 3
    (repo / "a").write_text("2\n")
    (repo / "c").write_text("2\n")
    git(repo, "add", "a", "c")
    (repo / "b").write_text("2\n")
    (repo / "c").write_text("3\n")
    for name in ("x", "y", "z"):
        (repo / name).write_text("new\n")

    line = status(repo, elsewhere)

    assert "myrepo main +2 ~2 ?3" in line


def test_clean_repo_shows_zero_counts(repo, elsewhere):
    line = status(repo, elsewhere)

    assert "myrepo main +0 ~0 ?0" in line


def test_worktree_shows_the_main_repo_name(repo, tmp_path, elsewhere):
    tree = tmp_path / "feature-tree"
    git(repo, "worktree", "add", "-q", "-b", "feature", str(tree))

    line = status(tree, elsewhere)

    assert "myrepo feature +0 ~0 ?0" in line


def test_detached_head_shows_the_short_commit(repo, elsewhere):
    git(repo, "checkout", "-q", "--detach")

    line = status(repo, elsewhere)

    assert "myrepo main" not in line
    assert "myrepo @" in line


def test_tokens_just_below_a_million_round_to_1m(outside, elsewhere):
    line = status(
        outside,
        elsewhere,
        context_window={"total_input_tokens": 999990, "context_window_size": 1000000},
    )

    assert "1M/1M" in line


def test_no_token_part_without_context_window(outside, elsewhere):
    line = status(outside, elsewhere, context_window=None)

    assert line == "$0.01"


def test_shows_the_spend_limit_when_present(outside, elsewhere):
    line = status(
        outside, elsewhere, rate_limits={"spend_limit": {"used_percentage": 62.8}}
    )

    assert "spend 63%" in line
