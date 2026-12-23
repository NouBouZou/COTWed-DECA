#!/usr/bin/env python3
"""
corps_arme.py -- le corps d'une arme maison (geometrie sortie d'un logiciel 3D + textures) -> fichiers du jeu :
maillage a os (.meshc), modele (.modelc), squelette (.bsk), textures (.ddsc et .hmddsc), puis entite d'arme (.ee) qui
les utilise a la place de ceux de la Ranger .243.

Du jeu ne viennent que la grammaire des fichiers (schema ADF, reglages du materiau WeaponCamo, en-tete des textures) et
ce qui n'est pas le modele : squelette, animations, sons et reglages de la Ranger .243 d'une entite clonee
(cloner_arme.py). Le corps reprend donc les os de la Ranger (OS_RANGER) et ses deux materiaux (metal, crosse).
Valide en jeu le 2026-12-22 : Mossberg Patriot .243 (arme a part entiere, seul le son est celui de la Ranger).

Geometrie. Un .npz (np.load) qui contient, pour chaque piece NOM : NOM.p (triangles x 3 sommets x 3, repere de la
scene 3D, Z vers le haut), NOM.n (normales, meme forme), NOM.uv (triangles x 3 x 2), NOM.mat ("<prefixe>_metal" ou
"<prefixe>_crosse") et NOM.os (nom de l'os de la Ranger qui porte la piece, une cle de OS_RANGER). Le repere du jeu
est (x, z, -y) ; les sommets identiques sont fusionnes ; les tangentes suivent u ; chaque os est un poids de 100 %.
Textures : 8 images PNG <prefixe>_<matiere>_<dif|nrm|mpm|rgb>.png (voir texture_arme.py).

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\corps_arme.py --entite CLONE.ee --geo patriot_geo.npz --textures DOSSIER_PNG --nom patriot_243 ^
        --prefixe patriot --z-bouche -0.8085 --sortie DOSSIER_DU_MOD
CLONE.ee est l'entite d'une arme clonee de la Ranger (cloner_arme.py). Les fichiers vont dans SORTIE\\dropzone.
Un fichier deja present y est refuse, sauf avec --ecraser (y compris l'entite du clone si SORTIE est le dossier ou il a
ete ecrit).
"""
import argparse
import struct
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Mapping, Optional

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import amf_ecriture as AW  # noqa: E402
import cartouche as C  # noqa: E402
import cloner_munition as CM  # noqa: E402
import deformer_arme as DA  # noqa: E402
import entite as E  # noqa: E402
import modele_maillage as MM  # noqa: E402
import sarc as S  # noqa: E402
import texture_arme as TA  # noqa: E402

RANGER = 'models/hp_weapons/rifle_bolt_action_01/w_carbon_rifle_body'
RANGER_TEX = 'models/hp_weapons/rifle_bolt_action_01/textures/'
RANGER_OS_BSK = 'animations/skeletons/hp_weapons/w_carbon_bolt_action_01'
MATIERES = ('metal', 'crosse')
# Os de la Ranger, avec leur numero dans le squelette (les valeurs de NOM.os de la geometrie)
OS_RANGER = {'Reference': 0, 'mag_release_button': 4, 'pipe': 6, 'bolt': 7, 'trigger': 8, 'bolt_back': 10,
             'bolt_button': 11, 'magazine_worldParent': 12}
FLUX0 = np.dtype([('p', '<i2', 3), ('r', '<i2'), ('w', 'u1', 4), ('i', 'u1', 4)])      # position, poids, os
FLUX1 = np.dtype([('uv', '<i2', 2), ('uv1', '<i2', 2), ('n', '<f4'), ('t', '<f4'), ('c', '<f4')])


class ECorps(Exception):
    pass


@dataclass
class Corps:
    """Noms des fichiers du corps. ``nom`` : dossier et nom du modele (ex : patriot_243) ; ``prefixe`` : celui des
    textures et des matieres de la geometrie (ex : patriot) ; ``z_bouche`` : position (m, repere du jeu) de l'os "pipe"
    (bouche du canon), ou None pour garder celle de la Ranger."""
    nom: str
    prefixe: str
    z_bouche: Optional[float] = None

    @property
    def modele(self) -> str:
        return 'models/hp_weapons/cotwed/{0}/w_{0}_body'.format(self.nom)

    @property
    def dossier_textures(self) -> str:
        return 'models/hp_weapons/cotwed/{}/textures/'.format(self.nom)

    @property
    def squelette(self) -> str:
        return 'animations/skeletons/hp_weapons/cotwed_{}'.format(self.nom)

    def sous_maillage(self, matiere: str) -> str:
        return '_w_{}_{}'.format(self.nom, matiere)

    def texture(self, matiere: str, suffixe: str) -> str:
        return '{}{}_{}_{}.ddsc'.format(self.dossier_textures, self.prefixe, matiere, suffixe)

    def valider(self):
        for k, v in (('nom', self.nom), ('prefixe', self.prefixe)):
            if not v or not v.isascii() or not v.replace('_', '').isalnum():
                raise ECorps('{} "{}" refuse : lettres ASCII, chiffres et _ seulement'.format(k, v))


def textures_ranger() -> List[tuple]:
    """(matiere, suffixe, chemin du .ddsc de la Ranger) : les 8 textures que le corps remplace dans l'entite."""
    out = []
    for mat, r in (('metal', 'detail'), ('crosse', 'stock')):
        for s in TA.SUFFIXES:
            out.append((mat, s, RANGER_TEX + ('rifle_w_carbon_bolt_action_{}_rgb.ddsc'.format(r) if s == 'rgb'
                                              else 'rifle_bolt_action_{}_01_{}.ddsc'.format(r, s))))
    return out


# ---------------------------------------------------------------------------
# Maillage
# ---------------------------------------------------------------------------

def sommets(z: Mapping, matiere: str, prefixe: str, journal: Optional[List[str]] = None) -> dict:
    """Coins de triangles de la matiere -> sommets uniques, repere du jeu, tangentes le long de u."""
    noms = [k[:-2] for k in z.keys() if k.endswith('.p') and str(z[k[:-2] + '.mat']) == '{}_{}'.format(prefixe, matiere)]
    if not noms:
        raise ECorps('geometrie : aucune piece de matiere "{}_{}"'.format(prefixe, matiere))
    P, N, U, O, K = [], [], [], [], []
    for i, nom in enumerate(noms):
        os_ = str(z[nom + '.os'])
        if os_ not in OS_RANGER:
            raise ECorps('piece {} : os "{}" inconnu (os de la Ranger : {})'.format(nom, os_, ', '.join(OS_RANGER)))
        p, n, uv = (np.asarray(z[nom + k], dtype=np.float64) for k in ('.p', '.n', '.uv'))
        aire = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1)
        q = aire > 2e-12
        P.append(p[q].reshape(-1, 3))
        N.append(n[q].reshape(-1, 3))
        U.append(uv[q].reshape(-1, 2))
        O.append(np.full(q.sum() * 3, OS_RANGER[os_]))
        K.append(np.full(q.sum() * 3, i))
    P, N, U, O, K = (np.concatenate(a) for a in (P, N, U, O, K))
    P, N = (np.stack([a[:, 0], a[:, 2], -a[:, 1]], 1) for a in (P, N))
    U = np.stack([U[:, 0], 1 - U[:, 1]], 1)
    N /= np.linalg.norm(N, axis=1, keepdims=True)
    cle = np.concatenate([np.rint(P * 1e6), np.rint(N * 200), np.rint(U * 1e5), K[:, None]], 1).astype(np.int64)
    _, prem, inv = np.unique(cle, axis=0, return_index=True, return_inverse=True)
    inv = inv.reshape(-1)
    # sommets dans l'ordre d'apparition (bon pour le cache du processeur graphique)
    ordre = np.argsort(prem)
    rang = np.empty_like(ordre)
    rang[ordre] = np.arange(len(ordre))
    tri = rang[inv].reshape(-1, 3)
    s = prem[ordre]
    p, n, uv, os_ = P[s], N[s], U[s], O[s]
    tri = tri[(tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 0] != tri[:, 2])]
    e1, e2 = p[tri[:, 1]] - p[tri[:, 0]], p[tri[:, 2]] - p[tri[:, 0]]
    d1, d2 = uv[tri[:, 1]] - uv[tri[:, 0]], uv[tri[:, 2]] - uv[tri[:, 0]]
    det = d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]
    ok = det < -1e-14
    dpdu = np.zeros_like(e1)
    dpdu[ok] = (e1[ok] * d2[ok, 1:2] - e2[ok] * d1[ok, 1:2]) / det[ok, None]
    dpdu /= np.maximum(np.linalg.norm(dpdu, axis=1, keepdims=True), 1e-12)
    aire = np.linalg.norm(np.cross(e1, e2), axis=1)
    t = np.zeros_like(p)
    for k in range(3):
        np.add.at(t, tri[:, k], dpdu * aire[:, None])
    t -= n * (t * n).sum(1, keepdims=True)
    lt = np.linalg.norm(t, axis=1)
    nuls = lt < 1e-12
    t[nuls] = np.cross(n[nuls], np.where(np.abs(n[nuls, 1:2]) < .9, [[0, 1, 0]], [[1, 0, 0]]))
    t /= np.linalg.norm(t, axis=1, keepdims=True)
    face = np.cross(e1, e2)
    if journal is not None:
        journal.append('  {} : {} sommets, {} triangles ; a l\'envers {} ; UV a l\'envers {} ; tangentes par defaut {}'
                       .format(matiere, len(p), len(tri), int(((face * n[tri].sum(1)).sum(1) < 0).sum()),
                               int((det >= 0).sum()), int(nuls.sum())))
    if len(p) > 65535:
        raise ECorps('{} : {} sommets, indices 16 bits impossibles'.format(matiere, len(p)))
    return {'p': p, 'n': n, 't': t, 'uv': uv, 'os': os_, 'tri': tri,
            'densite': float(np.sqrt(.5 * np.abs(det).sum() / (.5 * aire.sum())))}


def maillage(gabarit: bytes, z: Mapping, corps: Corps, journal: Optional[List[str]] = None) -> bytes:
    """.meshc du corps : le .meshc de la Ranger (gabarit : deux maillages skinnes, metal puis crosse) dont les sommets,
    les indices, les boites et les echelles sont remplaces par ceux de la geometrie."""
    sc, inst = AW.lire(gabarit)
    hdr, buf = inst[0][2], inst[1][2]
    meshes = hdr['LodGroups'][0]['Meshes']
    if len(meshes) != len(MATIERES):
        raise ECorps('gabarit : {} maillages au lieu de {} (le .meshc de la Ranger est attendu)'.format(
            len(meshes), len(MATIERES)))
    lots = [sommets(z, m, corps.prefixe, journal) for m in MATIERES]
    ech = float(np.float32(max(np.abs(a['p']).max() for a in lots)))
    vb, ibs = b'', []
    for m, a, mat in zip(meshes, lots, MATIERES):
        table = list(m['BoneIndexLookup'])
        absent = sorted({int(k) for k in a['os'] if int(k) not in table})
        if absent:
            raise ECorps('{} : os {} absents de la table d\'os du maillage de la Ranger'.format(mat, absent))
        n = len(a['p'])
        s0, s1 = np.zeros(n, FLUX0), np.zeros(n, FLUX1)
        s0['p'], s0['r'] = C._snorm(a['p'], ech), 32767
        s0['w'][:, 0] = 255
        s0['i'][:, 0] = [table.index(k) for k in a['os']]
        euv = np.abs(a['uv']).max(0).astype(np.float32)
        s1['uv'] = C._snorm(a['uv'], euv.astype(float))
        s1['n'], s1['t'], s1['c'] = C._vec_float(a['n']), C._vec_float(a['t']), C.COULEUR_SOMMET
        q = (s0['p'].astype(np.float64) / 32767 * ech).astype(np.float32)
        boite = {'Min': [float(v) for v in q.min(0)], 'Max': [float(v) for v in q.max(0)]}
        o0 = len(vb)
        vb += s0.tobytes()
        o1 = len(vb)
        vb += s1.tobytes()
        ibs.append({'Data': a['tri'].astype('<u2').tobytes()})
        m.update({'IndexCount': int(a['tri'].size), 'VertexCount': n, 'VertexStreamOffsets': [o0, o1],
                  'TextureDensities': [float(np.float32(a['densite'])), 65536.0, 65536.0]})
        m['SubMeshes'][0].update({'SubMeshId': corps.sous_maillage(mat), 'IndexCount': int(a['tri'].size),
                                  'IndexStreamOffset': 0, 'BoundingBox': boite})
        for at in m['StreamAttributes']:
            if (at['StreamIndex'], at['StreamOffset']) == (0, 0):
                at['PackingData'] = struct.pack('<2f', ech, ech)
            elif (at['StreamIndex'], at['StreamOffset']) == (1, 0):
                at['PackingData'] = struct.pack('<2f', *map(float, euv))
    bs = [m['SubMeshes'][0]['BoundingBox'] for m in meshes]
    hdr['BoundingBox'] = {'Min': [min(b['Min'][k] for b in bs) for k in range(3)],
                          'Max': [max(b['Max'][k] for b in bs) for k in range(3)]}
    hdr['HighLodPath'] = 'intermediate/' + corps.modele + '.hrmeshc'
    buf['VertexBuffers'], buf['IndexBuffers'] = [{'Data': vb}], ibs
    out = AW.ecrire(sc, inst)
    ecarts = AW.verifier_aller_retour(out)
    if ecarts:
        raise ECorps('maillage : le fichier reecrit ne se relit pas a l\'identique : ' + '; '.join(ecarts))
    if journal is not None:
        journal.append('  maillage {} octets, echelle {:.6f}, boite {}'.format(len(out), ech, hdr['BoundingBox']))
    return out


def modele(gabarit: bytes, corps: Corps) -> bytes:
    """.modelc du corps : celui de la Ranger, qui nomme le nouveau maillage, les nouveaux materiaux et les nouvelles
    textures (couleur, normales, mpm, camouflage)."""
    sc, inst = AW.lire(gabarit)
    v = inst[0][2]
    if not isinstance(v, dict) or 'Mesh' not in v or len(v.get('Materials', [])) != len(MATIERES):
        raise ECorps('gabarit : pas le .modelc de la Ranger (un maillage et {} materiaux attendus)'.format(len(MATIERES)))
    v['Mesh'] = corps.modele + '.meshc'
    for m, mat in zip(v['Materials'], MATIERES):
        m['Name'] = corps.sous_maillage(mat)
        for k, s in ((0, 'dif'), (1, 'nrm'), (2, 'mpm'), (4, 'rgb')):
            m['Textures'][k] = corps.texture(mat, s)
    out = AW.ecrire(sc, inst)
    ecarts = AW.verifier_aller_retour(out)
    if ecarts:
        raise ECorps('modele : le fichier reecrit ne se relit pas a l\'identique : ' + '; '.join(ecarts))
    return out


def squelette(data: bytes, corps: Corps) -> bytes:
    """.bsk du corps : celui de la Ranger, l'os "pipe" (bouche) place a ``z_bouche``. Rien d'autre ne bouge."""
    if corps.z_bouche is None:
        return data
    return MM.placer_os(data, 'pipe', corps.z_bouche)


# ---------------------------------------------------------------------------
# Entite
# ---------------------------------------------------------------------------

def assembler(ee: bytes, chemin_ee: str, geo: Mapping, corps: Corps, textures: Mapping[str, bytes],
              journal: Optional[List[str]] = None) -> Dict[str, bytes]:
    """Entite d'arme clonee de la Ranger (octets du .ee) -> fichiers du mod {chemin du dropzone: octets} : maillage,
    modele, squelette, textures et entite dont le corps est remplace. ``textures`` : {chemin du jeu: octets} des 8 .ddsc
    (corps.texture) et de leurs .hmddsc, tels que texture_arme les produit."""
    corps.valider()
    log = journal if journal is not None else []
    s = S.parse(ee)
    donnees = {e.path: e.data for e in s.entries}
    for p in (RANGER + '.meshc', RANGER + '.modelc', RANGER_OS_BSK + '.bsk'):
        if donnees.get(p) is None:
            raise ECorps('l\'entite ne contient pas {} (entite d\'une arme clonee de la Ranger .243 attendue)'.format(p))
    ecarts = TA.controler_entetes([(s, donnees[v]) for _, s, v in textures_ranger() if donnees.get(v) is not None])
    if ecarts:
        raise ECorps('en-tete des textures : ' + '; '.join(ecarts))
    log.append('  en-tetes : les textures de la Ranger sont redonnees a l\'octet pres')
    neuf: Dict[str, bytes] = {}
    chemins = {RANGER + '.meshc': corps.modele + '.meshc', RANGER + '.modelc': corps.modele + '.modelc',
               RANGER_OS_BSK + '.bsk': corps.squelette + '.bsk'}
    for mat, sfx, vieux in textures_ranger():
        nouveau = corps.texture(mat, sfx)
        for ext in ('.ddsc', '.hmddsc'):
            p = nouveau[:-len('.ddsc')] + ext
            if p not in textures:
                raise ECorps('texture manquante : ' + p)
            neuf[p] = textures[p]
        if vieux not in donnees:
            raise ECorps('l\'entite ne contient pas la texture {}'.format(vieux))
        chemins[vieux] = nouveau
    for ancien, nouveau in chemins.items():
        if nouveau in donnees:
            raise ECorps('l\'entite contient deja {}'.format(nouveau))
    try:
        neuf[corps.modele + '.meshc'] = maillage(donnees[RANGER + '.meshc'], geo, corps, log)
        neuf[corps.modele + '.modelc'] = modele(donnees[RANGER + '.modelc'], corps)
        neuf[corps.squelette + '.bsk'] = squelette(donnees[RANGER_OS_BSK + '.bsk'], corps)
    except (MM.EModeleMaillage, AW.EAmfEcriture) as ex:
        raise ECorps(str(ex))
    changes = {(RANGER + '.modelc').encode(): (corps.modele + '.modelc').encode(),
               (RANGER_OS_BSK + '.skeleton').encode(): (corps.squelette + '.skeleton').encode()}
    entrees = []
    for e in s.entries:
        chemin, data = chemins.get(e.path, e.path), e.data
        if e.path in chemins:
            data = neuf[chemin]
        elif chemin.endswith('.epe') and data is not None:
            data, faits = E.patch_rtpc(data, changes)
            if len(faits) != len(changes):
                raise ECorps('{} : {} remplacement(s) au lieu de {}'.format(chemin, len(faits), len(changes)))
            log.extend('  entite : {}'.format(f) for f in faits)
        entrees.append(S.Entry(chemin, data, e.length if data is None else len(data)))
    sortie, _ = S.build(S.Sarc(s.version, entrees))
    relu = S.parse(sortie)
    if [x.path for x in relu.entries] != [x.path for x in entrees] or \
            any(x.data != y.data for x, y in zip(relu.entries, entrees)):
        raise ECorps('l\'entite reecrite ne se relit pas a l\'identique')
    neuf[chemin_ee] = sortie
    return neuf


# ---------------------------------------------------------------------------
# Ligne de commande
# ---------------------------------------------------------------------------

def _convertir(tache):
    from PIL import Image
    png, suffixe = tache
    return TA.convertir(np.asarray(Image.open(png)), suffixe)


def convertir_textures(corps: Corps, dossier_png: Path) -> Dict[str, bytes]:
    """Les 8 PNG ``<prefixe>_<matiere>_<suffixe>.png`` du dossier -> {chemin du jeu: octets} des 8 .ddsc et des 8
    .hmddsc (4 processus ; une texture de 4096 px demande une a deux minutes)."""
    taches = [(str(Path(dossier_png) / '{}_{}_{}.png'.format(corps.prefixe, m, s)), s) for m, s, _ in textures_ranger()]
    manquants = [t[0] for t in taches if not Path(t[0]).is_file()]
    if manquants:
        raise ECorps('images introuvables : ' + ', '.join(manquants))
    textures: Dict[str, bytes] = {}
    sorties = [corps.texture(m, s) for m, s, _ in textures_ranger()]
    try:
        with ProcessPoolExecutor(4) as ex:
            for chemin, (petit, grand) in zip(sorties, ex.map(_convertir, taches, chunksize=1)):
                textures[chemin] = petit
                textures[chemin[:-len('.ddsc')] + '.hmddsc'] = grand
    except TA.ETextureArme as e:
        raise ECorps(str(e))
    return textures


def lire_textures(corps: Corps, dropzone: Path) -> Dict[str, bytes]:
    """Textures deja converties : les .ddsc et .hmddsc du corps dans un dossier au format dropzone."""
    textures: Dict[str, bytes] = {}
    for m, s, _ in textures_ranger():
        for ext in ('.ddsc', '.hmddsc'):
            p = corps.texture(m, s)[:-len('.ddsc')] + ext
            f = Path(dropzone) / p
            if not f.is_file():
                raise ECorps('texture introuvable : {}'.format(f))
            textures[p] = f.read_bytes()
    return textures


def main(argv=None):
    ap = argparse.ArgumentParser(description='Corps d\'une arme maison (geometrie et textures) -> fichiers du jeu.')
    ap.add_argument('--entite', required=True, help='entite .ee d\'une arme clonee de la Ranger .243')
    ap.add_argument('--geo', required=True, help='geometrie (.npz)')
    ap.add_argument('--textures', required=True, help='dossier des 8 PNG <prefixe>_<metal|crosse>_<dif|nrm|mpm|rgb>.png')
    ap.add_argument('--nom', required=True, help='dossier et nom du modele, ex : patriot_243')
    ap.add_argument('--prefixe', required=True, help='prefixe des textures et des matieres, ex : patriot')
    ap.add_argument('--z-bouche', type=float, help='position de l\'os "pipe" (bouche du canon), repere du jeu (defaut : '
                                                    'celle de la Ranger)')
    ap.add_argument('--chemin-ee', help='chemin de l\'entite dans le jeu (defaut : depuis le dossier "editor" du fichier)')
    ap.add_argument('--sortie', required=True, help='dossier du mod ; les fichiers vont dans SORTIE/dropzone')
    ap.add_argument('--ecraser', action='store_true', help='remplacer des fichiers deja presents dans la sortie')
    args = ap.parse_args(argv)
    corps = Corps(args.nom, args.prefixe, args.z_bouche)
    fichier = Path(args.entite)
    racine = Path(args.sortie) / 'dropzone'
    try:
        corps.valider()
        textures = convertir_textures(corps, Path(args.textures))
        log: List[str] = []
        fichiers = assembler(fichier.read_bytes(), args.chemin_ee or DA._chemin_ee(fichier), np.load(args.geo), corps,
                             textures, log)
        if not args.ecraser:
            CM.verifier_absents(fichiers, racine)
    except (ECorps, DA.EDeformer, S.ESarc, OSError) as e:  # OSError : fichier deja present, entre autres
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
