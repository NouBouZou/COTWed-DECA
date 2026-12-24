#!/usr/bin/env python3
"""
manifestes.py -- exploite les manifestes d'archives du depot Steam de debogage de theHunter: COTW (depot 518792).

Le depot de debogage (DepotDownloader, application 518790, depot 518792) livre, a cote des exe et des PDB, un dossier
archives_win64/ sans archive mais avec :
  - game_hash_names<N>.txt : le manifeste de game<N>.arc, une ligne par entree du .tab :
        HASH       BYTEOFFSET SIZE       DCOMP SIZE CONTENT DIGEST (SHA1)                     NAME
        0xC5ED121F 0x00000000 0x000032ED 0x000032ED b74ce54cbbaefd72d1f81ce535749a010aceab96  ai/aisystem.aisystunec
  - game_filelist.txt : les memes fichiers, en chemins de compilation (d:\\jenkins\\...\\intermediate\\...) ;
  - archives_digest.txt : le hash du contenu, la taille et le hash de nom de chaque .arc, .tab et manifeste.
Build 3413561 (versions.518792.txt, archives 3412188, mise a jour Goodnight Ranch) : 151 archives, 96 801 entrees ;
hash32(NAME) = HASH pour toutes ; aucune entree compressee (SIZE = DCOMP SIZE) ; offsets alignes sur 4 096 ; une
collision de hash32 (0xf18d95ea : une .hmddsc de game60, un .streampatch de game98). Le build precedent 3366163 avait
144 archives et 89 205 entrees (collision dans game57 et game95) : les numeros d'archive changent d'un build a l'autre,
auditer et corriger exigent un projet DECA scanne sur une installation du meme build que le depot.

Pourquoi : ce sont les noms officiels de toutes les entrees directes des .tab, la ou restaient les fichiers sans nom de
DECA (N1). Les SHA-1 permettent aussi de verifier qu'une installation correspond exactement a ce build (fichiers a jour,
non modifies) : un modloader doit savoir contre quelles archives il travaille.

Sous-commandes :
  noms DOSSIER [--out FICHIER]      noms de toutes les entrees (tries), apres controle hash32(nom) = hash
  stats DOSSIER                     entrees, archives, extensions, collisions
  verifier DOSSIER ARCHIVES         relit chaque entree dans ARCHIVES\\game<N>.arc (offset, taille) et compare son SHA-1
  auditer DOSSIER PROJET            compare le nom de chaque entree directe des .tab du projet DECA a celui du manifeste
                                    (meme archive, meme position) : noms justes, faux, absents ; ecrit un rapport et
                                    la liste des noms faux, avec les listes de noms du depot qui les contiennent et
                                    l'outil qui les a poses (scan ou session de renommer.py) ; lecture seule
  corriger DOSSIER PROJET           donne le nom du manifeste aux entrees au nom faux ou sans nom (entree exacte :
                                    archive et position), journal <projet>\\cotw_corrections_manifestes.tsv ;
                                    --simulation : affiche seulement ; DECA ferme
  annuler PROJET                    remet les noms d'avant les corrections du journal

DOSSIER : le dossier archives_win64 du depot de debogage ; ARCHIVES : archives_win64 de l'installation du jeu ;
PROJET : le projet DECA (work\\hp).

Pourquoi auditer : DECA nomme un fichier quand le hash32 d'une chaine connue tombe sur son hash. Sur 32 bits, une chaine
fausse peut tomber sur le hash d'un vrai fichier ; le nom faux bloque alors le vrai (renommer.py le refuse comme
collision). Le manifeste donne le nom exact de chaque entree, archive par archive : il tranche.

Pourquoi corriger ici et pas avec renommer.py : renommer.py nomme par hash (tous les noeuds d'un hash) et son annulation
remet les noeuds sans nom. Une correction remplace un nom existant sur une entree precise (le meme hash32 peut designer
deux vrais fichiers de deux archives : 0xf18d95ea) ; son annulation doit rendre l'ancien nom.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\recherche\\manifestes.py noms "D:\\dev\\debug files\\latest_cotw_debugfiles\\518790\\archives_win64" ^
        --out resources\\deca\\hp\\manifestes.txt
    python cotw\\recherche\\manifestes.py verifier "<depot>\\archives_win64" "<jeu>\\archives_win64"
    python cotw\\recherche\\manifestes.py auditer "<depot>\\archives_win64" D:\\dev\\work\\hp --out D:\\dev\\audits\\manifestes
    python cotw\\recherche\\manifestes.py corriger "<depot>\\archives_win64" D:\\dev\\work\\hp --simulation
"""
import argparse
import collections
import datetime
import hashlib
import re
import sys
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import _projet  # noqa: E402,F401  (chemin de deca)
from deca.hashes import hash32_func  # noqa: E402

HERE = Path(__file__).resolve().parents[1]
NAMES_OUT = HERE.parent / 'resources' / 'deca' / 'hp' / 'manifestes.txt'
_RX_LINE = re.compile(r'0x([0-9A-Fa-f]{8}) 0x([0-9A-Fa-f]{8}) 0x([0-9A-Fa-f]{8}) 0x([0-9A-Fa-f]{8}) ([0-9a-f]{40})  (\S.*?)\s*$')
_RX_FILE = re.compile(r'game_hash_names(\d+)\.txt$')
_RX_TAB = re.compile(r'(?:^|/)game(\d+)\.tab$', re.IGNORECASE)
REPO = HERE.parent
JOURNAL = 'cotw_corrections_manifestes.tsv'
RENOMMER_JOURNAL = 'cotw_renommages.tsv'      # renommer.JOURNAL (pas importe : renommer charge deca)


class Entry(NamedTuple):
    archive: int        # N de game<N>.arc
    hash: int           # hash32 du nom
    offset: int         # position dans le .arc
    size: int           # taille stockee
    dcomp_size: int     # taille decompressee (egale a size dans les builds 3366163 et 3413561)
    sha1: str           # SHA-1 du contenu
    name: str           # chemin virtuel


def read_manifest(path: Path, archive: int) -> Iterator[Entry]:
    with Path(path).open(encoding='utf-8', errors='replace') as f:
        for line in f:
            m = _RX_LINE.match(line)
            if m:
                yield Entry(archive, int(m.group(1), 16), int(m.group(2), 16), int(m.group(3), 16),
                            int(m.group(4), 16), m.group(5), m.group(6))


def read_folder(folder: Path) -> List[Entry]:
    """Toutes les entrees des game_hash_names<N>.txt du dossier, par numero d'archive croissant."""
    files = []
    for p in Path(folder).iterdir():
        m = _RX_FILE.search(p.name)
        if m:
            files.append((int(m.group(1)), p))
    if not files:
        raise SystemExit('ERREUR : aucun game_hash_names<N>.txt dans {}'.format(folder))
    entries: List[Entry] = []
    for archive, p in sorted(files):
        entries.extend(read_manifest(p, archive))
    return entries


def check_hashes(entries: List[Entry]) -> List[Entry]:
    """Entrees dont le hash ne correspond pas au nom (aucune attendue)."""
    return [e for e in entries if hash32_func(e.name) != e.hash]


def cmd_noms(args) -> int:
    entries = read_folder(Path(args.dossier))
    bad = check_hashes(entries)
    for e in bad[:20]:
        print('hash discordant : game{} 0x{:08x} {}'.format(e.archive, e.hash, e.name))
    bad_set = set(bad)
    names = sorted({e.name for e in entries if e not in bad_set})
    out = Path(args.out)
    out.write_text('\n'.join(names) + '\n', encoding='utf-8', newline='\n')
    print('{} entrees, {} noms -> {} ({} discordants exclus)'.format(len(entries), len(names), out, len(bad)))
    return 1 if bad else 0


def cmd_stats(args) -> int:
    entries = read_folder(Path(args.dossier))
    by_hash: Dict[int, List[Entry]] = collections.defaultdict(list)
    for e in entries:
        by_hash[e.hash].append(e)
    collisions = [v for v in by_hash.values() if len({e.name for e in v}) > 1]
    print('entrees : {} ; archives : {} ; noms distincts : {} ; hashes distincts : {}'.format(
        len(entries), len({e.archive for e in entries}), len({e.name for e in entries}), len(by_hash)))
    print('hash32(nom) = hash : {} / {}'.format(len(entries) - len(check_hashes(entries)), len(entries)))
    print('compressees (size != dcomp_size) : {}'.format(sum(1 for e in entries if e.size != e.dcomp_size)))
    for v in collisions:
        print('collision 0x{:08x} : {}'.format(v[0].hash, ' | '.join('game{} {}'.format(e.archive, e.name) for e in v)))
    ext = collections.Counter(e.name.rsplit('.', 1)[-1] for e in entries)
    print('extensions : ' + ', '.join('{} {}'.format(k, n) for k, n in ext.most_common(15)))
    return 0


def cmd_verifier(args) -> int:
    """Compare le SHA-1 de chaque entree relue dans les .arc de l'installation a celui du manifeste."""
    entries = read_folder(Path(args.dossier))
    arcs = Path(args.archives)
    counts = collections.Counter()
    shown = 0
    by_archive: Dict[int, List[Entry]] = collections.defaultdict(list)
    for e in entries:
        by_archive[e.archive].append(e)
    for archive in sorted(by_archive):
        path = arcs / 'game{}.arc'.format(archive)
        if not path.is_file():
            counts['archive absente'] += len(by_archive[archive])
            print('absente : {}'.format(path))
            continue
        with path.open('rb') as f:
            for e in sorted(by_archive[archive], key=lambda x: x.offset):
                if e.size != e.dcomp_size:
                    counts['compressee, non verifiee'] += 1
                    continue
                f.seek(e.offset)
                data = f.read(e.size)
                if len(data) != e.size:
                    state = 'tronquee'
                elif hashlib.sha1(data).hexdigest() == e.sha1:
                    state = 'identique'
                else:
                    state = 'differente'
                counts[state] += 1
                if state != 'identique' and shown < args.max:
                    shown += 1
                    print('{} : game{} {}'.format(state, archive, e.name))
    print(', '.join('{} {}'.format(k, n) for k, n in sorted(counts.items())))
    return 0 if set(counts) <= {'identique'} else 1


# ---------------------------------------------------------------------------------------------------------
# auditer
# ---------------------------------------------------------------------------------------------------------

class Ecart(NamedTuple):
    etat: str           # faux, sans nom, hash different, hors manifeste
    archive: int
    offset: int
    v_hash: Optional[int]
    nom_base: Optional[str]
    entree: Optional[Entry]
    node_id: Optional[int] = None


class TabEntry(NamedTuple):
    node_id: int
    offset: int
    v_hash: Optional[int]
    path: Optional[str]
    file_type: Optional[str]
    size_c: int         # taille stockee dans l'.arc (celle du manifeste)
    size_u: int         # taille decompressee, reecrite par ff_determine (AAF, ...)


def name_lists(repo: Path = REPO) -> List[Path]:
    """Listes de noms que le scan de DECA lit (db_processor.find_vpath_resources), pour dire d'ou vient un nom faux."""
    out = sorted((repo / 'resources' / 'deca' / 'hp').glob('*.txt'))
    out.append(repo / 'resources' / 'deca' / 'strings.txt')
    for sub in ('ghidra_strings', 'field_strings'):
        out += sorted((repo / 'resources' / 'deca' / sub).glob('*'))
    out += sorted((repo / 'cotw' / 'dictionnaires').glob('*_noms.tsv'))
    out += [repo.parent / 'work' / 'filenames.txt', repo.parent / 'work' / 'strings.txt']
    return [p for p in out if p.is_file()]


def find_in_lists(names: Set[str], lists: Iterable[Path], repo: Path = REPO) -> Dict[str, List[str]]:
    """nom -> listes (chemin relatif au depot) qui le contiennent. Les .tsv : nom en colonne 3 (hash, largeur, nom)."""
    wanted = {n.encode('utf-8') for n in names}
    found: Dict[str, List[str]] = collections.defaultdict(list)
    for path in lists:
        label = str(path)
        for base, prefix in ((repo, ''), (repo.parent, '../')):
            try:
                label = prefix + path.resolve().relative_to(base.resolve()).as_posix()
                break
            except ValueError:
                continue
        hits = set()
        with path.open('rb') as f:
            for line in f:
                if path.suffix == '.tsv':
                    cols = line.rstrip(b'\r\n').split(b'\t')
                    s = cols[2].strip() if len(cols) >= 3 and not line.startswith(b'#') else b''
                else:
                    s = line.strip()
                if s in wanted:
                    hits.add(s)
        for s in hits:
            found[s.decode('utf-8')].append(label)
    return found


def load_tab_entries(conn) -> Tuple[Dict[int, str], Dict[int, List[TabEntry]]]:
    """(archive de chaque TAB, entrees directes de chaque TAB triees par position), fichiers temporaires exclus.

    Comme voisins_orphelins.charger, avec size_c : ff_determine reecrit size_u (taille decompressee d'un AAF, ...),
    seule size_c se compare a la taille du manifeste."""
    import deca_audit as DA
    tabs = {nid: DA.archive_label(DA.to_text(p)) for nid, p in conn.execute(
        'SELECT node_id, p_path FROM core_nodes WHERE file_type = ?', (DA.FTYPE_TAB,))}
    par_tab: Dict[int, List[TabEntry]] = collections.defaultdict(list)
    q = ('SELECT node_id, parent_id, parent_offset, v_hash, v_path, file_type, size_c, size_u, flags FROM core_nodes '
         'WHERE parent_id IS NOT NULL')
    for nid, pid, off, vh, vp, ft, size_c, size_u, flags in conn.execute(q):
        if pid in tabs and off is not None and not (flags or 0) & DA.FLAG_TEMPORARY_FILE:
            par_tab[pid].append(TabEntry(nid, off, None if vh is None else vh & 0xFFFFFFFF, DA.to_text(vp) or None,
                                         DA.to_text(ft), size_c or 0, size_u or 0))
    for lst in par_tab.values():
        lst.sort(key=lambda e: (e.offset, e.node_id))
    return tabs, par_tab


def load_project_entries(projet: str):
    """(archive de chaque TAB, entrees directes de chaque TAB) du projet DECA, ouvert en lecture seule."""
    import deca_audit as DA
    db_path, _ = DA.resolve_paths(projet)
    conn = DA.open_readonly(db_path)
    try:
        return load_tab_entries(conn)
    finally:
        conn.close()


def renommer_names(projet: str) -> Dict[int, str]:
    """noeud -> date de la session de renommer.py qui lui a donne son nom (journal du projet), pour dire qui a pose
    un nom faux : le scan de DECA ou renommer.py."""
    import deca_audit as DA
    _db, project_dir = DA.resolve_paths(projet)
    path = Path(project_dir) / RENOMMER_JOURNAL
    out: Dict[int, str] = {}
    if not path.is_file():
        return out
    session = ''
    for line in path.read_text(encoding='utf-8').splitlines():
        cols = line.split('\t')
        if cols[0] == '# session' and len(cols) > 1:
            session = cols[1][:10]
        elif cols[0] == 'noeud' and len(cols) > 1 and cols[1].isdigit():
            out[int(cols[1])] = session
    return out


def audit(entries: List[Entry], tabs: Dict[int, str], par_tab) -> Tuple[collections.Counter, List[Ecart], dict]:
    """Compare chaque entree directe d'un .tab a la ligne du manifeste de meme archive et meme position.

    Pourquoi la position et pas le hash : une archive peut contenir deux entrees de meme hash32 (collision), la
    position designe une seule entree. Renvoie (compte par etat, ecarts, details)."""
    manifest: Dict[Tuple[int, int], Entry] = {(e.archive, e.offset): e for e in entries}
    counts = collections.Counter()
    ecarts: List[Ecart] = []
    seen: Set[Tuple[int, int]] = set()
    decompresses = collections.Counter()      # size_u != size_c, par type : decompresse par DECA
    tab_archive: Dict[int, int] = {}
    tabs_sans_numero = []
    for tab_id, label in tabs.items():
        m = _RX_TAB.search(label.replace('\\', '/'))
        if m:
            tab_archive[tab_id] = int(m.group(1))
        else:
            tabs_sans_numero.append(label)
    doubles = [n for n, k in collections.Counter(tab_archive.values()).items() if k > 1]
    for tab_id, archive in sorted(tab_archive.items(), key=lambda x: x[1]):
        for x in par_tab.get(tab_id, []):
            key = (archive, x.offset)
            e = manifest.get(key)
            if e is None:
                counts['hors manifeste'] += 1
                ecarts.append(Ecart('hors manifeste', archive, x.offset, x.v_hash, x.path, None, x.node_id))
                continue
            seen.add(key)
            if x.v_hash is not None and x.v_hash != e.hash:
                counts['hash different'] += 1
                ecarts.append(Ecart('hash different', archive, x.offset, x.v_hash, x.path, e, x.node_id))
                continue
            if x.size_c != e.size:
                counts['taille stockee differente'] += 1
            if x.size_u != x.size_c:
                decompresses[x.file_type or '(aucun)'] += 1
            if not x.path:
                etat = 'sans nom'
            elif x.path == e.name:
                etat = 'juste'
            else:
                etat = 'faux'
            counts[etat] += 1
            if etat != 'juste':
                ecarts.append(Ecart(etat, archive, x.offset, x.v_hash, x.path, e, x.node_id))
    absents = [e for k, e in manifest.items() if k not in seen and k[0] in set(tab_archive.values())]
    archives_absentes = sorted({e.archive for e in entries} - set(tab_archive.values()))
    counts['manifeste sans entree du projet'] = len(absents)
    details = {'tabs_sans_numero': tabs_sans_numero, 'tabs_doubles': doubles,
               'archives_absentes': archives_absentes, 'absents': absents, 'decompresses': decompresses}
    return counts, ecarts, details


def write_report(out: Path, dossier: str, projet: str, counts, ecarts: List[Ecart], details: dict,
                 sources: Dict[str, List[str]], limit: int, poses: Optional[Dict[int, str]] = None) -> Tuple[Path, Path]:
    out.mkdir(parents=True, exist_ok=True)
    faux = [x for x in ecarts if x.etat == 'faux']
    poses = poses or {}

    def pose_par(x):
        return 'renommer.py ({})'.format(poses[x.node_id]) if x.node_id in poses else 'scan'
    tsv = out / 'noms_faux.tsv'
    with tsv.open('w', encoding='utf-8', newline='\n') as f:
        f.write('hash\tarchive\toffset\tnom_en_base\tnom_du_manifeste\tlistes_du_nom_faux\tpose_par\n')
        for x in faux:
            f.write('{:08x}\tgame{}\t0x{:x}\t{}\t{}\t{}\t{}\n'.format(
                x.entree.hash, x.archive, x.offset, x.nom_base, x.entree.name, ' '.join(sources.get(x.nom_base, [])),
                pose_par(x)))
    L = ['# manifestes.py auditer -- {}'.format(datetime.datetime.now().isoformat(timespec='seconds')), '',
         'Manifestes : `{}`  '.format(dossier), 'Projet : `{}`'.format(projet), '',
         'Chaque entree directe d\'un `.tab` du projet est comparee a la ligne du manifeste de meme archive et meme '
         'position.', '', '| Etat | Entrees |', '|---|---:|']
    order = ['juste', 'faux', 'sans nom', 'hash different', 'hors manifeste', 'manifeste sans entree du projet',
             'taille stockee differente']
    L += ['| {} | {} |'.format('**{}**'.format(k) if k == 'faux' else k, counts.get(k, 0)) for k in order]
    L.append('')
    dec = details.get('decompresses') or {}
    if dec:
        L += ['Taille decompressee par DECA (`size_u` different de la taille stockee, non compte comme ecart) : {} '
              'entrees ; {}.'.format(sum(dec.values()), ', '.join('`{}` {}'.format(k, n) for k, n in dec.most_common(8))),
              '']
    if details['archives_absentes']:
        L += ['Archives du manifeste absentes du projet : {}'.format(
            ', '.join('game{}'.format(n) for n in details['archives_absentes'])), '']
    if details['tabs_sans_numero'] or details['tabs_doubles']:
        L += ['`.tab` non compares : sans numero {} ; numero en double {}'.format(
            details['tabs_sans_numero'], details['tabs_doubles']), '']

    def nom(x):
        return '`{}`'.format(x) if x else '-'
    L += ['## Noms faux (le manifeste donne le vrai)', '',
          'Le nom faux bloque le vrai. Listes du depot qui le contiennent : la ou il faut le retirer ; '
          '`manifestes.txt` = vrai nom d\'une autre entree (collision de hash32 entre deux vrais fichiers).', '',
          '| Archive | Position | Hash | Nom en base | Nom du manifeste | Listes du nom faux | Pose par |',
          '|---|---|---|---|---|---|---|']
    for x in faux[:limit]:
        L.append('| game{} | 0x{:x} | {:08x} | {} | {} | {} | {} |'.format(
            x.archive, x.offset, x.entree.hash, nom(x.nom_base), nom(x.entree.name),
            ', '.join('`{}`'.format(s) for s in sources.get(x.nom_base, [])) or 'aucune (exe ou autre source)',
            pose_par(x)))
    if len(faux) > limit:
        L.append('| ... | {} de plus dans `{}` | | | | | |'.format(len(faux) - limit, tsv.name))
    for etat, titre in (('sans nom', 'Sans nom (le manifeste donne le nom)'),
                        ('hash different', 'Hash different (installation d\'un autre build ?)'),
                        ('hors manifeste', 'Entrees absentes du manifeste (installation d\'un autre build ?)')):
        rows = [x for x in ecarts if x.etat == etat]
        if not rows:
            continue
        L += ['', '## {} : {}'.format(titre, len(rows)), '', '| Archive | Position | Hash | Nom en base | Nom du manifeste |',
              '|---|---|---|---|---|']
        for x in rows[:limit]:
            L.append('| game{} | 0x{:x} | {} | {} | {} |'.format(
                x.archive, x.offset, '-' if x.v_hash is None else '{:08x}'.format(x.v_hash), nom(x.nom_base),
                nom(x.entree.name if x.entree else None)))
        if len(rows) > limit:
            L.append('| ... | {} de plus | | | |'.format(len(rows) - limit))
    report = out / 'rapport.md'
    report.write_text('\n'.join(L) + '\n', encoding='utf-8', newline='\n')
    return report, tsv


def cmd_auditer(args) -> int:
    entries = read_folder(Path(args.dossier))
    tabs, par_tab = load_project_entries(args.projet)
    counts, ecarts, details = audit(entries, tabs, par_tab)
    faux_names = {x.nom_base for x in ecarts if x.etat == 'faux'}
    sources = find_in_lists(faux_names, name_lists()) if faux_names else {}
    report, tsv = write_report(Path(args.out), args.dossier, args.projet, counts, ecarts, details, sources, args.max,
                               renommer_names(args.projet))
    print(', '.join('{} {}'.format(k, n) for k, n in sorted(counts.items())))
    print('Rapport : {}'.format(report.resolve()))
    print('Noms faux : {}'.format(tsv.resolve()))
    bad = counts.get('faux', 0) + counts.get('hash different', 0) + counts.get('hors manifeste', 0)
    return 1 if bad else 0


# ---------------------------------------------------------------------------------------------------------
# corriger, annuler
# ---------------------------------------------------------------------------------------------------------

def plan_corrections(ecarts: List[Ecart]) -> List[Ecart]:
    """Entrees au nom faux ou sans nom dont le manifeste donne un nom de meme hash32 que le noeud (controle)."""
    return [x for x in ecarts if x.etat in ('faux', 'sans nom') and x.node_id is not None and x.entree is not None
            and x.v_hash == hash32_func(x.entree.name)]


def corriger(vfs, plan: List[Ecart], journal_path: Path) -> Dict[str, int]:
    """Donne a chaque noeud du plan le nom du manifeste ; ext_hash recalcule comme process_vhash_final.

    Le type du noeud ne change pas : DECA l'a determine par le contenu. Journal : 'correction', noeud, ancien nom,
    ancien ext_hash, nouveau nom, nouvel ext_hash. Un noeud renomme depuis l'audit n'est pas touche."""
    from deca.path import UniPath
    import _projet
    stamp = datetime.datetime.now().isoformat(timespec='seconds')
    cur = vfs.db_conn.cursor()
    bilan = {'corriges': 0, 'nommes': 0, 'modifies_depuis': 0}
    with open(journal_path, 'a', encoding='utf-8', newline='\n') as journal:
        journal.write('# session\t{}\t{} entrees\n'.format(stamp, len(plan)))
        for x in plan:
            row = cur.execute('SELECT v_path, ext_hash FROM core_nodes WHERE node_id = ?', (x.node_id,)).fetchone()
            if row is None or (_projet.to_text(row[0]) or None) != x.nom_base:
                bilan['modifies_depuis'] += 1
                continue
            _file, ext = UniPath.splitext(x.entree.name.encode('utf-8'))
            ext_hash = vfs.ext_hash(ext)
            cur.execute('UPDATE core_nodes SET v_path = ?, ext_hash = ? WHERE node_id = ?',
                        (x.entree.name, ext_hash, x.node_id))
            journal.write('correction\t{}\t{}\t{}\t{}\t{}\n'.format(
                x.node_id, x.nom_base or '', '' if row[1] is None else row[1], x.entree.name, ext_hash))
            bilan['corriges' if x.nom_base else 'nommes'] += 1
        vfs.db_conn.commit()
    return bilan


def annuler(vfs, journal_path: Path) -> Dict[str, int]:
    """Rend aux noeuds du journal leur nom d'avant (dans l'ordre inverse), s'ils portent encore le nom pose."""
    import _projet
    lines = [l.split('\t') for l in journal_path.read_text(encoding='utf-8').splitlines()]
    cur = vfs.db_conn.cursor()
    bilan = {'rendus': 0, 'modifies_depuis': 0}
    for cols in reversed([c for c in lines if c[0] == 'correction' and len(c) == 6]):
        node_id, ancien, ancien_ext, nouveau = int(cols[1]), cols[2] or None, cols[3], cols[4]
        row = cur.execute('SELECT v_path FROM core_nodes WHERE node_id = ?', (node_id,)).fetchone()
        if row is None or _projet.to_text(row[0]) != nouveau:
            bilan['modifies_depuis'] += 1
            continue
        cur.execute('UPDATE core_nodes SET v_path = ?, ext_hash = ? WHERE node_id = ?',
                    (ancien, int(ancien_ext) if ancien_ext else None, node_id))
        bilan['rendus'] += 1
    vfs.db_conn.commit()
    journal_path.rename(journal_path.with_name(
        journal_path.name + '.annule-' + datetime.datetime.now().strftime('%Y%m%d-%H%M%S')))
    return bilan


def cmd_corriger(args) -> int:
    import _projet
    import deca_audit as DA
    import renommer as R
    entries = read_folder(Path(args.dossier))
    tabs, par_tab = load_project_entries(args.projet)
    _counts, ecarts, _details = audit(entries, tabs, par_tab)
    plan = plan_corrections(ecarts)
    print('{} entree(s) a corriger ou nommer :'.format(len(plan)))
    for x in plan:
        print('  game{} 0x{:x} {:08x} : {} -> {}'.format(x.archive, x.offset, x.v_hash, x.nom_base or '(sans nom)',
                                                     x.entree.name))
    if args.simulation or not plan:
        return 0
    _db, project_dir = DA.resolve_paths(args.projet)
    vfs = _projet.open_project(str(project_dir))
    try:
        b = corriger(vfs, plan, Path(project_dir) / JOURNAL)
        R.ecrire_vpaths(vfs)
    finally:
        vfs.db_conn.close()
    print('{} nom(s) faux corrige(s), {} entree(s) sans nom nommee(s), {} noeud(s) modifie(s) depuis l\'audit '
          '(non touches). Journal : {}'.format(b['corriges'], b['nommes'], b['modifies_depuis'],
                                              Path(project_dir) / JOURNAL))
    return 0


def cmd_annuler(args) -> int:
    import _projet
    import deca_audit as DA
    import renommer as R
    _db, project_dir = DA.resolve_paths(args.projet)
    journal = Path(project_dir) / JOURNAL
    if not journal.is_file():
        print('Rien a annuler ({} absent).'.format(journal))
        return 0
    vfs = _projet.open_project(str(project_dir))
    try:
        b = annuler(vfs, journal)
        R.ecrire_vpaths(vfs)
    finally:
        vfs.db_conn.close()
    print('{} nom(s) rendu(s), {} noeud(s) modifie(s) depuis (non touches).'.format(b['rendus'], b['modifies_depuis']))
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    sub = p.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('noms')
    s.add_argument('dossier')
    s.add_argument('--out', default=str(NAMES_OUT))
    s = sub.add_parser('stats')
    s.add_argument('dossier')
    s = sub.add_parser('verifier')
    s.add_argument('dossier')
    s.add_argument('archives')
    s.add_argument('--max', type=int, default=30, help='nombre maximal d\'ecarts affiches')
    s = sub.add_parser('auditer')
    s.add_argument('dossier')
    s.add_argument('projet', help='projet DECA (work\\hp), project.json ou core.db ; ouvert en lecture seule')
    s.add_argument('--out', required=True, help='dossier du rapport (rapport.md, noms_faux.tsv)')
    s.add_argument('--max', type=int, default=200, help='lignes par tableau du rapport (defaut 200)')
    s = sub.add_parser('corriger')
    s.add_argument('dossier')
    s.add_argument('projet', help='projet DECA (work\\hp) ; DECA ferme')
    s.add_argument('--simulation', action='store_true', help='afficher les corrections sans rien ecrire')
    s = sub.add_parser('annuler')
    s.add_argument('projet')
    args = p.parse_args(argv)
    return {'noms': cmd_noms, 'stats': cmd_stats, 'verifier': cmd_verifier, 'auditer': cmd_auditer,
            'corriger': cmd_corriger, 'annuler': cmd_annuler}[args.cmd](args)


if __name__ == '__main__':
    sys.exit(main())
