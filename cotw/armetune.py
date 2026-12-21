#!/usr/bin/env python3
"""
armetune.py -- reglage de tir d'une arme (.wtunec, ADF "WeaponTuning") : lecture et modification.

Le .wtunec donne les parametres de tir d'une arme a feu : degats et impulsion, recul, dispersion, vibration de la
manette, trace du projectile (vitesse, gravite), distances de zeroing, decalage de chaque lunette. Les valeurs de
cadence, de rechargement et de poids n'y sont pas (releve du 2026-12-21 : aucune ne figure dans ce fichier).

Format (releve sur weapon_rifles_243.wtunec le 2026-12-21, types dans le fichier) :
  WeaponTuning (96 octets) : bullet_weapon A[BulletWeaponTunings] @0 (1 element : tuning BulletWeaponTuning, 144 octets,
  qui contient base_tuning {impulse, *_factor, damage, recoil, scatter, rumble}, bullet_base_tuning {tracer_*,
  gravity_*} et bullet_is_explosive), kinetic_energy @16, trigger_sensitivity IA[2] @20, weapon_wobble_modifier @28,
  weapon_recoil_penalty @32, ZeroingIndex @36, ZeroingSettings A[] @40 (3 elements), HorizontalOffset..DefaultWeaponPitch
  @56..68, ScopeOffsetSettings A[] @72 (8 elements de 20 octets), UISettings @88, unlimited_ammo @92.

Les champs sont decouverts d'apres les types du fichier, tableaux compris : un element de tableau s'ecrit
"ZeroingSettings[1].angle", un tableau en ligne "recoil_yaw[0]". Un champ se designe par son chemin complet ou par
une fin de chemin unique ("damage", "scatter_minimum", "tracer_fire_velocity").

Modification : seuls les champs de taille fixe (nombre, booleen, hash) s'ecrivent, sur place ; le nombre d'elements
des tableaux ne change pas. Le fichier produit est relu par DECA : chaque champ vaut l'ancienne valeur ou la nouvelle
(arrondie en f32), et aucun autre octet ne change.

Usage (lecture), depuis la racine du depot, environnement virtuel active, DECA ferme :
    python cotw\\armetune.py D:\\dev\\work\\hp editor/entities/hp_weapons/weapon_rifles_01/tuning/weapon_rifles_243.wtunec
"""
import argparse
import math
import struct
import sys
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import adf_ecriture as AE  # noqa: E402
import ammotune as AT  # noqa: E402

TUNING_TYPE = 0xdb5ed513
META_STRUCT, META_ARRAY, META_INLINE_ARRAY, META_STRINGHASH = 1, 3, 4, 9
MAX_DEPTH = 8

Champ = AT.Champ
resolve = AT.resolve
parse_value = AT.parse_value
decode = AT.decode


class EArmetune(AT.EAmmotune):
    """Meme famille d'erreurs que ammotune (resolve et parse_value levent EAmmotune)."""


def tuning_index(adf) -> int:
    found = [i for i, ins in enumerate(adf.table_instance) if ins.type_hash == TUNING_TYPE]
    if len(found) != 1:
        raise EArmetune('{} instance(s) WeaponTuning (type 0x{:08x}), 1 attendue'.format(len(found), TUNING_TYPE))
    return found[0]


def _start(data: bytes, adf, index: int) -> int:
    return AE.adf_base(data) + adf.table_instance[index].offset


def champs(data: bytes, adf) -> List[Champ]:
    """Champs de taille fixe du WeaponTuning, structures et tableaux compris, d'apres les types du fichier.
    Les positions sont relatives au debut de l'instance."""
    index = tuning_index(adf)
    start = _start(data, adf, index)
    size = adf.table_instance[index].size
    types = adf.extended_map_typedef
    formats = AT._formats()
    prims = AE.prim_sizes()
    out: List[Champ] = []

    def check(pos: int, length: int, what: str):
        if pos < 0 or pos + length > size:
            raise EArmetune('{} : hors de l\'instance (position {}, {} octet(s))'.format(what, pos, length))

    def walk(type_hash: int, prefix: str, base: int, depth: int):
        td = types.get(type_hash)
        if td is None or td.metatype != META_STRUCT or depth > MAX_DEPTH:
            raise EArmetune('type 0x{:08x} : structure attendue'.format(type_hash))
        for m in td.members:
            path = prefix + m.name_utf8
            pos = base + m.offset
            if m.type_hash in formats:
                fmt, genre = formats[m.type_hash]
                check(pos, struct.calcsize(fmt), path)
                out.append(Champ(path, pos, fmt, genre))
                continue
            sub = types.get(m.type_hash)
            if sub is None:
                continue
            if sub.metatype == META_STRUCT:
                walk(m.type_hash, path + '.', pos, depth + 1)
            elif sub.metatype == META_STRINGHASH and sub.size == 4:
                check(pos, 4, path)
                out.append(Champ(path, pos, '<I', 'hash'))
            elif sub.metatype == META_INLINE_ARRAY:
                fmt, genre = formats.get(sub.element_type_hash, (None, None))
                if fmt is None:
                    raise EArmetune('{} : tableau en ligne d\'un type non pris en charge'.format(path))
                step = struct.calcsize(fmt)
                for k in range(sub.element_length):
                    check(pos + k * step, step, path)
                    out.append(Champ('{}[{}]'.format(path, k), pos + k * step, fmt, genre))
            elif sub.metatype == META_ARRAY:
                check(pos, 12, path)
                target, _link, count = struct.unpack_from('<III', data, start + pos)
                if count == 0:
                    continue
                esize, _align = AE.type_layout(types, prims, sub.element_type_hash)
                check(target, count * esize, path)
                if sub.element_type_hash in formats:
                    fmt, genre = formats[sub.element_type_hash]
                    out.extend(Champ('{}[{}]'.format(path, k), target + k * esize, fmt, genre) for k in range(count))
                else:
                    for k in range(count):
                        walk(sub.element_type_hash, '{}[{}].'.format(path, k), target + k * esize, depth + 1)

    walk(TUNING_TYPE, '', 0, 0)
    return out


def lire(data: bytes) -> Tuple[Dict[str, object], List[Champ]]:
    """(valeur de chaque champ, champs)."""
    adf = decode(data)
    fields = champs(data, adf)
    start = _start(data, adf, tuning_index(adf))
    return {c.chemin: struct.unpack_from(c.fmt, data, start + c.offset)[0] for c in fields}, fields


def modifier(data: bytes, valeurs: Dict[str, str]) -> Tuple[bytes, List[str]]:
    """Ecrit les valeurs demandees (champ -> texte) sur place ; verifie et renvoie (nouveau fichier, rapport)."""
    adf = decode(data)
    fields = champs(data, adf)
    old_values, _f = lire(data)
    wanted: Dict[str, object] = {}
    for name, text in valeurs.items():
        c = resolve(fields, name)
        if c.chemin in wanted:
            raise EArmetune('champ "{}" donne deux fois'.format(c.chemin))
        wanted[c.chemin] = parse_value(c, text)
    by_path = {c.chemin: c for c in fields}
    start = _start(data, adf, tuning_index(adf))
    out = bytearray(data)
    lines = []
    for path, v in wanted.items():
        c = by_path[path]
        struct.pack_into(c.fmt, out, start + c.offset, v)
        new = struct.unpack_from(c.fmt, out, start + c.offset)[0]
        lines.append('tir : {} : {} -> {}'.format(path, AT._show(c, old_values[path]), AT._show(c, new)))
    result = bytes(out)
    verifier(data, result, wanted)
    return result, lines


def verifier(old: bytes, new: bytes, wanted: Dict[str, object]):
    """DECA relit le fichier produit : meme taille, memes instances et types, chaque champ vaut la nouvelle valeur
    (arrondie au format) s'il est demande, l'ancienne sinon ; aucun octet change hors des champs demandes ; chaine
    de relocation complete et de meme tete."""
    if len(old) != len(new):
        raise EArmetune('verification : taille {} au lieu de {}'.format(len(new), len(old)))
    a, b = decode(old), decode(new)
    if len(a.table_instance) != len(b.table_instance) or len(a.table_typedef) != len(b.table_typedef):
        raise EArmetune('verification : instances ou types differents')
    ov, fields = lire(old)
    nv, nfields = lire(new)
    if [(c.chemin, c.offset, c.fmt) for c in fields] != [(c.chemin, c.offset, c.fmt) for c in nfields]:
        raise EArmetune('verification : champs differents')
    for c in fields:
        expect = wanted.get(c.chemin, ov[c.chemin])
        if c.genre == 'reel' and c.fmt == '<f':
            expect = AT._f32(expect)
        if nv[c.chemin] != expect and not (isinstance(expect, float) and math.isnan(expect)):
            raise EArmetune('verification : {} vaut {} au lieu de {}'.format(c.chemin, nv[c.chemin], expect))
    i = tuning_index(a)
    start = _start(old, a, i)
    by_path = {c.chemin: c for c in fields}
    allowed = set()
    for path in wanted:
        c = by_path[path]
        allowed.update(range(start + c.offset, start + c.offset + struct.calcsize(c.fmt)))
    changed = {k for k, (x, y) in enumerate(zip(old, new)) if x != y}
    if not changed <= allowed:
        raise EArmetune('verification : octets changes hors des champs demandes ({})'.format(sorted(changed - allowed)[:8]))
    try:
        head = AE.verify_chain(a, old, i)
        AE.verify_chain(b, new, i, head[0] if head else None)
    except AE.EAdfEcriture as e:
        raise EArmetune('verification : {}'.format(e))


def main(argv: Sequence[str] = None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    ap = argparse.ArgumentParser(description='Affiche le reglage de tir (.wtunec) d\'une arme.')
    ap.add_argument('projet', help='projet DECA (dossier contenant db\\core.db)')
    ap.add_argument('chemin', help='chemin du .wtunec dans le jeu, ex : editor/entities/hp_weapons/weapon_rifles_01/'
                                   'tuning/weapon_rifles_243.wtunec')
    ap.add_argument('--base', help='dossier au format dropzone (mod construit) ou lire d\'abord les fichiers')
    args = ap.parse_args(argv)
    import _projet
    import cloner_munition as C
    vfs = _projet.open_project(args.projet)
    data, src = C.load(vfs, _projet.base_dir(args.base), args.chemin)
    try:
        values, fields = lire(data)
    except AT.EAmmotune as e:
        raise SystemExit('ERREUR : {}'.format(e))
    print('{}'.format(args.chemin))
    print('Origine : {}'.format(src))
    for c in fields:
        print('  {:<70} {:<14} ({})'.format(c.chemin, AT._show(c, values[c.chemin]), c.genre))
    return 0


if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    sys.exit(main())
