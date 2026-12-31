#!/usr/bin/env python3
"""
Fusionne plusieurs mods au format dropzone : un fichier que plusieurs mods remplacent est recompose a partir du fichier
d'origine du jeu, par contenu, pour garder ce que chacun y change.

  - RTPC (equipment_data.bin, spawn_weapon_defs.bin, .epe...) : noeuds et proprietes, dont les listes de compatibilite ;
  - archives SARC (.ee) : entree par entree, chacune fusionnee a son tour ;
  - string_ids.stringlookup : les cles ajoutees ; equipment_stats_ui.bin : les lignes ajoutees ;
  - .attachtunec (lunettes) : les armes ajoutees ou changees ;
  - tables d'animations (.asb) et automates (.afsmb) du joueur : les jeux d'animations que chaque mod ajoute pour ses
    armes (cadence, gestes), reposes un mod apres l'autre ;
  - autres tables ADF et global.gdcc : octet par octet, si la taille n'a pas change (comme
    bitsawer/thehunter-mod-merger) ;
  - le reste (textures, maillages, pistes .ban) ne se melange pas : un seul mod l'emporte.

Quand deux mods changent la meme chose, le dernier de la liste l'emporte, et le rapport le dit.

Deux mods faits avec COTWed DECA se cumulent mieux en mettant leurs armes et leurs munitions dans un seul fichier de mod
(construire_mod.py) : la fusion sert aux dossiers dont on n'a pas le fichier de mod.

Usage (dans l'environnement virtuel, depuis la racine du depot) :
    python cotw\\fusion_mods.py PROJET MOD1 MOD2 [...] --sortie DOSSIER
"""

import argparse
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import adf_ajouter_ligne as AL  # noqa: E402
import adf_ecriture as AE  # noqa: E402
import animations_arme as AA  # noqa: E402
import automate_arme as AU  # noqa: E402
import cloner_arme as CA  # noqa: E402
import cloner_munition as CM  # noqa: E402
import sarc as S  # noqa: E402
import stringlookup as SL  # noqa: E402
import xlsbook as X  # noqa: E402
import deca.ff_rtpc_write as W  # noqa: E402
from deca.ff_rtpc import k_type_str  # noqa: E402

ADF_MAGIC = b' FDA'
# hors du dropzone : ce que construire_mod.py ecrit a cote
HORS_JEU = ('cotwmod_manifest.json', 'rapport_mod.txt')
CLES_COMPAT = {CM.compat_key(i) for i in range(400)}


class EFusion(Exception):
    pass


@dataclass
class Resultat:
    fichiers: List[Tuple[str, bytes]]
    rapport: List[str]
    conflits: List[str] = field(default_factory=list)

    def chemins(self) -> List[str]:
        return [v for v, _ in self.fichiers]


@dataclass
class _Contexte:
    decode_xls: Optional[Callable[[bytes], object]]
    conflits: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)


def lire_mod(dossier: Path) -> Dict[str, bytes]:
    """{chemin virtuel: contenu} d'un mod : DOSSIER\\dropzone s'il existe, sinon DOSSIER."""
    dossier = Path(dossier).expanduser().resolve()
    if not dossier.is_dir():
        raise EFusion('mod folder not found: {}'.format(dossier))
    racine = dossier / 'dropzone' if (dossier / 'dropzone').is_dir() else dossier
    fichiers = {f.relative_to(racine).as_posix(): f.read_bytes() for f in sorted(racine.rglob('*'))
                if f.is_file() and f.name not in HORS_JEU}
    if not fichiers:
        raise EFusion('no file in {}'.format(racine))
    return fichiers


def fusionner(mods: Sequence[Tuple[str, Dict[str, bytes]]], original: Callable[[str], Optional[bytes]],
              decode_xls: Optional[Callable[[bytes], object]] = None,
              etape: Optional[Callable[[str], None]] = None) -> Resultat:
    """``mods`` : [(nom, {chemin virtuel: contenu})], le dernier l'emporte. ``original`` : chemin virtuel -> fichier du
    jeu, ou None s'il n'existe pas. ``decode_xls`` : lecteur ADF du projet, pour equipment_stats_ui."""
    if len(mods) < 2:
        raise EFusion('at least two mods are needed')
    ctx = _Contexte(decode_xls)
    noms = [n for n, _ in mods]
    rapport = ['Mods, the last one wins a conflict: {}'.format(', '.join(noms))]
    sortie = []
    for chemin in sorted({c for _, f in mods for c in f}):
        versions = [(n, f[chemin]) for n, f in mods if chemin in f]
        if len({d for _, d in versions}) == 1:
            sortie.append((chemin, versions[-1][1]))
            if len(versions) > 1:
                rapport.append('  {}: identical in {}'.format(chemin, ', '.join(n for n, _ in versions)))
            continue
        if etape is not None:
            etape(chemin)
        avant = len(ctx.conflits)
        data = _fusion(chemin, original(chemin), versions, ctx)
        sortie.append((chemin, data))
        rapport.append('  {}: {} of {}'.format(
            chemin, 'merged' if len(ctx.conflits) == avant else 'merged with conflicts',
            ', '.join(n for n, _ in versions)))
    rapport += ['  ' + n for n in ctx.notes]
    rapport += ['', '{} conflict(s):'.format(len(ctx.conflits))] + ['  ' + c for c in ctx.conflits] if ctx.conflits \
        else ['', 'No conflict.']
    return Resultat(sortie, rapport, ctx.conflits)


def _fusion(chemin: str, orig: Optional[bytes], versions: List[Tuple[str, bytes]], ctx: _Contexte) -> bytes:
    """Une version par mod d'un meme fichier (chemin, ou archive!entree) -> un contenu."""
    if orig is not None:                        # un mod qui livre le fichier du jeu tel quel n'y change rien
        versions = [(n, d) for n, d in versions if d != orig] or versions[:1]
    if len({d for _, d in versions}) == 1:
        return versions[-1][1]
    nom = chemin.lower().rsplit('!', 1)[-1]

    def un_seul(pourquoi: str) -> bytes:
        ctx.conflits.append('{}: {}; the whole file of {} is kept, the changes of {} are lost'.format(
            chemin, pourquoi, versions[-1][0], ', '.join(n for n, d in versions[:-1] if d != versions[-1][1])))
        return versions[-1][1]

    if orig is None:
        return un_seul('not a game file and the mods give different contents')
    try:
        if orig[4:8] == b'SARC':
            return _fusion_sarc(chemin, orig, versions, ctx)
        if nom.endswith(('.asb', '.afsmb')):    # animations du joueur : les jeux ajoutes par chaque mod
            remplaces: List[str] = []
            reunir = AA.reunir if nom.endswith('.asb') else AU.reunir
            out = reunir(orig, [d for _, d in versions], remplaces)
            if remplaces:
                ctx.conflits.append('{}: two different versions of the animation set(s) {}; the later mod is kept '
                                    'for these only'.format(chemin, ', '.join(remplaces)))
            return out
        if orig[:4] == W.RTPC_MAGIC:
            return _fusion_rtpc(chemin, orig, versions, ctx)
        if nom.endswith('.stringlookup'):
            return _fusion_textes(chemin, orig, versions, ctx)
        if nom.endswith('equipment_stats_ui.bin') and ctx.decode_xls is not None:
            return _fusion_stats(chemin, orig, versions, ctx)
        if nom.endswith('.attachtunec'):
            return _fusion_lunette(chemin, orig, versions, ctx)
        if (orig[:4] == ADF_MAGIC or nom.endswith('.gdcc')) and all(len(d) == len(orig) for _, d in versions):
            return _fusion_octets(chemin, orig, versions, ctx)
    except Exception as e:                      # fichier inattendu : ne pas perdre toute la fusion
        return un_seul('cannot be merged ({}: {})'.format(type(e).__name__, e))
    return un_seul('this kind of file cannot be mixed')


# ---------------------------------------------------------------------------
# Octets
# ---------------------------------------------------------------------------

def _fusion_octets(chemin, orig, versions, ctx) -> bytes:
    sortie = bytearray(orig)
    auteur: Dict[int, str] = {}
    touches = set()
    for nom, data in versions:
        for i, (a, b) in enumerate(zip(orig, data)):
            if a != b:
                if i in auteur and sortie[i] != b:
                    touches.add((auteur[i], nom))
                sortie[i] = b
                auteur[i] = nom
    for ancien, nouveau in sorted(touches):
        ctx.conflits.append('{}: {} and {} change the same bytes; {} is kept there'.format(
            chemin, ancien, nouveau, nouveau))
    return bytes(sortie)


# ---------------------------------------------------------------------------
# SARC
# ---------------------------------------------------------------------------

def _fusion_sarc(chemin, orig, versions, ctx) -> bytes:
    base = S.parse(orig)
    origine = {e.path: e for e in base.entries}
    archives = [(n, S.parse(d)) for n, d in versions]
    apportees: Dict[str, List[Tuple[str, S.Entry]]] = {}
    for nom, a in archives:
        presentes = set()
        for e in a.entries:
            presentes.add(e.path)
            o = origine.get(e.path)
            if o is None or (o.data, o.length) != (e.data, e.length):
                apportees.setdefault(e.path, []).append((nom, e))
        for p in origine:
            if p not in presentes:
                ctx.notes.append('{}: {} removes {}; kept'.format(chemin, nom, p))

    def choisie(p: str, liste) -> S.Entry:
        if any(e.is_link for _, e in liste):
            if len({(e.data, e.length) for _, e in liste}) > 1:
                ctx.conflits.append('{}!{}: a link and a file, or links of different sizes; {} is kept'.format(
                    chemin, p, liste[-1][0]))
            return liste[-1][1]
        o = origine.get(p)
        data = _fusion('{}!{}'.format(chemin, p), None if o is None else o.data, [(n, e.data) for n, e in liste], ctx)
        return S.Entry(p, data, len(data))

    entrees = [choisie(e.path, apportees[e.path]) if e.path in apportees else e for e in base.entries]
    for p, liste in apportees.items():
        if p in origine:
            continue
        suffixe = '.' + p.rsplit('.', 1)[-1]
        rangs = [i for i, x in enumerate(entrees) if x.path.endswith(suffixe)]
        entrees.insert(rangs[-1] + 1 if rangs else len(entrees), choisie(p, liste))
    return S.reecrire(base.version, entrees, EFusion)


# ---------------------------------------------------------------------------
# RTPC
# ---------------------------------------------------------------------------

def _valeur(p) -> tuple:
    return p.type, bytes(W.prop_value_bytes(p))


def _empreinte(noeud) -> tuple:
    return (noeud.name_hash, tuple((p.name_hash,) + _valeur(p) for p in noeud.prop_table),
            tuple(_empreinte(c) for c in noeud.child_table))


def _enfants(noeud) -> Dict[Tuple[int, int], object]:
    """{(hash, rang parmi les enfants de ce hash): enfant}."""
    vus: Dict[int, int] = {}
    out = {}
    for c in noeud.child_table:
        k = vus.get(c.name_hash, 0)
        vus[c.name_hash] = k + 1
        out[c.name_hash, k] = c
    return out


def _liste(data):
    return data if isinstance(data, (list, tuple)) else None


def _noeud(o, acc, neuf, ou: str, nom: str, ctx: _Contexte):
    """Applique a ``acc`` ce que ``neuf`` change par rapport a ``o``."""
    if acc.name_hash == CM.H_COMPAT:
        _compat(o, acc, neuf, ou, nom, ctx)
        return

    def conflit(quoi: str):
        ctx.conflits.append('{} {}: also changed by another mod; {} is kept'.format(ou, quoi, nom))

    avant = {p.name_hash: p for p in o.prop_table}
    ici = {p.name_hash: p for p in acc.prop_table}
    la = {p.name_hash: p for p in neuf.prop_table}
    for h in list(dict.fromkeys(list(avant) + list(la))):
        a, b, c = avant.get(h), ici.get(h), la.get(h)
        va, vb, vc = (None if p is None else _valeur(p) for p in (a, b, c))
        if vc == va or vc == vb:
            continue
        if c is None:
            if vb != va:
                conflit('property 0x{:08x}'.format(h))
            if b is not None:
                W.node_remove_prop(acc, h)
            continue
        copie = W.clone_node(W.make_node(0, [c])).prop_table[0]
        if vb != va:
            x, y, z = (None if p is None else _liste(p.data) for p in (a, b, c))
            if x is not None and y is not None and z is not None and b.type == c.type \
                    and list(y[:len(x)]) == list(x) and list(z[:len(x)]) == list(x):
                copie.data = list(y) + [v for v in z[len(x):] if v not in y]     # les deux ajoutent a la liste
            else:
                conflit('property 0x{:08x}'.format(h))
        if b is None:
            W.node_add_prop(acc, copie)
        else:
            acc.prop_table[acc.prop_table.index(b)] = copie
            acc.prop_map[h] = copie

    avant, ici, la = _enfants(o), _enfants(acc), _enfants(neuf)
    listes = {h for h, k in avant if k > 0}
    for cle in list(dict.fromkeys(list(avant) + list(la))):
        a, b, c = avant.get(cle), ici.get(cle), la.get(cle)
        ea, eb, ec = (None if n is None else _empreinte(n) for n in (a, b, c))
        if ec == ea or ec == eb:
            continue
        chemin = '{}/0x{:08x}'.format(ou, cle[0])
        if c is None:                                   # retire par ce mod
            if eb == ea:
                CM.remove_child(acc, b)
            else:
                ctx.conflits.append('{}: removed by {} and changed by another mod; kept'.format(chemin, nom))
        elif b is None:
            if a is not None:
                ctx.conflits.append('{}: removed by another mod and changed by {}; kept'.format(chemin, nom))
            W.node_add_child(acc, W.clone_node(c))
        elif a is None and cle[0] in listes:           # deux mods allongent la meme liste
            if ec not in {_empreinte(n) for n in acc.child_table}:
                W.node_add_child(acc, W.clone_node(c))
        else:
            vide = W.make_node(cle[0])
            if a is None and b.name_hash == CM.H_COMPAT:
                vide.name_hash = CM.H_COMPAT
            _noeud(a if a is not None else vide, b, c, chemin, nom, ctx)


def _compat(o, acc, neuf, ou: str, nom: str, ctx: _Contexte):
    """Liste de compatibilite : ses elements sont numerotes, et deux mods prennent le meme numero libre. Ils sont
    reconnus a l'arme qu'ils nomment, et renumerotes."""
    def arme(c):
        p = W.node_get_prop(c, CM.H_EQUIPMENT_NAME)
        return bytes(p.data) if p is not None else _empreinte(c)[1:]

    def textes(n):
        return [bytes(p.data) for p in n.prop_table if p.type == k_type_str and p.name_hash in CLES_COMPAT]

    def libre():
        pris = {c.name_hash for c in acc.child_table} | {p.name_hash for p in acc.prop_table}
        return next(CM.compat_key(i) for i in range(400) if CM.compat_key(i) not in pris)

    avant = {arme(c): c for c in o.child_table}
    ici = {arme(c): c for c in acc.child_table}
    la = {arme(c): c for c in neuf.child_table}
    for k, c in la.items():
        b, a = ici.get(k), avant.get(k)
        contenu = lambda n: None if n is None else _empreinte(n)[1:]
        if contenu(c) == contenu(a) or contenu(c) == contenu(b):
            continue
        copie = W.clone_node(c)
        if b is None:
            copie.name_hash = libre()
            W.node_add_child(acc, copie)
        else:
            if contenu(b) != contenu(a):
                ctx.conflits.append('{}: compatibility entry changed twice; {} is kept'.format(ou, nom))
            copie.name_hash = b.name_hash
            acc.child_table[acc.child_table.index(b)] = copie
    for k in avant:
        if k not in la and k in ici:
            CM.remove_child(acc, ici[k])

    anciens, presents, voulus = textes(o), textes(acc), textes(neuf)
    for v in voulus:
        if v not in anciens and v not in presents:
            W.node_add_prop(acc, W.make_prop(libre(), k_type_str, v))
    for p in list(acc.prop_table):
        if p.type == k_type_str and p.name_hash in CLES_COMPAT and bytes(p.data) in anciens \
                and bytes(p.data) not in voulus:
            W.node_remove_prop(acc, p.name_hash)
    acc.child_map = {c.name_hash: c for c in acc.child_table}
    acc.child_count = len(acc.child_table)


def _fusion_rtpc(chemin, orig, versions, ctx) -> bytes:
    origine = W.rtpc_from_bytes(orig)
    acc = W.rtpc_from_bytes(orig)
    for nom, data in versions:
        neuf = W.rtpc_from_bytes(data)
        if neuf.version != origine.version:
            raise EFusion('{} has another RTPC version'.format(nom))
        _noeud(origine.root_node, acc.root_node, neuf.root_node, chemin, nom, ctx)
    out = W.rtpc_to_binary(acc)
    ecart = W.rtpc_diff(acc, W.rtpc_from_bytes(out))
    if ecart:
        raise EFusion('read back differs: ' + ecart)
    return out


# ---------------------------------------------------------------------------
# Textes et stats
# ---------------------------------------------------------------------------

def _textes(vue) -> Dict[int, tuple]:
    par_langue = [{h: vue.text(t) for h, t in vue.pairs(lang)} for lang in range(vue.n_lang)]
    return {h: tuple(p.get(h) for p in par_langue) for h in {h for p in par_langue for h in p}}


def _fusion_textes(chemin, orig, versions, ctx) -> bytes:
    origine = _textes(SL.Vue(orig))
    lus = [(n, d, SL.Vue(d)) for n, d in versions]
    tous = [(n, d, v, _textes(v)) for n, d, v in lus]
    changent = [x for x in tous if any(x[3].get(h) != t for h, t in origine.items())]
    base = (changent or tous)[-1]                  # seuls les textes ajoutes peuvent etre reportes sur un autre
    for x in changent[:-1]:
        perdus = sum(1 for h, t in origine.items() if x[3].get(h) != t and x[3].get(h) != base[3].get(h))
        if perdus:
            ctx.conflits.append('{}: {} text(s) of the game changed by {} are not carried over; {} is the base'.format(
                chemin, perdus, x[0], base[0]))
    presents = dict(base[3])
    ajouts: Dict[str, SL.Entree] = {}
    for nom, _d, vue, textes in tous:
        noms = None
        for h, t in textes.items():
            if h in origine or presents.get(h) == t:
                continue
            if h in presents:
                ctx.conflits.append('{}: two different texts for one new key; {} is kept'.format(chemin, base[0]))
                continue
            if noms is None:
                noms = {x[0]: vue.text(x[1]) for x in vue.lines(0)}
            cle = noms.get(h)
            if cle is None or SL.key_hash(cle) != h:
                raise EFusion('{}: a new text without its key name'.format(nom))
            ajouts[cle] = SL.Entree(cle, [x if x is not None else '' for x in t])
            presents[h] = t
    if not ajouts:
        return base[1]
    out, plan = SL.add(SL.decode, base[1], list(ajouts.values()))
    SL.verify(SL.decode, base[1], out, plan)
    return out


def _feuilles(ctx, data: bytes):
    livre = AE.plain_values(ctx.decode_xls(data), 0)
    X.require_book(livre)
    return [(bytes(s['Name']).decode('utf-8', 'replace'), X.sheet_rows(livre, i)) for i, s in enumerate(livre['Sheet'])]


def _nommees(lignes) -> Dict[str, list]:
    return {r[0]: r for r in lignes[1:] if r and isinstance(r[0], str) and r[0].strip()}


def _fusion_stats(chemin, orig, versions, ctx) -> bytes:
    """La table du dernier mod, plus les lignes que les autres ajoutent."""
    origine = {nom: _nommees(lignes) for nom, lignes in _feuilles(ctx, orig)}
    base_nom, out = versions[-1]
    for nom, data in versions:
        for feuille, lignes in _feuilles(ctx, data):
            avant = origine.get(feuille, {})
            ici = _nommees(dict(_feuilles(ctx, out))[feuille])
            for cle, ligne in _nommees(lignes).items():
                if cle in avant:
                    if nom != base_nom and ligne != avant[cle] and ligne != ici.get(cle):
                        ctx.conflits.append('{}: row {} changed by {} is not carried over'.format(chemin, cle, nom))
                    continue
                if cle in ici:
                    if ici[cle] != ligne:
                        ctx.conflits.append('{}: two different rows for {}; {} is kept'.format(chemin, cle, base_nom))
                    continue
                # ligne d'origine la plus proche : ses cellules sont reprises, les autres valeurs ecrites
                modele = max((m for m in avant if m in ici),
                             key=lambda m: sum(x == y for x, y in zip(avant[m], ligne)))
                valeurs = {str(c): repr(v) if isinstance(v, float) else str(v)
                           for c, (v, w) in enumerate(zip(ligne, ici[modele])) if c and v != w and v is not None}
                out, _lines = AL.add_rows(ctx.decode_xls, out, [(modele, cle)], sheet=feuille, values=valeurs)
                ici = _nommees(dict(_feuilles(ctx, out))[feuille])
    return out


# ---------------------------------------------------------------------------
# Lunettes
# ---------------------------------------------------------------------------

def _rangs(data: bytes):
    adf = CA.AR.AT.decode(data)
    ed = CA.AR.AE.InstanceEditor(adf, data, 0)
    tableau = adf.table_instance_full_values[0].value['Weapons']
    rangs, cle = CA._weapon_rows(ed, tableau)
    return ed, tableau, {struct.unpack_from('<I', r, cle)[0]: r for r in rangs}, [
        struct.unpack_from('<I', r, cle)[0] for r in rangs]


def _fusion_lunette(chemin, orig, versions, ctx) -> bytes:
    origine = _rangs(orig)[2]
    ed, tableau, ici, ordre = _rangs(orig)
    valeurs = dict(ici)
    for nom, data in versions:
        for cle, rang in _rangs(data)[2].items():
            if rang == origine.get(cle) or rang == valeurs.get(cle):
                continue
            if cle in valeurs and valeurs[cle] != origine.get(cle):
                ctx.conflits.append('{}: the place of one weapon is set twice; {} is kept'.format(chemin, nom))
            valeurs[cle] = rang
    offset, _n = ed.array_state(ed.array(tableau)[0])
    taille = ed.array(tableau)[2]
    for k, cle in enumerate(ordre):
        ed.buf[offset + k * taille:offset + (k + 1) * taille] = valeurs[cle]
    ajouts = [r for cle, r in valeurs.items() if cle not in ici]
    if ajouts:
        ed.grow(tableau, ajouts)
    out = ed.result()
    attendu = [valeurs[c] for c in ordre] + ajouts
    relu = _rangs(out)
    if [relu[2][c] for c in relu[3]] != attendu:
        raise EFusion('the weapons read back differ')
    return out


# ---------------------------------------------------------------------------
# Projet, sortie et ligne de commande
# ---------------------------------------------------------------------------

def lecture_du_jeu(vfs) -> Callable[[str], Optional[bytes]]:
    def lire(chemin: str) -> Optional[bytes]:
        try:
            return _projet.read_by_path(vfs, chemin)
        except SystemExit:                      # fichier que le jeu n'a pas
            return None
    return lire


def construire(vfs, dossiers: Sequence[Path], etape: Optional[Callable[[str], None]] = None) -> Resultat:
    """Fusion des mods de ``dossiers`` (le dernier l'emporte) avec les fichiers du jeu du projet ouvert."""
    from lecteur import FileReader
    mods = []
    for d in dossiers:
        d = Path(d).expanduser().resolve()
        nom = d.parent.name if d.name == 'dropzone' else d.name
        if any(n == nom for n, _ in mods):
            nom = str(d)
        mods.append((nom, lire_mod(d)))
    return fusionner(mods, lecture_du_jeu(vfs), AL.decoder(FileReader(vfs)), etape)


def main(argv: Sequence[str] = None):
    import construire_mod as CMOD
    ap = argparse.ArgumentParser(description='Fusionne des mods au format dropzone ; le dernier l\'emporte.')
    ap.add_argument('projet', help='projet DECA (dossier contenant db\\core.db)')
    ap.add_argument('mods', nargs='+', help='dossiers des mods (leur sous-dossier dropzone est pris s\'il existe)')
    ap.add_argument('--sortie', required=True, help='dossier de sortie ; les fichiers sont ecrits dans SORTIE\\dropzone')
    ap.add_argument('--ecraser', action='store_true', help='remplacer des fichiers deja presents dans la sortie')
    args = ap.parse_args(argv)
    try:
        vfs = _projet.open_project(args.projet)
        resultat = construire(vfs, [Path(m) for m in args.mods], print)
        sortie = Path(args.sortie).expanduser().resolve()
        if any(Path(m).expanduser().resolve() in (sortie, sortie / 'dropzone') for m in args.mods):
            raise EFusion('the output folder cannot be one of the mods')
        print('\n'.join(resultat.rapport + CMOD.ecrire(resultat, sortie, args.ecraser, 'merged')))
    except (EFusion, CMOD.EMod, CM.EClone) as e:
        raise SystemExit('ERROR: {}'.format(e))


if __name__ == '__main__':
    main()
