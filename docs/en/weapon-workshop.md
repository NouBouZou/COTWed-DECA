# Weapon Workshop: step by step

[Version française](../fr/atelier-armes.md)

The Weapon Workshop adds weapons to the game without changing the original ones. There are two ways: **copy a game weapon** and change its settings (a few minutes, try this first), or **put your own 3D model** on the mechanics of a game weapon.

## Before you start

- A DECA project opened on your game. After a game update, scan it again (**File → New Project → Delete and rescan**), otherwise the files you build will be wrong.
- Open the workshop with the **Rebuilder → Weapon Workshop** tab, or **Tools → Weapon Workshop**. Loading the list of game weapons takes a moment.
- Left: the game weapons. Middle: your mod and its weapons. Right: the settings of the selected weapon. Bottom: **Build** and the report.
- A weapon **in red** has a problem: the reason is written under its settings, and **Build** stays grey until it is fixed.

## Way 1: copy a weapon

1. Pick a weapon on the left (the filter searches the names), then **Copy into the mod**.
2. Name the mod (middle column), then **Save**. The `.cotwmod.json` file is your mod.
3. Set the weapon (table below). Nothing is mandatory: without changes it is a plain copy.
4. **Build**, at the bottom.
5. Install the result (see "Build and install").

| Tab and field | What it expects |
|---|---|
| General → Internal name | ASCII letters, digits and `_`, different from every weapon of the game and of the mod. Keep it: your save file knows the weapon by it. |
| General → Price | the store price, when the box is ticked |
| General → Shot sound | the shot sound of another game weapon |
| General → Rate of fire | speed of the gesture between two shots, times the copied weapon's (1 = same, 0.5 = twice slower). Above 1 it quickly looks unrealistic. Refused on semi-automatics. |
| General → Copy the scope rail | keep it ticked: the game needs it for scopes |
| Ammo and sights | untick what should not fit the weapon. Keep at least one ammunition. You can also take from another weapon: see [Mixing several weapons](#mixing-several-weapons). |
| Tuning | shooting settings: leave empty to keep the original value, otherwise a number |
| Stats | the bars shown in the store. They do not change how it shoots. |
| Icon | the source's icon, another weapon's, or your image (PNG with transparent background, side view, ideally 640 × 320) |
| Texts | displayed name and description, for all languages or one by one |
| Animations | custom weapons only (optional): the weapon's own animations and player gestures (see [armes.md](../fr/armes.md), French) |

## Mixing several weapons

At the bottom of the **Ammo and sights** tab:

| Control | Effect |
|---|---|
| Another weapon + **Add its ammunition** | the new weapon also fires that weapon's ammunition, even of another caliber. Untick the copied weapon's own to change caliber altogether. |
| Another weapon + **Add its sights** | it also takes its scopes, placed as on that weapon: check in game. Fixed iron sights are never taken. |
| **Remove the added ones** | removes everything added this way |
| Zeroing distances of | the sight-in distances of another weapon, to take along with its ammunition |
| Cartridge models of | the cartridge and casing of another weapon. Only weapons that show them qualify (.243, .308, semi-automatic .308, .44 revolver); others are refused. |

Several weapons can be added, one after the other. The shot sound of another weapon is chosen in the **General** tab.

## Way 2: your own 3D model

Your model replaces the body of a game weapon. It keeps that weapon's skeleton, animations, sounds and player gestures.

### What the Blender file must respect

Check this list **before** exporting. Almost every error comes from one of these points.

- [ ] **Only the weapon is in the file.** Delete Blender's default Cube, any floor, and the imported original weapon. Cameras and lights are ignored, and so are objects whose name starts with `_`.
- [ ] **In meters, barrel towards +Y, top towards +Z**, where the original weapon is (a rifle is about 1.1 m long).
- [ ] **Every face has a material.** For the rifles with two materials (.243, .223, .300, .30-30, .308 semi-automatic): `metal` and `crosse` (or `stock`), with a prefix if you like (`rifle_metal`). For the .270, .30-06, .308, .338, 6.5 mm, 7 mm, pump shotgun and .44 revolver: **one** material only, any name.
- [ ] **Every object is UV unwrapped.**
- [ ] **65,535 vertices at most per material.**
- [ ] No shape keys, 4 bones at most per vertex.
- [ ] **Moving parts** are separate objects whose name ends with `@` and a bone of the weapon: `handle@bolt`, `trigger@trigger`, `mag@magazine_worldParent`. Without this, **nothing moves**.
- [ ] **An empty object named `muzzle`** at the end of the barrel, for the muzzle flash.
- [ ] Textures plugged into a **Principled BSDF** (PNG or JPEG images).

Export: **File → Export → glTF 2.0**, format **glTF Binary (.glb)**, *Data → Mesh*: **Apply Modifiers**, **UVs**, **Normals**, **Tangents**. More about textures and bones: [blender-models.md](blender-models.md).

### In the workshop

1. On the left, pick the source weapon, the one whose mechanics look most like yours.
2. **Custom weapon from a 3D model...**, then pick your `.glb`. If the mod was never saved, you are asked to save it first: a **sheet** (`rifle.json`) describing the weapon is written next to it.
3. **3D model** tab: click **Check the model**. The result is shown at the bottom.
   - *problem(s) would stop the build*: fix them in Blender, export again under the same name, check again.
   - *Warnings*: the build will work, but read them.
   - *Model*: size, materials and bone of each part, and the bones of the source weapon.
4. Set the name, price and icon as in way 1.
5. **Build**. Textures of 4096 × 4096 take a few minutes.

Do not pick a `.npz` file unless you know where it comes from: it is an internal format, and the intermediate files of a script are not geometries. The animations and player gestures of a sheet are edited in the **Animations** tab.

## Build and install

- **Build** writes a `dropzone` folder in the output folder (by default `mods\<mod name>`, next to the DECA folder).
- Copy **the content** of this `dropzone` into the game's `dropzone` folder.
- Steam launch options: `--vfs-fs dropzone --vfs-archive archives_win64 --vfs-archive patch_win64 --vfs-archive dlc_win64 --vfs-fs .`
- Two mods that replace the same files do not add up: put your weapons and ammunition in **one** mod file. For someone else's mod, see [Merging mods](mod-merger.md).

## Error messages and fixes

| Message | What to do |
|---|---|
| *Material "material" (on Cube) is not one of the source weapon* | Blender's default Cube is still there: delete it. For another object, give it the `metal` or `crosse` material. |
| *No part uses the material "crosse"* | Your source weapon has two materials: use both, or pick a weapon with one. |
| *The source weapon takes one material only* | Give every object the same material. |
| *does not match the texture prefix* | **3D model** tab, **Texture prefix** field: type the word the message suggests. |
| *is not a weapon geometry* | This file is not a model: pick the `.glb` exported from Blender. |
| *Bone "..." does not exist on the source weapon* | The word after `@` must be a bone of the list given by the message. |
| *Object "..." has no UV map* / *has no normals* | Unwrap the object, and tick **UVs** and **Normals** when exporting. |
| *Object "..." holds loose edges or points* | Delete loose edges and vertices, or the object. |
| *Some faces have no material* | Give every object a material. |
| *Two different materials count as "metal"* | The game has one set of textures per material: merge them. |
| *Shape keys are not supported* | Apply or remove the shape keys. |
| *vertices, the game takes 65535 at most* | Simplify the mesh (*Decimate* modifier) or reduce UV seams. |
| *The source weapon cannot take a custom model* | Pick another source weapon. |
| *3D model not found* / *Textures folder not found* / *Icon image not found* | The file has moved: **Browse...** again. |
| *This name already exists in the game* / *Two weapons of the mod have the same internal name* | Change the **Internal name**. |
| *No ammunition fits this weapon* | **Ammo and sights** tab: tick one ammunition. |
| *rate of fire: this weapon has no cycling animation* or *the second animation layer* | This weapon cannot have its own rate of fire: untick **Own rate of fire**. |
| *files already in ...* (on Build) | The output folder holds other files: choose another folder, or tick **Replace files not written by the previous build**. |
| *the game was updated since this project was scanned* | Scan the project again. |

Warnings of **Check the model**:

| Warning | What it means |
|---|---|
| *Every part follows the whole weapon* | No part has a bone: the bolt and trigger will stay still. |
| *surprising for a weapon* (size) | Wrong unit, wrong direction, or one object too many in the file. |
| *No muzzle position* | The muzzle flash will be where the original weapon's muzzle is. |
| *mirrored UVs* | The relief of these faces may look wrong. |

Another message? Keep the text of the report at the bottom of the window and attach it to a [GitHub issue](https://github.com/NouBouZou/COTWed-DECA/issues).
