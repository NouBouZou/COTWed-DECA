#!/usr/bin/env python3
"""
Tests de cotw/cloner_arme.py sur des fichiers synthetiques qui reproduisent la structure observee dans COTW :
equipment_data.bin (munitions qui nomment les armes), spawn_weapon_defs.bin, entite d'arme (SARC avec son .epe
RTPC et son .wtunec ADF embarque).

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_cloner_arme.py
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import adf_fabrique as F  # noqa: E402
import armetune as AR  # noqa: E402
import cloner_arme as CA  # noqa: E402
import cloner_munition as CM  # noqa: E402
import test_cloner_munition as T  # noqa: E402
import deca.ff_rtpc_write as W  # noqa: E402
from deca.ff_rtpc import Rtpc, k_type_str  # noqa: E402

WEAPON = 'equipment_weapon_ba_rifle_243_01'
NEW = 'equipment_weapon_ba_rifle_243_test_01'
FOLDER = 'editor/entities/hp_weapons/weapon_rifles_01'
EE = FOLDER + '/' + WEAPON + '.ee'
TUNING = FOLDER + '/tuning/weapon_rifles_243.wtune'
DAMAGE = 'bullet_weapon[0].tuning.base_tuning.damage'


def epe_bytes(tuning_text=TUNING):
    r = Rtpc()
    r.version = 2
    node = T.raw_node(0x1234, [W.make_prop('name', k_type_str, WEAPON.encode()),
                               W.make_prop('tuning_file', k_type_str, tuning_text.encode())])
    r.root_node = T.raw_node(0, [], [node])
    return W.rtpc_to_binary(r)


def entity_bytes(embed_tuning=True, tuning_text=TUNING):
    S = CA.E.S
    entries = [S.Entry(FOLDER + '/' + WEAPON + '.epe', epe_bytes(tuning_text), 0),
               S.Entry('animations/hp_weapons/rifle_ba_243_01/w001_reload.ban', b'WXYZ' * 8, 0),
               S.Entry('effects/textures/smoke.ddsc', None, 5592560)]
    if embed_tuning:
        entries.append(S.Entry(FOLDER + '/tuning/weapon_rifles_243.wtunec', F.armetune(), 0))
    entries = [S.Entry(e.path, e.data, len(e.data) if e.data is not None else e.length) for e in entries]
    out, _ = S.build(S.Sarc(2, entries))
    return out


def spawn_weapons():
    def entry(name, path):
        return T.raw_node(W.name_hash(name), [
            W.make_prop(CM.H_SPAWN_NAME, k_type_str, name.encode()),
            W.make_prop(CM.H_TAGS, k_type_str, (name + ',rifle,weapon').encode()),
            W.make_prop(CM.H_ENTITY, k_type_str, path.replace('/', '\\').encode()),
            W.make_prop('debug', k_type_str, b'Weapon')])
    entries = [entry(WEAPON, EE), entry('equipment_weapon_ba_rifle_308_01', EE.replace('243', '308'))]
    r = Rtpc()
    r.version = 2
    r.root_node = T.raw_node(0, [], [T.raw_node(0x83647b76, [], [T.raw_node(0x0b621fb6, [], sorted(
        entries, key=lambda c: c.name_hash))])])
    return W.rtpc_to_binary(r)


def tuning_of(entity: bytes, path: str) -> bytes:
    s = CA.E.S.parse(entity)
    return next(e.data for e in s.entries if e.path == path)


class TestEquipment(unittest.TestCase):
    def setUp(self):
        self.orig = T.equipment_tree()
        self.tree = W.rtpc_from_bytes(self.orig)

    def test_clone_weapon_row(self):
        parent, item, report = CA.clone_equipment_arme(self.tree, WEAPON, NEW)   # la ligne de la fixture n'a ni note ni prix
        self.assertEqual(parent.name_hash, CM.H_WEAPONS)
        self.assertEqual(item.name_hash, W.name_hash(NEW))
        self.assertEqual(bytes(W.node_get_prop(item, CM.H_NAME).data).decode(), NEW)

    def test_refuses_an_ammo(self):
        with self.assertRaises(CA.EClone):
            CA.clone_equipment_arme(self.tree, T.SRC, NEW)

    def test_compat_added_to_every_item_that_lists_the_source(self):
        n, lines = CA.ajouter_compatibilite(self.tree, WEAPON, NEW)
        self.assertEqual(n, 1)   # seule equipment_ammo_243_sp_01 liste la Ranger dans la fixture
        _, ammo = CM.find_item(self.tree.root_node, T.SRC, CM.H_NAME)
        _, entries = CM.compat_entries(ammo)
        self.assertIn(NEW, [CA._name_of(e) for e in entries])
        self.assertEqual(len(entries), 4)
        _, other = CM.find_item(self.tree.root_node, 'equipment_ammo_308_pt_01', CM.H_NAME)
        self.assertNotIn(NEW, [CA._name_of(e) for e in CM.compat_entries(other)[1]])

    def test_compat_restricted_and_unknown_refused(self):
        with self.assertRaises(CA.EClone):
            CA.ajouter_compatibilite(self.tree, WEAPON, NEW, ['equipment_ammo_308_pt_01'])
        n, _ = CA.ajouter_compatibilite(self.tree, WEAPON, NEW, [T.SRC])
        self.assertEqual(n, 1)

    def test_compat_twice_refused(self):
        CA.ajouter_compatibilite(self.tree, WEAPON, NEW)
        with self.assertRaises(CA.EClone):
            CA.ajouter_compatibilite(self.tree, WEAPON, NEW)

    def test_verification_accepts_the_addition_and_catches_other_changes(self):
        _, item, _ = CA.clone_equipment_arme(self.tree, WEAPON, NEW)
        n, _ = CA.ajouter_compatibilite(self.tree, WEAPON, NEW)
        out = W.rtpc_to_binary(self.tree)
        CA.verifier_equipment(self.orig, out, item.name_hash, NEW, n)
        _, ammo = CM.find_item(self.tree.root_node, 'equipment_ammo_308_pt_01', CM.H_NAME)
        CM.set_u32(ammo, CM.H_PRICE, 1, 'prix')
        with self.assertRaises(CA.EClone):
            CA.verifier_equipment(self.orig, W.rtpc_to_binary(self.tree), item.name_hash, NEW, n)
        with self.assertRaises(CA.EClone):
            CA.verifier_equipment(self.orig, out, item.name_hash, NEW, n + 1)


class TestEntite(unittest.TestCase):
    def test_own_tuning_renamed_and_epe_points_to_it(self):
        src = entity_bytes()
        out, report = CA.cloner_entite(src, WEAPON, NEW, {DAMAGE: '260'})
        s = CA.E.S.parse(out)
        paths = [e.path for e in s.entries]
        self.assertIn(FOLDER + '/tuning/' + NEW + '.wtunec', paths)
        self.assertNotIn(FOLDER + '/tuning/weapon_rifles_243.wtunec', paths)
        epe = next(e for e in s.entries if e.path.endswith('.epe'))
        self.assertEqual(CA._tuning_text(epe.data), FOLDER + '/tuning/' + NEW + '.wtune')
        values, _ = AR.lire(tuning_of(out, FOLDER + '/tuning/' + NEW + '.wtunec'))
        self.assertEqual(values[DAMAGE], 260)

    def test_source_entity_and_other_entries_untouched(self):
        src = entity_bytes()
        before = CA.E.S.parse(src)
        out, _ = CA.cloner_entite(src, WEAPON, NEW, {})
        after = CA.E.S.parse(out)
        self.assertEqual(len(before.entries), len(after.entries))
        by_path = {e.path: e for e in after.entries}
        ban = by_path['animations/hp_weapons/rifle_ba_243_01/w001_reload.ban']
        self.assertEqual(ban.data, b'WXYZ' * 8)
        link = by_path['effects/textures/smoke.ddsc']
        self.assertTrue(link.is_link)
        self.assertEqual(link.length, 5592560)
        self.assertEqual(src, entity_bytes())   # entree : jamais modifiee

    def test_no_change_keeps_the_tuning_values(self):
        src = entity_bytes()
        out, _ = CA.cloner_entite(src, WEAPON, NEW, {})
        old, _ = AR.lire(tuning_of(src, FOLDER + '/tuning/weapon_rifles_243.wtunec'))
        new, _ = AR.lire(tuning_of(out, FOLDER + '/tuning/' + NEW + '.wtunec'))
        self.assertEqual(old, new)

    def test_refusals(self):
        with self.assertRaises(CA.EClone):   # reglage non embarque
            CA.cloner_entite(entity_bytes(embed_tuning=False), WEAPON, NEW, {})
        with self.assertRaises(CA.EClone):   # champ inconnu
            CA.cloner_entite(entity_bytes(), WEAPON, NEW, {'pas_un_champ': '1'})
        with self.assertRaises(CA.EClone):   # extension inattendue
            CA.cloner_entite(entity_bytes(tuning_text=FOLDER + '/tuning/x.txt'), WEAPON, NEW, {})


class TestConstruire(unittest.TestCase):
    def test_end_to_end_on_a_dropzone_base(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            for v, data in ((CM.EQUIPMENT_DATA, T.equipment_tree()), (CM.SPAWN_WEAPON, spawn_weapons()), (EE, entity_bytes())):
                (base / Path(v)).parent.mkdir(parents=True, exist_ok=True)
                (base / Path(v)).write_bytes(data)
            res = CA.construire(None, CA.Arme(WEAPON, NEW, reglages={DAMAGE: '300'}), base)
            self.assertEqual(res.chemins(), [CM.EQUIPMENT_DATA, CM.SPAWN_WEAPON, EE.replace(WEAPON, NEW)])
            sp = W.rtpc_from_bytes(dict(res.fichiers)[CM.SPAWN_WEAPON])
            _, item = CM.find_item(sp.root_node, NEW, CM.H_SPAWN_NAME)
            self.assertEqual(bytes(W.node_get_prop(item, CM.H_ENTITY).data).decode(), EE.replace(WEAPON, NEW).replace('/', '\\'))
            with self.assertRaises(CA.EClone):   # deuxieme passage sur le meme nom
                for v, data in res.fichiers[:2]:
                    (base / Path(v)).write_bytes(data)
                CA.construire(None, CA.Arme(WEAPON, NEW), base)

    def test_name_checks(self):
        with self.assertRaises(CA.EClone):
            CA.Arme(WEAPON, WEAPON).valider()
        with self.assertRaises(CA.EClone):
            CA.Arme(WEAPON, 'nom avec espace').valider()


if __name__ == '__main__':
    unittest.main()
