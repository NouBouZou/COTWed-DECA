#!/usr/bin/env python3
"""
catalogue.py -- les munitions et les armes du jeu, lues dans les fichiers d'origine, pour l'atelier de l'interface.

Pour chaque munition d'equipment_data.bin (categorie ammo) :
  - nom interne, libelle (note), prix (cash_price), locked, DLC (secondary_ids) ;
  - nom et description affiches dans une langue, lus dans string_ids.stringlookup par le hash32 des cles
    display_name et display_description ;
  - armes compatibles (compatibilities/compatibility_N/equipment_name) ;
  - entite (.ee) d'apres spawn_ammunition_defs.bin ;
  - ligne de la feuille ammo d'equipment_stats_ui.bin, et si le jeu la lit (avant la premiere ligne vide, test12 H) ;
  - icone (display_icon) ;
  - reglage balistique (.ammotunec inclus dans l'entite, ammotune.py) : valeur de chaque champ et classes d'animaux.

Disponibilite au magasin, d'apres le releve du 2026-10-01 (256 objets, jeu sans DLC) :
  - jeu de base (secondary_ids = -1) : visible si et seulement si locked != 5 ;
  - DLC : visible seulement si l'un des DLC est possede, ou offert a tous (3 identifiants releves).

Usage (controle), depuis la racine du depot :
    python cotw\\catalogue.py D:\\dev\\work\\hp [--langue fr]
"""
import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402  (installe aussi le substitut de zugbruecke hors Windows)
import cloner_munition as CM  # noqa: E402

import deca.ff_rtpc_write as W  # noqa: E402
from deca.ff_rtpc import k_type_str, k_type_u32  # noqa: E402

H_LOCKED = W.name_hash('locked')
H_SECONDARY_IDS = W.name_hash('secondary_ids')
CATEGORY_AMMO = 'ammo'
CATEGORY_WEAPONS = 'weapons'
STATS_SHEET = 'ammo'
BASE_GAME = '-1'
LOCKED_HIDDEN = 5
# DLC offerts a tous : leurs objets sont visibles sans achat (releve du magasin, 2026-10-01)
FREE_DLC = {'3988076135', '2667029300', '1246326955'}

VISIBLE = 'base game'
HIDDEN = 'hidden (locked = 5)'
DLC = 'DLC'
FREE = 'free DLC'


class ECatalogue(Exception):
    pass


@dataclass
class Item:
    category: str
    name: str
    label: str = ''
    display_name: Optional[str] = None       # dans la langue du catalogue ; None : cle introuvable
    description: Optional[str] = None
    display_key: Optional[str] = None
    description_key: Optional[str] = None
    price: Optional[int] = None
    locked: Optional[int] = None
    dlc: List[str] = field(default_factory=list)
    weapons: List[str] = field(default_factory=list)       # munitions : armes compatibles
    entity: Optional[str] = None                            # munitions : chemin de l'entite (.ee), '/' comme separateur
    stats: Optional[List[object]] = None                    # munitions : ligne de la feuille ammo
    stats_row: Optional[int] = None
    stats_read_by_game: bool = False                         # ligne avant la premiere ligne vide de la feuille
    icon: Optional[str] = None                              # display_icon (chemin du .ddsc, separateurs du jeu)
    ballistics: Optional[Dict[str, object]] = None          # munitions : champ du .ammotunec -> valeur (ammotune.lire)
    classes: Optional[List[int]] = None                     # munitions : classes d'animaux du .ammotunec
    ballistics_fields: List[object] = field(default_factory=list)   # ammotune.Champ, dans l'ordre du fichier
    ballistics_error: Optional[str] = None                  # pourquoi le reglage n'a pas pu etre lu
    tuning: Optional[Dict[str, object]] = None              # armes : champ du .wtunec -> valeur (armetune.lire)
    tuning_fields: List[object] = field(default_factory=list)       # ammotune.Champ, dans l'ordre du fichier
    tuning_error: Optional[str] = None
    listed_by: List[str] = field(default_factory=list)      # armes : objets (munitions, lunettes...) qui la nomment

    @property
    def availability(self) -> str:
        if not self.dlc or self.dlc == [BASE_GAME]:
            return HIDDEN if self.locked == LOCKED_HIDDEN else VISIBLE
        return FREE if any(d in FREE_DLC for d in self.dlc) else DLC

    def shown(self) -> str:
        """Nom affiche, ou nom interne s'il manque."""
        return self.display_name or self.name


@dataclass
class Catalogue:
    language: str
    ammo: List[Item]
    weapons: List[Item]
    stats_header: List[object] = field(default_factory=list)
    stats_first_empty_row: Optional[int] = None
    warnings: List[str] = field(default_factory=list)
    weapon_stats_header: List[object] = field(default_factory=list)      # feuille weapons (charger_armes)

    def find(self, name: str) -> Optional[Item]:
        for it in self.ammo + self.weapons:
            if it.name == name:
                return it
        return None

    def names(self) -> set:
        return {it.name for it in self.ammo + self.weapons}


def _u32(node, h) -> Optional[int]:
    p = W.node_get_prop(node, h)
    return p.data if p is not None and p.type == k_type_u32 else None


def _str(node, h) -> Optional[str]:
    p = W.node_get_prop(node, h)
    return bytes(p.data).decode('utf-8', 'replace') if p is not None and p.type == k_type_str else None


def _dlc(node) -> List[str]:
    child = W.node_get_child(node, H_SECONDARY_IDS)
    if child is None:
        return []
    return [bytes(p.data).decode('utf-8', 'replace') for p in child.prop_table if p.type == k_type_str]


def _weapons(node) -> List[str]:
    compat = W.node_get_child(node, CM.H_COMPAT)
    if compat is None:
        return []
    out = []
    for e in compat.child_table:   # deja tries par cle, donc par position (compatibility_N)
        name = _str(e, CM.H_EQUIPMENT_NAME)
        if name:
            out.append(name)
    return out


def _items(root, category: str) -> List[Item]:
    cat = W.node_get_child(root, W.name_hash(category))
    if cat is None:
        return []
    out = []
    for node in cat.child_table:
        name = _str(node, CM.H_NAME)
        if not name:
            continue
        out.append(Item(category=category, name=name, label=_str(node, CM.H_NOTE) or '',
                        display_key=_str(node, CM.H_DISPLAY_NAME), description_key=_str(node, CM.H_DISPLAY_DESC),
                        price=_u32(node, CM.H_PRICE), locked=_u32(node, H_LOCKED), dlc=_dlc(node),
                        weapons=_weapons(node) if category == CATEGORY_AMMO else [],
                        icon=_str(node, CM.H_DISPLAY_ICON)))
    return out


def _texts(vfs, items: List[Item], language: str, warnings: List[str]):
    import stringlookup as SL
    try:
        vue = SL.Vue(_projet.read_by_path(vfs, SL.STRING_IDS))
    except (SystemExit, SL.EStringLookup) as e:
        warnings.append('noms affiches indisponibles : {}'.format(e))
        return
    lang = SL.language_index(language)
    if lang >= vue.n_lang:
        warnings.append('string_ids n\'a que {} langues'.format(vue.n_lang))
        return
    offsets = dict(vue.pairs(lang))
    for it in items:
        for key_attr, text_attr in (('display_key', 'display_name'), ('description_key', 'description')):
            key = getattr(it, key_attr)
            if key:
                off = offsets.get(SL.key_hash(key))
                setattr(it, text_attr, vue.text(off) if off is not None else None)


def _spawn(vfs, items: List[Item], warnings: List[str], source: str = CM.SPAWN_AMMO):
    try:
        tree = W.rtpc_from_bytes(_projet.read_by_path(vfs, source))
    except SystemExit as e:
        warnings.append('entites indisponibles : {}'.format(e))
        return
    by_name = {}

    def walk(node):
        for c in node.child_table:
            name = _str(c, CM.H_SPAWN_NAME)
            if name:
                by_name[name] = c
            walk(c)

    walk(tree.root_node)
    for it in items:
        node = by_name.get(it.name)
        if node is not None:
            path = _str(node, CM.H_ENTITY)
            it.entity = path.replace('\\', '/') if path else None


def _ballistics(vfs, ammo: List[Item], warnings: List[str]):
    """Reglage balistique de chaque munition qui a une entite : lu dans le .ammotunec inclus dans son .ee."""
    import ammotune as AT
    import sarc as S
    failed = []
    for it in ammo:
        if not it.entity:
            continue
        try:
            _path, it.ballistics, it.classes, it.ballistics_fields = AT.lire_entite(_projet.read_by_path(vfs, it.entity))
        except SystemExit as e:              # _projet.read_by_path : entite absente du projet
            it.ballistics_error = str(e).replace('ERREUR : ', '')
        except (AT.EAmmotune, S.ESarc) as e:
            it.ballistics_error = str(e)
        except Exception as e:               # ADF que DECA ne sait pas lire : la munition reste copiable
            it.ballistics_error = '{} : {}'.format(type(e).__name__, e)
        if it.ballistics_error:
            failed.append(it.name)
    if failed:
        warnings.append('reglage balistique illisible pour {} munition(s) : {}{}'.format(
            len(failed), ', '.join(failed[:5]), '...' if len(failed) > 5 else ''))


def _sheet(vfs, cat: Catalogue, name: str):
    """(lignes, rang de la premiere ligne vide) de la feuille ``name`` d'equipment_stats_ui, ou None (avec un
    avertissement)."""
    import adf_ajouter_ligne as AL
    from lecteur import FileReader
    import xlsbook as X
    try:
        data = _projet.read_by_path(vfs, AL.STATS_UI)
        values = AL.decoder(FileReader(vfs))(data)
    except SystemExit as e:
        cat.warnings.append('equipment_stats_ui indisponible : {}'.format(e))
        return None
    if values is None:
        cat.warnings.append('equipment_stats_ui illisible par DECA')
        return None
    values = values.table_instance_values[0] if hasattr(values, 'table_instance_values') else values
    try:
        X.require_book(values)
    except X.EXls as e:
        cat.warnings.append('equipment_stats_ui : {}'.format(e))
        return None
    sheet = next((i for i, s in enumerate(values['Sheet'])
                  if bytes(s['Name']).decode('utf-8', 'replace') == name), None)
    if sheet is None:
        cat.warnings.append('equipment_stats_ui : pas de feuille "{}"'.format(name))
        return None
    rows = X.sheet_rows(values, sheet)
    return (rows, X.first_empty_row(values, sheet)) if rows else None


def _rows_to(items: List[Item], rows, first_empty: int):
    by_name = {r[0]: (i, r) for i, r in enumerate(rows) if i > 0 and isinstance(r[0], str)}
    for it in items:
        hit = by_name.get(it.name)
        if hit is not None:
            it.stats_row, it.stats = hit
            it.stats_read_by_game = hit[0] < first_empty


def _stats(vfs, cat: Catalogue):
    found = _sheet(vfs, cat, STATS_SHEET)
    if found is None:
        return
    rows, cat.stats_first_empty_row = found
    cat.stats_header = rows[0]
    _rows_to(cat.ammo, rows, cat.stats_first_empty_row)


def charger_reglage(vfs, it: Item) -> Item:
    """Reglage de tir d'une arme, lu dans le .wtunec inclus dans son entite ; ``tuning_error`` dit pourquoi s'il manque.
    A la demande : lire les entites de toutes les armes prendrait une minute."""
    import cloner_arme as CA
    try:
        if not it.entity:
            raise CA.EClone('pas d\'entite dans {}'.format(CM.SPAWN_WEAPON))
        it.tuning, it.tuning_fields = CA.reglage_de(_projet.read_by_path(vfs, it.entity))
        it.tuning_error = None
    except SystemExit as e:              # _projet.read_by_path : entite absente du projet
        it.tuning_error = str(e).replace('ERREUR : ', '')
    except CA.EClone as e:
        it.tuning_error = str(e)
    except Exception as e:               # ADF que DECA ne sait pas lire : l'arme reste copiable
        it.tuning_error = '{} : {}'.format(type(e).__name__, e)
    return it


def _listed_by(root, weapons: List[Item]):
    """Pour chaque arme, les objets dont la liste de compatibilite la nomme (ceux que cloner_arme complete)."""
    by_weapon = {it.name: it for it in weapons}

    def walk(node):
        for item in node.child_table:
            compat = W.node_get_child(item, CM.H_COMPAT)
            if compat is not None:
                named = [_str(c, CM.H_EQUIPMENT_NAME) for c in compat.child_table]
                named += [bytes(p.data).decode('utf-8', 'replace') for p in compat.prop_table if p.type == k_type_str]
                label = _str(item, CM.H_NAME) or '0x{:08x}'.format(item.name_hash)
                for name in dict.fromkeys(named):
                    if name in by_weapon:
                        by_weapon[name].listed_by.append(label)
            walk(item)

    walk(root)


def charger_armes(vfs, cat: Catalogue, etape: Optional[Callable[[str], None]] = None) -> Catalogue:
    """Complete le catalogue pour l'atelier d'armes : entite, stats du magasin et objets compatibles de chaque arme (le
    reglage de tir : charger_reglage)."""
    def step(t):
        if etape is not None:
            etape(t)
    step('spawn_weapon_defs')
    _spawn(vfs, cat.weapons, cat.warnings, CM.SPAWN_WEAPON)
    step('equipment_stats_ui (armes)')
    found = _sheet(vfs, cat, CATEGORY_WEAPONS)
    if found is not None:
        cat.weapon_stats_header = found[0][0]
        _rows_to(cat.weapons, *found)
    step('compatibilites')
    _listed_by(W.rtpc_from_bytes(_projet.read_by_path(vfs, CM.EQUIPMENT_DATA)).root_node, cat.weapons)
    return cat


def charger(vfs, language: str = 'en', etape: Optional[Callable[[str], None]] = None) -> Catalogue:
    """Catalogue des munitions et des armes, lu dans les fichiers d'origine du jeu."""
    def step(t):
        if etape is not None:
            etape(t)
    step('equipment_data')
    tree = W.rtpc_from_bytes(_projet.read_by_path(vfs, CM.EQUIPMENT_DATA))
    cat = Catalogue(language, _items(tree.root_node, CATEGORY_AMMO), _items(tree.root_node, CATEGORY_WEAPONS))
    if not cat.ammo:
        raise ECatalogue('aucune munition dans {} (categorie "{}" absente ?)'.format(CM.EQUIPMENT_DATA, CATEGORY_AMMO))
    step('string_ids ({})'.format(language))
    _texts(vfs, cat.ammo + cat.weapons, language, cat.warnings)
    step('spawn_ammunition_defs')
    _spawn(vfs, cat.ammo, cat.warnings)
    step('reglages balistiques ({} entites)'.format(sum(1 for it in cat.ammo if it.entity)))
    _ballistics(vfs, cat.ammo, cat.warnings)
    step('equipment_stats_ui')
    _stats(vfs, cat)
    return cat


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    ap = argparse.ArgumentParser(description='Liste les munitions du jeu, comme l\'atelier de l\'interface.')
    ap.add_argument('projet', help='projet DECA (dossier contenant db\\core.db)')
    ap.add_argument('--langue', default='en', help='langue des noms affiches (en, fr, de, es, ru, pl, ja, pt, cs, zh)')
    args = ap.parse_args(argv)
    cat = charger(_projet.open_project(args.projet), args.langue)
    for it in cat.ammo:
        print('{:<40} {:<40} {:>6} {:<20} {}'.format(it.name, it.shown()[:40], '' if it.price is None else it.price,
                                                     it.availability, ' '.join(it.weapons)))
    for w in cat.warnings:
        print('ATTENTION : ' + w)
    return 0


if __name__ == '__main__':
    sys.exit(main())
