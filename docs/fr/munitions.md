# Ajouter une munition

[← Documentation détaillée](README.md) · [README du dépôt (anglais)](../../README.md)

## État au 2026-10-07

**Une munition ajoutée fonctionne en jeu.** Elle est visible au magasin, s'achète, affiche ses propres stats (`--stats-de` et `--stat`), son nom et sa description, ainsi que le logo de possession. Elle se charge, se tire et consomme ses propres munitions. Plusieurs copies d'une même munition coexistent avec elle sans bloquer le changement de munition (test14). Pour cela, quatre fichiers sont déposés dans `dropzone`, tous écrits sans rien écraser :

| Fichier | Format | Rôle |
|---|---|---|
| `settings/hp_settings/equipment_data.bin` | RTPC | l'objet (prix, compatibilités, DLC, `locked`…) |
| `settings/spawn_ammunition_defs.bin` | RTPC | lien nom → entité |
| `editor/entities/…/<nom>.ee` | SARC | entité propre (`.epe` avec `item_id`, `tuning_file`, `_object_id` nouveaux ; instance du `.ammotunec` renommée) |
| `settings/hp_settings/equipment_stats_ui.bin` | ADF (XLSBook) | stats affichées et logo de possession |

**Nom et description propres** (`--nom-affiche`, `--description`, vérifiés en jeu) : un cinquième fichier, `settings/hp_settings/string_ids.stringlookup` (ADF StringLookup, table de traduction des 10 langues), reçoit les clés `<nom>_name` et `<nom>_description`, que désignent `display_name` et `display_description` de la nouvelle munition. Le fichier passe de 38,8 à 49,4 Mo (les anciennes copies des tableaux triés restent en place).

**Balistique propre** (`--balistique CHAMP=VALEUR`, `--classes`, ou `"ballistics"` / `"classes"` dans un fichier de mod ; vérifié en jeu le 2026-12-28 avec 10 projectiles par tir, une grande dispersion et une énergie de 200 J ; une masse quadruplée ne se voit pas à courte distance, et la traçante activée n'a montré aucune traînée sur une balle de carabine) : les valeurs du `.ammotunec` de l'entité propre sont modifiées (pénétration, expansion, masse, traçante, classes d'animaux…), sans toucher la source. `python cotw\ammotune.py PROJET OBJET` liste les champs et leurs valeurs. Dans l'Ammo Workshop, onglet **Ballistics** : valeur copiée de chaque champ et nouvelle valeur, classes d'animaux à cocher (avec « Own entity » seulement). Les stats affichées viennent de la ligne de stats : les mettre en accord.

**Ce que font les champs du `.ammotunec`** (lu dans le code d'un build de 2020 grâce à ses symboles de débogage, `pdb_2020.py` ; à revérifier sur le jeu actuel) :
- **Vitesse initiale :** `v0 = √(2 × kinetic_energy / mass)`. L'énergie reçoit d'abord le bonus du module de l'arme, puis le multiplicateur du perk d'énergie à la bouche ; `velocity_deviance` (0 à 1) retire ensuite une part aléatoire de `v0`. Unités SI : pour la .243 SP (2 618 J, 0,00616 kg), `v0` ≈ 922 m/s.
- **Trajectoire**, à chaque image :
  - traînée `½ × ρ × drag_coefficient × (π × diameter² / 4) × v²`, où ρ est la densité de l'air donnée par la météo ;
  - vent `½ × ρ × drag_coefficient × S × vent²` : la force ne dépend pas de la vitesse de la balle ; S va de la section frontale (vent dans l'axe) à `diameter × length` (vent de travers), et le vent est réduit sous le couvert (occlusion du ciel) ;
  - gravité : `gravity_strength` du réglage **de l'arme**, pas de la munition ;
  - dans l'eau, la balle perd 200 m/s par seconde.
- `ballistic_coefficient_front` et `_side` existaient en 2020 sans être lus par la trajectoire ; ils ont disparu du `.ammotunec` actuel.
- **Blessures :** chaque organe traversé ajoute une perte de santé par seconde, pendant la durée propre à l'organe (−1 : permanente), égale à `(expansion + projectile_damage) × énergie à l'impact × multiplicateur de l'organe`.
  - L'expansion croît avec la profondeur au taux `projectile_expansion_rate` jusqu'à `projectile_max_expansion`, puis décroît au taux `projectile_contraction_rate`.
  - L'énergie restante baisse de `½ × densité de l'organe × (mass / section) × projectile_penetration` par mètre d'organe, et la balle s'arrête dans l'organe où elle tombe à zéro. Telle qu'écrite, une `projectile_penetration` plus grande freine davantage : à confronter aux valeurs des munitions du jeu. Les valeurs du jeu vont dans ce sens (relevé du 2026-12-20 sur les 46 munitions de carabine) : chaque balle à pointe molle (SP), décrite comme pénétrant moins, a une valeur double de la balle à pointe polymère du même calibre (.243 : 0,107 contre 0,053 ; .270, .308, .30-06 : 0,120 contre 0,052 à 0,060).

**Icône propre** (`--icone IMAGE` ou `--icone-de OBJET`, ou `"icon"` / `"icon_from"` dans un fichier de mod ; vérifiée en jeu, test16) : une texture `textures/ui/items/ammo/<nom>_alpha.ddsc` est ajoutée, et `display_icon` de la nouvelle munition la désigne. `--icone` la fabrique depuis une image (PNG à fond transparent de préférence, mise à 640 × 320 en gardant les proportions) : compression BC3 et 9 niveaux de détail par `cotw/icone.py`, en-tête repris de l'icône de la source, contrôle par un décodage de référence et par la lecture de DECA. `--icone-de` copie l'icône d'un autre objet. Dans un fichier de mod, le chemin de l'image est relatif au fichier. Dans l'Ammo Workshop, onglet **Icon** : icône de la source, copie de celle d'une autre munition, ou image choisie (aperçu, chemin enregistré relatif au fichier de mod quand l'image est dans son dossier).

**Modèle de cartouche** (`--modele-de OBJET`, `--modele`, `--modele-douille`, ou `"model_from"` / `"model"` / `"casing_model"` dans un fichier de mod) : l'entité d'une munition peut déclarer le modèle de la cartouche chargée et de la douille éjectée (`base_model` des composants `fresh_round` et `empty_casing` du `.epe`), et l'outil les écrit dans l'entité propre de la nouvelle munition. **L'arme a le dernier mot** (test17 : la Ranger .243 a ignoré le modèle déclaré) :
- une arme sans composant de cartouche (`CModelAttachementWeaponComponent` aux points `ammo_reload` / `ammo_used`), comme les .223 et .270 du jeu, affiche le modèle de la munition ;
- une arme qui a ses propres composants (Ranger .243…) affiche toujours les siens. L'outil refuse alors, sauf avec `--basculer-armes` (`"convert_weapons": true`) : les composants sont retirés de l'entité de l'arme, et leur modèle est déclaré dans chaque munition compatible qui n'en déclare pas, pour que leur aspect ne change pas (vérifié en jeu, test18 : la .243 SP garde sa balle avec la Ranger basculée). Les entités de ces munitions, et celle de l'arme, sont alors des fichiers du mod ;
- une arme dont les cartouches changent sur événement (`show_event` / `hide_event` ; relevé : 12GA semi-automatique type 2, 16GA 1897, 10GA superposé et semi-automatique, .410) n'est pas prise en charge : refus.

**Les fichiers du modèle vont dans l'entité** (test18) : la copie qui déclarait le modèle du slug 12GA n'affichait rien au rechargement. Les 83 munitions du jeu qui déclarent un modèle embarquent dans leur `.ee` le `.modelc`, son maillage (`.meshc`) et ses textures (`.ddsc`) ; un modèle n'est affiché que si une entité chargée le contient (la Ranger embarque celui de la .243, d'où la balle de la .243 SP). L'outil embarque donc ces fichiers dans l'entité de la munition, pris dans l'entité qui les contient déjà (munition dont on reprend le modèle, arme basculée), sinon dans le jeu ; la liste vient de la table des chaînes du `.modelc`. Le rapport de dépendances signale un modèle déclaré mais pas embarqué (`absent`). Vérifié en jeu (test19, 2026-12-19) : avec la Ranger basculée, la copie qui déclare le modèle du slug l'affiche au rechargement.

`python cotw\modele_munition.py PROJET OBJET` affiche les modèles déclarés par une munition.

**Modèle fait maison** (2026-12-20, `cotw/cartouche.py`, clé `"assets"` d'un fichier de mod) : `cartouche.py` fabrique un modèle de cartouche neuf, sans rien reprendre d'une munition du jeu sauf la grammaire des fichiers : un profil de révolution (cotes SAAMI de l'étui .243 Win, balle à pointe molle de type Core-Lokt) donne le maillage de la cartouche et celui de la douille tirée (`.meshc`, intérieur noirci visible par la bouche), leurs modèles (`.modelc`, matériau `GeneralR2`) et trois textures 1024 × 512 peintes par le programme (`_dif`, `_nrm`, `_mpm` : laiton, cuivre, plomb, culot marqué, amorce frappée sur la douille). Les fichiers ADF sont écrits par `cotw/amf_ecriture.py`, qui récrit à l'octet près les 41 modèles et maillages de munitions du jeu ; le schéma (définition des types) est lu dans un modèle .243 du jeu. Tout est relu par DECA. `--icone IMAGE.png` rend aussi une icône 640 × 320 à partir du modèle lui-même (`cotw/rendu.py`, rendu logiciel, fond transparent).

`python cotw\cartouche.py PROJET --sortie cotw\mods\modeles\MA_MUNITION --icone cotw\mods\icones\ma_munition.png`

Dans le fichier de mod, `"assets": "modeles/MA_MUNITION"` (dossier relatif au fichier, rangé comme un dropzone) rend ces fichiers visibles par leur chemin virtuel : `"model"` et `"casing_model"` peuvent alors désigner les `.modelc` du mod, qui n'existent pas dans le jeu. Ils sont embarqués dans l'entité de la munition (avec maillage et textures) et écrits aussi dans le dropzone. Exemple : `corelokt_243.cotwmod.json` (Remington Core-Lokt .243 100 gr). Vérifié en jeu le 2026-12-20.

**Étiquettes de spawn** (`--etiquettes A,B,C`, ou `"tags"` dans un fichier de mod) : les étiquettes de l'entrée de `spawn_ammunition_defs.bin` (`ammo_cal_243`, `ammo_type_sp`, `ammunition`…), à la place de celles de la source ; le nom de la munition reste en tête, comme dans le jeu. Leur rôle en jeu est inconnu : une étiquette absente du jeu est signalée, le nom d'un autre objet est refusé.

**Dépendances restantes** (section `Remaining dependencies`, 2026-10-07, `cotw/dependances.py`) : chaque construction (ligne de commande, `construire_mod`, atelier) se termine par une section qui dit, élément par élément, ce que chaque munition ajoutée doit encore à un objet d'origine, d'après les fichiers produits :

| Statut | Sens |
|---|---|
| `shared` | le jeu lit une ressource d'un objet d'origine : entité, clé de traduction, icône, modèle de l'arme, son (`.fmod_guids`), nom d'instance du réglage… ; « (ammunition of the mod) » quand c'est une autre munition du même mod |
| `missing` | élément manquant : pas de ligne de stats, aucun modèle |
| `unknown` | non déterminé (fichier illisible, ligne de stats placée après la première ligne vide…) |
| `inherited` | valeur recopiée, encore égale à celle d'origine : champs d'`equipment_data`, étiquettes, valeurs balistiques… |
| `own` | propre à la munition |

Elle signale aussi les incohérences connues, par exemple des classes affichées (ligne de stats) différentes de celles du réglage balistique. `python cotw\dependances.py PROJET MOD.cotwmod.json [--json FICHIER]` construit le mod en mémoire et n'affiche que cette analyse.

**Tout cela se fait aussi dans l'interface** (**Tools → Ammo Workshop…**, depuis le 2026-10-04). On y édite un **fichier de mod** (`.cotwmod.json`) qui liste les munitions à ajouter. **Build** reconstruit le dropzone du mod depuis les originaux du jeu, en une passe, avec exactement les mêmes octets que la ligne de commande. Exemple : [`cotw/mods/test14.cotwmod.json`](../../cotw/mods/test14.cotwmod.json).

Onglets de l'éditeur d'une munition : **General** (nom, source, prix, entité, champs), **Weapons**, **Stats**, **Ballistics**, **Icon**, **Model** (2026-12-21) et **Texts**. L'onglet **Model** règle le modèle de la cartouche : aucun, les modèles d'une autre munition du jeu, ou des fichiers `.modelc` propres (cartouche chargée et douille éjectée) ; la case **Convert the weapons…** correspond à `--basculer-armes` ; les **étiquettes de spawn** (`--etiquettes`) se règlent dans le même onglet, ainsi que le **dossier des fichiers propres** du mod (clé `assets`, commun à toutes ses munitions). Un modèle exige l'entité propre : sinon l'atelier le signale en rouge, comme pour la balistique. Avec « Source entity », le champ **Entity path** peut désigner le fichier d'une autre entité (clé `entity_path`) ; vide, la munition charge l'entité de la source. La construction avertit si le chemin n'existe ni dans le jeu ni dans le mod.
