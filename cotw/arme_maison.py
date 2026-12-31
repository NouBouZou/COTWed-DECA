#!/usr/bin/env python3
"""
Fabrique une arme maison complete : une arme du jeu clonee (cloner_arme.py : nom, texte, icone, prix, stats, reglage de
tir, lunettes, rail) dont le corps (maillage, squelette, textures) est remplace par le votre (corps_arme.py). Au choix,
ses pieces bougent a leur facon, avec des os en plus (gestes_arme.py), et la main du joueur aussi (joueur_arme.py).
Valide en jeu : Mossberg Patriot .243 sur la Ranger .243 (le 2026-12-22, puis avec sa cadence, puis avec 14 os en plus) ;
Browning BLR .308 sur le levier .30-30 (le 2026-12-24).

Tout tient dans une fiche JSON. Les chemins relatifs sont ceux du dossier de la fiche :

    {
      "arme":  {"source": "equipment_weapon_ba_rifle_243_01", "nom": "equipment_weapon_ba_rifle_243_patriot_01",
                "libelle": ".243 Bolt-Action Rifle (MOSSBERG PATRIOT .243)", "prix": 8000,
                "nom_affiche": ["MOSSBERG PATRIOT .243"], "description": ["...", "fr=..."],
                "champs": ["capacity_cost=3.0"], "reglages": {"scatter_minimum": "0.70"},
                "stats_valeurs": {"Stat Accuracy": "82"}, "stats_cellules_propres": true,
                "incompatibles": ["equipment_sight_rifle_illum_iron_ba_rifle_243_01"],
                "son_de": "equipment_weapon_ba_rifle_3006_01", "cadence": 0.94},
      "icone": "patriot_243_icone.png",
      "corps": {"nom": "patriot_243", "prefixe": "patriot", "z_bouche": -0.8085},
      "geometrie": "patriot_geo.npz",
      "textures": "textures",
      "animations": {"pistes": "patriot_pistes.npz"},
      "joueur": {"fichiers": "gestes_joueur", "retouches": [{"gestes": ["elmer_w029_fp_*_to_reload"], "vitesse": 0.8}]}
    }

"arme" reprend les champs de cloner_arme.Arme (source, nom et le reste, tous facultatifs sauf ces deux-la). "source" :
n'importe quelle arme du jeu dont corps_arme.py sait remplacer le corps ; "incompatibles" : objets de la source (une mire
faite pour elle, par exemple) qui ne vont pas sur la nouvelle arme ; "son_de" : arme du jeu dont prendre le son de tir ;
"munitions_de", "lunettes_de" (listes d'armes dont elle recoit aussi les munitions, les lunettes), "zerotage_de" et
"cartouches_de" (arme dont prendre les distances de zerotage, les modeles de cartouche) ;
"cadence" : vitesse du rearmement, en fois celle de la source.
"corps" : voir corps_arme.Corps ; "geometrie" : un modele glTF exporte de Blender (.glb ou .gltf, voir importer_gltf.py)
ou le .npz que decrit corps_arme.py ; "textures" : dossier des PNG, 4 par matiere (texture_arme.py). Avec un glTF, les
textures viennent de ses materiaux et "textures" est facultatif : une image presente dans ce dossier remplace celle du
modele ; la bouche du canon vient aussi du modele (objet vide "muzzle"), sauf si "corps" la donne. Avec
--textures-converties DOSSIER, les .ddsc et .hmddsc deja convertis (dossier au format dropzone) sont repris tels quels :
c'est bien plus rapide.
"animations" (facultatif) : voir gestes_arme.Gestes ; "pistes" est un .npz, "fichiers" un dossier de .ban.
"joueur" (facultatif) : voir joueur_arme.GestesJoueur ; memes "pistes" et "fichiers", pour les animations du joueur.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\arme_maison.py PROJET FICHE.json --sortie DOSSIER [--base DROPZONE] [--textures-converties DROPZONE]
PROJET : projet DECA (dossier contenant db\\core.db). Les fichiers vont dans DOSSIER\\dropzone, le rapport dans
DOSSIER\\rapport_arme.txt. Le dossier de sortie doit etre vide : le mod remplace en entier equipment_data.bin,
equipment_stats_ui.bin, string_ids.stringlookup, spawn_weapon_defs.bin et spawn_sight_defs.bin (avec "cadence" ou
"joueur", les deux tables d'animations du joueur et, au besoin, son archive), et ne se cumule pas avec un autre mod qui
les touche (--base : dropzone d'un autre mod dont partir, pour les reunir).
"""
import argparse
import dataclasses
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Callable, Dict, Optional

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import cloner_arme as CA  # noqa: E402
import cloner_munition as CM  # noqa: E402
import corps_arme as CO  # noqa: E402
import gestes_arme as GA  # noqa: E402
import importer_gltf as IG  # noqa: E402
import joueur_arme as JA  # noqa: E402
import sarc as S  # noqa: E402

GLTF = ('.glb', '.gltf')


class EArmeMaison(Exception):
    pass


@dataclasses.dataclass
class Fiche:
    arme: CA.Arme
    corps: CO.Corps
    geometrie: Path                                 # .npz, ou modele .glb / .gltf
    textures: Optional[Path] = None                 # dossier des PNG
    animations: Optional[GA.Gestes] = None
    joueur: Optional[JA.GestesJoueur] = None


def _choisir(quoi: str, valeurs, classe, obligatoires=()):
    """Champs d'une partie de la fiche, controles contre ceux de sa classe."""
    if not isinstance(valeurs, dict):
        raise EArmeMaison('sheet, "{}": an object {{...}} is expected'.format(quoi))
    connus = [x.name for x in dataclasses.fields(classe)]
    mauvais = sorted(set(valeurs) - set(connus))
    if mauvais:
        raise EArmeMaison('sheet, "{}": unknown fields {} (possible: {})'.format(quoi, mauvais, ', '.join(connus)))
    manque = [k for k in obligatoires if k not in valeurs]
    if manque:
        raise EArmeMaison('sheet, "{}": {} required'.format(quoi, ', '.join('"{}"'.format(k) for k in manque)))
    return dict(valeurs)


def _gestes(quoi: str, valeurs, classe, relatif: Callable[[str], Path]):
    """Partie "animations" ou "joueur" : le .npz et le dossier de .ban sont lus."""
    v = _choisir(quoi, valeurs, classe)
    try:
        if 'pistes' in v:
            with np.load(relatif(v['pistes'])) as z:
                v['pistes'] = {k: z[k] for k in z.files}
        if 'fichiers' in v:
            dossier = relatif(v['fichiers'])
            v['fichiers'] = {f.stem: f.read_bytes() for f in sorted(dossier.glob('*.ban'))}
            if not v['fichiers']:
                raise EArmeMaison('sheet, "{}": no .ban in {}'.format(quoi, dossier))
    except (OSError, ValueError) as e:
        raise EArmeMaison('sheet, "{}": {}'.format(quoi, e))
    return classe(**v)


def lire_fiche(chemin: Path) -> Fiche:
    chemin = Path(chemin)
    try:
        f = json.loads(chemin.read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        raise EArmeMaison('sheet unreadable: {} ({})'.format(chemin, e))
    inconnus = sorted(set(f) - {'arme', 'icone', 'corps', 'geometrie', 'textures', 'animations', 'joueur'})
    manque = [k for k in ('arme', 'corps', 'geometrie') if k not in f]
    if inconnus or manque:
        raise EArmeMaison('sheet: unknown keys {} / missing {}'.format(inconnus, manque))

    def relatif(p: str) -> Path:
        return (chemin.parent / Path(p)).expanduser().resolve()

    a = _choisir('arme', f['arme'], CA.Arme, ('source', 'nom'))
    if f.get('icone'):
        a['icone'] = str(relatif(f['icone']))
    c = _choisir('corps', f['corps'], CO.Corps, ('nom', 'prefixe'))
    return Fiche(CA.Arme(**a), CO.Corps(**c), relatif(f['geometrie']),
                 relatif(f['textures']) if f.get('textures') else None,
                 _gestes('animations', f['animations'], GA.Gestes, relatif) if 'animations' in f else None,
                 _gestes('joueur', f['joueur'], JA.GestesJoueur, relatif) if 'joueur' in f else None)


def charger_corps(fiche: Fiche, converties: Optional[Path] = None, dire: Callable[[str], None] = print):
    """(corps, geometrie, textures) d'une fiche : le .npz et ses PNG, ou un modele glTF (importer_gltf.py), qui donne
    aussi les textures et la bouche du canon. ``converties`` : dossier au format dropzone des textures deja
    converties."""
    corps, modele = fiche.corps, None
    if fiche.geometrie.suffix.lower() in GLTF:
        dire('glTF model: {}'.format(fiche.geometrie.name))
        modele = IG.importer(fiche.geometrie, corps.prefixe)
        for ligne in modele.rapport:
            dire(ligne)
        if modele.bouche is not None:                # la fiche passe avant le modele
            y, z = (round(v, 4) for v in modele.bouche)
            corps = dataclasses.replace(corps, y_bouche=y if corps.y_bouche is None else corps.y_bouche,
                                        z_bouche=z if corps.z_bouche is None else corps.z_bouche)
        geo = modele.geometrie
    else:
        with np.load(fiche.geometrie) as f:
            geo = {k: f[k] for k in f.files}
    if converties is not None:
        return corps, geo, CO.lire_textures(corps, converties, geo)
    if modele is None:
        if fiche.textures is None:
            raise EArmeMaison('neither "textures" in the sheet nor already converted textures')
        return corps, geo, CO.convertir_textures(corps, fiche.textures, geo)
    with tempfile.TemporaryDirectory() as tmp:       # images du modele, puis celles de la fiche par-dessus
        for png in IG.ecrire_textures(modele, corps.prefixe, Path(tmp)):
            autre = fiche.textures / png.name if fiche.textures is not None else None
            if autre is not None and autre.is_file():
                dire('texture taken from the folder of the sheet: ' + png.name)
                shutil.copyfile(autre, png)
        return corps, geo, CO.convertir_textures(corps, Path(tmp), geo)


def fabriquer(vfs, arme: CA.Arme, corps: CO.Corps, geometrie, textures: Dict[str, bytes],
              base: Optional[Path] = None, etape: Optional[Callable[[str], None]] = None,
              animations: Optional[GA.Gestes] = None, joueur: Optional[JA.GestesJoueur] = None,
              textes: Optional[list] = None) -> CA.Resultat:
    """Arme clonee (cloner_arme.construire), puis gestes du joueur, animations et corps remplaces dans son entite.
    ``geometrie`` : mapping du .npz ; ``textes`` : voir cloner_arme.construire."""
    dire = etape or (lambda texte: None)
    corps.valider()
    if joueur is not None:                       # la cadence se regle dans les memes tables que les gestes
        res = CA.construire(vfs, dataclasses.replace(arme, cadence=None, modificateur=None), base, etape, textes)
    else:
        res = CA.construire(vfs, arme, base, etape, textes)
    fichiers, ordre = dict(res.fichiers), res.chemins()
    chemin_ee = ordre[2]
    if not chemin_ee.endswith('.ee'):
        raise EArmeMaison('entity of the weapon not found among the produced files: {}'.format(ordre[:3]))
    ee, log = fichiers[chemin_ee], []
    if joueur is not None:
        dire('player animations: its two animation tables and its archive (about 1 min)')
        ee, neufs, lignes = JA.regler(ee, arme.source, arme.nom, corps.nom, joueur, arme.cadence,
                                      lambda v: CM.load(vfs, base, v), arme.modificateur)
        fichiers.update(neufs)
        ordre += [p for p in neufs if p not in ordre]
        log += lignes
    os_neufs = []
    if animations is not None:
        dire('animations of the weapon')
        ee, lignes = GA.arme(ee, corps.nom, arme.source, arme.nom, animations, arme.cadence is not None)
        os_neufs = GA.os_neufs(animations.pistes)
        log += lignes
    dire('corps')
    log += ['', 'Body of the weapon replaced in ' + chemin_ee]
    neuf = CO.assembler(ee, chemin_ee, geometrie, corps, textures, log, os_neufs)
    ordre += [p for p in neuf if p not in fichiers]
    fichiers.update(neuf)
    return CA.Resultat([(p, fichiers[p]) for p in ordre], res.rapport + log)


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    ap = argparse.ArgumentParser(description='Fabrique une arme maison : arme clonee et corps remplace.')
    ap.add_argument('projet', help='projet DECA (dossier contenant db\\core.db)')
    ap.add_argument('fiche', help='fiche JSON de l\'arme')
    ap.add_argument('--sortie', required=True, help='dossier de sortie (vide) ; les fichiers vont dans SORTIE\\dropzone')
    ap.add_argument('--base', help='dossier au format dropzone dont partir, s\'il contient deja ces fichiers')
    ap.add_argument('--textures-converties', metavar='DROPZONE',
                    help='dossier au format dropzone qui contient deja les .ddsc et .hmddsc du corps')
    args = ap.parse_args(argv)
    sortie = Path(args.sortie).expanduser().resolve()
    drop = sortie / 'dropzone'
    if drop.exists() and any(drop.iterdir()):
        raise SystemExit('ERROR: {} is not empty'.format(drop))
    try:
        fiche = lire_fiche(Path(args.fiche))
        corps, geo, textures = charger_corps(
            fiche, Path(args.textures_converties) if args.textures_converties else None)
        vfs = _projet.open_project(args.projet)
        res = fabriquer(vfs, fiche.arme, corps, geo, textures, _projet.base_dir(args.base), print, fiche.animations,
                        fiche.joueur)
    except (EArmeMaison, CA.EClone, CO.ECorps, IG.EImport, S.ESarc, OSError) as e:
        raise SystemExit('ERROR: {}'.format(e))
    rapport = res.rapport + [''] + CM.ecrire_fichiers(res.fichiers, drop)
    sortie.mkdir(parents=True, exist_ok=True)
    (sortie / 'rapport_arme.txt').write_text('\n'.join(rapport) + '\n', encoding='utf-8')
    print('{} files in {}'.format(len(res.fichiers), drop))
    return 0


if __name__ == '__main__':
    sys.exit(main())
