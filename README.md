# schoinig-claude

Modulare Claude-Code-Konfiguration aus building blocks (Plugins und settings fragments).
Der installer `install.py` installiert, aktualisiert und entfernt sie in einem Lauf. Er
ändert nur, was ihm gehört, und merkt sich das in
`~/.claude/schoinig-claude/manifest.json`. Werte, die du selbst gesetzt hast, bleiben stehen.

## Voraussetzungen

- Claude Code ab 2.1.345
- `git` und `python3` (unter Debian/Ubuntu: `sudo apt install git python3`)

## Installieren

1. Klonen. Der Checkout bleibt danach an seinem Ort, denn Plugins und Skripte laden
   direkt von dort:

    ```bash
    git clone https://github.com/Schoinig/schoinig-claude.git ~/schoinig-claude
    ```

2. In einer Claude-Code-Session den Checkout als Marketplace hinzufügen und das
   bootstrap plugin installieren:

    ```text
    /plugin marketplace add ~/schoinig-claude
    /plugin install schoinig@schoinig
    /reload-plugins
    ```

3. `/schoinig:install` ausführen. Der Skill zeigt den Plan, fragt einmal nach und
   installiert dann. Beim ersten Lauf bietet er an, `language` zu setzen. Am Ende sagt er,
   ob `/reload-plugins` reicht oder offene Sessions neu starten müssen.

## Aktualisieren

`/schoinig:install` erneut ausführen. Der installer holt neue Commits
(`git pull --ff-only`) und zeigt sie zusammen mit dem Plan. Das bootstrap plugin
aktualisiert sich dabei mit.

## Eine zweite source

Eigene building blocks, etwa einen personal layer, in einem weiteren Repo mit demselben
Layout (`fragments/`, `plugins/`, `.claude-plugin/marketplace.json`) halten und einmal
mit `/schoinig:install <pfad>` aufnehmen. Der installer merkt sich die source im
manifest; spätere Läufe nehmen sie ohne Argument mit. Hat die source einen Ordner
`rules/`, legt er `~/.claude/rules/personal` als Symlink dorthin an. Steht dort schon
etwas anderes, bleibt es stehen und wird als Konflikt gemeldet.

## Einen building block entfernen

Den Ordner des Plugins (`plugins/<name>/`) oder das settings fragment
(`fragments/<name>.json`) löschen, committen und in den Upstream pushen, dann
`/schoinig:install` ausführen. Lokale Commits, die im Upstream fehlen, und uncommittete
Änderungen halten den installer an, bevor er etwas ändert. Er entfernt alles, was dieser
building block eingetragen hat. Werte, die du seitdem geändert hast, bleiben stehen und
werden gemeldet.

## Entwickeln

Test- und Lint-Befehle sowie die Einrichtung des Git-pre-commit stehen in `CLAUDE.md`.
