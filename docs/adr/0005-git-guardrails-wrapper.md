# git-guardrails as a wrapper plugin around Pocock's script

Deviates from Pocock: his skill `git-guardrails-claude-code` copies `block-dangerous-git.sh` into `~/.claude/hooks/` and writes the hook into `settings.json`.

Our own plugin `git-guardrails` ships only `hooks/hooks.json` (PreToolUse on Bash) and a small wrapper. On every call the wrapper looks up where `mattpocock-skills` is installed (`~/.claude/plugins/installed_plugins.json`, the entry with `scope: "user"`) and runs the script from there. For a directory marketplace `installPath` points to a stale cache copy, so the wrapper takes `known_marketplaces.json` → `installLocation` plus `entryDeclarations.relativeSource` instead (spike, build ticket 02). So an update of Pocock's plugin takes effect at once, nobody copies anything by hand, and the hook entry never has to be written into `settings.json`. If the wrapper cannot find the script, it blocks every `git` command with a message and lets all other commands through. A test in the repo checks that the path resolves.

Pocock's patterns miss options between `git` and the subcommand, such as `git -C path push`. The wrapper runs his script on the original command and once more on the command without those options, so the script and its list of patterns stay his.

The cost: `installed_plugins.json` is undocumented, and Pocock may move the script. We accept a loud failure on git over a copy that silently goes stale. The installer copying the script on each run was rejected because it only updates after a rerun.

Review this decision after some weeks of real use.
