"""
objets.py -- base commune aux outils d'objets du jeu (munitions, armes) : chemins et hashes des fichiers de
declaration, recherche d'un objet, lecture depuis le jeu ou la base (dropzone), ecriture des fichiers produits.

N'importe aucun outil de modding : les autres modules peuvent le prendre sans boucle d'imports.
"""
import sys
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402  (installe aussi le substitut de zugbruecke hors Windows)

import deca.ff_rtpc_write as W  # noqa: E402
from deca.ff_rtpc import Rtpc, RtpcNode, k_type_str  # noqa: E402

EQUIPMENT_DATA = 'settings/hp_settings/equipment_data.bin'
SPAWN_AMMO = 'settings/spawn_ammunition_defs.bin'
SPAWN_WEAPON = 'settings/spawn_weapon_defs.bin'   # meme structure : desc (nom de l'arme), tags, entity

H_NAME = W.name_hash('name')                    # 0xd31ab684
H_NOTE = W.name_hash('note')                    # 0x2314c9ea, libelle anglais
H_PRICE = 0x33df3b2f                            # prix (d'apres cotw-mod-builder)
H_COMPAT = W.name_hash('compatibilities')        # 0x77c2b3ba, liste des armes compatibles
H_EQUIPMENT_NAME = W.name_hash('equipment_name')  # 0x36642277, nom d'une arme dans la liste
H_WEAPONS = W.name_hash('weapons')              # 0xc04b7961, categorie des armes
H_SPAWN_NAME = 0xf71c2a21                       # nom de l'objet dans spawn_ammunition_defs
H_TAGS = W.name_hash('tags')                    # 0x54697e8f
H_ENTITY = W.name_hash('entity')                # 0x399ed0ed
H_DISPLAY_NAME = W.name_hash('display_name')    # 0x94142e13, cle de traduction du nom affiche
H_DISPLAY_DESC = W.name_hash('display_description')  # 0x041df969, cle de traduction de la description
H_DISPLAY_ICON = W.name_hash('display_icon')    # 0x31e9a4e0, chemin de l'icone (.ddsc), seul champ d'icone des munitions


class EClone(Exception):
    """Operation impossible : le message explique pourquoi."""


def item_matches(root: RtpcNode, name: str, name_prop: int) -> List[Tuple[RtpcNode, RtpcNode]]:
    """[(parent, noeud)] des objets ``name`` : hash du noeud = hash32(name) ET propriete ``name_prop`` egale a
    ``name``. La double condition evite de confondre avec un autre noeud de meme hash."""
    h = W.name_hash(name)
    target = name.encode('utf-8')
    found = []

    def walk(node):
        for child in node.child_table:
            if child.name_hash == h:
                p = W.node_get_prop(child, name_prop)
                if p is not None and p.type == k_type_str and bytes(p.data) == target:
                    found.append((node, child))
            walk(child)

    walk(root)
    return found


def find_item(root: RtpcNode, name: str, name_prop: int) -> Tuple[RtpcNode, RtpcNode]:
    """(parent, noeud) de l'unique objet ``name`` (voir item_matches)."""
    found = item_matches(root, name, name_prop)
    if not found:
        raise EClone('objet "{}" introuvable'.format(name))
    if len(found) > 1:
        raise EClone('objet "{}" trouve {} fois : cas non prevu'.format(name, len(found)))
    return found[0]


def entity_path_of(sp_tree: Rtpc, name: str) -> str:
    """Chemin virtuel (avec des '/') de l'entite d'un objet, d'apres spawn_ammunition_defs."""
    _, spawn = find_item(sp_tree.root_node, name, H_SPAWN_NAME)
    prop = W.node_get_prop(spawn, H_ENTITY)
    if prop is None or prop.type != k_type_str:
        raise EClone('{} : pas d\'entite dans spawn_ammunition_defs'.format(name))
    return bytes(prop.data).decode('utf-8').replace('\\', '/')


def load(vfs, base: Optional[Path], v_path: str) -> Tuple[bytes, str]:
    if base is not None:
        local = base / Path(v_path)
        if local.is_file():
            return local.read_bytes(), str(local)
    return _projet.read_by_path(vfs, v_path), 'jeu : ' + v_path


def entite_de(vfs, base: Optional[Path], name: str) -> Tuple[str, bytes, str]:
    """(chemin, octets, origine) de l'entite d'une munition du jeu, ou de la base (dropzone) si elle y est."""
    sp_bytes, _ = load(vfs, base, SPAWN_AMMO)
    path = entity_path_of(W.rtpc_from_bytes(sp_bytes), name)
    data, origin = load(vfs, base, path)
    return path, data, origin


def game_file_exists(vfs, v_path: str) -> bool:
    """Fichier present dans les archives du jeu, par son chemin ou par son hash (nom inconnu de DECA)."""
    from deca.hashes import hash32_func
    v_path = v_path.replace('\\', '/')
    nodes = list(_projet.nodes_by_path(vfs, v_path)) + list(vfs.nodes_where_match(v_hash=hash32_func(v_path.encode())))
    return any(n.offset is not None for n in nodes)


def ecrire_fichiers(fichiers: Sequence[Tuple[str, bytes]], racine: Path) -> List[str]:
    """Ecrit les fichiers sous ``racine`` (un dossier au format dropzone) ; renvoie les lignes du rapport."""
    lines = []
    for v_path, data in fichiers:
        target = racine / Path(v_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        lines.append('Ecrit : {} ({} octets)'.format(target, len(data)))
    return lines


def verifier_absents(chemins: Iterable[str], racine: Path) -> None:
    """Refuse d'ecraser : leve FileExistsError si un des fichiers a ecrire sous ``racine`` existe deja. A appeler
    avant d'ecrire le premier."""
    for chemin in chemins:
        if (racine / Path(chemin)).exists():
            raise FileExistsError('fichier deja present (option --ecraser) : {}'.format(racine / Path(chemin)))
