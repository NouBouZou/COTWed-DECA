# Merging mods

Two mods that replace the same game file do not add up: the second one overwrites the first. The **Rebuilder → Mod Merger** tab (also **Tools → Mod Merger**) makes one `dropzone` out of them.

A project must be open: the game's original files are read from it.

1. **Add a mod folder...** for each mod: the folder that holds its `dropzone`, or the `dropzone` itself.
2. Order the list: when two mods change the same thing, **the lower one wins**.
3. Choose an output folder, then **Merge**.
4. Read the report: every conflict is written there. Copy **the content** of the new `dropzone` into the game's, instead of the merged mods.

## What adds up

| Files | How |
|---|---|
| `equipment_data.bin`, `spawn_*.bin` and other trees | object by object and value by value, compatibility lists included |
| `.ee` archives (the player's too) | file by file inside them |
| `string_ids.stringlookup` | the texts each mod adds |
| `equipment_stats_ui.bin` | the rows each mod adds |
| scopes (`.attachtunec`) | the weapons each mod adds |
| player animations (`.asb`, `.afsmb`) | the rate of fire and gestures of each mod's own weapons |
| `global.gdcc` and other tables | byte by byte, only when the size did not change |

Textures, meshes and animation tracks (`.ban`) cannot be mixed: one mod wins, and the report says so. The same goes for a mod that changes the animations of the game's weapons instead of adding its own. When two mods bring two versions of the same weapon (a pack and the next version of one of its weapons), the lower one wins for that weapon, and the animations of the other weapons stay.

Your own mods made with COTWed DECA add up better when their weapons and ammunition are in **one** `.cotwmod.json` file.

Command line: `python cotw\fusion_mods.py PROJECT MOD1 MOD2 --sortie FOLDER` (help in French). `python cotw\conflits.py` only lists the files they share.

Merging weapon mods, player animations included, has been tried in game, not every kind of mod: keep a copy of your original mods.
