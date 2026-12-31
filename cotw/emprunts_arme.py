#!/usr/bin/env python3
"""
Ce qu'une arme neuve prend a d'autres armes du jeu que sa source (cloner_arme.py l'appelle) :

  - leurs munitions et leurs lunettes (equipment_data) ;
  - pour ces lunettes, la position qu'elles ont sur l'arme qui les prete : element du .attachtunec de la lunette et
    decalage ScopeOffsetSettings du .wtunec ;
  - les distances de zerotage du .wtunec d'une arme ;
  - les modeles de cartouche et de douille d'une arme, si la source en montre.

Les mires fixes (nom avec "_iron_") ne sont pas empruntees : elles sont faites pour leur arme.
"""

from typing import Dict, List, Optional, Sequence, Tuple

import _projet  # noqa: F401  (chemin de deca)
import armetune as AR
import cloner_munition as CM
import sarc as S
import deca.ff_rtpc_write as W

EClone = CM.EClone
H_ELEMENT = 0xd31ab684      # nom d'un element du .epe (model.bullet_new...)
H_MODELE = 0xf9dcf6ab       # modele d'un element du .epe
CARTOUCHES = (b'model.bullet_new', b'model.bullet_used')


def _entite(vfs, base, sp_tree, arme: str) -> bytes:
    if not CM.item_matches(sp_tree.root_node, arme, CM.H_SPAWN_NAME):
        raise EClone('weapon "{}" not found in the game'.format(arme))
    return CM.load(vfs, base, CM.entity_path_of(sp_tree, arme))[0]


def _epe(entrees) -> S.Entry:
    epe = [e for e in entrees if not e.is_link and e.path.endswith('.epe') and e.data[:4] == W.RTPC_MAGIC]
    if len(epe) != 1:
        raise EClone('entity: {} RTPC .epe entries, 1 expected'.format(len(epe)))
    return epe[0]


def reglage_de(vfs, base, sp_tree, arme: str) -> bytes:
    """.wtunec propre a une arme du jeu (celui que nomme tuning_file)."""
    import cloner_arme as CA
    entrees = S.parse(_entite(vfs, base, sp_tree, arme)).entries
    texte = (CA._tuning_text(_epe(entrees).data) or '').replace('\\', '/')
    tun = [e for e in entrees if not e.is_link and e.path.replace('\\', '/') == texte + 'c']
    if len(tun) != 1:
        raise EClone('"{}": its tuning is not in its entity'.format(arme))
    return tun[0].data


def preparer_reglage(vfs, base, sp_tree, zerotage_de: Optional[str], vues: Dict[str, str], gardees: Sequence[str]):
    """Fonction (.wtunec copie de la source) -> (.wtunec, rapport) : zerotage de ``zerotage_de``, decalage des lunettes
    empruntees ``vues`` ({lunette: arme preteuse}). ``gardees`` : toutes les lunettes de la nouvelle arme (leurs
    elements ne sont pas reemployes)."""
    zerotage = reglage_de(vfs, base, sp_tree, zerotage_de) if zerotage_de else None
    preteurs = {a: reglage_de(vfs, base, sp_tree, a) for a in sorted(set(vues.values()))}

    def preparer(tuning: bytes) -> Tuple[bytes, List[str]]:
        lines: List[str] = []
        try:
            if zerotage is not None:
                ici, autre = AR.lire(tuning)[0], AR.lire(zerotage)[0]
                valeurs = {k: repr(v) for k, v in autre.items()
                           if k in ici and (k.startswith('ZeroingSettings') or k == 'ZeroingIndex') and ici[k] != v}
                if valeurs:
                    tuning = AR.modifier(tuning, valeurs)[0]
                lines.append('zeroing distances of {}: {} value(s) changed'.format(zerotage_de, len(valeurs)))
            for preteur, donnees in preteurs.items():
                noms = [n for n, a in vues.items() if a == preteur]
                tuning, l = AR.copier_lunettes(tuning, donnees, noms, gardees)
                lines += ['{} (from {})'.format(x, preteur) for x in l]
        except (AR.EArmetune, AR.AT.EAmmotune) as e:
            raise EClone('tuning: {}'.format(e))
        return tuning, lines

    return preparer


def cartouches(entite: bytes, vfs, base, sp_tree, arme: str) -> Tuple[bytes, List[str]]:
    """``entite`` avec les modeles de cartouche et de douille de ``arme``, et les fichiers qu'ils demandent."""
    import modele_munition as MM
    autre = {e.path: e for e in S.parse(_entite(vfs, base, sp_tree, arme)).entries}

    def elements(noeud, sortie):
        p = W.node_get_prop(noeud, H_ELEMENT)
        if p is not None and bytes(p.data) in CARTOUCHES and W.node_get_prop(noeud, H_MODELE) is not None:
            sortie.append((bytes(p.data), noeud))
        for c in noeud.child_table:
            elements(c, sortie)
        return sortie

    preteurs = {nom: bytes(W.node_get_prop(n, H_MODELE).data).decode()
                for nom, n in elements(W.rtpc_from_bytes(_epe(autre.values()).data).root_node, [])}
    if not preteurs:
        raise EClone('"{}" shows no cartridge model: take another weapon'.format(arme))
    s = S.parse(entite)
    epe = _epe(s.entries)
    arbre = W.rtpc_from_bytes(epe.data)
    if W.rtpc_to_binary(arbre) != epe.data:
        raise EClone('entity: the .epe cannot be rewritten faithfully')
    ici = elements(arbre.root_node, [])
    if not ici:
        raise EClone('this weapon shows no cartridge model of its own: the cartridges of another weapon cannot be '
                     'put on it')
    lines, voulus = [], []
    for nom, noeud in ici:
        modele = preteurs.get(nom)
        if modele is None:
            continue
        prop = W.node_get_prop(noeud, H_MODELE)
        if bytes(prop.data).decode() != modele:
            prop.data = modele.encode()
            lines.append('  {}: {}'.format(nom.decode(), modele))
        voulus.append(modele)
    epe_new = W.rtpc_to_binary(arbre)
    if W.rtpc_diff(arbre, W.rtpc_from_bytes(epe_new)):
        raise EClone('entity: the .epe read back differs')

    # les modeles de l'arme preteuse et ce qu'ils chargent ; un fichier que son entite n'a pas est un fichier du jeu
    presents = {e.path for e in s.entries}
    ajouts: List[S.Entry] = []

    def prendre(chemin: str):
        e = autre.get(chemin)
        if e is None or chemin in presents:
            return
        presents.add(chemin)
        ajouts.append(e)
        if not e.is_link and chemin.endswith(('.modelc', '.meshc')):
            for d in MM.dependances(e.data):
                prendre(d)
        if chemin.endswith('.ddsc'):
            prendre(chemin[:-len('.ddsc')] + '.hmddsc')

    try:
        for modele in voulus:
            prendre(modele)
    except MM.EModele as e:
        raise EClone('cartridges of "{}": {}'.format(arme, e))

    entrees = [S.Entry(e.path, epe_new, len(epe_new)) if e is epe else e for e in s.entries]
    # le jeu range textures, maillages puis modeles avant l'entite : chaque ajout suit le dernier de sa sorte
    for e in sorted(ajouts, key=lambda x: {'ddsc': 0, 'hmddsc': 0, 'meshc': 1, 'modelc': 2}.get(
            x.path.rsplit('.', 1)[-1], 0)):
        suffixe = '.' + e.path.rsplit('.', 1)[-1]
        rangs = [i for i, x in enumerate(entrees) if x.path.endswith(suffixe)]
        rang = rangs[-1] + 1 if rangs else next(i for i, x in enumerate(entrees) if x.path.endswith('.epe'))
        entrees.insert(rang, S.Entry(e.path, e.data, e.length))
    report = ['', 'Cartridge and casing models of {}:'.format(arme)] + (lines or ['  already the same'])
    report.append('  {} file(s) added to the entity'.format(len(ajouts)))
    return S.reecrire(s.version, entrees, EClone), report
