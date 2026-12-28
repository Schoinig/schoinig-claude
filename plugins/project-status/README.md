# project-status

When a session starts or after `/clear`, shows the user one line per open effort under `.scratch/<effort>/issues/`: a progress bar, "x von y" and the next ticket. Run outside a repository, it shows a table of the repositories directly below, with their change count. Branch and changes of the current repository are left to the statusline. The text goes out as `systemMessage`, so it costs no context.

A ticket counts if its file has a `Status:` line. `resolved`, `closed`, `done`, `wontfix` and `superseded` count as done. A ticket without a `Status:` value counts as open, as wayfinder tickets are before they are claimed. The next ticket is the first `claimed` one, else the first unblocked `ready-for-agent` or `open` one, else the first unblocked open one. A ticket is unblocked when every number on its `Blocked by:` line belongs to a done ticket. Finished efforts are left out; a repository without open efforts shows nothing, and in the table it gets only its change count.

Needs `python3` and `git`.
