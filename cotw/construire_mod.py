#!/usr/bin/env python3
"""
construire_mod.py -- reconstruit le dropzone d'un mod (fichier .cotwmod.json) depuis les originaux du jeu.

Un mod est une liste de munitions a ajouter (memes reglages que cloner_munition.py), d'armes (memes reglages que
cloner_arme.py, ou une fiche d'arme maison pour arme_maison.py) et de changements d'objets existants (prix temoin,
champs). Chaque construction repart des fichiers d'origine du jeu et refait tout en une
passe : pas d'option --base a enchainer, pas d'ordre de commandes a respecter (essai test14 : une commande qui
n'avait rien produit a fait partir la suivante des originaux). Le resultat est reproductible : memes octets a
chaque construction.

Fichier de mod (JSON, cles en anglais pour pouvoir le partager) :
    {
      "format": "cotwed-mod", "version": 1,
      "name": "test14", "notes": "texte libre",
      "assets": "modeles/ma_munition",
      "witness_prices": {"equipment_ammo_270_sp_01": 5432},
      "changes": [{"item": "equipment_ammo_243_pt_01", "field": "locked", "value": "0"}],
      "ammo": [
        {"source": "equipment_ammo_243_sp_01", "name": "equipment_ammo_243_test_03",
         "price": 88, "label": null, "weapons": null,
         "entity": "own",
         "stats_from": "equipment_ammo_243_sp_01",
         "stats": {"Penetration": "17", "Expansion": "20", "Class": "3;4;5;6"},
         "display_name": {"all": "BALLES DE TEST 88 .243", "en": ".243 TEST 88 BULLET"},
         "description": {"all": "Munition de test."},
         "fields": {"locked": "3"},
         "ballistics": {"projectile_penetration": 0.08, "tracer_settings.enabled": 1},
         "classes": [3, 4, 5, 6],
         "icon": "icones/ma_munition.png",
         "model_from": "equipment_ammo_12ga_slug_01",
         "tags": ["ammo_cal_243", "ammo_type_test", "ammunition"]}
      ],
      "weapons": [
        {"source": "equipment_weapon_ba_rifle_243_01", "name": "equipment_weapon_ba_rifle_243_test_01",
         "price": 8000, "display_name": {"all": "RANGER .243 TEST"}, "tuning": {"damage": "260"}, "fire_rate": 0.9},
        {"sheet": "patriot/patriot.json"}
      ]
    }
  - entity : "own" (entite propre, recommande), "source" (celle de la source : l'arme charge alors la source),
    "copy" (diagnostic : copie a l'octet pres) ; "entity_path" remplace le chemin avec "source".
  - weapons : null = armes de la source ; sinon la liste complete des armes compatibles.
  - stats_from : null = pas de ligne de stats (ni stats affichees ni logo de possession) ; "stats" donne des
    valeurs par colonne (numero, en-tete, ou morceau unique d'en-tete) ; "stats_own_cells" : cellules propres.
  - display_name, description : "all" pour toutes les langues, puis un code de langue (en, fr, de, es, ru, pl,
    ja, pt, cs, zh) pour celles qui different.
  - fields : champs de la nouvelle munition (nom ou hash 0x...), "allow_unknown_weapons" : armes hors categorie.
  - ballistics, classes : balistique propre (avec "entity": "own") : champs du .ammotunec de la nouvelle entite
    (chemin ou fin de chemin unique, voir ammotune.py) et classes d'animaux ([3, 4, 5, 6] ou "3;4;5;6") ; null ou
    absent : valeurs de la source.
  - icon : image (PNG...) dont fabriquer l'icone propre (magasin, inventaire), chemin relatif au fichier de mod ;
    icon_from : objet dont copier l'icone. Absents : icone de la source (voir cloner_munition.py, --icone).
  - model_from : munition dont reprendre les modeles 3D de cartouche et de douille ; ou model / casing_model :
    chemins .modelc (du jeu ou du mod). Avec "entity": "own". Absents : modele de l'arme. "convert_weapons": true
    bascule les armes compatibles qui ont leur propre modele (voir cloner_munition.py, --basculer-armes).
  - tags : etiquettes de spawn (liste, ou texte separe par des virgules), sans le nom de la munition, qui reste en
    tete ; absent ou null : celles de la source (voir cloner_munition.py, --etiquettes).
  - assets (cle du mod, pas d'une munition) : dossier, relatif au fichier de mod, des fichiers propres du mod, ranges
    au format dropzone (ex. models/hp_ammunition/cotwed/ma_cartouche.modelc, son .meshc et ses textures .ddsc, faits
    par cartouche.py). Chaque fichier y est connu par son chemin virtuel : "model" / "casing_model" peuvent alors
    designer un modele qui n'existe pas dans le jeu ; il est embarque dans l'entite de la munition avec son maillage
    et ses textures, et ecrit aussi dans le dropzone (comme les modeles du jeu, presents dans les archives et dans
    les entites).

Armes ("weapons", facultatif), ajoutees dans l'ordre et avant les munitions : la liste "weapons" d'une munition
peut donc nommer une arme du mod, et une munition copiee d'une munition de la source la recoit d'elle-meme.
  - arme copiee : "source" et "name" obligatoires ; "price", "label", "display_name", "description" comme une
    munition ; "fields" (ligne d'equipment_data), "tuning" (reglage de tir .wtunec, voir armetune.py) ;
    "compatible_items" (munitions et lunettes qui la recoivent ; absent : celles de la source) et
    "incompatible_items" ; "tags" ; "shop_stats" (false : pas de ligne de stats), "stats_from", "stats",
    "stats_own_cells" ; "sights" et "rail" (false : sans) ; "icon" ou "icon_from" ; "sound_from" (son de tir d'une
    autre arme) ; "fire_rate" (vitesse du rearmement, en fois celle de la source) et "animation_modifier" ;
    "ammo_from" et "sights_from" (listes d'armes dont elle recoit aussi les munitions, les lunettes), "zeroing_from"
    (distances de zerotage) et "cartridges_from" (modeles de cartouche et de douille).
  - arme maison : "sheet", sa fiche (format en tete de arme_maison.py), et au choix "converted_textures", un
    dossier au format dropzone qui contient deja ses .ddsc et .hmddsc. Tout le reste est dans la fiche.

Le rapport se termine par les dependances restantes (dependances.py) : ce que chaque munition doit encore a un objet
d'origine du jeu.

Sortie : SORTIE\\dropzone (a copier dans le dossier dropzone du jeu), SORTIE\\rapport_mod.txt, et
SORTIE\\cotwmod_manifest.json, la liste des fichiers ecrits avec leur empreinte. A la construction suivante :
  - un fichier de la liste, inchange depuis, est remplace sans demander ;
  - un fichier de la liste que le mod ne produit plus (munition retiree) est supprime ;
  - tout autre fichier deja present est refuse, sauf avec --ecraser ; un fichier de la liste modifie a la main
    depuis compte comme un autre fichier (refuse, et jamais supprime).

Usage, depuis la racine du depot, environnement virtuel active, DECA ferme :
    python cotw\\construire_mod.py D:\\dev\\work\\hp cotw\\mods\\test14.cotwmod.json --sortie D:\\dev\\mods\\test14

--comparer DOSSIER : compare chaque fichier construit a celui de meme chemin dans DOSSIER (un dropzone deja
deploye, par exemple celui d'un essai fait avec cloner_munition). string_ids est compare aussi par ses textes :
un mod construit en une passe donne un fichier plus petit que plusieurs commandes enchainees, aux memes textes.
"""
import argparse
import dataclasses
import hashlib
import json
import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402  (installe aussi le substitut de zugbruecke hors Windows)
import cloner_arme as CA  # noqa: E402
import cloner_munition as CM  # noqa: E402
import deca.ff_rtpc_write as W  # noqa: E402

FORMAT = 'cotwed-mod'
VERSION = 1
SUFFIX = '.cotwmod.json'
MANIFEST = 'cotwmod_manifest.json'
RAPPORT = 'rapport_mod.txt'
LANGUES = ['en', 'fr', 'de', 'es', 'ru', 'pl', 'ja', 'pt', 'cs', 'zh']   # stringlookup.LANGUES
ALL = 'all'
ASSETS_IGNORES = {'thumbs.db', 'desktop.ini'}   # fichiers que Windows depose dans les dossiers (et les noms en ".")

ENTITY_TO_TOOL = {'own': CM.ENTITE_PROPRE, 'source': CM.ENTITE_SOURCE, 'copy': CM.ENTITE_COPIE}
ENTITY_FROM_TOOL = {v: k for k, v in ENTITY_TO_TOOL.items()}
AMMO_KEYS = {'source', 'name', 'label', 'price', 'weapons', 'entity', 'entity_path', 'stats_from', 'stats',
             'stats_own_cells', 'display_name', 'description', 'fields', 'allow_unknown_weapons', 'ballistics', 'classes',
             'icon', 'icon_from', 'model_from', 'model', 'casing_model', 'convert_weapons', 'tags'}
TOP_KEYS = {'format', 'version', 'name', 'notes', 'witness_prices', 'changes', 'ammo', 'weapons', 'assets'}
WEAPON_KEYS = {'source', 'name', 'label', 'price', 'display_name', 'description', 'fields', 'tuning',
               'compatible_items', 'incompatible_items', 'tags', 'shop_stats', 'stats_from', 'stats',
               'stats_own_cells', 'sights', 'rail', 'icon', 'icon_from', 'sound_from', 'fire_rate',
               'animation_modifier', 'ammo_from', 'sights_from', 'zeroing_from', 'cartridges_from'}
SHEET_KEYS = {'sheet', 'converted_textures'}


class EMod(Exception):
    """Fichier de mod invalide, ou sortie refusee : le message explique pourquoi."""


@dataclass
class ArmeDuMod:
    """Une arme du mod : copie d'une arme du jeu (``arme``), ou arme maison decrite par sa fiche (``fiche``, voir
    arme_maison.py ; ``textures_converties`` : son option --textures-converties)."""
    arme: Optional[CA.Arme] = None
    fiche: Optional[str] = None
    textures_converties: Optional[str] = None


@dataclass
class ModFile:
    """Contenu d'un fichier .cotwmod.json : le mod et ses informations libres."""
    mod: CM.Mod
    name: str = ''
    notes: str = ''
    dossier: Optional[Path] = None   # dossier du fichier de mod : base des chemins relatifs ("icon")
    assets: Optional[str] = None     # dossier des fichiers propres du mod (format dropzone), relatif au fichier de mod
    armes: List[ArmeDuMod] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Textes par langue : dictionnaire JSON <-> options [LANGUE=]TEXTE de cloner_munition
# ---------------------------------------------------------------------------

def _ambiguous(text: str) -> bool:
    """Un texte "pour toutes les langues" qui commence par "fr=" serait lu comme le texte francais."""
    code, sep, _ = text.partition('=')
    return bool(sep) and code.strip().lower() in LANGUES


def texts_to_specs(texts: Optional[Dict[str, str]]) -> List[str]:
    if not texts:
        return []
    unknown = sorted(set(texts) - set(LANGUES) - {ALL})
    if unknown:
        raise EMod('unknown language(s): {}; languages: {}, or "{}"'.format(', '.join(unknown), ', '.join(LANGUES), ALL))
    default = texts.get(ALL)
    if default is not None and _ambiguous(default):
        # toutes les langues ecrites explicitement : plus d'ambiguite possible
        return ['{}={}'.format(code, texts.get(code, default)) for code in LANGUES]
    specs = [default] if default is not None else []
    return specs + ['{}={}'.format(code, texts[code]) for code in LANGUES if code in texts]


def specs_to_texts(specs: List[str]) -> Dict[str, str]:
    out = {}
    for s in specs:
        code, sep, rest = s.partition('=')
        if sep and code.strip().lower() in LANGUES:
            out[code.strip().lower()] = rest
        else:
            out[ALL] = s
    return out


def _field_specs(fields: Optional[Dict[str, object]]) -> List[str]:
    return ['{}={}'.format(k, v) for k, v in (fields or {}).items()]


# ---------------------------------------------------------------------------
# Lecture et ecriture du fichier de mod
# ---------------------------------------------------------------------------

def _require(cond: bool, message: str):
    if not cond:
        raise EMod(message)


def _str_or_none(d: dict, key: str, where: str) -> Optional[str]:
    v = d.get(key)
    _require(v is None or isinstance(v, str), '{}: "{}" must be a text'.format(where, key))
    return v


def _names(d: dict, key: str, where: str) -> Optional[List[str]]:
    """Liste de textes (ou un texte separe par des virgules) ; None si la cle manque ou vaut null."""
    v = d.get(key)
    if isinstance(v, str):
        v = v.split(',')
    _require(v is None or (isinstance(v, list) and all(isinstance(t, str) for t in v)),
             '{}: "{}" must be null, a list of texts or a comma-separated text'.format(where, key))
    return None if v is None else [t.strip() for t in v if t.strip()]


def munition_from_dict(d: dict, index: int) -> CM.Munition:
    where = 'ammo[{}]'.format(index)
    _require(isinstance(d, dict), '{}: object expected'.format(where))
    extra = sorted(set(d) - AMMO_KEYS)
    _require(not extra, '{}: unknown key(s): {}'.format(where, ', '.join(extra)))
    for key in ('source', 'name'):
        _require(isinstance(d.get(key), str) and d[key], '{}: "{}" is required'.format(where, key))
    price = d.get('price')
    _require(price is None or (isinstance(price, int) and not isinstance(price, bool) and price >= 0),
             '{}: "price" must be a positive integer'.format(where))
    weapons = d.get('weapons')
    _require(weapons is None or (isinstance(weapons, list) and all(isinstance(w, str) for w in weapons)),
             '{}: "weapons" must be null or a list of names'.format(where))
    entity = d.get('entity', 'own')
    _require(entity in ENTITY_TO_TOOL, '{}: "entity" is {}'.format(where, ', '.join(ENTITY_TO_TOOL)))
    for key in ('stats', 'fields', 'display_name', 'description', 'ballistics'):
        _require(d.get(key) is None or isinstance(d.get(key), dict), '{}: "{}" must be an object'.format(where, key))
    ballistics = d.get('ballistics') or {}
    _require(all(isinstance(v, (int, float, str)) and not isinstance(v, bool) for v in ballistics.values()),
             '{}: "ballistics": numbers or texts expected as values'.format(where))
    tags = _names(d, 'tags', where)
    classes = None
    if d.get('classes') is not None:
        import ammotune as AT
        try:
            classes = AT.parse_classes(d['classes'])
        except AT.EAmmotune as e:
            raise EMod('{}: {}'.format(where, e))
    return CM.Munition(
        source=d['source'], nom=d['name'], libelle=_str_or_none(d, 'label', where), prix=price,
        armes=list(weapons) if weapons else None, entite=ENTITY_TO_TOOL[entity],
        entite_chemin=_str_or_none(d, 'entity_path', where), stats_de=_str_or_none(d, 'stats_from', where),
        stats={str(k): str(v) for k, v in (d.get('stats') or {}).items()},
        stats_cellules_propres=bool(d.get('stats_own_cells', False)),
        nom_affiche=texts_to_specs(d.get('display_name')), description=texts_to_specs(d.get('description')),
        champs=_field_specs(d.get('fields')), forcer=bool(d.get('allow_unknown_weapons', False)),
        balistique={str(k): str(v) for k, v in ballistics.items()}, classes=classes,
        icone=_str_or_none(d, 'icon', where), icone_de=_str_or_none(d, 'icon_from', where),
        modele_de=_str_or_none(d, 'model_from', where), modele=_str_or_none(d, 'model', where),
        modele_douille=_str_or_none(d, 'casing_model', where), basculer_armes=bool(d.get('convert_weapons', False)),
        etiquettes=tags)


def arme_from_dict(d: dict, index: int) -> ArmeDuMod:
    where = 'weapons[{}]'.format(index)
    _require(isinstance(d, dict), '{}: object expected'.format(where))
    if 'sheet' in d:
        extra = sorted(set(d) - SHEET_KEYS)
        _require(not extra, '{}: with "sheet", everything is set in the sheet; extra key(s): {}'.format(
            where, ', '.join(extra)))
        _require(isinstance(d['sheet'], str) and d['sheet'], '{}: "sheet" must be a path'.format(where))
        return ArmeDuMod(fiche=d['sheet'], textures_converties=_str_or_none(d, 'converted_textures', where))
    extra = sorted(set(d) - WEAPON_KEYS)
    _require(not extra, '{}: unknown key(s): {}'.format(where, ', '.join(extra)))
    for key in ('source', 'name'):
        _require(isinstance(d.get(key), str) and d[key], '{}: "{}" is required'.format(where, key))
    price = d.get('price')
    _require(price is None or (isinstance(price, int) and not isinstance(price, bool) and price >= 0),
             '{}: "price" must be a positive integer'.format(where))
    for key in ('fields', 'tuning', 'stats', 'display_name', 'description'):
        _require(d.get(key) is None or isinstance(d.get(key), dict), '{}: "{}" must be an object'.format(where, key))
    for key in ('shop_stats', 'stats_own_cells', 'sights', 'rail'):
        _require(isinstance(d.get(key, False), bool), '{}: "{}" is true or false'.format(where, key))
    rate = d.get('fire_rate')
    _require(rate is None or (isinstance(rate, (int, float)) and not isinstance(rate, bool)),
             '{}: "fire_rate" must be a number'.format(where))
    return ArmeDuMod(CA.Arme(
        source=d['source'], nom=d['name'], libelle=_str_or_none(d, 'label', where), prix=price,
        nom_affiche=texts_to_specs(d.get('display_name')), description=texts_to_specs(d.get('description')),
        champs=_field_specs(d.get('fields')), reglages={str(k): str(v) for k, v in (d.get('tuning') or {}).items()},
        compatibles=_names(d, 'compatible_items', where), incompatibles=_names(d, 'incompatible_items', where) or [],
        etiquettes=_names(d, 'tags', where), stats=d.get('shop_stats', True),
        stats_de=_str_or_none(d, 'stats_from', where),
        stats_valeurs={str(k): str(v) for k, v in (d.get('stats') or {}).items()},
        stats_cellules_propres=d.get('stats_own_cells', False), lunettes=d.get('sights', True),
        rail=d.get('rail', True), icone=_str_or_none(d, 'icon', where), icone_de=_str_or_none(d, 'icon_from', where),
        son_de=_str_or_none(d, 'sound_from', where), cadence=rate,
        munitions_de=_names(d, 'ammo_from', where) or [], lunettes_de=_names(d, 'sights_from', where) or [],
        zerotage_de=_str_or_none(d, 'zeroing_from', where),
        cartouches_de=_str_or_none(d, 'cartridges_from', where),
        modificateur=_str_or_none(d, 'animation_modifier', where)))


def arme_to_dict(w: ArmeDuMod) -> dict:
    if w.fiche:
        d = {'sheet': w.fiche}
        if w.textures_converties:
            d['converted_textures'] = w.textures_converties
        return d
    a = w.arme
    d = {'source': a.source, 'name': a.nom, 'price': a.prix, 'label': a.libelle,
         'display_name': specs_to_texts(a.nom_affiche), 'description': specs_to_texts(a.description)}
    optional = (('fields', dict(s.split('=', 1) for s in a.champs), {}), ('tuning', dict(a.reglages), {}),
                ('compatible_items', a.compatibles, None), ('incompatible_items', list(a.incompatibles), []),
                ('tags', a.etiquettes, None), ('shop_stats', a.stats, True), ('stats_from', a.stats_de, None),
                ('stats', dict(a.stats_valeurs), {}), ('stats_own_cells', a.stats_cellules_propres, False),
                ('sights', a.lunettes, True), ('rail', a.rail, True), ('icon', a.icone, None),
                ('icon_from', a.icone_de, None), ('sound_from', a.son_de, None), ('fire_rate', a.cadence, None),
                ('animation_modifier', a.modificateur, None), ('ammo_from', list(a.munitions_de), []),
                ('sights_from', list(a.lunettes_de), []), ('zeroing_from', a.zerotage_de, None),
                ('cartridges_from', a.cartouches_de, None))
    d.update({key: value for key, value, default in optional if value != default})
    return d


def munition_to_dict(m: CM.Munition) -> dict:
    d = {'source': m.source, 'name': m.nom, 'price': m.prix, 'label': m.libelle, 'weapons': m.armes,
         'entity': ENTITY_FROM_TOOL[m.entite], 'stats_from': m.stats_de, 'stats': dict(m.stats),
         'display_name': specs_to_texts(m.nom_affiche), 'description': specs_to_texts(m.description),
         'fields': dict(s.split('=', 1) for s in m.champs)}
    if m.entite_chemin:
        d['entity_path'] = m.entite_chemin
    if m.stats_cellules_propres:
        d['stats_own_cells'] = True
    if m.forcer:
        d['allow_unknown_weapons'] = True
    if m.balistique:
        d['ballistics'] = {k: _number(v) for k, v in m.balistique.items()}
    if m.classes:
        # liste vide : refusee a la construction (au moins une classe) et a la relecture ; l'atelier la signale en
        # rouge avant d'enregistrer, et le fichier reste lisible (classes de la source)
        d['classes'] = list(m.classes)
    if m.icone:
        d['icon'] = m.icone
    if m.icone_de:
        d['icon_from'] = m.icone_de
    for key, value in (('model_from', m.modele_de), ('model', m.modele), ('casing_model', m.modele_douille)):
        if value:
            d[key] = value
    if m.basculer_armes:
        d['convert_weapons'] = True
    if m.etiquettes is not None:
        d['tags'] = list(m.etiquettes)
    return d


def _number(text: str):
    """Valeur de balistique ecrite comme nombre JSON si elle en est un (lecture plus simple du fichier)."""
    for conv in (int, float):
        try:
            return conv(text)
        except ValueError:
            pass
    return text


def from_dict(d: dict, dossier=None) -> ModFile:
    """``dossier`` : dossier du fichier de mod, base des chemins relatifs (icon) ; None pour un mod pas enregistre."""
    _require(isinstance(d, dict), 'mod file: JSON object expected')
    _require(d.get('format') == FORMAT, 'not a COTWed DECA mod file ("format": "{}" expected)'.format(FORMAT))
    _require(d.get('version') == VERSION, 'version {} not supported (expected: {})'.format(d.get('version'), VERSION))
    extra = sorted(set(d) - TOP_KEYS)
    _require(not extra, 'unknown key(s): {}'.format(', '.join(extra)))
    witness = d.get('witness_prices') or {}
    _require(isinstance(witness, dict) and all(isinstance(v, int) and not isinstance(v, bool) and v >= 0
                                               for v in witness.values()),
             '"witness_prices": {"item": integer price, ...} expected')
    changes = d.get('changes') or []
    _require(isinstance(changes, list) and all(isinstance(c, dict) and {'item', 'field', 'value'} <= set(c)
                                               for c in changes),
             '"changes": list of {"item", "field", "value"} expected')
    ammo = d.get('ammo') or []
    _require(isinstance(ammo, list), '"ammo": list expected')
    weapons = d.get('weapons') or []
    _require(isinstance(weapons, list), '"weapons": list expected')
    assets = d.get('assets')
    _require(assets is None or (isinstance(assets, str) and assets.strip()),
             '"assets": folder path expected (text), or null')
    mod = CM.Mod([munition_from_dict(a, i) for i, a in enumerate(ammo)],
                 controle_prix=['{}={}'.format(k, v) for k, v in witness.items()],
                 modifier=['{}:{}={}'.format(c['item'], c['field'], c['value']) for c in changes])
    return ModFile(mod, name=str(d.get('name') or ''), notes=str(d.get('notes') or ''),
                   dossier=Path(dossier) if dossier is not None else None, assets=assets,
                   armes=[arme_from_dict(w, i) for i, w in enumerate(weapons)])


def to_dict(mf: ModFile) -> dict:
    witness = {}
    for spec in mf.mod.controle_prix:
        name, _, value = spec.partition('=')
        witness[name] = int(value)
    changes = []
    for spec in mf.mod.modifier:
        item, fld, value = CM.parse_field_spec(spec, with_item=True)
        changes.append({'item': item, 'field': fld, 'value': value})
    d = {'format': FORMAT, 'version': VERSION, 'name': mf.name, 'notes': mf.notes}
    if mf.assets:
        d['assets'] = mf.assets
    d.update({'witness_prices': witness, 'changes': changes,
              'ammo': [munition_to_dict(m) for m in mf.mod.munitions]})
    if mf.armes:
        d['weapons'] = [arme_to_dict(w) for w in mf.armes]
    return d


def load(path) -> ModFile:
    try:
        d = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        raise EMod('{}: cannot be read ({})'.format(path, e))
    try:
        return from_dict(d, Path(path).expanduser().resolve().parent)
    except EMod as e:
        raise EMod('{}: {}'.format(path, e))


def save(mf: ModFile, path) -> None:
    Path(path).write_text(json.dumps(to_dict(mf), indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


# ---------------------------------------------------------------------------
# Sortie : dropzone, manifeste, rapport
# ---------------------------------------------------------------------------

def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_manifest(sortie: Path) -> Dict[str, str]:
    """{chemin virtuel: empreinte} des fichiers ecrits par la construction precedente ({} sans manifeste)."""
    path = sortie / MANIFEST
    if not path.is_file():
        return {}
    try:
        d = json.loads(path.read_text(encoding='utf-8'))
        return {str(k): str(v) for k, v in d.get('files', {}).items()}
    except (OSError, ValueError, AttributeError):
        raise EMod('{} unreadable: delete it if this folder only holds files produced by COTWed DECA'.format(path))


def _ours(root: Path, v_path: str, manifest: Dict[str, str]) -> bool:
    """Fichier ecrit par la construction precedente et pas modifie depuis."""
    target = root / Path(v_path)
    return v_path in manifest and target.is_file() and sha256(target.read_bytes()) == manifest[v_path]


@dataclass
class PlanSortie:
    a_ecrire: List[Tuple[str, bytes]]
    a_supprimer: List[str] = field(default_factory=list)   # fichiers de la construction precedente plus produits
    etrangers: List[str] = field(default_factory=list)     # deja presents, pas a nous : refus sans --ecraser
    gardes: List[str] = field(default_factory=list)        # de la liste precedente, modifies depuis : jamais supprimes


def plan_sortie(result: CM.Resultat, sortie: Path) -> PlanSortie:
    root = sortie / 'dropzone'
    manifest = read_manifest(sortie)
    produced = set(result.chemins())
    plan = PlanSortie(list(result.fichiers))
    for v_path in result.chemins():
        if (root / Path(v_path)).exists() and not _ours(root, v_path, manifest):
            plan.etrangers.append(v_path)
    for v_path in sorted(set(manifest) - produced):
        if not (root / Path(v_path)).exists():
            continue
        (plan.a_supprimer if _ours(root, v_path, manifest) else plan.gardes).append(v_path)
    return plan


def ecrire(result: CM.Resultat, sortie: Path, ecraser: bool, nom_mod: str = '') -> List[str]:
    """Ecrit le dropzone, le manifeste et le rapport ; renvoie les lignes ajoutees au rapport."""
    sortie = Path(sortie).expanduser().resolve()
    root = sortie / 'dropzone'
    plan = plan_sortie(result, sortie)
    if plan.etrangers and not ecraser:
        raise EMod('files already in {} that do not come from the previous build (--ecraser option to replace '
                   'them): {}'.format(root, ', '.join(plan.etrangers)))
    lines = ['']
    for v_path in plan.a_supprimer:
        (root / Path(v_path)).unlink()
        lines.append('Deleted (no longer produced by the mod): {}'.format(root / Path(v_path)))
    for v_path in plan.gardes:
        lines.append('Kept (produced by a previous build, but changed since): {}'.format(root / Path(v_path)))
    lines += CM.ecrire_fichiers(result.fichiers, root)
    manifest = {'format': FORMAT + '-manifest', 'version': VERSION, 'mod': nom_mod,
                'files': {v: sha256(data) for v, data in result.fichiers}}
    (sortie / MANIFEST).write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    lines.append('Manifest: {}'.format(sortie / MANIFEST))
    lines.append('To copy: the CONTENT of {} into the dropzone folder of the game.'.format(root))
    (sortie / RAPPORT).write_text('\n'.join(result.rapport + lines) + '\n', encoding='utf-8')
    return lines


def comparer(result: CM.Resultat, dossier: Path) -> List[str]:
    """Compare les fichiers construits a ceux de ``dossier`` (format dropzone) ; renvoie les lignes du rapport."""
    import stringlookup as SL
    dossier = Path(dossier).expanduser().resolve()
    lines = ['', 'Comparison with {}:'.format(dossier)]
    for v_path, data in result.fichiers:
        other = dossier / Path(v_path)
        if not other.is_file():
            lines.append('  missing     : {}'.format(v_path))
            continue
        old = other.read_bytes()
        if old == data:
            lines.append('  identical   : {}'.format(v_path))
            continue
        line = '  different   : {} ({} bytes here, {} there)'.format(v_path, len(data), len(old))
        if v_path == SL.STRING_IDS:
            try:
                a, b = SL.Vue(data), SL.Vue(old)
                same = a.n_lang == b.n_lang and all(
                    sorted((h, a.text(t)) for h, t in a.pairs(i)) == sorted((h, b.text(t)) for h, t in b.pairs(i))
                    for i in range(a.n_lang))
                line += '; texts of all keys, in the {} languages: {}'.format(
                    a.n_lang, 'identical' if same else 'DIFFERENT')
            except SL.EStringLookup as e:
                line += '; texts not compared ({})'.format(e)
        lines.append(line)
    return lines


def lire_assets(mf: ModFile) -> Dict[str, bytes]:
    """Fichiers propres du mod ("assets") : {chemin virtuel: contenu}, chemins relatifs au dossier, en "/" ; {} sans
    dossier declare. Refus : dossier absent ou vide, chemin relatif d'un mod jamais enregistre."""
    if not mf.assets:
        return {}
    folder = Path(mf.assets).expanduser()
    if not folder.is_absolute():
        if mf.dossier is None:
            raise EMod('relative "assets" folder "{}" and mod never saved: save it, or give a full path'.format(mf.assets))
        folder = mf.dossier / folder
    if not folder.is_dir():
        raise EMod('"assets" folder not found: {}'.format(folder))
    out = {}
    for path in sorted(p for p in folder.rglob('*') if p.is_file()):
        rel = path.relative_to(folder)
        if rel.name.lower() in ASSETS_IGNORES or any(part.startswith('.') for part in rel.parts):
            continue
        out[rel.as_posix()] = path.read_bytes()
    if not out:
        raise EMod('"assets" folder is empty: {}'.format(folder))
    return out


def resolved(mf: ModFile) -> CM.Mod:
    """Le mod avec ses chemins d'images absolus (relatifs au fichier de mod) et ses fichiers propres ("assets") lus ;
    ``mf`` n'est pas modifie (le fichier garde ses chemins relatifs, qui suivent le dossier du mod)."""
    munitions = []
    for m in mf.mod.munitions:
        if m.icone and not Path(m.icone).expanduser().is_absolute():
            if mf.dossier is None:
                raise EMod('{}: relative icon path "{}" and mod never saved: save it, or give a full path'.format(m.nom, m.icone))
            m = dataclasses.replace(m, icone=str(mf.dossier / Path(m.icone)))
        munitions.append(m)
    return dataclasses.replace(mf.mod, munitions=munitions, fichiers=lire_assets(mf))


def _chemin(mf: ModFile, value: str, what: str) -> Path:
    """Chemin donne dans le fichier de mod, relatif au dossier de celui-ci."""
    p = Path(value).expanduser()
    if p.is_absolute():
        return p
    if mf.dossier is None:
        raise EMod('{}: relative path "{}" and mod never saved: save it, or give a full path'.format(
            what, value))
    return mf.dossier / p


def noms_armes(mf: ModFile) -> List[Tuple[str, Dict[str, str]]]:
    """(nom, textes du nom affiche) de chaque arme du mod ; celui d'une arme maison est lu dans sa fiche."""
    out = []
    for i, w in enumerate(mf.armes):
        if not w.fiche:
            out.append((w.arme.nom, specs_to_texts(w.arme.nom_affiche)))
            continue
        path = _chemin(mf, w.fiche, 'weapons[{}]'.format(i))
        try:
            arme = json.loads(path.read_text(encoding='utf-8'))['arme']
            out.append((arme['nom'], specs_to_texts(arme.get('nom_affiche') or [])))
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise EMod('weapons[{}]: sheet unreadable: {} ({})'.format(i, path, e))
    return out


def rebase_weapon_paths(mf: ModFile, new_folder: Path) -> None:
    """Mod enregistre dans un autre dossier : les chemins relatifs des armes restent ceux des memes fichiers."""
    if mf.dossier is None:
        return
    new_folder = Path(os.path.abspath(new_folder))

    def moved(value: Optional[str]) -> Optional[str]:
        if not value or Path(value).expanduser().is_absolute():
            return value
        target = Path(os.path.abspath(mf.dossier / value))
        try:
            return target.relative_to(new_folder).as_posix()
        except ValueError:
            return str(target)

    for w in mf.armes:
        w.fiche, w.textures_converties = moved(w.fiche), moved(w.textures_converties)
        if w.arme is not None:
            w.arme = dataclasses.replace(w.arme, icone=moved(w.arme.icone))


def _preparer_arme(mf: ModFile, w: ArmeDuMod, index: int):
    """(arme, fiche ou None) : la fiche d'une arme maison est lue, les chemins rendus absolus. Fait avant toute
    construction, pour qu'une faute dans la deuxieme arme n'attende pas la fin de la premiere."""
    where = 'weapons[{}]'.format(index)
    if w.fiche:
        import arme_maison as AM
        try:
            fiche = AM.lire_fiche(_chemin(mf, w.fiche, where))
        except AM.EArmeMaison as e:
            raise EMod('{}: {}'.format(where, e))
        if not w.textures_converties and fiche.textures is None and fiche.geometrie.suffix.lower() not in AM.GLTF:
            raise EMod('{}: neither "textures" in the sheet nor "converted_textures" in the mod'.format(where))
        arme = fiche.arme
    else:
        fiche, arme = None, w.arme
        if arme.icone:
            arme = dataclasses.replace(arme, icone=str(_chemin(mf, arme.icone, where + ' "icon"')))
    try:
        arme.valider()
    except CM.EClone as e:
        raise EMod('{}: {}'.format(where, e))
    return arme, fiche


def _construire_arme(vfs, mf: ModFile, w: ArmeDuMod, arme: CA.Arme, fiche, base: Path, etape, textes: list):
    """Fichiers d'une arme, a partir de ``base`` (ce que les armes precedentes ont produit) et du jeu."""
    if fiche is None:
        return CA.construire(vfs, arme, base, etape, textes)
    import arme_maison as AM
    import ban_ecriture as BE
    import corps_arme as CO
    import importer_gltf as IG
    import sarc as S
    import squelette_ecriture as SE
    import texture_arme as TA
    try:
        converties = (_chemin(mf, w.textures_converties, '"converted_textures"')
                      if w.textures_converties else None)
        corps, geo, textures = AM.charger_corps(fiche, converties, etape or (lambda texte: None))
        return AM.fabriquer(vfs, arme, corps, geo, textures, base, etape, fiche.animations, fiche.joueur, textes)
    except (AM.EArmeMaison, BE.EBan, CO.ECorps, IG.EImport, S.ESarc, SE.ESquelette, TA.ETextureArme, OSError,
            ValueError) as e:
        raise EMod('{}: {}'.format(arme.nom, e))


def _construire_avec_armes(vfs, mf: ModFile, etape: Optional[Callable[[str], None]]) -> CM.Resultat:
    """
    Les armes une a une, chacune sur le resultat de la precedente (un dossier temporaire au format dropzone : les
    memes tables servent a toutes), puis les munitions par-dessus, et les textes de tout le mod ajoutes a string_ids
    en une seule fois (le fichier du jeu grossit a chaque reecriture).
    """
    import stringlookup as SL
    step = etape or (lambda text: None)
    mod = resolved(mf)
    if mod.fichiers and not mod.munitions:
        raise EMod('"assets" is only used by ammunition, and this mod adds none')
    pretes = [(w,) + _preparer_arme(mf, w, i) for i, w in enumerate(mf.armes)]
    noms = [arme.nom for _w, arme, _f in pretes] + [m.nom for m in mod.munitions]
    doubles = sorted({n for n in noms if noms.count(n) > 1})
    if doubles:
        raise EMod('name present several times in the mod: {}'.format(', '.join(doubles)))

    fichiers: Dict[str, bytes] = {}
    textes: list = []
    dependances: list = []
    rapport = ['# Mod: {} weapon(s) added: {}'.format(len(pretes), ', '.join(a.nom for _w, a, _f in pretes)), '']
    with tempfile.TemporaryDirectory(prefix='cotwed_mod_') as tmp:
        base = Path(tmp)

        def poser(produits):
            for v_path, data in produits:
                fichiers[v_path] = data
                target = base / Path(v_path)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)

        if mod.controle_prix or mod.modifier:
            data, origine = CM.load(vfs, base, CM.EQUIPMENT_DATA)
            tree = W.rtpc_from_bytes(data)
            rapport += ['Origin: ' + origine] + CM.appliquer_changements(tree, mod) + ['']
            poser([(CM.EQUIPMENT_DATA, W.rtpc_to_binary(tree))])
            mod = dataclasses.replace(mod, controle_prix=[], modifier=[])
        for w, arme, fiche in pretes:
            step('weapon {}'.format(arme.nom))
            try:
                result = _construire_arme(vfs, mf, w, arme, fiche, base, etape, textes)
            except CM.EClone as e:
                raise CM.EClone('{}: {}'.format(arme.nom, e))
            rapport += result.rapport + ['']
            poser(result.fichiers)
        if mod.munitions:
            result = CM.construire(vfs, mod, base=base, etape=etape, textes=textes)
            rapport += result.rapport
            dependances = result.dependances
            poser(result.fichiers)
        elif textes:
            step('string_ids ({} key(s), the game file takes about 40 s)'.format(len(textes)))
            si_bytes, si_src = CM.load(vfs, base, SL.STRING_IDS)
            strings_out, lines = CM.ecrire_textes(si_bytes, si_src, textes)
            poser([(SL.STRING_IDS, strings_out)])
            rapport += lines
        prefix = str(base) + os.sep
    order = sorted(fichiers, key=lambda v: v == SL.STRING_IDS)     # tri stable : les textes en dernier
    return CM.Resultat([(v, fichiers[v]) for v in order], [line.replace(prefix, 'mod: ') for line in rapport],
                       dependances)


def construire(vfs, mf: ModFile, etape: Optional[Callable[[str], None]] = None) -> CM.Resultat:
    """Construit le mod depuis les originaux du jeu (jamais depuis une base)."""
    if mf.armes:
        result = _construire_avec_armes(vfs, mf, etape)
    else:
        result = CM.construire(vfs, resolved(mf), base=None, etape=etape)
    if mf.name:
        result.rapport[0:0] = ['Mod: {}'.format(mf.name)]
    return result


def command_line(project_dir: str, mod_path: str, sortie: str, ecraser: bool = False) -> str:
    """Commande equivalente (Invite de commandes Windows, depuis la racine du depot), pour le journal."""
    def q(s: str) -> str:
        s = str(s)
        return '"{}"'.format(s) if (' ' in s or not s) else s
    return 'python cotw\\construire_mod.py {} {} --sortie {}{}'.format(
        q(project_dir), q(mod_path), q(sortie), ' --ecraser' if ecraser else '')


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    ap = argparse.ArgumentParser(description='Reconstruit le dropzone d\'un mod depuis les originaux du jeu.')
    ap.add_argument('projet', help='projet DECA (dossier contenant db\\core.db)')
    ap.add_argument('mod', help='fichier de mod (.cotwmod.json)')
    ap.add_argument('--sortie', required=True, help='dossier de sortie ; les fichiers sont ecrits dans SORTIE\\dropzone')
    ap.add_argument('--ecraser', action='store_true',
                    help='remplacer des fichiers deja presents qui ne viennent pas de la construction precedente')
    ap.add_argument('--comparer', metavar='DOSSIER',
                    help='comparer les fichiers construits a ceux d\'un dropzone deja deploye (memes chemins)')
    args = ap.parse_args(argv)
    try:
        mf = load(args.mod)
        vfs = _projet.open_project(args.projet)
        result = construire(vfs, mf)
        lines = ecrire(result, Path(args.sortie), args.ecraser, mf.name)
        if args.comparer:
            lines += comparer(result, Path(args.comparer))
            (Path(args.sortie).expanduser().resolve() / RAPPORT).write_text(
                '\n'.join(result.rapport + lines) + '\n', encoding='utf-8')
    except (EMod, CM.EClone) as e:
        raise SystemExit('ERROR: {}'.format(e))
    sys.stdout.write('\n'.join(result.rapport + lines) + '\n')
    return 0


if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    sys.exit(main())
