# Armes : cloner, déformer, fabriquer une arme maison

Outils de `cotw/`, validés en jeu le 2026-12-22 (son de tir et cadence : le 2026-12-23). Les mods sortent dans un dossier au format dropzone (`SORTIE\dropzone`), à déposer dans le dossier du jeu. Recherche de fond et inconnues : [arme-maison-specifications.md](arme-maison-specifications.md).

## 1. Cloner une arme : `cloner_arme.py`

Copie une arme du jeu sous un autre nom, sans toucher à l'original : ligne de `equipment_data.bin`, `spawn_weapon_defs.bin`, entité `.ee` avec son propre réglage de tir (`.wtunec`), statistiques du magasin (`equipment_stats_ui.bin`), textes dans les 10 langues, lunettes compatibles (`.attachtunec`) et rail.

    python cotw\cloner_arme.py PROJET --source equipment_weapon_ba_rifle_243_01 --nom equipment_weapon_ba_rifle_243_test_01 ^
        --nom-affiche "RANGER .243 TEST" --reglage damage=260 --icone image.png --sortie D:\dev\mods\essai_arme

`--icone IMAGE` fabrique l'icône du magasin depuis une image ; `--icone-de OBJET` copie celle d'un autre objet. Le rail est nécessaire (constaté en jeu : ne pas le retirer). Les champs de réglage : `python cotw\armetune.py PROJET CHEMIN.wtunec`.

`cloner_arme.py` refuse d'écraser un fichier déjà présent dans `SORTIE\dropzone` ; `--ecraser` l'autorise.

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

`SORTIE\dropzone` doit être vide ou absent. La fiche (format dans l'en-tête de `arme_maison.py`) réunit les champs de `cloner_arme` (dont `"son_de"`, `"cadence"` et `"modificateur"`), l'icône, le nom du corps, la géométrie (`.npz`) et le dossier des 8 PNG. Le travail se fait en trois temps :

1. `cloner_arme.py` produit l'arme (icône comprise) ;
2. `texture_arme.py` convertit les PNG en `.ddsc` et `.hmddsc` (BC1 qui garde les gris, BC3 pour `mpm`, BC5 pour les normales) ; avec `--textures-converties`, des textures déjà converties sont reprises telles quelles ;
3. `corps_arme.py` écrit le maillage à os (`.meshc`), le modèle (`.modelc`) et le squelette (`.bsk`, l'os `pipe` à la bouche du canon), puis remplace le corps de la Ranger dans l'entité de la nouvelle arme.

Le corps reprend le squelette, les animations, les sons et les deux matériaux (métal, crosse) de la Ranger .243 : le modèle se pose sur les os de la Ranger (`corps_arme.OS_RANGER`). Le son de tir et la cadence sont ceux de la Ranger, sauf si la fiche en choisit d'autres.

Exemple validé : la Mossberg Patriot .243 (`D:\dev\mods\patriot_243`). Depuis le projet DECA, `arme_maison.py` redonne **à l'octet près** les 35 fichiers de sa version 4 et, avec `"cadence": 0.9375` et `"modificateur": "MOD_WEAPON_PATRIOT_243"`, les 37 de sa version 5.

**Ce que DECA ne fait pas** : modéliser. La géométrie et les textures viennent d'un logiciel 3D (Blender, scripts hors dépôt dans `D:\dev\scripts_agent_opus`) ; DECA ne lit ni OBJ, ni FBX, ni glTF. Un squelette autre que celui de la Ranger, des gestes neufs et un son absent du jeu ne sont pas faits.

## 4. Limites

- Le mod remplace en entier `equipment_data.bin`, `equipment_stats_ui.bin`, `string_ids.stringlookup`, `spawn_weapon_defs.bin` et `spawn_sight_defs.bin`, et les deux `ub_hunter_male_*_person.asb` si la cadence est réglée : il ne se cumule pas avec un autre mod qui les touche (`--base` : dropzone d'un autre mod dont partir).
- `python cotw\conflits.py DROPZONE_1 DROPZONE_2` liste les fichiers que plusieurs mods apportent avec un contenu différent (voir [utilisation.md](utilisation.md)).
- Après une mise à jour du jeu, refaire le scan du projet avant de reconstruire un mod : DECA et les outils avertissent quand le jeu a changé depuis le scan.
- Au plus 65 535 sommets par matériau (indices 16 bits).
- Des os inconnus de la Ranger sont refusés.
