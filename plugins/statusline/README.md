# statusline

A line under the permission mode line ("auto mode on"): model, repo, branch, changes, cost, context and limits. `statusline.sh` writes the text, the mod in `hooks/register.tsx` feeds it the session's figures and draws the result.

It does not use the `statusLine` setting: Claude Code draws that one above the mode line, and in its fullscreen layout keeps a row there even if a mod hides it. A `statusLine` of your own stays where it is.

The mod understands the escape codes `statusline.sh` writes: reset, bold, dim, and red, green, yellow and blue, drawn in the theme colors `error`, `success`, `warning` and `ide`. Needs `bash`, `jq` and `git`; if the script fails, no line is drawn.

Test: `claude plugin test plugins/statusline`
