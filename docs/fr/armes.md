# Armes : cloner, déformer, fabriquer une arme maison

Outils de `cotw/`, validés en jeu le 2026-12-22 (son de tir et cadence : le 2026-12-23 ; os en plus, animations et gestes propres, autre base que la Ranger : le 2026-12-24). Les mods sortent dans un dossier au format dropzone (`SORTIE\dropzone`), à déposer dans le dossier du jeu. Recherche de fond et inconnues : [arme-maison-specifications.md](arme-maison-specifications.md).

## 1. Cloner une arme : `cloner_arme.py`

Copie une arme du jeu sous un autre nom, sans toucher à l'original : ligne de `equipment_data.bin`, `spawn_weapon_defs.bin`, entité `.ee` avec son propre réglage de tir (`.wtunec`), statistiques du magasin (`equipment_stats_ui.bin`), textes dans les 10 langues, lunettes compatibles (`.attachtunec`) et rail.

    python cotw\cloner_arme.py PROJET --source equipment_weapon_ba_rifle_243_01 --nom equipment_weapon_ba_rifle_243_test_01 ^
        --nom-affiche "RANGER .243 TEST" --reglage damage=260 --icone image.png --sortie D:\dev\mods\essai_arme

`--icone IMAGE` fabrique l'icône du magasin depuis une image ; `--icone-de OBJET` copie celle d'un autre objet. Le rail est nécessaire (constaté en jeu : ne pas le retirer). Les champs de réglage : `python cotw\armetune.py PROJET CHEMIN.wtunec`.

`cloner_arme.py` refuse d'écraser un fichier déjà présent dans `SORTIE\dropzone` ; `--ecraser` l'autorise.

### Retirer un viseur : `--incompatibles`

    --incompatibles equipment_sight_rifle_illum_iron_ba_rifle_243_01

La nouvelle arme accepte les munitions et les lunettes de la source. Cette option en retire, par exemple une mire faite pour la source, qui n'irait pas sur un autre modèle. Un nom que la source n'accepte pas est refusé. À l'inverse, `--compatibles` donne la liste complète de ce que l'arme accepte.

### Son de tir : `--son-de`

    --son-de equipment_weapon_ba_rifle_3006_01

La nouvelle arme prend le son de tir d'une autre arme du jeu (`son_arme.py`). Rien d'autre ne change : les bruits de culasse et de rechargement restent ceux de la source. Un son qui n'est pas dans le jeu demanderait d'écrire une banque FMOD, ce que DECA ne sait pas faire.

### Cadence : `--cadence`

    --cadence 0.94

Le deuxième coup attend la fin du geste de réarmement : la cadence se règle donc par la vitesse de ce geste, en fois celle de la source (0.5 : deux fois plus lent ; 2 : deux fois plus rapide, bien trop en jeu). L'arme reçoit son propre jeu d'animations, la source garde le sien (`animations_arme.py`, où la méthode est expliquée).

- Le mod remplace alors aussi deux fichiers communs à toutes les armes, `ub_hunter_male_first_person.asb` et `ub_hunter_male_third_person.asb` (25 Mo chacun). Deux armes maison avec leur propre cadence doivent donc être fabriquées l'une sur l'autre : `--base` sur le dropzone de la première.
- Refusé, avec la raison : les armes sans geste de réarmement (semi-automatiques), et celles dont les gestes sont aussi nommés ailleurs dans les fichiers du joueur (la .308, la 7 mm, la .300, le levier .30-30, les fusils à pompe...). L'outil accepte, entre autres, les carabines à verrou .223, .243, .270, .30-06, .338 et 6,5 mm ; seule la .243 a été essayée en jeu.
- `--modificateur MOD_WEAPON_NOM` choisit le nom du jeu d'animations créé ; sans lui, il suit le nom de l'arme.

## 2. Déformer le modèle d'une arme clonée : `deformer_arme.py`

Déplace des sommets du maillage et, au choix, un os du squelette : un canon allongé de 150 mm sur la Ranger. Le maillage garde ses sommets, ses os et ses textures. Détails : en-tête du fichier.

`deformer_arme.py` et `corps_arme.py` refusent aussi d'écraser un fichier. Quand `--sortie` est le dossier du clone (l'entité `.ee` à modifier y est déjà), il faut donc `--ecraser` ; sinon, donner un autre dossier de sortie. Rien n'est écrit en cas de refus.

## 3. Arme maison complète : `arme_maison.py`

Une arme à part entière (nom, textes, icône, prix, stats, réglages, **et son propre modèle 3D et ses textures**) à partir d'une fiche JSON :

    python cotw\arme_maison.py PROJET FICHE.json --sortie DOSSIER [--textures-converties DROPZONE]

`SORTIE\dropzone` doit être vide ou absent. La fiche (format dans l'en-tête de `arme_maison.py`) réunit les champs de `cloner_arme` (dont `"son_de"`, `"cadence"`, `"modificateur"` et `"incompatibles"`), l'icône, le nom du corps, la géométrie (`.npz`), le dossier des PNG et, au choix, les animations de l'arme et les gestes du joueur. Le travail se fait en trois temps :

1. `cloner_arme.py` produit l'arme (icône comprise) ;
2. `texture_arme.py` convertit les PNG en `.ddsc` et `.hmddsc` (BC1 qui garde les gris, BC3 pour `mpm`, BC5 pour les normales) ; avec `--textures-converties`, des textures déjà converties sont reprises telles quelles ;
3. `corps_arme.py` écrit le maillage à os (`.meshc`), le modèle (`.modelc`) et le squelette (`.bsk`, l'os `pipe` à la bouche du canon), puis remplace le corps de l'arme de départ dans l'entité de la nouvelle.

Exemples validés en jeu, que `arme_maison.py` ou ses modules redonnent **à l'octet près** :

- la Mossberg Patriot .243, sur la Ranger .243 : 35 fichiers en version 4 ; 37 en version 5, avec `"cadence": 0.9375` et `"modificateur": "MOD_WEAPON_PATRIOT_243"` ; 36 en version 6.1, avec 14 os en plus, 9 animations à elle et la mire de la Ranger en `"incompatibles"` ;
- la Browning BLR .308, sur le levier .30-30 : 45 fichiers en version 9, avec ses animations et ses gestes du joueur. Ses munitions, ses lunettes et ses cartouches viennent d'autres armes : ce mélange reste dans son propre script, une fiche ne sait pas le décrire.

### L'arme de départ

`"source"` est l'arme du jeu copiée : le nouveau corps se pose sur ses os et reprend ses sons, ses animations et ses gestes. Il faut donc la choisir pour sa mécanique (verrou, levier, pompe...). `corps_arme.py` lit dans l'entité ce qu'il doit remplacer.

- Acceptées, d'après leurs fichiers : les carabines .223, .243, .270, .30-06, .300, .308, .338, 6,5 mm, 7 mm, le levier .30-30, la .308 semi-automatique et le fusil à pompe calibre 12. Essayées en jeu : la .243 et la .30-30. Refusé : le revolver .44, dont un matériau n'est pas un matériau d'arme.
- Matières de la géométrie : `metal` et `crosse` quand la source a deux matériaux ; une seule matière, au nom libre, quand elle n'en a qu'un (.270, .30-06, .308, .338, 6,5 mm, 7 mm, pompe). Il faut 4 PNG par matière.
- `"corps"` : `z_bouche` et `y_bouche` placent la bouche du canon ; `matieres` nomme les matériaux quand l'outil ne les reconnaît pas (il le demande).

### Des pièces qui bougent à leur façon : `"animations"`

    "animations": {"pistes": "patriot_v6_pistes.npz"}

`gestes_arme.py` donne à l'arme ses propres animations, sans toucher à celles de la source, et des **os en plus** (détente, percuteur, ressorts...) :

- `"pistes"` : un `.npz` avec, par animation et par os, une rotation et une position par image (30 images par seconde), et la liste des os neufs. `"fichiers"` : un dossier de `.ban` déjà faits, au nom de l'animation remplacée.
- `"a_la_place"` joue une autre animation de l'arme ; `"reglages"` change la vitesse ou le fondu d'un geste ; `"couches"` choisit le nom des tables copiées.
- Dans la géométrie, une pièce qui se déforme (un ressort) peut être portée par 2 à 4 os, avec des poids. `NOM.t` donne les tangentes de la cuisson.

Format exact : en-têtes de `gestes_arme.py` et de `corps_arme.py`. Un os neuf ne peut pas être ajouté à une animation du jeu qui contient plusieurs prises ou des annotations : l'outil le dit.

### La main du joueur : `"joueur"`

    "joueur": {"pistes": "mains.npz", "retouches": [{"gestes": ["elmer_w029_fp_*_to_reload"], "vitesse": 0.8}]}

`joueur_arme.py` donne à l'arme ses propres gestes du joueur : la main arme le chien de la BLR, par exemple. `"retouches"` change la vitesse, le moment d'un son ou un ordre envoyé à l'arme. Le mod remplace alors les deux tables d'animations du joueur (comme pour la cadence) et, dès qu'un geste est neuf, l'archive du joueur `local_player_character.ee` (118 Mo).

**Ce que DECA ne fait pas** : modéliser et animer. La géométrie, les textures et les pistes viennent d'un logiciel 3D ou de scripts (Blender, hors dépôt dans `D:\dev\scripts_agent_opus`) ; DECA ne lit ni OBJ, ni FBX, ni glTF. Un son absent du jeu n'est pas fait.

## 4. Limites

- Le mod remplace en entier `equipment_data.bin`, `equipment_stats_ui.bin`, `string_ids.stringlookup`, `spawn_weapon_defs.bin` et `spawn_sight_defs.bin`, et les deux `ub_hunter_male_*_person.asb` si la cadence ou les gestes du joueur changent (avec, au besoin, `local_player_character.ee`) : il ne se cumule pas avec un autre mod qui les touche (`--base` : dropzone d'un autre mod dont partir).
- `python cotw\conflits.py DROPZONE_1 DROPZONE_2` liste les fichiers que plusieurs mods apportent avec un contenu différent (voir [utilisation.md](utilisation.md)).
- Après une mise à jour du jeu, refaire le scan du projet avant de reconstruire un mod : DECA et les outils avertissent quand le jeu a changé depuis le scan.
- Au plus 65 535 sommets par matériau (indices 16 bits).
- Un os qui n'est ni dans l'arme de départ ni parmi les os neufs est refusé.
- La cadence des armes dont les gestes sont nommés ailleurs dans les fichiers du joueur (section 1) est encore refusée.
