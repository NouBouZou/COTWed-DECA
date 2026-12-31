#!/usr/bin/env python3
"""
Tests de cotw/animations_arme.py : jeu d'animations propre a une arme, sur une entite et des tables du joueur
synthetiques (arme_animee.py).

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_animations_arme.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import animations_arme as AA  # noqa: E402
import arme_animee as A  # noqa: E402
import test_cloner_arme as TC  # noqa: E402
import deca.ff_rtpc_write as W  # noqa: E402
from objets import EClone  # noqa: E402

NEUF = 'MOD_WEAPON_ESSAI'


class TestNoms(unittest.TestCase):
    def test_long_modifier_lists_are_cut_and_hashed(self):
        self.assertEqual(AA.nom_animation('UB_AIM', ['MOD_A', 'MOD_B']), 'UB_AIM_ORDMOD_MOD_A_MOD_B')
        suite = 'MOD_' + 'X' * 60
        self.assertEqual(AA.nom_animation('UB_AIM', [suite]), 'UB_AIM_ORDMOD_' + suite[:50] + str(W.name_hash(suite)))

    def test_names_follow_the_weapon_name(self):
        couche = 'a/b/rifle_243_01.al'
        self.assertEqual(AA.noms_propres(TC.WEAPON, TC.NEW, couche),
                         ('MOD_WEAPON_RIFLE_243_TEST_01', 'a/b/rifle_243_test_01.al'))
        self.assertEqual(AA.noms_propres(TC.WEAPON, TC.NEW, 'a/w001.al'),      # couche sans rapport avec le nom de l'arme
                         ('MOD_WEAPON_BA_RIFLE_243_TEST_01', 'a/ba_rifle_243_test_01.al'))
        self.assertEqual(AA.noms_propres(TC.WEAPON, TC.NEW, couche, NEUF)[0], NEUF)
        for mauvais in ('ESSAI', 'MOD_WEAPON_essai', 'MOD_WEAPON_A B', 'MOD_WEAPON_É'):
            with self.subTest(mauvais):
                with self.assertRaises(EClone):
                    AA.noms_propres(TC.WEAPON, TC.NEW, couche, mauvais)

    def test_factor(self):
        for bon in (1, 0.94, 0.1, 5):
            AA.valider_facteur(bon)
        for mauvais in (0, -1, 94, float('nan'), float('inf'), '0.94', True, None):
            with self.subTest(mauvais):
                with self.assertRaises(EClone):
                    AA.valider_facteur(mauvais)


class TestJoueur(unittest.TestCase):
    def test_copies_get_the_new_speed_and_the_others_keep_theirs(self):
        avant = A.table_joueur()
        apres, neuves, rapides = AA.joueur(avant, A.MOD, NEUF, 0.5)
        self.assertEqual((neuves, rapides), (4, 2))
        v0, v1 = A.vitesses(avant), A.vitesses(apres)
        self.assertEqual({k: v1[k] for k in v0}, v0)
        self.assertEqual({k: v for k, v in v1.items() if k not in v0}, {
            AA.nom_animation('UB_AIM', [NEUF]): 1.0,
            AA.nom_animation('UB_AIM', ['MOD_PRONE', A.MOD_LONG, NEUF]): 1.0,
            AA.nom_animation('UB_RELOAD_CYCLE', [NEUF]): 0.75,
            AA.nom_animation('UB_RELOAD_CYCLE', ['MOD_PRONE', A.MOD_LONG, NEUF]): 0.75})

    def test_new_variants_are_numbered_after_the_others_and_sorted_by_hash(self):
        apres = AA.joueur(A.table_joueur(), A.MOD, NEUF, 0.5)[0]
        table = AA._table(W.rtpc_from_bytes(apres))
        hashes = [n.name_hash for n in table.child_table]
        self.assertEqual(hashes, sorted(hashes))
        noeud = W.node_get_child(table, W.name_hash('UB_AIM'))
        liste = W.node_get_child(noeud, AA.H_VARIANTES)
        rangs = [n.name_hash for n in liste.child_table]
        self.assertEqual(rangs, sorted(W.name_hash(str(i)) for i in range(5)))

    def test_two_weapons_share_the_same_table(self):
        une = AA.joueur(A.table_joueur(), A.MOD, NEUF, 0.5)[0]
        deux = AA.joueur(une, A.MOD, NEUF + '_2', 2.0)[0]
        v = A.vitesses(deux)
        self.assertEqual([v[AA.nom_animation('UB_RELOAD_CYCLE', [m])] for m in (A.MOD, NEUF, NEUF + '_2')], [1.5, 0.75, 3.0])
        with self.assertRaises(EClone):        # nom deja pris
            AA.joueur(une, A.MOD, NEUF, 2.0)

    def test_tables_of_two_mods_are_reunited(self):
        avant = A.table_joueur()
        une = AA.joueur(avant, A.MOD, NEUF, 0.5)[0]
        autre = AA.joueur(avant, A.MOD, NEUF + '_2', 2.0)[0]
        self.assertEqual(AA.reunir(avant, [une, autre]), AA.joueur(une, A.MOD, NEUF + '_2', 2.0)[0])
        self.assertEqual(AA.reunir(avant, [une, une]), une)
        plus_vite = AA.joueur(avant, A.MOD, NEUF, 3.0)[0]
        with self.assertRaisesRegex(EClone, 'different animations'):
            AA.reunir(avant, [une, plus_vite])
        # deux versions d'un meme mod, a cote d'un autre : seule la derniere version de ce jeu l'emporte
        remplaces = []
        reunies = AA.reunir(avant, [AA.reunir(avant, [une, autre]), plus_vite], remplaces)
        self.assertEqual((remplaces, reunies), ([NEUF], AA.joueur(plus_vite, A.MOD, NEUF + '_2', 2.0)[0]))
        arbre = W.rtpc_from_bytes(une)
        W.node_get_prop(W.node_get_child(AA._table(arbre), W.name_hash('UB_AIM')), AA.H_VITESSE).data = 2.0
        with self.assertRaisesRegex(EClone, 'animations of the game'):
            AA.reunir(avant, [W.rtpc_to_binary(arbre), autre])

    def test_weapon_unknown_to_the_table_refused(self):
        with self.assertRaises(EClone):
            AA.joueur(A.table_joueur(), 'MOD_WEAPON_ABSENT', NEUF, 0.5)

    def test_verification_catches_another_change(self):
        avant = A.table_joueur()
        apres, neuves, _ = AA.joueur(avant, A.MOD, NEUF, 0.5)
        AA._verifier_joueur(avant, apres, NEUF, neuves)
        arbre = W.rtpc_from_bytes(apres)
        W.node_get_prop(W.node_get_child(AA._table(arbre), W.name_hash('UB_AIM')), AA.H_VITESSE).data = 2.0
        with self.assertRaises(EClone):
            AA._verifier_joueur(avant, W.rtpc_to_binary(arbre), NEUF, neuves)


class TestArme(unittest.TestCase):
    def regler(self, ee, fichiers=None, facteur=0.5):
        lire = A.lire_de(dict({AA.FP: A.table_joueur(), AA.TP: A.table_joueur()}, **(fichiers or {})))
        return AA.regler_cadence(ee, TC.WEAPON, TC.NEW, facteur, lire)

    def test_weapon_gets_its_own_animations(self):
        for enfant in (False, True):           # chemin de la couche dans le noeud de l'arme, ou dans un noeud a part
            with self.subTest(enfant=enfant):
                avant = A.entite(A.epe(enfant=enfant))
                out, tables, _ = self.regler(avant)
                s = {e.path: e for e in A.S.parse(out).entries}
                couche = A.COUCHE.replace('243_01', '243_test_01')
                epe = next(e.data for v, e in s.items() if v.endswith('.epe'))
                self.assertEqual(AA.reperes(W.rtpc_from_bytes(epe)), ('MOD_WEAPON_RIFLE_243_TEST_01', couche + '.al', None))
                self.assertEqual(A.vitesses(s[couche + '.asb'].data), {
                    'ANIM_IDLE': 1.0, 'ANIM_RELOAD_CYCLE': 0.5, 'ANIM_RELOAD_CYCLE_WHILE_AIMING_FAST': 0.75})
                self.assertIn(couche + '.afsmb', s)
                self.assertNotIn(A.COUCHE + '.asb', s)
                self.assertEqual(sorted(tables), sorted([AA.FP, AA.TP]))
                self.assertIn(AA.nom_animation('UB_AIM', ['MOD_WEAPON_RIFLE_243_TEST_01']), A.vitesses(tables[AA.FP]))
                touches = [x.path for x, y in zip(A.S.parse(avant).entries, A.S.parse(out).entries)
                           if x.path != y.path or x.data != y.data or x.length != y.length]
                self.assertEqual([v.rsplit('.', 1)[-1] for v in touches], ['asb', 'afsmb', 'epe'])

    def test_second_layer_that_does_not_follow_the_bolt_is_kept(self):
        zero = 'animations/hp_statemachine/weapons/w001/zeroing'
        ee = A.entite(A.epe(additive=zero), additive=(zero, A.asb_arme(rearmement=False)))
        out, _, _ = self.regler(ee)
        epe = next(e.data for e in A.S.parse(out).entries if e.path.endswith('.epe'))
        self.assertEqual(AA.reperes(W.rtpc_from_bytes(epe))[2], zero + '.al')

    def test_name_written_in_the_player_archive_is_added_there(self):
        jeu = {AA.MAINS: A.table_mains(), AA.AUTOMATES[0]: A.automate(), AA.AUTOMATES[1]: A.automate(),
               AA.JOUEUR: A.archive_joueur(automates=True)}
        _, tables, rapport = self.regler(A.entite(), jeu)
        self.assertEqual(sorted(tables), sorted([AA.FP, AA.TP, AA.JOUEUR]))
        avant = {e.path: e.data for e in A.S.parse(jeu[AA.JOUEUR]).entries}
        apres = {e.path: e.data for e in A.S.parse(tables[AA.JOUEUR]).entries}
        self.assertEqual(list(apres), list(avant))
        self.assertEqual(sorted(p for p in avant if apres[p] != avant[p]), sorted(AA.CITATIONS))
        neuf = b'MOD_WEAPON_RIFLE_243_TEST_01\0'
        self.assertTrue(all(neuf in apres[p] for p in AA.CITATIONS))
        self.assertIn('1 finger position(s) copied, 4 automaton transition(s)', ' '.join(rapport))

    def test_archive_not_read_when_the_name_is_not_written_there(self):
        _, tables, rapport = self.regler(A.entite())          # pas d'archive dans le faux jeu : la lire echouerait
        self.assertEqual(sorted(tables), sorted([AA.FP, AA.TP]))
        self.assertNotIn('other players', ' '.join(rapport))

    def test_view_of_other_players_is_rebuilt(self):
        contenus = [(AA.AUTRES_JOUEURS[1], A.table_mains()), (AA.AUTRES_JOUEURS[0], A.automate()),
                    ('autre.ban', b'ban')]
        reseau = A.S.build(A.S.Sarc(2, [A.S.Entry(v, d, len(d)) for v, d in contenus]))[0]
        jeu = {AA.AUTRES_JOUEURS[0]: A.automate(), AA.AUTRES_JOUEURS[1]: A.table_mains(), AA.RESEAU: reseau}
        _, tables, rapport = self.regler(A.entite(), jeu)
        self.assertEqual(sorted(tables), sorted([AA.FP, AA.TP, AA.RESEAU]))
        avant = {e.path: e.data for e in A.S.parse(reseau).entries}
        apres = {e.path: e.data for e in A.S.parse(tables[AA.RESEAU]).entries}
        self.assertEqual(list(apres), list(avant))
        self.assertEqual(sorted(p for p in avant if apres[p] != avant[p]), sorted(AA.AUTRES_JOUEURS[:2]))
        self.assertIn('view of other players: 1 finger position(s)', ' '.join(rapport))

    def test_refusals(self):
        chien = 'animations/hp_statemachine/weapons/w001/hammer'
        cas = (('semi-automatique', A.entite(asb=A.asb_arme(rearmement=False))),
               ('chien a part', A.entite(A.epe(additive=chien), additive=(chien, A.asb_arme()))))
        for quoi, ee in cas:
            with self.subTest(quoi):
                with self.assertRaisesRegex(EClone, '^rate of fire: '):
                    self.regler(ee)

    def test_longer_name_in_the_other_files_is_not_a_citation(self):
        _, tables, _ = self.regler(A.entite(), {AA.CITATIONS[1]: A.MOD.encode() + b'_EXISTS\0'})
        self.assertNotIn(AA.JOUEUR, tables)


if __name__ == '__main__':
    unittest.main()
