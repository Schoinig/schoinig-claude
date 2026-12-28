# Remove building blocks via an ownership manifest

To remove a building block, the user deletes its folder and runs the installer again. The installer then takes out exactly the `settings.json` entries and rule files that its ownership manifest assigns to that block. Entries the user wrote by hand stay untouched. The only exception is an explicit `--language <value>`: it replaces a `language` the user set, because the user has just chosen it. We chose this over reading entries back by content, because that cannot tell our entries apart from identical ones the user wrote.

A list entry of ours that the user deleted moves in the manifest from `items` to `declined`. The installer does not add it again, not even through another building block, and no longer owns it: if the user writes it back by hand, it is theirs. It only notices what the settings look like when it runs with `--yes`, so an entry deleted and written back between two such runs still counts as ours.
