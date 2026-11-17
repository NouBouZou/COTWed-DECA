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
Build 3366163 (versions.518792.txt) : 144 archives, 89 205 entrees ; hash32(NAME) = HASH pour toutes ; aucune entree
compressee (SIZE = DCOMP SIZE) ; offsets alignes sur 4 096 ; une collision de hash32 (0xf18d95ea : une .hmddsc de
game57, un .streampatch de game95).

Pourquoi : ce sont les noms officiels de toutes les entrees directes des .tab, la ou restaient les fichiers sans nom de
DECA (N1). Les SHA-1 permettent aussi de verifier qu'une installation correspond exactement a ce build (fichiers a jour,
non modifies) : un modloader doit savoir contre quelles archives il travaille.

Sous-commandes :
  noms DOSSIER [--out FICHIER]      noms de toutes les entrees (tries), apres controle hash32(nom) = hash
  stats DOSSIER                     entrees, archives, extensions, collisions
  verifier DOSSIER ARCHIVES         relit chaque entree dans ARCHIVES\\game<N>.arc (offset, taille) et compare son SHA-1
  auditer DOSSIER PROJET            compare le nom de chaque entree directe des .tab du projet DECA a celui du manifeste
                                    (meme archive, meme position) : noms justes, faux, absents ; ecrit un rapport et
                                    la liste des noms faux, avec les listes de noms du depot qui les contiennent

DOSSIER : le dossier archives_win64 du depot de debogage ; ARCHIVES : archives_win64 de l'installation du jeu ;
PROJET : le projet DECA (work\\hp), ouvert en lecture seule.

Pourquoi auditer : DECA nomme un fichier quand le hash32 d'une chaine connue tombe sur son hash. Sur 32 bits, une chaine
fausse peut tomber sur le hash d'un vrai fichier ; le nom faux bloque alors le vrai (renommer.py le refuse comme
collision). Le manifeste donne le nom exact de chaque entree, archive par archive : il tranche.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\manifestes.py noms "D:\\dev\\debug files\\latest_cotw_debugfiles\\518790\\archives_win64" ^
        --out resources\\deca\\hp\\manifestes.txt
    python cotw\\manifestes.py verifier "<depot>\\archives_win64" "<jeu>\\archives_win64"
    python cotw\\manifestes.py auditer "<depot>\\archives_win64" D:\\dev\\work\\hp --out D:\\dev\\audits\\manifestes
"""
import argparse
import collections
import datetime
import hashlib
import re
import sys
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401  (chemin de deca)
from deca.hashes import hash32_func  # noqa: E402

HERE = Path(__file__).resolve().parent
NAMES_OUT = HERE.parent / 'resources' / 'deca' / 'hp' / 'manifestes.txt'
_RX_LINE = re.compile(r'0x([0-9A-Fa-f]{8}) 0x([0-9A-Fa-f]{8}) 0x([0-9A-Fa-f]{8}) 0x([0-9A-Fa-f]{8}) ([0-9a-f]{40})  (\S.*?)\s*$')
_RX_FILE = re.compile(r'game_hash_names(\d+)\.txt$')
_RX_TAB = re.compile(r'(?:^|/)game(\d+)\.tab$', re.IGNORECASE)
REPO = HERE.parent


class Entry(NamedTuple):
    archive: int        # N de game<N>.arc
    hash: int           # hash32 du nom
    offset: int         # position dans le .arc
    size: int           # taille stockee
    dcomp_size: int     # taille decompressee (egale a size dans le build 3366163)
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


def load_project_entries(projet: str):
    """(archive de chaque TAB, entrees directes de chaque TAB) du projet DECA, ouvert en lecture seule."""
    import deca_audit as DA
    import voisins_orphelins as V
    db_path, _ = DA.resolve_paths(projet)
    conn = DA.open_readonly(db_path)
    try:
        tabs, par_tab, _nommes = V.charger(conn)
    finally:
        conn.close()
    return tabs, par_tab


def audit(entries: List[Entry], tabs: Dict[int, str], par_tab) -> Tuple[collections.Counter, List[Ecart], dict]:
    """Compare chaque entree directe d'un .tab a la ligne du manifeste de meme archive et meme position.

    Pourquoi la position et pas le hash : une archive peut contenir deux entrees de meme hash32 (collision), la
    position designe une seule entree. Renvoie (compte par etat, ecarts, details)."""
    manifest: Dict[Tuple[int, int], Entry] = {(e.archive, e.offset): e for e in entries}
    counts = collections.Counter()
    ecarts: List[Ecart] = []
    seen: Set[Tuple[int, int]] = set()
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
                ecarts.append(Ecart('hors manifeste', archive, x.offset, x.v_hash, x.path, None))
                continue
            seen.add(key)
            if x.v_hash is not None and x.v_hash != e.hash:
                counts['hash different'] += 1
                ecarts.append(Ecart('hash different', archive, x.offset, x.v_hash, x.path, e))
                continue
            if x.size and x.size != e.dcomp_size:
                counts['taille differente (meme hash)'] += 1
            if not x.path:
                etat = 'sans nom'
            elif x.path == e.name:
                etat = 'juste'
            else:
                etat = 'faux'
            counts[etat] += 1
            if etat != 'juste':
                ecarts.append(Ecart(etat, archive, x.offset, x.v_hash, x.path, e))
    absents = [e for k, e in manifest.items() if k not in seen and k[0] in set(tab_archive.values())]
    archives_absentes = sorted({e.archive for e in entries} - set(tab_archive.values()))
    counts['manifeste sans entree du projet'] = len(absents)
    details = {'tabs_sans_numero': tabs_sans_numero, 'tabs_doubles': doubles,
               'archives_absentes': archives_absentes, 'absents': absents}
    return counts, ecarts, details


def write_report(out: Path, dossier: str, projet: str, counts, ecarts: List[Ecart], details: dict,
                 sources: Dict[str, List[str]], limit: int) -> Tuple[Path, Path]:
    out.mkdir(parents=True, exist_ok=True)
    faux = [x for x in ecarts if x.etat == 'faux']
    tsv = out / 'noms_faux.tsv'
    with tsv.open('w', encoding='utf-8', newline='\n') as f:
        f.write('hash\tarchive\toffset\tnom_en_base\tnom_du_manifeste\tlistes_du_nom_faux\n')
        for x in faux:
            f.write('{:08x}\tgame{}\t0x{:x}\t{}\t{}\t{}\n'.format(
                x.entree.hash, x.archive, x.offset, x.nom_base, x.entree.name, ' '.join(sources.get(x.nom_base, []))))
    L = ['# manifestes.py auditer -- {}'.format(datetime.datetime.now().isoformat(timespec='seconds')), '',
         'Manifestes : `{}`  '.format(dossier), 'Projet : `{}`'.format(projet), '',
         'Chaque entree directe d\'un `.tab` du projet est comparee a la ligne du manifeste de meme archive et meme '
         'position.', '', '| Etat | Entrees |', '|---|---:|']
    order = ['juste', 'faux', 'sans nom', 'hash different', 'hors manifeste', 'manifeste sans entree du projet',
             'taille differente (meme hash)']
    L += ['| {} | {} |'.format('**{}**'.format(k) if k == 'faux' else k, counts.get(k, 0)) for k in order]
    L.append('')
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
          '| Archive | Position | Hash | Nom en base | Nom du manifeste | Listes du nom faux |', '|---|---|---|---|---|---|']
    for x in faux[:limit]:
        L.append('| game{} | 0x{:x} | {:08x} | {} | {} | {} |'.format(
            x.archive, x.offset, x.entree.hash, nom(x.nom_base), nom(x.entree.name),
            ', '.join('`{}`'.format(s) for s in sources.get(x.nom_base, [])) or 'aucune (exe ou autre source)'))
    if len(faux) > limit:
        L.append('| ... | {} de plus dans `{}` | | | | |'.format(len(faux) - limit, tsv.name))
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
    report, tsv = write_report(Path(args.out), args.dossier, args.projet, counts, ecarts, details, sources, args.max)
    print(', '.join('{} {}'.format(k, n) for k, n in sorted(counts.items())))
    print('Rapport : {}'.format(report.resolve()))
    print('Noms faux : {}'.format(tsv.resolve()))
    bad = counts.get('faux', 0) + counts.get('hash different', 0) + counts.get('hors manifeste', 0)
    return 1 if bad else 0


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
    args = p.parse_args(argv)
    return {'noms': cmd_noms, 'stats': cmd_stats, 'verifier': cmd_verifier, 'auditer': cmd_auditer}[args.cmd](args)


if __name__ == '__main__':
    sys.exit(main())
