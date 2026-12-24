#!/usr/bin/env python3
"""
Tests de cotw/son_arme.py : lecture et remplacement du son de tir d'une entite d'arme synthetique (arme_animee.py).

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_son_arme.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import arme_animee as A  # noqa: E402
import son_arme as SON  # noqa: E402
from objets import EClone  # noqa: E402


def contenu(ee, fin):
    return next(e.data for e in A.S.parse(ee).entries if e.path.endswith(fin))


class TestSon(unittest.TestCase):
    def test_reads_the_fire_sound(self):
        self.assertEqual(SON.son_de_tir(A.entite()), A.TIR)

    def test_replaces_it_everywhere_and_nothing_else(self):
        avant = A.entite()
        apres, rapport = SON.changer(avant, A.AUTRE)
        self.assertEqual(SON.son_de_tir(apres), A.AUTRE)
        self.assertEqual(contenu(apres, '.epe'), A.epe(tir=A.AUTRE))          # effet et table, a l'octet pres
        self.assertEqual(contenu(apres, '.fmod_guids'), contenu(A.entite(guids=(A.PERCUTEUR, A.AUTRE)), '.fmod_guids'))
        for x, y in zip(A.S.parse(avant).entries, A.S.parse(apres).entries):
            self.assertEqual((x.path, x.length), (y.path, y.length))
            if not x.path.endswith(('.epe', '.fmod_guids')):
                self.assertEqual(x.data, y.data)
        self.assertIn('2 endroits', rapport[0])

    def test_there_and_back(self):
        avant = A.entite()
        self.assertEqual(SON.changer(SON.changer(avant, A.AUTRE)[0], A.TIR)[0], avant)

    def test_weapon_without_its_fire_sound_in_the_table(self):
        apres, rapport = SON.changer(A.entite(A.epe(son_dans_table=False)), A.AUTRE)
        self.assertEqual(SON.son_de_tir(apres), A.AUTRE)
        self.assertIn('1 endroits', rapport[0])

    def test_new_sound_already_listed_is_not_listed_twice(self):
        ee = A.entite(guids=(A.AUTRE, A.TIR))
        self.assertEqual(contenu(SON.changer(ee, A.AUTRE)[0], '.fmod_guids'), contenu(ee, '.fmod_guids'))

    def test_refusals(self):
        for quoi, ee, son in (('sans son de tir', A.entite(A.epe(tir=None)), A.AUTRE),
                              ('meme son', A.entite(), A.TIR),
                              ('son absent de la liste', A.entite(guids=(A.PERCUTEUR,)), A.AUTRE)):
            with self.subTest(quoi):
                with self.assertRaises(EClone):
                    SON.changer(ee, son)


if __name__ == '__main__':
    unittest.main()
