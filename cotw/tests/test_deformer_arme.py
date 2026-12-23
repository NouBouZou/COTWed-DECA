#!/usr/bin/env python3
"""
Tests de cotw/modele_maillage.py (sommets d'un .meshc, chemin d'un .modelc, os d'un .bsk) et de cotw/deformer_arme.py
(assemblage de l'entite d'arme).

Sans fichier du jeu : deplacement d'un os dans un squelette fabrique (havok_fabrique), refus, entite sans le modele
voulu. Avec l'entite d'une arme clonee du jeu (variable d'environnement COTWED_ARME_EE : fichier .ee, par exemple
D:\\dev\\mods\\test_weapon_clone_3\\dropzone\\editor\\entities\\hp_weapons\\weapon_rifles_01\\equipment_weapon_ba_rifle_243_test_01.ee) :
sommets deplaces et relus, entite reecrite. Si COTWED_ARME_REF donne en plus le dossier d'un mod de reference
(par exemple D:\\dev\\mods\\essai_maillage_os, valide en jeu), les fichiers produits doivent lui etre identiques a
l'octet.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_deformer_arme.py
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
import adf_fabrique as F  # noqa: E402
import amf_ecriture as AW  # noqa: E402
import deformer_arme as DA  # noqa: E402
import havok_fabrique as HF  # noqa: E402
import modele_maillage as MM  # noqa: E402
import sarc as S  # noqa: E402
import test_cloner_arme as TC  # noqa: E402
import deca.ff_havok as H  # noqa: E402

EE = os.environ.get('COTWED_ARME_EE')
REF = os.environ.get('COTWED_ARME_REF')

POSES = [((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0), (1.0, 1.0, 1.0)),
         ((0.5, 0.25, -1.0), (0.0, 0.0, 0.0, 1.0), (1.0, 1.0, 1.0)),
         ((0.0, 0.0, -0.5), (0.0, 0.0, 0.0, 1.0), (1.0, 1.0, 1.0))]


def squelette(bones=('Root', 'pipe', 'Tip')):
    return HF.skeleton_and_animation(bones=bones, parents=(-1, 0, 1), poses=POSES)


def deformation(**kw):
    base = dict(modele='models/a/arme', nouveau_modele='models/cotwed/arme', decalage=-0.15, seuil=-0.7)
    base.update(kw)
    return DA.Deformation(**base)


class TestOs(unittest.TestCase):
    def test_only_one_float_of_one_bone_changes(self):
        data = squelette()
        out = MM.deplacer_os(data, 'pipe', -0.15)
        self.assertEqual(len(out), len(data))
        self.assertEqual(sum(1 for a, b in zip(data, out) if a != b) <= 4, True)
        avant, apres = H.skeletons(data)[0]['bones'], H.skeletons(out)[0]['bones']
        self.assertAlmostEqual(apres[1]['translation'][2], -1.15, places=6)
        self.assertEqual(apres[1]['translation'][:2], avant[1]['translation'][:2])
        for k in (0, 2):
            self.assertEqual(apres[k], avant[k])

    def test_axis(self):
        out = MM.deplacer_os(squelette(), 'pipe', 0.5, axe=0)
        self.assertEqual(H.skeletons(out)[0]['bones'][1]['translation'], [1.0, 0.25, -1.0])

    def test_reads_back_as_a_packfile(self):
        out = MM.deplacer_os(squelette(), 'Tip', 1.0, axe=1)
        self.assertEqual([b['name'] for b in H.skeletons(out)[0]['bones']], ['Root', 'pipe', 'Tip'])
        self.assertEqual(H.skeletons(out)[0]['bones'][2]['translation'], [0.0, 1.0, -0.5])

    def test_refusals(self):
        with self.assertRaises(MM.EModeleMaillage):
            MM.deplacer_os(squelette(), 'inconnu', 0.1)
        with self.assertRaises(MM.EModeleMaillage):
            MM.deplacer_os(squelette(bones=('pipe', 'pipe', 'Tip')), 'pipe', 0.1)
        with self.assertRaises(MM.EModeleMaillage):
            MM.deplacer_os(squelette(), 'pipe', 0.1, axe=3)


class TestRefus(unittest.TestCase):
    def test_not_a_modelc_nor_a_meshc(self):
        data = F.armetune()
        with self.assertRaises(MM.EModeleMaillage):
            MM.changer_maillage(data, 'models/x.meshc')
        with self.assertRaises(MM.EModeleMaillage):
            MM.deplacer_sommets(data, -0.1, 0.0)

    def test_mesh_path_needs_its_extension(self):
        with self.assertRaises(MM.EModeleMaillage):
            MM.changer_maillage(F.armetune(), 'models/x')

    def test_deformation_arguments(self):
        for kw in (dict(modele='models/cotwed/arme'), dict(modele='models\\a\\arme'), dict(nouveau_modele='x/y.meshc'),
                   dict(os='pipe'), dict(squelette='sk/a'), dict(squelette='sk/a', nouveau_squelette='sk/b'),
                   dict(nouveau_squelette='sk/b', os='pipe')):
            with self.subTest(kw=kw):
                with self.assertRaises(DA.EDeformer):
                    DA._verifier(deformation(**kw))
        DA._verifier(deformation())
        DA._verifier(deformation(squelette='sk/a', nouveau_squelette='sk/b', os='pipe'))

    def test_entity_without_the_model(self):
        with self.assertRaises(DA.EDeformer) as c:
            DA.deformer(TC.entity_bytes(), 'editor/entities/x.ee', deformation())
        self.assertIn('models/a/arme.meshc', str(c.exception))

    def test_path_of_the_entity(self):
        p = Path('D:/dev/mods/essai/dropzone/editor/entities/hp_weapons/weapon_rifles_01/arme.ee')
        self.assertEqual(DA._chemin_ee(p), 'editor/entities/hp_weapons/weapon_rifles_01/arme.ee')
        with self.assertRaises(DA.EDeformer):
            DA._chemin_ee(Path('D:/dev/arme.ee'))


class TestEcrasement(unittest.TestCase):
    """main() refuse d'ecraser un fichier de la sortie, sauf avec --ecraser, et n'ecrit alors rien du tout."""

    @staticmethod
    def lancer(dossier, *options):
        entite = Path(dossier) / 'arme.ee'
        entite.write_bytes(b'x')
        neufs = {'models/a.meshc': b'neuf', 'editor/entities/x.ee': b'neuf'}
        with mock.patch.object(DA, 'deformer', return_value=neufs):
            return DA.main([str(entite), '--modele', 'models/a', '--nouveau-modele', 'models/b', '--decalage', '0',
                            '--seuil', '0', '--chemin-ee', 'editor/entities/x.ee', '--sortie', dossier, *options])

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


@unittest.skipUnless(EE, 'COTWED_ARME_EE non defini (entite .ee d\'une arme clonee)')
class TestAvecEntite(unittest.TestCase):
    MODELE = 'models/hp_weapons/rifle_bolt_action_01/w_carbon_rifle_body'
    NOUVEAU = 'models/hp_weapons/cotwed/essai_ranger_body'
    SQUELETTE = 'animations/skeletons/hp_weapons/w_carbon_bolt_action_01'
    NOUVEAU_SQ = 'animations/skeletons/hp_weapons/cotwed_essai_ranger'

    @classmethod
    def setUpClass(cls):
        cls.ee = Path(EE).read_bytes()
        cls.chemin = DA._chemin_ee(Path(EE))
        cls.sarc = S.parse(cls.ee)
        cls.meshc = next(e.data for e in cls.sarc.entries if e.path == cls.MODELE + '.meshc')

    def fabriquer(self, avec_os):
        d = DA.Deformation(self.MODELE, self.NOUVEAU, -0.15, -0.70)
        if avec_os:
            d.squelette, d.nouveau_squelette, d.os = self.SQUELETTE, self.NOUVEAU_SQ, 'pipe'
        log = []
        return DA.deformer(self.ee, self.chemin, d, log), log

    @staticmethod
    def positions(meshc):
        sc, inst = AW.lire(meshc)
        buf = inst[1][2]['VertexBuffers'][0]['Data']
        out = []
        for m in inst[0][2]['LodGroups'][0]['Meshes']:
            echelle = float(np.frombuffer(bytes(m['StreamAttributes'][0]['PackingData']), '<f4')[0])
            flux = np.frombuffer(bytes(buf), MM.SOMMET, m['VertexCount'], m['VertexStreamOffsets'][0])
            out.append(flux['p'].astype(float) / 32767 * echelle)
        return out, inst[0][2]

    def test_vertices_moved_and_the_rest_kept(self):
        data, deplaces, total = MM.deplacer_sommets(self.meshc, -0.15, -0.70)
        self.assertEqual(AW.verifier_aller_retour(data), [])
        avant, _ = self.positions(self.meshc)
        apres, entete = self.positions(data)
        choix = avant[0][:, 2] < -0.70
        self.assertEqual((deplaces, total), (int(choix.sum()), len(choix)))
        self.assertGreater(deplaces, 0)
        tol = 2 * float(np.frombuffer(bytes(AW.lire(data)[1][0][2]['LodGroups'][0]['Meshes'][0]['StreamAttributes'][0]
                                            ['PackingData']), '<f4')[0]) / 32767
        np.testing.assert_allclose(apres[0][choix, 2], avant[0][choix, 2] - 0.15, atol=tol)
        np.testing.assert_allclose(apres[0][~choix], avant[0][~choix], atol=tol)
        np.testing.assert_allclose(apres[1], avant[1], atol=tol)
        boite = entete['BoundingBox']
        self.assertAlmostEqual(boite['Min'][2], float(apres[0][:, 2].min()), delta=tol)

    def test_threshold_side_and_axis(self):
        _, bas, total = MM.deplacer_sommets(self.meshc, 0.0, -0.70)
        _, haut, total2 = MM.deplacer_sommets(self.meshc, 0.0, -0.70, en_dessous=False)
        self.assertEqual((bas + haut <= total, total), (True, total2))
        with self.assertRaises(MM.EModeleMaillage):
            MM.deplacer_sommets(self.meshc, 0.0, 0.0, maillage=99)

    def test_files_of_the_mod(self):
        for avec_os in (False, True):
            with self.subTest(avec_os=avec_os):
                fichiers, log = self.fabriquer(avec_os)
                attendus = {self.NOUVEAU + '.meshc', self.NOUVEAU + '.modelc', self.chemin}
                if avec_os:
                    attendus.add(self.NOUVEAU_SQ + '.bsk')
                self.assertEqual(set(fichiers), attendus)
                sc, inst = AW.lire(fichiers[self.NOUVEAU + '.modelc'])
                self.assertEqual(inst[0][2]['Mesh'], self.NOUVEAU + '.meshc')
                r = S.parse(fichiers[self.chemin])
                chemins = [e.path for e in r.entries]
                self.assertEqual(len(chemins), len(self.sarc.entries))
                self.assertNotIn(self.MODELE + '.meshc', chemins)
                self.assertIn(self.NOUVEAU + '.meshc', chemins)
                self.assertEqual((self.NOUVEAU_SQ + '.bsk' in chemins), avec_os)
                self.assertEqual((self.SQUELETTE + '.bsk' in chemins), not avec_os)
                self.assertEqual(sum('sommets deplaces' in x for x in log), 1)

    def test_the_game_files_are_untouched(self):
        fichiers, _ = self.fabriquer(True)
        r = {e.path: e.data for e in S.parse(fichiers[self.chemin]).entries}
        for e in self.sarc.entries:
            if e.path not in (self.MODELE + '.meshc', self.MODELE + '.modelc', self.SQUELETTE + '.bsk') \
                    and not e.path.endswith('.epe'):
                self.assertEqual(r[e.path], e.data, e.path)

    @unittest.skipUnless(REF, 'COTWED_ARME_REF non defini (dossier d\'un mod de reference)')
    def test_identical_to_the_reference_mod(self):
        fichiers, _ = self.fabriquer(True)
        for chemin, data in fichiers.items():
            with self.subTest(chemin=chemin):
                self.assertEqual((Path(REF) / 'dropzone' / chemin).read_bytes(), data)


if __name__ == '__main__':
    unittest.main()
