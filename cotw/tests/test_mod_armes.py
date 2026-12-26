#!/usr/bin/env python3
"""
Tests des armes dans les fichiers de mod (construire_mod.py, cle "weapons") : lecture et ecriture, construction sur le
projet demo (plusieurs armes, avec des munitions, des changements d'objets), arme maison decrite par sa fiche.

L'entite de la Ranger du projet demo n'a pas de reglage de tir : celle de test_cloner_arme.py la remplace.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_mod_armes.py
"""
import contextlib
import dataclasses
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
# Au niveau du module : en mode spawn, les processus du scan reimportent ce fichier (substitut zugbruecke).
import _projet  # noqa: E402,F401
import numpy as np  # noqa: E402
import demo_projet  # noqa: E402
import arme_maison as AM  # noqa: E402
import cloner_arme as CA  # noqa: E402
import cloner_munition as CM  # noqa: E402
import construire_mod as CMOD  # noqa: E402
import corps_arme as CO  # noqa: E402
import stringlookup as SL  # noqa: E402
import test_cloner_arme as TCA  # noqa: E402
import deca.ff_rtpc_write as W  # noqa: E402

RIFLE = TCA.WEAPON
SP = 'equipment_ammo_243_sp_01'
UNE, DEUX = 'equipment_weapon_ba_rifle_243_une_01', 'equipment_weapon_ba_rifle_243_deux_01'


def arme(nom, **kw):
    d = {'source': RIFLE, 'name': nom, 'rail': False, 'display_name': {'all': nom.upper(), 'fr': nom + ' FR'}}
    d.update(kw)
    return d


def mod(weapons=(), ammo=(), **kw):
    d = {'format': 'cotwed-mod', 'version': 1, 'name': 'essai', 'weapons': list(weapons), 'ammo': list(ammo)}
    d.update(kw)
    return d


class TestFormat(unittest.TestCase):
    COMPLETE = {'source': RIFLE, 'name': UNE, 'price': 8000, 'label': 'x', 'display_name': {'all': 'A', 'fr': 'B'},
                'description': {'all': 'C'}, 'fields': {'locked': '1'}, 'tuning': {'damage': '260'},
                'compatible_items': [SP], 'incompatible_items': ['equipment_sight_scope_4x32_01'], 'tags': ['a', 'b'],
                'shop_stats': False, 'stats_from': RIFLE, 'stats': {'zoom': '2'}, 'stats_own_cells': True,
                'sights': False, 'rail': False, 'icon': 'i.png', 'sound_from': RIFLE, 'fire_rate': 0.9,
                'animation_modifier': 'MOD_WEAPON_X'}

    def test_every_key_survives_a_round_trip(self):
        mf = CMOD.from_dict(mod([self.COMPLETE, {'sheet': 'f/a.json', 'converted_textures': 'f/drop'}]))
        out = CMOD.to_dict(mf)
        self.assertEqual(out['weapons'][0], self.COMPLETE)
        self.assertEqual(out['weapons'][1], {'sheet': 'f/a.json', 'converted_textures': 'f/drop'})
        self.assertEqual(CMOD.to_dict(CMOD.from_dict(out)), out)
        a = mf.armes[0].arme
        self.assertEqual((a.nom, a.cadence, a.son_de, a.stats, a.lunettes), (UNE, 0.9, RIFLE, False, False))

    def test_a_mod_without_weapons_is_written_as_before(self):
        self.assertNotIn('weapons', CMOD.to_dict(CMOD.from_dict(mod())))

    def test_refusals(self):
        for bad in ({'source': RIFLE}, dict(self.COMPLETE, inconnue=1), dict(self.COMPLETE, rail='non'),
                    dict(self.COMPLETE, fire_rate='vite'), dict(self.COMPLETE, price=-1),
                    {'sheet': 'a.json', 'price': 3}):
            with self.assertRaises(CMOD.EMod, msg=str(bad)):
                CMOD.from_dict(mod([bad]))

    def test_paths_follow_a_mod_saved_elsewhere(self):
        with tempfile.TemporaryDirectory() as d:
            mf = CMOD.from_dict(mod([{'sheet': 'f/a.json'}, arme(UNE, icon='i.png')]), Path(d) / 'ici')
            CMOD.rebase_weapon_paths(mf, Path(d))
            self.assertEqual(mf.armes[0].fiche, 'ici/f/a.json')
            self.assertEqual(mf.armes[1].arme.icone, 'ici/i.png')


class TestConstruction(unittest.TestCase):
    """Sur le projet demo : un vrai projet DECA, seules l'entite de la Ranger et les fiches sont des fixtures."""

    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix='cotwed_mod_armes_'))
        with contextlib.redirect_stdout(io.StringIO()):
            project = str(demo_projet.build(cls.root / 'demo').parent)
        cls.vfs = _projet.open_project(project)
        read = _projet.read_by_path
        cls.patch = mock.patch.object(_projet, 'read_by_path', lambda vfs, v: TCA.entity_bytes() if v == TCA.EE
                                      else read(vfs, v))
        cls.patch.start()

    @classmethod
    def tearDownClass(cls):
        cls.patch.stop()
        cls.vfs.db_conn.close()
        shutil.rmtree(cls.root, ignore_errors=True)

    def build(self, d, folder=None):
        return CMOD.construire(self.vfs, CMOD.from_dict(d, folder))

    def rows(self, result, category):
        tree = W.rtpc_from_bytes(dict(result.fichiers)[CM.EQUIPMENT_DATA])
        return {bytes(W.node_get_prop(c, CM.H_NAME).data).decode(): c
                for c in W.node_get_child(tree.root_node, W.name_hash(category)).child_table}

    def texts(self, result, lang):
        vue = SL.Vue(dict(result.fichiers)[SL.STRING_IDS])
        pairs = dict(vue.pairs(SL.language_index(lang)))
        return lambda key: vue.text(pairs[SL.key_hash(key)])

    def test_two_weapons_and_an_ammunition_in_one_pass(self):
        ammo = {'source': SP, 'name': 'equipment_ammo_243_essai_01', 'display_name': {'all': 'BALLE ESSAI'}}
        result = self.build(mod([arme(UNE, price=10), arme(DEUX, price=20)], [ammo],
                                witness_prices={RIFLE: 4321}))
        paths = result.chemins()
        self.assertEqual(len(paths), len(set(paths)))
        self.assertEqual(paths[-1], SL.STRING_IDS)
        weapons = self.rows(result, 'weapons')
        for name, price in ((UNE, 10), (DEUX, 20)):
            self.assertIn(TCA.EE.replace(RIFLE, name), paths)
            self.assertEqual(struct_price(weapons[name]), price)
        self.assertEqual(struct_price(weapons[RIFLE]), 4321)
        # le changement d'objet est fait avant les copies : elles n'ont pas de prix donne par lui, mais partent de lui
        ammos = self.rows(result, 'ammo')
        for name in (SP, 'equipment_ammo_243_essai_01'):    # la munition copiee apres les armes les recoit
            _, entries = CM.compat_entries(ammos[name])
            names = [bytes(W.node_get_prop(e, CM.H_EQUIPMENT_NAME).data).decode() for e in entries]
            self.assertIn(UNE, names, name)
            self.assertIn(DEUX, names, name)
        text = self.texts(result, 'fr')
        self.assertEqual(text(UNE + '_name'), UNE + ' FR')
        self.assertEqual(text(DEUX + '_name'), DEUX + ' FR')
        self.assertEqual(text('equipment_ammo_243_essai_01_name'), 'BALLE ESSAI')
        self.assertEqual(sum(line.startswith('string_ids : cles ajoutees') for line in result.rapport), 1)
        self.assertFalse([line for line in result.rapport if 'cotwed_mod_' in line and 'demo' not in line])

    def test_weapons_only_and_a_copy_of_a_weapon_of_the_mod(self):
        result = self.build(mod([arme(UNE), arme(DEUX, source=UNE, display_name=None)],
                                changes=[{'item': RIFLE, 'field': 'cash_price', 'value': '77'}]))
        weapons = self.rows(result, 'weapons')
        self.assertEqual(struct_price(weapons[RIFLE]), 77)
        self.assertEqual(struct_price(weapons[DEUX]), 77)
        self.assertEqual(self.texts(result, 'en')(UNE + '_name'), UNE.upper())
        self.assertEqual(result.dependances, [])
        tuning = TCA.FOLDER + '/tuning/' + DEUX + '.wtunec'       # la copie d'une copie a son propre reglage
        entries = CA.E.S.parse(dict(result.fichiers)[TCA.EE.replace(RIFLE, DEUX)]).entries
        self.assertIn(tuning, [e.path for e in entries])

    def test_refusals_name_the_weapon(self):
        with self.assertRaisesRegex(CMOD.EMod, 'plusieurs fois'):
            self.build(mod([arme(UNE), arme(UNE)]))
        with self.assertRaisesRegex(CM.EClone, UNE):
            self.build(mod([arme(UNE, source='equipment_weapon_absente_01')]))
        with self.assertRaisesRegex(CMOD.EMod, 'assets'):
            self.build(mod([arme(UNE)], assets='.'), self.root / 'demo')

    def test_a_weapon_described_by_its_sheet(self):
        folder = self.root / 'fiche'
        (folder / 'textures').mkdir(parents=True, exist_ok=True)
        np.savez(folder / 'geo.npz', rien=np.zeros(1))
        (folder / 'a.json').write_text(json.dumps({
            'arme': {'source': RIFLE, 'nom': UNE, 'nom_affiche': ['FICHE'], 'rail': False},
            'corps': {'nom': 'essai', 'prefixe': 'essai'}, 'geometrie': 'geo.npz', 'textures': 'textures'}))
        seen = {}

        def fabriquer(vfs, weapon, corps, geo, textures, base, etape, animations, joueur, textes):
            seen.update(corps=corps.nom, geo=sorted(geo), textures=textures)
            res = CA.construire(vfs, dataclasses.replace(weapon), base, etape, textes)
            return res

        with mock.patch.object(AM, 'fabriquer', fabriquer), \
                mock.patch.object(CO, 'convertir_textures', lambda corps, dossier, geo: {'t': dossier.name.encode()}):
            result = self.build(mod([{'sheet': 'a.json'}]), folder)
        self.assertEqual(seen, {'corps': 'essai', 'geo': ['rien'], 'textures': {'t': b'textures'}})
        self.assertEqual(self.texts(result, 'en')(UNE + '_name'), 'FICHE')
        mf = CMOD.from_dict(mod([{'sheet': 'a.json'}]), folder)
        self.assertEqual(CMOD.noms_armes(mf), [(UNE, {'all': 'FICHE'})])
        with self.assertRaisesRegex(CMOD.EMod, 'fiche'):
            self.build(mod([{'sheet': 'absente.json'}]), folder)

    def test_the_save_reader_knows_the_weapons_of_a_mod(self):
        import sauvegarde as SV
        from noms import hash32
        path = self.root / 'essai.cotwmod.json'
        path.write_text(json.dumps(mod([arme(UNE)])), encoding='utf-8')
        catalogue = SV.Index()
        self.assertEqual(catalogue.ajouter_mod(path), 1)
        self.assertEqual(catalogue.objets[hash32(UNE)].nom_affiche, UNE.upper())


def struct_price(node) -> int:
    value = W.node_get_prop(node, CM.H_PRICE).data
    return value if isinstance(value, int) else int.from_bytes(bytes(value), 'little')


if __name__ == '__main__':
    unittest.main()
