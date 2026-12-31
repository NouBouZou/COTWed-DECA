#!/usr/bin/env python3
"""
Ajoute une arme copiee d'une arme existante (sans rien modifier de l'arme d'origine).

Une arme du jeu vit en quatre endroits :
  * settings/hp_settings/equipment_data.bin : sa ligne (categorie weapons : nom, prix, textes, icone). Une arme n'a
    pas de liste de compatibilite : ce sont les munitions (et les lunettes) qui nomment les armes qu'elles
    equipent, donc chaque objet qui liste la source recoit aussi la nouvelle arme ;
  * settings/spawn_weapon_defs.bin : nom de l'objet, etiquettes, chemin de l'entite .ee ;
  * l'entite .ee (archive SARC) : modele, sons, effets, et le reglage de l'arme (.wtunec, ADF WeaponTuning) que
    le RTPC .epe designe par un chemin texte (propriete tuning_file, extension .wtune) ;
  * string_ids.stringlookup : nom et description affiches ;
  * l'icone (display_icon, textures/ui/items/weapons/<nom>_alpha.ddsc) : --icone la fabrique depuis une image,
    --icone-de copie celle d'un autre objet (comme pour une munition).

La copie reçoit sa propre entite et son propre .wtunec (renomme <nom>.wtunec, tuning_file corrige) : ses valeurs
(degats, dispersion, recul, vitesse de la balle, zero des lunettes...) se changent sans toucher la source. Au choix, elle
prend le son de tir d'une autre arme (--son-de, voir son_arme.py) et sa propre cadence (--cadence, voir animations_arme.py).

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\cloner_arme.py PROJET --source equipment_weapon_ba_rifle_243_01 --nom equipment_weapon_ba_rifle_243_test_01 ^
        --nom-affiche "RANGER .243 TEST" --reglage damage=260 --sortie D:\\dev\\mods\\essai_arme
"""
import argparse
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import animations_arme as AA  # noqa: E402
import armetune as AR  # noqa: E402
import cloner_munition as CM  # noqa: E402
import emprunts_arme as EA  # noqa: E402
import entite as E  # noqa: E402
import son_arme as SON  # noqa: E402
import deca.ff_rtpc_write as W  # noqa: E402
from deca.ff_rtpc import k_type_str  # noqa: E402

EClone = CM.EClone
EQUIPMENT_DATA = CM.EQUIPMENT_DATA
SPAWN_WEAPON = CM.SPAWN_WEAPON
SPAWN_SIGHT = 'settings/spawn_sight_defs.bin'   # lunettes et rails ; l'arme a une entree <arme>_rail_01 (tags equipment,rail)
H_TUNING_FILE = W.name_hash('tuning_file')   # 0xaa7096c9, chemin du reglage (.wtune) dans le RTPC .epe


@dataclass
class Arme:
    source: str                                   # arme copiee, ex : equipment_weapon_ba_rifle_243_01
    nom: str                                      # nom de la nouvelle arme
    libelle: Optional[str] = None                 # libelle anglais (propriete note)
    prix: Optional[int] = None
    nom_affiche: List[str] = field(default_factory=list)     # [LANGUE=]TEXTE, comme pour une munition
    description: List[str] = field(default_factory=list)
    champs: List[str] = field(default_factory=list)          # CHAMP=VALEUR sur la ligne equipment_data
    reglages: Dict[str, str] = field(default_factory=dict)   # champ du .wtunec -> valeur (voir armetune.py)
    compatibles: Optional[List[str]] = None       # objets (munitions, lunettes) qui recoivent l'arme ; defaut : tous ceux qui listent la source
    incompatibles: List[str] = field(default_factory=list)   # parmi eux, ceux qui ne vont pas sur la nouvelle arme (une mire, par ex.)
    etiquettes: Optional[List[str]] = None
    stats: bool = True                            # ligne de equipment_stats_ui.bin (precision, recul... affiches au magasin)
    stats_de: Optional[str] = None                # ligne copiee ; defaut : celle de la source
    stats_valeurs: Dict[str, str] = field(default_factory=dict)   # COLONNE -> valeur (voir adf_ajouter_ligne.py)
    stats_cellules_propres: bool = False
    lunettes: bool = True                         # placer l'arme sur les lunettes compatibles (.attachtunec de chaque lunette)
    rail: bool = True                             # copier aussi l'entree <arme>_rail_01 de spawn_sight_defs.bin (necessaire : valide en jeu)
    icone: Optional[str] = None                   # image (PNG...) dont fabriquer l'icone de l'arme (icone.py)
    icone_de: Optional[str] = None                # objet dont copier l'icone
    son_de: Optional[str] = None                  # arme du jeu dont prendre le son de tir ; defaut : celui de la source
    cadence: Optional[float] = None               # vitesse du rearmement, en fois celle de la source ; defaut : la sienne, partagee
    munitions_de: List[str] = field(default_factory=list)    # armes dont la nouvelle recoit aussi les munitions
    lunettes_de: List[str] = field(default_factory=list)     # armes dont elle recoit aussi les lunettes, posees comme sur elles
    zerotage_de: Optional[str] = None             # arme dont prendre les distances de zerotage
    cartouches_de: Optional[str] = None           # arme dont prendre les modeles de cartouche et de douille
    modificateur: Optional[str] = None            # avec cadence : nom du jeu d'animations cree ; defaut : d'apres le nom de l'arme

    def valider(self):
        if self.icone and self.icone_de:
            raise EClone('--icone and --icone-de exclude each other')
        if not self.nom or not self.nom.isascii() or not self.nom.replace('_', '').isalnum():
            raise EClone('name "{}" refused: ASCII letters, digits and _ only'.format(self.nom))
        if self.nom == self.source:
            raise EClone('the name of the new weapon must differ from the source')
        if self.prix is not None and self.prix < 0:
            raise EClone('negative price')
        doubles = sorted(set(self.compatibles or ()) & set(self.incompatibles))
        if doubles:
            raise EClone('both compatible and incompatible: {}'.format(', '.join(doubles)))
        for preteuses in (self.munitions_de, self.lunettes_de):
            if not isinstance(preteuses, list) or not all(isinstance(t, str) for t in preteuses):
                raise EClone('lending weapons must be a list of names')
        if self.nom in self.munitions_de + self.lunettes_de + [self.zerotage_de, self.cartouches_de]:
            raise EClone('the new weapon cannot take from itself')
        if self.cadence is not None:
            AA.valider_facteur(self.cadence)
        elif self.modificateur:
            raise EClone('modifier without a rate of fire: it only names the animation set created for the rate of '
                         'fire')


@dataclass
class Resultat:
    fichiers: List[Tuple[str, bytes]]
    rapport: List[str]

    def chemins(self) -> List[str]:
        return [v for v, _ in self.fichiers]


# ---------------------------------------------------------------------------
# equipment_data.bin
# ---------------------------------------------------------------------------

def clone_equipment_arme(tree, source: str, new: str, label: Optional[str] = None, price: Optional[int] = None):
    """Copie la ligne de l'arme dans sa categorie. Renvoie (parent, noeud, rapport)."""
    parent, src = CM.find_item(tree.root_node, source, CM.H_NAME)
    if parent.name_hash != CM.H_WEAPONS:
        raise EClone('"{}" is not in the weapons category: it is not a weapon'.format(source))
    report = ['equipment_data: source weapon found, {} properties, {} children'.format(
        len(src.prop_table), len(src.child_table))]
    item = W.clone_node(src)
    item.name_hash = W.name_hash(new)
    CM.set_str(item, CM.H_NAME, new, 'name')
    n = CM.replace_hash_values(item, W.name_hash(source), W.name_hash(new))
    report.append("  node hash: 0x{:08x} -> 0x{:08x}; u32 values equal to the old name's hash replaced: {}".format(
        src.name_hash, item.name_hash, n))
    if label is not None:
        report.append('  label (note): "{}" -> "{}"'.format(CM.set_str(item, CM.H_NOTE, label, 'note'), label))
    if price is not None:
        report.append('  price: {} -> {}'.format(CM.set_u32(item, CM.H_PRICE, price, 'price'), price))
    index = CM.insert_sorted(parent, item)
    report.append('  inserted at position {} of {} in the weapons category'.format(index, len(parent.child_table)))
    return parent, item, report


def _name_of(entry) -> str:
    p = W.node_get_prop(entry, CM.H_EQUIPMENT_NAME)
    return bytes(p.data).decode('utf-8', 'replace') if p is not None else ''


def ajouter_compatibilite(tree, source: str, new: str, seulement: Optional[Sequence[str]] = None, sauf: Sequence[str] = ()):
    """Chaque objet dont la liste de compatibilite nomme ``source`` nomme aussi ``new`` (entree copiee de celle de la
    source, cle hash32("compatibility_<i>") du premier index libre), hors de ``sauf``. Renvoie (nombre, rapport)."""
    lines, laisses = [], set()
    wanted = set(seulement) if seulement is not None else None

    def walk(node):
        for item in node.child_table:
            compat = W.node_get_child(item, CM.H_COMPAT)
            if compat is not None:
                entries = [c for c in compat.child_table if W.node_get_prop(c, CM.H_EQUIPMENT_NAME) is not None]
                src = next((c for c in entries if _name_of(c) == source), None)
                p = W.node_get_prop(item, CM.H_NAME)
                item_name = bytes(p.data).decode('utf-8', 'replace') if p is not None else '0x{:08x}'.format(item.name_hash)
                texts = [p for p in compat.prop_table if p.type == k_type_str]
                listed = src is not None or any(bytes(p.data).decode('utf-8', 'replace') == source for p in texts)
                if listed and item_name in sauf:
                    laisses.add(item_name)
                    walk(item)
                    continue
                if src is not None and (wanted is None or item_name in wanted):
                    if any(_name_of(c) == new for c in entries):
                        raise EClone('{} already names "{}"'.format(item_name, new))
                    used = {c.name_hash for c in compat.child_table}
                    i = 0
                    while CM.compat_key(i) in used:
                        i += 1
                    e = W.clone_node(src)
                    e.name_hash = CM.compat_key(i)
                    CM.set_str(e, CM.H_EQUIPMENT_NAME, new, 'compatibility entry')
                    compat.child_table = sorted(compat.child_table + [e], key=lambda c: c.name_hash)
                    compat.child_map = {c.name_hash: c for c in compat.child_table}
                    compat.child_count = len(compat.child_table)
                    lines.append('  {}: compatibility_{} -> {}'.format(item_name, i, new))
                # lunettes (categorie sights) : la liste est faite de proprietes texte compatibility_<i> = nom de l'arme
                if any(bytes(p.data).decode('utf-8', 'replace') == source for p in texts) and (
                        wanted is None or item_name in wanted):
                    if any(bytes(p.data).decode('utf-8', 'replace') == new for p in texts):
                        raise EClone('{} already names "{}"'.format(item_name, new))
                    used = {p.name_hash for p in compat.prop_table} | {c.name_hash for c in compat.child_table}
                    i = 0
                    while CM.compat_key(i) in used:
                        i += 1
                    W.node_add_prop(compat, W.make_prop(CM.compat_key(i), k_type_str, new.encode('utf-8')))
                    lines.append('  {}: compatibility_{} (text) -> {}'.format(item_name, i, new))
            walk(item)

    walk(tree.root_node)
    missing = sorted(set(sauf) - laisses)
    if wanted is not None:
        missing += sorted(wanted - {l.split(': ')[0].strip() for l in lines})
    if missing:
        raise EClone('items that do not list "{}": {}'.format(source, ', '.join(missing)))
    return len(lines), lines


def objets_compatibles(tree, weapon: str) -> List[str]:
    """Noms des objets (munitions, lunettes) dont la liste de compatibilite nomme ``weapon``."""
    out = []

    def walk(node):
        for item in node.child_table:
            compat = W.node_get_child(item, CM.H_COMPAT)
            if compat is not None and (
                    any(_name_of(c) == weapon for c in compat.child_table
                        if W.node_get_prop(c, CM.H_EQUIPMENT_NAME) is not None)
                    or any(p.type == k_type_str and bytes(p.data).decode('utf-8', 'replace') == weapon
                           for p in compat.prop_table)):
                p = W.node_get_prop(item, CM.H_NAME)
                out.append(bytes(p.data).decode('utf-8', 'replace') if p is not None
                           else '0x{:08x}'.format(item.name_hash))
            walk(item)

    walk(tree.root_node)
    return out


def compatibilites(tree, arme: Arme) -> Tuple[int, List[str], Dict[str, str]]:
    """Compatibilites de la nouvelle arme : celles de la source, puis les munitions des armes ``munitions_de`` et les
    lunettes (hors mires fixes) des armes ``lunettes_de``. Renvoie (nombre, rapport, {lunette empruntee: preteuse})."""
    if not arme.munitions_de and not arme.lunettes_de:
        added, lines = ajouter_compatibilite(tree, arme.source, arme.nom, arme.compatibles, arme.incompatibles)
        return added, lines, {}
    lunettes = set(sights_compatibles_toutes(tree))
    deja = set(objets_compatibles(tree, arme.source))
    empruntes: Dict[str, str] = {}
    for preteuses, sorte_lunette in ((arme.munitions_de, False), (arme.lunettes_de, True)):
        for preteuse in preteuses:
            objets = [n for n in objets_compatibles(tree, preteuse)
                      if (n in lunettes) == sorte_lunette and not (sorte_lunette and '_iron_' in n)]
            if not objets:
                raise EClone('"{}" has no {} to lend (check the name)'.format(
                    preteuse, 'sight' if sorte_lunette else 'ammunition'))
            for n in objets:
                if n not in deja:
                    empruntes.setdefault(n, preteuse)
    voulus = None if arme.compatibles is None else set(arme.compatibles)
    inconnus = sorted((set(arme.incompatibles) | (voulus or set())) - deja - set(empruntes))
    if inconnus:
        raise EClone('items that do not list "{}" or a lending weapon: {}'.format(arme.source, ', '.join(inconnus)))
    added, lines = ajouter_compatibilite(tree, arme.source, arme.nom,
                                         None if voulus is None else sorted(voulus & deja),
                                         sorted(set(arme.incompatibles) & deja))
    vues: Dict[str, str] = {}
    for preteuse in sorted(set(empruntes.values())):
        noms = [n for n, a in empruntes.items() if a == preteuse and n not in arme.incompatibles
                and (voulus is None or n in voulus)]
        n, l = ajouter_compatibilite(tree, preteuse, arme.nom, noms)
        added += n
        lines += ['{}  (from {})'.format(x, preteuse) for x in l]
        vues.update({x: preteuse for x in noms if x in lunettes})
    return added, lines, vues


def verifier_equipment(original: bytes, produced: bytes, new_hash: int, new: str, added: int) -> None:
    """Relit le fichier produit, retire la nouvelle arme et ses entrees de compatibilite, exige l'original."""
    prod, orig = W.rtpc_from_bytes(produced), W.rtpc_from_bytes(original)
    hits = []

    def find(node):
        for c in node.child_table:
            if c.name_hash == new_hash:
                hits.append((node, c))
            find(c)

    find(prod.root_node)
    if len(hits) != 1:
        raise EClone('check: {} object(s) with hash 0x{:08x}, 1 expected'.format(len(hits), new_hash))
    CM.remove_child(*hits[0])
    removed = [0]

    def strip(node):
        compat = W.node_get_child(node, CM.H_COMPAT)
        if compat is not None:
            for e in [c for c in compat.child_table if _name_of(c) == new]:
                CM.remove_child(compat, e)
                removed[0] += 1
            for p in [p for p in compat.prop_table
                      if p.type == k_type_str and bytes(p.data).decode('utf-8', 'replace') == new]:
                W.node_remove_prop(compat, p.name_hash)
                removed[0] += 1
        for c in node.child_table:
            strip(c)

    strip(prod.root_node)
    if removed[0] != added:
        raise EClone('check: {} compatibility entries found, {} added'.format(removed[0], added))
    diff = W.rtpc_diff(orig, prod)
    if diff:
        raise EClone('check: the produced file differs from the original elsewhere than the addition: ' + diff)
    if W.rtpc_to_binary(orig) != original:
        raise EClone('check: the original is not written back identically')


# ---------------------------------------------------------------------------
# Entite .ee et reglage .wtunec
# ---------------------------------------------------------------------------

def _tuning_text(rtpc_bytes: bytes) -> Optional[str]:
    """Valeur de la propriete tuning_file du RTPC .epe (premiere trouvee)."""
    tree = W.rtpc_from_bytes(rtpc_bytes)
    found = []

    def walk(node):
        for p in node.prop_table:
            if p.name_hash == H_TUNING_FILE and p.type == k_type_str:
                found.append(bytes(p.data).decode('utf-8', 'replace'))
        for c in node.child_table:
            walk(c)

    walk(tree.root_node)
    return found[0] if found else None


def reglage_de(data: bytes):
    """(valeurs, champs) du reglage de tir embarque dans l'entite d'une arme (armetune.lire)."""
    try:
        s = E.S.parse(data)
    except E.S.ESarc as e:
        raise EClone('entity: {}'.format(e))
    for epe in (e for e in s.entries if not e.is_link and e.path.endswith('.epe') and e.data[:4] == W.RTPC_MAGIC):
        text = _tuning_text(epe.data)
        if text is None:
            continue
        entry = text.replace('\\', '/') + 'c'
        for e in s.entries:
            if not e.is_link and e.path.replace('\\', '/') == entry:
                try:
                    return AR.lire(e.data)
                except (AR.EArmetune, AR.AT.EAmmotune) as err:
                    raise EClone('tuning: {}'.format(err))
        raise EClone('entity: the tuning {} is not embedded in the entity'.format(entry))
    raise EClone('entity: no firing tuning (tuning_file)')


def cloner_entite(data: bytes, source: str, new: str, reglages: Dict[str, str],
                  preparer: Optional[Callable[[bytes], Tuple[bytes, List[str]]]] = None) -> Tuple[bytes, List[str]]:
    """Copie l'entite d'une arme : entrees portant le nom de la source renommees (E.clone_entity), puis son .wtunec
    renomme <new>.wtunec, tuning_file du .epe corrige, valeurs ``reglages`` ecrites. Renvoie (octets, rapport)."""
    try:
        out, _renames, report = E.clone_entity(data, source, new)
        s = E.S.parse(out)
    except (E.EEntite, E.S.ESarc) as e:
        raise EClone('entity: {}'.format(e))
    epe = [e for e in s.entries if not e.is_link and e.path.endswith('.epe') and e.data[:4] == W.RTPC_MAGIC]
    if len(epe) != 1:
        raise EClone('entity: {} RTPC .epe entries, 1 expected'.format(len(epe)))
    old_text = _tuning_text(epe[0].data)
    if old_text is None:
        raise EClone('entity: no tuning_file property (0x{:08x}) in {}'.format(H_TUNING_FILE, epe[0].path))
    slashes = old_text.replace('\\', '/')
    if not slashes.endswith('.wtune'):
        raise EClone('entity: tuning_file "{}": .wtune extension expected'.format(old_text))
    old_entry = slashes + 'c'
    folder = slashes.rpartition('/')[0]
    new_text = (folder + '/' if folder else '') + new + '.wtune'
    if '\\' in old_text:
        new_text = new_text.replace('/', '\\')
    new_entry = new_text.replace('\\', '/') + 'c'
    tun = [e for e in s.entries if not e.is_link and e.path.replace('\\', '/') == old_entry]
    if len(tun) != 1:
        raise EClone('entity: the tuning {} is not embedded in the entity (SARC: {} entries)'.format(
            old_entry, len(tun)))
    # source deja clonee (une arme copiee d'une arme maison) : son reglage porte son nom, clone_entity l'a renomme
    renomme = old_entry == new_entry
    if not renomme and any(e.path.replace('\\', '/') == new_entry for e in s.entries):
        raise EClone('entity: entry {} already exists'.format(new_entry))
    tuning, lines = tun[0].data, []
    if preparer is not None:                    # emprunts a d'autres armes, avant les valeurs demandees
        tuning, lines = preparer(tuning)
    if reglages:
        try:
            tuning, ecrites = AR.modifier(tuning, reglages)
            lines = lines + ecrites
        except (AR.EArmetune, AR.AT.EAmmotune) as e:
            raise EClone('tuning: {}'.format(e))
    epe_new = epe[0].data
    report = list(report)
    if not renomme:
        epe_new, _changes = E.patch_rtpc(epe[0].data, {old_text.encode('utf-8'): new_text.encode('utf-8')})
        back, _ = E.patch_rtpc(epe_new, {new_text.encode('utf-8'): old_text.encode('utf-8')})
        if back != epe[0].data:
            raise EClone('check: the corrected .epe does not give back the original once tuning_file is restored')
        report += ['  {}: tuning_file "{}" -> "{}"'.format(epe[0].path, old_text, new_text),
                   '  entry renamed: {} -> {}'.format(tun[0].path, new_entry)]
    report += ['  tuning ' + l for l in lines]
    entries = []
    for e in s.entries:
        if e is epe[0]:
            entries.append(E.S.Entry(e.path, epe_new, len(epe_new)))
        elif e is tun[0]:
            entries.append(E.S.Entry(new_entry, tuning, len(tuning)))
        elif e.is_link:
            entries.append(E.S.Entry(e.path, None, e.length))
        else:
            entries.append(E.S.Entry(e.path, e.data, len(e.data)))
    built = E.S.reecrire(s.version, entries, EClone)
    verifier_entite(out, built, epe[0].path, tun[0].path, new_entry)
    return built, report


def verifier_entite(before: bytes, after: bytes, epe_path: str, old_tuning: str, new_tuning: str) -> None:
    """Meme nombre d'entrees dans le meme ordre, liens identiques, seules changent le .epe (chemin du reglage) et
    l'entree du reglage (nouveau chemin, memes valeurs hors celles demandees : verifie par armetune.modifier)."""
    a, b = E.S.parse(before), E.S.parse(after)
    if len(a.entries) != len(b.entries) or a.version != b.version:
        raise EClone('check: number of entries or version of the entity differ')
    for x, y in zip(a.entries, b.entries):
        expected = new_tuning if x.path == old_tuning else x.path
        if y.path != expected or x.is_link != y.is_link:
            raise EClone('check: entry {} became {}'.format(x.path, y.path))
        if x.is_link:
            if x.length != y.length:
                raise EClone('check: size of the link {} changed'.format(x.path))
        elif x.path not in (epe_path, old_tuning) and x.data != y.data:
            raise EClone('check: content of {} changed'.format(x.path))


# ---------------------------------------------------------------------------
# Placement des lunettes (.attachtunec embarque dans l'entite de chaque lunette)
# ---------------------------------------------------------------------------

H_SIGHTS = W.name_hash('sights')   # 0x71b61a34, categorie des lunettes d'equipment_data


def sights_compatibles(tree, new: str) -> List[str]:
    """Noms des lunettes dont la liste de compatibilite (proprietes texte) nomme ``new``."""
    cat = W.node_get_child(tree.root_node, H_SIGHTS)
    out = []
    for item in (cat.child_table if cat is not None else []):
        compat = W.node_get_child(item, CM.H_COMPAT)
        if compat is not None and any(p.type == k_type_str and bytes(p.data).decode('utf-8', 'replace') == new
                                      for p in compat.prop_table):
            p = W.node_get_prop(item, CM.H_NAME)
            out.append(bytes(p.data).decode('utf-8', 'replace') if p is not None else '0x{:08x}'.format(item.name_hash))
    return out


def sights_compatibles_toutes(tree) -> List[str]:
    """Noms de toutes les lunettes d'equipment_data."""
    cat = W.node_get_child(tree.root_node, H_SIGHTS)
    out = []
    for item in (cat.child_table if cat is not None else []):
        p = W.node_get_prop(item, CM.H_NAME)
        out.append(bytes(p.data).decode('utf-8', 'replace') if p is not None else '0x{:08x}'.format(item.name_hash))
    return out


def _weapon_rows(ed, weapons):
    header, elem_type, size, _a = ed.array(weapons)
    offset, count = ed.array_state(header)
    rows = [bytes(ed.buf[offset + k * size:offset + (k + 1) * size]) for k in range(count)]
    member = ed.member(elem_type, 'WeaponKey')
    return rows, member.offset


def ajouter_attache(data: bytes, source: str, new: str) -> Tuple[bytes, List[str]]:
    """Ajoute au .attachtunec d'une lunette (ADF AttachData : tableau Weapons de WeaponAttachData, un element par arme)
    l'element de ``new``, copie de celui de ``source`` avec sa WeaponKey (hash32 du nom) changee : decalage de la
    lunette, du rail et de l'adaptateur identiques. Renvoie (octets, rapport). Le tableau grandit d'un element ; la
    table de chaines hachees du fichier (noms en clair, pour les outils) n'est pas completee."""
    try:
        adf = AR.AT.decode(data)
        ed = AR.AE.InstanceEditor(adf, data, 0)
        weapons = adf.table_instance_full_values[0].value['Weapons']
        rows, key_pos = _weapon_rows(ed, weapons)
        keys = [struct.unpack_from('<I', r, key_pos)[0] for r in rows]
        hs, hn = W.name_hash(source), W.name_hash(new)
        if hn in keys:
            raise EClone('attachtunec: "{}" is already in it'.format(new))
        if hs not in keys:
            raise EClone('attachtunec: no entry for "{}" (0x{:08x}), {} weapons'.format(source, hs, len(keys)))
        row = bytearray(rows[keys.index(hs)])
        struct.pack_into('<I', row, key_pos, hn)
        ed.grow(weapons, [bytes(row)])
        out = ed.result()
        adf2 = AR.AT.decode(out)
        ed2 = AR.AE.InstanceEditor(adf2, out, 0)
        rows2, _p = _weapon_rows(ed2, adf2.table_instance_full_values[0].value['Weapons'])
        if rows2 != rows + [bytes(row)]:
            raise EClone('check: the array read back is not the original plus the new entry')
        if len(adf2.table_instance) != len(adf.table_instance) or len(adf2.table_typedef) != len(adf.table_typedef):
            raise EClone('check: instances or types differ')
        head = AR.AE.verify_chain(adf, data, 0)
        AR.AE.verify_chain(adf2, out, 0, head[0] if head else None)
    except AR.AE.EAdfEcriture as e:
        raise EClone('attachtunec: {}'.format(e))
    return out, ['WeaponAttachData entry copied from {} (0x{:08x} -> 0x{:08x}), {} -> {} weapons'.format(
        source, hs, hn, len(rows), len(rows) + 1)]


def attacher_lunette(ee: bytes, source: str, new: str) -> Tuple[bytes, List[str]]:
    """Entite d'une lunette avec son .attachtunec complete ; le reste de l'archive est recopie tel quel."""
    try:
        s = E.S.parse(ee)
    except E.S.ESarc as e:
        raise EClone('sight entity: {}'.format(e))
    att = [e for e in s.entries if not e.is_link and e.path.endswith('.attachtunec')]
    if len(att) != 1:
        raise EClone('sight entity: {} .attachtunec entries, 1 expected'.format(len(att)))
    new_att, lines = ajouter_attache(att[0].data, source, new)
    entries = []
    for e in s.entries:
        if e.is_link:
            entries.append(E.S.Entry(e.path, None, e.length))
        else:
            data = new_att if e is att[0] else e.data
            entries.append(E.S.Entry(e.path, data, len(data)))
    return E.S.reecrire(s.version, entries, EClone), lines


# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------

def construire(vfs, arme: Arme, base: Optional[Path] = None,
               etape: Optional[Callable[[str], None]] = None, textes: Optional[list] = None) -> Resultat:
    """
    Produit en memoire les fichiers du dropzone pour la nouvelle arme : equipment_data.bin, spawn_weapon_defs.bin,
    l'entite .ee (avec son reglage propre) et, si des textes sont donnes, string_ids.stringlookup. Tout est relu et
    verifie : retirer l'arme et ses entrees de compatibilite redonne l'original. Leve EClone en cas de refus.

    ``textes`` : liste ou ranger les cles de texte au lieu d'ecrire string_ids.stringlookup ; l'appelant les ecrit
    alors en une fois (construire_mod : plusieurs armes, et le fichier du jeu grossit a chaque reecriture).
    """
    import stringlookup as SL
    arme.valider()

    def step(text: str):
        if etape is not None:
            etape(text)

    produced: Dict[str, bytes] = {}
    step('equipment_data, spawn_weapon_defs')
    eq_bytes, eq_src = CM.load(vfs, base, EQUIPMENT_DATA)
    sp_bytes, sp_src = CM.load(vfs, base, SPAWN_WEAPON)
    eq_tree, sp_tree = W.rtpc_from_bytes(eq_bytes), W.rtpc_from_bytes(sp_bytes)
    for tree, prop, src in ((eq_tree, CM.H_NAME, eq_src), (sp_tree, CM.H_SPAWN_NAME, sp_src)):
        if CM.item_matches(tree.root_node, arme.nom, prop):
            raise EClone('"{}" already exists in {}: name already used (command already run on this base?)'.format(
                arme.nom, src))
    report = ['# New weapon "{}" copied from "{}"'.format(arme.nom, arme.source), '',
              'Origin: ' + eq_src, 'Origin: ' + sp_src, '']

    step('equipment_data: new weapon and compatibilities')
    _, eq_item, lines = clone_equipment_arme(eq_tree, arme.source, arme.nom, arme.libelle, arme.prix)
    report += lines
    for spec in arme.champs:
        _, fld, value = CM.parse_field_spec(spec, with_item=False)
        old, new = CM.set_field(eq_item, fld, value, 'new weapon')
        report.append('  field {}: {} -> {}'.format(fld, old, new))
    report += CM.debloquer(eq_item, arme.champs, arme.source)
    text_entries, lines = CM.display_keys(eq_item, arme.nom, arme.nom_affiche, arme.description)
    report += lines
    icones: List[str] = []
    if arme.icone or arme.icone_de:
        step('icon')
        v_icon, icon_bytes, lines = CM.own_icon(vfs, eq_tree, eq_item, arme, lambda v: CM.load(vfs, base, v))
        report += lines
        produced[v_icon] = icon_bytes
        icones.append(v_icon)
    added, lines, vues_empruntees = compatibilites(eq_tree, arme)
    report += ['  compatibility: {} item(s) also name the new weapon'.format(added)] + lines
    report += ['  {}: incompatible, left to {}'.format(n, arme.source) for n in arme.incompatibles]

    step('entity and tuning')
    src_entity = CM.entity_path_of(sp_tree, arme.source)
    if arme.source not in src_entity:
        raise EClone('the path of the source entity does not contain its name: {}'.format(src_entity))
    entity_path = src_entity.replace(arme.source, arme.nom)
    ee_bytes, ee_src = CM.load(vfs, base, src_entity)
    preparer = None
    if arme.zerotage_de or vues_empruntees:
        preparer = EA.preparer_reglage(vfs, base, sp_tree, arme.zerotage_de, vues_empruntees,
                                       sights_compatibles(eq_tree, arme.nom))
    entity_out, lines = cloner_entite(ee_bytes, arme.source, arme.nom, arme.reglages, preparer)
    report += ['Origin: ' + ee_src] + lines
    if arme.cartouches_de:
        step('cartridge models')
        entity_out, lines = EA.cartouches(entity_out, vfs, base, sp_tree, arme.cartouches_de)
        report += lines
    extras: List[str] = []
    if arme.son_de:
        step('shot sound')
        son_ee, son_src = CM.load(vfs, base, CM.entity_path_of(sp_tree, arme.son_de))
        entity_out, lines = SON.changer(entity_out, SON.son_de_tir(son_ee, arme.son_de))
        extras += ['', 'Shot sound of {}'.format(arme.son_de), 'Origin: ' + son_src] + lines
    player_files: List[str] = []
    if arme.cadence is not None:
        step('rate of fire: the player animations (about 1 min)')
        entity_out, tables, lines = AA.regler_cadence(entity_out, arme.source, arme.nom, arme.cadence,
                                                      lambda v: CM.load(vfs, base, v), arme.modificateur)
        extras += lines
        produced.update(tables)
        player_files = list(tables)
    produced[entity_path] = entity_out

    _, sp_item, lines = CM.clone_spawn(sp_tree, arme.source, arme.nom, entity_path, arme.etiquettes)
    report += lines + extras

    rail_files: List[str] = []
    scope_files: List[str] = []
    sight_names = sights_compatibles(eq_tree, arme.nom) if arme.lunettes else []
    if arme.rail or sight_names:
        sg_bytes, sg_src = CM.load(vfs, base, SPAWN_SIGHT)
        sg_tree = W.rtpc_from_bytes(sg_bytes)
    sans_entite = [n for n in sight_names if not CM.item_matches(sg_tree.root_node, n, CM.H_SPAWN_NAME)]
    for name in sans_entite:                     # cas du fusil a pompe : une lunette listee que le jeu ne fabrique pas
        report += ['', 'Sight "{}" not found in {}: nothing to place'.format(name, sg_src)]
    sight_names = [n for n in sight_names if n not in sans_entite]
    if sight_names:
        step('sights: placement of the weapon')
        report += ['', 'Sights: weapon entry added to the .attachtunec of {} sight(s) (their entity is copied into '
                       'the mod):'.format(len(sight_names))]
        for name in sight_names:
            path = CM.entity_path_of(sg_tree, name)
            ee, _src = CM.load(vfs, base, path)
            produced[path], lines = attacher_lunette(ee, vues_empruntees.get(name, arme.source), arme.nom)
            scope_files.append(path)
            report += ['  {} ({}): {}'.format(name, path, l) for l in lines]
    if arme.rail:
        step('sight rail')
        rail_src, rail_new = arme.source + '_rail_01', arme.nom + '_rail_01'
        if not CM.item_matches(sg_tree.root_node, rail_src, CM.H_SPAWN_NAME):
            report += ['', 'Rail: "{}" not found in {}: no rail copied'.format(rail_src, sg_src)]
        else:
            if CM.item_matches(sg_tree.root_node, rail_new, CM.H_SPAWN_NAME):
                raise EClone('"{}" already exists in {}'.format(rail_new, sg_src))
            rail_entity = CM.entity_path_of(sg_tree, rail_src)
            if rail_src not in rail_entity:
                raise EClone('the path of the rail entity does not contain its name: {}'.format(rail_entity))
            rail_entity_new = rail_entity.replace(rail_src, rail_new)
            try:
                rail_ee, rail_ee_src = CM.load(vfs, base, rail_entity)
            except SystemExit:          # fusils de chasse : l'entree d'origine nomme un fichier que le jeu n'a pas
                rail_ee = None
            if rail_ee is not None:
                try:
                    rail_out, _renames, rail_lines = E.clone_entity(rail_ee, rail_src, rail_new)
                except (E.EEntite, E.S.ESarc) as e:
                    raise EClone('rail: entity: {}'.format(e))
            _, sg_item, lines = CM.clone_spawn(sg_tree, rail_src, rail_new, rail_entity_new, None)
            sg_out = W.rtpc_to_binary(sg_tree)
            CM.verify_addition(sg_bytes, sg_out, sg_item.name_hash)
            report += ['', 'Rail: {} copied as {}'.format(rail_src, rail_new), 'Origin: ' + sg_src] + lines
            produced[SPAWN_SIGHT] = sg_out
            rail_files = [SPAWN_SIGHT]
            if rail_ee is None:
                report += ['Rail entity: {} does not exist in the game; only the entry is copied, as for the '
                           'source weapon'.format(rail_entity)]
            else:
                report += ['Origin: ' + rail_ee_src] + rail_lines
                produced[rail_entity_new] = rail_out
                rail_files.append(rail_entity_new)

    step('check equipment_data, spawn_weapon_defs')
    eq_out, sp_out = W.rtpc_to_binary(eq_tree), W.rtpc_to_binary(sp_tree)
    verifier_equipment(eq_bytes, eq_out, eq_item.name_hash, arme.nom, added)
    CM.verify_addition(sp_bytes, sp_out, sp_item.name_hash)
    produced[EQUIPMENT_DATA], produced[SPAWN_WEAPON] = eq_out, sp_out

    order = [EQUIPMENT_DATA, SPAWN_WEAPON, entity_path] + rail_files + scope_files + icones + player_files
    if arme.stats:
        import adf_ajouter_ligne as AL
        from lecteur import FileReader
        step('equipment_stats_ui')
        st_bytes, st_src = CM.load(vfs, base, AL.STATS_UI)
        st_out, lines = CM.ajouter_stats(AL.decoder(FileReader(vfs)), st_bytes, arme.stats_de or arme.source,
                                         arme.nom, arme.stats_valeurs, arme.stats_cellules_propres)
        report += ['Origin: ' + st_src, 'equipment_stats_ui: row added, read back by DECA (original plus this '
                                          'row, nothing else)'] + lines
        produced[AL.STATS_UI] = st_out
        order.append(AL.STATS_UI)
    if text_entries and textes is not None:
        textes.extend(text_entries)
    elif text_entries:
        step('string_ids ({} key(s), the game file takes about 40 s)'.format(len(text_entries)))
        si_bytes, si_src = CM.load(vfs, base, SL.STRING_IDS)
        strings_out, _plan = CM.ajouter_textes(si_bytes, text_entries)
        report += ['Origin: ' + si_src, 'string_ids: keys added in the {} languages, read back'.format(len(SL.LANGUES))]
        for e in text_entries:
            report.append('  {}:'.format(e.cle))
            report += CM.detail_textes(e)
        produced[SL.STRING_IDS] = strings_out
        order.append(SL.STRING_IDS)
    report += ['', 'Check: read back, and identical to the originals once the new weapon is removed.']
    return Resultat([(v, produced[v]) for v in order], report)


# ---------------------------------------------------------------------------
# Programme principal
# ---------------------------------------------------------------------------

def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    ap = argparse.ArgumentParser(description='Ajoute une arme copiee d\'une arme existante.')
    ap.add_argument('projet', help='projet DECA (dossier contenant db\\core.db)')
    ap.add_argument('--source', required=True, help='arme copiee, ex : equipment_weapon_ba_rifle_243_01')
    ap.add_argument('--nom', required=True, help='nom de la nouvelle arme, ex : equipment_weapon_ba_rifle_243_test_01')
    ap.add_argument('--libelle', help='libelle anglais (propriete note)')
    ap.add_argument('--prix', type=int, help='prix en magasin')
    ap.add_argument('--nom-affiche', action='append', default=[], metavar='[LANGUE=]TEXTE',
                    help='nom affiche en jeu (option repetable ; voir cloner_munition.py)')
    ap.add_argument('--description', action='append', default=[], metavar='[LANGUE=]TEXTE',
                    help='description affichee en jeu, meme forme que --nom-affiche')
    ap.add_argument('--champ', action='append', default=[], metavar='CHAMP=VALEUR',
                    help='change un champ de la ligne equipment_data de la nouvelle arme (option repetable)')
    ap.add_argument('--reglage', action='append', default=[], metavar='CHAMP=VALEUR',
                    help='change un champ du reglage .wtunec de la nouvelle arme (option repetable), ex : damage=260 ; '
                         'champs : python cotw\\armetune.py PROJET CHEMIN.wtunec')
    ap.add_argument('--icone', metavar='IMAGE',
                    help='icone de la nouvelle arme, fabriquee depuis cette image (voir icone.py ; l\'en-tete est celui de '
                         'l\'icone de la source)')
    ap.add_argument('--icone-de', metavar='OBJET', help='copie l\'icone d\'un autre objet du jeu')
    ap.add_argument('--son-de', metavar='ARME', help='son de tir d\'une autre arme du jeu (defaut : celui de la source)')
    ap.add_argument('--cadence', type=float, metavar='FACTEUR',
                    help='vitesse du rearmement, en fois celle de la source, ex : 0.94 ; l\'arme recoit son propre jeu '
                         'd\'animations et le mod remplace les deux tables d\'animations du joueur')
    ap.add_argument('--modificateur', metavar='MOD_WEAPON_NOM',
                    help='avec --cadence : nom du jeu d\'animations cree (defaut : d\'apres --nom)')
    ap.add_argument('--compatibles', metavar='A,B,C',
                    help='objets (munitions, lunettes) qui recoivent la nouvelle arme (defaut : tous ceux qui listent la source)')
    ap.add_argument('--incompatibles', metavar='A,B,C',
                    help='objets (une mire, par exemple) qui ne vont pas sur la nouvelle arme, bien qu\'ils listent la source')
    ap.add_argument('--munitions-de', metavar='ARME,ARME',
                    help='armes dont la nouvelle recoit aussi les munitions (un autre calibre, par exemple)')
    ap.add_argument('--lunettes-de', metavar='ARME,ARME',
                    help='armes dont elle recoit aussi les lunettes (hors mires fixes), posees comme sur elles')
    ap.add_argument('--zerotage-de', metavar='ARME', help='arme dont prendre les distances de zerotage')
    ap.add_argument('--cartouches-de', metavar='ARME',
                    help='arme dont prendre les modeles de cartouche et de douille (la source doit en montrer)')
    ap.add_argument('--etiquettes', metavar='A,B,C', help='etiquettes de spawn, a la place de celles de la source')
    ap.add_argument('--sans-lunettes', action='store_true',
                    help='ne pas ajouter l\'arme au .attachtunec des lunettes compatibles (sans cela, une lunette '
                         'montee sur le clone n\'a pas de position et n\'apparait pas)')
    ap.add_argument('--sans-rail', action='store_true',
                    help='ne pas copier le rail <arme>_rail_01 de spawn_sight_defs.bin (par defaut : copie)')
    ap.add_argument('--sans-stats', action='store_true',
                    help='ne pas ajouter de ligne a equipment_stats_ui.bin (par defaut : copie de celle de la source)')
    ap.add_argument('--stats-de', metavar='OBJET', help='ligne de stats copiee de celle d\'OBJET (defaut : la source)')
    ap.add_argument('--stat', action='append', default=[], metavar='COLONNE=VALEUR',
                    help='valeur d\'une colonne de la ligne de stats (option repetable), ex : "Accuracy=80"')
    ap.add_argument('--stats-cellules-propres', action='store_true',
                    help='chaque case de la ligne de stats a sa propre cellule')
    ap.add_argument('--sortie', required=True, help='dossier de sortie ; les fichiers sont ecrits dans SORTIE\\dropzone')
    ap.add_argument('--base', help='dossier au format dropzone dont partir, s\'il contient deja ces fichiers')
    ap.add_argument('--ecraser', action='store_true', help='remplacer des fichiers deja presents dans la sortie')
    args = ap.parse_args(argv)
    if args.sans_stats and (args.stats_de or args.stat or args.stats_cellules_propres):
        raise SystemExit('ERROR: --sans-stats cannot be used with --stats-de, --stat and --stats-cellules-propres')
    import adf_ajouter_ligne as AL
    try:
        reglages = CM.parse_assignments(args.reglage, '--reglage')
    except EClone as e:
        raise SystemExit('ERROR: {}'.format(e))
    def noms(texte):
        return [t.strip() for t in (texte or '').split(',') if t.strip()]

    arme = Arme(munitions_de=noms(args.munitions_de), lunettes_de=noms(args.lunettes_de),
                zerotage_de=args.zerotage_de, cartouches_de=args.cartouches_de,
                source=args.source, nom=args.nom, libelle=args.libelle, prix=args.prix, icone=args.icone,
                icone_de=args.icone_de, son_de=args.son_de, cadence=args.cadence, modificateur=args.modificateur,
                nom_affiche=list(args.nom_affiche), description=list(args.description), champs=list(args.champ),
                reglages=reglages, lunettes=not args.sans_lunettes, rail=not args.sans_rail, stats=not args.sans_stats, stats_de=args.stats_de,
                stats_valeurs=AL.parse_values(args.stat), stats_cellules_propres=args.stats_cellules_propres,
                compatibles=[c.strip() for c in args.compatibles.split(',') if c.strip()] if args.compatibles else None,
                incompatibles=[c.strip() for c in (args.incompatibles or '').split(',') if c.strip()],
                etiquettes=[t.strip() for t in args.etiquettes.split(',') if t.strip()] if args.etiquettes is not None else None)
    out_root = Path(args.sortie).expanduser().resolve() / 'dropzone'
    vfs = _projet.open_project(args.projet)
    base = _projet.base_dir(args.base)
    try:
        result = construire(vfs, arme, base)
        if not args.ecraser:
            CM.verifier_absents(result.chemins(), out_root)
    except (EClone, FileExistsError) as e:
        raise SystemExit('ERROR: {}'.format(e))
    report = result.rapport + CM.ecrire_fichiers(result.fichiers, out_root)
    text = '\n'.join(report) + '\n'
    (out_root.parent / 'rapport_clonage_arme.txt').write_text(text, encoding='utf-8')
    sys.stdout.write(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
