#!/usr/bin/env bash
# Status line for Claude Code: statusLine JSON on stdin, one line on stdout.
# Context, tokens, limits (only when present) and cost come from the JSON;
# repo, branch and staged/unstaged/untracked counts from git.
set -uo pipefail

input=$(cat)

# One jq call: the directory on the first line, the session part on the second.
{
    IFS= read -r dir
    IFS= read -r session
} < <(jq -r '
    # round first, so 999990 reads 1M, not 1000k
    def short: (. / 100 | round / 10) as $k
        | if $k >= 1000 then "\(. / 100000 | round / 10)M"
        elif . >= 1000 then "\($k)k"
        else tostring end;
    def pct: "\(round)%";
    def dollars: (. * 100 | round) as $c
        | "$\($c / 100 | floor).\($c % 100 | tostring | if length < 2 then "0" + . else . end)";
    (.workspace.current_dir // .cwd // ""),
    ([
        (.context_window // {} | select(.context_window_size) as $w
            | [($w.used_percentage // empty | pct),
               "\($w.total_input_tokens // 0 | short)/\($w.context_window_size | short)"]
            | join(" ")),
        (.rate_limits.five_hour.used_percentage // empty | "5h \(pct)"),
        (.rate_limits.seven_day.used_percentage // empty | "7d \(pct)"),
        (.rate_limits.spend_limit.used_percentage // empty | "spend \(pct)"),
        (.cost.total_cost_usd // 0 | dollars)
    ] | join(" · "))
' <<<"$input")

line=$session
if [[ -n $dir ]] && top=$(git -C "$dir" --no-optional-locks rev-parse --show-toplevel 2>/dev/null); then
    # In a worktree the common dir is the main repo's .git: name the main repo.
    common=$(git -C "$dir" --no-optional-locks rev-parse --path-format=absolute --git-common-dir 2>/dev/null)
    if [[ $common == */.git ]]; then
        repo=$(basename "$(dirname "$common")")
    else
        repo=$(basename "$top")
    fi
    branch=$(git -C "$dir" --no-optional-locks branch --show-current 2>/dev/null)
    if [[ -z $branch ]]; then
        branch="@$(git -C "$dir" --no-optional-locks rev-parse --short HEAD 2>/dev/null)"
    fi
    counts=$(git -C "$dir" --no-optional-locks status --porcelain 2>/dev/null | awk '
        /^\?\?/ { u++; next }
        { if (substr($0, 1, 1) != " ") s++; if (substr($0, 2, 1) != " ") m++ }
        END { printf "+%d ~%d ?%d", s, m, u }')
    line="$line · $repo $branch $counts"
fi
printf '%s\n' "$line"
