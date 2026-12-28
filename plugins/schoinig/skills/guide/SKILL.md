---
name: guide
description: Explain how to work with this configuration and what behaves differently, limited to what is in effect for the user.
disable-model-invocation: true
---

Show the user how to work with schoinig-claude. Talk to the user in their language. This skill changes nothing.

1. **Find the checkout.** Run `claude plugin marketplace list --json` and take the `path` of the entry named `schoinig`. If there is none, say that the marketplace `schoinig` must be added from a local clone (see the README of schoinig-claude), then stop.
2. **Get the guide.** Run `python3 <path>/install.py --guide`. On a non-zero exit, show stderr and stop.
3. **Present it.** Give the whole output in the user's language, with the same sections and order. Keep commands, settings keys and paths unchanged. The output already covers only what is in effect: add no restrictions or advice of your own.
4. **Offer more.** End with one offer: explain one of the points, or walk through the matching route with a task of the user's own. If the output has no routes, offer only the first.
