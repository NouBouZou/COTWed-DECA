"""
Weapon Workshop: add new weapons to theHunter: Call of the Wild without overwriting anything.

The workshop edits the weapons of a mod file (.cotwmod.json, see cotw/construire_mod.py); the ammunition of the same
file is edited in the Ammo Workshop. An entry is either:
  * a copy of a game weapon, described in the mod file (cotw/cloner_arme.py): name, price, firing tuning, store
    stats, texts, icon, shot sound, rate of fire, ammunition and sights that fit it;
  * a custom weapon: its own 3D model (glTF exported from Blender, or .npz) on a game weapon, described by a sheet
    file (cotw/arme_maison.py) that the workshop writes next to the mod. Its animations and player gestures are
    edited in the Animations tab (deca_gui/animations_editor.py).
"Build" rebuilds the whole mod from the game's original files, like the command line.
"""
import copy
import dataclasses
import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import Qt, QAbstractTableModel, QModelIndex, QSortFilterProxyModel
from PySide6.QtGui import QBrush, QColor, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QHeaderView,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QRadioButton, QSpinBox, QSplitter,
    QTableView, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from . import animations_editor, cotw_tools, weapon_check
from .ammo_workshop import NAME_RE, find_field, icon_file, show_value, suggest_name
from .mod_window import IMAGE_FILTER, ModWindow, TextsEditor, small_table

WINDOW_TITLE = 'Weapon Workshop'
MODEL_FILTER = '3D model (*.glb *.gltf *.npz);;All files (*)'
SHEET_FILTER = 'Weapon sheet (*.json);;All files (*)'
GLTF = ('.glb', '.gltf')
RATE_RANGE = (0.25, 4.0)
ICON_PREVIEW = (320, 160)


def _cell(table, r, c) -> str:
    item = table.item(r, c)
    return item.text().strip() if item else ''


def _ascii_name(text: str, default: str = 'weapon') -> str:
    return re.sub(r'[^a-z0-9_]+', '_', text.lower()).strip('_') or default


def relative_to(path: str, folder: Optional[str]) -> str:
    """``path`` as written in a file of ``folder``: relative when it is inside it, with / separators."""
    if folder:
        try:
            return Path(path).resolve().relative_to(Path(folder).resolve()).as_posix()
        except ValueError:
            pass
    return str(path)


class Sheet:
    """A custom weapon's sheet file: its JSON, and its "arme" section as the object the editor changes."""

    def __init__(self, path: str, raw: dict, arme, error: str = ''):
        self.path, self.raw, self.arme, self.error = path, raw, arme, error
        self.dirty = False

    @property
    def folder(self) -> str:
        return os.path.dirname(self.path)

    @classmethod
    def read(cls, path: str, CA, AM) -> 'Sheet':
        try:
            raw = json.loads(Path(path).read_text(encoding='utf-8'))
            AM.lire_fiche(Path(path))                    # same checks as the build
            values = dict(raw['arme'])
            if raw.get('icone'):
                values['icone'] = raw['icone']
            return cls(path, raw, CA.Arme(**values))
        except (OSError, ValueError, KeyError, TypeError, AM.EArmeMaison) as e:
            return cls(path, {}, None, 'sheet unreadable: {}'.format(e))

    def to_json(self) -> dict:
        """The JSON with the edited "arme" (only what differs from the defaults) and icon."""
        raw = copy.deepcopy(self.raw)
        values = {}
        for f in dataclasses.fields(self.arme):
            v = getattr(self.arme, f.name)
            default = f.default_factory() if f.default_factory is not dataclasses.MISSING else f.default
            if f.name in ('source', 'nom') or v != default:
                values[f.name] = v
        icon = values.pop('icone', None)
        raw['arme'] = values
        if icon:
            raw['icone'] = icon
        else:
            raw.pop('icone', None)
        return raw

    def write(self):
        Path(self.path).write_text(json.dumps(self.to_json(), indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        self.raw = self.to_json()
        self.dirty = False


class WeaponTableModel(QAbstractTableModel):
    COLUMNS = ['Display name', 'Name', 'Price', 'Availability', 'Stats row']
    NAME_COLUMN = 1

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
            return (it.display_name or '', it.name, '' if it.price is None else it.price, it.availability,
                    'none' if it.stats is None else 'yes')[col]
        if role == Qt.ToolTipRole:
            return '{}\n{}'.format(it.display_name or it.name, it.description or '')
        if role == Qt.TextAlignmentRole and col == 2:
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None


class WeaponWorkshop(ModWindow):
    """Sub-tab of the Rebuilder tab of the main window (Tools > Weapon Workshop goes there), bound to one project."""
    WINDOW_TITLE = WINDOW_TITLE
    READING = 'Reading the game weapons'

    def __init__(self, project_dir: str, parent=None):
        super().__init__(project_dir, parent)
        import arme_maison
        import cloner_arme
        import corps_arme
        import gestes_arme
        import importer_gltf
        import joueur_arme
        self.am, self.ca, self.ig = arme_maison, cloner_arme, importer_gltf
        self.co, self.ga, self.ja = corps_arme, gestes_arme, joueur_arme
        self._sheets: Dict[str, Sheet] = {}
        self._problems: Dict[int, List[str]] = {}
        self._tuning_rows: List[tuple] = []          # row -> (field path, key used in the mod file)
        self._tuning_unresolved: Dict[str, str] = {}
        self._stats_keys: Dict[int, str] = {}
        self._stats_columns: List[int] = []          # row -> column of the weapons sheet
        self._stats_unresolved: Dict[str, str] = {}
        self._build_ui()
        self._start_up()

    # ----- dialogs (replaced by the tests) -----

    def ask_model_path(self) -> Optional[str]:
        path, _ = QFileDialog.getOpenFileName(self, '3D model of the weapon', self._mods_dir(), MODEL_FILTER)
        return path or None

    def ask_sheet_path(self) -> Optional[str]:
        path, _ = QFileDialog.getOpenFileName(self, 'Weapon sheet', self._mods_dir(), SHEET_FILTER)
        return path or None

    def ask_folder(self, title: str) -> Optional[str]:
        return QFileDialog.getExistingDirectory(self, title, self._mods_dir()) or None

    def ask_icon_path(self) -> Optional[str]:
        path, _ = QFileDialog.getOpenFileName(self, 'Icon image', self._mods_dir(), IMAGE_FILTER)
        return path or None

    # ----- layout -----

    def _build_ui(self):
        self.resize(1500, 900)
        self._build_toolbar()

        # left: game weapons
        self.catalogue_model = WeaponTableModel(self)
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
        self.catalogue_view.doubleClicked.connect(lambda _i: self.add_copy())
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText('Filter (name, display name...)')
        self.filter_edit.textChanged.connect(self.catalogue_proxy.setFilterFixedString)
        self.copy_button = QPushButton('Copy into the mod  →')
        self.copy_button.setToolTip('New weapon copied from the selected one (double-click does the same)')
        self.copy_button.clicked.connect(self.add_copy)
        self.custom_button = QPushButton('Custom weapon from a 3D model...')
        self.custom_button.setToolTip('Your own model (glTF from Blender) on the skeleton, animations and sounds of '
                                      'the selected weapon')
        self.custom_button.clicked.connect(self.add_custom)
        self.sheet_button = QPushButton('Add a weapon sheet...')
        self.sheet_button.setToolTip('A custom weapon already described by a sheet file (arme_maison.py)')
        self.sheet_button.clicked.connect(self.add_sheet)
        self.catalogue_status = QLabel('Loading the game weapons...')
        self.catalogue_status.setWordWrap(True)
        left = QGroupBox('Game weapons (original files)')
        lv = QVBoxLayout(left)
        lv.addWidget(self.filter_edit)
        lv.addWidget(self.catalogue_view)
        lv.addWidget(self.catalogue_status)
        for b in (self.copy_button, self.custom_button, self.sheet_button):
            lv.addWidget(b)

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
        self.ammo_note = QLabel()
        self.ammo_note.setWordWrap(True)
        self.ammo_note.setStyleSheet('color: gray')
        middle = QGroupBox('Mod')
        mv = QVBoxLayout(middle)
        mf = QFormLayout()
        mf.addRow('Name:', self.mod_name_edit)
        mf.addRow('Notes:', self.mod_notes_edit)
        mv.addLayout(mf)
        mv.addWidget(QLabel('New weapons (added in this order):'))
        mv.addWidget(self.entry_list, 1)
        mv.addWidget(self.ammo_note)
        mv.addLayout(buttons)

        # right: entry editor
        self.editor_tabs = QTabWidget()
        self.editor_tabs.addTab(self._general_tab(), 'General')
        self.editor_tabs.addTab(self._items_tab(), 'Ammo and sights')
        self.editor_tabs.addTab(self._tuning_tab(), 'Tuning')
        self.editor_tabs.addTab(self._stats_tab(), 'Stats')
        self.editor_tabs.addTab(self._icon_tab(), 'Icon')
        self.editor_tabs.addTab(self._model_tab(), '3D model')
        self.animations_editor = animations_editor.SheetAnimationsEditor()
        self.animations_editor.changed.connect(self._animations_changed)
        self.editor_tabs.addTab(self.animations_editor, 'Animations')
        self.editor_tabs.addTab(self._texts_tab(), 'Texts')
        self.problems_label = QLabel()
        self.problems_label.setWordWrap(True)
        self.problems_label.setStyleSheet('color: #b00020')
        right = QGroupBox('Selected new weapon')
        rv = QVBoxLayout(right)
        rv.addWidget(self.editor_tabs)
        rv.addWidget(self.problems_label)
        self.editor_box = right

        top = QSplitter(Qt.Horizontal)
        top.addWidget(left)
        top.addWidget(middle)
        top.addWidget(right)
        top.setSizes([480, 340, 680])
        bottom = self._build_bottom()
        main = QSplitter(Qt.Vertical)
        main.addWidget(top)
        main.addWidget(bottom)
        main.setSizes([620, 260])
        self.setCentralWidget(main)

    def _general_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        self.name_edit = QLineEdit()
        self.name_edit.setToolTip('Internal name: ASCII letters, digits and _ ; becomes the hash of the new weapon')
        self.source_combo = QComboBox()
        self.source_label = QLabel()
        self.source_label.setStyleSheet('color: gray')
        self.source_label.setWordWrap(True)
        self.price_check = QCheckBox('Set the store price')
        self.price_spin = QSpinBox()
        self.price_spin.setRange(0, 99999999)
        self.label_edit = QLineEdit()
        self.label_edit.setPlaceholderText('Empty: keep the source\'s label (property note, English)')
        self.sound_combo = QComboBox()
        self.rate_check = QCheckBox('Own rate of fire, times the source\'s')
        self.rate_spin = QDoubleSpinBox()
        self.rate_spin.setDecimals(4)                  # an edit elsewhere must not round the value of a sheet
        self.rate_spin.setRange(*RATE_RANGE)
        self.rate_spin.setSingleStep(0.05)
        self.rate_spin.setValue(1.0)
        self.rate_spin.setToolTip('Speed of the gesture between two shots; weapons without one refuse it')
        self.rail_check = QCheckBox('Copy the scope rail')
        self.sights_check = QCheckBox('Fit the source\'s scopes on it')
        self.shop_check = QCheckBox('Stats row in the store')
        price = QHBoxLayout()
        price.addWidget(self.price_check)
        price.addWidget(self.price_spin)
        rate = QHBoxLayout()
        rate.addWidget(self.rate_check)
        rate.addWidget(self.rate_spin)
        form.addRow('Internal name:', self.name_edit)
        form.addRow('Copied from:', self.source_combo)
        form.addRow('', self.source_label)
        form.addRow('Price:', price)
        form.addRow('Label:', self.label_edit)
        form.addRow('Shot sound:', self.sound_combo)
        form.addRow('Rate of fire:', rate)
        for box in (self.rail_check, self.sights_check, self.shop_check):
            form.addRow('', box)
        self.name_edit.textChanged.connect(self._editor_changed)
        self.label_edit.textChanged.connect(self._editor_changed)
        self.source_combo.currentIndexChanged.connect(self._editor_changed)
        self.sound_combo.currentIndexChanged.connect(self._editor_changed)
        self.price_spin.valueChanged.connect(self._editor_changed)
        self.rate_spin.valueChanged.connect(self._editor_changed)
        self.price_check.toggled.connect(self.price_spin.setEnabled)
        self.rate_check.toggled.connect(self.rate_spin.setEnabled)
        for box in (self.price_check, self.rate_check, self.rail_check, self.sights_check, self.shop_check):
            box.toggled.connect(self._editor_changed)
        return w

    def _items_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        note = QLabel('Items of the game that list the source weapon (ammunition, sights...). Untick those that '
                      'should not fit the new weapon. You can also take the ammunition or the sights of other '
                      'weapons.')
        note.setWordWrap(True)
        self.items_list = QListWidget()
        self.items_list.itemChanged.connect(self._item_toggled)
        v.addWidget(note)
        v.addWidget(self.items_list)
        lend = QHBoxLayout()
        self.lender_combo = QComboBox()
        self.add_ammo_button = QPushButton('Add its ammunition')
        self.add_sights_button = QPushButton('Add its sights')
        self.add_sights_button.setToolTip('Placed as on that weapon: check their position in game. Fixed iron sights '
                                          'are never taken.')
        self.drop_lent_button = QPushButton('Remove the added ones')
        self.add_ammo_button.clicked.connect(lambda: self._lend('munitions_de'))
        self.add_sights_button.clicked.connect(lambda: self._lend('lunettes_de'))
        self.drop_lent_button.clicked.connect(self._drop_lent)
        lend.addWidget(self.lender_combo, 1)
        for button in (self.add_ammo_button, self.add_sights_button, self.drop_lent_button):
            lend.addWidget(button)
        form = QFormLayout()
        self.zeroing_combo = QComboBox()
        self.zeroing_combo.setToolTip('Sight-in distances: take those of the weapon whose ammunition you added')
        self.cartridge_combo = QComboBox()
        self.cartridge_combo.setToolTip('Cartridge and casing seen on reload; only for a source that shows them')
        form.addRow('Another weapon:', lend)
        form.addRow('Zeroing distances of:', self.zeroing_combo)
        form.addRow('Cartridge models of:', self.cartridge_combo)
        for combo in (self.zeroing_combo, self.cartridge_combo):
            combo.currentIndexChanged.connect(self._editor_changed)
        v.addLayout(form)
        return w

    def _tuning_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        self.tuning_note = QLabel()
        self.tuning_note.setWordWrap(True)
        self.tuning_table = small_table(['Field (.wtunec)', 'Source', 'New value'])
        header = self.tuning_table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.resizeSection(2, 110)
        self.tuning_table.setTextElideMode(Qt.ElideLeft)       # the end of a field name says what it is
        self.tuning_table.itemChanged.connect(self._editor_changed)
        v.addWidget(self.tuning_note)
        v.addWidget(self.tuning_table)
        return w

    def _stats_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        self.stats_note = QLabel('Values shown in the store (they do not change how the weapon shoots: see Tuning).')
        self.stats_note.setWordWrap(True)
        self.own_cells_check = QCheckBox('Own value cells (do not share them with other weapons)')
        self.own_cells_check.toggled.connect(self._editor_changed)
        self.stats_table = small_table(['Column', 'Source', 'New value'])
        self.stats_table.itemChanged.connect(self._editor_changed)
        v.addWidget(self.stats_note)
        v.addWidget(self.stats_table)
        v.addWidget(self.own_cells_check)
        return w

    def _icon_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        self.icon_source_radio = QRadioButton('Icon of the source')
        self.icon_copy_radio = QRadioButton('Copy the icon of:')
        self.icon_image_radio = QRadioButton('Own image:')
        self.icon_from_combo = QComboBox()
        self.icon_path_edit = QLineEdit()
        self.icon_browse = QPushButton('Browse...')
        self.icon_browse.clicked.connect(self.choose_icon_image)
        self.icon_preview = QLabel()
        self.icon_preview.setMinimumSize(*ICON_PREVIEW)
        v.addWidget(self.icon_source_radio)
        row = QHBoxLayout()
        row.addWidget(self.icon_copy_radio)
        row.addWidget(self.icon_from_combo, 1)
        v.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(self.icon_image_radio)
        row.addWidget(self.icon_path_edit, 1)
        row.addWidget(self.icon_browse)
        v.addLayout(row)
        v.addWidget(self.icon_preview)
        v.addStretch(1)
        for b in (self.icon_source_radio, self.icon_copy_radio, self.icon_image_radio):
            b.toggled.connect(self._editor_changed)
        self.icon_from_combo.currentIndexChanged.connect(self._editor_changed)
        self.icon_path_edit.textChanged.connect(self._editor_changed)
        return w

    def _model_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        self.model_note = QLabel()
        self.model_note.setWordWrap(True)
        v.addWidget(self.model_note)
        self.model_form = QWidget()
        form = QFormLayout(self.model_form)
        form.setContentsMargins(0, 0, 0, 0)

        def with_button(edit, text, slot):
            row = QHBoxLayout()
            row.addWidget(edit, 1)
            button = QPushButton(text)
            button.clicked.connect(slot)
            row.addWidget(button)
            return row

        self.model_edit = QLineEdit()
        self.textures_edit = QLineEdit()
        self.textures_edit.setPlaceholderText('Optional with a glTF model: its images win over the model\'s')
        self.body_edit = QLineEdit()
        self.body_edit.setToolTip('Folder of the new body in the game files: models/hp_weapons/cotwed/<name>')
        self.prefix_edit = QLineEdit()
        self.prefix_edit.setToolTip('Prefix of the texture files: <prefix>_<material>_dif.png...')
        self.muzzle_z_edit = QLineEdit()
        self.muzzle_y_edit = QLineEdit()
        self.muzzle_z_edit.setPlaceholderText('Empty: the model\'s "muzzle" object, else the source\'s')
        self.muzzle_y_edit.setPlaceholderText('Empty: the model\'s "muzzle" object, else the source\'s')
        form.addRow('3D model:', with_button(self.model_edit, 'Browse...', self.choose_model))
        form.addRow('Textures folder:', with_button(self.textures_edit, 'Browse...', self.choose_textures))
        form.addRow('Body name:', self.body_edit)
        form.addRow('Texture prefix:', self.prefix_edit)
        form.addRow('Muzzle z (m):', self.muzzle_z_edit)
        form.addRow('Muzzle y (m):', self.muzzle_y_edit)
        self.check_button = QPushButton('Check the model')
        self.check_button.setToolTip('Reads the model and compares it with the source weapon (materials, bones, size, '
                                     'textures). Build does it too.')
        self.check_button.clicked.connect(self.check_model)
        form.addRow('', self.check_button)
        for edit in (self.model_edit, self.textures_edit, self.body_edit, self.prefix_edit, self.muzzle_z_edit,
                     self.muzzle_y_edit):
            edit.textChanged.connect(self._editor_changed)
        v.addWidget(self.model_form)
        v.addStretch(1)
        return w

    def _texts_tab(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        self.name_texts = TextsEditor('Display name')
        self.desc_texts = TextsEditor('Description')
        for t in (self.name_texts, self.desc_texts):
            t.changed.connect(self._editor_changed)
            h.addWidget(t)
        return w

    # ----- catalogue -----

    def _read_catalogue(self, vfs, language: str, progress):
        catalogue = self.kat.charger(vfs, language, progress)
        return self.kat.charger_armes(vfs, catalogue, progress)

    def _catalogue_loaded(self, catalogue):
        self.catalogue = catalogue
        self.catalogue_model.set_items(catalogue.weapons)
        self.catalogue_view.resizeColumnsToContents()
        text = '{} weapons ({} texts).'.format(len(catalogue.weapons), catalogue.language)
        if catalogue.warnings:
            text += '\n' + '\n'.join(catalogue.warnings)
        self.catalogue_status.setText(text)
        self.status_label.setText('Ready.')
        self._fill_combos()
        self._refresh_mod_panel()

    def _fill_combos(self):
        self._loading = True
        try:
            for combo in (self.source_combo, self.sound_combo, self.icon_from_combo, self.lender_combo,
                          self.zeroing_combo, self.cartridge_combo):
                combo.clear()
            for combo in (self.sound_combo, self.zeroing_combo, self.cartridge_combo):
                combo.addItem('Same as the source', None)
            for it in sorted(self.catalogue.weapons, key=lambda x: x.name):
                label = '{}  ({})'.format(it.name, it.display_name) if it.display_name else it.name
                self.source_combo.addItem(label, it.name)
                for combo in (self.sound_combo, self.lender_combo, self.zeroing_combo, self.cartridge_combo):
                    combo.addItem(label, it.name)
                if it.icon:
                    self.icon_from_combo.addItem(label, it.name)
        finally:
            self._loading = False

    def _weapon(self, name: str):
        if self.catalogue is None:
            return None
        return next((it for it in self.catalogue.weapons if it.name == name), None)

    def selected_game_item(self):
        rows = self.catalogue_view.selectionModel().selectedRows()
        return self.catalogue_model.items[self.catalogue_proxy.mapToSource(rows[0]).row()] if rows else None

    def select_game_item(self, name: str) -> bool:
        for r in range(self.catalogue_proxy.rowCount()):
            if self.catalogue_proxy.data(self.catalogue_proxy.index(r, WeaponTableModel.NAME_COLUMN)) == name:
                self.catalogue_view.selectRow(r)
                return True
        return False

    # ----- entries -----

    def _entries(self):
        return self.mf.armes

    def current_index(self) -> int:
        return self.entry_list.currentRow()

    def current_entry(self):
        i = self.current_index()
        return self._entries()[i] if 0 <= i < len(self._entries()) else None

    def _sheet_path(self, w) -> Optional[str]:
        p = Path(w.fiche).expanduser()
        if not p.is_absolute():
            folder = self._mod_folder()
            if folder is None:
                return None
            p = Path(folder) / p
        return os.path.normpath(str(p))

    def sheet(self, w) -> Optional[Sheet]:
        """The sheet of a custom entry (read once), None for a copy."""
        if not w.fiche:
            return None
        path = self._sheet_path(w)
        if path is None:
            return Sheet(w.fiche, {}, None, 'relative sheet path and the mod was never saved')
        if path not in self._sheets:
            self._sheets[path] = Sheet.read(path, self.ca, self.am)
        return self._sheets[path]

    def arme(self, w):
        """The cloner_arme.Arme that describes an entry, or None when its sheet cannot be read."""
        return w.arme if not w.fiche else self.sheet(w).arme

    def names_taken(self) -> set:
        taken = self.catalogue.names() if self.catalogue else set()
        return taken | {a.nom for a in (self.arme(w) for w in self._entries()) if a is not None}

    def _entry_text(self, w) -> str:
        a = self.arme(w)
        if a is None:
            return '{}\n    unreadable sheet'.format(os.path.basename(w.fiche))
        return '{}\n    {}'.format(a.nom, 'custom weapon, sheet {}'.format(os.path.basename(w.fiche)) if w.fiche
                                  else 'copy of ' + a.source)

    def _append(self, w):
        self._entries().append(w)
        self._set_dirty()
        self._refresh_mod_panel(select=len(self._entries()) - 1)
        self.editor_tabs.setCurrentIndex(0)

    def add_copy(self):
        item = self.selected_game_item()
        if item is None:
            self.error_dialog('Select a weapon of the game first.')
            return
        arme = self.ca.Arme(source=item.name, nom=suggest_name(item.name, self.names_taken()))
        self._append(self.cmod.ArmeDuMod(arme=arme))
        self.name_edit.setFocus()
        self.name_edit.selectAll()

    def add_custom(self) -> bool:
        """A new sheet next to the mod file, for the model the user picks, on the selected weapon."""
        item = self.selected_game_item()
        if item is None:
            self.error_dialog('Select the game weapon whose skeleton, animations and sounds the model will use.')
            return False
        if not self.mod_path:
            self.info_dialog('A custom weapon needs a sheet file next to the mod: save the mod first.')
            if not self.mod_save():
                return False
        model = self.ask_model_path()
        if not model:
            return False
        folder = Path(self._mod_folder())
        stem = _ascii_name(Path(model).stem)
        path, n = folder / (stem + '.json'), 2
        while path.exists() or str(path) in self._sheets:
            path, n = folder / '{}_{}.json'.format(stem, n), n + 1
        arme = self.ca.Arme(source=item.name, nom=suggest_name(item.name, self.names_taken()))
        raw = {'arme': {}, 'corps': {'nom': path.stem, 'prefixe': stem}, 'geometrie': relative_to(model, str(folder))}
        if Path(model).suffix.lower() not in GLTF:
            prefix, textures = weapon_check.suggest_npz_settings(model)
            raw['corps']['prefixe'] = prefix or stem
            raw['textures'] = relative_to(textures, str(folder)) if textures else 'textures'
        sheet = Sheet(os.path.normpath(str(path)), raw, arme)
        sheet.dirty = True
        self._sheets[sheet.path] = sheet
        self._append(self.cmod.ArmeDuMod(fiche=path.name))
        self.editor_tabs.setCurrentIndex(5)
        return True

    def add_sheet(self):
        path = self.ask_sheet_path()
        if not path:
            return
        sheet = Sheet.read(os.path.normpath(path), self.ca, self.am)
        if sheet.arme is None:
            self.error_dialog(sheet.error)
            return
        self._sheets[sheet.path] = sheet
        self._append(self.cmod.ArmeDuMod(fiche=relative_to(path, self._mod_folder())))

    def duplicate_entry(self):
        w = self.current_entry()
        if w is None or w.fiche:
            return
        dup = copy.deepcopy(w)
        dup.arme.nom = suggest_name(w.arme.source, self.names_taken())
        self._entries().insert(self.current_index() + 1, dup)
        self._set_dirty()
        self._refresh_mod_panel(select=self.current_index() + 1)

    def remove_entry(self):
        i = self.current_index()
        if i < 0:
            return
        del self._entries()[i]                  # the sheet file of a custom weapon is left on disk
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

    def _refresh_mod_panel(self, select: Optional[int] = None):
        if select is None:
            select = self.current_index()
        self._loading = True
        try:
            self.mod_name_edit.setText(self.mf.name)
            if self.mod_notes_edit.toPlainText() != self.mf.notes:
                self.mod_notes_edit.setPlainText(self.mf.notes)
            n = len(self.mf.mod.munitions)
            self.ammo_note.setText('This mod also adds {} ammunition. Build includes them; they are edited in the '
                                   'Ammo Workshop.'.format(n))
            self.ammo_note.setVisible(bool(n))
            self.entry_list.clear()
            for w in self._entries():
                self.entry_list.addItem(self._entry_text(w))
        finally:
            self._loading = False
        count = len(self._entries())
        row = min(max(select, 0), count - 1) if count else -1
        self.entry_list.setCurrentRow(row)
        self._entry_selected(row)
        self._refresh_problems()

    # ----- editor: show -----

    def _entry_selected(self, row: int):
        if self._loading:
            return
        w = self.current_entry() if row >= 0 else None
        a = self.arme(w) if w is not None else None
        self.editor_box.setEnabled(a is not None)
        self._update_actions()
        if a is None:
            self.problems_label.setText(self.sheet(w).error if w is not None else '')
            return
        self._loading = True
        try:
            self._show_general(w, a)
            self._show_items(a)
            self._show_tuning(a)
            self._show_stats(a)
            self._show_icon(w, a)
            self._show_model(w)
            self.name_texts.set_texts(self.cmod.specs_to_texts(a.nom_affiche))
            self.desc_texts.set_texts(self.cmod.specs_to_texts(a.description))
        finally:
            self._loading = False
        self._refresh_problems()
        self._load_tuning()

    @staticmethod
    def _combo_select(combo: QComboBox, value: Optional[str]):
        """Select ``value``; a value absent from the game gets a temporary item, removed the next time."""
        for i in range(combo.count() - 1, -1, -1):
            if combo.itemData(i, Qt.UserRole + 1):
                combo.removeItem(i)
        i = combo.findData(value)
        if i < 0 and value is not None:
            combo.addItem('{}  (not in the game)'.format(value), value)
            i = combo.count() - 1
            combo.setItemData(i, True, Qt.UserRole + 1)
        combo.setCurrentIndex(max(i, 0) if value is None else i)

    def _show_general(self, w, a):
        src = self._weapon(a.source)
        self.name_edit.setText(a.nom)
        self._combo_select(self.source_combo, a.source)
        self.source_label.setText('' if src is None else '{} · price {} · {}'.format(
            src.display_name or src.name, src.price, src.availability))
        self.price_check.setChecked(a.prix is not None)
        self.price_spin.setEnabled(a.prix is not None)
        self.price_spin.setValue(a.prix if a.prix is not None else (src.price or 0 if src else 0))
        self.label_edit.setText(a.libelle or '')
        self._combo_select(self.sound_combo, a.son_de)
        self.rate_check.setChecked(a.cadence is not None)
        self.rate_spin.setEnabled(a.cadence is not None)
        self.rate_spin.setValue(a.cadence if a.cadence is not None else 1.0)
        self.rail_check.setChecked(a.rail)
        self.sights_check.setChecked(a.lunettes)
        self.shop_check.setChecked(a.stats)

    def _lent_items(self, a) -> dict:
        """{item: lending weapon} for what other weapons add to the source's own items."""
        src = self._weapon(a.source)
        own = set(src.listed_by) if src else set()
        out = {}
        for lenders, sights in ((a.munitions_de, False), (a.lunettes_de, True)):
            for lender in lenders:
                it = self._weapon(lender)
                for name in (it.listed_by if it else []):
                    if ('_sight_' in name) == sights and not (sights and '_iron_' in name) and name not in own:
                        out.setdefault(name, lender)
        return out

    def _lend(self, field_name: str):
        w = self.current_entry()
        a = self.arme(w) if w is not None else None
        lender = self.lender_combo.currentData()
        if a is None or lender is None or lender == a.source or lender in getattr(a, field_name):
            return
        before = set(self._lent_items(a))
        setattr(a, field_name, getattr(a, field_name) + [lender])
        added = [n for n in self._lent_items(a) if n not in before]
        if not added:
            setattr(a, field_name, [x for x in getattr(a, field_name) if x != lender])
            self.error_dialog('This weapon has no {} that the new weapon does not already take.'.format(
                'sight to lend' if field_name == 'lunettes_de' else 'ammunition'))
            return
        if a.compatibles is not None:
            a.compatibles = a.compatibles + added
        self._refresh_items(a)
        self._touched(w)

    def _drop_lent(self):
        w = self.current_entry()
        a = self.arme(w) if w is not None else None
        if a is None or not (a.munitions_de or a.lunettes_de):
            return
        lent = set(self._lent_items(a))
        a.munitions_de, a.lunettes_de = [], []
        a.incompatibles = [n for n in a.incompatibles if n not in lent]
        if a.compatibles is not None:
            a.compatibles = [n for n in a.compatibles if n not in lent]
        self._refresh_items(a)
        self._touched(w)

    def _refresh_items(self, a):
        loading, self._loading = self._loading, True
        try:
            self._show_items(a)
        finally:
            self._loading = loading

    def _show_items(self, a):
        src = self._weapon(a.source)
        listed = list(src.listed_by) if src else []
        lent = self._lent_items(a)
        for name in list(lent) + list(a.compatibles or []) + list(a.incompatibles):
            if name not in listed:
                listed.append(name)
        self._combo_select(self.zeroing_combo, a.zerotage_de)
        self._combo_select(self.cartridge_combo, a.cartouches_de)
        self.drop_lent_button.setEnabled(bool(a.munitions_de or a.lunettes_de))
        shown = {it.name: it.display_name for it in self.catalogue.ammo} if self.catalogue else {}
        self.items_list.clear()
        for name in listed:
            text = '{}  ({})'.format(shown[name], name) if shown.get(name) else name
            if name in lent:
                text += '  · from {}'.format(lent[name])
            item = QListWidgetItem(text)
            item.setData(Qt.UserRole, name)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            fits = name not in a.incompatibles and (a.compatibles is None or name in a.compatibles)
            item.setCheckState(Qt.Checked if fits else Qt.Unchecked)
            self.items_list.addItem(item)

    def _item_toggled(self, _item):
        if self._loading:
            return
        w = self.current_entry()
        a = self.arme(w) if w is not None else None
        if a is None:
            return
        rows = [self.items_list.item(r) for r in range(self.items_list.count())]
        a.compatibles = None
        a.incompatibles = [i.data(Qt.UserRole) for i in rows if i.checkState() != Qt.Checked]
        self._touched(w)

    def _show_tuning(self, a):
        src = self._weapon(a.source)
        fields = src.tuning_fields if src is not None and src.tuning is not None else []
        self._tuning_rows, self._tuning_unresolved = [], {}
        new, keys = {}, {}
        for key, value in a.reglages.items():
            c = find_field(fields, key)
            if fields and (c is None or c.chemin in new):
                self._tuning_unresolved[key] = value
                continue
            path = c.chemin if c is not None else key
            new[path], keys[path] = value, key
        rows = [(c.chemin, show_value(c, src.tuning[c.chemin])) for c in fields] or [(p, '') for p in new]
        self.tuning_table.blockSignals(True)
        self.tuning_table.setRowCount(0)
        for path, copied in rows:
            r = self.tuning_table.rowCount()
            self.tuning_table.insertRow(r)
            for c, text in enumerate((path, copied, str(new.get(path, '')))):
                item = QTableWidgetItem(text)
                if c < 2:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                if c == 0:
                    item.setToolTip(path)
                self.tuning_table.setItem(r, c, item)
            self._tuning_rows.append((path, keys.get(path, path)))
        self.tuning_table.blockSignals(False)
        notes = []
        if not fields:
            reason = src.tuning_error if src is not None else 'not a game weapon'
            notes.append('Tuning of the source unknown ({}): only the values of the mod are shown.'.format(reason)
                         if reason else 'Reading the tuning of the source...')
        if self._tuning_unresolved:
            notes.append('Kept from the file, no matching field: {}'.format(
                ', '.join('{}={}'.format(k, v) for k, v in self._tuning_unresolved.items())))
        self.tuning_note.setText('\n'.join(notes))
        self.tuning_note.setVisible(bool(notes))

    def _load_tuning(self):
        """Read the tuning of the current source in the background (once per weapon)."""
        w = self.current_entry()
        a = self.arme(w) if w is not None else None
        src = self._weapon(a.source) if a is not None else None
        if src is None or src.tuning is not None or src.tuning_error or self.task_running():
            return
        project, projet, kat, item = self.project_dir, self._projet, self.kat, copy.copy(src)

        def work(progress):
            vfs = projet.open_project(project)
            try:
                return kat.charger_reglage(vfs, item)
            finally:
                vfs.db_conn.close()

        self._start(work, self._tuning_loaded, 'Reading the tuning of {}'.format(src.name), (kat.ECatalogue,))

    def _tuning_loaded(self, item):
        src = self._weapon(item.name)
        if src is None:
            return
        src.tuning, src.tuning_fields, src.tuning_error = item.tuning, item.tuning_fields, item.tuning_error
        self.status_label.setText('Ready.')
        w = self.current_entry()
        a = self.arme(w) if w is not None else None
        if a is not None and a.source == item.name:
            self._loading = True
            try:
                self._show_tuning(a)
            finally:
                self._loading = False
            self._refresh_problems()

    def _task_done(self):
        super()._task_done()
        if self.catalogue is not None:
            self._load_tuning()

    def _show_stats(self, a):
        header = self.catalogue.weapon_stats_header if self.catalogue else []
        self._stats_keys, self._stats_unresolved = {}, {}
        new: Dict[int, str] = {}
        for key, value in a.stats_valeurs.items():
            try:
                col = self.xls.resolve_column(header, key)
            except self.xls.EXls:
                self._stats_unresolved[key] = value
                continue
            self._stats_keys[col], new[col] = key, value
        template = self._weapon(a.stats_de or a.source)
        row = template.stats if template is not None else None
        self.stats_table.blockSignals(True)
        self.stats_table.setRowCount(0)
        self._stats_columns = [c for c in range(1, len(header)) if isinstance(header[c], str) or c in new]
        for col in self._stats_columns:
            r = self.stats_table.rowCount()
            self.stats_table.insertRow(r)
            name = header[col] if isinstance(header[col], str) else '#{} (no name)'.format(col)
            copied = '' if row is None else row[col]
            if isinstance(copied, float):
                copied = '{:g}'.format(copied)
            for c, text in enumerate((name, str(copied), str(new.get(col, '')))):
                item = QTableWidgetItem(text)
                if c < 2:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                self.stats_table.setItem(r, c, item)
        self.stats_table.blockSignals(False)
        self.own_cells_check.setChecked(a.stats_cellules_propres)
        for widget in (self.stats_table, self.own_cells_check):
            widget.setEnabled(a.stats)

    def _show_icon(self, w, a):
        if a.icone:
            self.icon_image_radio.setChecked(True)
        elif a.icone_de:
            self.icon_copy_radio.setChecked(True)
        else:
            self.icon_source_radio.setChecked(True)
        self._combo_select(self.icon_from_combo, a.icone_de or (a.source if self._weapon(a.source) else None))
        self.icon_path_edit.setText(a.icone or '')
        self._update_icon_view(w, a)

    def _entry_folder(self, w) -> Optional[str]:
        """Base of the relative paths of an entry: its sheet's folder, or the mod file's."""
        return self.sheet(w).folder if w.fiche else self._mod_folder()

    def _update_icon_view(self, w, a):
        copy_mode, image_mode = self.icon_copy_radio.isChecked(), self.icon_image_radio.isChecked()
        self.icon_from_combo.setEnabled(copy_mode)
        self.icon_path_edit.setEnabled(image_mode)
        self.icon_browse.setEnabled(image_mode)
        self.icon_preview.setPixmap(QPixmap())
        if a.icone:
            image = icon_file(a.icone, self._entry_folder(w))
            pixmap = QPixmap(image) if image and os.path.isfile(image) else QPixmap()
            if not pixmap.isNull():
                self.icon_preview.setPixmap(pixmap.scaled(*ICON_PREVIEW, Qt.KeepAspectRatio,
                                                          Qt.SmoothTransformation))
            else:
                self.icon_preview.setText('Image not found' if image else 'Save the mod first (relative path)')
        else:
            self.icon_preview.setText('Texture of {}\ncopied as it is'.format(a.icone_de) if a.icone_de else '')

    def _show_model(self, w):
        sheet = self.sheet(w)
        self.model_form.setVisible(sheet is not None)
        self.editor_tabs.setTabEnabled(self.editor_tabs.indexOf(self.animations_editor), sheet is not None)
        self.animations_editor.load(sheet.raw if sheet else {}, sheet.folder if sheet else '')
        if sheet is None:
            self.model_note.setText('A copy keeps the model of its source. For your own model, use "Custom weapon '
                                    'from a 3D model..." on the left.')
            return
        notes = ['Sheet: {}'.format(sheet.path),
                 'The guide for modellers is docs/en/blender-models.md in the DECA folder.']
        self.model_note.setText('\n'.join(notes))
        body = sheet.raw.get('corps') or {}
        self.model_edit.setText(sheet.raw.get('geometrie', ''))
        self.textures_edit.setText(sheet.raw.get('textures', ''))
        self.body_edit.setText(body.get('nom', ''))
        self.prefix_edit.setText(body.get('prefixe', ''))
        for edit, key in ((self.muzzle_z_edit, 'z_bouche'), (self.muzzle_y_edit, 'y_bouche')):
            edit.setText('' if body.get(key) is None else str(body[key]))

    # ----- editor: read -----

    def _editor_changed(self, *_args):
        if self._loading:
            return
        w = self.current_entry()
        a = self.arme(w) if w is not None else None
        if a is None:
            return
        old_source = a.source
        a.nom = self.name_edit.text().strip()
        a.source = self.source_combo.currentData() or a.source
        a.prix = self.price_spin.value() if self.price_check.isChecked() else None
        a.libelle = self.label_edit.text() or None
        a.son_de = self.sound_combo.currentData()
        a.zerotage_de = self.zeroing_combo.currentData()
        a.cartouches_de = self.cartridge_combo.currentData()
        a.cadence = round(self.rate_spin.value(), 4) if self.rate_check.isChecked() else None
        if a.cadence is None:
            a.modificateur = None
        a.rail, a.lunettes, a.stats = (self.rail_check.isChecked(), self.sights_check.isChecked(),
                                       self.shop_check.isChecked())
        self._read_tables(a)
        if self.icon_image_radio.isChecked():
            a.icone, a.icone_de = self.icon_path_edit.text().strip() or None, None
        elif self.icon_copy_radio.isChecked():
            a.icone, a.icone_de = None, self.icon_from_combo.currentData()
        else:
            a.icone = a.icone_de = None
        a.nom_affiche = self.cmod.texts_to_specs(self.name_texts.texts())
        a.description = self.cmod.texts_to_specs(self.desc_texts.texts())
        if w.fiche:
            self._read_model(self.sheet(w))
        if a.source != old_source:
            self._loading = True
            try:
                self._show_general(w, a)
                self._show_items(a)
                self._show_tuning(a)
                self._show_stats(a)
            finally:
                self._loading = False
            self._load_tuning()
        for widget in (self.stats_table, self.own_cells_check):
            widget.setEnabled(a.stats)
        self._update_icon_view(w, a)
        self._touched(w)

    def _animations_changed(self):
        w = self.current_entry()
        if self._loading or w is None or not w.fiche or self.sheet(w).arme is None:
            return
        self.animations_editor.store(self.sheet(w).raw)
        self._touched(w)

    def _read_tables(self, a):
        values = dict(self._tuning_unresolved)
        for r, (_path, key) in enumerate(self._tuning_rows):
            value = _cell(self.tuning_table, r, 2)
            if value:
                values[key] = value
        a.reglages = values
        header = self.catalogue.weapon_stats_header if self.catalogue else []
        if header:
            stats = dict(self._stats_unresolved)
            for r, col in enumerate(self._stats_columns):
                value = _cell(self.stats_table, r, 2)
                if value:
                    column = header[col] if isinstance(header[col], str) else str(col)
                    stats[self._stats_keys.get(col) or column] = value
            a.stats_valeurs = stats
        a.stats_cellules_propres = self.own_cells_check.isChecked()

    def _read_model(self, sheet: Sheet):
        raw = sheet.raw
        body = dict(raw.get('corps') or {})
        body['nom'], body['prefixe'] = self.body_edit.text().strip(), self.prefix_edit.text().strip()
        for edit, key in ((self.muzzle_z_edit, 'z_bouche'), (self.muzzle_y_edit, 'y_bouche')):
            text = edit.text().strip().replace(',', '.')
            if not text:
                body.pop(key, None)
                continue
            try:
                body[key] = float(text)
            except ValueError:
                body[key] = text                       # shown as a problem
        raw['corps'] = body
        raw['geometrie'] = self.model_edit.text().strip()
        if self.textures_edit.text().strip():
            raw['textures'] = self.textures_edit.text().strip()
        else:
            raw.pop('textures', None)

    def _touched(self, w):
        if w.fiche:
            self.sheet(w).dirty = True
        item = self.entry_list.item(self.current_index())
        if item is not None:
            item.setText(self._entry_text(w))
        self._set_dirty()
        self._refresh_problems()

    def choose_model(self):
        path = self.ask_model_path()
        if path:
            w = self.current_entry()
            self.model_edit.setText(relative_to(path, self.sheet(w).folder))

    def choose_textures(self):
        path = self.ask_folder('Folder of the texture images (PNG)')
        if path:
            w = self.current_entry()
            self.textures_edit.setText(relative_to(path, self.sheet(w).folder))

    def choose_icon_image(self):
        path = self.ask_icon_path()
        if not path:
            return
        self.icon_image_radio.setChecked(True)
        self.icon_path_edit.setText(relative_to(path, self._entry_folder(self.current_entry())))

    def _model_job(self, w):
        """A function that checks the model of a custom weapon in a worker thread: it gets a copy of the sheet."""
        sheet = self.sheet(w)
        source = self._weapon(sheet.arme.source)
        raw, folder, entity = copy.deepcopy(sheet.raw), sheet.folder, source.entity if source else None
        converted = bool(w.textures_converties)
        projet, co, ig, ga = self._projet, self.co, self.ig, self.ga

        def job(vfs):
            base, reason = weapon_check.read_base(projet, co, vfs, entity) if entity else (None, None)
            return weapon_check.check(raw, folder, co, ig, ga, base, reason, converted)

        return job

    def check_model(self):
        """Compare the model of the custom weapon with its source weapon and show what has to be fixed."""
        w = self.current_entry()
        if w is None or not w.fiche or self.task_running():
            return
        prefix = (self.sheet(w).raw.get('corps') or {}).get('prefixe', '')
        if not NAME_RE.match(prefix):
            self.error_dialog('Texture prefix: letters, digits and _ only.')
            return
        job, project, projet = self._model_job(w), self.project_dir, self._projet

        def work(progress):
            vfs = projet.open_project(project)
            try:
                return job(vfs)
            finally:
                vfs.db_conn.close()

        self.report_view.setPlainText('')
        self._start(work, self._model_checked, 'Checking the model')

    def _model_checked(self, report):
        self.report_view.setPlainText(report.text())
        self.status_label.setText('Model checked: {}.'.format(
            '{} problem(s) to fix'.format(len(report.errors)) if report.errors else
            'no problem found' + (', {} warning(s)'.format(len(report.warnings)) if report.warnings else '')))

    def _build_check(self):
        """Every custom model is checked before the build starts converting textures."""
        jobs = [(self.arme(w).nom, self._model_job(w)) for w in self._entries() if w.fiche]
        if not jobs:
            return None
        emod = self.cmod.EMod

        def check(vfs, progress):
            for name, job in jobs:
                progress('checking the model of {}'.format(name))
                report = job(vfs)
                if report.errors:
                    raise emod('Custom weapon "{}": fix its model first.\n\n{}'.format(name, report.text()))

        return check

    # ----- problems -----

    def entry_problems(self, index: int) -> List[str]:
        w = self._entries()[index]
        a = self.arme(w)
        if a is None:
            return [self.sheet(w).error]
        out = []
        if a.nom and not NAME_RE.match(a.nom):
            out.append('Internal name: ASCII letters, digits and _ only.')
        others = [self.arme(x) for i, x in enumerate(self._entries()) if i != index]
        if any(o is not None and o.nom == a.nom for o in others):
            out.append('Two weapons of the mod have the same internal name.')
        try:
            a.valider()
        except (self.cm.EClone, ValueError) as e:
            out.append(str(e))
        earlier = {o.nom for o in others[:index] if o is not None}
        if self.catalogue is not None:
            if a.nom in self.catalogue.names():
                out.append('This name already exists in the game.')
            for name, what in [(a.source, 'Source'), (a.son_de, 'Shot sound'), (a.icone_de, 'Icon copied from'),
                               (a.zerotage_de, 'Zeroing distances'), (a.cartouches_de, 'Cartridge models')] + [
                                   (n, 'Ammunition or sights from') for n in a.munitions_de + a.lunettes_de]:
                if name and self._weapon(name) is None and name not in earlier:
                    out.append('{}: {} is not a weapon of the game.'.format(what, name))
        src = self._weapon(a.source)
        if src is not None and src.tuning is not None:
            for key, value in a.reglages.items():
                c = find_field(src.tuning_fields, key)
                if c is None:
                    out.append('Tuning: no field "{}".'.format(key))
                    continue
                try:
                    float(str(value)) if c.genre == 'reel' else int(str(value), 0)
                except ValueError:
                    out.append('Tuning {}: "{}" is not a {}.'.format(key, value,
                                                                   'number' if c.genre == 'reel' else 'whole number'))
        image = icon_file(a.icone, self._entry_folder(w)) if a.icone else None
        if a.icone and (image is None or not os.path.isfile(image)):
            out.append('Icon image not found: {}'.format(a.icone))
        if src is not None and self.catalogue is not None:
            ammo = {it.name for it in self.catalogue.ammo} & (set(src.listed_by) | set(self._lent_items(a)))
            if ammo and ammo <= set(a.incompatibles):
                out.append('No ammunition fits this weapon: tick at least one in "Ammo and sights".')
        if w.fiche:
            out += self._model_problems(self.sheet(w))
        return out

    def _model_problems(self, sheet: Sheet) -> List[str]:
        out, raw = [], sheet.raw
        body = raw.get('corps') or {}
        for key, what in (('nom', 'Body name'), ('prefixe', 'Texture prefix')):
            if not NAME_RE.match(str(body.get(key, ''))):
                out.append('{}: ASCII letters, digits and _ only.'.format(what))
        for key in ('z_bouche', 'y_bouche'):
            if isinstance(body.get(key), str):
                out.append('Muzzle {}: not a number.'.format(key[0]))

        def missing(value, test):
            return not value or not test(value if os.path.isabs(value) else os.path.join(sheet.folder, value))

        model = raw.get('geometrie', '')
        if missing(model, os.path.isfile):
            out.append('3D model not found: {}'.format(model or '(none)'))
        textures = raw.get('textures')
        if textures and missing(textures, os.path.isdir) and Path(model).suffix.lower() not in GLTF:
            out.append('Textures folder not found: {}'.format(textures))
        elif not textures and Path(model).suffix.lower() not in GLTF:
            out.append('A .npz geometry needs a textures folder.')
        return out + animations_editor.problems(raw, sheet.folder, self.ja)

    def _refresh_problems(self):
        self._problems = {}
        for i in range(len(self._entries())):
            found = self.entry_problems(i)
            if found:
                self._problems[i] = found
        for i in range(self.entry_list.count()):
            item = self.entry_list.item(i)
            item.setForeground(QBrush(QColor('#b00020')) if i in self._problems else QBrush())
            item.setToolTip('\n'.join(self._problems.get(i, [])))
        self.problems_label.setText('\n'.join(self._problems.get(self.current_index(), [])))
        self._update_actions()

    # ----- saving and building -----

    def _new_mod(self):
        super()._new_mod()
        self._sheets = {}

    def _load_mod(self, path: str):
        mf = super()._load_mod(path)
        self._sheets = {}
        return mf

    def _merge_from_disk(self, saved, on_disk):
        saved.mod, saved.assets = on_disk.mod, on_disk.assets      # edited by the Ammo Workshop

    def _write_files(self, saved, path: str):
        for sheet in self._sheets.values():
            if sheet.dirty and sheet.arme is not None:
                sheet.write()
        super()._write_files(saved, path)

    def _after_save(self, saved):
        self.mf = saved
        self._refresh_mod_panel()

    def _build_problem(self) -> Optional[str]:
        self._refresh_problems()
        if self._problems:
            return 'Some weapons have problems (shown in red):\n\n' + '\n'.join(
                '{}: {}'.format(self._entry_text(self._entries()[i]).split('\n')[0], ' '.join(p))
                for i, p in self._problems.items())
        sheets = [w for w in self._entries() if w.fiche]
        if sheets and (self.dirty or any(s.dirty for s in self._sheets.values())) and not self.mod_save():
            return 'The build reads the weapon sheets from disk: save the mod first.'
        return None

    def _update_actions(self):
        if not hasattr(self, 'build_button'):
            return
        busy = self.task_running()
        ready = not busy and self.catalogue is not None
        self.build_button.setEnabled(ready and bool(self._entries()) and not self._problems)
        self.build_button.setToolTip('Fix the weapons shown in red first' if self._problems else
                                     'Rebuild the dropzone of the mod from the game\'s original files')
        for w in (self.language_combo, self.action_open, self.action_new):
            w.setEnabled(not busy)
        for w in (self.copy_button, self.custom_button, self.sheet_button):
            w.setEnabled(ready)
        entry = self.current_entry()
        for w in (self.remove_button, self.up_button, self.down_button):
            w.setEnabled(not busy and entry is not None)
        self.duplicate_button.setEnabled(not busy and entry is not None and not entry.fiche)
        self.check_button.setEnabled(not busy and entry is not None and bool(entry.fiche))
