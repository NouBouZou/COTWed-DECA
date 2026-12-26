#!/usr/bin/env python3
"""
Projet de demonstration : un faux theHunter COTW, scanne par DECA, pour travailler sur l'interface sans le jeu.

Le faux jeu reprend la structure reelle relevee dans le journal de recherche :
  settings/hp_settings/equipment_data.bin    RTPC v2 : categories ammo, weapons, sights ; objets avec
                                             cash_price, locked, secondary_ids, compatibilities/compatibility_N,
                                             display_name et display_description (cles de traduction)
  settings/spawn_ammunition_defs.bin         RTPC v2 : spawn_system/resource_definitions (desc, tags, entity)
  settings/spawn_weapon_defs.bin             idem pour les armes
  editor/entities/hp_weapons/weapon_rifles_01/<arme>.ee  SARC : .epe (CBulletWeaponBase et composants de cartouche :
                                             la Ranger a les siens, la .270 aucun, la 7,62x54R des variantes a evenements)
  settings/hp_settings/equipment_stats_ui.bin ADF XLSBook, disposition et chaine de relocation du jeu ; feuille
                                             ammo terminee par 2 lignes vides, comme dans le jeu (test12 H)
  settings/hp_settings/string_ids.stringlookup ADF StringLookup, 10 langues : noms et descriptions affiches
  editor/entities/.../<munition>.ee          SARC v2 : .fmod_guids, .ammotunec (ADF AmmunitionTuning, instance
                                             nommee comme dans le jeu) et .epe (RTPC CAmmunitionItem)
  textures/ui/items/ammo/<munition>_alpha.ddsc icone AVTX BC3 64 x 32, 7 niveaux (icones du jeu : 640 x 320, 9
                                             niveaux), cartouches dessinees, pointe d'une couleur par munition
  textures/ui/items/ammo/<munition>.dds      image DDS non compressee (onglet Image)
  models/hp_ammunition/ammo_bullet_270_*.modelc  modeles designes par l'entite de la .270 SP (base_model) : ADF
                                             AmfModel reduits a leur table de chaines (maillage .meshc, textures
                                             .ddsc), pas de vrais modeles. Comme dans le jeu, l'entite de la .270 SP
                                             et celles des armes embarquent leurs modeles de cartouche avec ces
                                             fichiers (constat test18)
  settings/demo_notes.txt                    texte (onglet Text)
  + 3 fichiers dont le nom est efface        hashes orphelins (onglet Non-Mapped List)

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\demo_projet.py              cree le projet s'il n'existe pas, affiche son chemin
    python cotw\\demo_projet.py --recreer    le supprime et le recree
    python cotw\\demo_projet.py --dossier D  autre emplacement (par defaut <depot>\\..\\work_demo)

Le projet est cree a cote du vrai (work_demo, pas work) : il ne touche jamais work\\hp.

Avec ces fichiers, toute la chaine de cloner_munition / construire_mod (entite propre, ligne de stats, nom et
description, icone, modele de cartouche) fonctionne sur le portable, sans le jeu. Les valeurs sont inventees, sauf les noms de la .243 SP
dans les 10 langues et les stats des .243 SP et PT (journal de recherche, 2026-10-03).
"""
import argparse
import contextlib
import shutil
import sqlite3
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
# Les fabriques de fichiers sont partagees avec les tests : le projet demo est une fixture, pour un humain.
sys.path.insert(0, str(HERE / 'tests'))

import _projet  # noqa: E402,F401  (substitut de zugbruecke hors Windows)
import faux_projet  # noqa: E402
import adf_fabrique  # noqa: E402
import adf_minimal  # noqa: E402
import texture_fabrique  # noqa: E402
import sarc as S  # noqa: E402
import deca.ff_rtpc_write as W  # noqa: E402
from deca.ff_rtpc import (Rtpc, k_type_str, k_type_u32, k_type_f32, k_type_objid, k_type_event,  # noqa: E402
                          k_type_array_u32, k_type_mat4x4)
from deca.hashes import hash32_func  # noqa: E402
from deca.util import deca_root  # noqa: E402

MARKER = 'cotwed_demo.txt'

# Munitions : (nom, prix, locked, secondary_ids, armes compatibles)
AMMO = [
    ('equipment_ammo_243_sp_01', 0, 1, '-1', ['equipment_weapon_ba_rifle_243_01', 'equipment_weapon_pistol_ss_243_01']),
    ('equipment_ammo_243_pt_01', 45, 0, '-1', ['equipment_weapon_ba_rifle_243_01']),
    ('equipment_ammo_270_sp_01', 52, 1, '-1', ['equipment_weapon_ba_rifle_270_01']),
    ('equipment_ammo_762x54r_sp_01', 77, 3, '1095272277', ['equipment_weapon_ba_rifle_762x54r_01']),
    ('equipment_ammo_762x54r_fmj_01', 80, 5, '1095272277', ['equipment_weapon_ba_rifle_762x54r_01']),
]
WEAPONS = [
    ('equipment_weapon_ba_rifle_243_01', 0, 1, '-1'),
    ('equipment_weapon_pistol_ss_243_01', 620, 0, '-1'),
    ('equipment_weapon_ba_rifle_270_01', 1150, 0, '-1'),
    ('equipment_weapon_ba_rifle_762x54r_01', 1680, 3, '1095272277'),
]
SIGHTS = [('equipment_sight_scope_4x32_01', 300, 0, '-1')]
LANGUAGES = ['en', 'fr', 'de', 'es', 'ru', 'pl', 'ja', 'pt', 'cs', 'zh']   # ordre de string_ids (stringlookup.LANGUES)
# Noms affiches (anglais, francais). Les 8 autres langues reprennent l'anglais, sauf la .243 SP (noms du jeu).
DISPLAY = {
    'equipment_ammo_243_sp_01': ('.243 SOFT-POINT BULLET', 'BALLES À TÊTE MOLLE .243'),
    'equipment_ammo_243_pt_01': ('.243 POLYMER-TIP BULLET', 'BALLES À POINTE POLYMÈRE .243'),
    'equipment_ammo_270_sp_01': ('.270 SOFT-POINT BULLET', 'BALLES À TÊTE MOLLE .270'),
    'equipment_ammo_762x54r_sp_01': ('7.62X54R SOFT-POINT BULLET', 'BALLES À TÊTE MOLLE 7.62X54R'),
    'equipment_ammo_762x54r_fmj_01': ('7.62X54R FULL METAL JACKET', 'BALLES BLINDÉES 7.62X54R'),
    'equipment_weapon_ba_rifle_243_01': ('.243 BOLT-ACTION RIFLE', 'CARABINE À VERROU .243'),
    'equipment_weapon_pistol_ss_243_01': ('.243 SINGLE-SHOT PISTOL', 'PISTOLET À UN COUP .243'),
    'equipment_weapon_ba_rifle_270_01': ('.270 BOLT-ACTION RIFLE', 'CARABINE À VERROU .270'),
    'equipment_weapon_ba_rifle_762x54r_01': ('7.62X54R BOLT-ACTION RIFLE', 'CARABINE À VERROU 7.62X54R'),
    'equipment_sight_scope_4x32_01': ('4X32 SCOPE', 'LUNETTE 4X32'),
}
NAMES_243_SP = ['.243 SOFT-POINT BULLET', 'BALLES À TÊTE MOLLE .243', 'TMG .243 WINCHESTER', 'BALA .243 DE PUNTA BLANDA',
                'ПОЛУОБОЛОЧЕЧНАЯ ПУЛЯ .243', 'POCISK STOŻKOWY .243', '.243ソフトポイント弾',
                'PROJÉTIL .243 DE PONTA MACIA', 'NÁBOJ .243 S MĚKKÝM HROTEM', '.243软尖弹']
# Feuille ammo d'equipment_stats_ui : (portee ?, penetration, expansion, ?, classes, derniere colonne). Valeurs du jeu
# pour les .243 SP et PT ; en-tetes inventes, sauf les morceaux "Penetration", "Expansion" et "Class" (--stat des
# essais test12 a test14). La derniere colonne vaut 'x' pour quelques munitions du jeu, True pour les autres.
STATS = {
    'equipment_ammo_243_sp_01': (150.0, 15.0, 17.0, -1.0, '2;3;4;5;6', 'x'),
    'equipment_ammo_243_pt_01': (150.0, 30.0, 4.0, -1.0, '2;3;4;5;6', 'x'),
    'equipment_ammo_270_sp_01': (175.0, 18.0, 19.0, -1.0, '3;4;5;6;7', 'x'),
    'equipment_ammo_762x54r_sp_01': (160.0, 20.0, 18.0, -1.0, '3;4;5;6;7', True),
    'equipment_ammo_762x54r_fmj_01': (150.0, 30.0, 4.0, -1.0, '3;4;5;6;7', True),
}
STATS_HEADER = ['Name', 'Stat Range', 'Stat Bullet Penetration', 'Stat Bullet Expansion', 'Stat Unknown', 'Class', True]
STATS_EMPTY_ROWS = 2   # lignes vides en fin de feuille ammo, comme dans le jeu : le jeu y arrete la lecture des stats
# Noms effaces apres le scan : ils deviennent des hashes orphelins
ORPHANS = ['hidden/demo_orphan_01.bin', 'hidden/demo_orphan_02.rtpc', 'hidden/demo_orphan_03.bin']


def entity_path(name: str, sep: str = '/') -> str:
    return sep.join(['editor', 'entities', 'hp_weapons', 'ammunition', 'rifles', name + '.ee'])


def display_key(name: str, suffix: str) -> str:
    """Cle de traduction d'un objet du jeu : nom sans le _01 final, puis _name ou _description."""
    return name[:-3] + suffix


def texts_of(name: str) -> dict:
    """{cle: [texte par langue]} du nom et de la description d'un objet."""
    en, fr = DISPLAY[name]
    names = NAMES_243_SP if name == 'equipment_ammo_243_sp_01' else [en, fr] + [en] * (len(LANGUAGES) - 2)
    desc_en = 'Demo item: {}. Synthetic data, not from the game.'.format(en.lower())
    desc_fr = 'Objet de démonstration : {}. Données inventées.'.format(fr.lower())
    return {display_key(name, '_name'): names,
            display_key(name, '_description'): [desc_en, desc_fr] + [desc_en] * (len(LANGUAGES) - 2)}


def rtpc_bytes(root, version: int = 2) -> bytes:
    r = Rtpc()
    r.version = version
    r.root_node = root
    return W.rtpc_to_binary(r)


def item(name: str, price: int, locked: int, dlc: str, children=()):
    return W.make_node(name, [
        W.make_prop('name', k_type_str, name.encode()),
        W.make_prop('note', k_type_str, name.replace('equipment_', '').replace('_', ' ').encode()),
        W.make_prop('display_name', k_type_str, display_key(name, '_name').encode()),
        W.make_prop('display_description', k_type_str, display_key(name, '_description').encode()),
        W.make_prop('cash_price', k_type_u32, price),
        W.make_prop('locked', k_type_u32, locked),
        W.make_prop('capacity_cost', k_type_f32, 0.02),
        W.make_prop('units', k_type_u32, 10),
    ], [W.make_node('secondary_ids', [W.make_prop(0xa4f0837b, k_type_str, dlc.encode())])] + list(children))


def equipment_data() -> bytes:
    ammo = []
    for name, price, locked, dlc, weapons in AMMO:
        compat = W.make_node('compatibilities', [], [
            W.make_node('compatibility_{}'.format(i), [
                W.make_prop('equipment_name', k_type_str, w.encode()),
                W.make_prop('ammunition_slot_index', k_type_u32, 0)])
            for i, w in enumerate(weapons)])
        icon = icon_path(name, '\\')
        node = item(name, price, locked, dlc, [compat])
        W.node_add_prop(node, W.make_prop('display_icon', k_type_str, icon.encode()), position=len(node.prop_table))
        ammo.append(node)
    weapons = [item(*w) for w in WEAPONS]
    sights = [item(*s) for s in SIGHTS]
    root = W.make_node(0, [], [W.make_node('ammo', [], ammo), W.make_node('weapons', [], weapons),
                               W.make_node('sights', [], sights)])
    return rtpc_bytes(root)


def spawn_defs() -> bytes:
    entries = []
    for name, *_ in AMMO:
        cal, kind = name.split('_')[2], name.split('_')[3]
        entries.append(W.make_node(name, [
            W.make_prop('desc', k_type_str, name.encode()),
            W.make_prop('tags', k_type_str, '{},ammo_cal_{},ammo_type_{},ammunition'.format(name, cal, kind).encode()),
            W.make_prop('entity', k_type_str, entity_path(name, '\\').encode()),
            W.make_prop('debug', k_type_str, b'Ammunition')]))
    return rtpc_bytes(W.make_node(0, [], [W.make_node('spawn_system', [], [
        W.make_node('resource_definitions', [], entries)])]))


def stats_ui() -> bytes:
    ammo_rows = [list(STATS_HEADER)]
    for name, *_ in AMMO:
        ammo_rows.append([name] + list(STATS[name]))
    ammo_rows += [[True] * len(STATS_HEADER) for _ in range(STATS_EMPTY_ROWS)]
    weapon_rows = [['name', 'zoom', 'enabled']] + [[w[0], 1.5, True] for w in WEAPONS]
    # disposition et chaine de relocation du vrai fichier (donnees avant les tables, voir adf_ecriture.py)
    return adf_fabrique.xlsbook([('ammo', ammo_rows), ('weapons', weapon_rows)], order='donnees_avant')


def string_ids() -> bytes:
    entries = {}
    for name in DISPLAY:
        entries.update(texts_of(name))
    return adf_fabrique.stringlookup(entries)


# Modeles de cartouche declares par l'entite (base_model), comme la .270 SP du jeu ; les autres prennent celui de l'arme
MODELS = {'equipment_ammo_270_sp_01': ('models/hp_ammunition/ammo_bullet_270_soft.modelc',
                                       'models/hp_ammunition/ammo_bullet_270_empty.modelc')}
# Fichiers d'un modele de cartouche, comme ceux du jeu : textures communes (atlas des munitions, textures neutres) et
# un maillage par modele ; contenus inventes (seuls leurs chemins et leur presence comptent)
CARTRIDGE_TEXTURES = ('models/hp_ammunition/textures/ammo_atlas_01_dif.ddsc',
                      'models/hp_ammunition/textures/ammo_atlas_01_nrm.ddsc',
                      'textures/dummies/dummy_white.ddsc')


def model_files(models) -> list:
    """(chemin, octets) des fichiers de ces modeles, dans l'ordre des entites du jeu : textures, maillages, modeles."""
    models = [m for m in dict.fromkeys(models)]
    meshes = [m[:-len('.modelc')] + '.meshc' for m in models]
    out = [(p, texture_fabrique.icone_ddsc(16, 8, 1, pointe=(40 * k, 80, 120))) for k, p in enumerate(CARTRIDGE_TEXTURES)]
    out += [(p, adf_minimal.build([(p.rsplit('/', 1)[1], 1, 2)], [4])) for p in meshes]
    out += [(m, adf_fabrique.modelc(mesh, CARTRIDGE_TEXTURES)) for m, mesh in zip(models, meshes)]
    return out


IDENTITY = [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]


def model_component(node_hash: int, name: str, point, enabled: int, object_id: int, model=None, show=(), hide=()):
    """CModelAttachementWeaponComponent (entite de munition ou d'arme), proprietes du jeu dans leur ordre (par hash) ;
    point None : composant sans point d'attache (rail, mire) ; base_model en dernier s'il est donne (0xf9dcf6ab, le
    plus grand hash) ; show / hide : evenements d'affichage (variantes de cartouche de certains fusils)."""
    props = [W.make_prop('show_event', k_type_event, list(show)),
             W.make_prop('_class', k_type_str, b'CModelAttachementWeaponComponent'),
             W.make_prop('attachtomesh', k_type_u32, 0), W.make_prop(0x4c834277, k_type_u32, 1),
             W.make_prop(0x511c489f, k_type_u32, 0), W.make_prop('tags', k_type_array_u32, []),
             W.make_prop('attachtowater', k_type_u32, 0), W.make_prop('attachtoground', k_type_u32, 0),
             W.make_prop('weapon_data_index', k_type_u32, 0), W.make_prop('world', k_type_mat4x4, IDENTITY),
             W.make_prop('start_enabled', k_type_u32, enabled), W.make_prop(0xb3dc7024, k_type_u32, 0),
             W.make_prop('enable_with_parent', k_type_u32, 1), W.make_prop('_object_id', k_type_objid, object_id),
             W.make_prop('_class_hash', k_type_u32, W.name_hash('CModelAttachementWeaponComponent')),
             W.make_prop('name', k_type_str, name.encode())]
    if point is not None:
        props.append(W.make_prop(0xdd3acc80, k_type_str, point.encode()))
    props.append(W.make_prop('hide_event', k_type_event, list(hide)))
    if model:
        props.append(W.make_prop('base_model', k_type_str, model.encode()))
    return W.make_node(node_hash, props)


# Composants de cartouche des armes, comme dans le jeu (2026-10-06) : la Ranger a les siens (modele de l'arme), la
# .270 n'en a pas (ses munitions declarent le leur), le pistolet .243 a d'autres points d'attache, la 7,62x54R a des
# variantes commandees par evenements (comme le 12GA semi-auto "type2").
SLUG_EVENT, BUCK_EVENT = 0x75029400, 0xbb4883a5
WEAPON_PARTS = {
    'equipment_weapon_ba_rifle_243_01': [
        (0x49a62396, 'model.bullet_used', 'ammo_used', 'models/hp_ammunition/ammo_bullet_243_empty.modelc', (), ()),
        (0x88c0479a, 'model.bullet_new', 'ammo_reload', 'models/hp_ammunition/ammo_bullet_243_soft.modelc', (), ())],
    'equipment_weapon_pistol_ss_243_01': [
        (0x1a2b3c4d, 'model.bullet_dynamic', 'ammo_bullet', 'models/hp_ammunition/ammo_bullet_243_polymer.modelc', (), ()),
        (0x2b3c4d5e, 'model.used', 'ammo_empty', 'models/hp_ammunition/ammo_bullet_243_empty.modelc', (), ())],
    'equipment_weapon_ba_rifle_270_01': [],
    'equipment_weapon_ba_rifle_762x54r_01': [
        (0x3c4d5e6f, 'slug_01', 'ammo_reload', 'models/hp_ammunition/ammo_bullet_270_soft.modelc', (SLUG_EVENT,), (BUCK_EVENT,)),
        (0x4d5e6f70, 'buck_01', 'ammo_reload', 'models/hp_ammunition/ammo_bullet_270_polymer.modelc', (BUCK_EVENT,), (SLUG_EVENT,))],
}


def weapon_entity_path(name: str, sep: str = '/') -> str:
    return sep.join(['editor', 'entities', 'hp_weapons', 'weapon_rifles_01', name + '.ee'])


def weapon_tuning_path(name: str) -> str:
    return 'editor/entities/hp_weapons/weapon_rifles_01/tuning/{}.wtunec'.format(name)


def weapon_entity(name: str) -> bytes:
    """Entite .ee d'une arme : SARC v2 avec un .epe (RTPC v1) : objet CBulletWeaponBase, un composant de rail sans
    point d'attache, et ses composants de cartouche (WEAPON_PARTS) ; puis son reglage de tir (.wtunec)."""
    oid = 0xffff000000000000 | int(hash32_func(name.encode()))
    parts = [model_component(0xe1995a19, 'model.rail', None, 1, oid ^ 0x3333, 'models/hp_weapons/demo_rail.modelc')]
    parts += [model_component(h, n, point, 1, oid ^ (k + 0x4444), model, show, hide)
              for k, (h, n, point, model, show, hide) in enumerate(WEAPON_PARTS[name])]
    epe = rtpc_bytes(W.make_node(0, [], [W.make_node(name, [
        W.make_prop('_class', k_type_str, b'CBulletWeaponBase'),
        W.make_prop('base_model', k_type_str, b'models/hp_weapons/demo_rifle_body.modelc'),
        W.make_prop('_object_id', k_type_objid, oid),
        W.make_prop('tuning_file', k_type_str, (weapon_tuning_path(name)[:-1]).encode())], parts)]), version=1)
    path = weapon_entity_path(name)[:-3] + '.epe'
    # comme la Ranger du jeu : les modeles de cartouche de ses composants sont embarques dans l'entite
    embedded = model_files(model for _h, _n, _p, model, _s, _e in WEAPON_PARTS[name])
    tuning = adf_fabrique.armetune()
    data, _ = S.build(S.Sarc(2, [S.Entry(p, d, len(d)) for p, d in embedded] +
                             [S.Entry(path, epe, len(epe)), S.Entry(weapon_tuning_path(name), tuning, len(tuning))]))
    return data


def spawn_weapon_defs() -> bytes:
    entries = [W.make_node(name, [
        W.make_prop('desc', k_type_str, name.encode()),
        W.make_prop('tags', k_type_str, '{},rifle,weapon'.format(name).encode()),
        W.make_prop('entity', k_type_str, weapon_entity_path(name, '\\').encode()),
        W.make_prop('debug', k_type_str, b'Weapon')]) for name, *_ in WEAPONS]
    return rtpc_bytes(W.make_node(0, [], [W.make_node('spawn_system', [], [
        W.make_node('resource_definitions', [], entries)])]))


def entity(name: str) -> bytes:
    """Entite .ee d'une munition, comme celle de la .243 SP : un SARC v2 avec .fmod_guids, .ammotunec (ADF, instance
    nommee d'apres le fichier source tronque a 31 caracteres) et .epe (RTPC v1 : CAmmunitionItem avec item_id,
    tuning_file sans le c final, _object_id, et ses composants fresh_round / empty_casing ; base_model selon MODELS)."""
    base = 'editor/entities/hp_weapons/ammunition/rifles/' + name
    oid = 0xffff000000000000 | int(hash32_func(name.encode()))
    fresh, used = MODELS.get(name, (None, None))
    epe = rtpc_bytes(W.make_node(0, [], [W.make_node('CAmmunitionItem', [
        W.make_prop('_class', k_type_str, b'CAmmunitionItem'),
        W.make_prop('item_id', k_type_str, name.encode()),
        W.make_prop('item_category', k_type_u32, 0),
        W.make_prop('tuning_file', k_type_str, (base + '.ammotune').encode()),
        W.make_prop('_object_id', k_type_objid, oid)], [
        model_component(0x41a67c61, 'fresh_round', 'ammo_reload', 1, oid ^ 0x1111, fresh),
        model_component(0x7621ba14, 'empty_casing', 'ammo_used', 0, oid ^ 0x2222, used)])]), version=1)
    classes = [int(c) for c in STATS[name][4].split(';')]
    tune = adf_fabrique.ammotune((name + '.ammotune')[:31], levels=classes)
    # comme les munitions du jeu qui declarent base_model : leurs modeles embarques, avant le reglage (constat test18)
    embedded = model_files([fresh, used]) if fresh else []
    data, _ = S.build(S.Sarc(2, [S.Entry(base + '.fmod_guids', b'\x01\x02\x03\x04\x05\x06\x07\x08', 8)]
                             + [S.Entry(p, d, len(d)) for p, d in embedded]
                             + [S.Entry(base + '.ammotunec', tune, len(tune)),
                                S.Entry(base + '.epe', epe, len(epe))]))
    return data


# Icones des munitions (.ddsc, BC3, 64 x 32 : forme de celles du jeu en plus petit), une couleur de pointe chacune
ICON_TIPS = [(220, 30, 30), (30, 90, 220), (230, 200, 30), (150, 40, 200), (30, 190, 190)]


def icon_path(name: str, sep: str = '/') -> str:
    return sep.join(['textures', 'ui', 'items', 'ammo', name + '_alpha.ddsc'])


def dds_rgba(width: int = 64, height: int = 64) -> bytes:
    """DDS non compresse 32 bits (A8R8G8B8) : degrade, pour tester l'onglet Image sans bibliotheque C++."""
    header = struct.pack('<4sIIIIIII', b'DDS ', 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x8, height, width, width * 4, 0, 1)
    header += b'\0' * 44
    header += struct.pack('<IIIIIIII', 32, 0x41, 0, 32, 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000)
    header += struct.pack('<IIIII', 0x1000, 0, 0, 0, 0)
    pixels = bytearray()
    for y in range(height):
        for x in range(width):
            pixels += bytes((x * 4 & 0xFF, y * 4 & 0xFF, 0x80, 0xFF))  # B, G, R, A
    return header + bytes(pixels)


def orphan_rtpc() -> bytes:
    return rtpc_bytes(W.make_node(0, [W.make_prop(0x4923c2e2, k_type_u32, 7)]), version=1)


def files():
    out = [
        ('settings/hp_settings/equipment_data.bin', equipment_data()),
        ('settings/spawn_ammunition_defs.bin', spawn_defs()),
        ('settings/hp_settings/equipment_stats_ui.bin', stats_ui()),
        ('settings/hp_settings/string_ids.stringlookup', string_ids()),
        ('settings/demo_notes.txt', 'COTWed DECA demo project.\nNo game data here: every file is synthetic.\n'.encode()),
    ]
    for name, *_ in AMMO:
        out.append((entity_path(name), entity(name)))
    out.append(('textures/ui/items/ammo/equipment_ammo_243_sp_01_alpha.dds', dds_rgba()))
    for (name, *_), tip in zip(AMMO, ICON_TIPS):
        out.append((icon_path(name), texture_fabrique.icone_ddsc(pointe=tip)))
    out.append(('settings/spawn_weapon_defs.bin', spawn_weapon_defs()))
    for name, *_ in WEAPONS:
        out.append((weapon_entity_path(name), weapon_entity(name)))
    models = dict(model_files(sorted({p for pair in MODELS.values() for p in pair})))
    for path in sorted({p for pair in MODELS.values() for p in pair}):
        out.append((path, models[path]))       # aussi hors entite (les fichiers du modele sont dans l'entite)
    out += [(ORPHANS[0], b'\x13\x37\x00\x00' + b'\0' * 60),
            (ORPHANS[1], orphan_rtpc()),
            (ORPHANS[2], bytes(range(256)))]
    return out


def default_root() -> Path:
    return Path(deca_root()).resolve().parent / 'work_demo'


def project_file(root: Path) -> Path:
    return root / 'work' / 'hp' / 'project.json'


def build(root: Path, noms_du_jeu: bool = False) -> Path:
    """
    Cree le faux jeu et son projet dans root (qui ne doit pas exister) ; renvoie le chemin de project.json.

    noms_du_jeu : voir faux_projet.build_fake_project. Les tests s'en passent, le projet de demonstration non.
    """
    working_dir = Path(faux_projet.build_fake_project(str(root), files(), noms_du_jeu=noms_du_jeu))
    db = sqlite3.connect(str(working_dir / 'db' / 'core.db'))
    for p in ORPHANS:
        db.execute('UPDATE core_nodes SET v_path = NULL WHERE v_hash = ?', (int(hash32_func(p.encode())),))
    db.commit()
    db.close()
    (root / MARKER).write_text('Projet de demonstration COTWed DECA (cotw/demo_projet.py). Supprimable.\n', encoding='utf-8')
    return working_dir / 'project.json'


def ensure(root: Path, recreate: bool = False) -> Path:
    if recreate and root.exists():
        if not (root / MARKER).is_file():
            raise SystemExit('{} existe mais n\'est pas un projet demo ({} absent) : rien n\'est supprime.'.format(root, MARKER))
        shutil.rmtree(root)
    if project_file(root).is_file():
        return project_file(root)
    if root.exists() and any(root.iterdir()):
        raise SystemExit('{} existe deja et n\'est pas un projet demo complet : choisis un autre --dossier.'.format(root))
    if root.exists():
        root.rmdir()
    return build(root, noms_du_jeu=True)  # pour travailler sur l'interface : les memes noms qu'un vrai scan


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--dossier', type=Path, default=None, help='emplacement (defaut : <depot>\\..\\work_demo)')
    ap.add_argument('--recreer', action='store_true', help='supprimer le projet demo et le recreer')
    args = ap.parse_args(argv)
    root = (args.dossier or default_root()).resolve()
    # Le journal du scan DECA part sur stderr : stdout ne contient que le chemin du projet, que
    # lancer_demo.bat recupere.
    with contextlib.redirect_stdout(sys.stderr):
        pf = ensure(root, args.recreer)
    print(pf)
    return pf


if __name__ == '__main__':
    main()
