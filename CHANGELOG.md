# Changelog

**English** · [Français](#français)

Changes of COTWed DECA since [DECA](https://github.com/kk49/deca) v0.2.19rc by kk49 (`develop` branch, commit `9231177`, 2025-12-10). DECA's own changelog is kept in [`docs/deca/CHANGELOG.md`](docs/deca/CHANGELOG.md).

## v1.2.0 (not released yet)

### Added

- Weapon Workshop, **Ammo and sights** tab: a new weapon can take the ammunition (another caliber too) and sights of other weapons, with their zeroing distances and cartridge models (`ammo_from`, `sights_from`, `zeroing_from`, `cartridges_from`).
- Weapon Workshop, **Animations** tab: the weapon's own animations and player gestures of a custom weapon.
- **Mod Merger** tab (`fusion_mods.py`): several mods into one `dropzone`, rebuilt by content from the game files, including the player animations (rate of fire, gestures) of several weapons. Two versions of the same weapon: the later one wins for that weapon alone.
- Ammo Workshop: the path of the entity can be set (`entity_path`).

### Changed

- All the messages of the tools are in English.
- A copy of a weapon or ammunition that the game unlocks with a reward (`locked` = 0, the .30-30 for instance) is now available right away: before, it could never be unlocked.
- Semi-automatic weapons can have their own player gestures (refused before); they share the "already taken out" memory of the copied weapon (tried in game with a slower reload).
- The .44 revolver can be the base of a custom weapon (refused before); its moon clip (the small dark metal part) stays the one of the original revolver.
- Rate of fire of the .308, 7 mm, .300 and pump shotguns: the archive seen by other players is rebuilt too (107 MB more in the mod; not tried in multiplayer).

## v1.1.0 (2026-12-28)

Adds weapons to the modding side, as a preview.

### Weapons (preview)

- `cloner_arme.py` copies a weapon under a new name, with its own firing settings (`.wtunec`, read and edited by `armetune.py`), store stats, texts, sights and rail, without touching the original.
- A cloned weapon can use the firing sound of another weapon of the game (`--son-de`, `son_arme.py`) and have its own rate of fire (`--cadence`, `animations_arme.py`), also from the JSON file of a custom weapon. The rate of fire is refused for weapons without a gesture between two shots. When the game also writes the animation name of the weapon in the player's finger table or state machines (.308, 7 mm, .300, .30-30, pump shotguns), the mod also ships the player archive, where they learn the new name (`automate_arme.py`). Verified in game on 2026-12-23 with the .243, on 2026-12-26 with the .308, .300 and .30-30, and on 2026-12-27 with the 7 mm and the 12 gauge pump shotgun.
- `deformer_arme.py` moves vertices of a cloned weapon model, and optionally a skeleton bone.
- `arme_maison.py` builds a custom weapon with its own 3D model and textures from a JSON file (`corps_arme.py`, `texture_arme.py`), on the skeleton, animations and sounds of a weapon of the game. Twelve of the 13 weapons examined can be that base; the .243 Ranger and the .30-30 lever-action were verified in game. It takes geometry prepared in a 3D software: a glTF model exported from Blender (`.glb`, `importer_gltf.py`: parts, bones, textures, muzzle), or a `.npz`. Guide for modellers: [English](docs/en/blender-models.md), [French](docs/fr/modele-blender.md). A model imported this way was tried in game on 2026-12-27.
- A custom weapon can have extra bones and its own animations (`gestes_arme.py`, `squelette_ecriture.py`, `ban_ecriture.py`), parts shared by several bones, and its own player gestures (`joueur_arme.py`). Verified in game on 2026-12-24.
- `--incompatibles` (`"incompatibles"` in the JSON file) leaves out ammunition or sights of the copied weapon that do not suit the new one.
- A mod file (`.cotwmod.json`) can add weapons next to ammunition (`"weapons"`: copies of weapons of the game, or custom weapons by their JSON file); `construire_mod.py` rebuilds everything in one command. Tried in game on 2026-12-27.
- Weapon Workshop (GUI, **Rebuilder** tab): copy a weapon or add a custom one from a glTF model or a sheet, and set its name, price, firing tuning, store stats, texts, icon, shot sound, rate of fire, ammunition and sights, then build. The Ammo Workshop and the Weapon Workshop edit the same mod file, each its own part. **Check the model** (also run by Build) compares a custom model with its source weapon (materials, bones, size, textures) and says what to fix. Guide: [English](docs/en/weapon-workshop.md), [French](docs/fr/atelier-armes.md). Tried in game on 2026-12-27.
- All other tools verified in game on 2026-12-22 ([documentation, French](docs/fr/armes.md)).

### Safeguards

- After a game update, the GUI and the command-line tools warn that the project must be rescanned.
- `corps_arme.py` and `deformer_arme.py` no longer overwrite existing files without `--ecraser`.
- New `conflits.py`: lists the files that several mods ship with different content.
- The Modding tab copies files that do not exist in the game as they are, instead of failing.

### Fixes and speed

- DECA imports again with recent versions of setuptools (no more `pkg_resources`).
- Ammo Workshop: progress messages of background tasks no longer update the window from the worker thread.
- Archives (`.ee`) larger than 28 MB made for the dropzone, by the Modding tab or by `cotw/`, no longer crash the game: the game reads them in 28 MB blocks, not 32 MB. An entry that ends exactly on a block boundary is no longer moved.
- Waiting on a locked database now stops after 5 minutes with an error; some other errors are reported more clearly; `adf_ecriture_controle.py --help` no longer crashes.
- Faster startup (numba cache) and faster tests.

### Known limitations

- Weapons are a preview. Semi-automatic weapons cannot have their own rate of fire.
- A custom model was verified in game on two bases only: the .243 Ranger and the .30-30 lever-action.
- With the .308, 7 mm, .300 and pump shotguns, the player archive seen by other players is not rebuilt, so they may not see the new rate of fire.
- A mod replaces several tables of the game: it does not add up with another mod that replaces the same files. Put all your weapons and ammunition in one mod file.

## v1.0.0 (2026-12-21)

First release of COTWed DECA: the full reader for theHunter: Call of the Wild. The modding side is included as a preview only (see below).

### Reader (Deconstructor tab)

- Every file of the game opens in a viewer: 196,022 of 196,022 files on build 3413561 (Goodnight Ranch update).
- New viewers: RTPC and ADF trees (ADF pointers followed), string tables (18 times faster), XLSBook sheets, SARC archives, Havok 2014 packfiles, FMOD banks, behaviour trees (`.btc`: tables, imports, calls and nodes of the instruction stream), bitmap fonts (`.abc`), save files, and many small COTW formats (inline RTPC, OBC v1, `fmod_guids`, TrueType, `rawc`, HumanIK `.hikcc`, PFX physics, MDI instances, Scaleform GFx, Bink, IVF and WebM videos).
- Meshes: more vertex formats (R10G10B10A2, R11G11B10_FLOAT, normals and tangents in R32_UNIT_VEC_AS_FLOAT), bone weights, materials; glTF export fixes.
- Skeletons and Havok animations (spline-compressed) exported to glTF, without the external `bin2xml` tool.
- Collision shapes (Havok Physics 2014) decoded, with OBJ export.
- Textures: BC1 to BC5 decoders rewritten (four decoding defects fixed), BC7 incomplete blocks, short float formats fixed, full AVTX header. Mip levels whose `.ddsc` is not in the game are shown with a guessed format and size.
- Sounds: FSB5 exported to Ogg Vorbis.
- Save files (**File → Open Save…**): owned items, loadouts, weapons and animal populations, including the Great One flag.

### Scan and project

- The scan no longer stops on an unreadable file or on an RTPC name that contains a backslash.
- Opening and scanning a project run in the background; closing DECA during a scan no longer leaves scan processes running.
- New window layout: **Deconstructor** (reader) and **Rebuilder** (modding) tabs, **Info** tab, file filter.
- Demo project to try the interface without the game (`cotw\lancer_demo.bat`).

### Names

- Files and internal hashes are named in an existing project without rescanning, and every change can be undone.
- Names from the archive manifests of the Steam debug depot, up to date with build 3413561: every file path hash of the archives has a name after a full scan.
- Name dictionary of the fork (`cotw/dictionnaires/hp_noms.tsv`): internal names found by targeted searches, strings captured from the running game, and 7,309 names proven by the debug symbols of a 2020 build.

### Command-line tools

- New tools in `cotw/`: dumps (RTPC, ADF, SARC), file extraction, read-only audits (coverage, meshes, skeletons, animations, collisions, textures, internal names), name generation and renaming. Each one has `--help`.

### Modding (preview, not part of 1.0)

- **Ammo Workshop** (**Rebuilder** tab): adds a new ammunition copied from an existing one, with its own stats, name, icon, ballistics and cartridge model, without overwriting any game file. Verified in game. Weapons are not started and the tools may still change.

### Removed

- Support for the other APEX games (name lists and game descriptions): COTWed DECA only targets theHunter: Call of the Wild.
- The C++ Havok build, the AppVeyor CI and the old packaging. The Windows build now uses `deca_gui.spec` (PyInstaller).

### Known limitations

- Windows only. The game must be installed: DECA uses the game's own decompression library.
- The first scan of the game takes about an hour.
- `.btc` behaviour trees: the meaning of most instructions is still unknown.

---

## Français

[English](#changelog) · **Français**

Changements de COTWed DECA depuis [DECA](https://github.com/kk49/deca) v0.2.19rc de kk49 (branche `develop`, commit `9231177`, 2025-12-10). Le journal des changements de DECA est conservé dans [`docs/deca/CHANGELOG.md`](docs/deca/CHANGELOG.md).

## v1.2.0 (pas encore publiée)

### Ajouts

- Weapon Workshop, onglet **Ammo and sights** : une arme neuve peut prendre les munitions (même d'un autre calibre) et les lunettes d'autres armes, avec leurs distances de visée et leurs cartouches (`ammo_from`, `sights_from`, `zeroing_from`, `cartridges_from`).
- Weapon Workshop, onglet **Animations** : animations propres et gestes du joueur d'une arme maison.
- Onglet **Mod Merger** (`fusion_mods.py`) : plusieurs mods en un seul `dropzone`, recomposé par contenu depuis les fichiers du jeu, animations du joueur (cadence, gestes) de plusieurs armes comprises. Deux versions d'une même arme : la dernière l'emporte pour cette seule arme.
- Ammo Workshop : le chemin de l'entité se règle (`entity_path`).

### Changements

- Tous les messages des outils sont en anglais.
- La copie d'une arme ou d'une munition que le jeu débloque par une récompense (`locked` = 0, la .30-30 par exemple) est maintenant disponible d'emblée : avant, elle ne pouvait jamais être débloquée.
- Les armes semi-automatiques peuvent avoir leurs propres gestes du joueur (refusé avant) ; elles partagent avec l'arme copiée la mémoire « déjà sortie » (essayé en jeu avec un rechargement ralenti).
- Le revolver .44 peut servir de base à une arme maison (refusé avant) ; son « moon clip » (la petite pièce en métal sombre) reste celui du revolver d'origine.
- Cadence des .308, 7 mm, .300 et fusils à pompe : l'archive que voient les autres joueurs est refaite aussi (107 Mo de plus dans le mod ; pas essayé en multijoueur).

## v1.1.0 (2026-12-28)

Ajoute les armes au modding, en aperçu.

### Armes (aperçu)

- `cloner_arme.py` copie une arme sous un autre nom, avec ses propres réglages de tir (`.wtunec`, lus et modifiés par `armetune.py`), stats du magasin, textes, lunettes et rail, sans toucher à l'original.
- Une arme copiée peut prendre le son de tir d'une autre arme du jeu (`--son-de`, `son_arme.py`) et avoir sa propre cadence (`--cadence`, `animations_arme.py`), aussi depuis la fiche JSON d'une arme maison. La cadence est refusée pour les armes sans geste entre deux coups. Quand le jeu écrit aussi le nom des gestes de l'arme dans la table des doigts ou les automates du joueur (.308, 7 mm, .300, .30-30, fusils à pompe), le mod apporte aussi l'archive du joueur, où ils apprennent le nouveau nom (`automate_arme.py`). Validé en jeu le 2026-12-23 avec la .243, le 2026-12-26 avec la .308, la .300 et la .30-30, et le 2026-12-27 avec la 7 mm et le fusil à pompe calibre 12.
- `deformer_arme.py` déplace des sommets du modèle d'une arme clonée et, au choix, un os du squelette.
- `arme_maison.py` fabrique une arme maison avec son propre modèle 3D et ses textures à partir d'une fiche JSON (`corps_arme.py`, `texture_arme.py`), sur le squelette, les animations et les sons d'une arme du jeu. Douze des 13 armes examinées peuvent servir de base ; la Ranger .243 et le levier .30-30 sont validés en jeu. La géométrie se prépare dans un logiciel 3D : un modèle glTF exporté de Blender (`.glb`, `importer_gltf.py` : pièces, os, textures, bouche du canon), ou un `.npz`. Guide du modeleur : [français](docs/fr/modele-blender.md), [anglais](docs/en/blender-models.md). Un modèle importé ainsi a été essayé en jeu le 2026-12-27.
- Une arme maison peut avoir des os en plus et ses propres animations (`gestes_arme.py`, `squelette_ecriture.py`, `ban_ecriture.py`), des pièces portées par plusieurs os, et ses propres gestes du joueur (`joueur_arme.py`). Validé en jeu le 2026-12-24.
- `--incompatibles` (`"incompatibles"` dans la fiche JSON) retire des munitions ou des viseurs de l'arme copiée qui ne vont pas sur la nouvelle.
- Un fichier de mod (`.cotwmod.json`) peut ajouter des armes à côté des munitions (`"weapons"` : copies d'armes du jeu, ou armes maison par leur fiche) ; `construire_mod.py` reconstruit tout en une commande. Essayé en jeu le 2026-12-27.
- Weapon Workshop (interface, onglet **Rebuilder**) : copier une arme ou ajouter une arme maison depuis un modèle glTF ou une fiche, et régler nom, prix, réglages de tir, stats du magasin, textes, icône, son de tir, cadence, munitions et lunettes, puis construire. L'Ammo Workshop et le Weapon Workshop éditent le même fichier de mod, chacun sa partie. **Check the model** (lancé aussi par Build) compare un modèle maison avec son arme de départ (matériaux, os, taille, textures) et dit quoi corriger. Guide : [français](docs/fr/atelier-armes.md), [anglais](docs/en/weapon-workshop.md). Essayé en jeu le 2026-12-27.
- Les autres outils validés en jeu le 2026-12-22 ([documentation](docs/fr/armes.md)).

### Garde-fous

- Après une mise à jour du jeu, l'interface et les outils en ligne de commande avertissent qu'il faut refaire le scan du projet.
- `corps_arme.py` et `deformer_arme.py` n'écrasent plus de fichiers existants sans `--ecraser`.
- Nouveau `conflits.py` : liste les fichiers que plusieurs mods apportent avec un contenu différent.
- L'onglet Modding copie tels quels les fichiers qui n'existent pas dans le jeu, au lieu d'échouer.

### Corrections et vitesse

- DECA s'importe de nouveau avec les versions récentes de setuptools (plus de `pkg_resources`).
- Ammo Workshop : les messages d'avancement des tâches de fond ne modifient plus la fenêtre depuis le fil de travail.
- Les archives (`.ee`) de plus de 28 Mo fabriquées pour le dropzone, par l'onglet Modding ou par `cotw/`, ne font plus planter le jeu : il les lit par blocs de 28 Mo, pas de 32 Mo. Une entrée qui finit exactement sur une limite de bloc n'est plus déplacée.
- L'attente d'une base verrouillée s'arrête au bout de 5 minutes avec une erreur ; d'autres erreurs sont mieux signalées ; `adf_ecriture_controle.py --help` ne plante plus.
- Démarrage (cache numba) et tests plus rapides.

### Limites connues

- Les armes sont un aperçu. Les armes semi-automatiques ne peuvent pas avoir leur propre cadence.
- Un modèle maison n'a été vérifié en jeu que sur deux bases : la Ranger .243 et le levier .30-30.
- Avec la .308, la 7 mm, la .300 et les fusils à pompe, l'archive du joueur vue par les autres joueurs n'est pas refaite : ils peuvent ne pas voir la nouvelle cadence.
- Un mod remplace plusieurs tables du jeu : il ne se cumule pas avec un autre mod qui remplace les mêmes fichiers. Mettez toutes vos armes et munitions dans un seul fichier de mod.

## v1.0.0 (2026-12-21)

Première version de COTWed DECA : la liseuse complète de theHunter: Call of the Wild. Le modding n'y figure qu'en aperçu (voir plus bas).

### Liseuse (onglet Deconstructor)

- Tous les fichiers du jeu s'ouvrent dans une visionneuse : 196 022 sur 196 022 sur le build 3413561 (mise à jour Goodnight Ranch).
- Nouvelles visionneuses : arbres RTPC et ADF (pointeurs ADF suivis), tables de chaînes (18 fois plus rapides), feuilles XLSBook, archives SARC, packfiles Havok 2014, banques FMOD, arbres de comportement (`.btc` : tables, imports, appels et nœuds du flux d'instructions), polices en bitmap (`.abc`), sauvegardes, et de nombreux petits formats de COTW (RTPC en ligne, OBC v1, `fmod_guids`, TrueType, `rawc`, HumanIK `.hikcc`, physique PFX, instances MDI, Scaleform GFx, Bink, vidéos IVF et WebM).
- Maillages : plus de formats de sommets (R10G10B10A2, R11G11B10_FLOAT, normales et tangentes en R32_UNIT_VEC_AS_FLOAT), poids des os, matériaux ; export glTF corrigé.
- Squelettes et animations Havok (compression spline) exportés en glTF, sans l'outil externe `bin2xml`.
- Formes de collision (Havok Physics 2014) décodées, avec export OBJ.
- Textures : décodeurs BC1 à BC5 refaits (quatre défauts de décodage corrigés), blocs incomplets en BC7, formats flottants courts corrigés, en-tête AVTX complet. Les niveaux de mip dont le `.ddsc` n'est pas dans le jeu s'affichent avec un format et une taille devinés.
- Sons : FSB5 exportés en Ogg Vorbis.
- Sauvegardes (**File → Open Save…**) : objets possédés, équipements, armes et populations d'animaux, Great One compris.

### Scan et projet

- Le scan ne s'arrête plus sur un fichier illisible ni sur un nom RTPC qui contient un antislash.
- L'ouverture et le scan d'un projet tournent en arrière-plan ; fermer DECA pendant un scan ne laisse plus de processus du scan en vie.
- Nouvelle disposition de la fenêtre : onglets **Deconstructor** (liseuse) et **Rebuilder** (modding), onglet **Info**, filtre des fichiers.
- Projet de démonstration pour essayer l'interface sans le jeu (`cotw\lancer_demo.bat`).

### Noms

- Les fichiers et les hashes internes se nomment dans un projet existant sans rescanner, et chaque changement peut être annulé.
- Noms tirés des manifestes d'archives du dépôt Steam de débogage, à jour du build 3413561 : après un scan complet, tous les hashes de chemins des archives ont un nom.
- Dictionnaire de noms du fork (`cotw/dictionnaires/hp_noms.tsv`) : noms internes trouvés par recherches ciblées, chaînes capturées dans le jeu en marche, et 7 309 noms prouvés par les symboles de débogage d'un build de 2020.

### Outils en ligne de commande

- Nouveaux outils dans `cotw/` : dumps (RTPC, ADF, SARC), extraction de fichiers, audits en lecture seule (couverture, maillages, squelettes, animations, collisions, textures, noms internes), génération de noms et renommage. Chacun a son `--help`.

### Modding (aperçu, hors version 1.0)

- **Ammo Workshop** (onglet **Rebuilder**) : ajoute une munition copiée d'une autre, avec ses propres stats, nom, icône, balistique et modèle de cartouche, sans écraser aucun fichier du jeu. Vérifié en jeu. Les armes ne sont pas commencées et les outils peuvent encore changer.

### Retiré

- Le support des autres jeux APEX (listes de noms et fiches de jeu) : COTWed DECA ne vise que theHunter: Call of the Wild.
- Le build C++ Havok, la CI AppVeyor et l'ancien paquetage. Le build Windows passe maintenant par `deca_gui.spec` (PyInstaller).

### Limites connues

- Windows uniquement. Le jeu doit être installé : DECA utilise la bibliothèque de décompression du jeu.
- Le premier scan du jeu prend environ une heure.
- Arbres de comportement `.btc` : le sens de la plupart des instructions reste inconnu.
