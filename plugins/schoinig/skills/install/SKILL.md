---
name: install
description: Install, update and remove the building blocks of schoinig-claude with install.py, after one confirmation.
disable-model-invocation: true
argument-hint: '[path of a second source]'
---

Run the installer of schoinig-claude for the user. Talk to the user in the language they chose in step 4, otherwise in the one they write in. Never run `sudo`, never edit `settings.json` yourself: only `install.py` writes it.

Argument: `$ARGUMENTS` (optional path of a second source; empty means none).

1. **Prerequisites.** Run `command -v git python3 jq; claude --version`.
    - If `git`, `python3` or `jq` is missing, tell the user to run `! sudo apt install <missing packages>` themselves, then stop.
    - If the version is older than 2.1.345, say so with the found version and suggest `claude update`, then stop.
2. **Find the checkout.** Run `claude plugin marketplace list --json` and take the `path` of the entry named `schoinig`. If there is none, say that the marketplace `schoinig` must be added from a local clone (see the README of schoinig-claude), then stop. Run the installer from that path, never from the plugin cache.
3. **Plan.** Run `python3 <path>/install.py --dry-run`, adding `--source <argument>` if an argument was given. On a non-zero exit, show stderr and stop. If the output says `everything up to date`, tell the user everything is up to date and stop without asking.
4. **Language.** Only if the output has a line starting with `Offer: language`: before you show anything of the plan, ask with the `AskUserQuestion` tool in which language Claude should answer from now on. Word the question in English and German. Options: `Deutsch`, `English` and "Don't set / Nicht festlegen"; the dialog itself adds a free text field for any other language. Never guess the language and never skip this question. The value for `--language` is the English name in lower case, such as `german`. If they chose not to set one, leave `--language` out.
5. **Show the plan.** One message, in this order:
    - If the output starts with `What this changes for you:`, that part up to `Technical details:`, in the user's language, with commands and names unchanged and nothing added.
    - The line starting with `Note:`, if there is one, in the user's language.
    - The rest of the output unchanged in a code block, without the `Offer:` and `Note:` lines.
6. **Ask once.** Ask with `AskUserQuestion`, in the user's language, whether to install. Options: install, cancel. If a language was chosen, name it in the question.
7. **Run.** Unless the user cancelled, run `python3 <path>/install.py --yes` with the same `--source` and, if chosen, `--language <value>`. If it exits non-zero, show its whole output, say that the installation is incomplete and stop. Otherwise say in one or two sentences what happened, including the value of the line `Language:` if there is one, and show warnings and conflicts in full. Then act on the last lines of the output:
    - `First install:`: run `python3 <path>/install.py --guide` and give its whole output in the user's language, with commands, settings keys and paths unchanged and no restrictions or advice of your own. Then offer to explain one of the points or, if the output has routes, to walk through the matching one with a task of the user's own.
    - `Guide:`: pass that line on.
    - A line about `/reload-plugins` or `Restart needed`: end your message with it, after the guide and the offer. Without such a line nothing needs reloading.

If `AskUserQuestion` is not available, ask the same questions in plain text and wait for the answer.
