"""Tests for the project-status plugin: SessionStart JSON in, systemMessage out."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "project-status"
SCRIPT = PLUGIN / "hooks" / "project_status.py"
COLOUR = re.compile(r"\x1b\[\d+m")


def run(cwd: Path) -> str:
    """The hook's stdout for a session started in `cwd`."""
    hook_input = {"hook_event_name": "SessionStart", "source": "startup"}
    return subprocess.run(
        [sys.executable, str(SCRIPT)],
        input=json.dumps({**hook_input, "cwd": str(cwd)}),
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def shown(cwd: Path) -> list[str]:
    """The lines the user sees, without colour codes."""
    out = run(cwd)
    if not out:
        return []
    return COLOUR.sub("", json.loads(out)["systemMessage"]).strip().splitlines()


def write(root: Path, name: str, text: str) -> None:
    file = root / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")


def init(root: Path) -> None:
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)


def ticket(
    root: Path, effort: str, name: str, title: str, status: str, blocked: str = ""
) -> None:
    head = f"# {title}\n\n"
    if blocked:
        head += f"Blocked by: {blocked}\n"
    write(root, f".scratch/{effort}/issues/{name}.md", f"{head}Status: {status}\n")


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "demo"
    init(root)
    return root


def test_hook_runs_on_startup_and_clear_from_the_plugin_root() -> None:
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text())["hooks"]

    (entry,) = hooks["SessionStart"]
    assert entry["matcher"] == "startup|clear"
    (command,) = entry["hooks"]
    assert '"${CLAUDE_PLUGIN_ROOT}/hooks/project_status.py"' in command["command"]


def test_plugin_is_in_the_marketplace() -> None:
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())

    assert {"name": "project-status", "source": "./plugins/project-status"} in market[
        "plugins"
    ]


def test_spec_tickets_show_bar_count_and_next_ticket(project: Path) -> None:
    ticket(project, "server", "01-net", "01: Network", "resolved")
    ticket(project, "server", "02-dns", "02: `DNS` **zone**", "ready-for-agent")
    ticket(project, "server", "03-git", "03: Git", "ready-for-agent")
    ticket(project, "server", "04-web", "04: Web", "resolved")

    assert shown(project) == ["server  █████░░░░░  2 von 4 · nächstes: 02: DNS zone"]


def test_wayfinder_map_counts_its_tickets(project: Path) -> None:
    write(project, ".scratch/route/map.md", "# Map: Route\n\n## Destination\n")
    ticket(project, "route", "01-ask", "Ask", "resolved")
    ticket(project, "route", "02-pick", "Pick", "open")

    assert shown(project) == ["route  █████░░░░░  1 von 2 · nächstes: Pick"]


def test_claimed_ticket_comes_first(project: Path) -> None:
    ticket(project, "server", "01-net", "Network", "ready-for-agent")
    ticket(project, "server", "02-dns", "DNS", "claimed")

    assert shown(project)[0].endswith("nächstes: DNS")


def test_ticket_for_an_agent_comes_before_one_for_a_human(project: Path) -> None:
    ticket(project, "server", "01-buy", "Buy", "needs-human")
    ticket(project, "server", "02-net", "Network", "ready-for-agent")

    assert shown(project)[0].endswith("nächstes: Network")


def test_blocked_ticket_is_skipped(project: Path) -> None:
    ticket(project, "server", "01-buy", "Buy", "needs-human")
    ticket(project, "server", "02-net", "Network", "ready-for-agent", blocked="01")
    ticket(project, "server", "03-dns", "DNS", "ready-for-agent", blocked="04")
    ticket(project, "server", "04-old", "Old", "resolved")

    assert shown(project)[0].endswith("nächstes: DNS")


def test_only_human_tickets_left_names_the_first(project: Path) -> None:
    ticket(project, "server", "01-buy", "Buy", "needs-human")
    ticket(project, "server", "02-ask", "Ask", "needs-info")

    assert shown(project)[0].endswith("nächstes: Buy")


def test_every_blocked_ticket_shows_only_the_count(project: Path) -> None:
    ticket(project, "server", "01-net", "Network", "open", blocked="02")
    ticket(project, "server", "02-dns", "DNS", "open", blocked="01")

    assert shown(project) == ["server  ░░░░░░░░░░  0 von 2"]


def test_each_open_effort_has_an_aligned_line(project: Path) -> None:
    ticket(project, "a", "01", "Decide", "open")
    ticket(project, "long-name", "01", "Buy", "open")

    assert shown(project) == [
        "a          ░░░░░░░░░░  0 von 1 · nächstes: Decide",
        "long-name  ░░░░░░░░░░  0 von 1 · nächstes: Buy",
    ]


def test_finished_effort_is_left_out(project: Path) -> None:
    ticket(project, "done", "01", "Old", "resolved")
    ticket(project, "gone", "01", "Dropped", "wontfix")
    ticket(project, "live", "01", "New", "open")

    assert [line.split()[0] for line in shown(project)] == ["live"]


def test_repo_without_open_effort_is_silent(project: Path) -> None:
    ticket(project, "done", "01", "Old", "resolved")
    write(project, "docs/superpowers/plans/p.md", "- [ ] a step\n")

    assert run(project) == ""


def test_git_state_is_left_to_the_statusline(project: Path) -> None:
    write(project, "a.txt", "x")
    ticket(project, "server", "01", "Network", "open")

    text = " ".join(shown(project))
    assert "demo" not in text
    assert "main" not in text
    assert "Änderung" not in text


def test_subfolder_shows_the_repo(project: Path) -> None:
    ticket(project, "server", "01", "Network", "open")
    (project / "src").mkdir()

    assert shown(project / "src") == shown(project)


def test_long_line_is_shortened(project: Path) -> None:
    ticket(project, "server", "01", "word " * 100, "open")

    (line,) = shown(project)
    assert len(line) <= 120
    assert line.endswith("…")


def test_lines_are_bright_white(project: Path) -> None:
    ticket(project, "server", "01", "Network", "open")

    message = json.loads(run(project))["systemMessage"]

    # Claude Code dims every line that has no colour of its own
    lines = message.strip().splitlines()
    assert all(x.startswith("\x1b[97m") and x.endswith("\x1b[39m") for x in lines)


def test_parent_folder_is_a_table_of_its_repos(tmp_path: Path) -> None:
    for name in ("beta", "alpha"):
        init(tmp_path / name)
    ticket(tmp_path / "alpha", "a", "01", "Decide", "open")
    ticket(tmp_path / "alpha", "b", "01", "Buy", "open")
    write(tmp_path / "beta", "x.txt", "x")
    (tmp_path / "notes").mkdir()

    assert shown(tmp_path) == [
        "alpha  1 Änderung  a  ░░░░░░░░░░  0 von 1 · nächstes: Decide",
        "                   b  ░░░░░░░░░░  0 von 1 · nächstes: Buy",
        "beta   1 Änderung",
    ]


def test_table_names_clean_repos(tmp_path: Path) -> None:
    init(tmp_path / "alpha")
    write(tmp_path / "beta", "x.txt", "x")
    write(tmp_path / "beta", "y.txt", "y")
    init(tmp_path / "beta")

    assert shown(tmp_path) == ["alpha  sauber", "beta   2 Änderungen"]


def test_folder_without_repos_is_silent(tmp_path: Path) -> None:
    (tmp_path / "notes").mkdir()

    assert run(tmp_path) == ""


def test_bar_is_full_only_when_every_ticket_is_done(project: Path) -> None:
    for n in range(20):
        ticket(project, "server", f"{n:02}", f"T{n}", "resolved" if n else "open")

    assert shown(project) == ["server  █████████░  19 von 20 · nächstes: T0"]


def test_empty_status_line_does_not_read_the_next_line(project: Path) -> None:
    write(project, ".scratch/server/issues/01.md", "# Network\n\nStatus:\nresolved\n")

    assert shown(project) == ["server  ░░░░░░░░░░  0 von 1 · nächstes: Network"]


def test_claimed_ticket_is_named_even_when_blocked(project: Path) -> None:
    ticket(project, "server", "01-net", "Network", "ready-for-agent")
    ticket(project, "server", "02-dns", "DNS", "claimed", blocked="01")

    assert shown(project)[0].endswith("nächstes: DNS")


def test_map_ticket_without_status_counts_as_open(project: Path) -> None:
    write(project, ".scratch/route/map.md", "# Map: Route\n")
    ticket(project, "route", "01-ask", "Ask", "resolved")
    write(project, ".scratch/route/issues/02-pick.md", "# Pick\n\nWhich one?\n")

    assert shown(project) == ["route  █████░░░░░  1 von 2 · nächstes: Pick"]


def test_map_and_spec_tickets_side_by_side(project: Path) -> None:
    write(project, ".scratch/plan/map.md", "# Map: Plan\n")
    ticket(project, "plan", "01-ask", "Ask", "claimed")
    ticket(project, "plan-bau", "01-net", "01: Network", "resolved")
    ticket(project, "plan-bau", "02-dns", "02: DNS", "ready-for-agent", blocked="01")

    assert shown(project) == [
        "plan      ░░░░░░░░░░  0 von 1 · nächstes: Ask",
        "plan-bau  █████░░░░░  1 von 2 · nächstes: 02: DNS",
    ]


def test_table_marks_a_repo_whose_state_is_unknown(tmp_path: Path) -> None:
    init(tmp_path / "alpha")
    (tmp_path / "alpha" / ".git" / "HEAD").write_text("broken")
    init(tmp_path / "beta")

    assert shown(tmp_path) == ["alpha  unbekannt", "beta   sauber"]
