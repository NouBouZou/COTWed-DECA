#!/usr/bin/env python3
"""
Tests de l'onglet Modding (deca/builder.py) : un fichier source absent du jeu est copie tel quel, sauf s'il doit etre
converti, et l'interface le dit dans son message de fin.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_builder.py
"""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import _projet  # noqa: E402  (substitut de zugbruecke hors Windows)
import faux_projet  # noqa: E402

from deca.builder import Builder  # noqa: E402
from deca.errors import EDecaBuildError  # noqa: E402

FICHIERS = [('settings/a.bin', b'ancien' * 10)]
NEUF = 'settings/neuf/b.bin'

RACINE = PROJET = None


def setUpModule():
    global RACINE, PROJET
    RACINE = Path(tempfile.mkdtemp(prefix='cotwed_build_'))
    PROJET = Path(faux_projet.build_fake_project(str(RACINE), FICHIERS))


def tearDownModule():
    shutil.rmtree(RACINE, ignore_errors=True)


class CasMod(unittest.TestCase):
    def setUp(self):
        self.mod, self.build = PROJET / 'mod', PROJET / 'build'
        shutil.rmtree(self.mod, ignore_errors=True)
        shutil.rmtree(self.build, ignore_errors=True)

    def source(self, chemin, data):
        cible = self.mod / chemin
        cible.parent.mkdir(parents=True, exist_ok=True)
        cible.write_bytes(data)


class TestBuilder(CasMod):
    def construire(self):
        vfs = _projet.open_project(PROJET)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                return Builder().build_dir(vfs, str(self.mod).replace('\\', '/'), str(self.build).replace('\\', '/'))
        finally:
            vfs.db_conn.close()

    def test_fichier_neuf_copie_tel_quel(self):
        self.source('settings/a.bin', b'modifie')
        self.source(NEUF, b'neuf')
        self.assertEqual(self.construire(), [NEUF])
        self.assertEqual((self.build / 'settings/a.bin').read_bytes(), b'modifie')
        self.assertEqual((self.build / NEUF).read_bytes(), b'neuf')

    def test_sources_a_convertir_toujours_refusees(self):
        for chemin in ('textures/neuf.ddsc.dds', 'editor/neuf.ee.DECA.FILE_LIST.txt'):
            with self.subTest(chemin=chemin):
                shutil.rmtree(self.mod, ignore_errors=True)
                self.source(chemin, b'x')
                with self.assertRaises(EDecaBuildError):
                    self.construire()


class TestInterface(CasMod):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_message_de_fin(self):
        from deca_gui.main import MainWindow
        self.source(NEUF, b'neuf')
        messages, erreurs = [], []
        window = MainWindow()
        window.dialog_good, window.error_dialog = messages.append, erreurs.append  # pas de boite modale
        try:
            window.show()
            window.project_open_path(str(PROJET / 'project.json'))
            fin = time.time() + 120
            while (window.task_running() or window.vfs is None) and time.time() < fin:
                self.app.processEvents()
                time.sleep(0.01)
            self.assertIsNotNone(window.vfs, erreurs)
            window.slot_mod_build_clicked(False)
        finally:
            window.project_close()
            window.close()
            window.deleteLater()
            self.app.processEvents()
        self.assertEqual(erreurs, [])
        self.assertEqual(len(messages), 1)
        self.assertIn(NEUF, messages[0])
        self.assertEqual((self.build / NEUF).read_bytes(), b'neuf')


if __name__ == '__main__':
    unittest.main()
