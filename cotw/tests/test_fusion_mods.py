#!/usr/bin/env python3
"""
Tests de la fusion de mods (fusion_mods.py) et de l'onglet Mod Merger : arbres RTPC, listes de compatibilite, archives
SARC, octets, puis deux mods de munitions construits sur le projet demo.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_fusion_mods.py
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import _projet  # noqa: E402,F401
import test_atelier as TA  # noqa: E402
import test_cloner_arme as TC  # noqa: E402
import cloner_arme as CA  # noqa: E402
import cloner_munition as CM  # noqa: E402
import construire_mod as CMOD  # noqa: E402
import fusion_mods as FM  # noqa: E402
import sarc as S  # noqa: E402
import deca.ff_rtpc_write as W  # noqa: E402
from aide_qt import wait_until  # noqa: E402

WEAPON = TC.WEAPON
EQ = 'settings/hp_settings/equipment_data.bin'
APP = None
AMMO = TA.TestBuild.AMMO_88


def tearDownModule():
    TA.Demo.cleanup()


def clone(orig: bytes, nom: str) -> bytes:
    tree = W.rtpc_from_bytes(orig)
    CA.clone_equipment_arme(tree, WEAPON, nom)
    CA.ajouter_compatibilite(tree, WEAPON, nom)
    return W.rtpc_to_binary(tree)


def fusionner(orig: dict, **mods):
    return FM.fusionner(list(mods.items()), orig.get)


class TestRtpc(unittest.TestCase):
    def setUp(self):
        self.orig = TC.equipment_with_sights()

    def test_two_weapons_that_take_the_same_free_numbers(self):
        a, b = 'equipment_weapon_ba_rifle_243_a_01', 'equipment_weapon_ba_rifle_243_b_01'
        res = fusionner({EQ: self.orig}, A={EQ: clone(self.orig, a)}, B={EQ: clone(self.orig, b)})
        self.assertEqual(res.conflits, [])
        tree = W.rtpc_from_bytes(dict(res.fichiers)[EQ])
        for nom in (a, b):
            self.assertEqual(sorted(CA.objets_compatibles(tree, nom)),
                             sorted(CA.objets_compatibles(tree, WEAPON)))
            CM.find_item(tree.root_node, nom, CM.H_NAME)

    def test_the_same_value_changed_twice(self):
        def price(value):
            tree = W.rtpc_from_bytes(self.orig)
            _p, item = CM.find_item(tree.root_node, WEAPON, CM.H_NAME)
            W.node_add_prop(item, W.make_prop(0x1234, 1, value))
            return W.rtpc_to_binary(tree)

        res = fusionner({EQ: self.orig}, A={EQ: price(11)}, B={EQ: price(22)})
        self.assertEqual(len(res.conflits), 1)
        self.assertEqual(dict(res.fichiers)[EQ], price(22))          # le dernier l'emporte
        res = fusionner({EQ: self.orig}, A={EQ: price(11)}, B={EQ: self.orig})
        self.assertEqual((dict(res.fichiers)[EQ], res.conflits), (price(11), []))


class TestOtherFiles(unittest.TestCase):
    def test_archive_entries(self):
        def archive(**entries):
            out, _o = S.build(S.Sarc(2, [S.Entry(k.replace('_', '.'), v, len(v)) for k, v in entries.items()]))
            return out

        orig = archive(a_ban=b'aaaa', b_ban=b'bbbb')
        res = fusionner({'e.ee': orig}, A={'e.ee': archive(a_ban=b'AAAA', b_ban=b'bbbb', c_ban=b'cccc')},
                        B={'e.ee': archive(a_ban=b'aaaa', b_ban=b'BBBB', d_ban=b'dddd')})
        self.assertEqual(res.conflits, [])
        entries = {e.path: e.data for e in S.parse(dict(res.fichiers)['e.ee']).entries}
        self.assertEqual(entries, {'a.ban': b'AAAA', 'b.ban': b'BBBB', 'c.ban': b'cccc', 'd.ban': b'dddd'})

    def test_bytes_of_a_table(self):
        orig = b' FDA' + bytes(12)
        res = fusionner({'x.bin': orig}, A={'x.bin': orig[:5] + b'\x01' + orig[6:]},
                        B={'x.bin': orig[:9] + b'\x02' + orig[10:]})
        self.assertEqual(res.conflits, [])
        data = dict(res.fichiers)['x.bin']
        self.assertEqual((data[5], data[9]), (1, 2))

    def test_what_cannot_be_mixed(self):
        res = fusionner({'t.ddsc': b'0000'}, A={'t.ddsc': b'1111', 'n.ddsc': b'new'}, B={'t.ddsc': b'2222'})
        self.assertEqual(dict(res.fichiers), {'t.ddsc': b'2222', 'n.ddsc': b'new'})
        self.assertEqual(len(res.conflits), 1)
        with self.assertRaises(FM.EFusion):
            FM.fusionner([('A', {})], {}.get)


class TestDemoProject(TA.Tmp):
    """Deux mods de munitions, construits separement, fusionnes par l'onglet."""

    @classmethod
    def setUpClass(cls):
        global APP
        from PySide6.QtWidgets import QApplication
        APP = QApplication.instance() or QApplication([])
        cls.project = TA.Demo.get()

    def build(self, name: str, ammo: str) -> Path:
        mod = TA.write_mod(self.tmp / (name + '.cotwmod.json'),
                           [dict(AMMO, name=ammo)])
        TA.run_cli(CMOD.main, [self.project, mod, '--sortie', self.tmp / name])
        return self.tmp / name

    def test_merger_tab(self):
        from deca_gui.mod_merger import ModMerger
        a = self.build('a', 'equipment_ammo_243_aaaa_01')
        b = self.build('b', 'equipment_ammo_243_bbbb_01')
        merger = ModMerger(self.project)
        errors = []
        merger.error_dialog = errors.append
        self.assertFalse(merger.merge_button.isEnabled())
        self.assertTrue(merger.add_mod(str(a)))
        self.assertTrue(merger.add_mod(str(b)))
        merger.move_mod(-1)
        self.assertEqual(merger.folders(), [str(b), str(a)])
        merger.output_edit.setText(str(a))
        merger.merge()
        self.assertEqual(errors, ['The output folder cannot be one of the mods.'])
        errors.clear()
        merger.output_edit.setText(str(self.tmp / 'merged'))
        merger.merge()
        self.assertTrue(wait_until(lambda: not merger.task_running(), 120))
        self.assertEqual(errors, [])
        self.assertIn('No conflict', merger.report_view.toPlainText())
        files = TA.files_of(self.tmp / 'merged')
        tree = W.rtpc_from_bytes(files[EQ])
        for nom in ('equipment_ammo_243_aaaa_01', 'equipment_ammo_243_bbbb_01'):
            CM.find_item(tree.root_node, nom, CM.H_NAME)
            self.assertTrue(any(p.endswith(nom + '.ee') for p in files))
        from deca_gui import cotw_tools
        _cmod, _cm, _kat, _projet_, sl, _xls = cotw_tools.modules()
        texts = sl.Vue(files[sl.STRING_IDS])
        for nom in ('equipment_ammo_243_aaaa_01', 'equipment_ammo_243_bbbb_01'):
            self.assertIn('BALLES DE TEST 88 .243', texts.texts(nom + '_name'))


if __name__ == '__main__':
    unittest.main()
