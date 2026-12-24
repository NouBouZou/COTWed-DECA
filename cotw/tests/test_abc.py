#!/usr/bin/env python3
"""
Tests de deca.ff_abc (police en bitmap textures/font/*.abc, 2026-12-21) : lecture des deux dispositions vues dans le
jeu, refus des fichiers qui n'en sont pas, detection par ff_determine, affichage (onglet Structure) et audit.

Les fichiers sont fabriques ici sur le modele d'arial_18.abc (grand-boutiste, 16 octets par glyphe, pixels) et de
terminal_9.abc (petit-boutiste, 24 octets par glyphe, fractions de la texture) : aucun fichier du jeu n'est versionne.
Les valeurs de reference (257 et 97 glyphes, rectangles, tailles) ont ete relevees sur les vrais fichiers.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_abc.py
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
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'recherche'))
import _projet  # noqa: E402,F401  (substitut de zugbruecke hors Windows)

import deca.ff_abc as A  # noqa: E402
from deca.ff_determine import determine_file_type_and_size  # noqa: E402


def arial_like(count=257, cell=30.0) -> bytes:
    """Comme arial_18.abc : table identite (n = 256), glyphes de 16 octets en pixels, cellules de 30 de haut."""
    out = struct.pack('>I4fH', 5, cell, 1.0, 2.0, 27.0, count - 1)
    out += struct.pack('>{}H'.format(count), *range(count))
    out += struct.pack('>I', count)
    x = 4
    for i in range(count):
        w = 4 + i % 16
        out += struct.pack('>4HhHHH', x, 1, x + w, 1 + int(cell), (i % 5) - 2, w, 4 + i % 17, 0)
        x += w + 4
    return out


def terminal_like(extra=(0, 15632)) -> bytes:
    """Comme terminal_9.abc : codes 32 a 127 vers les glyphes 1 a 96, glyphes de 24 octets en fractions de la texture."""
    n = 127
    table = [0] * 32 + list(range(1, 97))
    out = struct.pack('<I4fH', 5, 15.0, 1.0, 2.0, 12.0, n) + struct.pack('<{}H'.format(n + 1), *table)
    out += struct.pack('<I', 97)
    for i in range(97):
        col, row = i % 10, i // 10
        x0, y0 = (2 + 24 * col) / 256, (1 + 16 * row) / 256
        out += struct.pack('<4f', x0, y0, x0 + 22 / 256, y0 + 15 / 256) + struct.pack('<hHHH', -1, 11, 9, extra[i > 9])
    return out


class TestRead(unittest.TestCase):
    def test_pixel_layout_big_endian(self):
        a = A.Abc(arial_like())
        self.assertEqual((a.byte_order, a.record_size, a.normalized, len(a.glyphs)), ('big', 16, False, 257))
        self.assertEqual(a.floats, (30.0, 1.0, 2.0, 27.0))
        self.assertEqual(len(a.table), 257)
        g = a.glyphs[1]
        self.assertEqual(g.rect, (12, 1, 17, 31))
        self.assertEqual((g.width, g.rect[2] - g.rect[0], g.rect[3] - g.rect[1]), (5, 5, 30))
        self.assertEqual(a.glyphs[65].codes, [65])
        self.assertEqual(a.glyphs[0].codes, [])             # index 0 is "no glyph" in the table

    def test_fraction_layout_little_endian(self):
        a = A.Abc(terminal_like())
        self.assertEqual((a.byte_order, a.record_size, a.normalized, len(a.glyphs)), ('little', 24, True, 97))
        self.assertEqual(a.glyphs[1].codes, [32])
        self.assertEqual(a.glyphs[96].codes, [127])
        self.assertEqual([g.extra for g in a.glyphs[9:11]], [0, 15632])
        # fractions of the texture: x * 128 and y * 256 are whole pixels, x1 - x0 is the width field
        g = a.glyphs[11]
        self.assertEqual(a.pixel_rect(g, (128, 256)), (13.0, 17.0, 24.0, 32.0))
        self.assertEqual(a.pixel_rect(g), g.rect)             # no texture size: the fractions as they are
        self.assertTrue(all(abs((x.rect[2] - x.rect[0]) * 128 - x.width) < 1e-9 for x in a.glyphs))

    def test_refuses(self):
        good = terminal_like()
        bad = {
            'empty': b'',
            'other version': struct.pack('<I', 4) + good[4:],
            'truncated': good[:-1],
            'one byte more': good + b'\0',
            'zero glyphs': good[:22 + 2 * 128] + struct.pack('<I', 0),
            'count too large': good[:22 + 2 * 128] + struct.pack('<I', 98) + good[22 + 2 * 128 + 4:],
            'table points past the glyphs': good[:22 + 2 * 128 - 2] + struct.pack('<H', 97) + good[22 + 2 * 128:],
            'nan header': struct.pack('<If', 5, float('nan')) + good[8:],
            'zero header': struct.pack('<If', 5, 0.0) + good[8:],
            'table longer than file': good[:20] + struct.pack('<H', 60000) + good[22:],
        }
        for name, data in bad.items():
            with self.subTest(name), self.assertRaises(A.EAbc):
                A.Abc(data)
            self.assertFalse(A.is_abc_data(data), name)

    def test_cheap_test_does_not_read_the_table(self):
        self.assertTrue(A.may_be_abc(len(arial_like()), arial_like()[:48]))
        self.assertFalse(A.may_be_abc(len(arial_like()), b'AVTX' + bytes(44)))
        self.assertFalse(A.may_be_abc(41, terminal_like()[:48]))          # too small to hold a glyph
        self.assertFalse(A.may_be_abc(2 << 20, terminal_like()[:48]))      # a font description is small


class TestDetectAndShow(unittest.TestCase):
    def test_detection_by_content_only(self):
        for data in (arial_like(), terminal_like()):
            file_type, size, _magic, _sub = determine_file_type_and_size(io.BytesIO(data), len(data), check_text=False)
            self.assertEqual((file_type, size), ('abc', len(data)))

    def test_other_files_are_not_taken(self):
        for data in (terminal_like()[:-24], b'\x05\0\0\0' + bytes(200), bytes(200), arial_like()[:-2]):
            file_type = determine_file_type_and_size(io.BytesIO(data), len(data), check_text=False)[0]
            self.assertNotEqual(file_type, 'abc')

    def test_dump(self):
        lines = A.dump_lines(arial_like())
        self.assertIn('big-endian, 16-byte glyph records): 257 glyphs, 256 character codes mapped', lines[0])
        self.assertIn('mapped codes: 1-256', lines[2])
        self.assertEqual(len(lines), 6 + 257)
        small = A.dump_lines(terminal_like())
        self.assertIn('mapped codes: 32-127', small[2])
        self.assertIn('fractions of the texture', small[3])
        self.assertIn('0.00781', small[6])                                  # glyph 0, x0 = 2 / 256
        with_size = A.dump_lines(terminal_like(), (128, 256))
        self.assertIn('in pixels', with_size[3])
        self.assertIn('(     1.0,      1.0,     12.0,     16.0)', with_size[6])     # glyph 0

    def test_viewer_routing_and_audit(self):
        from deca_gui.dataviewwidget import STRUCTURE_TYPES
        from deca_gui.viewer_structure import structure_lines
        import deca_audit
        self.assertIn('abc', STRUCTURE_TYPES)
        self.assertEqual(deca_audit.LECTEURS.get('abc'), 'Structure')
        lines = structure_lines('abc', terminal_like(), {}, None)
        self.assertTrue(lines[0].startswith('Bitmap font description'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
