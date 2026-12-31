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
import deca.ff_rtpc_write as W  # noqa: E402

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
        raise EArmetune('{} WeaponTuning instance(s) (type 0x{:08x}), 1 expected'.format(len(found), TUNING_TYPE))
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
            raise EArmetune('{}: outside the instance (position {}, {} byte(s))'.format(what, pos, length))

    def walk(type_hash: int, prefix: str, base: int, depth: int):
        td = types.get(type_hash)
        if td is None or td.metatype != META_STRUCT or depth > MAX_DEPTH:
            raise EArmetune('type 0x{:08x}: structure expected'.format(type_hash))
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
                    raise EArmetune('{}: inline array of a type not handled'.format(path))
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
            raise EArmetune('field "{}" given twice'.format(c.chemin))
        wanted[c.chemin] = parse_value(c, text)
    by_path = {c.chemin: c for c in fields}
    start = _start(data, adf, tuning_index(adf))
    out = bytearray(data)
    lines = []
    for path, v in wanted.items():
        c = by_path[path]
        struct.pack_into(c.fmt, out, start + c.offset, v)
        new = struct.unpack_from(c.fmt, out, start + c.offset)[0]
        lines.append('firing: {}: {} -> {}'.format(path, AT._show(c, old_values[path]), AT._show(c, new)))
    result = bytes(out)
    verifier(data, result, wanted)
    return result, lines


def copier_lunettes(data: bytes, modele: bytes, lunettes: Sequence[str], gardees: Sequence[str]) -> Tuple[bytes, List[str]]:
    """Copie dans ``data`` les elements ScopeOffsetSettings qu'a ``modele`` pour ces lunettes (decalage de la lunette sur
    l'arme). Un element de meme lunette est remplace, sinon l'element d'une lunette hors de ``gardees`` est repris,
    sinon le tableau grandit. Renvoie (nouveau fichier, rapport)."""
    def lignes(d):
        adf = decode(d)
        i = tuning_index(adf)
        ed = AE.InstanceEditor(adf, d, i)
        tableau = adf.table_instance_full_values[i].value['ScopeOffsetSettings']
        header, elem_type, taille, _a = ed.array(tableau)
        offset, nombre = ed.array_state(header)
        cle = ed.member(elem_type, 'ScopeNameHash').offset
        rangs = [bytes(ed.buf[offset + k * taille:offset + (k + 1) * taille]) for k in range(nombre)]
        return ed, tableau, offset, taille, rangs, [struct.unpack_from('<I', r, cle)[0] for r in rangs]

    try:
        _e, _t, _o, taille_m, rangs_m, cles_m = lignes(modele)
        ed, tableau, offset, taille, rangs, cles = lignes(data)
        if taille != taille_m:
            raise EArmetune('ScopeOffsetSettings: elements of different sizes')
        garder = {W.name_hash(n) & 0xffffffff for n in gardees}
        voulus, ajouts, report = list(rangs), [], []
        libres = [k for k, c in enumerate(cles) if c not in garder]
        for nom in lunettes:
            h = W.name_hash(nom) & 0xffffffff
            if h not in cles_m:
                report.append('{}: no offset of its own, none copied'.format(nom))
                continue
            rang = rangs_m[cles_m.index(h)]
            if h in cles:
                voulus[cles.index(h)] = rang
            elif libres:
                voulus[libres.pop(0)] = rang
            else:
                ajouts.append(rang)
            report.append('{}: offset on the weapon copied'.format(nom))
        for k, rang in enumerate(voulus):
            ed.buf[offset + k * taille:offset + (k + 1) * taille] = rang
        if ajouts:
            ed.grow(tableau, ajouts)
        out = ed.result()
        if lignes(out)[4] != voulus + ajouts:
            raise EArmetune('check: the scope offsets read back differ')
        avant, apres = lire(data)[0], lire(out)[0]
        if any(avant[k] != apres[k] for k in avant if not k.startswith('ScopeOffsetSettings') and avant[k] == avant[k]):
            raise EArmetune('check: a field outside the scope offsets changed')
    except AE.EAdfEcriture as e:
        raise EArmetune(str(e))
    return out, report


def verifier(old: bytes, new: bytes, wanted: Dict[str, object]):
    """DECA relit le fichier produit : meme taille, memes instances et types, chaque champ vaut la nouvelle valeur
    (arrondie au format) s'il est demande, l'ancienne sinon ; aucun octet change hors des champs demandes ; chaine
    de relocation complete et de meme tete."""
    if len(old) != len(new):
        raise EArmetune('check: size {} instead of {}'.format(len(new), len(old)))
    a, b = decode(old), decode(new)
    if len(a.table_instance) != len(b.table_instance) or len(a.table_typedef) != len(b.table_typedef):
        raise EArmetune('check: instances or types differ')
    ov, fields = lire(old)
    nv, nfields = lire(new)
    if [(c.chemin, c.offset, c.fmt) for c in fields] != [(c.chemin, c.offset, c.fmt) for c in nfields]:
        raise EArmetune('check: fields differ')
    for c in fields:
        expect = wanted.get(c.chemin, ov[c.chemin])
        if c.genre == 'reel' and c.fmt == '<f':
            expect = AT._f32(expect)
        if nv[c.chemin] != expect and not (isinstance(expect, float) and math.isnan(expect)):
            raise EArmetune('check: {} is {} instead of {}'.format(c.chemin, nv[c.chemin], expect))
    i = tuning_index(a)
    start = _start(old, a, i)
    by_path = {c.chemin: c for c in fields}
    allowed = set()
    for path in wanted:
        c = by_path[path]
        allowed.update(range(start + c.offset, start + c.offset + struct.calcsize(c.fmt)))
    changed = {k for k, (x, y) in enumerate(zip(old, new)) if x != y}
    if not changed <= allowed:
        raise EArmetune('check: bytes changed outside the requested fields ({})'.format(sorted(changed - allowed)[:8]))
    try:
        head = AE.verify_chain(a, old, i)
        AE.verify_chain(b, new, i, head[0] if head else None)
    except AE.EAdfEcriture as e:
        raise EArmetune('check: {}'.format(e))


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
        raise SystemExit('ERROR: {}'.format(e))
    print('{}'.format(args.chemin))
    print('Origin: {}'.format(src))
    for c in fields:
        print('  {:<70} {:<14} ({})'.format(c.chemin, AT._show(c, values[c.chemin]), c.genre))
    return 0


if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    sys.exit(main())
