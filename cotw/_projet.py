"""
Acces en lecture a un projet DECA, partage par les outils de cotw/.

Pourquoi un module commun : rtpc_roundtrip.py, rtpc_dump.py et deca_refs.py ouvrent tous le meme projet
de la meme facon (VfsDatabase sans lancer de traitement, journal muet) et lisent des fichiers du jeu par
chemin virtuel ou par hash.

Aucune fonction ici n'ecrit dans la base. Lire un fichier compresse peut ajouter un fichier dans le
cache de DECA (work\\hp\\__CACHE__), comme quand on le parcourt dans l'interface.
"""
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

if not sys.platform.startswith('win'):
    # Sous Linux, deca importe zugbruecke (pont vers les DLL Windows, qui exige Wine) : inutile pour COTW.
    # "import zugbruecke.ctypes" exige aussi le paquet parent dans sys.modules.
    import ctypes
    import types
    _zb = sys.modules.setdefault('zugbruecke', types.ModuleType('zugbruecke'))
    _zb.ctypes = ctypes
    sys.modules.setdefault('zugbruecke.ctypes', ctypes)


class SilentLogger:
    """Journal muet : on n'ecrit pas dans le journal du projet DECA."""
    def log(self, *a, **k): pass
    trace = debug = warning = error = log


def to_text(value) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, bytes):
        return value.decode('utf-8', 'replace')
    return str(value)


def extension_of(path: str) -> str:
    """Extension complete a partir du premier point du nom de fichier (ex: .nl.mdic)."""
    name = path.replace('\\', '/').rsplit('/', 1)[-1]
    if '.' not in name:
        return '(sans extension)'
    return '.' + name.split('.', 1)[1].lower()


def is_project_dir(path: Path) -> bool:
    return (path / 'db' / 'core.db').is_file() and (path / 'project.json').is_file()


REPO_ROOT = Path(__file__).resolve().parent.parent


def environment_hint(error: ModuleNotFoundError) -> str:
    """Explique un module introuvable et donne les commandes qui reparent l'environnement.

    Pourquoi : les outils de cotw/ tournent dans le venv du depot (Python 3.12, deca installe par
    pip install -e). Lances avec un autre Python (celui du systeme, en 3.13 ou plus), ils echouent sur
    "No module named 'deca'" sans dire quoi faire. On distingue trois cas : venv absent, venv pas active,
    venv actif mais incomplet."""
    win = sys.platform.startswith('win')
    sep = '\\' if win else '/'
    activate = 'venv\\Scripts\\activate.bat' if win else 'source venv/bin/activate'
    install = ['pip install -r python{}requirements.txt'.format(sep),
               'pip install -e python{0}deca -e python{0}deca_gui'.format(sep)]
    venv = REPO_ROOT / 'venv'
    lines = ['ERREUR : {} (Python {}.{} : {})'.format(error, sys.version_info[0], sys.version_info[1], sys.executable)]
    if not venv.is_dir():
        lines.append('Le venv du depot n\'existe pas ({}). Pour le creer, depuis {}{} :'.format(
            venv, REPO_ROOT, ', dans cmd.exe' if win else ''))
        lines += ['  ' + c for c in ['py -3.12 -m venv venv' if win else 'python3.12 -m venv venv', activate] + install]
        lines.append('Python 3.12 obligatoire : numba 0.60.0 n\'a pas de paquet Windows pour 3.13 ou plus.')
    elif Path(sys.prefix).resolve() != venv.resolve():
        lines.append('Le venv du depot n\'est pas active. Depuis {}{} :'.format(REPO_ROOT, ', dans cmd.exe' if win else ''))
        lines.append('  ' + activate)
    else:
        lines.append('Le venv du depot est actif mais incomplet. Depuis {} :'.format(REPO_ROOT))
        lines += ['  ' + c for c in install]
    return '\n'.join(lines)


def open_project(project_dir):
    """Ouvre un projet DECA existant sans lancer de scan. Renvoie un deca.db_core.VfsDatabase."""
    try:
        from deca.db_core import VfsDatabase
    except ModuleNotFoundError as e:
        raise SystemExit(environment_hint(e))
    project_dir = Path(project_dir).expanduser().resolve()
    if not is_project_dir(project_dir):
        raise SystemExit('ERREUR : {} n\'est pas un projet DECA (db\\core.db ou project.json absent)'.format(project_dir))
    working_dir = str(project_dir).replace('\\', '/') + '/'
    vfs = VfsDatabase(str(project_dir / 'project.json').replace('\\', '/'), working_dir, SilentLogger())
    warn_game_update(vfs)
    return vfs


def warn_game_update(vfs):
    """Avertit sur stderr, sans bloquer, quand le jeu a ete mis a jour depuis le scan du projet."""
    from deca.game_update import CHANGED, MISSING, NEW, game_changes
    changes = game_changes(vfs)
    if not changes:
        return
    libelles = {CHANGED: 'modifie', NEW: 'nouveau', MISSING: 'disparu'}
    liste = ', '.join('{} ({})'.format(chemin, libelles[genre]) for genre, chemin in changes[:5])
    if len(changes) > 5:
        liste += ' et {} autres'.format(len(changes) - 5)
    print('ATTENTION : le jeu a ete mis a jour depuis le scan du projet : {}. Les nouvelles archives seraient lues aux '
          'anciens emplacements. Refaire le scan dans DECA : File > New Project > Delete and rescan.'.format(liste),
          file=sys.stderr)


def base_dir(arg: Optional[str]) -> Optional[Path]:
    """Dossier --base (format dropzone) : None sans l'option ; un chemin qui n'est pas un dossier est refuse.
    Pourquoi : un fichier absent de la base est lu dans le jeu, sans erreur ; une base mal tapee (ou pas encore
    produite) ferait donc partir silencieusement des originaux."""
    if not arg:
        return None
    path = Path(arg).expanduser().resolve()
    if not path.is_dir():
        raise SystemExit('ERREUR : --base {} : dossier absent (commande precedente pas lancee, ou chemin mal tape ?)'.format(path))
    return path


def nodes_by_path(vfs, v_path: str):
    """Noeuds portant ce chemin virtuel (un meme fichier peut exister dans plusieurs archives)."""
    return vfs.nodes_where_match(v_path=v_path.replace('\\', '/'))


def read_node(vfs, node) -> bytes:
    with vfs.file_obj_from(node) as f:
        return f.read(node.size_u)


def read_by_path(vfs, v_path: str) -> bytes:
    """Contenu d'un fichier du jeu. Un meme chemin peut exister dans plusieurs archives : si ces copies
    different (taille ou empreinte), on le signale, car on ne sait pas laquelle le jeu charge en dernier."""
    nodes = [n for n in nodes_by_path(vfs, v_path) if n.offset is not None]
    if not nodes:
        raise SystemExit('ERREUR : aucun fichier "{}" dans le projet (chemin virtuel inconnu ou sans contenu)'.format(v_path))
    versions = sorted({(n.size_u or 0, n.content_hash or '') for n in nodes})
    if len(versions) > 1:
        sys.stderr.write('ATTENTION : {} existe en {} versions differentes ({}) ; lecture du noeud {}.\n'.format(
            v_path, len(versions), ', '.join('{} octets'.format(size) for size, _h in versions), nodes[0].uid))
    return read_node(vfs, nodes[0])


DICTIONARY_PATH = Path(__file__).resolve().parent / 'dictionnaires' / 'hp_noms.tsv'
_dictionary_cache: Dict[Path, Dict[Tuple[int, int], List[str]]] = {}


def load_dictionary(path: Optional[Path] = None) -> Dict[Tuple[int, int], List[str]]:
    """Noms du dictionnaire du fork : (largeur en bits, hash) -> noms. Fichier absent = dictionnaire vide.

    Format (ecrit par resoudre_hashes.py) : une ligne par nom, colonnes separees par des tabulations :
    hash en hexadecimal, largeur (32, 48 ou 64), nom, puis des colonnes de provenance ignorees ici.
    """
    path = Path(path) if path is not None else DICTIONARY_PATH
    if path in _dictionary_cache:
        return _dictionary_cache[path]
    entries: Dict[Tuple[int, int], List[str]] = {}
    if path.is_file():
        for line in path.read_text(encoding='utf-8').splitlines():
            if not line.strip() or line.startswith('#'):
                continue
            cols = line.split('\t')
            if len(cols) < 3:
                continue
            key = (int(cols[1]), int(cols[0], 16))
            if cols[2] not in entries.setdefault(key, []):
                entries[key].append(cols[2])
    _dictionary_cache[path] = entries
    return entries


def forget_dictionary_cache():
    _dictionary_cache.clear()


def resolve_hash32(vfs, hashes: Iterable[int], batch: int = 500, use_dictionary: bool = True) -> Dict[int, List[str]]:
    """Chaines connues pour chaque hash32 demande : table core_strings de DECA, plus le dictionnaire du fork
    (cotw/dictionnaires/hp_noms.tsv) sauf si use_dictionary=False."""
    wanted = sorted({h & 0xFFFFFFFF for h in hashes if h is not None})
    found: Dict[int, List[str]] = {}
    if use_dictionary:
        dictionary = load_dictionary()
        for h in wanted:
            for name in dictionary.get((32, h), []):
                found.setdefault(h, []).append(name)
    for i in range(0, len(wanted), batch):
        chunk = wanted[i:i + batch]
        rows = vfs.db_query_all(
            'SELECT hash32, string FROM core_strings WHERE hash32 IN ({})'.format(','.join('?' * len(chunk))),
            chunk, dbg='cotw_resolve_hash32')
        for h, s in rows:
            found.setdefault(h, []).append(to_text(s))
    for h in found:
        found[h] = sorted(set(found[h]))
    return found


def node_label(node) -> str:
    """Chemin virtuel du noeud, ou son hash s'il n'a pas de nom."""
    name = to_text(node.v_path)
    if name:
        return name
    if node.v_hash is not None:
        return '(sans nom) {:08x}'.format(node.v_hash & 0xFFFFFFFF)
    return to_text(node.p_path) or '(noeud {})'.format(node.uid)
