#!/usr/bin/env python3
"""
Tests de cotw/manifestes.py : lecture des game_hash_names<N>.txt du depot de debogage, controle des hashes, export des
noms, verification des archives par SHA-1, audit des noms d'un projet DECA (faux projet scanne par DECA) ; integrite de
resources/deca/hp/manifestes.txt.

Les manifestes fabriques reprennent le format exact du depot 518792 (build 3366163), en-tete compris.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_manifestes.py
"""
import hashlib
import io
import sqlite3
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'recherche'))
import _projet  # noqa: E402,F401
import manifestes as M  # noqa: E402
from deca.hashes import hash32_func  # noqa: E402

HEADER = ('HASH       BYTEOFFSET SIZE       DCOMP SIZE CONTENT DIGEST (SHA1)                     NAME      \n'
          '========== ========== ========== ========== ========================================  ==========\n')


def line(name: str, offset: int, data: bytes, hash_value: int = None) -> str:
    h = hash32_func(name) if hash_value is None else hash_value
    return '0x{:08X} 0x{:08X} 0x{:08X} 0x{:08X} {}  {}\n'.format(h, offset, len(data), len(data),
                                                              hashlib.sha1(data).hexdigest(), name)


class TestManifestes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.depot = root / 'depot'
        self.jeu = root / 'jeu'
        self.depot.mkdir()
        self.jeu.mkdir()
        self.a = b'A' * 100
        self.b = b'B' * 50
        # game0 : deux entrees, la seconde a 4 096 octets (alignement des archives du jeu)
        (self.depot / 'game_hash_names0.txt').write_text(
            HEADER + line('ai/aisystem.aisystunec', 0, self.a) + line('settings/x.bin', 4096, self.b),
            encoding='utf-8')
        # game1 : une entree dont le hash ne correspond pas au nom ; son archive manque dans l'installation
        (self.depot / 'game_hash_names1.txt').write_text(
            HEADER + line('textures/y.ddsc', 0, self.a, hash_value=0x12345678), encoding='utf-8')
        (self.depot / 'archives_digest.txt').write_text('sans rapport\n', encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def write_arc(self, second: bytes):
        data = bytearray(self.a) + bytearray(4096 - len(self.a)) + bytearray(second)
        (self.jeu / 'game0.arc').write_bytes(bytes(data))

    def run_cmd(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = M.main(list(argv))
        return code, out.getvalue()

    def test_lecture(self):
        entries = M.read_folder(self.depot)
        self.assertEqual([(e.archive, e.name) for e in entries],
                         [(0, 'ai/aisystem.aisystunec'), (0, 'settings/x.bin'), (1, 'textures/y.ddsc')])
        self.assertEqual(entries[1].offset, 4096)
        self.assertEqual(entries[1].size, 50)
        self.assertEqual([e.name for e in M.check_hashes(entries)], ['textures/y.ddsc'])

    def test_noms(self):
        out = Path(self.tmp.name) / 'noms.txt'
        code, text = self.run_cmd('noms', str(self.depot), '--out', str(out))
        self.assertEqual(code, 1)                                   # une entree discordante
        self.assertEqual(out.read_text(encoding='utf-8').splitlines(), ['ai/aisystem.aisystunec', 'settings/x.bin'])
        self.assertIn('1 discordants exclus', text)

    def test_verifier(self):
        self.write_arc(self.b)
        code, text = self.run_cmd('verifier', str(self.depot), str(self.jeu))
        self.assertIn('identique 2', text)
        self.assertIn('archive absente 1', text)
        self.assertEqual(code, 1)

    def test_verifier_contenu_modifie(self):
        self.write_arc(b'C' * 50)
        code, text = self.run_cmd('verifier', str(self.depot), str(self.jeu))
        self.assertIn('differente : game0 settings/x.bin', text)
        self.assertEqual(code, 1)

    def test_verifier_archive_tronquee(self):
        self.write_arc(b'B' * 10)
        code, text = self.run_cmd('verifier', str(self.depot), str(self.jeu))
        self.assertIn('tronquee : game0 settings/x.bin', text)

    def test_dossier_sans_manifeste(self):
        with self.assertRaises(SystemExit):
            M.read_folder(self.jeu)


class TestAuditer(unittest.TestCase):
    """Faux projet scanne par DECA (archive initial/game0.tab), dont on modifie les noms en base."""
    FILES = [('ui/a/juste.bin', b'A' * 40), ('ui/a/efface.bin', b'B' * 40), ('ui/a/faux.bin', b'C' * 40),
             ('ui/a/autre_build.bin', b'D' * 40), ('ui/a/hors_manifeste.bin', b'E' * 40)]

    @classmethod
    def setUpClass(cls):
        import faux_projet
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.project = faux_projet.build_fake_project(str(root / 'jeu'), cls.FILES)
        # un nom faux pris dans une vraie liste du depot : l'audit doit dire d'ou il vient
        names_file = HERE.parent.parent / 'resources' / 'deca' / 'hp' / 'filenames.txt'
        with names_file.open('rb') as f:
            cls.wrong = next(l.strip() for l in f if l.strip()).decode('utf-8')
        db = sqlite3.connect(str(Path(cls.project) / 'db' / 'core.db'))
        db.execute('UPDATE core_nodes SET v_path = NULL WHERE v_hash = ?', (hash32_func('ui/a/efface.bin'),))
        db.execute('UPDATE core_nodes SET v_path = ? WHERE v_hash = ?',
                   (cls.wrong.encode('utf-8'), hash32_func('ui/a/faux.bin')))
        cls.faux_id = db.execute('SELECT node_id FROM core_nodes WHERE v_hash = ?',
                                 (hash32_func('ui/a/faux.bin'),)).fetchone()[0]
        db.commit()
        db.close()
        # journal de renommer.py : le nom faux a ete pose par une session du 2026-11-01
        (Path(cls.project) / 'cotw_renommages.tsv').write_text(
            '# session\t2026-11-01T10:00:00\t1 hashes\nnoeud\t{}\t{}\t\n'.format(cls.faux_id, cls.wrong),
            encoding='utf-8')
        # positions du faux .arc : entrees alignees sur 16 octets (faux_projet.build_fake_game)
        offsets, pos = [], 0
        for _name, data in cls.FILES:
            pos = (pos + 15) // 16 * 16
            offsets.append(pos)
            pos += len(data)
        cls.depot = root / 'depot'
        cls.depot.mkdir()
        lines = [line(n, o, d) for (n, d), o in zip(cls.FILES[:3], offsets)]
        lines.append(line('ui/a/autre_build.bin', offsets[3], cls.FILES[3][1], hash_value=0x0badf00d))
        lines.append(line('ui/a/absent_du_projet.bin', 0x10000, b'Z' * 8))
        (cls.depot / 'game_hash_names0.txt').write_text(HEADER + ''.join(lines), encoding='utf-8')
        cls.out = root / 'audit'
        buf = io.StringIO()
        with redirect_stdout(buf):
            cls.rc = M.main(['auditer', str(cls.depot), cls.project, '--out', str(cls.out)])
        cls.stdout = buf.getvalue()
        cls.report = (cls.out / 'rapport.md').read_text(encoding='utf-8')
        cls.tsv = (cls.out / 'noms_faux.tsv').read_text(encoding='utf-8').splitlines()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_etats(self):
        for etat, n in (('juste', 1), ('faux', 1), ('sans nom', 1), ('hash different', 1), ('hors manifeste', 1),
                        ('manifeste sans entree du projet', 1)):
            self.assertIn('{} {}'.format(etat, n), self.stdout)
        self.assertNotIn('taille stockee differente', self.stdout)     # size_c = taille du manifeste
        self.assertEqual(self.rc, 1)

    def test_nom_faux_et_sa_source(self):
        self.assertEqual(len(self.tsv), 2)
        cols = self.tsv[1].split('\t')
        self.assertEqual(cols[0], '{:08x}'.format(hash32_func('ui/a/faux.bin')))
        self.assertEqual(cols[1], 'game0')
        self.assertEqual((cols[3], cols[4]), (self.wrong, 'ui/a/faux.bin'))
        self.assertIn('resources/deca/hp/filenames.txt', cols[5])
        self.assertEqual(cols[6], 'renommer.py (2026-11-01)')
        self.assertIn('| `{}` | `ui/a/faux.bin` |'.format(self.wrong), self.report)

    def test_sans_nom_donne_le_nom(self):
        self.assertIn('| - | `ui/a/efface.bin` |', self.report)

    def test_base_non_modifiee(self):
        db = sqlite3.connect(str(Path(self.project) / 'db' / 'core.db'))
        n = db.execute('SELECT COUNT(*) FROM core_nodes WHERE v_path IS NULL AND v_hash = ?',
                       (hash32_func('ui/a/efface.bin'),)).fetchone()[0]
        db.close()
        self.assertEqual(n, 1)


class TestCorriger(unittest.TestCase):
    """corriger puis annuler sur un faux projet scanne : nom faux remplace, entree sans nom nommee, ancien nom rendu."""
    FILES = [('ui/b/juste.bin', b'A' * 40), ('ui/b/faux.bin', b'B' * 40), ('ui/b/efface.dds', b'C' * 40)]
    WRONG = 'ui/zzz/nom_faux.xyz'

    def setUp(self):
        import faux_projet
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.project = faux_projet.build_fake_project(str(root / 'jeu'), self.FILES)
        self.db_path = Path(self.project) / 'db' / 'core.db'
        db = sqlite3.connect(str(self.db_path))
        db.execute('UPDATE core_nodes SET v_path = ? WHERE v_hash = ?', (self.WRONG, hash32_func('ui/b/faux.bin')))
        db.execute('UPDATE core_nodes SET v_path = NULL, ext_hash = NULL WHERE v_hash = ?',
                   (hash32_func('ui/b/efface.dds'),))
        self.ext_avant = db.execute('SELECT ext_hash FROM core_nodes WHERE v_hash = ?',
                                    (hash32_func('ui/b/faux.bin'),)).fetchone()[0]
        db.commit()
        db.close()
        offsets, pos = [], 0
        for _name, data in self.FILES:
            pos = (pos + 15) // 16 * 16
            offsets.append(pos)
            pos += len(data)
        self.depot = root / 'depot'
        self.depot.mkdir()
        (self.depot / 'game_hash_names0.txt').write_text(
            HEADER + ''.join(line(n, o, d) for (n, d), o in zip(self.FILES, offsets)), encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def run_cmd(self, *argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = M.main(list(argv))
        return rc, buf.getvalue()

    def node(self, name):
        db = sqlite3.connect(str(self.db_path))
        row = db.execute('SELECT v_path, ext_hash FROM core_nodes WHERE v_hash = ?', (hash32_func(name),)).fetchone()
        db.close()
        return (row[0].decode() if isinstance(row[0], bytes) else row[0]), row[1]

    def test_simulation_n_ecrit_rien(self):
        rc, out = self.run_cmd('corriger', str(self.depot), self.project, '--simulation')
        self.assertEqual(rc, 0)
        self.assertIn('2 entree(s)', out)
        self.assertIn('{} -> ui/b/faux.bin'.format(self.WRONG), out)
        self.assertIn('(sans nom) -> ui/b/efface.dds', out)
        self.assertEqual(self.node('ui/b/faux.bin')[0], self.WRONG)
        self.assertFalse((Path(self.project) / M.JOURNAL).exists())

    def test_corriger_puis_annuler(self):
        rc, out = self.run_cmd('corriger', str(self.depot), self.project)
        self.assertEqual(rc, 0, out)
        self.assertIn('1 nom(s) faux corrige(s), 1 entree(s) sans nom nommee(s)', out)
        self.assertEqual(self.node('ui/b/faux.bin'), ('ui/b/faux.bin', int(hash32_func(b'.bin'))))
        self.assertEqual(self.node('ui/b/efface.dds'), ('ui/b/efface.dds', int(hash32_func(b'.dds'))))
        self.assertEqual(self.node('ui/b/juste.bin')[0], 'ui/b/juste.bin')
        vpaths = (Path(self.project) / 'vpaths.txt').read_text(encoding='utf-8')
        self.assertIn('ui/b/faux.bin\t', vpaths)
        self.assertNotIn(self.WRONG, vpaths)
        # l'audit ne trouve plus rien
        out_dir = Path(self.tmp.name) / 'audit'
        rc, out = self.run_cmd('auditer', str(self.depot), self.project, '--out', str(out_dir))
        self.assertEqual(rc, 0, out)
        self.assertIn('juste 3', out)
        # une deuxieme correction n'a rien a faire
        rc, out = self.run_cmd('corriger', str(self.depot), self.project)
        self.assertIn('0 entree(s)', out)
        # annuler rend le nom faux et l'absence de nom, avec leur ext_hash
        rc, out = self.run_cmd('annuler', self.project)
        self.assertIn('2 nom(s) rendu(s)', out)
        self.assertEqual(self.node('ui/b/faux.bin'), (self.WRONG, self.ext_avant))
        self.assertEqual(self.node('ui/b/efface.dds'), (None, None))
        self.assertFalse((Path(self.project) / M.JOURNAL).exists())
        self.assertEqual(len(list(Path(self.project).glob(M.JOURNAL + '.annule-*'))), 1)

    def test_noeud_modifie_depuis_l_audit(self):
        """Un noeud renomme entre l'audit et l'ecriture n'est pas touche."""
        entries = M.read_folder(self.depot)
        tabs, par_tab = M.load_project_entries(self.project)
        plan = M.plan_corrections(M.audit(entries, tabs, par_tab)[1])
        db = sqlite3.connect(str(self.db_path))
        db.execute('UPDATE core_nodes SET v_path = ? WHERE v_hash = ?', ('ui/b/autre.bin', hash32_func('ui/b/faux.bin')))
        db.commit()
        db.close()
        import _projet
        vfs = _projet.open_project(self.project)
        try:
            b = M.corriger(vfs, plan, Path(self.project) / M.JOURNAL)
        finally:
            vfs.db_conn.close()
        self.assertEqual((b['corriges'], b['nommes'], b['modifies_depuis']), (0, 1, 1))
        self.assertEqual(self.node('ui/b/faux.bin')[0], 'ui/b/autre.bin')


class TestFichierDeNoms(unittest.TestCase):
    def test_noms_du_build_3413561(self):
        names = M.NAMES_OUT.read_text(encoding='utf-8').splitlines()
        self.assertEqual(len(names), 96801)
        self.assertEqual(names, sorted(set(names)))
        for name in ('ai/aisystem.aisystunec',
                     'models/hp_weapons/shotgun_ss_410_01/textures/shotgun_ss_410_01_rear_dif.hmddsc',
                     'climate/hp_texas/terrainsystem.terrainsystemc',
                     'editor/entities/hp_characters/animals/scimitar_horned_oryx/scimitar_horned_oryx_male.ee'):
            self.assertIn(name, names)
        hashes = {}
        for name in names:
            hashes.setdefault(hash32_func(name), []).append(name)
        collisions = [v for v in hashes.values() if len(v) > 1]
        self.assertEqual(collisions, [['models/hp_manmade/vehicles/car_01/textures/car_01_car_paint_black_dif.hmddsc',
                                       'worlds/world2/terrain/world2/patches/patch_09_60_00.streampatch']])


if __name__ == '__main__':
    unittest.main()
