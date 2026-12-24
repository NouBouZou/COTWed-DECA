#!/usr/bin/env python3
"""
Fabrique une arme maison complete : une arme du jeu clonee (cloner_arme.py : nom, texte, icone, prix, stats, reglage de
tir, lunettes, rail) dont le corps (maillage, squelette, textures) est remplace par le votre (corps_arme.py).
Valide en jeu le 2026-12-22 : Mossberg Patriot .243, arme a part entiere ; le 2026-12-23 avec sa propre cadence.

Tout tient dans une fiche JSON. Les chemins relatifs sont ceux du dossier de la fiche :

    {
      "arme":  {"source": "equipment_weapon_ba_rifle_243_01", "nom": "equipment_weapon_ba_rifle_243_patriot_01",
                "libelle": ".243 Bolt-Action Rifle (MOSSBERG PATRIOT .243)", "prix": 8000,
                "nom_affiche": ["MOSSBERG PATRIOT .243"], "description": ["...", "fr=..."],
                "champs": ["capacity_cost=3.0"], "reglages": {"scatter_minimum": "0.70"},
                "stats_valeurs": {"Stat Accuracy": "82"}, "stats_cellules_propres": true,
                "son_de": "equipment_weapon_ba_rifle_3006_01", "cadence": 0.94},
      "icone": "patriot_243_icone.png",
      "corps": {"nom": "patriot_243", "prefixe": "patriot", "z_bouche": -0.8085},
      "geometrie": "patriot_geo.npz",
      "textures": "textures"
    }

"arme" reprend les champs de cloner_arme.Arme (source, nom et le reste, tous facultatifs sauf ces deux-la) ; "son_de" :
arme du jeu dont prendre le son de tir ; "cadence" : vitesse du rearmement, en fois celle de la source.
"corps" : voir corps_arme.Corps ; "geometrie" : le .npz que decrit corps_arme.py ; "textures" : dossier des 8 PNG
(texture_arme.py). Avec --textures-converties DOSSIER, les .ddsc et .hmddsc deja convertis (dossier au format
dropzone) sont repris tels quels : c'est bien plus rapide.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\arme_maison.py PROJET FICHE.json --sortie DOSSIER [--base DROPZONE] [--textures-converties DROPZONE]
PROJET : projet DECA (dossier contenant db\\core.db). Les fichiers vont dans DOSSIER\\dropzone, le rapport dans
DOSSIER\\rapport_arme.txt. Le dossier de sortie doit etre vide : le mod remplace en entier equipment_data.bin,
equipment_stats_ui.bin, string_ids.stringlookup, spawn_weapon_defs.bin et spawn_sight_defs.bin (et, avec "cadence",
les deux tables d'animations du joueur), et ne se cumule pas avec un autre mod qui les touche (--base : dropzone d'un
autre mod dont partir, pour les reunir).
"""
import argparse
import dataclasses
import json
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import cloner_arme as CA  # noqa: E402
import cloner_munition as CM  # noqa: E402
import corps_arme as CO  # noqa: E402
import sarc as S  # noqa: E402


class EArmeMaison(Exception):
    pass


def lire_fiche(chemin: Path):
    """Fiche JSON -> (Arme, Corps, chemin de la geometrie, dossier des textures)."""
    chemin = Path(chemin)
    try:
        f = json.loads(chemin.read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        raise EArmeMaison('fiche illisible : {} ({})'.format(chemin, e))
    inconnus = sorted(set(f) - {'arme', 'icone', 'corps', 'geometrie', 'textures'})
    manque = [k for k in ('arme', 'corps', 'geometrie') if k not in f]
    if inconnus or manque:
        raise EArmeMaison('fiche : clefs inconnues {} / manquantes {}'.format(inconnus, manque))

    def relatif(p: str) -> Path:
        return (chemin.parent / Path(p)).expanduser().resolve()

    champs_arme = {x.name for x in dataclasses.fields(CA.Arme)}
    a = dict(f['arme'])
    mauvais = sorted(set(a) - champs_arme)
    if mauvais:
        raise EArmeMaison('fiche, "arme" : champs inconnus {} (voir cloner_arme.Arme)'.format(mauvais))
    if 'source' not in a or 'nom' not in a:
        raise EArmeMaison('fiche, "arme" : "source" et "nom" sont obligatoires')
    if f.get('icone'):
        a['icone'] = str(relatif(f['icone']))
    c = dict(f['corps'])
    if set(c) - {'nom', 'prefixe', 'z_bouche'} or 'nom' not in c or 'prefixe' not in c:
        raise EArmeMaison('fiche, "corps" : "nom", "prefixe" et "z_bouche" (facultatif) attendus')
    textures = relatif(f['textures']) if f.get('textures') else None
    return CA.Arme(**a), CO.Corps(**c), relatif(f['geometrie']), textures


def fabriquer(vfs, arme: CA.Arme, corps: CO.Corps, geometrie, textures: Dict[str, bytes],
              base: Optional[Path] = None, etape: Optional[Callable[[str], None]] = None) -> CA.Resultat:
    """Arme clonee (cloner_arme.construire) puis corps remplace dans son entite. ``geometrie`` : mapping du .npz."""
    res = CA.construire(vfs, arme, base, etape)
    fichiers = dict(res.fichiers)
    chemin_ee = res.chemins()[2]
    if not chemin_ee.endswith('.ee'):
        raise EArmeMaison('entite de l\'arme introuvable parmi les fichiers produits : {}'.format(res.chemins()[:3]))
    log: List[str] = []
    neuf = CO.assembler(fichiers[chemin_ee], chemin_ee, geometrie, corps, textures, log)
    ordre = res.chemins() + [p for p in neuf if p not in fichiers]
    fichiers.update(neuf)
    rapport = res.rapport + ['', 'Corps de l\'arme remplace dans ' + chemin_ee] + log
    return CA.Resultat([(p, fichiers[p]) for p in ordre], rapport)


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
        raise SystemExit('ERREUR : {} n\'est pas vide'.format(drop))
    try:
        arme, corps, geo, png = lire_fiche(Path(args.fiche))
        if args.textures_converties:
            textures = CO.lire_textures(corps, Path(args.textures_converties))
        elif png is not None:
            textures = CO.convertir_textures(corps, png)
        else:
            raise EArmeMaison('ni "textures" dans la fiche ni --textures-converties')
        vfs = _projet.open_project(args.projet)
        res = fabriquer(vfs, arme, corps, np.load(geo), textures, _projet.base_dir(args.base), print)
    except (EArmeMaison, CA.EClone, CO.ECorps, S.ESarc, OSError) as e:
        raise SystemExit('ERREUR : {}'.format(e))
    rapport = res.rapport + [''] + CM.ecrire_fichiers(res.fichiers, drop)
    sortie.mkdir(parents=True, exist_ok=True)
    (sortie / 'rapport_arme.txt').write_text('\n'.join(rapport) + '\n', encoding='utf-8')
    print('{} fichiers dans {}'.format(len(res.fichiers), drop))
    return 0


if __name__ == '__main__':
    sys.exit(main())
