#!/usr/bin/env bash
# PreToolUse hook on Bash: run Pocock's block-dangerous-git.sh from the
# installed mattpocock-skills plugin, unchanged (ADR 0005). Without it,
# block every git command and let everything else through.
set -uo pipefail

INPUT=$(cat)
PLUGINS_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/plugins"
SCRIPT_IN_PLUGIN="git-guardrails-claude-code/scripts/block-dangerous-git.sh"

# Root of the loaded mattpocock-skills: a directory marketplace loads from
# its folder (installPath is a stale cache copy there), others from installPath.
plugin_root() {
  jq -r --slurpfile markets "$PLUGINS_DIR/known_marketplaces.json" '
    .plugins | to_entries[]
    | select(.key | startswith("mattpocock-skills@"))
    | (.key | sub("^[^@]*@"; "")) as $mkt
    | .value[] | select(.scope == "user")
    | if $markets[0][$mkt].source.source == "directory"
      then $markets[0][$mkt].installLocation + "/"
           + .entryDeclarations.relativeSource
      else .installPath
      end
  ' "$PLUGINS_DIR/installed_plugins.json" 2>/dev/null | head -n 1
}

block_git() {
  # Without jq, match the raw hook JSON: blocking too much is the safe side.
  local command=$INPUT
  if command -v jq >/dev/null; then
    command=$(printf '%s' "$INPUT" | jq -r '.tool_input.command // ""')
  fi
  if printf '%s' "$command" | grep -qE '(^|[^[:alnum:]_.-])git([^[:alnum:]_.-]|$)'; then
    echo "BLOCKED: git-guardrails cannot run block-dangerous-git.sh from mattpocock-skills ($1), so every git command is blocked. Install or repair mattpocock-skills." >&2
    exit 2
  fi
  exit 0
}

# The hook JSON with "git <subcommand>" spelled the way Pocock's patterns expect:
# quotes around git, global options (-C path, -c key=value, --git-dir=path, ...),
# extra spaces and line continuations between the two are dropped.
plain_input() {
  printf '%s' "$INPUT" | jq '
    "(?:\"(?:[^\"\\\\]|\\\\.)*\"|\u0027[^\u0027]*\u0027|\\\\.|[^\\s\"\u0027\\\\;&|])+" as $value
    | "(?:-C|-c|--git-dir|--work-tree|--namespace|--config-env|--attr-source)\\s+" as $with_value
    | "(?:\($with_value)\($value)|--?[A-Za-z][\\w-]*(?:=\($value))?)" as $option
    | .tool_input.command |= (
        gsub("\\\\\n"; " ")
        | gsub("(?<![\\w.-])git[\"\u0027]?(?:\\s+\($option))*\\s+"; "git ")
      )'
}

command -v jq >/dev/null || block_git "jq is missing"

root=$(plugin_root)
[ -n "$root" ] || block_git "not found in $PLUGINS_DIR/installed_plugins.json"
for script in "$root"/skills/*/"$SCRIPT_IN_PLUGIN"; do
  if [ -f "$script" ]; then
    printf '%s' "$INPUT" | bash "$script" || exit $?
    plain=$(plain_input) || block_git "the command could not be parsed"
    printf '%s' "$plain" | bash "$script"
    exit $?
  fi
done
block_git "not found under $root"
