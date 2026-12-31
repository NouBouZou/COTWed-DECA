"""
lecteur.py -- lit un fichier du jeu (chemin virtuel) ou un fichier local, et le decode en RTPC ou ADF.
"""
import sys
from pathlib import Path
from typing import Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402

import deca.ff_rtpc_write as W  # noqa: E402


class FileReader:
    """Lit un fichier du jeu (chemin virtuel) ou un fichier local, et le decode en RTPC ou ADF."""

    def __init__(self, vfs):
        self.vfs = vfs
        self._adf_db = None

    @property
    def adf_db(self):
        if self._adf_db is None:
            from deca.ff_adf import AdfDatabase
            self._adf_db = AdfDatabase(self.vfs)
        return self._adf_db

    def decode(self, name: str) -> Tuple[str, object]:
        """('rtpc', arbre) | ('adf', adf) | ('autre', raison)."""
        local = Path(name)
        if local.is_file():
            data = local.read_bytes()
            if data[:4] == W.RTPC_MAGIC:
                return 'rtpc', W.rtpc_from_bytes(data)
            if data[:4] == b' FDA':
                adf = self.adf_db._load_adf(data)
                return ('adf', adf) if adf is not None else ('autre', 'ADF unreadable')
            return 'autre', 'format not handled (magic {})'.format(data[:4].hex(' '))
        nodes = [n for n in _projet.nodes_by_path(self.vfs, name) if n.offset is not None]
        if not nodes:
            return 'autre', 'missing from the project'
        node = nodes[0]
        data = _projet.read_node(self.vfs, node)
        if data[:4] == W.RTPC_MAGIC:
            return 'rtpc', W.rtpc_from_bytes(data)
        from deca.ff_types import ftype_adf_family
        if node.file_type in ftype_adf_family or data[:4] == b' FDA':
            try:
                adf = self.adf_db.read_node(self.vfs, node)
            except Exception as e:  # type ADF absent de la base, fichier tronque...
                return 'autre', 'ADF unreadable ({})'.format(type(e).__name__)
            return ('adf', adf) if adf is not None else ('autre', 'ADF unreadable')
        return 'autre', 'format not handled ({})'.format(node.file_type or 'without a type')
