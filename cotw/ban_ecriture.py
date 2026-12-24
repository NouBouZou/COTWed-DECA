"""
ban_ecriture.py -- changer ou ajouter des pistes entieres dans une animation du jeu (.ban, hkaSplineCompressedAnimation).

Une piste est le mouvement d'un os, dans le repere de son parent : une rotation (quaternion x, y, z, w) et une position (m)
par image, a 30 images par seconde. Ban.ecrire remplace celle d'un os que l'animation connait, Ban.ajouter en donne une a un
os qu'elle ne connait pas (squelette_ecriture.py). Les autres pistes sont recopiees a l'octet pres.

Format des blocs : en-tete de deca/ff_havok_anim.py. Une piste ecrite ici est une ligne brisee (degre 1) avec un point par
image, rotations en flottants, positions sur 16 bits : les formes les plus courantes dans les animations du jeu.

Sans piste en plus, les nouveaux blocs vont a la fin de la section de donnees et le pointeur les suit. Avec, la section est
refaite entiere (300 animations d'armes du jeu sur 300 reecrites a l'octet pres) : refuse pour un fichier a plusieurs prises,
a annotations ou sans repere de reference.

Valide en jeu : chien et cartouches de la BLR .308, 14 pistes en plus dans 9 animations de la Patriot .243 (2026-12-24).
"""
import struct
import sys
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import deca.ff_havok as H  # noqa: E402
import deca.ff_havok_anim as A  # noqa: E402

ROTATIONS, TRANSLATIONS = 'rotations', 'translations'
COMPOSANTES = {ROTATIONS: 4, TRANSLATIONS: 3}
SPLINE = 'hkaSplineCompressedAnimation'
REPERE = 'hkaDefaultAnimatedReferenceFrame'
LIAISON = 'hkaAnimationBinding'
OBJETS = ['hkRootLevelContainer', 'hkaAnimationContainer', SPLINE, REPERE, LIAISON]
# en-tete d'une piste neuve : positions sur 16 bits, rotations en flottants, echelle constante
QUANTIFICATION = 1 | 5 << 2 | 1 << 6
TOLERANCE = 2e-5


class EBan(Exception):
    pass


def _aligner(b: bytes, n: int, bourre: bytes = b'\0') -> bytes:
    return b + bourre * (-len(b) % n)


def _noeuds(n: int) -> bytes:
    """Entete d'une courbe de degre 1 a n points, un par image."""
    return struct.pack('<HB', n - 1, 1) + bytes([0] + list(range(n)) + [n - 1])


def morceau_rotation(q) -> Tuple[int, bytes]:
    """(images, 4) -> (masque, octets) d'une rotation en flottants, par le chemin le plus court d'une image a l'autre."""
    q = np.array(q, dtype=np.float64)
    q /= np.linalg.norm(q, axis=1)[:, None]
    for i in range(1, len(q)):
        if q[i] @ q[i - 1] < 0:
            q[i] = -q[i]
    if np.abs(q - q[0]).max() < 1e-7:
        return 0x0f, q[0].astype('<f4').tobytes()
    return 0xf0, _aligner(_noeuds(len(q)), 4) + q.astype('<f4').tobytes()


def morceau_position(p) -> Tuple[int, bytes]:
    """(images, 3) -> (masque, octets) d'une position sur 16 bits."""
    p = np.array(p, dtype=np.float64)
    bas, haut = p.min(0).astype('f4').astype(float), p.max(0).astype('f4').astype(float)
    bouge = [i for i in range(3) if haut[i] - bas[i] > 1e-7]
    if not bouge:
        return 0x07, p[0].astype('<f4').tobytes()
    masque, tete = 0, b''
    for i in range(3):
        if i in bouge:
            masque |= 0x10 << i
            tete += struct.pack('<2f', bas[i], haut[i])
        else:
            masque |= 1 << i
            tete += struct.pack('<f', p[0, i])
    v = np.clip(np.rint((p[:, bouge] - bas[bouge]) / (haut - bas)[bouge] * 65535), 0, 65535).astype('<u2')
    return masque, _aligner(_aligner(_noeuds(len(p)), 4) + tete + v.tobytes(), 4)


class Ban:
    """Animation du jeu. ``noms_os`` : os du squelette, dans son ordre, os neufs compris. ``os`` : ceux qui ont une piste ;
    ``images`` : nombre d'images ; ``valeurs`` : ce que deca.ff_havok_anim en decode."""

    def __init__(self, octets: bytes, noms_os: Sequence[str]):
        self.octets = bytes(octets)
        try:
            pf = self.pf = H.Packfile(self.octets)
            prises = A.animations_of(pf)
            if not prises:
                raise EBan('pas d\'animation {} dans le fichier'.format(SPLINE))
            self.objet, liaison = prises[0]
            self.valeurs = A.decode(pf, self.objet)
        except (H.EHavok, A.EHavokAnim) as e:
            raise EBan('animation illisible ({})'.format(e))
        self.prises = len(prises)
        info = self.info = H.decode_animation(pf, self.objet)
        rangs = A.track_bones(self.valeurs, liaison, noms_os)
        self.os: List[str] = [info['annotationTracks'][t]['name'] if i is None else noms_os[i] for t, i in enumerate(rangs)]
        self.origine = len(self.os)
        self.images, self.par_bloc = info['numFrames'], info['maxFramesPerBlock'] - 1
        if info['numberOfFloatTracks']:
            raise EBan('l\'animation a des pistes de nombres : non gere')
        debut = pf.data_section.start + pf.array(self.objet.offset + 152)[0]
        self.blocs = []                                  # (images du bloc, [[en-tete, position, rotation, echelle]])
        for b, d in enumerate(info['blockOffsets']):
            r = A.BlockReader(self.octets, debut + d, len(self.octets))
            r.p = debut + d + (info['maskAndQuantizationSize'] + 3) // 4 * 4
            pistes = []
            for t in range(self.origine):
                q, mp, mr, me = self.octets[debut + d + 4 * t:debut + d + 4 * t + 4]
                p0 = r.p
                r.vector(mp, q & 3, 0.0)
                p1 = r.p
                r.rotation(mr, (q >> 2) & 15)
                p2 = r.p
                r.vector(me, q >> 6, 1.0)
                pistes.append([[q, mp, mr, me], self.octets[p0:p1], self.octets[p1:p2], self.octets[p2:r.p]])
            self.blocs.append((min(self.par_bloc + 1, self.images - b * self.par_bloc), pistes))
        self.changes: Dict[Tuple[int, str], np.ndarray] = {}

    def lire(self, os_: str, quoi: str = ROTATIONS) -> np.ndarray:
        """Valeurs d'origine, une ligne par image."""
        return self.valeurs[quoi][:, self.os.index(os_)]

    def _par_image(self, os_: str, quoi: str, valeurs) -> np.ndarray:
        v = np.asarray(valeurs, dtype=np.float64)
        n = COMPOSANTES[quoi]
        if v.shape not in ((n,), (self.images, n)) or not np.isfinite(v).all():
            raise EBan('{} de l\'os {} : {} valeurs, ou {} x {}, attendues ; recu {}'.format(
                quoi, os_, n, self.images, n, v.shape))
        if quoi == ROTATIONS and np.linalg.norm(np.atleast_2d(v), axis=1).min() < 1e-6:
            raise EBan('rotation nulle pour l\'os {}'.format(os_))
        return np.broadcast_to(v, (self.images, n))

    def _tranches(self, v: np.ndarray):
        for b, (n, pistes) in enumerate(self.blocs):
            yield pistes, v[b * self.par_bloc:b * self.par_bloc + n]

    def ecrire(self, os_: str, quoi: str, valeurs) -> None:
        """Remplace ``quoi`` ('rotations' ou 'translations') de l'os ``os_`` : une valeur fixe, ou une par image."""
        if os_ not in self.os:
            raise EBan('l\'animation n\'a pas de piste pour l\'os {}'.format(os_))
        v, t = self._par_image(os_, quoi, valeurs), self.os.index(os_)
        for pistes, tranche in self._tranches(v):
            tete = pistes[t][0]
            if quoi == ROTATIONS:
                tete[2], pistes[t][2] = morceau_rotation(tranche)
                tete[0] = tete[0] & ~0x3c | 5 << 2
            else:
                tete[1], pistes[t][1] = morceau_position(tranche)
                tete[0] = tete[0] & ~3 | 1
        self.changes[t, quoi] = v

    def ajouter(self, os_: str, rotations, translations) -> None:
        """Piste d'un os que l'animation ne connaissait pas."""
        if os_ in self.os:
            raise EBan('l\'animation a deja une piste pour l\'os {}'.format(os_))
        self._refaisable()
        r, p = self._par_image(os_, ROTATIONS, rotations), self._par_image(os_, TRANSLATIONS, translations)
        for (pistes, tr), (_p, tp) in zip(self._tranches(r), self._tranches(p)):
            (mr, dr), (mp, dp) = morceau_rotation(tr), morceau_position(tp)
            pistes.append([[QUANTIFICATION, mp, mr, 0], dp, dr, b''])
        self.changes[len(self.os), ROTATIONS], self.changes[len(self.os), TRANSLATIONS] = r, p
        self.os.append(os_)

    # ---- ecriture

    def finir(self) -> bytes:
        """Octets de la nouvelle animation, relus : pistes changees a la precision du format, les autres identiques."""
        sortie = self._refaire() if len(self.os) > self.origine else self._prolonger()
        self._relire(sortie)
        return sortie

    def _donnees(self) -> Tuple[bytes, List[int], List[int]]:
        donnees, debuts, fins = b'', [], []
        for _n, pistes in self.blocs:
            bloc = _aligner(b''.join(bytes(p[0]) for p in pistes), 4) + b''.join(p[1] + p[2] + p[3] for p in pistes)
            debuts.append(len(donnees))
            fins.append(len(bloc))
            donnees += _aligner(bloc, 16)
        return donnees, debuts, fins

    def _tailles(self) -> int:
        """Adresse, dans le fichier, des six fins de tables de la section de donnees."""
        pf = self.pf
        return 0x40 + (pf.predicate_size if pf.max_predicate != 0xFFFF else 0) + 0x40 * pf.data_section.index + 24

    def _prolonger(self) -> bytes:
        """Memes pistes : blocs neufs a la fin de la section de donnees, anciens effaces."""
        donnees, debuts, fins = self._donnees()
        pf, s, sec = self.pf, self.objet.offset, self.pf.data_section
        if sec.index != pf.section_count - 1:
            raise EBan('la section de donnees n\'est pas la derniere')
        tete = bytearray(_aligner(self.octets[:sec.start + sec.local_fixups], 1))
        while (len(tete) - sec.start) % 16:
            tete.append(0)
        neuf = len(tete) - sec.start
        vieux, taille = pf.array(s + 152)
        tete[sec.start + vieux:sec.start + vieux + taille] = bytes(taille)
        for champ, valeurs in ((88, debuts), (104, fins)):
            ou, n = pf.array(s + champ)
            if n != len(valeurs):
                raise EBan('nombre de blocs inattendu')
            struct.pack_into('<{}I'.format(n), tete, sec.start + ou, *valeurs)
        struct.pack_into('<ii', tete, sec.start + s + 160, len(donnees), pf.i32(s + 164) & ~0x3fffffff | len(donnees))
        suite = bytearray(self.octets[sec.start + sec.local_fixups:])
        faits = 0
        for p in range(0, sec.global_fixups - sec.local_fixups - 7, 8):
            if struct.unpack_from('<i', suite, p)[0] == s + 152:
                struct.pack_into('<i', suite, p + 4, neuf)
                faits += 1
        if faits != 1:
            raise EBan('pointeur des donnees introuvable')
        decalage, table = len(tete) + len(donnees) - sec.start - sec.local_fixups, self._tailles()
        for i in range(6):
            struct.pack_into('<i', tete, table + 4 * i, struct.unpack_from('<i', tete, table + 4 * i)[0] + decalage)
        return bytes(tete) + donnees + bytes(suite)

    def _refaisable(self) -> None:
        if self.prises != 1:
            raise EBan('{} prises dans le fichier : ajouter une piste n\'est gere que pour une seule'.format(self.prises))
        classes = [o.class_name for o in self.pf.objects]
        if classes != OBJETS:
            raise EBan('objets inattendus dans le fichier ({}) : ajouter une piste n\'est pas gere'.format(
                ', '.join(classes)))
        if any(t['annotations'] for t in self.info['annotationTracks']):
            raise EBan('l\'animation a des annotations : ajouter une piste n\'est pas gere')

    def _refaire(self) -> bytes:
        """Section de donnees refaite : noms des pistes, blocs, repere de reference, liaison des pistes aux os."""
        pf, sec = self.pf, self.pf.data_section
        noms = [t['name'] for t in self.info['annotationTracks']] + self.os[self.origine:]
        n, b, z = len(noms), pf.data, sec.start
        place = {o.class_name: (o.offset, o.size) for o in pf.objects}
        spline = place[SPLINE][0]
        repere, taille = place[REPERE]
        liaison = place[LIAISON][0]
        d = bytearray(b[z:z + spline + 176])
        locales = [(s, c) for s, c in sec.local.items() if s < spline]
        locales.append((spline + 40, len(d)))
        table = len(d)
        d += struct.pack('<QQiI', 0, 0, 0, 0x80000000) * n
        for i, nom in enumerate(noms):
            locales.append((table + 24 * i, len(d)))
            d = bytearray(_aligner(bytes(d) + nom.encode() + b'\0', 16, b'\x7f'))
        donnees, debuts, fins = self._donnees()
        for champ, v in ((88, debuts), (104, fins)):
            locales.append((spline + champ, len(d)))
            d += _aligner(struct.pack('<{}I'.format(len(v)), *v), 16, b'\x7f')
        locales.append((spline + 152, len(d)))
        d += donnees
        repere_neuf = len(d)
        d += b[z + repere:z + repere + taille]
        locales += [(s - repere + repere_neuf, c - repere + repere_neuf) for s, c in sec.local.items()
                    if repere <= s < repere + taille]
        liaison_neuve = len(d)
        d += b[z + liaison:z + liaison + 96]
        locales.append((liaison_neuve + 32, len(d)))
        d += _aligner(struct.pack('<{}H'.format(n), *[H.bone_hash16(p) for p in noms]), 16, b'\x7f')
        struct.pack_into('<i', d, spline + 24, n)
        struct.pack_into('<iI', d, spline + 48, n, 0x80000000 | n)
        struct.pack_into('<i', d, spline + 68, 4 * n)
        struct.pack_into('<iI', d, spline + 160, len(donnees), 0x80000000 | len(donnees))
        struct.pack_into('<iI', d, liaison_neuve + 40, n, 0x80000000 | n)
        deplace = {repere: repere_neuf, liaison: liaison_neuve}
        globales = [(s if s < liaison else s - liaison + liaison_neuve, x, deplace.get(c, c))
                    for s, (x, c) in sec.glob.items()]
        classes = [(deplace.get(s, s), x, c) for s, x, c in sec.virtual]
        fins_tables, tables = [len(d)], []
        for forme, lignes in (('<ii', locales), ('<iii', globales), ('<iii', classes)):
            tables.append(_aligner(b''.join(struct.pack(forme, *x) for x in lignes), 16, b'\xff'))
            fins_tables.append(fins_tables[-1] + len(tables[-1]))
        tete = bytearray(b[:z])
        struct.pack_into('<6i', tete, self._tailles(), *fins_tables, fins_tables[-1], fins_tables[-1])
        return bytes(tete) + bytes(d) + b''.join(tables)

    def _relire(self, sortie: bytes) -> None:
        pf = H.Packfile(sortie)
        if [o.class_name for o in pf.objects] != [o.class_name for o in self.pf.objects]:
            raise EBan('verification : les objets du fichier ont change')
        prises = A.animations_of(pf)
        v = A.decode(pf, prises[0][0])
        if not all(b['end_ok'] for b in v['blocks']):
            raise EBan('verification : fin de bloc')
        if v[ROTATIONS].shape[:2] != (self.images, len(self.os)):
            raise EBan('verification : {} pistes relues, {} attendues'.format(v[ROTATIONS].shape[1], len(self.os)))
        if len(self.os) > self.origine and A.track_bones(v, prises[0][1], self.os) != list(range(len(self.os))):
            raise EBan('verification : pistes mal reliees aux os')
        for t, nom in enumerate(self.os):
            for quoi in (TRANSLATIONS, ROTATIONS, 'scales'):
                lu, voulu = v[quoi][:, t], self.changes.get((t, quoi))
                if voulu is None:
                    if t < self.origine and not np.array_equal(lu, self.valeurs[quoi][:, t]):
                        raise EBan('verification : la piste de {} a change'.format(nom))
                    continue
                if quoi == ROTATIONS:
                    voulu = voulu / np.linalg.norm(voulu, axis=1)[:, None]
                    ecart = 1 - np.abs((lu * voulu).sum(1)).min()
                else:
                    ecart = np.abs(lu - voulu).max()
                if ecart > TOLERANCE:
                    raise EBan('verification : {} de {} mal relues (ecart {:.2g})'.format(quoi, nom, ecart))
