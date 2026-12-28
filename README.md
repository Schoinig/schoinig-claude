# schoinig-claude

A modular Claude Code configuration made of building blocks (plugins and settings
fragments). The installer `install.py` installs, updates and removes them in one run. It
only changes what it owns and keeps track of that in
`~/.claude/schoinig-claude/manifest.json`. Values you set yourself stay as they are.

## Requirements

- Claude Code 2.1.345 or later
- `git` and `python3` (on Debian/Ubuntu: `sudo apt install git python3`)

## Install

1. Clone the repository. Leave the checkout where it is afterwards, because plugins and
   scripts load directly from it:

    ```bash
    git clone https://github.com/Schoinig/schoinig-claude.git ~/schoinig-claude
    ```

2. In a Claude Code session, add the checkout as a marketplace and install the bootstrap
   plugin:

    ```text
    /plugin marketplace add ~/schoinig-claude
    /plugin install schoinig@schoinig
    /reload-plugins
    ```

3. Run `/schoinig:install`. The skill shows the plan, asks once and then installs. On the
   first run it offers to set `language`. At the end it tells you whether
   `/reload-plugins` is enough or open sessions need a restart.

## Update

Run `/schoinig:install` again. The installer fetches new commits (`git pull --ff-only`)
and shows them together with the plan. The bootstrap plugin is updated along with the
rest.

## Add a second source

Keep your own building blocks, such as a personal layer, in another repository with the
same layout (`fragments/`, `plugins/`, `.claude-plugin/marketplace.json`) and add it once
with `/schoinig:install <path>`. The installer remembers the source in the manifest, so
later runs include it without the argument. If the source has a `rules/` folder, the
installer creates `~/.claude/rules/personal` as a symlink to it. If something else is
already there, it is left alone and reported as a conflict.

## Remove a building block

Delete the plugin folder (`plugins/<name>/`) or the settings fragment
(`fragments/<name>.json`), commit, push to the upstream, then run `/schoinig:install`.
Local commits missing from the upstream and uncommitted changes stop the installer before
it changes anything. It removes everything this building block added. Values you have
changed since then are left alone and reported.

## Development

`CLAUDE.md` lists the test and lint commands and how to set up the Git pre-commit hook.
