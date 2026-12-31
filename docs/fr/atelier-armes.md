# Weapon Workshop : guide pas à pas

[English version](../en/weapon-workshop.md)

Le Weapon Workshop ajoute des armes au jeu sans toucher aux armes d'origine. Il y a deux chemins : **copier une arme du jeu** et changer ses réglages (quelques minutes, commencez par là), ou **mettre votre propre modèle 3D** sur la mécanique d'une arme du jeu.

## Avant de commencer

- Un projet DECA ouvert sur votre jeu ([liseuse.md](liseuse.md)). Après une mise à jour du jeu, refaites le scan (**File → New Project → Delete and rescan**), sinon les fichiers construits seront faux.
- L'atelier s'ouvre par l'onglet **Rebuilder → Weapon Workshop**, ou **Tools → Weapon Workshop**. La liste des armes du jeu met un moment à se charger.
- À gauche : les armes du jeu. Au milieu : votre mod et ses armes. À droite : les réglages de l'arme choisie. En bas : **Build** et le rapport.
- Une arme **en rouge** a un problème : la raison est écrite sous les réglages, et **Build** reste grisé tant qu'elle n'est pas corrigée.

## Chemin 1 : copier une arme

1. Choisissez une arme à gauche (le filtre cherche dans les noms), puis **Copy into the mod**.
2. Donnez un nom au mod (colonne du milieu), puis **Save**. Le fichier `.cotwmod.json` est votre mod.
3. Réglez l'arme (tableau ci-dessous). Rien n'est obligatoire : sans changement, c'est une copie de l'arme.
4. **Build**, en bas.
5. Installez le résultat (voir « Construire et installer »).

| Onglet et champ | Ce qu'il attend |
|---|---|
| General → Internal name | lettres sans accent, chiffres et `_`, différent de toutes les armes du jeu et du mod. Gardez-le : c'est lui qui désigne l'arme dans votre sauvegarde. |
| General → Price | le prix en boutique, si la case est cochée |
| General → Shot sound | le son de tir d'une autre arme du jeu |
| General → Rate of fire | vitesse du réarmement, en fois celle de l'arme copiée (1 = pareil, 0,5 = deux fois plus lent). Au-delà de 1, ça devient vite irréaliste. Refusé sur les semi-automatiques. |
| General → Copy the scope rail | à garder coché : le jeu en a besoin pour les lunettes |
| Ammo and sights | décochez ce qui ne doit pas aller sur l'arme. Gardez au moins une munition. Vous pouvez aussi prendre à une autre arme : voir [Mélanger plusieurs armes](#mélanger-plusieurs-armes). |
| Tuning | les réglages de tir : laissez vide pour garder la valeur d'origine, sinon un nombre |
| Stats | les barres affichées en boutique. Elles ne changent pas le tir. |
| Icon | l'icône de la source, celle d'une autre arme, ou votre image (PNG à fond transparent, vue de côté, idéalement 640 × 320) |
| Texts | nom affiché et description, pour toutes les langues ou langue par langue |
| Animations | arme maison seulement (facultatif) : animations propres de l'arme et gestes du joueur (voir [armes.md](armes.md)) |

## Mélanger plusieurs armes

Dans l'onglet **Ammo and sights**, en bas :

| Commande | Effet |
|---|---|
| Another weapon + **Add its ammunition** | la nouvelle arme tire aussi les munitions de cette arme, même d'un autre calibre. Décochez celles de l'arme copiée pour changer complètement de calibre. |
| Another weapon + **Add its sights** | elle accepte aussi ses lunettes, à la place qu'elles ont sur cette arme : vérifiez en jeu. Les mires fixes ne sont jamais prises. |
| **Remove the added ones** | retire tout ce qui a été ajouté ainsi |
| Zeroing distances of | distances de réglage de la visée d'une autre arme, à prendre avec ses munitions |
| Cartridge models of | cartouche et douille d'une autre arme. Seules les armes qui en montrent s'y prêtent (.243, .308, .308 semi-automatique, revolver .44) ; les autres sont refusées. |

On peut ajouter plusieurs armes, l'une après l'autre. Le son de tir d'une autre arme se choisit dans l'onglet **General**.

## Chemin 2 : votre modèle 3D

Votre modèle remplace le corps d'une arme du jeu. Il garde son squelette, ses animations, ses sons et les gestes du joueur.

### Ce que le fichier Blender doit respecter

Vérifiez cette liste **avant** d'exporter. Presque toutes les erreurs viennent d'un de ces points.

- [ ] **Seulement l'arme dans le fichier.** Supprimez le cube par défaut de Blender, le sol, l'arme d'origine importée. Les caméras et les lumières sont ignorées, comme les objets dont le nom commence par `_`.
- [ ] **En mètres, canon vers +Y, dessus vers +Z**, à la place de l'arme d'origine (une carabine fait environ 1,1 m).
- [ ] **Chaque face a un matériau.** Pour la plupart des carabines à deux matières (.243, .223, .300, .30-30, .308 semi-automatique) : `metal` et `crosse`, avec au besoin un préfixe (`fusil_metal`). Pour la .270, la .30-06, la .308, la .338, la 6,5 mm, la 7 mm, le pompe et le revolver .44 : **un seul** matériau, au nom libre.
- [ ] **Chaque objet est déplié** (UV).
- [ ] **65 535 sommets au plus par matériau.**
- [ ] Pas de clés de forme, 4 os au plus par sommet.
- [ ] **Les pièces qui bougent** sont des objets séparés dont le nom finit par `@` et un os de l'arme : `culasse@bolt`, `detente@trigger`, `chargeur@magazine_worldParent`. Sans cela, **rien ne bouge**.
- [ ] **Un objet vide nommé `muzzle`** au bout du canon, pour la flamme du tir.
- [ ] Textures branchées sur un **Principled BSDF** (images PNG ou JPEG).

Export : **Fichier → Exporter → glTF 2.0**, format **glTF Binary (.glb)**, *Data → Mesh* : **Apply Modifiers**, **UVs**, **Normals**, **Tangents**. Détails sur les textures et les os : [modele-blender.md](modele-blender.md).

### Dans l'atelier

1. Choisissez à gauche l'arme de départ, celle dont la mécanique ressemble à la vôtre.
2. **Custom weapon from a 3D model...**, puis prenez votre `.glb`. Si le mod n'est pas encore enregistré, l'atelier vous le fait enregistrer d'abord : il écrit à côté une **fiche** (`fusil.json`) qui décrit l'arme.
3. Onglet **3D model** : cliquez sur **Check the model**. Le résultat s'affiche en bas.
   - *problem(s) would stop the build* : corrigez dans Blender, exportez de nouveau sous le même nom, recommencez.
   - *Warnings* : la construction marchera, mais lisez-les.
   - *Model* : la taille, les matières et l'os de chaque pièce, et les os de l'arme de départ.
4. Réglez le nom, le prix, l'icône comme au chemin 1.
5. **Build**. Les textures en 4096 × 4096 demandent quelques minutes.

Ne prenez pas un fichier `.npz` sauf si vous savez d'où il vient : c'est un format interne, et les fichiers intermédiaires d'un script n'en sont pas. Les animations et les gestes du joueur d'une fiche se règlent dans l'onglet **Animations**.

## Construire et installer

- **Build** écrit un dossier `dropzone` dans le dossier de sortie (par défaut `mods\<nom du mod>`, à côté du dossier de DECA).
- Copiez **le contenu** de ce `dropzone` dans le dossier `dropzone` du jeu.
- Options de lancement Steam : `--vfs-fs dropzone --vfs-archive archives_win64 --vfs-archive patch_win64 --vfs-archive dlc_win64 --vfs-fs .`
- Deux mods qui remplacent les mêmes fichiers ne se cumulent pas : mettez vos armes et vos munitions dans **un seul** fichier de mod. Pour le mod de quelqu'un d'autre, voyez [la fusion de mods](fusion-mods.md).

## Messages d'erreur et solutions

| Message | Quoi faire |
|---|---|
| *Material "material" (on Cube) is not one of the source weapon* | Le cube par défaut de Blender est resté : supprimez-le. Pour un autre objet, donnez-lui le matériau `metal` ou `crosse`. |
| *No part uses the material "crosse"* | Votre arme de départ a deux matières : il faut les deux, ou choisir une arme à une matière. |
| *The source weapon takes one material only* | Donnez le même matériau à tous les objets. |
| *does not match the texture prefix* | Onglet **3D model**, champ **Texture prefix** : mettez le mot que le message propose. |
| *is not a weapon geometry* | Ce fichier n'est pas un modèle : prenez le `.glb` exporté de Blender. |
| *Bone "..." does not exist on the source weapon* | Le mot après `@` doit être un os de la liste donnée par le message. |
| *Object "..." has no UV map* / *has no normals* | Dépliez l'objet, et cochez **UVs** et **Normals** à l'export. |
| *Object "..." holds loose edges or points* | Supprimez les arêtes et les sommets isolés, ou l'objet. |
| *Some faces have no material* | Donnez un matériau à chaque objet. |
| *Two different materials count as "metal"* | Le jeu n'a qu'un jeu de textures par matière : fusionnez ces matériaux. |
| *Shape keys are not supported* | Appliquez ou supprimez les clés de forme. |
| *vertices, the game takes 65535 at most* | Simplifiez le maillage (modificateur *Decimate*) ou réduisez les coutures d'UV. |
| *The source weapon cannot take a custom model* | Choisissez une autre arme de départ. |
| *3D model not found* / *Textures folder not found* / *Icon image not found* | Le fichier a changé de place : **Browse...** de nouveau. |
| *This name already exists in the game* / *Two weapons of the mod have the same internal name* | Changez **Internal name**. |
| *No ammunition fits this weapon* | Onglet **Ammo and sights** : cochez une munition. |
| *rate of fire: this weapon has no cycling animation* ou *the second animation layer* | Cette arme ne permet pas de changer la cadence : décochez **Own rate of fire**. |
| *files already in ...* (au Build) | Le dossier de sortie contient des fichiers d'autre chose : changez de dossier, ou cochez **Replace files not written by the previous build**. |
| *the game was updated since this project was scanned* | Refaites le scan du projet. |

Les avertissements de **Check the model** :

| Avertissement | Ce que ça veut dire |
|---|---|
| *Every part follows the whole weapon* | Aucune pièce n'a d'os : la culasse et la détente resteront immobiles. |
| *surprising for a weapon* (taille) | Mauvaise unité, mauvaise orientation, ou un objet en trop dans le fichier. |
| *No muzzle position* | La flamme du tir sera à l'endroit de la bouche de l'arme d'origine. |
| *mirrored UVs* | Le relief de ces faces risque d'être faux. |

Un autre message ? Gardez le texte du rapport en bas de la fenêtre et joignez-le à une [demande d'aide sur GitHub](https://github.com/NouBouZou/COTWed-DECA/issues).
