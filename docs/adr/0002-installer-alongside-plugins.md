# A slim installer alongside plugins

Deviates from Pocock: he ships everything as one Claude Code plugin.

Skills, hooks and agents ship as plugins from a marketplace, installed through the `claude plugin` CLI. A slim installer handles what a plugin cannot carry: rules and fragments of `settings.json`. Managed drop-ins are not used.
