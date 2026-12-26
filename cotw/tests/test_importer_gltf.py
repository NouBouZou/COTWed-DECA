#!/usr/bin/env python3
"""
Tests de cotw/importer_gltf.py : des scenes glTF fabriquees ici (reperes, transformations, os par nom, parent, propriete
ou peau, bouche, textures, refus), puis la fiche d'arme maison qui nomme un .glb (arme_maison.charger_corps).

Usage, depuis la racine du depot, environnement virtuel active :
    python cotw\\tests\\test_importer_gltf.py
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import _projet  # noqa: E402,F401
import pygltflib as G  # noqa: E402
from PIL import Image  # noqa: E402

import arme_maison as AM  # noqa: E402
import corps_arme as CO  # noqa: E402
import importer_gltf as IG  # noqa: E402

# un quadrilatere dans le repere du glTF (Y en haut, canon vers -Z), normale vers +Y
POS = [[0, 0, 0], [0.1, 0, 0], [0.1, 0, -0.5], [0, 0, -0.5]]
NOR = [[0, 1, 0]] * 4
UV = [[0, 1], [1, 1], [1, 0], [0, 0]]                            # origine en haut a gauche (glTF)
IDX = [0, 1, 2, 0, 2, 3]


class Scene:
    """Petit fabricant de glb."""

    def __init__(self):
        self.g = G.GLTF2(asset=G.Asset(version='2.0'), scene=0, scenes=[G.Scene(nodes=[])])
        self.blob = b''

    def vue(self, data: bytes) -> int:
        self.blob += b'\0' * (-len(self.blob) % 4)
        self.g.bufferViews.append(G.BufferView(buffer=0, byteOffset=len(self.blob), byteLength=len(data)))
        self.blob += data
        return len(self.g.bufferViews) - 1

    def acc(self, valeurs, comp=G.FLOAT, genre=None, normalise=False) -> int:
        dtype = {G.FLOAT: '<f4', G.UNSIGNED_SHORT: '<u2', G.UNSIGNED_BYTE: 'u1'}[comp]
        a = np.asarray(valeurs, dtype=dtype)
        genre = genre or {1: 'SCALAR', 2: 'VEC2', 3: 'VEC3', 4: 'VEC4', 16: 'MAT4'}[1 if a.ndim == 1 else a.shape[1]]
        self.g.accessors.append(G.Accessor(bufferView=self.vue(a.tobytes()), componentType=comp, count=len(a), type=genre,
                                           normalized=normalise))
        return len(self.g.accessors) - 1

    def image(self, rgb, cote=512) -> G.TextureInfo:
        tampon = io.BytesIO()
        Image.new('RGB', (cote, cote), tuple(rgb)).save(tampon, 'PNG')
        self.g.images.append(G.Image(bufferView=self.vue(tampon.getvalue()), mimeType='image/png'))
        self.g.textures.append(G.Texture(source=len(self.g.images) - 1))
        return G.TextureInfo(index=len(self.g.textures) - 1)

    def materiau(self, nom, couleur=(0.5, 0.5, 0.5), metal=0.0, rugosite=0.5, **textures) -> int:
        pbr = G.PbrMetallicRoughness(baseColorFactor=[*couleur, 1], metallicFactor=metal, roughnessFactor=rugosite,
                                     baseColorTexture=textures.get('couleur'),
                                     metallicRoughnessTexture=textures.get('mr'))
        m = G.Material(name=nom, pbrMetallicRoughness=pbr, normalTexture=textures.get('normales'),
                       occlusionTexture=textures.get('occlusion'))
        self.g.materials.append(m)
        return len(self.g.materials) - 1

    def maillage(self, materiau, pos=POS, uv=UV, joints=None, poids=None, normales=NOR, indices=IDX) -> int:
        a = G.Attributes(POSITION=self.acc(pos))
        if normales is not None:
            a.NORMAL = self.acc(normales)
        if uv is not None:
            a.TEXCOORD_0 = self.acc(uv)
        if joints is not None:
            a.JOINTS_0 = self.acc(joints, G.UNSIGNED_BYTE)
            a.WEIGHTS_0 = self.acc(poids)
        self.g.meshes.append(G.Mesh(primitives=[G.Primitive(attributes=a, indices=self.acc(indices, G.UNSIGNED_SHORT),
                                                            material=materiau)]))
        return len(self.g.meshes) - 1

    def noeud(self, nom, parent=None, **kw) -> int:
        self.g.nodes.append(G.Node(name=nom, **kw))
        i = len(self.g.nodes) - 1
        if parent is None:
            self.g.scenes[0].nodes.append(i)
        else:
            self.g.nodes[parent].children.append(i)
        return i

    def ecrire(self, chemin: Path) -> Path:
        self.g.buffers = [G.Buffer(byteLength=len(self.blob))]
        self.g.set_binary_blob(self.blob)
        self.g.save_binary(str(chemin))
        return chemin


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def importer(self, s: Scene, prefixe='fusil') -> IG.Modele:
        return IG.importer(s.ecrire(self.d / 'm.glb'), prefixe)


class Geometrie(Base):
    def test_reperes_matieres_et_noms(self):
        s = Scene()
        s.noeud('canon', mesh=s.maillage(s.materiau('metal')))
        s.noeud('bois.001', mesh=s.maillage(s.materiau('Stock.001')))       # "stock" -> "crosse"
        s.noeud('_reference', mesh=s.maillage(s.materiau('autre')))         # ignore
        m = self.importer(s)
        g = m.geometrie
        self.assertEqual(sorted({k.split('.')[0] for k in g}), ['bois', 'canon'])
        self.assertEqual((str(g['canon.mat']), str(g['bois.mat'])), ('fusil_metal', 'fusil_crosse'))
        self.assertEqual(str(g['canon.os']), 'Reference')
        # repere de la scene Blender : (x, -z, y) du glTF ; UV retournes
        np.testing.assert_allclose(g['canon.p'][0], [[0, 0, 0], [0.1, 0, 0], [0.1, 0.5, 0]], atol=1e-6)
        np.testing.assert_allclose(g['canon.n'], np.tile([0, 0, 1], (2, 3, 1)), atol=1e-6)
        np.testing.assert_allclose(g['canon.uv'][0], [[0, 0], [1, 0], [1, 1]], atol=1e-6)
        self.assertIsNone(m.bouche)

    def test_transformations_et_miroir(self):
        s = Scene()
        parent = s.noeud('groupe', translation=[1, 2, 3], children=[])
        s.noeud('piece', parent, mesh=s.maillage(s.materiau('metal')), scale=[-2, 1, 1])
        g = self.importer(s).geometrie
        p = g['piece.p']
        np.testing.assert_allclose(sorted(p[..., 0].ravel())[:1], [1 - 0.2], atol=1e-6)     # x : 1 - 2 * 0.1
        # en miroir, l'ordre des coins est retourne : la face reste du cote de sa normale
        face = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        self.assertTrue(((face * g['piece.n'][:, 0]).sum(1) > 0).all())

    def test_os_par_nom_parent_et_propriete(self):
        s = Scene()
        mat = s.materiau('metal')
        s.noeud('levier@bolt.001', mesh=s.maillage(mat))
        groupe = s.noeud('culasse@bolt', children=[])
        s.noeud('tete', groupe, mesh=s.maillage(mat))
        s.noeud('detente', mesh=s.maillage(mat), extras={'os': 'trigger'})
        os_ = s.noeud('magazine', children=[])
        s.noeud('chargeur', os_, mesh=s.maillage(mat))
        s.g.skins.append(G.Skin(joints=[os_]))
        g = self.importer(s).geometrie
        self.assertEqual({k[:-3]: str(g[k]) for k in g if k.endswith('.os')},
                         {'levier': 'bolt', 'tete': 'bolt', 'detente': 'trigger', 'chargeur': 'magazine'})

    def test_peau_os_et_poids(self):
        s = Scene()
        a = s.noeud('bolt', children=[], translation=[0, 0, -1])
        b = s.noeud('neutral_bone', children=[])
        mesh = s.maillage(s.materiau('metal'), joints=[[0, 1, 0, 0], [0, 1, 0, 0], [1, 0, 0, 0], [0, 0, 0, 0]],
                          poids=[[1, 0, 0, 0], [0.75, 0.25, 0, 0], [1, 0, 0, 0], [0, 0, 0, 0]])
        ibm = np.tile(np.eye(4), (2, 1, 1))
        ibm[0, 2, 3] = 1                                                 # inverse de la pose du premier os
        s.g.skins.append(G.Skin(joints=[a, b], inverseBindMatrices=s.acc(ibm.transpose(0, 2, 1).reshape(2, 16))))
        s.noeud('ressort', mesh=mesh, skin=0, translation=[9, 9, 9])     # la place du noeud ne compte pas
        g = self.importer(s).geometrie
        self.assertEqual(g['ressort.os'].tolist(), ['Reference', 'bolt'])      # neutral_bone -> Reference
        np.testing.assert_allclose(g['ressort.p'][0, 1], [0.1, 0, 0], atol=1e-6)
        i, w = g['ressort.influences'], g['ressort.poids']
        self.assertEqual(i.shape, (2, 3, 2))
        np.testing.assert_allclose(w.sum(-1), 1)
        parts = [{str(g['ressort.os'][k]): round(float(v), 3) for k, v in zip(i[0, c], w[0, c]) if v > 0} for c in range(3)]
        self.assertEqual(parts, [{'bolt': 1.0}, {'bolt': 0.75, 'Reference': 0.25}, {'Reference': 1.0}])

    def test_bouche_et_avertissements(self):
        s = Scene()
        s.noeud('canon', mesh=s.maillage(s.materiau('metal'), uv=[[1, 1], [0, 1], [0, 0], [1, 0]]))
        s.noeud('muzzle', translation=[0, 0.05, -0.8])
        m = self.importer(s)
        np.testing.assert_allclose(m.bouche, (0.05, -0.8))
        texte = '\n'.join(m.rapport)
        self.assertIn('matiere metal : 4 sommets', texte)
        self.assertIn('UV en miroir', texte)
        self.assertNotIn('surprenante', texte)

    def test_refus(self):
        def refus(motif, **kw):
            s = Scene()
            mat = None if kw.pop('sans_materiau', False) else s.materiau('metal')
            s.noeud('piece', mesh=s.maillage(mat, **kw))
            with self.assertRaisesRegex(IG.EImport, motif):
                self.importer(s)
        refus('sans UV', uv=None)
        refus('sans normales', normales=None)
        refus('pas de materiau', sans_materiau=True)
        s = Scene()
        s.noeud('a', mesh=s.maillage(s.materiau('metal')))
        s.noeud('b', mesh=s.maillage(s.materiau('metal.001', couleur=(1, 0, 0))))
        with self.assertRaisesRegex(IG.EImport, 'deux materiaux differents'):
            self.importer(s)
        with self.assertRaisesRegex(IG.EImport, 'introuvable'):
            IG.importer(self.d / 'absent.glb', 'x')
        (self.d / 'casse.glb').write_bytes(b'pas un glb')
        with self.assertRaises(IG.EImport):
            IG.importer(self.d / 'casse.glb', 'x')

    def test_prefixe_different_des_materiaux(self):
        """Des materiaux "patriot_metal" avec le prefixe "mon_fusil" : la matiere reste "metal"."""
        self.assertEqual([IG._matiere(n, 'mon_fusil') for n in ('patriot_metal', 'x_Stock.001', 'metal', 'bois')],
                         ['metal', 'crosse', 'metal', 'bois'])

    def test_message_pour_l_interface(self):
        with self.assertRaises(IG.EImport) as e:
            IG._matiere(None, 'x')
        self.assertIn('matiere', str(e.exception))
        self.assertIn('no material', e.exception.english)


class Textures(Base):
    def test_couleurs_unies(self):
        s = Scene()
        s.noeud('canon', mesh=s.maillage(s.materiau('metal', couleur=(0.2158605, 0, 1), metal=1.0, rugosite=0.4)))
        t = self.importer(s).textures
        self.assertEqual(t[('metal', 'dif')][0, 0].tolist(), [128, 0, 255])        # facteur lineaire -> sRGB
        self.assertEqual(t[('metal', 'nrm')][0, 0].tolist(), [128, 128, 255])
        self.assertEqual(t[('metal', 'mpm')][0, 0].tolist(), [255, 102, 250, 255])
        self.assertEqual(int(t[('metal', 'rgb')].max()), 0)
        self.assertEqual(t[('metal', 'dif')].shape, (512, 512, 3))

    def test_images(self):
        s = Scene()
        orm = s.image((200, 100, 50), 1024)
        mat = s.materiau('metal', couleur=(1, 1, 1), metal=1.0, rugosite=1.0, mr=orm,
                         occlusion=G.OcclusionTextureInfo(index=orm.index),
                         normales=G.NormalMaterialTexture(index=s.image((100, 150, 250), 600).index))
        s.g.materials[mat].pbrMetallicRoughness.baseColorTexture = s.image((10, 20, 30), 700)
        s.noeud('canon', mesh=s.maillage(mat))
        t = self.importer(s).textures
        self.assertEqual(t[('metal', 'dif')].shape, (512, 512, 3))                 # 700 -> 512
        self.assertEqual(t[('metal', 'nrm')].shape, (512, 512, 3))
        self.assertEqual(t[('metal', 'mpm')].shape, (1024, 1024, 4))
        self.assertEqual(t[('metal', 'dif')][0, 0].tolist(), [10, 20, 30])
        self.assertEqual(t[('metal', 'nrm')][0, 0].tolist(), [100, 150, 250])
        self.assertEqual(t[('metal', 'mpm')][0, 0].tolist(), [200, 100, 148, 255])


class Fiche(Base):
    def fiche(self, **corps) -> AM.Fiche:
        s = Scene()
        s.noeud('canon', mesh=s.maillage(s.materiau('metal', couleur=(1, 1, 1))))
        s.noeud('bouche', translation=[0, 0.05, -0.8])
        s.ecrire(self.d / 'fusil.glb')
        (self.d / 'fusil.json').write_text(json.dumps({
            'arme': {'source': 'equipment_weapon_ba_rifle_243_01', 'nom': 'equipment_weapon_ba_rifle_243_x_01'},
            'corps': dict({'nom': 'fusil', 'prefixe': 'fusil'}, **corps), 'geometrie': 'fusil.glb',
            'textures': 'textures'}), encoding='utf-8')
        return AM.lire_fiche(self.d / 'fusil.json')

    def test_bouche_et_texture_remplacee(self):
        fiche = self.fiche()
        (self.d / 'textures').mkdir()
        Image.new('RGB', (512, 512), (0, 0, 255)).save(self.d / 'textures' / 'fusil_metal_rgb.png')
        dits = []
        corps, geo, textures = AM.charger_corps(fiche, dire=dits.append)
        self.assertEqual((corps.y_bouche, corps.z_bouche), (0.05, -0.8))
        self.assertIn('texture reprise du dossier de la fiche : fusil_metal_rgb.png', dits)
        chemins = sorted(c.rsplit('/', 1)[-1] for c in textures)
        self.assertEqual(len(chemins), 8)                                  # 4 textures, .ddsc et .hmddsc
        self.assertTrue(all(textures.values()))
        self.assertEqual(set(CO.textures_attendues(corps, geo)), {('metal', s) for s in ('dif', 'nrm', 'mpm', 'rgb')})
        # la meme fiche sans le masque : le fichier produit differe
        (self.d / 'textures' / 'fusil_metal_rgb.png').unlink()
        _c, _g, sans = AM.charger_corps(fiche, dire=dits.append)
        rgb = next(c for c in textures if c.endswith('_rgb.ddsc'))
        self.assertNotEqual(sans[rgb], textures[rgb])
        # deja converties : relues telles quelles
        for chemin, data in textures.items():
            (self.d / 'drop' / chemin).parent.mkdir(parents=True, exist_ok=True)
            (self.d / 'drop' / chemin).write_bytes(data)
        self.assertEqual(AM.charger_corps(fiche, self.d / 'drop', dire=dits.append)[2], textures)

    def test_la_fiche_passe_avant_le_modele(self):
        fiche = self.fiche(z_bouche=-0.7)
        (self.d / 'drop').mkdir()
        with self.assertRaisesRegex(CO.ECorps, 'texture introuvable'):
            AM.charger_corps(fiche, self.d / 'drop', dire=lambda t: None)
        textures = {}
        for m, s in (('metal', s) for s in ('dif', 'nrm', 'mpm', 'rgb')):
            for ext in ('.ddsc', '.hmddsc'):
                chemin = self.d / 'drop' / (fiche.corps.texture(m, s)[:-len('.ddsc')] + ext)
                chemin.parent.mkdir(parents=True, exist_ok=True)
                chemin.write_bytes(b'x')
        corps, _geo, textures = AM.charger_corps(fiche, self.d / 'drop', dire=lambda t: None)
        self.assertEqual((corps.y_bouche, corps.z_bouche), (0.05, -0.7))
        self.assertEqual(len(textures), 8)


class LigneDeCommande(Base):
    def test_ecrit_geometrie_et_textures(self):
        s = Scene()
        s.noeud('canon', mesh=s.maillage(s.materiau('metal')))
        s.ecrire(self.d / 'm.glb')
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie):
            IG.main([str(self.d / 'm.glb'), '--prefixe', 'fusil', '--sortie', str(self.d / 'out')])
        with np.load(self.d / 'out' / 'fusil_geo.npz') as z:
            self.assertEqual(str(z['canon.mat']), 'fusil_metal')
        self.assertEqual(sorted(p.name for p in (self.d / 'out' / 'textures').iterdir()),
                         ['fusil_metal_{}.png'.format(s) for s in ('dif', 'mpm', 'nrm', 'rgb')])
        self.assertIn('canon : 2 triangles', sortie.getvalue())
        with self.assertRaises(SystemExit):
            IG.main([str(self.d / 'rien.glb'), '--prefixe', 'fusil', '--sortie', str(self.d / 'out')])
        with self.assertRaises(SystemExit):
            IG.main([str(self.d / 'm.glb'), '--prefixe', 'fu sil', '--sortie', str(self.d / 'out')])


if __name__ == '__main__':
    unittest.main()
