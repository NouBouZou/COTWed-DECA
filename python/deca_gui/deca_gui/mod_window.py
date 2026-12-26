"""
Common part of the workshops of the Rebuilder tab (Ammo Workshop, Weapon Workshop): a window bound to one DECA
project that edits a mod file (.cotwmod.json, cotw/construire_mod.py), builds its dropzone and shows the report.

Both edit the same files, each its own part: the ammunition, witness prices and changes for one, the weapons for the
other. When the file changed on disk since it was read (saved by the other workshop), saving takes the other part
from disk, so that neither erases the other's work.

Threads: the catalogue and the build run in background threads (string_ids takes about 40 s on the game file),
each with its own database connection; the GUI thread never shares one with them.
"""
import copy
import os
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QFont, QGuiApplication, QKeySequence, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QTableWidget, QTableWidgetItem, QToolBar,
    QVBoxLayout, QWidget)

from . import cotw_tools
from .project_task import CallTask, start_task

LANGUAGES = ['en', 'fr', 'de', 'es', 'ru', 'pl', 'ja', 'pt', 'cs', 'zh']
LANGUAGE_NAMES = {'en': 'English', 'fr': 'French', 'de': 'German', 'es': 'Spanish', 'ru': 'Russian',
                  'pl': 'Polish', 'ja': 'Japanese', 'pt': 'Portuguese', 'cs': 'Czech', 'zh': 'Chinese'}
ALL = 'all'
IMAGE_FILTER = 'Images (*.png *.jpg *.jpeg *.bmp *.tga *.tif *.tiff *.webp *.gif);;All files (*)'


def small_table(headers) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setStretchLastSection(True)
    t.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
    t.setSelectionBehavior(QTableWidget.SelectRows)
    return t


class TextsEditor(QWidget):
    """Text for all languages, plus optional per-language overrides (10 languages of string_ids)."""
    changed = Signal()

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.all_edit = QLineEdit()
        self.all_edit.setPlaceholderText('Empty: keep the source\'s text')
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet('color: gray')
        self.table = QTableWidget(len(LANGUAGES), 2)
        self.table.setHorizontalHeaderLabels(['Language', 'Override (empty: text for all languages)'])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        for row, code in enumerate(LANGUAGES):
            item = QTableWidgetItem('{} ({})'.format(LANGUAGE_NAMES[code], code))
            item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(row, 0, item)
            self.table.setItem(row, 1, QTableWidgetItem(''))
        box = QGroupBox(title)
        form = QFormLayout()
        form.addRow('All languages:', self.all_edit)
        form.addRow(self.hint)
        form.addRow(self.table)
        box.setLayout(form)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(box)
        self.all_edit.textChanged.connect(self.changed)
        self.table.itemChanged.connect(lambda _item: self.changed.emit())

    def set_texts(self, texts):
        self.blockSignals(True)
        self.table.blockSignals(True)
        self.all_edit.setText(texts.get(ALL, ''))
        for row, code in enumerate(LANGUAGES):
            self.table.item(row, 1).setText(texts.get(code, ''))
        self.table.blockSignals(False)
        self.blockSignals(False)

    def texts(self):
        out = {}
        if self.all_edit.text():
            out[ALL] = self.all_edit.text()
        for row, code in enumerate(LANGUAGES):
            t = self.table.item(row, 1).text()
            if t:
                out[code] = t
        return out


class ModWindow(QMainWindow):
    """
    A QMainWindow for its toolbar: the main window embeds it as a plain widget (Qt.Widget); it also works on its own.

    Subclasses build the panels (_build_ui, with _build_toolbar and _build_bottom), show the mod (_refresh_mod_panel),
    read the game (_read_catalogue, _catalogue_loaded) and say what stops a build (_build_problem).
    """
    WINDOW_TITLE = 'Workshop'

    def __init__(self, project_dir: str, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.project_dir = str(Path(project_dir))
        (self.cmod, self.cm, self.kat, self._projet, self.sl, self.xls) = cotw_tools.modules()
        self.mf = self.cmod.ModFile(self.cm.Mod([]), name='new_mod')
        self.mod_path: Optional[str] = None
        self._disk_stamp = None          # (mtime, size) of the mod file when last read or written
        self.dirty = False
        self.catalogue = None
        self.language = 'en'
        self._loading = False
        self._task = None
        self._task_label = ''
        self._thread = None
        self._output_is_default = True
        self.last_report: List[str] = []

    def _start_up(self):
        """End of the subclass's __init__, once its panels exist."""
        self._set_output(os.path.join(cotw_tools.default_mods_dir(), self.mf.name))
        self._refresh_mod_panel()
        self._update_title()
        self.load_catalogue()

    # ----- dialogs (replaced by the tests) -----

    def error_dialog(self, text: str):
        QMessageBox.critical(self, self.WINDOW_TITLE, text)

    def info_dialog(self, text: str):
        QMessageBox.information(self, self.WINDOW_TITLE, text)

    def ask_save_changes(self) -> str:
        """'save', 'discard' or 'cancel'."""
        answer = QMessageBox.question(
            self, self.WINDOW_TITLE, 'The mod "{}" has unsaved changes. Save them?'.format(self.mf.name or 'new mod'),
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        return {QMessageBox.Save: 'save', QMessageBox.Discard: 'discard'}.get(answer, 'cancel')

    def ask_open_path(self) -> Optional[str]:
        path, _ = QFileDialog.getOpenFileName(self, 'Open mod', self._mods_dir(), 'COTWed mod (*.cotwmod.json *.json)')
        return path or None

    def ask_save_path(self) -> Optional[str]:
        start = os.path.join(self._mods_dir(), (self.mf.name or 'mod') + self.cmod.SUFFIX)
        path, _ = QFileDialog.getSaveFileName(self, 'Save mod', start, 'COTWed mod (*.cotwmod.json)')
        if not path:
            return None
        return path if path.endswith(self.cmod.SUFFIX) else path + (self.cmod.SUFFIX if not path.endswith('.json') else '')

    def _mods_dir(self) -> str:
        if self.mod_path:
            return os.path.dirname(self.mod_path)
        return cotw_tools.default_mods_dir()

    def _mod_folder(self) -> Optional[str]:
        """Folder of the mod file, base of relative paths; None for a mod never saved."""
        return os.path.dirname(os.path.abspath(self.mod_path)) if self.mod_path else None

    # ----- layout -----

    def _build_toolbar(self) -> QToolBar:
        tb = QToolBar('Mod')
        tb.setMovable(False)
        self.addToolBar(tb)
        self.action_new = QAction('&New mod', self, shortcut=QKeySequence.New, triggered=self.mod_new)
        self.action_open = QAction('&Open mod...', self, shortcut=QKeySequence.Open, triggered=self.mod_open)
        self.action_save = QAction('&Save', self, shortcut=QKeySequence.Save, triggered=self.mod_save)
        self.action_save_as = QAction('Save &as...', self, shortcut=QKeySequence.SaveAs, triggered=self.mod_save_as)
        for a in (self.action_new, self.action_open, self.action_save, self.action_save_as):
            a.setShortcutContext(Qt.WidgetWithChildrenShortcut)      # the two workshops share the main window
            self.addAction(a)
            tb.addAction(a)
        tb.addSeparator()
        tb.addWidget(QLabel(' Game texts: '))
        self.language_combo = QComboBox()
        for code in LANGUAGES:
            self.language_combo.addItem('{} ({})'.format(LANGUAGE_NAMES[code], code), code)
        self.language_combo.currentIndexChanged.connect(self._language_changed)
        tb.addWidget(self.language_combo)
        return tb

    def _build_bottom(self) -> QWidget:
        """Output folder, Build button, report."""
        self.output_edit = QLineEdit()
        self.output_edit.textEdited.connect(self._output_edited)
        browse = QPushButton('Browse...')
        browse.clicked.connect(self._browse_output)
        self.overwrite_check = QCheckBox('Replace files not written by the previous build')
        self.build_button = QPushButton('Build')
        self.build_button.setDefault(True)
        self.build_button.clicked.connect(self.build)
        self.command_button = QPushButton('Copy command line')
        self.command_button.setToolTip('Equivalent command for the research log (needs the mod to be saved)')
        self.command_button.clicked.connect(self.copy_command_line)
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setMaximumWidth(140)
        self.busy.setTextVisible(False)
        self.busy.hide()
        self.status_label = QLabel()
        out_row = QHBoxLayout()
        out_row.addWidget(QLabel('Output folder (dropzone inside):'))
        out_row.addWidget(self.output_edit, 1)
        out_row.addWidget(browse)
        out_row.addWidget(self.overwrite_check)
        build_row = QHBoxLayout()
        build_row.addWidget(self.build_button)
        build_row.addWidget(self.command_button)
        build_row.addWidget(self.busy)
        build_row.addWidget(self.status_label, 1)
        self.report_view = QPlainTextEdit()
        self.report_view.setReadOnly(True)
        self.report_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        font = QFont('Courier', 8)
        font.setStyleHint(QFont.Monospace)
        self.report_view.setFont(font)
        bottom = QWidget()
        bv = QVBoxLayout(bottom)
        bv.setContentsMargins(0, 0, 0, 0)
        bv.addLayout(out_row)
        bv.addLayout(build_row)
        bv.addWidget(self.report_view)
        return bottom

    # ----- tasks -----

    def task_running(self) -> bool:
        return self._task is not None

    def _start(self, func, on_success, label: str, expected=()):
        self._task = CallTask(func, expected)
        self._task_label = label
        # methods of this window, never lambdas: a lambda would run in the worker thread and touch widgets from there
        self._task.message.connect(self._task_message)
        self._task.succeeded.connect(on_success)
        self._task.failed.connect(self._task_error)
        self._task.done.connect(self._task_done)
        self.status_label.setText(label + '...')
        self.busy.show()
        self._update_actions()
        self._thread = start_task(self._task, self)

    def _task_message(self, text: str):
        self.status_label.setText('{}: {}'.format(self._task_label, text))

    def _task_error(self, reason: str):
        self._task_failed(self._task_label, reason)

    def _task_failed(self, label: str, reason: str):
        self.status_label.setText(label + ': failed')
        self.report_view.setPlainText(reason)
        lines = reason.strip().splitlines()
        if reason.startswith('Traceback'):                # a bug: its last line; a refusal: the whole message
            lines = lines[-1:]
        if len(lines) > 20:
            lines = lines[:20] + ['... (the rest is in the report, at the bottom of the window)']
        self.error_dialog('{} failed.\n\n{}'.format(label, '\n'.join(lines)))

    def _task_done(self):
        self._task = None
        self._thread = None
        self.busy.hide()
        self._update_actions()
        if self.catalogue is not None and self.catalogue.language != self.language:
            self.load_catalogue()   # language changed while another task was running

    def load_catalogue(self):
        project, language, projet = self.project_dir, self.language, self._projet
        read = self._read_catalogue

        def work(progress):
            vfs = projet.open_project(project)
            try:
                return read(vfs, language, progress)
            finally:
                vfs.db_conn.close()

        self._start(work, self._catalogue_loaded, self.READING, (self.kat.ECatalogue,))

    def _language_changed(self, _index):
        code = self.language_combo.currentData()
        if code == self.language:
            return
        self.language = code
        if self.task_running():
            return   # reloaded when the current task ends (see _task_done)
        self.load_catalogue()

    # ----- file -----

    def _set_dirty(self, dirty: bool = True):
        if self._loading:
            return
        self.dirty = dirty
        self._update_title()

    def _update_title(self):
        name = self.mf.name or 'new mod'
        file = os.path.basename(self.mod_path) if self.mod_path else 'not saved'
        self.setWindowTitle('{} — {}{} ({}) — {}'.format(self.WINDOW_TITLE, name, ' *' if self.dirty else '', file,
                                                         self.project_dir))

    def _confirm_discard(self) -> bool:
        if not self.dirty:
            return True
        choice = self.ask_save_changes()
        if choice == 'save':
            return self.mod_save()
        return choice == 'discard'

    def _new_mod(self):
        """Empty the editor; subclasses also forget what they keep beside the mod file."""
        self.mf = self.cmod.ModFile(self.cm.Mod([]), name='new_mod')
        self.mod_path = None
        self._disk_stamp = None

    def mod_new(self):
        if not self._confirm_discard():
            return
        self._new_mod()
        self._output_is_default = True
        self._set_output(os.path.join(cotw_tools.default_mods_dir(), self.mf.name))
        self.dirty = False
        self._refresh_mod_panel(select=-1)
        self._update_title()

    def _load_mod(self, path: str):
        """The mod file, as the editor keeps it; raises construire_mod.EMod."""
        return self.cmod.load(path)

    def mod_open(self, path: Optional[str] = None):
        if not self._confirm_discard():
            return False
        path = path if isinstance(path, str) else self.ask_open_path()
        if not path:
            return False
        try:
            mf = self._load_mod(path)
        except self.cmod.EMod as e:
            self.error_dialog(str(e))
            return False
        self.mf, self.mod_path, self.dirty = mf, path, False
        self._disk_stamp = self._stamp(path)
        self._output_is_default = True
        self._set_output(os.path.join(cotw_tools.default_mods_dir(), mf.name or Path(path).name.split('.')[0]))
        self._refresh_mod_panel(select=0)
        self._update_title()
        return True

    def mod_save(self) -> bool:
        if not self.mod_path:
            return self.mod_save_as()
        return self._write(self.mod_path)

    def mod_save_as(self) -> bool:
        path = self.ask_save_path()
        if not path:
            return False
        return self._write(path)

    @staticmethod
    def _stamp(path: str):
        try:
            st = os.stat(path)
        except OSError:
            return None
        return st.st_mtime_ns, st.st_size

    def _changed_on_disk(self, path: str) -> bool:
        """The file being saved over is the one read, and someone else wrote it since."""
        return (self.mod_path is not None and os.path.abspath(path) == os.path.abspath(self.mod_path)
                and self._disk_stamp is not None and self._stamp(path) not in (None, self._disk_stamp))

    def _merge_from_disk(self, saved, on_disk):
        """Copy into ``saved`` the part of ``on_disk`` that this workshop does not edit."""
        raise NotImplementedError

    def _paths_to(self, saved, folder: str):
        """Rewrite the relative paths of ``saved`` for a mod file in ``folder``."""
        self.cmod.rebase_weapon_paths(saved, Path(folder))

    def _write(self, path: str) -> bool:
        folder = os.path.dirname(os.path.abspath(path))
        saved = copy.deepcopy(self.mf)   # paths follow the new folder only once the file is written
        if self._changed_on_disk(path):
            try:
                self._merge_from_disk(saved, self.cmod.load(path))
            except self.cmod.EMod as e:
                self.error_dialog('{} changed on disk and cannot be read back:\n{}'.format(path, e))
                return False
        self._paths_to(saved, folder)
        saved.dossier = Path(folder)
        try:
            os.makedirs(folder, exist_ok=True)
            self._write_files(saved, path)
        except (OSError, self.cmod.EMod) as e:
            self.error_dialog('Could not save {}:\n{}'.format(path, e))
            return False
        self.mod_path = path
        self._disk_stamp = self._stamp(path)
        self.dirty = False
        self._after_save(saved)
        self._update_title()
        self.status_label.setText('Saved: {}'.format(path))
        return True

    def _write_files(self, saved, path: str):
        self.cmod.save(saved, path)

    def _after_save(self, saved):
        self.mf = saved

    # ----- build -----

    def _set_output(self, path: str):
        self.output_edit.setText(os.path.normpath(path))

    def _output_edited(self, _text):
        self._output_is_default = False

    def _browse_output(self):
        path = QFileDialog.getExistingDirectory(self, 'Output folder', self.output_edit.text() or self._mods_dir())
        if path:
            self._set_output(path)
            self._output_is_default = False

    def _build_problem(self) -> Optional[str]:
        """Why the mod cannot be built as it is, or None; subclasses may first save it."""
        return None

    def _build_check(self):
        """A function (vfs, progress) run before the build, which raises EMod to stop it, or None."""
        return None

    def build(self):
        if self.task_running():
            return
        problem = self._build_problem()
        if problem:
            self.error_dialog(problem)
            return
        output = self.output_edit.text().strip()
        if not output:
            self.error_dialog('Choose an output folder.')
            return
        mod_dict = self.cmod.to_dict(self.mf)   # the worker gets its own copy: editing can go on during the build
        project, overwrite, cmod, projet = self.project_dir, self.overwrite_check.isChecked(), self.cmod, self._projet
        folder = self._mod_folder()             # relative paths of the mod are relative to the mod file
        check = self._build_check()

        def work(progress):
            mf = cmod.from_dict(mod_dict, folder)
            vfs = projet.open_project(project)
            try:
                if check is not None:
                    check(vfs, progress)
                result = cmod.construire(vfs, mf, etape=progress)
                lines = cmod.ecrire(result, Path(output), overwrite, mf.name)
            finally:
                vfs.db_conn.close()
            return result.rapport + lines

        self.report_view.setPlainText('')
        self._start(work, self._built, 'Building', (cmod.EMod, self.cm.EClone))

    def _built(self, report: List[str]):
        self.last_report = report
        self.report_view.setPlainText('\n'.join(report))
        self.report_view.moveCursor(QTextCursor.MoveOperation.End)
        self.status_label.setText('Built: {}'.format(os.path.join(self.output_edit.text(), 'dropzone')))

    def command_line(self) -> Optional[str]:
        if not self.mod_path:
            return None
        return self.cmod.command_line(self.project_dir, self.mod_path, self.output_edit.text().strip(),
                                      self.overwrite_check.isChecked())

    def copy_command_line(self):
        if not self.mod_path or self.dirty:
            if not self.mod_save():
                return
        cmd = self.command_line()
        QGuiApplication.clipboard().setText(cmd)
        self.status_label.setText('Command copied to the clipboard.')
        self.report_view.appendPlainText(cmd)

    # ----- closing -----

    def closeEvent(self, event):
        if self.task_running():
            self.info_dialog('A task is still running; close the window when it is finished.')
            event.ignore()
            return
        if not self._confirm_discard():
            event.ignore()
            return
        event.accept()
