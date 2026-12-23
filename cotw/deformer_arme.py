#!/usr/bin/env python3
"""
Deforme le modele d'une arme deja clonee (cloner_arme.py) : deplace des sommets de son maillage et, au choix, un os de
son squelette. L'arme d'origine du jeu n'est pas touchee : le mod embarque un maillage, un modele et un squelette
NOUVEAUX, sous leurs propres chemins, et l'entite (.ee) est reecrite pour les designer.

Ce n'est pas un import de maillage (voir modele_maillage.py) : meme nombre de sommets, memes os, memes textures.
Essai valide en jeu (2026-12-22) : Ranger .243, canon allonge de 150 mm, avec l'os "pipe" deplace dans le squelette.

Une entite d'arme contient plusieurs maillages et modeles (arme, rail, balles...) : le modele a deformer se donne
par son chemin sans extension. Le RTPC .epe de l'entite est mis a jour (chemin du .modelc, chemin du .skeleton).

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\deformer_arme.py ENTITE.ee ^
        --modele models/hp_weapons/rifle_bolt_action_01/w_carbon_rifle_body ^
        --nouveau-modele models/hp_weapons/cotwed/essai_ranger_body ^
        --decalage -0.15 --seuil -0.70 ^
        --squelette animations/skeletons/hp_weapons/w_carbon_bolt_action_01 ^
        --nouveau-squelette animations/skeletons/hp_weapons/cotwed_essai_ranger --os pipe ^
        --sortie D:\\dev\\mods\\essai_maillage_os
Le canon pointe vers -Z : les sommets dont z est sous --seuil sont deplaces de --decalage (metres). Sans --squelette,
seul le maillage change. Un fichier deja present dans SORTIE\\dropzone est refuse, sauf avec --ecraser (y compris
l'entite du clone si SORTIE est le dossier ou il a ete ecrit).
"""
import argparse
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import amf_ecriture as AW  # noqa: E402
import cloner_munition as CM  # noqa: E402
import entite as E  # noqa: E402
import modele_maillage as MM  # noqa: E402
import sarc as S  # noqa: E402


class EDeformer(Exception):
    pass


@dataclass
class Deformation:
    modele: str                            # modele a deformer, chemin du jeu sans extension
    nouveau_modele: str                    # chemin (sans extension) du maillage et du modele ecrits
    decalage: float                        # metres
    seuil: float                           # sommets dont la coordonnee est sous le seuil (au-dessus si au_dessus)
    axe: int = 2                           # 0 x, 1 y, 2 z
    maillage: int = 0                      # maillage du fichier dont les sommets sont choisis
    au_dessus: bool = False
    squelette: Optional[str] = None        # squelette de l'arme, chemin du jeu sans extension
    nouveau_squelette: Optional[str] = None
    os: Optional[str] = None               # os deplace de `decalage` sur `axe` dans le nouveau squelette


def _verifier(d: Deformation):
    for nom, chemin in (('modele', d.modele), ('nouveau-modele', d.nouveau_modele), ('squelette', d.squelette),
                        ('nouveau-squelette', d.nouveau_squelette)):
        if chemin is not None and (chemin.endswith(('.meshc', '.modelc', '.bsk')) or '\\' in chemin):
            raise EDeformer('--{} : chemin du jeu, avec des /, sans extension ({})'.format(nom, chemin))
    if d.modele == d.nouveau_modele:
        raise EDeformer('le nouveau modele doit avoir un autre chemin que le modele d\'origine')
    if d.os is not None and not (d.squelette and d.nouveau_squelette):
        raise EDeformer('--os demande --squelette et --nouveau-squelette')
    if bool(d.squelette) != bool(d.nouveau_squelette):
        raise EDeformer('--squelette et --nouveau-squelette vont ensemble')
    if d.squelette is not None and d.os is None:
        raise EDeformer('un nouveau squelette sans os a deplacer serait une copie : donner --os')


def deformer(ee: bytes, chemin_ee: str, d: Deformation, journal: Optional[List[str]] = None) -> Dict[str, bytes]:
    """Entite d'arme (octets du .ee) -> fichiers du mod : {chemin dans le dropzone: octets}. Le .ee reecrit est
    a ``chemin_ee``. ``journal`` recoit des lignes de compte rendu."""
    _verifier(d)
    log = journal if journal is not None else []
    s = S.parse(ee)
    chemins = [e.path for e in s.entries]
    voulus = [d.modele + '.meshc', d.modele + '.modelc'] + ([d.squelette + '.bsk'] if d.squelette else [])
    for p in voulus:
        if chemins.count(p) != 1:
            raise EDeformer('l\'entite contient {} fois "{}" (une fois attendue)'.format(chemins.count(p), p))
    deja = [p for p in (d.nouveau_modele + '.meshc', d.nouveau_modele + '.modelc',
                        (d.nouveau_squelette + '.bsk') if d.nouveau_squelette else None) if p in chemins]
    if deja:
        raise EDeformer('l\'entite contient deja {}'.format(deja))
    propres: Dict[str, bytes] = {}
    changes = {(d.modele + '.modelc').encode(): (d.nouveau_modele + '.modelc').encode()}
    if d.squelette:
        changes[(d.squelette + '.skeleton').encode()] = (d.nouveau_squelette + '.skeleton').encode()
    entrees = []
    for e in s.entries:
        chemin, data = e.path, e.data
        try:
            if chemin == d.modele + '.meshc':
                chemin = d.nouveau_modele + '.meshc'
                data, n, total = MM.deplacer_sommets(data, d.decalage, d.seuil, d.axe, d.maillage, not d.au_dessus)
                log.append('{} : {} sommets deplaces sur {}'.format(chemin, n, total))
                propres[chemin] = data
            elif chemin == d.modele + '.modelc':
                chemin = d.nouveau_modele + '.modelc'
                data = MM.changer_maillage(data, d.nouveau_modele + '.meshc')
                propres[chemin] = data
            elif d.squelette and chemin == d.squelette + '.bsk':
                chemin = d.nouveau_squelette + '.bsk'
                data = MM.deplacer_os(data, d.os, d.decalage, d.axe)
                log.append('{} : os "{}" deplace'.format(chemin, d.os))
                propres[chemin] = data
            elif chemin.endswith('.epe') and data is not None:
                data, faits = E.patch_rtpc(data, changes)
                log.extend('{} : {}'.format(chemin, f) for f in faits)
                if len(faits) != len(changes):
                    raise EDeformer('{} : {} remplacement(s) au lieu de {} (le RTPC ne nomme pas tous les chemins)'.format(
                        chemin, len(faits), len(changes)))
        except (MM.EModeleMaillage, AW.EAmfEcriture) as ex:
            raise EDeformer('{} : {}'.format(e.path, ex))
        entrees.append(S.Entry(chemin, data, e.length if data is None else len(data)))
    sortie, _ = S.build(S.Sarc(s.version, entrees))
    relu = S.parse(sortie)
    if [x.path for x in relu.entries] != [x.path for x in entrees] or \
            any(x.data != y.data for x, y in zip(relu.entries, entrees)):
        raise EDeformer('l\'entite reecrite ne se relit pas a l\'identique')
    modifiees = sum(1 for x, y in zip(s.entries, relu.entries) if x.path != y.path or x.data != y.data)
    log.append('{} : {} entrees, {} changees'.format(chemin_ee, len(entrees), modifiees))
    propres[chemin_ee] = sortie
    return propres


def _chemin_ee(fichier: Path) -> str:
    parts = fichier.resolve().parts
    if 'editor' in parts:
        return '/'.join(parts[parts.index('editor'):])
    raise EDeformer('chemin de l\'entite dans le jeu introuvable (pas de dossier "editor" dans {}) : donner --chemin-ee'.format(
        fichier))


def main(argv=None):
    ap = argparse.ArgumentParser(description='Deforme le modele d\'une arme clonee (maillage, os du squelette).')
    ap.add_argument('entite', help='entite .ee de l\'arme clonee')
    ap.add_argument('--modele', required=True, help='modele a deformer (chemin du jeu sans extension)')
    ap.add_argument('--nouveau-modele', required=True, help='chemin (sans extension) du maillage et du modele ecrits')
    ap.add_argument('--decalage', type=float, required=True, help='deplacement en metres')
    ap.add_argument('--seuil', type=float, required=True, help='sommets dont la coordonnee est sous le seuil (metres)')
    ap.add_argument('--au-dessus', action='store_true', help='choisir les sommets au-dessus du seuil')
    ap.add_argument('--axe', choices='xyz', default='z', help='axe du seuil et du deplacement (defaut z)')
    ap.add_argument('--maillage', type=int, default=0, help='maillage du fichier dont les sommets sont choisis (defaut 0)')
    ap.add_argument('--squelette', help='squelette de l\'arme (chemin du jeu sans extension)')
    ap.add_argument('--nouveau-squelette', help='chemin (sans extension) du squelette ecrit')
    ap.add_argument('--os', help='os du squelette a deplacer du meme decalage')
    ap.add_argument('--chemin-ee', help='chemin de l\'entite dans le jeu (defaut : depuis le dossier "editor" du fichier)')
    ap.add_argument('--sortie', required=True, help='dossier du mod ; les fichiers vont dans SORTIE/dropzone')
    ap.add_argument('--ecraser', action='store_true', help='remplacer des fichiers deja presents dans la sortie')
    args = ap.parse_args(argv)
    d = Deformation(args.modele, args.nouveau_modele, args.decalage, args.seuil, 'xyz'.index(args.axe), args.maillage,
                    args.au_dessus, args.squelette, args.nouveau_squelette, args.os)
    fichier = Path(args.entite)
    racine = Path(args.sortie) / 'dropzone'
    try:
        log: List[str] = []
        fichiers = deformer(fichier.read_bytes(), args.chemin_ee or _chemin_ee(fichier), d, log)
        if not args.ecraser:
            CM.verifier_absents(fichiers, racine)
    except (EDeformer, S.ESarc, OSError) as e:  # OSError : fichier deja present, entre autres
        print('Refus : {}'.format(e), file=sys.stderr)
        return 1
    for chemin, data in fichiers.items():
        cible = racine / chemin
        cible.parent.mkdir(parents=True, exist_ok=True)
        cible.write_bytes(data)
    print('\n'.join(log))
    print('{} fichiers ecrits sous {}'.format(len(fichiers), racine))
    return 0


if __name__ == '__main__':
    sys.exit(main())
