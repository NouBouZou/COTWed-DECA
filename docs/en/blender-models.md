# Getting your Blender model into the game: a guide for modellers

[Version française](../fr/modele-blender.md)

This guide is for someone who can model a gun in Blender and has never used DECA. Your model replaces the **body** of a game weapon, which is copied first: the copy is a weapon of its own (name, price, store entry) and the original is left untouched. The copy keeps the original's skeleton, animations, player hand movements, sounds and scopes.

Tested in game with the .243 Ranger and the .30-30 lever rifle as bases. The Blender import was checked by comparing its output with what Blender shows (Blender 5.3), and a model coming from a `.glb` was tried in game on 2026-12-27. DECA's commands and sheet keys are in French.

## 1. Pick a base weapon

Take the game weapon whose mechanism is closest to yours.

| Base weapon | Internal name (`"source"`) | Materials to create | Skeleton (`animations/skeletons/hp_weapons/`) | Model (`models/hp_weapons/`) |
|---|---|---|---|---|
| .243 bolt action (Ranger) | `equipment_weapon_ba_rifle_243_01` | `metal`, `stock` | `w_carbon_bolt_action_01` | `rifle_bolt_action_01/w_carbon_rifle_body` |
| .223 bolt action | `equipment_weapon_ba_rifle_223_01` | `metal`, `stock` | `rifle_223_01` | `rifle_223_01/rifle_223_a` |
| .270 bolt action | `equipment_weapon_ba_rifle_270_01` | one | `rifle_270_01` | `rifle_270_01/bolt_action_rifle_270_a` |
| .30-06 bolt action | `equipment_weapon_ba_rifle_3006_01` | one | `rifle_3006_01` | `rifle_3006_01/rifle_3006_01_a` |
| .300 bolt action | `equipment_weapon_ba_rifle_300_01` | `metal`, `stock` | `rifle_bolt_action_300_01` | `rifle_bolt_action_300_01/rifle_bolt_action_300_01` |
| .308 bolt action | `equipment_weapon_ba_rifle_308_01` | one | `rifle_bolt_action_308_01` | `rifle_bolt_action_308_01/rifle_bolt_action_308_01` |
| .338 bolt action | `equipment_weapon_ba_rifle_338_01` | one | `rifle_bolt_action_338_01` | `rifle_bolt_action_338_01/rifle_bolt_action_338_01` |
| 6.5 mm bolt action | `equipment_weapon_ba_rifle_6_5mm_01` | one | `rifle_b14_01` | `rifle_b14_6_55_mm_01/rifle_b14_01_a` |
| 7 mm bolt action | `equipment_weapon_ba_rifle_7mm_01` | one | `rifle_bolt_action_7mm_01` | `rifle_bolt_action_7mm_01/rifle_bolt_action_7mm_01` |
| .30-30 lever action | `equipment_weapon_la_rifle_3030_01` | `metal`, `stock` | `rifle_lever_action_30-30_01` | `rifle_lever_action_30-30_01/leveraction_rifle_3030_a` |
| .308 semi-auto | `equipment_weapon_sa_rifle_308_01` | `metal`, `stock` | `rifle_semi_auto_308_01` | `rifle_semi_auto_308_01/rifle_sa_308_01` |
| 12 gauge pump | `equipment_weapon_pa_shotgun_12ga_01` | one | `shotgun_pump_action_01` | `shotgun_pump_action_01/shotgun_shotgun` |

The .44 revolver is not supported. "One": a single material, named as you like.

## 2. Look at the original weapon in Blender

You need DECA installed with a project opened on your game ([how to, in French](../fr/utilisation.md)). From the DECA folder, virtual environment active, for the Ranger:

    python cotw\exporter_animation.py PROJECT --squelette animations/skeletons/hp_weapons/w_carbon_bolt_action_01.skeleton ^
        --modele models/hp_weapons/rifle_bolt_action_01/w_carbon_rifle_body.modelc --sortie D:\models\ranger_original

In Blender: *File > Import > glTF 2.0*. You get the weapon and its armature, with the game's bone names. These files come from the game: keep them to yourself, do not publish them.

## 3. Model

- **In metres, where the original weapon is**: barrel towards **+Y**, top towards **+Z**. Lay your model over the original: grip, trigger, forend and bolt handle in the same places, because the player's hands move as they do with the original.
- **Moving parts** (bolt, trigger, magazine...): separate objects, exactly where the original ones are, on the same axis. A bone moves them around its own point.
- **65,535 vertices per material at most** (a vertex on a UV seam or a hard edge counts twice). For scale, the Patriot mod has about 75,000 triangles over two materials.
- **UVs**: every object must be unwrapped. Avoid mirrored islands: the normal map is likely to light wrong there.
- A single level of detail: the model is used at every distance.

## 4. Materials and textures

One **Principled BSDF** material per part type, named `metal` or `stock` (or `crosse`), or anything if the base weapon has a single one. Materials with the same name (`metal.001`) must use the same textures: the game holds one set per material.

| In Blender | In the game |
|---|---|
| *Base Color* (image or flat colour) | colour |
| *Normal* (image through a *Normal Map* node, OpenGL convention, Blender's) | surface relief |
| glTF occlusion-roughness-metallic image: green into *Roughness*, blue into *Metallic* (through a *Separate Color* node) | roughness and metal |
| occlusion (red), through Blender's *glTF Material Output* group | occlusion |

This is the wiring the glTF export of Substance Painter and Blender expects. PNG or JPEG images, 512 to 4096 pixels per side, powers of two (others are resized). The Patriot mod uses a 4096 x 4096 base colour.

The game also has a **camouflage mask** (black: no camouflage). To provide one, put `<prefix>_<material>_rgb.png` in the sheet's `"textures"` folder (section 7), with `crosse` as the material name for the stock. Likewise, a `_dif.png`, `_nrm.png` or `_mpm.png` image there replaces the one from the model.

## 5. Say which part follows which bone

A part that does not move on its own needs **nothing**: it follows the weapon. For the others, the simplest way is to end the object name with `@bone`: `handle@bolt`, `blade@trigger`, `mag@magazine_worldParent`.

Common bones on bolt actions: `bolt` (bolt and handle), `bolt_back` (cocking piece), `bolt_button` (safety), `trigger`, `magazine_worldParent` (magazine), `ammo_used` (ejected case), `ammo_reload` (cartridge being loaded). The .30-30 lever rifle has `lever`, `hammer`, `leverBar`, `chamber`, `lever_lock`; the semi-auto and the pump have their own: they are the ones of the armature imported in step 2. A bone the base weapon does not have is refused, and the error lists the ones it has.

Other ways: vertex groups named after the bones, on the imported armature (4 bones per vertex at most, for a part that deforms); parenting to a bone; a custom property `os` on the object (then tick *Custom Properties* when exporting).

**Muzzle**: an empty object named `muzzle` at the end of the barrel. It places the `pipe` bone, the game's muzzle. Without it, the original weapon's muzzle is used.

Animations in the glTF file are not imported: parts move like those of the base weapon.

## 6. Export

First delete the original weapon's meshes (the armature may stay). An object whose name starts with `_` is ignored. Then *File > Export > glTF 2.0*:

- format **glTF Binary (.glb)**;
- *Transform*: **+Y Up** ticked (default);
- *Data > Mesh*: **Apply Modifiers** (otherwise mirrors, bevels and subdivisions are lost), **UVs**, **Normals**, **Tangents**;
- *Include > Custom Properties*: only if you used the `os` property.

## 7. Check, then build the weapon

The check needs no game file:

    python cotw\importer_gltf.py D:\models\rifle.glb --prefixe rifle --sortie D:\models\check

It prints the size of the model, the vertex count per material, each part with its bone, and writes the textures as the game will get them (messages are in French).

The weapon **sheet** is a JSON file next to the model, `rifle.json`:

```json
{
  "arme": {"source": "equipment_weapon_ba_rifle_243_01", "nom": "equipment_weapon_ba_rifle_243_myrifle_01",
           "libelle": ".243 Bolt-Action Rifle (MY RIFLE)", "prix": 8000, "nom_affiche": ["MY RIFLE"]},
  "corps": {"nom": "myrifle", "prefixe": "rifle"},
  "geometrie": "rifle.glb"
}
```

`"nom"` and `"prefixe"`: letters, digits and `_`, unlike any other mod's. `"libelle"`: shown label, `"prix"`: price, `"nom_affiche"`: display name. Other settings (icon, stats, shot sound, rate of fire) are described at the top of `cotw/arme_maison.py` and in [armes.md](../fr/armes.md).

    python cotw\arme_maison.py PROJECT D:\models\rifle.json --sortie D:\mods\rifle

Allow a few minutes, mostly for textures. Copy the contents of `D:\mods\rifle\dropzone` into the game's `dropzone` folder. This mod replaces shared tables (equipment, texts): to use it with another weapon or ammunition mod, see `--base` and `.cotwmod.json` files in [armes.md](../fr/armes.md).

**Without the command line**: open your project in DECA, then **Rebuilder → Weapon Workshop**. Select the base weapon, click **Custom weapon from a 3D model...** and pick your `.glb`. The workshop writes the sheet for you. Set the name and price, click **Check the model** (**3D model** tab), which compares your model with the base weapon, then **Build**. Step by step, with the error messages: [weapon-workshop.md](weapon-workshop.md).

## Not supported yet

- your own animations from Blender (custom animations go through `gestes_arme.py`, separately);
- animals or characters;
- a number of materials different from the base weapon's.
