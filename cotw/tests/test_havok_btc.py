#!/usr/bin/env python3
"""
Tests des packfiles Havok 2014 (deca.ff_havok : .ban, .bsk, .brd, .navmeshc, .physicsc) et des arbres de
comportement compiles .btc (deca.ff_btc), lus par le fork depuis le 2026-10-09 ; leur detection (ff_determine) ;
leurs vues (arbre Havok, texte de l'onglet Structure). Le routage de l'interface et retyper sont verifies sur le
faux projet de test_formats_l2.py, qui contient un .bsk et un .btc fabriques ici.

Fichiers fabriques par havok_fabrique.py avec la disposition des echantillons du jeu : aucun fichier du jeu n'est
versionne.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_havok_btc.py
"""
import io
import os
import struct
import sys
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import _projet  # noqa: E402,F401  (substitut de zugbruecke hors Windows)
import havok_fabrique as HF  # noqa: E402

import deca.ff_havok as H  # noqa: E402
from deca.ff_btc import Btc, is_btc  # noqa: E402
from deca.ff_determine import determine_file_type_and_size  # noqa: E402
from deca.hashes import hash32_func  # noqa: E402


def determine(data: bytes):
    return determine_file_type_and_size(io.BytesIO(data), len(data), False)[0]


def h32(s):
    return int(hash32_func(s.encode())) & 0xFFFFFFFF


class TestPackfile(unittest.TestCase):
    def setUp(self):
        self.data = HF.skeleton_and_animation(bones=('Root', 'Spine', 'RightShoulder'), parents=(-1, 0, 1))
        self.pf = H.Packfile(self.data)

    def test_header_sections_objects(self):
        pf = self.pf
        self.assertEqual((pf.version, pf.file_version, pf.layout[:2]), ('hk_2014.1.0-r1', 11, (8, 1)))
        self.assertEqual([s.name for s in pf.sections], ['__classnames__', '__types__', '__data__'])
        self.assertEqual([o.class_name for o in pf.objects],
                         ['hkRootLevelContainer', 'hkaAnimationContainer', 'hkaSkeleton',
                          'hkaSplineCompressedAnimation', 'hkaAnimationBinding'])
        self.assertIs(pf.root(), pf.objects[0])
        self.assertTrue(H.is_packfile(self.data))
        self.assertEqual(H.summary_lines(pf)[0], 'Havok packfile hk_2014.1.0-r1 (file version 11), 3 sections, '
                                                 '5 objects')
        sizes = [o.size for o in pf.objects]
        self.assertEqual(sum(sizes), pf.data_section.local_fixups - pf.objects[0].offset)

    def test_root_and_container(self):
        pf = self.pf
        root = H.decode(pf, pf.root())
        v = root['namedVariants'][0]
        self.assertEqual((v['name'], v['className']), ('Animation Container', 'hkaAnimationContainer'))
        self.assertIs(v['variant'], pf.objects[1])
        cont = H.decode(pf, v['variant'])
        self.assertEqual([o.class_name for o in cont['skeletons']], ['hkaSkeleton'])
        self.assertEqual([o.class_name for o in cont['animations']], ['hkaSplineCompressedAnimation'])
        self.assertEqual([o.class_name for o in cont['bindings']], ['hkaAnimationBinding'])
        self.assertEqual(cont['skins'], [])

    def test_skeleton(self):
        sk = H.decode(self.pf, self.pf.objects[2])
        self.assertEqual(sk['name'], 'Reference')
        self.assertEqual([(b['name'], b['parent']) for b in sk['bones']],
                         [('Root', -1), ('Spine', 0), ('RightShoulder', 1)])
        self.assertEqual(sk['bones'][2]['translation'], [2.0, 0.5, 0.0])
        self.assertEqual(sk['bones'][1]['rotation'], [0.0, 0.0, 0.0, 1.0])
        self.assertEqual(sk['bones'][0]['scale'], [1.0, 1.0, 1.0])
        self.assertEqual((sk['referenceFloats'], sk['floatSlots'], sk['partitions']), ([], [], []))

    def test_spline_animation(self):
        an = H.decode(self.pf, self.pf.objects[3])
        self.assertEqual(an['type'], '3 (spline compressed)')
        self.assertAlmostEqual(an['duration'], 1.5)
        self.assertEqual((an['numberOfTransformTracks'], an['numFrames'], an['numBlocks']), (3, 46, 1))
        self.assertAlmostEqual(an['frameDuration'], 1 / 30, places=6)
        self.assertEqual([t['name'] for t in an['annotationTracks']], ['Root', 'Spine', 'RightShoulder'])
        self.assertIsNone(an['extractedMotion'])

    def test_binding_hash16(self):
        """APEX : transformTrackToBoneIndices = hash32(nom de l'os) & 0xFFFF, resolu par les pistes d'annotation."""
        self.assertEqual(HF.bone_hash16('RightShoulder'), 0xee80)          # valeur relevee sur un .ban du jeu
        self.assertEqual(H.bone_hash16('RightArm'), 0xb6cf)
        bi = H.decode(self.pf, self.pf.objects[4])
        self.assertIs(bi['animation'], self.pf.objects[3])
        self.assertEqual(bi['transformTrackToBoneIndices'],
                         [HF.bone_hash16(n) for n in ('Root', 'Spine', 'RightShoulder')])
        self.assertEqual(bi['trackBones'], ['Root', 'Spine', 'RightShoulder'])
        self.assertEqual(bi['blendHint'], 'normal')
        self.assertIsNone(bi['originalSkeletonName'])

    def test_navmesh_and_generic(self):
        pf = H.Packfile(HF.navmesh_and_physics())
        self.assertEqual([o.class_name for o in pf.objects], ['hkRootLevelContainer', 'hkaiNavMesh', 'hkpPhysicsData'])
        root = H.decode(pf, pf.root())
        self.assertEqual([v['className'] for v in root['namedVariants']], ['hkaiNavMesh', 'hkpPhysicsData'])
        nm = H.decode(pf, pf.objects[1])
        self.assertEqual((nm['faces'], nm['edges']), ('1 elements', '3 elements'))
        self.assertEqual(nm['vertices'], '3 elements, bounding box -10.0 0.0 -7.0 to 20.0 2.5 5.0')
        self.assertEqual((nm['faceDataStriding'], nm['edgeDataStriding']), (1, 0))
        ph = H.decode(pf, pf.objects[2])
        self.assertEqual(ph['+0x10'], 'physics_test')
        self.assertTrue(ph['+0x18'].startswith('array: 4 elements'), ph['+0x18'])
        self.assertIs(ph['+0x28'], pf.objects[1])

    def test_rejects(self):
        with self.assertRaises(H.EHavok):
            H.Packfile(b'\0' * 64)
        bad = bytearray(self.data)
        bad[16] = 4                                                          # pointeurs 32 bits : non geres
        with self.assertRaises(H.EHavok):
            H.Packfile(bytes(bad))
        cut = self.data[:0x40 + 0x80]
        with self.assertRaises(Exception):
            H.Packfile(cut)

    def test_determine(self):
        self.assertEqual(determine(self.data), 'h2014')
        self.assertEqual(determine(HF.navmesh_and_physics()), 'h2014')

    def test_tree_view(self):
        from deca_gui.tree_items import havok_tree
        from deca_gui.viewer_havok import havok_text

        def kids(item):
            return item.children()
        top = kids(havok_tree(self.pf, label='rig.bsk: '))
        self.assertTrue(top[0].cols[0].startswith('rig.bsk: Havok packfile hk_2014.1.0-r1'), top[0].cols)
        self.assertIn('section __data__', [c.cols[0] for c in kids(top[0])])
        self.assertEqual([t.cols[0] for t in top[1:]], [o.class_name for o in self.pf.objects])
        skeleton = {c.cols[0]: c for c in kids(top[3])}
        bones = kids(skeleton['bones'])
        self.assertEqual(bones[2].cols[0], '[2] RightShoulder')
        self.assertTrue(bones[2].cols[2].startswith('parent Spine | t 2 0.5 0'), bones[2].cols[2])
        binding = {c.cols[0]: c for c in kids(top[5])}
        tracks = binding['transformTrackToBoneIndices']
        self.assertEqual(tracks.cols[2], 'APEX: hash16 of the bone name (3 resolved)')
        self.assertEqual(kids(tracks)[2].cols[2], '0xee80  RightShoulder')
        self.assertNotIn('trackBones', binding)
        text = havok_text(self.pf)
        self.assertIn('1 x hkaSkeleton', text)
        self.assertIn('hkaAnimationBinding', text.splitlines()[-1])


class TestBtc(unittest.TestCase):
    def test_structure(self):
        data = HF.btc_bytes()
        self.assertTrue(is_btc(len(data), data[:48]))
        b = Btc(data)
        self.assertEqual(b.name, 'intermediate/ai/bts/animals/test_flee.bts')
        self.assertEqual([(p['hash'], p['index'], p['value'], p['offset']) for p in b.params],
                         [(h32('fly_preset'), 0, 7, 0), (h32('flee_distance'), 1, 120, 8)])
        self.assertEqual(b.strings(), ['ROAMING FAILED PATH', 'ACT_CALL'])
        self.assertEqual(len(b.trailer), 0x30)
        lines = b.dump_lines({h32('fly_preset'): 'fly_preset'})
        self.assertEqual(lines[0], 'Behaviour tree (btc version 18): intermediate/ai/bts/animals/test_flee.bts')
        self.assertIn('fly_preset', lines[3])
        self.assertIn('value 7', lines[3])
        self.assertIn(' ? ', lines[4])
        self.assertIn('  ROAMING FAILED PATH', lines)

    def test_without_params(self):
        data = HF.btc_bytes(params=())
        b = Btc(data)
        self.assertEqual(b.params, [])
        self.assertEqual(b.dump_lines()[2], 'parameters: 0')

    def test_rejects(self):
        data = HF.btc_bytes()
        for bad in (data + b'\0', data[:-1], data[:0x2f]):
            self.assertFalse(is_btc(len(bad), bad[:48]))
        wrong = bytearray(data)
        wrong[0] = 0x11
        self.assertFalse(is_btc(len(wrong), bytes(wrong[:48])))
        with self.assertRaises(ValueError):
            Btc(data + b'\0')

    def test_determine(self):
        self.assertEqual(determine(HF.btc_bytes()), 'btc')
        self.assertEqual(determine(HF.btc_bytes(params=())), 'btc')

    def test_structure_view_resolves_names(self):
        from deca_gui.viewer_structure import structure_lines

        class Noms:
            asked = []

            def prefetch(self, hashes):
                self.asked += list(hashes)

            def get(self, h):
                return {h32('flee_distance'): 'flee_distance'}.get(h)
        noms = Noms()
        lines = structure_lines('btc', HF.btc_bytes(), noms)
        self.assertEqual(noms.asked, [h32('fly_preset'), h32('flee_distance')])
        self.assertIn('flee_distance', lines[4])
        self.assertIn(' ? ', lines[3])
        self.assertEqual(structure_lines('btc', HF.btc_bytes())[1].split(';')[0],
                         'code: {} bytes'.format(len(Btc(HF.btc_bytes()).code)))


PROGRAM = [(7, 15, 1, 0), (7, 7, 2, 4), (28, 8, 0, 12), (35, 13, 0xA06E, 0), (48, 0, 0, 0), (25, 0, 11, 8),
           (45, 0, 0, 0)]


class TestBtcStream(unittest.TestCase):
    """Flux d'instructions de 8 octets et tables du code (2026-12-21) : disposition relevee sur les 127 fichiers."""
    IMPORTS = (h32('Sleep'), h32('SetLocomotionType'))

    def build(self, program=PROGRAM, imports=IMPORTS, **kw):
        return HF.btc_bytes(code=HF.btc_code(program, imports), **kw)

    def test_instructions(self):
        data = self.build()
        b = Btc(data)
        ins = b.instructions()
        # the program, then the 0x30-byte block of the header (6 instructions) that ends the stream
        self.assertEqual(len(ins), len(PROGRAM) + 6)
        self.assertEqual([(x.op, x.a, x.b, x.c) for x in ins[:len(PROGRAM)]], PROGRAM)
        self.assertEqual(ins[0].offset, b.stream_start)
        self.assertEqual(ins[1].offset, b.stream_start + 8)
        self.assertEqual(b.stream_start + 8 * len(ins), b.stream_end)
        self.assertEqual(data[ins[-1].offset:ins[-1].offset + 8], struct.pack('<4H', 20, 21, 22, 23))
        self.assertEqual([x.index for x in ins], list(range(len(ins))))
        self.assertEqual(ins[3].immediate, None)
        self.assertEqual(ins[2].immediate, 12)

    def test_tables(self):
        b = Btc(self.build())
        self.assertEqual(b.instruction_count, len(PROGRAM) + 6)
        self.assertEqual(b.imports, list(self.IMPORTS))
        # one body, from the instruction after the 48 to the end of the stream
        self.assertEqual(b.segments, [(8 * 5, 8 * (len(PROGRAM) + 6) - 8 * 5)])
        self.assertEqual(b.hashes()[:4], [h32('fly_preset'), h32('flee_distance')] + list(self.IMPORTS))

    def test_tables_refused_when_they_do_not_fit(self):
        code = bytearray(HF.btc_code(PROGRAM, self.IMPORTS))
        words = list(struct.unpack_from('<16I', code, 0))
        for name, index, value in (('segment table past the stream', 7, 0x4000), ('import table past the stream', 9, 0x4000),
                                   ('count not the stream length', 2, 3)):
            w = list(words)
            w[index] = value
            data = bytearray(code)
            struct.pack_into('<16I', data, 0, *w)
            b = Btc(HF.btc_bytes(code=bytes(data)))
            with self.subTest(name):
                self.assertEqual(len(b.instructions()), len(PROGRAM) + 6)        # the stream itself is still read
                if index == 7:
                    self.assertEqual(b.segments, [])
                elif index == 9:
                    self.assertEqual(b.imports, [])
                else:
                    self.assertIsNone(b.instruction_count)
        # imports that are not (hash, 0, hash, 0): the second copy of the hash differs
        broken = bytearray(code)
        struct.pack_into('<I', broken, words[9] + 8, 0x12345678)
        self.assertEqual(Btc(HF.btc_bytes(code=bytes(broken))).imports, [])
        # segments that do not tile the stream: the size is one instruction short
        gap = bytearray(code)
        struct.pack_into('<I', gap, words[7] + 4, 8 * 3)
        self.assertEqual(Btc(HF.btc_bytes(code=bytes(gap))).segments, [(8 * 5, 8 * 3)])    # one body: nothing to tile with

    def test_stream_ends_at_the_name_without_parameters(self):
        b = Btc(self.build(params=()))
        self.assertEqual(len(b.instructions()), len(PROGRAM) + 6)
        self.assertEqual(b.stream_end, b.header[7])

    def test_dump_lists_tables_and_instructions(self):
        b = Btc(self.build())
        names = {h32('Sleep'): 'Sleep', 0x8 << 16: 'x'}
        lines = b.dump_lines(names)
        self.assertIn('code: {} bytes ({} instructions);'.format(len(b.code), len(PROGRAM) + 6), lines[1])
        self.assertIn('imports (native functions called): 2', lines)
        self.assertIn('  [0] 0x{:08x} Sleep'.format(h32('Sleep')), lines)
        self.assertIn('  [1] 0x{:08x} ?'.format(h32('SetLocomotionType')), lines)
        self.assertIn('bodies: 1 ({} instructions after the prologue)'.format(len(PROGRAM) + 6 - 5), lines)
        at = lines.index('') + 1
        self.assertIn('{} instructions of 8 bytes at 0x{:x}'.format(len(PROGRAM) + 6, b.stream_start), lines[at])
        self.assertEqual(lines[at + 1].split(';')[0].split()[2:], ['op7', '000f', '0001', '0000'])
        self.assertNotIn(';', lines[at + 1])                                     # no note for an opcode nothing is known of
        self.assertTrue(any('op28' in x and '; r8 = 12' in x for x in lines))
        self.assertTrue(any('; body 0: ' in x for x in lines))
        self.assertTrue(any('hypothesis: return' in x for x in lines))
        self.assertNotIn('instruction stream', '\n'.join(b.dump_lines(disassemble=False)))

    def test_hash_loads_are_named(self):
        hsh = h32('threat_level')
        program = [(7, 15, 1, 0), (28, 0, hsh >> 16, hsh & 0xFFFF), (28, 1, 0, 4), (47, 0, 1, 2), (48, 0, 0, 0), (45, 0, 0, 0)]
        b = Btc(self.build(program=program))
        self.assertEqual(b.instructions()[1].immediate, hsh)
        self.assertIn(hsh, b.hashes())
        self.assertNotIn(4, b.hashes())                                          # a small integer is not a hash
        text = '\n'.join(b.dump_lines({hsh: 'threat_level'}))
        self.assertIn('; r0 = 0x{:08x} threat_level'.format(hsh), text)
        self.assertIn('; r1 = 4', text)
        self.assertIn('follows a hash load into r0', text)
        self.assertIn('; r0 = 0x{:08x}\n'.format(hsh), '\n'.join(b.dump_lines()) + '\n')   # unknown name: no trailing space

    def test_calls_and_node_markers_are_noted(self):
        program = [(7, 15, 1, 0), (46, 0x51, 0, 5), (46, 0x41, 0, 0), (1, 1, 14, 7), (46, 0x81, 0, 0), (1, 9, 14, 7),
                   (46, 0x91, 0, 5), (48, 0, 0, 0), (45, 0, 0, 0)]
        b = Btc(self.build(program=program))
        text = '\n'.join(b.disassembly_lines({h32('SetLocomotionType'): 'SetLocomotionType'}))
        for note in ('enters node 5 (depth 1)', 'enters node 0 (depth 2)', 'calls import [1] SetLocomotionType',
                     'leaves node 0 (depth 2)', 'leaves node 5 (depth 1)'):
            self.assertIn('; ' + note, text)
        self.assertEqual(text.count('calls import'), 1)                         # import 9 does not exist: no note
        self.assertIn('calls import [0] 0x{:08x}'.format(h32('Sleep')),
                      '\n'.join(Btc(self.build(program=[(7, 15, 1, 0), (1, 0, 14, 7), (48, 0, 0, 0)])).disassembly_lines()))

    def test_padding_instruction(self):
        b = Btc(self.build(program=PROGRAM + [(0xFFFF,) * 4]))
        self.assertTrue(any('padding' in x for x in b.disassembly_lines()))

    def test_not_a_game_layout(self):
        # the default fabricated code (and any file whose second code word is not a stream offset) has no stream
        b = Btc(HF.btc_bytes())
        self.assertEqual((b.instructions(), b.stream_start, b.stream_end), ([], None, None))
        self.assertEqual((b.segments, b.imports, b.instruction_count), ([], [], None))
        self.assertIn('not recognised', b.disassembly_lines()[0])
        code = bytearray(HF.btc_code(PROGRAM))
        for name, patch in (('offset past the end', 0x4000), ('offset in the header', 0), ('stream not a multiple of 8', 0x44)):
            data = bytearray(code)
            struct.pack_into('<I', data, 4, patch)
            with self.subTest(name):
                self.assertEqual(Btc(HF.btc_bytes(code=bytes(data))).instructions(), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
