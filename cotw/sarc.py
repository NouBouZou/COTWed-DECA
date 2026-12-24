"""
Lecture et ecriture des archives SARC (.ee, .bl, .nl...) de COTW, sur la base de deca.ff_sarc.

DECA sait deja lire et ecrire l'en-tete d'un SARC (FileSarc.header_deserialize / header_serialize) ;
son constructeur (deca/builder.py) relit cependant le contenu des entrees dans la base et refuse un chemin
qu'elle ne connait pas. Ce module travaille directement sur les octets d'un SARC : on peut donc fabriquer
une archive dont les entrees portent des noms nouveaux (l'entite d'un objet ajoute).

Format (deca.ff_sarc) :
  0x00  u32 version (4), 'SARC', u32 sous-version (2 ou 3), u32 longueur du bloc de repertoire
  v2 :  entrees a la suite : u32 longueur du chemin (multiple de 4), chemin complete par des 0, u32 offset,
        u32 taille
  v3 :  u32 longueur de la table des chemins, table, puis entrees de 20 octets : offset du chemin dans la
        table, offset, taille, hash32 du chemin, hash32 de l'extension
  donnees : a partir de 16 + longueur du bloc, chaque entree alignee sur 4, sans franchir de frontiere de bloc.
        Une entree d'offset 0 est un lien (le fichier est ailleurs, sa taille est donnee).

Blocs : le jeu lit une archive par morceaux et n'y prend que les entrees entieres. Une entree a cheval sur deux
morceaux decale toutes les suivantes et fait planter le jeu au chargement. Les morceaux font 32 Mo dans les archives
compressees du jeu (BLOC_JEU), 28 Mo pour un fichier du dropzone (BLOC_DROPZONE) : recopier la disposition d'origine
ne suffit pas. ``reecrire`` range pour le dropzone et rejoue ce chargement (verifier_chargement).

La disposition de deca.ff_sarc n'est pas garantie identique a celle du jeu : sarc_roundtrip.py la compare
a l'octet pres sur tous les SARC d'un projet avant qu'on s'en serve pour produire des fichiers.
"""
import io
import struct
import sys
from dataclasses import dataclass
from typing import List, Optional, Tuple, Type

if not sys.platform.startswith('win'):
    import ctypes
    sys.modules.setdefault('zugbruecke.ctypes', ctypes)

from deca.file import ArchiveFile  # noqa: E402
from deca.ff_sarc import BLOCK_ARCHIVE, BLOCK_DROPZONE, EntrySarc, FileSarc  # noqa: E402

HEADER = 16
BLOC_JEU, BLOC_DROPZONE = BLOCK_ARCHIVE, BLOCK_DROPZONE


class ESarc(Exception):
    pass


@dataclass
class Entry:
    path: str
    data: Optional[bytes]     # None pour un lien
    length: int               # taille des donnees (ou du fichier lie)
    offset: int = 0           # offset dans l'archive lue (0 pour un lien)

    @property
    def is_link(self) -> bool:
        return self.data is None


@dataclass
class Sarc:
    version: int              # sous-version : 2 ou 3
    entries: List[Entry]
    dir_block_len: int = 0


def parse(data: bytes) -> Sarc:
    if len(data) < HEADER or data[4:8] != b'SARC':
        raise ESarc('pas un SARC (magic "SARC" absent)')
    raw = FileSarc()
    try:
        raw.header_deserialize(io.BytesIO(data))
    except AssertionError as e:
        raise ESarc('en-tete SARC refuse par DECA ({})'.format(e or 'assertion'))
    entries = []
    for e in raw.entries:
        path = e.v_path.decode('utf-8', 'replace') if isinstance(e.v_path, bytes) else str(e.v_path)
        if e.is_symlink:
            entries.append(Entry(path, None, e.length, 0))
        else:
            if e.offset + e.length > len(data):
                raise ESarc('entree {} hors du fichier'.format(path))
            entries.append(Entry(path, data[e.offset:e.offset + e.length], e.length, e.offset))
    return Sarc(raw.ver2, entries, raw.dir_block_len)


def build(sarc: Sarc, bloc: int = BLOC_JEU) -> Tuple[bytes, List[int]]:
    """Octets de l'archive (disposition de deca.ff_sarc) et offset de chaque entree ; aucune ne franchit un multiple de
    ``bloc``."""
    raw = FileSarc()
    raw.version, raw.magic, raw.ver2 = 4, b'SARC', sarc.version
    raw.entries = []
    for i, e in enumerate(sarc.entries):
        es = EntrySarc(index=i, v_path=e.path.encode('utf-8'))
        es.is_symlink = e.is_link
        es.length = e.length if e.is_link else len(e.data)
        raw.entries.append(es)
    out = io.BytesIO()
    try:
        raw.header_serialize(ArchiveFile(out), bloc)  # pas de "with" : ArchiveFile fermerait le BytesIO
    except NotImplementedError as e:
        raise ESarc('archive refusee : une entree depasse {} Mo ({})'.format(bloc >> 20, e))
    buf = bytearray(out.getvalue())
    for e, es in zip(sarc.entries, raw.entries):
        if e.is_link:
            continue
        if len(buf) < es.offset:
            buf += b'\0' * (es.offset - len(buf))
        buf[es.offset:es.offset + len(e.data)] = e.data
    return bytes(buf), [es.offset for es in raw.entries]


def verifier_chargement(data: bytes, bloc: int = BLOC_DROPZONE) -> List[int]:
    """Rejoue le chargement du jeu (CResourceLoader::ReadToc et CStreamArchive::ItemsInData) d'une archive de
    sous-version 2, morceau par morceau. Renvoie le nombre d'entrees prises dans chacun ; leve ESarc a la premiere que le
    jeu irait lire hors du morceau en memoire."""
    fin, = struct.unpack_from('<I', data, 12)
    table, p = [], HEADER
    while p < HEADER + fin and struct.unpack_from('<I', data, p)[0]:
        n, = struct.unpack_from('<I', data, p)
        table.append((data[p + 4:p + 4 + n].rstrip(b'\0').decode('utf-8', 'replace'),)
                     + struct.unpack_from('<II', data, p + 4 + n))
        p += 12 + n
    if p > bloc:
        raise ESarc('table des entrees plus longue que le premier morceau')
    faites, nombres = 0, []
    for debut in range(0, len(data), bloc):
        bout, loin, n = min(debut + bloc, len(data)), 0, 0
        for _nom, offset, taille in table:
            loin = max(loin, offset)
            n += (offset >= debut and offset + taille <= bout) or (loin >= debut and offset == 0)
            if offset > bout:
                break
        for nom, offset, taille in table[faites:faites + n]:
            if offset and not debut <= offset <= offset + taille <= bout:
                raise ESarc('{} a cheval sur deux morceaux de {} Mo : le jeu planterait'.format(nom, bloc >> 20))
        faites += n
        nombres.append(n)
    if faites != len(table):
        raise ESarc('le jeu ne prendrait que {} entrees sur {}'.format(faites, len(table)))
    return nombres


def reecrire(version: int, entries: List[Entry], erreur: Type[Exception] = ESarc) -> bytes:
    """Octets, pour le dropzone, de l'archive faite de ``entries``, relue avant d'etre renvoyee : meme version, memes
    entrees dans le meme ordre (chemin, lien ou non), tailles des liens et contenu des autres identiques. Leve
    ``erreur``."""
    try:
        out, _offsets = build(Sarc(version, entries), BLOC_DROPZONE)
        if len(out) > BLOC_DROPZONE and version == 2:
            verifier_chargement(out)
        relu = parse(out)
    except ESarc as e:
        raise erreur('verification : entite reecrite illisible ({})'.format(e))
    if relu.version != version or len(relu.entries) != len(entries):
        raise erreur('verification : nombre d\'entrees ou version de l\'entite differents')
    for x, y in zip(entries, relu.entries):
        if x.path != y.path or x.is_link != y.is_link:
            raise erreur('verification : entree {} devenue {}'.format(x.path, y.path))
        if x.is_link:
            if x.length != y.length:
                raise erreur('verification : taille du lien {} modifiee'.format(x.path))
        elif x.data != y.data:
            raise erreur('verification : entree {} modifiee'.format(x.path))
    return out


@dataclass
class RoundTrip:
    identical: bool
    category: str             # identique, decalage, fin, en-tete, donnees
    detail: str
    version: int
    entries: int
    links: int


def roundtrip(data: bytes) -> RoundTrip:
    s = parse(data)
    rebuilt, offsets = build(s)
    links = sum(1 for e in s.entries if e.is_link)
    if rebuilt == data:
        return RoundTrip(True, 'identique', '', s.version, len(s.entries), links)
    for e, off in zip(s.entries, offsets):
        if not e.is_link and e.offset != off:
            return RoundTrip(False, 'decalage', '{} : offset original 0x{:x}, reecrit 0x{:x} (original multiple de {})'.format(
                e.path, e.offset, off, largest_pow2_divisor(e.offset)), s.version, len(s.entries), links)
    common = min(len(data), len(rebuilt))
    first = next((i for i in range(common) if data[i] != rebuilt[i]), None)
    if first is None:
        tail = data[common:] if len(data) > len(rebuilt) else rebuilt[common:]
        who = 'original' if len(data) > len(rebuilt) else 'reecriture'
        values = sorted(set(tail))
        return RoundTrip(False, 'fin', '{} plus long de {} octets (valeurs {}) ; original multiple de {}'.format(
            who, len(tail), values[:4], largest_pow2_divisor(len(data))), s.version, len(s.entries), links)
    data_start = HEADER + s.dir_block_len
    category = 'en-tete' if first < data_start else 'donnees'
    return RoundTrip(False, category, 'premier ecart a 0x{:x} : original {:02x}, reecrit {:02x}'.format(
        first, data[first], rebuilt[first]), s.version, len(s.entries), links)


def largest_pow2_divisor(v: int) -> int:
    if v == 0:
        return 0
    p = 1
    while v % (p * 2) == 0 and p < 1 << 20:
        p *= 2
    return p
