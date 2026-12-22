"""
Fabrique des fichiers ADF de test, types compris, dans plusieurs dispositions (DECA ne sait pas ecrire d'ADF).

Disposition lue par deca.ff_adf.Adf.deserialize (voir aussi adf_minimal.py) :
  0x00  ' FDA', u32 version 4, (u32 nombre, u32 offset) des instances, des types, des StringHash et des noms,
        u32 taille totale, 5 u32 inconnus ; 0x40 commentaire termine par 0.
  noms      : nombre x u8 longueur, puis chaque nom suivi d'un octet nul ;
  types     : metatype, size, alignment, type_hash, u64 index du nom, flags, element_type_hash, element_length,
              puis u32 nombre de membres et membres (structure : u64 nom, type, taille, offset, type par defaut,
              u64 valeur par defaut), ou u32 0 ;
  StringHash: chaine terminee par 0, u64 hash ;
  instances : u32 hash du nom, u32 type, u32 offset, u32 taille, u64 index du nom.

Trois dispositions : "tables_avant" (tables puis donnees, comme adf_minimal), "donnees_avant" (donnees puis
tables, comme equipment_stats_ui.bin du jeu) : adf_ecriture doit accepter les deux ; "noms_a_la_fin" (donnees,
instances, types, StringHash, noms : la disposition des .ammotunec du jeu, dont on renomme l'instance).

Chaine de relocation (comme dans le jeu) : dans chaque champ pointeur (en-tete de chaine ou de tableau), le u32 qui
suit la cible est la distance au champ pointeur suivant, 0 a la fin ; un tableau vide (cible 0) n'en fait pas
partie. chain=False ecrit a la place l'ancienne interpretation de DECA (longueur des chaines, flags des tableaux),
pour verifier qu'adf_ecriture refuse une disposition sans chaine.

xlsbook() fabrique une feuille de reglages au format XLSBook (type 0x0b73315d), tel que le lit
deca.export_import_adf : Sheet{Cols, Rows, CellIndex[], Name}, Cell{Type, AttributeIndex, DataIndex},
StringData[], ValueData[], BoolData[], Attribute{FGColorIndex, BGColorIndex}[], ColorData[]. Les cellules
identiques sont partagees, comme dans les fichiers du jeu.
"""
import struct
from typing import Dict, List, Sequence, Tuple, Union

from deca.ff_adf import typedef_f32, typedef_s32, typedef_u8, typedef_u16, typedef_u32, typedef_u64
from deca.hashes import hash32_func

STRING = 0x8955583e
XLSBOOK = 0x0b73315d
T_SHEET, T_CELL, T_ATTR, T_META = 0x5EE71001, 0x5EE71002, 0x5EE71003, 0x5EE71004
A_SHEET, A_CELL, A_STRING, A_F32, A_U8, A_ATTR, A_U32 = (0x5EE72000 + i for i in range(7))


class Types:
    def __init__(self):
        self.names: List[str] = []
        self.specs = []

    def name(self, n: str) -> int:
        if n not in self.names:
            self.names.append(n)
        return self.names.index(n)

    def struct(self, name, type_hash, size, align, members):
        self.name(name)
        for m in members:
            self.name(m[0])
        self.specs.append((1, size, align, type_hash, name, 0, members, 0))

    def array(self, name, type_hash, element, size=16, align=8):
        self.name(name)
        self.specs.append((3, size, align, type_hash, name, element, None, 0))

    def inline_array(self, name, type_hash, element, length, element_size, align=4):
        """Tableau de taille fixe range dans la structure (metatype 4) : DECA lit element_length elements
        a la position du membre, sans en-tete (EquipmentOwned[1024] des sauvegardes)."""
        self.name(name)
        self.specs.append((4, length * element_size, align, type_hash, name, element, None, length))

    def stringhash(self, name, type_hash, size=4):
        self.name(name)
        self.specs.append((9, size, size, type_hash, name, 0x48c5294d, None, 0))

    def pointer(self, name, type_hash, target):
        """Pointeur (metatype 2, 8 octets) vers le type target : DECA lit un u64 et le note sans le suivre."""
        self.name(name)
        self.specs.append((2, 8, 8, type_hash, name, target, None, 0))

    def enum(self, name, type_hash, members):
        """Enumeration (metatype 8, 4 octets) ; members : (nom, valeur), dans l'ordre du fichier."""
        self.name(name)
        for m in members:
            self.name(m[0])
        self.specs.append((8, 4, 4, type_hash, name, 0, list(members), 0))

    def blob(self) -> bytes:
        out = b''
        for metatype, size, align, type_hash, name, element, members, length in self.specs:
            out += struct.pack('<IIII', metatype, size, align, type_hash) + struct.pack('<Q', self.names.index(name))
            out += struct.pack('<III', 0, element, length)
            if members is None:
                out += struct.pack('<I', 0)
                continue
            out += struct.pack('<I', len(members))
            if metatype == 8:
                for mname, value in members:
                    out += struct.pack('<Q', self.names.index(mname)) + struct.pack('<I', value)
                continue
            for mname, mtype, msize, moff in members:
                out += struct.pack('<Q', self.names.index(mname)) + struct.pack('<IIII', mtype, msize, moff, 0)
                out += struct.pack('<Q', 0)
        return out


class Blob:
    """Donnees d'une instance : la structure racine en 0, le reste alloue a la suite."""

    def __init__(self, root_size: int):
        self.b = bytearray(root_size)
        self.ptrs = []                      # champs pointeurs a cible non nulle, pour la chaine

    def pointer(self, pos: int, target: int, second: int = 0):
        """Champ pointeur [u32 cible][u32 lien] ; le lien est ecrit par link() (ou second si pas de chaine)."""
        self.put(pos, '<II', target, second)
        if target:
            self.ptrs.append(pos)

    def link(self):
        """Chaine de relocation : lien = distance au champ pointeur suivant, 0 au dernier."""
        ptrs = sorted(self.ptrs)
        for i, p in enumerate(ptrs):
            self.put(p + 4, '<I', ptrs[i + 1] - p if i + 1 < len(ptrs) else 0)

    def alloc(self, data: bytes, align: int = 4) -> int:
        self.b += b'\0' * ((-len(self.b)) % align)
        pos = len(self.b)
        self.b += data
        return pos

    def put(self, pos: int, fmt: str, *values):
        struct.pack_into(fmt, self.b, pos, *values)


def _align(out: bytearray, n: int):
    out += b'\0' * ((-len(out)) % n)


def build(types: Types, instances: Sequence[Tuple[str, int, bytes]], stringhashes=(), order='tables_avant',
          comment=b'', prefix=b'', trailer=b'') -> bytes:
    """trailer : octets places juste apres les donnees de chaque instance (hors instance), comme le
    04 00 00 00 00 00 qui suit l'instance d'equipment_stats_ui.bin."""
    for name, _t, _d in instances:
        types.name(name)
    names = types.names
    name_table = bytes(len(n) for n in names) + b''.join(n.encode() + b'\0' for n in names)
    typedefs = types.blob()
    sh = b''.join(s + b'\0' + struct.pack('<Q', h) for s, h in stringhashes)

    out = bytearray(b'\0' * 0x40) + comment + b'\0'
    pos = {}

    def tables():
        pos['noms'] = len(out)
        out.extend(name_table)
        _align(out, 4)
        pos['types'] = len(out)
        out.extend(typedefs)
        pos['sh'] = len(out)
        out.extend(sh)
        _align(out, 8)
        pos['instances'] = len(out)
        out.extend(b'\0' * (24 * len(instances)))

    def datas():
        pos['data'] = []
        for _n, _t, d in instances:
            _align(out, 16)
            pos['data'].append(len(out))
            out.extend(d)
            out.extend(trailer)

    if order == 'tables_avant':
        tables()
        datas()
    elif order == 'donnees_avant':
        datas()
        _align(out, 16)
        tables()
    elif order == 'noms_a_la_fin':
        datas()
        _align(out, 8)
        pos['instances'] = len(out)
        out.extend(b'\0' * (24 * len(instances)))
        pos['types'] = len(out)
        out.extend(typedefs)
        pos['sh'] = len(out)
        out.extend(sh)
        pos['noms'] = len(out)
        out.extend(name_table)
    else:
        raise ValueError(order)
    for i, (name, type_hash, d) in enumerate(instances):
        struct.pack_into('<IIII', out, pos['instances'] + 24 * i, int(hash32_func(name.encode())), type_hash,
                         pos['data'][i], len(d))
        struct.pack_into('<Q', out, pos['instances'] + 24 * i + 16, names.index(name))
    struct.pack_into('<4sIIIIIIIIII', out, 0, b' FDA', 4, len(instances), pos['instances'], len(types.specs),
                     pos['types'], len(stringhashes), pos['sh'], len(names), pos['noms'], len(out))
    return bytes(prefix) + bytes(out)


Cell = Union[str, float, bool]


def xlsbook_types() -> Types:
    t = Types()
    t.struct('XLSBook', XLSBOOK, 128, 8, [
        ('Sheet', A_SHEET, 16, 0), ('Cell', A_CELL, 16, 16), ('StringData', A_STRING, 16, 32),
        ('ValueData', A_F32, 16, 48), ('BoolData', A_U8, 16, 64), ('Attribute', A_ATTR, 16, 80),
        ('ColorData', A_U32, 16, 96), ('DateData', A_STRING, 16, 112)])
    t.struct('XLSSheet', T_SHEET, 32, 8, [
        ('Cols', typedef_u32, 4, 0), ('Rows', typedef_u32, 4, 4), ('CellIndex', A_U32, 16, 8), ('Name', STRING, 8, 24)])
    t.struct('XLSCell', T_CELL, 8, 4, [
        ('Type', typedef_u8, 1, 0), ('AttributeIndex', typedef_u16, 2, 2), ('DataIndex', typedef_u32, 4, 4)])
    t.struct('XLSAttribute', T_ATTR, 8, 4, [('FGColorIndex', typedef_u32, 4, 0), ('BGColorIndex', typedef_u32, 4, 4)])
    for name, h, e in (('A[XLSSheet]', A_SHEET, T_SHEET), ('A[XLSCell]', A_CELL, T_CELL), ('A[String]', A_STRING, STRING),
                       ('A[float]', A_F32, typedef_f32), ('A[uint8]', A_U8, typedef_u8),
                       ('A[XLSAttribute]', A_ATTR, T_ATTR), ('A[uint32]', A_U32, typedef_u32)):
        t.array(name, h, e)
    return t


def xlsbook_data(sheets: Sequence[Tuple[str, Sequence[Sequence[Cell]]]], chain: bool = True) -> bytes:
    """Donnees d'instance XLSBook, avec la chaine de relocation (chain=False : longueur des chaines et flags 1
    a la place des liens, l'ancienne lecture de DECA)."""
    strings: List[bytes] = []
    values: List[float] = []
    bools: List[int] = []
    cells: List[Tuple[int, int, int]] = []
    sheet_cells = []

    def idx(lst, v):
        if v not in lst:
            lst.append(v)
        return lst.index(v)

    for name, rows in sheets:
        idx(strings, name.encode())
        ci = []
        for row in rows:
            for v in row:
                if isinstance(v, bool):
                    c = (0, idx(bools, int(v)), 2)
                elif isinstance(v, str):
                    c = (1, idx(strings, v.encode()), 0)
                else:
                    c = (2, idx(values, float(v)), 1)
                ci.append(idx(cells, c))
        sheet_cells.append((name, len(rows[0]) if rows else 0, len(rows), ci))

    b = Blob(128)

    def second_of(text: bytes) -> int:
        return 0 if chain else len(text)

    flags = 0 if chain else 1

    text_pos = {}

    def text(s: bytes) -> int:
        if s not in text_pos:
            text_pos[s] = b.alloc(s + b'\0', 1)
        return text_pos[s]

    def array(root_pos, data: bytes, count: int, align=8):          # donnees alignees sur 8, comme dans le jeu
        off = b.alloc(data, align) if count else 0
        b.pointer(root_pos, off, flags)
        b.put(root_pos + 8, '<II', count, 0)

    sheet_pos = b.alloc(b'\0' * 32 * len(sheet_cells), 8)
    b.pointer(0, sheet_pos, flags)
    b.put(8, '<II', len(sheet_cells), 0)
    for i, (name, cols, nrows, ci) in enumerate(sheet_cells):
        p = sheet_pos + 32 * i
        b.put(p, '<II', cols, nrows)
        array(p + 8, b''.join(struct.pack('<I', x) for x in ci), len(ci))
        b.pointer(p + 24, text(name.encode()), second_of(name.encode()))
    array(16, b''.join(struct.pack('<BxHI', t, a, d) for t, d, a in cells), len(cells))
    headers_pos = b.alloc(b'\0' * 8 * len(strings), 8)
    b.pointer(32, headers_pos, flags)
    b.put(40, '<II', len(strings), 0)
    for i, s in enumerate(strings):
        b.pointer(headers_pos + 8 * i, text(s), second_of(s))
    array(48, b''.join(struct.pack('<f', v) for v in values), len(values))
    array(64, bytes(bools), len(bools))
    array(80, struct.pack('<II', 1, 2) * 3, 3)
    array(96, struct.pack('<II', 0x000000, 0xFFFFFF), 2)
    array(112, b'', 0)                      # tableau vide (cible 0), hors chaine, comme DateData dans le jeu
    if chain:
        b.link()
    return bytes(b.b)


def xlsbook(sheets, order: str = 'tables_avant', extra_instance: bool = False, prefix: bytes = b'',
            chain: bool = True, trailer: bytes = b'') -> bytes:
    """Fichier ADF XLSBook complet ; extra_instance ajoute une seconde instance (structure Meta) placee apres."""
    t = xlsbook_types()
    instances = [('stats', XLSBOOK, xlsbook_data(sheets, chain))]
    if extra_instance:
        t.struct('Meta', T_META, 16, 8, [('Version', typedef_u32, 4, 0), ('Label', STRING, 8, 8)])
        m = Blob(16)
        lab = m.alloc(b'meta_label\0', 1)
        m.put(0, '<I', 7)
        m.pointer(8, lab, 0 if chain else 10)
        instances.append(('meta', T_META, bytes(m.b)))
    return build(t, instances, stringhashes=[(b'equipment_ammo', 0x1122334455667788)], order=order,
                 comment=b'cotw test', prefix=prefix, trailer=trailer)


STATS_SHEETS = [
    ('ammo', [
        ['name', 'class', 'penetration', 'expansion', 'note'],
        ['equipment_ammo_243_sp_01', '2-6', 0.25, 0.75, 'sp'],
        ['equipment_ammo_243_pt_01', '2-6', 0.5, 0.5, 'pt'],
        ['equipment_ammo_762x54r_fmj_01', '3-7', 0.5, 0.5, 'fmj'],
    ]),
    ('weapons', [
        ['name', 'zoom', 'enabled'],
        ['equipment_weapon_ba_rifle_243_01', 1.5, True],
    ]),
]

# Comme la feuille ammo du jeu : deux lignes vides apres les objets (case vide = booleen True, Type 0)
STATS_SHEETS_VIDES = [
    ('ammo', STATS_SHEETS[0][1] + [[True] * 5, [True] * 5]),
    STATS_SHEETS[1],
]


# --- tables de traduction (.stringlookup), types et hash releves dans string_ids.stringlookup du jeu ---
T_SL, T_LANG, T_PAIR, T_LINE, T_SUB, T_SH4 = 0xc7254276, 0xdd2b5629, 0xdee51fbe, 0x1912f7ff, 0xbb6ad12b, 0xc03f64bf
A_LANG, A_PAIR, A_LINE, A_SUB, A_S8 = 0xdd5e6bf8, 0xaa4302de, 0xef187b6f, 0x56aaaf0d, 0x00a1294f


def stringlookup_types() -> Types:
    from deca.ff_adf import typedef_f32, typedef_s8
    t = Types()
    t.struct('StringLookup', T_SL, 32, 8, [('Languages', A_LANG, 16, 0), ('Text', A_S8, 16, 16)])
    t.array('A[LanguageStringLookup]', A_LANG, T_LANG)
    t.struct('LanguageStringLookup', T_LANG, 32, 8, [('SortedPairs', A_PAIR, 16, 0), ('SortedDialogueLines', A_LINE, 16, 16)])
    t.array('A[HashPropertiesPair]', A_PAIR, T_PAIR)
    t.struct('HashPropertiesPair', T_PAIR, 8, 4, [('Hash', typedef_u32, 4, 0), ('TextOffset', typedef_u32, 4, 4)])
    t.array('A[DialogueLine]', A_LINE, T_LINE)
    t.struct('DialogueLine', T_LINE, 40, 8, [
        ('Hash', typedef_u32, 4, 0), ('NameOffset', typedef_u32, 4, 4), ('Subtitles', A_SUB, 16, 8),
        ('FMODEvent', typedef_u32, 4, 24), ('IncomingCall', T_SH4, 4, 28), ('CharacterName', T_SH4, 4, 32),
        ('Flags', typedef_u32, 4, 36)])
    t.array('A[Subtitle]', A_SUB, T_SUB)
    t.struct('Subtitle', T_SUB, 12, 4, [('LineHash', typedef_u32, 4, 0), ('Start', typedef_f32, 4, 4),
                                        ('Duration', typedef_f32, 4, 8)])
    t.stringhash('StringHash_48c5294d_4', T_SH4)
    t.array('A[int8]', A_S8, typedef_s8)
    return t


def stringlookup(entries: Dict[str, Sequence[str]], trailer: bytes = b'\x04\0\0\0', text_last: bool = True) -> bytes:
    """Table de traduction comme string_ids.stringlookup : entries = {cle: [texte par langue]} ; paires triees par
    hash32 de la cle, une ligne de dialogue par cle (sous-titre propre), bloc Text a la fin de l'instance
    (text_last=False : au debut des donnees, pour le cas ou il faut le recopier pour l'allonger)."""
    n_lang = len(next(iter(entries.values())))
    keys = sorted(entries, key=lambda k: int(hash32_func(k.encode())))
    text = bytearray()
    offs: Dict[str, int] = {}

    def put(s: str) -> int:
        if s not in offs:
            offs[s] = len(text)
            text.extend(s.encode('utf-8') + b'\0')
        return offs[s]

    for k in keys:
        put(k)
        for s in entries[k]:
            put(s)
    b = Blob(32)
    text_pos = None if text_last else b.alloc(bytes(text), 8)
    langs = b.alloc(b'\0' * 32 * n_lang, 8)
    b.pointer(0, langs)
    b.put(8, '<II', n_lang, 0)
    for li in range(n_lang):
        lp = langs + 32 * li
        pairs = b.alloc(b''.join(struct.pack('<II', int(hash32_func(k.encode())), offs[entries[k][li]]) for k in keys), 8)
        b.pointer(lp, pairs)
        b.put(lp + 8, '<II', len(keys), 0)
        lines = b.alloc(b'\0' * 40 * len(keys), 8)
        b.pointer(lp + 16, lines)
        b.put(lp + 24, '<II', len(keys), 0)
        for i, k in enumerate(keys):
            h = int(hash32_func(k.encode()))
            sub = b.alloc(struct.pack('<Iff', h, 0.0, -1.0), 8)
            p = lines + 40 * i
            b.put(p, '<II', h, offs[k])
            b.pointer(p + 8, sub)
            b.put(p + 16, '<II', 1, 0)
            b.put(p + 24, '<IIII', 1, 0, 0xdeadbeef, 1219670572)
    if text_last:
        text_pos = b.alloc(bytes(text), 8)           # le bloc Text finit l'instance, comme dans le jeu
    b.pointer(16, text_pos)
    b.put(24, '<II', len(text), 0)
    b.link()
    return build(stringlookup_types(), [('stringlookup', T_SL, bytes(b.b))], order='donnees_avant',
                 comment=b'StringLookup.adf in THP ', trailer=trailer)


LOOKUP_ENTRIES = {
    'equipment_ammo_243_sp_name': ['.243 SOFT-POINT BULLET', 'BALLES À TÊTE MOLLE .243', 'TMG .243 WINCHESTER'],
    'equipment_ammo_243_sp_description': ['Soft-point bullets.', 'Balles à tête molle.', 'Teilmantel.'],
    'equipment_ammo_270_sp_name': ['.270 SOFT-POINT', 'BALLES À TÊTE MOLLE .270', 'TMG .270'],
    'ui_menu_store': ['STORE', 'MAGASIN', 'LADEN'],
}

# les 10 langues du jeu (stringlookup.LANGUES), pour les outils qui attendent un texte par langue du jeu
LANGUES_JEU = ['en', 'fr', 'de', 'es', 'ru', 'pl', 'ja', 'pt', 'cs', 'zh']
LOOKUP_ENTRIES_10 = {k: [v[i] if i < len(v) else '{} ({})'.format(v[0], code) for i, code in enumerate(LANGUES_JEU)]
                     for k, v in LOOKUP_ENTRIES.items()}


# --- reglage balistique (.ammotunec), disposition du jeu : donnees, instances, types, StringHash, noms ---
# Types, hash, tailles et offsets releves dans equipment_ammo_243_sp_01.ammotunec du jeu (2026-10-06).
T_TUNE, A_CLASS, T_CLASS, T_SH_TUNE = 0x5bb59511, 0x4bcce369, 0xf18aface, 0xc03f64bf
T_TRACER, T_TRACER_COLOR, T_PICKUP = 0x3792cf6b, 0x0accbe7a, 0x44a9307e
# valeurs de la .243 SP, a l'octet pres : (membre, offset, format struct, valeur)
TUNE_243_SP = [('max_range', 16, '<f', 1000.0), ('diameter', 20, '<f', 0.0062), ('length', 24, '<f', 0.017),
               ('drag_coefficient', 28, '<f', 0.27979), ('kinetic_energy', 32, '<f', 2618.0), ('mass', 36, '<f', 0.00616),
               ('projectile_penetration', 40, '<f', 0.106935985), ('projectile_damage', 44, '<f', 0.00158776145),
               ('projectile_expansion_rate', 48, '<f', 0.19658), ('projectile_contraction_rate', 52, '<f', 0.02184222),
               ('projectile_max_expansion', 56, '<f', 0.00294869975), ('projectiles_per_shot', 60, '<B', 1),
               ('projectile_entity_spawn_tag', 64, '<I', 0xdeadbeef), ('projectile_model_path', 68, '<I', 0xdeadbeef),
               ('broken_projectile_model_path', 72, '<I', 0xdeadbeef), ('scatter_multiplier', 76, '<f', 1.0),
               ('velocity_deviance', 80, '<f', 0.0)]
TRACER_243_SP = [('enabled', 0, '<B', 0), ('flash_freq', 4, '<f', 0.1), ('radius', 8, '<f', 0.3),
                 ('tracer_scale_factor', 12, '<f', 0.001), ('position_offset', 16, '<f', 0.0)]


def ammotune(instance_name: str, levels=(2, 3, 4, 5, 6), mass: float = 0.00616) -> bytes:
    """Reglage balistique (AmmunitionTuning, 128 octets) avec les types et les valeurs de la .243 SP ; instance
    nommee comme dans le jeu (nom du fichier source tronque a 31 caracteres) ; une chaine StringHash."""
    from deca.ff_adf import typedef_f32 as F32, typedef_u8 as U8
    t = Types()
    t.struct('AmmunitionTuning', T_TUNE, 128, 8,
             [('ammunition_class', A_CLASS, 8, 0)]
             + [(n, {'<f': F32, '<B': U8, '<I': T_SH_TUNE}[f], 4 if f != '<B' else 1, o) for n, o, f, _v in TUNE_243_SP]
             + [('tracer_settings', T_TRACER, 4, 84), ('pickup_settings', T_PICKUP, 4, 116)])
    t.array('A[AmmunitionClass]', A_CLASS, T_CLASS)
    t.struct('AmmunitionClass', T_CLASS, 1, 1, [('level', U8, 1, 0)])
    t.stringhash('StringHash_48c5294d_4', T_SH_TUNE)
    t.struct('Tracer', T_TRACER, 32, 4, [(n, {'<f': F32, '<B': U8}[f], 4, o) for n, o, f, _v in TRACER_243_SP]
             + [('color', T_TRACER_COLOR, 4, 20)])
    t.struct('TracerColor', T_TRACER_COLOR, 12, 4, [('red', F32, 4, 0), ('green', F32, 4, 4), ('blue', F32, 4, 8)])
    t.struct('PickupData', T_PICKUP, 8, 4, [('collision_path', T_SH_TUNE, 4, 0), ('never_break', U8, 1, 4),
                                            ('dog_requires_skill', U8, 1, 5)])
    b = Blob(128)
    for name, off, fmt, value in TUNE_243_SP:
        b.put(off, fmt, mass if name == 'mass' else value)
    for _n, off, fmt, value in TRACER_243_SP:
        b.put(84 + off, fmt, value)
    b.put(84 + 20, '<fff', 0.0, 1.0, 0.0)
    b.put(116, '<IBB', 0xdeadbeef, 0, 1)
    if levels:
        arr = b.alloc(bytes(levels), 8)
        b.pointer(0, arr)
        b.put(8, '<II', len(levels), 0)
    # sans classes (clay_pigeon, 22_hp... dans le jeu) : tableau vide de cible 0, instance sans chaine de relocation
    b.link()
    return build(t, [(instance_name, T_TUNE, bytes(b.b))], stringhashes=[(b'', 0xdeadbeef)], order='noms_a_la_fin',
                 comment=b'AmmunitionTuningSettings_adf.adf in THP')


# ---------------------------------------------------------------------------
# Reglage de tir (.wtunec) : types, hash, tailles et offsets releves dans weapon_rifles_243.wtunec du jeu
# (2026-12-21) : instance de 552 octets, trois tableaux chaines (1, 3 et 8 elements). Les valeurs de degats, recul,
# dispersion, trace et zeroing sont celles de la .243 ; tracer_time_to_live et les decalages de lunette sont
# plausibles mais inventes.
# ---------------------------------------------------------------------------
T_WTUNE, A_BULLETW, T_BULLETW, T_BULLET = 0xdb5ed513, 0x4af64f3b, 0xc098a4b4, 0x8ab0dc0d
T_WBASE, T_RECOIL, T_SCATTER, T_RUMBLE, T_BBASE = 0xecd411a9, 0x581e3d51, 0x55b2d4d2, 0xab9e7ab6, 0x80b04843
T_IA_FLOAT, T_UI = 0xa40b1faa, 0xd67f3cfe
A_ZERO, T_ZERO, A_ZOVR, T_ZOVR, A_ZSCOPE, T_ZSCOPE = 0x90d0833d, 0xdd1c2925, 0x2bf09fbf, 0xdcd38cfb, 0xcdf1e86f, 0xb533ba71
A_SCOPEOFF, T_SCOPEOFF = 0x35c7dc4f, 0x274f7625
ZEROING_243 = [(75.0, 0.043), (150.0, 0.081), (300.0, 0.1533)]
SCOPES_243 = ['iron_sights', 'red_dot', 'scope_2x', 'scope_4x', 'scope_6x', 'scope_9x', 'scope_12x', 'scope_16x']


def armetune(instance_name: str = '0', damage: float = 130.0, velocity: float = 600.0) -> bytes:
    """Reglage de tir (WeaponTuning, 96 octets + tableaux) avec les types et la disposition de la .243."""
    from deca.ff_adf import typedef_f32 as F32, typedef_u8 as U8, typedef_s8 as S8
    t = Types()
    f4 = lambda *names_offsets: [(n, F32, 4, o) for n, o in names_offsets]          # noqa: E731
    t.struct('WeaponTuning', T_WTUNE, 96, 8, [
        ('bullet_weapon', A_BULLETW, 8, 0), ('kinetic_energy', F32, 4, 16), ('trigger_sensitivity', T_IA_FLOAT, 4, 20),
        ('weapon_wobble_modifier', F32, 4, 28), ('weapon_recoil_penalty', F32, 4, 32), ('ZeroingIndex', S8, 1, 36),
        ('ZeroingSettings', A_ZERO, 8, 40), ('HorizontalOffset', F32, 4, 56), ('VerticalOffset', F32, 4, 60),
        ('DepthOffset', F32, 4, 64), ('DefaultWeaponPitch', F32, 4, 68), ('ScopeOffsetSettings', A_SCOPEOFF, 8, 72),
        ('UISettings', T_UI, 4, 88), ('unlimited_ammo', U8, 1, 92)])
    t.array('A[BulletWeaponTunings]', A_BULLETW, T_BULLETW)
    t.struct('BulletWeaponTunings', T_BULLETW, 144, 4, [('tuning', T_BULLET, 4, 0)])
    t.struct('BulletWeaponTuning', T_BULLET, 144, 4, [
        ('base_tuning', T_WBASE, 4, 0), ('bullet_base_tuning', T_BBASE, 4, 108), ('bullet_is_explosive', U8, 1, 140)])
    t.struct('WeaponTuningBase', T_WBASE, 108, 4, f4(
        ('impulse', 0), ('vehicle_damage_factor', 4), ('vehicle_impulse_factor', 8), ('object_damage_factor', 12),
        ('object_impulse_factor', 16), ('damage', 20)) + [
        ('recoil', T_RECOIL, 4, 24), ('scatter', T_SCATTER, 4, 56), ('rumble', T_RUMBLE, 4, 100)])
    t.inline_array('IA[float]', T_IA_FLOAT, F32, 2, 4)
    t.struct('RecoilSettings', T_RECOIL, 32, 4, [('recoil_yaw', T_IA_FLOAT, 4, 0), ('recoil_pitch', T_IA_FLOAT, 4, 8)] + f4(
        ('recoil_first_shot_multiplier', 16), ('recoil_recover_percentage', 20), ('recoil_recover_speed', 24),
        ('recoil_apply_speed', 28)))
    t.struct('ScatterSettings', T_SCATTER, 44, 4, f4(
        ('scatter_minimum', 0), ('scatter_maximum', 4), ('scatter_per_shot', 8), ('scatter_multiplier_movement', 12),
        ('scatter_multiplier_aiming', 16), ('scatter_recover_rate', 20), ('scatter_reset_time', 24)) + [
        ('scatter_clamp_horizontal', T_IA_FLOAT, 4, 28), ('scatter_clamp_vertical', T_IA_FLOAT, 4, 36)])
    t.struct('RumbleSettings', T_RUMBLE, 8, 4, f4(('rumble_time', 0), ('rumble_strength', 4)))
    t.struct('BulletWeaponTuningBase', T_BBASE, 32, 4, f4(
        ('tracer_fire_velocity', 0), ('tracer_fire_length', 4), ('tracer_fire_width', 8), ('tracer_expand_width', 12),
        ('tracer_time_to_live', 16), ('smoke_trail_tile_size', 20)) + [
        ('tracer_per_smoke_trail', U8, 1, 24), ('bullets_per_tracer', U8, 1, 25), ('tracer_texture_type', U8, 1, 26),
        ('gravity_on', U8, 1, 27), ('gravity_strength', F32, 4, 28)])
    t.array('A[ZeroingSettings]', A_ZERO, T_ZERO)
    t.struct('ZeroingSettings', T_ZERO, 48, 8, f4(('zero_distance', 0), ('angle', 4), ('horizontal_angle', 8)) + [
        ('BulletOverrides', A_ZOVR, 8, 16), ('ScopeModifiers', A_ZSCOPE, 8, 32)])
    t.array('A[ZeroingSettingBulletOverride]', A_ZOVR, T_ZOVR)
    t.struct('ZeroingSettingBulletOverride', T_ZOVR, 12, 4, [('BulletName', T_SH_TUNE, 4, 0)] + f4(
        ('Angle', 4), ('HorizontalAngle', 8)))
    t.stringhash('StringHash_48c5294d_4', T_SH_TUNE)
    t.array('A[ZeroingSettingScopeModifier]', A_ZSCOPE, T_ZSCOPE)
    t.struct('ZeroingSettingScopeModifier', T_ZSCOPE, 12, 4, [('ScopeName', T_SH_TUNE, 4, 0)] + f4(
        ('AngleModifier', 4), ('HorizontalAngleModifier', 8)))
    t.array('A[ScopeOffsetSettings]', A_SCOPEOFF, T_SCOPEOFF)
    t.struct('ScopeOffsetSettings', T_SCOPEOFF, 20, 4, [('ScopeNameHash', T_SH_TUNE, 4, 0)] + f4(
        ('HorizontalOffset', 4), ('VerticalOffset', 8), ('DepthOffset', 12), ('WeaponPitch', 16)))
    t.struct('UISettings', T_UI, 4, 4, f4(('reticle_offset_in_fov_fraction', 0)))

    b = Blob(96)
    # un seul BulletWeaponTuning : base_tuning @0, bullet_base_tuning @108, bullet_is_explosive @140
    bullet = bytearray(144)
    struct.pack_into('<6f', bullet, 0, 150.0, 0.0, 0.075, 1.75, 15.0, damage)
    struct.pack_into('<2f2f4f', bullet, 24, -0.075, 0.075, 0.1, 0.15, 1.0, 0.7, 0.19, 2.0)
    struct.pack_into('<7f2f2f', bullet, 56, 0.75, 1.125, 0.5, 2.0, 0.0, 0.1, 2.0, -1.0, 1.0, -1.0, 1.0)
    struct.pack_into('<2f', bullet, 100, 0.2, 1.0)
    struct.pack_into('<6f4Bf', bullet, 108, velocity, 5.0, 0.03, 2.0, 0.0, 5.0, 1, 0, 0, 1, 9.82)
    b.pointer(0, b.alloc(bytes(bullet), 8))
    b.put(8, '<II', 1, 0)
    zero = bytearray(48 * len(ZEROING_243))
    for k, (dist, angle) in enumerate(ZEROING_243):
        struct.pack_into('<3f', zero, 48 * k, dist, angle, 0.0)
    b.pointer(40, b.alloc(bytes(zero), 8))
    b.put(48, '<II', len(ZEROING_243), 0)
    scope = bytearray(20 * len(SCOPES_243))
    for k, name in enumerate(SCOPES_243):
        struct.pack_into('<I4f', scope, 20 * k, int(hash32_func(name.encode())), 0.0, -0.001 * k, 0.185, 0.0)
    b.pointer(72, b.alloc(bytes(scope), 8))
    b.put(80, '<II', len(SCOPES_243), 0)
    b.put(20, '<2f', 0.9, 0.3)                       # trigger_sensitivity
    b.put(28, '<f', 0.9)                             # weapon_wobble_modifier
    b.put(60, '<f', -0.00015)                        # VerticalOffset
    b.link()
    return build(t, [(instance_name, T_WTUNE, bytes(b.b))],
                 stringhashes=[(n.encode(), int(hash32_func(n.encode()))) for n in SCOPES_243],
                 order='noms_a_la_fin', comment=b'WeaponTuning_adf.adf in THP')


# ---------------------------------------------------------------------------
# Placement d'une lunette (.attachtunec, ADF AttachData) : une entree WeaponAttachData par arme (cle = hash32 du nom
# de l'arme, decalages de la lunette, du rail et de l'adaptateur, os d'attache). Types et disposition releves sur
# equipment_sight_rifle_red_dot_01 le 2026-12-22 (instance de 16 + 44 octets par arme, le tableau finit l'instance) ;
# les valeurs de decalage sont inventees.
# ---------------------------------------------------------------------------
T_ATTACH, A_WATT, T_WATT, T_SH_ATT, T_XFORM = 0xdacf55f4, 0xca5bd3a0, 0x634936e1, 0xc03f64bf, 0xb5bb6b1c


def attachtune(weapons=('equipment_weapon_ba_rifle_243_01', 'equipment_weapon_ba_rifle_308_01'),
               instance_name: str = 'equipment_sight_rifle_red_dot_0') -> bytes:
    from deca.ff_adf import typedef_f32 as F32
    t = Types()
    t.struct('AttachData', T_ATTACH, 16, 8, [('Weapons', A_WATT, 8, 0)])
    t.array('A[WeaponAttachData]', A_WATT, T_WATT)
    t.struct('WeaponAttachData', T_WATT, 44, 4, [
        ('WeaponKey', T_SH_ATT, 4, 0), ('ScopeOffset', T_XFORM, 4, 4), ('RailOffset', T_XFORM, 4, 16),
        ('ScopeAdapterOffset', T_XFORM, 4, 28), ('ScopeAttachementBone', T_SH_ATT, 4, 40)])
    t.stringhash('StringHash_48c5294d_4', T_SH_ATT)
    t.struct('ScopeOffsetTransform', T_XFORM, 12, 4, [('X', F32, 4, 0), ('Y', F32, 4, 4), ('Z', F32, 4, 8)])
    bone = int(hash32_func(b'offset'))
    rows = b''.join(struct.pack('<I9fI', int(hash32_func(w.encode())), 0.0, 0.1 + 0.01 * k, -0.12 - 0.01 * k, 0.0,
                                -1.5e-07, 0.00024, 0.0, -1.5e-07, 0.00024, bone) for k, w in enumerate(weapons))
    b = Blob(16)
    b.pointer(0, b.alloc(rows, 8))
    b.put(8, '<II', len(weapons), 0)
    b.link()
    return build(t, [(instance_name, T_ATTACH, bytes(b.b))],
                 stringhashes=[(n.encode(), int(hash32_func(n.encode()))) for n in list(weapons) + ['offset']],
                 order='tables_avant', comment=b'AttachTuningSettings_adf.adf in THP')


# ---------------------------------------------------------------------------
# Modele 3D (.modelc) : seule la table des chaines hachees compte pour les outils (fichiers que charge le modele)
# ---------------------------------------------------------------------------
T_AMF_MODEL = 0xf7c20a69


def modelc(mesh: str, textures: Sequence[str], material: str = 'mtrl_ammo_atlas_01') -> bytes:
    """Modele de cartouche reduit a ce que lisent les outils : ADF de type AmfModel (0xf7c20a69, structure vide ici,
    pas un vrai modele) dont la table des chaines hachees nomme son maillage et ses textures, plus deux chaines qui
    ne sont pas des fichiers (shader "GeneralR2", materiau) ; table triee par hash, comme dans les modeles du jeu."""
    t = Types()
    t.struct('AmfModel', T_AMF_MODEL, 16, 8, [])
    strings = [mesh] + list(textures) + ['GeneralR2', material]
    table = sorted(((s.encode(), int(hash32_func(s.encode()))) for s in strings), key=lambda x: x[1])
    return build(t, [(mesh.rsplit('/', 1)[-1].rsplit('.', 1)[0], T_AMF_MODEL, bytes(16))], stringhashes=table)


# ---------------------------------------------------------------------------
# Sauvegarde du profil (journal 2026-10-03) : PlayerProfileData_22, puis conteneur SAVE / COMP / zlib
# ---------------------------------------------------------------------------
# Releves sur les sauvegardes reelles : EquipmentOwned, EquipmentAmount (en parallele), EquipmentBackPack et
# EquipmentUnlocked sont des tableaux fixes de 1 024 u32 ; InventorySlot = 16 x PPSlot_1 { Slots : A[u32] } ;
# LoadoutInfo.LoadoutData[].LoadoutEquipmentSlot, idem ; WeaponData = 1 024 x PPWeaponData_4.
# INVENTE pour le test (non releve) : les hash des types, l'ordre et les offsets des membres, le contenu de
# PPWeaponData_4 (WeaponHash, KillCount) et le membre LoadoutName.
T_PROFILE, T_SLOT, T_LOADOUT_INFO, T_LOADOUT, T_WEAPON = (0x5AE00001 + i for i in range(5))
IA_EQUIP, IA_SLOTS, IA_WEAPONS, A_LOADOUT = (0x5AE01001 + i for i in range(4))
PROFILE_SLOTS = 16


def profile_types(n_equipment: int, n_weapons: int) -> Tuple[Types, Dict[str, int], int]:
    """Types du profil ; renvoie aussi l'offset de chaque membre et la taille de la structure."""
    t = Types()
    off = {}
    pos = 0
    members = []
    for name, type_hash, size in (('EquipmentOwned', IA_EQUIP, 4 * n_equipment),
                                  ('EquipmentAmount', IA_EQUIP, 4 * n_equipment),
                                  ('EquipmentBackPack', IA_EQUIP, 4 * n_equipment),
                                  ('EquipmentUnlocked', IA_EQUIP, 4 * n_equipment),
                                  ('InventorySlot', IA_SLOTS, 16 * PROFILE_SLOTS),
                                  ('LoadoutInfo', T_LOADOUT_INFO, 16),
                                  ('WeaponData', IA_WEAPONS, 8 * n_weapons)):
        off[name] = pos
        members.append((name, type_hash, size, pos))
        pos += size
    t.struct('PlayerProfileData_22', T_PROFILE, pos, 8, members)
    t.inline_array('equipment[]', IA_EQUIP, typedef_u32, n_equipment, 4)
    t.struct('PPSlot_1', T_SLOT, 16, 8, [('Slots', A_U32, 16, 0)])
    t.array('A[uint32]', A_U32, typedef_u32)
    t.inline_array('PPSlot_1[16]', IA_SLOTS, T_SLOT, PROFILE_SLOTS, 16, 8)
    t.struct('PPLoadoutInfo', T_LOADOUT_INFO, 16, 8, [('LoadoutData', A_LOADOUT, 16, 0)])
    t.array('A[PPLoadoutData_2]', A_LOADOUT, T_LOADOUT)
    t.struct('PPLoadoutData_2', T_LOADOUT, 8 + 16 * PROFILE_SLOTS, 8,
             [('LoadoutName', STRING, 8, 0), ('LoadoutEquipmentSlot', IA_SLOTS, 16 * PROFILE_SLOTS, 8)])
    t.struct('PPWeaponData_4', T_WEAPON, 8, 4, [('WeaponHash', typedef_u32, 4, 0), ('KillCount', typedef_u32, 4, 4)])
    t.inline_array('PPWeaponData_4[]', IA_WEAPONS, T_WEAPON, n_weapons, 8)
    return t, off, pos


def profile(owned: Sequence[Tuple[int, int]], backpack: Sequence[int] = (), unlocked: Sequence[int] = (),
            slots: Dict[int, Sequence[int]] = None, loadouts: Sequence[Tuple[str, Dict[int, Sequence[int]]]] = (),
            weapons: Sequence[Tuple[int, int]] = (), n_equipment: int = 1024, n_weapons: int = 1024,
            instance: str = 'thp_player_profile_adf') -> bytes:
    """Charge utile d'une sauvegarde de profil : prefixe 01 01 00 00 00 puis l'ADF (types dans le fichier).
    owned : (hash, quantite) ranges en tete d'EquipmentOwned / EquipmentAmount ; slots : emplacement (0..15) ->
    hashes ; loadouts : (nom, emplacements) ; weapons : (hash de l'arme, compteur)."""
    t, off, size = profile_types(n_equipment, n_weapons)
    b = Blob(size)

    def u32s(pos, values):
        for i, v in enumerate(values):
            b.put(pos + 4 * i, '<I', v)

    u32s(off['EquipmentOwned'], [h for h, _n in owned])
    u32s(off['EquipmentAmount'], [n for _h, n in owned])
    u32s(off['EquipmentBackPack'], backpack)
    u32s(off['EquipmentUnlocked'], unlocked)

    def slot_array(pos, contents: Dict[int, Sequence[int]]):
        for s, hashes in (contents or {}).items():
            p = pos + 16 * s
            data = b''.join(struct.pack('<I', h) for h in hashes)
            b.pointer(p, b.alloc(data, 8) if hashes else 0)
            b.put(p + 8, '<II', len(hashes), 0)

    slot_array(off['InventorySlot'], slots)
    if loadouts:
        stride = 8 + 16 * PROFILE_SLOTS
        lpos = b.alloc(b'\0' * stride * len(loadouts), 8)
        b.pointer(off['LoadoutInfo'], lpos)
        b.put(off['LoadoutInfo'] + 8, '<II', len(loadouts), 0)
        for i, (name, contents) in enumerate(loadouts):
            p = lpos + stride * i
            b.pointer(p, b.alloc(name.encode() + b'\0', 1))
            slot_array(p + 8, contents)
    for i, (h, kills) in enumerate(weapons):
        b.put(off['WeaponData'] + 8 * i, '<II', h, kills)
    b.link()
    return build(t, [(instance, T_PROFILE, bytes(b.b))], prefix=b'\x01\x01\x00\x00\x00',
                 comment=b'savegamedata_spec_imm.adf in THP')


def save_container(payload: bytes, level: int = 1, save_size=None) -> bytes:
    """Fichier de sauvegarde : 'SAVE', u32 0x0032d3c2, u64 ; 'COMP', u32 0x0101, u64 taille decompressee ; zlib.
    Le u64 de SAVE n'est pas interprete par le lecteur (save_size : valeur ecrite, defaut taille decompressee)."""
    import zlib
    size = len(payload) if save_size is None else save_size
    return (b'SAVE' + struct.pack('<IQ', 0x0032d3c2, size) + b'COMP' + struct.pack('<IQ', 0x0101, len(payload))
            + zlib.compress(payload, level))


# ---------------------------------------------------------------------------
# Population d'animaux (animal_population_N), schema releve le 2026-11-12
# ---------------------------------------------------------------------------

T_POP_RESERVE, T_POP, T_POP_GROUP, T_POP_ANIMAL, T_POP_FLAGS, T_POP_VEC2, T_POP_REPOP = (0x5AE10001 + i
                                                                                         for i in range(7))
A_POP, A_POP_GROUP, A_POP_ANIMAL, A_POP_REPOP, A_POP_U64, A_POP_U8 = (0x5AE11001 + i for i in range(6))


def population_types() -> Types:
    """Tailles et offsets du jeu (AnimalPopulationReserveData_9) ; les hashes de type sont inventes."""
    t = Types()
    t.struct('AnimalPopulationReserveData_9', T_POP_RESERVE, 48, 8,
             [('AlreadyConverted', typedef_u8, 1, 0), ('Populations', A_POP, 16, 8),
              ('HuntingPressureMap', A_POP_U8, 16, 24), ('ReserveSeed', typedef_u32, 4, 40),
              ('AtypicalsCooldownTime', typedef_f32, 4, 44)])
    t.array('A[AnimalPopulationData_8]', A_POP, T_POP)
    t.struct('AnimalPopulationData_8', T_POP, 96, 8,
             [('NameHashId', typedef_u32, 4, 0), ('Groups', A_POP_GROUP, 16, 8),
              ('RepopulateData', A_POP_REPOP, 16, 24), ('InitialTotalScore', typedef_f32, 4, 40),
              ('InitialNumAnimals', typedef_s32, 4, 44), ('Revision', typedef_u32, 4, 48),
              ('GroupToWarrenId', A_POP_U64, 16, 56), ('RepopulationSkipCounter', typedef_f32, 4, 72),
              ('ConditionsFulfilled', A_U32, 16, 80)])
    t.array('A[AnimalGroupData_5]', A_POP_GROUP, T_POP_GROUP)
    t.struct('AnimalGroupData_5', T_POP_GROUP, 48, 8,
             [('SpawnAreadId', typedef_s32, 4, 0), ('NeedZonePathGuids', A_U32, 16, 8),
              ('Animals', A_POP_ANIMAL, 16, 24), ('Id', typedef_u32, 4, 40)])
    t.array('A[uint32]', A_U32, typedef_u32)
    t.array('A[AnimalData_5]', A_POP_ANIMAL, T_POP_ANIMAL)
    t.struct('AnimalData_5', T_POP_ANIMAL, 32, 4,
             [('Gender', typedef_u8, 1, 0), ('Weight', typedef_f32, 4, 4), ('Score', typedef_f32, 4, 8),
              ('FeatureModifiers', T_POP_FLAGS, 1, 12), ('IsScripted', typedef_u8, 1, 13),
              ('VisualVariationSeed', typedef_u32, 4, 16), ('Id', typedef_u32, 4, 20),
              ('MapPosition', T_POP_VEC2, 8, 24)])
    t.struct('animalFeatureModifiers_1', T_POP_FLAGS, 1, 1, [('Flags', typedef_u8, 1, 0)])
    t.struct('Vector2_1', T_POP_VEC2, 8, 4, [('X', typedef_f32, 4, 0), ('Y', typedef_f32, 4, 4)])
    t.array('A[AnimalRepopulateData_1]', A_POP_REPOP, T_POP_REPOP)
    t.struct('AnimalRepopulateData_1', T_POP_REPOP, 12, 4,
             [('Gender', typedef_u8, 1, 0), ('Weight', typedef_f32, 4, 4), ('Score', typedef_f32, 4, 8)])
    t.array('A[uint64]', A_POP_U64, typedef_u64)
    t.array('A[uint8]', A_POP_U8, typedef_u8)
    return t


def population(populations: Sequence[Tuple[int, Sequence[Sequence[Tuple]], Sequence[Tuple[int, float, float]]]],
               seed: int = 2534, pressure: bytes = b'', instance: str = '0') -> bytes:
    """Charge utile d'un fichier animal_population_N : prefixe 01 01 00 00 00 puis l'ADF.
    populations : (NameHashId, groupes, file) ; un groupe est une liste d'animaux
    (genre, poids, score, drapeaux, graine) ; file : entrees (genre, poids, score) de RepopulateData."""
    b = Blob(48)

    def array(pos: int, data: bytes, count: int, align: int = 8) -> int:
        target = b.alloc(data, align) if count else 0
        b.pointer(pos, target)
        b.put(pos + 8, '<II', count, 0)
        return target

    b.put(0, '<B', 1)
    b.put(40, '<If', seed, 0.0)
    array(24, pressure, len(pressure), 1)
    ppos = array(8, b'\0' * (96 * len(populations)), len(populations))
    for i, (name_hash, groups, queue) in enumerate(populations):
        p = ppos + 96 * i
        b.put(p, '<I', name_hash)
        b.put(p + 48, '<I', 6)
        gpos = array(p + 8, b'\0' * (48 * len(groups)), len(groups))
        array(p + 24, b''.join(struct.pack('<B3xff', *e) for e in queue), len(queue), 4)
        for gi, animals in enumerate(groups):
            g = gpos + 48 * gi
            b.put(g, '<i', -(gi + 1))
            data = b''.join(struct.pack('<B3xffBB2xII8x', genre, weight, score, flags, 0, seed_, 0)
                            for genre, weight, score, flags, seed_ in animals)
            array(g + 24, data, len(animals), 4)
    b.link()
    return build(population_types(), [(instance, T_POP_RESERVE, bytes(b.b))], prefix=b'\x01\x01\x00\x00\x00',
                 comment=b'savegamedata_spec_imm.adf in THP')
