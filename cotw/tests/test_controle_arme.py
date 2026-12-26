#!/usr/bin/env python3
"""
Controle d'un modele d'arme maison avant construction (deca_gui/weapon_check.py) : materiaux, os, taille, textures et
fichiers qui ne sont pas une geometrie. Aucun fichier du jeu.
"""
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

RACINE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RACINE / 'cotw'), str(RACINE / 'python' / 'deca'), str(RACINE / 'python' / 'deca_gui' / 'deca_gui')]
import corps_arme as CO  # noqa: E402
import gestes_arme as GA  # noqa: E402
import importer_gltf as IG  # noqa: E402
import weapon_check as WC  # noqa: E402

BASE = CO.Base('models/x/body', 'animations/x/body', (('_stock_01', ()), ('_detail_01', ())),
               ('Reference', 'bolt', 'trigger'))


def piece(matiere: str, os_: str = 'Reference', longueur: float = 1.0, hauteur: float = 0.1) -> dict:
    """Un triangle, reperes de la scene (canon vers +Y, Z vers le haut)."""
    p = np.array([[[0, 0, 0], [0.05, longueur, 0], [0, 0, hauteur]]], dtype=np.float64)
    return {'p': p, 'n': np.tile([1.0, 0, 0], (1, 3, 1)), 'uv': np.array([[[0, 0], [1, 0], [0, 1]]], float),
            'mat': np.array(matiere), 'os': np.array(os_)}


class Controle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dossier = Path(tmp.name)

    def fiche(self, pieces: dict, prefixe: str = 'fusil', textures: bool = True) -> dict:
        np.savez(self.dossier / 'geo.npz', **{'{}.{}'.format(n, k): v for n, d in pieces.items() for k, v in d.items()})
        if textures:
            from PIL import Image
            (self.dossier / 'textures').mkdir(exist_ok=True)
            for d in pieces.values():
                for slot in WC.SLOTS:
                    Image.new('RGB', (4, 4)).save(self.dossier / 'textures' / '{}_{}.png'.format(d['mat'], slot))
        return {'corps': {'nom': 'fusil', 'prefixe': prefixe, 'z_bouche': -0.7}, 'geometrie': 'geo.npz',
                'textures': 'textures'}

    def controle(self, raw: dict, base=BASE, **autres) -> WC.Report:
        return WC.check(raw, str(self.dossier), CO, IG, GA, base, **autres)

    def test_modele_correct(self):
        r = self.controle(self.fiche({'canon': piece('fusil_metal'), 'culasse': piece('fusil_metal', 'bolt'),
                                      'crosse': piece('fusil_crosse')}))
        self.assertEqual((r.errors, r.warnings), ([], []))
        self.assertIn('No problem found.', r.text())

    def test_cube_par_defaut(self):
        r = self.controle(self.fiche({'canon': piece('fusil_metal'), 'crosse': piece('fusil_crosse'),
                                      'Cube': piece('fusil_material', longueur=2.0, hauteur=2.0)}))
        self.assertEqual(len(r.errors), 1)
        self.assertIn('Material "material" (on Cube)', r.errors[0])
        self.assertTrue(any('default Cube' in w for w in r.warnings))

    def test_matiere_absente_os_inconnu_et_rien_qui_bouge(self):
        r = self.controle(self.fiche({'canon': piece('fusil_metal', 'culasse')}))
        self.assertIn('No part uses the material "crosse"', r.errors[0])
        self.assertIn('Bone "culasse" (on canon)', r.errors[1])
        r = self.controle(self.fiche({'canon': piece('fusil_metal'), 'crosse': piece('fusil_crosse')}))
        self.assertEqual(r.errors, [])
        self.assertIn('will not move', r.warnings[0])

    def test_une_seule_matiere(self):
        base = CO.Base('m', 's', (('_01', ()),), ('Reference',))
        r = self.controle(self.fiche({'a': piece('fusil_metal'), 'b': piece('fusil_bois')}), base)
        self.assertIn('one material only', r.errors[0])

    def test_prefixe_textures_et_fichier_intermediaire(self):
        r = self.controle(self.fiche({'canon': piece('patriot_metal')}, prefixe='patriot_geo'))
        self.assertIn('set "Texture prefix" to "patriot"', r.errors[0])
        raw = self.fiche({'canon': piece('fusil_metal'), 'crosse': piece('fusil_crosse')}, textures=False)
        raw['textures'] = 'absent'
        self.assertIn('needs a folder of textures', self.controle(raw).errors[0])
        self.assertEqual(self.controle(raw, converted=True).errors, [])
        np.savez(self.dossier / 'geo.npz', **{'canon.p': np.zeros((1, 3, 3))})
        self.assertIn('not a weapon geometry', self.controle(raw).errors[0])
        self.assertEqual(WC.suggest_npz_settings(str(self.dossier / 'geo.npz'))[0], None)

    def test_base_refusee_ou_illisible(self):
        raw = self.fiche({'canon': piece('fusil_metal'), 'crosse': piece('fusil_crosse')})
        self.assertIn('cannot take a custom model', self.controle(raw, None, base_error='GeneralR2').errors[0])
        r = self.controle(raw, None)
        self.assertEqual(r.errors, [])
        self.assertIn('could not be read', r.warnings[0])


if __name__ == '__main__':
    unittest.main()
