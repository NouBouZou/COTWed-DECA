"""
squelette_ecriture.py -- relire un squelette du jeu (.bsk, Havok 2014, hkaSkeleton) et le reecrire avec des os en plus.

Les os ajoutes vont a la fin : les numeros des os d'origine ne changent pas, donc les maillages, les animations et les
reglages qui les nomment restent bons. Le jeu relie une animation a un os par les 16 bits bas du hash32 de son nom : deux os
d'un squelette ne peuvent donc pas avoir le meme (bone_hash16), et l'outil le refuse.

La section de donnees est refaite entiere, dans l'ordre du jeu. 25 squelettes du jeu sur 25 reecrits a l'octet pres ; un
squelette d'arme passe de 21 a 35 os est valide en jeu depuis le 2026-12-24 (Mossberg Patriot .243).
"""
import struct
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import deca.ff_havok as H  # noqa: E402

SANS_ROTATION = (0.0, 0.0, 0.0, 1.0)
ALLOUE = 0x80000000              # drapeau d'un tableau Havok dont la memoire appartient au fichier


class ESquelette(Exception):
    pass


@dataclass
class Os:
    """Os a ajouter : ``position`` (m) et ``rotation`` (quaternion x, y, z, w) au repos, dans le repere de l'os ``parent``."""
    nom: str
    parent: str
    position: Tuple[float, float, float]
    rotation: Tuple[float, float, float, float] = SANS_ROTATION


@dataclass
class _Squelette:
    nom: str
    os: List[tuple]              # (nom, rang du parent, verrou de translation, 12 flottants de la pose de reference)
    tete: bytes                  # ce qui precede la section de donnees : en-tete, noms des classes


def _caler(b: bytes, n: int = 16, bourre: bytes = b'\x7f') -> bytes:
    return b + bourre * (-len(b) % n)


def _tableau(n: int) -> bytes:
    """hkArray : pointeur (pose par une correction), taille, capacite."""
    return struct.pack('<QiI', 0, n, ALLOUE | n)


def _lire(octets: bytes) -> _Squelette:
    try:
        pf = H.Packfile(octets)
    except H.EHavok as e:
        raise ESquelette('pas un fichier Havok ({})'.format(e))
    trouves = [o for o in pf.objects if o.class_name == 'hkaSkeleton']
    if len(trouves) != 1:
        raise ESquelette('{} squelettes dans le fichier, 1 attendu'.format(len(trouves)))
    o, debut = trouves[0].offset, pf.data_section.start
    if any(pf.i32(o + k + 8) for k in (72, 88, 104, 120)):
        raise ESquelette('squelette avec flottants, reperes locaux ou partitions : non gere')
    parents, n = pf.array(o + 24)
    noms, _ = pf.array(o + 40)
    poses, _ = pf.array(o + 56)
    os_ = [(pf.cstr(noms + 16 * i), struct.unpack_from('<h', pf.data, debut + parents + 2 * i)[0],
            pf.i32(noms + 16 * i + 8), struct.unpack_from('<12f', pf.data, debut + poses + 48 * i)) for i in range(n)]
    return _Squelette(pf.cstr(o + 16), os_, bytes(pf.data[:debut]))


def _ecrire(sk: _Squelette) -> bytes:
    n = len(sk.os)
    locales = [(0, 16), (16, 40), (24, 64)]                       # corrections locales : (adresse du pointeur, cible)
    d = bytearray(_tableau(1) + bytes(24) + _caler(b'Animation Container\0', 8) + b'hkaAnimationContainer\0')
    d = bytearray(_caler(bytes(d)))
    conteneur = len(d)
    d += bytes(16) + _tableau(1) + _tableau(0) * 4
    pointeur = len(d)                                              # le seul squelette du conteneur
    locales.append((conteneur + 16, pointeur))
    d = bytearray(_caler(bytes(d + bytes(8))))
    squelette = len(d)
    d += bytes(24) + _tableau(n) * 3 + _tableau(0) * 4
    d = bytearray(_caler(bytes(d)))
    locales.append((squelette + 16, len(d)))
    d += _caler(sk.nom.encode() + b'\0')
    locales.append((squelette + 24, len(d)))
    d += _caler(struct.pack('<{}h'.format(n), *[o[1] for o in sk.os]))
    noms = len(d)
    locales.append((squelette + 40, noms))
    for o in sk.os:
        d += struct.pack('<Qii', 0, o[2], 0)
    for i, o in enumerate(sk.os):
        locales.append((noms + 16 * i, len(d)))
        d += _caler(o[0].encode() + b'\0')
    locales.append((squelette + 56, len(d)))
    for o in sk.os:
        d += struct.pack('<12f', *o[3])
    classes = sk.tete[0x100:]
    classe = lambda nom: classes.index(b'\x09' + nom + b'\0') + 1
    tables = [_caler(b''.join(struct.pack(f, *x) for x in t), 16, b'\xff') for f, t in (
        ('<ii', locales),
        ('<iii', [(32, 2, conteneur), (pointeur, 2, squelette)]),
        ('<iii', [(0, 0, classe(b'hkRootLevelContainer')), (conteneur, 0, classe(b'hkaAnimationContainer')),
                  (squelette, 0, classe(b'hkaSkeleton'))]))]
    fins = [len(d)]
    for t in tables:
        fins.append(fins[-1] + len(t))
    tete = bytearray(sk.tete)
    struct.pack_into('<7i', tete, 0xc0 + 20, len(tete), *fins, fins[-1], fins[-1])
    return bytes(tete) + bytes(d) + b''.join(tables)


def noms_os(octets: bytes) -> List[str]:
    return [b['name'] for b in H.skeletons(octets)[0]['bones']]


def ajouter(octets: bytes, nouveaux: Sequence[Os]) -> bytes:
    """.bsk ou les os ``nouveaux`` suivent ceux d'origine, dans l'ordre donne (un os peut avoir un os neuf pour parent).
    Relu : les os d'origine sont identiques, les neufs ont le parent et la place demandes."""
    sk = _lire(octets)
    if _ecrire(sk) != octets:
        raise ESquelette('ce squelette ne se reecrit pas a l\'identique : non gere')
    avant = H.skeletons(octets)[0]['bones']
    for o in nouveaux:
        noms = [x[0] for x in sk.os]
        if not o.nom or not o.nom.isascii() or not o.nom.replace('_', '').isalnum():
            raise ESquelette('nom d\'os "{}" refuse : lettres ASCII, chiffres et _ seulement'.format(o.nom))
        if o.nom in noms:
            raise ESquelette('l\'os "{}" existe deja'.format(o.nom))
        if o.parent not in noms:
            raise ESquelette('os "{}" : parent "{}" inconnu (os : {})'.format(o.nom, o.parent, ', '.join(noms)))
        meme = [x for x in noms if H.bone_hash16(x) == H.bone_hash16(o.nom)]
        if meme:
            raise ESquelette('l\'os "{}" a le meme hash sur 16 bits que "{}" : le jeu les confondrait, choisir un autre '
                             'nom'.format(o.nom, meme[0]))
        sk.os.append((o.nom, noms.index(o.parent), 0,
                      tuple(o.position) + (0.0,) + tuple(o.rotation) + (1.0, 1.0, 1.0, 0.0)))
    out = _ecrire(sk)
    apres = H.skeletons(out)[0]['bones']
    if apres[:len(avant)] != avant or len(apres) != len(avant) + len(nouveaux):
        raise ESquelette('verification : les os d\'origine ont change')
    for o, b in zip(nouveaux, apres[len(avant):]):
        ecart = max(abs(x - y) for x, y in zip(tuple(o.position) + tuple(o.rotation),
                                               tuple(b['translation'][:3]) + tuple(b['rotation'])))
        if b['name'] != o.nom or apres[b['parent']]['name'] != o.parent or ecart > 1e-6:
            raise ESquelette('verification : os {} mal relu'.format(o.nom))
    return out
