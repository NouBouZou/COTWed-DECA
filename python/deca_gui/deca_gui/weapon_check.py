"""
What a custom weapon needs before it can be built, checked in a few seconds and explained in plain English (Weapon
Workshop, "Check the model" and Build): the model file, its materials and bones against the source weapon, its size and
its textures. The build scripts check the same things, but late and in French. The COTW modules are passed in.
"""
import os
from pathlib import Path

import numpy as np

GLTF = ('.glb', '.gltf')
SLOTS = ('dif', 'nrm', 'mpm', 'rgb')
MAX_VERTICES = 65535
BASE_BONE = 'Reference'                       # root bone of every weapon: what does not move on its own


class Report:
    def __init__(self):
        self.errors, self.warnings, self.details = [], [], []

    def text(self) -> str:
        lines = []
        if self.errors:
            lines.append('{} problem(s) would stop the build:'.format(len(self.errors)))
            lines += ['  {}. {}'.format(i, e) for i, e in enumerate(self.errors, 1)]
        else:
            lines.append('No problem found.')
        if self.warnings:
            lines += ['', 'Warnings (the build works, but check them):'] + ['  - ' + w for w in self.warnings]
        if self.details:
            lines += ['', 'Model:'] + ['  ' + d for d in self.details]
        return '\n'.join(lines)


def read_base(projet, co, vfs, entity: str):
    """(body of the source weapon, None), (None, why it cannot be used) or (None, None) when it cannot be read."""
    try:
        return co.base_de(co.S.parse(projet.read_by_path(vfs, entity)).entries), None
    except co.ECorps as e:
        return None, str(e)
    except (SystemExit, Exception):
        return None, None


def _names(values) -> str:
    return ', '.join('"{}"'.format(v) for v in values)


def _parts(values) -> str:
    values = list(values)
    return ', '.join(values[:6]) + (' and {} more'.format(len(values) - 6) if len(values) > 6 else '')


def check(raw: dict, folder: str, co, ig, ga, base=None, base_error=None, converted: bool = False) -> Report:
    """``raw``: the weapon sheet, ``folder``: its folder. ``base``: corps_arme.Base of the source weapon, if known;
    ``converted``: the mod gives textures already converted."""
    out = Report()
    body = raw.get('corps') or {}
    prefix = str(body.get('prefixe', ''))
    name = raw.get('geometrie', '')
    path = Path(name) if os.path.isabs(name) else Path(folder) / name
    if base_error:
        out.errors.append('The source weapon cannot take a custom model: choose another one. ({})'.format(base_error))
    if not name or not path.is_file():
        out.errors.append('3D model not found: {}'.format(name or '(none)'))
        return out
    gltf = path.suffix.lower() in GLTF
    muzzle = body.get('z_bouche') is not None
    try:
        if gltf:
            model = ig.importer(path, prefix)
            geo, muzzle = model.geometrie, muzzle or model.bouche is not None
        else:
            with np.load(path) as f:
                geo = {k: f[k] for k in f.files}
    except ig.EImport as e:
        out.errors.append(e.english)
        return out
    except (OSError, ValueError) as e:
        out.errors.append('{} cannot be read as a weapon geometry: {}'.format(path.name, e))
        return out

    pieces = [k[:-2] for k in geo if k.endswith('.p')]
    broken = [p for p in pieces if any(p + k not in geo for k in ('.mat', '.n', '.uv', '.os'))]
    if not pieces or broken:
        out.errors.append('{} is not a weapon geometry (parts without material, normals, UV or bone). Use the .glb '
                          'file exported from Blender.'.format(path.name))
        return out

    start = prefix + '_'
    materials = {p: str(geo[p + '.mat']) for p in pieces}
    wrong = sorted({m for m in materials.values() if not m.startswith(start)})
    if wrong:
        other = {m.rsplit('_', 1)[0] for m in wrong if '_' in m}
        hint = ': set "Texture prefix" to "{}"'.format(other.pop()) if len(other) == 1 else ''
        out.errors.append('The materials of {} are named {}, which does not match the texture prefix "{}"{}.'.format(
            path.name, _names(wrong), prefix, hint))
        return out
    if base is None and not base_error:
        out.warnings.append('The source weapon could not be read: materials and bones were not compared with it.')
    materials = {p: m[len(start):] for p, m in materials.items()}
    bones = {p: [str(x) for x in np.atleast_1d(geo[p + '.os'])] for p in pieces}

    _check_materials(out, materials, body, base)
    if base is not None:
        _check_bones(out, raw, folder, bones, base, ga)

    vertices = {}
    for matter in sorted(set(materials.values())):
        corners = [np.concatenate([np.rint(geo[p + '.p'] * 1e6), np.rint(geo[p + '.n'] * 200),
                                   np.rint(geo[p + '.uv'] * 1e5)], 2).reshape(-1, 8)
                   for p in pieces if materials[p] == matter]
        vertices[matter] = len(np.unique(np.concatenate(corners).astype(np.int64), axis=0))
        if vertices[matter] > MAX_VERTICES:
            out.errors.append('Material "{}" has {} vertices, the game takes {} at most: simplify the mesh (Decimate) or '
                              'reduce the number of UV seams and sharp edges.'.format(matter, vertices[matter], MAX_VERTICES))

    points = np.concatenate([np.asarray(geo[p + '.p'], dtype=np.float64).reshape(-1, 3) for p in pieces])
    width, length, height = points.max(0) - points.min(0)          # scene axes: X right, Y barrel, Z up
    if not 0.15 <= length <= 1.8 or height > 0.45 or width > 0.3:
        out.warnings.append('The model is {:.2f} m long, {:.2f} m high and {:.2f} m wide, which is surprising for a '
                            'weapon. Check that Blender works in meters, that the barrel points to +Y, and that no other '
                            'object is left in the file (Blender\'s default Cube, a floor...).'.format(length, height, width))
    triangles = sum(len(geo[p + '.p']) for p in pieces)
    mirrored = 0
    for p in pieces:
        a, b = (geo[p + '.uv'][:, k] - geo[p + '.uv'][:, 0] for k in (1, 2))
        mirrored += int((a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0] < -1e-12).sum())
    if mirrored > triangles // 100:
        out.warnings.append('{} triangles have mirrored UVs: their relief (normal map) may look wrong in game.'.format(
            mirrored))
    if not muzzle:
        out.warnings.append('No muzzle position (no empty object named "muzzle", no "Muzzle z"): the muzzle of the '
                            'source weapon is kept, so the flash may not be at the end of your barrel.')

    _check_textures(out, raw, folder, prefix, sorted(set(materials.values())), gltf, converted)

    out.details.append('{} part(s), {} triangles; {:.2f} m long, {:.2f} m high, {:.2f} m wide'.format(
        len(pieces), triangles, length, height, width))
    out.details += ['material "{}": {} vertices'.format(m, n) for m, n in vertices.items()]
    out.details += ['{}: material {}, bone {}'.format(p, materials[p], ', '.join(bones[p])) for p in pieces]
    if base is not None:
        out.details.append('bones of the source weapon: {}'.format(', '.join(base.os)))
    return out


def _check_materials(out: Report, materials: dict, body: dict, base):
    """The model must use as many materials as the source weapon, with the names it expects."""
    used = {}
    for part, matter in materials.items():
        used.setdefault(matter, []).append(part)
    wanted, single = None, False
    if base is not None:
        names = [n for n, _textures in base.materiaux]
        stock = ['stock' in n.lower() for n in names]
        if body.get('matieres'):
            wanted = list(body['matieres'])
        elif len(names) == 1:
            single = True
        elif len(names) == 2 and sum(stock) == 1:
            wanted = ['metal', 'crosse']
    if single and len(used) > 1:
        out.errors.append('The source weapon takes one material only, the model has {}: {}. Give every part the same '
                          'material and delete the objects that are not part of the weapon.'.format(
                              len(used), '; '.join('"{}" on {}'.format(m, _parts(p)) for m, p in sorted(used.items()))))
    if wanted is None:
        return
    for matter in sorted(set(used) - set(wanted)):
        out.errors.append('Material "{}" (on {}) is not one of the source weapon, which takes {}. Delete these objects in '
                          'Blender if they are not part of the weapon (default Cube...), start their name with "_" to '
                          'have them ignored, or give them one of these materials.'.format(
                              matter, _parts(used[matter]), _names(wanted)))
    for matter in sorted(set(wanted) - set(used)):
        out.errors.append('No part uses the material "{}": the source weapon needs {}.'.format(matter, _names(wanted)))


def _check_bones(out: Report, raw: dict, folder: str, bones: dict, base, ga):
    known = set(base.os)
    tracks = (raw.get('animations') or {}).get('pistes')
    if tracks:                                                      # bones the sheet's animations add
        try:
            with np.load(tracks if os.path.isabs(tracks) else os.path.join(folder, tracks)) as f:
                known |= {o.nom for o in ga.os_neufs({k: f[k] for k in f.files})}
        except Exception:
            return                                                  # reported by the build
    unknown = {}
    for part, names in bones.items():
        for bone in names:
            if bone not in known:
                unknown.setdefault(bone, []).append(part)
    for bone, parts in sorted(unknown.items()):
        out.errors.append('Bone "{}" (on {}) does not exist on the source weapon. Its bones: {}.'.format(
            bone, _parts(parts), ', '.join(base.os)))
    if not unknown and all(names == [BASE_BONE] for names in bones.values()):
        out.warnings.append('Every part follows the whole weapon: bolt, trigger and magazine will not move. To move a '
                            'part, end its name with "@" and a bone of the source ("bolt_handle@bolt").')


def _check_textures(out: Report, raw: dict, folder: str, prefix: str, matters: list, gltf: bool, converted: bool):
    textures = raw.get('textures')
    where = None
    if textures:
        where = Path(textures) if os.path.isabs(textures) else Path(folder) / textures
    if converted:
        return
    if gltf:
        if where is not None and not where.is_dir():
            out.warnings.append('Textures folder not found, only the images of the model are used: {}'.format(textures))
        return
    if where is None or not where.is_dir():
        out.errors.append('A .npz geometry needs a folder of textures (PNG): {}'.format(
            'not found: {}'.format(textures) if textures else 'none given'))
        return
    from PIL import Image
    missing, sizes = [], []
    for matter in matters:
        for slot in SLOTS:
            image = where / '{}_{}_{}.png'.format(prefix, matter, slot)
            if not image.is_file():
                missing.append(image.name)
                continue
            try:
                with Image.open(image) as im:
                    size = im.size
            except OSError:
                missing.append(image.name + ' (unreadable)')
                continue
            if any(n & (n - 1) for n in size):
                sizes.append('{} ({} x {})'.format(image.name, *size))
    if missing:
        out.errors.append('Missing texture images in {}: {}'.format(textures, ', '.join(missing)))
    if sizes:
        out.errors.append('Texture sizes must be powers of 2 (1024, 2048, 4096): {}'.format(', '.join(sizes)))


def suggest_npz_settings(path: str):
    """(texture prefix or None, textures folder or None) for a new sheet on a .npz geometry."""
    prefix = textures = None
    try:
        with np.load(path) as f:
            names = {str(f[k]) for k in f.files if k.endswith('.mat')}
        starts = {n.rsplit('_', 1)[0] for n in names if '_' in n}
        if len(starts) == 1:
            prefix = starts.pop()
    except (OSError, ValueError):
        pass
    beside = Path(path).parent / 'textures'
    if beside.is_dir():
        textures = str(beside)
    return prefix, textures
