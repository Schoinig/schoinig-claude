"""A stand-in for `claude plugin …`, put first on PATH by the tests.

State and call log live in $FAKE_CLAUDE_DIR: `state.json` holds the added
marketplaces and installed plugins, `calls.jsonl` one argv per line. Like
the real CLI it writes `extraKnownMarketplaces` and `enabledPlugins` into
settings.json. `state.json` may name remote sources (`remotes`), ids whose
install fails (`fail`) and disabled ids (`disabled`).
"""

import json
import os
import sys
from pathlib import Path

STATE_DIR = Path(os.environ["FAKE_CLAUDE_DIR"])
STATE = STATE_DIR / "state.json"


def load() -> dict:
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    state.setdefault("marketplaces", {})
    state.setdefault("installed", [])
    return state


def save(state: dict) -> None:
    STATE.write_text(json.dumps(state))


def edit_settings(change) -> None:
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    config = Path(env) if env else Path.home() / ".claude"
    path = config / "settings.json"
    settings = json.loads(path.read_text()) if path.exists() else {}
    change(settings)
    config.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings))


def fail(message: str) -> int:
    print(f"✘ {message}", file=sys.stderr)
    return 1


def main(argv: list[str]) -> int:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with (STATE_DIR / "calls.jsonl").open("a") as log:
        log.write(json.dumps(argv) + "\n")
    state = load()
    args = [a for a in argv if a not in ("--json", "--scope", "user", "-y")]
    if args[:1] != ["plugin"]:
        return fail(f"unknown command {argv}")
    args = args[1:]

    if args == ["marketplace", "list"]:
        print(
            json.dumps(
                [{"name": n, "path": s} for n, s in state["marketplaces"].items()]
            )
        )
        return 0
    if args == ["list"]:
        disabled = state.get("disabled", [])
        print(
            json.dumps(
                [
                    {
                        "id": i,
                        "scope": "synced" if i.endswith("@synced") else "user",
                        "enabled": i not in disabled,
                    }
                    for i in state["installed"]
                ]
            )
        )
        return 0
    if args[:2] == ["marketplace", "add"]:
        src = args[2]
        manifest = Path(src) / ".claude-plugin" / "marketplace.json"
        if manifest.is_file():
            name = json.loads(manifest.read_text())["name"]
        elif src in state.get("remotes", {}):
            name = state["remotes"][src]
        else:
            return fail(f"cannot reach {src}")
        state["marketplaces"][name] = src
        save(state)

        def declare(s):
            known = s.setdefault("extraKnownMarketplaces", {})
            known[name] = {"source": src}

        edit_settings(declare)
        return 0
    if args[:2] == ["marketplace", "remove"]:
        if state["marketplaces"].pop(args[2], None) is None:
            return fail(f"Marketplace '{args[2]}' not found")
        save(state)
        return 0
    if args[:2] == ["marketplace", "update"]:
        return 0 if args[2] in state["marketplaces"] else fail("not found")
    if args[0] == "install":
        plugin_id = args[1]
        if plugin_id in state.get("fail", []):
            return fail(f"Failed to install {plugin_id}")
        if plugin_id.split("@")[1] not in state["marketplaces"]:
            return fail(f"no marketplace for {plugin_id}")
        if plugin_id not in state["installed"]:
            state["installed"].append(plugin_id)
        save(state)
        edit_settings(
            lambda s: s.setdefault("enabledPlugins", {}).update({plugin_id: True})
        )
        return 0
    if args[0] == "uninstall":
        if args[1] not in state["installed"]:
            return fail(f'Plugin "{args[1]}" not found in installed plugins')
        state["installed"].remove(args[1])
        save(state)
        edit_settings(lambda s: s.get("enabledPlugins", {}).pop(args[1], None))
        return 0
    if args[0] == "update":
        if args[1] in state.get("fail", []):
            return fail(f"Failed to update {args[1]}")
        return 0 if args[1] in state["installed"] else fail("not found")
    return fail(f"unknown command {argv}")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
