#!/usr/bin/env python3
"""
Tests des petits defauts corriges avec la version 1.0.0 : une seule version (titre de la fenetre, setup.py,
deca_gui.spec), import de deca sans pkg_resources, et erreurs signalees (type ADF inconnu, gdc/global.gdcc,
chemins sans partie commune, processus de scan en echec, base verrouillee trop longtemps).

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_erreurs.py
"""
import contextlib
import io
import os
import queue
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
COTW = REPO / 'cotw'
sys.path.insert(0, str(COTW))
import _projet  # noqa: E402


class TestVersion(unittest.TestCase):
    def test_une_seule_version(self):
        """Le titre de la fenetre, les deux setup.py et deca_gui.spec donnent la version de deca_gui."""
        import deca_gui
        from deca_gui.main import window_title
        version = deca_gui.__version__
        self.assertEqual(window_title, 'COTWed DECA v{}'.format(version))
        for setup in ('python/deca/setup.py', 'python/deca_gui/setup.py'):
            self.assertIn("version='{}'".format(version), (REPO / setup).read_text(encoding='utf-8'), setup)
        # deca_gui.spec lit la version dans __init__.py : son expression doit la trouver
        spec = (REPO / 'deca_gui.spec').read_text(encoding='utf-8')
        pattern = re.search(r're\.search\(r"(.+?)", f\.read\(\)\)', spec).group(1)
        init = Path(deca_gui.__file__).read_text(encoding='utf-8')
        self.assertEqual(re.search(pattern, init).group(1), version)


class TestImport(unittest.TestCase):
    def test_deca_sans_pkg_resources(self):
        """Les setuptools recents n'ont plus pkg_resources : deca s'importe sans lui."""
        code = ('import sys; sys.path.insert(0, sys.argv[1]); sys.modules["pkg_resources"] = None; '
                'import _projet, deca.db_processor')
        proc = subprocess.run([sys.executable, '-c', code, str(COTW)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)


class TestErreurs(unittest.TestCase):
    def test_type_adf_inconnu(self):
        from deca.db_core import VfsDatabase
        # une ligne de core_adf_types sans type ni fichier manquant
        vfs = types.SimpleNamespace(db_query_all=lambda *args, **kwargs: [(0x1234, 0, b'')])
        with self.assertRaisesRegex(NotImplementedError, 'Unknown type record'):
            VfsDatabase.adf_type_map_load(vfs)

    def test_global_gdcc_illisible_dit_pourquoi(self):
        from deca.ff_adf import read_instance
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            value, _ = read_instance(b'\x01' * 64, 64, 0, 0x178842fe, {}, {}, 0)
        self.assertEqual(value, [])
        self.assertIn('Failed to process gdc/global.gdcc', out.getvalue())
        self.assertIn('AssertionError: count[0]=', out.getvalue())

    def test_chemins_sans_partie_commune(self):
        from deca.path import UniPath
        self.assertEqual(UniPath.commonpath([]), '')        # ValueError de os.path.commonpath
        self.assertEqual(UniPath.commonpath([None]), '')    # TypeError

    def test_echec_d_un_processus_de_scan_transmis(self):
        from deca import db_commands
        out = queue.Queue()
        with mock.patch.object(db_commands, 'VfsDatabase', side_effect=OSError('projet absent')):
            db_commands.run_mp_vfs_base('process_0', 'project.json', 'work/', queue.Queue(), out)
        messages = [out.get_nowait() for _ in range(out.qsize())]
        self.assertEqual([m[1] for m in messages], ['exception', 'process_done'])
        self.assertIs(messages[0][2][0], OSError)


class TestBaseVerrouillee(unittest.TestCase):
    """Un autre programme tient la base du projet : DECA attend, puis leve une erreur apres DB_LOCKED_TIMEOUT."""

    def setUp(self):
        from deca.db_types import DbBase
        self.tmp = tempfile.TemporaryDirectory(prefix='cotw_verrou_')
        path = os.path.join(self.tmp.name, 'core.db')
        self.db = DbBase(path, _projet.SilentLogger())
        self.db.db_execute_one('CREATE TABLE t (a INTEGER)')
        self.db.db_conn.commit()
        self.db.db_conn.execute('PRAGMA busy_timeout = 20')     # sinon 5 secondes par essai
        self.other = sqlite3.connect(path, check_same_thread=False)
        self.other.execute('BEGIN EXCLUSIVE')

    def tearDown(self):
        self.other.close()
        self.db.db_conn.close()
        self.tmp.cleanup()

    def test_erreur_apres_l_attente(self):
        from deca import db_types
        appels = [('db_execute_one', ('INSERT INTO t VALUES (1)',)),
                  ('db_execute_many', ('INSERT INTO t VALUES (?)', [(1,)])),
                  ('db_query_one', ('SELECT a FROM t',)),
                  ('db_query_all', ('SELECT a FROM t',))]
        with mock.patch.object(db_types, 'DB_LOCKED_TIMEOUT', 0.2):
            for name, args in appels:
                with self.subTest(name), self.assertRaisesRegex(sqlite3.OperationalError, 'still locked'):
                    getattr(self.db, name)(*args)

    def test_reprend_quand_le_verrou_est_rendu(self):
        timer = threading.Timer(0.3, self.other.rollback)
        timer.start()
        try:
            self.assertEqual(self.db.db_query_all('SELECT a FROM t'), [])
        finally:
            timer.join()


if __name__ == '__main__':
    unittest.main(verbosity=2)
