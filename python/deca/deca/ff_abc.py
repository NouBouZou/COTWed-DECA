"""
Bitmap font descriptions of theHunter: COTW (DECA type abc): textures/font/*.abc, three files in the game
(arial_18.abc, terminal_9.abc and its copy terminal_9_dif.abc). They say where each character is in the font texture.

COTWed DECA, 2026-12-21, read to the last byte, checked on the three files:

    0x00  u32 5 (version [hypothesis]); its byte order gives the byte order of the whole file
    0x04  f32 x 4: 30.0, 1.0, 2.0, 27.0 (arial_18) and 15.0, 1.0, 2.0, 12.0 (terminal_9) [unknown meaning: the first
          is the height of every glyph cell (y1 - y0), the last looks like a baseline]
    0x14  u16 n (arial_18: 256, terminal_9: 127)
    0x16  u16 x (n + 1): glyph index of each character code (0 = none; arial_18 maps every code to its own index,
          terminal_9 maps the codes 32 to 127 to the indexes 1 to 96)
          u32 glyph count (257 and 97: the highest index of the table plus one)
          glyph records, all of one size, which is what is left of the file divided by the count:
    16 bytes (arial_18, big endian):  u16 x0, y0, x1, y1, i16 x_offset, u16 width, u16 height, u16 extra
    24 bytes (terminal_9, little endian): f32 x0, y0, x1, y1, i16 x_offset, u16 width, u16 height, u16 extra

The rectangle of a glyph in the font texture, which has the file's name with .ddsc (textures/font/arial_18.ddsc,
512 x 512; textures/font/terminal_9.ddsc, 128 x 256):
  - arial_18: in pixels. x1 - x0 is the glyph width field in all 257 glyphs; y1 - y0 is 30, the first header float.
  - terminal_9: fractions of the texture (x0 * 128 and y0 * 256 give whole pixels: 10 glyphs of 11 x 15 per row,
    cells 12 and 16 pixels apart). x1 - x0 is the width field in all 97 glyphs (22 / 256 * 128 = 11); y1 - y0 is 15,
    the first header float. The height field (9 in all of them) is smaller than the cell.
The extra field is 0 in arial_18. In terminal_9 it is 0 for the glyphs 0 to 9, then the top 16 bits of an f32:
0x3d10, 0x3d90, 0x3dd8 for the glyphs 10-45, 46-81 and 82-96 (9 / 256, 18 / 256, 27 / 256 as f32) [unknown meaning, maybe
uninitialised memory].
terminal_9_dif.abc is a byte-for-byte copy of terminal_9.abc.
"""
import math
import struct
from typing import List, Optional, Tuple

VERSION = 5
HEADER = 22                    # version, 4 floats, n
RECORD_SIZES = (16, 24)
MAX_FLOAT = 4096.0


class EAbc(Exception):
    pass


class Glyph:
    __slots__ = ('index', 'rect', 'x_offset', 'width', 'height', 'extra', 'codes')

    def __init__(self, index, rect, x_offset, width, height, extra, codes):
        self.index, self.rect, self.x_offset, self.width, self.height, self.extra = \
            index, rect, x_offset, width, height, extra
        self.codes = codes


def _byte_order(head: bytes) -> Optional[str]:
    if head[:4] == struct.pack('<I', VERSION):
        return '<'
    if head[:4] == struct.pack('>I', VERSION):
        return '>'
    return None


def may_be_abc(size: int, head: bytes) -> bool:
    """Cheap test on the first bytes: version 5, four sane floats. Callers then read the file and parse it."""
    if size < HEADER + 4 + RECORD_SIZES[0] or size > 1 << 20 or len(head) < HEADER:
        return False
    order = _byte_order(head)
    if order is None:
        return False
    floats = struct.unpack_from(order + '4f', head, 4)
    return all(math.isfinite(x) and 0 < x < MAX_FLOAT for x in floats)


class Abc:
    def __init__(self, data: bytes):
        if len(data) < HEADER + 4 + RECORD_SIZES[0]:
            raise EAbc('too short for a font description')
        order = _byte_order(data)
        if order is None:
            raise EAbc('not a font description (version 5 expected)')
        self.byte_order = 'little' if order == '<' else 'big'
        self.floats: Tuple[float, ...] = struct.unpack_from(order + '4f', data, 4)
        if not all(math.isfinite(x) and 0 < x < MAX_FLOAT for x in self.floats):
            raise EAbc('header floats out of range: {}'.format(self.floats))
        n = struct.unpack_from(order + 'H', data, 20)[0]
        pos = HEADER + 2 * (n + 1)
        if pos + 4 > len(data):
            raise EAbc('character table of {} entries goes past the end of the file'.format(n + 1))
        self.table: Tuple[int, ...] = struct.unpack_from(order + '{}H'.format(n + 1), data, HEADER)
        count = struct.unpack_from(order + 'I', data, pos)[0]
        pos += 4
        left = len(data) - pos
        if count == 0 or left % count or left // count not in RECORD_SIZES:
            raise EAbc('{} glyphs do not fill the {} bytes left'.format(count, left))
        self.record_size = left // count
        if max(self.table) >= count:
            raise EAbc('the table points to glyph {} of {}'.format(max(self.table), count))
        codes = {}
        for code, g in enumerate(self.table):
            if g:
                codes.setdefault(g, []).append(code)
        self.normalized = self.record_size == 24
        self.glyphs: List[Glyph] = []
        for i in range(count):
            at = pos + i * self.record_size
            if self.normalized:
                rect = struct.unpack_from(order + '4f', data, at)
                rest = struct.unpack_from(order + 'hHHH', data, at + 16)
            else:
                rect = struct.unpack_from(order + '4H', data, at)
                rest = struct.unpack_from(order + 'hHHH', data, at + 8)
            self.glyphs.append(Glyph(i, rect, rest[0], rest[1], rest[2], rest[3], codes.get(i, [])))

    def pixel_rect(self, glyph: Glyph, texture_size: Optional[Tuple[int, int]] = None) -> Tuple[float, ...]:
        """Rectangle in pixels. Given as is in pixel files; in the others (fractions of the texture) it needs the
        (width, height) of the .ddsc, which the file does not give: without it the fractions are returned."""
        if not self.normalized or texture_size is None:
            return tuple(glyph.rect)
        x0, y0, x1, y1 = glyph.rect
        return x0 * texture_size[0], y0 * texture_size[1], x1 * texture_size[0], y1 * texture_size[1]


def is_abc_data(data: bytes) -> bool:
    try:
        Abc(data)
    except EAbc:
        return False
    return True


def _ranges(codes: List[int]) -> List[str]:
    out, start, prev = [], None, None
    for c in codes + [None]:
        if start is not None and (c is None or c != prev + 1):
            out.append(str(start) if start == prev else '{}-{}'.format(start, prev))
            start = None
        if c is not None and start is None:
            start = c
        prev = c
    return out


def dump_lines(data: bytes, texture_size: Optional[Tuple[int, int]] = None) -> List[str]:
    a = Abc(data)
    mapped = [c for c, g in enumerate(a.table) if g]
    lines = ['Bitmap font description ({}-endian, {}-byte glyph records): {} glyphs, {} character codes mapped'.format(
        a.byte_order, a.record_size, len(a.glyphs), len(mapped)),
        'header floats (unknown meaning): ' + ', '.join('{:g}'.format(x) for x in a.floats),
        'mapped codes: ' + ', '.join(_ranges(mapped)),
        'rectangles are {}'.format('in pixels' if texture_size or not a.normalized else
                                   'fractions of the texture (the size of the .ddsc is not in the file)'), '',
        'glyph  code(s)        rectangle (x0, y0, x1, y1)           x_off  width  height   extra']
    for g in a.glyphs:
        code = ','.join(chr(c) if 32 < c < 127 else str(c) for c in g.codes[:4]) + ('...' if len(g.codes) > 4 else '')
        rect = a.pixel_rect(g, texture_size)
        digits = 1 if (texture_size or not a.normalized) else 5
        lines.append('{:5d}  {:<14} ({:8.{d}f}, {:8.{d}f}, {:8.{d}f}, {:8.{d}f})  {:5d}  {:5d}  {:6d}  {:6d}'.format(
            g.index, code, *rect, g.x_offset, g.width, g.height, g.extra, d=digits))
    return lines
