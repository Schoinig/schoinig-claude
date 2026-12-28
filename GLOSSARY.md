# schoinig-claude

A modular Claude Code configuration that its owner uses and others can install.

## Language

### Configuration

**Building block**:
A unit of the configuration that can be installed and removed on its own: a plugin, an `@skills-dir` folder, or a fragment of rules or settings.
_Avoid_: Component, module, Baustein

**Shared config**:
The building blocks every user installs.
_Avoid_: Config for others, public config

**Personal layer**:
The building blocks and lines meant only for the owner, kept apart from the shared config.
_Avoid_: Private config, personal config

**Ownership manifest**:
The installer's record of which entries in the Claude Code settings and which rule files belong to which building block.
_Avoid_: Install log, lockfile, Besitz-Manifest

**Installer**:
The single command that installs, updates and removes the building blocks.

**Bootstrap plugin**:
The plugin a user adds by hand to get the installer's skill. It is not a building block: the installer never removes it.
_Avoid_: Einstiegs-Plugin, setup plugin

**Source**:
A repository the installer reads building blocks from: the shared config or the personal layer.
_Avoid_: Quelle, layer repo

**Settings fragment**:
A building block made only of entries for the Claude Code settings.
_Avoid_: Settings-Fragment, settings snippet

**Personal rule**:
A rule file of the personal layer that Claude Code loads in every session.
_Avoid_: persönliche Regel, rule fragment

**Cutover**:
The one-time switch from the owner's current configuration to the new one. Building blocks the new configuration replaces stay active until the cutover and are removed during it.
_Avoid_: Migration, Umstieg, switchover

### Safety

**Host write guard**:
The rule that makes Claude ask before it changes a file on the Windows host, outside the WSL distro. Reading the host stays free. Part of the personal layer.
_Avoid_: Edit rule, Distro-Sperre, /mnt rule

**Home network guard**:
The rule that makes Claude ask before it contacts a device in the owner's home network. Part of the personal layer.
_Avoid_: LAN rule, Heimnetz-Regel

### Decisions

**Baseline**:
Matt Pocock's recommendations (skills repo, videos, aihero.dev), taken as the starting point for every decision.
_Avoid_: Grundlinie, default

**Deviation**:
A deliberate departure from the baseline. Every deviation is recorded in an ADR.
_Avoid_: Abweichung, override

**Addition**:
Something the baseline does not cover. It needs an ADR only when it is hard to reverse, surprising without context and the result of a real trade-off.
_Avoid_: Extension, extra
