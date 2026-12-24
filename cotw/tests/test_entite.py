#!/usr/bin/env python3
"""
Tests de cotw/sarc.py (lecture, ecriture, aller-retour), cotw/entite.py (copie d'une entite .ee) et de
l'option --entite-propre de cloner_munition.py sur un faux projet DECA (vrai scan).

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_entite.py
"""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'recherche'))
import _projet  # noqa: E402,F401
import adf_ecriture as AE  # noqa: E402
import adf_fabrique as F  # noqa: E402
import adf_minimal as AM  # noqa: E402
import cloner_munition as C  # noqa: E402
import entite as E  # noqa: E402
import faux_projet  # noqa: E402
import sarc as S  # noqa: E402
import sarc_dump as SD  # noqa: E402
import sarc_roundtrip as SR  # noqa: E402
import test_separateurs as TS  # noqa: E402
import deca.ff_rtpc_write as W  # noqa: E402
from deca.ff_rtpc import k_type_objid, k_type_str, k_type_u32  # noqa: E402

SRC = 'equipment_ammo_243_sp_01'
NEW = 'equipment_ammo_243_test_01'
DIR = 'editor/entities/hp_weapons/ammunition/rifles/'
LINK = 'models/hp_ammunition/rifles/bullet_243.modelc'


OBJECT_ID = 0xffff946e7fff1bc6


def epe(name: str) -> bytes:
    """Comme le .epe reel de la .243 SP : tuning_file designe le fichier source ".ammotune", sans le c."""
    obj = W.make_node('item', [
        W.make_prop('item_id', k_type_str, name.encode()),
        W.make_prop('tuning_file', k_type_str, (DIR + name + '.ammotune').encode()),
        W.make_prop('item_hash', k_type_u32, W.name_hash(name)),
        W.make_prop('_object_id', k_type_objid, OBJECT_ID),
        W.make_prop('model', k_type_str, LINK.encode())])
    return TS.S.rtpc_bytes(W.make_node(0, [], [obj]))


def tuning_name(name: str) -> str:
    """Nom d'instance d'un .ammotunec du jeu : nom du fichier source tronque a 31 caracteres."""
    return (name + '.ammotune')[:31]


def entity(name: str, version: int = 2, tuning: str = 'minimal') -> bytes:
    """tuning='minimal' : ADF d'adf_minimal (instance "sheet", le nom de l'objet dans un champ) ; 'jeu' : reglage
    a la disposition du jeu, instance nommee d'apres le fichier source."""
    tune = AM.build([(name, 1, 2)], [3]) if tuning == 'minimal' else F.ammotune(tuning_name(name))
    data, _ = S.build(S.Sarc(version, [
        S.Entry(DIR + name + '.epe', epe(name), 0),
        S.Entry(DIR + name + '.ammotunec', tune, 0),   # ADF valide : le scan le lit
        S.Entry(LINK, None, 1234)]))
    return data


def decode(data: bytes):
    import io
    from deca.ff_adf import Adf
    from deca.file import ArchiveFile
    a = Adf()
    a.deserialize(ArchiveFile(io.BytesIO(data[AE.adf_base(data):])))
    return a


class TestSarc(unittest.TestCase):
    def test_parse_build_round_trip_v2_v3(self):
        for version in (2, 3):
            data = entity(SRC, version)
            s = S.parse(data)
            self.assertEqual(s.version, version)
            self.assertEqual([e.path for e in s.entries], [DIR + SRC + '.epe', DIR + SRC + '.ammotunec', LINK])
            self.assertTrue(s.entries[2].is_link)
            self.assertEqual(s.entries[2].length, 1234)
            r = S.roundtrip(data)
            self.assertTrue(r.identical, r.detail)

    def test_roundtrip_detects_other_alignment_and_padding(self):
        data = bytearray(entity(SRC))
        s = S.parse(bytes(data))
        self.assertEqual(S.roundtrip(bytes(data) + b'\0' * 12).category, 'fin')
        # deplacer la 2e entree de 16 octets plus loin (alignement different de celui de DECA)
        second = s.entries[1]
        moved = bytearray(data[:second.offset]) + b'\0' * 16 + data[second.offset:]
        # reecrire l'offset de la 2e entree dans le repertoire v2 : en-tete 16 octets, puis entrees
        pos = 16
        for i, e in enumerate(s.entries):
            n = struct.unpack_from('<I', moved, pos)[0]
            if i == 1:
                struct.pack_into('<I', moved, pos + 4 + n, second.offset + 16)
            pos += 4 + n + 8
        r = S.roundtrip(bytes(moved))
        self.assertEqual(r.category, 'decalage')
        self.assertIn('.ammotunec', r.detail)

    def test_not_a_sarc(self):
        with self.assertRaises(S.ESarc):
            S.parse(b'RTPC' + b'\0' * 20)

    def test_no_entry_crosses_a_block(self):
        bloc = 4096
        archive = S.Sarc(2, [S.Entry('a/{}.bin'.format(i), bytes([i]) * 1500, 1500) for i in range(9)])
        archive.entries.insert(1, S.Entry('a/lien.bin', None, 77))
        data, offsets = S.build(archive, bloc)
        self.assertTrue(all(o // bloc == (o + 1499) // bloc for o in offsets if o))
        self.assertEqual(sum(S.verifier_chargement(data, bloc)), 10)
        self.assertEqual([e.data for e in S.parse(data).entries], [e.data for e in archive.entries])
        # rangee pour de plus grands blocs, la meme archive ferait planter le jeu
        with self.assertRaisesRegex(S.ESarc, 'cheval'):
            S.verifier_chargement(S.build(archive, 1 << 20)[0], bloc)

    def test_an_entry_may_end_exactly_on_a_block(self):
        bloc, debut = 4096, S.build(S.Sarc(2, [S.Entry('a.bin', b'x', 1), S.Entry('b.bin', b'x', 1)]))[1][0]
        juste = S.Entry('a.bin', bytes(bloc - debut), bloc - debut)
        data, offsets = S.build(S.Sarc(2, [juste, S.Entry('b.bin', b'x', 1)]), bloc)
        self.assertEqual(offsets, [debut, bloc])
        self.assertEqual(S.verifier_chargement(data, bloc), [1, 1])

    def test_an_entry_larger_than_a_block_is_refused(self):
        with self.assertRaisesRegex(S.ESarc, 'depasse'):
            S.build(S.Sarc(2, [S.Entry('a.bin', bytes(5000), 5000)]), 4096)


class TestEntity(unittest.TestCase):
    def test_clone_entity(self):
        out, renames, report = E.clone_entity(entity(SRC), SRC, NEW)
        s = S.parse(out)
        self.assertEqual([e.path for e in s.entries], [DIR + NEW + '.epe', DIR + NEW + '.ammotunec', LINK])
        self.assertTrue(s.entries[2].is_link)
        tree = W.rtpc_from_bytes(s.entries[0].data)
        obj = tree.root_node.child_table[0]
        self.assertEqual(W.node_get_prop(obj, 'item_id').data, NEW.encode())
        self.assertEqual(W.node_get_prop(obj, 'tuning_file').data, (DIR + NEW + '.ammotune').encode())
        new_id = W.node_get_prop(obj, '_object_id').data
        self.assertNotEqual(new_id, OBJECT_ID)
        self.assertEqual(new_id >> 48, OBJECT_ID >> 48)                       # 0xffff garde
        self.assertEqual(new_id, E.new_object_id(OBJECT_ID, NEW))             # reproductible
        self.assertEqual(W.node_get_prop(obj, 'item_hash').data, W.name_hash(NEW))
        self.assertEqual(W.node_get_prop(obj, 'model').data, LINK.encode())   # ressource partagee : intacte
        self.assertEqual(s.entries[1].data, S.parse(entity(SRC)).entries[1].data)   # ADF recopie a l'identique
        self.assertEqual(len(renames), 2)
        self.assertTrue(any('item_id' not in line and '->' in line for line in report))
        # l'ADF recopie cite encore la source en texte : signale ; le .epe corrige ne cite plus rien
        warnings = [line for line in report if 'ATTENTION' in line]
        self.assertEqual(len(warnings), 1, report)
        self.assertIn(DIR + NEW + '.ammotunec', warnings[0])
        self.assertIn('texte "{}" x1'.format(SRC), warnings[0])

    def test_residual_citations_hash(self):
        payload = b'\0\0' + struct.pack('<I', W.name_hash(SRC)) + b'\0' * 7 + struct.pack('<I', W.name_hash(SRC))
        self.assertEqual(E.residual_citations(payload, SRC, {}), ['hash32 de "{}" (0x{:08x}) x2'.format(SRC, W.name_hash(SRC))])
        path = DIR + SRC + '.ammotunec'
        payload = struct.pack('<I', W.name_hash((DIR + SRC + '.ammotune').replace('/', '\\')))
        self.assertEqual(len(E.residual_citations(payload, SRC, {path: path.replace(SRC, NEW)})), 1)
        self.assertEqual(E.residual_citations(b'rien', SRC, {path: 'x'}), [])

    def test_tuning_instance_renamed(self):
        src = S.parse(entity(SRC, tuning='jeu')).entries[1].data
        self.assertEqual(AE.instance_names(src), [tuning_name(SRC)])          # "equipment_ammo_243_sp_01.ammotu"
        out, _renames, report = E.clone_entity(entity(SRC, tuning='jeu'), SRC, NEW)
        tune = S.parse(out).entries[1].data
        self.assertEqual(AE.instance_names(tune), [tuning_name(NEW)])         # "equipment_ammo_243_test_01.ammo"
        self.assertEqual(len(tuning_name(NEW)), 31)
        a, b = decode(src), decode(tune)
        self.assertEqual(AE.normalize(AE.plain_values(a)), AE.normalize(AE.plain_values(b)))   # valeurs gardees
        self.assertEqual(b.table_instance[0].name_hash, W.name_hash(tuning_name(NEW)))
        AE.verify_chain(b, tune, 0, exact=True)
        self.assertEqual(len(tune), len(src))       # meme longueur de nom : meme taille
        self.assertIn('"{}" -> "{}"'.format(tuning_name(SRC), tuning_name(NEW)), '\n'.join(report))
        self.assertEqual([line for line in report if 'ATTENTION' in line], [])   # plus aucune citation de la source
        # deux copies : trois reglages de noms distincts
        out2, _r, _rep = E.clone_entity(entity(SRC, tuning='jeu'), SRC, 'equipment_ammo_243_test_02')
        names = {tuning_name(SRC), AE.instance_names(tune)[0], AE.instance_names(S.parse(out2).entries[1].data)[0]}
        self.assertEqual(len(names), 3)

    def test_tuning_instance_rules(self):
        # nom court : non tronque, taille du fichier changee, controle de la disposition
        short = F.ammotune('equipment_ammo_45c_01.ammotune')
        out, changes = E.patch_adf(short, DIR + 'equipment_ammo_45c_01.ammotunec',
                                   DIR + 'equipment_ammo_45c_test_01.ammotunec', 'equipment_ammo_45c_01', 'equipment_ammo_45c_test_01')
        self.assertEqual(AE.instance_names(out), ['equipment_ammo_45c_test_01.ammo'])
        self.assertEqual(len(out), len(short) + 1)        # 30 -> 31 caracteres
        E.verify_adf_rename(short, out, 'x')
        # exception du jeu (equipment_ammo_22_hp_01 : ".ammot") : le nom de l'objet y est remplace
        odd = F.ammotune('equipment_ammo_22_hp_01.ammot')
        out, _c = E.patch_adf(odd, DIR + 'equipment_ammo_22_hp_01.ammotunec', DIR + 'equipment_ammo_22_hp_02.ammotunec',
                              'equipment_ammo_22_hp_01', 'equipment_ammo_22_hp_02')
        self.assertEqual(AE.instance_names(out), ['equipment_ammo_22_hp_02.ammot'])
        # nom d'instance sans rapport avec la source : garde
        other = F.ammotune('reglage_commun')
        self.assertEqual(E.patch_adf(other, DIR + SRC + '.ammotunec', DIR + NEW + '.ammotunec', SRC, NEW), (other, []))
        # nom long : tronque a 31 caracteres, il redonnerait le nom de la source : refus explicite
        bow = 'equipment_ammo_bh_bow_arrow_420gr_01'
        with self.assertRaisesRegex(E.EEntite, '31'):
            E.patch_adf(F.ammotune(tuning_name(bow)), DIR + bow + '.ammotunec', DIR + bow[:-2] + '02.ammotunec', bow,
                        bow[:-2] + '02')

    def test_rename_instance_refusals(self):
        tune = F.ammotune(tuning_name(SRC))
        with self.assertRaises(AE.EAdfEcriture):          # table des noms au debut du fichier (adf_minimal)
            AE.rename_instance(AM.build([('a', 1, 2)], [3]), 0, 'autre')
        with self.assertRaises(AE.EAdfEcriture):          # nom deja present (nom de type)
            AE.rename_instance(tune, 0, 'AmmunitionTuning')
        with self.assertRaises(AE.EAdfEcriture):          # ancien nom partage avec un type
            AE.rename_instance(F.ammotune('mass'), 0, 'nouveau', reserved=['mass'])
        with self.assertRaises(AE.EAdfEcriture):
            AE.rename_instance(tune, 1, 'nouveau')
        with self.assertRaises(AE.EAdfEcriture):
            AE.rename_instance(tune, 0, 'a\0b')

    def test_verify_detects_tuning_tampering(self):
        out, _renames, _report = E.clone_entity(entity(SRC, tuning='jeu'), SRC, NEW)
        original = S.parse(entity(SRC, tuning='jeu')).entries[1].data
        tune = bytearray(S.parse(out).entries[1].data)
        start = AE.instance_entries(bytes(tune), 0, AE.Header(bytes(tune), 0))[0][1]
        tune[start + 16] ^= 0x40                         # max_range modifie
        with self.assertRaises(E.EEntite):
            E.verify_adf_rename(original, bytes(tune), 'x')

    def test_entity_without_named_entry_refused(self):
        data, _ = S.build(S.Sarc(2, [S.Entry('a/other.epe', epe('x_01'), 0)]))
        with self.assertRaises(E.EEntite):
            E.clone_entity(data, SRC, NEW)


class TestClonerOwnEntity(unittest.TestCase):
    def test_cloner_writes_own_entity_and_points_spawn_to_it(self):
        src = TS.SOLD[1]   # equipment_ammo_762x54r_sp_01
        new = 'equipment_ammo_762x54r_test_01'
        with tempfile.TemporaryDirectory(prefix='cotw_entite_') as root:
            project = faux_projet.build_fake_project(root, [
                ('settings/hp_settings/equipment_data.bin', TS.equipment_data()),
                ('settings/spawn_ammunition_defs.bin', TS.spawn_defs()),
                (DIR + src + '.ee', entity(src))])
            out = Path(root) / 'mod'
            C.main([project, '--source', src, '--nom', new, '--prix', '77', '--entite-propre', '--sortie', str(out)])
            ee = out / 'dropzone' / Path(DIR + new + '.ee')
            self.assertTrue(ee.is_file())
            s = S.parse(ee.read_bytes())
            self.assertEqual(W.node_get_prop(W.rtpc_from_bytes(s.entries[0].data).root_node.child_table[0], 'item_id').data,
                             new.encode())
            spawn = W.rtpc_from_bytes((out / 'dropzone' / 'settings' / 'spawn_ammunition_defs.bin').read_bytes())
            _, entry = C.find_item(spawn.root_node, new, C.H_SPAWN_NAME)
            self.assertEqual(W.node_get_prop(entry, C.H_ENTITY).data, (DIR + new + '.ee').replace('/', '\\').encode())
            report = (out / 'rapport_clonage.txt').read_text(encoding='utf-8')
            self.assertIn('entree renommee', report)
            # reglage a la disposition du jeu : instance renommee par le cloneur
            src2, new2 = TS.SOLD[0], 'equipment_ammo_308_test_01'      # equipment_ammo_308_pt_01
            out3 = Path(root) / 'mod3'
            with tempfile.TemporaryDirectory(prefix='cotw_entite_jeu_') as root2:
                project2 = faux_projet.build_fake_project(root2, [
                    ('settings/hp_settings/equipment_data.bin', TS.equipment_data()),
                    ('settings/spawn_ammunition_defs.bin', TS.spawn_defs()),
                    (DIR + src2 + '.ee', entity(src2, tuning='jeu'))])
                C.main([project2, '--source', src2, '--nom', new2, '--entite-propre', '--sortie', str(out3)])
            tune = S.parse((out3 / 'dropzone' / Path(DIR + new2 + '.ee')).read_bytes()).entries[1].data
            self.assertEqual(AE.instance_names(tune), [tuning_name(new2)])
            report = (out3 / 'rapport_clonage.txt').read_text(encoding='utf-8')
            self.assertIn('instance ADF 0', report)
            self.assertNotIn('ATTENTION', report)
            # variante de diagnostic : copie a l'identique sous un nouveau chemin
            out2 = Path(root) / 'mod2'
            C.main([project, '--source', src, '--nom', new, '--entite-copie', '--sortie', str(out2)])
            self.assertEqual((out2 / 'dropzone' / Path(DIR + new + '.ee')).read_bytes(), entity(src))
            with self.assertRaises(SystemExit):
                C.main([project, '--source', src, '--nom', new, '--entite-copie', '--entite-propre', '--sortie', str(out2)])
            # outils de lecture sur le meme projet
            rt = Path(root) / 'rt.md'
            SR.main([project, '--out', str(rt)])
            self.assertIn("Identiques à l'octet près : 1 / 1", rt.read_text(encoding='utf-8'))
            dump = Path(root) / 'dump.md'
            SD.main([project, DIR + src + '.ee', '--rtpc', '--out', str(dump)])
            text = dump.read_text(encoding='utf-8')
            self.assertIn('| 2 | `{}` | 1234 | lien |'.format(LINK), text)
            self.assertIn('"{}"'.format(src), text)            # item_id affiche dans le .epe


if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    unittest.main(verbosity=2)
