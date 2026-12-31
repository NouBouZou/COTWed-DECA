#!/usr/bin/env python3
"""
corps_arme.py -- le corps d'une arme maison (geometrie sortie d'un logiciel 3D + textures) -> fichiers du jeu :
maillage a os (.meshc), modele (.modelc), squelette (.bsk), textures (.ddsc et .hmddsc), puis entite d'arme (.ee) qui
les utilise a la place de ceux de l'arme copiee.

L'arme de depart, la base, est lue dans l'entite clonee (cloner_arme.py) : son corps est le plus gros modele a materiau
d'arme (WeaponCamo) que nomme son .epe. Du jeu ne viennent que la grammaire des fichiers (schema ADF, reglages du
materiau, en-tete des textures) et ce qui n'est pas le modele : squelette, animations, sons et reglages. Le corps reprend
donc les os de la base, et autant de matieres qu'elle a de materiaux : une ou deux selon l'arme.
Valide en jeu : Mossberg Patriot .243 sur la Ranger .243 (2026-12-22, puis avec 14 os neufs le 2026-12-24), Browning BLR
.308 sur la carabine a levier .30-30 (2026-12-24). Le modele de 13 armes du jeu a le meme format. Un materiau de la base
qui n'est pas un materiau d'arme (le "moon clip" du revolver .44, en metal sombre) n'est pas a fournir : sa partie reste
celle de la base (la cacher la faisait disparaitre en jeu, essai du 2026-12-28).

Geometrie. Un .npz (np.load) qui contient, pour chaque piece NOM : NOM.p (triangles x 3 sommets x 3, repere de la
scene 3D, Z vers le haut), NOM.n (normales, meme forme), NOM.uv (triangles x 3 x 2), NOM.mat ("<prefixe>_<matiere>") et
NOM.os (nom de l'os qui porte la piece). Le repere du jeu est (x, z, -y) ; les sommets identiques sont fusionnes.
Facultatif :
  * NOM.t (triangles x 3 x 3) : tangentes, celles de la cuisson des normales. Sans elles, elles suivent u ;
  * une piece qui se deforme, comme un ressort, est portee par plusieurs os : NOM.os est alors la liste de leurs noms,
    NOM.influences (triangles x 3 x k, k de 2 a 4) donne pour chaque sommet les rangs de ses os dans cette liste, et
    NOM.poids (meme forme) leurs parts, de somme 1.
Un maillage tient au plus 65 535 sommets par matiere.

Matieres. Avec deux materiaux, celui dont le nom contient "stock" s'appelle "crosse" et l'autre "metal" ; avec un seul, il
prend le nom de la seule matiere de la geometrie. Corps.matieres donne d'autres noms, dans l'ordre des materiaux de la base.
Textures : par matiere, 4 images PNG <prefixe>_<matiere>_<dif|nrm|mpm|rgb>.png (voir texture_arme.py).

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\corps_arme.py --entite CLONE.ee --geo patriot_geo.npz --textures DOSSIER_PNG --nom patriot_243 ^
        --prefixe patriot --z-bouche -0.8085 --sortie DOSSIER_DU_MOD
CLONE.ee est l'entite d'une arme clonee (cloner_arme.py). Les fichiers vont dans SORTIE\\dropzone.
Un fichier deja present y est refuse, sauf avec --ecraser (y compris l'entite du clone si SORTIE est le dossier ou il a
ete ecrit).
"""
import argparse
import struct
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import amf_ecriture as AW  # noqa: E402
import animations_arme as AA  # noqa: E402
import blocs as B  # noqa: E402
import cartouche as C  # noqa: E402
import cloner_munition as CM  # noqa: E402
import deformer_arme as DA  # noqa: E402
import entite as E  # noqa: E402
import modele_maillage as MM  # noqa: E402
import sarc as S  # noqa: E402
import son_arme as SON  # noqa: E402
import squelette_ecriture as SE  # noqa: E402
import texture_arme as TA  # noqa: E402
import deca.ff_rtpc_write as W  # noqa: E402

RANGER = 'models/hp_weapons/rifle_bolt_action_01/w_carbon_rifle_body'
MATERIAU = 'WeaponCamo'                          # materiau des armes ; places de ses textures, dans l'ordre de TA.SUFFIXES
PLACES = (0, 1, 2, 4)
# Flux de sommets d'un maillage a os : (usage, format, flux, adresse, pas)
SOMMETS = [(1, 14, 0, 0, 16), (10, 42, 0, 6, 16), (8, 22, 0, 8, 16), (7, 24, 0, 12, 16), (2, 30, 1, 0, 20),
           (2, 30, 1, 4, 20), (3, 48, 1, 8, 20), (4, 48, 1, 12, 20), (9, 49, 1, 16, 20)]
INFLUENCES = 4
FLUX1 = np.dtype([('uv', '<i2', 2), ('uv1', '<i2', 2), ('n', '<f4'), ('t', '<f4'), ('c', '<f4')])


class ECorps(Exception):
    pass


@dataclass
class Corps:
    """Noms des fichiers du corps. ``nom`` : dossier et nom du modele (ex : patriot_243) ; ``prefixe`` : celui des
    textures et des matieres de la geometrie (ex : patriot) ; ``z_bouche`` et ``y_bouche`` : position (m, repere du jeu :
    z vers l'arriere, y vers le haut) de l'os "pipe" (bouche du canon), ou None pour garder celle de la base ;
    ``matieres`` : voir en tete."""
    nom: str
    prefixe: str
    z_bouche: Optional[float] = None
    y_bouche: Optional[float] = None
    matieres: Optional[Sequence[str]] = None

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
        for k, v in [('nom', self.nom), ('prefixe', self.prefixe)] + [('matiere', m) for m in self.matieres or ()]:
            if not v or not v.isascii() or not v.replace('_', '').isalnum():
                raise ECorps('{} "{}" refused: ASCII letters, digits and _ only'.format(k, v))


@dataclass(frozen=True)
class Base:
    """Ce que le corps remplace dans l'entite clonee : chemins sans extension du modele (.modelc, .meshc) et du squelette
    (.bsk) ; ``materiaux`` : (nom, chemins de ses 4 textures dif, nrm, mpm, rgb), dans l'ordre du modele ; ``os`` : noms
    des os, dans l'ordre du squelette."""
    modele: str
    squelette: str
    materiaux: Tuple[Tuple[str, Tuple[str, ...]], ...]
    os: Tuple[str, ...]
    gardes: Tuple[int, ...] = ()        # rangs, dans le modele, des materiaux qui ne sont pas d'arme : parties gardees


def base_de(entrees: List[S.Entry]) -> Base:
    """Base lue dans les entrees de l'entite d'une arme."""
    donnees = {e.path: e.data for e in entrees}
    epe = W.rtpc_from_bytes(SON.epe_de(entrees).data)
    nommes = {bytes(p.data).decode('utf-8', 'replace') for n in AA.noeuds(epe.root_node) for p in n.prop_table
              if isinstance(p.data, (bytes, bytearray)) and bytes(p.data).endswith(b'.modelc')}
    choix = []
    for chemin in sorted(nommes):
        if donnees.get(chemin) is None:
            continue
        v = AW.lire(donnees[chemin])[1][0][2]
        maillage_ = donnees.get(v['Mesh'])
        if maillage_ is None or MATERIAU not in [m['RenderBlockId'] for m in v['Materials']]:
            continue
        lods = AW.lire(maillage_)[1][0][2]['LodGroups']
        choix.append((sum(m['VertexCount'] for m in lods[0]['Meshes']), chemin, v))
    if not choix:
        raise ECorps('entity without a weapon body: no embedded model with material {}'.format(MATERIAU))
    _n, chemin, v = max(choix, key=lambda c: c[:2])
    tronc = chemin[:-len('.modelc')]
    if v['Mesh'] != tronc + '.meshc':
        raise ECorps('{}: its mesh has another name, {}'.format(chemin, v['Mesh']))
    bsk = AA.squelette_de(epe)
    armes = tuple((m['Name'], tuple(m['Textures'][k] for k in PLACES)) for m in v['Materials']
                  if m['RenderBlockId'] == MATERIAU)
    return Base(tronc, bsk[:-len('.bsk')], armes, tuple(SE.noms_os(AA.entree(entrees, bsk).data)),
                tuple(i for i, m in enumerate(v['Materials']) if m['RenderBlockId'] != MATERIAU))


def matieres(base: Base, corps: Corps, geo: Mapping) -> List[str]:
    """Nom de matiere de chaque materiau de la base (voir en tete)."""
    presentes = sorted({str(geo[k]) for k in geo.keys() if k.endswith('.mat')})
    debut = corps.prefixe + '_'
    if any(not m.startswith(debut) for m in presentes):
        raise ECorps('geometry: parts of materials {}; "{}<material>" expected'.format(', '.join(presentes), debut))
    presentes = [m[len(debut):] for m in presentes]
    n = len(base.materiaux)
    if corps.matieres:
        noms = list(corps.matieres)
    elif n == 1:
        noms = presentes
    else:
        crosse = ['stock' in nom.lower() for nom, _t in base.materiaux]
        if n != 2 or sum(crosse) != 1:
            raise ECorps('materials of the base: {}; give "matieres", their names in this order'.format(
                ', '.join(nom for nom, _t in base.materiaux)))
        noms = ['crosse' if c else 'metal' for c in crosse]
    if len(noms) != n or sorted(noms) != presentes:
        raise ECorps('the base has {} material(s), {}; the geometry has materials {}'.format(
            n, ', '.join('{} ({})'.format(a, b) for a, (b, _t) in zip(noms, base.materiaux)), ', '.join(presentes)))
    return noms


def textures_de(base: Base, noms: Sequence[str]) -> List[Tuple[str, str, str]]:
    """(matiere, suffixe, chemin du .ddsc de la base) : les textures que le corps remplace dans l'entite."""
    return [(m, s, t) for m, (_nom, chemins) in zip(noms, base.materiaux) for s, t in zip(TA.SUFFIXES, chemins)]


# ---------------------------------------------------------------------------
# Maillage
# ---------------------------------------------------------------------------

def _influences(z: Mapping, piece: str, os_base: Mapping[str, int]) -> Tuple[np.ndarray, np.ndarray]:
    """(os, parts sur 255) des sommets d'une piece, (triangles, 3, INFLUENCES)."""
    n = len(z[piece + '.p'])
    noms = [str(x) for x in np.atleast_1d(z[piece + '.os'])]
    inconnus = [x for x in noms if x not in os_base]
    if inconnus:
        raise ECorps('part {}: unknown bone "{}" (bones of the base: {})'.format(piece, inconnus[0], ', '.join(os_base)))
    rangs = np.array([os_base[x] for x in noms])
    os_, parts = np.zeros((n, 3, INFLUENCES), int), np.zeros((n, 3, INFLUENCES), int)
    if piece + '.influences' not in z and piece + '.poids' not in z:
        if len(noms) != 1:
            raise ECorps('part {}: {} bones, but neither influences nor weights'.format(piece, len(noms)))
        os_[..., 0], parts[..., 0] = rangs[0], 255
        return os_, parts
    if piece + '.influences' not in z or piece + '.poids' not in z:
        raise ECorps('part {}: influences and weights go together'.format(piece))
    i, w = np.asarray(z[piece + '.influences']), np.asarray(z[piece + '.poids'], dtype=np.float64)
    if i.shape != w.shape or i.shape[:2] != (n, 3) or not 1 <= i.shape[-1] <= INFLUENCES or i.min() < 0 \
            or i.max() >= len(noms) or not np.issubdtype(i.dtype, np.integer):
        raise ECorps('part {}: influences {} and weights {}; ({}, 3, 2 to {}) expected, ranks from 0 to {}'.format(
            piece, i.shape, w.shape, n, INFLUENCES, len(noms) - 1))
    if w.min() < -1e-6 or np.abs(w.sum(-1) - 1).max() > 1e-3:
        raise ECorps('part {}: the weights of a vertex must be positive and add up to 1'.format(piece))
    k = i.shape[-1]
    q = np.rint(w * 255).astype(int)
    exces = np.maximum(q[..., 1:].sum(-1) - 255, 0)                 # arrondis : la somme ferait 256 ou 257
    if k > 1:
        plus = q[..., 1:].argmax(-1)[..., None]
        np.put_along_axis(q[..., 1:], plus, np.take_along_axis(q[..., 1:], plus, -1) - exces[..., None], -1)
    q[..., 0] = 255 - q[..., 1:].sum(-1)
    parts[..., :k] = q
    os_[..., :k] = np.where((q > 0) | (np.arange(k) == 0), rangs[i], 0)
    return os_, parts


def sommets(z: Mapping, matiere: str, prefixe: str, os_base: Mapping[str, int],
            journal: Optional[List[str]] = None) -> dict:
    """Coins de triangles de la matiere -> sommets uniques, repere du jeu. ``os_base`` : {nom d'un os: son rang dans le
    squelette}."""
    noms = [k[:-2] for k in z.keys() if k.endswith('.p') and str(z[k[:-2] + '.mat']) == '{}_{}'.format(prefixe, matiere)]
    if not noms:
        raise ECorps('geometry: no part of material "{}_{}"'.format(prefixe, matiere))
    P, N, T, U, O, Q, K = [], [], [], [], [], [], []
    donnees = [nom for nom in noms if nom + '.t' in z]
    for i, nom in enumerate(noms):
        os_, parts = _influences(z, nom, os_base)
        p, n, uv = (np.asarray(z[nom + k], dtype=np.float64) for k in ('.p', '.n', '.uv'))
        aire = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1)
        q = aire > 2e-12
        P.append(p[q].reshape(-1, 3))
        N.append(n[q].reshape(-1, 3))
        U.append(uv[q].reshape(-1, 2))
        T.append(np.asarray(z[nom + '.t'], dtype=np.float64)[q].reshape(-1, 3) if nom in donnees else np.zeros((q.sum() * 3, 3)))
        O.append(os_[q].reshape(-1, INFLUENCES))
        Q.append(parts[q].reshape(-1, INFLUENCES))
        K.append(np.full(q.sum() * 3, i))
    P, N, T, U, O, Q, K = (np.concatenate(a) for a in (P, N, T, U, O, Q, K))
    P, N, T = (np.stack([a[:, 0], a[:, 2], -a[:, 1]], 1) for a in (P, N, T))
    U = np.stack([U[:, 0], 1 - U[:, 1]], 1)
    N /= np.linalg.norm(N, axis=1, keepdims=True)
    cle = np.concatenate([np.rint(P * 1e6), np.rint(N * 200), np.rint(U * 1e5), O, Q, K[:, None]], 1).astype(np.int64)
    _, prem, inv = np.unique(cle, axis=0, return_index=True, return_inverse=True)
    inv = inv.reshape(-1)
    # sommets dans l'ordre d'apparition (bon pour le cache du processeur graphique)
    ordre = np.argsort(prem)
    rang = np.empty_like(ordre)
    rang[ordre] = np.arange(len(ordre))
    tri = rang[inv].reshape(-1, 3)
    s = prem[ordre]
    p, n, uv, os_, parts = P[s], N[s], U[s], O[s], Q[s]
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
    fournies = np.isin(K[s], [noms.index(x) for x in donnees])
    t[fournies] = T[s][fournies]
    face = np.cross(e1, e2)
    if journal is not None:
        journal.append('  {}: {} vertices, {} triangles; inside out {}; UV inside out {}; default tangents {}{}'
                       .format(matiere, len(p), len(tri), int(((face * n[tri].sum(1)).sum(1) < 0).sum()),
                               int((det >= 0).sum()), int((nuls & ~fournies).sum()),
                               ', given {}'.format(int(fournies.sum())) if donnees else ''))
    if len(p) > 65535:
        raise ECorps('{}: {} vertices, 16-bit indices impossible'.format(matiere, len(p)))
    return {'p': p, 'n': n, 't': t, 'uv': uv, 'os': os_, 'parts': parts, 'tri': tri,
            'densite': float(np.sqrt(.5 * np.abs(det).sum() / (.5 * aire.sum())))}


def maillage(gabarit: bytes, z: Mapping, corps: Corps, noms: Sequence[str], os_base: Mapping[str, int],
             journal: Optional[List[str]] = None, gardes: Sequence[int] = ()) -> bytes:
    """.meshc du corps : celui de la base (gabarit : un maillage a os par materiau, ``noms`` : leurs matieres) dont les
    sommets, les indices, les boites et les echelles sont remplaces par ceux de la geometrie. Chaque maillage a la table
    des os qu'il emploie. Si la geometrie en demande un qui n'y est pas, les tables sont refaites, avec les seuls os
    utilises. Les maillages de rang ``gardes`` restent tels quels, avec leurs sommets et leurs os d'origine."""
    sc, inst = AW.lire(gabarit)
    hdr, buf = inst[0][2], inst[1][2]
    tous = hdr['LodGroups'][0]['Meshes']
    if len(tous) != len(noms) + len(gardes) or len(hdr['LodGroups']) != 1:
        raise ECorps('template: {} meshes instead of {}, {} level(s) of detail instead of one'.format(
            len(tous), len(noms) + len(gardes), len(hdr['LodGroups'])))
    meshes = [m for i, m in enumerate(tous) if i not in gardes]
    vieux_vb, vieux_ibs = buf['VertexBuffers'][0]['Data'], buf['IndexBuffers']
    for m in meshes:
        flux = [tuple(at[k] for k in ('Usage', 'Format', 'StreamIndex', 'StreamOffset', 'StreamStride'))
                for at in m['StreamAttributes']]
        if flux != SOMMETS or len(m['SubMeshes']) != 1 or m['IndexBufferStride'] != 2:
            raise ECorps('template: unexpected vertex or index format')
    lots = [sommets(z, m, corps.prefixe, os_base, journal) for m in noms]
    employes = [sorted({int(k) for k in a['os'][(a['parts'] > 0) | (np.arange(INFLUENCES) == 0)]}) for a in lots]
    refaire = any(set(e) - set(m['BoneIndexLookup']) for m, e in zip(meshes, employes))
    ech = float(np.float32(max(np.abs(a['p']).max() for a in lots)))
    vb, ibs = b'', []
    for m, a, mat, e in zip(meshes, lots, noms, employes):
        if refaire:
            m['BoneIndexLookup'] = e
            if journal is not None:
                nom_de = {v: k for k, v in os_base.items()}
                journal.append('  {}: bone table rebuilt, {}'.format(mat, ', '.join(nom_de[k] for k in e)))
        rang = np.zeros(len(os_base), int)
        rang[list(m['BoneIndexLookup'])] = np.arange(len(m['BoneIndexLookup']))
        n = len(a['p'])
        s0, s1 = np.zeros(n, B.SOMMET), np.zeros(n, FLUX1)
        s0['p'], s0['r'] = B.snorm(a['p'], ech), 32767
        s0['w'] = a['parts']
        s0['i'] = np.where((a['parts'] > 0) | (np.arange(INFLUENCES) == 0), rang[a['os']], 0)
        euv = np.abs(a['uv']).max(0).astype(np.float32)
        s1['uv'] = B.snorm(a['uv'], euv.astype(float))
        s1['n'], s1['t'], s1['c'] = B.vec_float(a['n']), B.vec_float(a['t']), C.COULEUR_SOMMET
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
    for i in sorted(gardes):
        m = tous[i]
        n = m['VertexCount']
        (s0, s1), (o0, o1) = m['VertexStreamStrides'], m['VertexStreamOffsets']
        neuf0 = len(vb)
        vb += bytes(vieux_vb[o0:o0 + n * s0])
        neuf1 = len(vb)
        vb += bytes(vieux_vb[o1:o1 + n * s1])
        ibs.insert(i, vieux_ibs[m['IndexBufferIndex']])
        m['VertexStreamOffsets'] = [neuf0, neuf1]
    bs = [sous['BoundingBox'] for m in tous for sous in m['SubMeshes']]
    hdr['BoundingBox'] = {'Min': [min(b['Min'][k] for b in bs) for k in range(3)],
                          'Max': [max(b['Max'][k] for b in bs) for k in range(3)]}
    hdr['HighLodPath'] = 'intermediate/' + corps.modele + '.hrmeshc'
    buf['VertexBuffers'], buf['IndexBuffers'] = [{'Data': vb}], ibs
    out = AW.ecrire(sc, inst)
    ecarts = AW.verifier_aller_retour(out)
    if ecarts:
        raise ECorps('mesh: the rewritten file is not read back identically: ' + '; '.join(ecarts))
    if journal is not None:
        journal.append('  mesh {} bytes, scale {:.6f}, box {}'.format(len(out), ech, hdr['BoundingBox']))
    return out


def modele(gabarit: bytes, corps: Corps, noms: Sequence[str], gardes: Sequence[int] = ()) -> bytes:
    """.modelc du corps : celui de la base, qui nomme le nouveau maillage, les nouveaux materiaux et les nouvelles
    textures (couleur, normales, mpm, camouflage)."""
    sc, inst = AW.lire(gabarit)
    v = inst[0][2]
    if not isinstance(v, dict) or 'Mesh' not in v or len(v.get('Materials', [])) != len(noms) + len(gardes):
        raise ECorps('template: not the .modelc of the base (one mesh and {} materials expected)'.format(len(noms)))
    v['Mesh'] = corps.modele + '.meshc'
    for m, mat in zip([m for i, m in enumerate(v['Materials']) if i not in gardes], noms):
        m['Name'] = corps.sous_maillage(mat)
        for k, s in zip(PLACES, TA.SUFFIXES):
            m['Textures'][k] = corps.texture(mat, s)
    out = AW.ecrire(sc, inst)
    ecarts = AW.verifier_aller_retour(out)
    if ecarts:
        raise ECorps('model: the rewritten file is not read back identically: ' + '; '.join(ecarts))
    return out


def squelette(data: bytes, corps: Corps, neufs: Sequence[SE.Os] = ()) -> bytes:
    """.bsk du corps : celui de la base, l'os "pipe" a la bouche du canon, suivi des os ``neufs``."""
    for axe, v in ((1, corps.y_bouche), (2, corps.z_bouche)):
        if v is not None:
            data = MM.placer_os(data, 'pipe', v, axe)
    return SE.ajouter(data, neufs) if neufs else data


# ---------------------------------------------------------------------------
# Entite
# ---------------------------------------------------------------------------

def _partagees(entrees: List[S.Entry], base: Base) -> set:
    """Textures du corps de la base qu'un autre modele de l'entite emploie aussi (cartouche, mire)."""
    du_corps = {t for _nom, chemins in base.materiaux for t in chemins}
    autres = set()
    if base.gardes:         # les parties gardees ont leur materiau : ses textures restent
        materiaux = AW.lire(AA.entree(entrees, base.modele + '.modelc').data)[1][0][2]['Materials']
        autres |= {t for i in base.gardes for t in materiaux[i]['Textures']}
    for e in entrees:
        if e.path.endswith('.modelc') and not e.is_link and e.path != base.modele + '.modelc':
            autres |= {t for m in AW.lire(e.data)[1][0][2]['Materials'] for t in m['Textures']}
    return du_corps & autres


def assembler(ee: bytes, chemin_ee: str, geo: Mapping, corps: Corps, textures: Mapping[str, bytes],
              journal: Optional[List[str]] = None, neufs: Sequence[SE.Os] = ()) -> Dict[str, bytes]:
    """Entite d'une arme clonee (octets du .ee) -> fichiers du mod {chemin du dropzone: octets} : maillage, modele,
    squelette, textures et entite dont le corps est remplace. ``textures`` : {chemin du jeu: octets} des .ddsc
    (corps.texture) et de leurs .hmddsc, tels que texture_arme les produit ; ``neufs`` : os a ajouter au squelette."""
    corps.valider()
    log = journal if journal is not None else []
    s = S.parse(ee)
    donnees = {e.path: e.data for e in s.entries}
    base = base_de(s.entries)
    noms = matieres(base, corps, geo)
    log.append('  base: {} ({} bones), materials {}'.format(base.modele, len(base.os), ', '.join(
        '{} = {}'.format(m, nom) for m, (nom, _t) in zip(noms, base.materiaux))))
    if base.gardes:
        materiaux = AW.lire(donnees[base.modele + '.modelc'])[1][0][2]['Materials']
        log.append('  part(s) of the base kept as they are, not a weapon material: {}'.format(
            ', '.join(materiaux[i]['Name'] for i in base.gardes)))
    remplacees = textures_de(base, noms)
    ecarts = TA.controler_entetes([(s_, donnees[v]) for _, s_, v in remplacees if donnees.get(v) is not None])
    if ecarts:
        raise ECorps('texture header: ' + '; '.join(ecarts))
    log.append('  headers: the textures of the base are given back byte for byte')
    neuf: Dict[str, bytes] = {}
    chemins = {base.modele + '.meshc': corps.modele + '.meshc', base.modele + '.modelc': corps.modele + '.modelc',
               base.squelette + '.bsk': corps.squelette + '.bsk'}
    for mat, sfx, vieux in remplacees:
        nouveau = corps.texture(mat, sfx)
        for ext in ('.ddsc', '.hmddsc'):
            p = nouveau[:-len('.ddsc')] + ext
            if p not in textures:
                raise ECorps('missing texture: ' + p)
            neuf[p] = textures[p]
        if vieux not in donnees:
            raise ECorps('the entity does not contain the texture {}'.format(vieux))
        chemins[vieux] = nouveau
    for ancien, nouveau in chemins.items():
        if nouveau in donnees:
            raise ECorps('the entity already contains {}'.format(nouveau))
    os_base = {nom: i for i, nom in enumerate(base.os + tuple(o.nom for o in neufs))}
    try:
        neuf[corps.modele + '.meshc'] = maillage(donnees[base.modele + '.meshc'], geo, corps, noms, os_base, log,
                                                 base.gardes)
        neuf[corps.modele + '.modelc'] = modele(donnees[base.modele + '.modelc'], corps, noms, base.gardes)
        neuf[corps.squelette + '.bsk'] = squelette(donnees[base.squelette + '.bsk'], corps, neufs)
    except (MM.EModeleMaillage, AW.EAmfEcriture, SE.ESquelette) as ex:
        raise ECorps(str(ex))
    if neufs:
        log.append('  skeleton: {} bones, {} of them new: {}'.format(len(os_base), len(neufs), ', '.join(o.nom for o in neufs)))
    # Une texture que la cartouche ou la mire emploie aussi reste dans l'entite, la neuve vient a cote. Sauf sur la Ranger :
    # la, c'est son rail d'origine, et la Patriot validee en jeu s'en passe.
    gardees = _partagees(s.entries, base) if base.modele != RANGER else set()
    if gardees:
        log.append('  textures kept, another model of the entity uses them: {}'.format(', '.join(sorted(gardees))))
    changes = {(base.modele + '.modelc').encode(): (corps.modele + '.modelc').encode(),
               (base.squelette + '.skeleton').encode(): (corps.squelette + '.skeleton').encode()}
    entrees = []
    for e in s.entries:
        chemin, data = chemins.get(e.path, e.path), e.data
        if e.path in gardees:
            entrees.append(e)
        if e.path in chemins:
            data = neuf[chemin]
        elif chemin.endswith('.epe') and data is not None:
            data, faits = E.patch_rtpc(data, changes)
            if len(faits) != len(changes):
                raise ECorps('{}: {} replacement(s) instead of {}'.format(chemin, len(faits), len(changes)))
            log.extend('  entity: {}'.format(f) for f in faits)
        entrees.append(S.Entry(chemin, data, e.length if data is None else len(data)))
    neuf[chemin_ee] = S.reecrire(s.version, entrees, ECorps)
    return neuf


# ---------------------------------------------------------------------------
# Ligne de commande
# ---------------------------------------------------------------------------

def _convertir(tache):
    from PIL import Image
    png, suffixe = tache
    return TA.convertir(np.asarray(Image.open(png)), suffixe)


def textures_attendues(corps: Corps, geo: Mapping) -> List[Tuple[str, str]]:
    """(matiere, suffixe) des textures du corps, d'apres les matieres de la geometrie."""
    debut = corps.prefixe + '_'
    presentes = sorted({str(geo[k])[len(debut):] for k in geo.keys() if k.endswith('.mat') and str(geo[k]).startswith(debut)})
    return [(m, s) for m in presentes for s in TA.SUFFIXES]


def convertir_textures(corps: Corps, dossier_png: Path, geo: Mapping) -> Dict[str, bytes]:
    """Les PNG ``<prefixe>_<matiere>_<suffixe>.png`` du dossier, 4 par matiere de la geometrie -> {chemin du jeu:
    octets} des .ddsc et des .hmddsc (4 processus ; une texture de 4096 px demande une a deux minutes)."""
    attendues = textures_attendues(corps, geo)
    taches = [(str(Path(dossier_png) / '{}_{}_{}.png'.format(corps.prefixe, m, s)), s) for m, s in attendues]
    manquants = [t[0] for t in taches if not Path(t[0]).is_file()]
    if manquants:
        raise ECorps('images not found: ' + ', '.join(manquants))
    textures: Dict[str, bytes] = {}
    sorties = [corps.texture(m, s) for m, s in attendues]
    try:
        with ProcessPoolExecutor(4) as ex:
            for chemin, (petit, grand) in zip(sorties, ex.map(_convertir, taches, chunksize=1)):
                textures[chemin] = petit
                textures[chemin[:-len('.ddsc')] + '.hmddsc'] = grand
    except TA.ETextureArme as e:
        raise ECorps(str(e))
    return textures


def lire_textures(corps: Corps, dropzone: Path, geo: Mapping) -> Dict[str, bytes]:
    """Textures deja converties : les .ddsc et .hmddsc du corps dans un dossier au format dropzone."""
    textures: Dict[str, bytes] = {}
    for m, s in textures_attendues(corps, geo):
        for ext in ('.ddsc', '.hmddsc'):
            p = corps.texture(m, s)[:-len('.ddsc')] + ext
            f = Path(dropzone) / p
            if not f.is_file():
                raise ECorps('texture not found: {}'.format(f))
            textures[p] = f.read_bytes()
    return textures


def main(argv=None):
    ap = argparse.ArgumentParser(description='Corps d\'une arme maison (geometrie et textures) -> fichiers du jeu.')
    ap.add_argument('--entite', required=True, help='entite .ee d\'une arme clonee')
    ap.add_argument('--geo', required=True, help='geometrie (.npz)')
    ap.add_argument('--textures', required=True, help='dossier des PNG <prefixe>_<matiere>_<dif|nrm|mpm|rgb>.png')
    ap.add_argument('--nom', required=True, help='dossier et nom du modele, ex : patriot_243')
    ap.add_argument('--prefixe', required=True, help='prefixe des textures et des matieres, ex : patriot')
    ap.add_argument('--z-bouche', type=float, help='position de l\'os "pipe" (bouche du canon), repere du jeu (defaut : '
                                                    'celle de la base)')
    ap.add_argument('--y-bouche', type=float, help='sa hauteur (defaut : celle de la base)')
    ap.add_argument('--matieres', metavar='A,B', help='matieres de la geometrie, dans l\'ordre des materiaux de la base '
                                                      '(defaut : metal et crosse reconnus a leur nom)')
    ap.add_argument('--chemin-ee', help='chemin de l\'entite dans le jeu (defaut : depuis le dossier "editor" du fichier)')
    ap.add_argument('--sortie', required=True, help='dossier du mod ; les fichiers vont dans SORTIE/dropzone')
    ap.add_argument('--ecraser', action='store_true', help='remplacer des fichiers deja presents dans la sortie')
    args = ap.parse_args(argv)
    corps = Corps(args.nom, args.prefixe, args.z_bouche, args.y_bouche,
                  [m.strip() for m in args.matieres.split(',')] if args.matieres else None)
    fichier = Path(args.entite)
    racine = Path(args.sortie) / 'dropzone'
    try:
        corps.valider()
        geo = np.load(args.geo)
        textures = convertir_textures(corps, Path(args.textures), geo)
        log: List[str] = []
        fichiers = assembler(fichier.read_bytes(), args.chemin_ee or DA._chemin_ee(fichier), geo, corps, textures, log)
        if not args.ecraser:
            CM.verifier_absents(fichiers, racine)
    except (ECorps, CM.EClone, DA.EDeformer, S.ESarc, OSError) as e:  # OSError : fichier deja present, entre autres
        print('Refused: {}'.format(e), file=sys.stderr)
        return 1
    for chemin, data in fichiers.items():
        cible = racine / chemin
        cible.parent.mkdir(parents=True, exist_ok=True)
        cible.write_bytes(data)
    print('\n'.join(log))
    print('{} files written under {}'.format(len(fichiers), racine))
    return 0


if __name__ == '__main__':
    sys.exit(main())
