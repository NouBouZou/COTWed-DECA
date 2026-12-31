"""
son_arme.py -- donne a une arme clonee le son de tir d'une autre arme du jeu.

Un son est un evenement FMOD, designe par son GUID (16 octets). Celui du tir est ecrit a trois endroits de l'entite :
  * .epe, effet "Fire" (propriete Sound) ;
  * .epe, table des sons de l'arme (propriete fmod_event) ; quelques armes n'y ont pas leur tir ;
  * .fmod_guids, liste des evenements que l'arme utilise.
Le texte (name) qui accompagne fmod_event n'est qu'une etiquette, parfois perimee (celle de la Ranger .243 parle d'une
.300) : on ne s'y fie pas, et on n'y touche pas.

Valide en jeu le 2026-12-23 (la Patriot .243 avec le tir de la .470, puis celui de la .30-06). Tous les sons de tir du
jeu sont dans la banque weapons : aucune banque n'est a ajouter. Un son entierement neuf demanderait d'ecrire une banque
FMOD, ce que DECA ne sait pas faire.
"""
import sys
import uuid
from pathlib import Path
from typing import List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import sarc as S  # noqa: E402
import deca.ff_rtpc_write as W  # noqa: E402
from deca.ff_rtpc import k_type_array_u8, k_type_str  # noqa: E402
from objets import EClone  # noqa: E402

H_NAME = W.name_hash('name')
H_SOUND = W.name_hash('Sound')
TAILLE = 16                      # octets d'un GUID
ENTETE = 8                       # .fmod_guids : en-tete, puis les GUID a la suite


def _guid(prop) -> Optional[bytes]:
    if prop is None or prop.type != k_type_array_u8 or len(prop.data) != TAILLE:
        return None
    return bytes(prop.data)


def _noeuds(noeud):
    yield noeud
    for c in noeud.child_table:
        yield from _noeuds(c)


def epe_de(entrees: List[S.Entry]) -> S.Entry:
    """L'unique .epe (RTPC) d'une entite."""
    epe = [e for e in entrees if not e.is_link and e.path.endswith('.epe') and e.data[:4] == W.RTPC_MAGIC]
    if len(epe) != 1:
        raise EClone('entity: {} RTPC .epe entries, 1 expected'.format(len(epe)))
    return epe[0]


def _tir(arbre, quoi: str) -> bytes:
    trouves = set()
    for n in _noeuds(arbre.root_node):
        nom = W.node_get_prop(n, H_NAME)
        if nom is not None and nom.type == k_type_str and bytes(nom.data) == b'Fire':
            guid = _guid(W.node_get_prop(n, H_SOUND))
            if guid is not None and any(guid):
                trouves.add(guid)
    if len(trouves) != 1:
        raise EClone('{}: {} shot sound(s) in the Fire effect, 1 expected'.format(quoi, len(trouves)))
    return trouves.pop()


def son_de_tir(ee: bytes, quoi: str = 'entity') -> bytes:
    """GUID (16 octets, ordre du fichier) du son de tir d'une entite d'arme."""
    return _tir(W.rtpc_from_bytes(epe_de(S.parse(ee).entries).data), quoi)


def changer(ee: bytes, nouveau: bytes) -> Tuple[bytes, List[str]]:
    """Entite dont le son de tir est ``nouveau``. Rien d'autre ne change, ni la taille des fichiers.
    Renvoie (octets, rapport)."""
    sarc = S.parse(ee)
    epe = epe_de(sarc.entries)
    arbre = W.rtpc_from_bytes(epe.data)
    ancien = _tir(arbre, epe.path)
    if ancien == nouveau:
        raise EClone('the weapon already has this shot sound')
    listes = [e for e in sarc.entries if not e.is_link and e.path.endswith('.fmod_guids')]
    if len(listes) != 1 or len(listes[0].data) < ENTETE or (len(listes[0].data) - ENTETE) % TAILLE:
        raise EClone('entity: .fmod_guids list missing or of unknown form')
    n = 0
    for noeud in _noeuds(arbre.root_node):
        for p in noeud.prop_table:
            if _guid(p) == ancien:
                p.data = list(nouveau)
                n += 1
    octets_epe = W.rtpc_to_binary(arbre)
    liste = listes[0].data
    guids = [liste[i:i + TAILLE] for i in range(ENTETE, len(liste), TAILLE)]
    if guids.count(ancien) != 1:
        raise EClone('{}: the shot sound appears {} times in it, 1 expected'.format(listes[0].path, guids.count(ancien)))
    if nouveau not in guids:                       # deja liste : rien a ajouter, l'ancien ne gene pas
        guids[guids.index(ancien)] = nouveau
    octets_liste = liste[:ENTETE] + b''.join(guids)
    if len(octets_epe) != len(epe.data):
        raise EClone('check: the size of the .epe changed')
    neuves = {epe.path: octets_epe, listes[0].path: octets_liste}
    entrees = [S.Entry(e.path, neuves.get(e.path, e.data), e.length) for e in sarc.entries]
    out = S.reecrire(sarc.version, entrees, EClone)
    if son_de_tir(out) != nouveau:
        raise EClone('check: the shot sound read back is not the one asked for')
    return out, ['  shot sound: {} -> {} ({} places of the .epe)'.format(
        uuid.UUID(bytes_le=ancien), uuid.UUID(bytes_le=nouveau), n)]
