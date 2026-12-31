#!/usr/bin/env python3
"""
Tests de la fenetre Weapon Workshop de l'interface (weapon_workshop.py), hors ecran, sur le projet demo :
copie d'une arme et reconstruction identique a construire_mod, reglages et stats, problemes, arme maison (fiche et
modele glTF), partage d'un fichier de mod avec l'atelier de munitions, onglet de la fenetre principale.

La reconstruction d'une arme maison demande des fichiers du jeu (arme_maison.py) : elle n'est pas faite ici.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_atelier_armes.py
"""
import json
import os
import sys
import unittest
from pathlib import Path

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
# Au niveau du module : en mode spawn, les processus du scan reimportent ce fichier (substitut zugbruecke).
import _projet  # noqa: E402,F401
import test_atelier as TA  # noqa: E402
import test_importer_gltf as TG  # noqa: E402
import arme_maison as AM  # noqa: E402
import cloner_arme as CA  # noqa: E402
import construire_mod as CMOD  # noqa: E402
from aide_qt import wait_until  # noqa: E402

RIFLE = 'equipment_weapon_ba_rifle_243_01'
PISTOL = 'equipment_weapon_pistol_ss_243_01'
NEW = 'equipment_weapon_ba_rifle_243_mod_01'
DAMAGE = 'bullet_weapon[0].tuning.base_tuning.damage'
APP = None


def tearDownModule():
    TA.Demo.cleanup()


def modele_glb(path: Path) -> Path:
    s = TG.Scene()
    s.noeud('canon', mesh=s.maillage(s.materiau('metal')))
    s.noeud('bouche', translation=[0, 0.05, -0.8])
    return s.ecrire(path)


class TestSheet(TA.Tmp):
    def test_sections_not_edited_are_kept(self):
        from deca_gui.weapon_workshop import Sheet
        raw = {'arme': {'source': RIFLE, 'nom': NEW}, 'corps': {'nom': 'a', 'prefixe': 'a'}, 'geometrie': 'a.glb',
               'animations': {'pistes': 'p.npz'}, 'joueur': {'x': 1}, 'icone': 'i.png'}
        sheet = Sheet(str(self.tmp / 'a.json'), raw, CA.Arme(RIFLE, NEW, icone='i.png'))
        self.assertEqual(sheet.to_json(), raw)
        sheet.arme.prix, sheet.arme.icone = 5, None
        out = sheet.to_json()
        self.assertEqual(out['arme'], {'source': RIFLE, 'nom': NEW, 'prix': 5})
        self.assertNotIn('icone', out)
        self.assertEqual((out['animations'], out['joueur']), (raw['animations'], raw['joueur']))


class TestWeaponWindow(TA.Tmp):
    @classmethod
    def setUpClass(cls):
        global APP
        from PySide6.QtWidgets import QApplication
        APP = QApplication.instance() or QApplication([])
        cls.project = TA.Demo.get()

    def setUp(self):
        super().setUp()
        from deca_gui.main import MainWindow
        self.errors = []
        self.window = MainWindow()
        self.window.error_dialog = self.errors.append
        self.window.show()
        self.window.project_open_path(self.project)
        self.assertTrue(wait_until(lambda: not self.window.task_running() and self.window.vfs is not None))
        self.assertTrue(self.window.action_weapon_workshop.isEnabled())
        self.window.weapon_workshop_open()
        self.ws = self.ready(self.window.weapon_workshop)

    def ready(self, ws):
        ws.error_dialog = self.errors.append
        ws.info_dialog = self.errors.append
        self.assertTrue(wait_until(lambda: ws.catalogue is not None and not ws.task_running()),
                        'catalogue non charge : {}'.format(self.errors))
        return ws

    def tearDown(self):
        for ws in (self.window.ammo_workshop, self.window.weapon_workshop):
            if ws is not None:
                wait_until(lambda: not ws.task_running(), 300)
                ws.dirty = False
        self.assertTrue(self.window.workshops_close())
        self.window.project_close()
        self.window.close()
        self.window.deleteLater()
        APP.processEvents()
        super().tearDown()

    def idle(self):
        self.assertTrue(wait_until(lambda: not self.ws.task_running(), 300))

    def add(self, source: str):
        self.assertTrue(self.ws.select_game_item(source))
        self.ws.add_copy()
        self.idle()                                      # lecture du reglage de la source

    def build(self, out: Path):
        self.ws.output_edit.setText(str(out))
        self.assertTrue(self.ws.build_button.isEnabled(), self.ws.problems_label.text())
        self.ws.build()
        self.idle()
        self.assertEqual(self.errors, [])

    def tuning_rows(self):
        t = self.ws.tuning_table
        return [t.item(r, 0).text() for r in range(t.rowCount())]

    def stats_rows(self):
        t = self.ws.stats_table
        return [t.item(r, 0).text() for r in range(t.rowCount())]

    def save_to(self, path: Path):
        self.ws.ask_save_path = lambda: str(path)
        self.assertTrue(self.ws.mod_save())

    def test_catalogue(self):
        self.assertEqual(self.ws.catalogue_model.rowCount(), 4)
        self.assertIn('4 weapons', self.ws.catalogue_status.text())
        self.assertFalse(self.ws.editor_box.isEnabled())
        self.assertFalse(self.ws.build_button.isEnabled())

    def test_copy_edit_build_equals_construire_mod(self):
        ws = self.ws
        self.add(RIFLE)
        self.assertEqual(ws.current_entry().arme.nom, NEW)
        self.assertEqual(ws.problems_label.text(), '')
        ws.price_check.setChecked(True)
        ws.price_spin.setValue(901)
        ws.rail_check.setChecked(False)                   # le projet demo n'a pas de spawn_sight_defs
        ws.name_texts.all_edit.setText('CARABINE D\'ESSAI')
        self.assertIn(DAMAGE, self.tuning_rows(), ws.tuning_note.text())
        row = self.tuning_rows().index(DAMAGE)
        self.assertEqual(ws.tuning_table.item(row, 1).text(), '130')
        ws.tuning_table.item(row, 2).setText('150')
        ws.stats_table.item(self.stats_rows().index('zoom'), 2).setText('2.5')
        arme = ws.current_entry().arme
        self.assertEqual((arme.prix, arme.reglages, arme.stats_valeurs, arme.rail),
                         (901, {DAMAGE: '150'}, {'zoom': '2.5'}, False))
        self.assertTrue(ws.dirty)
        self.save_to(self.tmp / 'a.cotwmod.json')
        self.assertFalse(ws.dirty)
        self.build(self.tmp / 'gui')
        TA.run_cli(CMOD.main, [self.project, self.tmp / 'a.cotwmod.json', '--sortie', self.tmp / 'cli'])
        self.assertEqual(TA.files_of(self.tmp / 'gui'), TA.files_of(self.tmp / 'cli'))
        self.assertIn('settings/spawn_weapon_defs.bin', TA.files_of(self.tmp / 'gui'))

    def test_open_shows_what_was_saved(self):
        ws = self.ws
        self.add(RIFLE)
        self.add(PISTOL)
        ws.sights_check.setChecked(False)
        ws.shop_check.setChecked(False)
        ws.label_edit.setText('Test pistol')
        ws.desc_texts.all_edit.setText('Une description.')
        ws.entry_list.setCurrentRow(0)
        ws.sound_combo.setCurrentIndex(ws.sound_combo.findData(PISTOL))
        ws.rate_check.setChecked(True)
        ws.rate_spin.setValue(1.25)
        path = self.tmp / 'b.cotwmod.json'
        self.save_to(path)
        before = CMOD.to_dict(ws.mf)
        self.assertTrue(ws.mod_open(str(path)))
        self.idle()
        self.assertEqual(ws.entry_list.count(), 2)
        self.assertEqual((ws.sound_combo.currentData(), ws.rate_spin.value()), (PISTOL, 1.25))
        ws.entry_list.setCurrentRow(1)
        self.idle()
        self.assertEqual((ws.label_edit.text(), ws.sights_check.isChecked(), ws.shop_check.isChecked()),
                         ('Test pistol', False, False))
        self.assertEqual(ws.desc_texts.all_edit.text(), 'Une description.')
        self.assertFalse(ws.dirty)                        # afficher un mod ne le modifie pas
        self.assertEqual(CMOD.to_dict(ws.mf), before)

    def test_source_change_and_duplicate(self):
        ws = self.ws
        self.add(RIFLE)
        ws.duplicate_entry()
        self.idle()
        self.assertEqual(ws.entry_list.count(), 2)
        self.assertEqual(ws.current_entry().arme.nom, 'equipment_weapon_ba_rifle_243_mod_02')
        ws.source_combo.setCurrentIndex(ws.source_combo.findData(PISTOL))
        self.idle()
        self.assertEqual(ws.current_entry().arme.source, PISTOL)
        self.assertIn(DAMAGE, self.tuning_rows(), ws.tuning_note.text())
        ws.move_entry(-1)
        self.assertEqual([w.arme.source for w in ws.mf.armes], [PISTOL, RIFLE])
        ws.remove_entry()
        self.assertEqual([w.arme.source for w in ws.mf.armes], [RIFLE])

    def test_problems_block_build(self):
        ws = self.ws
        self.add(RIFLE)
        self.assertTrue(ws.build_button.isEnabled())
        ws.name_edit.setText(PISTOL)
        self.assertIn('already exists in the game', ws.problems_label.text())
        self.assertFalse(ws.build_button.isEnabled())
        ws.name_edit.setText('equipment_weapon_ba_rifle_243_ok_01')
        self.assertEqual(ws.problems_label.text(), '')
        ws.tuning_table.item(self.tuning_rows().index(DAMAGE), 2).setText('beaucoup')
        self.assertIn('is not a number', ws.problems_label.text())
        self.assertFalse(ws.build_button.isEnabled())

    def test_custom_weapon(self):
        ws = self.ws
        model = modele_glb(self.tmp / 'Mon Fusil.glb')
        path = self.tmp / 'c.cotwmod.json'
        ws.ask_save_path = lambda: str(path)
        ws.ask_model_path = lambda: str(model)
        self.assertTrue(ws.select_game_item(RIFLE))
        self.assertTrue(ws.add_custom())                  # enregistre d'abord le mod
        self.idle()
        self.assertEqual(len(self.errors), 1)             # le message qui le dit
        self.errors.clear()
        w = ws.current_entry()
        self.assertEqual(w.fiche, 'mon_fusil.json')
        self.assertEqual((ws.model_edit.text(), ws.body_edit.text(), ws.prefix_edit.text()),
                         ('Mon Fusil.glb', 'mon_fusil', 'mon_fusil'))
        self.assertEqual(ws.problems_label.text(), '')
        ws.check_model()
        self.idle()
        self.assertIn('canon: material metal, bone Reference', ws.report_view.toPlainText())
        ws.price_check.setChecked(True)
        ws.price_spin.setValue(77)
        ws.muzzle_z_edit.setText('-0,7')
        self.assertTrue(ws.mod_save())
        fiche = AM.lire_fiche(self.tmp / 'mon_fusil.json')            # la ligne de commande la lit
        self.assertEqual((fiche.arme.source, fiche.arme.nom, fiche.arme.prix, fiche.corps.z_bouche),
                         (RIFLE, NEW, 77, -0.7))
        self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['weapons'], [{'sheet': 'mon_fusil.json'}])
        self.assertTrue(ws.mod_open(str(path)))
        self.assertEqual(ws.price_spin.value(), 77)
        self.assertFalse(ws.dirty)
        (self.tmp / 'textures').mkdir()                   # un fichier qui n'est pas une geometrie : Build s'arrete
        np.savez(self.tmp / 'vide.npz', rien=np.zeros(1))
        ws.model_edit.setText('vide.npz')
        ws.textures_edit.setText('textures')
        ws.output_edit.setText(str(self.tmp / 'sortie'))
        ws.build()
        self.idle()
        self.assertIn('not a weapon geometry', self.errors.pop())
        self.assertFalse((self.tmp / 'sortie' / 'dropzone').exists())
        ws.model_edit.setText('absent.glb')
        self.assertIn('3D model not found', ws.problems_label.text())
        self.assertFalse(ws.build_button.isEnabled())

    def test_ammunition_and_sights_of_another_weapon(self):
        from PySide6.QtCore import Qt
        ws = self.ws
        items = {it.name: it for it in ws.catalogue.weapons}      # le projet demo n'a pas de listes de compatibilite
        items[RIFLE].listed_by = ['equipment_ammo_243_sp_01']
        items[PISTOL].listed_by = ['equipment_ammo_243_pt_01', 'equipment_sight_scope_01', 'equipment_sight_iron_x_01']
        self.add(RIFLE)
        ws._combo_select(ws.lender_combo, PISTOL)
        ws.add_ammo_button.click()
        ws.add_sights_button.click()
        rows = lambda: [ws.items_list.item(r) for r in range(ws.items_list.count())]
        self.assertEqual([i.data(Qt.UserRole) for i in rows()],
                         ['equipment_ammo_243_sp_01', 'equipment_ammo_243_pt_01', 'equipment_sight_scope_01'])
        self.assertIn(PISTOL, rows()[1].text())
        rows()[0].setCheckState(Qt.Unchecked)                     # que les balles de l'autre arme
        self.assertEqual(ws.problems_label.text(), '')
        ws._combo_select(ws.zeroing_combo, PISTOL)
        arme = ws.current_entry().arme
        self.assertEqual((arme.munitions_de, arme.lunettes_de, arme.zerotage_de, arme.incompatibles),
                         ([PISTOL], [PISTOL], PISTOL, ['equipment_ammo_243_sp_01']))
        rows()[1].setCheckState(Qt.Unchecked)
        self.assertIn('No ammunition fits', ws.problems_label.text())
        ws.drop_lent_button.click()
        self.assertEqual((arme.munitions_de, arme.lunettes_de, arme.incompatibles),
                         ([], [], ['equipment_ammo_243_sp_01']))
        self.assertEqual(ws.items_list.count(), 1)

    def test_animations_and_player_gestures_of_a_custom_weapon(self):
        from PySide6.QtWidgets import QTableWidgetItem
        ws = self.ws
        self.add(RIFLE)
        tab = ws.editor_tabs.indexOf(ws.animations_editor)
        self.assertFalse(ws.editor_tabs.isTabEnabled(tab))          # une copie garde les animations de la source
        model = modele_glb(self.tmp / 'arme.glb')
        path = self.tmp / 'e.cotwmod.json'
        ws.ask_save_path = lambda: str(path)
        ws.ask_model_path = lambda: str(model)
        self.assertTrue(ws.select_game_item(RIFLE))
        self.assertTrue(ws.add_custom())
        self.idle()
        self.errors.clear()
        self.assertTrue(ws.editor_tabs.isTabEnabled(tab))
        ed = ws.animations_editor

        def fill(table, row, *cells, first=0):
            for c, value in enumerate(cells, first):
                table.setItem(row, c, QTableWidgetItem(value))

        ed._add_row(ed.instead_table)
        fill(ed.instead_table, 0, 'reload_a', 'reload_b')
        ed._add_row(ed.speed_table)
        fill(ed.speed_table, 0, 'ANIM_TO_RELOAD', '0,5', '0.2')
        ed._add_rule(ed.rules_table)
        ed.rules_table.cellWidget(0, 0).setCurrentIndex(1)
        fill(ed.rules_table, 0, 'elmer_*_to_reload, autre', '', '', '0.8', 'fp_weapon_to_aim=0.5', first=1)
        self.assertEqual(ws.problems_label.text(), '')
        self.assertTrue(ws.mod_save())
        fiche = AM.lire_fiche(self.tmp / 'arme.json')               # la ligne de commande la lit
        self.assertEqual((fiche.animations.a_la_place, fiche.animations.reglages),
                         ({'reload_a': 'reload_b'}, {'ANIM_TO_RELOAD': {'vitesse': 0.5, 'fondu': 0.2}}))
        self.assertEqual(fiche.joueur.retouches, [{'table': 'premiere', 'gestes': ['elmer_*_to_reload', 'autre'],
                                                   'vitesse': 0.8, 'messages': {'fp_weapon_to_aim': 0.5}}])
        self.assertTrue(ws.mod_open(str(path)))                      # relu, puis rien ne change
        ws.entry_list.setCurrentRow(1)
        self.assertEqual(ed.speed_table.item(0, 1).text(), '0.5')
        self.assertEqual(ed.rules_table.cellWidget(0, 0).currentData(), 'premiere')
        self.assertFalse(ws.dirty)
        ed.tracks_edit.setText('absent.npz')
        self.assertIn('tracks file not found', ws.problems_label.text())
        ed.tracks_edit.setText('')
        fill(ed.rules_table, 0, 'vite', first=4)
        self.assertIn('rate of fire', ws.problems_label.text())
        fill(ed.rules_table, 0, '', first=4)
        fill(ed.rules_table, 0, '', first=5)
        self.assertIn('no effect', ws.problems_label.text())
        ed.rules_table.selectRow(0)
        ed._remove_row(ed.rules_table)
        self.assertEqual(ws.problems_label.text(), '')
        self.assertNotIn('joueur', ws.sheet(ws.current_entry()).raw)

    def test_unreadable_sheet(self):
        path = self.tmp / 'd.cotwmod.json'
        path.write_text(json.dumps({'format': CMOD.FORMAT, 'version': CMOD.VERSION, 'name': 'd',
                                    'weapons': [{'sheet': 'absente.json'}]}), encoding='utf-8')
        self.assertTrue(self.ws.mod_open(str(path)))
        self.assertIn('unreadable sheet', self.ws.entry_list.item(0).text())
        self.assertFalse(self.ws.editor_box.isEnabled())
        self.assertFalse(self.ws.build_button.isEnabled())
        self.assertIn('sheet unreadable', self.ws.problems_label.text())

    def test_both_workshops_share_a_mod(self):
        weapons = self.ws
        self.window.ammo_workshop_open()
        ammo = self.ready(self.window.ammo_workshop)
        path = self.tmp / 'e.cotwmod.json'
        ammo.ask_save_path = lambda: str(path)
        ammo.select_game_item(TA.SP)
        ammo.add_from_selected()
        self.assertTrue(ammo.mod_save())
        self.assertTrue(weapons.mod_open(str(path)))
        self.assertIn('1 ammunition', weapons.ammo_note.text())
        self.add(RIFLE)
        self.assertTrue(weapons.mod_save())
        ammo.price_check.setChecked(True)                 # l'atelier de munitions a encore l'ancien fichier
        ammo.price_spin.setValue(12)
        self.assertTrue(ammo.mod_save())
        saved = CMOD.load(path)
        self.assertEqual(([m.prix for m in saved.mod.munitions], [w.arme.nom for w in saved.armes]), ([12], [NEW]))
        weapons.price_check.setChecked(True)
        weapons.price_spin.setValue(34)
        self.assertTrue(weapons.mod_save())
        saved = CMOD.load(path)
        self.assertEqual(([m.prix for m in saved.mod.munitions], [w.arme.prix for w in saved.armes]), ([12], [34]))

    def test_embedded_in_rebuilder_tab(self):
        w = self.window
        self.assertFalse(self.ws.isWindow())
        self.assertTrue(w.weapon_tab.current())
        self.assertTrue(self.ws.isVisible())
        self.add(RIFLE)
        index = w.ui.tabs_rebuilder.indexOf(w.weapon_tab.tab)
        self.assertEqual(w.ui.tabs_rebuilder.tabText(index), 'Weapon Workshop *')
        asked = []
        self.ws.ask_save_changes = lambda: asked.append(1) or 'cancel'
        self.assertFalse(w.weapon_workshop_close())
        self.assertFalse(w.workshops_close())
        self.assertEqual(asked, [1, 1])
        self.assertIs(w.weapon_workshop, self.ws)
        self.ws.ask_save_changes = lambda: 'discard'
        self.assertTrue(w.weapon_workshop_close())
        self.assertIsNone(w.weapon_workshop)
        self.assertEqual(w.ui.tabs_rebuilder.tabText(index), 'Weapon Workshop')
        w.ui.tabs_main.setCurrentWidget(w.ui.tab_deconstructor)
        w.ui.tabs_main.setCurrentWidget(w.ui.tab_rebuilder)   # l'onglet affiche recree l'atelier
        self.assertIsNotNone(w.weapon_workshop)
        self.ws = self.ready(w.weapon_workshop)
        w.mod_merger_open()                                   # le troisieme sous-onglet, meme principe
        self.assertEqual(w.ui.tabs_rebuilder.tabText(w.ui.tabs_rebuilder.currentIndex()), 'Mod Merger')
        self.assertFalse(w.mod_merger.isWindow())
        self.assertFalse(w.mod_merger.merge_button.isEnabled())


if __name__ == '__main__':
    unittest.main()
