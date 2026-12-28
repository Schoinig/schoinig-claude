#!/usr/bin/env python3
"""SessionStart hook: progress of every open effort under `.scratch/`.

In a repository: one line per effort with open tickets. In a folder that holds
repositories: a table of them. Branch and changes of the current repository are
left to the statusline. Output goes to the user only (`systemMessage`).
"""

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

WIDTH = 120
BAR = 10
DONE = {"resolved", "closed", "done", "wontfix", "superseded"}
FOR_AGENT = {"ready-for-agent", "open"}


class Ticket(NamedTuple):
    number: int | None
    title: str
    status: str
    blockers: tuple[int, ...]


class Effort(NamedTuple):
    """Progress of one folder below `.scratch/`."""

    name: str
    done: int
    total: int
    following: str


def clean(text: str) -> str:
    """One line of plain text without Markdown marks."""
    return " ".join(text.replace("**", "").replace("`", "").split())


def clip(line: str) -> str:
    return line if len(line) <= WIDTH else line[: WIDTH - 1].rstrip() + "…"


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def git(folder: Path, *args: str) -> str | None:
    """Run a read-only git command; None if this is not a repository."""
    command = ["git", "--no-optional-locks", "-c", "core.fsmonitor=false"]
    try:
        result = subprocess.run(
            [*command, "-C", str(folder), *args],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=5,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout


def changes(root: Path) -> str:
    status = git(root, "status", "--porcelain")
    if status is None:
        return "unbekannt"
    count = len(status.splitlines())
    return f"{count} Änderung{'en' if count > 1 else ''}" if count else "sauber"


def parse(file: Path) -> Ticket:
    """A ticket file; without a `Status:` value it counts as open."""
    text = read(file)
    status = re.search(r"^Status:[ \t]*(\S+)", text, re.MULTILINE)
    title = re.search(r"^# (.+)$", text, re.MULTILINE)
    blocked = re.search(r"^Blocked by:(.*)$", text, re.MULTILINE)
    number = re.match(r"\d+", file.stem)
    return Ticket(
        number=int(number[0]) if number else None,
        title=clean(title[1]) if title else file.stem,
        status=status[1].lower() if status else "open",
        blockers=tuple(map(int, re.findall(r"\d+", blocked[1]))) if blocked else (),
    )


def next_ticket(tickets: list[Ticket]) -> str:
    """Claimed first, then unblocked work for an agent, then other unblocked."""
    claimed = [t for t in tickets if t.status == "claimed"]
    if claimed:
        return claimed[0].title
    resolved = {t.number for t in tickets if t.status in DONE}
    ready = [
        t
        for t in tickets
        if t.status not in DONE and all(b in resolved for b in t.blockers)
    ]
    for_agent = [t for t in ready if t.status in FOR_AGENT]
    chosen = for_agent or ready
    return chosen[0].title if chosen else ""


def effort(folder: Path) -> Effort | None:
    """Progress of one effort; None if it has no tickets."""
    tickets = [parse(file) for file in sorted((folder / "issues").glob("*.md"))]
    if not tickets:
        return None
    done = sum(t.status in DONE for t in tickets)
    return Effort(folder.name, done, len(tickets), next_ticket(tickets))


def open_efforts(root: Path) -> list[Effort]:
    scratch = root / ".scratch"
    folders = (
        sorted(p for p in scratch.iterdir() if p.is_dir()) if scratch.is_dir() else []
    )
    return [e for e in map(effort, folders) if e and e.done < e.total]


def progress(item: Effort) -> str:
    filled = BAR * item.done // item.total
    text = f"{'█' * filled}{'░' * (BAR - filled)}  {item.done} von {item.total}"
    return f"{text} · nächstes: {item.following}" if item.following else text


def aligned(rows: list[tuple[str, ...]]) -> list[str]:
    """Rows as lines; every column but the last padded to its widest cell."""
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]) - 1)]
    lines = []
    for *cells, last in rows:
        padded = [f"{cell:<{width}}" for cell, width in zip(cells, widths)]
        lines.append(clip("  ".join([*padded, last]).rstrip()))
    return lines


def overview(root: Path) -> list[str]:
    efforts = open_efforts(root)
    return aligned([(e.name, progress(e)) for e in efforts]) if efforts else []


def table(roots: list[Path]) -> list[str]:
    rows = []
    for root in roots:
        name, change = root.name, changes(root)
        efforts = open_efforts(root)
        for item in efforts:
            rows.append((name, change, item.name, progress(item)))
            name, change = "", ""
        if not efforts:
            rows.append((name, change, "", ""))
    return aligned(rows) if rows else []


def bright(lines: list[str]) -> str:
    """Bright white per line, because Claude Code dims lines without a colour."""
    return "\n".join(f"\x1b[97m{line}\x1b[39m" for line in lines)


def main() -> None:
    try:
        cwd = Path(json.load(sys.stdin).get("cwd") or Path.cwd())
    except (ValueError, AttributeError):
        cwd = Path.cwd()
    top = git(cwd, "rev-parse", "--show-toplevel")
    if top is not None:
        lines = overview(Path(top.strip()))
    else:
        lines = table(sorted(d.parent for d in cwd.glob("*/.git")))
    if lines:
        print(json.dumps({"systemMessage": "\n" + bright(lines)}))


if __name__ == "__main__":
    main()
