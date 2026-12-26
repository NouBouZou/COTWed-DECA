#!/usr/bin/env python3
"""
importer_gltf.py -- modele d'arme exporte de Blender (glTF : .glb ou .gltf) -> geometrie et textures attendues par
corps_arme.py. Une fiche d'arme maison (arme_maison.py) peut aussi nommer directement le .glb comme "geometrie".

Dans la scene Blender :
  * un objet maillage par piece, en metres, canon vers +Y, dessus vers +Z, a la place de l'arme d'origine ;
  * le materiau de chaque face donne la matiere : "metal" ou "crosse" (ou "stock") quand l'arme de depart a deux
    materiaux, un seul nom au choix quand elle n'en a qu'un ; un prefixe devant "metal", "crosse" ou "stock" est
    accepte ("patriot_metal") ;
  * l'os qui porte une piece, au choix : les groupes de sommets d'une armature aux noms d'os du jeu (4 os par sommet au
    plus) ; "@os" a la fin du nom de l'objet ou d'un parent ("culasse@bolt") ; la propriete personnalisee "os" ou
    "bone" ; le parent "os" d'une armature. Sans rien de cela, la piece suit l'arme entiere (os "Reference") ;
  * la bouche du canon, au choix : un objet vide nomme "muzzle" ou "bouche" ;
  * un objet dont le nom commence par "_" est ignore.

Textures, par matiere, depuis le materiau Principled BSDF : couleur (Base Color), normales, et l'image
occlusion-rugosite-metal du glTF. Une texture absente prend la valeur unie du materiau. Le jeu a une quatrieme
texture, le masque de camouflage (<prefixe>_<matiere>_rgb.png) : noire ici (pas de camouflage) ; en donner une dans le
dossier "textures" de la fiche pour la remplacer, comme n'importe laquelle des trois autres.

Usage, depuis la racine du depot, environnement virtuel active (aucun fichier du jeu n'est lu) :
    python cotw\\importer_gltf.py patriot.glb --prefixe patriot --sortie D:\\dev\\mods\\patriot_modele
Ecrit SORTIE\\<prefixe>_geo.npz, SORTIE\\textures\\*.png et affiche ce qui a ete compris du modele.
"""
import argparse
import base64
import io
import re
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import unquote

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401

OS_DE_BASE = 'Reference'                     # os racine de toutes les armes du jeu : ce qui ne bouge pas seul
OS_SANS_POIDS = 'neutral_bone'               # os que Blender ajoute pour les sommets sans groupe
INFLUENCES = 4
BOUCHE = ('muzzle', 'bouche')
ALIAS = {'stock': 'crosse'}
MATIERES = ('metal', 'crosse', 'stock')      # reconnues aussi avec un autre prefixe devant
TAILLES = (512, 4096)                        # cote des textures : puissance de 2 entre ces bornes (a 256, .hmddsc vide)
SOMMETS_MAX = 65535                          # par matiere : les indices du jeu tiennent sur 16 bits
METAL = (123.0, 250.0)                       # canal bleu de "mpm" des armes du jeu : bois et plastique, puis metal
COMPOSANTS = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
LARGEURS = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


class EImport(Exception):
    """str() : le message en francais (ligne de commande) ; ``english`` : pour l'interface (Weapon Workshop)."""

    def __init__(self, message: str, english: Optional[str] = None):
        super().__init__(message)
        self.english = english or message


@dataclass
class Modele:
    geometrie: Dict[str, np.ndarray]                     # le .npz que decrit corps_arme.py
    textures: Dict[Tuple[str, str], np.ndarray]          # (matiere, dif|nrm|mpm|rgb) -> image
    bouche: Optional[Tuple[float, float]] = None         # (y, z) du repere du jeu, si la scene la donne
    rapport: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Lecture du glTF
# ---------------------------------------------------------------------------

class _Gltf:
    def __init__(self, chemin: Path):
        import pygltflib
        if not chemin.is_file():
            raise EImport('fichier introuvable : {}'.format(chemin), 'File not found: {}'.format(chemin))
        try:
            self.g = pygltflib.GLTF2().load(str(chemin))
        except Exception as e:   # pygltflib leve des erreurs de toute sorte sur un fichier abime
            raise EImport('{} : lecture impossible ({}: {})'.format(chemin, type(e).__name__, e),
                          '{} cannot be read ({}: {}). Export it again from Blender as glTF Binary (.glb).'.format(
                              chemin, type(e).__name__, e))
        if self.g is None or not self.g.meshes:
            raise EImport('{} : aucun maillage'.format(chemin), 'The file has no mesh: {}'.format(chemin))
        self.dossier = chemin.parent
        self._tampons: Dict[int, bytes] = {}

    def _uri(self, uri: str) -> bytes:
        if uri.startswith('data:'):
            return base64.b64decode(uri.split(',', 1)[1])
        fichier = self.dossier / unquote(uri)
        if not fichier.is_file():
            raise EImport('fichier absent, cite par le glTF : {}'.format(fichier),
                          'A file named by the glTF is missing: {}. Export as a single .glb file instead.'.format(fichier))
        return fichier.read_bytes()

    def vue(self, i: int) -> bytes:
        v = self.g.bufferViews[i]
        if v.buffer not in self._tampons:
            uri = self.g.buffers[v.buffer].uri
            self._tampons[v.buffer] = self.g.binary_blob() if uri is None else self._uri(uri)
        debut = v.byteOffset or 0
        return self._tampons[v.buffer][debut:debut + v.byteLength]

    def accesseur(self, i: int) -> np.ndarray:
        """(elements, composantes) ; entiers normalises ramenes entre 0 et 1."""
        a = self.g.accessors[i]
        if a.sparse is not None or a.bufferView is None:
            raise EImport('accesseur creux (sparse) non gere : exporter sans cles de forme',
                          'Shape keys are not supported: remove them, then export again.')
        dtype, n = np.dtype(COMPOSANTS[a.componentType]).newbyteorder('<'), LARGEURS[a.type]
        taille = dtype.itemsize * n
        pas = self.g.bufferViews[a.bufferView].byteStride or taille
        brut = np.frombuffer(self.vue(a.bufferView), np.uint8)
        debut = a.byteOffset or 0
        lignes = np.arange(a.count)[:, None] * pas + debut + np.arange(taille)[None, :]
        out = brut[lignes].view(dtype).reshape(a.count, n)
        if a.normalized:
            out = out.astype(np.float64) / np.iinfo(COMPOSANTS[a.componentType]).max
        return out

    def image(self, texture: int):
        """Image PIL de la texture ``texture``."""
        from PIL import Image
        source = self.g.textures[texture].source
        if source is None:
            raise EImport('texture sans image (format non lu : exporter en PNG ou JPEG)',
                          'A texture has no readable image: use PNG or JPEG images, then export again.')
        im = self.g.images[source]
        data = self.vue(im.bufferView) if im.bufferView is not None else self._uri(im.uri)
        try:
            return Image.open(io.BytesIO(data))
        except OSError as e:
            raise EImport('image "{}" illisible : {}'.format(im.name or source, e),
                          'The image "{}" cannot be read: {}'.format(im.name or source, e))


def _local(node) -> np.ndarray:
    if node.matrix is not None:
        return np.array(node.matrix, dtype=np.float64).reshape(4, 4).T
    m = np.eye(4)
    x, y, z, w = node.rotation or (0, 0, 0, 1)
    m[:3, :3] = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                 [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                 [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
    m[:3, :3] *= np.array(node.scale or (1, 1, 1), dtype=np.float64)
    m[:3, 3] = node.translation or (0, 0, 0)
    return m


def _noeuds(g) -> Tuple[Dict[int, np.ndarray], Dict[int, int]]:
    """({noeud de la scene: matrice monde}, {noeud: parent})."""
    scene = g.scenes[g.scene or 0] if g.scenes else None
    enfants = {c for n in g.nodes for c in (n.children or [])}
    racines = scene.nodes if scene is not None else [i for i in range(len(g.nodes)) if i not in enfants]
    monde: Dict[int, np.ndarray] = {}
    parents: Dict[int, int] = {}
    pile = [(i, np.eye(4)) for i in racines]
    while pile:
        i, m = pile.pop()
        monde[i] = m @ _local(g.nodes[i])
        for c in g.nodes[i].children or []:
            parents[c] = i
            pile.append((c, monde[i]))
    return monde, parents


def _nom(node) -> str:
    return re.sub(r'\.\d{3}$', '', node.name or '')          # "culasse@bolt.001" -> "culasse@bolt"


def _chaine(i: int, parents: Dict[int, int]) -> List[int]:
    out = [i]
    while out[-1] in parents:
        out.append(parents[out[-1]])
    return out


def _os_rigide(g, i: int, parents: Dict[int, int], os_: set) -> str:
    """Os d'une piece sans poids (voir en tete)."""
    chaine = _chaine(i, parents)
    for n in chaine:
        nom = _nom(g.nodes[n])
        if '@' in nom:
            return nom.rsplit('@', 1)[1]
        extras = g.nodes[n].extras or {}
        for cle in ('os', 'bone'):
            if isinstance(extras.get(cle), str) and extras[cle]:
                return extras[cle]
    for n in chaine[1:]:
        if n in os_:
            return _nom(g.nodes[n])
    return OS_DE_BASE


# ---------------------------------------------------------------------------
# Geometrie
# ---------------------------------------------------------------------------

def _scene(v: np.ndarray) -> np.ndarray:
    """Repere du glTF (Y en haut) -> celui de la scene Blender (Z en haut), attendu par corps_arme.py."""
    return np.stack([v[..., 0], -v[..., 2], v[..., 1]], -1)


def _unitaires(v: np.ndarray) -> np.ndarray:
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def _matiere(materiau: Optional[str], prefixe: str) -> str:
    if not materiau:
        raise EImport('une face n\'a pas de materiau : lui en donner un, nomme d\'apres sa matiere (metal, crosse...)',
                      'Some faces have no material: give every part a material named "metal" or "crosse".')
    nom = re.sub(r'[^0-9a-z_]+', '_', re.sub(r'\.\d{3}$', '', materiau).lower()).strip('_')
    if nom.startswith(prefixe.lower() + '_'):
        nom = nom[len(prefixe) + 1:]
    elif nom.rsplit('_', 1)[-1] in MATIERES:     # "patriot_metal" quand le prefixe est "mon_fusil" : la matiere metal
        nom = nom.rsplit('_', 1)[-1]
    if not nom:
        raise EImport('materiau "{}" : nom sans lettre ni chiffre'.format(materiau),
                      'The material "{}" needs a name with letters or digits.'.format(materiau))
    return ALIAS.get(nom, nom)


def _poids(gl: _Gltf, i: int, prim, joints: List[str], monde_joints: List[np.ndarray], ibm: np.ndarray):
    """(matrice de pose par sommet, {os: part par sommet}) d'un primitif a peau."""
    a = prim.attributes
    j, w = gl.accesseur(a.JOINTS_0).astype(int), gl.accesseur(a.WEIGHTS_0).astype(np.float64)
    if getattr(a, 'JOINTS_1', None) is not None and gl.accesseur(a.WEIGHTS_1).max() > 1e-3:
        raise EImport('objet "{}" : plus de {} os par sommet (limiter les groupes de sommets)'.format(
            gl.g.nodes[i].name, INFLUENCES),
            'Object "{}": a vertex follows more than {} bones. In Blender, use Weights > Limit Total.'.format(
                gl.g.nodes[i].name, INFLUENCES))
    somme = w.sum(1, keepdims=True)
    w = np.where(somme > 1e-6, w / np.maximum(somme, 1e-6), np.eye(1, INFLUENCES)[0])
    pose = np.stack([monde_joints[k] @ ibm[k] for k in range(len(joints))])
    matrices = np.einsum('vk,vkab->vab', w, pose[j])
    parts: Dict[str, np.ndarray] = {}
    for k in range(j.shape[1]):
        for os_ in np.unique(j[:, k]):
            ici = np.where(j[:, k] == os_, w[:, k], 0.0)
            if ici.max() > 1 / 512:
                nom = joints[os_]
                nom = OS_DE_BASE if nom == OS_SANS_POIDS else nom
                parts[nom] = parts.get(nom, 0) + ici
    return matrices, parts


def _piece(nom: str, parts: Dict[str, np.ndarray], tri: np.ndarray, geo: Dict[str, np.ndarray]) -> List[str]:
    """Os et poids d'une piece dans le .npz ; renvoie les os employes."""
    noms = sorted(parts)
    table = np.stack([parts[n] for n in noms], 1)                   # (sommets, os)
    if (table > 0).sum(1).max() > INFLUENCES:
        raise EImport('piece {} : plus de {} os par sommet'.format(nom, INFLUENCES),
                      'Part "{}": a vertex follows more than {} bones.'.format(nom, INFLUENCES))
    if len(noms) == 1:
        geo[nom + '.os'] = np.array(noms[0])
        return noms
    k = min(INFLUENCES, len(noms))
    rangs = np.argsort(-table, axis=1, kind='stable')[:, :k]
    poids = np.take_along_axis(table, rangs, 1)
    poids /= poids.sum(1, keepdims=True)
    geo[nom + '.os'] = np.array(noms)
    geo[nom + '.influences'] = rangs[tri].astype(np.int16)
    geo[nom + '.poids'] = poids[tri]
    return noms


def _geometrie(gl: _Gltf, prefixe: str):
    """(geometrie, {matiere: rang du materiau glTF}, bouche, rapport)."""
    g = gl.g
    monde, parents = _noeuds(g)
    os_ = {j for s in g.skins or [] for j in s.joints}
    geo: Dict[str, np.ndarray] = {}
    materiaux: Dict[str, int] = {}
    bouche, rapport, points, pieces = None, [], [], {}
    sommets: Dict[str, int] = {}
    miroirs = 0
    for i in sorted(monde):
        node = g.nodes[i]
        nom_noeud = _nom(node)
        if any(_nom(g.nodes[n]).startswith('_') for n in _chaine(i, parents)):
            continue
        if node.mesh is None:
            if i not in os_ and nom_noeud.lower() in BOUCHE:
                bouche = (float(monde[i][1, 3]), float(monde[i][2, 3]))
            continue
        for prim in g.meshes[node.mesh].primitives:
            a = prim.attributes
            if (4 if prim.mode is None else prim.mode) != 4:
                raise EImport('objet "{}" : seuls les triangles sont lus (pas les lignes ni les points)'.format(node.name),
                              'Object "{}" holds loose edges or points: delete them, or delete the object.'.format(node.name))
            if a.NORMAL is None:
                raise EImport('objet "{}" : sans normales (les cocher a l\'export)'.format(node.name),
                              'Object "{}" has no normals: tick "Normals" in the glTF export options.'.format(node.name))
            if a.TEXCOORD_0 is None:
                raise EImport('objet "{}" : sans UV (deplier le maillage)'.format(node.name),
                              'Object "{}" has no UV map: unwrap it, and tick "UVs" in the export options.'.format(node.name))
            p, n = gl.accesseur(a.POSITION).astype(np.float64), gl.accesseur(a.NORMAL).astype(np.float64)
            uv = gl.accesseur(a.TEXCOORD_0).astype(np.float64)
            t = gl.accesseur(a.TANGENT).astype(np.float64)[:, :3] if a.TANGENT is not None else None
            tri = (gl.accesseur(prim.indices).astype(np.int64).reshape(-1, 3) if prim.indices is not None
                   else np.arange(len(p)).reshape(-1, 3))
            materiau = g.materials[prim.material] if prim.material is not None else None
            matiere = _matiere(materiau.name if materiau is not None else None, prefixe)
            autre = materiaux.setdefault(matiere, prim.material)
            if autre != prim.material and _cle_textures(g.materials[autre]) != _cle_textures(materiau):
                raise EImport('deux materiaux differents pour la matiere "{}" : "{}" et "{}" (un seul jeu de textures '
                              'par matiere)'.format(matiere, g.materials[autre].name, materiau.name),
                              'Two different materials count as "{}": "{}" and "{}". The game has one set of textures '
                              'for each: merge them into one material.'.format(
                                  matiere, g.materials[autre].name, materiau.name))
            if node.skin is not None and a.JOINTS_0 is not None:
                skin = g.skins[node.skin]
                joints = [_nom(g.nodes[j]) for j in skin.joints]
                ibm = (gl.accesseur(skin.inverseBindMatrices).astype(np.float64).reshape(-1, 4, 4).transpose(0, 2, 1)
                       if skin.inverseBindMatrices is not None else np.tile(np.eye(4), (len(joints), 1, 1)))
                matrices, parts = _poids(gl, i, prim, joints, [monde[j] for j in skin.joints], ibm)
            else:
                matrices = np.tile(monde[i], (len(p), 1, 1))
                parts = {_os_rigide(g, i, parents, os_): np.ones(len(p))}
            m3 = matrices[:, :3, :3]
            det = np.linalg.det(m3)
            if np.abs(det).min() < 1e-12:
                raise EImport('objet "{}" : echelle nulle'.format(node.name),
                              'Object "{}" has a scale of zero.'.format(node.name))
            p = np.einsum('vab,vb->va', m3, p) + matrices[:, :3, 3]
            n = _unitaires(np.einsum('vba,vb->va', np.linalg.inv(m3), n))
            if np.median(det) < 0:                                  # objet en miroir : les faces gardent leur cote
                tri = tri[:, [0, 2, 1]]
            base = re.sub(r'[^0-9A-Za-z_]+', '_', nom_noeud.split('@')[0]).strip('_') or 'piece'
            pieces[base] = pieces.get(base, 0) + 1
            nom = base if pieces[base] == 1 else '{}_{}'.format(base, pieces[base])
            geo[nom + '.p'] = _scene(p)[tri]
            geo[nom + '.n'] = _scene(n)[tri]
            geo[nom + '.uv'] = np.stack([uv[:, 0], 1 - uv[:, 1]], 1)[tri]
            geo[nom + '.mat'] = np.array('{}_{}'.format(prefixe, matiere))
            if t is not None:
                geo[nom + '.t'] = _scene(_unitaires(np.einsum('vab,vb->va', m3, t)))[tri]
            noms = _piece(nom, parts, tri, geo)
            points.append(p)
            coins = np.concatenate([np.rint(geo[nom + '.p'] * 1e6), np.rint(geo[nom + '.n'] * 200),
                                    np.rint(geo[nom + '.uv'] * 1e5)], 2).reshape(-1, 8)
            sommets[matiere] = sommets.get(matiere, 0) + len(np.unique(coins.astype(np.int64), axis=0))
            d1, d2 = (geo[nom + '.uv'][:, k] - geo[nom + '.uv'][:, 0] for k in (1, 2))
            miroirs += int((d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0] < -1e-12).sum())
            rapport.append('  {} : {} triangles, {}, os {}{}'.format(nom, len(tri), matiere, ', '.join(noms),
                                                                     '' if t is not None else ', sans tangentes'))
    if not points:
        raise EImport('aucune piece : tous les objets sont vides ou ignores',
                      'No part found: every object is empty or ignored (name starting with "_").')
    tout = np.concatenate(points)
    mini, maxi = tout.min(0), tout.max(0)
    taille = maxi - mini
    triangles = sum(len(v) for k, v in geo.items() if k.endswith('.p'))
    tete = ['{} piece(s), {} triangles ; longueur {:.3f} m, hauteur {:.3f} m, largeur {:.3f} m'.format(
        len(points), triangles, taille[2], taille[1], taille[0])]
    if not 0.2 <= taille[2] <= 2.5 or taille[2] < max(taille[0], taille[1]):
        tete.append('ATTENTION : taille ou orientation surprenante pour une arme (metres, canon vers +Y dans Blender ?)')
    for matiere, n in sorted(sommets.items()):
        tete.append('matiere {} : {} sommets ({} au plus){}'.format(
            matiere, n, SOMMETS_MAX, ' ATTENTION : trop, alleger le maillage' if n > SOMMETS_MAX else ''))
    if miroirs > triangles // 100:
        tete.append('ATTENTION : {} triangles ont des UV en miroir ; les sommets du jeu ne gardent pas le sens des '
                    'tangentes, leur relief (carte de normales) risque d\'etre faux'.format(miroirs))
    return geo, materiaux, bouche, tete + rapport


# ---------------------------------------------------------------------------
# Textures
# ---------------------------------------------------------------------------

def _puissance(n: int) -> int:
    return int(min(max(2 ** round(np.log2(max(n, 1))), TAILLES[0]), TAILLES[1]))


def _cle_textures(m) -> tuple:
    """Ce qui fait les textures d'un materiau : deux materiaux de meme cle donnent les memes images."""
    pbr = m.pbrMetallicRoughness
    refs = [pbr.baseColorTexture if pbr else None, m.normalTexture, pbr.metallicRoughnessTexture if pbr else None,
            m.occlusionTexture]
    valeurs = (tuple(pbr.baseColorFactor or ()), pbr.metallicFactor, pbr.roughnessFactor) if pbr else ()
    return tuple(r.index if r is not None else None for r in refs) + valeurs


def _rgb(gl: _Gltf, ref, cote: Optional[Tuple[int, int]] = None) -> Optional[np.ndarray]:
    """Image (h, l, 3) flottante de la reference de texture, a la taille ``cote`` (largeur, hauteur) ou a la puissance de
    2 la plus proche de la sienne ; None sans texture."""
    from PIL import Image
    if ref is None:
        return None
    im = gl.image(ref.index).convert('RGB')
    cote = cote or (_puissance(im.width), _puissance(im.height))
    if im.size != cote:
        im = im.resize(cote, Image.LANCZOS)
    return np.asarray(im, dtype=np.float32)


def _srgb(lineaire) -> np.ndarray:
    v = np.clip(np.asarray(lineaire, dtype=np.float32), 0, 1)
    return np.where(v <= 0.0031308, v * 12.92, 1.055 * np.power(v, 1 / 2.4) - 0.055)


def _lineaire(srgb: np.ndarray) -> np.ndarray:
    v = srgb / 255
    return np.where(v <= 0.04045, v / 12.92, np.power((v + 0.055) / 1.055, 2.4))


def _octets(a: np.ndarray) -> np.ndarray:
    return np.clip(np.rint(a), 0, 255).astype(np.uint8)


def _textures(gl: _Gltf, materiau) -> Dict[str, np.ndarray]:
    """Les 4 images d'une matiere, depuis un materiau glTF (voir en tete)."""
    pbr = materiau.pbrMetallicRoughness
    facteur = np.array((pbr.baseColorFactor if pbr and pbr.baseColorFactor else [1, 1, 1, 1])[:3], dtype=np.float32)
    metal = 1.0 if not pbr or pbr.metallicFactor is None else float(pbr.metallicFactor)
    rugosite = 1.0 if not pbr or pbr.roughnessFactor is None else float(pbr.roughnessFactor)

    couleur = _rgb(gl, pbr.baseColorTexture if pbr else None)
    if couleur is None:
        couleur = np.ones((TAILLES[0], TAILLES[0], 3), np.float32) * _srgb(facteur) * 255
    elif not np.allclose(facteur, 1):
        couleur = _srgb(_lineaire(couleur) * facteur) * 255
    h, l = couleur.shape[:2]

    normales = _rgb(gl, materiau.normalTexture)
    if normales is None:
        normales = np.ones((TAILLES[0], TAILLES[0], 3), np.float32) * np.array([128, 128, 255], np.float32)
    elif materiau.normalTexture.scale not in (None, 1.0):
        v = normales / 127.5 - 1
        v[..., :2] *= materiau.normalTexture.scale
        normales = (_unitaires(v) + 1) * 127.5

    mr_ref = pbr.metallicRoughnessTexture if pbr else None
    mr = _rgb(gl, mr_ref)
    taille = (mr.shape[1], mr.shape[0]) if mr is not None else (max(TAILLES[0], l // 2), max(TAILLES[0], h // 2))
    mpm = np.full((taille[1], taille[0], 4), 255, np.float32)
    occlusion = _rgb(gl, materiau.occlusionTexture, taille)
    if occlusion is not None:
        force = materiau.occlusionTexture.strength
        mpm[..., 0] = 255 + (1.0 if force is None else force) * (occlusion[..., 0] - 255)
    mpm[..., 1] = (mr[..., 1] if mr is not None else 255) * rugosite
    m = (mr[..., 2] / 255 if mr is not None else 1.0) * metal
    mpm[..., 2] = METAL[0] + (METAL[1] - METAL[0]) * m
    camouflage = np.zeros((taille[1], taille[0], 3), np.uint8)
    return {'dif': _octets(couleur), 'nrm': _octets(normales), 'mpm': _octets(mpm), 'rgb': camouflage}


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------

def importer(chemin: Path, prefixe: str) -> Modele:
    """Lit un .glb ou un .gltf. Leve EImport avec ce qu'il faut corriger dans la scene."""
    gl = _Gltf(Path(chemin))
    try:
        geo, materiaux, bouche, rapport = _geometrie(gl, prefixe)
        textures = {}
        for matiere, rang in sorted(materiaux.items()):
            images = _textures(gl, gl.g.materials[rang])
            textures.update({(matiere, suffixe): im for suffixe, im in images.items()})
            rapport.append('  textures {} : couleur {} x {}'.format(matiere, images['dif'].shape[1], images['dif'].shape[0]))
    except (KeyError, IndexError, ValueError, struct.error) as e:
        raise EImport('{} : glTF incomplet ou inattendu ({}: {})'.format(chemin, type(e).__name__, e),
                      '{}: incomplete or unexpected glTF ({}: {}). Export it again from Blender.'.format(
                          chemin, type(e).__name__, e))
    if bouche is not None:
        rapport.append('  bouche du canon : y {:.4f}, z {:.4f} (repere du jeu)'.format(*bouche))
    return Modele(geo, textures, bouche, rapport)


def ecrire_textures(modele: Modele, prefixe: str, dossier: Path) -> List[Path]:
    """Les PNG <prefixe>_<matiere>_<suffixe>.png qu'attend corps_arme.py."""
    from PIL import Image
    dossier.mkdir(parents=True, exist_ok=True)
    out = []
    for (matiere, suffixe), image in sorted(modele.textures.items()):
        out.append(dossier / '{}_{}_{}.png'.format(prefixe, matiere, suffixe))
        Image.fromarray(image).save(out[-1], compress_level=1)
    return out


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    ap = argparse.ArgumentParser(description='Modele d\'arme glTF (Blender) -> geometrie (.npz) et textures (PNG).')
    ap.add_argument('modele', help='.glb ou .gltf')
    ap.add_argument('--prefixe', required=True, help='prefixe des textures et des matieres ("corps" : "prefixe" de la fiche)')
    ap.add_argument('--sortie', required=True, help='dossier ou ecrire <prefixe>_geo.npz et textures\\')
    args = ap.parse_args(argv)
    if not args.prefixe.isascii() or not args.prefixe.replace('_', '').isalnum():
        raise SystemExit('ERREUR : --prefixe : lettres ASCII, chiffres et _ seulement')
    sortie = Path(args.sortie).expanduser().resolve()
    try:
        modele = importer(Path(args.modele), args.prefixe)
        sortie.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(sortie / (args.prefixe + '_geo.npz'), **modele.geometrie)
        ecrits = ecrire_textures(modele, args.prefixe, sortie / 'textures')
    except (EImport, OSError) as e:
        raise SystemExit('ERREUR : {}'.format(e))
    print('\n'.join(modele.rapport))
    print('{} et {} textures dans {}'.format(args.prefixe + '_geo.npz', len(ecrits), sortie))
    return 0


if __name__ == '__main__':
    sys.exit(main())
