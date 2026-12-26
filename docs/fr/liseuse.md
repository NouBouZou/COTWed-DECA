# La liseuse (version 1.0)

[← Documentation détaillée](README.md) · [README du dépôt (anglais)](../../README.md)

La liseuse est la partie de COTWed DECA qui **lit** le jeu : on scanne `theHunterCotW_F.exe`, DECA crée un projet (une base SQLite dans `..\work\hp`), et l'onglet **Deconstructor** en montre l'arbre de fichiers. Chaque fichier s'ouvre dans l'onglet qui correspond à son type. Rien n'est écrit dans le jeu.

**Mesure du 2026-12-21**, build 3413561 (Goodnight Ranch) : les 196 022 fichiers du jeu ont une visionneuse, polices en bitmap comprises (`python cotw\recherche\deca_audit.py ..\work\hp`, DECA fermé). 1 748 niveaux de mip dont le `.ddsc` n'est pas dans le jeu sont affichés avec un format et une taille devinés.

## Onglets et formats

| Onglet | Fichiers |
|---|---|
| **Info**, **Raw/Hex** | tous : type, taille, hashes, noms ; octets bruts |
| **Text** | fichiers texte |
| **SARC** | archives SARC |
| **Image** | textures `.ddsc`, `.hmddsc`, `.atx1` à `.atx15` (tous les niveaux de mip), `.dds`, `.bmp`, tableaux `.rawc` du terrain (disposition devinée) |
| **Strings**, **Sheet** | tables de chaînes et classeurs XLSBook (instances ADF de ces types) |
| **ADF**, **ADF/GDC** | fichiers ADF en arbre (noms résolus, pointeurs suivis) ; fichiers GDC |
| **RTPC** | arbres RTPC, y compris les RTPC en ligne (`locations/world.bin`, `.smodc`) |
| **OBC** | fichiers OBC (versions 4 et 1) |
| **Structure** | `.btc` (arbres de comportement), `.abc` (polices en bitmap), banques FMOD, sons `.wavc`, instances de modèles `.mdic`, Scaleform GFx, Bink, vidéos IVF et WebM, polices TrueType, GUID FMOD, HumanIK |
| **Havok** | packfiles Havok 2014 (animations, squelettes, collisions, navmesh…) et `.pfxc` |

Exports : maillages, squelettes et animations en **glTF** (sans outil externe), collisions en **OBJ**, sons FSB5 en **Ogg Vorbis**, fichiers bruts par `python cotw\extraire.py`.

## Les noms

Un fichier ou un hash sans nom s'affiche en hexadécimal. COTWed DECA nomme sans rescanner (`renommer.py`, `retyper.py`, `resoudre_hashes.py`, annulation possible) : voir [Lire et nommer les fichiers du jeu](lecture-et-nommage.md). Sur un scan complet du build 3413561, tous les chemins de fichiers des archives ont un nom ; le dictionnaire `cotw/dictionnaires/hp_noms.tsv` nomme les hashes internes (propriétés, nœuds, événements, variables du blackboard, fonctions natives des arbres de comportement).

## Arbres de comportement (`.btc`)

L'onglet **Structure** affiche l'en-tête, les paramètres, les chaînes, la table des **imports** (fonctions natives appelées : `Sleep`, `DoAct`, `SetLocomotionType`, `Invert`…), les corps, puis le désassemblage du flux d'instructions : entrées et sorties de nœuds, appels des fonctions natives, valeurs chargées nommées quand le hash est connu.

**Limites** : le sens de la plupart des opcodes n'est pas connu, et environ 1 500 hashes chargés par les instructions n'ont pas encore de nom. Le détail des faits vérifiés et des questions ouvertes est dans [lecture-et-nommage.md](lecture-et-nommage.md) et dans le docstring de `python/deca/deca/ff_btc.py`.

## Hors de la version 1.0

Le modding (munitions, et armes depuis la 1.1) est en cours de développement et ne fait pas partie de la 1.0. Voir [Ajouter une munition](munitions.md) et [les armes](armes.md).
