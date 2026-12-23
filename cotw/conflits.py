#!/usr/bin/env python3
"""
conflits.py -- les fichiers que plusieurs mods apportent avec un contenu different.

Le jeu prend des fichiers entiers : quand deux mods donnent le meme chemin (equipment_data.bin, par exemple), le
dernier copie dans dropzone gagne, et ce que les autres avaient change dans ce fichier est perdu, sans message. Cet
outil les liste. Il ne modifie et ne fusionne rien.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\conflits.py D:\\dev\\mods\\mod_a\\dropzone D:\\dev\\mods\\mod_b\\dropzone
Le dossier d'un mod qui contient dropzone\\ est accepte aussi. Code de sortie : 1 s'il y a un conflit.
"""
import argparse
import filecmp
import sys
from pathlib import Path
from typing import Dict, List, Sequence, Tuple


def fichiers_du_mod(dossier: Path) -> Dict[str, Tuple[str, Path]]:
    """Cle : chemin du jeu en minuscules (Windows ne distingue pas la casse) -> (chemin du jeu, fichier)."""
    racine = dossier / 'dropzone' if (dossier / 'dropzone').is_dir() else dossier
    fichiers = {}
    for f in racine.rglob('*'):
        if f.is_file():
            chemin = f.relative_to(racine).as_posix()
            fichiers[chemin.lower()] = (chemin, f)
    return fichiers


def conflits(dossiers: Sequence[Path]) -> List[Tuple[str, List[Path]]]:
    """(chemin du jeu, mods qui l'apportent) pour chaque chemin dont le contenu differe entre plusieurs mods."""
    copies: Dict[str, List[Tuple[Path, str, Path]]] = {}
    for dossier in dossiers:
        for cle, (chemin, fichier) in fichiers_du_mod(dossier).items():
            copies.setdefault(cle, []).append((dossier, chemin, fichier))
    trouves = []
    for cle in sorted(copies):
        premier, autres = copies[cle][0], copies[cle][1:]
        if any(not filecmp.cmp(premier[2], autre[2], shallow=False) for autre in autres):
            trouves.append((premier[1], [c[0] for c in copies[cle]]))
    return trouves


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    ap = argparse.ArgumentParser(description='Liste les fichiers que plusieurs mods apportent avec un contenu different.')
    ap.add_argument('mods', nargs='+', metavar='DROPZONE', help='dossier dropzone d\'un mod (au moins deux)')
    args = ap.parse_args(argv)
    if len(args.mods) < 2:
        ap.error('donner au moins deux dossiers')
    dossiers = [Path(m) for m in args.mods]
    for dossier in dossiers:
        if not dossier.is_dir():
            ap.error('dossier absent : {}'.format(dossier))
    trouves = conflits(dossiers)
    if not trouves:
        print('Aucun conflit.')
        return 0
    for chemin, mods in trouves:
        print('CONFLIT : {}'.format(chemin))
        for mod in mods:
            print('    {}'.format(mod))
    print('{} fichier(s) en conflit. Le jeu prend des fichiers entiers : le dernier mod copie gagne, et les changements '
          'des autres dans ces fichiers sont perdus.'.format(len(trouves)))
    return 1


if __name__ == '__main__':
    sys.exit(main())
