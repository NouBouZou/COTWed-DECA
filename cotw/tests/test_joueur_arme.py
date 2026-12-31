#!/usr/bin/env python3
"""
Tests de cotw/joueur_arme.py : gestes du joueur propres a une arme maison (tables d'animations, archive du joueur,
retouches), sur des fichiers synthetiques (arme_animee.py).

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_joueur_arme.py
"""
import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import _projet  # noqa: E402,F401
import animations_arme as AA  # noqa: E402
import arme_animee as F  # noqa: E402
import ban_ecriture as BE  # noqa: E402
import gestes_arme as GA  # noqa: E402
import joueur_arme as JA  # noqa: E402
import sarc as S  # noqa: E402
import deca.ff_rtpc_write as W  # noqa: E402
from objets import EClone  # noqa: E402

SOURCE, NOM, NEUF = 'equipment_weapon_ba_rifle_243_01', 'equipment_weapon_ba_rifle_243_neuve_01', 'MOD_WEAPON_NEUVE'
GESTE = {'to_reload/RightHand.r': np.array([0, 0, 1.0, 0])}


def copie(asb, base):
    """Animation ``base`` de la nouvelle arme dans une table du joueur."""
    nom = AA.nom_animation(base, [NEUF])
    return next(n for n in AA._table(W.rtpc_from_bytes(asb)).child_table if AA.texte(n, AA.H_ID) == nom)


def messages(animation):
    """[(temps, message, argument, argument 2)], ranges."""
    liste = W.node_get_child(animation, JA.H_MESSAGES)
    valeur = lambda p: p.decode() if isinstance(p, (bytes, bytearray)) else p
    return sorted((round(W.node_get_prop(n, JA.H_TEMPS).data, 5),) + tuple(
        valeur(W.node_get_prop(n, h).data) for h in (JA.H_MESSAGE, JA.H_ARG1, JA.H_ARG2)) for n in liste.child_table)


class TestJoueur(unittest.TestCase):
    def setUp(self):
        self.jeu = {AA.FP: F.table_gestes(), AA.TP: F.table_gestes(), JA.JOUEUR: F.archive_joueur()}

    def regler(self, gestes, facteur=None, jeu=None):
        ee, fichiers, rapport = JA.regler(F.entite_animee(), SOURCE, NOM, 'corps', gestes, facteur,
                                          F.lire_de(jeu or self.jeu), NEUF)
        modificateur, couche, _ = AA.reperes(W.rtpc_from_bytes(next(
            e.data for e in S.parse(ee).entries if e.path.endswith('.epe'))))
        self.assertEqual(modificateur, NEUF)
        return couche, fichiers, rapport

    def test_new_gesture_goes_in_the_archive_next_to_the_original(self):
        couche, fichiers, _ = self.regler(JA.GestesJoueur(GESTE))
        self.assertEqual(couche, F.COUCHE + '.al')                             # sans cadence, la couche de l'arme reste
        self.assertEqual(sorted(fichiers), sorted([AA.FP, AA.TP, JA.JOUEUR]))
        chemins = [e.path for e in S.parse(fichiers[JA.JOUEUR]).entries]
        neuf = 'animations/hp_characters/cotwed_corps/to_reload.ban'
        self.assertEqual(chemins[-2:], [F.DOSSIER_JOUEUR + 'to_reload.ban', neuf])
        donnees = {e.path: e.data for e in S.parse(fichiers[JA.JOUEUR]).entries}
        for e in S.parse(self.jeu[JA.JOUEUR]).entries:
            if e.path != AA.MAINS:
                self.assertEqual(donnees[e.path], e.data)
        lu = BE.Ban(donnees[neuf], F.OS_JOUEUR).lire('RightHand')
        self.assertTrue(np.allclose(np.abs(lu), (0, 0, 1, 0)))
        for table in (AA.FP, AA.TP):
            anim = next(c for c in copie(fichiers[table], 'UB_RELOAD_MAGAZINE_INTO').child_table
                        if W.node_get_prop(c, GA.H_HASH) is not None)
            self.assertEqual((AA.texte(anim, GA.H_CHEMIN), W.node_get_prop(anim, GA.H_HASH).data), (GA.fbx(neuf), W.name_hash(neuf)))
        copie(donnees[AA.MAINS], 'HANDS_IDLE')                                  # position des doigts copiee aussi

    def test_archive_left_alone_when_nothing_changes_in_it(self):
        self.jeu[JA.JOUEUR] = F.archive_joueur('MOD_WEAPON_AUTRE')
        _, fichiers, _ = self.regler(JA.GestesJoueur(retouches=[{'gestes': ['aim'], 'vitesse': 0.5}]))
        self.assertNotIn(JA.JOUEUR, fichiers)

    def test_rules(self):
        regles = [{'table': 'premiere', 'gestes': ['to_*'], 'vitesse': 0.8, 'messages': {'fp_weapon_to_aim': 0.5},
                   'ordre': ['UB_ACT_RELOAD_CYCLE', 1, 0.16]},
                  {'table': 'premiere', 'envoie': 'UB_ACT_RELOAD_*', 'ordre': ['UB_ACT_RELOAD_CYCLE', 1, 0.0]},
                  {'table': 'troisieme', 'ids': ['*MAGAZINE*_INTO'], 'vitesse': 0.5}]
        _, fichiers, rapport = self.regler(JA.GestesJoueur(retouches=regles))
        ouverture = copie(fichiers[AA.FP], 'UB_RELOAD_MAGAZINE_INTO')
        self.assertAlmostEqual(W.node_get_prop(ouverture, AA.H_VITESSE).data, 0.8, places=6)
        self.assertEqual(messages(ouverture), [(0.0, 'weapon_msg_do_act', 'UB_ACT_TO_RELOAD', 0),
                                               (0.16, 'weapon_msg_do_act', 'UB_ACT_RELOAD_CYCLE', 1),
                                               (0.5, 'play_sound', 'x', 'fp_weapon_to_aim')])
        self.assertEqual(messages(copie(fichiers[AA.FP], 'UB_RELOAD_CYCLE')),
                         [(0.0, 'weapon_msg_do_act', 'UB_ACT_RELOAD_CYCLE', k) for k in (0, 1)])
        self.assertEqual(messages(copie(fichiers[AA.FP], 'UB_AIM')), [(0.0, 'weapon_msg_do_act', 'UB_ACT_AIM', 0)])
        troisieme = copie(fichiers[AA.TP], 'UB_RELOAD_MAGAZINE_INTO')
        self.assertEqual(W.node_get_prop(troisieme, AA.H_VITESSE).data, 0.5)
        self.assertEqual(len(messages(troisieme)), 2)
        self.assertEqual(sum('rule ' in x for x in rapport), 3)

    def test_cadence_and_gestures_share_the_same_tables(self):
        couche, fichiers, _ = self.regler(JA.GestesJoueur(GESTE), 0.5)
        self.assertNotEqual(couche, F.COUCHE + '.al')
        for table in (AA.FP, AA.TP):
            v = F.vitesses(fichiers[table])
            self.assertEqual(v[AA.nom_animation('UB_RELOAD_CYCLE', [NEUF])], 0.75)
            self.assertEqual(v[AA.nom_animation('UB_RELOAD_CYCLE', [F.MOD])], 1.5)

    def test_refusals(self):
        regle = lambda **r: JA.GestesJoueur(retouches=[r])
        cas = [(JA.GestesJoueur({'os.noms': np.array(['a']), 'os.parents': np.array(['Spine']), 'os.positions': np.zeros((1, 3))}),
                'player skeleton'),
               (JA.GestesJoueur({'autre/Spine.r': (0, 0, 0, 1)}), 'no animation'), (JA.GestesJoueur({'inconnu/Spine.r': (0, 0, 0, 1)}), 'inconnu'),
               (regle(ids=['ABSENT'], vitesse=0.5), 'changes nothing'), (regle(ids=['*']), 'no effect'),
               (regle(table='quatrieme', vitesse=1), 'quatrieme'), (regle(vite=1), 'fields'), (regle(ids='UB_AIM', vitesse=1), 'list'),
               (regle(ordre=['X', 1]), 'ordre'), (regle(messages={'x': -1}), 'messages'),
               (regle(gestes=['long'], ordre=['UB_ACT_X', 1, 0.0]), 'as many messages')]
        for gestes, mot in cas:
            with self.subTest(mot=mot), self.assertRaisesRegex(EClone, mot):
                self.regler(gestes)

    def test_automata_of_the_archive_learn_the_new_name(self):
        jeu = {**self.jeu, JA.JOUEUR: F.archive_joueur(automates=True)}
        _, fichiers, rapport = self.regler(JA.GestesJoueur(GESTE), jeu=jeu)
        donnees = {e.path: e.data for e in S.parse(fichiers[JA.JOUEUR]).entries}
        for chemin in AA.AUTOMATES:
            self.assertIn(NEUF.encode() + b'\0', donnees[chemin])
        self.assertIn('4 automaton transition(s)', ' '.join(rapport))


if __name__ == '__main__':
    unittest.main()
