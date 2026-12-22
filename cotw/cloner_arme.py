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
  * string_ids.stringlookup : nom et description affiches.

La copie reçoit sa propre entite et son propre .wtunec (renomme <nom>.wtunec, tuning_file corrige) : ses valeurs
(degats, dispersion, recul, vitesse de la balle, zero des lunettes...) se changent sans toucher la source.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\cloner_arme.py PROJET --source equipment_weapon_ba_rifle_243_01 --nom equipment_weapon_ba_rifle_243_test_01 ^
        --nom-affiche "RANGER .243 TEST" --reglage damage=260 --sortie D:\\dev\\mods\\essai_arme
"""
import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import armetune as AR  # noqa: E402
import cloner_munition as CM  # noqa: E402
import entite as E  # noqa: E402
import deca.ff_rtpc_write as W  # noqa: E402
from deca.ff_rtpc import k_type_str  # noqa: E402

EClone = CM.EClone
EQUIPMENT_DATA = CM.EQUIPMENT_DATA
SPAWN_WEAPON = CM.SPAWN_WEAPON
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
    etiquettes: Optional[List[str]] = None

    def valider(self):
        if not self.nom or not self.nom.isascii() or not self.nom.replace('_', '').isalnum():
            raise EClone('nom "{}" refuse : lettres ASCII, chiffres et _ seulement'.format(self.nom))
        if self.nom == self.source:
            raise EClone('le nom de la nouvelle arme doit differer de la source')
        if self.prix is not None and self.prix < 0:
            raise EClone('prix negatif')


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
        raise EClone('"{}" n\'est pas dans la categorie weapons : ce n\'est pas une arme'.format(source))
    report = ['equipment_data : arme source trouvee, {} proprietes, {} enfants'.format(
        len(src.prop_table), len(src.child_table))]
    item = W.clone_node(src)
    item.name_hash = W.name_hash(new)
    CM.set_str(item, CM.H_NAME, new, 'name')
    n = CM.replace_hash_values(item, W.name_hash(source), W.name_hash(new))
    report.append('  hash du noeud : 0x{:08x} -> 0x{:08x} ; u32 = hash de l\'ancien nom remplaces : {}'.format(
        src.name_hash, item.name_hash, n))
    if label is not None:
        report.append('  libelle (note) : "{}" -> "{}"'.format(CM.set_str(item, CM.H_NOTE, label, 'note'), label))
    if price is not None:
        report.append('  prix : {} -> {}'.format(CM.set_u32(item, CM.H_PRICE, price, 'prix'), price))
    index = CM.insert_sorted(parent, item)
    report.append('  insere en position {} sur {} dans la categorie weapons'.format(index, len(parent.child_table)))
    return parent, item, report


def _name_of(entry) -> str:
    p = W.node_get_prop(entry, CM.H_EQUIPMENT_NAME)
    return bytes(p.data).decode('utf-8', 'replace') if p is not None else ''


def ajouter_compatibilite(tree, source: str, new: str, seulement: Optional[Sequence[str]] = None):
    """Chaque objet dont la liste de compatibilite nomme ``source`` nomme aussi ``new`` (entree copiee de celle de la
    source, cle hash32("compatibility_<i>") du premier index libre). Renvoie (nombre, rapport)."""
    lines = []
    wanted = set(seulement) if seulement is not None else None

    def walk(node):
        for item in node.child_table:
            compat = W.node_get_child(item, CM.H_COMPAT)
            if compat is not None:
                entries = [c for c in compat.child_table if W.node_get_prop(c, CM.H_EQUIPMENT_NAME) is not None]
                src = next((c for c in entries if _name_of(c) == source), None)
                p = W.node_get_prop(item, CM.H_NAME)
                item_name = bytes(p.data).decode('utf-8', 'replace') if p is not None else '0x{:08x}'.format(item.name_hash)
                if src is not None and (wanted is None or item_name in wanted):
                    if any(_name_of(c) == new for c in entries):
                        raise EClone('{} nomme deja "{}"'.format(item_name, new))
                    used = {c.name_hash for c in compat.child_table}
                    i = 0
                    while CM.compat_key(i) in used:
                        i += 1
                    e = W.clone_node(src)
                    e.name_hash = CM.compat_key(i)
                    CM.set_str(e, CM.H_EQUIPMENT_NAME, new, 'entree de compatibilite')
                    compat.child_table = sorted(compat.child_table + [e], key=lambda c: c.name_hash)
                    compat.child_map = {c.name_hash: c for c in compat.child_table}
                    compat.child_count = len(compat.child_table)
                    lines.append('  {} : compatibility_{} -> {}'.format(item_name, i, new))
            walk(item)

    walk(tree.root_node)
    if wanted is not None:
        missing = sorted(wanted - {l.split(' : ')[0].strip() for l in lines})
        if missing:
            raise EClone('objets qui ne listent pas "{}" : {}'.format(source, ', '.join(missing)))
    return len(lines), lines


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
        raise EClone('verification : {} objet(s) de hash 0x{:08x}, 1 attendu'.format(len(hits), new_hash))
    CM.remove_child(*hits[0])
    removed = [0]

    def strip(node):
        compat = W.node_get_child(node, CM.H_COMPAT)
        if compat is not None:
            for e in [c for c in compat.child_table if _name_of(c) == new]:
                CM.remove_child(compat, e)
                removed[0] += 1
        for c in node.child_table:
            strip(c)

    strip(prod.root_node)
    if removed[0] != added:
        raise EClone('verification : {} entree(s) de compatibilite retrouvee(s), {} ajoutee(s)'.format(removed[0], added))
    diff = W.rtpc_diff(orig, prod)
    if diff:
        raise EClone('verification : le fichier produit differe de l\'original ailleurs que sur l\'ajout : ' + diff)
    if W.rtpc_to_binary(orig) != original:
        raise EClone('verification : l\'original ne se reecrit pas a l\'identique')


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


def cloner_entite(data: bytes, source: str, new: str, reglages: Dict[str, str]) -> Tuple[bytes, List[str]]:
    """Copie l'entite d'une arme : entrees portant le nom de la source renommees (E.clone_entity), puis son .wtunec
    renomme <new>.wtunec, tuning_file du .epe corrige, valeurs ``reglages`` ecrites. Renvoie (octets, rapport)."""
    try:
        out, _renames, report = E.clone_entity(data, source, new)
        s = E.S.parse(out)
    except (E.EEntite, E.S.ESarc) as e:
        raise EClone('entite : {}'.format(e))
    epe = [e for e in s.entries if not e.is_link and e.path.endswith('.epe') and e.data[:4] == W.RTPC_MAGIC]
    if len(epe) != 1:
        raise EClone('entite : {} entree(s) .epe RTPC, 1 attendue'.format(len(epe)))
    old_text = _tuning_text(epe[0].data)
    if old_text is None:
        raise EClone('entite : pas de propriete tuning_file (0x{:08x}) dans {}'.format(H_TUNING_FILE, epe[0].path))
    slashes = old_text.replace('\\', '/')
    if not slashes.endswith('.wtune'):
        raise EClone('entite : tuning_file "{}" : extension .wtune attendue'.format(old_text))
    old_entry = slashes + 'c'
    folder = slashes.rpartition('/')[0]
    new_text = (folder + '/' if folder else '') + new + '.wtune'
    if '\\' in old_text:
        new_text = new_text.replace('/', '\\')
    new_entry = new_text.replace('\\', '/') + 'c'
    tun = [e for e in s.entries if not e.is_link and e.path.replace('\\', '/') == old_entry]
    if len(tun) != 1:
        raise EClone('entite : le reglage {} n\'est pas embarque dans l\'entite (SARC : {} entree(s))'.format(
            old_entry, len(tun)))
    if any(e.path.replace('\\', '/') == new_entry for e in s.entries):
        raise EClone('entite : l\'entree {} existe deja'.format(new_entry))
    tuning, lines = tun[0].data, []
    if reglages:
        try:
            tuning, lines = AR.modifier(tuning, reglages)
        except (AR.EArmetune, AR.AT.EAmmotune) as e:
            raise EClone('reglage : {}'.format(e))
    epe_new, changes = E.patch_rtpc(epe[0].data, {old_text.encode('utf-8'): new_text.encode('utf-8')})
    back, _ = E.patch_rtpc(epe_new, {new_text.encode('utf-8'): old_text.encode('utf-8')})
    if back != epe[0].data:
        raise EClone('verification : le .epe corrige ne redonne pas l\'original une fois tuning_file remis')
    report = list(report) + ['  {} : tuning_file "{}" -> "{}"'.format(epe[0].path, old_text, new_text),
                             '  entree renommee : {} -> {}'.format(tun[0].path, new_entry)]
    report += ['  reglage ' + l for l in lines]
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
    built, _offsets = E.S.build(E.S.Sarc(s.version, entries))
    verifier_entite(out, built, epe[0].path, tun[0].path, new_entry)
    return built, report


def verifier_entite(before: bytes, after: bytes, epe_path: str, old_tuning: str, new_tuning: str) -> None:
    """Meme nombre d'entrees dans le meme ordre, liens identiques, seules changent le .epe (chemin du reglage) et
    l'entree du reglage (nouveau chemin, memes valeurs hors celles demandees : verifie par armetune.modifier)."""
    a, b = E.S.parse(before), E.S.parse(after)
    if len(a.entries) != len(b.entries) or a.version != b.version:
        raise EClone('verification : nombre d\'entrees ou version de l\'entite differents')
    for x, y in zip(a.entries, b.entries):
        expected = new_tuning if x.path == old_tuning else x.path
        if y.path != expected or x.is_link != y.is_link:
            raise EClone('verification : entree {} devenue {}'.format(x.path, y.path))
        if x.is_link:
            if x.length != y.length:
                raise EClone('verification : taille du lien {} modifiee'.format(x.path))
        elif x.path not in (epe_path, old_tuning) and x.data != y.data:
            raise EClone('verification : contenu de {} modifie'.format(x.path))


# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------

def construire(vfs, arme: Arme, base: Optional[Path] = None,
               etape: Optional[Callable[[str], None]] = None) -> Resultat:
    """
    Produit en memoire les fichiers du dropzone pour la nouvelle arme : equipment_data.bin, spawn_weapon_defs.bin,
    l'entite .ee (avec son reglage propre) et, si des textes sont donnes, string_ids.stringlookup. Tout est relu et
    verifie : retirer l'arme et ses entrees de compatibilite redonne l'original. Leve EClone en cas de refus.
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
            raise EClone('"{}" existe deja dans {} : nom deja utilise (commande deja lancee sur cette base ?)'.format(
                arme.nom, src))
    report = ['# Nouvelle arme "{}" copiee de "{}"'.format(arme.nom, arme.source), '',
              'Origine : ' + eq_src, 'Origine : ' + sp_src, '']

    step('equipment_data : nouvelle arme et compatibilites')
    _, eq_item, lines = clone_equipment_arme(eq_tree, arme.source, arme.nom, arme.libelle, arme.prix)
    report += lines
    for spec in arme.champs:
        _, fld, value = CM.parse_field_spec(spec, with_item=False)
        old, new = CM.set_field(eq_item, fld, value, 'nouvelle arme')
        report.append('  champ {} : {} -> {}'.format(fld, old, new))
    text_entries, lines = CM.display_keys(eq_item, arme.nom, arme.nom_affiche, arme.description)
    report += lines
    added, lines = ajouter_compatibilite(eq_tree, arme.source, arme.nom, arme.compatibles)
    report += ['  compatibilite : {} objet(s) nomment aussi la nouvelle arme'.format(added)] + lines

    step('entite et reglage')
    src_entity = CM.entity_path_of(sp_tree, arme.source)
    if arme.source not in src_entity:
        raise EClone('le chemin de l\'entite source ne contient pas son nom : {}'.format(src_entity))
    entity_path = src_entity.replace(arme.source, arme.nom)
    ee_bytes, ee_src = CM.load(vfs, base, src_entity)
    entity_out, lines = cloner_entite(ee_bytes, arme.source, arme.nom, arme.reglages)
    report += ['Origine : ' + ee_src] + lines
    produced[entity_path] = entity_out

    _, sp_item, lines = CM.clone_spawn(sp_tree, arme.source, arme.nom, entity_path, arme.etiquettes)
    report += lines

    step('verification equipment_data, spawn_weapon_defs')
    eq_out, sp_out = W.rtpc_to_binary(eq_tree), W.rtpc_to_binary(sp_tree)
    verifier_equipment(eq_bytes, eq_out, eq_item.name_hash, arme.nom, added)
    CM.verify_addition(sp_bytes, sp_out, sp_item.name_hash)
    produced[EQUIPMENT_DATA], produced[SPAWN_WEAPON] = eq_out, sp_out

    order = [EQUIPMENT_DATA, SPAWN_WEAPON, entity_path]
    if text_entries:
        step('string_ids ({} cle(s), le fichier du jeu prend environ 40 s)'.format(len(text_entries)))
        si_bytes, si_src = CM.load(vfs, base, SL.STRING_IDS)
        try:
            strings_out, plan = SL.add(SL.decode, si_bytes, text_entries)
            SL.verify(SL.decode, si_bytes, strings_out, plan)
        except (SL.EStringLookup, SL.AE.EAdfEcriture) as e:
            raise EClone('string_ids : {}'.format(e))
        report += ['Origine : ' + si_src, 'string_ids : cles ajoutees dans les {} langues, relues'.format(len(SL.LANGUES))]
        for e in text_entries:
            report.append('  {} :'.format(e.cle))
            report += ['    {} : {}'.format(code, t) for code, t in zip(SL.LANGUES, e.textes)]
        produced[SL.STRING_IDS] = strings_out
        order.append(SL.STRING_IDS)
    report += ['', 'Verification : relus, et identiques aux originaux une fois la nouvelle arme retiree.']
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
    ap.add_argument('--compatibles', metavar='A,B,C',
                    help='objets (munitions, lunettes) qui recoivent la nouvelle arme (defaut : tous ceux qui listent la source)')
    ap.add_argument('--etiquettes', metavar='A,B,C', help='etiquettes de spawn, a la place de celles de la source')
    ap.add_argument('--sortie', required=True, help='dossier de sortie ; les fichiers sont ecrits dans SORTIE\\dropzone')
    ap.add_argument('--base', help='dossier au format dropzone dont partir, s\'il contient deja ces fichiers')
    ap.add_argument('--ecraser', action='store_true', help='remplacer des fichiers deja presents dans la sortie')
    args = ap.parse_args(argv)
    try:
        reglages = CM.parse_assignments(args.reglage, '--reglage')
    except EClone as e:
        raise SystemExit('ERREUR : {}'.format(e))
    arme = Arme(source=args.source, nom=args.nom, libelle=args.libelle, prix=args.prix,
                nom_affiche=list(args.nom_affiche), description=list(args.description), champs=list(args.champ),
                reglages=reglages,
                compatibles=[c.strip() for c in args.compatibles.split(',') if c.strip()] if args.compatibles else None,
                etiquettes=[t.strip() for t in args.etiquettes.split(',') if t.strip()] if args.etiquettes is not None else None)
    out_root = Path(args.sortie).expanduser().resolve() / 'dropzone'
    vfs = _projet.open_project(args.projet)
    base = _projet.base_dir(args.base)
    try:
        result = construire(vfs, arme, base)
        for v_path in result.chemins():
            if not args.ecraser and (out_root / Path(v_path)).exists():
                raise EClone('fichier deja present (option --ecraser) : {}'.format(out_root / Path(v_path)))
    except EClone as e:
        raise SystemExit('ERREUR : {}'.format(e))
    report = result.rapport + CM.ecrire_fichiers(result.fichiers, out_root)
    text = '\n'.join(report) + '\n'
    (out_root.parent / 'rapport_clonage_arme.txt').write_text(text, encoding='utf-8')
    sys.stdout.write(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
