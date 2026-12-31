#!/usr/bin/env python3
"""
Tests de cotw/automate_arme.py : un nom d'animations neuf dans les automates du joueur, sur un automate synthetique
(arme_animee.py).

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_automate_arme.py
"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import _projet  # noqa: E402,F401
import arme_animee as F  # noqa: E402
import automate_arme as AU  # noqa: E402
import deca.ff_rtpc_write as W  # noqa: E402
from objets import EClone  # noqa: E402

NEUF = 'MOD_WEAPON_NEUVE'


def vues(octets, arme):
    """Pour chaque etat (et les communes) : la suite des transitions que peut prendre une arme portant ce nom, chacune
    avec ses autres conditions et ses deux valeurs."""
    a = AU._Automate(octets)
    noms = [bytes(W.node_get_prop(c, AU.H_NOM).data) for c in a.conditions]
    armes = [W.node_get_prop(c, AU.H_MODIFICATEUR) for c in a.conditions]
    armes = [None if p is None else bytes(p.data).decode() for p in armes]
    out = []
    for liste in a.listes:
        suite = []
        for t in liste:
            rangs, attendu = a.tranche(a.transitions[t])
            conditions = [(r, bool(attendu >> k & 1)) for k, r in enumerate(rangs)]
            if all((armes[r] == arme) == veut for r, veut in conditions if armes[r] is not None):
                suite.append((tuple((noms[r], veut) for r, veut in conditions if armes[r] is None),
                              tuple(v[t] for v in a.par_transition)))
        out.append(suite)
    return out


class TestAutomate(unittest.TestCase):
    def test_new_weapon_takes_the_same_transitions_and_the_others_are_untouched(self):
        avant = F.automate()
        apres, ajoutees = AU.ajouter(avant, F.MOD, NEUF)
        self.assertEqual(ajoutees, 2)
        self.assertNotEqual(vues(avant, NEUF), vues(avant, F.MOD))         # sans rien, le nom neuf perd des transitions
        self.assertEqual(vues(apres, NEUF), vues(avant, F.MOD))
        for arme in (F.MOD, F.AUTRE_MOD):
            self.assertEqual(vues(apres, arme), vues(avant, arme))
        a = AU._Automate(apres)
        hashes = [c.name_hash for c in a.conditions]
        self.assertEqual(hashes, sorted(hashes))
        self.assertEqual(dict(zip(a.comptes[::2], a.comptes[1::2])), {F.TYPE_MODIFICATEUR: 3, F.TYPE_SPRINT: 2})
        self.assertEqual([a.types[i] for i, c in enumerate(a.conditions)
                          if W.node_get_prop(c, AU.H_MODIFICATEUR) is not None], [F.TYPE_MODIFICATEUR] * 3)
        premier = W.node_get_prop(a.machine.child_table[0].child_table[0], AU.H_CONDITIONS_DE).data    # autre noeud
        self.assertEqual(bytes(W.node_get_prop(a.conditions[a.refs[premier[0]]], AU.H_NOM).data), b'C_IS_SPRINTING')

    def test_copy_is_tried_right_after_the_original(self):
        a = AU._Automate(AU.ajouter(F.automate(), F.MOD, NEUF)[0])
        self.assertEqual(a.listes, [[0, 5, 1, 6, 3], [2, 4], [0, 5]])

    def test_name_not_asked_for_leaves_the_file_alone(self):
        avant = F.automate()
        apres, ajoutees = AU.ajouter(avant, 'MOD_WEAPON_ABSENTE', NEUF)
        self.assertIs(apres, avant)
        self.assertEqual(ajoutees, 0)

    def test_automata_of_two_mods_are_reunited(self):
        avant = F.automate()
        une = AU.ajouter(avant, F.MOD, NEUF)[0]
        autre = AU.ajouter(avant, F.MOD, NEUF + '_2')[0]
        deux = AU.reunir(avant, [une, autre])
        self.assertEqual(deux, AU.ajouter(une, F.MOD, NEUF + '_2')[0])
        self.assertEqual(AU.reunir(avant, [deux, une]), deux)           # un mod a deux armes, et l'une d'elles seule
        ailleurs = AU.ajouter(avant, F.AUTRE_MOD, NEUF)[0]
        with self.assertRaises(EClone):                                 # meme nom, autre arme copiee
            AU.reunir(avant, [une, ailleurs])
        remplaces = []                                                  # la derniere l'emporte pour ce nom seul
        reunies = AU.reunir(avant, [deux, ailleurs], remplaces)
        self.assertEqual(remplaces, [NEUF])
        self.assertEqual(reunies, AU.ajouter(AU.ajouter(avant, F.AUTRE_MOD, NEUF)[0], F.MOD, NEUF + '_2')[0])

    def test_first_take_out_memory_is_shared(self):
        avant = F.automate(cle=F.MOD)
        apres, ajoutees = AU.ajouter(avant, F.MOD, NEUF)
        self.assertEqual(ajoutees, 2)
        self.assertEqual(vues(apres, NEUF), vues(avant, F.MOD))
        self.assertTrue(AU.suit_une_cle(apres, F.MOD))
        self.assertFalse(AU.suit_une_cle(apres, NEUF))

    def test_second_weapon_on_the_first(self):
        une = AU.ajouter(F.automate(), F.MOD, NEUF)[0]
        deux, ajoutees = AU.ajouter(une, F.MOD, NEUF + '_2')
        self.assertEqual(ajoutees, 2)
        for arme in (F.MOD, NEUF, NEUF + '_2'):
            self.assertEqual(vues(deux, arme), vues(F.automate(), F.MOD))

    def test_refusals(self):
        une = AU.ajouter(F.automate(), F.MOD, NEUF)[0]
        for quoi, octets, mot in (('nom deja pris', une, 'already in it'),
                                  ('condition niee', F.automate(attendus=(0,)), 'is not')):
            with self.subTest(quoi):
                with self.assertRaisesRegex(EClone, mot):
                    AU.ajouter(octets, F.MOD, NEUF)


if __name__ == '__main__':
    unittest.main()
