# Mettre votre modèle Blender dans le jeu : guide pour le modeleur

[English version](../en/blender-models.md)

Ce guide s'adresse à quelqu'un qui sait modéliser une arme dans Blender et ne connaît pas DECA. Votre modèle remplace le **corps** d'une arme du jeu, que l'on copie : la copie est une arme à part entière (nom, prix, fiche dans la boutique), et l'arme d'origine ne change pas. Elle garde de l'arme d'origine le squelette, les animations, les gestes du joueur, les sons et les lunettes.

Essayé en jeu avec la Ranger .243 et le levier .30-30 comme bases. L'import depuis Blender a été vérifié en comparant sa sortie à ce que Blender affiche (Blender 5.3), puis en jeu le 2026-12-27 avec un modèle venu d'un `.glb`.

## 1. Choisir l'arme de départ

Prenez l'arme du jeu dont le mécanisme ressemble le plus à la vôtre.

| Arme de départ | Nom interne (`"source"`) | Matières à créer | Squelette (`animations/skeletons/hp_weapons/`) | Modèle (`models/hp_weapons/`) |
|---|---|---|---|---|
| .243 à verrou (Ranger) | `equipment_weapon_ba_rifle_243_01` | `metal`, `crosse` | `w_carbon_bolt_action_01` | `rifle_bolt_action_01/w_carbon_rifle_body` |
| .223 à verrou | `equipment_weapon_ba_rifle_223_01` | `metal`, `crosse` | `rifle_223_01` | `rifle_223_01/rifle_223_a` |
| .270 à verrou | `equipment_weapon_ba_rifle_270_01` | une seule | `rifle_270_01` | `rifle_270_01/bolt_action_rifle_270_a` |
| .30-06 à verrou | `equipment_weapon_ba_rifle_3006_01` | une seule | `rifle_3006_01` | `rifle_3006_01/rifle_3006_01_a` |
| .300 à verrou | `equipment_weapon_ba_rifle_300_01` | `metal`, `crosse` | `rifle_bolt_action_300_01` | `rifle_bolt_action_300_01/rifle_bolt_action_300_01` |
| .308 à verrou | `equipment_weapon_ba_rifle_308_01` | une seule | `rifle_bolt_action_308_01` | `rifle_bolt_action_308_01/rifle_bolt_action_308_01` |
| .338 à verrou | `equipment_weapon_ba_rifle_338_01` | une seule | `rifle_bolt_action_338_01` | `rifle_bolt_action_338_01/rifle_bolt_action_338_01` |
| 6,5 mm à verrou | `equipment_weapon_ba_rifle_6_5mm_01` | une seule | `rifle_b14_01` | `rifle_b14_6_55_mm_01/rifle_b14_01_a` |
| 7 mm à verrou | `equipment_weapon_ba_rifle_7mm_01` | une seule | `rifle_bolt_action_7mm_01` | `rifle_bolt_action_7mm_01/rifle_bolt_action_7mm_01` |
| .30-30 à levier | `equipment_weapon_la_rifle_3030_01` | `metal`, `crosse` | `rifle_lever_action_30-30_01` | `rifle_lever_action_30-30_01/leveraction_rifle_3030_a` |
| .308 semi-automatique | `equipment_weapon_sa_rifle_308_01` | `metal`, `crosse` | `rifle_semi_auto_308_01` | `rifle_semi_auto_308_01/rifle_sa_308_01` |
| Pompe calibre 12 | `equipment_weapon_pa_shotgun_12ga_01` | une seule | `shotgun_pump_action_01` | `shotgun_pump_action_01/shotgun_shotgun` |

Le revolver .44 n'est pas géré. « Une seule » : un seul matériau, au nom de votre choix.

## 2. Voir l'arme d'origine dans Blender

Il faut DECA installé et un projet ouvert sur votre jeu ([utilisation.md](utilisation.md)). Depuis le dossier de DECA, environnement activé, pour la Ranger :

    python cotw\exporter_animation.py PROJET --squelette animations/skeletons/hp_weapons/w_carbon_bolt_action_01.skeleton ^
        --modele models/hp_weapons/rifle_bolt_action_01/w_carbon_rifle_body.modelc --sortie D:\modeles\ranger_origine

Dans Blender : *Fichier > Importer > glTF 2.0*. Vous obtenez l'arme et son armature, aux os nommés comme dans le jeu. Ces fichiers viennent du jeu : gardez-les pour vous, ne les publiez pas.

## 3. Modéliser

- **En mètres, à la place de l'arme d'origine** : canon vers **+Y**, dessus vers **+Z**. Posez votre modèle sur l'original : poignée, détente, devant et levier d'armement aux mêmes endroits, car les mains du joueur font les gestes de l'arme d'origine.
- **Les pièces qui bougent** (culasse, détente, chargeur...) : des objets séparés, à l'endroit exact de celles d'origine, sur le même axe. L'os les fait bouger autour de son propre point.
- **65 535 sommets au plus par matière** (un sommet compte double sur une couture d'UV ou une arête dure). À titre d'exemple, la Patriot fait environ 75 000 triangles sur deux matières.
- **UV** : chaque objet doit être déplié. Évitez les îlots en miroir : le relief de la carte de normales risque d'y être faux.
- Un seul niveau de détail : le modèle sert à toutes les distances.

## 4. Matériaux et textures

Un matériau **Principled BSDF** par matière, nommé `metal` ou `crosse` (`stock` marche aussi), ou librement si l'arme de départ n'en a qu'une. Plusieurs matériaux de même nom (`metal.001`) doivent avoir les mêmes textures : le jeu n'en a qu'un jeu par matière.

| Dans Blender | Devient dans le jeu |
|---|---|
| *Base Color* (image ou couleur unie) | la couleur |
| *Normal* (image par un nœud *Normal Map*, convention OpenGL, celle de Blender) | le relief |
| image occlusion-rugosité-métal du glTF : vert dans *Roughness*, bleu dans *Metallic* (par un nœud *Separate Color*) | rugosité et métal |
| occlusion (rouge), par le groupe *glTF Material Output* de Blender | occlusion |

C'est le branchement que l'export glTF de Substance Painter et de Blender attend. Images en PNG ou JPEG, de côté 512 à 4096 en puissance de 2 (sinon elles sont redimensionnées). La couleur de la Patriot est en 4096 x 4096.

Le jeu a en plus un **masque de camouflage** (noir : pas de camouflage). Pour en avoir un, mettez `<prefixe>_<matiere>_rgb.png` dans le dossier `"textures"` de la fiche (section 7). De même, une image `<prefixe>_<matiere>_dif.png`, `_nrm.png` ou `_mpm.png` dans ce dossier remplace celle du modèle.

## 5. Dire quelle pièce suit quel os

Une pièce qui ne bouge pas seule n'a **rien à faire** : elle suit l'arme. Pour les autres, le plus simple est d'ajouter `@os` à la fin du nom de l'objet : `levier@bolt`, `detente@trigger`, `chargeur@magazine_worldParent`.

Os courants des armes à verrou : `bolt` (culasse et levier), `bolt_back` (noix à l'arrière), `bolt_button` (sûreté), `trigger` (détente), `magazine_worldParent` (chargeur), `ammo_used` (douille éjectée), `ammo_reload` (cartouche qu'on recharge). Le levier .30-30 a `lever`, `hammer`, `leverBar`, `chamber`, `lever_lock` ; la semi-automatique et la pompe ont leurs propres noms : ce sont ceux de l'armature importée à l'étape 2. Un os qui n'existe pas dans l'arme de départ est refusé, avec la liste de ceux qui existent.

Autres moyens, au choix : des groupes de sommets au nom des os, sur l'armature importée (4 os par sommet au plus, pour une pièce qui se déforme) ; un parentage à un os ; une propriété personnalisée `os` sur l'objet (cocher alors *Custom Properties* à l'export).

**La bouche du canon** : un objet vide nommé `muzzle` au bout du canon. Il place l'os `pipe`, la bouche du canon pour le jeu. Sans lui, c'est celle de l'arme d'origine.

Les animations du fichier glTF ne sont pas importées : les pièces bougent comme celles de l'arme de départ.

## 6. Exporter

Supprimez d'abord les maillages de l'arme d'origine (l'armature peut rester). Un objet dont le nom commence par `_` est ignoré. Puis *Fichier > Exporter > glTF 2.0* :

- format **glTF Binary (.glb)** ;
- *Transform* : **+Y Up** coché (par défaut) ;
- *Data > Mesh* : **Apply Modifiers** (sinon vos miroirs, biseaux et subdivisions sont perdus), **UVs**, **Normals**, **Tangents** ;
- *Include > Custom Properties* : seulement si vous avez utilisé la propriété `os`.

## 7. Vérifier, puis fabriquer l'arme

La vérification ne demande aucun fichier du jeu :

    python cotw\importer_gltf.py D:\modeles\fusil.glb --prefixe fusil --sortie D:\modeles\controle

Elle affiche la taille du modèle, le nombre de sommets par matière, chaque pièce avec son os, et écrit les textures telles que le jeu les recevra.

La **fiche** de l'arme est un fichier JSON posé à côté du modèle, `fusil.json` :

```json
{
  "arme": {"source": "equipment_weapon_ba_rifle_243_01", "nom": "equipment_weapon_ba_rifle_243_fusil_01",
           "libelle": ".243 Bolt-Action Rifle (MON FUSIL)", "prix": 8000, "nom_affiche": ["MON FUSIL"]},
  "corps": {"nom": "fusil", "prefixe": "fusil"},
  "geometrie": "fusil.glb"
}
```

`"nom"` et `"prefixe"` : lettres, chiffres et `_`, différents de tout autre mod. Les autres réglages (icône, statistiques, son de tir, cadence) sont décrits en tête de `cotw/arme_maison.py` et dans [armes.md](armes.md).

    python cotw\arme_maison.py PROJET D:\modeles\fusil.json --sortie D:\mods\fusil

Comptez quelques minutes, surtout pour les textures. Le contenu de `D:\mods\fusil\dropzone` se copie dans le dossier `dropzone` du jeu. Ce mod remplace des tables communes (équipement, textes) : pour l'utiliser avec un autre mod d'arme ou de munition, voir `--base` et les fichiers `.cotwmod.json` dans [armes.md](armes.md).

**Sans ligne de commande** : ouvrez votre projet dans DECA, puis **Rebuilder → Weapon Workshop**. Choisissez l'arme de départ, cliquez sur **Custom weapon from a 3D model...** et prenez votre `.glb`. L'atelier écrit la fiche pour vous. Réglez le nom et le prix, cliquez sur **Check the model** (onglet **3D model**), qui compare votre modèle avec l'arme de départ, puis sur **Build**. Pas à pas et messages d'erreur : [atelier-armes.md](atelier-armes.md).

## Ce qui ne passe pas encore

- des animations propres depuis Blender (les animations sur mesure passent par `gestes_arme.py`, à part) ;
- des animaux ou des personnages ;
- un nombre de matières différent de celui de l'arme de départ.
