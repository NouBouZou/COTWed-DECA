# COTWed DECA

**English** · [Français](#français)

A data reader and modding toolkit for **theHunter: Call of the Wild**, built on [DECA](https://github.com/kk49/deca) by kk49, the explorer for Avalanche Studios' APEX engine games.

COTWed DECA has two goals:

1. **Read everything the game ships.** Open, decode and name every file of COTW, and every hash inside those files, where the original DECA stops.
2. **Add content without overwriting anything.** Lay the groundwork for a community modloader that adds new items (ammunition and weapons) next to the game's own instead of replacing them.

> Personal project under active development. Windows only. Not affiliated with Expansive Worlds or Avalanche Studios. The repository contains no game files: you need your own copy of the game.

> **Use of AI.** This project is developed with the help of AI tools: parts of the code, of the reverse-engineering work on file formats and of the documentation were produced with an AI assistant. The tools come with automated tests, and what happens in game is checked by hand with the test mods of [`cotw/mods`](cotw/mods).

## What works today

> **Modding is a preview.** Release 1.0 is the reader, 1.1 adds weapons, 1.2 mixes weapons and merges mods. The tools may still change.

### Adding ammunition

A new ammunition type, copied from an existing one, works in game. It shows up in the store, can be bought, and has its own stats, name, description and icon. It loads, fires and uses its own rounds. Its ballistics (penetration, expansion, mass, animal classes…) can be changed, and so can its cartridge model.

All the files go to the game's `dropzone` folder; no original file is overwritten.

- The **Ammo Workshop** (**Rebuilder** tab of the GUI, also **Tools → Ammo Workshop**) edits a mod file (`.cotwmod.json`) that lists the new ammunition. Its **Ballistics** tab edits the `.ammotunec` values and animal classes, its **Icon** tab keeps the source icon, copies another one or builds one from an image. **Build** regenerates the mod's `dropzone` from the original game files in a single pass.
- **Cartridge model**: a new ammunition can show the round of another one. The model files (`.modelc`, `.meshc`, `.ddsc`) are embedded in the new ammunition's entity, as the game does for its own. Weapons that impose their own round can be converted (`convert_weapons`). Verified in game on 2026-12-19 (test19).
- Each build ends with a **dependency report**: for each added item, what it still borrows from an original one (shared, inherited, missing, or its own).

### Adding weapons

A new weapon is added next to the game's own, with its own name, price, texts, icon and firing tuning.

- **A copy of a weapon** of the game, with its own tuning, store stats, shot sound, rate of fire, ammunition and sights. Verified in game.
- **A custom weapon**: your own 3D model on the skeleton, animations and sounds of a weapon of the game, with extra moving parts if you describe their animations. Verified in game with the .243 Ranger and the .30-30 lever-action as bases.
- The **Weapon Workshop** (**Rebuilder** tab, also **Tools → Weapon Workshop**) does both without the command line. It takes a model exported from Blender (`.glb`): see the [step-by-step guide](docs/en/weapon-workshop.md) and the [guide for modellers](docs/en/blender-models.md). The workshop and the Blender import were tried in game on 2026-12-27.
- The command-line tools are described in [docs/fr/armes.md](docs/fr/armes.md) (French).

### Mixing and merging

- A new weapon can take the ammunition (another caliber too), sights, zeroing distances and cartridge models of other weapons.
- The **Mod Merger** (**Rebuilder** tab) makes one `dropzone` out of several mods that replace the same files: see [Merging mods](docs/en/mod-merger.md).

### Reading game files

- The scan no longer stops on an unreadable file. The GUI's **Deconstructor** tab has new viewers for RTPC and ADF trees, string tables, XLSBook sheets, SARC archives, Havok packfiles, FMOD banks, save files and many smaller COTW formats.
- Decoders for meshes (more vertex formats, materials), skeletons and animations (glTF export, no external tool), collision shapes (Havok Physics 2014, OBJ export), textures (BC1 to BC5 and BC7 decoders rewritten, full AVTX header) and sounds (FSB5 to Ogg Vorbis).
- Save files: owned items, loadouts, weapons, and animal populations, including the Great One flag.
- Measured on 2026-12-21, on build 3413561 (Goodnight Ranch): all 196,022 of the game's files open in a viewer, including the bitmap fonts. 1,748 texture mip levels whose `.ddsc` is not in the game are shown with a guessed format and size.

### Naming files and hashes

DECA only applied new names by rescanning the game, which takes about an hour. COTWed DECA names files and internal hashes in an existing project, estimates false positives, and can undo every change:

- file names are generated from known names, archive order and the executable's strings;
- internal names (RTPC properties and nodes, events…) are recovered by targeted searches and stored in [`cotw/dictionnaires/hp_noms.tsv`](cotw/dictionnaires/hp_noms.tsv);
- strings hashed by the running game were captured and added to the dictionaries;
- the debug symbols (PDB) of a 2020 build declare the game's name hashes as named compile-time constants: 7,309 proven names were added to the dictionary;
- the archive manifests of the Steam debug depot name every `.tab` entry. They are up to date with build 3413561 (Goodnight Ranch update: 151 archives, 96,801 entries). On a full scan of that build, every file path hash of the archives has a name.

Every feature and tool is described in the [detailed documentation (French)](docs/fr/README.md).

## Requirements

- Windows 10 or 11, 64-bit
- theHunter: Call of the Wild
- Python **3.12.10**, 64-bit: numba 0.60.0 has no Windows package for Python 3.13 or later
- Git

## Installation

In a Command Prompt (`cmd.exe`, not PowerShell, which blocks the venv activation script by default):

```bat
git clone https://github.com/NouBouZou/COTWed-DECA.git deca
cd deca
py -3.12 -m venv venv
venv\Scripts\activate.bat
pip install -r python\requirements.txt
pip install -e python\deca -e python\deca_gui
```

DECA keeps its projects in a `work` folder next to the repository: `..\work\hp` for COTW.

**Windows executable (no Python).** Each [release](https://github.com/NouBouZou/COTWed-DECA/releases) has a `COTWed-DECA-v<version>-win64.zip`: unzip it and run `COTWed-DECA.exe`. Its projects go to the `work` folder next to the executable. The command-line tools of `cotw` still need the installation above. To build the executable yourself, from the repository with the venv active: `pip install pyinstaller`, then `pyinstaller deca_gui.spec --clean --noconfirm`. The zip is written to `dist`.

## Quick start

| Task | How |
|---|---|
| Scan the game | Run `cotw\lancer_deca.bat`, then **File → New Project…** and pick `theHunterCotW_F.exe`. The first scan takes about an hour. |
| Try the GUI without the game | Run `cotw\lancer_demo.bat`. It builds and opens a small fake COTW project in `..\work_demo`. |
| Build an ammo mod | **Rebuilder → Ammo Workshop** tab, or `python cotw\construire_mod.py ..\work\hp cotw\mods\test14.cotwmod.json --sortie ..\mods\test14` |
| Load a mod in game | Copy the contents of the build's `dropzone` folder into the game's `dropzone` folder, then set these Steam launch options: `--vfs-fs dropzone --vfs-archive archives_win64 --vfs-archive patch_win64 --vfs-archive dlc_win64 --vfs-fs .` |
| Read a save | **File → Open Save…**, or `python cotw\sauvegarde.py <save file> --projet ..\work\hp --langue en` |
| Use a tool | `python cotw\<tool>.py --help`, with DECA closed |
| Run the tests | `python cotw\tests\test_<name>.py` (they run without the game) |

## Repository layout

| Path | Contents |
|---|---|
| [`python/deca`](python/deca) | DECA's core library, with the fork's fixes and its new format readers and writers |
| [`python/deca_gui`](python/deca_gui) | the GUI (PySide6): file viewers, save viewer, Ammo Workshop, Weapon Workshop |
| [`cotw`](cotw) | command-line tools for COTW: mod building, audits, naming, dumps |
| [`cotw/tests`](cotw/tests) | tests, on generated files and a demo project |
| [`cotw/dictionnaires`](cotw/dictionnaires) | the fork's name dictionaries |
| [`cotw/mods`](cotw/mods) | mod files of the in-game tests test14 to test19 |
| [`resources/deca`](resources/deca) | COTW file names, archive manifests and the string lists of other APEX games, used by the scan to name hashes |
| [`cpp/process_image`](cpp/process_image) | optional native texture decoder; without it DECA decodes textures in Python ([build steps](docs/fr/utilisation.md#décodeur-de-textures-en-c-facultatif)) |
| [`docs/fr`](docs/fr/README.md) | detailed documentation (French) |
| [`docs/deca`](docs/deca/README.md) | DECA's original README, changelog and notes |

The GUI is in English. Tool names, command-line options and their help, code comments and the detailed documentation are in French.

## Credits and license

COTWed DECA started from [DECA](https://github.com/kk49/deca) by Krzysztof Kamieniecki (kk49), `develop` branch, commit `9231177` (2025-12-10). DECA is no longer maintained; this repository does not follow it anymore and only targets theHunter: Call of the Wild. DECA's full history is kept in this repository.

The Vorbis header tables used to rebuild `.ogg` files come from [python-fsb5](https://github.com/HearthSim/python-fsb5) (MIT).

MIT license, see [LICENSE](LICENSE). DECA's code remains under the copyright of Krzysztof Kamieniecki.

---

## Français

[English](#cotwed-deca) · **Français**

Liseuse de fichiers et boîte à outils de modding pour **theHunter: Call of the Wild**, construite sur [DECA](https://github.com/kk49/deca) de kk49, l'explorateur des jeux du moteur APEX d'Avalanche Studios.

COTWed DECA a deux buts :

1. **Lire tout ce que le jeu contient.** Ouvrir, décoder et nommer chaque fichier de COTW, et chaque hash à l'intérieur de ces fichiers, là où DECA s'arrêtait.
2. **Ajouter du contenu sans rien écraser.** Préparer un modloader communautaire qui ajoute de nouveaux objets (munitions et armes) à côté de ceux du jeu au lieu de les remplacer.

> Projet personnel en développement. Windows uniquement. Sans lien avec Expansive Worlds ni Avalanche Studios. Le dépôt ne contient aucun fichier du jeu : il faut posséder le jeu.

> **Usage de l'IA.** Ce projet est développé avec l'aide d'outils d'IA : une partie du code, de l'analyse des formats de fichiers et de la documentation a été produite avec un assistant IA. Les outils ont leurs tests automatiques, et ce qui se passe en jeu est vérifié à la main avec les mods de test de [`cotw/mods`](cotw/mods).

### Origine

Le projet part de [DECA](https://github.com/kk49/deca), de Krzysztof Kamieniecki (kk49), sous licence MIT : branche `develop`, commit `9231177` (2025-12-10). DECA n'est plus maintenu ; ce dépôt n'en suit plus les évolutions et ne vise que theHunter: Call of the Wild. L'historique complet de DECA est conservé dans ce dépôt, et son README d'origine dans [`docs/deca/README.md`](docs/deca/README.md).

### Ce qui marche aujourd'hui

**Liseuse**
- Le scan ne s'arrête plus sur un fichier illisible. Onglet **Deconstructor** de l'interface : visionneuses pour les arbres RTPC et ADF, les tables de chaînes, les feuilles XLSBook, les archives SARC, les packfiles Havok, les banques FMOD, les sauvegardes et de nombreux petits formats de COTW.
- Maillages, squelettes et animations (export glTF sans outil externe), formes de collision Havok (export OBJ), textures (décodeurs BC1 à BC5 et BC7 refaits, en-tête AVTX complet), sons (FSB5 vers Ogg Vorbis).
- Sauvegardes : objets possédés, équipements, armes et populations d'animaux, Great One compris.
- Mesure du 2026-12-21, sur le build 3413561 (Goodnight Ranch) : les 196 022 fichiers du jeu s'ouvrent dans une visionneuse, polices en bitmap comprises. 1 748 niveaux de mip dont le `.ddsc` n'est pas dans le jeu s'affichent avec un format et une taille devinés.
- Nommage des fichiers et des hashes internes dans un projet existant, sans rescanner, avec annulation possible. Les manifestes du dépôt Steam de débogage sont à jour du build 3413561 (mise à jour Goodnight Ranch, 151 archives, 96 801 entrées) : au scan complet de ce build, tous les hashes de chemins des archives ont un nom.

**Modding (munitions et armes)**
- **Le modding est un aperçu.** La version 1.0 est la liseuse, la 1.1 ajoute les armes, la 1.2 les mélange et fusionne les mods. Les outils peuvent encore changer.
- Une munition copiée d'une autre marche en jeu : magasin, achat, stats, nom, description et icône propres ; elle se charge, se tire et consomme ses propres cartouches. Tous les fichiers vont dans le dossier `dropzone` du jeu, sans écraser d'original.
- **Ammo Workshop** (onglet **Rebuilder** de l'interface, aussi **Tools → Ammo Workshop**) : édite un fichier de mod `.cotwmod.json`. Onglet **Ballistics** (valeurs du `.ammotunec`, classes d'animaux), onglet **Icon** (icône de la source, d'une autre munition, ou image choisie). **Build** reconstruit le `dropzone` du mod en une passe.
- **Modèle de cartouche** : les fichiers du modèle (`.modelc`, `.meshc`, `.ddsc`) sont embarqués dans l'entité de la nouvelle munition, comme le jeu le fait pour les siennes. Vérifié en jeu le 2026-12-19 (test19).
- Chaque construction se termine par un **rapport de dépendances** : ce que chaque munition ajoutée doit encore à un objet d'origine.
- **Copie d'arme** : ses propres réglages de tir, stats, textes, icône, son de tir, cadence, munitions et lunettes. Validée en jeu.
- **Arme maison** : votre modèle 3D sur le squelette, les animations et les sons d'une arme du jeu, avec des pièces mobiles en plus si on décrit leurs animations. Validée en jeu sur la Ranger .243 et le levier .30-30.
- **Weapon Workshop** (onglet **Rebuilder**, aussi **Tools → Weapon Workshop**) : les deux sans ligne de commande, avec l'import d'un modèle Blender `.glb` ([guide pas à pas](docs/fr/atelier-armes.md), [guide du modeleur](docs/fr/modele-blender.md)). L'atelier et l'import ont été essayés en jeu le 2026-12-27. Outils en ligne de commande : [armes.md](docs/fr/armes.md).
- **Mélange d'armes** : une arme neuve peut prendre les munitions (même d'un autre calibre), les lunettes, les distances de visée et les cartouches d'autres armes.
- **Mod Merger** (onglet **Rebuilder**) : un seul `dropzone` pour plusieurs mods qui remplacent les mêmes fichiers ([fusionner des mods](docs/fr/fusion-mods.md)).

### Prérequis

- Windows 10 ou 11, 64 bits
- theHunter: Call of the Wild
- Python **3.12.10** 64 bits : numba 0.60.0 n'a pas de paquet Windows pour Python 3.13 ou plus
- Git

### Installation

Dans l'Invite de commandes (`cmd.exe`, pas PowerShell, qui bloque par défaut le script d'activation du venv) :

```bat
git clone https://github.com/NouBouZou/COTWed-DECA.git deca
cd deca
py -3.12 -m venv venv
venv\Scripts\activate.bat
pip install -r python\requirements.txt
pip install -e python\deca -e python\deca_gui
```

DECA range ses projets dans un dossier `work` à côté du dépôt : `..\work\hp` pour COTW.

**Exécutable Windows (sans Python).** Chaque [version publiée](https://github.com/NouBouZou/COTWed-DECA/releases) contient un `COTWed-DECA-v<version>-win64.zip` : le décompresser et lancer `COTWed-DECA.exe`. Ses projets vont dans le dossier `work` à côté de l'exécutable. Les outils en ligne de commande de `cotw` demandent toujours l'installation ci-dessus. Pour construire l'exécutable soi-même, depuis le dépôt, venv activé : `pip install pyinstaller`, puis `pyinstaller deca_gui.spec --clean --noconfirm`. Le zip est écrit dans `dist`.

### Démarrage rapide

| Tâche | Comment |
|---|---|
| Scanner le jeu | `cotw\lancer_deca.bat`, puis **File → New Project…** et `theHunterCotW_F.exe`. Le premier scan prend environ une heure. |
| Essayer sans le jeu | `cotw\lancer_demo.bat` crée et ouvre un petit faux projet COTW dans `..\work_demo`. |
| Construire un mod de munitions | onglet **Rebuilder → Ammo Workshop**, ou `python cotw\construire_mod.py ..\work\hp cotw\mods\test14.cotwmod.json --sortie ..\mods\test14` |
| Charger un mod en jeu | Copier le contenu du `dropzone` construit dans le `dropzone` du jeu, puis mettre ces options de lancement Steam : `--vfs-fs dropzone --vfs-archive archives_win64 --vfs-archive patch_win64 --vfs-archive dlc_win64 --vfs-fs .` |
| Lire une sauvegarde | **File → Open Save…**, ou `python cotw\sauvegarde.py <fichier> --projet ..\work\hp --langue fr` |
| Utiliser un outil | `python cotw\<outil>.py --help`, DECA fermé |
| Lancer les tests | `python cotw\tests\test_<nom>.py` (sans le jeu) |

La documentation détaillée est en français dans [`docs/fr`](docs/fr/README.md) : [ajouter une munition](docs/fr/munitions.md), [lire et nommer les fichiers](docs/fr/lecture-et-nommage.md), [contenu du fork](docs/fr/contenu.md), [utilisation](docs/fr/utilisation.md).

### Crédits et licence

DECA : Krzysztof Kamieniecki (kk49) et ses contributeurs. Les tables d'en-tête Vorbis utilisées pour reconstruire les `.ogg` viennent de [python-fsb5](https://github.com/HearthSim/python-fsb5) (MIT).

Licence MIT, voir [LICENSE](LICENSE). Le code de DECA reste sous le copyright de Krzysztof Kamieniecki.
