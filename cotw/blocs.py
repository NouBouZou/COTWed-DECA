"""
blocs.py -- encodages communs aux outils de textures et de maillages : blocs BC (couleur et alpha), valeurs des flux de
sommets.
"""
import numpy as np

# premier flux de sommets des maillages : position, reste, poids, os
SOMMET = np.dtype([('p', '<i2', 3), ('r', '<i2'), ('w', 'u1', 4), ('i', 'u1', 4)])


def vec_float(v: np.ndarray) -> np.ndarray:
    c = np.clip(np.rint((v + 1.0) * 127.0), 0, 254)
    return (c[:, 0] / 256.0 + c[:, 1] + 256.0 * c[:, 2]).astype(np.float32)


def snorm(v: np.ndarray, scale) -> np.ndarray:
    return np.clip(np.rint(v / scale * 32767.0), -32767, 32767).astype('<i2')


def decouper_blocs(rgba: np.ndarray) -> np.ndarray:
    """(nby, nbx, 16, 4) float32 ; image completee jusqu'a un multiple de 4 en recopiant les bords."""
    h, w, _ = rgba.shape
    H, W = max(4, -(-h // 4) * 4), max(4, -(-w // 4) * 4)
    pad = np.pad(rgba, ((0, H - h), (0, W - w), (0, 0)), mode='edge')
    b = pad.reshape(H // 4, 4, W // 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(H // 4, W // 4, 16, 4)
    return b.astype(np.float32)


def _565(c: np.ndarray) -> np.ndarray:
    r = np.clip(np.round(c[..., 0] * 31 / 255), 0, 31).astype(np.uint32)
    g = np.clip(np.round(c[..., 1] * 63 / 255), 0, 63).astype(np.uint32)
    b = np.clip(np.round(c[..., 2] * 31 / 255), 0, 31).astype(np.uint32)
    return (r << 11) | (g << 5) | b


def rgb_565(v: np.ndarray) -> np.ndarray:
    """Extremite 565 -> RGB dans [0, 255], en flottant : UNORM 5 / 6 bits (r / 31, g / 63), comme Direct3D et DirectXTex ;
    l'arrondi vient apres l'interpolation."""
    r = (v >> 11) & 31
    g = (v >> 5) & 63
    b = v & 31
    return np.stack([r * (255.0 / 31), g * (255.0 / 63), b * (255.0 / 31)], axis=-1).astype(np.float64)


def alpha_bloc(a: np.ndarray) -> np.ndarray:
    """a : (n, 16) -> (n, 8) octets : a0 >= a1, 8 niveaux (6 interpoles) si a0 > a1."""
    a0 = a.max(axis=1)
    a1 = a.min(axis=1)
    pal = np.stack([a0, a1] + [((7 - k) * a0 + k * a1) / 7 for k in range(1, 7)], axis=1)   # codes 0..7
    idx = np.abs(a[:, :, None] - pal[:, None, :]).argmin(axis=2).astype(np.uint64)
    idx[a0 == a1] = 0
    bits = np.zeros(len(a), dtype=np.uint64)
    for i in range(16):
        bits |= idx[:, i] << np.uint64(3 * i)
    out = np.zeros((len(a), 8), dtype=np.uint8)
    out[:, 0] = np.round(a0).astype(np.uint8)
    out[:, 1] = np.round(a1).astype(np.uint8)
    for k in range(6):
        out[:, 2 + k] = ((bits >> np.uint64(8 * k)) & np.uint64(0xff)).astype(np.uint8)
    return out


def _assigner(rgb: np.ndarray, w: np.ndarray, e0: np.ndarray, e1: np.ndarray):
    """Extremites -> (couleur0, couleur1 en 565 avec couleur0 >= couleur1, indices, erreur ponderee)."""
    c0, c1 = _565(e0), _565(e1)
    swap = c0 < c1
    c0, c1 = np.where(swap, c1, c0), np.where(swap, c0, c1)
    p0, p1 = rgb_565(c0), rgb_565(c1)
    pal = np.stack([p0, p1, (2 * p0 + p1) / 3, (p0 + 2 * p1) / 3], axis=1)          # (n, 4, 3)
    dist = ((rgb[:, :, None, :] - pal[:, None, :, :]) ** 2).sum(axis=3)
    idx = dist.argmin(axis=2).astype(np.uint32)
    idx[c0 == c1] = 0
    err = (np.take_along_axis(dist, idx[..., None].astype(np.int64), axis=2)[..., 0] * w).sum(axis=1)
    return c0, c1, idx, err


def couleur_bloc(rgb: np.ndarray, w: np.ndarray) -> np.ndarray:
    """rgb : (n, 16, 3), w : (n, 16) poids (pixels visibles) -> (n, 8) octets, toujours couleur0 > couleur1."""
    n = len(rgb)
    wsum = w.sum(axis=1, keepdims=True)
    w = np.where(wsum > 0, w, 1.0)                      # bloc entierement transparent : tous les pixels comptent
    wsum = w.sum(axis=1, keepdims=True)
    mean = (rgb * w[..., None]).sum(axis=1) / wsum
    d = rgb - mean[:, None, :]
    cov = np.einsum('nki,nkj,nk->nij', d, d, w)
    axis = np.ones((n, 3), dtype=np.float32)
    for _ in range(8):                                  # iteration de puissance : axe principal
        axis = np.einsum('nij,nj->ni', cov, axis)
        norm = np.linalg.norm(axis, axis=1, keepdims=True)
        axis = np.where(norm > 1e-6, axis / np.maximum(norm, 1e-6), np.array([0.577, 0.577, 0.577], dtype=np.float32))
    t = np.einsum('nki,ni->nk', d, axis)
    big = np.where(w > 0, t, -np.inf).max(axis=1)
    small = np.where(w > 0, t, np.inf).min(axis=1)
    e0 = np.clip(mean + big[:, None] * axis, 0, 255)
    e1 = np.clip(mean + small[:, None] * axis, 0, 255)
    c0, c1, idx, err = _assigner(rgb, w, e0, e1)
    # affinage : extremites recalculees par moindres carres a partir des indices, gardees si l'erreur baisse
    coef = np.array([1.0, 0.0, 2 / 3, 1 / 3], dtype=np.float32)
    for _ in range(2):
        p0, p1 = rgb_565(c0), rgb_565(c1)
        ka = coef[idx] * w                                # poids de l'extremite 0 (couleur0 apres echange)
        kb = (1 - coef[idx]) * w
        aa, bb, ab = (coef[idx] * ka).sum(1), ((1 - coef[idx]) * kb).sum(1), (coef[idx] * kb).sum(1)
        det = aa * bb - ab * ab
        ax = (ka[..., None] * rgb).sum(1)
        bx = (kb[..., None] * rgb).sum(1)
        ok = np.abs(det) > 1e-3
        safe = np.where(ok, det, 1.0)[:, None]
        n0 = np.clip((bb[:, None] * ax - ab[:, None] * bx) / safe, 0, 255)
        n1 = np.clip((aa[:, None] * bx - ab[:, None] * ax) / safe, 0, 255)
        n0 = np.where(ok[:, None], n0, p0)
        n1 = np.where(ok[:, None], n1, p1)
        r0, r1, ridx, rerr = _assigner(rgb, w, n0, n1)
        better = rerr < err
        c0, c1 = np.where(better, r0, c0), np.where(better, r1, c1)
        idx = np.where(better[:, None], ridx, idx)
        err = np.where(better, rerr, err)
    bits = np.zeros(n, dtype=np.uint32)
    for i in range(16):
        bits |= idx[:, i] << np.uint32(2 * i)
    out = np.zeros((n, 8), dtype=np.uint8)
    out[:, 0:2] = np.stack([c0 & 0xff, c0 >> 8], axis=1).astype(np.uint8)
    out[:, 2:4] = np.stack([c1 & 0xff, c1 >> 8], axis=1).astype(np.uint8)
    for k in range(4):
        out[:, 4 + k] = ((bits >> np.uint32(8 * k)) & np.uint32(0xff)).astype(np.uint8)
    return out
