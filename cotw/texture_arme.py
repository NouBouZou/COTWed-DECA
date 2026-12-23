#!/usr/bin/env python3
"""
texture_arme.py -- textures d'arme : image (PNG) -> .ddsc (petits niveaux) + .hmddsc (niveaux les plus grands), au
format AVTX des armes du jeu.

Les armes du jeu ont des textures de 4096 px (BC1 couleur et rgb, BC5 normales, BC3 mpm) coupees en deux fichiers :
le .ddsc porte l'en-tete de 128 octets et les petits niveaux (jusqu'a 256 px en BC1, 128 px en BC3 et BC5), le
.hmddsc les niveaux plus grands, du plus petit au plus grand. L'en-tete calcule ici redonne a l'octet pres celui des
textures de la Ranger .243 (controler_entetes). Validé en jeu le 2026-12-22 (Mossberg Patriot .243).

  Suffixe  Format (DXGI)   Contenu
  dif      71 BC1          couleur (le gris reste gris : voir bc1_gris)
  nrm      83 BC5          normales (rouge selon dP/du, vert selon normale x tangente)
  mpm      77 BC3          metal, rugosite, masque (4 canaux)
  rgb      71 BC1          masque de camouflage

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\texture_arme.py IMAGE.png --suffixe dif|nrm|mpm|rgb --sortie DOSSIER\\nom.ddsc
(ecrit nom.ddsc et nom.hmddsc)
"""
import argparse
import struct
import sys
from pathlib import Path
from typing import List, Tuple

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import blocs as B  # noqa: E402
import cartouche as C  # noqa: E402
import icone as I  # noqa: E402

SUFFIXES = ('dif', 'nrm', 'mpm', 'rgb')
FORMATS = {'dif': 71, 'nrm': 83, 'mpm': 77, 'rgb': 71}      # DXGI : 71 BC1, 77 BC3, 83 BC5
OCTETS_BLOC = {71: 8, 77: 16, 83: 16}
TAILLE_ENTETE = 128


class ETextureArme(Exception):
    pass


def _blocs(v: np.ndarray) -> np.ndarray:
    """Image d'un canal -> blocs 4x4 en lignes de 16 valeurs (bords repetes jusqu'a un multiple de 4)."""
    h, w = v.shape
    ph, pw = -h % 4, -w % 4
    v = np.pad(v, ((0, ph), (0, pw)), mode='edge').astype(np.float64)
    h, w = v.shape
    return v.reshape(h // 4, 4, w // 4, 4).transpose(0, 2, 1, 3).reshape(-1, 16)


def bc1_gris(im: np.ndarray) -> bytes:
    """BC1 ou les blocs gris restent gris : le vert a un bit de plus que le rouge et le bleu, et un noir a 52 sort
    verdatre d'un codeur ordinaire. Les deux couleurs d'un bloc gris sont prises parmi les (k, 2 k, k) en 5-6-5 bits.
    Les autres blocs passent par le codeur de icone.py (aplats et leurs bords dedoubles avant codage)."""
    c = np.stack([_blocs(im[..., k]) for k in range(3)], -1)
    out = np.zeros((len(c), 8), np.uint8)
    gris = (c.max(-1) - c.min(-1)).max(1) <= 6
    if not gris.all():
        q = c[~gris]
        uni = (q == q[:, :1]).all((1, 2))                            # masques : aplats et leurs bords
        cle, inv = np.unique(q.reshape(len(q), -1), axis=0, return_inverse=True) if uni.mean() > .5 \
            else (q.reshape(len(q), -1), None)
        r = np.frombuffer(B.couleur_bloc(cle.reshape(-1, 16, 3), np.ones((len(cle), 16), np.float32)).tobytes(),
                          np.uint8).reshape(-1, 8)
        out[~gris] = r if inv is None else r[inv.reshape(-1)]
    v = c[gris].mean(-1)
    pas = 255.0 / 31
    bas = np.clip(np.floor(v.min(1) / pas + .15), 0, 30).astype(int)
    haut = np.clip(np.maximum(np.ceil(v.max(1) / pas - .15).astype(int), bas + 1), 1, 31)
    pal = np.stack([haut, bas, (2 * haut + bas) / 3, (haut + 2 * bas) / 3], 1) * pas
    idx = np.abs(v[:, :, None] - pal[:, None, :]).argmin(2).astype(np.uint32)
    bits = np.zeros(len(v), '<u4')
    for i in range(16):
        bits |= idx[:, i] << np.uint32(2 * i)
    b = np.zeros(len(v), np.dtype([('a', '<u2'), ('b', '<u2'), ('i', '<u4')]))
    b['a'], b['b'] = (k << 11 | 2 * k << 5 | k for k in (haut, bas))
    b['i'] = bits
    out[gris] = np.frombuffer(b.tobytes(), np.uint8).reshape(-1, 8)
    return out.tobytes()


def coder(fmt: int, im: np.ndarray) -> bytes:
    """Un niveau (hauteur x largeur x canaux, uint8) -> blocs compresses."""
    if fmt == 71:
        return bc1_gris(im)
    if fmt == 77:
        if im.ndim != 3 or im.shape[2] != 4:
            raise ETextureArme('BC3 : une image a 4 canaux (RGBA) est attendue')
        return I.encoder_bc3(im)
    if fmt == 83:
        c = [_blocs(im[..., k]) for k in (0, 1)]
        return b''.join(np.concatenate([B.alpha_bloc(v[k:k + 65536]) for v in c], axis=1).tobytes()
                        for k in range(0, len(c[0]), 65536))
    raise ETextureArme('format DXGI {} non gere'.format(fmt))


def entete(fmt: int, w: int, h: int, couleur: bool) -> Tuple[bytes, int, int]:
    """En-tete AVTX des armes du jeu. Renvoie (en-tete, nombre de niveaux, niveaux gardes dans le .ddsc)."""
    n = max(w, h).bit_length()
    tailles = [max(1, (max(1, w >> k) + 3) // 4) * max(1, (max(1, h >> k) + 3) // 4) * OCTETS_BLOC[fmt]
               for k in range(n)]
    dedans = 9 if fmt == 71 else 8
    if n < dedans:
        raise ETextureArme('image de {} x {} : trop petite (au moins {} niveaux)'.format(w, h, dedans))
    e = bytearray(TAILLE_ENTETE)
    struct.pack_into('<4sHBBIHHHHBBHII', e, 0, b'AVTX', 1, 8, 2, fmt, w, h, 1, 0x9 if couleur else 0x1, n, dedans, 0,
                     4, 0)
    struct.pack_into('<IIHBB', e, 32, TAILLE_ENTETE, sum(tailles[n - dedans:]), 16, 0, 0)
    pos = 0
    for k, t in enumerate(reversed(tailles[:n - dedans])):
        struct.pack_into('<IIHBB', e, 44 + 12 * k, pos, t, 16, 0, 1)
        pos += t
    return bytes(e), n, dedans


def convertir(im: np.ndarray, suffixe: str) -> Tuple[bytes, bytes]:
    """Image (hauteur x largeur x canaux, uint8) -> (contenu du .ddsc, contenu du .hmddsc)."""
    if suffixe not in FORMATS:
        raise ETextureArme('suffixe "{}" : {} attendu'.format(suffixe, ', '.join(SUFFIXES)))
    h, w = im.shape[:2]
    fmt = FORMATS[suffixe]
    if (w & (w - 1)) or (h & (h - 1)):
        raise ETextureArme('image de {} x {} : puissances de 2 attendues'.format(w, h))
    e, n, dedans = entete(fmt, w, h, suffixe == 'dif')
    corps = [coder(fmt, x) for x in C.niveaux(im, normales=fmt == 83)]   # du plus grand au plus petit
    petits = b''.join(corps[n - dedans:])
    grands = b''.join(reversed(corps[:n - dedans]))
    if len(corps) != n or struct.unpack_from('<I', e, 36)[0] != len(petits):
        raise ETextureArme('niveaux : {} calcules pour {} attendus'.format(len(corps), n))
    return e + petits, grands


def convertir_fichier(args: Tuple[str, str, str]) -> Tuple[str, str, int, int]:
    """(PNG, suffixe, .ddsc de sortie) -> ecrit le .ddsc et le .hmddsc a cote. Au niveau du module : sert aussi de
    tache a un ProcessPoolExecutor."""
    from PIL import Image
    png, suffixe, sortie = args
    im = np.asarray(Image.open(png))
    petit, grand = convertir(im, suffixe)
    sortie = Path(sortie)
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_bytes(petit)
    sortie.with_suffix('.hmddsc').write_bytes(grand)
    return sortie.name, '{} x {}'.format(im.shape[1], im.shape[0]), len(petit), len(grand)


def controler_entetes(textures: List[Tuple[str, bytes]]) -> List[str]:
    """[(suffixe, contenu d'un .ddsc du jeu)] : l'en-tete calcule doit redonner celui du jeu a l'octet pres. Renvoie
    les ecarts (liste vide si tout est identique)."""
    ecarts = []
    for suffixe, data in textures:
        d = data[:TAILLE_ENTETE]
        fmt, w, h = struct.unpack_from('<IHH', d, 8)
        if fmt != FORMATS[suffixe] or entete(fmt, w, h, suffixe == 'dif')[0] != d:
            ecarts.append('{} : en-tete different'.format(suffixe))
    return ecarts


def main(argv=None):
    ap = argparse.ArgumentParser(description='PNG -> .ddsc et .hmddsc au format des textures d\'arme.')
    ap.add_argument('image')
    ap.add_argument('--suffixe', required=True, choices=SUFFIXES)
    ap.add_argument('--sortie', required=True, help='fichier .ddsc a ecrire (le .hmddsc est ecrit a cote)')
    args = ap.parse_args(argv)
    try:
        nom, taille, n1, n2 = convertir_fichier((args.image, args.suffixe, args.sortie))
    except (ETextureArme, OSError) as e:
        print('Refus : {}'.format(e), file=sys.stderr)
        return 1
    print('{} : {}, {} octets + {} octets (.hmddsc)'.format(nom, taille, n1, n2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
