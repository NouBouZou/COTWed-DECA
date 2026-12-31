# Fusionner des mods

Deux mods qui remplacent le même fichier du jeu ne se cumulent pas : le second écrase le premier. L'onglet **Rebuilder → Mod Merger** (aussi **Tools → Mod Merger**) en fait un seul `dropzone`.

Il faut un projet ouvert : il sert à relire les fichiers d'origine du jeu.

1. **Add a mod folder...** pour chaque mod : le dossier qui contient son `dropzone`, ou le `dropzone` lui-même.
2. Rangez la liste : quand deux mods changent la même chose, **celui du bas l'emporte**.
3. Choisissez un dossier de sortie, puis **Merge**.
4. Lisez le rapport : chaque conflit y est écrit. Copiez **le contenu** du `dropzone` produit dans celui du jeu, à la place des mods fusionnés.

## Ce qui se cumule

| Fichiers | Comment |
|---|---|
| `equipment_data.bin`, `spawn_*.bin` et les autres arbres | objet par objet et valeur par valeur, listes de compatibilité comprises |
| archives `.ee` (dont celle du joueur) | fichier par fichier à l'intérieur |
| `string_ids.stringlookup` | les textes ajoutés par chaque mod |
| `equipment_stats_ui.bin` | les lignes ajoutées par chaque mod |
| lunettes (`.attachtunec`) | les armes ajoutées par chaque mod |
| animations du joueur (`.asb`, `.afsmb`) | la cadence et les gestes propres aux armes de chaque mod |
| `global.gdcc` et autres tables | octet par octet, seulement si la taille n'a pas changé |

Les textures, les maillages et les pistes d'animation (`.ban`) ne se mélangent pas : un seul mod l'emporte, et le rapport le dit. Il en va de même d'un mod qui change les animations des armes du jeu au lieu d'en ajouter. Quand deux mods apportent deux versions de la même arme (un pack et la version suivante d'une de ses armes), celle du bas l'emporte pour cette arme, et les animations des autres armes restent.

Vos propres mods faits avec COTWed DECA se cumulent mieux en mettant leurs armes et leurs munitions dans **un seul** fichier `.cotwmod.json`.

En ligne de commande : `python cotw\fusion_mods.py PROJET MOD1 MOD2 --sortie DOSSIER`. `python cotw\conflits.py` liste seulement les fichiers en commun.

La fusion de mods d'armes, animations du joueur comprises, a été essayée en jeu, pas tous les genres de mods : gardez une copie de vos mods d'origine.
