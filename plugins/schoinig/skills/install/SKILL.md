---
name: install
description: Install, update and remove the building blocks of schoinig-claude with install.py, after one confirmation.
disable-model-invocation: true
argument-hint: '[path of a second source]'
---

Run the installer of schoinig-claude for the user. Talk to the user in their language. Never run `sudo`, never edit `settings.json` yourself: only `install.py` writes it.

Argument: `$ARGUMENTS` (optional path of a second source; empty means none).

1. **Prerequisites.** Run `command -v git python3 jq; claude --version`.
    - If `git`, `python3` or `jq` is missing, tell the user to run `! sudo apt install <missing packages>` themselves, then stop.
    - If the version is older than 2.1.345, say so with the found version and suggest `claude update`, then stop.
2. **Find the checkout.** Run `claude plugin marketplace list --json` and take the `path` of the entry named `schoinig`. If there is none, say that the marketplace `schoinig` must be added from a local clone (see the README of schoinig-claude), then stop. Run the installer from that path, never from the plugin cache.
3. **Plan.** Run `python3 <path>/install.py --dry-run`, adding `--source <argument>` if an argument was given. Show its whole output in one message, in a code block. On a non-zero exit, show stderr and stop.
4. **Ask once.** If the output says `everything up to date`, tell the user everything is up to date and stop without asking. Otherwise, if the output has a line starting with `Note:`, first repeat that line in the user's language, directly before the question. Then ask exactly one question with these options, worded in the user's language:
    - Run
    - Run and set `language` (only if the output has a line starting with `Offer: language`; propose the language the user writes in, such as `german`, and let them name another)
    - Cancel
5. **Run.** Unless the user cancelled, run `python3 <path>/install.py --yes` with the same `--source` and, if chosen, `--language <value>`. Show the output, then act on its last lines:
    - `First install:`: run `python3 <path>/install.py --guide` and give its whole output in the user's language, with commands, settings keys and paths unchanged and no restrictions or advice of your own. Then offer to explain one of the points or, if the output has routes, to walk through the matching one with a task of the user's own.
    - `Guide:`: pass that line on.
    - A line about `/reload-plugins` or `Restart needed`: end your message with it, after the guide and the offer. Without such a line nothing needs reloading.
