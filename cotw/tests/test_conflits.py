#!/usr/bin/env python3
"""
Tests de cotw/conflits.py : fichiers que plusieurs mods apportent avec un contenu different.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_conflits.py
"""
import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import conflits as CF  # noqa: E402


class TestConflits(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.racine = Path(self.tmp.name)

    def mod(self, nom, fichiers):
        dossier = self.racine / nom
        dossier.mkdir(exist_ok=True)
        for chemin, data in fichiers.items():
            cible = dossier / chemin
            cible.parent.mkdir(parents=True, exist_ok=True)
            cible.write_bytes(data)
        return dossier

    def contenu(self):
        return {str(f): f.read_bytes() for f in self.racine.rglob('*') if f.is_file()}

    def lancer(self, *dossiers):
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie):
            code = CF.main([str(d) for d in dossiers])
        return code, sortie.getvalue()

    def test_contenu_identique_ou_chemins_distincts(self):
        a = self.mod('a', {'settings/x.bin': b'meme', 'models/a.modelc': b'a'})
        b = self.mod('b', {'settings/x.bin': b'meme', 'models/b.modelc': b'b'})
        code, texte = self.lancer(a, b)
        self.assertEqual((code, texte.strip()), (0, 'Aucun conflit.'))

    def test_contenu_different(self):
        a = self.mod('a', {'settings/x.bin': b'un', 'models/a.modelc': b'a'})
        b = self.mod('b', {'settings/x.bin': b'deux'})
        c = self.mod('c', {'settings/x.bin': b'un'})
        avant = self.contenu()
        code, texte = self.lancer(a, b, c)
        self.assertEqual(code, 1)
        self.assertIn('CONFLIT : settings/x.bin', texte)
        for dossier in (a, b, c):
            self.assertIn(str(dossier), texte)
        self.assertNotIn('a.modelc', texte)
        self.assertIn('dernier mod copie gagne', texte)
        self.assertEqual(self.contenu(), avant)  # rien n'est modifie

    def test_dossiers_de_mods_avec_dropzone(self):
        # rapport et manifeste, a cote de dropzone, different d'un mod a l'autre et ne sont pas des fichiers du jeu
        a = self.mod('a', {'dropzone/settings/x.bin': b'un', 'rapport_mod.txt': b'a'})
        b = self.mod('b', {'dropzone/settings/x.bin': b'deux', 'rapport_mod.txt': b'b'})
        code, texte = self.lancer(a, b)
        self.assertEqual(code, 1)
        self.assertIn('CONFLIT : settings/x.bin', texte)
        self.assertNotIn('rapport_mod.txt', texte)

    def test_casse_des_chemins(self):
        a = self.mod('a', {'Settings/X.bin': b'un'})
        b = self.mod('b', {'settings/x.bin': b'deux'})
        self.assertEqual(self.lancer(a, b)[0], 1)

    def test_arguments_refuses(self):
        a = self.mod('a', {'settings/x.bin': b'un'})
        for argv in ([str(a)], [str(a), str(self.racine / 'absent')]):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as c:
                    CF.main(argv)
                self.assertEqual(c.exception.code, 2)

    def test_en_ligne_de_commande(self):
        a = self.mod('a', {'settings/x.bin': b'un'})
        b = self.mod('b', {'settings/x.bin': b'deux'})
        r = subprocess.run([sys.executable, str(HERE.parent / 'conflits.py'), str(a), str(b)], capture_output=True,
                           text=True)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn('CONFLIT : settings/x.bin', r.stdout)


if __name__ == '__main__':
    unittest.main()
