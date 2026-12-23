#!/usr/bin/env python3
"""
Tests de l'avertissement de mise a jour du jeu (deca/game_update.py), en ligne de commande (_projet.open_project) et
dans l'interface (main.py). Le faux jeu est scanne une fois, puis modifie apres coup, comme le ferait Steam.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_mise_a_jour.py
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
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import _projet  # noqa: E402  (substitut de zugbruecke hors Windows)
import faux_projet  # noqa: E402

from deca.db_processor import VfsProcessor, vfs_structure_prep  # noqa: E402
from deca.game_update import CHANGED, MISSING, NEW, game_changes  # noqa: E402

FICHIERS = [('settings/a.bin', b'a' * 100), ('models/b.modelc', b'b' * 50)]
EXE = 'theHunterCotW_F.exe'
ARC = 'archives_win64/initial/game0.arc'

RACINE = PROJET = JEU = COPIE = VFS = None


def setUpModule():
    global RACINE, PROJET, JEU, COPIE, VFS
    RACINE = Path(tempfile.mkdtemp(prefix='cotwed_maj_'))
    PROJET = Path(faux_projet.build_fake_game(str(RACINE), FICHIERS))
    JEU, COPIE = RACINE / 'theHunterCotW', RACINE / 'copie_du_jeu'
    with mock.patch.object(VfsProcessor, 'find_vpath_resources', faux_projet._noms_du_test([p for p, _ in FICHIERS])):
        VFS = vfs_structure_prep(str(PROJET).replace('\\', '/'), str(PROJET.parent).replace('\\', '/') + '/')
    shutil.copytree(JEU, COPIE)


def tearDownModule():
    VFS.db_conn.close()
    shutil.rmtree(RACINE, ignore_errors=True)


class CasJeu(unittest.TestCase):
    def tearDown(self):
        shutil.rmtree(JEU, ignore_errors=True)
        shutil.copytree(COPIE, JEU)

    @staticmethod
    def allonger(chemin):
        with open(JEU / chemin, 'ab') as f:
            f.write(b'x')


class TestMiseAJour(CasJeu):
    def test_rien_ne_change(self):
        # VFS est celui qui a fait le scan : le parcours des archives ne doit pas avoir vide la liste des dossiers
        self.assertEqual(VFS.db_query_one('PRAGMA user_version')[0], 2)
        self.assertTrue(VFS.game_info.archive_paths())
        self.assertEqual(game_changes(VFS), [])

    def test_tailles_differentes(self):
        self.allonger(ARC)
        self.allonger(EXE)
        self.assertCountEqual(game_changes(VFS), [(CHANGED, EXE), (CHANGED, ARC)])

    def test_archives_nouvelles(self):
        for dossier in ('initial', 'supplemental'):
            chemin = JEU / 'archives_win64' / dossier
            chemin.mkdir(exist_ok=True)
            (chemin / 'game1.tab').write_bytes(b'TAB\x00')
            (chemin / 'game1.arc').write_bytes(b'x')
        self.assertCountEqual(game_changes(VFS), [(NEW, 'archives_win64/initial/game1.arc'),
                                                  (NEW, 'archives_win64/supplemental/game1.arc')])

    def test_archive_disparue(self):
        (JEU / ARC).unlink()
        (JEU / ARC).with_suffix('.tab').unlink()
        self.assertEqual(game_changes(VFS), [(MISSING, ARC)])

    def test_dossier_du_jeu_absent(self):
        shutil.rmtree(JEU)
        self.assertEqual(game_changes(VFS), [])

    def test_scan_pas_termine(self):
        self.allonger(ARC)
        VFS.db_execute_one('PRAGMA user_version = 1;')
        try:
            self.assertEqual(game_changes(VFS), [])
        finally:
            VFS.db_execute_one('PRAGMA user_version = 2;')

    def test_ligne_de_commande(self):
        def ouvrir():
            erreurs = io.StringIO()
            with contextlib.redirect_stderr(erreurs):
                vfs = _projet.open_project(PROJET.parent)
            vfs.db_conn.close()
            return erreurs.getvalue()

        self.assertEqual(ouvrir(), '')
        self.allonger(ARC)
        texte = ouvrir()
        self.assertIn('ATTENTION', texte)
        self.assertIn(ARC + ' (modifie)', texte)
        self.assertIn('Delete and rescan', texte)


class TestInterface(CasJeu):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from deca_gui.main import MainWindow
        self.erreurs = []
        self.window = MainWindow()
        self.window.error_dialog = self.erreurs.append  # pas de boite modale pendant les tests
        self.window.show()

    def tearDown(self):
        self.window.project_close()
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()
        super().tearDown()

    def ouvrir(self):
        self.window.project_open_path(str(PROJET))
        fin = time.time() + 120
        while (self.window.task_running() or self.window.vfs is None) and time.time() < fin:
            self.app.processEvents()
            time.sleep(0.01)
        self.app.processEvents()
        self.assertIsNotNone(self.window.vfs, self.erreurs)
        self.assertEqual(self.erreurs, [])

    def test_avertissement_dans_la_fenetre_et_le_journal(self):
        self.allonger(ARC)
        self.ouvrir()
        self.assertFalse(self.window.game_update_label.isHidden())
        self.assertIn('Delete and rescan', self.window.game_update_label.text())
        self.assertIn(ARC + ' (changed)', self.window.log_view.toPlainText())
        self.window.project_close()
        self.assertTrue(self.window.game_update_label.isHidden())

    def test_pas_d_avertissement_sans_changement(self):
        self.ouvrir()
        self.assertTrue(self.window.game_update_label.isHidden())
        self.assertNotIn('the game was updated', self.window.log_view.toPlainText())


if __name__ == '__main__':
    unittest.main()
