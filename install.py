"""Install, update and remove the building blocks of schoinig-claude."""

import argparse
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# No __pycache__: it would make a checkout look dirty.
sys.dont_write_bytecode = True

import guide

SOURCE = Path(__file__).resolve().parent
# The bootstrap plugin and its marketplace: never installed, removed or owned.
BOOTSTRAP = "schoinig"
CONFLICT_HINT = (
    "Value kept. To let the building block take over: delete the key and run again."
)
_MISSING = object()
# Top-level settings keys a running session reads only at start; env and
# language are assumed, to be checked in the cstest run (ticket 16).
RESTART_KEYS = ("model", "effortLevel", "env", "language")
# Where a source's `rules/` folder is linked into the config dir; Claude Code
# finds rule files in subfolders of rules/ (to be checked, ticket 02).
RULES_LINK = Path("rules") / "personal"


class SourceError(Exception):
    """A source cannot be brought to its upstream state; nothing was changed."""


class PluginError(Exception):
    """A `claude plugin …` call failed."""


@dataclass
class BlockPlan:
    """What one building block adds, owns and conflicts with."""

    name: str
    source: str = ""
    add_scalars: list[dict] = field(default_factory=list)
    add_items: list[dict] = field(default_factory=list)
    remove_scalars: list[dict] = field(default_factory=list)
    remove_items: list[dict] = field(default_factory=list)
    kept_changed: list[tuple[dict, Any]] = field(default_factory=list)
    vanished: list[dict] = field(default_factory=list)
    gone: bool = False
    new: bool = False  # not in the manifest yet
    scalars: list[dict] = field(default_factory=list)
    items: list[dict] = field(default_factory=list)
    # wanted list entries the user deleted: not owned, not added again
    declined: list[dict] = field(default_factory=list)
    conflicts: list[tuple[list[str], Any, Any]] = field(default_factory=list)
    add_plugins: list[str] = field(default_factory=list)
    remove_plugins: list[str] = field(default_factory=list)
    vanished_plugins: list[str] = field(default_factory=list)
    plugins: list[str] = field(default_factory=list)

    def owned(self) -> dict:
        owned: dict = {"scalars": self.scalars, "items": self.items}
        if self.declined:
            owned["declined"] = self.declined
        if self.plugins:
            owned["plugins"] = self.plugins
        return owned

    def changes_settings(self) -> bool:
        return bool(self.changed_keys())

    def changed_keys(self) -> set[str]:
        """Top-level settings keys this plan adds to or removes from."""
        return {
            e["path"][0]
            for e in [
                *self.add_scalars,
                *self.add_items,
                *self.remove_scalars,
                *self.remove_items,
            ]
        }

    def changes_plugins(self) -> bool:
        return bool(self.add_plugins or self.remove_plugins)

    def has_changes(self) -> bool:
        """True if a run would change settings.json or the manifest."""
        return (
            self.changes_settings()
            or bool(self.kept_changed or self.vanished)
            or bool(self.add_plugins or self.remove_plugins or self.vanished_plugins)
            or self.gone
        )


@dataclass
class Wanted:
    """What a source's checkout asks for, beyond its settings fragments."""

    plugins: dict[str, list[str]] = field(default_factory=dict)
    markets: dict[str, str] = field(default_factory=dict)
    external: list[str] = field(default_factory=list)


@dataclass
class MarketPlan:
    """Marketplaces to add and remove, and external plugins to update."""

    add: list[tuple[str, str]] = field(default_factory=list)
    remove: list[str] = field(default_factory=list)
    owned: list[str] = field(default_factory=list)
    updates: list[str] = field(default_factory=list)

    def has_changes(self) -> bool:
        return bool(self.add or self.remove or self.updates)


@dataclass
class RulesPlan:
    """The symlink to a source's `rules/` folder."""

    link: Path
    target: Path | None
    add: bool = False
    remove: bool = False
    owned: bool = False
    vanished: bool = False
    # what stands at `link` when it is not ours: kept and reported
    conflict: str | None = None
    kept_changed: str | None = None

    def has_changes(self) -> bool:
        return self.add or self.remove or self.vanished or bool(self.kept_changed)


@dataclass
class Source:
    """One source: its checkout and what it wants and owns."""

    path: Path
    fragments: dict[str, dict]
    wanted: Wanted
    has_rules: bool
    blocks: dict
    owned_markets: list[str]
    owned_rules: str | None
    rules: RulesPlan | None = None
    markets: MarketPlan = field(default_factory=MarketPlan)
    kept_markets: list[str] = field(default_factory=list)

    @property
    def key(self) -> str:
        return str(self.path)


def config_dir() -> Path:
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env) if env else Path.home() / ".claude"


def read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def write_json_atomic(path: Path, data: dict, new_mode: int = 0o600) -> None:
    """Write via a temp file with final mode, fsync, replace, then read back."""
    target = Path(os.path.realpath(path))
    target.parent.mkdir(parents=True, exist_ok=True)
    mode = target.stat().st_mode & 0o7777 if target.exists() else new_mode
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.")
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    dir_fd = os.open(target.parent, os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)
    if read_json(target) != data:
        raise RuntimeError(f"{target}: read-back differs from what was written")


def lookup(settings: dict, path: list[str]) -> Any:
    node: Any = settings
    for key in path:
        if not isinstance(node, dict) or key not in node:
            return _MISSING
        node = node[key]
    return node


def plan_block(
    name: str,
    fragment: dict,
    settings: dict,
    owned: dict,
    original: dict,
    known_items: list[dict],
) -> BlockPlan:
    """Merge rule "user wins": set only what is unset, append only what is missing.

    Entries the manifest assigns to the block but the fragment no longer wants
    are removed, unless the user has changed them since (ADR 0003).

    `known_items` are the list entries any block installed or the user
    declined before. One that is gone from its list was deleted by the user
    and stays deleted; a list that is missing as a whole is filled again.
    `original` holds the settings as the user left them: `settings` may
    already lack what other blocks give up.
    """
    plan = BlockPlan(name)
    owned_scalars = owned.get("scalars", [])
    owned_items = owned.get("items", [])
    fragment_scalar_paths: list[list[str]] = []
    fragment_items: list[dict] = []

    def walk(node: dict, path: list[str]) -> None:
        for key, value in node.items():
            here = [*path, key]
            current = lookup(settings, here)
            if isinstance(value, dict) and (
                current is _MISSING or isinstance(current, dict)
            ):
                walk(value, here)
            elif isinstance(value, list) and (
                current is _MISSING or isinstance(current, list)
            ):
                have = [] if current is _MISSING else current
                before = lookup(original, here)
                for item in value:
                    entry = {"path": here, "value": item}
                    fragment_items.append(entry)
                    if (
                        entry in known_items
                        and isinstance(before, list)
                        and item not in before
                    ):
                        plan.declined.append(entry)
                    elif item not in have:
                        plan.add_items.append(entry)
                        plan.items.append(entry)
                    elif entry in owned_items:
                        plan.items.append(entry)
            else:
                fragment_scalar_paths.append(here)
                entry = {"path": here, "value": value}
                old = {"path": here, "value": current}
                if current is _MISSING or (current != value and old in owned_scalars):
                    # unset, or still the block's old value: (re)set it
                    plan.add_scalars.append(entry)
                    plan.scalars.append(entry)
                elif current == value:
                    if entry in owned_scalars:
                        plan.scalars.append(entry)
                else:
                    plan.conflicts.append((here, current, value))

    walk(fragment, [])

    for entry in owned_scalars:
        if entry["path"] in fragment_scalar_paths:
            continue
        current = lookup(settings, entry["path"])
        if current == entry["value"]:
            plan.remove_scalars.append(entry)
        elif current is _MISSING:
            plan.vanished.append(entry)
        else:
            plan.kept_changed.append((entry, current))
    for entry in owned_items:
        if entry in fragment_items:
            continue
        current = lookup(settings, entry["path"])
        if isinstance(current, list) and entry["value"] in current:
            plan.remove_items.append(entry)
        else:
            plan.vanished.append(entry)
    return plan


def plan_plugins(
    plan: BlockPlan, wanted: list[str], owned: list[str], installed: set[str]
) -> None:
    """Install what is missing; a plugin the user installed stays theirs."""
    for plugin in wanted:
        if plugin not in installed:
            plan.add_plugins.append(plugin)
            plan.plugins.append(plugin)
        elif plugin in owned:
            plan.plugins.append(plugin)
    for plugin in owned:
        if plugin in wanted:
            continue
        if plugin in installed:
            plan.remove_plugins.append(plugin)
        else:
            plan.vanished_plugins.append(plugin)


def plan_markets(
    wanted: Wanted,
    owned: list[str],
    present: set[str],
    installed: set[str],
    plans: list[BlockPlan],
) -> MarketPlan:
    """Remove only own marketplaces that no plugin still installed comes from."""
    plan = MarketPlan()
    leaving = {p for block in plans for p in block.remove_plugins}
    in_use = {p.split("@", 1)[1] for p in installed - leaving}
    for name, source in wanted.markets.items():
        if name not in present:
            plan.add.append((name, source))
            plan.owned.append(name)
        elif name in owned:
            plan.owned.append(name)
    for name in owned:
        if name in wanted.markets or name not in present:
            continue
        if name == BOOTSTRAP or name in in_use:
            plan.owned.append(name)
        else:
            plan.remove.append(name)
    new = {p for block in plans for p in block.add_plugins}
    kept = {p for block in plans for p in block.plugins}
    plan.updates = [p for p in wanted.external if p in kept and p not in new]
    return plan


def describe(path: Path) -> str:
    if path.is_symlink():
        return f"a symlink to {os.readlink(path)}"
    return "a folder" if path.is_dir() else "a file"


def plan_rules(
    link: Path,
    target: Path | None,
    owned: bool,
    sources: list[Path],
    taken: bool,
) -> RulesPlan:
    """Link `target` at `link`; remove only an own link into a known source.

    `taken` means another source already links its rules there.
    """
    plan = RulesPlan(link, target)
    present = os.path.lexists(link)
    # where the link points, relative links and `..` taken into account
    points = (
        Path(os.path.normpath(link.parent / os.readlink(link)))
        if link.is_symlink()
        else None
    )
    if target is not None:
        if taken:
            plan.conflict = "the symlink of another source"
        elif not present:
            plan.add = plan.owned = True
        elif points == target:
            plan.owned = True
        else:
            plan.conflict = describe(link)
    elif owned:
        into = points is not None and any(points.is_relative_to(s) for s in sources)
        if into:
            plan.remove = True
        elif not present:
            plan.vanished = True
        else:
            plan.kept_changed = describe(link)
    return plan


def apply_rules(plan: RulesPlan) -> None:
    if plan.remove:
        plan.link.unlink()
    if plan.add:
        plan.link.parent.mkdir(parents=True, exist_ok=True)
        plan.link.symlink_to(plan.target)


def plugin_cli(*args: str) -> str:
    """Run `claude plugin …`: the installer's only way to touch plugins."""
    try:
        result = subprocess.run(
            ["claude", "plugin", *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        raise PluginError("claude not found") from None
    if result.returncode:
        message = (result.stderr or result.stdout).strip()
        raise PluginError(f"claude plugin {' '.join(args)}: {message}")
    return result.stdout


def plugin_state() -> tuple[set[str], set[str]]:
    """Installed plugin ids (scope user) and marketplace names."""
    plugins = json.loads(plugin_cli("list", "--json"))
    markets = json.loads(plugin_cli("marketplace", "list", "--json"))
    return (
        {p["id"] for p in plugins if p.get("scope") == "user"},
        {m["name"] for m in markets},
    )


def active_plugins() -> tuple[set[str], bool]:
    """Names of the plugins in effect, and whether git-guardrails can work.

    Its guard.sh needs jq and a script of mattpocock-skills, of which it finds
    only a copy of scope user, enabled or not.
    """
    plugins = json.loads(plugin_cli("list", "--json"))
    active = {
        p["id"].split("@", 1)[0]
        for p in plugins
        if p.get("scope") in ("user", "synced") and p.get("enabled") is not False
    }
    guard_ready = shutil.which("jq") is not None and any(
        p["id"].startswith("mattpocock-skills@") and p.get("scope") == "user"
        for p in plugins
    )
    return active, guard_ready


def apply_plugins(
    plans: list[BlockPlan],
    sources: list[Source],
    done: dict[tuple[str, str], list[str]],
) -> None:
    """Run the plan's CLI calls; `done` and `kept_markets` track what worked."""
    for source in sources:
        for name, where in source.markets.add:
            plugin_cli("marketplace", "add", where)
            source.kept_markets.append(name)
    for plan in plans:
        for plugin in plan.add_plugins:
            plugin_cli("install", plugin, "--scope", "user")
            done.setdefault((plan.source, plan.name), []).append(plugin)
    for plan in plans:
        for plugin in plan.remove_plugins:
            plugin_cli("uninstall", plugin, "--scope", "user")
            done[(plan.source, plan.name)].remove(plugin)
        for plugin in plan.vanished_plugins:
            done[(plan.source, plan.name)].remove(plugin)
    for source in sources:
        for name in source.markets.remove:
            plugin_cli("marketplace", "remove", name)
            source.kept_markets.remove(name)
    updates = [p for source in sources for p in source.markets.updates]
    # Updates need the network; a failed one is reported, the run goes on.
    for args in [
        *(
            ("marketplace", "update", name)
            for name in dict.fromkeys(p.split("@", 1)[1] for p in updates)
        ),
        *(("update", plugin) for plugin in updates),
    ]:
        try:
            plugin_cli(*args)
        except PluginError as error:
            print(f"Warning: {error}", file=sys.stderr)


def parent_of(settings: dict, path: list[str]) -> dict:
    node = settings
    for key in path[:-1]:
        node = node.setdefault(key, {})
    return node


def prune(settings: dict, path: list[str]) -> None:
    """Drop containers along `path` that the removal left empty."""
    for depth in range(len(path), 0, -1):
        parent = lookup(settings, path[: depth - 1])
        key = path[depth - 1]
        if not isinstance(parent, dict) or parent.get(key) not in ({}, []):
            return
        del parent[key]


def remove_entries(settings: dict, plan: BlockPlan) -> None:
    """Remove the plan's entries; one another block already removed is skipped."""
    for entry in plan.remove_scalars:
        parent = lookup(settings, entry["path"][:-1])
        if isinstance(parent, dict) and parent.get(entry["path"][-1]) == entry["value"]:
            del parent[entry["path"][-1]]
            prune(settings, entry["path"][:-1])
    for entry in plan.remove_items:
        current = lookup(settings, entry["path"])
        if isinstance(current, list) and entry["value"] in current:
            current.remove(entry["value"])
            prune(settings, entry["path"])


def add_entries(settings: dict, plan: BlockPlan) -> None:
    for entry in plan.add_scalars:
        parent_of(settings, entry["path"])[entry["path"][-1]] = entry["value"]
    for entry in plan.add_items:
        key = entry["path"][-1]
        parent_of(settings, entry["path"]).setdefault(key, []).append(entry["value"])


def resolve_scripts(node: Any, folder: Path) -> Any:
    """Turn every string starting with `./` into a path inside `folder`.

    The path is shell-quoted: Claude Code runs it as a command, and a
    checkout may sit in a folder with a space.
    """
    if isinstance(node, dict):
        return {k: resolve_scripts(v, folder) for k, v in node.items()}
    if isinstance(node, list):
        return [resolve_scripts(v, folder) for v in node]
    if isinstance(node, str) and node.startswith("./"):
        return shlex.quote(str(folder / node[2:]))
    return node


def fragments(state: Path, checkout: Path) -> dict[str, dict]:
    """Fragments of the tree `state`; script paths point into `checkout`.

    A string starting with `./` names a script in `fragments/<name>/`; it is
    resolved against the checkout, which stays in place, never against an
    upstream export.
    """
    return {
        p.stem: resolve_scripts(
            json.loads(p.read_text(encoding="utf-8")),
            checkout / "fragments" / p.stem,
        )
        for p in sorted((state / "fragments").glob("*.json"))
    }


def wanted_plugins(state: Path, checkout: Path) -> Wanted:
    """Own plugin folders (but the bootstrap plugin) and `external.json`.

    `state` is the tree to plan from; marketplaces are added from `checkout`,
    so own plugins load in place.
    """
    wanted = Wanted()
    folder = state / "plugins"
    own = sorted(
        p.name
        for p in (folder.iterdir() if folder.is_dir() else [])
        if p.is_dir() and p.name != BOOTSTRAP
    )
    if own:
        market = read_json(state / ".claude-plugin" / "marketplace.json")["name"]
        wanted.markets[market] = str(checkout)
        for name in own:
            wanted.plugins.setdefault(name, []).append(f"{name}@{market}")
    external = state / "external.json"
    entries = (
        json.loads(external.read_text(encoding="utf-8")) if external.exists() else []
    )
    for entry in entries:
        name, market = entry["id"].split("@", 1)
        wanted.plugins.setdefault(name, []).append(entry["id"])
        wanted.markets[market] = entry["source"]
        wanted.external.append(entry["id"])
    return wanted


def git(source: Path, *args: str, text: bool = True) -> subprocess.CompletedProcess:
    """Run git in `source`; it never waits for a password prompt."""
    return subprocess.run(
        ["git", "-C", str(source), *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=text,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        check=False,
    )


def checked(source: Path, *args: str) -> str:
    result = git(source, *args)
    if result.returncode:
        raise SourceError(f"{source}: git {args[0]} failed: {result.stderr.strip()}")
    return result.stdout


def has_upstream(source: Path) -> bool:
    return git(source, "rev-parse", "--verify", "--quiet", "@{u}").returncode == 0


def fetch(source: Path) -> list[str]:
    """Fetch the upstream and return its new commits, newest first.

    A source without an upstream branch is planned from the checkout as it
    is. Uncommitted changes or local commits that the upstream lacks stop
    the run: the plan from the upstream state would not be what --yes does.
    """
    if not has_upstream(source):
        return []
    checked(source, "fetch", "--quiet")
    if checked(source, "status", "--porcelain"):
        raise SourceError(
            f"{source}: uncommitted changes in the checkout. "
            "Commit or discard them, then run again. Nothing changed."
        )
    local = checked(source, "rev-list", "@{u}..HEAD").split()
    if local:
        raise SourceError(
            f"{source}: cannot be fast-forwarded, {len(local)} local commit(s) "
            "missing from the upstream. Nothing changed."
        )
    return checked(source, "log", "--format=%h %s", "HEAD..@{u}").splitlines()


def pull(source: Path) -> bool:
    """Fast-forward `source`; True if HEAD moved."""
    if not has_upstream(source):
        return False
    before = checked(source, "rev-parse", "HEAD")
    checked(source, "pull", "--ff-only", "--quiet")
    return checked(source, "rev-parse", "HEAD") != before


def export_upstream(source: Path, target: Path) -> Path:
    """Copy the upstream state of `source` into `target`; the checkout stays."""
    if not has_upstream(source):
        return source
    result = git(source, "archive", "--format=tar", "@{u}", text=False)
    if result.returncode:
        raise SourceError(
            f"{source}: git archive failed: "
            f"{result.stderr.decode(errors='replace').strip()}"
        )
    with tarfile.open(fileobj=io.BytesIO(result.stdout)) as tar:
        # filter exists from Python 3.11.4; the archive is our own source
        if hasattr(tarfile, "data_filter"):
            tar.extractall(target, filter="data")
        else:
            tar.extractall(target)
    return target


def show(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def list_lines(entries: list[tuple[str, list[dict]]], sign: str) -> list[str]:
    """One line per building block and settings list, with all its entries."""
    lines = []
    for name, items in entries:
        lists: dict[str, list[str]] = {}
        for item in items:
            lists.setdefault(".".join(item["path"]), []).append(show(item["value"]))
        lines += [
            f"    {name}: {path} {sign} {', '.join(values)}"
            for path, values in lists.items()
        ]
    return lines


def explanation(plans: list[BlockPlan], shared_key: str) -> list[str]:
    """What new building blocks change, in plain words; empty without new ones."""
    new = [p for p in plans if p.new and (p.changes_settings() or p.add_plugins)]
    shared = {p.name for p in new if p.source == shared_key}
    described = [
        f"- {name}: {text}"
        for name, text in guide.BLOCK_DESCRIPTIONS.items()
        if name in shared
    ]
    others = [
        p.name
        for p in new
        if p.source != shared_key or p.name not in guide.BLOCK_DESCRIPTIONS
    ]
    lines = list(described)
    if others:
        lines.append(f"- Also new, see the technical details: {', '.join(others)}")
    if described:
        lines += ["", guide.REVERSIBLE]
    return lines


def report(
    plans: list[BlockPlan],
    markets: MarketPlan,
    commits: dict[Path, list[str]],
    offer_language: bool,
    rules: list[RulesPlan],
    shared_key: str,
) -> None:
    adds = [f"    Marketplace {name}: {source}" for name, source in markets.add]
    adds += [f"    Rules: {r.link} -> {r.target}" for r in rules if r.add]
    adds += [
        f"    {p.name}: Plugin {plugin}" for p in plans for plugin in p.add_plugins
    ]
    adds += [
        f"    {p.name}: {'.'.join(e['path'])} = {show(e['value'])}"
        for p in plans
        for e in p.add_scalars
    ]
    adds += list_lines([(p.name, p.add_items) for p in plans], "+=")
    removes = [f"    {p.name} (building block)" for p in plans if p.gone]
    removes += [f"    Marketplace {name}" for name in markets.remove]
    removes += [f"    Rules: {r.link}" for r in rules if r.remove]
    removes += [f"    Rules: {r.link} (already gone)" for r in rules if r.vanished]
    removes += [
        f"    {p.name}: Plugin {plugin}" for p in plans for plugin in p.remove_plugins
    ] + [
        f"    {p.name}: Plugin {plugin} (already gone)"
        for p in plans
        for plugin in p.vanished_plugins
    ]
    removes += (
        [
            f"    {p.name}: {'.'.join(e['path'])}"
            for p in plans
            for e in p.remove_scalars
        ]
        + [
            f"    {p.name}: {'.'.join(e['path'])} (already gone)"
            for p in plans
            for e in p.vanished
        ]
        + list_lines([(p.name, p.remove_items) for p in plans], "-=")
    )
    changed = [
        f"    {p.name}: {'.'.join(e['path'])}: is {show(have)}, "
        f"the building block had {show(e['value'])}. Left as it is."
        for p in plans
        for e, have in p.kept_changed
    ]
    changed += [
        f"    Rules: {r.link}: is {r.kept_changed}. Left as it is."
        for r in rules
        if r.kept_changed
    ]
    conflicts = [
        f"    {p.name}: {'.'.join(path)}: is {show(have)}, "
        f"the building block wants {show(want)}. {CONFLICT_HINT}"
        for p in plans
        for path, have, want in p.conflicts
    ]
    conflicts += [
        f"    Rules: {r.link}: is {r.conflict}, the building block wants "
        f"a symlink to {r.target}. Left as it is; remove it and run again."
        for r in rules
        if r.conflict
    ]
    if explained := explanation(plans, shared_key):
        print("What this changes for you:")
        print("\n".join(explained))
        print("\nTechnical details:")
    if any(commits.values()):
        print("new commits:")
        for source, lines in commits.items():
            if lines:
                print(f"    {source}:")
                print("\n".join(f"        {line}" for line in lines))
    if adds:
        print("to add:")
        print("\n".join(adds))
    if removes:
        print("to remove:")
        print("\n".join(removes))
    if changed:
        print("changed by the user:")
        print("\n".join(changed))
    if conflicts:
        print("conflicts:")
        print("\n".join(conflicts))
    if markets.updates:
        print("third-party plugin updates:")
        print("\n".join(f"    {plugin}" for plugin in markets.updates))
    if offer_language:
        print(
            "Offer: language is not set. Ask the user, then set it with --yes --language "
            "<language>, e.g. --language german."
        )
    if (
        not any(commits.values())
        and not markets.has_changes()
        and not any(p.has_changes() for p in plans)
        and not any(r.has_changes() for r in rules)
        and not offer_language
    ):
        print("everything up to date")


def final_report(
    plans: list[BlockPlan],
    markets: MarketPlan,
    set_language: bool,
    rules: list[RulesPlan],
    first: bool,
) -> None:
    """Point to the guide, then say whether to reload plugins or restart."""
    keys = set().union(*(p.changed_keys() for p in plans))
    if set_language:
        keys.add("language")
    restart = [key for key in RESTART_KEYS if key in keys]
    # Rules load at session start (assumed, ticket 16).
    if any(r.add or r.remove for r in rules):
        restart.append("rules")
    plugins = markets.has_changes() or any(p.changes_plugins() for p in plans)
    if restart or keys or plugins:
        if first:
            print("First install: now show the guide (install.py --guide).")
        else:
            print("Guide: /schoinig:guide")
    if restart:
        print(
            "Restart needed: restart this and any other open session "
            f"(changed: {', '.join(restart)})."
        )
    elif keys or plugins:
        print("Now run /reload-plugins in this and any other open session.")


def load_source(path: Path, state: Path, manifest: dict) -> Source:
    """Read what the tree `state` of the source at `path` wants."""
    entry = manifest.get("sources", {}).get(str(path), {})
    return Source(
        path=path,
        fragments=fragments(state, path),
        wanted=wanted_plugins(state, path),
        has_rules=(state / "rules").is_dir(),
        blocks=entry.get("blocks", {}),
        owned_markets=entry.get("marketplaces", []),
        owned_rules=entry.get("rules"),
    )


def source_paths(manifest: dict, extra: str | None) -> list[Path]:
    """This repo, the sources the manifest names, then `extra` if new."""
    paths = [SOURCE]
    for key in manifest.get("sources", {}):
        if Path(key) not in paths:
            paths.append(Path(key))
    if extra:
        path = Path(extra).expanduser().resolve()
        if path not in paths:
            paths.append(path)
    for path in paths:
        if not path.is_dir():
            raise SourceError(f"{path}: not a folder. Nothing changed.")
    return paths


def read_sources(
    paths: list[Path], manifest: dict, dry_run: bool, argv: list[str]
) -> tuple[list[Source], dict[Path, list[str]]]:
    """Fetch every source first, then plan from the upstream or pull."""
    commits = {path: fetch(path) for path in paths}
    if dry_run:
        with tempfile.TemporaryDirectory(prefix="schoinig-claude-") as tmp:
            sources = [
                load_source(path, export_upstream(path, Path(tmp) / str(i)), manifest)
                for i, path in enumerate(paths)
            ]
        return sources, commits
    moved = [path for path in paths if pull(path)]
    if SOURCE in moved:
        # The pull may have changed this script: run the new one.
        sys.stdout.flush()
        os.execv(
            sys.executable,
            [sys.executable, str(SOURCE / "install.py"), *argv],
        )
    return [load_source(path, path, manifest) for path in paths], commits


def merged_markets(sources: list[Source]) -> MarketPlan:
    return MarketPlan(
        add=[m for s in sources for m in s.markets.add],
        remove=[m for s in sources for m in s.markets.remove],
        owned=[m for s in sources for m in s.markets.owned],
        updates=[p for s in sources for p in s.markets.updates],
    )


def write_manifest(
    path: Path,
    manifest: dict,
    sources: list[Source],
    update: Callable[[Source, dict], None],
    incomplete: bool = False,
) -> None:
    """Apply `update(source, entry)` to each source's entry, write if changed.

    `incomplete` marks a first run that failed, so the next one counts as first.
    """
    new_manifest = json.loads(json.dumps(manifest))
    new_manifest.pop("incomplete", None)
    if incomplete:
        new_manifest["incomplete"] = True
    entries = new_manifest.setdefault("sources", {})
    for source in sources:
        update(source, entries.setdefault(source.key, {}))
    if new_manifest != manifest:
        write_json_atomic(path, new_manifest)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="only show the plan")
    mode.add_argument("--yes", action="store_true", help="carry out the plan")
    mode.add_argument(
        "--guide",
        action="store_true",
        help="explain how to work with what is in effect; changes nothing",
    )
    parser.add_argument(
        "--language",
        metavar="LANGUAGE",
        help="with --yes: set language, replacing the current value (owned by the user)",
    )
    parser.add_argument(
        "--source",
        metavar="PATH",
        help="add another source; later runs include it without the argument",
    )
    if argv is None:
        argv = sys.argv[1:]
    args = parser.parse_args(argv)
    if args.language and not args.yes:
        parser.error("--language only works together with --yes")

    config = config_dir()
    settings_path = config / "settings.json"
    if args.guide:
        try:
            plugins, guard_ready = active_plugins()
        except PluginError as error:
            print(error, file=sys.stderr)
            return 1
        settings = read_json(settings_path)
        print(guide.render(settings, plugins, guard_ready, str(settings_path)))
        return 0

    manifest_path = config / "schoinig-claude" / "manifest.json"
    manifest = read_json(manifest_path)

    try:
        paths = source_paths(manifest, args.source)
        sources, commits = read_sources(paths, manifest, args.dry_run, argv)
    except SourceError as error:
        print(error, file=sys.stderr)
        return 1

    needs_cli = any(
        s.wanted.plugins
        or s.owned_markets
        or any(b.get("plugins") for b in s.blocks.values())
        for s in sources
    )
    try:
        installed, present = plugin_state() if needs_cli else (set(), set())
    except PluginError as error:
        print(error, file=sys.stderr)
        return 1

    # (source, name, fragment, owned) for every block, active or gone
    every: list[tuple[Source, str, dict, bool]] = []
    for s in sources:
        # blocks in the manifest with neither fragment nor plugin get an empty one
        wanted = {
            **s.fragments,
            **{n: {} for n in s.wanted.plugins if n not in s.fragments},
        }
        every += [(s, name, fragment, False) for name, fragment in wanted.items()]
        every += [(s, name, {}, True) for name in s.blocks if name not in wanted]

    known_items = [
        entry
        for s in sources
        for block in s.blocks.values()
        for entry in [*block.get("items", []), *block.get("declined", [])]
    ]

    def plan_all(settings: dict) -> list[BlockPlan]:
        first = [
            plan_block(
                name,
                fragment,
                settings,
                s.blocks.get(name, {}),
                settings,
                known_items,
            )
            for s, name, fragment, _ in every
        ]
        # Plan additions against settings with all removals done, so an
        # active block takes over an entry a removed block gives up.
        cleared = json.loads(json.dumps(settings))
        for plan in first:
            remove_entries(cleared, plan)
        plans = []
        for before, (s, name, fragment, gone) in zip(first, every):
            owned = s.blocks.get(name, {})
            plan = plan_block(name, fragment, cleared, owned, settings, known_items)
            plan.source = s.key
            plan.remove_scalars = before.remove_scalars
            plan.remove_items = before.remove_items
            plan.kept_changed = before.kept_changed
            plan.vanished = before.vanished
            plan.gone = gone
            plan.new = not gone and name not in s.blocks
            plan_plugins(
                plan,
                s.wanted.plugins.get(name, []),
                s.blocks.get(name, {}).get("plugins", []),
                installed,
            )
            plans.append(plan)
        return plans

    settings = read_json(settings_path)
    plans = plan_all(settings)
    for s in sources:
        s.markets = plan_markets(s.wanted, s.owned_markets, present, installed, plans)
    markets = merged_markets(sources)
    taken = False
    for s in sources:
        s.rules = plan_rules(
            config / RULES_LINK,
            s.path / "rules" if s.has_rules else None,
            s.owned_rules is not None,
            paths,
            taken and s.has_rules,
        )
        taken = taken or s.rules.owned
    rules = [s.rules for s in sources]
    # A fragment that sets `language` owns it: no offer, no --language.
    fragment_language = any(
        "language" in fragment for s in sources for fragment in s.fragments.values()
    )
    # A failed first run leaves a manifest marked incomplete.
    first_run = not manifest_path.exists() or manifest.get("incomplete", False)
    offer_language = (
        args.dry_run
        and first_run
        and lookup(settings, ["language"]) is _MISSING
        and not fragment_language
    )
    report(plans, markets, commits, offer_language, rules, sources[0].key)
    if args.dry_run:
        added = [plugin for plan in plans for plugin in plan.add_plugins]
        if any(plugin.startswith("mattpocock-skills@") for plugin in added):
            print(guide.SKILL_NOTE)
        return 0

    # The CLI writes enabledPlugins and extraKnownMarketplaces itself, so it
    # runs before settings.json is read for the merge.
    done = {
        (s.key, n): list(b.get("plugins", []))
        for s in sources
        for n, b in s.blocks.items()
    }
    for s in sources:
        s.kept_markets = [
            m for m in s.owned_markets if m in s.markets.owned or m in s.markets.remove
        ]
    try:
        apply_plugins(plans, sources, done)
    except PluginError as error:
        print(error, file=sys.stderr)

        def keep_done(source: Source, entry: dict) -> None:
            new_blocks = entry.setdefault("blocks", {})
            for (key, name), have in done.items():
                if key != source.key:
                    continue
                block = new_blocks.setdefault(name, {"scalars": [], "items": []})
                block.pop("plugins", None)
                if have:
                    block["plugins"] = have
                elif not any(block.get(k) for k in ("scalars", "items", "declined")):
                    del new_blocks[name]
            entry["marketplaces"] = source.kept_markets

        write_manifest(manifest_path, manifest, sources, keep_done, first_run)
        return 1

    for rule in rules:
        apply_rules(rule)

    # Read settings.json fresh right before writing; another session may
    # have changed it since the plan was shown.
    settings = read_json(settings_path)
    plans = plan_all(settings)
    set_language = False
    language_note = ""
    if args.language and fragment_language:
        print("a building block sets language, --language is ignored.", file=sys.stderr)
    elif args.language:
        set_language = lookup(settings, ["language"]) != args.language
        state = "set to" if set_language else "already"
        language_note = f"Language: {state} {show(args.language)}"
    if set_language or any(p.changes_settings() for p in plans):
        for plan in plans:
            remove_entries(settings, plan)
        for plan in plans:
            add_entries(settings, plan)
        if set_language:
            # The user's value: not recorded in the manifest.
            settings["language"] = args.language
        write_json_atomic(settings_path, settings)

    def record(source: Source, entry: dict) -> None:
        new_blocks = entry.setdefault("blocks", {})
        for plan in plans:
            if plan.source != source.key:
                continue
            if plan.gone:
                new_blocks.pop(plan.name, None)
            else:
                new_blocks[plan.name] = plan.owned()
        if source.markets.owned or "marketplaces" in entry:
            entry["marketplaces"] = source.markets.owned
        if source.rules.owned:
            entry["rules"] = str(source.rules.link)
        else:
            entry.pop("rules", None)

    write_manifest(manifest_path, manifest, sources, record)
    if language_note:
        print(language_note)
    final_report(plans, markets, set_language, rules, first_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
