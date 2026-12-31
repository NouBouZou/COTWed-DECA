# Armes : cloner, déformer, fabriquer une arme maison

Outils de `cotw/`, validés en jeu le 2026-12-22 (son de tir et cadence : le 2026-12-23 ; os en plus, animations et gestes propres, autre base que la Ranger : le 2026-12-24). Les mods sortent dans un dossier au format dropzone (`SORTIE\dropzone`), à déposer dans le dossier du jeu. Recherche de fond et inconnues : [arme-maison-specifications.md](arme-maison-specifications.md).

## 1. Cloner une arme : `cloner_arme.py`

Copie une arme du jeu sous un autre nom, sans toucher à l'original : ligne de `equipment_data.bin`, `spawn_weapon_defs.bin`, entité `.ee` avec son propre réglage de tir (`.wtunec`), statistiques du magasin (`equipment_stats_ui.bin`), textes dans les 10 langues, lunettes compatibles (`.attachtunec`) et rail.

    python cotw\cloner_arme.py PROJET --source equipment_weapon_ba_rifle_243_01 --nom equipment_weapon_ba_rifle_243_test_01 ^
        --nom-affiche "RANGER .243 TEST" --reglage damage=260 --icone image.png --sortie D:\dev\mods\essai_arme

`--icone IMAGE` fabrique l'icône du magasin depuis une image ; `--icone-de OBJET` copie celle d'un autre objet. Le rail est nécessaire (constaté en jeu : ne pas le retirer). Les champs de réglage : `python cotw\armetune.py PROJET CHEMIN.wtunec`.

**Déblocage.** La copie demande ce que demande l'arme d'origine, sauf quand celle-ci est ouverte par une récompense du jeu (champ `locked` = 0 : la .30-30, le revolver .44) : aucune récompense ne connaît le nom de la copie, qui est donc rendue disponible d'emblée (`locked` = 1). Pour garder la valeur d'origine : `--champ locked=0`.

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
- Pour la .308, la 7 mm, la .300, le levier .30-30 et les fusils à pompe, le jeu écrit aussi le nom des gestes dans la table des doigts ou les automates du joueur (le .308 et la 7 mm y sont dits « chargés par le haut ») : le mod remplace alors aussi l'archive du joueur `local_player_character.ee` (118 Mo), où ces fichiers apprennent le nouveau nom (`automate_arme.py`). La vue qu'en ont les autres joueurs en multijoueur (`network_player_character.ee`, 107 Mo) est refaite de la même façon ; elle ne se voit que chez un joueur qui a le même mod, et n'a pas été essayée en multijoueur.
- Refusé, avec la raison : les armes sans geste de réarmement (semi-automatiques) et celles dont une deuxième couche d'animation suit aussi le réarmement. En jeu, la cadence a été essayée sur la .243, puis, à la moitié de la vitesse, sur la .308, la .300 et le levier .30-30 (2026-12-26), puis sur la 7 mm et le fusil à pompe (2026-12-27). Les autres armes passent sur les fichiers du jeu, sans essai.
- `--modificateur MOD_WEAPON_NOM` choisit le nom du jeu d'animations créé ; sans lui, il suit le nom de l'arme.

## 2. Déformer le modèle d'une arme clonée : `deformer_arme.py`

Déplace des sommets du maillage et, au choix, un os du squelette : un canon allongé de 150 mm sur la Ranger. Le maillage garde ses sommets, ses os et ses textures. Détails : en-tête du fichier.

`deformer_arme.py` et `corps_arme.py` refusent aussi d'écraser un fichier. Quand `--sortie` est le dossier du clone (l'entité `.ee` à modifier y est déjà), il faut donc `--ecraser` ; sinon, donner un autre dossier de sortie. Rien n'est écrit en cas de refus.

## 3. Arme maison complète : `arme_maison.py`

Une arme à part entière (nom, textes, icône, prix, stats, réglages, **et son propre modèle 3D et ses textures**) à partir d'une fiche JSON :

    python cotw\arme_maison.py PROJET FICHE.json --sortie DOSSIER [--textures-converties DROPZONE]

`SORTIE\dropzone` doit être vide ou absent. La fiche (format dans l'en-tête de `arme_maison.py`) réunit les champs de `cloner_arme` (dont `"son_de"`, `"cadence"`, `"modificateur"` et `"incompatibles"`), l'icône, le nom du corps, la géométrie (un modèle `.glb` exporté de Blender, voir [votre modèle Blender dans le jeu](modele-blender.md), ou un `.npz`), le dossier des PNG (facultatif avec un `.glb`) et, au choix, les animations de l'arme et les gestes du joueur. Le travail se fait en trois temps :

1. `cloner_arme.py` produit l'arme (icône comprise) ;
2. `texture_arme.py` convertit les PNG en `.ddsc` et `.hmddsc` (BC1 qui garde les gris, BC3 pour `mpm`, BC5 pour les normales) ; avec `--textures-converties`, des textures déjà converties sont reprises telles quelles ;
3. `corps_arme.py` écrit le maillage à os (`.meshc`), le modèle (`.modelc`) et le squelette (`.bsk`, l'os `pipe` à la bouche du canon), puis remplace le corps de l'arme de départ dans l'entité de la nouvelle.

Exemples validés en jeu, que `arme_maison.py` ou ses modules redonnent **à l'octet près** :

- la Mossberg Patriot .243, sur la Ranger .243 : 35 fichiers en version 4 ; 37 en version 5, avec `"cadence": 0.9375` et `"modificateur": "MOD_WEAPON_PATRIOT_243"` ; 36 en version 6.1, avec 14 os en plus, 9 animations à elle et la mire de la Ranger en `"incompatibles"` ;
- la Browning BLR .308, sur le levier .30-30 : 45 fichiers en version 9, avec ses animations et ses gestes du joueur. Ses munitions, ses lunettes et ses cartouches viennent d'autres armes : ce mélange reste dans son propre script, une fiche ne sait pas le décrire.

### L'arme de départ

`"source"` est l'arme du jeu copiée : le nouveau corps se pose sur ses os et reprend ses sons, ses animations et ses gestes. Il faut donc la choisir pour sa mécanique (verrou, levier, pompe...). `corps_arme.py` lit dans l'entité ce qu'il doit remplacer.

- Acceptées, d'après leurs fichiers : les carabines .223, .243, .270, .30-06, .300, .308, .338, 6,5 mm, 7 mm, le levier .30-30, la .308 semi-automatique, le fusil à pompe calibre 12 et le revolver .44. Sur le revolver .44, le « moon clip » (la petite pièce en métal sombre qui tient les cartouches) n'est pas un matériau d'arme : il reste celui de l'arme d'origine, la géométrie n'a pas à le fournir. Essayées en jeu : la .243, la .30-30, la .308 semi-automatique et le revolver .44.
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

`joueur_arme.py` donne à l'arme ses propres gestes du joueur : la main arme le chien de la BLR, par exemple. `"retouches"` change la vitesse, le moment d'un son ou un ordre envoyé à l'arme. La durée de la mise en joue ne vient pas du geste : ralentir `ANIM_WIELD_TO_AIM` ne change rien en jeu (essai du 2026-12-28, semi-automatique .308). Le mod remplace alors les deux tables d'animations du joueur (comme pour la cadence) et, dès qu'un geste est neuf ou que le nom est écrit dans la table des doigts ou les automates, l'archive du joueur `local_player_character.ee` (118 Mo).

**Ce que DECA ne fait pas** : modéliser et animer. La géométrie, les textures et les pistes viennent d'un logiciel 3D ou de scripts (Blender, hors dépôt dans `D:\dev\scripts_agent_opus`) ; DECA lit les modèles exportés de Blender en glTF (voir [votre modèle Blender dans le jeu](modele-blender.md)), pas les OBJ ni les FBX. Un son absent du jeu n'est pas fait.

## 4. Des armes dans un fichier de mod : `construire_mod.py`

Un fichier `.cotwmod.json` (celui de l'atelier de munitions) peut aussi ajouter des armes, avec la clé `"weapons"`. Le mod entier se reconstruit alors en une commande, depuis les originaux du jeu : plus besoin d'enchaîner des `--base`.

    python cotw\construire_mod.py PROJET armes_exemple.cotwmod.json --sortie D:\dev\mods\armes_exemple

Exemple de fichier, une Ranger .243 plus puissante et un levier .30-30 un peu plus vif :

```json
{
  "format": "cotwed-mod",
  "version": 1,
  "name": "armes_exemple",
  "notes": "Deux copies d'armes du jeu : une Ranger .243 plus puissante, un levier .30-30 un peu plus vif. Aucune arme d'origine n'est modifiee.",
  "weapons": [
    {
      "source": "equipment_weapon_ba_rifle_243_01",
      "name": "equipment_weapon_ba_rifle_243_exemple_01",
      "price": 8000,
      "display_name": {"all": "RANGER .243 EXAMPLE", "fr": "RANGER .243 EXEMPLE"},
      "tuning": {"damage": "260"}
    },
    {
      "source": "equipment_weapon_la_rifle_3030_01",
      "name": "equipment_weapon_la_rifle_3030_exemple_01",
      "price": 9000,
      "display_name": {"all": "WHITLOCK .30-30 EXAMPLE", "fr": "WHITLOCK .30-30 EXEMPLE"},
      "fire_rate": 1.1
    }
  ]
}
```

Une entrée de `"weapons"` est, au choix :

- une copie d'arme : `"source"`, `"name"` et, au choix, les réglages de `cloner_arme.py` sous des clés anglaises (`"price"`, `"display_name"`, `"tuning"`, `"fire_rate"`, `"sound_from"`, `"incompatible_items"`, `"ammo_from"`, `"sights_from"`... : liste en tête de `construire_mod.py`) ;
- une arme maison : `{"sheet": "patriot/patriot.json"}`, sa fiche pour `arme_maison.py` ; `"converted_textures"` reprend des textures déjà converties.

- Les armes sont ajoutées dans l'ordre, chacune sur le résultat de la précédente, puis les munitions du mod : une munition peut donc nommer une arme du mod dans ses `"weapons"`. Les textes de tout le mod sont écrits en une fois.
- Les chemins (`"sheet"`, `"icon"`, `"converted_textures"`) sont relatifs au dossier du fichier de mod.
- Dans l'interface, ces armes se règlent dans le **Weapon Workshop** (section suivante) ; l'atelier de munitions les garde et les construit sans les modifier.
- L'exemple a été construit à partir des fichiers du jeu, sans essai en jeu.

## 5. Dans l'interface : Weapon Workshop

Guide pas à pas, avec ce que le modèle doit respecter et les messages d'erreur : [atelier-armes.md](atelier-armes.md).

Onglet **Rebuilder → Weapon Workshop** (aussi **Tools → Weapon Workshop**), avec un projet ouvert. Il édite les armes d'un fichier `.cotwmod.json` ; les munitions du même fichier se règlent dans l'Ammo Workshop. Quand les deux ateliers ont le même fichier ouvert, chacun n'enregistre que sa partie.

- **Copier une arme** : choisir une arme à gauche, **Copy into the mod**. Onglets à droite : **General** (nom, arme copiée, prix, libellé, son de tir, cadence, rail, lunettes, stats du magasin), **Ammo and sights** (décocher ce qui ne doit pas aller sur l'arme), **Tuning** (les champs du `.wtunec`, valeur d'origine et nouvelle), **Stats**, **Icon**, **Texts**.
- **Arme maison** : choisir l'arme de départ, **Custom weapon from a 3D model...**, puis le `.glb` ([votre modèle Blender dans le jeu](modele-blender.md)). L'atelier écrit la fiche à côté du fichier de mod ; onglet **3D model** : textures, nom du corps, bouche du canon, **Check the model** (compare le modèle avec l'arme de départ ; **Build** le fait aussi). Une fiche existante s'ajoute avec **Add a weapon sheet...** ; ses animations et les gestes du joueur se règlent dans l'onglet **Animations**.
- **Build** reconstruit le `dropzone` de tout le mod, comme `construire_mod.py`.

## 6. Limites

- Le mod remplace en entier `equipment_data.bin`, `equipment_stats_ui.bin`, `string_ids.stringlookup`, `spawn_weapon_defs.bin` et `spawn_sight_defs.bin`, et les deux `ub_hunter_male_*_person.asb` si la cadence ou les gestes du joueur changent (avec, au besoin, `local_player_character.ee`) : il ne se cumule pas avec un autre mod qui les touche : passez par [la fusion de mods](fusion-mods.md), ou `--base` (dropzone d'un autre mod dont partir).
- `python cotw\conflits.py DROPZONE_1 DROPZONE_2` liste les fichiers que plusieurs mods apportent avec un contenu différent (voir [utilisation.md](utilisation.md)).
- Après une mise à jour du jeu, refaire le scan du projet avant de reconstruire un mod : DECA et les outils avertissent quand le jeu a changé depuis le scan.
- Au plus 65 535 sommets par matériau (indices 16 bits).
- Un os qui n'est ni dans l'arme de départ ni parmi les os neufs est refusé.
- Semi-automatiques : le jeu retient sous un seul nom que l'arme a déjà été sortie. Une copie avec ses gestes à elle partage cette mémoire avec l'arme copiée, et le geste de première sortie peut ne se voir que sur une des deux (pas observé en jeu).
