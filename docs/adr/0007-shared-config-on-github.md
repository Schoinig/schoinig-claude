# The shared config is published on GitHub

The shared config is meant for others to install, so its repository `schoinig-claude` is public on GitHub and carries its own marketplace `schoinig`. Users clone it and add the clone as a local marketplace, so plugins load in place.

The personal layer stays private and is not affected. Submitting to Anthropic's official or community marketplace was set aside: those copy plugins into a versioned cache, which does not fit an installer that reads fragments from a checkout.
