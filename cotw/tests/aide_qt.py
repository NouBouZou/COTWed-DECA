"""
aide_qt.py -- aides communes des tests de l'interface : attente d'une condition en faisant tourner Qt, ouverture et
fermeture de la fenetre. La QApplication est creee par le test.
"""
import time
from pathlib import Path


def wait_until(predicate, timeout=180.0):
    """Traite les evenements Qt jusqu'a ce que predicate() soit vrai ; False si le delai expire."""
    from PySide6.QtWidgets import QApplication
    end = time.time() + timeout
    while time.time() < end:
        QApplication.instance().processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    QApplication.instance().processEvents()
    return predicate()


class FermeFenetre:
    """tearDown d'un test qui ouvre self.window."""

    def tearDown(self):
        from PySide6.QtWidgets import QApplication
        wait_until(lambda: not self.window.task_running(), 120)
        if self.window.vfs is not None:
            self.window.tabs_nodes_clear()
            self.window.vfs.db_conn.close()
        self.window.close()
        self.window.deleteLater()
        QApplication.instance().processEvents()


class OuvreProjet(FermeFenetre):
    """setUp : fenetre ouverte sur le projet du dossier self.project."""

    def setUp(self):
        from deca_gui.main import MainWindow
        self.errors = []
        self.window = MainWindow()
        self.window.error_dialog = self.errors.append
        self.window.show()
        self.window.project_open_path(str(Path(self.project) / 'project.json'))
        self.assertTrue(wait_until(lambda: not self.window.task_running() and self.window.vfs is not None),
                        'ouverture non terminee : {}'.format(self.errors))
        self.dv = self.window.ui.data_view
