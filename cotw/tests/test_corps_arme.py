#!/usr/bin/env python3
"""
Tests de cotw/texture_arme.py (image -> .ddsc + .hmddsc) et de cotw/corps_arme.py (geometrie -> maillage a os, modele,
squelette, entite d'arme).

Sans fichier du jeu : en-tete AVTX, tailles des deux fichiers, gris restes gris, refus ; sommets uniques, repere du jeu,
tangentes, refus. Avec l'entite d'une arme clonee de la Ranger .243 (variable d'environnement COTWED_ARME_EE : fichier
.ee, par exemple D:\\dev\\mods\\test_weapon_clone_3\\dropzone\\editor\\entities\\hp_weapons\\weapon_rifles_01\\
equipment_weapon_ba_rifle_243_test_01.ee) : en-tetes des textures de la Ranger redonnes a l'octet pres, maillage et
modele ecrits et relus, entite reecrite avec le nouveau corps.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_corps_arme.py
"""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import _projet  # noqa: E402,F401
import amf_ecriture as AW  # noqa: E402
import cartouche as C  # noqa: E402
import corps_arme as CA  # noqa: E402
import sarc as S  # noqa: E402
import texture_arme as TA  # noqa: E402
import havok_fabrique as HF  # noqa: E402
import deca.ff_havok as H  # noqa: E402

EE = os.environ.get('COTWED_ARME_EE')


def degrade(n: int, canaux: int = 3) -> np.ndarray:
    x = np.linspace(0, 255, n).astype(np.uint8)
    im = np.repeat(np.tile(x, (n, 1))[..., None], canaux, axis=2)
    if canaux == 4:
        im[..., 3] = 255
    return im


class TestTextures(unittest.TestCase):
    def test_header_of_a_bc1_texture(self):
        e, n, dedans = TA.entete(71, 4096, 4096, True)
        self.assertEqual((len(e), n, dedans), (128, 13, 9))
        self.assertEqual(e[:4], b'AVTX')
        self.assertEqual(int.from_bytes(e[8:12], 'little'), 71)
        self.assertEqual(int.from_bytes(e[12:14], 'little'), 4096)
        # le .ddsc garde les 9 plus petits niveaux (256 px -> 1 px), le .hmddsc les 4 plus grands
        petits = sum(max(1, ((4096 >> k) + 3) // 4) ** 2 * 8 for k in range(4, 13))
        self.assertEqual(int.from_bytes(e[36:40], 'little'), petits)

    def test_header_flags(self):
        self.assertEqual(int.from_bytes(TA.entete(71, 512, 512, True)[0][18:20], 'little'), 0x9)
        self.assertEqual(int.from_bytes(TA.entete(71, 512, 512, False)[0][18:20], 'little'), 0x1)
        self.assertEqual(TA.entete(77, 512, 512, False)[2], 8)

    def test_sizes_of_the_two_files(self):
        for sfx, w in (('dif', 512), ('nrm', 512), ('mpm', 512), ('rgb', 256)):
            with self.subTest(sfx=sfx):
                fmt = TA.FORMATS[sfx]
                im = degrade(w, 4 if sfx == 'mpm' else 3)
                petit, grand = TA.convertir(im, sfx)
                e, n, dedans = TA.entete(fmt, w, w, sfx == 'dif')
                tailles = [max(1, (max(1, w >> k) + 3) // 4) ** 2 * TA.OCTETS_BLOC[fmt] for k in range(n)]
                self.assertEqual(len(petit), 128 + sum(tailles[n - dedans:]))
                self.assertEqual(len(grand), sum(tailles[:n - dedans]))
                self.assertEqual(petit[:128], e)

    def test_grey_stays_grey_in_bc1(self):
        _, grand = TA.convertir(degrade(512), 'dif')          # 512 px : le .hmddsc ne porte que le niveau 0
        self.assertEqual(len(grand), 128 * 128 * 8)
        niveau0 = C.decoder_bc1(grand, 512, 512).astype(int)
        self.assertLessEqual(int(np.abs(niveau0[..., 0] - niveau0[..., 1]).max()), 8)
        self.assertLessEqual(int(np.abs(niveau0[..., 2] - niveau0[..., 1]).max()), 8)
        self.assertLessEqual(float(np.abs(niveau0[..., 1] - degrade(512)[..., 1]).mean()), 6.0)

    def test_black_is_not_green(self):
        noir = np.zeros((256, 256, 3), np.uint8)
        noir[...] = 52
        blocs = TA.bc1_gris(noir)
        a, b = np.frombuffer(blocs[:4], '<u2')
        for c in (int(a), int(b)):           # 5-6-5 : rouge == bleu, vert = 2 x rouge
            self.assertEqual((c >> 5 & 63, c & 31), (2 * (c >> 11 & 31), c >> 11 & 31))

    def test_refusals(self):
        with self.assertRaises(TA.ETextureArme):
            TA.convertir(degrade(256), 'xyz')
        with self.assertRaises(TA.ETextureArme):
            TA.convertir(degrade(300), 'dif')
        with self.assertRaises(TA.ETextureArme):
            TA.convertir(degrade(256, 3), 'mpm')          # BC3 : RGBA attendu
        with self.assertRaises(TA.ETextureArme):
            TA.convertir(degrade(64), 'dif')              # trop petite

    def test_header_check_reports_differences(self):
        e, _, _ = TA.entete(71, 512, 512, True)
        bon = e + bytes(100)
        self.assertEqual(TA.controler_entetes([('dif', bon)]), [])
        mauvais = bytearray(bon)
        mauvais[40] ^= 1
        self.assertEqual(len(TA.controler_entetes([('dif', bytes(mauvais))])), 1)


def geometrie():
    """Deux pieces : un carre en metal sur l'os "pipe", un triangle en crosse sur "Reference"."""
    carre = np.array([[[0, 0, 0], [1, 0, 0], [1, 0, 1]], [[0, 0, 0], [1, 0, 1], [0, 0, 1]]], float)
    n = np.tile(np.array([0, -1.0, 0]), (2, 3, 1))
    uv = np.array([[[0, 0], [1, 0], [1, 1]], [[0, 0], [1, 1], [0, 1]]], float)
    tri = np.array([[[0, 0, 0], [0.5, 0, 0], [0, 0, 0.5]]], float)
    return {'carre.p': carre, 'carre.n': n, 'carre.uv': uv, 'carre.mat': np.array('x_metal'),
            'carre.os': np.array('pipe'),
            'tri.p': tri, 'tri.n': n[:1], 'tri.uv': uv[:1], 'tri.mat': np.array('x_crosse'),
            'tri.os': np.array('Reference')}


class TestSommets(unittest.TestCase):
    def test_vertices_are_merged_and_in_the_game_frame(self):
        log = []
        s = CA.sommets(geometrie(), 'metal', 'x', log)
        self.assertEqual((len(s['p']), len(s['tri'])), (4, 2))             # 6 coins, 4 sommets uniques
        self.assertEqual(s['p'].shape, (4, 3))
        # repere du jeu (x, z, -y) : le carre du plan y = 0 devient un carre du plan z = 0 (axe y vers le haut)
        self.assertTrue(np.allclose(s['p'][:, 2], 0))
        self.assertAlmostEqual(float(s['p'][:, 1].max()), 1.0)
        self.assertTrue(np.allclose(s['n'], [0, 0, 1]))                    # normale (0, -1, 0) -> (0, 0, 1)
        self.assertTrue((s['os'] == CA.OS_RANGER['pipe']).all())
        self.assertIn('4 sommets, 2 triangles', log[0])

    def test_tangents_are_unit_and_orthogonal_to_normals(self):
        s = CA.sommets(geometrie(), 'metal', 'x')
        self.assertTrue(np.allclose(np.linalg.norm(s['t'], axis=1), 1.0))
        self.assertTrue(np.allclose((s['t'] * s['n']).sum(1), 0.0, atol=1e-9))

    def test_degenerate_triangle_dropped(self):
        z = geometrie()
        z['carre.p'] = np.concatenate([z['carre.p'], np.zeros((1, 3, 3))])
        z['carre.n'] = np.concatenate([z['carre.n'], z['carre.n'][:1]])
        z['carre.uv'] = np.concatenate([z['carre.uv'], z['carre.uv'][:1]])
        self.assertEqual(len(CA.sommets(z, 'metal', 'x')['tri']), 2)

    def test_refusals(self):
        with self.assertRaises(CA.ECorps):
            CA.sommets(geometrie(), 'metal', 'autre')                       # aucune piece de cette matiere
        z = geometrie()
        z['carre.os'] = np.array('os_inconnu')
        with self.assertRaises(CA.ECorps):
            CA.sommets(z, 'metal', 'x')


class TestCorps(unittest.TestCase):
    def test_paths(self):
        c = CA.Corps('patriot_243', 'patriot')
        self.assertEqual(c.modele, 'models/hp_weapons/cotwed/patriot_243/w_patriot_243_body')
        self.assertEqual(c.squelette, 'animations/skeletons/hp_weapons/cotwed_patriot_243')
        self.assertEqual(c.sous_maillage('metal'), '_w_patriot_243_metal')
        self.assertEqual(c.texture('crosse', 'nrm'),
                         'models/hp_weapons/cotwed/patriot_243/textures/patriot_crosse_nrm.ddsc')

    def test_names_checked(self):
        for kw in (dict(nom='a b', prefixe='x'), dict(nom='ok', prefixe='x/y'), dict(nom='', prefixe='x')):
            with self.assertRaises(CA.ECorps):
                CA.Corps(**kw).valider()
        CA.Corps('ok_1', 'x').valider()

    def test_ranger_textures(self):
        t = CA.textures_ranger()
        self.assertEqual(len(t), 8)
        self.assertEqual(len({v for _, _, v in t}), 8)

    def test_bone_placed_in_a_skeleton(self):
        bsk = HF.skeleton_and_animation(bones=('Root', 'pipe', 'Tip'), parents=(-1, 0, 1))
        out = CA.squelette(bsk, CA.Corps('a', 'b', z_bouche=-0.8085))
        self.assertAlmostEqual(H.skeletons(out)[0]['bones'][1]['translation'][2], -0.8085, places=6)
        self.assertEqual(CA.squelette(bsk, CA.Corps('a', 'b')), bsk)         # sans z_bouche : inchange


class TestEcrasement(unittest.TestCase):
    """main() refuse d'ecraser un fichier de la sortie, sauf avec --ecraser, et n'ecrit alors rien du tout."""

    @staticmethod
    def lancer(dossier, *options):
        entite, geo = Path(dossier) / 'arme.ee', Path(dossier) / 'geo.npz'
        entite.write_bytes(b'x')
        geo.write_bytes(b'x')
        neufs = {'models/a.meshc': b'neuf', 'editor/entities/x.ee': b'neuf'}
        with mock.patch.object(CA, 'convertir_textures', return_value={}), \
                mock.patch.object(CA, 'assembler', return_value=neufs), \
                mock.patch.object(CA.np, 'load', return_value={}):
            return CA.main(['--entite', str(entite), '--geo', str(geo), '--textures', dossier, '--nom', 'essai',
                            '--prefixe', 'x', '--chemin-ee', 'editor/entities/x.ee', '--sortie', dossier, *options])

    def test_main_refuse_d_ecraser(self):
        with tempfile.TemporaryDirectory() as dossier:
            dropzone = Path(dossier) / 'dropzone'
            present = dropzone / 'editor' / 'entities' / 'x.ee'
            present.parent.mkdir(parents=True)
            present.write_bytes(b'ancien')
            erreurs = io.StringIO()
            with contextlib.redirect_stderr(erreurs):
                self.assertEqual(self.lancer(dossier), 1)
            self.assertIn('--ecraser', erreurs.getvalue())
            self.assertEqual(present.read_bytes(), b'ancien')
            self.assertFalse((dropzone / 'models').exists())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(self.lancer(dossier, '--ecraser'), 0)
            self.assertEqual(present.read_bytes(), b'neuf')
            self.assertEqual((dropzone / 'models' / 'a.meshc').read_bytes(), b'neuf')


@unittest.skipUnless(EE, 'COTWED_ARME_EE non defini (entite .ee d\'une arme clonee de la Ranger)')
class TestAvecEntite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ee = Path(EE).read_bytes()
        cls.donnees = {e.path: e.data for e in S.parse(cls.ee).entries}
        cls.corps = CA.Corps('essai_x', 'x', z_bouche=-0.8)

    def test_ranger_texture_headers_are_reproduced(self):
        t = [(s, self.donnees[v]) for _, s, v in CA.textures_ranger() if self.donnees.get(v) is not None]
        self.assertEqual(len(t), 8)
        self.assertEqual(TA.controler_entetes(t), [])

    def test_mesh_and_model_written_and_read_back(self):
        m = CA.maillage(self.donnees[CA.RANGER + '.meshc'], geometrie(), self.corps)
        self.assertEqual(AW.verifier_aller_retour(m), [])
        sc, inst = AW.lire(m)
        meshes = inst[0][2]['LodGroups'][0]['Meshes']
        self.assertEqual([x['VertexCount'] for x in meshes], [4, 3])
        self.assertEqual(meshes[0]['SubMeshes'][0]['SubMeshId'], '_w_essai_x_metal')
        self.assertEqual(inst[0][2]['HighLodPath'], 'intermediate/' + self.corps.modele + '.hrmeshc')
        md = CA.modele(self.donnees[CA.RANGER + '.modelc'], self.corps)
        self.assertEqual(AW.verifier_aller_retour(md), [])
        v = AW.lire(md)[1][0][2]
        self.assertEqual(v['Mesh'], self.corps.modele + '.meshc')
        self.assertEqual(v['Materials'][1]['Textures'][1], self.corps.texture('crosse', 'nrm'))

    def test_entity_rewritten_with_the_new_body(self):
        textures = {}
        for m, s, _ in CA.textures_ranger():
            p = self.corps.texture(m, s)
            textures[p], textures[p[:-5] + '.hmddsc'] = b'DDSC' + p.encode(), b'HM' + p.encode()
        log = []
        out = CA.assembler(self.ee, 'editor/entities/x.ee', geometrie(), self.corps, textures, log)
        r = {e.path: e.data for e in S.parse(out['editor/entities/x.ee']).entries}
        entrees = S.parse(self.ee).entries
        self.assertEqual(len(r), len(entrees))
        for ancien in (CA.RANGER + '.meshc', CA.RANGER + '.modelc', CA.RANGER_OS_BSK + '.bsk'):
            self.assertNotIn(ancien, r)
        self.assertIn(self.corps.modele + '.meshc', r)
        self.assertEqual(r[self.corps.texture('metal', 'dif')], textures[self.corps.texture('metal', 'dif')])
        self.assertEqual(sum('entite :' in x for x in log), 2)               # .modelc et .skeleton dans le .epe
        self.assertIn(self.corps.texture('crosse', 'rgb')[:-5] + '.hmddsc', out)
        self.assertEqual({e.path for e in entrees if e.path.endswith('.wtunec')},
                         {p for p in r if p.endswith('.wtunec')})            # le reglage de tir n'est pas touche

    def test_refusals(self):
        with self.assertRaises(CA.ECorps):
            CA.assembler(self.ee, 'editor/entities/x.ee', geometrie(), self.corps, {})      # textures manquantes
        with self.assertRaises(CA.ECorps):
            CA.assembler(S.build(S.Sarc(2, []))[0], 'editor/entities/x.ee', geometrie(), self.corps, {})


if __name__ == '__main__':
    unittest.main()
