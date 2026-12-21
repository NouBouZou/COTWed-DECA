#!/usr/bin/env python3
"""
rendu.py -- petit moteur de rendu logiciel (numpy) pour les icones de mod : rasterisation avec tampon de profondeur,
textures (couleur, normales, matiere), eclairage physique simplifie (GGX + Fresnel de Schlick), environnement de
studio procedural, ombre portee de la lumiere principale, sur-echantillonnage pour l'anticrenelage, fond transparent.

Sert a dessiner l'icone d'une munition a partir de son propre modele 3D (cartouche.py), sans logiciel externe.

Reperes : scene en millimetres, repere droit, Y vers le haut ; la camera est donnee par son oeil, sa cible et son
champ vertical.
"""
import math
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

import numpy as np


@dataclass
class Matiere:
    """Textures d'un objet : couleur sRGB (H, W, 3) 0..255, normales codees (H, W, 3) 0..255 (x selon u, y selon
    -v), matiere (H, W, 3) : R = metal, G = rugosite (0..255)."""
    couleur: np.ndarray
    normales: Optional[np.ndarray] = None
    matiere: Optional[np.ndarray] = None
    gain_metal: float = 1.0  # multiplie la reflectance (lineaire) des parties metalliques


@dataclass
class Objet:
    pos: np.ndarray          # (n, 3) repere de l'objet (mm)
    nrm: np.ndarray          # (n, 3)
    tan: np.ndarray          # (n, 3)
    uv: np.ndarray           # (n, 2)
    tri: np.ndarray          # (m, 3)
    rot: np.ndarray          # (3, 3) objet -> scene
    trans: np.ndarray        # (3,) mm
    matiere: Matiere = None


@dataclass
class Lumiere:
    direction: np.ndarray    # vers la lumiere (scene), unitaire
    couleur: np.ndarray      # intensite RGB lineaire
    ombre: bool = False


@dataclass
class Camera:
    oeil: np.ndarray
    cible: np.ndarray
    haut: np.ndarray = field(default_factory=lambda: np.array([0.0, 1.0, 0.0]))
    fov: float = 25.0        # degres, vertical


def orienter(pointe: Sequence[float], roulis: float = 0.0) -> np.ndarray:
    """Rotation qui envoie l'axe -Z de l'objet (vers la pointe) sur ``pointe`` ; ``roulis`` en degres autour de l'axe."""
    d = np.asarray(pointe, dtype=np.float64)
    d = d / np.linalg.norm(d)
    ref = np.array([0.0, 1.0, 0.0]) if abs(d[1]) < 0.9 else np.array([1.0, 0.0, 0.0])
    a = np.cross(ref, d)
    a /= np.linalg.norm(a)
    b = np.cross(-d, a)          # a x b = -d (repere droit : X, Y, Z -> a, b, -d)
    c, s = math.cos(math.radians(roulis)), math.sin(math.radians(roulis))
    a, b = c * a + s * b, -s * a + c * b
    return np.stack([a, b, -d], axis=1)


def _base_camera(cam: Camera):
    f = cam.cible - cam.oeil
    f = f / np.linalg.norm(f)
    r = np.cross(f, cam.haut)
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    return r, u, f


class Rendu:
    def __init__(self, largeur: int, hauteur: int, sur_echantillon: int = 3):
        self.W, self.H, self.ss = largeur, hauteur, sur_echantillon
        self.w, self.h = largeur * sur_echantillon, hauteur * sur_echantillon

    # --- rasterisation generique ---------------------------------------------------------------------------
    @staticmethod
    def raster(sx, sy, z, inv_w, tris, w, h, zbuf, idbuf, bcbuf, ident0):
        """Pour chaque triangle (sx, sy ecran ; z profondeur pour le test ; inv_w pour la perspective) : met a jour
        zbuf (h, w), idbuf (h, w) (indice global de triangle) et bcbuf (h, w, 3) (barycentriques corrigees)."""
        x0s, y0s, x1s, y1s, x2s, y2s = sx[tris[:, 0]], sy[tris[:, 0]], sx[tris[:, 1]], sy[tris[:, 1]], sx[tris[:, 2]], sy[tris[:, 2]]
        area = (x1s - x0s) * (y2s - y0s) - (x2s - x0s) * (y1s - y0s)
        for k in range(len(tris)):
            A = area[k]
            if abs(A) < 1e-12:
                continue
            xa, ya, xb, yb, xc, yc = x0s[k], y0s[k], x1s[k], y1s[k], x2s[k], y2s[k]
            minx = max(int(math.floor(min(xa, xb, xc))), 0)
            maxx = min(int(math.ceil(max(xa, xb, xc))), w - 1)
            miny = max(int(math.floor(min(ya, yb, yc))), 0)
            maxy = min(int(math.ceil(max(ya, yb, yc))), h - 1)
            if minx > maxx or miny > maxy:
                continue
            px = np.arange(minx, maxx + 1) + 0.5
            py = np.arange(miny, maxy + 1) + 0.5
            X, Y = np.meshgrid(px, py)
            w0 = ((xb - X) * (yc - Y) - (xc - X) * (yb - Y)) / A
            w1 = ((xc - X) * (ya - Y) - (xa - X) * (yc - Y)) / A
            w2 = 1.0 - w0 - w1
            inside = (w0 >= -1e-9) & (w1 >= -1e-9) & (w2 >= -1e-9)
            if not inside.any():
                continue
            t = tris[k]
            zz = w0 * z[t[0]] + w1 * z[t[1]] + w2 * z[t[2]]
            sub = zbuf[miny:maxy + 1, minx:maxx + 1]
            upd = inside & (zz < sub)
            if not upd.any():
                continue
            sub[upd] = zz[upd]
            if idbuf is not None:
                idbuf[miny:maxy + 1, minx:maxx + 1][upd] = ident0 + k
                p0, p1, p2 = w0 * inv_w[t[0]], w1 * inv_w[t[1]], w2 * inv_w[t[2]]
                s = p0 + p1 + p2
                bc = bcbuf[miny:maxy + 1, minx:maxx + 1]
                bc[upd, 0] = (p0 / s)[upd]
                bc[upd, 1] = (p1 / s)[upd]
                bc[upd, 2] = (p2 / s)[upd]

    # --- rendu complet -------------------------------------------------------------------------------------
    def rendre(self, objets: Sequence[Objet], cam: Camera, lumieres: Sequence[Lumiere], exposition: float = 1.0,
               environnement=None) -> np.ndarray:
        """Image RGBA uint8 (H, W, 4), alpha = couverture."""
        w, h = self.w, self.h
        r, u, f = _base_camera(cam)
        tan_half = math.tan(math.radians(cam.fov) / 2)
        focale = (h / 2) / tan_half
        # sommets en scene
        Ps, Ns, Ts, UVs, TRIs, OBJ = [], [], [], [], [], []
        base = 0
        for i, o in enumerate(objets):
            Ps.append(o.pos @ o.rot.T + o.trans)
            Ns.append(o.nrm @ o.rot.T)
            Ts.append(o.tan @ o.rot.T)
            UVs.append(o.uv)
            TRIs.append(o.tri + base)
            OBJ.append(np.full(len(o.tri), i))
            base += len(o.pos)
        P, N, T, UV = (np.concatenate(x) for x in (Ps, Ns, Ts, UVs))
        TRI, OBJ = np.concatenate(TRIs), np.concatenate(OBJ)
        # projection
        rel = P - cam.oeil
        xc, yc, zc = rel @ r, rel @ u, rel @ f
        sx = w / 2 + focale * xc / zc
        sy = h / 2 - focale * yc / zc
        # elimination des faces arriere (vers la camera : normale de face . (oeil - P) > 0)
        a, b, c = P[TRI[:, 0]], P[TRI[:, 1]], P[TRI[:, 2]]
        fn = np.cross(b - a, c - a)
        face = ((cam.oeil - a) * fn).sum(axis=1) > 0
        TRI_v, OBJ_v = TRI[face], OBJ[face]
        zbuf = np.full((h, w), np.inf)
        idbuf = np.full((h, w), -1, dtype=np.int64)
        bcbuf = np.zeros((h, w, 3))
        self.raster(sx, sy, zc, 1.0 / zc, TRI_v, w, h, zbuf, idbuf, bcbuf, 0)
        cover = idbuf >= 0
        ids = idbuf[cover]
        bc = bcbuf[cover]
        tv = TRI_v[ids]
        ob = OBJ_v[ids]

        def interp(attr):
            return (attr[tv[:, 0]] * bc[:, 0:1] + attr[tv[:, 1]] * bc[:, 1:2] + attr[tv[:, 2]] * bc[:, 2:3])

        pos = interp(P)
        nrm = interp(N)
        nrm /= np.linalg.norm(nrm, axis=1, keepdims=True)
        tng = interp(T)
        tng -= nrm * (tng * nrm).sum(axis=1, keepdims=True)
        tng /= np.maximum(np.linalg.norm(tng, axis=1, keepdims=True), 1e-9)
        uv = interp(UV)
        # textures
        alb = np.zeros((len(pos), 3))
        met = np.zeros(len(pos))
        rug = np.full(len(pos), 0.5)
        nmap = np.tile([0.0, 0.0, 1.0], (len(pos), 1))
        for i, o in enumerate(objets):
            sel = ob == i
            if not sel.any():
                continue
            m = o.matiere
            alb[sel] = _srgb_lin(_echant(m.couleur, uv[sel]) / 255.0)
            if m.matiere is not None:
                mm = _echant(m.matiere, uv[sel]) / 255.0
                met[sel] = mm[:, 0]
                rug[sel] = mm[:, 1]
                g = 1.0 + (m.gain_metal - 1.0) * mm[:, 0:1]
                alb[sel] = np.clip(alb[sel] * g, 0, 1)
            if m.normales is not None:
                nm = _echant(m.normales, uv[sel]) / 127.5 - 1.0
                nmap[sel] = nm / np.maximum(np.linalg.norm(nm, axis=1, keepdims=True), 1e-9)
        bit = np.cross(nrm, tng)
        n = nmap[:, 0:1] * tng + nmap[:, 1:2] * bit + nmap[:, 2:3] * nrm
        n /= np.linalg.norm(n, axis=1, keepdims=True)
        v = cam.oeil - pos
        v /= np.linalg.norm(v, axis=1, keepdims=True)
        # ombres de la lumiere principale
        visib = {}
        for li, L in enumerate(lumieres):
            if L.ombre:
                visib[li] = self._ombre(P, TRI, pos, nrm, L.direction)
        col = _eclairer(n, v, alb, met, rug, lumieres, visib, environnement or Environnement())
        col = col * exposition
        img = np.zeros((h, w, 4))
        img[cover, :3] = col
        img[cover, 3] = 1.0
        # reduction (anticrenelage), couleur premultipliee puis divisee
        ss = self.ss
        img[..., :3] *= img[..., 3:4]
        small = img.reshape(self.H, ss, self.W, ss, 4).mean(axis=(1, 3))
        a = small[..., 3:4]
        rgb = np.where(a > 0, small[..., :3] / np.maximum(a, 1e-9), 0)
        rgb = _lin_srgb(_tonemap(rgb))
        out = np.concatenate([rgb, a], axis=2)
        return np.clip(np.rint(out * 255), 0, 255).astype(np.uint8)

    def _ombre(self, P, TRI, pos, nrm, ldir, taille: int = 2048):
        """Carte d'ombre orthographique dans la direction de la lumiere ; renvoie la visibilite (0..1, filtree)."""
        d = ldir / np.linalg.norm(ldir)
        ref = np.array([0.0, 1.0, 0.0]) if abs(d[1]) < 0.9 else np.array([1.0, 0.0, 0.0])
        ax = np.cross(ref, d)
        ax /= np.linalg.norm(ax)
        ay = np.cross(d, ax)
        px, py, pz = P @ ax, P @ ay, -(P @ d)        # pz : profondeur vue de la lumiere
        lo = np.array([px.min(), py.min()])
        hi = np.array([px.max(), py.max()])
        span = (hi - lo).max() * 1.02
        scale = taille / span
        sx = (px - lo[0]) * scale
        sy = (py - lo[1]) * scale
        zbuf = np.full((taille, taille), np.inf)
        self.raster(sx, sy, pz, np.ones_like(pz), TRI, taille, taille, zbuf, None, None, 0)
        q = pos + nrm * 0.08                         # decalage contre l'acne
        qx = (q @ ax - lo[0]) * scale
        qy = (q @ ay - lo[1]) * scale
        qz = -(q @ d)
        vis = np.zeros(len(pos))
        k = 0
        for dx in (-1.5, -0.5, 0.5, 1.5):            # filtrage 4 x 4 (bords doux)
            for dy in (-1.5, -0.5, 0.5, 1.5):
                ix = np.clip((qx + dx).astype(int), 0, taille - 1)
                iy = np.clip((qy + dy).astype(int), 0, taille - 1)
                vis += (qz <= zbuf[iy, ix] + 0.15)
                k += 1
        return vis / k


@dataclass
class Environnement:
    """Studio : degrade ciel / sol, et des boites a lumiere (direction, taille angulaire en radians, intensite)."""
    ciel: Tuple[float, float, float] = (0.24, 0.24, 0.26)
    sol: Tuple[float, float, float] = (0.03, 0.028, 0.025)
    boites: List[Tuple[Tuple[float, float, float], float, Tuple[float, float, float]]] = field(default_factory=lambda: [
        ((-0.6, 0.55, 0.6), 0.30, (6.5, 6.2, 5.6)),
        ((0.8, 0.3, 0.2), 0.22, (2.6, 2.7, 3.0)),
        ((0.1, 0.9, -0.3), 0.45, (1.6, 1.6, 1.6)),
        ((0.0, 0.1, 1.0), 0.12, (3.0, 3.0, 3.0)),
    ])

    def lumiere(self, d: np.ndarray, rugosite: np.ndarray) -> np.ndarray:
        """Radiance moyenne vue dans la direction d par un lobe de reflexion de rugosite donnee (pre-convolution
        approchee : le degrade s'adoucit et les boites s'elargissent en gardant leur energie)."""
        g = 0.25 + 0.9 * rugosite ** 2
        t = np.clip((d[:, 1] + g * 0.6) / (1.2 * g + 0.4), 0, 1)
        t = t * t * (3 - 2 * t)
        out = np.array(self.sol)[None, :] * (1 - t[:, None]) + np.array(self.ciel)[None, :] * t[:, None]
        for direc, taille, inten in self.boites:
            bd = np.asarray(direc, dtype=np.float64)
            bd = bd / np.linalg.norm(bd)
            cosang = np.clip(d @ bd, -1, 1)
            ang = np.arccos(cosang)
            lobe = taille ** 2 + (rugosite * 1.1) ** 2
            out = out + np.array(inten)[None, :] * (taille ** 2 / lobe)[:, None] * np.exp(-ang ** 2 / lobe)[:, None]
        return out


def _eclairer(n, v, alb, met, rug, lumieres, visib, env: Environnement):
    rug = np.clip(rug, 0.05, 1.0)
    alpha = rug ** 2
    f0 = 0.04 * (1 - met[:, None]) + alb * met[:, None]
    diff_col = alb * (1 - met[:, None])
    nv = np.clip((n * v).sum(axis=1), 1e-4, 1)
    out = np.zeros_like(alb)
    for li, L in enumerate(lumieres):
        l = L.direction / np.linalg.norm(L.direction)
        hv = v + l[None, :]
        hv /= np.linalg.norm(hv, axis=1, keepdims=True)
        nl = np.clip(n @ l, 0, 1)
        nh = np.clip((n * hv).sum(axis=1), 0, 1)
        vh = np.clip((v * hv).sum(axis=1), 0, 1)
        a2 = alpha ** 2
        dd = a2 / (math.pi * (nh ** 2 * (a2 - 1) + 1) ** 2)
        k = (rug + 1) ** 2 / 8
        g = (nl / (nl * (1 - k) + k)) * (nv / (nv * (1 - k) + k))
        F = f0 + (1 - f0) * ((1 - vh) ** 5)[:, None]
        spec = F * (dd * g / np.maximum(4 * nl * nv, 1e-4))[:, None]
        contrib = (diff_col / math.pi * (1 - F) + spec) * nl[:, None] * np.asarray(L.couleur)[None, :]
        if li in visib:
            contrib = contrib * visib[li][:, None]
        out += contrib
    # environnement : reflexion (rugosite) et eclairage diffus (lobe tres large)
    rdir = 2 * nv[:, None] * n - v
    Fe = f0 + (np.maximum(1 - rug, f0.max(axis=1))[:, None] - f0) * ((1 - nv) ** 5)[:, None]
    out += Fe * env.lumiere(rdir, rug)
    out += diff_col * env.lumiere(n, np.ones(len(n)))
    return out


def _echant(tex: np.ndarray, uv: np.ndarray) -> np.ndarray:
    """Echantillonnage bilineaire, u et v dans [0, 1] (bords bloques)."""
    th, tw = tex.shape[:2]
    x = np.clip(uv[:, 0] * tw - 0.5, 0, tw - 1)
    y = np.clip(uv[:, 1] * th - 0.5, 0, th - 1)
    x0 = np.floor(x).astype(int)
    y0 = np.floor(y).astype(int)
    x1 = np.minimum(x0 + 1, tw - 1)
    y1 = np.minimum(y0 + 1, th - 1)
    fx, fy = (x - x0)[:, None], (y - y0)[:, None]
    t = tex.astype(np.float64)
    if t.ndim == 2:
        t = t[..., None]
    return (t[y0, x0] * (1 - fx) * (1 - fy) + t[y0, x1] * fx * (1 - fy) + t[y1, x0] * (1 - fx) * fy + t[y1, x1] * fx * fy)


def _srgb_lin(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _lin_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def _tonemap(c):
    """Courbe filmique (approximation ACES de Narkowicz)."""
    a, b, cc, d, e = 2.51, 0.03, 2.43, 0.59, 0.14
    return np.clip((c * (a * c + b)) / (c * (cc * c + d) + e), 0, 1)
