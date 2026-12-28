# git-guardrails

Blocks every form of push, `reset --hard`, `clean -f`/`-fd`, `branch -D`, `checkout .` and `restore .` before the Bash tool runs them. Commits, `merge`, `rebase`, `pull`, `cherry-pick`, `revert` and `am` stay free.

The plugin is a wrapper (ADR 0005): `hooks/guard.sh` looks up the installed `mattpocock-skills` in `<config>/plugins/installed_plugins.json` on every call and runs `block-dangerous-git.sh` from its skill `git-guardrails-claude-code` unchanged. An update of Pocock's plugin takes effect at once. For a directory marketplace the script comes from the marketplace folder (`known_marketplaces.json` → `installLocation` plus `relativeSource`), otherwise from `installPath`.

Needs `bash` and `jq`. If the script cannot be found, every `git` command is blocked with a message and all other commands run.

Pocock's patterns expect the subcommand right after `git`. The wrapper therefore runs his script a second time on the command without global options, so `git -C path push` and `git -c key=value push` are blocked too.

## Known gaps

It is a guard rail, not a boundary. It sees only the text of the command, so an alias, a variable or a script can still hide one. Options between a subcommand and its dangerous flag (`git reset -q --hard`) and long forms (`git branch --delete --force`) are not matched either.
