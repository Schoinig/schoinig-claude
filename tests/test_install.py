"""Tests at the seam `install.py` run, against a throwaway HOME and config dir.

Every test runs the installer from a fixture source: a clone of a local bare
upstream that holds a copy of `install.py` and `fragments/`. A second clone,
`dev`, stands for the maintainer pushing new commits.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parent.parent
# Placeholders; the autouse fixture `source` sets both for every test.
INSTALL = Path("unset-install.py")
SOURCE = "unset-source"
# Set by the autouse fixture `fake_cli`; None runs the real `claude`.
FAKE_ENV: dict | None = None
FAKE_PATH = ""
GIT_ENV = {
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.invalid",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.invalid",
    "GIT_CONFIG_NOSYSTEM": "1",
}
CONFLICT_TEXT = (
    "Value kept. To let the building block take over: delete the key and run again."
)
LEAN_TOOLS = [
    "EnterPlanMode",
    "ExitPlanMode",
    "AskUserQuestion",
    "DesignSync",
    "NotebookEdit",
    "ReportFindings",
    "ScheduleWakeup",
    "CronCreate",
    "CronDelete",
    "CronList",
    "RemoteTrigger",
]


def git(cwd, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_ENV, HOME=str(cwd))
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def commit(repo, message, files):
    """Write {relative path: text} into `repo` and commit it."""
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)


def add_scripted_fragment(repo):
    """A fragment that names a script; the repo itself ships none."""
    settings = {"statusLine": {"type": "command", "command": "./statusline.sh"}}
    (repo / "fragments" / "statusline.json").write_text(json.dumps(settings))
    script = repo / "fragments" / "statusline" / "statusline.sh"
    script.parent.mkdir()
    script.write_text("#!/bin/sh\necho status\n")
    script.chmod(0o755)


@pytest.fixture(autouse=True)
def source(tmp_path, monkeypatch):
    repos = tmp_path / "repos"
    upstream = repos / "upstream.git"
    dev = repos / "dev"
    checkout = repos / "checkout"
    repos.mkdir()
    git(repos, "init", "-q", "--bare", "-b", "main", str(upstream))
    git(repos, "clone", "-q", str(upstream), str(dev))
    for script in ("install.py", "guide.py"):
        shutil.copy(REPO / script, dev / script)
    shutil.copytree(REPO / "fragments", dev / "fragments")
    add_scripted_fragment(dev)
    shutil.copytree(REPO / ".claude-plugin", dev / ".claude-plugin")
    git(dev, "add", "-A")
    git(dev, "commit", "-q", "-m", "Initial source")
    git(dev, "push", "-q", "origin", "main")
    git(repos, "clone", "-q", str(upstream), str(checkout))
    module = sys.modules[__name__]
    monkeypatch.setattr(module, "INSTALL", checkout / "install.py")
    monkeypatch.setattr(module, "SOURCE", str(checkout))
    return SimpleNamespace(upstream=upstream, dev=dev, checkout=checkout)


@pytest.fixture(autouse=True)
def fake_cli(tmp_path, monkeypatch):
    """Put the fake `claude` first on PATH for every run of the installer."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    claude = bin_dir / "claude"
    claude.write_text(
        f'#!/bin/sh\nexec "{sys.executable}" "{REPO / "tests" / "fake_claude.py"}" "$@"\n'
    )
    claude.chmod(0o755)
    state = tmp_path / "fake-claude"
    module = sys.modules[__name__]
    monkeypatch.setattr(module, "FAKE_ENV", {"FAKE_CLAUDE_DIR": str(state)})
    monkeypatch.setattr(module, "FAKE_PATH", str(bin_dir))
    return state


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    h.mkdir()
    return h


@pytest.fixture
def config(tmp_path):
    return tmp_path / "config"


def run(home, *args, config=None):
    env = {
        k: v
        for k, v in os.environ.items()
        if k != "CLAUDE_CONFIG_DIR" and not k.startswith("GIT_")
    }
    env["HOME"] = str(home)
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    if FAKE_ENV is not None:
        env.update(FAKE_ENV)
        env["PATH"] = FAKE_PATH + os.pathsep + env.get("PATH", "")
    if config is not None:
        env["CLAUDE_CONFIG_DIR"] = str(config)
    return subprocess.run(
        [sys.executable, str(INSTALL), *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def write_settings(config, data, mode=0o644):
    config.mkdir(parents=True, exist_ok=True)
    path = config / "settings.json"
    path.write_text(json.dumps(data))
    path.chmod(mode)
    return path


def read_settings(config):
    return json.loads((config / "settings.json").read_text())


def lean_manifest(config):
    manifest = json.loads((config / "schoinig-claude" / "manifest.json").read_text())
    return manifest["sources"][SOURCE]["blocks"]["lean"]


def statusline_script(checkout):
    return str(checkout / "fragments" / "statusline" / "statusline.sh")


def snapshot(root):
    return {
        str(p): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
        for p in sorted(root.rglob("*"))
    }


def checkout_state(checkout):
    """Working tree without `.git`, plus HEAD; fetch may change `.git`."""
    tree = {
        k: v
        for k, v in snapshot(checkout).items()
        if Path(k).relative_to(checkout).parts[0] != ".git"
    }
    return tree, git(checkout, "rev-parse", "HEAD")


def test_dry_run_shows_plan_and_changes_nothing(source, home, config):
    before = snapshot(home)
    checkout = checkout_state(source.checkout)

    result = run(home, "--dry-run", config=config)

    assert result.returncode == 0, result.stderr
    assert "to add:" in result.stdout
    assert "lean" in result.stdout
    assert "autoMemoryEnabled" in result.stdout
    assert "NotebookEdit" in result.stdout
    assert snapshot(home) == before
    assert checkout_state(source.checkout) == checkout
    assert not config.exists()


def test_yes_writes_lean_into_settings_and_manifest(source, home, config):
    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert read_settings(config) == {
        "permissions": {"deny": LEAN_TOOLS},
        "disableWorkflows": True,
        "disableBundledSkills": True,
        "autoMemoryEnabled": False,
        "statusLine": {
            "type": "command",
            "command": statusline_script(source.checkout),
        },
    }
    block = lean_manifest(config)
    assert block["scalars"] == [
        {"path": ["disableWorkflows"], "value": True},
        {"path": ["disableBundledSkills"], "value": True},
        {"path": ["autoMemoryEnabled"], "value": False},
    ]
    assert block["items"] == [
        {"path": ["permissions", "deny"], "value": tool} for tool in LEAN_TOOLS
    ]


def test_other_value_stays_and_is_reported_as_conflict(home, config):
    write_settings(config, {"autoMemoryEnabled": True})

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert read_settings(config)["autoMemoryEnabled"] is True
    assert "autoMemoryEnabled" in result.stdout
    assert CONFLICT_TEXT in result.stdout
    paths = [s["path"] for s in lean_manifest(config)["scalars"]]
    assert ["autoMemoryEnabled"] not in paths


def test_same_value_stays_with_the_user(home, config):
    write_settings(config, {"disableWorkflows": True})

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert read_settings(config)["disableWorkflows"] is True
    assert CONFLICT_TEXT not in result.stdout
    paths = [s["path"] for s in lean_manifest(config)["scalars"]]
    assert ["disableWorkflows"] not in paths


def test_list_gets_only_missing_entries(home, config):
    write_settings(config, {"permissions": {"deny": ["Bash(rm *)", "NotebookEdit"]}})

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    missing = [t for t in LEAN_TOOLS if t != "NotebookEdit"]
    assert read_settings(config)["permissions"]["deny"] == [
        "Bash(rm *)",
        "NotebookEdit",
        *missing,
    ]
    items = [i["value"] for i in lean_manifest(config)["items"]]
    assert items == missing


def test_second_run_says_alles_aktuell(home, config):
    run(home, "--yes", config=config)

    dry = run(home, "--dry-run", config=config)
    again = run(home, "--yes", config=config)

    assert dry.returncode == 0, dry.stderr
    assert "everything up to date" in dry.stdout
    assert "to add:" not in dry.stdout
    assert "everything up to date" in again.stdout


def test_plan_with_only_conflicts_counts_as_empty(home, config):
    write_settings(config, {"autoMemoryEnabled": True})
    run(home, "--yes", config=config)

    result = run(home, "--dry-run", config=config)

    assert CONFLICT_TEXT in result.stdout
    assert "everything up to date" in result.stdout


def test_write_keeps_mode_and_foreign_keys(home, config):
    path = write_settings(config, {"model": "opus", "env": {"A": "1"}}, mode=0o644)

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert path.stat().st_mode & 0o777 == 0o644
    settings = read_settings(config)
    assert list(settings)[:2] == ["model", "env"]
    assert settings["model"] == "opus"
    assert settings["env"] == {"A": "1"}
    # no temp file left behind
    assert {p.name for p in config.iterdir()} == {"settings.json", "schoinig-claude"}


def test_without_config_dir_uses_home_dot_claude(home):
    result = run(home, "--yes")

    assert result.returncode == 0, result.stderr
    assert read_settings(home / ".claude")["autoMemoryEnabled"] is False
    assert (home / ".claude" / "schoinig-claude" / "manifest.json").is_file()


def test_needs_exactly_one_mode(home, config):
    assert run(home, config=config).returncode != 0
    assert run(home, "--dry-run", "--yes", config=config).returncode != 0


def seed(config, settings, block, scalars=(), items=()):
    """Pretend an earlier run installed `block` and owns these entries."""
    seed_blocks(config, settings, {block: (scalars, items)})


def seed_blocks(config, settings, owned):
    """Like `seed`, for several blocks: {name: (scalars, items)}."""
    write_settings(config, settings)
    manifest = {
        "sources": {
            SOURCE: {
                "blocks": {
                    name: {"scalars": list(sc), "items": list(it)}
                    for name, (sc, it) in owned.items()
                }
            }
        }
    }
    path = config / "schoinig-claude" / "manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest))


def seed_after_lean(home, config, extra, block, scalars=(), items=()):
    """Install lean for real, then pretend `block` was installed too."""
    run(home, "--yes", config=config)
    write_settings(config, {**read_settings(config), **extra})
    path = config / "schoinig-claude" / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["sources"][SOURCE]["blocks"][block] = {
        "scalars": list(scalars),
        "items": list(items),
    }
    path.write_text(json.dumps(manifest))


def blocks(config):
    manifest = json.loads((config / "schoinig-claude" / "manifest.json").read_text())
    return manifest["sources"][SOURCE]["blocks"]


def test_dry_run_lists_removal_under_weg(home, config):
    seed(
        config,
        {"old": {"flag": True}},
        "old",
        scalars=[{"path": ["old", "flag"], "value": True}],
    )

    result = run(home, "--dry-run", config=config)

    assert result.returncode == 0, result.stderr
    assert "to remove:" in result.stdout
    assert "old: old.flag" in result.stdout
    assert "everything up to date" not in result.stdout
    assert read_settings(config) == {"old": {"flag": True}}


def test_deleted_block_loses_unchanged_scalar(home, config):
    seed(
        config,
        {"keep": 1, "old": {"flag": True}},
        "old",
        scalars=[{"path": ["old", "flag"], "value": True}],
    )

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    settings = read_settings(config)
    assert settings["keep"] == 1
    assert "old" not in settings
    assert "old" not in blocks(config)


def test_user_changed_scalar_stays_and_is_reported(home, config):
    seed(config, {"flag": False}, "old", scalars=[{"path": ["flag"], "value": True}])

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert read_settings(config)["flag"] is False
    assert "changed by the user:" in result.stdout
    assert "old: flag" in result.stdout
    assert "old" not in blocks(config)


def test_own_list_entries_go_foreign_stay(home, config):
    seed(
        config,
        {"x": {"list": ["mine", "theirs"]}},
        "old",
        items=[{"path": ["x", "list"], "value": "mine"}],
    )

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert read_settings(config)["x"] == {"list": ["theirs"]}


def test_emptied_objects_and_lists_are_cleaned_up(home, config):
    seed(
        config,
        {"x": {"list": ["mine"], "inner": {"flag": True}}, "empty": {}},
        "old",
        scalars=[{"path": ["x", "inner", "flag"], "value": True}],
        items=[{"path": ["x", "list"], "value": "mine"}],
    )

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    settings = read_settings(config)
    assert "x" not in settings
    # empty containers the block never touched stay
    assert settings["empty"] == {}


def test_changed_fragment_value_replaces_unchanged_old_value(home, config):
    seed(
        config,
        {"autoMemoryEnabled": True},
        "lean",
        scalars=[{"path": ["autoMemoryEnabled"], "value": True}],
    )

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert read_settings(config)["autoMemoryEnabled"] is False
    assert CONFLICT_TEXT not in result.stdout
    assert {"path": ["autoMemoryEnabled"], "value": False} in lean_manifest(config)[
        "scalars"
    ]


def test_entry_dropped_from_fragment_is_removed(home, config):
    seed(
        config,
        {"permissions": {"deny": ["OldTool", "Bash(rm *)"]}},
        "lean",
        items=[{"path": ["permissions", "deny"], "value": "OldTool"}],
    )

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    deny = read_settings(config)["permissions"]["deny"]
    assert "OldTool" not in deny
    assert "Bash(rm *)" in deny
    items = [i["value"] for i in lean_manifest(config)["items"]]
    assert "OldTool" not in items


def test_only_user_changed_entries_still_need_a_run(home, config):
    seed_after_lean(
        home,
        config,
        {"flag": False},
        "old",
        scalars=[{"path": ["flag"], "value": True}],
    )

    result = run(home, "--dry-run", config=config)

    assert "changed by the user:" in result.stdout
    assert "everything up to date" not in result.stdout


def test_missing_entry_is_listed_and_leaves_the_manifest(home, config):
    seed(config, {}, "old", scalars=[{"path": ["flag"], "value": True}])

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert "flag" not in read_settings(config)
    assert "old: flag (already gone)" in result.stdout
    assert "old" not in blocks(config)


@pytest.mark.parametrize("left", [["Bash(rm:*)"], []])
def test_list_entry_the_user_deleted_stays_deleted(home, config, left):
    run(home, "--yes", config=config)
    settings = read_settings(config)
    settings["permissions"]["deny"] = left
    write_settings(config, settings)

    result = run(home, "--yes", config=config)

    assert "everything up to date" in result.stdout
    assert read_settings(config)["permissions"]["deny"] == left


def test_new_fragment_entry_arrives_despite_a_deleted_one(source, home, config):
    run(home, "--yes", config=config)
    settings = read_settings(config)
    settings["permissions"]["deny"].remove("EnterPlanMode")
    write_settings(config, settings)
    lean = json.loads((source.dev / "fragments" / "lean.json").read_text())
    lean["permissions"]["deny"].append("NewTool")
    push_upstream(source, "Deny NewTool", {"fragments/lean.json": json.dumps(lean)})

    run(home, "--yes", config=config)

    deny = read_settings(config)["permissions"]["deny"]
    assert "NewTool" in deny and "EnterPlanMode" not in deny


def test_deleted_list_is_filled_again(home, config):
    run(home, "--yes", config=config)
    settings = read_settings(config)
    del settings["permissions"]
    write_settings(config, settings)

    run(home, "--yes", config=config)

    assert read_settings(config)["permissions"]["deny"] == LEAN_TOOLS


def test_entry_shared_with_a_removed_block_is_not_taken_as_deleted(home, config):
    deny = ["permissions", "deny"]
    seed_after_lean(
        home, config, {}, "old", items=[{"path": deny, "value": "NotebookEdit"}]
    )

    run(home, "--yes", config=config)

    assert "NotebookEdit" in read_settings(config)["permissions"]["deny"]


def test_entry_owned_by_two_removed_blocks_is_removed_once(home, config):
    scalar = {"path": ["model"], "value": "opus"}
    item = {"path": ["x", "list"], "value": "mine"}
    seed_blocks(
        config,
        {"model": "opus", "x": {"list": ["mine"]}},
        {"old": ([scalar], [item]), "older": ([scalar], [item])},
    )

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    settings = read_settings(config)
    assert "model" not in settings
    assert "x" not in settings
    assert "old" not in blocks(config)
    assert "older" not in blocks(config)


def test_removed_block_hands_entry_to_active_block(home, config):
    seed(
        config,
        {"permissions": {"deny": ["NotebookEdit"]}, "autoMemoryEnabled": False},
        "old",
        scalars=[{"path": ["autoMemoryEnabled"], "value": False}],
        items=[{"path": ["permissions", "deny"], "value": "NotebookEdit"}],
    )

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    settings = read_settings(config)
    assert settings["permissions"]["deny"].count("NotebookEdit") == 1
    assert settings["autoMemoryEnabled"] is False
    lean = lean_manifest(config)
    assert {"path": ["permissions", "deny"], "value": "NotebookEdit"} in lean["items"]
    assert {"path": ["autoMemoryEnabled"], "value": False} in lean["scalars"]
    assert "old" not in blocks(config)


def test_plan_with_only_removals_is_not_empty(home, config):
    seed_after_lean(
        home, config, {"flag": True}, "old", scalars=[{"path": ["flag"], "value": True}]
    )

    result = run(home, "--dry-run", config=config)

    assert "to remove:" in result.stdout
    assert "to add:" not in result.stdout
    assert "everything up to date" not in result.stdout


def test_block_with_nothing_left_still_leaves_the_manifest(home, config):
    seed_after_lean(
        home, config, {}, "old", scalars=[{"path": ["flag"], "value": True}]
    )

    dry = run(home, "--dry-run", config=config)
    result = run(home, "--yes", config=config)

    assert "everything up to date" not in dry.stdout
    assert "old" in dry.stdout
    assert result.returncode == 0, result.stderr
    assert "old" not in blocks(config)


EXTRA = {"fragments/extra.json": json.dumps({"extraFlag": True})}


def push_upstream(source, message, files):
    commit(source.dev, message, files)
    git(source.dev, "push", "-q", "origin", "main")


def test_dry_run_plans_from_upstream_and_lists_new_commits(source, home, config):
    push_upstream(source, "Add extra fragment", EXTRA)
    checkout = checkout_state(source.checkout)

    result = run(home, "--dry-run", config=config)

    assert result.returncode == 0, result.stderr
    assert "new commits:" in result.stdout
    assert "Add extra fragment" in result.stdout
    assert "extra: extraFlag = true" in result.stdout
    assert checkout_state(source.checkout) == checkout
    assert not config.exists()


def test_yes_fast_forwards_and_installs_upstream_state(source, home, config):
    push_upstream(source, "Add extra fragment", EXTRA)

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert git(source.checkout, "rev-parse", "HEAD") == git(
        source.dev, "rev-parse", "HEAD"
    )
    assert read_settings(config)["extraFlag"] is True
    assert "extra" in blocks(config)


def test_new_commit_without_settings_change_still_needs_a_run(source, home, config):
    run(home, "--yes", config=config)
    push_upstream(source, "Touch readme", {"README.md": "hi\n"})

    dry = run(home, "--dry-run", config=config)
    result = run(home, "--yes", config=config)

    assert "Touch readme" in dry.stdout
    assert "everything up to date" not in dry.stdout
    assert result.returncode == 0, result.stderr
    assert (source.checkout / "README.md").is_file()


@pytest.mark.parametrize("diverged", [False, True])
@pytest.mark.parametrize("mode", ["--dry-run", "--yes"])
def test_local_commits_stop_before_the_plan(source, home, config, mode, diverged):
    commit(source.checkout, "Local work", {"local.txt": "mine\n"})
    if diverged:
        push_upstream(source, "Add extra fragment", EXTRA)
    head = git(source.checkout, "rev-parse", "HEAD")

    result = run(home, mode, config=config)

    assert result.returncode != 0
    assert "cannot be fast-forwarded" in result.stderr
    assert str(source.checkout) in result.stderr
    assert "to add:" not in result.stdout
    assert git(source.checkout, "rev-parse", "HEAD") == head
    assert not config.exists()


def test_source_without_upstream_plans_from_the_checkout(source, home, config):
    git(source.checkout, "branch", "--unset-upstream")

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert "new commits" not in result.stdout
    assert read_settings(config)["autoMemoryEnabled"] is False


def test_failed_fetch_stops_and_changes_nothing(source, home, config):
    shutil.rmtree(source.upstream)

    result = run(home, "--dry-run", config=config)

    assert result.returncode != 0
    assert "fetch" in result.stderr
    assert str(source.checkout) in result.stderr
    assert not config.exists()


@pytest.mark.parametrize("mode", ["--dry-run", "--yes"])
def test_uncommitted_changes_stop_before_the_plan(source, home, config, mode):
    push_upstream(source, "Add extra fragment", EXTRA)
    (source.checkout / "fragments" / "mine.json").write_text('{"mineFlag": true}')
    head = git(source.checkout, "rev-parse", "HEAD")

    result = run(home, mode, config=config)

    assert result.returncode != 0
    assert "uncommitted changes" in result.stderr
    assert str(source.checkout) in result.stderr
    assert git(source.checkout, "rev-parse", "HEAD") == head
    assert not config.exists()


def test_yes_runs_the_pulled_installer(source, home, config):
    parse = "    args = parser.parse_args(argv)\n"
    code = (source.dev / "install.py").read_text()
    assert parse in code
    code = code.replace(parse, parse + '    print("new version of the installer")\n')
    push_upstream(source, "Change the installer", {"install.py": code})

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert "new version of the installer" in result.stdout
    assert read_settings(config)["autoMemoryEnabled"] is False


# --- Plugins over the plugin CLI -------------------------------------------

MATT = {"id": "mattpocock-skills@mattpocock", "source": "mattpocock/skills"}
MUTATING = {"add", "remove", "update", "install", "uninstall"}


def calls(fake_cli):
    log = fake_cli / "calls.jsonl"
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text().splitlines()]


def mutating_calls(fake_cli):
    return [c for c in calls(fake_cli) if MUTATING & set(c[1:3])]


def fake_state(fake_cli, **state):
    fake_cli.mkdir(parents=True, exist_ok=True)
    (fake_cli / "state.json").write_text(json.dumps(state))


def installed(fake_cli):
    return json.loads((fake_cli / "state.json").read_text())["installed"]


def plugin_files(*names):
    """Plugin folders plus their marketplace entries, as commit() files."""
    manifest = json.loads((REPO / ".claude-plugin" / "marketplace.json").read_text())
    manifest["plugins"] = [{"name": n, "source": f"./plugins/{n}"} for n in names]
    files = {".claude-plugin/marketplace.json": json.dumps(manifest)}
    for n in names:
        files[f"plugins/{n}/.claude-plugin/plugin.json"] = json.dumps(
            {"name": n, "version": "0.1.0"}
        )
    return files


def drop_plugin(source, name):
    shutil.rmtree(source.dev / "plugins" / name)
    git(source.dev, "add", "-A")
    git(source.dev, "commit", "-q", "-m", f"Drop {name}")
    git(source.dev, "push", "-q", "origin", "main")


def source_manifest(config):
    manifest = json.loads((config / "schoinig-claude" / "manifest.json").read_text())
    return manifest["sources"][SOURCE]


def test_own_plugin_is_installed_from_the_checkout(source, home, config, fake_cli):
    push_upstream(source, "Add demo", plugin_files("demo"))

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert mutating_calls(fake_cli) == [
        ["plugin", "marketplace", "add", SOURCE],
        ["plugin", "install", "demo@schoinig", "--scope", "user"],
    ]
    assert blocks(config)["demo"]["plugins"] == ["demo@schoinig"]
    assert source_manifest(config)["marketplaces"] == ["schoinig"]


def test_dry_run_plans_plugins_without_changing_them(source, home, config, fake_cli):
    push_upstream(source, "Add demo", plugin_files("demo"))

    result = run(home, "--dry-run", config=config)

    assert result.returncode == 0, result.stderr
    assert f"Marketplace schoinig: {SOURCE}" in result.stdout
    assert "demo: Plugin demo@schoinig" in result.stdout
    assert mutating_calls(fake_cli) == []
    assert not config.exists()


def test_settings_written_by_the_cli_survive_the_merge(source, home, config):
    push_upstream(source, "Add demo", plugin_files("demo"))

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    settings = read_settings(config)
    assert settings["enabledPlugins"] == {"demo@schoinig": True}
    assert "schoinig" in settings["extraKnownMarketplaces"]
    assert settings["autoMemoryEnabled"] is False


def test_deleted_plugin_folder_is_uninstalled(source, home, config, fake_cli):
    push_upstream(source, "Add demo", plugin_files("demo", "keep"))
    run(home, "--yes", config=config)
    drop_plugin(source, "demo")

    dry = run(home, "--dry-run", config=config)
    result = run(home, "--yes", config=config)

    assert "to remove:" in dry.stdout
    assert "demo: Plugin demo@schoinig" in dry.stdout
    assert result.returncode == 0, result.stderr
    assert ["plugin", "uninstall", "demo@schoinig", "--scope", "user"] in calls(
        fake_cli
    )
    assert installed(fake_cli) == ["keep@schoinig"]
    assert "demo" not in blocks(config)


def test_marketplace_schoinig_is_never_removed(source, home, config, fake_cli):
    push_upstream(source, "Add demo", plugin_files("demo"))
    run(home, "--yes", config=config)
    drop_plugin(source, "demo")

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert not [c for c in calls(fake_cli) if c[1:3] == ["marketplace", "remove"]]


def test_bootstrap_plugin_is_never_installed_or_removed(source, home, config, fake_cli):
    fake_state(
        fake_cli,
        marketplaces={"schoinig": SOURCE},
        installed=["schoinig@schoinig"],
    )
    push_upstream(source, "Add bootstrap", plugin_files("schoinig"))
    run(home, "--yes", config=config)
    drop_plugin(source, "schoinig")

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert mutating_calls(fake_cli) == []
    assert "schoinig" not in blocks(config)
    assert installed(fake_cli) == ["schoinig@schoinig"]


def test_plugin_installed_by_the_user_stays_with_the_user(
    source, home, config, fake_cli
):
    fake_state(fake_cli, marketplaces={"schoinig": SOURCE}, installed=["demo@schoinig"])
    push_upstream(source, "Add demo", plugin_files("demo"))
    run(home, "--yes", config=config)
    assert "plugins" not in blocks(config).get("demo", {})
    drop_plugin(source, "demo")

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert mutating_calls(fake_cli) == []
    assert installed(fake_cli) == ["demo@schoinig"]


def test_external_plugin_is_installed_then_updated_on_every_run(
    source, home, config, fake_cli
):
    fake_state(fake_cli, remotes={"mattpocock/skills": "mattpocock"})
    push_upstream(source, "Add external", {"external.json": json.dumps([MATT])})

    first = run(home, "--yes", config=config)
    dry = run(home, "--dry-run", config=config)
    before = len(calls(fake_cli))
    again = run(home, "--yes", config=config)

    assert first.returncode == 0, first.stderr
    assert ["plugin", "marketplace", "add", "mattpocock/skills"] in calls(fake_cli)
    assert installed(fake_cli) == [MATT["id"]]
    assert blocks(config)["mattpocock-skills"]["plugins"] == [MATT["id"]]
    assert "third-party plugin updates:" in dry.stdout
    assert "mattpocock-skills@mattpocock" in dry.stdout
    assert "everything up to date" not in dry.stdout
    assert again.returncode == 0, again.stderr
    assert [c for c in calls(fake_cli)[before:] if MUTATING & set(c[1:3])] == [
        ["plugin", "marketplace", "update", "mattpocock"],
        ["plugin", "update", MATT["id"]],
    ]


def test_dropped_external_plugin_goes_with_its_marketplace(
    source, home, config, fake_cli
):
    fake_state(fake_cli, remotes={"mattpocock/skills": "mattpocock"})
    push_upstream(source, "Add external", {"external.json": json.dumps([MATT])})
    run(home, "--yes", config=config)
    push_upstream(source, "Drop external", {"external.json": "[]"})

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert installed(fake_cli) == []
    assert ["plugin", "marketplace", "remove", "mattpocock"] in calls(fake_cli)
    assert "mattpocock-skills" not in blocks(config)
    assert source_manifest(config)["marketplaces"] == []


def test_failed_install_stops_and_keeps_what_succeeded(source, home, config, fake_cli):
    fake_state(fake_cli, fail=["beta@schoinig"])
    push_upstream(source, "Add plugins", plugin_files("alpha", "beta"))

    result = run(home, "--yes", config=config)

    assert result.returncode != 0
    assert "beta@schoinig" in result.stderr
    assert blocks(config)["alpha"]["plugins"] == ["alpha@schoinig"]
    assert "beta" not in blocks(config)
    assert not (config / "settings.json").exists() or "autoMemoryEnabled" not in (
        read_settings(config)
    )
    assert source_manifest(config)["marketplaces"] == ["schoinig"]


def test_failed_update_warns_and_the_run_goes_on(source, home, config, fake_cli):
    fake_state(fake_cli, remotes={"mattpocock/skills": "mattpocock"})
    push_upstream(source, "Add external", {"external.json": json.dumps([MATT])})
    run(home, "--yes", config=config)
    state = json.loads((fake_cli / "state.json").read_text())
    state["fail"] = [MATT["id"]]
    (fake_cli / "state.json").write_text(json.dumps(state))
    push_upstream(source, "Add extra fragment", EXTRA)

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert f"Warning: claude plugin update {MATT['id']}" in result.stderr
    assert read_settings(config)["extraFlag"] is True


def test_marketplace_with_plugins_of_the_user_stays(source, home, config, fake_cli):
    fake_state(fake_cli, remotes={"mattpocock/skills": "mattpocock"})
    push_upstream(source, "Add external", {"external.json": json.dumps([MATT])})
    run(home, "--yes", config=config)
    state = json.loads((fake_cli / "state.json").read_text())
    state["installed"].append("other@mattpocock")
    (fake_cli / "state.json").write_text(json.dumps(state))
    push_upstream(source, "Drop external", {"external.json": "[]"})

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert installed(fake_cli) == ["other@mattpocock"]
    assert not [c for c in calls(fake_cli) if c[1:3] == ["marketplace", "remove"]]


def test_repo_lists_mattpocock_skills_without_pin():
    assert json.loads((REPO / "external.json").read_text()) == [MATT]


@pytest.mark.cli
@pytest.mark.skipif(shutil.which("claude") is None, reason="needs `claude`")
def test_yes_run_against_the_real_cli(source, home, config, tmp_path, monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "FAKE_ENV", None)
    other = tmp_path / "other-market"
    other.mkdir()
    git(other, "init", "-q")
    commit(
        other,
        "Other marketplace",
        {
            ".claude-plugin/marketplace.json": json.dumps(
                {
                    "name": "othermkt",
                    "owner": {"name": "test"},
                    "plugins": [{"name": "ext", "source": "./ext"}],
                }
            ),
            "ext/.claude-plugin/plugin.json": json.dumps({"name": "ext"}),
        },
    )
    external = [{"id": "ext@othermkt", "source": str(other)}]
    files = {**plugin_files("demo"), "external.json": json.dumps(external)}
    push_upstream(source, "Add plugins", files)

    def cli_plugins():
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}
        env.update(HOME=str(home), CLAUDE_CONFIG_DIR=str(config))
        out = subprocess.run(
            ["claude", "plugin", "list", "--json"],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        return {p["id"] for p in json.loads(out) if not p["id"].endswith("@builtin")}

    first = run(home, "--yes", config=config)
    assert first.returncode == 0, first.stderr + first.stdout
    assert cli_plugins() == {"demo@schoinig", "ext@othermkt"}

    again = run(home, "--yes", config=config)
    assert again.returncode == 0, again.stderr + again.stdout
    assert "third-party plugin updates:" in again.stdout

    drop_plugin(source, "demo")
    push_upstream(source, "Drop external", {"external.json": "[]"})
    last = run(home, "--yes", config=config)
    assert last.returncode == 0, last.stderr + last.stdout
    assert cli_plugins() == set()
    settings = read_settings(config)
    assert "othermkt" not in settings.get("extraKnownMarketplaces", {})
    assert settings["autoMemoryEnabled"] is False


LANGUAGE_OFFER = "Offer: language is not set"
RELOAD = "/reload-plugins"
RESTART = "Restart needed"


def test_first_run_offers_language(home, config):
    result = run(home, "--dry-run", config=config)

    assert result.returncode == 0, result.stderr
    assert LANGUAGE_OFFER in result.stdout
    assert "--language" in result.stdout


def test_no_language_offer_after_the_first_run(home, config):
    run(home, "--yes", config=config)

    result = run(home, "--dry-run", config=config)

    assert LANGUAGE_OFFER not in result.stdout
    assert "everything up to date" in result.stdout


def test_no_language_offer_when_language_is_set(home, config):
    write_settings(config, {"language": "english"})

    result = run(home, "--dry-run", config=config)

    assert LANGUAGE_OFFER not in result.stdout


def test_no_language_offer_when_a_fragment_sets_it(source, home, config):
    push_upstream(
        source, "Add personal", {"fragments/personal.json": '{"language": "german"}'}
    )

    result = run(home, "--dry-run", config=config)

    assert LANGUAGE_OFFER not in result.stdout


def test_language_offer_alone_is_not_alles_aktuell(source, home, config):
    (source.dev / "fragments" / "lean.json").unlink()
    git(source.dev, "commit", "-q", "-am", "Drop lean")
    git(source.dev, "push", "-q", "origin", "main")

    result = run(home, "--dry-run", config=config)

    assert LANGUAGE_OFFER in result.stdout
    assert "everything up to date" not in result.stdout


def test_yes_with_language_sets_it_for_the_user(home, config):
    result = run(home, "--yes", "--language", "german", config=config)

    assert result.returncode == 0, result.stderr
    assert read_settings(config)["language"] == "german"
    paths = [s["path"] for s in lean_manifest(config)["scalars"]]
    assert ["language"] not in paths
    owned = [
        e["path"]
        for block in source_manifest(config)["blocks"].values()
        for e in block["scalars"] + block["items"]
    ]
    assert ["language"] not in owned
    assert RESTART in result.stdout


def test_yes_with_language_confirms_it(home, config):
    result = run(home, "--yes", "--language", "german", config=config)

    assert 'Language: set to "german"' in result.stdout


def test_language_flag_replaces_a_set_language(home, config):
    write_settings(config, {"language": "english"})

    result = run(home, "--yes", "--language", "german", config=config)

    assert result.returncode == 0, result.stderr
    assert read_settings(config)["language"] == "german"
    assert RESTART in result.stdout


def test_language_flag_with_the_same_language_changes_nothing(home, config):
    write_settings(config, {"language": "german"})

    result = run(home, "--yes", "--language", "german", config=config)

    assert 'Language: already "german"' in result.stdout
    assert RESTART not in result.stdout


def test_language_flag_needs_yes(home, config):
    result = run(home, "--dry-run", "--language", "german", config=config)

    assert result.returncode != 0
    assert not config.exists()


def test_report_says_reload_plugins_without_restart_keys(home, config):
    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert RELOAD in result.stdout
    assert RESTART not in result.stdout


@pytest.mark.parametrize(
    "fragment",
    [
        {"model": "opus"},
        {"effortLevel": "high"},
        {"env": {"CLAUDE_CODE_SUBAGENT_MODEL": "sonnet"}},
        {"language": "german"},
    ],
)
def test_report_asks_for_restart_when_a_restart_key_changes(
    source, home, config, fragment
):
    push_upstream(
        source, "Add personal", {"fragments/personal.json": json.dumps(fragment)}
    )

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert RESTART in result.stdout
    assert "any other open session" in result.stdout
    assert next(iter(fragment)) in result.stdout.split(RESTART, 1)[1]


def test_report_asks_for_restart_when_a_restart_key_is_removed(source, home, config):
    push_upstream(source, "Add personal", {"fragments/personal.json": '{"model": "x"}'})
    run(home, "--yes", config=config)
    (source.dev / "fragments" / "personal.json").unlink()
    git(source.dev, "commit", "-q", "-am", "Drop personal")
    git(source.dev, "push", "-q", "origin", "main")

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert "model" not in read_settings(config)
    assert RESTART in result.stdout


def test_report_says_nothing_to_reload_when_nothing_changed(home, config):
    run(home, "--yes", config=config)

    result = run(home, "--yes", config=config)

    assert "everything up to date" in result.stdout
    assert RELOAD not in result.stdout
    assert RESTART not in result.stdout


def test_language_flag_leaves_a_fragment_language_alone(source, home, config):
    push_upstream(
        source, "Add personal", {"fragments/personal.json": '{"language": "german"}'}
    )

    result = run(home, "--yes", "--language", "english", config=config)

    assert result.returncode == 0, result.stderr
    assert read_settings(config)["language"] == "german"
    assert {"path": ["language"], "value": "german"} in blocks(config)["personal"][
        "scalars"
    ]
    assert "language" in result.stderr


# --- The plan explains itself ------------------------------------------------

SUMMARY = "What this changes for you:"
DETAILS = "Technical details:"


def test_plan_explains_new_building_blocks_before_the_details(home, config):
    result = run(home, "--dry-run", config=config)

    summary, details = result.stdout.split(DETAILS)
    assert summary.startswith(SUMMARY)
    assert "- lean: " in summary
    assert "permissions.deny" not in summary
    assert "/schoinig:guide" in summary
    assert "to add:" in details


def test_plan_without_new_building_blocks_has_no_explanation(source, home, config):
    run(home, "--yes", config=config)
    push_upstream(
        source, "Extend lean", {"fragments/lean.json": '{"disableWorkflows": true}'}
    )

    result = run(home, "--dry-run", config=config)

    assert result.returncode == 0, result.stderr
    assert "new commits:" in result.stdout
    assert SUMMARY not in result.stdout
    assert DETAILS not in result.stdout


def test_building_block_without_a_description_is_named_in_the_explanation(
    source, home, config
):
    push_upstream(source, "Add extra", {"fragments/extra.json": '{"model": "x"}'})

    result = run(home, "--dry-run", config=config)

    summary, details = result.stdout.split(DETAILS)
    assert "- Also new, see the technical details: extra\n" in summary
    assert "extra: model" in details


def test_plan_puts_the_entries_of_one_list_on_one_line(source, home, config):
    push_upstream(
        source,
        "Add extra",
        {"fragments/extra.json": '{"permissions": {"ask": ["A", "B", "C"]}}'},
    )

    added = run(home, "--dry-run", config=config)
    run(home, "--yes", config=config)
    (source.dev / "fragments" / "extra.json").unlink()
    git(source.dev, "commit", "-q", "-am", "Drop extra")
    git(source.dev, "push", "-q", "origin", "main")
    removed = run(home, "--dry-run", config=config)

    assert '    extra: permissions.ask += "A", "B", "C"\n' in added.stdout
    assert '    extra: permissions.ask -= "A", "B", "C"\n' in removed.stdout


# --- A second source --------------------------------------------------------

PERSONAL_MARKET = {"name": "personal-mkt", "owner": {"name": "test"}, "plugins": []}


@pytest.fixture
def personal(tmp_path):
    """A second source like the personal layer: no install.py of its own."""
    repos = tmp_path / "personal-repos"
    upstream = repos / "upstream.git"
    dev = repos / "dev"
    checkout = repos / "checkout"
    repos.mkdir()
    git(repos, "init", "-q", "--bare", "-b", "main", str(upstream))
    git(repos, "clone", "-q", str(upstream), str(dev))
    commit(
        dev,
        "Initial personal source",
        {
            "fragments/personal.json": json.dumps({"personalFlag": True}),
            ".claude-plugin/marketplace.json": json.dumps(PERSONAL_MARKET),
        },
    )
    git(dev, "push", "-q", "origin", "main")
    git(repos, "clone", "-q", str(upstream), str(checkout))
    return SimpleNamespace(upstream=upstream, dev=dev, checkout=checkout)


def push_personal(personal, message, files):
    commit(personal.dev, message, files)
    git(personal.dev, "push", "-q", "origin", "main")


def manifest_sources(config):
    manifest = json.loads((config / "schoinig-claude" / "manifest.json").read_text())
    return manifest["sources"]


def test_second_source_fragment_is_installed(home, config, personal):
    result = run(home, "--yes", "--source", str(personal.checkout), config=config)

    assert result.returncode == 0, result.stderr
    settings = read_settings(config)
    assert settings["personalFlag"] is True
    assert settings["autoMemoryEnabled"] is False
    owned = manifest_sources(config)[str(personal.checkout)]["blocks"]
    assert owned["personal"]["scalars"] == [{"path": ["personalFlag"], "value": True}]


def test_later_runs_read_the_second_source_from_the_manifest(home, config, personal):
    run(home, "--yes", "--source", str(personal.checkout), config=config)
    push_personal(
        personal, "Add more", {"fragments/more.json": json.dumps({"moreFlag": 1})}
    )

    dry = run(home, "--dry-run", config=config)
    result = run(home, "--yes", config=config)

    assert "Add more" in dry.stdout
    assert "more: moreFlag = 1" in dry.stdout
    assert result.returncode == 0, result.stderr
    assert read_settings(config)["moreFlag"] == 1


def test_source_path_is_normalised(home, config, personal, tmp_path):
    link = tmp_path / "personal-link"
    link.symlink_to(personal.checkout)

    run(home, "--yes", "--source", str(link) + "/", config=config)
    run(home, "--yes", "--source", str(personal.checkout), config=config)

    assert sorted(manifest_sources(config)) == sorted([SOURCE, str(personal.checkout)])


def test_own_source_given_as_source_is_not_added_twice(home, config):
    result = run(home, "--yes", "--source", SOURCE, config=config)

    assert result.returncode == 0, result.stderr
    assert list(manifest_sources(config)) == [SOURCE]


def test_missing_source_stops_and_changes_nothing(home, config, tmp_path):
    result = run(home, "--yes", "--source", str(tmp_path / "nope"), config=config)

    assert result.returncode == 1
    assert "nope" in result.stderr
    assert "not a folder" in result.stderr
    assert not config.exists()


def test_dry_run_with_second_source_changes_nothing(home, config, personal):
    push_personal(
        personal, "Add more", {"fragments/more.json": json.dumps({"moreFlag": 1})}
    )
    checkout = checkout_state(personal.checkout)

    result = run(home, "--dry-run", "--source", str(personal.checkout), config=config)

    assert result.returncode == 0, result.stderr
    assert "personal: personalFlag = true" in result.stdout
    assert "more: moreFlag = 1" in result.stdout
    assert checkout_state(personal.checkout) == checkout
    assert not config.exists()


@pytest.mark.parametrize("mode", ["--dry-run", "--yes"])
def test_dirty_second_source_stops_before_any_pull(
    source, home, config, personal, mode
):
    push_upstream(source, "Add extra fragment", EXTRA)
    push_personal(
        personal, "Add more", {"fragments/more.json": json.dumps({"moreFlag": 1})}
    )
    (personal.checkout / "fragments" / "mine.json").write_text("{}")
    head = git(source.checkout, "rev-parse", "HEAD")

    result = run(home, mode, "--source", str(personal.checkout), config=config)

    assert result.returncode != 0
    assert "uncommitted changes" in result.stderr
    assert str(personal.checkout) in result.stderr
    assert git(source.checkout, "rev-parse", "HEAD") == head
    assert not config.exists()


def test_second_source_plugins_load_from_its_checkout(home, config, personal, fake_cli):
    files = {
        ".claude-plugin/marketplace.json": json.dumps(
            {**PERSONAL_MARKET, "plugins": [{"name": "pdemo"}]}
        ),
        "plugins/pdemo/.claude-plugin/plugin.json": json.dumps({"name": "pdemo"}),
    }
    push_personal(personal, "Add pdemo", files)

    result = run(home, "--yes", "--source", str(personal.checkout), config=config)

    assert result.returncode == 0, result.stderr
    assert mutating_calls(fake_cli) == [
        ["plugin", "marketplace", "add", str(personal.checkout)],
        ["plugin", "install", "pdemo@personal-mkt", "--scope", "user"],
    ]
    entry = manifest_sources(config)[str(personal.checkout)]
    assert entry["blocks"]["pdemo"]["plugins"] == ["pdemo@personal-mkt"]
    assert entry["marketplaces"] == ["personal-mkt"]

    shutil.rmtree(personal.dev / "plugins")
    push_personal(personal, "Drop pdemo", {})
    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert mutating_calls(fake_cli)[2:] == [
        ["plugin", "uninstall", "pdemo@personal-mkt", "--scope", "user"],
        ["plugin", "marketplace", "remove", "personal-mkt"],
    ]


def test_language_in_a_second_source_suppresses_the_offer(home, config, personal):
    push_personal(
        personal, "Set language", {"fragments/personal.json": '{"language": "german"}'}
    )

    result = run(home, "--dry-run", "--source", str(personal.checkout), config=config)

    assert result.returncode == 0, result.stderr
    assert "personal: language" in result.stdout
    assert "Offer: language" not in result.stdout


def test_entry_moves_from_a_block_of_one_source_to_another(home, config, personal):
    push_personal(
        personal, "Want memory off", {"fragments/personal.json": AUTO_MEMORY_OFF}
    )
    first = run(home, "--yes", "--source", str(personal.checkout), config=config)
    assert first.returncode == 0, first.stderr
    owned = manifest_sources(config)[str(personal.checkout)]["blocks"]["personal"]
    assert owned["scalars"] == [{"path": ["autoMemoryEnabled"], "value": False}]

    push_personal(personal, "Drop it", {"fragments/personal.json": "{}"})
    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert read_settings(config)["autoMemoryEnabled"] is False
    assert {"path": ["autoMemoryEnabled"], "value": False} in lean_manifest(config)[
        "scalars"
    ]


AUTO_MEMORY_OFF = json.dumps({"autoMemoryEnabled": False})


def test_two_sources_wanting_different_values_settle_after_one_run(
    home, config, personal
):
    push_personal(
        personal,
        "Want memory on",
        {"fragments/personal.json": json.dumps({"autoMemoryEnabled": True})},
    )
    run(home, "--yes", "--source", str(personal.checkout), config=config)
    first = read_settings(config)["autoMemoryEnabled"]

    second = run(home, "--yes", config=config)
    third = run(home, "--dry-run", config=config)

    assert read_settings(config)["autoMemoryEnabled"] == first
    assert "conflicts:" in second.stdout
    assert "conflicts:" in third.stdout
    assert "to add:" not in third.stdout and "to remove:" not in third.stdout


# --- personal rules --------------------------------------------------------

RULES = {"rules/safety.md": "Ask first.\n"}


def rules_link(config):
    return config / "rules" / "personal"


def test_rules_folder_gets_a_symlink(home, config, personal):
    push_personal(personal, "Add rules", RULES)

    result = run(home, "--yes", "--source", str(personal.checkout), config=config)

    assert result.returncode == 0, result.stderr
    link = rules_link(config)
    assert link.is_symlink()
    assert os.readlink(link) == str(personal.checkout / "rules")
    assert (link / "safety.md").read_text() == "Ask first.\n"
    entry = manifest_sources(config)[str(personal.checkout)]
    assert entry["rules"] == str(link)
    assert "Restart needed" in result.stdout


def test_dry_run_lists_the_rules_symlink_and_creates_nothing(home, config, personal):
    push_personal(personal, "Add rules", RULES)

    result = run(home, "--dry-run", "--source", str(personal.checkout), config=config)

    assert result.returncode == 0, result.stderr
    assert f"Rules: {rules_link(config)} -> {personal.checkout / 'rules'}" in (
        result.stdout
    )
    assert not config.exists()


def test_rules_symlink_needs_no_second_run(home, config, personal):
    push_personal(personal, "Add rules", RULES)
    run(home, "--yes", "--source", str(personal.checkout), config=config)

    result = run(home, "--dry-run", config=config)

    assert "everything up to date" in result.stdout


def test_rules_dropped_from_the_source_lose_their_symlink(home, config, personal):
    push_personal(personal, "Add rules", RULES)
    run(home, "--yes", "--source", str(personal.checkout), config=config)
    (config / "rules" / "mine.md").write_text("mine\n")
    shutil.rmtree(personal.dev / "rules")
    push_personal(personal, "Drop rules", {})

    dry = run(home, "--dry-run", config=config)
    result = run(home, "--yes", config=config)

    assert f"Rules: {rules_link(config)}" in dry.stdout.split("to remove:")[1]
    assert result.returncode == 0, result.stderr
    assert not os.path.lexists(rules_link(config))
    assert (config / "rules" / "mine.md").read_text() == "mine\n"
    assert "rules" not in manifest_sources(config)[str(personal.checkout)]


@pytest.mark.parametrize("kind", ["file", "folder", "symlink"])
def test_foreign_entry_at_the_link_stays_and_is_a_conflict(
    home, config, personal, tmp_path, kind
):
    push_personal(personal, "Add rules", RULES)
    link = rules_link(config)
    link.parent.mkdir(parents=True)
    if kind == "file":
        link.write_text("mine\n")
    elif kind == "folder":
        link.mkdir()
    else:
        link.symlink_to(tmp_path)
    before = snapshot(config / "rules")
    shown = {
        "file": "a file",
        "folder": "a folder",
        "symlink": f"a symlink to {tmp_path}",
    }

    result = run(home, "--yes", "--source", str(personal.checkout), config=config)

    assert result.returncode == 0, result.stderr
    assert (
        f"Rules: {link}: is {shown[kind]}, the" in result.stdout.split("conflicts:")[1]
    )
    assert snapshot(config / "rules") == before
    assert os.path.lexists(link)
    assert "rules" not in manifest_sources(config)[str(personal.checkout)]


def test_second_source_with_rules_is_a_conflict(source, home, config, personal):
    push_upstream(source, "Add rules", RULES)
    push_personal(personal, "Add rules", RULES)

    result = run(home, "--yes", "--source", str(personal.checkout), config=config)

    assert result.returncode == 0, result.stderr
    link = rules_link(config)
    assert os.readlink(link) == str(source.checkout / "rules")
    conflicts = result.stdout.split("conflicts:")[1]
    assert f"Rules: {link}: is the symlink of another source, the" in conflicts


def test_user_replaced_symlink_stays_when_rules_go(home, config, personal, tmp_path):
    push_personal(personal, "Add rules", RULES)
    run(home, "--yes", "--source", str(personal.checkout), config=config)
    link = rules_link(config)
    link.unlink()
    link.symlink_to(tmp_path)
    shutil.rmtree(personal.dev / "rules")
    push_personal(personal, "Drop rules", {})

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert os.readlink(link) == str(tmp_path)
    assert f"Rules: {link}" in result.stdout.split("changed by the user:")[1]
    assert "rules" not in manifest_sources(config)[str(personal.checkout)]


def test_symlink_the_user_deleted_leaves_the_manifest(home, config, personal):
    push_personal(personal, "Add rules", RULES)
    run(home, "--yes", "--source", str(personal.checkout), config=config)
    rules_link(config).unlink()
    shutil.rmtree(personal.dev / "rules")
    push_personal(personal, "Drop rules", {})

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert f"Rules: {rules_link(config)} (already gone)" in result.stdout
    assert "rules" not in manifest_sources(config)[str(personal.checkout)]


def test_relative_symlink_to_the_rules_counts_as_ours(home, config, personal):
    push_personal(personal, "Add rules", RULES)
    run(home, "--yes", "--source", str(personal.checkout), config=config)
    link = rules_link(config)
    link.unlink()
    link.symlink_to(os.path.relpath(personal.checkout / "rules", link.parent))

    result = run(home, "--dry-run", config=config)

    assert "conflicts" not in result.stdout
    assert "everything up to date" in result.stdout


def test_symlink_leaving_the_source_via_dotdot_stays(home, config, personal, tmp_path):
    push_personal(personal, "Add rules", RULES)
    run(home, "--yes", "--source", str(personal.checkout), config=config)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    link = rules_link(config)
    link.unlink()
    link.symlink_to(f"{personal.checkout}/../../elsewhere")
    shutil.rmtree(personal.dev / "rules")
    push_personal(personal, "Drop rules", {})

    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    assert link.is_symlink()
    assert "changed by the user:" in result.stdout


def test_script_path_resolves_into_the_checkout(source, home, config):
    result = run(home, "--yes", config=config)

    assert result.returncode == 0, result.stderr
    command = read_settings(config)["statusLine"]["command"]
    assert command == statusline_script(source.checkout)


def test_dry_run_shows_the_checkout_path_not_the_export(source, home, config):
    result = run(home, "--dry-run", config=config)

    assert result.returncode == 0, result.stderr
    assert statusline_script(source.checkout) in result.stdout
    # the prefix of the export's temp folder in install.py
    assert "schoinig-claude-" not in result.stdout


def test_resolved_script_path_is_up_to_date_next_run(home, config):
    run(home, "--yes", config=config)

    result = run(home, "--dry-run", config=config)

    assert "everything up to date" in result.stdout


def test_installed_statusline_command_prints_one_line(source, home, config, tmp_path):
    run(home, "--yes", config=config)
    command = read_settings(config)["statusLine"]["command"]

    result = subprocess.run(
        command,
        shell=True,
        cwd=tmp_path,
        input=json.dumps({"cwd": str(tmp_path)}),
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert len(result.stdout.splitlines()) == 1


def test_script_path_with_a_space_still_runs(source, home, config, tmp_path):
    spaced = tmp_path / "with space" / "checkout"
    git(tmp_path, "clone", "-q", str(source.upstream), str(spaced))
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(HOME=str(home), CLAUDE_CONFIG_DIR=str(config), **(FAKE_ENV or {}))
    env["PATH"] = FAKE_PATH + os.pathsep + env.get("PATH", "")
    subprocess.run(
        [sys.executable, str(spaced / "install.py"), "--yes"],
        env=env,
        capture_output=True,
        check=True,
    )
    command = read_settings(config)["statusLine"]["command"]

    result = subprocess.run(
        command,
        shell=True,
        cwd=tmp_path,
        input="{}",
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert len(result.stdout.splitlines()) == 1


def test_guide_changes_nothing(source, home, config, fake_cli):
    run(home, "--yes", config=config)
    fake_state(fake_cli, installed=["mattpocock-skills@mattpocock"])
    before = snapshot(home), snapshot(config), checkout_state(source.checkout)

    result = run(home, "--guide", config=config)

    assert result.returncode == 0, result.stderr
    assert "/grill-with-docs" in result.stdout
    assert f"Settings are in {config / 'settings.json'}." in result.stdout
    after = snapshot(home), snapshot(config), checkout_state(source.checkout)
    assert after == before


@pytest.mark.parametrize(
    ("ids", "disabled", "shown", "missing"),
    [
        (["mattpocock-skills@m"], [], ["cannot push", "/wayfinder"], ["Every git"]),
        # guard.sh finds the plugin of scope user even if it is disabled ...
        (
            ["mattpocock-skills@m"],
            ["mattpocock-skills@m"],
            ["cannot push"],
            ["Every git", "/wayfinder"],
        ),
        # ... and never a synced one
        (
            ["mattpocock-skills@synced"],
            [],
            ["Every git", "/wayfinder"],
            ["cannot push"],
        ),
        (
            ["mattpocock-skills@m"],
            ["git-guardrails@schoinig"],
            ["/wayfinder"],
            ["cannot push", "Every git"],
        ),
    ],
)
def test_guide_follows_scope_and_enabled(
    home, config, fake_cli, ids, disabled, shown, missing
):
    ids = ["git-guardrails@schoinig", *ids]
    fake_state(fake_cli, installed=ids, disabled=disabled)

    text = run(home, "--guide", config=config).stdout

    assert all(word in text for word in shown), text
    assert not any(word in text for word in missing), text


def test_guide_without_claude_fails_cleanly(home, config, tmp_path, monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "FAKE_ENV", None)
    monkeypatch.setenv("PATH", str(tmp_path))

    result = run(home, "--guide", config=config)

    assert result.returncode == 1
    assert "claude not found" in result.stderr
    assert "Traceback" not in result.stderr
    assert result.stdout == ""


def test_plan_note_only_while_mattpocock_is_added(source, home, config, fake_cli):
    fake_state(fake_cli, remotes={"mattpocock/skills": "mattpocock"})
    push_upstream(source, "Add external", {"external.json": json.dumps([MATT])})

    first = run(home, "--dry-run", config=config)
    run(home, "--yes", config=config)
    second = run(home, "--dry-run", config=config)

    assert first.stdout.splitlines()[-1].startswith("Note:")
    assert "Note:" not in second.stdout


def test_first_run_points_to_the_guide_before_the_reload_line(home, config):
    lines = run(home, "--yes", config=config).stdout.splitlines()

    assert lines[-2] == "First install: now show the guide (install.py --guide)."
    assert "/reload-plugins" in lines[-1]


def test_later_change_names_the_guide_command(source, home, config):
    run(home, "--yes", config=config)
    push_upstream(source, "Add extra", {"fragments/extra.json": '{"flag": true}'})

    result = run(home, "--yes", config=config)

    lines = result.stdout.splitlines()
    assert lines[-2] == "Guide: /schoinig:guide"
    assert "/reload-plugins" in lines[-1]
    assert "First install:" not in result.stdout


def test_no_guide_line_when_nothing_changed(home, config):
    run(home, "--yes", config=config)

    result = run(home, "--yes", config=config)

    assert "Guide:" not in result.stdout and "First install:" not in result.stdout


def test_guide_says_git_is_blocked_without_jq(home, config, fake_cli, monkeypatch):
    ids = ["git-guardrails@schoinig", "mattpocock-skills@m"]
    fake_state(fake_cli, installed=ids)
    monkeypatch.setenv("PATH", "")  # only the fake `claude` is left

    text = run(home, "--guide", config=config).stdout

    assert "needs jq and mattpocock-skills" in text
    assert "cannot push" not in text


# --- List entries the user deleted ------------------------------------------


def set_deny(config, change):
    settings = read_settings(config)
    change(settings["permissions"]["deny"])
    write_settings(config, settings)


def test_entry_the_user_added_back_is_theirs(source, home, config):
    run(home, "--yes", config=config)
    set_deny(config, lambda deny: deny.remove("NotebookEdit"))
    run(home, "--yes", config=config)
    set_deny(config, lambda deny: deny.append("NotebookEdit"))
    run(home, "--yes", config=config)
    (source.dev / "fragments" / "lean.json").unlink()
    push_upstream(source, "Drop lean", {})

    run(home, "--yes", config=config)

    assert read_settings(config)["permissions"]["deny"] == ["NotebookEdit"]


@pytest.mark.parametrize("run_between", [False, True])
def test_deleted_entry_stays_deleted_when_a_fragment_is_renamed(
    source, home, config, run_between
):
    run(home, "--yes", config=config)
    set_deny(config, lambda deny: deny.remove("EnterPlanMode"))
    if run_between:
        run(home, "--yes", config=config)
    old = source.dev / "fragments" / "lean.json"
    text = old.read_text()
    old.unlink()
    push_upstream(source, "Rename lean", {"fragments/core.json": text})

    run(home, "--yes", config=config)
    again = run(home, "--yes", config=config)

    assert "everything up to date" in again.stdout
    left = [t for t in LEAN_TOOLS if t != "EnterPlanMode"]
    assert read_settings(config)["permissions"]["deny"] == left


def test_deleted_entry_stays_deleted_after_a_failed_run(source, home, config, fake_cli):
    extra = json.dumps({"permissions": {"deny": ["Extra"]}})
    push_upstream(source, "Add extra", {"fragments/extra.json": extra})
    run(home, "--yes", config=config)
    set_deny(config, lambda deny: deny.remove("Extra"))
    run(home, "--yes", config=config)
    fake_state(fake_cli, fail=["demo@schoinig"])
    push_upstream(source, "Add demo", plugin_files("demo"))
    assert run(home, "--yes", config=config).returncode == 1
    fake_state(fake_cli)

    assert run(home, "--yes", config=config).returncode == 0

    assert "Extra" not in read_settings(config)["permissions"]["deny"]


def test_retry_after_a_failed_first_run_is_still_the_first(
    source, home, config, fake_cli
):
    fake_state(fake_cli, fail=["demo@schoinig"])
    push_upstream(source, "Add demo", plugin_files("demo"))
    assert run(home, "--yes", config=config).returncode == 1
    fake_state(fake_cli)

    dry = run(home, "--dry-run", config=config)
    retry = run(home, "--yes", config=config)
    push_upstream(source, "Add extra", {"fragments/extra.json": '{"flag": true}'})
    later = run(home, "--yes", config=config)

    assert "Offer: language" in dry.stdout
    assert "First install:" in retry.stdout
    assert "Guide: /schoinig:guide" in later.stdout
    assert "First install:" not in later.stdout
