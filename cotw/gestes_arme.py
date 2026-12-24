"""
gestes_arme.py -- les animations propres a une arme maison : pieces qui bougent autrement que sur l'arme copiee, os en plus.

Les animations d'une arme (.ban) sont embarquees dans son .ee. Une table (.asb) dit laquelle jouer pour chaque geste ; elle
nomme chaque animation deux fois, par son chemin en .fbx et par le hash32 de son chemin en .ban. L'arme copiee garde celles
de sa source : celles qu'on change recoivent donc un chemin neuf (dossier cotwed_<nom du corps>), et la table qui les nomme
aussi, sauf si l'arme a deja la sienne (cadence propre, voir animations_arme.py). La source garde les siennes.

Deux facons de donner une animation, sous le nom qu'elle a dans le jeu (w018_reload_cycle_01, sans dossier ni extension) :
  * des pistes, dans un .npz : le mouvement d'os choisis, une ligne par image (voir lire_pistes) ;
  * un .ban deja fait.

Pistes. Cles du .npz :
    <animation>/<os>.r      rotations, quaternions x, y, z, w : (images, 4), ou (4,) si elle ne change pas
    <animation>/<os>.t      positions en metres : (images, 3) ou (3,)
dans le repere de l'os parent. Un os que l'animation connait est remplace (l'une, l'autre, ou les deux) ; un os neuf y est
ajoute, et la cle qui manque est sa place au repos. Les os neufs du squelette, facultatifs :
    os.noms, os.parents     (n,)     un parent peut etre un os neuf, s'il vient avant
    os.positions            (n, 3)   au repos, en metres, dans le repere du parent
    os.rotations            (n, 4)   facultatif

Valide en jeu le 2026-12-24 : Mossberg Patriot .243 (14 os neufs, 9 animations) et Browning BLR .308.
"""
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Mapping, Sequence, Tuple

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import animations_arme as AA  # noqa: E402
import ban_ecriture as BE  # noqa: E402
import sarc as S  # noqa: E402
import son_arme as SON  # noqa: E402
import squelette_ecriture as SE  # noqa: E402
import deca.ff_rtpc_write as W  # noqa: E402
from deca.ff_rtpc import k_type_str  # noqa: E402
from objets import EClone  # noqa: E402

H_CHEMIN, H_HASH = 0x0074e309, 0x3538c755        # animation d'un geste dans une table .asb : chemin .fbx, hash32 du .ban
H_FONDU = W.name_hash('transition_to_time')
REGLAGES = {'vitesse': AA.H_VITESSE, 'fondu': H_FONDU}
OS_NEUFS = ('os.noms', 'os.parents', 'os.positions', 'os.rotations')


@dataclass
class Gestes:
    """Animations propres a l'arme. ``pistes`` et ``fichiers`` : voir en tete ; ``a_la_place`` : {animation: autre
    animation de l'arme jouee a sa place} ; ``reglages`` : {geste de la table, ex. ANIM_TO_RELOAD: {"vitesse": fois la
    vitesse normale, "fondu": duree en secondes du fondu d'entree}} ; ``couches`` : {nom court d'une couche d'animation de
    la source: celui de sa copie}, pour ne pas prendre le nom par defaut."""
    pistes: Mapping = field(default_factory=dict)
    fichiers: Dict[str, bytes] = field(default_factory=dict)
    a_la_place: Dict[str, str] = field(default_factory=dict)
    reglages: Dict[str, Dict[str, float]] = field(default_factory=dict)
    couches: Dict[str, str] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Donnees
# ---------------------------------------------------------------------------

def os_neufs(pistes: Mapping) -> List[SE.Os]:
    """Os neufs que decrit le .npz, dans l'ordre."""
    if not any(k in pistes for k in OS_NEUFS):
        return []
    manque = [k for k in OS_NEUFS[:3] if k not in pistes]
    if manque:
        raise EClone('animations : cle(s) {} absente(s) du .npz'.format(', '.join(manque)))
    noms, parents = ([str(x) for x in pistes[k]] for k in OS_NEUFS[:2])
    places = np.asarray(pistes[OS_NEUFS[2]], dtype=np.float64)
    tours = np.asarray(pistes[OS_NEUFS[3]], dtype=np.float64) if OS_NEUFS[3] in pistes \
        else np.tile(SE.SANS_ROTATION, (len(noms), 1))
    if len(parents) != len(noms) or places.shape != (len(noms), 3) or tours.shape != (len(noms), 4):
        raise EClone('animations : {} os neufs, mais {} parents, positions {}, rotations {}'.format(
            len(noms), len(parents), places.shape, tours.shape))
    return [SE.Os(n, p, tuple(map(float, t)), tuple(map(float, r))) for n, p, t, r in zip(noms, parents, places, tours)]


def lire_pistes(pistes: Mapping) -> Dict[str, Dict[str, Dict[str, np.ndarray]]]:
    """{animation: {os: {'rotations' et / ou 'translations': valeurs}}}, dans l'ordre du .npz."""
    out: Dict[str, Dict[str, Dict[str, np.ndarray]]] = {}
    for cle in pistes.keys():
        if cle in OS_NEUFS:
            continue
        animation, _, reste = cle.partition('/')
        os_, _, quoi = reste.rpartition('.')
        if not animation or not os_ or quoi not in ('r', 't'):
            raise EClone('animations : cle "{}" du .npz non prevue (<animation>/<os>.r ou .t attendu)'.format(cle))
        out.setdefault(animation, {}).setdefault(os_, {})[BE.ROTATIONS if quoi == 'r' else BE.TRANSLATIONS] = pistes[cle]
    return out


def animation(octets: bytes, noms_os: Sequence[str], pistes: Dict[str, Dict[str, np.ndarray]],
              neufs: Sequence[SE.Os] = ()) -> bytes:
    """.ban dont les os de ``pistes`` ont les mouvements donnes ; le reste ne change pas."""
    ban = BE.Ban(octets, noms_os)
    repos = {o.nom: {BE.ROTATIONS: o.rotation, BE.TRANSLATIONS: o.position} for o in neufs}
    for os_, valeurs in pistes.items():
        if os_ in ban.os:
            for quoi, v in valeurs.items():
                ban.ecrire(os_, quoi, v)
        elif os_ in repos:
            v = {**repos[os_], **valeurs}
            ban.ajouter(os_, v[BE.ROTATIONS], v[BE.TRANSLATIONS])
        else:
            raise BE.EBan('l\'os {} n\'a pas de piste dans l\'animation et n\'est pas un os neuf'.format(os_))
    return ban.finir()


def dossier_propre(chemin: str, corps: str) -> str:
    """Chemin de la copie d'une animation du jeu : meme nom, dossier voisin au nom du corps."""
    dossier, _, nom = chemin.rpartition('/')
    return '{}/cotwed_{}/{}'.format(dossier.rpartition('/')[0], corps, nom)


def nouvelles(entrees: List[S.Entry], noms_os: Sequence[str], pistes: Mapping, fichiers: Mapping[str, bytes], corps: str,
              neufs: Sequence[SE.Os] = ()) -> Dict[str, Tuple[str, bytes]]:
    """{chemin de l'animation du jeu: (chemin de la copie, octets)}, pour chaque animation donnee en pistes ou en .ban."""
    par_nom = lire_pistes(pistes)
    doubles = sorted(set(par_nom) & set(fichiers))
    if doubles:
        raise EClone('animations donnees a la fois en pistes et en fichier : {}'.format(', '.join(doubles)))
    presentes: Dict[str, List[S.Entry]] = {}
    for e in entrees:
        if e.path.endswith('.ban') and not e.is_link:
            presentes.setdefault(e.path.rsplit('/', 1)[-1][:-len('.ban')], []).append(e)
    out = {}
    for nom in list(par_nom) + list(fichiers):
        trouvees = presentes.get(nom, [])
        if len(trouvees) != 1:
            raise EClone('animation "{}" : {} dans l\'archive, 1 attendue (elle a : {})'.format(
                nom, len(trouvees), ', '.join(sorted(presentes)[:40])))
        e = trouvees[0]
        try:
            if nom in fichiers:
                BE.Ban(fichiers[nom], noms_os)                     # se lit : c'est bien une animation
                data = fichiers[nom]
            else:
                data = animation(e.data, noms_os, par_nom[nom], neufs)
        except (BE.EBan, ValueError) as x:
            raise EClone('animation "{}" : {}'.format(nom, x))
        out[e.path] = (dossier_propre(e.path, corps), data)
    prises = {e.path for e in entrees} & {p for p, _ in out.values()}
    if prises:
        raise EClone('l\'archive contient deja {}'.format(', '.join(sorted(prises))))
    return out


def fbx(chemin_ban: str) -> str:
    return chemin_ban[:-len('.ban')] + '.fbx'


def renommer(noeuds, chemins: Dict[str, str]) -> Dict[str, int]:
    """Dans des noeuds d'une table .asb, l'animation ``ancien`` devient ``nouveau`` (chemins en .ban). Renvoie le nombre de
    gestes changes par animation ; leve EClone si le chemin et le hash d'un geste ne vont pas ensemble."""
    textes = {fbx(a).encode(): (a, fbx(n).encode()) for a, n in chemins.items()}
    hashs = {W.name_hash(a): (a, W.name_hash(n)) for a, n in chemins.items()}
    vus = {k: [0, 0] for k in chemins}
    for noeud in noeuds:
        for p in noeud.prop_table:
            if p.name_hash == H_CHEMIN and p.type == k_type_str and bytes(p.data) in textes:
                a, p.data = textes[bytes(p.data)]
                vus[a][0] += 1
            elif p.name_hash == H_HASH and p.data in hashs:
                a, p.data = hashs[p.data]
                vus[a][1] += 1
    mauvais = [a for a, (t, h) in vus.items() if t != h]
    if mauvais:
        raise EClone('table d\'animations : {} nomme par son chemin et par son hash un nombre different de fois'.format(
            ', '.join(mauvais)))
    return {a: t for a, (t, _h) in vus.items()}


# ---------------------------------------------------------------------------
# Entite de l'arme
# ---------------------------------------------------------------------------

def _regler(arbre, reglages: Dict[str, Dict[str, float]]) -> Tuple[Dict[str, int], List[str]]:
    faits, lignes = {k: 0 for k in reglages}, []
    for n in AA.noeuds(arbre.root_node):
        geste = AA.texte(n, AA.H_ID)
        if geste not in reglages or W.node_get_prop(n, AA.H_VITESSE) is None:
            continue
        faits[geste] += 1
        for quoi, valeur in reglages[geste].items():
            p = W.node_get_prop(n, REGLAGES[quoi])
            if p is None:
                raise EClone('geste {} : pas de "{}" a regler'.format(geste, quoi))
            lignes.append('  {} : {} {:g} -> {:g}'.format(geste, quoi, p.data, valeur))
            p.data = float(valeur)
    return faits, lignes


def valider(gestes: Gestes) -> None:
    for geste, valeurs in gestes.reglages.items():
        if not isinstance(valeurs, dict) or not valeurs or set(valeurs) - set(REGLAGES) or not all(
                isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 60 for v in valeurs.values()):
            raise EClone('animations, reglages de "{}" : {} attendus, en nombres'.format(geste, ' et / ou '.join(REGLAGES)))
    for v in gestes.couches.values():
        if not v or not v.isascii() or not v.replace('_', '').isalnum():
            raise EClone('nom de couche "{}" refuse : lettres ASCII, chiffres et _ seulement'.format(v))


def arme(ee: bytes, corps: str, source: str, nom: str, gestes: Gestes, couche_propre: bool = False
         ) -> Tuple[bytes, List[str]]:
    """Entite de l'arme clonee ``nom``, avec ses propres animations. ``corps`` : nom du corps (dossier des animations) ;
    ``couche_propre`` : la couche principale est deja a elle (cadence reglee). Le squelette embarque n'est pas touche :
    corps_arme.assembler y met les os neufs. Renvoie (octets, rapport)."""
    valider(gestes)
    sarc = S.parse(ee)
    entrees = [S.Entry(e.path, e.data, e.length) for e in sarc.entries]
    arbre = W.rtpc_from_bytes(SON.epe_de(entrees).data)
    _ancien, couche, additive = AA.reperes(arbre)
    neufs = os_neufs(gestes.pistes)
    bsk = AA.squelette_de(arbre)
    noms_os = SE.noms_os(AA.entree(entrees, bsk).data) + [o.nom for o in neufs]
    copies = nouvelles(entrees, noms_os, gestes.pistes, gestes.fichiers, corps, neufs)
    chemins = {a: n for a, (n, _d) in copies.items()}
    par_nom = {e.path.rsplit('/', 1)[-1][:-len('.ban')]: e.path for e in entrees if e.path.endswith('.ban')}
    for a, b in gestes.a_la_place.items():
        absents = [x for x in (a, b) if x not in par_nom]
        if absents or par_nom[a] in chemins:
            raise EClone('animations, a_la_place "{}" : {}'.format(
                a, 'inconnue(s) : ' + ', '.join(absents) if absents else 'cette animation est deja remplacee'))
        chemins[par_nom[a]] = chemins.get(par_nom[b], par_nom[b])
    lignes = ['', 'Animations propres a l\'arme : {} changee(s), {} os neuf(s)'.format(len(copies), len(neufs))]
    noms, faits, regles = {}, {a: 0 for a in chemins}, {k: 0 for k in gestes.reglages}
    courts = {al.rsplit('/', 1)[-1][:-len('.al')] for al in (couche, additive) if al}
    if set(gestes.couches) - courts:
        raise EClone('couche(s) {} inconnue(s) : l\'arme a {}'.format(
            ', '.join(sorted(set(gestes.couches) - courts)), ', '.join(sorted(courts))))
    for al in [couche] + ([additive] if additive else []):
        table = AA.entree(entrees, al[:-len('.al')] + '.asb')
        arbre_asb = W.rtpc_from_bytes(table.data)
        if W.rtpc_to_binary(arbre_asb) != table.data:
            raise EClone('{} ne se reecrit pas a l\'identique'.format(table.path))
        for a, n in renommer(AA.noeuds(arbre_asb.root_node), chemins).items():
            faits[a] += n
        r, l = _regler(arbre_asb, gestes.reglages)
        for k, n in r.items():
            regles[k] += n
        lignes += l
        neuve = W.rtpc_to_binary(arbre_asb)
        if neuve == table.data:
            continue
        table.data, table.length = neuve, len(neuve)
        if al != couche or not couche_propre:
            noms[al] = _couche(source, nom, couche, al, gestes.couches)
            lignes.append('  couche d\'animation : {} -> {}'.format(al, noms[al]))
    jamais = [a for a, n in faits.items() if not n] + [k for k, n in regles.items() if not n]
    if jamais:
        raise EClone('animations : aucun geste de l\'arme ne joue {}'.format(', '.join(jamais)))
    if noms:
        entrees = AA.rebaptiser(entrees, noms)
    for e in entrees:
        if e.path in copies:
            avant = e.path
            e.path, e.data = copies[avant]
            e.length = len(e.data)
            lignes.append('  {} -> {} ({} octets, {} geste(s))'.format(avant, e.path, e.length, faits[avant]))
    return S.reecrire(sarc.version, entrees, EClone), lignes


def _couche(source: str, nom: str, principale: str, al: str, choix: Dict[str, str]) -> str:
    dossier, _, fichier = al.rpartition('/')
    court = fichier[:-len('.al')]
    if court in choix:
        return '{}/{}.al'.format(dossier, choix[court])
    propre = AA.noms_propres(source, nom, principale)[1]
    return propre if al == principale else propre[:-len('.al')] + '_additive.al'
