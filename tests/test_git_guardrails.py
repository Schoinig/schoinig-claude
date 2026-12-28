"""Tests for the git-guardrails wrapper: hook JSON in, exit code and message out."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WRAPPER = ROOT / "plugins" / "git-guardrails" / "hooks" / "guard.sh"
SKILL = Path("skills/misc/git-guardrails-claude-code/scripts/block-dangerous-git.sh")
# Pocock's block-dangerous-git.sh (mattpocock-skills 1.3.2), verbatim.
POCOCK_SCRIPT = r"""#!/bin/bash

INPUT=$(cat)
COMMAND=$(echo "$INPUT" | jq -r '.tool_input.command')

DANGEROUS_PATTERNS=(
  "git push"
  "git reset --hard"
  "git clean -fd"
  "git clean -f"
  "git branch -D"
  "git checkout \."
  "git restore \."
  "push --force"
  "reset --hard"
)

for pattern in "${DANGEROUS_PATTERNS[@]}"; do
  if echo "$COMMAND" | grep -qE "$pattern"; then
    echo "BLOCKED: '$COMMAND' matches dangerous pattern '$pattern'. The user has prevented you from doing this." >&2
    exit 2
  fi
done

exit 0
"""


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def install_pocock(config: Path, plugin_root: Path, record: dict, market: dict):
    """Fake an installed mattpocock-skills: plugin tree plus CLI records."""
    script = plugin_root / SKILL
    script.parent.mkdir(parents=True)
    script.write_text(POCOCK_SCRIPT, encoding="utf-8")
    write_json(
        config / "plugins" / "installed_plugins.json",
        {"version": 2, "plugins": record},
    )
    write_json(config / "plugins" / "known_marketplaces.json", market)


@pytest.fixture
def github_source(tmp_path):
    """Installed from a GitHub marketplace: installPath is the loaded copy."""
    config = tmp_path / "cfg"
    root = config / "plugins" / "cache" / "mattpocock" / "mattpocock-skills" / "1.3.2"
    entry = {"scope": "user", "installPath": str(root), "version": "1.3.2"}
    install_pocock(
        config,
        root,
        {"mattpocock-skills@mattpocock": [entry]},
        {"mattpocock": {"source": {"source": "github", "repo": "mattpocock/skills"}}},
    )
    return config


@pytest.fixture
def directory_source(tmp_path):
    """Installed from a directory marketplace: installPath is a stale cache."""
    config = tmp_path / "cfg"
    folder = tmp_path / "vetted"
    stale = config / "plugins" / "cache" / "vetted" / "mattpocock-skills" / "1.3.2"
    stale.mkdir(parents=True)
    entry = {
        "scope": "user",
        "installPath": str(stale),
        "entryDeclarations": {"strict": True, "relativeSource": "./plugin"},
    }
    install_pocock(
        config,
        folder / "plugin",
        {"mattpocock-skills@vetted": [{"scope": "project"}, entry]},
        {
            "vetted": {
                "source": {"source": "directory", "path": str(folder)},
                "installLocation": str(folder),
            }
        },
    )
    return config


def guard(config: Path, command: str, path: str | None = None):
    data = {"tool_name": "Bash", "tool_input": {"command": command}}
    extra = {"PATH": path} if path is not None else {}
    return subprocess.run(
        ["bash", str(WRAPPER)],
        env={**os.environ, "CLAUDE_CONFIG_DIR": str(config), **extra},
        input=json.dumps(data),
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    "command",
    [
        "git push",
        "git push --force origin main",
        "git reset --hard HEAD~1",
        "git clean -fd",
        "git branch -D old",
        "git checkout .",
        "git restore .",
    ],
)
def test_blocks_dangerous_git_command(github_source, command):
    result = guard(github_source, command)

    assert result.returncode == 2
    assert "BLOCKED" in result.stderr


@pytest.mark.parametrize(
    "command",
    [
        "git -C repo push origin main",
        "git -C '/my repo' push",
        'git -C "/my repo" push',
        r"git -C /my\ repo push",
        'git -C "$HOME"/repo push',
        "git -c user.name=x push",
        "git -c 'alias.x=a b' -C repo push",
        "git --git-dir=/r/.git --work-tree /r push",
        "git --no-pager push",
        "git -P reset --hard",
        "git -C repo branch -D old",
        "git -C repo clean -fd",
        "git -C repo checkout .",
        "git -C repo restore .",
        "cd x && /usr/bin/git -C repo push",
        "git status; git -C repo push",
        "git  push",
        "git \\\n  -C repo \\\n  push",
        '"git" push',
    ],
)
def test_blocks_dangerous_command_behind_global_options(github_source, command):
    result = guard(github_source, command)

    assert result.returncode == 2
    assert "BLOCKED" in result.stderr


@pytest.mark.parametrize(
    "command",
    [
        "git -C repo status",
        "git -C push status",
        "git -C repo commit -m 'push it'",
        "git -c push.default=current log",
        "git --no-pager log --oneline",
        "git -C repo checkout main",
        "git -C repo branch -d merged",
        "digit -C repo push",
    ],
)
def test_lets_free_command_behind_global_options_through(github_source, command):
    result = guard(github_source, command)

    assert result.returncode == 0
    assert result.stderr == ""


@pytest.mark.parametrize(
    "command",
    [
        "git commit -m x",
        "git merge main",
        "git rebase main",
        "git pull",
        "git cherry-pick abc",
        "git revert abc",
        "git am patch",
        "git status",
    ],
)
def test_lets_free_git_command_through(github_source, command):
    result = guard(github_source, command)

    assert result.returncode == 0
    assert result.stderr == ""


def test_lets_non_git_command_through(github_source):
    result = guard(github_source, "ls -la")

    assert result.returncode == 0
    assert result.stderr == ""


def test_finds_script_of_directory_marketplace_in_its_folder(directory_source):
    result = guard(directory_source, "git push")

    assert result.returncode == 2
    assert "BLOCKED" in result.stderr
    assert guard(directory_source, "git status").returncode == 0


@pytest.mark.parametrize(
    "command", ["git status", "cd x && git log", "git", "git;ls", '"git" status']
)
def test_blocks_every_git_command_when_script_is_missing(tmp_path, command):
    result = guard(tmp_path / "empty", command)

    assert result.returncode == 2
    assert "block-dangerous-git.sh" in result.stderr


@pytest.mark.parametrize("command", ["ls", "cat .gitignore", "echo legit"])
def test_lets_other_commands_through_when_script_is_missing(tmp_path, command):
    assert guard(tmp_path / "empty", command).returncode == 0


def test_blocks_git_when_plugin_tree_lacks_script(github_source):
    (github_source / "plugins" / "cache" / "mattpocock").rename(github_source / "moved")

    result = guard(github_source, "git status")

    assert result.returncode == 2
    assert "block-dangerous-git.sh" in result.stderr


def test_blocks_git_when_jq_is_missing(github_source, tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("cat", "grep", "head", "bash"):
        (bin_dir / tool).symlink_to(shutil.which(tool))

    result = guard(github_source, "git status", path=str(bin_dir))

    assert result.returncode == 2
    assert "jq" in result.stderr


REAL_CONFIG = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))


@pytest.mark.skipif(
    "mattpocock-skills@"
    not in (REAL_CONFIG / "plugins" / "installed_plugins.json").read_text()
    if (REAL_CONFIG / "plugins" / "installed_plugins.json").exists()
    else True,
    reason="mattpocock-skills not installed",
)
def test_finds_script_in_real_installation():
    """ADR 0005: the path resolves against the installed plugin (read only)."""
    result = guard(REAL_CONFIG, "git status")

    assert result.returncode == 0, result.stderr
