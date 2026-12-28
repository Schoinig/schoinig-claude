# Remove building blocks via an ownership manifest

To remove a building block, the user deletes its folder and runs the installer again. The installer then takes out exactly the `settings.json` entries and rule files that its ownership manifest assigns to that block. Entries the user wrote by hand stay untouched. We chose this over reading entries back by content, because that cannot tell our entries apart from identical ones the user wrote.
