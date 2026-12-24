#!/usr/bin/env python3
"""
Tests des animations propres a une arme maison : cotw/squelette_ecriture.py (os en plus), cotw/ban_ecriture.py (pistes
remplacees ou ajoutees) et cotw/gestes_arme.py (entite de l'arme), sur des fichiers synthetiques (arme_animee.py).

Avec la variable d'environnement COTWED_ARMES (dossier contenant des entites .ee d'armes du jeu), chaque squelette et chaque
animation qui s'y trouvent sont aussi reecrits a l'identique, ou refuses avec un message.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_gestes_arme.py
"""
import os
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
import sarc as S  # noqa: E402
import son_arme as SON  # noqa: E402
import squelette_ecriture as SE  # noqa: E402
import deca.ff_havok as H  # noqa: E402
import deca.ff_rtpc_write as W  # noqa: E402
from objets import EClone  # noqa: E402

ARMES = os.environ.get('COTWED_ARMES')
NEUTRE = (0.0, 0.0, 0.0, 1.0)


def tours(degres):
    """Quaternions de rotations autour de z."""
    a = np.radians(np.asarray(degres, float)) / 2
    return np.stack([0 * a, 0 * a, np.sin(a), np.cos(a)], 1)


class TestSquelette(unittest.TestCase):
    def test_new_bones_follow_the_original_ones(self):
        avant = F.bsk()
        neufs = [SE.Os('percuteur', 'bolt', (0.0, 0.01, 0.02)), SE.Os('ressort', 'percuteur', (0.1, 0, 0), (0, 0, 1.0, 0))]
        apres = H.skeletons(SE.ajouter(avant, neufs))[0]['bones']
        self.assertEqual(apres[:4], H.skeletons(avant)[0]['bones'])
        self.assertEqual([(b['name'], b['parent']) for b in apres[4:]], [('percuteur', 2), ('ressort', 4)])
        self.assertAlmostEqual(apres[4]['translation'][2], 0.02, places=6)
        self.assertEqual(tuple(apres[5]['rotation']), (0, 0, 1.0, 0))

    def test_nothing_to_add_gives_the_same_bytes(self):
        self.assertEqual(SE.ajouter(F.bsk(), []), F.bsk())

    def test_refusals(self):
        for os_, mot in ((SE.Os('bolt', 'trigger', (0, 0, 0)), 'existe deja'), (SE.Os('x', 'absent', (0, 0, 0)), 'parent'),
                         (SE.Os('pas bon', 'bolt', (0, 0, 0)), 'refuse')):
            with self.subTest(mot=mot), self.assertRaisesRegex(SE.ESquelette, mot):
                SE.ajouter(F.bsk(), [os_])
        with self.assertRaisesRegex(SE.ESquelette, 'Havok'):
            SE.ajouter(b'rien', [])

    def test_two_names_with_the_same_16_bit_hash_are_refused(self):
        voulu = H.bone_hash16('bolt')
        double = next(n for n in ('os_{}'.format(i) for i in range(1000000)) if H.bone_hash16(n) == voulu)
        with self.assertRaisesRegex(SE.ESquelette, 'hash'):
            SE.ajouter(F.bsk(), [SE.Os(double, 'Reference', (0, 0, 0))])


class TestBan(unittest.TestCase):
    def test_replaced_tracks_are_read_back_and_the_others_kept(self):
        avant = BE.Ban(F.ban(), F.OS)
        a = BE.Ban(F.ban(), F.OS)
        positions = np.stack([np.zeros(F.IMAGES), np.linspace(0, .05, F.IMAGES), np.full(F.IMAGES, .2)], 1)
        a.ecrire('bolt', BE.ROTATIONS, tours(range(0, 60, 5)))
        a.ecrire('bolt', BE.TRANSLATIONS, positions)
        b = BE.Ban(a.finir(), F.OS)
        self.assertTrue(np.allclose(b.lire('bolt'), tours(range(0, 60, 5)), atol=1e-6))
        self.assertTrue(np.allclose(b.lire('bolt', BE.TRANSLATIONS), positions, atol=1e-6))
        for os_ in ('Reference', 'weapon_handle', 'trigger'):
            for quoi in (BE.ROTATIONS, BE.TRANSLATIONS):
                self.assertTrue(np.array_equal(b.lire(os_, quoi), avant.lire(os_, quoi)))

    def test_fixed_value(self):
        a = BE.Ban(F.ban(), F.OS)
        a.ecrire('trigger', BE.TRANSLATIONS, (0.0, 0.5, 0.0))
        self.assertTrue(np.allclose(BE.Ban(a.finir(), F.OS).lire('trigger', BE.TRANSLATIONS), (0, .5, 0)))

    def test_track_added_for_a_new_bone(self):
        noms = list(F.OS) + ['ressort', 'percuteur']
        a = BE.Ban(F.ban(), noms)
        a.ajouter('ressort', tours(range(F.IMAGES)), (0.0, 0.1, 0.0))
        a.ajouter('percuteur', NEUTRE, (0.0, 0.0, 0.3))
        b = BE.Ban(a.finir(), noms)
        self.assertEqual(b.os, noms)
        self.assertTrue(np.allclose(b.lire('ressort'), tours(range(F.IMAGES)), atol=1e-6))
        self.assertTrue(np.allclose(b.lire('percuteur', BE.TRANSLATIONS), (0, 0, .3)))
        self.assertTrue(np.array_equal(b.lire('bolt', BE.TRANSLATIONS), a.lire('bolt', BE.TRANSLATIONS)))

    def test_a_quaternion_and_its_opposite_do_not_make_the_bone_spin(self):
        q = tours([0, 10, 20, 30] * 3)
        q[1::2] *= -1
        a = BE.Ban(F.ban(par_bloc=F.IMAGES), F.OS)
        a.ecrire('bolt', BE.ROTATIONS, q)
        lu = BE.Ban(a.finir(), F.OS).lire('bolt')
        self.assertTrue(((lu[1:] * lu[:-1]).sum(1) > 0).all())

    def test_refusals(self):
        noms = list(F.OS) + ['ressort']
        for faire, mot in ((lambda a: a.ecrire('ressort', BE.ROTATIONS, NEUTRE), 'pas de piste'),
                           (lambda a: a.ajouter('bolt', NEUTRE, (0, 0, 0)), 'deja'),
                           (lambda a: a.ecrire('bolt', BE.ROTATIONS, np.zeros((3, 4))), 'attendues'),
                           (lambda a: a.ecrire('bolt', BE.ROTATIONS, (0, 0, 0, 0)), 'nulle'),
                           (lambda a: a.ecrire('bolt', BE.TRANSLATIONS, (0, float('nan'), 0)), 'attendues')):
            with self.subTest(mot=mot), self.assertRaisesRegex(BE.EBan, mot):
                faire(BE.Ban(F.ban(), noms))
        with self.assertRaisesRegex(BE.EBan, 'prises'):
            BE.Ban(F.ban(prises=2), noms).ajouter('ressort', NEUTRE, (0, 0, 0))


def pistes(**autres):
    return {'essai_cycle/bolt.r': tours(range(F.IMAGES)), 'essai_cycle/ressort.t': np.array([0.0, 0.2, 0.0]),
            'os.noms': np.array(['ressort']), 'os.parents': np.array(['bolt']), 'os.positions': np.array([[0.0, 0.1, 0.0]]),
            **autres}


class TestGestes(unittest.TestCase):
    PROPRE = 'animations/hp_weapons/cotwed_corps/'
    COUCHE = 'animations/hp_statemachine/weapons/w001/rifle_243_neuve_01'

    def faire(self, gestes, nom='equipment_weapon_ba_rifle_243_neuve_01', ee=None, **autres):
        source = 'equipment_weapon_ba_rifle_243_01'
        ee, rapport = GA.arme(ee or F.entite_animee(), 'corps', source, nom, gestes, **autres)
        return {e.path: e.data for e in S.parse(ee).entries}, rapport

    @staticmethod
    def gestes_de(asb):
        """{animation_id: (chemin .fbx, hash du .ban, vitesse, fondu)}"""
        out = {}
        for n in AA._table(W.rtpc_from_bytes(asb)).child_table:
            anim = next(c for c in n.child_table if W.node_get_prop(c, GA.H_HASH) is not None)
            out[AA.texte(n, AA.H_ID)] = (AA.texte(anim, GA.H_CHEMIN), W.node_get_prop(anim, GA.H_HASH).data,
                                         W.node_get_prop(n, AA.H_VITESSE).data, W.node_get_prop(n, GA.H_FONDU).data)
        return out

    def test_changed_animation_gets_its_own_path_and_the_table_follows(self):
        r, rapport = self.faire(GA.Gestes(pistes()))
        neuf = self.PROPRE + 'essai_cycle.ban'
        self.assertNotIn(F.DOSSIER + 'essai_cycle.ban', r)
        self.assertEqual(r[F.DOSSIER + 'essai_idle.ban'], F.ban())
        noms = list(F.OS) + ['ressort']
        b = BE.Ban(r[neuf], noms)
        self.assertTrue(np.allclose(b.lire('bolt'), tours(range(F.IMAGES)), atol=1e-6))
        self.assertTrue(np.allclose(b.lire('ressort', BE.TRANSLATIONS), (0, .2, 0)))
        self.assertTrue(np.allclose(b.lire('ressort'), NEUTRE))                 # cle absente : place au repos
        g = self.gestes_de(r[self.COUCHE + '.asb'])
        attendu = (GA.fbx(neuf), W.name_hash(neuf))
        self.assertEqual([g[k][:2] for k in ('ANIM_RELOAD_CYCLE', 'ANIM_RELOAD_CYCLE_WHILE_AIMING_FAST')], [attendu] * 2)
        self.assertEqual(g['ANIM_IDLE'][0], GA.fbx(F.DOSSIER + 'essai_idle.ban'))
        self.assertIn(self.COUCHE + '.afsmb', r)
        self.assertNotIn(F.COUCHE + '.asb', r)
        self.assertEqual(AA.reperes(W.rtpc_from_bytes(next(d for p, d in r.items() if p.endswith('.epe'))))[1],
                         self.COUCHE + '.al')
        self.assertTrue(any('1 changee(s), 1 os neuf(s)' in x for x in rapport))

    def test_layer_already_owned_is_not_renamed(self):
        r, _ = self.faire(GA.Gestes(pistes()), couche_propre=True)
        self.assertEqual(self.gestes_de(r[F.COUCHE + '.asb'])['ANIM_RELOAD_CYCLE'][0], GA.fbx(self.PROPRE + 'essai_cycle.ban'))

    def test_ready_made_file_swap_and_settings(self):
        fichier = F.ban(images=5)
        r, _ = self.faire(GA.Gestes({}, {'essai_idle': fichier}, {'essai_cycle': 'essai_idle'},
                                    {'ANIM_RELOAD_CYCLE': {'vitesse': 0.8, 'fondu': 0.25}}, {'rifle_243_01': 'ma_couche'}))
        neuf = self.PROPRE + 'essai_idle.ban'
        self.assertEqual(r[neuf], fichier)
        g = self.gestes_de(r['animations/hp_statemachine/weapons/w001/ma_couche.asb'])
        self.assertEqual({v[:2] for v in g.values()}, {(GA.fbx(neuf), W.name_hash(neuf))})
        self.assertAlmostEqual(g['ANIM_RELOAD_CYCLE'][2], 0.8, places=6)
        self.assertEqual(g['ANIM_RELOAD_CYCLE'][3], 0.25)
        self.assertEqual(g['ANIM_RELOAD_CYCLE_WHILE_AIMING_FAST'][2:], (1.5, 0.0))

    def test_refusals(self):
        cas = [(GA.Gestes({'inconnue/bolt.r': NEUTRE}), 'inconnue'), (GA.Gestes({'essai_cycle/absent.r': NEUTRE}), 'os neuf'),
               (GA.Gestes({'essai_cycle': NEUTRE}), 'non prevue'), (GA.Gestes({'os.noms': np.array(['a'])}), 'absente'),
               (GA.Gestes(pistes(**{'os.positions': np.zeros((2, 3))})), 'os neufs'),
               (GA.Gestes(pistes(), {'essai_cycle': F.ban()}), 'a la fois'),
               (GA.Gestes({}, {'essai_cycle': b'pas une animation'}), 'essai_cycle.*illisible'),
               (GA.Gestes(a_la_place={'essai_cycle': 'absente'}), 'absente'),
               (GA.Gestes(reglages={'ANIM_ABSENTE': {'vitesse': 1}}), 'ANIM_ABSENTE'),
               (GA.Gestes(reglages={'ANIM_IDLE': {'vite': 1}}), 'vitesse'),
               (GA.Gestes(pistes(), couches={'autre': 'x'}), 'inconnue'), (GA.Gestes(pistes(), couches={'rifle_243_01': 'a b'}), 'refuse')]
        for gestes, mot in cas:
            with self.subTest(mot=mot), self.assertRaisesRegex(EClone, mot):
                self.faire(gestes)

    def test_path_and_hash_that_disagree_are_refused(self):
        asb = W.rtpc_from_bytes(F.table([F.animation('ANIM_IDLE', 1.0, ban_=F.DOSSIER + 'essai_idle.ban')]))
        p = next(W.node_get_prop(n, GA.H_HASH) for n in AA.noeuds(asb.root_node) if W.node_get_prop(n, GA.H_HASH) is not None)
        p.data ^= 1
        ee = F.entite(F.epe(squelette=F.SQUELETTE), W.rtpc_to_binary(asb),
                      autres=[(F.SQUELETTE + '.bsk', F.bsk()), (F.DOSSIER + 'essai_idle.ban', F.ban())])
        with self.assertRaisesRegex(EClone, 'nombre different'):
            self.faire(GA.Gestes({'essai_idle/bolt.r': NEUTRE}), ee=ee)


@unittest.skipUnless(ARMES, 'COTWED_ARMES non defini (dossier d\'entites .ee d\'armes)')
class TestAvecArmes(unittest.TestCase):
    def test_game_files_are_rewritten_identically_or_refused(self):
        squelettes, refaites, refusees = 0, 0, []
        for f in sorted(Path(ARMES).rglob('equipment_weapon_*.ee')):
            entrees = S.parse(f.read_bytes()).entries
            try:
                bsk = AA.entree(entrees, AA.squelette_de(W.rtpc_from_bytes(SON.epe_de(entrees).data))).data
            except EClone:
                continue
            self.assertEqual(SE.ajouter(bsk, []), bsk, f.name)
            squelettes += 1
            for e in entrees:
                if e.path.endswith('.ban') and not e.is_link:
                    b = BE.Ban(e.data, SE.noms_os(bsk))
                    try:
                        b._refaisable()
                    except BE.EBan as x:
                        refusees.append(str(x))
                        continue
                    self.assertEqual(b._refaire(), e.data, e.path)
                    refaites += 1
        self.assertTrue(squelettes and refaites, (squelettes, refaites, len(refusees)))


if __name__ == '__main__':
    unittest.main()
