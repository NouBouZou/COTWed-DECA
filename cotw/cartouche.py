#!/usr/bin/env python3
"""
cartouche.py -- modele 3D de cartouche fait maison : un profil de revolution donne un maillage (.meshc), un modele
(.modelc) et trois textures (.ddsc) NEUFS, au format des cartouches du jeu.

Sert aux munitions de mod qui veulent leur propre cartouche (cle "model" / "casing_model" du fichier de mod, avec
"assets", voir construire_mod.py) au lieu de reprendre celle d'une munition du jeu ("model_from").

Ce qui vient du jeu, et seulement cela (format, pas contenu) :
  - le schema des deux fichiers ADF (definition des types AmfModel, AmfMesh..., table des noms, commentaire), repris
    d'un modele et d'un maillage de cartouche du jeu (gabarits) : c'est la grammaire que le moteur sait lire ;
  - les conventions relevees sur les 41 modeles et maillages de munitions du jeu (2026-12-20) : maillage
    "Wire2UVMesh", deux flux de sommets (8 octets : position R16G16B16_SNORM + "WireRadius" R16_SNORM a 1 ; 20 octets :
    UV0 et UV1 R16G16_SNORM, normale et tangente R32_UNIT_VEC_AS_FLOAT, couleur R32_R8G8B8A8_UNORM_AS_FLOAT constante),
    indices u16, materiau "GeneralR2" a 17 textures (couleur, normales, matiere, puis les textures neutres du moteur
    textures/dummies/...), meme reglage GeneralR2Constants que les cartouches du jeu ;
  - le repere des cartouches .243 du jeu : axe Z, culot en z = +1,64 mm, pointe vers -Z, metres ;
  - les valeurs de matiere (texture _mpm) mesurees sur l'atlas des munitions pour le laiton, le cuivre et le plomb.
Tout le reste est fait ici : profil (cotes SAAMI de l'etui, forme de la balle), geometrie, normales, UV, peinture des
textures, compression BC1.

Conventions verifiees sur les maillages du jeu :
  - triangles dans le sens direct vu de l'exterieur (produit vectoriel des aretes = normale du sommet, 1084 / 1084) ;
  - tangente = dP/du, et dP/dv = tangente x normale (determinant des UV negatif sur tous les triangles) ;
  - normale et tangente : 3 octets c = arrondi((x + 1) * 127), ranges dans un flottant c0 / 256 + c1 + 256 c2 (la
    normale (0, 0, 1) du culot du jeu s'ecrit (127, 127, 254)) ;
  - positions et UV0 : SNORM 16 bits multiplies par le "PackingData" (max des valeurs absolues) ; UV1 a 0 ;
  - TextureDensities : racine de (aire UV / aire 3D), puis 65536 pour les jeux d'UV inutilises.

Textures : 1024 x 512, BC1 (DXGI 71), 11 niveaux tous dans le .ddsc (pas de .hmddsc : comme les icones et les textures
neutres du moteur), groupe 8 (armes, equipement), drapeau 0x8 pour la couleur. Disposition :
  - bande du haut (v 0 a 0,5) : surface de revolution exterieure, u = abscisse le long du profil (culot -> pointe),
    v = tour (sens indirect, d'ou dP/dv = tangente x normale) ; la douille vide reutilise la meme bande ;
  - carre en bas a gauche : culot de la cartouche (amorce intacte, marquage), projection plane ;
  - carre suivant : culot de la douille tiree (amorce frappee) ;
  - bande en bas a droite : interieur de la douille vide (col, epaule, fond), noirci par la poudre.

Controle (verifier) : chaque fichier est relu par DECA (deca.ff_adf, deca.ff_adf_amf, deca.ff_avtx) ; le maillage
relu doit redonner les sommets voulus (ecart de quantification), le modele ses chemins, les textures leurs niveaux.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\cartouche.py D:\\dev\\work\\hp --sortie cotw\\mods\\modeles\\corelokt_243
    python cotw\\cartouche.py --gabarits D:\\dev\\audits\\modeles_munitions --sortie DOSSIER --apercu apercu.png
Les gabarits (schema) sont lus dans le projet DECA, ou dans un dossier au format dropzone qui contient
models/hp_ammunition/ammo_bullet_243_soft.modelc et .meshc.
"""
import argparse
import math
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import amf_ecriture as AW  # noqa: E402

GABARIT_MODELE = 'models/hp_ammunition/ammo_bullet_243_soft.modelc'
GABARIT_MAILLAGE = 'models/hp_ammunition/ammo_bullet_243_soft.meshc'
DOSSIER = 'models/hp_ammunition/cotwed'

Z_CULOT_MM = 1.64            # culot des cartouches .243 du jeu (ammo_bullet_243_soft et _empty) : z = +1,64 mm
SEGMENTS = 32                # facettes autour de l'axe
ANGLE_ARETE = 30.0           # degres : au-dela, arete vive (normales separees)
COULEUR_SOMMET = 262143.984375   # couleur constante des sommets des cartouches du jeu (flottant 0x487fffff)
TYPE_MAILLAGE = 'Wire2UVMesh'
RENDU = 'GeneralR2'
MEMORY_TAG = 8
DUMMIES = ['textures/dummies/dummy_mpm.ddsc', 'textures/dummies/dummy_white.ddsc',
           'textures/dummies/dummy_grey_alpha_dif.ddsc', 'textures/dummies/dummy_nrm.ddsc',
           'textures/dummies/dummy_white.ddsc', 'textures/dummies/dummy_grey_alpha_dif.ddsc',
           'textures/dummies/dummy_nrm.ddsc', 'textures/dummies/dummy_mpm.ddsc',
           'textures/dummies/dummy_grey_alpha_dif.ddsc', 'textures/dummies/dummy_white.ddsc',
           'textures/dummies/dummy_nrm.ddsc', 'textures/dummies/dummy_grey_alpha_dif.ddsc',
           'textures/dummies/dummy_nrm.ddsc', 'textures/dummies/dummy_mpm.ddsc']   # emplacements 4 a 17 de GeneralR2

TEX_L, TEX_H = 1024, 512
BC1_UNORM = 71
AVTX_GROUPE = 8              # armes, equipement, munitions
AVTX_COULEUR = 0x8

# zones UV (u0, v0, u1, v1), en fraction de la texture
ZONE_EXTERIEUR = (0.0, 0.0, 1.0, 0.5)
ZONE_CULOT = (0.0, 0.5, 0.25, 1.0)
ZONE_CULOT_TIRE = (0.25, 0.5, 0.5, 1.0)
ZONE_INTERIEUR = (0.5, 0.5, 1.0, 0.75)

# matieres : couleur (sRGB), matiere _mpm (mesures sur l'atlas des munitions du jeu, aux UV de la .243)
LAITON = ((150, 142, 106), (220, 135, 239))
CUIVRE = ((162, 122, 95), (240, 131, 239))
PLOMB = ((100, 96, 97), (253, 157, 185))
NICKEL = ((168, 166, 158), (232, 122, 239))     # amorce
SUIE = ((52, 46, 38), (190, 200, 239))          # interieur noirci


class ECartouche(Exception):
    pass


# ---------------------------------------------------------------------------
# Cotes (mm) : etui .243 Winchester (SAAMI) et balle Core-Lokt PSP 100 gr
# ---------------------------------------------------------------------------

@dataclass
class Etui:
    rayon_bourrelet: float = 6.005       # 0,473" / 2
    epaisseur_bourrelet: float = 1.37    # 0,054"
    chanfrein_culot: float = 0.25
    rayon_gorge: float = 4.95            # gorge d'extraction, 0,390" / 2
    gorge_debut: float = 1.45
    gorge_fin: float = 2.25
    angle_biseau: float = 35.0           # remontee de la gorge vers le corps
    rayon_corps: float = 5.981           # 0,4709" / 2
    epaule: float = 39.62                # 1,5598" : distance culot -> epaule
    rayon_epaule: float = 5.765          # 0,4539" / 2
    angle_epaule: float = 20.0
    rayon_collet: float = 3.505          # 0,276" / 2
    longueur: float = 51.94              # 2,045"
    paroi: float = 0.36                  # epaisseur au collet
    rayon_amorce: float = 2.67           # 0,210" / 2

    @property
    def collet(self) -> float:
        return self.epaule + (self.rayon_epaule - self.rayon_collet) / math.tan(math.radians(self.angle_epaule))


@dataclass
class Balle:
    rayon: float = 3.0861                # 0,243" / 2
    longueur_totale: float = 67.31       # cartouche : 2,650" (Core-Lokt 100 gr)
    ogive_debut: float = 54.40           # distance culot -> debut de l'ogive
    cannelure: Tuple[float, float] = (52.02, 52.78)
    profondeur_cannelure: float = 0.06
    rayon_chemise: float = 1.47          # bord de la chemise : au-dela, plomb apparent (pointe molle)
    retrait_plomb: float = 0.08
    rayon_meplat: float = 0.62
    pointe_virtuelle: float = 0.60       # l'ogive tangente atteindrait l'axe 0,6 mm apres la pointe arrondie


# ---------------------------------------------------------------------------
# Profil : points (d = distance au culot, r = rayon), aretes vives, zones UV
# ---------------------------------------------------------------------------

@dataclass
class Point:
    d: float
    r: float
    vive: bool = False       # arete vive : normales separees de part et d'autre
    zone: str = 'ext'        # zone UV du segment qui ARRIVE a ce point
    axe: bool = False        # point sur l'axe (pointe, fond) : normale axiale


def _ogive(b: Balle):
    """Ogive tangente : centre et rayon de l'arc qui part du corps de la balle et atteint l'axe a la pointe virtuelle."""
    L = b.longueur_totale + b.pointe_virtuelle - b.ogive_debut
    R = (L * L + b.rayon * b.rayon) / (2 * b.rayon)
    return L, R


def _rayon_ogive(b: Balle, d: float) -> float:
    L, R = _ogive(b)
    x = d - b.ogive_debut
    return (b.rayon - R) + math.sqrt(max(R * R - x * x, 0.0))


def _d_ogive(b: Balle, r: float) -> float:
    """Distance au culot ou l'ogive a le rayon r."""
    L, R = _ogive(b)
    y = r - (b.rayon - R)
    return b.ogive_debut + math.sqrt(max(R * R - y * y, 0.0))


def profil_etui(e: Etui) -> List[Point]:
    """Exterieur de l'etui, du bord du culot jusqu'au chanfrein de la bouche (commun a la cartouche et a la douille)."""
    biseau_fin = e.gorge_fin + (e.rayon_corps - e.rayon_gorge) / math.tan(math.radians(e.angle_biseau))
    pts = [
        Point(0.0, e.rayon_bourrelet - e.chanfrein_culot, vive=True),
        Point(e.chanfrein_culot, e.rayon_bourrelet, vive=True),
        Point(e.epaisseur_bourrelet - 0.22, e.rayon_bourrelet, vive=True),
        Point(e.epaisseur_bourrelet, e.rayon_bourrelet - 0.40, vive=True),
        Point(e.gorge_debut, e.rayon_gorge, vive=True),
        Point(e.gorge_fin, e.rayon_gorge, vive=True),
        Point(biseau_fin, e.rayon_corps, vive=True),
    ]
    # corps legerement conique, puis epaule a 20 degres et collet (raccords arrondis : un point intermediaire)
    def corps(d):
        return e.rayon_corps + (e.rayon_epaule - e.rayon_corps) * (d - biseau_fin) / (e.epaule - biseau_fin)
    for d in np.linspace(biseau_fin, e.epaule - 0.5, 6)[1:]:
        pts.append(Point(float(d), corps(float(d))))
    ta = math.tan(math.radians(e.angle_epaule))
    pts.append(Point(e.epaule - 0.12, corps(e.epaule - 0.12) - 0.012))
    pts.append(Point(e.epaule + 0.30, e.rayon_epaule - 0.30 * ta))
    pts.append(Point((e.epaule + e.collet) / 2, (e.rayon_epaule + e.rayon_collet) / 2))
    pts.append(Point(e.collet - 0.30, e.rayon_collet + 0.30 * ta))
    pts.append(Point(e.collet + 0.25, e.rayon_collet))
    for d in np.linspace(e.collet + 0.25, e.longueur - 0.10, 4)[1:]:
        pts.append(Point(float(d), e.rayon_collet))
    pts[-1].vive = True
    pts.append(Point(e.longueur, e.rayon_collet - 0.10, vive=True))       # chanfrein exterieur de la bouche
    return pts


def profil_cartouche(e: Etui, b: Balle) -> List[Point]:
    pts = profil_etui(e)
    c0, c1 = b.cannelure
    rc = b.rayon - b.profondeur_cannelure
    pts += [
        Point(e.longueur, b.rayon, vive=True),                             # bord de la bouche, contre la balle
        Point(c0, rc, vive=True), Point(c1, rc, vive=True), Point(c1 + 0.08, b.rayon, vive=True),
    ]
    for d in np.linspace(c1 + 0.08, b.ogive_debut, 3)[1:]:
        pts.append(Point(float(d), b.rayon))
    d_chemise = _d_ogive(b, b.rayon_chemise)
    for d in np.linspace(b.ogive_debut, d_chemise, 13)[1:]:
        pts.append(Point(float(d), _rayon_ogive(b, float(d))))
    pts[-1].vive = True
    # plomb : un peu en retrait de la chemise, suit l'ogive jusqu'au meplat, puis nez arrondi
    pts.append(Point(d_chemise + 0.03, b.rayon_chemise - b.retrait_plomb, vive=True))
    d_meplat = _d_ogive(b, b.rayon_meplat + b.retrait_plomb)
    for d in np.linspace(d_chemise + 0.03, d_meplat, 5)[1:]:
        pts.append(Point(float(d), _rayon_ogive(b, float(d)) - b.retrait_plomb))
    reste = b.longueur_totale - d_meplat
    for a in (0.35, 0.62, 0.85):
        t = math.radians(90 * a)
        pts.append(Point(d_meplat + reste * math.sin(t), (b.rayon_meplat) * math.cos(t)))
    pts.append(Point(b.longueur_totale, 0.0, axe=True))
    return pts


def profil_douille(e: Etui) -> List[Point]:
    """Douille tiree : exterieur, bouche, puis interieur (zone 'int') jusqu'a un fond noir sous l'epaule."""
    pts = profil_etui(e)
    ri = e.rayon_collet - e.paroi + 0.02         # collet un peu dilate par le tir
    rb = e.rayon_epaule - e.paroi - 0.05
    pts += [
        Point(e.longueur, ri, vive=True),
        Point(e.longueur - 0.6, ri, zone='int'),
        Point(e.collet - 0.2, ri, zone='int'),
        Point(e.epaule + 0.3, rb - 0.1, zone='int'),
        Point(e.epaule - 1.2, rb, vive=True, zone='int'),
        Point(e.epaule - 1.2, rb * 0.5, zone='int'),
        Point(e.epaule - 1.2, 0.0, axe=True, zone='int'),
    ]
    return pts


# ---------------------------------------------------------------------------
# Revolution : sommets (position, normale, tangente, UV) et triangles
# ---------------------------------------------------------------------------

@dataclass
class Maillage:
    pos: np.ndarray          # (n, 3) metres
    nrm: np.ndarray          # (n, 3)
    tan: np.ndarray          # (n, 3)
    uv: np.ndarray           # (n, 2)
    tri: np.ndarray          # (m, 3) int
    abscisse: float = 0.0    # longueur du profil exterieur (mm), pour la peinture
    longueur_ext: float = 0.0


def _abscisses(pts: Sequence[Point]) -> np.ndarray:
    s = [0.0]
    for a, b in zip(pts, pts[1:]):
        s.append(s[-1] + math.hypot(b.d - a.d, b.r - a.r))
    return np.array(s)


def _zone_uv(zone, s, s0, s1, theta):
    u0, v0, u1, v1 = zone
    u = u0 + (s - s0) / (s1 - s0) * (u1 - u0)
    v = v0 + (1.0 - theta / (2 * math.pi)) * (v1 - v0)
    return u, v


def reviens(pts: Sequence[Point], longueur_ref: float, culot_zone=None, culot_rayon: float = 0.0,
            segments: int = SEGMENTS) -> Maillage:
    """Surface de revolution du profil ``pts`` (+ disque plan du culot si ``culot_zone``). ``longueur_ref`` : abscisse
    qui correspond a toute la largeur de la zone exterieure (la meme pour la cartouche et la douille : meme texture)."""
    s = _abscisses(pts)
    zones = [p.zone for p in pts]
    # abscisses de chaque zone
    rng: Dict[str, Tuple[float, float]] = {'ext': (0.0, longueur_ref)}
    if 'int' in zones:
        k0 = zones.index('int') - 1
        rng['int'] = (s[k0], s[-1])
    rect = {'ext': ZONE_EXTERIEUR, 'int': ZONE_INTERIEUR}

    def seg_normal(i):
        """Normale sortante du segment i -> i + 1, composantes (radiale, z) : le profil avance de (dr, dz) = (dr, -dd),
        la normale sortante est (-dz, dr) = (dd, dr) (exterieur, face de la bouche vers -Z, interieur vers l'axe)."""
        a, b = pts[i], pts[i + 1]
        dd, dr = b.d - a.d, b.r - a.r
        return np.array([dd, dr]) / max(math.hypot(dd, dr), 1e-12)

    def seg_dir(i):
        """Direction du segment i -> i + 1 (radiale, z), z = -d : c'est la tangente dP/du (u croit avec l'abscisse)."""
        a, b = pts[i], pts[i + 1]
        dd, dr = b.d - a.d, b.r - a.r
        return np.array([dr, -dd]) / max(math.hypot(dd, dr), 1e-12)

    def unit(v):
        return v / max(np.linalg.norm(v), 1e-12)

    rings = []        # (point, normale (radiale, z), tangente (radiale, z), zone du segment servi)
    for i, p in enumerate(pts):
        before = i - 1 if i > 0 else None
        after = i if i < len(pts) - 1 else None
        nb = seg_normal(before) if before is not None else None
        na = seg_normal(after) if after is not None else None
        zb = pts[i].zone if before is not None else None
        za = pts[i + 1].zone if after is not None else None
        split = (before is not None and after is not None and
                 (p.vive or zb != za or math.degrees(math.acos(np.clip(np.dot(nb, na), -1, 1))) > ANGLE_ARETE))
        if split:
            rings.append((i, nb, seg_dir(before), zb))
            rings.append((i, na, seg_dir(after), za))
        else:
            n = unit(sum(x for x in (nb, na) if x is not None))
            dv = unit(sum(seg_dir(k) for k in (before, after) if k is not None))
            rings.append((i, n, dv, zb if zb is not None else za))

    th = np.linspace(0.0, 2 * math.pi, segments + 1)
    cos, sin = np.cos(th), np.sin(th)
    P, N, T, UV = [], [], [], []
    ring_start = []
    for (i, n, dv, zone) in rings:
        p = pts[i]
        ring_start.append(len(P))
        nr, nz = float(n[0]), float(n[1])
        tr, tz = float(dv[0]), float(dv[1])
        if p.axe:
            nr, nz = 0.0, (1.0 if nz > 0 else -1.0)
        z = (Z_CULOT_MM - p.d) / 1000.0
        s0, s1 = rng[zone]
        for k in range(segments + 1):
            P.append((p.r * cos[k] / 1000.0, p.r * sin[k] / 1000.0, z))
            N.append((nr * cos[k], nr * sin[k], nz))
            T.append((tr * cos[k], tr * sin[k], tz))
            UV.append(_zone_uv(rect[zone], s[i], s0, s1, th[k]))
    tris = []
    # un segment relie le dernier anneau du point i au premier anneau du point i + 1
    last_ring_of = {}
    first_ring_of = {}
    for j, (i, *_rest) in enumerate(rings):
        last_ring_of[i] = j
        first_ring_of.setdefault(i, j)
    for i in range(len(pts) - 1):
        a = ring_start[last_ring_of[i]]
        b = ring_start[first_ring_of[i + 1]]
        for k in range(segments):
            q = (a + k, a + k + 1, b + k + 1, b + k)
            for t in ((q[0], q[1], q[2]), (q[0], q[2], q[3])):
                tris.append(t)
    P, N, T, UV = (np.array(x, dtype=np.float64) for x in (P, N, T, UV))
    tris = np.array(tris, dtype=np.int64)
    if culot_zone is not None:
        P, N, T, UV, tris = _ajoute_culot(P, N, T, UV, tris, culot_zone, culot_rayon, segments)
    tris = _oriente(P, N, tris)
    return Maillage(P, N, T, UV, tris, s[-1], longueur_ref)


def _ajoute_culot(P, N, T, UV, tris, zone, rayon, segments):
    """Disque plan du culot (normale +Z, tangente +X : u croit avec x, v decroit avec y)."""
    u0, v0, u1, v1 = zone
    uc, vc = (u0 + u1) / 2, (v0 + v1) / 2
    ru, rv = (u1 - u0) / 2 * 0.96, (v1 - v0) / 2 * 0.96
    z = Z_CULOT_MM / 1000.0
    th = np.linspace(0.0, 2 * math.pi, segments + 1)
    base = len(P)
    rings = [0.0, rayon * 0.47, rayon * 0.80, rayon]
    newP, newUV = [], []
    for k, r in enumerate(rings):
        for t in (th if r > 0 else th[:1]):
            x, y = r * math.cos(t), r * math.sin(t)
            newP.append((x / 1000.0, y / 1000.0, z))
            newUV.append((uc + x / rayon * ru, vc - y / rayon * rv))
    n = len(newP)
    P = np.vstack([P, newP])
    N = np.vstack([N, np.tile([0.0, 0.0, 1.0], (n, 1))])
    T = np.vstack([T, np.tile([1.0, 0.0, 0.0], (n, 1))])
    UV = np.vstack([UV, newUV])
    new = []
    c = base
    first = base + 1
    for k in range(segments):
        new.append((c, first + k, first + k + 1))
    for ring in range(1, len(rings) - 1):
        a = base + 1 + (ring - 1) * (segments + 1)
        b = a + segments + 1
        for k in range(segments):
            new.append((a + k, b + k, b + k + 1))
            new.append((a + k, b + k + 1, a + k + 1))
    return P, N, T, UV, np.vstack([tris, np.array(new, dtype=np.int64)])


def _oriente(P, N, tris):
    """Triangles degeneres retires ; chaque triangle dans le sens direct autour de la normale de ses sommets."""
    a, b, c = P[tris[:, 0]], P[tris[:, 1]], P[tris[:, 2]]
    fn = np.cross(b - a, c - a)
    area = np.linalg.norm(fn, axis=1)
    keep = area > 1e-14
    tris, fn = tris[keep], fn[keep]
    vn = N[tris].sum(axis=1)
    flip = (fn * vn).sum(axis=1) < 0
    tris[flip] = tris[flip][:, [0, 2, 1]]
    return tris


def finaliser(m: Maillage) -> Maillage:
    """Normales unitaires ; tangentes orthogonalisees (Gram-Schmidt) ; controle des conventions du jeu."""
    n = m.nrm / np.linalg.norm(m.nrm, axis=1, keepdims=True)
    t = m.tan - n * (m.tan * n).sum(axis=1, keepdims=True)
    bad = np.linalg.norm(t, axis=1) < 1e-6
    if bad.any():     # pointe : tangente quelconque perpendiculaire
        alt = np.cross(n[bad], np.array([0.0, 1.0, 0.0]))
        t[bad] = alt
    t = t / np.linalg.norm(t, axis=1, keepdims=True)
    out = Maillage(m.pos, n, t, m.uv, m.tri, m.abscisse, m.longueur_ext)
    controler_conventions(out)
    return out


def controler_conventions(m: Maillage):
    """Sens des triangles et des UV comme dans le jeu (voir l'en-tete) ; leve ECartouche sinon."""
    tri = m.tri
    p0, p1, p2 = m.pos[tri[:, 0]], m.pos[tri[:, 1]], m.pos[tri[:, 2]]
    fn = np.cross(p1 - p0, p2 - p0)
    if ((fn * m.nrm[tri].sum(axis=1)).sum(axis=1) <= 0).any():
        raise ECartouche('triangle a l\'envers')
    d1, d2 = m.uv[tri[:, 1]] - m.uv[tri[:, 0]], m.uv[tri[:, 2]] - m.uv[tri[:, 0]]
    det = d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]
    if (det >= 0).any():
        raise ECartouche('{} triangle(s) avec des UV dans le mauvais sens (determinant >= 0)'.format(int((det >= 0).sum())))
    e1, e2 = p1 - p0, p2 - p0
    r = 1.0 / det
    dpdu = (e1 * d2[:, 1:2] - e2 * d1[:, 1:2]) * r[:, None]
    tm = m.tan[tri].mean(axis=1)
    cos = (dpdu * tm).sum(axis=1) / (np.linalg.norm(dpdu, axis=1) * np.linalg.norm(tm, axis=1) + 1e-30)
    if np.median(cos) < 0.95:
        raise ECartouche('tangentes non alignees sur dP/du (mediane {:.3f})'.format(float(np.median(cos))))


# ---------------------------------------------------------------------------
# Flux de sommets, valeurs AMF
# ---------------------------------------------------------------------------

def _vec_float(v: np.ndarray) -> np.ndarray:
    c = np.clip(np.rint((v + 1.0) * 127.0), 0, 254)
    return (c[:, 0] / 256.0 + c[:, 1] + 256.0 * c[:, 2]).astype(np.float32)


def _snorm(v: np.ndarray, scale) -> np.ndarray:
    return np.clip(np.rint(v / scale * 32767.0), -32767, 32767).astype('<i2')


@dataclass
class Tampons:
    sommets: bytes
    indices: bytes
    n_sommets: int
    n_indices: int
    echelle_pos: float
    echelle_uv: Tuple[float, float]
    boite: Tuple[List[float], List[float]]
    densite: float


def tampons(m: Maillage) -> Tampons:
    n = len(m.pos)
    if n >= 65536:
        raise ECartouche('{} sommets : indices 16 bits impossibles'.format(n))
    sp = float(np.abs(m.pos).max())
    su = float(np.abs(m.uv[:, 0]).max())
    sv = float(np.abs(m.uv[:, 1]).max())
    s0 = np.zeros((n, 4), dtype='<i2')
    s0[:, 0:3] = _snorm(m.pos, sp)
    s0[:, 3] = 32767
    s1 = np.zeros(n, dtype=[('u', '<i2'), ('v', '<i2'), ('u1', '<i2'), ('v1', '<i2'), ('n', '<f4'), ('t', '<f4'),
                            ('c', '<f4')])
    s1['u'] = _snorm(m.uv[:, 0], su)
    s1['v'] = _snorm(m.uv[:, 1], sv)
    s1['n'] = _vec_float(m.nrm)
    s1['t'] = _vec_float(m.tan)
    s1['c'] = COULEUR_SOMMET
    q = s0[:, 0:3].astype(np.float64) / 32767.0 * sp
    q = q.astype(np.float32).astype(np.float64)
    boite = ([float(x) for x in q.min(axis=0).astype(np.float32)], [float(x) for x in q.max(axis=0).astype(np.float32)])
    tri = m.tri
    a, b, c = m.pos[tri[:, 0]], m.pos[tri[:, 1]], m.pos[tri[:, 2]]
    aire3 = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1).sum()
    ua, ub, uc = m.uv[tri[:, 0]], m.uv[tri[:, 1]], m.uv[tri[:, 2]]
    aireuv = 0.5 * np.abs((ub - ua)[:, 0] * (uc - ua)[:, 1] - (ub - ua)[:, 1] * (uc - ua)[:, 0]).sum()
    return Tampons(s0.tobytes() + s1.tobytes(), tri.astype('<u2').tobytes(), n, tri.size, sp, (su, sv), boite,
                   float(np.float32(math.sqrt(aireuv / aire3))))


def _packing(a: float, b: float) -> List[int]:
    return list(struct.pack('<ff', a, b))


def _attribut(usage: int, fmt: int, flux: int, decalage: int, pas: int, packing) -> dict:
    return {'Usage': usage, 'Format': fmt, 'StreamIndex': flux, 'StreamOffset': decalage, 'StreamStride': pas,
            'PackingData': packing}


def _enum(types: dict, type_name: bytes, value: bytes) -> int:
    for td in types.values():
        if td.name == type_name:
            for k, mb in enumerate(td.members):
                if mb.name == value:
                    return mb.value
    raise ECartouche('valeur {} absente de l\'enumeration {}'.format(value, type_name))


def valeurs_maillage(types: dict, chemin: str, materiau: str, t: Tampons) -> List[Tuple[str, int, object]]:
    """Instances "header" (AmfMeshHeader) et "buffers" (AmfMeshBuffers) d'un maillage a un seul sous-maillage."""
    U = lambda v: _enum(types, b'AmfUsage', v)       # noqa: E731
    F = lambda v: _enum(types, b'AmfFormat', v)      # noqa: E731
    boite = {'Min': list(t.boite[0]), 'Max': list(t.boite[1])}
    zero = _packing(0.0, 0.0)
    attributs = [
        _attribut(U(b'AmfUsage_Position'), F(b'AmfFormat_R16G16B16_SNORM'), 0, 0, 8, _packing(t.echelle_pos, t.echelle_pos)),
        _attribut(U(b'AmfUsage_WireRadius'), F(b'AmfFormat_R16_SNORM'), 0, 6, 8, zero),
        _attribut(U(b'AmfUsage_TextureCoordinate'), F(b'AmfFormat_R16G16_SNORM'), 1, 0, 20, _packing(*t.echelle_uv)),
        _attribut(U(b'AmfUsage_TextureCoordinate'), F(b'AmfFormat_R16G16_SNORM'), 1, 4, 20, _packing(1.0, 1.0)),
        _attribut(U(b'AmfUsage_Normal'), F(b'AmfFormat_R32_UNIT_VEC_AS_FLOAT'), 1, 8, 20, zero),
        _attribut(U(b'AmfUsage_Tangent'), F(b'AmfFormat_R32_UNIT_VEC_AS_FLOAT'), 1, 12, 20, zero),
        _attribut(U(b'AmfUsage_Color'), F(b'AmfFormat_R32_R8G8B8A8_UNORM_AS_FLOAT'), 1, 16, 20, zero),
    ]
    mesh = {
        'MeshTypeId': TYPE_MAILLAGE, 'IndexCount': t.n_indices, 'VertexCount': t.n_sommets,
        'IndexBufferIndex': 0, 'IndexBufferStride': 2, 'IndexBufferOffset': 0,
        'VertexBufferIndices': b'\x00\x00', 'VertexStreamStrides': bytes([8, 20]),
        'VertexStreamOffsets': [0, 8 * t.n_sommets],
        'TextureDensities': [t.densite, 65536.0, 65536.0],
        'MeshProperties': AW.Differee(0x15eec9de, {'PristineIndexCount': 0, 'IsDestructionMesh': 0, 'IsSkinnedMesh': 0}),
        'BoneIndexLookup': [0],
        'SubMeshes': [{'SubMeshId': materiau, 'IndexCount': t.n_indices, 'IndexStreamOffset': 0,
                       'BoundingBox': dict(boite)}],
        'StreamAttributes': attributs,
    }
    header = {'BoundingBox': dict(boite), 'MemoryTag': MEMORY_TAG,
              'LodGroups': [{'LODIndex': 0, 'Meshes': [mesh]}],
              'HighLodPath': 'intermediate/' + chemin.replace('.meshc', '.hrmeshc')}
    buffers = {'MemoryTag': MEMORY_TAG, 'IndexBuffers': [{'Data': t.indices}], 'VertexBuffers': [{'Data': t.sommets}]}
    return [('header', 0x6f841426, header), ('buffers', 0xe6834477, buffers)]


def constantes_general_r2() -> dict:
    """Reglage GeneralR2Constants des cartouches du jeu (atlas des munitions) : reflets ("UseGlint") et deuxieme jeu
    d'UV declares, aucun detail, aucune transparence."""
    v = {'DepthBias': 0.0, 'DetailRepeatU': 1.0, 'DetailRepeatV': 1.0, 'TerrainColorFactor': 0.0,
         'TerrainTopProjection': 0.0, 'BlendMaskContrast1': 1.0, 'BlendMaskContrast2': 1.0,
         'CavityDetailInfluence': 1.0, 'RoughnessDetailInfluence': 1.0, 'TransmissionDetailInfluence': 1.0,
         'MetallicDetailInfluence': 1.0, 'AlbedoDetailInfluence': 1.0, 'NormalDetailInfluence': 1.0,
         'WindConstantScale': 1.0, 'WindStrengthMultiplier': 1.0, 'BaseWindStrength': 0.0, 'WaveSizeMultiplier': 1.5,
         'MinRotationAngle': 0.5, 'MaxRotationAngle': 1.5, 'MinWindUpStrength': 0.25, 'MaxWindUpStrength': 1.5,
         'FrequencyMultiplier': 1.0}
    bits = ['ObjectSpaceNormal', 'UseEmissive', 'DoubleSided', 'DecalBlend', 'AlphaTest', 'DetailUV2',
            'UseAlbedoDetail', 'UseAlbedoDetailAlpha', 'AlbedoDetailAlphaGloss', 'UseNormalDetail',
            'UsePropertiesDetail', 'UseTint', 'TintUV2', 'UseTextureBlend1', 'AnimateTexture', 'UseVertexAnimations',
            'Fur', 'UseTextureBlend2', 'UISurface', 'UseGlint', 'UseEmissiveTimeOfDayLightModulation', 'DisableSnow',
            'UV1', 'UV2', 'EnableUVOverrides']
    v.update({b: 0 for b in bits})
    v['UseGlint'] = 1
    v['UV2'] = 1
    v.update({'tileU0': 1.0, 'tileV0': 1.0, 'tileU1': 1.0, 'tileV1': 1.0, 'tileU2': 1.0, 'tileV2': 1.0,
              'OffsetU0': 0.0, 'OffsetV0': 0.0, 'OffsetU1': 0.0, 'OffsetV1': 0.0, 'OffsetU2': 0.0, 'OffsetV2': 0.0})
    return v


def valeurs_modele(maillage: str, materiau: str, textures: Sequence[str]) -> List[Tuple[str, int, object]]:
    model = {'Mesh': maillage, 'LodSlots': b'\x00\x00', 'MemoryTag': MEMORY_TAG, 'LodFactor': 1.0,
             'Materials': [{'Name': materiau, 'RenderBlockId': RENDU,
                            'Attributes': AW.Differee(0x9ff63dfa, constantes_general_r2()),
                            'Textures': list(textures) + DUMMIES}]}
    return [('instance', 0xf7c20a69, model)]


# ---------------------------------------------------------------------------
# Textures : peinture (numpy), niveaux, BC1, en-tete AVTX
# ---------------------------------------------------------------------------

def _bruit(h: int, w: int, echelles: Sequence[Tuple[int, int, float]], graine: int) -> np.ndarray:
    """Bruit lisse : somme de grilles aleatoires agrandies (bilineaire), repetable en x (tour complet)."""
    from PIL import Image
    rng = np.random.default_rng(graine)
    out = np.zeros((h, w), dtype=np.float64)
    for gy, gx, amp in echelles:
        g = rng.standard_normal((gy, gx)).astype(np.float32)
        img = Image.fromarray(g, mode='F').resize((w, h), Image.BILINEAR)
        out += amp * np.asarray(img, dtype=np.float64)
    return out


def _texte(lignes: Sequence[Tuple[str, float, float, float]], taille: int) -> np.ndarray:
    """Masque (0..1) de textes centres : (texte, x, y en fraction, hauteur en fraction)."""
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new('L', (taille, taille), 0)
    draw = ImageDraw.Draw(img)
    for text, x, y, hauteur in lignes:
        px = max(8, int(hauteur * taille))
        font = None
        for name in ('DejaVuSans-Bold.ttf', 'arialbd.ttf', 'LiberationSans-Bold.ttf', 'FreeSansBold.ttf'):
            try:
                font = ImageFont.truetype(name, px)
                break
            except OSError:
                continue
        if font is None:
            font = ImageFont.load_default(size=px)
        draw.text((x * taille, y * taille), text, fill=255, font=font, anchor='mm')
    return np.asarray(img, dtype=np.float64) / 255.0


@dataclass
class Peinture:
    couleur: np.ndarray      # (H, W, 3) 0..255
    hauteur: np.ndarray      # (H, W) relief (mm) pour la carte de normales
    matiere: np.ndarray      # (H, W, 3) 0..255


def peindre(e: Etui, b: Balle, cartouche: Sequence[Point], douille: Sequence[Point]) -> Peinture:
    H, W = TEX_H, TEX_L
    col = np.zeros((H, W, 3))
    mat = np.zeros((H, W, 3))
    hau = np.zeros((H, W))

    def fill(y0, y1, x0, x1, matiere):
        col[y0:y1, x0:x1] = matiere[0]
        mat[y0:y1, x0:x1] = matiere[1]

    # fond : laiton (marges, parties inutilisees)
    fill(0, H, 0, W, LAITON)

    # --- bande exterieure : abscisse -> matiere --------------------------------------------------------------
    s_c = _abscisses(cartouche)
    S = s_c[-1]
    bh = H // 2
    xs = (np.arange(W) + 0.5) / W * S                      # abscisse (mm) de chaque colonne
    ys = (np.arange(bh) + 0.5) / bh                        # fraction du tour
    idx_bouche = next(k for k, p in enumerate(cartouche) if p.d >= e.longueur and p.r <= b.rayon + 1e-6)
    s_bouche = s_c[idx_bouche]
    k_chem = next(k for k, p in enumerate(cartouche) if abs(p.r - b.rayon_chemise) < 1e-6)
    s_plomb = s_c[k_chem]
    d_of_s = np.interp(xs, s_c, [p.d for p in cartouche])
    zone_laiton = xs < s_bouche
    zone_plomb = xs >= s_plomb
    zone_cuivre = ~zone_laiton & ~zone_plomb
    n1 = _bruit(bh, W, [(3, 8, 1.0), (8, 32, 0.5), (24, 96, 0.25)], 1)
    stries = _bruit(bh, W, [(64, 6, 1.0), (128, 12, 0.6)], 2)          # brossage dans le sens de la longueur
    rng = np.random.default_rng(3)
    band = np.zeros((bh, W, 3))
    bmat = np.zeros((bh, W, 3))
    bhau = np.zeros((bh, W))
    for zone, (c, m) in ((zone_laiton, LAITON), (zone_cuivre, CUIVRE), (zone_plomb, PLOMB)):
        band[:, zone] = c
        bmat[:, zone] = m
    # laiton : variations douces, brossage, ternissure plus sombre et verdatre par plaques
    lai = zone_laiton[None, :]
    var = 1.0 + 0.05 * n1 + 0.025 * stries
    tern = np.clip(_bruit(bh, W, [(2, 5, 1.0), (6, 20, 0.6)], 4) - 1.1, 0, None)
    band = np.where(lai[..., None], band * var[..., None] - tern[..., None] * np.array([12, 10, 9]), band)
    bmat[..., 1] = np.where(lai, bmat[..., 1] + 18 * tern + 4 * n1, bmat[..., 1])
    # recuit du collet et de l'epaule (teinte brun-violet des etuis neufs), fondu vers le corps
    d_recuit0 = e.epaule - 4.0
    w_recuit = np.clip((d_of_s - d_recuit0) / 5.0, 0, 1) * (d_of_s < e.longueur)
    w_recuit = w_recuit[None, :] * (0.35 + 0.10 * n1)
    band = np.where(lai[..., None], band * (1 - w_recuit[..., None]) + np.array([118, 98, 92]) * w_recuit[..., None], band)
    # rayures fines (quelques traits courts dans le sens de la longueur)
    for _ in range(70):
        y = rng.integers(0, bh)
        x0 = rng.integers(0, int(W * s_bouche / S))
        L = rng.integers(6, 40)
        band[y, x0:x0 + L] = band[y, x0:x0 + L] * 1.06 + 3
    # gorge d'extraction et bourrelet un peu plus sombres (usinage)
    gorge = (d_of_s > e.epaisseur_bourrelet) & (d_of_s < e.gorge_fin + 0.4)
    band[:, gorge] *= 0.86
    # cuivre de la chemise : leger degrade vers la pointe, cannelure moletee
    cu = zone_cuivre[None, :]
    band = np.where(cu[..., None], band * (1.0 + 0.035 * n1[..., None]), band)
    d_og = np.clip((d_of_s - b.ogive_debut) / (b.longueur_totale - b.ogive_debut), 0, 1)
    band = np.where(cu[..., None], band * (1 - 0.10 * d_og[None, :, None]), band)
    can = (d_of_s >= b.cannelure[0]) & (d_of_s <= b.cannelure[1])
    molette = 0.5 + 0.5 * np.cos(ys * 2 * math.pi * 72)                # 72 dents sur le tour
    band[:, can] = band[:, can] * (0.78 + 0.12 * molette[:, None, None])
    bhau[:, can] = -0.03 * molette[:, None]
    # bord de la chemise : festonne (6 decoupes de la Core-Lokt), plomb plus sombre en dessous
    pl = zone_plomb[None, :]
    nplomb = _bruit(bh, W, [(6, 6, 1.0), (16, 24, 0.6), (40, 80, 0.3)], 5)
    band = np.where(pl[..., None], band * (1.0 + 0.10 * nplomb[..., None]), band)
    bmat[..., 1] = np.where(pl, bmat[..., 1] + 10 * nplomb, bmat[..., 1])
    feston = (0.5 + 0.5 * np.cos(ys * 2 * math.pi * 6)) ** 4
    lim = s_plomb - 0.35 * feston                                       # decoupes qui mordent dans la chemise
    pres = (xs[None, :] >= lim[:, None]) & (xs[None, :] < s_plomb)
    band[pres] = np.array(PLOMB[0]) * 0.92
    bmat[pres] = PLOMB[1]
    bhau[pres] -= 0.04
    # bouche : arete claire
    arete = np.abs(xs - s_bouche) < S / W * 1.5
    band[:, arete] = band[:, arete] * 1.15
    col[0:bh] = band
    mat[0:bh] = bmat
    hau[0:bh] = bhau

    # --- culots : marquage, amorce --------------------------------------------------------------------------
    def culot(x0, tire: bool):
        size = H // 2
        y0 = H // 2
        yy, xx = np.mgrid[0:size, 0:size]
        X = ((xx + 0.5) / size * 2 - 1) / 0.96 * (e.rayon_bourrelet - e.chanfrein_culot)   # mm (zone a 96 %)
        Y = -((yy + 0.5) / size * 2 - 1) / 0.96 * (e.rayon_bourrelet - e.chanfrein_culot)
        R = np.hypot(X, Y)
        c = np.zeros((size, size, 3))
        m = np.zeros((size, size, 3))
        h = np.zeros((size, size))
        c[:] = LAITON[0]
        m[:] = LAITON[1]
        nb = _bruit(size, size, [(4, 4, 1.0), (16, 16, 0.4)], 7 + tire)
        c *= (1.04 + 0.04 * nb)[..., None]                                  # culot plus brillant (usine)
        # cercles d'usinage
        c *= (1.0 + 0.025 * np.sin(R * 2 * math.pi * 3.2))[..., None]
        # marquage "R-P" en haut, "243 WIN" en bas (lettres frappees : creuses et plus sombres)
        mask = _texte([('R-P', 0.5, 0.215, 0.13), ('243 WIN', 0.5, 0.785, 0.12)], size)
        mask = np.clip(mask * 1.4, 0, 1)
        c = c * (1 - 0.38 * mask[..., None])
        m[..., 1] += 25 * mask
        h -= 0.05 * mask
        # amorce : nickel, joint sombre, frappe du percuteur sur la douille tiree
        ra = e.rayon_amorce
        am = R < ra
        c[am] = np.array(NICKEL[0]) * (1.0 + 0.03 * nb[am])[:, None]
        m[am] = NICKEL[1]
        joint = np.abs(R - ra) < 0.09
        c[joint] *= 0.35
        h[joint] -= 0.05
        anneau = np.abs(R - (ra + 0.35)) < 0.05                              # sertissage de l'amorce
        c[anneau] *= 0.8
        if tire:
            frappe = np.exp(-(R / 0.55) ** 2)
            c = c * (1 - 0.45 * frappe[..., None])
            h -= 0.12 * frappe
            c[am] = c[am] * 0.93
        col[y0:y0 + size, x0:x0 + size] = c
        mat[y0:y0 + size, x0:x0 + size] = m
        hau[y0:y0 + size, x0:x0 + size] = h

    culot(int(ZONE_CULOT[0] * W), False)
    culot(int(ZONE_CULOT_TIRE[0] * W), True)

    # --- interieur de la douille : laiton assombri vers le fond, suie ------------------------------------------
    u0, v0, u1, v1 = ZONE_INTERIEUR
    x0, x1, y0, y1 = int(u0 * W), int(u1 * W), int(v0 * H), int(v1 * H)
    t = np.linspace(0, 1, x1 - x0)[None, :]                                  # 0 bouche -> 1 fond
    ni = _bruit(y1 - y0, x1 - x0, [(4, 8, 1.0), (12, 32, 0.5)], 8)
    w = np.clip(0.35 + 0.9 * t + 0.1 * ni, 0, 1)
    c = np.array(LAITON[0]) * (1 - w[..., None]) + np.array(SUIE[0]) * w[..., None]
    m = np.array(LAITON[1]) * (1 - w[..., None]) + np.array(SUIE[1]) * w[..., None]
    col[y0:y1, x0:x1] = c
    mat[y0:y1, x0:x1] = m
    return Peinture(np.clip(col, 0, 255), hau, np.clip(mat, 0, 255))


def carte_normales(h: np.ndarray, mm_par_texel: float) -> np.ndarray:
    """Relief (mm) -> normales en espace tangent (x selon u, y selon -v : convention du maillage ou la bitangente
    vaut normale x tangente = -dP/dv), codees (x + 1) * 127,5."""
    gx = (np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)) / (2 * mm_par_texel)
    gy = (np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)) / (2 * mm_par_texel)
    n = np.stack([-gx, gy, np.ones_like(h)], axis=-1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return np.clip(np.rint((n + 1.0) * 127.5), 0, 255)


def niveaux(img: np.ndarray, normales: bool = False) -> List[np.ndarray]:
    """Reductions par moyenne 2x2 jusqu'a 1x1 ; normales renormalisees a chaque niveau."""
    out = [img.astype(np.float64)]
    cur = out[0]
    while cur.shape[0] > 1 or cur.shape[1] > 1:
        h, w = cur.shape[:2]
        h2, w2 = max(1, h // 2), max(1, w // 2)
        c = cur[:h2 * 2 if h > 1 else 1, :w2 * 2 if w > 1 else 1]
        c = c.reshape(h2, 2 if h > 1 else 1, w2, 2 if w > 1 else 1, -1).mean(axis=(1, 3))
        if normales:
            v = c / 127.5 - 1.0
            v /= np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-6)
            c = (v + 1.0) * 127.5
        out.append(c)
        cur = c
    return [np.clip(np.rint(x), 0, 255).astype(np.uint8) for x in out]


def encoder_bc1(rgb: np.ndarray) -> bytes:
    import icone as I
    rgba = np.concatenate([rgb[..., :3], np.full(rgb.shape[:2] + (1,), 255, np.uint8)], axis=2)
    blocs = I._blocs(rgba)
    nby, nbx = blocs.shape[:2]
    flat = blocs.reshape(nby * nbx, 16, 4)
    return I._couleur_bloc(flat[:, :, :3], np.ones(flat.shape[:2], np.float32)).tobytes()


def decoder_bc1(body: bytes, w: int, h: int) -> np.ndarray:
    """Decodage de reference d'un niveau BC1 (4 couleurs si couleur0 > couleur1, sinon 3 + noir)."""
    import icone as I
    nbx, nby = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
    blk = np.frombuffer(body, dtype=np.uint8, count=8 * nbx * nby).reshape(nbx * nby, 8)
    c0 = blk[:, 0].astype(np.uint32) | (blk[:, 1].astype(np.uint32) << 8)
    c1 = blk[:, 2].astype(np.uint32) | (blk[:, 3].astype(np.uint32) << 8)
    p0, p1 = I._565_rgb(c0), I._565_rgb(c1)
    four = np.stack([p0, p1, (2 * p0 + p1) / 3, (p0 + 2 * p1) / 3], 1)
    three = np.stack([p0, p1, (p0 + p1) / 2, np.zeros_like(p0)], 1)
    pal = np.where((c0 > c1)[:, None, None], four, three)
    cb = blk[:, 4:8].astype(np.uint32)
    bits = cb[:, 0] | (cb[:, 1] << 8) | (cb[:, 2] << 16) | (cb[:, 3] << 24)
    idx = np.stack([(bits >> np.uint32(2 * i)) & np.uint32(3) for i in range(16)], 1).astype(np.int64)
    rgb = np.take_along_axis(pal, idx[..., None], 1)
    px = np.clip(np.round(rgb), 0, 255).astype(np.uint8)
    img = px.reshape(nby, nbx, 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(nby * 4, nbx * 4, 3)
    return img[:h, :w].copy()


def ddsc_bc1(img: np.ndarray, couleur: bool, normales: bool = False) -> bytes:
    """Texture .ddsc AVTX complete : tous les niveaux dans le fichier, du plus grand au plus petit."""
    levels = niveaux(img, normales)
    body = b''.join(encoder_bc1(lv) for lv in levels)
    h, w = img.shape[:2]
    head = b'AVTX' + struct.pack('<HBBIHHHHBBH', 1, AVTX_GROUPE, 2, BC1_UNORM, w, h, 1,
                                 AVTX_COULEUR if couleur else 0, len(levels), len(levels), 0)
    head += struct.pack('<II', 0, 0)
    head += struct.pack('<IIHBB', 128, len(body), 16, 0, 0)
    head += bytes(128 - len(head))
    return head + body


def relire_ddsc(data: bytes) -> List[np.ndarray]:
    """Niveaux d'une texture BC1 produite ici, relus par la table des flux (decodage de reference)."""
    if data[:4] != b'AVTX':
        raise ECartouche('pas une texture AVTX')
    fmt = struct.unpack_from('<I', data, 8)[0]
    w, h = struct.unpack_from('<HH', data, 12)
    mips, in_file = data[20], data[21]
    off, size = struct.unpack_from('<II', data, 32)
    if fmt != BC1_UNORM or mips != in_file or off + size != len(data):
        raise ECartouche('texture inattendue (format {}, niveaux {} / {})'.format(fmt, mips, in_file))
    out, pos = [], off
    for _ in range(mips):
        n = 8 * max(1, (w + 3) // 4) * max(1, (h + 3) // 4)
        out.append(decoder_bc1(data[pos:pos + n], w, h))
        pos += n
        w, h = max(1, w // 2), max(1, h // 2)
    if pos != len(data):
        raise ECartouche('taille des niveaux incoherente')
    return out


# ---------------------------------------------------------------------------
# Ensemble : fichiers du modele
# ---------------------------------------------------------------------------

@dataclass
class Modele3D:
    fichiers: List[Tuple[str, bytes]]     # (chemin virtuel, contenu)
    cartouche: str                        # .modelc de la cartouche chargee
    douille: str                          # .modelc de la douille ejectee
    maillages: Dict[str, Maillage] = field(default_factory=dict)
    peinture: Optional[Peinture] = None
    rapport: List[str] = field(default_factory=list)


def fabriquer(gabarit_modele: bytes, gabarit_maillage: bytes, nom: str = 'ammo_bullet_243_corelokt_100',
              dossier: str = DOSSIER, etui: Optional[Etui] = None, balle: Optional[Balle] = None) -> Modele3D:
    e, b = etui or Etui(), balle or Balle()
    sc_modele = AW.schema(gabarit_modele)
    sc_maillage = AW.schema(gabarit_maillage)
    tex = {k: '{}/textures/{}_{}.ddsc'.format(dossier, nom.replace('ammo_bullet_', 'ammo_'), k) for k in ('dif', 'nrm', 'mpm')}
    materiau = 'mtrl_' + nom.replace('ammo_bullet_', '')
    p_c, p_d = profil_cartouche(e, b), profil_douille(e)
    longueur = _abscisses(p_c)[-1]
    culot_r = e.rayon_bourrelet - e.chanfrein_culot
    m_c = finaliser(reviens(p_c, longueur, ZONE_CULOT, culot_r))
    m_d = finaliser(reviens(p_d, longueur, ZONE_CULOT_TIRE, culot_r))
    fichiers, rapport = [], []
    chemins = {}
    for cle, m in (('cartouche', m_c), ('douille', m_d)):
        base = '{}/{}{}'.format(dossier, nom, '' if cle == 'cartouche' else '_empty')
        t = tampons(m)
        meshc = AW.ecrire(sc_maillage, valeurs_maillage(sc_maillage.types, base + '.meshc', materiau, t))
        modelc = AW.ecrire(sc_modele, valeurs_modele(base + '.meshc', materiau, [tex['dif'], tex['nrm'], tex['mpm']]))
        fichiers += [(base + '.meshc', meshc), (base + '.modelc', modelc)]
        chemins[cle] = base + '.modelc'
        rapport.append('{} : {} sommets, {} triangles, boite {} .. {} mm ; {} ({} octets), {} ({} octets)'.format(
            cle, t.n_sommets, t.n_indices // 3, [round(x * 1000, 2) for x in t.boite[0]],
            [round(x * 1000, 2) for x in t.boite[1]], base + '.meshc', len(meshc), base + '.modelc', len(modelc)))
    p = peindre(e, b, p_c, p_d)
    mm_texel = longueur / TEX_L
    textures = [(tex['dif'], ddsc_bc1(p.couleur, couleur=True)),
                (tex['nrm'], ddsc_bc1(carte_normales(p.hauteur, mm_texel), couleur=False, normales=True)),
                (tex['mpm'], ddsc_bc1(p.matiere, couleur=False))]
    for path, data in textures:
        rapport.append('texture {} : {} x {}, BC1, 11 niveaux ({} octets)'.format(path, TEX_L, TEX_H, len(data)))
    return Modele3D(textures + fichiers, chemins['cartouche'], chemins['douille'],
                    {'cartouche': m_c, 'douille': m_d}, p, rapport)


# ---------------------------------------------------------------------------
# Controle : relecture par DECA
# ---------------------------------------------------------------------------

def verifier(m3d: Modele3D) -> List[str]:
    """Relit chaque fichier avec DECA ; leve ECartouche au premier ecart. Renvoie les lignes du rapport."""
    from deca.ff_adf_amf import AmfMeshHeader, AmfMeshBuffers, AmfModel
    import modele_munition as MM
    files = dict(m3d.fichiers)
    lines = []
    for cle, chemin in (('cartouche', m3d.cartouche), ('douille', m3d.douille)):
        adf = AW.lire_adf(files[chemin])
        model = AmfModel(adf, adf.table_instance_full_values[0])
        meshc = model.mesh.decode()
        if meshc not in files:
            raise ECartouche('{} : maillage {} absent des fichiers produits'.format(chemin, meshc))
        deps = MM.dependances(files[chemin])
        missing = [d for d in deps if d not in files and not d.startswith('textures/dummies/')]
        if missing:
            raise ECartouche('{} : fichiers declares absents : {}'.format(chemin, ', '.join(missing)))
        adf2 = AW.lire_adf(files[meshc])
        hdr = AmfMeshHeader(adf2, adf2.table_instance_full_values[0])
        buf = AmfMeshBuffers(adf2, adf2.table_instance_full_values[1])
        mesh = hdr.lodGroups[0].meshes[0]
        m = m3d.maillages[cle]
        vb = bytes(buf.vertexBuffers[0].data)
        n = mesh.vertexCount
        if n != len(m.pos) or mesh.indexCount != m.tri.size:
            raise ECartouche('{} : nombres de sommets / indices relus differents'.format(meshc))
        attrs = {(a.usage[1], a.streamOffset): a for a in mesh.streamAttributes}
        a = attrs[(b'AmfUsage_Position', 0)]
        pos = np.frombuffer(vb, dtype='<i2', count=4 * n).reshape(n, 4)[:, :3] / 32767.0 * a.packingData[0]
        err = np.abs(pos - m.pos).max()
        if err > a.packingData[0] / 32767.0:
            raise ECartouche('{} : positions relues a {:.2e} m des positions voulues'.format(meshc, err))
        s1 = np.frombuffer(vb, dtype=np.uint8, count=20 * n, offset=8 * n).reshape(n, 20)
        f = s1[:, 8:12].copy().view('<f4')[:, 0].astype(np.float64)
        dec = np.stack([f, f / 256, f / 65536], 1)
        dec = (dec - np.floor(dec)) * 256.0 / 127.0 - 1.0          # c / 127 - 1
        dot = (dec / np.linalg.norm(dec, axis=1, keepdims=True) * m.nrm).sum(axis=1)
        if dot.min() < 0.995:
            raise ECartouche('{} : normales relues ecartees (cos min {:.4f})'.format(meshc, dot.min()))
        uva = attrs[(b'AmfUsage_TextureCoordinate', 0)]
        uv = s1[:, 0:4].copy().view('<i2').reshape(n, 2) / 32767.0 * np.array(uva.packingData)
        if np.abs(uv - m.uv).max() > 1.5 / 32767.0:
            raise ECartouche('{} : UV relues differentes'.format(meshc))
        idx = np.frombuffer(bytes(buf.indexBuffers[0].data), dtype='<u2')
        if not np.array_equal(idx, m.tri.reshape(-1)):
            raise ECartouche('{} : indices relus differents'.format(meshc))
        lines.append('relu par DECA : {} -> {} ({} sommets, ecart de position {:.1e} m, normales cos min {:.4f}) ; '
                     'textures declarees : {}'.format(chemin, meshc, n, err, dot.min(),
                                                      ', '.join(d for d in deps if 'dummies' not in d)))
    for path, data in m3d.fichiers:
        if not path.endswith('.ddsc'):
            continue
        levels = relire_ddsc(data)
        from deca.ff_avtx import Ddsc
        from deca.file import ArchiveFile
        import io
        dd = Ddsc()
        with ArchiveFile(io.BytesIO(data)) as fh:
            dd.load_ddsc(fh, save_raw_data=True)
        d0 = np.asarray(dd.mips[0].data)[:TEX_H, :TEX_L, :3]
        if np.abs(d0.astype(int) - levels[0].astype(int)).max() > 1:
            raise ECartouche('{} : lecture DECA differente du decodage de reference'.format(path))
        lines.append('relu par DECA : {} ({} niveaux, {} x {})'.format(path, len(levels), TEX_L, TEX_H))
    return lines


# ---------------------------------------------------------------------------
# Icone : rendu du modele lui-meme (rendu.py)
# ---------------------------------------------------------------------------

ICONE_L, ICONE_H = 640, 320          # taille des icones de munitions du jeu
ICONE_CADRE = (189, 40, 461, 305)    # boite occupee par les cartouches dans les icones .243 du jeu (pixels)
ICONE_RUGOSITE = 0.55                # rendu de studio : metal plus lisse que dans la texture de jeu (aspect des icones)
ICONE_ECLAT = 2.2                    # reflectance des metaux du rendu de studio (laiton reel ~0,8 contre 0,27 dans la texture)


def _textures_relues(m3d: Modele3D) -> Dict[str, np.ndarray]:
    """Niveau 0 des trois textures telles que le jeu les lira (apres compression BC1)."""
    out = {}
    for path, data in m3d.fichiers:
        for k in ('dif', 'nrm', 'mpm'):
            if path.endswith('_{}.ddsc'.format(k)):
                out[k] = relire_ddsc(data)[0]
    return out


def composition_icone():
    """Disposition faite maison : cinq cartouches debout en arc, une couchee devant en diagonale, pointe vers l'avant
    gauche, et la douille tiree couchee a droite, culot tourne vers l'objectif (amorce frappee visible).
    Liste de (cle du maillage, rotation, translation en mm) ; sol en y = 0."""
    import rendu as R
    out = []
    for x, z, roll in ((-12.3, -2.0, 20), (0.0, -4.4, 145), (12.3, -2.0, 260), (-6.2, 8.4, 75), (6.2, 8.4, 310)):
        out.append(('cartouche', R.orienter((0, 1, 0), roll), np.array([x - 7.0, Z_CULOT_MM, z])))

    def couchee(cle, pointe, roulis, centre, longueur):
        d = np.asarray(pointe, dtype=np.float64)
        d /= np.linalg.norm(d)
        rot = R.orienter(d, roulis)
        base = np.asarray(centre, dtype=np.float64) - d * longueur / 2      # point du culot sur l'axe
        return (cle, rot, base - rot @ np.array([0.0, 0.0, Z_CULOT_MM]))

    rayon = Etui().rayon_corps
    out.append(couchee('cartouche', (-0.87, 0.0, 0.49), 40, (-10.0, rayon, 32.0), Etui().longueur + 15))
    out.append(couchee('douille', (0.10, 0.0, -1.0), 200, (32.0, rayon, 20.0), Etui().longueur))
    return out


def icone(m3d: Modele3D, largeur: int = ICONE_L, hauteur: int = ICONE_H, sur_echantillon: int = 3) -> np.ndarray:
    """Icone RGBA (hauteur, largeur, 4) uint8 sur fond transparent, rendue a partir du modele et des textures."""
    import rendu as R
    tex = _textures_relues(m3d)
    mpm = tex['mpm'].astype(np.float64)
    mpm[..., 1] *= ICONE_RUGOSITE
    mat = R.Matiere(tex['dif'], tex['nrm'], mpm, gain_metal=ICONE_ECLAT)
    objets = []
    for cle, rot, trans in composition_icone():
        m = m3d.maillages[cle]
        objets.append(R.Objet(m.pos * 1000.0, m.nrm, m.tan, m.uv, m.tri, rot, trans, mat))
    # camera : legerement en hauteur, cadrage ajuste pour occuper la meme boite que les icones du jeu
    allp = np.concatenate([o.pos @ o.rot.T + o.trans for o in objets])
    direction = np.array([0.32, 0.36, 1.0])
    direction /= np.linalg.norm(direction)
    cible = (allp.min(axis=0) + allp.max(axis=0)) / 2
    dist = 260.0
    x0, y0, x1, y1 = ICONE_CADRE
    want_c = np.array([(x0 + x1) / 2 / ICONE_L * largeur, (y0 + y1) / 2 / ICONE_H * hauteur])
    want_h = (y1 - y0) / ICONE_H * hauteur
    want_w = (x1 - x0) / ICONE_L * largeur
    fov = 20.0
    for _ in range(6):
        cam = R.Camera(cible + direction * dist, cible, fov=fov)
        r, u, f = R._base_camera(cam)
        rel = allp - cam.oeil
        zc = rel @ f
        foc = (hauteur / 2) / math.tan(math.radians(fov) / 2)
        sx = largeur / 2 + foc * (rel @ r) / zc
        sy = hauteur / 2 - foc * (rel @ u) / zc
        bw, bh = sx.max() - sx.min(), sy.max() - sy.min()
        k = max(bw / want_w, bh / want_h)
        dist *= k
        c = np.array([(sx.max() + sx.min()) / 2, (sy.max() + sy.min()) / 2])
        off = (c - want_c) / foc * zc.mean()
        cible = cible + r * off[0] - u * off[1]
    cam = R.Camera(cible + direction * dist, cible, fov=fov)
    lum = [R.Lumiere(np.array([-0.55, 0.75, 0.45]), np.array([3.2, 3.05, 2.8]), ombre=True),
           R.Lumiere(np.array([0.85, 0.25, 0.35]), np.array([0.9, 0.95, 1.05])),
           R.Lumiere(np.array([0.2, 0.4, -0.9]), np.array([1.6, 1.6, 1.7]))]
    return R.Rendu(largeur, hauteur, sur_echantillon).rendre(objets, cam, lum, exposition=1.0)


# ---------------------------------------------------------------------------
# Programme principal
# ---------------------------------------------------------------------------

def lire_gabarits(projet: Optional[str], gabarits: Optional[str]) -> Tuple[bytes, bytes]:
    if gabarits:
        root = Path(gabarits)
        return (root / GABARIT_MODELE).read_bytes(), (root / GABARIT_MAILLAGE).read_bytes()
    vfs = _projet.open_project(projet)
    return _projet.read_by_path(vfs, GABARIT_MODELE), _projet.read_by_path(vfs, GABARIT_MAILLAGE)


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    ap = argparse.ArgumentParser(description='Fabrique un modele 3D de cartouche neuf (.modelc, .meshc, .ddsc).')
    ap.add_argument('projet', nargs='?', help='projet DECA (lecture du schema dans les modeles du jeu)')
    ap.add_argument('--gabarits', help='dossier au format dropzone contenant {} et {}'.format(GABARIT_MODELE, GABARIT_MAILLAGE))
    ap.add_argument('--sortie', required=True, help='dossier ou ecrire les fichiers (format dropzone)')
    ap.add_argument('--nom', default='ammo_bullet_243_corelokt_100')
    ap.add_argument('--apercu', help='image PNG des textures (couleur) pour controle')
    ap.add_argument('--icone', help='icone PNG 640 x 320 rendue a partir du modele (fond transparent)')
    args = ap.parse_args(argv)
    if not args.projet and not args.gabarits:
        ap.error('donner le projet DECA ou --gabarits')
    try:
        m3d = fabriquer(*lire_gabarits(args.projet, args.gabarits), nom=args.nom)
        lines = m3d.rapport + verifier(m3d)
    except (ECartouche, AW.EAmfEcriture) as e:
        raise SystemExit('ERREUR : {}'.format(e))
    import cloner_munition as CM
    lines += CM.ecrire_fichiers(m3d.fichiers, Path(args.sortie))
    if args.apercu:
        from PIL import Image
        Image.fromarray(m3d.peinture.couleur.astype(np.uint8)).save(args.apercu)
    if args.icone:
        from PIL import Image
        Image.fromarray(icone(m3d), 'RGBA').save(args.icone)
        lines.append('Icone : ' + args.icone)
    sys.stdout.write('\n'.join(lines + ['Cartouche : ' + m3d.cartouche, 'Douille : ' + m3d.douille]) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
