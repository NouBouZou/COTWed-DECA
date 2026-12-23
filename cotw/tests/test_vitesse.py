#!/usr/bin/env python3
"""
Tests des gains de vitesse : cache numba de deca.hashes, faux projets scannes sans les listes de noms du jeu.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_vitesse.py
"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
import _projet  # noqa: E402,F401
import faux_projet  # noqa: E402
from deca.db_processor import VfsProcessor  # noqa: E402

CHEMIN = 'test/vitesse/fichier_du_test.bin'

# charge deca.hashes, calcule deux valeurs et rapporte ce que numba a compile ou relu du cache
ETAT_DU_CACHE = '''
import json, deca.hashes as h
valeurs = [int(h.hash32_func(b'gdc/global.gdcc')), int(h.hash32_func(b'a' * 40, 7))]
fonctions = [h.rot, h.mix, h.final, h.hashlittle2, h.hash32_func_bytes]
print(json.dumps({'valeurs': valeurs, 'sans_cache': [f.__name__ for f in fonctions if not f.stats.cache_path],
                  'relus': sum(h.hash32_func_bytes.stats.cache_hits.values()),
                  'compiles': sum(h.hash32_func_bytes.stats.cache_misses.values())}))
'''


def lignes(chemin):
    return {ligne.strip() for ligne in (REPO / chemin).read_bytes().splitlines()} - {b''}


def chaines(working_dir):
    db = sqlite3.connect(os.path.join(working_dir, 'db', 'core.db'))
    try:
        return {s for (s,) in db.execute('SELECT CAST(string AS BLOB) FROM core_strings')}
    finally:
        db.close()


class TestCacheNumba(unittest.TestCase):
    def charger(self, cache):
        env = dict(os.environ, NUMBA_CACHE_DIR=cache)
        proc = subprocess.run([sys.executable, '-c', ETAT_DU_CACHE], env=env, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        return json.loads(proc.stdout.splitlines()[-1])

    def test_hachage_compile_une_seule_fois(self):
        """deca.hashes : les cinq fonctions numba vont dans le cache, le lancement suivant les relit."""
        with tempfile.TemporaryDirectory() as cache:
            premier = self.charger(cache)
            second = self.charger(cache)
        self.assertEqual(premier['sans_cache'], [])
        self.assertEqual((premier['relus'], premier['compiles']), (0, 1))
        self.assertEqual((second['relus'], second['compiles']), (1, 0))
        self.assertEqual(premier['valeurs'][0], 2568531194)
        self.assertEqual(second['valeurs'], premier['valeurs'])


class TestNomsDuJeu(unittest.TestCase):
    def setUp(self):
        # sous Windows un processus du scan peut garder cross_game.db ouvert au moment du nettoyage
        self.tmp = tempfile.TemporaryDirectory(prefix='cotw_vitesse_', ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)

    def test_sans_les_listes_du_jeu(self):
        """Par defaut le scan ne connait que les chemins du test et les noms communs aux jeux."""
        noms = chaines(faux_projet.build_fake_project(self.tmp.name, [(CHEMIN, b'x' * 64)]))
        communs = lignes('resources/deca/field_strings/cross_game.txt')
        # noms d'une liste qui n'est plus chargee ; sans les chemins, que le scan devine par ailleurs
        du_jeu = {n for n in lignes('resources/deca/strings.txt') - communs if b'/' not in n}
        self.assertIn(CHEMIN.encode(), noms)
        self.assertGreater(len(communs & noms), len(communs) // 2)
        self.assertGreater(len(du_jeu), 0)
        self.assertEqual(du_jeu & noms, set())

    def test_avec_les_listes_du_jeu(self):
        """noms_du_jeu=True laisse DECA charger ses listes, comme un vrai scan."""
        with mock.patch.object(VfsProcessor, 'find_vpath_resources') as charger:
            faux_projet.build_fake_project(self.tmp.name, [(CHEMIN, b'x' * 64)], noms_du_jeu=True)
        charger.assert_called_once_with()


if __name__ == '__main__':
    unittest.main()
