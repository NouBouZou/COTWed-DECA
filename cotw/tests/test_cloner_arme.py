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
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import adf_fabrique as F  # noqa: E402
import armetune as AR  # noqa: E402
import cloner_arme as CA  # noqa: E402
import cloner_munition as CM  # noqa: E402
import test_cloner_munition as T  # noqa: E402
import texture_fabrique as TF  # noqa: E402
import deca.ff_rtpc_write as W  # noqa: E402
from deca.ff_rtpc import Rtpc, k_type_str, k_type_u32  # noqa: E402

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

    def test_copy_of_a_reward_locked_item_is_unlocked(self):
        def item(valeur):
            return T.raw_node(1, [W.make_prop(CM.field_hash('locked'), k_type_u32, valeur)])

        def verrou(noeud):
            return W.node_get_prop(noeud, CM.field_hash('locked')).data

        ferme = item(0)
        self.assertEqual(len(CM.debloquer(ferme, [], WEAPON)), 1)
        self.assertEqual(verrou(ferme), 1)
        for valeur, specs in ((1, []), (3, []), (0, ['locked=0'])):
            noeud = item(valeur)
            self.assertEqual(CM.debloquer(noeud, specs, WEAPON), [])
            self.assertEqual(verrou(noeud), valeur)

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

    def test_an_incompatible_item_is_left_out(self):
        with self.assertRaisesRegex(CA.EClone, 'equipment_ammo_308_pt_01'):          # ne liste pas la source
            CA.ajouter_compatibilite(self.tree, WEAPON, NEW, sauf=['equipment_ammo_308_pt_01'])
        n, _ = CA.ajouter_compatibilite(W.rtpc_from_bytes(self.orig), WEAPON, NEW, sauf=[T.SRC])
        self.assertEqual(n, 0)
        with self.assertRaisesRegex(CA.EClone, 'both compatible'):
            CA.Arme(WEAPON, NEW, compatibles=[T.SRC], incompatibles=[T.SRC]).valider()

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


def equipment_with_sights():
    """Fixture de munitions et d'armes, plus une categorie sights dont la liste de compatibilite est faite de
    proprietes texte compatibility_<i> = nom de l'arme (forme observee dans le jeu)."""
    r = W.rtpc_from_bytes(T.equipment_tree())

    def sight(name, weapons):
        props = [W.make_prop(CM.H_NAME, k_type_str, name.encode())]
        compat = T.raw_node(CM.H_COMPAT, [W.make_prop(CM.compat_key(i), k_type_str, w.encode())
                                          for i, w in enumerate(weapons)] + [T.none_prop()])
        return T.raw_node(W.name_hash(name), props, [compat])

    sights = T.raw_node(W.name_hash('sights'), [], sorted(
        [sight('equipment_sight_a', [WEAPON, 'equipment_weapon_ba_rifle_308_01']),
         sight('equipment_sight_b', ['equipment_weapon_ba_rifle_308_01'])], key=lambda c: c.name_hash))
    root = r.root_node
    root.child_table = sorted(root.child_table + [sights], key=lambda c: c.name_hash)
    root.child_map = {c.name_hash: c for c in root.child_table}
    root.child_count = len(root.child_table)
    return W.rtpc_to_binary(r)


class TestSights(unittest.TestCase):
    def setUp(self):
        self.orig = equipment_with_sights()
        self.tree = W.rtpc_from_bytes(self.orig)

    def compat_props(self, name):
        _, item = CM.find_item(self.tree.root_node, name, CM.H_NAME)
        compat = W.node_get_child(item, CM.H_COMPAT)
        return [bytes(p.data).decode() for p in compat.prop_table if p.type == k_type_str]

    def test_sight_that_lists_the_source_gets_the_new_weapon(self):
        _, item, _ = CA.clone_equipment_arme(self.tree, WEAPON, NEW)
        n, lines = CA.ajouter_compatibilite(self.tree, WEAPON, NEW)
        self.assertEqual(n, 2)   # la munition 243_sp et la lunette a
        self.assertIn(NEW, self.compat_props('equipment_sight_a'))
        self.assertNotIn(NEW, self.compat_props('equipment_sight_b'))
        self.assertEqual(self.compat_props('equipment_sight_a')[:2], [WEAPON, 'equipment_weapon_ba_rifle_308_01'])
        CA.verifier_equipment(self.orig, W.rtpc_to_binary(self.tree), item.name_hash, NEW, n)

    def test_a_sight_made_for_the_source_is_left_out(self):
        _, item, _ = CA.clone_equipment_arme(self.tree, WEAPON, NEW)
        n, _ = CA.ajouter_compatibilite(self.tree, WEAPON, NEW, sauf=['equipment_sight_a'])
        self.assertEqual(n, 1)
        self.assertNotIn(NEW, self.compat_props('equipment_sight_a'))
        CA.verifier_equipment(self.orig, W.rtpc_to_binary(self.tree), item.name_hash, NEW, n)

    def test_twice_refused(self):
        CA.ajouter_compatibilite(self.tree, WEAPON, NEW)
        with self.assertRaises(CA.EClone):
            CA.ajouter_compatibilite(self.tree, WEAPON, NEW)

    def test_restricted_to_a_sight(self):
        n, _ = CA.ajouter_compatibilite(self.tree, WEAPON, NEW, ['equipment_sight_a'])
        self.assertEqual(n, 1)
        self.assertNotIn(NEW, [CA._name_of(e) for e in CM.compat_entries(
            CM.find_item(self.tree.root_node, T.SRC, CM.H_NAME)[1])[1]])


class TestLending(unittest.TestCase):
    """Munitions et lunettes prises a une autre arme : la source est la .308, la preteuse la .243."""
    OTHER = 'equipment_weapon_ba_rifle_308_01'

    def setUp(self):
        self.orig = equipment_with_sights()
        self.tree = W.rtpc_from_bytes(self.orig)

    def names(self, weapon):
        return sorted(CA.objets_compatibles(self.tree, weapon))

    def test_items_of_the_source_and_of_the_lenders(self):
        own, other = self.names(self.OTHER), self.names(WEAPON)
        arme = CA.Arme(self.OTHER, NEW, munitions_de=[WEAPON], lunettes_de=[WEAPON])
        _, item, _ = CA.clone_equipment_arme(self.tree, self.OTHER, NEW)
        n, lines, vues = CA.compatibilites(self.tree, arme)
        self.assertEqual(self.names(NEW), sorted(set(own) | set(other)))
        self.assertEqual(n, len(set(own) | set(other)))
        self.assertEqual(vues, {})                  # la lunette a est deja celle de la source
        self.assertTrue(any(l.endswith('(from {})'.format(WEAPON)) for l in lines))
        CA.verifier_equipment(self.orig, W.rtpc_to_binary(self.tree), item.name_hash, NEW, n)

    def test_a_lent_sight_keeps_the_place_it_has_on_its_lender(self):
        arme = CA.Arme(WEAPON, NEW, lunettes_de=[self.OTHER], incompatibles=['equipment_sight_a'])
        _, _lines, vues = CA.compatibilites(self.tree, arme)
        self.assertEqual(vues, {'equipment_sight_b': self.OTHER})
        self.assertNotIn('equipment_sight_a', self.names(NEW))

    def test_refusals(self):
        for arme, message in ((CA.Arme(WEAPON, NEW, munitions_de=['equipment_weapon_x']), 'no ammunition to lend'),
                              (CA.Arme(WEAPON, NEW, lunettes_de=[self.OTHER], incompatibles=['nothing']), 'do not list')):
            with self.assertRaisesRegex(CA.EClone, message):
                CA.compatibilites(W.rtpc_from_bytes(self.orig), arme)
        with self.assertRaisesRegex(CA.EClone, 'from itself'):
            CA.Arme(WEAPON, NEW, zerotage_de=NEW).valider()

    def test_mod_file_keys(self):
        import construire_mod as CMOD
        d = {'source': WEAPON, 'name': NEW, 'ammo_from': [self.OTHER], 'sights_from': [self.OTHER],
             'zeroing_from': self.OTHER, 'cartridges_from': self.OTHER}
        w = CMOD.arme_from_dict(d, 0)
        self.assertEqual((w.arme.munitions_de, w.arme.cartouches_de), ([self.OTHER], self.OTHER))
        out = CMOD.arme_to_dict(w)
        self.assertEqual({k: out[k] for k in d}, d)


def attach_rows(data: bytes):
    adf = AR.AT.decode(data)
    ed = CA.AR.AE.InstanceEditor(adf, data, 0)
    return CA._weapon_rows(ed, adf.table_instance_full_values[0].value['Weapons'])[0]


class TestAttache(unittest.TestCase):
    def test_new_weapon_row_is_a_copy_of_the_source_row_with_its_own_key(self):
        data = F.attachtune()
        out, lines = CA.ajouter_attache(data, WEAPON, NEW)
        old, new = attach_rows(data), attach_rows(out)
        self.assertEqual(len(new), len(old) + 1)
        self.assertEqual(new[:len(old)], old)
        added = new[-1]
        self.assertEqual(added[4:], old[0][4:])   # decalages et os de la source
        self.assertEqual(int.from_bytes(added[:4], 'little'), W.name_hash(NEW))

    def test_refusals(self):
        data = F.attachtune()
        with self.assertRaises(CA.EClone):
            CA.ajouter_attache(data, 'equipment_weapon_inconnue', NEW)
        out, _ = CA.ajouter_attache(data, WEAPON, NEW)
        with self.assertRaises(CA.EClone):
            CA.ajouter_attache(out, WEAPON, NEW)

    def test_scope_entity_only_changes_its_attachtunec(self):
        S = CA.E.S
        path = 'editor/entities/hp_weapons/sights/rifle_red_dot_01/equipment_sight_rifle_red_dot_01.attachtunec'
        entries = [S.Entry(path, F.attachtune(), 0), S.Entry('models/x.modelc', b'MODEL' * 5, 0),
                   S.Entry('effects/textures/t.ddsc', None, 777)]
        entries = [S.Entry(e.path, e.data, len(e.data) if e.data is not None else e.length) for e in entries]
        ee, _ = S.build(S.Sarc(2, entries))
        out, lines = CA.attacher_lunette(ee, WEAPON, NEW)
        a, b = S.parse(ee).entries, S.parse(out).entries
        self.assertEqual([e.path for e in a], [e.path for e in b])
        self.assertEqual(b[1].data, b'MODEL' * 5)
        self.assertTrue(b[2].is_link)
        self.assertEqual(len(attach_rows(b[0].data)), len(attach_rows(a[0].data)) + 1)

    def test_scope_without_attachtunec_refused(self):
        S = CA.E.S
        ee, _ = S.build(S.Sarc(2, [S.Entry('models/x.modelc', b'MODEL', 5)]))
        with self.assertRaises(CA.EClone):
            CA.attacher_lunette(ee, WEAPON, NEW)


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
            res = CA.construire(None, CA.Arme(WEAPON, NEW, reglages={DAMAGE: '300'}, stats=False, rail=False), base)
            self.assertEqual(res.chemins(), [CM.EQUIPMENT_DATA, CM.SPAWN_WEAPON, EE.replace(WEAPON, NEW)])
            sp = W.rtpc_from_bytes(dict(res.fichiers)[CM.SPAWN_WEAPON])
            _, item = CM.find_item(sp.root_node, NEW, CM.H_SPAWN_NAME)
            self.assertEqual(bytes(W.node_get_prop(item, CM.H_ENTITY).data).decode(), EE.replace(WEAPON, NEW).replace('/', '\\'))
            with self.assertRaises(CA.EClone):   # deuxieme passage sur le meme nom
                for v, data in res.fichiers[:2]:
                    (base / Path(v)).write_bytes(data)
                CA.construire(None, CA.Arme(WEAPON, NEW, stats=False, rail=False), base)

    def test_a_listed_sight_that_the_game_never_spawns_is_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            for v, data in ((CM.EQUIPMENT_DATA, equipment_with_sights()), (CM.SPAWN_WEAPON, spawn_weapons()),
                            (CA.SPAWN_SIGHT, spawn_weapons()), (EE, entity_bytes())):
                (base / Path(v)).parent.mkdir(parents=True, exist_ok=True)
                (base / Path(v)).write_bytes(data)
            res = CA.construire(None, CA.Arme(WEAPON, NEW, stats=False, rail=False), base)
            self.assertEqual(res.chemins(), [CM.EQUIPMENT_DATA, CM.SPAWN_WEAPON, EE.replace(WEAPON, NEW)])
            self.assertTrue(any('equipment_sight_a' in x and 'nothing to place' in x for x in res.rapport))

    def test_a_rail_whose_entity_the_game_does_not_have_keeps_only_its_entry(self):
        rails = T.raw_node(0, [], [T.raw_node(W.name_hash(WEAPON + '_rail_01'), [W.make_prop(CM.H_SPAWN_NAME, k_type_str, (WEAPON + '_rail_01').encode()),
                                                  W.make_prop(CM.H_ENTITY, k_type_str, b'editor\\x\\' +
                                                              (WEAPON + '_rail_01.ee').encode()),
                                                  T.none_prop()])])
        arbre = W.rtpc_from_bytes(spawn_weapons())
        arbre.root_node = rails
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            for v, data in ((CM.EQUIPMENT_DATA, T.equipment_tree()), (CM.SPAWN_WEAPON, spawn_weapons()),
                            (CA.SPAWN_SIGHT, W.rtpc_to_binary(arbre)), (EE, entity_bytes())):
                (base / Path(v)).parent.mkdir(parents=True, exist_ok=True)
                (base / Path(v)).write_bytes(data)
            with mock.patch.object(_projet, 'read_by_path', side_effect=SystemExit('ERROR: absent')):
                res = CA.construire(None, CA.Arme(WEAPON, NEW, stats=False, lunettes=False), base)
            self.assertEqual(res.chemins(),
                             [CM.EQUIPMENT_DATA, CM.SPAWN_WEAPON, EE.replace(WEAPON, NEW), CA.SPAWN_SIGHT])
            self.assertTrue(any('does not exist in the game' in x for x in res.rapport))

    def test_name_checks(self):
        with self.assertRaises(CA.EClone):
            CA.Arme(WEAPON, WEAPON).valider()
        with self.assertRaises(CA.EClone):
            CA.Arme(WEAPON, 'nom avec espace').valider()


ICON_OLD = 'textures/ui/items/weapons/' + WEAPON + '_alpha.ddsc'
ICON_NEW = 'textures/ui/items/weapons/' + NEW + '_alpha.ddsc'


def equipment_with_icon() -> bytes:
    tree = W.rtpc_from_bytes(T.equipment_tree())
    _, item = CM.find_item(tree.root_node, WEAPON, CM.H_NAME)
    item.prop_table.append(W.make_prop('display_icon', k_type_str, ICON_OLD.replace('/', '\\').encode()))
    item.prop_table.sort(key=lambda p: p.name_hash)
    return W.rtpc_to_binary(tree)


class TestIcone(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.modele = TF.icone_ddsc()
        for v, data in ((CM.EQUIPMENT_DATA, equipment_with_icon()), (CM.SPAWN_WEAPON, spawn_weapons()),
                        (EE, entity_bytes()), (ICON_OLD, self.modele)):
            (self.base / Path(v)).parent.mkdir(parents=True, exist_ok=True)
            (self.base / Path(v)).write_bytes(data)

    def tearDown(self):
        self.tmp.cleanup()

    def arme(self, **kw):
        return CA.Arme(WEAPON, NEW, stats=False, rail=False, **kw)

    def display_icon(self, res):
        tree = W.rtpc_from_bytes(dict(res.fichiers)[CM.EQUIPMENT_DATA])
        out = {}
        for name in (WEAPON, NEW):
            _, item = CM.find_item(tree.root_node, name, CM.H_NAME)
            out[name] = bytes(W.node_get_prop(item, CM.H_DISPLAY_ICON).data).decode()
        return out

    def test_icon_made_from_an_image(self):
        from PIL import Image
        png = self.base / 'arme.png'
        Image.fromarray(TF.cartouches(128, 64), 'RGBA').save(str(png))
        res = CA.construire(None, self.arme(icone=str(png)), self.base)
        self.assertIn(ICON_NEW, res.chemins())
        icons = self.display_icon(res)
        self.assertEqual(icons[NEW], ICON_NEW.replace('/', '\\'))
        self.assertEqual(icons[WEAPON], ICON_OLD.replace('/', '\\'))      # la source garde la sienne
        data = dict(res.fichiers)[ICON_NEW]
        self.assertEqual(data[:128], self.modele[:128])
        self.assertEqual(len(data), len(self.modele))

    def test_icon_copied_from_another_item(self):
        res = CA.construire(None, self.arme(icone_de=WEAPON), self.base)
        self.assertEqual(dict(res.fichiers)[ICON_NEW], self.modele)
        self.assertEqual(self.display_icon(res)[NEW], ICON_NEW.replace('/', '\\'))

    def test_without_option_the_icon_is_kept(self):
        res = CA.construire(None, self.arme(), self.base)
        self.assertNotIn(ICON_NEW, res.chemins())
        self.assertEqual(self.display_icon(res)[NEW], ICON_OLD.replace('/', '\\'))

    def test_refusals(self):
        with self.assertRaises(CA.EClone):
            self.arme(icone='a.png', icone_de=WEAPON).valider()
        with self.assertRaises(CA.EClone):
            CA.construire(None, self.arme(icone=str(self.base / 'absente.png')), self.base)


class TestSonEtCadence(unittest.TestCase):
    """Champs son_de et cadence de la fiche, sur un dropzone de base (structures de arme_animee.py)."""

    def setUp(self):
        import animations_arme as AA
        import arme_animee as A
        self.A, self.AA = A, AA
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.autre = 'equipment_weapon_ba_rifle_308_01'
        fichiers = {CM.EQUIPMENT_DATA: T.equipment_tree(), CM.SPAWN_WEAPON: spawn_weapons(), EE: A.entite(),
                    EE.replace('243', '308'): A.entite(A.epe(tir=A.AUTRE), guids=(A.AUTRE,)),
                    AA.FP: A.table_joueur(), AA.TP: A.table_joueur()}
        fichiers.update({c: b'vide' for c in AA.CITATIONS + AA.AUTRES_JOUEURS})
        self.poser(fichiers.items())

    def tearDown(self):
        self.tmp.cleanup()

    def poser(self, fichiers):
        for v, data in fichiers:
            (self.base / Path(v)).parent.mkdir(parents=True, exist_ok=True)
            (self.base / Path(v)).write_bytes(data)

    def construire(self, nom=NEW, **kw):
        return CA.construire(None, CA.Arme(WEAPON, nom, stats=False, rail=False, **kw), self.base)

    def test_without_them_nothing_changes(self):
        import son_arme as SON
        res = self.construire()
        self.assertEqual(res.chemins(), [CM.EQUIPMENT_DATA, CM.SPAWN_WEAPON, EE.replace(WEAPON, NEW)])
        ee = dict(res.fichiers)[EE.replace(WEAPON, NEW)]
        self.assertEqual(SON.son_de_tir(ee), self.A.TIR)
        self.assertIn(self.A.COUCHE + '.asb', [e.path for e in CA.E.S.parse(ee).entries])

    def test_sound_of_another_weapon(self):
        import son_arme as SON
        res = self.construire(son_de=self.autre)
        self.assertEqual(len(res.fichiers), 3)
        self.assertEqual(SON.son_de_tir(dict(res.fichiers)[EE.replace(WEAPON, NEW)]), self.A.AUTRE)
        self.assertTrue(any('Shot sound of ' + self.autre in x for x in res.rapport))
        with self.assertRaises(CA.EClone):
            self.construire(son_de='equipment_weapon_inconnue')

    def test_own_cadence_adds_the_two_player_tables(self):
        res = self.construire(cadence=0.5, modificateur='MOD_WEAPON_ESSAI')
        self.assertEqual(res.chemins(), [CM.EQUIPMENT_DATA, CM.SPAWN_WEAPON, EE.replace(WEAPON, NEW), self.AA.FP, self.AA.TP])
        nom = self.AA.nom_animation('UB_RELOAD_CYCLE', ['MOD_WEAPON_ESSAI'])
        self.assertEqual(self.A.vitesses(dict(res.fichiers)[self.AA.TP])[nom], 0.75)

    def test_second_weapon_built_on_the_first_keeps_both(self):
        self.poser(self.construire(cadence=0.5).fichiers)
        v = self.A.vitesses(dict(self.construire(NEW.replace('test', 'autre'), cadence=2.0).fichiers)[self.AA.FP])
        vitesses = [v[self.AA.nom_animation('UB_RELOAD_CYCLE', [m])] for m in (
            self.A.MOD, 'MOD_WEAPON_RIFLE_243_TEST_01', 'MOD_WEAPON_RIFLE_243_AUTRE_01')]
        self.assertEqual(vitesses, [1.5, 0.75, 3.0])

    def test_refusals(self):
        for kw in ({'cadence': 94}, {'cadence': '0.94'}, {'modificateur': 'MOD_WEAPON_ESSAI'}):
            with self.subTest(kw):
                with self.assertRaises(CA.EClone):
                    CA.Arme(WEAPON, NEW, **kw).valider()


if __name__ == '__main__':
    unittest.main()
