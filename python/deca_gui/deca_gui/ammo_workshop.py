"""
Ammo Workshop: add new ammunition to theHunter: Call of the Wild without overwriting anything.

The workshop edits a mod file (.cotwmod.json, see cotw/construire_mod.py): a list of new ammunition, each copied
from an existing one, plus changes to existing objects (witness price...). "Build" rebuilds the mod's dropzone
from the game's original files in one pass, with the same functions as the command-line tools, so the result is
identical to `python cotw\\construire_mod.py PROJECT MOD --sortie OUTPUT`.

Every setting is the one validated in game up to test14 (research log, 2026-10-03):
  own entity (item_id, tuning_file, _object_id and .ammotunec instance renamed), stats row inserted before the
  empty rows of the ammo sheet, display name and description in string_ids.stringlookup, witness price.
Ballistics (test15: changed tuning accepted by the game) and own icon (test16) are edited too: fields and animal
classes of the .ammotunec of the own entity (cotw/ammotune.py), icon copied from another ammo or made from an image
(cotw/icone.py). The Model tab edits the cartridge model (test18, test19: models of another ammo or own .modelc
files, conversion of the weapons), the spawn tags and the folder of the mod's own files ("assets"). Only entity_path
is not editable: it is kept as it is when the mod is saved.

Threads: the catalogue and the build run in background threads (string_ids takes about 40 s on the game file),
each with its own database connection; the GUI thread never shares one with them.
"""
import copy
import os
import re
import struct
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple

from PySide6.QtCore import Qt, QAbstractTableModel, QModelIndex, QSize, QSortFilterProxyModel, Signal
from PySide6.QtGui import QAction, QBrush, QColor, QFont, QGuiApplication, QKeySequence, QPixmap, QTextCursor
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QRadioButton, QSpinBox, QSplitter, QTableView, QTableWidget, QTableWidgetItem,
    QTabWidget, QToolBar, QVBoxLayout, QWidget)

from . import cotw_tools
from .project_task import CallTask, start_task

LANGUAGES = ['en', 'fr', 'de', 'es', 'ru', 'pl', 'ja', 'pt', 'cs', 'zh']
LANGUAGE_NAMES = {'en': 'English', 'fr': 'French', 'de': 'German', 'es': 'Spanish', 'ru': 'Russian',
                  'pl': 'Polish', 'ja': 'Japanese', 'pt': 'Portuguese', 'cs': 'Czech', 'zh': 'Chinese'}
ENTITY_CHOICES = [
    ('propre', 'Own entity (recommended)'),
    ('source', 'Source entity: the weapon loads the source ammo'),
    ('copie', 'Byte copy of the source entity (diagnostic)'),
]
ALL = 'all'
INSTANCE_NAME_MAX = 31   # .ammotunec instance name: source file name cut to 31 characters (cotw/entite.py)
NAME_RE = re.compile(r'^[A-Za-z0-9_]+$')
WINDOW_TITLE = 'Ammo Workshop'
CLASS_LEVELS = list(range(1, 10))   # animal classes of the game (ammotune.CLASS_MIN to CLASS_MAX)
FIELD_KINDS = {'reel': 'number', 'entier': 'integer', 'hash': 'hash (0x...)'}
ICON_PREVIEW = QSize(320, 160)       # game ammo icons: 640 x 320
IMAGE_FILTER = 'Images (*.png *.jpg *.jpeg *.bmp *.tga *.tif *.tiff *.webp *.gif);;All files (*)'


# ---------------------------------------------------------------------------
# Logic without Qt (tested directly)
# ---------------------------------------------------------------------------

def suggest_name(source: str, taken) -> str:
    """equipment_ammo_243_sp_01 -> equipment_ammo_243_sp_mod_01 (first free number)."""
    stem = re.sub(r'_\d+$', '', source)
    n = 1
    while '{}_mod_{:02d}'.format(stem, n) in taken:
        n += 1
    return '{}_mod_{:02d}'.format(stem, n)


def new_entry(cm, source_item, taken):
    """Settings validated in game (test14): own entity, stats row copied from the source when it has one."""
    return cm.Munition(source=source_item.name, nom=suggest_name(source_item.name, taken), entite=cm.ENTITE_PROPRE,
                       stats_de=source_item.name if source_item.stats is not None else None)


def _instance_name(name: str) -> str:
    return (name + '.ammotune')[:INSTANCE_NAME_MAX]


def _ammotune():
    cotw_tools.ensure_path()
    import ammotune
    return ammotune


class Tuning(NamedTuple):
    """Ballistic tuning (.ammotunec): value of each field, animal classes, fields (ammotune.Champ, file order)."""
    values: Dict[str, object]
    classes: List[int]
    fields: List[object]


def show_value(champ, value) -> str:
    """Value as the table shows it: hashes in hex, f32 with the 7 digits they hold."""
    if champ.genre == 'hash':
        return '0x{:08x}'.format(value)
    if champ.genre == 'reel':
        return '{:.7g}'.format(value) if champ.fmt == '<f' else '{:.15g}'.format(value)
    return str(value)


def find_field(fields, key: str):
    """Field named by its full path or by a unique end of path ("enabled", "color.red"), as ammotune.resolve;
    None when unknown or ambiguous."""
    key = key.strip()
    exact = [c for c in fields if c.chemin == key]
    if exact:
        return exact[0]
    last = [c for c in fields if c.chemin.endswith('.' + key)]
    return last[0] if len(last) == 1 else None


def _game_ammo(catalogue, name: str):
    it = catalogue.find(name) if catalogue is not None else None
    return it if it is not None and it.category == 'ammo' else None


def _tuning_of(mod, name: str, before: int, catalogue, cm) -> Optional[Tuning]:
    it = _game_ammo(catalogue, name)
    if it is not None:
        if it.ballistics is None:
            return None
        return Tuning(dict(it.ballistics), list(it.classes or []), list(it.ballistics_fields))
    for j in range(before - 1, -1, -1):   # copy of an entry above: its tuning, with its own changes
        e = mod.munitions[j]
        if e.nom != name:
            continue
        base = _tuning_of(mod, e.source, j, catalogue, cm)
        if base is None or e.entite != cm.ENTITE_PROPRE:
            return base
        at = _ammotune()
        for key, text in e.balistique.items():
            c = find_field(base.fields, key)
            if c is not None:
                try:
                    base.values[c.chemin] = at.parse_value(c, text)
                except at.EAmmotune:
                    pass
        if e.classes:
            base = base._replace(classes=list(e.classes))
        return base
    return None


def source_tuning(mod, index: int, catalogue, cm) -> Optional[Tuning]:
    """Tuning the entry ``index`` starts from: the game ammo's, or for a copy of an entry above, that entry's with
    its own changes. None when it is unknown (no catalogue, unknown source, tuning the catalogue could not read)."""
    if catalogue is None:
        return None
    return _tuning_of(mod, mod.munitions[index].source, index, catalogue, cm)


def source_game_item(mod, index: int, catalogue):
    """Game ammo at the start of the copies (an entry copied from an entry above copies what that one copied)."""
    name, before = mod.munitions[index].source, index
    while catalogue is not None:
        it = _game_ammo(catalogue, name)
        if it is not None:
            return it
        earlier = [j for j in range(before) if mod.munitions[j].nom == name]
        if not earlier:
            return None
        before = earlier[-1]
        name = mod.munitions[before].source
    return None


def _value_problem(at, champ, text: str) -> Optional[str]:
    try:
        at.parse_value(champ, text)
        return None
    except at.EAmmotune:
        pass
    if champ.genre == 'reel':
        expected = 'a number'
    else:
        size = struct.calcsize(champ.fmt)
        signed = champ.fmt[-1].islower()
        lo, hi = (-(1 << (8 * size - 1)), (1 << (8 * size - 1)) - 1) if signed else (0, (1 << (8 * size)) - 1)
        expected = 'an integer from {} to {}'.format(lo, hi) + (', or 0x...' if champ.genre == 'hash' else '')
    return 'Ballistics: {}: "{}" is not {}.'.format(champ.chemin, text, expected)


def ballistics_problems(m, tuning: Optional[Tuning], cm) -> List[str]:
    problems = []
    if (m.balistique or m.classes is not None) and m.entite != cm.ENTITE_PROPRE:
        problems.append('Ballistics: needs "Own entity" (General tab); otherwise the tuning changed would be the '
                        'source\'s.')
    if m.classes is not None:
        if not m.classes:
            problems.append('Classes: tick at least one, or "Same animal classes as the source".')
        elif tuning is not None and not tuning.classes:
            problems.append('Classes: the source\'s tuning has none, and adding some is not supported: copy an ammo '
                            'that has some.')
    if tuning is not None:
        at = _ammotune()
        seen: Dict[str, str] = {}
        for key, text in m.balistique.items():
            c = find_field(tuning.fields, key)
            if c is None:
                matches = [f.chemin for f in tuning.fields if f.chemin.endswith('.' + key.strip())]
                problems.append('Ballistics: "{}" matches several fields: {}.'.format(key, ', '.join(matches)) if matches
                                else 'Ballistics: no field "{}" in the source\'s tuning.'.format(key))
                continue
            if c.chemin in seen:
                problems.append('Ballistics: {} given twice ("{}" and "{}").'.format(c.chemin, seen[c.chemin], key))
            seen[c.chemin] = key
            p = _value_problem(at, c, text)
            if p:
                problems.append(p)
    return problems


def icon_file(icon: str, folder: Optional[str]) -> Optional[str]:
    """Absolute path of the image of "icon" (relative to the mod file's folder); None if relative and no folder."""
    p = Path(icon).expanduser()
    if p.is_absolute():
        return str(p)
    return str(Path(folder) / p) if folder else None


def icon_path_for_mod(image: str, folder: Optional[str]) -> str:
    """Path written in the mod file: relative to its folder (with /) when the image is inside it, so that the mod's
    folder can be moved or shared; absolute otherwise."""
    image = os.path.abspath(os.path.expanduser(image))
    if folder:
        try:
            return Path(image).relative_to(Path(os.path.abspath(folder))).as_posix()
        except ValueError:
            pass
    return image


def rebase_icon_paths(mod, old_folder: Optional[str], new_folder: Optional[str]):
    """Mod file saved in ``new_folder``: relative image paths are kept relative to the images, not to the folder."""
    for m in mod.munitions:
        if m.icone:
            image = icon_file(m.icone, old_folder)
            if image is not None:   # relative path of a mod never saved: left as it is (problem shown)
                m.icone = icon_path_for_mod(image, new_folder)


def icon_problems(mod, index: int, catalogue, folder: Optional[str]) -> List[str]:
    m = mod.munitions[index]
    problems = []
    if m.icone and m.icone_de:
        problems.append('Icon: an image or an icon to copy, not both.')
    if m.icone:
        image = icon_file(m.icone, folder)
        if image is None:
            problems.append('Icon: relative path "{}" and the mod was never saved: save it, or choose the image '
                            'again.'.format(m.icone))
        elif not os.path.isfile(image):
            problems.append('Icon: image not found: {}'.format(image))
    if m.icone or m.icone_de:
        src = source_game_item(mod, index, catalogue)
        if src is not None and not src.icon:
            problems.append('Icon: the source has no display_icon.')
    return problems


def model_problems(m, cm) -> List[str]:
    """Cartridge model and spawn tags of an entry (the rules of Munition.valider, worded for the editor)."""
    problems = []
    declares = bool(m.modele_de or m.modele or m.modele_douille)
    if declares and m.entite != cm.ENTITE_PROPRE:
        problems.append('Model: needs "Own entity" (General tab); the model is declared in the ammo\'s own entity.')
    if m.modele_de and (m.modele or m.modele_douille):
        problems.append('Model: take the models of an ammo, or give own files, not both.')
    if m.basculer_armes and not declares:
        problems.append('Model: "Convert weapons" needs a model.')
    if m.etiquettes is not None:
        if not m.etiquettes:
            problems.append('Tags: none given; tick "Same tags as the source" or type some.')
        else:
            try:
                cm.check_tags(m.etiquettes, 'Tags')
            except cm.EClone as e:
                problems.append(str(e))
    return problems


def entry_problems(mod, index: int, catalogue, cm, sl, folder: Optional[str] = None) -> List[str]:
    """Problems that would make the build fail, found before building (empty list: nothing found).
    ``folder``: folder of the mod file, base of relative image paths (None: mod never saved)."""
    m = mod.munitions[index]
    problems = []
    earlier = {e.nom: e for e in mod.munitions[:index]}
    game = {it.name: it for it in catalogue.ammo} if catalogue is not None else {}
    if not m.nom or not NAME_RE.match(m.nom):
        problems.append('Name: ASCII letters, digits and _ only.')
    elif catalogue is not None and m.nom in catalogue.names():
        problems.append('Name: "{}" already exists in the game.'.format(m.nom))
    if [e.nom for e in mod.munitions].count(m.nom) > 1:
        problems.append('Name: used by several entries of this mod.')
    src_game, src_mod = game.get(m.source), earlier.get(m.source)
    if catalogue is not None and src_game is None and src_mod is None:
        problems.append('Source: "{}" is neither a game ammo nor an entry above this one.'.format(m.source))
    if m.entite in (cm.ENTITE_PROPRE, cm.ENTITE_COPIE):
        if src_game is not None and not src_game.entity:
            problems.append('Entity: the source has no entity in spawn_ammunition_defs.')
        if m.entite == cm.ENTITE_PROPRE and _instance_name(m.nom) == _instance_name(m.source):
            problems.append('Entity: "{}" and the source give the same .ammotunec instance name (first {} characters '
                            'of "<name>.ammotune"); change the name earlier.'.format(m.nom, INSTANCE_NAME_MAX))
    if m.stats_de:
        tpl_game, tpl_mod = game.get(m.stats_de), earlier.get(m.stats_de)
        if tpl_game is not None and tpl_game.stats is None:
            problems.append('Stats: "{}" has no row in equipment_stats_ui.'.format(m.stats_de))
        elif catalogue is not None and tpl_game is None and (tpl_mod is None or not tpl_mod.stats_de):
            problems.append('Stats: no row for "{}" (game ammo with a row, or an entry above with stats).'.format(
                m.stats_de))
    for what, specs in (('Display name', m.nom_affiche), ('Description', m.description)):
        if specs:
            try:
                sl.textes_par_langue(specs)
            except sl.EStringLookup as e:
                problems.append('{}: {}'.format(what, e))
    for spec in m.champs:
        if '=' not in spec or not spec.split('=', 1)[0].strip():
            problems.append('Fields: "{}" is not FIELD=VALUE.'.format(spec))
    problems += ballistics_problems(m, source_tuning(mod, index, catalogue, cm), cm)
    problems += icon_problems(mod, index, catalogue, folder)
    problems += model_problems(m, cm)
    return problems


def mod_problems(mod, catalogue, cm, sl, folder: Optional[str] = None) -> Dict[int, List[str]]:
    return {i: p for i in range(len(mod.munitions)) for p in [entry_problems(mod, i, catalogue, cm, sl, folder)] if p}


# ---------------------------------------------------------------------------
# Widgets
# ---------------------------------------------------------------------------

class AmmoTableModel(QAbstractTableModel):
    COLUMNS = ['Name', 'Display name', 'Price', 'Availability', 'Stats row', 'Weapons']

    def __init__(self, parent=None):
        super().__init__(parent)
        self.items = []

    def set_items(self, items):
        self.beginResetModel()
        self.items = list(items)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.items)

    def columnCount(self, parent=QModelIndex()):
        return len(self.COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.COLUMNS[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        it = self.items[index.row()]
        col = index.column()
        if role == Qt.DisplayRole:
            if col == 0:
                return it.name
            if col == 1:
                return it.display_name or ''
            if col == 2:
                return '' if it.price is None else it.price
            if col == 3:
                return it.availability
            if col == 4:
                if it.stats is None:
                    return 'none'
                return 'yes' if it.stats_read_by_game else 'after empty row'
            if col == 5:
                return ', '.join(it.weapons)
        if role == Qt.ToolTipRole:
            return '{}\n{}'.format(it.display_name or it.name, it.description or '')
        if role == Qt.UserRole:
            return it
        if role == Qt.TextAlignmentRole and col == 2:
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None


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

    def set_texts(self, texts: Dict[str, str]):
        self.blockSignals(True)
        self.table.blockSignals(True)
        self.all_edit.setText(texts.get(ALL, ''))
        for row, code in enumerate(LANGUAGES):
            self.table.item(row, 1).setText(texts.get(code, ''))
        self.table.blockSignals(False)
        self.blockSignals(False)

    def texts(self) -> Dict[str, str]:
        out = {}
        if self.all_edit.text():
            out[ALL] = self.all_edit.text()
        for row, code in enumerate(LANGUAGES):
            t = self.table.item(row, 1).text()
            if t:
                out[code] = t
        return out


class AmmoWorkshop(QMainWindow):
    """
    Sub-tab of the Rebuilder tab of the main window (Tools > Ammo Workshop goes there), bound to one DECA project.

    A QMainWindow for its toolbar: the main window embeds it as a plain widget (Qt.Widget); it also works on its own.
    """

    def __init__(self, project_dir: str, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.project_dir = str(Path(project_dir))
        (self.cmod, self.cm, self.kat, self._projet, self.sl, self.xls) = cotw_tools.modules()
        self.mf = self.cmod.ModFile(self.cm.Mod([]), name='new_mod')
        self.mod_path: Optional[str] = None
        self.dirty = False
        self.catalogue = None
        self.language = 'en'
        self._loading = False
        self._task = None
        self._thread = None
        self._output_is_default = True
        self._stats_keys: Dict[int, str] = {}       # column -> key used in the mod file for that column
        self._stats_unresolved: Dict[str, str] = {}  # keys of the mod file that match no column (kept as they are)
        self._ballistics_rows: List[Tuple[str, str]] = []   # row -> (field path, key used in the mod file)
        self._ballistics_unresolved: Dict[str, str] = {}    # keys of the mod file that match no field (kept)
        self._preview_key = None
        self._preview_pixmap = QPixmap()
        self.last_report: List[str] = []

        self._build_ui()
        self._set_output(os.path.join(cotw_tools.default_mods_dir(), self.mf.name))
        self._refresh_mod_panel()
        self._update_title()
        self.load_catalogue()

    # ----- dialogs (replaced by the tests) -----

    def error_dialog(self, text: str):
        QMessageBox.critical(self, WINDOW_TITLE, text)

    def info_dialog(self, text: str):
        QMessageBox.information(self, WINDOW_TITLE, text)

    def ask_save_changes(self) -> str:
        """'save', 'discard' or 'cancel'."""
        answer = QMessageBox.question(
            self, WINDOW_TITLE, 'The mod "{}" has unsaved changes. Save them?'.format(self.mf.name or 'new mod'),
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        return {QMessageBox.Save: 'save', QMessageBox.Discard: 'discard'}.get(answer, 'cancel')

    def ask_open_path(self) -> Optional[str]:
        path, _ = QFileDialog.getOpenFileName(self, 'Open mod', self._mods_dir(), 'COTWed mod (*.cotwmod.json *.json)')
        return path or None

    def ask_icon_path(self) -> Optional[str]:
        current = icon_file(self.icon_path_edit.text().strip(), self._mod_folder()) if self.icon_path_edit.text() else None
        start = os.path.dirname(current) if current else self._mods_dir()
        path, _ = QFileDialog.getOpenFileName(self, 'Icon image', start, IMAGE_FILTER)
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
        """Folder of the mod file, base of relative image paths; None for a mod never saved."""
        return os.path.dirname(os.path.abspath(self.mod_path)) if self.mod_path else None

    # ----- layout -----

    def _build_ui(self):
        self.resize(1500, 900)
        tb = QToolBar('Mod')
        tb.setMovable(False)
        self.addToolBar(tb)
        self.action_new = QAction('&New mod', self, shortcut=QKeySequence.New, triggered=self.mod_new)
        self.action_open = QAction('&Open mod...', self, shortcut=QKeySequence.Open, triggered=self.mod_open)
        self.action_save = QAction('&Save', self, shortcut=QKeySequence.Save, triggered=self.mod_save)
        self.action_save_as = QAction('Save &as...', self, shortcut=QKeySequence.SaveAs, triggered=self.mod_save_as)
        for a in (self.action_new, self.action_open, self.action_save, self.action_save_as):
            tb.addAction(a)
        tb.addSeparator()
        tb.addWidget(QLabel(' Game texts: '))
        self.language_combo = QComboBox()
        for code in LANGUAGES:
            self.language_combo.addItem('{} ({})'.format(LANGUAGE_NAMES[code], code), code)
        self.language_combo.currentIndexChanged.connect(self._language_changed)
        tb.addWidget(self.language_combo)

        # left: game ammunition
        self.catalogue_model = AmmoTableModel(self)
        self.catalogue_proxy = QSortFilterProxyModel(self)
        self.catalogue_proxy.setSourceModel(self.catalogue_model)
        self.catalogue_proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        self.catalogue_proxy.setFilterKeyColumn(-1)
        self.catalogue_view = QTableView()
        self.catalogue_view.setModel(self.catalogue_proxy)
        self.catalogue_view.setSortingEnabled(True)
        self.catalogue_view.sortByColumn(0, Qt.AscendingOrder)
        self.catalogue_view.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.catalogue_view.setSelectionMode(QAbstractItemView.SingleSelection)
        self.catalogue_view.verticalHeader().setVisible(False)
        self.catalogue_view.horizontalHeader().setStretchLastSection(True)
        self.catalogue_view.doubleClicked.connect(lambda _i: self.add_from_selected())
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText('Filter (name, display name, weapons...)')
        self.filter_edit.textChanged.connect(self.catalogue_proxy.setFilterFixedString)
        self.add_button = QPushButton('Copy into the mod  →')
        self.add_button.setToolTip('New ammo copied from the selected one (double-click does the same)')
        self.add_button.clicked.connect(self.add_from_selected)
        self.catalogue_status = QLabel('Loading the game ammunition...')
        self.catalogue_status.setWordWrap(True)
        left = QGroupBox('Game ammunition (original files)')
        lv = QVBoxLayout(left)
        lv.addWidget(self.filter_edit)
        lv.addWidget(self.catalogue_view)
        lv.addWidget(self.catalogue_status)
        lv.addWidget(self.add_button)

        # middle: the mod
        self.mod_name_edit = QLineEdit()
        self.mod_name_edit.textChanged.connect(self._mod_name_changed)
        self.mod_notes_edit = QPlainTextEdit()
        self.mod_notes_edit.setMaximumHeight(60)
        self.mod_notes_edit.textChanged.connect(self._mod_notes_changed)
        self.entry_list = QListWidget()
        self.entry_list.currentRowChanged.connect(self._entry_selected)
        self.duplicate_button = QPushButton('Duplicate')
        self.duplicate_button.clicked.connect(self.duplicate_entry)
        self.remove_button = QPushButton('Remove')
        self.remove_button.clicked.connect(self.remove_entry)
        self.up_button = QPushButton('Up')
        self.up_button.clicked.connect(lambda: self.move_entry(-1))
        self.down_button = QPushButton('Down')
        self.down_button.clicked.connect(lambda: self.move_entry(1))
        buttons = QHBoxLayout()
        for b in (self.duplicate_button, self.remove_button, self.up_button, self.down_button):
            buttons.addWidget(b)
        self.witness_table = self._small_table(['Item', 'Price'])
        self.witness_table.itemChanged.connect(lambda _i: self._tables_to_mod())
        self.witness_add = QPushButton('Add witness price')
        self.witness_add.setToolTip('Changes the price of an existing item to a recognisable value: if it shows in '
                                    'the store, the game read the mod\'s files')
        self.witness_add.clicked.connect(self.add_witness)
        self.witness_remove = QPushButton('Remove')
        self.witness_remove.clicked.connect(lambda: self._remove_table_row(self.witness_table))
        self.changes_table = self._small_table(['Item', 'Field', 'Value'])
        self.changes_table.itemChanged.connect(lambda _i: self._tables_to_mod())
        self.changes_add = QPushButton('Add change')
        self.changes_add.setToolTip('Changes a field of an existing item (e.g. locked = 5 hides it from the store)')
        self.changes_add.clicked.connect(self.add_change)
        self.changes_remove = QPushButton('Remove')
        self.changes_remove.clicked.connect(lambda: self._remove_table_row(self.changes_table))
        middle = QGroupBox('Mod')
        mv = QVBoxLayout(middle)
        mf = QFormLayout()
        mf.addRow('Name:', self.mod_name_edit)
        mf.addRow('Notes:', self.mod_notes_edit)
        mv.addLayout(mf)
        mv.addWidget(QLabel('New ammunition (added in this order):'))
        mv.addWidget(self.entry_list, 3)
        mv.addLayout(buttons)
        mv.addWidget(QLabel('Witness prices (existing items):'))
        mv.addWidget(self.witness_table, 1)
        wb = QHBoxLayout()
        wb.addWidget(self.witness_add)
        wb.addWidget(self.witness_remove)
        mv.addLayout(wb)
        mv.addWidget(QLabel('Changes to existing items:'))
        mv.addWidget(self.changes_table, 1)
        cb = QHBoxLayout()
        cb.addWidget(self.changes_add)
        cb.addWidget(self.changes_remove)
        mv.addLayout(cb)

        # right: entry editor
        self.editor_tabs = QTabWidget()
        self.editor_tabs.addTab(self._general_tab(), 'General')
        self.editor_tabs.addTab(self._weapons_tab(), 'Weapons')
        self.editor_tabs.addTab(self._stats_tab(), 'Stats')
        self.editor_tabs.addTab(self._ballistics_tab(), 'Ballistics')
        self.editor_tabs.addTab(self._icon_tab(), 'Icon')
        self.editor_tabs.addTab(self._model_tab(), 'Model')
        self.editor_tabs.addTab(self._texts_tab(), 'Texts')
        self.problems_label = QLabel()
        self.problems_label.setWordWrap(True)
        self.problems_label.setStyleSheet('color: #b00020')
        right = QGroupBox('Selected new ammo')
        rv = QVBoxLayout(right)
        rv.addWidget(self.editor_tabs)
        rv.addWidget(self.problems_label)
        self.editor_box = right

        top = QSplitter(Qt.Horizontal)
        top.addWidget(left)
        top.addWidget(middle)
        top.addWidget(right)
        top.setSizes([520, 380, 600])

        # bottom: output, build, report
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

        main = QSplitter(Qt.Vertical)
        main.addWidget(top)
        main.addWidget(bottom)
        main.setSizes([620, 260])
        self.setCentralWidget(main)

    @staticmethod
    def _small_table(headers):
        t = QTableWidget(0, len(headers))
        t.setHorizontalHeaderLabels(headers)
        t.verticalHeader().setVisible(False)
        t.horizontalHeader().setStretchLastSection(True)
        t.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        return t

    def _general_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        self.name_edit = QLineEdit()
        self.name_edit.setToolTip('Internal name: ASCII letters, digits and _ ; becomes the hash of the new item')
        self.source_combo = QComboBox()
        self.source_label = QLabel()
        self.source_label.setStyleSheet('color: gray')
        self.price_check = QCheckBox('Set the store price')
        self.price_spin = QSpinBox()
        self.price_spin.setRange(0, 99999999)
        self.label_edit = QLineEdit()
        self.label_edit.setPlaceholderText('Empty: keep the source\'s label (property note, English)')
        self.entity_combo = QComboBox()
        for key, text in ENTITY_CHOICES:
            self.entity_combo.addItem(text, key)
        self.fields_table = self._small_table(['Field', 'Value'])
        self.fields_add = QPushButton('Add field')
        self.fields_add.clicked.connect(lambda: self._add_table_row(self.fields_table, ['locked', '']))
        self.fields_remove = QPushButton('Remove')
        self.fields_remove.clicked.connect(lambda: self._remove_table_row(self.fields_table))
        price_row = QHBoxLayout()
        price_row.addWidget(self.price_check)
        price_row.addWidget(self.price_spin, 1)
        fb = QHBoxLayout()
        fb.addWidget(self.fields_add)
        fb.addWidget(self.fields_remove)
        form.addRow('Name:', self.name_edit)
        form.addRow('Copied from:', self.source_combo)
        form.addRow('', self.source_label)
        form.addRow('Price:', price_row)
        form.addRow('Label:', self.label_edit)
        form.addRow('Entity (.ee):', self.entity_combo)
        form.addRow(QLabel('Other fields of the new ammo (name or 0x hash, keeps the field\'s type):'))
        form.addRow(self.fields_table)
        form.addRow(fb)
        for sig in (self.name_edit.textChanged, self.label_edit.textChanged):
            sig.connect(self._editor_changed)
        self.source_combo.currentIndexChanged.connect(self._editor_changed)
        self.price_check.toggled.connect(self._editor_changed)
        self.price_check.toggled.connect(self.price_spin.setEnabled)
        self.price_spin.valueChanged.connect(self._editor_changed)
        self.entity_combo.currentIndexChanged.connect(self._editor_changed)
        self.fields_table.itemChanged.connect(lambda _i: self._editor_changed())
        return w

    def _weapons_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        self.same_weapons_check = QCheckBox('Same weapons as the source')
        self.weapons_list = QListWidget()
        self.force_check = QCheckBox('Allow weapons missing from the weapons category')
        v.addWidget(self.same_weapons_check)
        v.addWidget(self.weapons_list)
        v.addWidget(self.force_check)
        note = QLabel('Compatibility is declared on the ammo side only: the weapons are not modified. The i-th '
                      'weapon gets the key compatibility_i, as in the game.')
        note.setWordWrap(True)
        note.setStyleSheet('color: gray')
        v.addWidget(note)
        self.same_weapons_check.toggled.connect(self._same_weapons_toggled)
        self.weapons_list.itemChanged.connect(self._weapon_toggled)
        self.force_check.toggled.connect(self._editor_changed)
        self._weapon_order: List[str] = []
        return w

    def _stats_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        self.stats_check = QCheckBox('Add a row to equipment_stats_ui (stats shown in the store, ownership logo)')
        self.stats_template_combo = QComboBox()
        self.stats_table = QTableWidget(0, 3)
        self.stats_table.setHorizontalHeaderLabels(['Column', 'Copied value', 'New value (empty: keep)'])
        self.stats_table.verticalHeader().setVisible(False)
        self.stats_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.stats_table.horizontalHeader().setStretchLastSection(True)
        self.own_cells_check = QCheckBox('Own cells for every column (by default, unchanged columns share the '
                                         'copied row\'s cells, as the game does)')
        self.stats_note = QLabel()
        self.stats_note.setWordWrap(True)
        self.stats_note.setStyleSheet('color: gray')
        row = QHBoxLayout()
        row.addWidget(QLabel('Copy the row of:'))
        row.addWidget(self.stats_template_combo, 1)
        v.addWidget(self.stats_check)
        v.addLayout(row)
        v.addWidget(self.stats_table)
        v.addWidget(self.own_cells_check)
        v.addWidget(self.stats_note)
        self.stats_check.toggled.connect(self._editor_changed)
        self.stats_template_combo.currentIndexChanged.connect(self._stats_template_changed)
        self.stats_table.itemChanged.connect(lambda _i: self._editor_changed())
        self.own_cells_check.toggled.connect(self._editor_changed)
        return w

    def _ballistics_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        self.ballistics_entity_note = QLabel()
        self.ballistics_entity_note.setWordWrap(True)
        self.ballistics_entity_note.setStyleSheet('color: #b00020')
        self.same_classes_check = QCheckBox('Same animal classes as the source')
        self.class_checks = [QCheckBox(str(level)) for level in CLASS_LEVELS]
        classes_box = QGroupBox('Animal classes (ammunition_class)')
        cv = QVBoxLayout(classes_box)
        cv.addWidget(self.same_classes_check)
        row = QHBoxLayout()
        for cb in self.class_checks:
            row.addWidget(cb)
        row.addStretch(1)
        cv.addLayout(row)
        self.ballistics_table = QTableWidget(0, 3)
        self.ballistics_table.setHorizontalHeaderLabels(['Field', 'Copied value', 'New value (empty: keep)'])
        self.ballistics_table.verticalHeader().setVisible(False)
        self.ballistics_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.ballistics_table.horizontalHeader().setStretchLastSection(True)
        self.ballistics_note = QLabel()
        self.ballistics_note.setWordWrap(True)
        self.ballistics_note.setStyleSheet('color: gray')
        note = QLabel('Written to the ballistic tuning (.ammotunec) of the new ammo\'s own entity: the source and the '
                      'other ammunition keep theirs. Hashes take 0x... values. The store shows the classes of the '
                      'stats row: set "Class" in the Stats tab too.')
        note.setWordWrap(True)
        note.setStyleSheet('color: gray')
        v.addWidget(self.ballistics_entity_note)
        v.addWidget(classes_box)
        v.addWidget(self.ballistics_table, 1)
        v.addWidget(self.ballistics_note)
        v.addWidget(note)
        self.same_classes_check.toggled.connect(self._same_classes_toggled)
        for cb in self.class_checks:
            cb.toggled.connect(self._editor_changed)
        self.ballistics_table.itemChanged.connect(lambda _i: self._editor_changed())
        return w

    def _icon_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        self.icon_source_radio = QRadioButton('Icon of the source')
        self.icon_copy_radio = QRadioButton('Copy the icon of:')
        self.icon_image_radio = QRadioButton('Make it from an image (PNG with a transparent background, ideally 2:1):')
        self.icon_group = QButtonGroup(self)
        for b in (self.icon_source_radio, self.icon_copy_radio, self.icon_image_radio):
            self.icon_group.addButton(b)
        self.icon_source_radio.setChecked(True)
        self.icon_from_combo = QComboBox()
        self.icon_path_edit = QLineEdit()
        self.icon_path_edit.setPlaceholderText('Image file (relative paths: from the mod file\'s folder)')
        self.icon_browse = QPushButton('Browse...')
        self.icon_browse.clicked.connect(self.choose_icon_image)
        self.icon_preview = QLabel()
        self.icon_preview.setFixedSize(ICON_PREVIEW)
        self.icon_preview.setAlignment(Qt.AlignCenter)
        self.icon_preview.setWordWrap(True)
        # grey background: the transparent parts of the image show
        self.icon_preview.setStyleSheet('QLabel { border: 1px solid #999; color: gray; background-color: #d8d8d8; }')
        self.icon_info = QLabel()
        self.icon_info.setWordWrap(True)
        self.icon_info.setStyleSheet('color: gray')
        copy_row = QHBoxLayout()
        copy_row.addWidget(self.icon_copy_radio)
        copy_row.addWidget(self.icon_from_combo, 1)
        image_row = QHBoxLayout()
        image_row.addWidget(self.icon_path_edit, 1)
        image_row.addWidget(self.icon_browse)
        note = QLabel('Shown in the store and the inventory. The image is fitted to the size of the source\'s icon '
                      '(640 x 320 in the game), proportions kept, centred on a transparent background, then compressed '
                      'with its mipmaps. The source keeps its icon.')
        note.setWordWrap(True)
        note.setStyleSheet('color: gray')
        v.addWidget(self.icon_source_radio)
        v.addLayout(copy_row)
        v.addWidget(self.icon_image_radio)
        v.addLayout(image_row)
        v.addWidget(self.icon_preview, 0, Qt.AlignHCenter)
        v.addWidget(self.icon_info)
        v.addWidget(note)
        v.addStretch(1)
        self.icon_group.buttonToggled.connect(self._icon_mode_toggled)
        self.icon_from_combo.currentIndexChanged.connect(self._editor_changed)
        self.icon_path_edit.textChanged.connect(self._editor_changed)
        return w

    def _model_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        self.model_entity_note = QLabel()
        self.model_entity_note.setWordWrap(True)
        self.model_entity_note.setStyleSheet('color: #b00020')
        self.model_none_radio = QRadioButton('No model of its own (the weapons show what they showed)')
        self.model_from_radio = QRadioButton('Take the cartridge models of:')
        self.model_own_radio = QRadioButton('Own model files (.modelc, virtual paths):')
        self.model_group = QButtonGroup(self)
        for b in (self.model_none_radio, self.model_from_radio, self.model_own_radio):
            self.model_group.addButton(b)
        self.model_none_radio.setChecked(True)
        self.model_from_combo = QComboBox()
        self.model_edit = QLineEdit()
        self.model_edit.setPlaceholderText('Loaded cartridge, e.g. models/hp_ammunition/cotwed/<name>.modelc')
        self.casing_edit = QLineEdit()
        self.casing_edit.setPlaceholderText('Ejected casing (optional)')
        self.convert_check = QCheckBox('Convert the weapons that show their own cartridge (e.g. Ranger .243)')
        self.convert_check.setToolTip('Without it, a weapon with its own cartridge components keeps showing them and '
                                      'the build refuses. With it, those components are moved to the ammunition side.')
        from_row = QHBoxLayout()
        from_row.addWidget(self.model_from_radio)
        from_row.addWidget(self.model_from_combo, 1)
        form = QFormLayout()
        form.addRow('Cartridge:', self.model_edit)
        form.addRow('Casing:', self.casing_edit)
        note = QLabel('Declared in the new ammo\'s own entity, with the model, mesh and textures the game embeds '
                      'for its own ammunition. Own files come from the mod\'s folder of files below '
                      '(python cotw\\cartouche.py makes them).')
        note.setWordWrap(True)
        note.setStyleSheet('color: gray')
        tags_box = QGroupBox('Spawn tags (spawn_ammunition_defs.bin)')
        tv = QVBoxLayout(tags_box)
        self.tags_same_check = QCheckBox('Same tags as the source')
        self.tags_edit = QLineEdit()
        self.tags_edit.setPlaceholderText('ammo_cal_243, ammo_type_sp, ammunition (ASCII letters, digits and _)')
        tv.addWidget(self.tags_same_check)
        tv.addWidget(self.tags_edit)
        assets_box = QGroupBox('Own files of the mod (all entries)')
        av = QVBoxLayout(assets_box)
        self.assets_edit = QLineEdit()
        self.assets_edit.setPlaceholderText('Folder in dropzone layout (relative paths: from the mod file\'s folder)')
        self.assets_browse = QPushButton('Browse...')
        self.assets_browse.clicked.connect(self.choose_assets_folder)
        self.assets_info = QLabel()
        self.assets_info.setWordWrap(True)
        self.assets_info.setStyleSheet('color: gray')
        arow = QHBoxLayout()
        arow.addWidget(self.assets_edit, 1)
        arow.addWidget(self.assets_browse)
        av.addLayout(arow)
        av.addWidget(self.assets_info)
        v.addWidget(self.model_entity_note)
        v.addWidget(self.model_none_radio)
        v.addLayout(from_row)
        v.addWidget(self.model_own_radio)
        v.addLayout(form)
        v.addWidget(self.convert_check)
        v.addWidget(note)
        v.addWidget(tags_box)
        v.addWidget(assets_box)
        v.addStretch(1)
        self.model_group.buttonToggled.connect(self._model_mode_toggled)
        self.model_from_combo.currentIndexChanged.connect(self._editor_changed)
        self.model_edit.textChanged.connect(self._editor_changed)
        self.casing_edit.textChanged.connect(self._editor_changed)
        self.convert_check.toggled.connect(self._editor_changed)
        self.tags_same_check.toggled.connect(self._editor_changed)
        self.tags_edit.textChanged.connect(self._editor_changed)
        self.assets_edit.textChanged.connect(self._assets_changed)
        return w

    def _texts_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        self.name_texts = TextsEditor('Display name')
        self.desc_texts = TextsEditor('Description')
        note = QLabel('Written to string_ids.stringlookup under the keys <name>_name and <name>_description. The game '
                      'stores names in capitals: type them in capitals for a consistent look. Empty: the new ammo '
                      'shows the source\'s texts.')
        note.setWordWrap(True)
        note.setStyleSheet('color: gray')
        v.addWidget(self.name_texts)
        v.addWidget(self.desc_texts)
        v.addWidget(note)
        self.name_texts.changed.connect(self._editor_changed)
        self.desc_texts.changed.connect(self._editor_changed)
        return w

    # ----- catalogue -----

    def task_running(self) -> bool:
        return self._task is not None

    def _start(self, func, on_success, label: str, expected=()):
        self._task = CallTask(func, expected)
        self._task.message.connect(lambda t: self.status_label.setText('{}: {}'.format(label, t)))
        self._task.succeeded.connect(on_success)
        self._task.failed.connect(lambda reason: self._task_failed(label, reason))
        self._task.done.connect(self._task_done)
        self.status_label.setText(label + '...')
        self.busy.show()
        self._update_actions()
        self._thread = start_task(self._task, self)

    def _task_failed(self, label: str, reason: str):
        self.status_label.setText(label + ': failed')
        self.report_view.setPlainText(reason)
        self.error_dialog('{} failed.\n\n{}'.format(label, reason.strip().splitlines()[-1] if reason.strip() else ''))

    def _task_done(self):
        self._task = None
        self._thread = None
        self.busy.hide()
        self._update_actions()
        if self.catalogue is not None and self.catalogue.language != self.language:
            self.load_catalogue()   # language changed while another task was running

    def load_catalogue(self):
        project, language, kat, projet = self.project_dir, self.language, self.kat, self._projet

        def work(progress):
            vfs = projet.open_project(project)
            try:
                return kat.charger(vfs, language, progress)
            finally:
                vfs.db_conn.close()

        self._start(work, self._catalogue_loaded, 'Reading the game ammunition', (kat.ECatalogue,))

    def _catalogue_loaded(self, catalogue):
        self.catalogue = catalogue
        self.catalogue_model.set_items(catalogue.ammo)
        self.catalogue_view.resizeColumnsToContents()
        text = '{} ammunition, {} weapons ({} texts).'.format(len(catalogue.ammo), len(catalogue.weapons),
                                                             LANGUAGE_NAMES[catalogue.language])
        if catalogue.warnings:
            text += '\n' + '\n'.join(catalogue.warnings)
        self.catalogue_status.setText(text)
        self.status_label.setText('Ready.')
        self._fill_combos()
        self._fill_weapons()
        self._refresh_mod_panel()

    def _language_changed(self, _index):
        code = self.language_combo.currentData()
        if code == self.language:
            return
        self.language = code
        if self.task_running():
            return   # reloaded when the current task ends (see _task_done)
        self.load_catalogue()

    # ----- mod panel -----

    def _entries(self):
        return self.mf.mod.munitions

    def current_index(self) -> int:
        return self.entry_list.currentRow()

    def current_entry(self):
        i = self.current_index()
        return self._entries()[i] if 0 <= i < len(self._entries()) else None

    def _entry_text(self, i: int, m) -> str:
        return '{}  ·  {}'.format(m.nom, 'source price' if m.prix is None else m.prix)

    def _refresh_mod_panel(self, select: Optional[int] = None):
        self._loading = True
        try:
            self.mod_name_edit.setText(self.mf.name)
            if self.mod_notes_edit.toPlainText() != self.mf.notes:
                self.mod_notes_edit.setPlainText(self.mf.notes)
            self.assets_edit.setText(self.mf.assets or '')
            self._update_assets_info()
            row = self.current_index() if select is None else select
            self.entry_list.clear()
            for i, m in enumerate(self._entries()):
                self.entry_list.addItem(QListWidgetItem(self._entry_text(i, m)))
            self._fill_small_tables()
        finally:
            self._loading = False
        n = len(self._entries())
        if n:
            self.entry_list.setCurrentRow(min(max(row, 0), n - 1))
        else:
            self._entry_selected(-1)
        self._refresh_problems()
        self._update_actions()

    def _fill_small_tables(self):
        for table, rows in ((self.witness_table, [spec.partition('=')[::2] for spec in self.mf.mod.controle_prix]),
                            (self.changes_table, [self.cm.parse_field_spec(s, True) for s in self.mf.mod.modifier])):
            table.blockSignals(True)
            table.setRowCount(0)
            for values in rows:
                r = table.rowCount()
                table.insertRow(r)
                for c, v in enumerate(values):
                    table.setItem(r, c, QTableWidgetItem(str(v)))
            table.blockSignals(False)

    def _tables_to_mod(self):
        if self._loading:
            return
        witness, changes = [], []
        for r in range(self.witness_table.rowCount()):
            item, price = (self._cell(self.witness_table, r, c) for c in range(2))
            if item or price:
                witness.append('{}={}'.format(item, price))
        for r in range(self.changes_table.rowCount()):
            item, fld, value = (self._cell(self.changes_table, r, c) for c in range(3))
            if item or fld or value:
                changes.append('{}:{}={}'.format(item, fld, value))
        self.mf.mod.controle_prix, self.mf.mod.modifier = witness, changes
        self._set_dirty()

    @staticmethod
    def _cell(table, r, c) -> str:
        item = table.item(r, c)
        return item.text().strip() if item is not None else ''

    def _add_table_row(self, table, values):
        table.blockSignals(True)
        r = table.rowCount()
        table.insertRow(r)
        for c, v in enumerate(values):
            table.setItem(r, c, QTableWidgetItem(str(v)))
        table.blockSignals(False)
        table.setCurrentCell(r, len(values) - 1)
        table.itemChanged.emit(table.item(r, 0))

    def _remove_table_row(self, table):
        r = table.currentRow()
        if r < 0:
            return
        table.removeRow(r)
        table.itemChanged.emit(None)

    def selected_game_item(self):
        rows = self.catalogue_view.selectionModel().selectedRows() if self.catalogue_view.selectionModel() else []
        if not rows:
            return None
        return self.catalogue_proxy.data(rows[0], Qt.UserRole)

    def select_game_item(self, name: str) -> bool:
        for r in range(self.catalogue_proxy.rowCount()):
            idx = self.catalogue_proxy.index(r, 0)
            if self.catalogue_proxy.data(idx) == name:
                self.catalogue_view.selectRow(r)
                return True
        return False

    def add_witness(self):
        item = self.selected_game_item()
        self._add_table_row(self.witness_table, [item.name if item else '', 5432])

    def add_change(self):
        item = self.selected_game_item()
        self._add_table_row(self.changes_table, [item.name if item else '', 'locked', ''])

    def _mod_name_changed(self, text):
        if self._loading:
            return
        self.mf.name = text
        if self._output_is_default:
            self._set_output(os.path.join(cotw_tools.default_mods_dir(), text or 'mod'))
        self._set_dirty()

    def _mod_notes_changed(self):
        if self._loading:
            return
        self.mf.notes = self.mod_notes_edit.toPlainText()
        self._set_dirty()

    def add_from_selected(self):
        item = self.selected_game_item()
        if item is None or self.catalogue is None:
            self.error_dialog('Select an ammunition of the game first.')
            return
        taken = self.catalogue.names() | {m.nom for m in self._entries()}
        self._entries().append(new_entry(self.cm, item, taken))
        self._set_dirty()
        self._refresh_mod_panel(select=len(self._entries()) - 1)
        self.editor_tabs.setCurrentIndex(0)
        self.name_edit.setFocus()
        self.name_edit.selectAll()

    def duplicate_entry(self):
        m = self.current_entry()
        if m is None:
            return
        taken = (self.catalogue.names() if self.catalogue else set()) | {e.nom for e in self._entries()}
        dup = copy.deepcopy(m)
        dup.nom = suggest_name(m.source, taken)
        self._entries().insert(self.current_index() + 1, dup)
        self._set_dirty()
        self._refresh_mod_panel(select=self.current_index() + 1)

    def remove_entry(self):
        i = self.current_index()
        if i < 0:
            return
        del self._entries()[i]
        self._set_dirty()
        self._refresh_mod_panel(select=min(i, len(self._entries()) - 1))

    def move_entry(self, delta: int):
        i = self.current_index()
        j = i + delta
        if i < 0 or not 0 <= j < len(self._entries()):
            return
        e = self._entries()
        e[i], e[j] = e[j], e[i]
        self._set_dirty()
        self._refresh_mod_panel(select=j)

    # ----- entry editor -----

    def _fill_combos(self):
        self._loading = True
        try:
            for combo in (self.source_combo, self.stats_template_combo, self.icon_from_combo, self.model_from_combo):
                combo.clear()
            if self.catalogue is not None:
                for it in sorted(self.catalogue.ammo, key=lambda x: x.name):
                    label = '{}  ({})'.format(it.name, it.display_name) if it.display_name else it.name
                    self.source_combo.addItem(label, it.name)
                    self.model_from_combo.addItem(label, it.name)
                    if it.stats is not None:
                        self.stats_template_combo.addItem(label, it.name)
                    if it.icon:
                        self.icon_from_combo.addItem(label, it.name)
        finally:
            self._loading = False

    def _fill_weapons(self):
        self._loading = True
        try:
            self.weapons_list.clear()
            self._weapon_order = []
            if self.catalogue is not None:
                for w in self.catalogue.weapons:
                    item = QListWidgetItem('{}  ({})'.format(w.display_name, w.name) if w.display_name else w.name)
                    item.setData(Qt.UserRole, w.name)
                    item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                    item.setCheckState(Qt.Unchecked)
                    self.weapons_list.addItem(item)
        finally:
            self._loading = False

    @staticmethod
    def _combo_select(combo: QComboBox, value: Optional[str], extra_label: str = '(not in the game)'):
        """Select ``value``; a value absent from the game (entry of the mod, unknown name of a mod file) gets a
        temporary item, removed the next time."""
        for i in range(combo.count() - 1, -1, -1):
            if combo.itemData(i, Qt.UserRole + 1):
                combo.removeItem(i)
        if value is None:
            return
        i = combo.findData(value)
        if i < 0:
            combo.addItem('{}  {}'.format(value, extra_label), value)
            i = combo.count() - 1
            combo.setItemData(i, True, Qt.UserRole + 1)
        combo.setCurrentIndex(i)

    def _entry_selected(self, row: int):
        m = self.current_entry() if row >= 0 else None
        self.editor_box.setEnabled(m is not None)
        if m is None:
            self.problems_label.setText('')
            return
        self._loading = True
        try:
            self.name_edit.setText(m.nom)
            self._combo_select(self.source_combo, m.source, '(entry of this mod)')
            self._update_source_label(m)
            self.price_check.setChecked(m.prix is not None)
            self.price_spin.setEnabled(m.prix is not None)
            src = self.catalogue.find(m.source) if self.catalogue else None
            self.price_spin.setValue(m.prix if m.prix is not None else (src.price or 0 if src else 0))
            self.label_edit.setText(m.libelle or '')
            self.entity_combo.setCurrentIndex(max(0, self.entity_combo.findData(m.entite)))
            self.fields_table.setRowCount(0)
            for spec in m.champs:
                f, _, v = spec.partition('=')
                r = self.fields_table.rowCount()
                self.fields_table.insertRow(r)
                self.fields_table.setItem(r, 0, QTableWidgetItem(f.strip()))
                self.fields_table.setItem(r, 1, QTableWidgetItem(v.strip()))
            self._show_weapons(m)
            self.force_check.setChecked(m.forcer)
            self.stats_check.setChecked(m.stats_de is not None)
            self._combo_select(self.stats_template_combo, m.stats_de or m.source, '(entry of this mod)')
            self._show_stats(m)
            self.own_cells_check.setChecked(m.stats_cellules_propres)
            self._show_ballistics(m)
            self._show_icon(m)
            self._show_model(m)
            self.name_texts.set_texts(self.cmod.specs_to_texts(m.nom_affiche))
            self.desc_texts.set_texts(self.cmod.specs_to_texts(m.description))
            self._update_text_hints(m)
        finally:
            self._loading = False
        self._refresh_problems()

    def _update_source_label(self, m):
        src = self.catalogue.find(m.source) if self.catalogue else None
        if src is None:
            self.source_label.setText('')
            return
        self.source_label.setText('{} · price {} · {} · entity {}'.format(
            src.display_name or src.name, src.price, src.availability, 'yes' if src.entity else 'none'))

    def _update_text_hints(self, m):
        src = self.catalogue.find(m.source) if self.catalogue else None
        lang = LANGUAGE_NAMES[self.language]
        self.name_texts.hint.setText('Source ({}): {}'.format(lang, src.display_name) if src and src.display_name else '')
        self.desc_texts.hint.setText('Source ({}): {}'.format(lang, src.description) if src and src.description else '')

    def _show_weapons(self, m):
        same = m.armes is None
        src = self.catalogue.find(m.source) if self.catalogue else None
        checked = list(src.weapons if (same and src) else (m.armes or []))
        self._weapon_order = list(checked)
        known = {self.weapons_list.item(r).data(Qt.UserRole) for r in range(self.weapons_list.count())}
        for r in range(self.weapons_list.count() - 1, -1, -1):   # extra rows of a previous entry
            if self.weapons_list.item(r).data(Qt.UserRole + 1):
                self.weapons_list.takeItem(r)
        for name in checked:
            if name not in known:
                item = QListWidgetItem('{}  (not in the weapons category)'.format(name))
                item.setData(Qt.UserRole, name)
                item.setData(Qt.UserRole + 1, True)
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                self.weapons_list.addItem(item)
        for r in range(self.weapons_list.count()):
            item = self.weapons_list.item(r)
            item.setCheckState(Qt.Checked if item.data(Qt.UserRole) in checked else Qt.Unchecked)
        self.same_weapons_check.setChecked(same)
        self.weapons_list.setEnabled(not same)

    def _same_weapons_toggled(self, same: bool):
        self.weapons_list.setEnabled(not same)
        if self._loading:
            return
        m = self.current_entry()
        if m is not None and not same and m.armes is None:
            src = self.catalogue.find(m.source) if self.catalogue else None
            self._weapon_order = list(src.weapons if src else [])
        self._editor_changed()

    def _weapon_toggled(self, item):
        if self._loading:
            return
        name = item.data(Qt.UserRole)
        if item.checkState() == Qt.Checked and name not in self._weapon_order:
            self._weapon_order.append(name)
        elif item.checkState() != Qt.Checked and name in self._weapon_order:
            self._weapon_order.remove(name)
        self._editor_changed()

    def _template_values(self, name: Optional[str]):
        if name is None or self.catalogue is None:
            return None
        it = self.catalogue.find(name)
        if it is not None:
            return it.stats
        for m in self._entries():   # entry of the mod: values of its own template, then its overrides
            if m.nom == name and m.stats_de and m.stats_de != name:
                base = self._template_values(m.stats_de)
                if base is None:
                    return None
                base = list(base)
                base[0] = name
                for key, value in m.stats.items():
                    try:
                        base[self.xls.resolve_column(self.catalogue.stats_header, key)] = value
                    except self.xls.EXls:
                        pass
                return base
        return None

    def _show_stats(self, m):
        header = self.catalogue.stats_header if self.catalogue else []
        self._stats_keys, self._stats_unresolved = {}, {}
        new_values: Dict[int, str] = {}
        for key, value in m.stats.items():
            try:
                col = self.xls.resolve_column(header, key)
            except self.xls.EXls:
                self._stats_unresolved[key] = value
                continue
            self._stats_keys[col] = key
            new_values[col] = value
        template = self._template_values(self.stats_template_combo.currentData())
        self.stats_table.blockSignals(True)
        self.stats_table.setRowCount(0)
        for col in range(1, len(header)):
            r = self.stats_table.rowCount()
            self.stats_table.insertRow(r)
            name = header[col] if isinstance(header[col], str) else '#{} (no name)'.format(col)
            for c, text in enumerate((name, '' if template is None else str(template[col]), new_values.get(col, ''))):
                item = QTableWidgetItem(text)
                if c < 2:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                self.stats_table.setItem(r, c, item)
        self.stats_table.blockSignals(False)
        notes = []
        if self._stats_unresolved:
            notes.append('Kept from the mod file, no matching column: {}'.format(
                ', '.join('{}={}'.format(k, v) for k, v in self._stats_unresolved.items())))
        notes.append('The new row is inserted before the empty rows of the ammo sheet: the game stops reading stats '
                     'at the first empty row (test12 H).')
        self.stats_note.setText('\n'.join(notes))
        enabled = m.stats_de is not None
        for w in (self.stats_template_combo, self.stats_table, self.own_cells_check):
            w.setEnabled(enabled)

    # ----- ballistics -----

    def _source_tuning(self) -> Optional[Tuning]:
        i = self.current_index()
        return source_tuning(self.mf.mod, i, self.catalogue, self.cm) if 0 <= i < len(self._entries()) else None

    def _show_ballistics(self, m):
        tuning = self._source_tuning()
        fields = tuning.fields if tuning is not None else []
        self._ballistics_rows, self._ballistics_unresolved = [], {}
        new_values: Dict[str, str] = {}
        file_keys: Dict[str, str] = {}
        for key, value in m.balistique.items():
            c = find_field(fields, key)
            if tuning is not None and (c is None or c.chemin in new_values):
                self._ballistics_unresolved[key] = value   # problem shown; kept until it is fixed in the file
                continue
            path = c.chemin if c is not None else key
            new_values[path], file_keys[path] = value, key
        rows = [(c.chemin, show_value(c, tuning.values[c.chemin]), FIELD_KINDS.get(c.genre, c.genre)) for c in fields]
        if tuning is None:   # tuning unknown: the values of the mod file only, still editable
            rows = [(path, '', '') for path in new_values]
        self.ballistics_table.blockSignals(True)
        self.ballistics_table.setRowCount(0)
        for path, copied, kind in rows:
            r = self.ballistics_table.rowCount()
            self.ballistics_table.insertRow(r)
            for c, text in enumerate((path, copied, new_values.get(path, ''))):
                item = QTableWidgetItem(text)
                if c < 2:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                if kind:
                    item.setToolTip('{}: {}'.format(path, kind))
                self.ballistics_table.setItem(r, c, item)
            self._ballistics_rows.append((path, file_keys.get(path, path)))
        self.ballistics_table.blockSignals(False)
        notes = []
        if tuning is None:
            src = source_game_item(self.mf.mod, self.current_index(), self.catalogue)
            reason = src.ballistics_error if src is not None and src.ballistics_error else None
            notes.append('Tuning of the source unknown{}: only the values of the mod file are shown.'.format(
                ' ({})'.format(reason) if reason else ''))
        if self._ballistics_unresolved:
            notes.append('Kept from the mod file, no matching field: {}'.format(
                ', '.join('{}={}'.format(k, v) for k, v in self._ballistics_unresolved.items())))
        self.ballistics_note.setText('\n'.join(notes))
        known = tuning.classes if tuning is not None else None
        self.same_classes_check.setText('Same animal classes as the source{}'.format(
            '' if known is None else ' ({})'.format(';'.join(map(str, known)) if known else 'none')))
        same = m.classes is None
        ticked = set(known or []) if same else set(m.classes)
        for level, cb in zip(CLASS_LEVELS, self.class_checks):
            cb.setChecked(level in ticked)
        self.same_classes_check.setChecked(same)
        self._update_ballistics_enabled(m)

    def _update_ballistics_enabled(self, m):
        own = m.entite == self.cm.ENTITE_PROPRE
        self.ballistics_entity_note.setVisible(not own)
        self.ballistics_entity_note.setText('' if own else 'Ballistics need "Own entity" (General tab): with the '
                                                          'source\'s entity, the weapon loads the source\'s tuning.')
        self.same_classes_check.setEnabled(own)
        self.ballistics_table.setEnabled(own)
        same = self.same_classes_check.isChecked()
        for cb in self.class_checks:
            cb.setEnabled(own and not same)

    def _same_classes_toggled(self, same: bool):
        own = self.current_entry() is not None and self.current_entry().entite == self.cm.ENTITE_PROPRE
        for cb in self.class_checks:
            cb.setEnabled(own and not same)
        if same and not self._loading:   # back to the source's classes: show them
            tuning = self._source_tuning()
            self._loading = True
            try:
                for level, cb in zip(CLASS_LEVELS, self.class_checks):
                    cb.setChecked(tuning is not None and level in tuning.classes)
            finally:
                self._loading = False
        self._editor_changed()

    def _ballistics_to_entry(self, m):
        values = dict(self._ballistics_unresolved)
        for r, (path, key) in enumerate(self._ballistics_rows):
            value = self._cell(self.ballistics_table, r, 2)
            if value:
                values[key] = value
        m.balistique = values
        if self.same_classes_check.isChecked():
            m.classes = None
        else:
            ticked = [level for level, cb in zip(CLASS_LEVELS, self.class_checks) if cb.isChecked()]
            # same set as before: order of the mod file kept
            m.classes = list(m.classes) if m.classes is not None and sorted(set(m.classes)) == ticked else ticked

    # ----- icon -----

    def _show_icon(self, m):
        if m.icone:
            self.icon_image_radio.setChecked(True)
        elif m.icone_de:
            self.icon_copy_radio.setChecked(True)
        else:
            self.icon_source_radio.setChecked(True)
        shown = m.icone_de or (m.source if _game_ammo(self.catalogue, m.source) else None)
        self._combo_select(self.icon_from_combo, shown, '(not a game ammo)')
        self.icon_path_edit.setText(m.icone or '')
        self._update_icon_view(m)

    def _update_icon_view(self, m):
        copy_mode, image_mode = self.icon_copy_radio.isChecked(), self.icon_image_radio.isChecked()
        self.icon_from_combo.setEnabled(copy_mode)
        self.icon_path_edit.setEnabled(image_mode)
        self.icon_browse.setEnabled(image_mode)
        src = source_game_item(self.mf.mod, self.current_index(), self.catalogue)
        info = []
        self.icon_preview.setPixmap(QPixmap())
        if m.icone:
            image = icon_file(m.icone, self._mod_folder())
            pixmap = self._image_preview(image) if image and os.path.isfile(image) else QPixmap()
            if not pixmap.isNull():
                self.icon_preview.setPixmap(pixmap.scaled(ICON_PREVIEW, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                info.append('Image: {} ({} x {})'.format(image, pixmap.width(), pixmap.height()))
            elif image and os.path.isfile(image):
                self.icon_preview.setText('No preview for this file')
                info.append('Image: {}'.format(image))
            else:
                self.icon_preview.setText('Image not found' if image else 'Save the mod first (relative path)')
        elif image_mode:
            self.icon_preview.setText('No image chosen: the source\'s icon is kept')
        elif m.icone_de:
            self.icon_preview.setText('Texture of {}\ncopied as it is'.format(m.icone_de))
        else:
            self.icon_preview.setText('Icon of the source')
            if src is not None and src.icon:
                info.append('display_icon: {}'.format(src.icon))
        if (m.icone or m.icone_de) and src is not None and src.icon and m.nom:
            try:
                info.append('Written to {} (display_icon of the new ammo).'.format(self.cm.new_icon_path(src.icon, m.nom)))
            except self.cm.EClone:
                pass
        self.icon_info.setText('\n'.join(info))

    def _image_preview(self, image: str) -> QPixmap:
        """Image read once per file version (the view is refreshed at every change of the editor)."""
        key = (image, os.path.getmtime(image))
        if self._preview_key != key:
            self._preview_key, self._preview_pixmap = key, QPixmap(image)
        return self._preview_pixmap

    def _icon_mode_toggled(self, button, checked: bool):
        if not checked:
            return
        if button is self.icon_copy_radio and not self._loading and self.icon_from_combo.currentIndex() < 0:
            self.icon_from_combo.setCurrentIndex(0)
        self._editor_changed()

    def choose_icon_image(self):
        path = self.ask_icon_path()
        if not path:
            return
        self.icon_image_radio.setChecked(True)
        self.icon_path_edit.setText(icon_path_for_mod(path, self._mod_folder()))
        self._editor_changed()

    def _icon_to_entry(self, m):
        if self.icon_image_radio.isChecked():
            m.icone, m.icone_de = self.icon_path_edit.text().strip() or None, None
        elif self.icon_copy_radio.isChecked():
            m.icone, m.icone_de = None, self.icon_from_combo.currentData() or None
        else:
            m.icone = m.icone_de = None

    # ----- cartridge model, tags, own files -----

    def _show_model(self, m):
        if m.modele_de:
            self.model_from_radio.setChecked(True)
        elif m.modele or m.modele_douille:
            self.model_own_radio.setChecked(True)
        else:
            self.model_none_radio.setChecked(True)
        self._combo_select(self.model_from_combo, m.modele_de, '(not a game ammo)')
        self.model_edit.setText(m.modele or '')
        self.casing_edit.setText(m.modele_douille or '')
        self.convert_check.setChecked(m.basculer_armes)
        self.tags_same_check.setChecked(m.etiquettes is None)
        self.tags_edit.setText(', '.join(m.etiquettes or []))
        self._update_model_enabled(m)

    def _update_model_enabled(self, m):
        own_entity = m.entite == self.cm.ENTITE_PROPRE
        declares = bool(m.modele_de or m.modele or m.modele_douille)
        from_mode, own_mode = self.model_from_radio.isChecked(), self.model_own_radio.isChecked()
        self.model_entity_note.setVisible(declares and not own_entity)
        self.model_entity_note.setText('' if own_entity or not declares else 'A model needs "Own entity" (General '
                                       'tab): it is declared in the new ammo\'s own entity.')
        self.model_from_combo.setEnabled(from_mode)
        self.model_edit.setEnabled(own_mode)
        self.casing_edit.setEnabled(own_mode)
        self.convert_check.setEnabled(from_mode or own_mode)
        self.tags_edit.setEnabled(not self.tags_same_check.isChecked())

    def _model_mode_toggled(self, button, checked: bool):
        if not checked or self._loading:
            return
        if button is self.model_from_radio and self.model_from_combo.currentIndex() < 0 and self.model_from_combo.count():
            self.model_from_combo.setCurrentIndex(0)
        self._editor_changed()

    def _model_to_entry(self, m):
        if self.model_from_radio.isChecked():
            m.modele_de, m.modele, m.modele_douille = self.model_from_combo.currentData() or None, None, None
        elif self.model_own_radio.isChecked():
            m.modele_de = None
            m.modele = self.model_edit.text().strip() or None
            m.modele_douille = self.casing_edit.text().strip() or None
        else:
            m.modele_de = m.modele = m.modele_douille = None
        m.basculer_armes = self.convert_check.isChecked() and bool(m.modele_de or m.modele or m.modele_douille)
        if self.tags_same_check.isChecked():
            m.etiquettes = None
        else:
            m.etiquettes = [t.strip() for t in self.tags_edit.text().split(',') if t.strip()]

    def choose_assets_folder(self):
        start = self.mf.assets or self._mod_folder() or ''
        path = QFileDialog.getExistingDirectory(self, 'Folder of the mod\'s own files (dropzone layout)', start)
        if path:
            self.assets_edit.setText(path)

    def _assets_changed(self, text: str):
        if self._loading:
            return
        self.mf.assets = text.strip() or None
        self._update_assets_info()
        self._set_dirty()

    def _update_assets_info(self):
        text = self.mf.assets
        if not text:
            self.assets_info.setText('No folder: the mod writes only the files it generates.')
            return
        folder = Path(text).expanduser()
        if not folder.is_absolute():
            base = self._mod_folder()
            folder = Path(base) / folder if base else None
        if folder is None:
            self.assets_info.setText('Relative path and the mod was never saved: save it, or choose the folder again.')
        elif not folder.is_dir():
            self.assets_info.setText('Folder not found: {}'.format(folder))
        else:
            n = sum(len(files) for _r, _d, files in os.walk(folder))
            self.assets_info.setText('{} file{} in {}'.format(n, '' if n == 1 else 's', folder))

    def _stats_template_changed(self, _index):
        if self._loading:
            return
        m = self.current_entry()
        if m is not None:
            self._editor_to_entry(m)
            self._loading = True
            try:
                self._show_stats(m)
            finally:
                self._loading = False
        self._editor_changed()

    def _editor_to_entry(self, m):
        m.nom = self.name_edit.text().strip()
        m.source = self.source_combo.currentData() or m.source
        m.prix = self.price_spin.value() if self.price_check.isChecked() else None
        m.libelle = self.label_edit.text() or None
        m.entite = self.entity_combo.currentData()
        m.champs = ['{}={}'.format(self._cell(self.fields_table, r, 0), self._cell(self.fields_table, r, 1))
                    for r in range(self.fields_table.rowCount()) if self._cell(self.fields_table, r, 0)]
        m.armes = None if self.same_weapons_check.isChecked() else list(self._weapon_order)
        m.forcer = self.force_check.isChecked()
        if self.stats_check.isChecked():
            m.stats_de = self.stats_template_combo.currentData() or m.source
            header = self.catalogue.stats_header if self.catalogue else []
            stats = dict(self._stats_unresolved)
            for r in range(self.stats_table.rowCount()):
                col = r + 1
                value = self._cell(self.stats_table, r, 2)
                if not value:
                    continue
                key = self._stats_keys.get(col) or (header[col] if isinstance(header[col], str) else str(col))
                stats[key] = value
            m.stats = stats
            m.stats_cellules_propres = self.own_cells_check.isChecked()
        else:
            m.stats_de, m.stats, m.stats_cellules_propres = None, {}, False
        self._ballistics_to_entry(m)
        self._icon_to_entry(m)
        self._model_to_entry(m)
        m.nom_affiche = self.cmod.texts_to_specs(self.name_texts.texts())
        m.description = self.cmod.texts_to_specs(self.desc_texts.texts())

    def _editor_changed(self, *_args):
        if self._loading:
            return
        m = self.current_entry()
        if m is None:
            return
        old_source = m.source
        self._editor_to_entry(m)
        if m.source != old_source:
            self._update_source_label(m)
            self._update_text_hints(m)
            self._loading = True
            try:
                if m.armes is None:
                    self._show_weapons(m)
                self._show_ballistics(m)   # copied values and classes of the new source
            finally:
                self._loading = False
        for w in (self.stats_template_combo, self.stats_table, self.own_cells_check):
            w.setEnabled(m.stats_de is not None)
        self._update_ballistics_enabled(m)
        self._update_icon_view(m)
        self._update_model_enabled(m)
        item = self.entry_list.item(self.current_index())
        if item is not None:
            item.setText(self._entry_text(self.current_index(), m))
        self._set_dirty()
        self._refresh_problems()

    def _refresh_problems(self):
        problems = mod_problems(self.mf.mod, self.catalogue, self.cm, self.sl, self._mod_folder())
        for i in range(self.entry_list.count()):
            item = self.entry_list.item(i)
            item.setForeground(QBrush(QColor('#b00020')) if i in problems else QBrush())
            item.setToolTip('\n'.join(['Copy of {}'.format(self._entries()[i].source)] + problems.get(i, [])))
        self.problems_label.setText('\n'.join(problems.get(self.current_index(), [])))
        self._problems = problems
        self._update_actions()

    # ----- file -----

    def _set_dirty(self, dirty: bool = True):
        if self._loading:
            return
        self.dirty = dirty
        self._update_title()

    def _update_title(self):
        name = self.mf.name or 'new mod'
        file = os.path.basename(self.mod_path) if self.mod_path else 'not saved'
        self.setWindowTitle('{} — {}{} ({}) — {}'.format(WINDOW_TITLE, name, ' *' if self.dirty else '', file,
                                                                   self.project_dir))

    def _confirm_discard(self) -> bool:
        if not self.dirty:
            return True
        choice = self.ask_save_changes()
        if choice == 'save':
            return self.mod_save()
        return choice == 'discard'

    def mod_new(self):
        if not self._confirm_discard():
            return
        self.mf = self.cmod.ModFile(self.cm.Mod([]), name='new_mod')
        self.mod_path = None
        self._output_is_default = True
        self._set_output(os.path.join(cotw_tools.default_mods_dir(), self.mf.name))
        self.dirty = False
        self._refresh_mod_panel(select=-1)
        self._update_title()

    def mod_open(self, path: Optional[str] = None):
        if not self._confirm_discard():
            return False
        path = path if isinstance(path, str) else self.ask_open_path()
        if not path:
            return False
        try:
            mf = self.cmod.load(path)
        except self.cmod.EMod as e:
            self.error_dialog(str(e))
            return False
        self.mf, self.mod_path, self.dirty = mf, path, False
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

    def _write(self, path: str) -> bool:
        folder = os.path.dirname(os.path.abspath(path))
        saved = copy.deepcopy(self.mf)   # image paths follow the new folder only once the file is written
        rebase_icon_paths(saved.mod, self._mod_folder(), folder)
        saved.dossier = Path(folder)
        try:
            os.makedirs(folder, exist_ok=True)
            self.cmod.save(saved, path)
        except OSError as e:
            self.error_dialog('Could not save {}:\n{}'.format(path, e))
            return False
        for m, s in zip(self.mf.mod.munitions, saved.mod.munitions):
            m.icone = s.icone
        self.mf.dossier = saved.dossier
        self.mod_path = path
        self.dirty = False
        self._update_title()
        self.status_label.setText('Saved: {}'.format(path))
        m = self.current_entry()
        if m is not None:
            self._loading = True
            try:
                self.icon_path_edit.setText(m.icone or '')
                self._update_icon_view(m)
            finally:
                self._loading = False
        self._refresh_problems()
        return True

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

    def _update_actions(self):
        busy = self.task_running()
        has_entries = bool(self._entries())
        problems = getattr(self, '_problems', {})
        self.build_button.setEnabled(not busy and self.catalogue is not None and has_entries and not problems)
        self.build_button.setToolTip('Fix the entries shown in red first' if problems else
                                     'Rebuild the dropzone of the mod from the game\'s original files')
        for w in (self.add_button, self.language_combo, self.action_open, self.action_new):
            w.setEnabled(not busy)
        self.add_button.setEnabled(not busy and self.catalogue is not None)
        for w in (self.duplicate_button, self.remove_button, self.up_button, self.down_button):
            w.setEnabled(not busy and self.current_entry() is not None)

    def build(self):
        if self.task_running():
            return
        problems = mod_problems(self.mf.mod, self.catalogue, self.cm, self.sl, self._mod_folder())
        if problems:
            self.error_dialog('Some entries have problems (shown in red):\n\n' + '\n'.join(
                '{}: {}'.format(self._entries()[i].nom, ' '.join(p)) for i, p in problems.items()))
            return
        output = self.output_edit.text().strip()
        if not output:
            self.error_dialog('Choose an output folder.')
            return
        mod_dict = self.cmod.to_dict(self.mf)   # the worker gets its own copy: editing can go on during the build
        project, overwrite, cmod, projet = self.project_dir, self.overwrite_check.isChecked(), self.cmod, self._projet
        # relative icon paths ("icon") are relative to the mod file
        folder = os.path.dirname(os.path.abspath(self.mod_path)) if self.mod_path else None

        def work(progress):
            mf = cmod.from_dict(mod_dict, folder)
            vfs = projet.open_project(project)
            try:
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

