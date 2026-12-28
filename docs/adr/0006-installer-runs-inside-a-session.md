# The installer runs inside a Claude Code session

Replaces the earlier decision to run the installer only outside a session. For convenience, the user installs and updates the configuration from a running session: the bootstrap plugin `schoinig` (marketplace `schoinig`) brings the skill `/schoinig:install`, which runs `install.py --dry-run`, shows the plan in the chat, asks once (on the first run after a separate question about the language) and then runs `install.py --yes`.

Running sessions watch `settings.json`, and known bugs make concurrent writes risky: `deny`/`ask` rules silently drop while the file is invalid, and replacing it with a briefly unreadable file costs a session its user settings until restart. The installer avoids both causes rather than the session: it reads fresh, writes a temp file with final permissions, `fsync`s, replaces atomically and reads back to check. It no longer refuses to run while a session is open; its final report says when `/reload-plugins` is enough and when to restart this and other open sessions (`model`, `effortLevel`).

The cost: the safety rests on the write strategy and on fixes in Claude Code, not on avoiding the race. A practical test in a logged-in session checks that `deny`/`ask` survive and nothing is rolled back before the cutover.
