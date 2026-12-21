#!/usr/bin/env python3
"""
Tests du modele 3D de cartouche fait maison : amf_ecriture.py (ecriture ADF complete), cartouche.py (profil, maillage,
textures AVTX) et rendu.py (icone rendue a partir du modele).

Sans fichier du jeu : ecriture ADF sur un reglage fabrique (adf_fabrique), conventions du maillage, textures BC1,
icone. Avec les gabarits du jeu (variable d'environnement COTWED_GABARITS : dossier au format dropzone qui contient
models/hp_ammunition/ammo_bullet_243_soft.modelc et .meshc, par exemple D:\\dev\\audits\\modeles_munitions) :
aller-retour a l'octet pres des deux gabarits, puis fabrication complete relue par DECA.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_cartouche.py
"""
import io
import math
import os
import struct
import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import _projet  # noqa: E402,F401
import adf_fabrique  # noqa: E402
import amf_ecriture as AW  # noqa: E402
import ammotune as AT  # noqa: E402
import cartouche as C  # noqa: E402
import rendu as R  # noqa: E402

GABARITS = os.environ.get('COTWED_GABARITS')
TUNE = 'equipment_ammo_x_01.ammotu'


class TestEcritureAdf(unittest.TestCase):
    def test_values_round_trip(self):
        """Relire puis reecrire redonne les memes valeurs ; reecrire ce qui a ete ecrit redonne les memes octets."""
        data = adf_fabrique.ammotune(TUNE)
        sc, instances = AW.lire(data)
        out = AW.ecrire(sc, instances)
        sc2, again = AW.lire(out)
        self.assertEqual(again, instances)
        self.assertEqual(AW.ecrire(sc2, again), out)
        self.assertEqual(AT.lire(out)[1], [2, 3, 4, 5, 6])

    def test_new_values_read_by_deca(self):
        """Tableau allonge, nombre change, StringHash donne par son texte : relu tel quel par DECA."""
        sc, [(name, type_id, value)] = AW.lire(adf_fabrique.ammotune(TUNE))
        value = dict(value)
        value['ammunition_class'] = [{'level': n} for n in range(1, 10)]
        value['mass'] = 0.00648
        value['projectile_model_path'] = 'models/hp_ammunition/essai.modelc'
        out = AW.ecrire(sc, [(name, type_id, value)])
        values, levels, _fields = AT.lire(out)
        self.assertEqual(levels, list(range(1, 10)))
        self.assertAlmostEqual(values['mass'], 0.00648, places=7)
        adf = AW.lire_adf(out)
        table = {sh.value_hash: sh.value for sh in adf.table_stringhash}
        h = AW.hash32('models/hp_ammunition/essai.modelc')
        self.assertEqual(table[h], b'models/hp_ammunition/essai.modelc')
        self.assertEqual(sorted(table), list(table))          # table triee par hash, comme dans le jeu

    def test_refusals(self):
        sc, [(name, type_id, value)] = AW.lire(adf_fabrique.ammotune(TUNE))
        bad = dict(value)
        del bad['mass']
        with self.assertRaises(AW.EAmfEcriture) as ctx:
            AW.ecrire(sc, [(name, type_id, bad)])
        self.assertIn('mass', str(ctx.exception))
        with self.assertRaises(AW.EAmfEcriture):
            AW.ecrire(sc, [(name, 0x12345678, value)])
        with self.assertRaises(AW.EAmfEcriture):
            AW.ecrire(sc, [('nom_absent', type_id, value)])
        with self.assertRaises(AW.EAmfEcriture):
            AW.lire(b'pas un ADF' * 10)


def _maillages():
    e, b = C.Etui(), C.Balle()
    p_c, p_d = C.profil_cartouche(e, b), C.profil_douille(e)
    longueur = C._abscisses(p_c)[-1]
    r = e.rayon_bourrelet - e.chanfrein_culot
    return (e, b, p_c, p_d, C.finaliser(C.reviens(p_c, longueur, C.ZONE_CULOT, r)),
            C.finaliser(C.reviens(p_d, longueur, C.ZONE_CULOT_TIRE, r)))


class TestMaillage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e, cls.b, cls.p_c, cls.p_d, cls.m_c, cls.m_d = _maillages()

    def test_profiles(self):
        d = [p.d for p in self.p_c]
        self.assertEqual(d, sorted(d))                                   # du culot vers la pointe
        self.assertAlmostEqual(max(d), self.b.longueur_totale, places=6)
        self.assertTrue(all(p.r <= self.e.rayon_bourrelet + 1e-9 for p in self.p_c))
        self.assertIn('int', {p.zone for p in self.p_d})                 # douille : interieur visible par la bouche
        self.assertNotIn('int', {p.zone for p in self.p_c})

    def test_frame_of_the_game(self):
        """Repere des cartouches .243 du jeu : axe Z, culot en z = +1,64 mm, pointe vers -Z, metres."""
        for m, front in ((self.m_c, self.b.longueur_totale), (self.m_d, self.e.longueur)):
            self.assertAlmostEqual(m.pos[:, 2].max() * 1000, C.Z_CULOT_MM, places=6)
            self.assertAlmostEqual(m.pos[:, 2].min() * 1000, C.Z_CULOT_MM - front, places=6)
            self.assertLessEqual(np.hypot(m.pos[:, 0], m.pos[:, 1]).max() * 1000, self.e.rayon_bourrelet + 1e-6)

    def test_conventions(self):
        """Normales unitaires, tangentes orthogonales ; triangles et UV dans le sens du jeu (controle de finaliser)."""
        for m in (self.m_c, self.m_d):
            np.testing.assert_allclose(np.linalg.norm(m.nrm, axis=1), 1.0, atol=1e-9)
            self.assertLess(np.abs((m.nrm * m.tan).sum(axis=1)).max(), 1e-9)
            self.assertTrue(((m.uv >= 0) & (m.uv <= 1)).all())
            C.controler_conventions(m)
        flipped = C.Maillage(self.m_c.pos, self.m_c.nrm, self.m_c.tan, self.m_c.uv, self.m_c.tri[:, [0, 2, 1]],
                             self.m_c.abscisse, self.m_c.longueur_ext)
        with self.assertRaises(C.ECartouche):
            C.controler_conventions(flipped)

    def test_normals_point_outwards(self):
        """Exterieur : normale vers l'exterieur ; interieur de la douille (zone UV dediee) : vers l'axe."""
        u0, v0, u1, v1 = C.ZONE_INTERIEUR
        for m in (self.m_c, self.m_d):
            radial = np.stack([m.pos[:, 0], m.pos[:, 1]], 1)
            rn = np.linalg.norm(radial, axis=1)
            side = rn > 1e-5
            dot = (radial[side] * m.nrm[side, :2]).sum(axis=1) / rn[side]
            uv = m.uv[side]
            seam = np.abs(uv[:, 1] - v0) < 1e-9                         # v = 0,5 : bord commun des deux zones
            inside = (uv[:, 0] >= u0) & (uv[:, 1] > v0) & (uv[:, 1] <= v1)
            self.assertTrue((dot[~inside & ~seam] > -1e-6).all())
            self.assertTrue((dot[inside] < 1e-6).all())
        self.assertTrue(inside.any())

    def test_vertex_buffers(self):
        t = C.tampons(self.m_c)
        n = len(self.m_c.pos)
        self.assertEqual((t.n_sommets, t.n_indices), (n, self.m_c.tri.size))
        self.assertEqual(len(t.sommets), 28 * n)                         # flux de 8 et 20 octets
        self.assertLess(n, 65536)                                        # indices u16
        pos = np.frombuffer(t.sommets, dtype='<i2', count=4 * n).reshape(n, 4)
        self.assertTrue((pos[:, 3] == 32767).all())                      # WireRadius a 1
        back = pos[:, :3] / 32767.0 * t.echelle_pos
        self.assertLess(np.abs(back - self.m_c.pos).max(), t.echelle_pos / 32767.0)
        colour = np.frombuffer(t.sommets, dtype=np.uint8, offset=8 * n).reshape(n, 20)[:, 16:20].copy().view('<f4')
        self.assertTrue((colour == np.float32(C.COULEUR_SOMMET)).all())


class TestTextures(unittest.TestCase):
    def test_avtx_header_and_levels(self):
        img = np.zeros((C.TEX_H, C.TEX_L, 3))
        img[:, :C.TEX_L // 2] = (150, 142, 106)
        img[:, C.TEX_L // 2:] = (100, 96, 97)
        data = C.ddsc_bc1(img, couleur=True)
        self.assertEqual(data[:4], b'AVTX')
        version, group, dim, fmt, w, h, depth, flags, mips, in_file = struct.unpack_from('<HBBIHHHHBB', data, 4)
        self.assertEqual((version, group, dim, fmt, w, h, depth, flags), (1, C.AVTX_GROUPE, 2, C.BC1_UNORM,
                                                                            C.TEX_L, C.TEX_H, 1, C.AVTX_COULEUR))
        self.assertEqual((mips, in_file), (11, 11))
        levels = C.relire_ddsc(data)
        self.assertEqual([lv.shape[:2] for lv in levels][:3], [(512, 1024), (256, 512), (128, 256)])
        self.assertEqual(levels[-1].shape[:2], (1, 1))
        self.assertLessEqual(np.abs(levels[0][:, :8].astype(int) - (150, 142, 106)).max(), 6)
        self.assertEqual(struct.unpack_from('<H', C.ddsc_bc1(img, couleur=False), 18)[0], 0)

    def test_read_by_deca(self):
        from deca.ff_avtx import Ddsc
        from deca.file import ArchiveFile
        rng = np.random.default_rng(1)
        img = rng.integers(0, 256, (C.TEX_H, C.TEX_L, 3)).astype(np.float64)
        data = C.ddsc_bc1(img, couleur=True)
        dd = Ddsc()
        with ArchiveFile(io.BytesIO(data)) as fh:
            dd.load_ddsc(fh, save_raw_data=True)
        mine = C.relire_ddsc(data)[0]
        np.testing.assert_allclose(np.asarray(dd.mips[0].data)[:C.TEX_H, :C.TEX_L, :3], mine, atol=1)

    def test_flat_normal_map(self):
        n = C.carte_normales(np.zeros((8, 8)), 0.1)
        self.assertTrue((n == (128, 128, 255)).all())
        bump = np.zeros((16, 16))
        bump[:, 8:] = 0.1
        n = C.carte_normales(bump, 0.1)
        self.assertLess(n[4, 7, 0], 128)                                 # pente montante en u : x negatif

    def test_painting(self):
        e, b, p_c, p_d, _m_c, _m_d = _maillages()
        p = C.peindre(e, b, p_c, p_d)
        self.assertEqual(p.couleur.shape, (C.TEX_H, C.TEX_L, 3))
        self.assertEqual(p.matiere.shape, (C.TEX_H, C.TEX_L, 3))
        s = C._abscisses(p_c)
        x_plomb = int((s[-1] - 1.0) / s[-1] * C.TEX_L)                   # pointe : plomb apparent
        x_corps = int(20.0 / s[-1] * C.TEX_L)                            # corps de l'etui : laiton
        self.assertGreater(p.couleur[100, x_corps, 2], 80)               # laiton : bleu assez haut
        self.assertLess(abs(p.couleur[100, x_plomb, 0] - p.couleur[100, x_plomb, 2]), 40)     # plomb gris


class TestIcone(unittest.TestCase):
    def test_composition_without_overlap(self):
        """Les cartouches de l'icone ne se traversent pas (axes a plus de deux rayons, pointes exceptees)."""
        e = C.Etui()
        lengths = {'cartouche': C.Balle().longueur_totale, 'douille': e.longueur}
        segs = []
        for cle, rot, trans in C.composition_icone():
            base = trans + rot @ np.array([0.0, 0.0, C.Z_CULOT_MM])
            tip = trans + rot @ np.array([0.0, 0.0, C.Z_CULOT_MM - lengths[cle]])
            segs.append((base, base + (tip - base) * (e.epaule / lengths[cle])))   # partie au rayon du corps
        for i in range(len(segs)):
            for j in range(i + 1, len(segs)):
                a0, a1 = segs[i]
                b0, b1 = segs[j]
                best = min(np.linalg.norm((a0 + (a1 - a0) * s) - (b0 + (b1 - b0) * np.clip(
                    np.dot(a0 + (a1 - a0) * s - b0, b1 - b0) / np.dot(b1 - b0, b1 - b0), 0, 1)))
                    for s in np.linspace(0, 1, 41))
                with self.subTest(i=i, j=j):
                    self.assertGreater(best, 2 * e.rayon_corps - 0.1)

    def test_render(self):
        """Petite icone : fond transparent, cartouches dans le cadre des icones du jeu."""
        e, b, p_c, p_d, m_c, m_d = _maillages()
        p = C.peindre(e, b, p_c, p_d)
        files = [('x_dif.ddsc', C.ddsc_bc1(p.couleur, True)),
                 ('x_nrm.ddsc', C.ddsc_bc1(C.carte_normales(p.hauteur, 0.1), False, True)),
                 ('x_mpm.ddsc', C.ddsc_bc1(p.matiere, False))]
        m3d = C.Modele3D(files, 'c', 'd', {'cartouche': m_c, 'douille': m_d}, p)
        img = C.icone(m3d, 160, 80, 1)
        self.assertEqual(img.shape, (80, 160, 4))
        alpha = img[..., 3]
        self.assertEqual(int(alpha[0, 0]), 0)
        ys, xs = np.nonzero(alpha)
        x0, y0, x1, y1 = (v / 4 for v in C.ICONE_CADRE)
        self.assertGreaterEqual(xs.min(), x0 - 2)
        self.assertLessEqual(xs.max(), x1 + 2)
        self.assertGreaterEqual(ys.min(), y0 - 2)
        self.assertLessEqual(ys.max(), y1 + 2)
        self.assertGreater(img[alpha == 255][:, :3].mean(), 30)          # pas un rendu noir

    def test_orientation(self):
        rot = R.orienter((0, 1, 0), 0)
        np.testing.assert_allclose(rot @ np.array([0, 0, -1.0]), [0, 1, 0], atol=1e-12)
        self.assertAlmostEqual(np.linalg.det(rot), 1.0)


@unittest.skipUnless(GABARITS, 'COTWED_GABARITS non defini (dossier dropzone des modeles .243 du jeu)')
class TestAvecGabarits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.modele, cls.maillage = C.lire_gabarits(None, GABARITS)

    def test_templates_round_trip(self):
        self.assertEqual(AW.verifier_aller_retour(self.modele), [])
        self.assertEqual(AW.verifier_aller_retour(self.maillage), [])

    def test_build_and_read_back(self):
        import modele_munition as MM
        m3d = C.fabriquer(self.modele, self.maillage)
        lines = C.verifier(m3d)
        self.assertEqual(len(m3d.fichiers), 7)
        files = dict(m3d.fichiers)
        deps = MM.dependances(files[m3d.cartouche])
        self.assertIn(m3d.cartouche.replace('.modelc', '.meshc'), deps)
        self.assertEqual(sum(1 for d in deps if d.startswith(C.DOSSIER + '/textures/')), 3)
        self.assertTrue(any('relu par DECA' in line for line in lines))
        for path, data in m3d.fichiers:
            if not path.endswith('.ddsc'):
                with self.subTest(path=path):
                    self.assertEqual(AW.verifier_aller_retour(data), [])


if __name__ == '__main__':
    unittest.main()
