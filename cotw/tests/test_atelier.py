#!/usr/bin/env python3
"""
Tests de l'atelier de munitions : format de mod et reconstruction (construire_mod.py), bibliotheque de
cloner_munition (construire), catalogue (catalogue.py) et fenetre Ammo Workshop de l'interface, hors ecran,
balistique (onglet Ballistics) et icone (onglet Icon) compris.

Reference : la ligne de commande cloner_munition.py, validee en jeu jusqu'a test14. L'atelier et construire_mod
doivent produire exactement les memes octets. Seule exception : comparer plusieurs commandes enchainees (--base) a
un mod construit en une passe ; string_ids.stringlookup y est alors plus petit (une seule copie des tableaux
tries) et on compare ses textes, cle par cle et langue par langue.

Tout part du projet demo (cotw/demo_projet.py), construit dans un dossier temporaire par un vrai scan DECA.

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_atelier.py
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
# Au niveau du module : en mode spawn, les processus du scan reimportent ce fichier (substitut zugbruecke).
import _projet  # noqa: E402,F401
import demo_projet  # noqa: E402
import cloner_munition as CM  # noqa: E402
import construire_mod as CMOD  # noqa: E402
import catalogue as K  # noqa: E402
import ammotune as AT  # noqa: E402
import stringlookup as SL  # noqa: E402
import texture_fabrique as TF  # noqa: E402

SP = 'equipment_ammo_243_sp_01'
PT = 'equipment_ammo_243_pt_01'
S270 = 'equipment_ammo_270_sp_01'
RIFLE = 'equipment_weapon_ba_rifle_243_01'
EXAMPLE = HERE.parent / 'mods' / 'test14.cotwmod.json'
EXAMPLE_BALLISTICS = HERE.parent / 'mods' / 'test15.cotwmod.json'
STATS_CLI = ['--stats-de', SP, '--stat', 'Penetration=17', '--stat', 'Expansion=20', '--stat', 'Class=3;4;5;6']
STATS_MOD = {'Penetration': '17', 'Expansion': '20', 'Class': '3;4;5;6'}
APP = None


class Demo:
    """Projet demo construit une fois pour le module."""
    root = None
    project = None

    @classmethod
    def get(cls) -> str:
        if cls.project is None:
            cls.root = Path(tempfile.mkdtemp(prefix='cotwed_atelier_'))
            with contextlib.redirect_stdout(io.StringIO()):
                cls.project = str(demo_projet.build(cls.root / 'demo').parent)
        return cls.project

    @classmethod
    def cleanup(cls):
        if cls.root is not None:
            shutil.rmtree(cls.root, ignore_errors=True)


def tearDownModule():
    Demo.cleanup()


def run_cli(main, argv) -> str:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        main([str(a) for a in argv])
    return out.getvalue()


def files_of(folder: Path) -> dict:
    root = Path(folder) / 'dropzone'
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob('*')) if p.is_file()}


def all_texts(data: bytes):
    vue = SL.Vue(data)
    return [sorted((h, vue.text(t)) for h, t in vue.pairs(lang)) for lang in range(vue.n_lang)]


def png(path: Path, width=320, height=160) -> Path:
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(TF.cartouches(width, height, pointe=(255, 0, 255)), 'RGBA').save(str(path))
    return path


def write_mod(path: Path, ammo, witness=None, changes=None, name='essai') -> Path:
    path.write_text(json.dumps({'format': CMOD.FORMAT, 'version': CMOD.VERSION, 'name': name,
                                'witness_prices': witness or {}, 'changes': changes or [], 'ammo': ammo}),
                    encoding='utf-8')
    return path


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='cotwed_at_'))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# Format du fichier de mod
# ---------------------------------------------------------------------------

class TestModFormat(Tmp):
    def test_example_round_trip(self):
        mf = CMOD.load(EXAMPLE)
        self.assertEqual(mf.name, 'test14')
        self.assertEqual([m.nom for m in mf.mod.munitions], ['equipment_ammo_243_test_03', 'equipment_ammo_243_test_02'])
        m = mf.mod.munitions[0]
        self.assertEqual((m.source, m.prix, m.entite, m.stats_de, m.stats, m.nom_affiche),
                         (SP, 88, CM.ENTITE_PROPRE, SP, STATS_MOD, ['BALLES DE TEST 88 .243']))
        self.assertEqual(mf.mod.controle_prix, [S270 + '=5432'])
        d = CMOD.to_dict(mf)
        self.assertEqual(CMOD.to_dict(CMOD.from_dict(d)), d)
        CMOD.save(mf, self.tmp / 'copie.cotwmod.json')
        self.assertEqual(CMOD.to_dict(CMOD.load(self.tmp / 'copie.cotwmod.json')), d)

    def test_texts_and_specs(self):
        self.assertEqual(CMOD.texts_to_specs({'all': 'A', 'en': 'B'}), ['A', 'en=B'])
        self.assertEqual(CMOD.specs_to_texts(['A', 'en=B']), {'all': 'A', 'en': 'B'})
        self.assertEqual(CMOD.texts_to_specs({}), [])
        # un texte "toutes langues" qui commence par fr= serait lu comme le francais : les 10 langues sont ecrites
        specs = CMOD.texts_to_specs({'all': 'fr=x', 'de': 'D'})
        self.assertEqual(len(specs), 10)
        self.assertEqual(SL.textes_par_langue(specs), ['fr=x', 'fr=x', 'D'] + ['fr=x'] * 7)

    def test_empty_classes_not_written(self):
        """Aucune classe cochee dans l'atelier (signale en rouge) : le fichier enregistre reste relisible."""
        self.assertNotIn('classes', CMOD.munition_to_dict(CM.Munition(SP, 'equipment_ammo_x_01', classes=[])))
        self.assertEqual(CMOD.munition_to_dict(CM.Munition(SP, 'equipment_ammo_x_01', classes=[4, 3]))['classes'], [4, 3])

    def test_refusals(self):
        good = {'format': CMOD.FORMAT, 'version': 1, 'ammo': [{'source': SP, 'name': 'equipment_ammo_x_01'}]}
        bad = [
            ({**good, 'format': 'autre'}, 'not a COTWed DECA mod file'),
            ({**good, 'version': 2}, 'version'),
            ({**good, 'extra': 1}, 'unknown key(s)'),
            ({**good, 'ammo': [{'source': SP}]}, '"name" is required'),
            ({**good, 'ammo': [{'source': SP, 'name': 'n', 'price': -1}]}, 'price'),
            ({**good, 'ammo': [{'source': SP, 'name': 'n', 'entity': 'autre'}]}, 'entity'),
            ({**good, 'ammo': [{'source': SP, 'name': 'n', 'nom': 'x'}]}, 'unknown key(s)'),
            ({**good, 'ammo': [{'source': SP, 'name': 'n', 'display_name': {'xx': 'y'}}]}, 'language'),
            ({**good, 'witness_prices': {S270: 'cher'}}, 'witness_prices'),
            ({**good, 'ammo': [{'source': SP, 'name': 'n', 'classes': []}]}, 'at least one'),
        ]
        CMOD.from_dict(good)
        for d, message in bad:
            with self.subTest(message=message):
                with self.assertRaises(CMOD.EMod) as ctx:
                    CMOD.from_dict(d)
                self.assertIn(message, str(ctx.exception))


# ---------------------------------------------------------------------------
# Construction : mod contre ligne de commande
# ---------------------------------------------------------------------------

class TestBuild(Tmp):
    @classmethod
    def setUpClass(cls):
        cls.project = Demo.get()

    def cli_88(self, out: Path):
        run_cli(CM.main, [self.project, '--source', SP, '--nom', 'equipment_ammo_243_test_03', '--prix', 88,
                          '--entite-propre'] + STATS_CLI + ['--nom-affiche', 'BALLES DE TEST 88 .243',
                                                            '--description', 'Munition de test 88.',
                                                            '--controle-prix', S270 + '=5432', '--sortie', out])

    AMMO_88 = {'source': SP, 'name': 'equipment_ammo_243_test_03', 'price': 88, 'entity': 'own', 'stats_from': SP,
               'stats': STATS_MOD, 'display_name': {'all': 'BALLES DE TEST 88 .243'},
               'description': {'all': 'Munition de test 88.'}}
    AMMO_77 = {'source': SP, 'name': 'equipment_ammo_243_test_02', 'price': 77, 'label': '.243 Test 77',
               'weapons': [RIFLE], 'fields': {'locked': '3'}, 'entity': 'own', 'stats_from': SP, 'stats': STATS_MOD,
               'display_name': {'all': 'BALLES DE TEST 77 .243', 'en': '.243 TEST 77 BULLET'},
               'description': {'all': 'Munition de test 77.'}}

    def test_single_ammo_mod_equals_cli(self):
        self.cli_88(self.tmp / 'cli')
        mod = write_mod(self.tmp / 'm.cotwmod.json', [self.AMMO_88], {S270: 5432})
        run_cli(CMOD.main, [self.project, mod, '--sortie', self.tmp / 'mod'])
        cli, built = files_of(self.tmp / 'cli'), files_of(self.tmp / 'mod')
        self.assertEqual(len(cli), 5)
        self.assertEqual(built, cli)

    def test_mod_equals_chained_cli(self):
        """test14 complet : deux commandes enchainees avec --base contre un mod de deux munitions."""
        self.cli_88(self.tmp / 't88')
        run_cli(CM.main, [self.project, '--source', SP, '--nom', 'equipment_ammo_243_test_02', '--prix', 77,
                          '--libelle', '.243 Test 77', '--armes', RIFLE, '--champ', 'locked=3',
                          '--modifier', PT + ':locked=0', '--entite-propre'] + STATS_CLI +
                ['--nom-affiche', 'BALLES DE TEST 77 .243', '--nom-affiche', 'en=.243 TEST 77 BULLET',
                 '--description', 'Munition de test 77.', '--base', self.tmp / 't88' / 'dropzone',
                 '--sortie', self.tmp / 't77'])
        mod = write_mod(self.tmp / 'm.cotwmod.json', [self.AMMO_88, self.AMMO_77], {S270: 5432},
                        [{'item': PT, 'field': 'locked', 'value': '0'}])
        run_cli(CMOD.main, [self.project, mod, '--sortie', self.tmp / 'mod'])
        cli = files_of(self.tmp / 't77')
        cli.update({k: v for k, v in files_of(self.tmp / 't88').items() if k.endswith('.ee')})
        built = files_of(self.tmp / 'mod')
        # --comparer : meme verdict, en une commande (verification prevue sur le PC de jeu)
        shutil.copytree(self.tmp / 't88' / 'dropzone', self.tmp / 'deploye', dirs_exist_ok=True)
        shutil.copytree(self.tmp / 't77' / 'dropzone', self.tmp / 'deploye', dirs_exist_ok=True)
        report = run_cli(CMOD.main, [self.project, mod, '--sortie', self.tmp / 'mod2', '--comparer', self.tmp / 'deploye'])
        verdicts = [line for line in report.splitlines() if line.startswith('  ')][-6:]
        self.assertEqual(sum(v.startswith('  identical') for v in verdicts), 5, verdicts)
        self.assertTrue(any(v.startswith('  different   : ' + SL.STRING_IDS) and v.endswith(': identical')
                            for v in verdicts), verdicts)
        self.assertEqual(sorted(built), sorted(cli))
        for path in built:
            with self.subTest(path=path):
                if path == SL.STRING_IDS:
                    self.assertEqual(all_texts(built[path]), all_texts(cli[path]))
                    self.assertLess(len(built[path]), len(cli[path]))   # une passe au lieu de deux
                else:
                    self.assertEqual(built[path], cli[path])

    def test_example_builds_and_rebuilds(self):
        out = self.tmp / 'sortie'
        report = run_cli(CMOD.main, [self.project, EXAMPLE, '--sortie', out])
        self.assertIn('Mod: test14', report)
        first = files_of(out)
        self.assertEqual(len(first), 6)   # 4 fichiers communs + 2 entites
        manifest = json.loads((out / CMOD.MANIFEST).read_text(encoding='utf-8'))
        self.assertEqual(sorted(manifest['files']), sorted(first))
        # reconstruction sans --ecraser : ce sont nos fichiers, inchanges
        run_cli(CMOD.main, [self.project, EXAMPLE, '--sortie', out])
        self.assertEqual(files_of(out), first)

    def test_foreign_files_and_removed_ammo(self):
        out = self.tmp / 'sortie'
        run_cli(CMOD.main, [self.project, EXAMPLE, '--sortie', out])
        # un fichier modifie a la main n'est plus "a nous" : refuse sans --ecraser
        eq = out / 'dropzone' / Path(CM.EQUIPMENT_DATA)
        eq.write_bytes(eq.read_bytes() + b'\0')
        with self.assertRaises(SystemExit) as ctx:
            run_cli(CMOD.main, [self.project, EXAMPLE, '--sortie', out])
        self.assertIn('--ecraser', str(ctx.exception))
        run_cli(CMOD.main, [self.project, EXAMPLE, '--sortie', out, '--ecraser'])
        # munition retiree du mod : son entite, ecrite par la construction precedente, est supprimee
        mf = CMOD.load(EXAMPLE)
        removed = mf.mod.munitions.pop(1)
        CMOD.save(mf, self.tmp / 'reduit.cotwmod.json')
        ee = [p for p in files_of(out) if p.endswith(removed.nom + '.ee')]
        self.assertEqual(len(ee), 1)
        report = run_cli(CMOD.main, [self.project, self.tmp / 'reduit.cotwmod.json', '--sortie', out])
        self.assertIn('Deleted (no longer produced by the mod)', report)
        self.assertNotIn(ee[0], files_of(out))
        # un autre fichier deja present, pas de nous : jamais supprime
        other = out / 'dropzone' / 'settings' / 'autre_mod.bin'
        other.write_bytes(b'x')
        run_cli(CMOD.main, [self.project, self.tmp / 'reduit.cotwmod.json', '--sortie', out])
        self.assertTrue(other.is_file())

    def test_copy_of_an_ammo_of_the_mod(self):
        """B copie A, ajoutee plus haut : entite, ligne de stats et modele de texte lus dans les fichiers en cours."""
        a = dict(self.AMMO_88, name='equipment_ammo_243_moda_01')
        b = {'source': 'equipment_ammo_243_moda_01', 'name': 'equipment_ammo_243_modb_01', 'price': 99,
             'entity': 'own', 'stats_from': 'equipment_ammo_243_moda_01', 'stats': {'Penetration': '18'},
             'display_name': {'all': 'B'}}
        mod = write_mod(self.tmp / 'm.cotwmod.json', [a, b])
        report = run_cli(CMOD.main, [self.project, mod, '--sortie', self.tmp / 'mod'])
        self.assertIn('Origin: mod: editor/entities/hp_weapons/ammunition/rifles/equipment_ammo_243_moda_01.ee',
                      report)
        self.assertIn('equipment_ammo_243_modb_01_name (model equipment_ammo_243_sp_name)', report)
        built = files_of(self.tmp / 'mod')
        ee_b = built['editor/entities/hp_weapons/ammunition/rifles/equipment_ammo_243_modb_01.ee']
        self.assertIn(b'equipment_ammo_243_modb_01', ee_b)
        self.assertNotIn(b'equipment_ammo_243_moda_01', ee_b)
        cat_rows = [line for line in report.splitlines() if 'row added:' in line]
        self.assertEqual(len(cat_rows), 2)
        self.assertIn("['equipment_ammo_243_modb_01', 150.0, 18.0, 20.0, -1.0, '3;4;5;6', 'x']", cat_rows[1])
        vue = SL.Vue(built[SL.STRING_IDS])
        self.assertEqual(vue.texts('equipment_ammo_243_modb_01_name'), ['B'] * 10)

    def test_refusals(self):
        vfs = _projet.open_project(self.project)
        try:
            for ammo, message in (
                    ([CM.Munition(SP, 'equipment_ammo_x_01'), CM.Munition(SP, 'equipment_ammo_x_01')], 'several times'),
                    ([CM.Munition(SP, PT)], 'already exists'),
                    ([CM.Munition('equipment_ammo_absente_01', 'equipment_ammo_x_01')], 'not found'),
                    ([CM.Munition(SP, 'nom avec espaces')], 'ASCII'),
                    ([CM.Munition(SP, 'equipment_ammo_x_01', stats={'Penetration': '1'})], '--stats-de'),
                    ([], 'no ammunition')):
                with self.subTest(message=message):
                    with self.assertRaises(CM.EClone) as ctx:
                        CM.construire(vfs, CM.Mod(ammo))
                    self.assertIn(message, str(ctx.exception))
        finally:
            vfs.db_conn.close()


# ---------------------------------------------------------------------------
# Catalogue
# ---------------------------------------------------------------------------

class TestCatalogue(unittest.TestCase):
    def test_demo_catalogue(self):
        vfs = _projet.open_project(Demo.get())
        try:
            steps = []
            cat = K.charger(vfs, 'fr', steps.append)
        finally:
            vfs.db_conn.close()
        self.assertEqual(steps[0], 'equipment_data')
        self.assertIn('ballistic tunings (5 entities)', steps)
        self.assertEqual(len(cat.ammo), 5)
        self.assertEqual(len(cat.weapons), 4)
        sp = cat.find(SP)
        self.assertEqual(sp.display_name, 'BALLES À TÊTE MOLLE .243')
        self.assertTrue(sp.description.startswith('Objet de démonstration'))
        self.assertEqual(sp.weapons, [RIFLE, 'equipment_weapon_pistol_ss_243_01'])
        self.assertEqual(sp.entity, 'editor/entities/hp_weapons/ammunition/rifles/{}.ee'.format(SP))
        self.assertEqual(sp.stats, [SP, 150.0, 15.0, 17.0, -1.0, '2;3;4;5;6', 'x'])
        self.assertTrue(sp.stats_read_by_game)
        self.assertEqual(cat.stats_first_empty_row, 6)
        self.assertEqual(cat.stats_header[:2], ['Name', 'Stat Range'])
        self.assertEqual((sp.availability, cat.find('equipment_ammo_762x54r_fmj_01').availability),
                         (K.VISIBLE, K.DLC))
        self.assertEqual(cat.find(RIFLE).display_name, 'CARABINE À VERROU .243')
        self.assertEqual(cat.warnings, [])
        # icone et reglage balistique, lus comme cloner_munition et ammotune.py
        self.assertEqual(sp.icon, 'textures\\ui\\items\\ammo\\{}_alpha.ddsc'.format(SP))
        self.assertEqual((sp.classes, cat.find(S270).classes), ([2, 3, 4, 5, 6], [3, 4, 5, 6, 7]))
        self.assertIsNone(sp.ballistics_error)
        self.assertEqual(len(sp.ballistics_fields), 28)
        self.assertEqual(sp.ballistics['tracer_settings.enabled'], 0)
        self.assertEqual(sp.ballistics['projectile_entity_spawn_tag'], 0xdeadbeef)

    def test_unreadable_tuning_is_a_warning(self):
        cat = K.Catalogue('en', [K.Item('ammo', SP, entity='editor/entities/absente.ee'),
                                 K.Item('ammo', PT)], [])
        vfs = _projet.open_project(Demo.get())
        try:
            K._ballistics(vfs, cat.ammo, cat.warnings)
        finally:
            vfs.db_conn.close()
        self.assertIsNone(cat.ammo[0].ballistics)
        self.assertIn('absente.ee', cat.ammo[0].ballistics_error)
        self.assertIsNone(cat.ammo[1].ballistics_error)   # pas d'entite : rien a lire, rien a signaler
        self.assertEqual(cat.warnings, ['ballistic tuning unreadable for 1 ammunition: ' + SP])

    def test_availability_rule(self):
        self.assertEqual(K.Item('ammo', 'a', dlc=['-1'], locked=5).availability, K.HIDDEN)
        self.assertEqual(K.Item('ammo', 'a', dlc=['-1'], locked=1).availability, K.VISIBLE)
        self.assertEqual(K.Item('ammo', 'a', dlc=['1095272277'], locked=3).availability, K.DLC)
        self.assertEqual(K.Item('ammo', 'a', dlc=['1', '3988076135'], locked=3).availability, K.FREE)


# ---------------------------------------------------------------------------
# Atelier : logique sans fenetre, puis fenetre hors ecran
# ---------------------------------------------------------------------------

class TestWorkshopLogic(unittest.TestCase):
    def test_suggest_name(self):
        from deca_gui.ammo_workshop import suggest_name
        self.assertEqual(suggest_name(SP, set()), 'equipment_ammo_243_sp_mod_01')
        self.assertEqual(suggest_name(SP, {'equipment_ammo_243_sp_mod_01'}), 'equipment_ammo_243_sp_mod_02')

    def test_problems_without_catalogue(self):
        from deca_gui.ammo_workshop import entry_problems
        long_src = 'equipment_ammo_' + 'x' * 20 + '_01'
        mod = CM.Mod([CM.Munition(long_src, 'equipment_ammo_' + 'x' * 20 + '_02', entite=CM.ENTITE_PROPRE),
                      CM.Munition(SP, 'bad name'),
                      CM.Munition(SP, 'equipment_ammo_ok_01', nom_affiche=['en=only english']),
                      CM.Munition(SP, 'equipment_ammo_ok_02', champs=['=3'])])
        problems = [entry_problems(mod, i, None, CM, SL) for i in range(4)]
        self.assertIn('.ammotunec instance name', problems[0][0])
        self.assertIn('ASCII', problems[1][0])
        self.assertIn('Display name', problems[2][0])
        self.assertIn('FIELD=VALUE', problems[3][0])


class TestBallisticsAndIconLogic(unittest.TestCase):
    """Problemes de balistique et d'icone trouves avant construction, sur un catalogue fabrique."""

    FIELDS = [AT.Champ('projectile_penetration', 40, '<f', 'reel'), AT.Champ('projectiles_per_shot', 60, '<B', 'entier'),
              AT.Champ('projectile_model_path', 68, '<I', 'hash'), AT.Champ('tracer_settings.enabled', 84, '<B', 'entier'),
              AT.Champ('tracer_settings.color.red', 104, '<f', 'reel')]
    VALUES = {'projectile_penetration': 0.1, 'projectiles_per_shot': 1, 'projectile_model_path': 0xdeadbeef,
              'tracer_settings.enabled': 0, 'tracer_settings.color.red': 0.0}

    def catalogue(self, classes=(2, 3, 4, 5, 6), fields=None, icon='textures\\ui\\items\\ammo\\x_alpha.ddsc'):
        sp = K.Item('ammo', SP, ballistics=dict(self.VALUES), classes=list(classes),
                    ballistics_fields=list(fields or self.FIELDS), icon=icon, entity='a/{}.ee'.format(SP))
        return K.Catalogue('en', [sp, K.Item('ammo', PT, entity='a/{}.ee'.format(PT), ballistics_error='illisible')],
                           [K.Item('weapons', RIFLE)])

    def problems(self, m, catalogue=None, earlier=(), folder=None):
        from deca_gui.ammo_workshop import entry_problems
        mod = CM.Mod(list(earlier) + [m])
        return entry_problems(mod, len(earlier), catalogue or self.catalogue(), CM, SL, folder)

    def own(self, **kw):
        return CM.Munition(SP, 'equipment_ammo_243_new_01', entite=CM.ENTITE_PROPRE, **kw)

    def test_valid_ballistics(self):
        m = self.own(balistique={'enabled': '1', 'projectile_penetration': '0,08', 'color.red': '1',
                                 'projectile_model_path': '0x12345678'}, classes=[3, 4, 5, 6])
        self.assertEqual(self.problems(m), [])

    def test_ballistics_problems(self):
        ambiguous = self.FIELDS + [AT.Champ('pickup_settings.enabled', 120, '<B', 'entier')]
        for m, cat, message in (
                (CM.Munition(SP, 'equipment_ammo_243_new_01', entite=CM.ENTITE_SOURCE, balistique={'enabled': '1'}),
                 None, 'needs "Own entity"'),
                (CM.Munition(SP, 'equipment_ammo_243_new_01', entite=CM.ENTITE_COPIE, classes=[3]), None,
                 'needs "Own entity"'),
                (self.own(balistique={'enabled': 'oui'}), None, 'tracer_settings.enabled: "oui" is not an integer '
                                                               'from 0 to 255.'),
                (self.own(balistique={'projectiles_per_shot': '256'}), None, 'from 0 to 255'),
                (self.own(balistique={'projectile_model_path': 'zz'}), None, 'or 0x...'),
                (self.own(balistique={'projectile_penetration': 'x'}), None, 'is not a number'),
                (self.own(balistique={'unknown': '1'}), None, 'no field "unknown"'),
                (self.own(balistique={'enabled': '1'}), self.catalogue(fields=ambiguous), 'matches several fields'),
                (self.own(balistique={'enabled': '1', 'tracer_settings.enabled': '0'}), None, 'given twice'),
                (self.own(classes=[]), None, 'tick at least one'),
                (self.own(classes=[3]), self.catalogue(classes=()), 'has none')):
            with self.subTest(message=message):
                problems = self.problems(m, cat)
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(message, problems[0])

    def test_unknown_tuning_skips_field_checks(self):
        m = CM.Munition(PT, 'equipment_ammo_243_new_01', entite=CM.ENTITE_PROPRE, balistique={'unknown': 'x'})
        self.assertEqual(self.problems(m), [])
        from deca_gui.ammo_workshop import source_tuning
        self.assertIsNone(source_tuning(CM.Mod([m]), 0, self.catalogue(), CM))
        self.assertIsNone(source_tuning(CM.Mod([m]), 0, None, CM))

    def test_copy_of_an_entry_starts_from_its_tuning(self):
        from deca_gui.ammo_workshop import source_game_item, source_tuning
        a = self.own(balistique={'enabled': '1'}, classes=[4, 5])
        b = CM.Munition(a.nom, 'equipment_ammo_243_new_02', entite=CM.ENTITE_PROPRE, classes=[4])
        mod, cat = CM.Mod([a, b]), self.catalogue()
        tuning = source_tuning(mod, 1, cat, CM)
        self.assertEqual((tuning.values['tracer_settings.enabled'], tuning.classes), (1, [4, 5]))
        self.assertEqual(cat.find(SP).ballistics['tracer_settings.enabled'], 0)   # catalogue pas modifie
        self.assertEqual(source_game_item(mod, 1, cat).name, SP)
        self.assertEqual(self.problems(b, earlier=[a]), [])

    def test_icon_problems(self):
        tmp = Path(tempfile.mkdtemp(prefix='cotwed_icone_at_'))
        self.addCleanup(shutil.rmtree, tmp, True)
        image = png(tmp / 'icones' / 'a.png')
        self.assertEqual(self.problems(self.own(icone=str(image))), [])
        self.assertEqual(self.problems(self.own(icone='icones/a.png'), folder=str(tmp)), [])
        self.assertEqual(self.problems(self.own(icone_de=S270)), [])   # objet a copier : verifie a la construction
        for m, cat, folder, message in (
                (self.own(icone=str(image), icone_de=S270), None, None, 'not both'),
                (self.own(icone='icones/a.png'), None, None, 'never saved'),
                (self.own(icone='icones/b.png'), None, str(tmp), 'image not found: ' + str(tmp / 'icones' / 'b.png')),
                (self.own(icone_de=S270), self.catalogue(icon=None), None, 'no display_icon')):
            with self.subTest(message=message):
                problems = self.problems(m, cat, folder=folder)
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(message, problems[0])

    def test_icon_paths(self):
        from deca_gui.ammo_workshop import icon_path_for_mod, rebase_icon_paths
        tmp = Path(tempfile.mkdtemp(prefix='cotwed_icone_at_'))
        self.addCleanup(shutil.rmtree, tmp, True)
        mod_dir, other = tmp / 'mods', tmp / 'ailleurs'
        inside, outside = str(mod_dir / 'icones' / 'a.png'), str(other / 'b.png')
        self.assertEqual(icon_path_for_mod(inside, str(mod_dir)), 'icones/a.png')
        self.assertEqual(icon_path_for_mod(outside, str(mod_dir)), outside)
        self.assertEqual(icon_path_for_mod(inside, None), inside)
        mod = CM.Mod([self.own(icone='icones/a.png'), self.own(icone=outside), self.own(icone='rel.png'), self.own()])
        rebase_icon_paths(mod, str(mod_dir), str(other))   # enregistrer sous, dans un autre dossier
        self.assertEqual([m.icone for m in mod.munitions], [inside, 'b.png', str(mod_dir / 'rel.png'), None])
        mod = CM.Mod([self.own(icone='icones/a.png')])
        rebase_icon_paths(mod, None, str(mod_dir))           # mod jamais enregistre : chemin relatif laisse tel quel
        self.assertEqual(mod.munitions[0].icone, 'icones/a.png')


from aide_qt import wait_until  # noqa: E402


class TestWorkshopWindow(Tmp):
    @classmethod
    def setUpClass(cls):
        global APP
        from PySide6.QtWidgets import QApplication
        APP = QApplication.instance() or QApplication([])
        cls.project = Demo.get()

    def setUp(self):
        super().setUp()
        from deca_gui.main import MainWindow
        self.errors = []
        self.window = MainWindow()
        self.window.error_dialog = self.errors.append
        self.window.show()
        self.window.project_open_path(self.project)
        self.assertTrue(wait_until(lambda: not self.window.task_running() and self.window.vfs is not None))
        self.assertTrue(self.window.action_ammo_workshop.isEnabled())
        self.window.ammo_workshop_open()
        self.ws = self.window.ammo_workshop
        self.ws.error_dialog = self.errors.append
        self.ws.info_dialog = self.errors.append
        self.assertTrue(wait_until(lambda: self.ws.catalogue is not None and not self.ws.task_running()),
                        'catalogue non charge : {}'.format(self.errors))

    def tearDown(self):
        wait_until(lambda: not self.ws.task_running(), 300)
        self.ws.dirty = False
        self.assertTrue(self.window.ammo_workshop_close())
        self.window.project_close()
        self.window.close()
        self.window.deleteLater()
        APP.processEvents()
        super().tearDown()

    def build(self, out: Path):
        self.ws.output_edit.setText(str(out))
        self.assertTrue(self.ws.build_button.isEnabled(), self.ws.problems_label.text())
        self.ws.build()
        self.assertTrue(wait_until(lambda: not self.ws.task_running(), 300))
        self.assertEqual(self.errors, [])

    def test_add_edit_build_equals_cli(self):
        ws = self.ws
        self.assertTrue(ws.select_game_item(SP))
        ws.add_from_selected()
        m = ws.current_entry()
        self.assertEqual((m.nom, m.entite, m.stats_de), ('equipment_ammo_243_sp_mod_01', CM.ENTITE_PROPRE, SP))
        ws.name_edit.setText('equipment_ammo_243_test_03')
        ws.price_check.setChecked(True)
        ws.price_spin.setValue(88)
        ws.name_texts.all_edit.setText('BALLES DE TEST 88 .243')
        ws.desc_texts.all_edit.setText('Munition de test 88.')
        header = [ws.stats_table.item(r, 0).text() for r in range(ws.stats_table.rowCount())]
        for col_name, value in (('Stat Bullet Penetration', '17'), ('Stat Bullet Expansion', '20'), ('Class', '3;4;5;6')):
            ws.stats_table.item(header.index(col_name), 2).setText(value)
        ws.add_witness()
        ws.witness_table.item(0, 0).setText(S270)
        self.assertEqual(ws.mf.mod.controle_prix, [S270 + '=5432'])
        self.assertTrue(ws.dirty)
        self.build(self.tmp / 'gui')
        TestBuild.cli_88(self, self.tmp / 'cli')
        self.assertEqual(files_of(self.tmp / 'gui'), files_of(self.tmp / 'cli'))
        self.assertIn('Check', '\n'.join(ws.last_report))

    def test_open_example_build_equals_construire_mod(self):
        self.assertTrue(self.ws.mod_open(str(EXAMPLE)))
        self.assertEqual(self.ws.entry_list.count(), 2)
        self.assertEqual(self.ws.mod_name_edit.text(), 'test14')
        self.assertEqual(self.ws.name_texts.all_edit.text(), 'BALLES DE TEST 88 .243')
        self.assertFalse(self.ws.dirty)   # afficher un mod ne le modifie pas
        self.build(self.tmp / 'gui')
        run_cli(CMOD.main, [self.project, EXAMPLE, '--sortie', self.tmp / 'cli'])
        self.assertEqual(files_of(self.tmp / 'gui'), files_of(self.tmp / 'cli'))
        cmd = self.ws.command_line()
        self.assertTrue(cmd.startswith('python cotw\\construire_mod.py '))
        self.assertIn(str(EXAMPLE), cmd)

    def test_save_round_trip(self):
        self.assertTrue(self.ws.mod_open(str(EXAMPLE)))
        self.ws.entry_list.setCurrentRow(1)
        self.ws.same_weapons_check.setChecked(False)
        from PySide6.QtCore import Qt
        rows = {self.ws.weapons_list.item(r).data(Qt.UserRole): r for r in range(self.ws.weapons_list.count())}
        self.ws.weapons_list.item(rows['equipment_weapon_pistol_ss_243_01']).setCheckState(Qt.Unchecked)
        self.assertEqual(self.ws.current_entry().armes, [RIFLE])
        self.ws.stats_check.setChecked(False)
        self.assertIsNone(self.ws.current_entry().stats_de)
        target = self.tmp / 'enregistre.cotwmod.json'
        self.ws.ask_save_path = lambda: str(target)
        self.ws.mod_path = None
        self.assertTrue(self.ws.mod_save())
        self.assertFalse(self.ws.dirty)
        reloaded = CMOD.load(target)
        self.assertEqual(CMOD.to_dict(reloaded), CMOD.to_dict(self.ws.mf))
        self.assertEqual(reloaded.mod.munitions[1].armes, [RIFLE])
        self.assertEqual(reloaded.mod.munitions[0].stats, STATS_MOD)   # cles du fichier gardees telles quelles

    def test_entity_path_only_with_the_source_entity(self):
        self.ws.select_game_item(SP)
        self.ws.add_from_selected()
        edit, combo = self.ws.entity_path_edit, self.ws.entity_combo
        self.assertFalse(edit.isEnabled())
        combo.setCurrentIndex(combo.findData('source'))
        self.assertTrue(edit.isEnabled())
        edit.setText('editor\\entities\\autre.epe')
        self.assertIn('ending in .ee', self.ws.problems_label.text())
        edit.setText('editor\\entities\\autre.ee')
        self.assertEqual(self.ws.current_entry().entite_chemin, 'editor/entities/autre.ee')
        self.assertEqual(CMOD.to_dict(self.ws.mf)['ammo'][0]['entity_path'], 'editor/entities/autre.ee')
        combo.setCurrentIndex(combo.findData('propre'))            # ailleurs, l'outil fixe lui-meme le chemin
        self.assertIsNone(self.ws.current_entry().entite_chemin)

    def test_weapons_of_a_mod_survive_opening_and_saving(self):
        source = self.tmp / 'armes.cotwmod.json'
        weapon = {'source': RIFLE, 'name': 'equipment_weapon_ba_rifle_243_test_01', 'icon': 'icone.png'}
        source.write_text(json.dumps({'format': 'cotwed-mod', 'version': 1, 'name': 'armes',
                                      'weapons': [weapon, {'sheet': 'fiche/a.json'}]}), encoding='utf-8')
        self.assertTrue(self.ws.mod_open(str(source)))
        self.assertIn('2 weapon(s)', self.ws.weapons_note.text())
        self.assertTrue(self.ws.weapons_note.isVisibleTo(self.ws))
        target = self.tmp / 'ailleurs' / 'armes.cotwmod.json'
        self.ws.ask_save_path = lambda: str(target)
        self.assertTrue(self.ws.mod_save_as())
        saved = json.loads(target.read_text(encoding='utf-8'))['weapons']
        self.assertEqual(saved[1], {'sheet': str(self.tmp / 'fiche' / 'a.json')})   # les memes fichiers qu'avant
        self.assertEqual(saved[0]['icon'], str(self.tmp / 'icone.png'))
        self.assertEqual(self.ws.mf.armes[1].fiche, saved[1]['sheet'])
        self.assertTrue(self.ws.mod_open(str(EXAMPLE)))
        self.assertFalse(self.ws.weapons_note.isVisibleTo(self.ws))

    def test_problems_block_build(self):
        self.ws.select_game_item(SP)
        self.ws.add_from_selected()
        self.assertTrue(self.ws.build_button.isEnabled())
        self.ws.name_edit.setText(PT)
        self.assertIn('already exists in the game', self.ws.problems_label.text())
        self.assertFalse(self.ws.build_button.isEnabled())
        self.ws.name_edit.setText('equipment_ammo_243_ok_01')
        self.assertEqual(self.ws.problems_label.text(), '')
        self.assertTrue(self.ws.build_button.isEnabled())

    def test_unsaved_changes_on_close(self):
        self.ws.select_game_item(SP)
        self.ws.add_from_selected()
        self.ws.ask_save_changes = lambda: 'cancel'
        self.assertFalse(self.ws.close())
        self.assertFalse(self.window.ammo_workshop_close())   # la fenetre principale respecte le refus
        self.ws.ask_save_changes = lambda: 'discard'
        self.assertTrue(self.ws.close())

    def use_workshop(self, ws):
        """Atelier recree par la fenetre principale : les tests et tearDown travaillent sur lui."""
        self.ws = ws
        self.ws.error_dialog = self.errors.append
        self.ws.info_dialog = self.errors.append
        self.assertTrue(wait_until(lambda: self.ws.catalogue is not None and not self.ws.task_running()),
                        'catalogue non charge : {}'.format(self.errors))

    def test_embedded_in_rebuilder_tab(self):
        w = self.window
        self.assertFalse(self.ws.isWindow())   # une page de l'onglet Rebuilder, pas une fenetre a part
        self.assertTrue(w.ui.tab_ammo_workshop.isAncestorOf(self.ws))
        self.assertTrue(w.ammo_workshop_tab_current())   # Tools > Ammo Workshop y mene
        self.assertTrue(self.ws.isVisible())
        self.assertTrue(w.ui.ammo_workshop_placeholder.isHidden())
        # zone defilante : la fenetre principale ne prend pas la taille minimale de l'atelier
        self.assertLess(w.minimumSizeHint().width(), self.ws.minimumSizeHint().width())
        w.ui.tabs_main.setCurrentWidget(w.ui.tab_deconstructor)
        self.assertFalse(self.ws.isVisible())
        w.ui.tabs_main.setCurrentWidget(w.ui.tab_rebuilder)
        self.assertIs(w.ammo_workshop, self.ws)   # le meme atelier, pas un nouveau
        index = w.ui.tabs_rebuilder.indexOf(w.ui.tab_ammo_workshop)
        self.assertEqual(w.ui.tabs_rebuilder.tabText(index), 'Ammo Workshop')
        self.assertIn(str(Path(self.project)), w.ui.tabs_rebuilder.tabToolTip(index))
        self.ws.select_game_item(SP)
        self.ws.add_from_selected()
        self.assertEqual(w.ui.tabs_rebuilder.tabText(index), 'Ammo Workshop *')   # mod non enregistre

    def test_unsaved_changes_asked_from_other_tab(self):
        w = self.window
        self.ws.select_game_item(SP)
        self.ws.add_from_selected()
        w.ui.tabs_main.setCurrentWidget(w.ui.tab_deconstructor)   # atelier cache : la question est posee quand meme
        asked = []
        self.ws.ask_save_changes = lambda: asked.append(1) or 'cancel'
        self.assertFalse(w.ammo_workshop_close())
        self.assertEqual(asked, [1])
        self.assertIs(w.ammo_workshop, self.ws)
        self.ws.ask_save_changes = lambda: 'discard'
        self.assertTrue(w.ammo_workshop_close())
        self.assertIsNone(w.ammo_workshop)
        self.assertFalse(w.ui.ammo_workshop_placeholder.isHidden())
        self.assertTrue(w.isVisible())   # fermer l'atelier ne ferme pas DECA

    def test_tab_shown_creates_workshop(self):
        w = self.window
        self.assertTrue(w.ammo_workshop_close())
        w.ui.tabs_main.setCurrentWidget(w.ui.tab_deconstructor)
        self.assertIsNone(w.ammo_workshop)
        w.ui.tabs_main.setCurrentWidget(w.ui.tab_rebuilder)   # comme un clic sur l'onglet
        self.assertIsNotNone(w.ammo_workshop)
        self.assertIsNot(w.ammo_workshop, self.ws)
        self.use_workshop(w.ammo_workshop)
        self.assertTrue(self.ws.isVisible())

    def test_project_loaded_while_rebuilder_shown(self):
        w = self.window
        self.assertTrue(w.ammo_workshop_close())
        self.assertTrue(w.ammo_workshop_tab_current())
        w.project_open_path(self.project)
        self.assertTrue(w.task_running())
        self.assertIsNone(w.ammo_workshop)   # rien pendant l'ouverture
        self.assertTrue(wait_until(lambda: not w.task_running() and w.vfs is not None))
        self.assertIsNotNone(w.ammo_workshop)   # cree a la fin de l'ouverture, l'onglet etant affiche
        self.use_workshop(w.ammo_workshop)
        ws = self.ws
        w.project_open_path(self.project)   # meme projet rouvert : l'atelier reste
        self.assertTrue(wait_until(lambda: not w.task_running() and w.vfs is not None))
        self.assertIs(w.ammo_workshop, ws)

    def ballistics_cells(self):
        t = self.ws.ballistics_table
        return {t.item(r, 0).text(): (t.item(r, 1).text(), t.item(r, 2).text()) for r in range(t.rowCount())}

    def set_ballistic(self, field_path, value):
        t = self.ws.ballistics_table
        rows = [t.item(r, 0).text() for r in range(t.rowCount())]
        t.item(rows.index(field_path), 2).setText(value)

    def classes_ticked(self):
        return [int(cb.text()) for cb in self.ws.class_checks if cb.isChecked()]

    def test_open_ballistics_example_build_equals_construire_mod(self):
        ws = self.ws
        self.assertTrue(ws.mod_open(str(EXAMPLE_BALLISTICS)))
        cells = self.ballistics_cells()
        self.assertEqual(len(cells), 28)
        self.assertEqual(cells['tracer_settings.enabled'], ('0', '1'))
        self.assertEqual(cells['tracer_settings.color.green'], ('1', '0'))
        self.assertEqual(cells['projectile_entity_spawn_tag'], ('0xdeadbeef', ''))
        self.assertEqual(cells['diameter'][0], '0.0062')
        self.assertFalse(ws.same_classes_check.isChecked())
        self.assertEqual(self.classes_ticked(), [3, 4, 5, 6])
        self.assertEqual(ws.same_classes_check.text(), 'Same animal classes as the source (2;3;4;5;6)')
        self.assertTrue(ws.ballistics_table.isEnabled())
        ws.entry_list.setCurrentRow(1)   # la copie a 77 garde le reglage de la source
        self.assertTrue(ws.same_classes_check.isChecked())
        self.assertEqual(self.classes_ticked(), [2, 3, 4, 5, 6])
        self.assertFalse(any(cb.isEnabled() for cb in ws.class_checks))
        self.assertEqual({k: v[1] for k, v in self.ballistics_cells().items() if v[1]}, {})
        self.assertFalse(ws.dirty)
        self.build(self.tmp / 'gui')
        run_cli(CMOD.main, [self.project, EXAMPLE_BALLISTICS, '--sortie', self.tmp / 'cli'])
        self.assertEqual(files_of(self.tmp / 'gui'), files_of(self.tmp / 'cli'))
        self.assertIn('ballistics: tracer_settings.enabled: 0 -> 1', '\n'.join(ws.last_report))

    def test_edit_ballistics_and_icon_build_equals_mod_file(self):
        ws = self.ws
        self.assertTrue(ws.select_game_item(SP))
        ws.add_from_selected()
        ws.name_edit.setText('equipment_ammo_243_test_19')
        self.set_ballistic('tracer_settings.enabled', '1')
        self.set_ballistic('projectile_penetration', '0.08')
        ws.same_classes_check.setChecked(False)
        self.assertTrue(all(cb.isEnabled() for cb in ws.class_checks))
        ws.class_checks[1].setChecked(False)   # classe 2
        image = png(self.tmp / 'mod' / 'icones' / 'balle.png')
        ws.ask_icon_path = lambda: str(image)
        ws.choose_icon_image()
        m = ws.current_entry()
        self.assertEqual(m.balistique, {'tracer_settings.enabled': '1', 'projectile_penetration': '0.08'})
        self.assertEqual(m.classes, [3, 4, 5, 6])
        self.assertEqual((m.icone, m.icone_de), (str(image), None))   # mod jamais enregistre : chemin complet
        self.assertTrue(ws.icon_image_radio.isChecked())
        self.assertFalse(ws.icon_preview.pixmap().isNull())
        self.assertIn('Written to textures\\ui\\items\\ammo\\equipment_ammo_243_test_19_alpha.ddsc', ws.icon_info.text())
        self.assertEqual(ws.problems_label.text(), '')
        self.build(self.tmp / 'gui')
        mod = write_mod(self.tmp / 'm.cotwmod.json', [{
            'source': SP, 'name': 'equipment_ammo_243_test_19', 'entity': 'own', 'stats_from': SP,
            'ballistics': {'tracer_settings.enabled': 1, 'projectile_penetration': 0.08}, 'classes': [3, 4, 5, 6],
            'icon': str(image)}])
        run_cli(CMOD.main, [self.project, mod, '--sortie', self.tmp / 'cli'])
        built = files_of(self.tmp / 'gui')
        self.assertEqual(built, files_of(self.tmp / 'cli'))
        self.assertIn('textures/ui/items/ammo/equipment_ammo_243_test_19_alpha.ddsc', built)
        _p, values, levels, _f = AT.lire_entite(
            built['editor/entities/hp_weapons/ammunition/rifles/equipment_ammo_243_test_19.ee'])
        self.assertEqual((values['tracer_settings.enabled'], levels), (1, [3, 4, 5, 6]))
        # enregistre a cote de l'image : chemin relatif, qui suit le dossier du mod
        target = self.tmp / 'mod' / 'balle.cotwmod.json'
        ws.ask_save_path = lambda: str(target)
        self.assertTrue(ws.mod_save())
        self.assertEqual(ws.icon_path_edit.text(), 'icones/balle.png')
        saved = json.loads(target.read_text(encoding='utf-8'))['ammo'][0]
        self.assertEqual((saved['icon'], saved['classes']), ('icones/balle.png', [3, 4, 5, 6]))
        self.assertEqual(saved['ballistics'], {'tracer_settings.enabled': 1, 'projectile_penetration': 0.08})
        # enregistrer sous, ailleurs : le chemin redevient complet (l'image n'a pas bouge)
        ws.ask_save_path = lambda: str(self.tmp / 'ailleurs' / 'balle.cotwmod.json')
        self.assertTrue(ws.mod_save_as())
        self.assertEqual(ws.current_entry().icone, str(image))
        self.assertEqual(ws.problems_label.text(), '')
        # retour a la source : plus de balistique ni d'icone propres
        ws.same_classes_check.setChecked(True)
        self.assertEqual(self.classes_ticked(), [2, 3, 4, 5, 6])
        for path in ('tracer_settings.enabled', 'projectile_penetration'):
            self.set_ballistic(path, '')
        ws.icon_source_radio.setChecked(True)
        m = ws.current_entry()
        self.assertEqual((m.balistique, m.classes, m.icone, m.icone_de), ({}, None, None, None))

    def test_ballistics_need_own_entity_and_follow_the_source(self):
        ws = self.ws
        ws.select_game_item(SP)
        ws.add_from_selected()
        self.set_ballistic('tracer_settings.enabled', '1')
        self.assertTrue(ws.ballistics_entity_note.isHidden())
        ws.entity_combo.setCurrentIndex(ws.entity_combo.findData(CM.ENTITE_SOURCE))
        self.assertIn('needs "Own entity"', ws.problems_label.text())
        self.assertFalse(ws.build_button.isEnabled())
        self.assertFalse(ws.ballistics_table.isEnabled())
        self.assertFalse(ws.ballistics_entity_note.isHidden())
        ws.entity_combo.setCurrentIndex(ws.entity_combo.findData(CM.ENTITE_PROPRE))
        self.assertEqual(ws.problems_label.text(), '')
        self.assertTrue(ws.ballistics_table.isEnabled())
        # autre source : valeurs copiees et classes de la nouvelle source, valeur nouvelle gardee
        ws.source_combo.setCurrentIndex(ws.source_combo.findData(S270))
        self.assertEqual(ws.same_classes_check.text(), 'Same animal classes as the source (3;4;5;6;7)')
        self.assertEqual(self.classes_ticked(), [3, 4, 5, 6, 7])
        self.assertEqual(self.ballistics_cells()['tracer_settings.enabled'], ('0', '1'))
        # valeur invalide : signalee, construction bloquee
        self.set_ballistic('projectiles_per_shot', '300')
        self.assertIn('projectiles_per_shot: "300" is not an integer from 0 to 255', ws.problems_label.text())
        self.assertFalse(ws.build_button.isEnabled())
        self.set_ballistic('projectiles_per_shot', '')
        ws.same_classes_check.setChecked(False)
        for cb in ws.class_checks:
            cb.setChecked(False)
        self.assertIn('tick at least one', ws.problems_label.text())
        self.assertEqual(ws.current_entry().classes, [])

    def test_icon_copied_from_another_ammo(self):
        ws = self.ws
        ws.select_game_item(SP)
        ws.add_from_selected()
        self.assertTrue(ws.icon_source_radio.isChecked())
        self.assertFalse(ws.icon_from_combo.isEnabled())
        self.assertIn('display_icon: textures\\ui\\items\\ammo\\{}_alpha.ddsc'.format(SP), ws.icon_info.text())
        ws.icon_copy_radio.setChecked(True)
        ws.icon_from_combo.setCurrentIndex(ws.icon_from_combo.findData(S270))
        m = ws.current_entry()
        self.assertEqual((m.icone, m.icone_de), (None, S270))
        self.assertIn('Texture of ' + S270, ws.icon_preview.text())
        ws.icon_image_radio.setChecked(True)   # pas encore d'image : icone de la source
        self.assertEqual((m.icone, m.icone_de), (None, None))
        self.assertIn('No image chosen', ws.icon_preview.text())
        ws.icon_path_edit.setText('icones/absente.png')   # relatif, mod jamais enregistre
        self.assertIn('never saved', ws.problems_label.text())
        ws.icon_copy_radio.setChecked(True)
        self.build(self.tmp / 'gui')
        built = files_of(self.tmp / 'gui')
        self.assertEqual(built['textures/ui/items/ammo/equipment_ammo_243_sp_mod_01_alpha.ddsc'],
                         _projet.read_by_path(self.window.vfs, 'textures/ui/items/ammo/{}_alpha.ddsc'.format(S270)))

    def test_model_tab(self):
        ws = self.ws
        ws.select_game_item(SP)
        ws.add_from_selected()
        m = ws.current_entry()
        self.assertTrue(ws.model_none_radio.isChecked())
        self.assertFalse(ws.convert_check.isEnabled())
        self.assertTrue(ws.tags_same_check.isChecked())
        self.assertFalse(ws.tags_edit.isEnabled())
        self.assertEqual((m.modele_de, m.modele, m.modele_douille, m.basculer_armes, m.etiquettes),
                         (None, None, None, False, None))
        # the models of another game ammo
        ws.model_from_radio.setChecked(True)
        ws.model_from_combo.setCurrentIndex(ws.model_from_combo.findData(S270))
        self.assertEqual((m.modele_de, m.modele, m.modele_douille), (S270, None, None))
        self.assertTrue(ws.convert_check.isEnabled())
        ws.convert_check.setChecked(True)
        self.assertTrue(m.basculer_armes)
        self.assertEqual(ws.problems_label.text(), '')
        # own files replace them
        ws.model_own_radio.setChecked(True)
        ws.model_edit.setText('models/hp_ammunition/cotwed/ammo_test.modelc')
        ws.casing_edit.setText('models/hp_ammunition/cotwed/ammo_test_empty.modelc')
        self.assertEqual((m.modele_de, m.modele, m.modele_douille),
                         (None, 'models/hp_ammunition/cotwed/ammo_test.modelc',
                          'models/hp_ammunition/cotwed/ammo_test_empty.modelc'))
        self.assertTrue(m.basculer_armes)
        # no model: nothing is kept, and "convert" goes with it
        ws.model_none_radio.setChecked(True)
        self.assertEqual((m.modele_de, m.modele, m.modele_douille, m.basculer_armes), (None, None, None, False))
        # a model needs the own entity
        ws.model_from_radio.setChecked(True)
        ws.entity_combo.setCurrentIndex(ws.entity_combo.findData(ws.cm.ENTITE_SOURCE))
        self.assertIn('needs "Own entity"', ws.problems_label.text())
        self.assertFalse(ws.model_entity_note.isHidden())
        ws.entity_combo.setCurrentIndex(ws.entity_combo.findData(ws.cm.ENTITE_PROPRE))
        self.assertEqual(ws.problems_label.text(), '')
        # tags
        ws.tags_same_check.setChecked(False)
        self.assertTrue(ws.tags_edit.isEnabled())
        self.assertIn('none given', ws.problems_label.text())
        ws.tags_edit.setText('ammo_cal_243, ammo_type_sp ,ammunition')
        self.assertEqual(m.etiquettes, ['ammo_cal_243', 'ammo_type_sp', 'ammunition'])
        self.assertEqual(ws.problems_label.text(), '')
        ws.tags_edit.setText('ammo_cal_243, mauvaise etiquette')
        self.assertIn('Tags', ws.problems_label.text())
        ws.tags_edit.setText('ammo_cal_243, ammo_cal_243')
        self.assertIn('Tags', ws.problems_label.text())
        ws.tags_same_check.setChecked(True)
        self.assertIsNone(m.etiquettes)

    def test_model_tab_is_saved_and_shown_again(self):
        ws = self.ws
        ws.select_game_item(SP)
        ws.add_from_selected()
        ws.model_own_radio.setChecked(True)
        ws.model_edit.setText('models/hp_ammunition/cotwed/ammo_test.modelc')
        ws.convert_check.setChecked(True)
        ws.tags_same_check.setChecked(False)
        ws.tags_edit.setText('ammo_cal_243, ammunition')
        ws.assets_edit.setText(str(self.tmp / 'fichiers'))
        self.assertEqual(ws.mf.assets, str(self.tmp / 'fichiers'))
        self.assertIn('Folder not found', ws.assets_info.text())
        (self.tmp / 'fichiers').mkdir()
        (self.tmp / 'fichiers' / 'a.txt').write_bytes(b'x')
        ws.assets_edit.setText(str(self.tmp / 'fichiers') + ' ')
        self.assertIn('1 file in', ws.assets_info.text())
        d = ws.cmod.to_dict(ws.mf)
        entry = d['ammo'][0]
        self.assertEqual((entry['model'], entry['convert_weapons'], entry['tags']),
                         ('models/hp_ammunition/cotwed/ammo_test.modelc', True, ['ammo_cal_243', 'ammunition']))
        self.assertEqual(d['assets'], str(self.tmp / 'fichiers'))
        # the saved file is read back into the tab
        path = self.tmp / 'modele.cotwmod.json'
        path.write_text(json.dumps(d), encoding='utf-8')
        ws.dirty = False
        ws.mod_open(str(path))
        self.assertTrue(ws.model_own_radio.isChecked())
        self.assertEqual(ws.model_edit.text(), 'models/hp_ammunition/cotwed/ammo_test.modelc')
        self.assertTrue(ws.convert_check.isChecked())
        self.assertFalse(ws.tags_same_check.isChecked())
        self.assertEqual(ws.tags_edit.text(), 'ammo_cal_243, ammunition')
        self.assertEqual(ws.assets_edit.text(), str(self.tmp / 'fichiers'))

    def test_language_switch(self):
        self.ws.language_combo.setCurrentIndex(self.ws.language_combo.findData('fr'))
        self.assertTrue(wait_until(lambda: self.ws.catalogue.language == 'fr' and not self.ws.task_running()))
        self.assertEqual(self.ws.catalogue.find(SP).display_name, 'BALLES À TÊTE MOLLE .243')


if __name__ == '__main__':
    if '--spawn' in sys.argv:
        import multiprocessing
        sys.argv.remove('--spawn')
        multiprocessing.set_start_method('spawn', force=True)
    unittest.main()
