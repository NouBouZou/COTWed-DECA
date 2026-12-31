#!/usr/bin/env python3
"""
Tests de cotw/arme_maison.py : lecture et refus de la fiche JSON, puis fabrication complete (arme clonee et corps
remplace) sur des fichiers synthetiques (dropzone de base : equipment_data, spawn_weapon_defs, entite d'arme) et sur
l'entite d'une arme clonee du jeu pour le corps (variable d'environnement COTWED_ARME_EE, voir test_corps_arme.py).

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_arme_maison.py
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import _projet  # noqa: E402,F401
import arme_animee as F  # noqa: E402
import arme_maison as AM  # noqa: E402
import cloner_arme as CA  # noqa: E402
import cloner_munition as CM  # noqa: E402
import corps_arme as CO  # noqa: E402
import gestes_arme as GA  # noqa: E402
import joueur_arme as JA  # noqa: E402
import sarc as S  # noqa: E402
import squelette_ecriture as SE  # noqa: E402
import test_cloner_arme as TC  # noqa: E402
import test_cloner_munition as T  # noqa: E402
import test_corps_arme as TK  # noqa: E402
import texture_fabrique as TF  # noqa: E402
import deca.ff_rtpc_write as W  # noqa: E402
from deca.ff_rtpc import Rtpc, k_type_str  # noqa: E402

EE = os.environ.get('COTWED_ARME_EE')


def fiche(**changements):
    f = {'arme': {'source': TC.WEAPON, 'nom': TC.NEW, 'prix': 8000, 'nom_affiche': ['PATRIOT'],
                  'reglages': {TC.DAMAGE: '300'}, 'stats': False, 'rail': False},
         'icone': 'arme.png',
         'corps': {'nom': 'essai_x', 'prefixe': 'x', 'z_bouche': -0.8},
         'geometrie': 'geo.npz', 'textures': 'png'}
    f.update(changements)
    return f


class TestFiche(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dossier = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def ecrire(self, f) -> Path:
        p = self.dossier / 'a.fiche.json'
        p.write_text(json.dumps(f), encoding='utf-8')
        return p

    def test_reads_a_fiche_with_paths_relative_to_it(self):
        f = AM.lire_fiche(self.ecrire(fiche()))
        arme, corps, geo, png = f.arme, f.corps, f.geometrie, f.textures
        self.assertEqual((arme.source, arme.nom, arme.prix), (TC.WEAPON, TC.NEW, 8000))
        self.assertEqual(arme.reglages, {TC.DAMAGE: '300'})
        self.assertEqual(Path(arme.icone), (self.dossier / 'arme.png').resolve())
        self.assertEqual((corps.nom, corps.prefixe, corps.z_bouche), ('essai_x', 'x', -0.8))
        self.assertEqual(geo, (self.dossier / 'geo.npz').resolve())
        self.assertEqual(png, (self.dossier / 'png').resolve())

    def test_sound_and_cadence(self):
        f = fiche()
        f['arme'].update({'son_de': 'equipment_weapon_ba_rifle_3006_01', 'cadence': 0.94, 'modificateur': 'MOD_WEAPON_X'})
        arme = AM.lire_fiche(self.ecrire(f)).arme
        self.assertEqual((arme.son_de, arme.cadence, arme.modificateur),
                         ('equipment_weapon_ba_rifle_3006_01', 0.94, 'MOD_WEAPON_X'))

    def test_optional_keys(self):
        f = fiche()
        del f['icone'], f['textures']
        f = AM.lire_fiche(self.ecrire(f))
        self.assertEqual((f.arme.icone, f.textures, f.animations, f.joueur), (None, None, None, None))

    def test_animations_and_player_gestures(self):
        np.savez(self.dossier / 'pistes.npz', **{'essai/bolt.r': np.array([0.0, 0, 0, 1])})
        (self.dossier / 'gestes').mkdir()
        (self.dossier / 'gestes' / 'main_01.ban').write_bytes(b'ban')
        f = AM.lire_fiche(self.ecrire(fiche(
            animations={'pistes': 'pistes.npz', 'a_la_place': {'a': 'b'}, 'reglages': {'ANIM_X': {'vitesse': 0.8}}},
            joueur={'fichiers': 'gestes', 'retouches': [{'ids': ['X'], 'vitesse': 0.8}]})))
        self.assertEqual(f.animations.pistes['essai/bolt.r'].tolist(), [0, 0, 0, 1])
        self.assertEqual((f.animations.a_la_place, f.animations.fichiers), ({'a': 'b'}, {}))
        self.assertEqual((f.joueur.fichiers, len(f.joueur.retouches)), ({'main_01': b'ban'}, 1))

    def test_refusals(self):
        casos = [fiche(inconnue=1), {k: v for k, v in fiche().items() if k != 'corps'},
                 fiche(arme={'source': TC.WEAPON}), fiche(arme={'source': TC.WEAPON, 'nom': TC.NEW, 'oups': 1}),
                 fiche(corps={'nom': 'a'}), fiche(corps={'nom': 'a', 'prefixe': 'b', 'z': 1}),
                 fiche(animations={'piste': 'x'}), fiche(animations={'pistes': 'absent.npz'}), fiche(joueur=[]),
                 fiche(joueur={'fichiers': 'vide'})]
        for f in casos:
            with self.subTest(f=sorted(f)):
                with self.assertRaises(AM.EArmeMaison):
                    AM.lire_fiche(self.ecrire(f))
        (self.dossier / 'mauvais.json').write_text('{pas du json', encoding='utf-8')
        with self.assertRaises(AM.EArmeMaison):
            AM.lire_fiche(self.dossier / 'mauvais.json')
        with self.assertRaises(AM.EArmeMaison):
            AM.lire_fiche(self.dossier / 'absente.json')


def entite_avec_corps_ranger(vraie: bytes) -> bytes:
    """Entite synthetique de la source (reglage de tir fabrique) a laquelle s'ajoutent le maillage, le modele, le
    squelette et les textures de la Ranger pris dans la vraie entite clonee, et la couche d'animation d'arme_animee.py."""
    base = CO.base_de(S.parse(vraie).entries)
    corps = {base.modele + '.meshc', base.modele + '.modelc', base.squelette + '.bsk'} | {
        v for _, textures in base.materiaux for v in textures}
    r = Rtpc()
    r.version = 2
    noeud = T.raw_node(0x1234, [W.make_prop('name', k_type_str, TC.WEAPON.encode()),
                                W.make_prop('tuning_file', k_type_str, TC.TUNING.encode()),
                                W.make_prop('animation_modifier', k_type_str, F.MOD.encode()),
                                W.make_prop('animation_layer', k_type_str, (F.COUCHE + '.al').encode()),
                                W.make_prop('modele', k_type_str, (base.modele + '.modelc').encode()),
                                W.make_prop('squelette', k_type_str, (base.squelette + '.skeleton').encode())])
    r.root_node = T.raw_node(0, [], [noeud])
    epe = W.rtpc_to_binary(r)
    entrees = [S.Entry(e.path, epe if e.path.endswith('.epe') else e.data, len(epe) if e.path.endswith('.epe') else e.length)
               for e in S.parse(TC.entity_bytes()).entries]
    entrees += [S.Entry(e.path, e.data, len(e.data)) for e in S.parse(vraie).entries if e.path in corps]
    if len(entrees) < 11:
        raise unittest.SkipTest('l\'entite ne contient pas le corps de la Ranger')
    asb = F.table([F.animation('ANIM_IDLE', 1.0, ban_=F.DOSSIER + 'essai_idle.ban')])
    entrees += [S.Entry(p, d, len(d)) for p, d in ((F.COUCHE + '.asb', asb), (F.COUCHE + '.afsmb', F.octets(F.noeud('a', []))),
                                                   (F.DOSSIER + 'essai_idle.ban', F.ban()))]
    return S.build(S.Sarc(2, entrees))[0]


@unittest.skipUnless(EE, 'COTWED_ARME_EE non defini (entite .ee d\'une arme clonee de la Ranger)')
class TestFabriquer(unittest.TestCase):
    """L'entite de la source est celle d'une vraie arme clonee de la Ranger (corps de la Ranger a remplacer)."""

    def fabriquer(self, geo, fichiers=(), **autres):
        ranger = entite_avec_corps_ranger(Path(EE).read_bytes())
        corps = CO.Corps('essai_x', 'x', -0.8)
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            for v, data in [(CM.EQUIPMENT_DATA, TC.equipment_with_icon()), (CM.SPAWN_WEAPON, TC.spawn_weapons()),
                            (TC.EE, ranger), (TC.ICON_OLD, TF.icone_ddsc())] + list(fichiers):
                (base / Path(v)).parent.mkdir(parents=True, exist_ok=True)
                (base / Path(v)).write_bytes(data)
            arme = CA.Arme(TC.WEAPON, TC.NEW, stats=False, rail=False, icone_de=TC.WEAPON, reglages={TC.DAMAGE: '300'})
            res = AM.fabriquer(None, arme, corps, geo, TK.textures_factices(corps, geo), base, **autres)
        entite = dict(res.fichiers)[TC.EE.replace(TC.WEAPON, TC.NEW)]
        return corps, res, {e.path: e.data for e in S.parse(entite).entries}

    def test_clone_then_body_replaced(self):
        corps, res, r = self.fabriquer(TK.geometrie())
        chemins = res.chemins()
        for p in (corps.modele + '.meshc', corps.squelette + '.bsk', corps.texture('metal', 'dif')):
            self.assertIn(p, chemins)
        self.assertEqual(len(chemins), len(set(chemins)))
        self.assertIn(corps.modele + '.modelc', r)
        self.assertNotIn(CO.RANGER + '.modelc', r)
        self.assertTrue(any('Body of the weapon replaced' in x for x in res.rapport))

    def test_own_animations_new_bone_and_player_gestures(self):
        geo = TK.geometrie()
        geo['carre.os'] = np.array('ressort')
        gestes = GA.Gestes({'essai_idle/ressort.t': np.array([0, .1, 0]), 'os.noms': np.array(['ressort']),
                            'os.parents': np.array(['bolt']), 'os.positions': np.zeros((1, 3))})
        joueur = JA.GestesJoueur({'to_reload/RightHand.r': np.array([0, 0, 1.0, 0])})
        tables = [(AM.CA.AA.FP, F.table_gestes()), (AM.CA.AA.TP, F.table_gestes()), (JA.JOUEUR, F.archive_joueur())]
        tables += [(c, b'') for c in AM.CA.AA.AUTOMATES + AM.CA.AA.AUTRES_JOUEURS]
        corps, res, r = self.fabriquer(geo, tables, animations=gestes, joueur=joueur)
        self.assertEqual(SE.noms_os(r[corps.squelette + '.bsk'])[-1], 'ressort')
        self.assertIn('animations/hp_weapons/cotwed_essai_x/essai_idle.ban', r)
        chemins = res.chemins()
        for p in (AM.CA.AA.FP, AM.CA.AA.TP, JA.JOUEUR):
            self.assertIn(p, chemins)
        self.assertEqual(len(chemins), len(set(chemins)))


if __name__ == '__main__':
    unittest.main()
