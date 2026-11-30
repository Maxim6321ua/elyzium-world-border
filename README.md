# World Border — Elyzium

Invisible wall at the ocean edge: the last water chunk is visible but you can't swim past it.

> 🇺🇦 Невидима стіна на краю океану: крайній чанк води видно, але за нього не заплисти

Part of the **Elyzium Network** plugin set by Timoxa Craft Studio (Minecraft Bedrock, [Endstone](https://github.com/EndstoneMC/endstone)).

## Features
- see description above

## Install
1. Download `endstone_world_border-1.0.0-py3-none-any.whl` from the latest **Release** of this repo.
2. Put the `.whl` file into the `plugins/` folder of your Endstone server.
3. Restart the server. The config appears in `plugins/world_border/config.toml` (the plugin data folder) on first start.

Requirements: Endstone 0.11+, Bedrock Dedicated Server 1.26.60+, Python 3.10+.

### Works with
- none

## Commands
- `/border status`
- `/border apply`
- `/border clear`
- `/border water`

## Permissions
| Permission | Description | Default |
|---|---|---|
| `world_border.admin` | Поставити або прибрати стіну на краю світу | False |

## Languages
Texts are lang keys `ely.*`: Ukrainian for players whose game is in Ukrainian, English for everyone else. Server-side texts come from the bundled `lang.json`; forms and chat texts sent as translatable keys need the **Elyzium Texts** resource pack (repo `elyzium-i18n`, or the `elyzium-leaderboards-pack` RP).


## Build from source
```bash
pip install build
python -m build --wheel
```
The wheel is written to `dist/`.

---
Private repository of Timoxa Craft Studio. Version 1.0.0.
