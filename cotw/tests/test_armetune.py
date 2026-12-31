#!/usr/bin/env python3
"""
Tests de cotw/armetune.py (reglage de tir .wtunec, ADF WeaponTuning : lecture, modification).

Le reglage vient de adf_fabrique.armetune() : types, noms, tailles et offsets de weapon_rifles_243.wtunec du jeu
(structure identique a l'octet pres, verifiee le 2026-12-21 : 100 champs, instance de 552 octets, trois tableaux
chaines de 1, 3 et 8 elements). Chaque resultat est relu par le vrai lecteur ADF de DECA, et sa chaine de
relocation reverifiee.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_armetune.py
"""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import adf_ecriture as AE  # noqa: E402
import adf_fabrique as F  # noqa: E402
import ammotune as AT  # noqa: E402
import armetune as W  # noqa: E402

BASE = 'bullet_weapon[0].tuning.'
DAMAGE = BASE + 'base_tuning.damage'
VELOCITY = BASE + 'bullet_base_tuning.tracer_fire_velocity'


def tune(**kw) -> bytes:
    return F.armetune(**kw)


def instance_start(data: bytes) -> int:
    return AE.adf_base(data) + W.decode(data).table_instance[0].offset


def f32(v: float) -> float:
    return struct.unpack('<f', struct.pack('<f', v))[0]


class TestLecture(unittest.TestCase):
    def test_fields_and_values(self):
        values, fields = W.lire(tune())
        self.assertEqual(len(fields), 100)
        self.assertEqual(values[DAMAGE], 130.0)
        self.assertEqual(values[BASE + 'base_tuning.impulse'], 150.0)
        self.assertEqual(values[VELOCITY], 600.0)
        self.assertAlmostEqual(values[BASE + 'bullet_base_tuning.gravity_strength'], 9.82, places=5)
        self.assertEqual(values[BASE + 'bullet_base_tuning.gravity_on'], 1)
        self.assertEqual([values[BASE + 'base_tuning.recoil.recoil_pitch[%d]' % k] for k in (0, 1)], [f32(0.1), f32(0.15)])
        self.assertEqual([values[BASE + 'base_tuning.scatter.scatter_clamp_vertical[%d]' % k] for k in (0, 1)], [-1.0, 1.0])
        self.assertEqual([values['ZeroingSettings[%d].zero_distance' % k] for k in range(3)], [75.0, 150.0, 300.0])
        self.assertEqual(values['trigger_sensitivity[0]'], f32(0.9))

    def test_arrays_followed_with_their_sizes(self):
        _v, fields = W.lire(tune())
        paths = [c.chemin for c in fields]
        self.assertEqual(sum(p.startswith('ScopeOffsetSettings[') for p in paths), 8 * 5)
        self.assertEqual(sum(p.startswith('ZeroingSettings[') for p in paths), 3 * 3)
        self.assertEqual(sum(p.startswith(BASE) for p in paths), 39)
        by = {c.chemin: c for c in fields}
        self.assertEqual(by['ScopeOffsetSettings[0].ScopeNameHash'].genre, 'hash')
        self.assertEqual(by['ZeroingIndex'].fmt, '<b')
        self.assertEqual(by['unlimited_ammo'].fmt, '<B')
        step = by['ScopeOffsetSettings[1].ScopeNameHash'].offset - by['ScopeOffsetSettings[0].ScopeNameHash'].offset
        self.assertEqual(step, 20)                                           # un element de tableau = 20 octets

    def test_resolve(self):
        fields = W.lire(tune())[1]
        self.assertEqual(W.resolve(fields, 'damage').chemin, DAMAGE)
        self.assertEqual(W.resolve(fields, 'scatter_minimum').chemin, BASE + 'base_tuning.scatter.scatter_minimum')
        self.assertEqual(W.resolve(fields, 'ZeroingSettings[1].angle').chemin, 'ZeroingSettings[1].angle')
        with self.assertRaisesRegex(AT.EAmmotune, 'ambigu'):
            W.resolve(fields, 'zero_distance')
        with self.assertRaisesRegex(AT.EAmmotune, 'unknown'):
            W.resolve(fields, 'cadence')


class TestModifier(unittest.TestCase):
    def test_no_change_is_identical(self):
        data = tune()
        self.assertEqual(W.modifier(data, {}), (data, []))

    def test_fixed_fields_written_in_place(self):
        data = tune()
        asked = {'damage': '200', 'tracer_fire_velocity': '850,5', 'ZeroingSettings[0].angle': '0.05',
                 'recoil_yaw[0]': '-0.2', 'ScopeOffsetSettings[3].ScopeNameHash': '0x12345678', 'gravity_on': '0',
                 'ZeroingIndex': '-1'}
        out, lines = W.modifier(data, asked)
        self.assertEqual(len(out), len(data))
        values, fields = W.lire(out)
        self.assertEqual(values[DAMAGE], 200.0)
        self.assertEqual(values[VELOCITY], f32(850.5))
        self.assertEqual(values['ZeroingSettings[0].angle'], f32(0.05))
        self.assertEqual(values[BASE + 'base_tuning.recoil.recoil_yaw[0]'], f32(-0.2))
        self.assertEqual(values['ScopeOffsetSettings[3].ScopeNameHash'], 0x12345678)
        self.assertEqual((values[BASE + 'bullet_base_tuning.gravity_on'], values['ZeroingIndex']), (0, -1))
        # seuls les octets des champs demandes changent
        by = {c.chemin: c for c in fields}
        start = instance_start(data)
        allowed = set()
        for name in asked:
            c = W.resolve(fields, name)
            allowed.update(range(start + by[c.chemin].offset, start + by[c.chemin].offset + struct.calcsize(c.fmt)))
        changed = {k for k, (a, b) in enumerate(zip(data, out)) if a != b}
        self.assertTrue(changed and changed <= allowed, sorted(changed - allowed))
        self.assertIn('firing: ' + DAMAGE + ': 130 -> 200', lines)
        self.assertIn('firing: ZeroingSettings[0].angle: 0.0430000015 -> 0.0500000007', lines)

    def test_other_values_untouched(self):
        data = tune()
        out, _lines = W.modifier(data, {'damage': '99'})
        a, b = W.lire(data)[0], W.lire(out)[0]
        self.assertEqual(b[DAMAGE], 99.0)
        self.assertEqual({k: v for k, v in a.items() if k != DAMAGE}, {k: v for k, v in b.items() if k != DAMAGE})

    def test_refusals(self):
        data = tune()
        for bad, regex in (({'cadence': '5'}, 'unknown'), ({'zero_distance': '1'}, 'ambigu'),
                           ({'damage': 'abc'}, 'invalid'), ({'damage': 'nan'}, 'invalid'),
                           ({'damage': '1e39'}, 'invalid'), ({'gravity_on': '256'}, 'outside the range'),
                           ({'gravity_on': '-1'}, 'outside the range'), ({'ZeroingIndex': '128'}, 'outside the range')):
            with self.subTest(bad=bad), self.assertRaisesRegex(AT.EAmmotune, regex):
                W.modifier(data, bad)
        with self.assertRaisesRegex(W.EArmetune, 'twice'):
            W.modifier(data, {'damage': '1', DAMAGE: '2'})

    def test_other_types_refused(self):
        with self.assertRaisesRegex(W.EArmetune, 'WeaponTuning'):
            W.lire(F.ammotune('equipment_ammo_243_sp_01.ammotu'))

    def test_verify_detects_tampering(self):
        data = tune()
        out, _lines = W.modifier(data, {'damage': '200'})
        wanted = {DAMAGE: 200.0}
        W.verifier(data, out, wanted)                                        # le bon passe
        for label, bad in (('autre champ', self._poke(out, 'impulse', 1.0)), ('mauvaise valeur', self._poke(out, 'damage', 5.0)),
                           ('taille', out + b'\0')):
            with self.subTest(label), self.assertRaises(W.EArmetune):
                W.verifier(data, bad, wanted)

    @staticmethod
    def _poke(data: bytes, name: str, value: float) -> bytes:
        c = W.resolve(W.lire(data)[1], name)
        out = bytearray(data)
        struct.pack_into('<f', out, instance_start(data) + c.offset, value)
        return bytes(out)

    def test_chain_kept(self):
        data = tune()
        out, _l = W.modifier(data, {'damage': '200'})
        self.assertEqual(AE.verify_chain(W.decode(data), data, 0), AE.verify_chain(W.decode(out), out, 0))


if __name__ == '__main__':
    unittest.main()
