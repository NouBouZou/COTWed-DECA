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

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import _projet  # noqa: E402,F401
import arme_maison as AM  # noqa: E402
import cloner_arme as CA  # noqa: E402
import cloner_munition as CM  # noqa: E402
import corps_arme as CO  # noqa: E402
import sarc as S  # noqa: E402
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
        arme, corps, geo, png = AM.lire_fiche(self.ecrire(fiche()))
        self.assertEqual((arme.source, arme.nom, arme.prix), (TC.WEAPON, TC.NEW, 8000))
        self.assertEqual(arme.reglages, {TC.DAMAGE: '300'})
        self.assertEqual(Path(arme.icone), (self.dossier / 'arme.png').resolve())
        self.assertEqual((corps.nom, corps.prefixe, corps.z_bouche), ('essai_x', 'x', -0.8))
        self.assertEqual(geo, (self.dossier / 'geo.npz').resolve())
        self.assertEqual(png, (self.dossier / 'png').resolve())

    def test_sound_and_cadence(self):
        f = fiche()
        f['arme'].update({'son_de': 'equipment_weapon_ba_rifle_3006_01', 'cadence': 0.94, 'modificateur': 'MOD_WEAPON_X'})
        arme = AM.lire_fiche(self.ecrire(f))[0]
        self.assertEqual((arme.son_de, arme.cadence, arme.modificateur),
                         ('equipment_weapon_ba_rifle_3006_01', 0.94, 'MOD_WEAPON_X'))

    def test_optional_keys(self):
        f = fiche()
        del f['icone'], f['textures']
        arme, _, _, png = AM.lire_fiche(self.ecrire(f))
        self.assertIsNone(arme.icone)
        self.assertIsNone(png)

    def test_refusals(self):
        casos = [fiche(inconnue=1), {k: v for k, v in fiche().items() if k != 'corps'},
                 fiche(arme={'source': TC.WEAPON}), fiche(arme={'source': TC.WEAPON, 'nom': TC.NEW, 'oups': 1}),
                 fiche(corps={'nom': 'a'}), fiche(corps={'nom': 'a', 'prefixe': 'b', 'z': 1})]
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
    squelette et les textures de la Ranger pris dans la vraie entite clonee."""
    corps = {CO.RANGER + '.meshc', CO.RANGER + '.modelc', CO.RANGER_OS_BSK + '.bsk'} | \
            {v for _, _, v in CO.textures_ranger()}
    r = Rtpc()
    r.version = 2
    noeud = T.raw_node(0x1234, [W.make_prop('name', k_type_str, TC.WEAPON.encode()),
                                W.make_prop('tuning_file', k_type_str, TC.TUNING.encode()),
                                W.make_prop('modele', k_type_str, (CO.RANGER + '.modelc').encode()),
                                W.make_prop('squelette', k_type_str, (CO.RANGER_OS_BSK + '.skeleton').encode())])
    r.root_node = T.raw_node(0, [], [noeud])
    epe = W.rtpc_to_binary(r)
    entrees = [S.Entry(e.path, epe if e.path.endswith('.epe') else e.data, len(epe) if e.path.endswith('.epe') else e.length)
               for e in S.parse(TC.entity_bytes()).entries]
    entrees +=[S.Entry(e.path, e.data, len(e.data)) for e in S.parse(vraie).entries if e.path in corps]
    if len(entrees) < 11:
        raise unittest.SkipTest('l\'entite ne contient pas le corps de la Ranger')
    return S.build(S.Sarc(2, entrees))[0]


@unittest.skipUnless(EE, 'COTWED_ARME_EE non defini (entite .ee d\'une arme clonee de la Ranger)')
class TestFabriquer(unittest.TestCase):
    """L'entite de la source est celle d'une vraie arme clonee de la Ranger (corps de la Ranger a remplacer)."""

    def test_clone_then_body_replaced(self):
        ranger = entite_avec_corps_ranger(Path(EE).read_bytes())
        corps = CO.Corps('essai_x', 'x', -0.8)
        textures = {}
        for m, s, _ in CO.textures_ranger():
            p = corps.texture(m, s)
            textures[p], textures[p[:-5] + '.hmddsc'] = b'D' + p.encode(), b'H' + p.encode()
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            ee_source = TC.EE
            icon = TC.ICON_OLD
            for v, data in ((CM.EQUIPMENT_DATA, TC.equipment_with_icon()), (CM.SPAWN_WEAPON, TC.spawn_weapons()),
                            (ee_source, ranger), (icon, TF.icone_ddsc())):
                (base / Path(v)).parent.mkdir(parents=True, exist_ok=True)
                (base / Path(v)).write_bytes(data)
            arme = CA.Arme(TC.WEAPON, TC.NEW, stats=False, rail=False, icone_de=TC.WEAPON,
                           reglages={TC.DAMAGE: '300'})
            res = AM.fabriquer(None, arme, corps, TK.geometrie(), textures, base)
        chemins = res.chemins()
        entite = ee_source.replace(TC.WEAPON, TC.NEW)
        self.assertIn(entite, chemins)
        self.assertIn(corps.modele + '.meshc', chemins)
        self.assertIn(corps.squelette + '.bsk', chemins)
        self.assertIn(corps.texture('metal', 'dif'), chemins)
        self.assertEqual(len(chemins), len(set(chemins)))
        r = {e.path for e in S.parse(dict(res.fichiers)[entite]).entries}
        self.assertIn(corps.modele + '.modelc', r)
        self.assertNotIn(CO.RANGER + '.modelc', r)
        self.assertTrue(any('Corps de l\'arme remplace' in x for x in res.rapport))


if __name__ == '__main__':
    unittest.main()
