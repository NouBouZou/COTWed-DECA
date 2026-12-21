"""
*.btc of theHunter: COTW: compiled AI behaviour trees (ai/bts/**.btc, 127 files, 3 928 nodes).

COTWed DECA, 2026-10-09 (container), 2026-12-21 (instruction stream), from the 127 distinct files (492 bytes to 494 KB).

    header, 12 u32:
      [0] 0x12 (version 18)        [1] 0x30 (header size: the code starts here)
      [2] offset of a 0x30-byte block at the end of the code (6 instructions, see below)
      [3] offset of the parameter table, [4] its size in bytes, [6] its entry count (20 bytes per entry)
      [5] offset of the parameter values (u32 each, [6] of them)
      [7] offset of the source name, [8] its length (then a NUL: the file ends there)
      [9] a hash (not hash32 of the name), [10] unknown, [11] 0xFFFFFFFF
    parameter entry (20 bytes): u32 hash32 of the name, u16 index, u16 (1), u32 offset (step 8), u32 0, u32 type (2)
    source name: "intermediate/ai/bts/<path>.bts"

The code block (0x30 up to the parameter table, or to the source name when there is none) is a program image:
a leading part of tables and constants (u32 words at 0x30: the second one is the offset, from 0x30, of the
instruction stream; then hash lists, float constants, the strings below), then the stream.

Instruction stream [verified on the 127 files, 365 971 instructions]: records of 8 bytes, four u16 (op, a, b, c). The
stream starts at 0x30 + the u32 at 0x34 and ends where the parameter table (or the source name) starts; its length is
a multiple of 8 in all 127 files. 37 opcodes are used (0 to 8, 10, 12, 13, 15, 17, 19, 21 to 23, 25, 26, 28 to 30, 33 to
36, 38 to 40, 42 to 48) and 0xFFFF; each has its own operand shape, e.g. 45 has all three operands 0, 21 and 22 always
have a = 9, b = 0, c = 8. The 0x30-byte block of the header is the last 6 instructions (or 5 and padding).
  - 45: all operands 0; ends every body (1 261 times, 86 files end with it)         [hypothesis: return]
  - 48: all operands 0; once per file, at an index between 24 and 128, after the prologue   [unknown meaning]
  - 35: once per file, always 8 instructions before the 48
  - 7: the first instruction of all 127 files
  - 0xFFFF a b c = 0xFFFF: the last instruction of 41 files only                         [hypothesis: padding]
  - a, b, c are mostly small numbers (up to 0x6DA for the a of ops 5, 6, 7, 13, 17; up to 0x277C for the c of op 7
    and the a and c of op 10), tagged values 0xA000 + n (ops 35, 36, 38, 39, 40, 42), or 0xFFFF; the meaning of each
    opcode is not known: they are listed as op<N> and the instructions are not interpreted.

Tables of the code, in the 16 u32 that start it [verified on the 127 files; w = those words, offsets from 0x30]:
    w[1] offset of the instruction stream      w[2] number of instructions (the padding 0xFFFF one is not counted)
    w[7] offset of the segment table, w[8] its entry count: (offset, size) in bytes from the start of the stream,
         one per "body"; the first body starts right after the op 48, the bodies tile the stream to its end
    w[9] offset of the import table, w[10] its entry count: 16 bytes each, u32 hash32 of the name of a native function
         (SetLocomotionType, Sleep, RunExternalTree, BoolSet, VectorAdd...), 0, the same hash, 0
    w[0], w[3] to w[6], w[11] to w[15]: not understood (w[3], w[4] are 0 when the file has no strings)
  - 28 r b c: loads b << 16 | c into register r (r is 0 to 15). The 32-bit values include blackboard names
    (threat_position, threat_level, fleeing, AwarenessState, ...: 12 % of the 15 175 loads of a value above 0xFFFF
    are hash32 of known names, none with the halves the other way round); the others are small integers (4, 12, 1, 2, 8)
  - operand kinds [verified: every non-zero value of these fields, 245 to 44 692 per field, against 25 % expected of
    a number that is not an offset]: always a multiple of 4 and below the stream length, so a byte offset of a 32-bit
    word: op 7 c, op 8 c, op 10 a and c, op 12 a and b, op 15 a, op 17 b, op 19 a and b, op 33 b, op 34 b. Not aligned,
    so an index: op 5 a, op 6 a, op 13 a, op 17 a.
  - 46 a 0 c [verified on the 127 files, 22 000 pairs]: marks the entry to and the exit from a node of the tree. Entries
    are a = 0x41, 0x51, 0x61, 0x44 or 0x43; the exit has the same c and a + 0x40 (0x81, 0x91, 0xA1, 0x84, 0x83). Entries
    and exits nest like brackets in every file. c is the number of the node: not contiguous, up to 3 480 in a file, and
    not an import index. Between the marks of a node:
      0x41: a call (op 1) just before the exit, in 9 512 of 11 480 nodes; the others enclose a 0x44 node
      0x51: any code, from 4 to 1 700 instructions: probably a node with children [hypothesis]
      0x44: always the 3 instructions 38, 25, 4 (a decorator call, see below)
      0x61: always the 5 instructions 42, 22, 25, 28, 21
      0x43: always the 2 instructions 25, 3
  - 38 13 0xA000 k, then 25 1 10 c in a 0x44 node [verified: c = 4 k in 1 968 of 1 968 nodes]: the same slot k, as an index
    in the first and as a byte offset (4 k) in the second; the fields that are always multiples of 4 hold such offsets
  - 1 a b c, 3 a b c, 4 a b c [verified: a is smaller than the number of imports in 9 512, 254 and 1 968 cases of 9 512,
    254 and 1 968]: a native call; a is the index of the function in the import table, b is 1 or 14, c is 7 or 14.
    op 1 calls tasks and tests (FloatCompare, BoolIsSet, BoolSet, IntCompare, SleepRandom, SetLocomotionType, Sleep,
    DoAct, GetMyPosition...), and always sits just before the exit of its 0x41 node. op 4 calls decorators (NeverFail,
    Invert, WorkWhenFail, AlwaysSuccess, WorkWhenSuccess, SuccessWhenWork, FailWhenWork), op 3 only two functions
    (hash32 0x5b1e8182, 227 times, and 0xdc2355f8, 27 times) whose names are not known.
  - 47 0 1 2: 15 175 times, as many as the loads of a value above 0xFFFF: each one has exactly one such load into
    register 0 in the 4 instructions before it                                    [meaning unknown]

The strings of the code (states, debug messages: "ROAMING FAILED PATH", "ACT_CALL"...) are listed.
'fly_preset' (wild_turkey_flee) is a parameter name.
"""
import re
import struct
from typing import Dict, List, NamedTuple, Optional

VERSION = 0x12
HEADER_SIZE = 0x30
INSTRUCTION_SIZE = 8
PADDING_OP = 0xFFFF
LOAD_OP = 28
CALL_OPS = (1, 3, 4)            # a native call: the first operand is the index of the function in the import table
MARKER_OP = 46                  # enters (a = 0x41, 0x51, 0x61, 0x44, 0x43) or leaves (the same a + 0x40) the node numbered c
ENTER_MARKERS = (0x41, 0x51, 0x61, 0x44, 0x43)
LEAVE_OFFSET = 0x40
HASH_THRESHOLD = 0xFFFF         # a loaded value above this is taken for a hash32, below it for a small integer
_RX_STRING = re.compile(rb'[\x20-\x7e]{4,}(?=\x00)')

# What the files themselves show of an opcode, not its meaning (see the docstring).
OP_NOTES = {
    45: 'ends a body [hypothesis: return]',
    48: 'once per file, ends the prologue',
    35: 'once per file',
    47: 'follows a hash load into r0',
    PADDING_OP: 'padding [hypothesis]',
}


class Instruction(NamedTuple):
    index: int      # position in the stream
    offset: int     # offset in the file
    op: int
    a: int
    b: int
    c: int

    @property
    def immediate(self) -> Optional[int]:
        """The 32-bit value loaded by op 28 (b << 16 | c), else None."""
        return (self.b << 16) | self.c if self.op == LOAD_OP else None


class Btc:
    def __init__(self, data: bytes):
        data = bytes(data)
        if not is_btc(len(data), data[:HEADER_SIZE]):
            raise ValueError('not a behaviour tree (.btc) file')
        self.data = data
        self.header = struct.unpack_from('<12I', data, 0)
        h = self.header
        self.name = data[h[7]:h[7] + h[8]].decode('utf-8', 'replace')
        self.params = []
        if h[3] and h[6]:
            for i in range(h[6]):
                name_hash, index, unk, offset, zero, ptype = struct.unpack_from('<IHHIII', data, h[3] + 20 * i)
                value = struct.unpack_from('<I', data, h[5] + 4 * i)[0] if h[5] else None
                self.params.append({'hash': name_hash, 'index': index, 'unk': unk, 'offset': offset, 'zero': zero,
                                    'type': ptype, 'value': value})
        self.code = data[HEADER_SIZE:h[2]]
        self.trailer = data[h[2]:h[2] + 0x30]
        self.stream_start, self.stream_end = self._stream_bounds()
        self.instruction_count: Optional[int] = None
        self.segments: List[tuple] = []         # (offset, size) in bytes from the start of the stream
        self.imports: List[int] = []            # hash32 of the native functions the code calls
        self._read_tables()

    def _stream_bounds(self):
        """(start, end) of the instruction stream in the file, or (None, None) if the code does not have the layout
        of the game's files (fabricated or unknown): the start is given by the second u32 of the code, the end is
        where the parameter table, or else the source name, starts."""
        h = self.header
        if len(self.data) < HEADER_SIZE + 8:
            return None, None
        start = HEADER_SIZE + struct.unpack_from('<I', self.data, HEADER_SIZE + 4)[0]
        end = h[3] if h[3] else h[7]
        if start < HEADER_SIZE + 8 or end > len(self.data) or start >= end or (end - start) % INSTRUCTION_SIZE:
            return None, None
        return start, end

    def _read_tables(self):
        """The count, segment and import tables of the code; each is left empty when it does not have the layout
        seen in the game's files (inside the stream, tiling it, 16-byte entries with the hash twice)."""
        if self.stream_start is None:
            return
        data = self.data
        size = self.stream_end - self.stream_start
        w = struct.unpack_from('<16I', data, HEADER_SIZE) if self.stream_start >= HEADER_SIZE + 64 else None
        if w is None:
            return
        n = w[2] * INSTRUCTION_SIZE
        if n <= size and size - n in (0, INSTRUCTION_SIZE):
            self.instruction_count = w[2]
        at, count = HEADER_SIZE + w[7], w[8]
        if count and at + 8 * count <= self.stream_start:
            segs = [struct.unpack_from('<2I', data, at + 8 * i) for i in range(count)]
            if all(o % INSTRUCTION_SIZE == 0 and s % INSTRUCTION_SIZE == 0 and o + s <= size for o, s in segs) and \
                    all(segs[i][0] + segs[i][1] == segs[i + 1][0] for i in range(count - 1)):
                self.segments = segs
        at, count = HEADER_SIZE + w[9], w[10]
        if count and at + 16 * count <= self.stream_start:
            imps = [struct.unpack_from('<4I', data, at + 16 * i) for i in range(count)]
            if all(x[0] == x[2] and x[1] == 0 and x[3] == 0 for x in imps):
                self.imports = [x[0] for x in imps]

    def hashes(self) -> List[int]:
        """Every hash32 of the file, for name resolution: parameters, imports, hashes loaded by op 28."""
        out = [p['hash'] for p in self.params] + self.imports
        out += [x.immediate for x in self.instructions() if x.op == LOAD_OP and x.immediate > HASH_THRESHOLD]
        return list(dict.fromkeys(out))

    def instructions(self) -> List[Instruction]:
        if self.stream_start is None:
            return []
        out = []
        for i, off in enumerate(range(self.stream_start, self.stream_end, INSTRUCTION_SIZE)):
            out.append(Instruction(i, off, *struct.unpack_from('<4H', self.data, off)))
        return out

    def strings(self) -> List[str]:
        return [m.group(0).decode('ascii') for m in _RX_STRING.finditer(self.code)]

    def disassembly_lines(self, names: Optional[Dict[int, str]] = None) -> List[str]:
        ins = self.instructions()
        if not ins:
            return ['instruction stream: not recognised (the second u32 of the code is not the offset of a stream of '
                    '8-byte instructions ending at the parameter table)']
        names = names or {}
        starts = {self.stream_start + off: k for k, (off, _size) in enumerate(self.segments)}
        lines = ['instruction stream: {} instructions of 8 bytes at 0x{:x} (op a b c, most opcodes not interpreted)'.format(
            len(ins), self.stream_start)]
        depth = 0
        for x in ins:
            if x.offset in starts:
                off, size = self.segments[starts[x.offset]]
                lines.append('  ; body {}: {} instructions'.format(starts[x.offset], size // INSTRUCTION_SIZE))
            note = OP_NOTES.get(x.op)
            if x.op == LOAD_OP:
                v = x.immediate
                note = 'r{} = {}'.format(x.a, '0x{:08x} {}'.format(v, names.get(v) or '').rstrip() if v > HASH_THRESHOLD else v)
            elif x.op in CALL_OPS and x.a < len(self.imports):
                note = 'calls import [{}] {}'.format(x.a, names.get(self.imports[x.a]) or '0x{:08x}'.format(self.imports[x.a]))
            elif x.op == MARKER_OP and x.a in ENTER_MARKERS:
                depth += 1
                note = 'enters node {} (depth {})'.format(x.c, depth)
            elif x.op == MARKER_OP and x.a - LEAVE_OFFSET in ENTER_MARKERS:
                note = 'leaves node {} (depth {})'.format(x.c, depth)
                depth = max(depth - 1, 0)
            lines.append('  {:5d}  0x{:06x}  op{:<5d} {:04x} {:04x} {:04x}{}'.format(
                x.index, x.offset, x.op, x.a, x.b, x.c, '  ; ' + note if note else ''))
        return lines

    def dump_lines(self, names: Optional[Dict[int, str]] = None, disassemble: bool = True) -> List[str]:
        h = self.header
        n = len(self.instructions())
        lines = ['Behaviour tree (btc version {}): {}'.format(h[0], self.name),
                 'code: {} bytes{}; hash 0x{:08x}; field [10] = {}'.format(
                     len(self.code), ' ({} instructions)'.format(n) if n else '', h[9], h[10]),
                 'parameters: {}'.format(len(self.params))]
        for p in self.params:
            name = (names or {}).get(p['hash'])
            lines.append('  [{}] 0x{:08x} {:<28} value {}  (offset {}, type {})'.format(
                p['index'], p['hash'], name or '?', p['value'], p['offset'], p['type']))
        strs = self.strings()
        lines.append('strings in the code: {}'.format(len(strs)))
        lines += ['  ' + s for s in strs]
        if self.imports:
            lines.append('imports (native functions called): {}'.format(len(self.imports)))
            for i, hsh in enumerate(self.imports):
                lines.append('  [{}] 0x{:08x} {}'.format(i, hsh, (names or {}).get(hsh) or '?'))
        if self.segments:
            lines.append('bodies: {} ({} instructions after the prologue)'.format(
                len(self.segments), sum(s for _o, s in self.segments) // INSTRUCTION_SIZE))
        lines.append('end block: ' + self.trailer.hex(' '))
        if disassemble:
            lines += [''] + self.disassembly_lines(names)
        return lines


def is_btc(size: int, head: bytes) -> bool:
    """Structural test (ff_determine): version, header size, the source name ends the file."""
    if size < HEADER_SIZE or len(head) < HEADER_SIZE:
        return False
    h = struct.unpack_from('<12I', head, 0)
    return (h[0] == VERSION and h[1] == HEADER_SIZE and h[11] == 0xFFFFFFFF and h[7] + h[8] + 1 == size
            and HEADER_SIZE <= h[2] <= h[7] and (h[3] == 0 or h[3] + h[4] <= h[7]))
