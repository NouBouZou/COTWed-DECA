"""
Animations tab of the Weapon Workshop: the "animations" and "joueur" sections of a custom weapon's sheet (formats in
cotw/gestes_arme.py and cotw/joueur_arme.py). The editor only rewrites them once the user changes something here.
"""
import os
from typing import List, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
    QTableWidgetItem, QVBoxLayout, QWidget)

from .mod_window import small_table

TABLE_CHOICES = [('All three', None), ('First person', 'premiere'), ('Third person', 'troisieme'),
                 ('Fingers', 'mains')]
SPEED_KEYS = ('vitesse', 'fondu')
RULE_COLUMNS = ['Table', 'Animations (.ban)', 'Gesture ids', 'Sends', 'Speed', 'Messages', 'Order']


def _number(text: str):
    """The number written in a cell, or the text itself when it is not one (shown as a problem)."""
    try:
        value = float(text.replace(',', '.'))
    except ValueError:
        return text
    return int(value) if value.is_integer() and '.' not in text and ',' not in text else value


def _names(text: str) -> List[str]:
    return [t.strip() for t in text.split(',') if t.strip()]


def rule_to_cells(rule: dict) -> List[str]:
    order = rule.get('ordre')
    return [', '.join(rule.get('gestes', [])), ', '.join(rule.get('ids', [])), rule.get('envoie', ''),
            '' if 'vitesse' not in rule else str(rule['vitesse']),
            ', '.join('{}={}'.format(k, v) for k, v in rule.get('messages', {}).items()),
            ', '.join(str(x) for x in order) if isinstance(order, list) else str(order or '')]


def rule_from_cells(table: Optional[str], cells: List[str]) -> dict:
    gestes, ids, envoie, vitesse, messages, ordre = cells
    rule = {}
    if table:
        rule['table'] = table
    if _names(gestes):
        rule['gestes'] = _names(gestes)
    if _names(ids):
        rule['ids'] = _names(ids)
    if envoie:
        rule['envoie'] = envoie
    if vitesse:
        rule['vitesse'] = _number(vitesse)
    if messages:
        rule['messages'] = {k.strip(): _number(v.strip()) for k, _, v in (m.partition('=') for m in _names(messages))}
    if ordre:
        parts = _names(ordre)
        rule['ordre'] = [parts[0]] + [_number(p) for p in parts[1:]]
    return rule


def problems(raw: dict, folder: str, ja) -> List[str]:
    """What would make the build refuse these sections. ``ja``: the joueur_arme module."""
    out = []

    def full(path):
        return path if os.path.isabs(path) else os.path.join(folder, path)

    for key, what in (('animations', 'Weapon animations'), ('joueur', 'Player gestures')):
        section = raw.get(key)
        if not isinstance(section, dict):
            continue
        tracks, files = section.get('pistes'), section.get('fichiers')
        if tracks and not os.path.isfile(full(tracks)):
            out.append('{}: tracks file not found: {}'.format(what, tracks))
        if files:
            path = full(files)
            if not os.path.isdir(path) or not any(f.endswith('.ban') for f in os.listdir(path)):
                out.append('{}: no .ban file in {}'.format(what, files))
    for gesture, values in ((raw.get('animations') or {}).get('reglages') or {}).items():
        if any(isinstance(v, str) for v in values.values()):
            out.append('Weapon animations: speed and fade of {} must be numbers.'.format(gesture))
    rules = (raw.get('joueur') or {}).get('retouches') or []
    try:
        ja.valider(ja.GestesJoueur(retouches=rules))
    except Exception as e:  # EClone, or a value of an unexpected type in a sheet written by hand
        out.append(str(e))
    return out


class SheetAnimationsEditor(QWidget):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._loading = False
        self._folder = ''
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        area = QScrollArea()
        area.setWidgetResizable(True)
        outer.addWidget(area)
        page = QWidget()
        area.setWidget(page)
        v = QVBoxLayout(page)
        note = QLabel('For a custom weapon. Animations are named as in the game, without folder nor extension (e.g. '
                      'w018_reload_cycle_01). Formats: cotw/gestes_arme.py and cotw/joueur_arme.py.')
        note.setWordWrap(True)
        v.addWidget(note)

        group = QGroupBox('Weapon animations')
        g = QVBoxLayout(group)
        form = QFormLayout()
        self.tracks_edit, self.files_edit = self._paths(form)
        g.addLayout(form)
        self.instead_table = self._table(g, 'Played instead', ['Animation', 'Replaced by'])
        self.speed_table = self._table(g, 'Speed and fade-in', ['Gesture (ANIM_...)', 'Speed (times)', 'Fade (s)'])
        self.layers_table = self._table(g, 'Names of the copied animation layers', ['Layer', 'Name of the copy'])
        v.addWidget(group)

        group = QGroupBox('Player gestures')
        g = QVBoxLayout(group)
        form = QFormLayout()
        self.player_tracks_edit, self.player_files_edit = self._paths(form)
        g.addLayout(form)
        self.rules_table = self._table(g, 'Rules, tried in this order on each copied animation', RULE_COLUMNS,
                                       self._add_rule)
        self.rules_table.setToolTip('Names are separated by commas; * and ? work as in a file name.\nMessages: '
                                    'argument=seconds, ...\nOrder: name, layer, seconds')
        v.addWidget(group)
        v.addStretch(1)

    # ----- widgets -----

    def _paths(self, form: QFormLayout):
        edits = []
        for label, hint, folder in (('Tracks (.npz):', 'Optional: bone movements', False),
                                    ('Folder of .ban files:', 'Optional: animations already made', True)):
            edit = QLineEdit()
            edit.setPlaceholderText(hint)
            edit.textChanged.connect(self._emit)
            button = QPushButton('Browse...')
            button.clicked.connect(lambda _c=False, e=edit, d=folder: self._browse(e, d))
            row = QHBoxLayout()
            row.addWidget(edit, 1)
            row.addWidget(button)
            form.addRow(label, row)
            edits.append(edit)
        return edits

    def _table(self, layout, title, headers, add=None):
        layout.addWidget(QLabel(title))
        table = small_table(headers)
        table.setMinimumHeight(90)
        table.itemChanged.connect(self._emit)
        layout.addWidget(table)
        row = QHBoxLayout()
        add_button, remove_button = QPushButton('Add'), QPushButton('Remove')
        add_button.clicked.connect(lambda _c=False, t=table: (add or self._add_row)(t))
        remove_button.clicked.connect(lambda _c=False, t=table: self._remove_row(t))
        row.addWidget(add_button)
        row.addWidget(remove_button)
        row.addStretch(1)
        layout.addLayout(row)
        return table

    def _add_row(self, table, cells=(), first=0):
        r = table.rowCount()
        table.insertRow(r)
        for c in range(first, table.columnCount()):
            value = cells[c - first] if c - first < len(cells) else ''
            table.setItem(r, c, QTableWidgetItem(str(value)))
        return r

    def _add_rule(self, table, table_key=None, cells=()):
        was, self._loading = self._loading, True
        try:
            r = self._add_row(table, cells, first=1)
            combo = QComboBox()
            for text, key in TABLE_CHOICES:
                combo.addItem(text, key)
            found = [k for _t, k in TABLE_CHOICES].index(table_key) if table_key in dict(
                (k, t) for t, k in TABLE_CHOICES) else -1
            if found < 0:                      # unknown value of a sheet written by hand: kept, and reported
                combo.addItem(str(table_key), table_key)
                found = combo.count() - 1
            combo.setCurrentIndex(found)
            combo.currentIndexChanged.connect(self._emit)
            table.setCellWidget(r, 0, combo)
        finally:
            self._loading = was

    def _remove_row(self, table):
        r = table.currentRow() if table.currentRow() >= 0 else table.rowCount() - 1
        if r >= 0:
            table.removeRow(r)
            self._emit()

    def _browse(self, edit: QLineEdit, folder: bool):
        if folder:
            path = QFileDialog.getExistingDirectory(self, 'Folder of .ban files', self._folder)
        else:
            path, _ = QFileDialog.getOpenFileName(self, 'Tracks', self._folder, 'Tracks (*.npz);;All files (*)')
        if path:
            try:
                relative = os.path.relpath(path, self._folder) if self._folder else path
            except ValueError:                 # another drive
                relative = path
            edit.setText(path if relative.startswith('..') else relative.replace('\\', '/'))

    def _emit(self, *_args):
        if not self._loading:
            self.changed.emit()

    @staticmethod
    def _cells(table, r, first=0) -> List[str]:
        return [table.item(r, c).text().strip() if table.item(r, c) else '' for c in range(first, table.columnCount())]

    # ----- sheet <-> widgets -----

    def load(self, raw: dict, folder: str):
        self._loading, self._folder = True, folder
        try:
            weapon, player = raw.get('animations') or {}, raw.get('joueur') or {}
            self.tracks_edit.setText(weapon.get('pistes', ''))
            self.files_edit.setText(weapon.get('fichiers', ''))
            self.player_tracks_edit.setText(player.get('pistes', ''))
            self.player_files_edit.setText(player.get('fichiers', ''))
            for table in (self.instead_table, self.speed_table, self.layers_table, self.rules_table):
                table.setRowCount(0)
            for k, value in (weapon.get('a_la_place') or {}).items():
                self._add_row(self.instead_table, (k, value))
            for k, values in (weapon.get('reglages') or {}).items():
                self._add_row(self.speed_table, (k,) + tuple(values.get(x, '') for x in SPEED_KEYS))
            for k, value in (weapon.get('couches') or {}).items():
                self._add_row(self.layers_table, (k, value))
            for rule in player.get('retouches') or []:
                self._add_rule(self.rules_table, rule.get('table'), rule_to_cells(rule))
        finally:
            self._loading = False

    def store(self, raw: dict):
        weapon = dict(raw.get('animations') or {})
        player = dict(raw.get('joueur') or {})

        def put(section, key, value):
            if value:
                section[key] = value
            else:
                section.pop(key, None)

        def pairs(table):
            rows = (self._cells(table, r) for r in range(table.rowCount()))
            return {a: b for a, b in rows if a}

        put(weapon, 'pistes', self.tracks_edit.text().strip())
        put(weapon, 'fichiers', self.files_edit.text().strip())
        put(weapon, 'a_la_place', pairs(self.instead_table))
        speeds = {}
        for r in range(self.speed_table.rowCount()):
            name, *values = self._cells(self.speed_table, r)
            if name:
                speeds[name] = {k: _number(v) for k, v in zip(SPEED_KEYS, values) if v}
        put(weapon, 'reglages', speeds)
        put(weapon, 'couches', pairs(self.layers_table))
        put(player, 'pistes', self.player_tracks_edit.text().strip())
        put(player, 'fichiers', self.player_files_edit.text().strip())
        rules = []
        for r in range(self.rules_table.rowCount()):
            table, cells = self.rules_table.cellWidget(r, 0).currentData(), self._cells(self.rules_table, r, 1)
            if table or any(cells):
                rules.append(rule_from_cells(table, cells))
        put(player, 'retouches', rules)
        put(raw, 'animations', weapon)
        put(raw, 'joueur', player)
