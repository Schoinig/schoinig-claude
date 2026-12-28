#!/usr/bin/env bash
# Status line for Claude Code: JSON on stdin, in the shape a statusLine command
# gets it (hooks/register.tsx writes it), one line on stdout:
# model, repo or folder, branch, changes, cost, then bars for context and
# limits (limits only when present) at the right edge, or on a second line if
# the window is too narrow. Git data comes from git, everything else from the
# JSON.
set -uo pipefail

dim=$'\e[2m'
bold=$'\e[1;34m'
off=$'\e[0m'
gap='   '

input=$(cat)

# One jq call, one value per line.
{
    IFS= read -r dir
    IFS= read -r model
    IFS= read -r cost
    IFS= read -r gauges
} < <(LC_ALL=C jq -r '
    # round first, so 999990 reads 1M, not 1000k
    def short: (. / 100 | round / 10) as $k
        | if $k >= 1000 then "\(. / 100000 | round / 10)M"
        elif . >= 1000 then "\($k)k"
        else tostring end;
    def dollars: (. * 100 | round) as $c
        | "$\($c / 100 | floor).\($c % 100 | tostring | if length < 2 then "0" + . else . end)";
    def colour: if . > 80 then 31 elif . >= 50 then 33 else 32 end;
    def bar: ([[(. / 10 | round), 0] | max, 10] | min) as $n
        | [range(10) | if . < $n then "█" else "░" end] | join("");
    def gauge($label; $suffix):
        "\($label) \u001b[\(colour)m\(bar) \(round)%\u001b[0m"
        + if $suffix == "" then "" else "\u001b[2m \($suffix)\u001b[0m" end;
    def reset_time($format): (.resets_at | numbers | "↻\(strflocaltime($format))") // "";
    def limit($label; $suffix):
        .used_percentage | numbers | gauge($label; $suffix);
    (.workspace.current_dir // .cwd // ""),
    (.model.display_name // ""),
    (.cost.total_cost_usd // 0 | dollars),
    ([
        (.context_window // {} | select(.context_window_size) as $w
            | ($w.used_percentage // 0)
            | gauge("Context"; "(\($w.total_input_tokens // 0 | short)/\($w.context_window_size | short))")),
        (.rate_limits.five_hour // empty | limit("5h"; reset_time("%H:%M"))),
        (.rate_limits.seven_day // empty | limit("Week"; reset_time("%-d %b"))),
        (.rate_limits.spend_limit // empty | limit("Spend"; ""))
    ] | join("   "))
' <<<"$input")

parts=()
[[ -n $model ]] && parts+=("$bold◆ $model$off")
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
    changes=$(git -C "$dir" --no-optional-locks status --porcelain 2>/dev/null | awk '
        function add(n, word) { if (n) text = text (text ? ", " : "") n " " word }
        /^\?\?/ { new++; next }
        /^(DD|AA|.U|U.)/ { conflicted++; next }
        { if (substr($0, 1, 1) != " ") staged++; if (substr($0, 2, 1) != " ") modified++ }
        END {
            add(conflicted, "conflicted"); add(staged, "staged"); add(modified, "modified"); add(new, "new")
            print text ? text : "clean"
        }')
    parts+=("📁 $repo" "⎇ $branch" "$changes")
elif [[ -n $dir ]]; then
    parts+=("📁 $(basename "$dir")")
fi
parts+=("$dim$cost$off")

line=${parts[0]}
for part in "${parts[@]:1}"; do
    line+=$gap$part
done
if [[ -n $gauges ]]; then
    space=${#gap}
    if [[ ${COLUMNS:-} =~ ^[1-9][0-9]*$ ]]; then
        # jq counts characters in any locale. The folder emoji is two columns
        # wide, and Claude Code needs four columns for its own spacing.
        used=$(jq -nr --arg text "$line$gauges" '
            $text | gsub("\u001b\\[[0-9;]*m"; "")
            | length + ([match("📁"; "g")] | length)')
        space=$((COLUMNS - 4 - used))
    fi
    if ((space < ${#gap})); then
        line+=$'\n'$gauges
    else
        printf -v pad '%*s' "$space" ''
        line+=$pad$gauges
    fi
fi
printf '%s\n' "$line"
