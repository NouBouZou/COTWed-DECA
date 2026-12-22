#!/usr/bin/env python3
"""
modele_maillage.py -- modifier un modele d'arme du jeu : deplacer des sommets d'un .meshc skinne, rediriger un
.modelc vers un autre maillage, deplacer un os dans un squelette .bsk.

Ce n'est PAS un import de maillage : le maillage garde son nombre de sommets, ses os et ses textures. Il sert a
allonger un canon, par exemple (essai valide en jeu le 2026-12-22 : Ranger .243, canon +150 mm).

  * deplacer_sommets : les positions du flux 0 sont des entiers 16 bits signes (snorm16) mis a l'echelle par le
    premier flottant de PackingData. Les positions sont decodees, les sommets choisis deplaces, puis tout est
    re-quantifie avec une echelle commune (le plus grand |coordonnee| de tous les maillages du fichier) ; les boites
    englobantes du fichier sont recalculees. Le fichier est reecrit par amf_ecriture et relu a l'octet pres.
  * changer_maillage : le .modelc nomme son .meshc (champ Mesh) ; le remplace.
  * deplacer_os : change UN flottant de la pose de reference d'un os du .bsk (Havok), sur place. Ce n'est pas un
    ecrivain Havok : la taille et la structure du fichier ne changent pas.

Usage : voir deformer_arme.py.
"""
import struct
import sys
from pathlib import Path
from typing import Tuple

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import amf_ecriture as AW  # noqa: E402
import deca.ff_havok as H  # noqa: E402


class EModeleMaillage(Exception):
    pass


# Flux 0 d'un maillage skinne (16 octets par sommet) : position snorm16 x3, un snorm16, 4 poids u8, 4 os u8.
SOMMET = np.dtype([('p', '<i2', 3), ('r', '<i2'), ('w', 'u1', 4), ('i', 'u1', 4)])
USAGE_POSITION, FORMAT_POSITION = 1, 14


def noms(data: bytes) -> dict:
    """Table des StringHash d'un fichier ADF : hash -> texte (a redonner a amf_ecriture.ecrire)."""
    return {sh.value_hash: sh.value.decode('utf-8') for sh in AW.lire_adf(data).table_stringhash}


def _ecrire_controle(sc, instances, data: bytes) -> bytes:
    out = AW.ecrire(sc, instances, noms(data))
    ecarts = AW.verifier_aller_retour(out)
    if ecarts:
        raise EModeleMaillage('le fichier reecrit ne se relit pas a l\'identique : ' + '; '.join(ecarts))
    return out


def deplacer_sommets(data: bytes, delta: float, seuil: float, axe: int = 2, maillage: int = 0,
                     en_dessous: bool = True) -> Tuple[bytes, int, int]:
    """Deplace de ``delta`` (metres, sur l'axe ``axe`` : 0 x, 1 y, 2 z) les sommets du maillage ``maillage`` dont la
    coordonnee est sous ``seuil`` (au-dessus si ``en_dessous`` est faux). Renvoie (fichier, deplaces, total)."""
    if axe not in (0, 1, 2):
        raise EModeleMaillage('axe {} : 0, 1 ou 2 attendu'.format(axe))
    sc, inst = AW.lire(data)
    if len(inst) < 2:
        raise EModeleMaillage('un .meshc a deux instances (en-tete et tampons) : {} trouvee(s)'.format(len(inst)))
    entete, tampons = inst[0][2], inst[1][2]
    meshes = entete['LodGroups'][0]['Meshes']
    if not 0 <= maillage < len(meshes):
        raise EModeleMaillage('maillage {} : le fichier en a {}'.format(maillage, len(meshes)))
    vb = bytearray(tampons['VertexBuffers'][0]['Data'])
    pos = []
    for k, m in enumerate(meshes):
        a = m['StreamAttributes'][0]
        if (a['Usage'], a['Format'], a['StreamIndex'], a['StreamOffset'], a['StreamStride']) != \
                (USAGE_POSITION, FORMAT_POSITION, 0, 0, SOMMET.itemsize):
            raise EModeleMaillage('maillage {} : le flux 0 n\'est pas une position snorm16 de {} octets (skinne)'.format(
                k, SOMMET.itemsize))
        if m['VertexBufferIndices'][0] != 0:
            raise EModeleMaillage('maillage {} : le flux 0 n\'est pas dans le premier tampon de sommets'.format(k))
        echelle = float(np.frombuffer(bytes(a['PackingData']), '<f4')[0])
        flux = np.frombuffer(bytes(vb), SOMMET, m['VertexCount'], m['VertexStreamOffsets'][0])
        pos.append(flux['p'].astype(float) / 32767 * echelle)
    choix = pos[maillage][:, axe] < seuil if en_dessous else pos[maillage][:, axe] > seuil
    deplaces = int(choix.sum())
    pos[maillage][choix, axe] += delta
    pack = np.float32(max(np.abs(p).max() for p in pos))
    for m, p in zip(meshes, pos):
        flux = np.frombuffer(vb, SOMMET, m['VertexCount'], m['VertexStreamOffsets'][0])
        flux['p'][:] = np.clip(np.rint(p / float(pack) * 32767), -32767, 32767)
        m['StreamAttributes'][0]['PackingData'] = struct.pack('<2f', pack, pack)
        boite = m['SubMeshes'][0]['BoundingBox']
        boite['Min'] = [float(np.float32(v)) for v in p.min(0)]
        boite['Max'] = [float(np.float32(v)) for v in p.max(0)]
    for cle, f in (('Min', min), ('Max', max)):
        entete['BoundingBox'][cle] = [f(m['SubMeshes'][0]['BoundingBox'][cle][k] for m in meshes) for k in range(3)]
    tampons['VertexBuffers'][0]['Data'] = bytes(vb)
    return _ecrire_controle(sc, inst, data), deplaces, len(choix)


def changer_maillage(data: bytes, chemin_meshc: str) -> bytes:
    """.modelc dont le champ Mesh nomme ``chemin_meshc`` (chemin du jeu, avec l'extension .meshc)."""
    if not chemin_meshc.endswith('.meshc'):
        raise EModeleMaillage('chemin de maillage "{}" : extension .meshc attendue'.format(chemin_meshc))
    sc, inst = AW.lire(data)
    if not isinstance(inst[0][2], dict) or 'Mesh' not in inst[0][2]:
        raise EModeleMaillage('pas un .modelc : champ Mesh absent de la premiere instance')
    inst[0][2]['Mesh'] = chemin_meshc
    return _ecrire_controle(sc, inst, data)


def deplacer_os(data: bytes, nom: str, delta: float, axe: int = 2) -> bytes:
    """.bsk dont l'os ``nom`` a sa translation de reference deplacee de ``delta`` sur l'axe ``axe``. Rien d'autre ne
    change (relu pour le verifier)."""
    return _modifier_os(data, nom, axe, lambda avant: avant + delta)


def placer_os(data: bytes, nom: str, valeur: float, axe: int = 2) -> bytes:
    """.bsk dont l'os ``nom`` a pour translation de reference ``valeur`` (metres) sur l'axe ``axe``."""
    return _modifier_os(data, nom, axe, lambda avant: valeur)


def _modifier_os(data: bytes, nom: str, axe: int, nouvelle) -> bytes:
    if axe not in (0, 1, 2):
        raise EModeleMaillage('axe {} : 0, 1 ou 2 attendu'.format(axe))
    pf = H.Packfile(data)
    avant = H.skeletons(data)[0]['bones']
    noms_os = [b['name'] for b in avant]
    if noms_os.count(nom) != 1:
        raise EModeleMaillage('os "{}" : {} trouve(s) dans le squelette (os : {})'.format(
            nom, noms_os.count(nom), ', '.join(noms_os)))
    obj = [o for o in pf.objects if o.class_name == 'hkaSkeleton'][0]
    poses, n = pf.array(obj.offset + 56)
    i = noms_os.index(nom)
    if poses is None or i >= n:
        raise EModeleMaillage('le squelette n\'a pas de pose de reference pour l\'os "{}"'.format(nom))
    place = pf.data_section.start + poses + 48 * i + 4 * axe
    out = bytearray(data)
    struct.pack_into('<f', out, place, nouvelle(avant[i]['translation'][axe]))
    out = bytes(out)
    apres = H.skeletons(out)[0]['bones']
    diff = [x['name'] for x, y in zip(avant, apres) if x != y]
    if diff != [nom]:
        raise EModeleMaillage('le squelette modifie differe aussi sur : {}'.format(diff))
    return out
