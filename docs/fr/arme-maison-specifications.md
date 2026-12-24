# Arme maison : spécifications du modèle 3D

Relevé du 2026-12-22 sur la Ranger .243 (`equipment_weapon_ba_rifle_243_01`), build 3413561. Tout ce qui est marqué **vérifié** a été relu dans les fichiers du jeu avec les outils de DECA. Ce qui est marqué **hypothèse** n'a pas été testé en jeu. Les sections 1 à 8 datent d'avant la première arme maison ; la section 9 dit ce qui a été validé depuis.

## 1. Ce qu'il faut fournir

Pour une arme de type fusil à verrou, comme la Ranger :

- **un maillage du corps de l'arme** (crosse, fût, canon, culasse), en deux sous-maillages comme l'original : « detail » (métal) et « stock » (crosse) ;
- **un squelette** de 21 os, aux noms et dans l'ordre de la section 3 (le même que la Ranger, pour réutiliser ses animations). Des os en plus vont à la fin ;
- **des textures** : diffuse, normale et matière pour chaque partie ;
- éventuellement **un rail** (petit maillage séparé) si l'arme porte des lunettes.

Le jeu n'a ni matériau externe ni LOD pour ces modèles : le matériau est dans le `.modelc`, et il y a un seul niveau de détail.

## 2. Fichiers du jeu à remplacer (Ranger)

Dossier `models/hp_weapons/rifle_bolt_action_01/` :

- `w_carbon_rifle_body.modelc` (3,7 Ko, ADF `AmfModel`) : désigne le maillage, un matériau par sous-maillage, les textures ;
- `w_carbon_rifle_body.meshc` (134 Ko, ADF `AmfMeshHeader`) : sommets et indices ;
- `w_carbon_rifle_rail.modelc` / `.meshc` (3 Ko / 8 Ko) : le rail, 48 sommets, 42 triangles ;
- squelette : `animations/skeletons/hp_weapons/w_carbon_bolt_action_01.bsk` (2,9 Ko, Havok, pas un ADF).

Textures du corps, toutes en `.ddsc` sous `textures/` : `rifle_bolt_action_stock_01_dif/nrm/mpm`, `rifle_bolt_action_detail_01_dif/nrm/mpm`, `rifle_w_carbon_bolt_action_stock_rgb` et `..._detail_rgb`. Les `dummy_*` (`textures/dummies/`) sont des textures neutres du moteur, déjà dans le jeu : on les référence, on ne les fournit pas.

## 3. Squelette (vérifié)

21 os, nom et ordre à respecter (indice entre parenthèses). Seules les translations de référence comptent, les rotations sont quasi nulles. Les unités sont supposées en mètres (hypothèse).

`Reference` (-1) puis, tous enfants de l'indice 1 sauf indication : `weapon_handle` (0), `scope_attach` (1, position 0 ; 0,1149 ; -0,1638), `weapon_camera_position`, `mag_release_button`, `shoulder`, `pipe` (position 0 ; 0,0753 ; -0,7751 : l'extrémité du canon, qui pointe vers -Z), `bolt`, `trigger`, `left_hand_default_IKT`, `bolt_back`, `bolt_button`, `magazine_worldParent` (rotation de 180° autour de Y), `magazine` (enfant de `magazine_worldParent`), `ammo_used_worldParent`, `ammo_used` (enfant du précédent), `ammo_reload_worldParent`, `ammo_reload`, `right_hand_reload_IKT`, `left_hand_reload_IKT`, `right_hand_default_IKT`.

Rôles d'après les noms (hypothèse) : `pipe` bouche du canon, `bolt` culasse, `trigger` gâchette, `magazine` chargeur, `ammo_used` / `ammo_reload` cartouche éjectée / chargée, `*_IKT` cibles des mains, `scope_attach` point d'attache des lunettes, `weapon_camera_position` caméra de visée.

**Animations réutilisables** : les 9 fichiers `.ban` de la Ranger (`animations/hp_weapons/rifle_ba_243_01/` : rechargements `perk01` à `perk04` en vue à la première et à la troisième personne, plus `reload_cycle_01`) ont leurs pistes dans le même ordre que ce squelette (vérifié). Un modèle qui garde ces 21 noms dans cet ordre, avec les mêmes positions de référence, peut les réutiliser tels quels : conclusion probable, non testée. Si les noms ou l'ordre changent, il faut re-cibler les animations. Aucune animation de tir ni de visée n'est dans ce fichier : elles viennent d'ailleurs (non trouvé).

## 4. Maillage (vérifié, sauf mention)

- Type `SkinnedWireMesh` : maillage **skinné** (poids et indices d'os), 2 sous-maillages, 1 LOD.
  - `detail` : 2 057 sommets, 2 102 triangles ;
  - `stock` : 914 sommets, 1 301 triangles ;
  - rail : 48 sommets, 42 triangles.
- Indices en `u16` (moins de 65 536 sommets par maillage).
- Deux flux de sommets :
  - flux 0, 16 octets : position `R16G16B16_SNORM`, `WireRadius` `R16_SNORM`, poids d'os `R8G8B8A8_UNORM`, indices d'os `R8G8B8A8_UINT` ;
  - flux 1, 20 octets : UV0 et UV1 `R16G16_SNORM`, normale et tangente `R32_UNIT_VEC_AS_FLOAT`, couleur `R32_R8G8B8A8_UNORM_AS_FLOAT`.
- Boîte englobante du corps (mètres, hypothèse) : X de -0,022 à 0,048, Y de -0,063 à 0,098, Z de -0,784 à 0,256, soit **1,04 m sur Z**. Z est l'axe long (crosse vers -Z), Y est le haut : déduit, pas mesuré. La longueur du canon n'a pas été mesurée.
- Non établi : quel os porte quels sommets, le sens de `WireRadius`, le décodage exact des positions (échelle `PackingData`).

## 5. Matériaux et textures

- Un `AmfMaterial` par sous-maillage, `RenderBlockId` « WeaponCamo », avec des constantes `WeaponCamoConstants` (tuilage, rotation de plan, couleurs). 14 emplacements de texture par matériau : 3 réels (diffuse, normale, matière) plus une texture « rgb », le reste en `dummy_*`. L'ordre des emplacements n'est pas vérifié : le plus sûr est de repartir du `.modelc` de la Ranger et de ne remplacer que les chemins.
- Formats des textures (vérifié dans l'en-tête) : diffuse BC1 2048×2048, normale BC5 2048×2048, matière BC3 2048×2048, « rgb » de la crosse BC1 1024×1024. Chaîne de mips : 9 niveaux (hypothèse). Le pipeline de la cartouche écrit des BC1 1024×512 en 11 niveaux, groupe 8 : c'est une base, pas la même taille.

## 6. Entité de l'arme (`.ee`, RTPC `.epe`)

Classe `CBulletWeaponBase`. Propriétés qui désignent le modèle : `base_model` (chemin du `.modelc` du corps), `model_skeleton` (chemin du squelette, écrit en `.skeleton` dans l'`.epe` alors que le `.ee` embarque un `.bsk`).

Composants `CModelAttachementWeaponComponent` : `model.bullet_used` (os `ammo_used`), `model.bullet_new` (os `ammo_reload`), `model.rail` (le rail), `model.picatinny.long` (rail picatinny, position 0 ; 0,088 ; -0,099). Point de tir `SWeaponPoint` « FirePosition » (type 2, hypothèse : la bouche).

Drapeaux de lunette de la Ranger : `weapon_has_scope` = 0 et `weapon_has_special_sight` = 0. Le clone fonctionne avec ces valeurs, donc ces drapeaux ne sont pas la clé.

## 7. Lunettes

- La position d'une lunette sur l'arme est donnée par le `.attachtunec` de chaque lunette (entrée `WeaponAttachData` par arme : décalages de la lunette, du rail et de l'adaptateur) et par `ScopeOffsetSettings` dans le `.wtunec` de l'arme. `cloner_arme.py` copie ces entrées de la source pour une arme clonée.
- Pour que ces décalages tombent juste sur une arme maison, il faut **garder `scope_attach` à la même position** que la Ranger (0 ; 0,115 ; -0,164) et la hauteur du rail alignée sur lui. Les décalages de lunette sont de l'ordre de 0,02 à 0,04 m en hauteur et de 0 à 0,19 m en profondeur selon la lunette : c'est ce que les lunettes de la Ranger attendent.
- Si le modèle maison a une autre géométrie, les décalages se règlent dans le `.wtunec` de l'arme (`ScopeOffsetSettings`) et dans l'entrée d'arme des `.attachtunec`.

## 8. Mains

`default_rifle.wtunec` : deux points de prise, (0 ; -1,6 ; 0,25) pour `GripHand` 0 et (0 ; 0 ; 0) pour `GripHand` 1. `weapon_rifles_attach_settings.wtunec` : décalage de l'arme dans la main du joueur (-1 ; 0 ; -20) et de l'IA (0 ; 0 ; 12) avec rotation (180 ; 0 ; 180). Unités et sens non vérifiés.

## 9. Ce que DECA sait faire aujourd'hui, et ce qui manque

Sait faire (testé) :
- cloner une arme entière avec son propre réglage de tir (`cotw/cloner_arme.py`), ses stats, ses lunettes et son rail ; au choix avec le son de tir d'une autre arme (`cotw/son_arme.py`) et sa propre cadence (`cotw/animations_arme.py`), validés en jeu le 2026-12-23 ;
- écrire un modèle de cartouche (`cartouche.py`, `amf_ecriture.py`, `modele_munition.py`) avec relecture par DECA ;
- **déformer le modèle d'une arme clonée** (`cotw/deformer_arme.py`, `cotw/modele_maillage.py`, tests dans `cotw/tests/test_deformer_arme.py`) : déplacer des sommets de son `.meshc` skinné (positions décodées, déplacées, re-quantifiées ; boîtes englobantes recalculées), rediriger son `.modelc` vers ce nouveau maillage, déplacer un os de son squelette `.bsk` (un seul nombre changé sur place) et réécrire l'entité `.ee` pour désigner ces trois fichiers. Les fichiers produits sont relus à l'octet près (`amf_ecriture.verifier_aller_retour`).

**Validé en jeu (2026-12-22)** : Ranger .243 à canon allongé de 150 mm (346 sommets sur 2 057 déplacés de -0,15 m, os `pipe` déplacé dans le squelette) : le jeu l'accepte et il fonctionne parfaitement. Les fichiers que produit `deformer_arme.py` sont identiques à l'octet à ceux de ce mod (`D:\dev\mods\essai_maillage_os`). C'est une déformation du maillage existant : mêmes sommets en nombre, mêmes os, mêmes textures, mêmes poids de peau.

**Arme maison complète, validée en jeu (2026-12-22)** : la Mossberg Patriot .243, modèle neuf (9 087 + 6 021 sommets, textures de 4096 px), indépendante de la Ranger sauf pour le son. Outils : `cotw/arme_maison.py` (fiche JSON), `cotw/corps_arme.py` (maillage à os, `.modelc`, `.bsk`, entité), `cotw/texture_arme.py` (PNG vers `.ddsc` et `.hmddsc`), `cloner_arme.py` (arme, icône, textes, stats). Depuis le projet DECA, ils redonnent les 35 fichiers du mod à l'octet près. Mode d'emploi : [armes.md](armes.md).

**Ce qui est fait en dehors de DECA** : la géométrie, le dépliage des UV et la peinture des textures (Blender, scripts dans `D:\dev\scripts_agent_opus`). DECA lit la géométrie d'un `.npz` ; il ne lit ni OBJ, ni FBX, ni glTF.

**Os en plus et animations propres, validés en jeu (2026-12-24)** : la Patriot .243 version 6, 35 os dont 14 neufs, 9 animations réécrites, ressorts portés par deux os. Outils : `cotw/squelette_ecriture.py` (les os neufs vont après ceux du jeu, dont le numéro ne change pas), `cotw/ban_ecriture.py` (pistes remplacées ou ajoutées dans un `.ban`), `cotw/gestes_arme.py` (copie sous un nom neuf et table de l'arme). Le jeu relie une piste à un os par les 16 bits bas du hash32 de son nom : deux os d'un squelette ne peuvent pas avoir le même.

**Autre base que la Ranger, validée en jeu (2026-12-24)** : la Browning BLR .308 sur le levier .30-30 (22 os, crosse et métal dans l'autre ordre), avec ses propres gestes du joueur (`cotw/joueur_arme.py`). `cotw/corps_arme.py` lit dans l'entité le modèle, les matériaux, les textures et les os à remplacer. Sur 13 armes examinées, 12 ont le même format de sommets et de textures ; seul le revolver .44 est refusé (un de ses matériaux n'est pas `WeaponCamo`).

**Archive du joueur** (`local_player_character.ee`, 118 Mo) : le jeu la lit par blocs de 32 Mo dans ses archives, mais de 28 Mo dans le dropzone. Une entrée à cheval sur deux blocs le fait planter au lancement. `cotw/sarc.py` range pour le dropzone et rejoue ce chargement.

**Manque encore** :
1. **Un import de maillage standard** (glTF avec squelette recommandé : os nommés, poids de peau, deux jeux d'UV, matériaux nommés comme les sous-maillages) à la place du `.npz` propre à la chaîne Blender.
2. **Un squelette refait de zéro** : une arme garde les os et la hiérarchie de sa source, et n'en gagne que de nouveaux.
3. **Un son de tir absent du jeu** : une arme peut prendre celui d'une autre, mais DECA n'écrit pas de banque FMOD.
4. **La cadence des armes dont les gestes sont nommés ailleurs dans les fichiers du joueur** (.308, .30-30, fusils à pompe...).
5. **Les cartouches, les lunettes et les munitions d'une autre arme que la source** : la BLR les mélange, par un script à elle.

## 10. Non vérifié

Échelle des unités, orientation des axes, sens de `GripHand`, type 2 de `FirePosition`, lien os-sommets, nombre exact de mips des `.ddsc`, fichier des animations de tir et de visée, rôle exact de l'os `pipe` dans le jeu (son déplacement accompagne l'allongement du canon ; non comparé à la variante sans déplacement d'os).
