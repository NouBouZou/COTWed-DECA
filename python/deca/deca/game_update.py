"""
Detects that the game was updated after a project was scanned. DECA would then read the new archives at the old
positions, without saying anything.
"""
import os
from typing import List, Tuple

from deca.ff_types import FTYPE_ARC, FTYPE_EXE
from deca.game_info import archive_directories

CHANGED = 'changed'
NEW = 'new'
MISSING = 'missing'


def _key(path):
    return os.path.normcase(os.path.abspath(path))


def _shown(path, game_dir):
    """Path relative to the game folder when it is inside it, with forward slashes."""
    try:
        relative = os.path.relpath(path, game_dir)
    except ValueError:  # another drive
        return path
    return path if relative.startswith('..') else relative.replace('\\', '/')


def game_changes(vfs) -> List[Tuple[str, str]]:
    """
    Differences between a project and the game on disk: (CHANGED | NEW | MISSING, path) for the executable and the
    .arc archives recorded by the scan (core_nodes p_path and size_u).

    Empty when nothing differs, and also when there is nothing to compare: game folder absent or scan not finished.
    """
    if vfs.db_query_one('PRAGMA user_version')[0] < 2:
        return []

    game_dir = vfs.game_info.game_dir
    if not os.path.isdir(game_dir):
        return []

    rows = vfs.db_query_all(
        'SELECT p_path, size_u FROM core_nodes WHERE file_type IN (?, ?) AND p_path IS NOT NULL',
        [FTYPE_EXE, FTYPE_ARC])

    changes = []
    scanned = set()
    try:
        for p_path, size_u in rows:
            scanned.add(_key(p_path))
            if not os.path.isfile(p_path):
                changes.append((MISSING, _shown(p_path, game_dir)))
            elif os.path.getsize(p_path) != size_u:
                changes.append((CHANGED, _shown(p_path, game_dir)))

        for _, tab_files in archive_directories(vfs.game_info):
            for tab_file in tab_files:
                arc = tab_file + '.arc'
                if _key(arc) not in scanned and os.path.isfile(arc):
                    changes.append((NEW, _shown(arc, game_dir)))
    except OSError as e:
        vfs.logger.warning('Could not compare the project with the game files: {}'.format(e))
        return []

    return changes
