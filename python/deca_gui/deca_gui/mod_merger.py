"""
Rebuilder > Mod Merger: several mods (dropzone folders) into one dropzone (cotw/fusion_mods.py does the work).

A file that several mods replace is rebuilt from the game's file with what each of them changes in it; when two
change the same thing, the one lower in the list wins and the report says so.
"""
import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox, QPlainTextEdit, QProgressBar,
    QPushButton, QVBoxLayout, QWidget)

from . import cotw_tools
from .project_task import CallTask, start_task

TITLE = 'Mod Merger'


class ModMerger(QWidget):
    """Bound to the open project, for the game's original files (same interface as the workshops, workshop_tab.py)."""

    def __init__(self, project_dir: str, parent=None):
        super().__init__(parent)
        cotw_tools.ensure_path()
        import _projet
        import construire_mod
        import fusion_mods
        self._projet, self.cmod, self.fm = _projet, construire_mod, fusion_mods
        self.project_dir = str(Path(project_dir))
        self.dirty = False                    # nothing to lose: the list of folders only
        self._task = None
        self._thread = None
        self.last_report = []

        note = QLabel('Add the folder of each mod (the one that holds its "dropzone", or the dropzone itself). Files '
                      'that several mods replace are rebuilt from the game\'s files with the changes of each. When two '
                      'mods change the same thing, the one lower in the list wins. For your own mods made here, one '
                      'mod file with all the weapons and ammunition is still the surest way.')
        note.setWordWrap(True)
        self.mods_list = QListWidget()
        self.mods_list.currentRowChanged.connect(self._update_actions)
        self.add_button = QPushButton('Add a mod folder...')
        self.remove_button = QPushButton('Remove')
        self.up_button = QPushButton('Move up')
        self.down_button = QPushButton('Move down')
        self.add_button.clicked.connect(self.add_mod_dialog)
        self.remove_button.clicked.connect(self.remove_mod)
        self.up_button.clicked.connect(lambda: self.move_mod(-1))
        self.down_button.clicked.connect(lambda: self.move_mod(1))
        side = QVBoxLayout()
        for button in (self.add_button, self.remove_button, self.up_button, self.down_button):
            side.addWidget(button)
        side.addStretch()
        mods = QHBoxLayout()
        mods.addWidget(self.mods_list, 1)
        mods.addLayout(side)

        self.output_edit = QLineEdit(os.path.join(cotw_tools.default_mods_dir(), 'merged'))
        self.output_edit.textChanged.connect(self._update_actions)
        browse = QPushButton('Browse...')
        browse.clicked.connect(self.browse_output)
        self.overwrite_check = QCheckBox('Replace files not written by the previous merge')
        out = QHBoxLayout()
        out.addWidget(QLabel('Output folder (dropzone inside):'))
        out.addWidget(self.output_edit, 1)
        out.addWidget(browse)
        out.addWidget(self.overwrite_check)

        self.merge_button = QPushButton('Merge')
        self.merge_button.clicked.connect(self.merge)
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setMaximumWidth(140)
        self.busy.setTextVisible(False)
        self.busy.hide()
        self.status_label = QLabel()
        row = QHBoxLayout()
        row.addWidget(self.merge_button)
        row.addWidget(self.busy)
        row.addWidget(self.status_label, 1)

        self.report_view = QPlainTextEdit()
        self.report_view.setReadOnly(True)
        self.report_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        font = QFont('Courier', 8)
        font.setStyleHint(QFont.Monospace)
        self.report_view.setFont(font)

        layout = QVBoxLayout(self)
        layout.addWidget(note)
        layout.addLayout(mods, 1)
        layout.addLayout(out)
        layout.addLayout(row)
        layout.addWidget(self.report_view, 2)
        self.setWindowTitle(TITLE)
        self._update_actions()

    # ----- the list -----

    def folders(self):
        return [self.mods_list.item(r).text() for r in range(self.mods_list.count())]

    def add_mod(self, folder: str) -> bool:
        folder = os.path.normpath(folder)
        if folder in self.folders():
            return False
        try:
            self.fm.lire_mod(Path(folder))
        except (self.fm.EFusion, OSError) as e:
            self.error_dialog(str(e))
            return False
        self.mods_list.addItem(folder)
        self.mods_list.setCurrentRow(self.mods_list.count() - 1)
        self._update_actions()
        return True

    def add_mod_dialog(self):
        folder = QFileDialog.getExistingDirectory(self, 'Mod folder', cotw_tools.default_mods_dir())
        if folder:
            self.add_mod(folder)

    def remove_mod(self):
        row = self.mods_list.currentRow()
        if row >= 0:
            self.mods_list.takeItem(row)
        self._update_actions()

    def move_mod(self, step: int):
        row = self.mods_list.currentRow()
        if row < 0 or not 0 <= row + step < self.mods_list.count():
            return
        item = self.mods_list.takeItem(row)
        self.mods_list.insertItem(row + step, item)
        self.mods_list.setCurrentRow(row + step)

    def browse_output(self):
        folder = QFileDialog.getExistingDirectory(self, 'Output folder', self.output_edit.text())
        if folder:
            self.output_edit.setText(os.path.normpath(folder))

    def _update_actions(self, *_):
        idle = not self.task_running()
        row, count = self.mods_list.currentRow(), self.mods_list.count()
        self.add_button.setEnabled(idle)
        self.remove_button.setEnabled(idle and row >= 0)
        self.up_button.setEnabled(idle and row > 0)
        self.down_button.setEnabled(idle and 0 <= row < count - 1)
        self.merge_button.setEnabled(idle and count >= 2 and bool(self.output_edit.text().strip()))

    # ----- merge -----

    def task_running(self) -> bool:
        return self._task is not None

    def merge(self):
        if self.task_running() or self.mods_list.count() < 2:
            return
        folders = [Path(f) for f in self.folders()]
        output = Path(self.output_edit.text().strip()).expanduser().resolve()
        if any(f.expanduser().resolve() in (output, output / 'dropzone') for f in folders):
            self.error_dialog('The output folder cannot be one of the mods.')
            return
        project, projet, fm, cmod = self.project_dir, self._projet, self.fm, self.cmod
        overwrite = self.overwrite_check.isChecked()

        def work(progress):
            vfs = projet.open_project(project)
            try:
                result = fm.construire(vfs, folders, progress)
            finally:
                vfs.db_conn.close()
            return result, cmod.ecrire(result, output, overwrite, 'merged')

        self.report_view.clear()
        self._task = CallTask(work, (fm.EFusion, cmod.EMod))
        # methods of this widget, never lambdas: a lambda would run in the worker thread
        self._task.message.connect(self._task_message)
        self._task.succeeded.connect(self._merged)
        self._task.failed.connect(self._task_error)
        self._task.done.connect(self._task_done)
        self.status_label.setText('Merging...')
        self.busy.show()
        self._update_actions()
        self._thread = start_task(self._task, self)

    def _task_message(self, text: str):
        self.status_label.setText('Merging: {}'.format(text))

    def _merged(self, done):
        result, lines = done
        self.last_report = result.rapport + lines
        self.report_view.setPlainText('\n'.join(self.last_report))
        n = len(result.conflits)
        self.status_label.setText('Merged: no conflict.' if not n else
                                  'Merged, with {} conflict(s): read the report.'.format(n))

    def _task_error(self, reason: str):
        self.status_label.setText('Merge: failed')
        self.report_view.setPlainText(reason)
        lines = reason.strip().splitlines()
        self.error_dialog('Merge failed.\n\n{}'.format(lines[-1] if reason.startswith('Traceback') else reason))

    def _task_done(self):
        self._task = None
        self._thread = None
        self.busy.hide()
        self._update_actions()

    # ----- window -----

    def error_dialog(self, text: str):
        QMessageBox.warning(self, TITLE, text)

    def closeEvent(self, event):
        if self.task_running():
            self.error_dialog('A merge is running: wait for its end.')
            event.ignore()
            return
        event.accept()
