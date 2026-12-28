# Keep SendMessage and PushNotification enabled

Deviates from Pocock: his settings deny `SendMessage` and `PushNotification` along with the other unused built-in tools.

We deny the rest of his list but keep these two. `SendMessage` continues a subagent with its context intact, and `PushNotification` reports from background sessions. Both are used in the owner's workflow.
