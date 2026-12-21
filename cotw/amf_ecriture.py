#!/usr/bin/env python3
"""
amf_ecriture.py -- ecriture complete d'un fichier ADF (modele .modelc, maillage .meshc), a partir de valeurs.

Pourquoi : DECA lit les ADF mais ne sait pas les ecrire ; adf_ecriture.py ne sait que faire grandir des tableaux d'un
fichier existant (en laissant les anciennes copies en place). Un modele 3D neuf demande d'ecrire un fichier entier :
les instances (AmfModel ; AmfMeshHeader et AmfMeshBuffers), la table des StringHash, avec la definition des types
(schema) reprise telle quelle d'un fichier du jeu de meme nature.

Disposition, relevee sur les modeles et maillages de cartouches du jeu (2026-12-20) et verifiee par relecture a
l'octet pres (aller-retour, voir verifier_aller_retour) :
  0x00   en-tete de 64 octets : ' FDA', version 4, (nombre, offset) des instances, des types, des StringHash et des
         noms, taille totale, 5 u32 (0, 1, 0, 0, 0 dans les fichiers releves) ;
  0x40   commentaire termine par 0, complete par des 0 jusqu'a un multiple de 8 ;
         puis chaque instance : ses donnees, puis un u32 "tete de chaine", puis des 0 jusqu'a un multiple de 8 ;
         table des instances (24 octets chacune : hash du nom, type, offset absolu, taille, index du nom en u64) ;
         table des types (recopiee du modele) ; table des StringHash (chaine terminee par 0, puis hash en u64, triee
         par hash croissant) ; table des noms (recopiee du modele) ; fin du fichier = taille totale.
  Donnees d'une instance : la structure racine, puis les donnees hors ligne en profondeur d'abord (pour chaque
  membre pointeur, dans l'ordre des membres : son bloc, puis, recursivement, les blocs de ses elements), chaque bloc
  aligne sur 8 par rapport au debut de l'instance (qui est elle-meme alignee sur 8).
  Champs pointeurs (offsets relatifs au debut de l'instance) :
    tableau (Array)      : u32 cible, u32 lien, u32 nombre d'elements, u32 0 ;
    valeur differee      : u32 cible, u32 lien, u32 type de la valeur, u32 0 ;
    chaine (String)      : u32 cible, u32 lien ; le texte, termine par 0, est a la cible.
  Chaine de relocation (adf_ecriture.py) : le lien d'un champ pointeur de cible non nulle est la distance jusqu'au
  suivant, 0 pour le dernier ; un tableau vide (cible 0) n'en fait pas partie. Le u32 ecrit juste apres les donnees
  d'une instance est la position du lien du premier champ pointeur (offset du champ + 4), 0 s'il n'y en a pas :
  12 pour AmfModel et AmfMeshBuffers (premier pointeur en 8), 36 pour AmfMeshHeader (premier pointeur en 32).

Valeurs : celles que donne lire() (= valeur_simple sur la lecture de deca.ff_adf) :
  primitifs : int / float ; structure : dict {membre: valeur} ; tableau ou tableau en ligne : list (bytes pour des
  octets) ; StringHash : str (le texte, hache par hash32 et ajoute a la table) ou int (hash sans texte connu) ;
  enumeration : int ; champ de bits : 0 / 1 ; valeur differee : Differee(type, valeur) ou None.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\amf_ecriture.py verifier <fichier.modelc|.meshc> [...]   (aller-retour a l'octet pres)
"""
import argparse
import io
import struct
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple, Union

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401  (substitut de zugbruecke hors Windows)

HEADER = struct.Struct('<4sIIIIIIIIIIIIIII')     # magic, version, 4 x (nombre, offset), taille, 5 u32
HEADER_SIZE = 0x40
INSTANCE_ENTRY = struct.Struct('<IIIIQ')
ALIGN = 8
STRING_TYPE = 0x8955583e
DEFERRED_TYPE = 0xdefe88ed
META_PRIM, META_STRUCT, META_POINTER, META_ARRAY, META_INLINE, META_STRING, META_BITFIELD, META_ENUM, META_HASH = \
    0, 1, 2, 3, 4, 5, 7, 8, 9


class EAmfEcriture(Exception):
    pass


@dataclass
class Differee:
    """Valeur differee (0xdefe88ed) : structure de type ``type_id``, ecrite hors ligne."""
    type_id: int
    valeur: dict


def _prims():
    from deca import ff_adf as A
    return {A.typedef_u8: '<B', A.typedef_s8: '<b', A.typedef_u16: '<H', A.typedef_s16: '<h', A.typedef_u32: '<I',
            A.typedef_s32: '<i', A.typedef_u64: '<Q', A.typedef_s64: '<q', A.typedef_f32: '<f', A.typedef_f64: '<d'}


def hash32(text: Union[str, bytes]) -> int:
    from deca.hashes import hash32_func
    return int(hash32_func(text.encode('utf-8') if isinstance(text, str) else text))


def _align(n: int, a: int = ALIGN) -> int:
    return (n + a - 1) // a * a


# ---------------------------------------------------------------------------
# Schema : definition des types d'un fichier du jeu, reprise telle quelle
# ---------------------------------------------------------------------------

@dataclass
class Schema:
    version: int
    unknown: Tuple[int, ...]
    comment: bytes
    typedef_count: int
    typedef_bytes: bytes
    name_count: int
    name_bytes: bytes
    names: List[bytes]
    types: dict                   # type_id -> deca.ff_adf.TypeDef

    def name_index(self, name: str) -> int:
        try:
            return self.names.index(name.encode('utf-8'))
        except ValueError:
            raise EAmfEcriture('nom d\'instance "{}" absent de la table des noms du modele'.format(name))


def lire_adf(data: bytes):
    from deca.ff_adf import Adf
    from deca.file import ArchiveFile
    adf = Adf()
    try:
        adf.deserialize(ArchiveFile(io.BytesIO(data)))
    except Exception as e:
        raise EAmfEcriture('ADF illisible ({}: {})'.format(type(e).__name__, e))
    return adf


def schema(data: bytes) -> Schema:
    """Schema d'un fichier du jeu : en-tete, commentaire, table des types et table des noms (octets bruts).
    Refus si les tables ne se suivent pas comme dans les fichiers releves (types, StringHash, noms, fin)."""
    if data[:4] != b' FDA':
        raise EAmfEcriture('pas un fichier ADF (en-tete " FDA" absent)')
    h = HEADER.unpack_from(data, 0)
    version, n_inst, o_inst, n_type, o_type, n_sh, o_sh, n_name, o_name, total = h[1:11]
    if total != len(data):
        raise EAmfEcriture('taille totale {} differente de la taille du fichier {}'.format(total, len(data)))
    if not (o_inst + n_inst * INSTANCE_ENTRY.size == o_type <= o_sh <= o_name <= total):
        raise EAmfEcriture('tables dans un ordre inattendu (instances {}, types {}, StringHash {}, noms {})'.format(
            o_inst, o_type, o_sh, o_name))
    adf = lire_adf(data)
    end = data.index(b'\0', HEADER_SIZE)
    return Schema(version, tuple(h[11:16]), data[HEADER_SIZE:end], n_type, data[o_type:o_sh], n_name,
                  data[o_name:total], [n[1] for n in adf.table_name], dict(adf.map_typedef))


# ---------------------------------------------------------------------------
# Lecture -> valeurs simples
# ---------------------------------------------------------------------------

def valeur_simple(v, types: dict, strings: Dict[int, bytes]):
    """AdfValue (deca.ff_adf) -> valeur simple, celle qu'attend ecrire_instance."""
    from deca.ff_adf import AdfValue
    if v is None:
        return None
    if not isinstance(v, AdfValue):
        raise EAmfEcriture('valeur inattendue : {!r}'.format(v))
    t = v.type_id
    if t == DEFERRED_TYPE:
        inner = v.value
        if inner is None:
            return None
        return Differee(inner.type_id, valeur_simple(inner, types, strings))
    if t == STRING_TYPE:
        return bytes(v.value).decode('utf-8')
    td = types.get(t)
    if td is None:
        return v.value                       # primitif
    m = td.metatype
    if m == META_STRUCT:
        return {k: valeur_simple(x, types, strings) for k, x in v.value.items()}
    if m in (META_ARRAY, META_INLINE):
        val = v.value
        if isinstance(val, (bytes, bytearray)):
            return bytes(val)
        return [valeur_simple(x, types, strings) if isinstance(x, AdfValue) else x for x in val]
    if m == META_HASH:
        s = strings.get(v.value)
        return s.decode('utf-8') if s is not None else int(v.value)
    if m in (META_ENUM, META_BITFIELD):
        return int(v.value)
    raise EAmfEcriture('type 0x{:08x} (metatype {}) non pris en charge'.format(t, m))


def lire(data: bytes) -> Tuple[Schema, List[Tuple[str, int, object]]]:
    """Fichier ADF -> (schema, [(nom de l'instance, type, valeur simple)])."""
    sc = schema(data)
    adf = lire_adf(data)
    strings = {sh.value_hash: sh.value for sh in adf.table_stringhash}
    out = []
    for info, v in zip(adf.table_instance, adf.table_instance_full_values):
        out.append((info.name.decode('utf-8'), info.type_hash, valeur_simple(v, adf.extended_map_typedef, strings)))
    return sc, out


# ---------------------------------------------------------------------------
# Ecriture d'une instance
# ---------------------------------------------------------------------------

class _Instance:
    def __init__(self, types: dict):
        self.types = types
        self.buf = bytearray()
        self.pointers: List[int] = []        # positions des champs pointeurs de cible non nulle
        self.strings: Dict[int, str] = {}    # StringHash rencontres : hash -> texte
        self.prims = _prims()

    def size_of(self, t: int) -> int:
        if t in self.prims:
            return struct.calcsize(self.prims[t])
        if t in (STRING_TYPE,):
            return 8
        if t == DEFERRED_TYPE:
            return 16
        td = self.types.get(t)
        if td is None:
            raise EAmfEcriture('type 0x{:08x} absent du schema'.format(t))
        if td.metatype == META_ARRAY:
            return 16
        return td.size

    def reserve(self, size: int) -> int:
        pos = _align(len(self.buf))
        self.buf += bytes(pos - len(self.buf) + size)
        return pos

    # -- valeurs en ligne --------------------------------------------------
    def put(self, pos: int, t: int, value, later: list, bit_offset: int = 0):
        """Ecrit ``value`` (type ``t``) en ``pos`` ; les blocs hors ligne sont ajoutes a ``later`` (pos, t, valeur)."""
        if t in self.prims:
            struct.pack_into(self.prims[t], self.buf, pos, value)
            return
        if t == STRING_TYPE:
            later.append((pos, t, value))
            return
        if t == DEFERRED_TYPE:
            if value is not None:
                later.append((pos, t, value))
            return
        td = self.types.get(t)
        if td is None:
            raise EAmfEcriture('type 0x{:08x} absent du schema'.format(t))
        m = td.metatype
        if m == META_STRUCT:
            if not isinstance(value, dict):
                raise EAmfEcriture('{} : dictionnaire attendu'.format(td.name.decode()))
            missing = [mb.name_utf8 for mb in td.members if mb.name_utf8 not in value]
            extra = sorted(set(value) - {mb.name_utf8 for mb in td.members})
            if missing or extra:
                raise EAmfEcriture('{} : membres manquants {} / inconnus {}'.format(td.name.decode(), missing, extra))
            for mb in td.members:
                self.put(pos + mb.offset, mb.type_hash, value[mb.name_utf8], later, mb.bit_offset)
        elif m == META_ARRAY:
            n = len(value)
            struct.pack_into('<I', self.buf, pos + 8, n)
            if n:
                later.append((pos, t, value))
        elif m == META_INLINE:
            if len(value) != td.element_length:
                raise EAmfEcriture('{} : {} elements au lieu de {}'.format(td.name.decode(), len(value), td.element_length))
            self.elements(pos, td.element_type_hash, value, later)
        elif m == META_HASH:
            if td.size != 4:
                raise EAmfEcriture('StringHash de {} octets non pris en charge'.format(td.size))
            if isinstance(value, str):
                h = hash32(value)
                self.strings[h] = value
            else:
                h = int(value)
            struct.pack_into('<I', self.buf, pos, h)
        elif m == META_ENUM:
            struct.pack_into('<I', self.buf, pos, int(value))
        elif m == META_BITFIELD:
            fmt = {1: '<B', 2: '<H', 4: '<I', 8: '<Q'}[td.size]
            old = struct.unpack_from(fmt, self.buf, pos)[0]
            struct.pack_into(fmt, self.buf, pos, old | ((int(value) & 1) << bit_offset))
        else:
            raise EAmfEcriture('{} : metatype {} non pris en charge'.format(td.name.decode(), m))

    def elements(self, pos: int, et: int, values, later: list):
        if et in self.prims:
            fmt = self.prims[et]
            if isinstance(values, (bytes, bytearray)):
                if struct.calcsize(fmt) != 1:
                    raise EAmfEcriture('octets donnes pour des elements de {} octets'.format(struct.calcsize(fmt)))
                self.buf[pos:pos + len(values)] = values
            else:
                struct.pack_into('<{}{}'.format(len(values), fmt[1]), self.buf, pos, *values)
            return
        size = self.size_of(et)
        for k, v in enumerate(values):
            self.put(pos + k * size, et, v, later)

    # -- blocs hors ligne, en profondeur d'abord ----------------------------
    def flush(self, later: list):
        for field, t, value in later:
            sub = []
            if t == STRING_TYPE:
                raw = value.encode('utf-8') + b'\0'
                target = self.reserve(len(raw))
                self.buf[target:target + len(raw)] = raw
                struct.pack_into('<I', self.buf, field, target)
            elif t == DEFERRED_TYPE:
                if not isinstance(value, Differee):
                    raise EAmfEcriture('valeur differee attendue (Differee)')
                target = self.reserve(self.size_of(value.type_id))
                self.put(target, value.type_id, value.valeur, sub)
                struct.pack_into('<II', self.buf, field + 8, value.type_id, 0)
                struct.pack_into('<I', self.buf, field, target)
            else:
                td = self.types[t]
                et = td.element_type_hash
                target = self.reserve(self.size_of(et) * len(value))
                self.elements(target, et, value, sub)
                struct.pack_into('<I', self.buf, field, target)
            self.pointers.append(field)
            self.flush(sub)


def ecrire_instance(types: dict, type_id: int, valeur) -> Tuple[bytes, int, Dict[int, str]]:
    """Donnees d'une instance -> (octets, tete de chaine, StringHash utilises)."""
    ins = _Instance(types)
    root = ins.reserve(ins.size_of(type_id))
    later: list = []
    ins.put(root, type_id, valeur, later)
    ins.flush(later)
    ptrs = sorted(ins.pointers)
    for a, b in zip(ptrs, ptrs[1:] + [None]):
        struct.pack_into('<I', ins.buf, a + 4, (b - a) if b is not None else 0)
    head = ptrs[0] + 4 if ptrs else 0
    return bytes(ins.buf), head, ins.strings


# ---------------------------------------------------------------------------
# Fichier complet
# ---------------------------------------------------------------------------

def ecrire(sc: Schema, instances: Sequence[Tuple[str, int, object]],
           strings_en_plus: Optional[Dict[int, str]] = None) -> bytes:
    """Fichier ADF complet : instances [(nom, type, valeur)], schema (types et noms) repris du modele.
    La table des StringHash contient les textes des StringHash ecrits (et ``strings_en_plus``)."""
    out = bytearray(HEADER_SIZE)
    out += sc.comment + b'\0'
    out += bytes(_align(len(out)) - len(out))
    table, strings = [], dict(strings_en_plus or {})
    for name, type_id, valeur in instances:
        data, head, used = ecrire_instance(sc.types, type_id, valeur)
        for h, s in used.items():
            if strings.get(h, s) != s:
                raise EAmfEcriture('collision de hash 0x{:08x} : "{}" et "{}"'.format(h, strings[h], s))
            strings[h] = s
        offset = len(out)
        out += data + struct.pack('<I', head)
        out += bytes(_align(len(out)) - len(out))
        table.append((hash32(name), type_id, offset, len(data), sc.name_index(name)))
    o_inst = len(out)
    for entry in table:
        out += INSTANCE_ENTRY.pack(*entry)
    o_type = len(out)
    out += sc.typedef_bytes
    o_sh = len(out)
    for h in sorted(strings):
        out += strings[h].encode('utf-8') + b'\0' + struct.pack('<Q', h)
    o_name = len(out)
    out += sc.name_bytes
    HEADER.pack_into(out, 0, b' FDA', sc.version, len(table), o_inst, sc.typedef_count, o_type, len(strings), o_sh,
                     sc.name_count, o_name, len(out), *sc.unknown)
    return bytes(out)


def verifier_aller_retour(data: bytes) -> List[str]:
    """Relit un fichier du jeu et le reecrit : doit redonner les memes octets. Renvoie les ecarts (vide si identique)."""
    sc, instances = lire(data)
    adf = lire_adf(data)
    known = {sh.value_hash: sh.value.decode('utf-8') for sh in adf.table_stringhash}
    out = ecrire(sc, instances, known)
    if out == data:
        return []
    diffs = ['taille {} au lieu de {}'.format(len(out), len(data))] if len(out) != len(data) else []
    first = next((k for k, (a, b) in enumerate(zip(out, data)) if a != b), None)
    if first is not None:
        diffs.append('premier octet different en 0x{:x}'.format(first))
    return diffs


def main(argv=None):
    ap = argparse.ArgumentParser(description='Ecriture de fichiers ADF (modeles, maillages) : verification.')
    sub = ap.add_subparsers(dest='cmd', required=True)
    v = sub.add_parser('verifier', help='aller-retour a l\'octet pres sur des fichiers du jeu')
    v.add_argument('fichiers', nargs='+')
    args = ap.parse_args(argv)
    bad = 0
    for p in args.fichiers:
        try:
            diffs = verifier_aller_retour(Path(p).read_bytes())
        except EAmfEcriture as e:
            diffs = ['refus : {}'.format(e)]
        print('{} : {}'.format(p, 'identique' if not diffs else '; '.join(diffs)))
        bad += bool(diffs)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
