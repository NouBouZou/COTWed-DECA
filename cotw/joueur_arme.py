"""
joueur_arme.py -- les gestes du joueur propres a une arme maison : la main fait autre chose que sur l'arme copiee.

Une arme choisit les gestes du joueur par un nom (animation_modifier de son .epe, voir animations_arme.py). Tout ce qui
existe pour celui de la source est copie sous un nom neuf, puis les copies sont retouchees. La source garde les siens.
Trois tables :
  * FP et TP (animations_arme.py) : gestes en vue subjective, et vus par les autres joueurs ;
  * MAINS : position des doigts a l'arret, dans l'archive du joueur (JOUEUR, 118 Mo).
L'archive contient aussi les automates : si l'un d'eux ecrit le nom de l'arme, il apprend le nouveau (automate_arme.py).
Les animations du joueur (.ban) sont toutes dans cette archive : un geste neuf y est ajoute, a cote de celui qu'il remplace.
L'archive n'est refaite que s'il le faut. Le jeu la lit par morceaux de 28 Mo dans le dropzone (voir sarc.py).

Gestes neufs : sous le nom de l'animation du jeu qu'ils remplacent, en pistes ou en .ban (voir gestes_arme.py ; pas d'os
neufs, le squelette du joueur ne change pas).

Retouches : liste de regles, essayees dans l'ordre sur chaque animation copiee. Choix (toutes les conditions presentes
doivent etre vraies ; * et ? comme dans un nom de fichier) :
    "table"      "premiere" (FP), "troisieme" (TP) ou "mains" ; defaut : les trois
    "gestes"     noms d'animations (.ban) du joueur, ex. ["elmer_w029_fp_*_to_reload"]
    "ids"        noms des gestes dans la table, ex. ["*RELOAD_MAGAZINE*_INTO"]
    "envoie"     ordre que le geste envoie deja a l'arme, ex. "UB_ACT_RELOAD_CYCLE*"
Effets :
    "vitesse"    multiplie la vitesse du geste
    "messages"   {argument d'un message, ex. "fp_weapon_to_aim": secondes} : deplace ce message dans le temps
    "ordre"      [nom, couche, secondes] : envoie cet ordre a l'arme, si le geste ne l'envoie pas deja a cette couche

Valide en jeu le 2026-12-24 : la main arme le chien de la Browning BLR .308 avant de prendre la premiere cartouche.

Deux armes maison qui ont leurs gestes ou leur cadence ecrivent les memes fichiers : fabriquer la deuxieme avec --base sur
le dropzone de la premiere.
"""
import fnmatch
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Mapping, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import animations_arme as AA  # noqa: E402
import gestes_arme as GA  # noqa: E402
import sarc as S  # noqa: E402
import son_arme as SON  # noqa: E402
import squelette_ecriture as SE  # noqa: E402
import deca.ff_rtpc_write as W  # noqa: E402
from objets import EClone  # noqa: E402

JOUEUR = AA.JOUEUR
SQUELETTE = 'animations/skeletons/hp_characters/elmer.bsk'
TABLES = {'premiere': AA.FP, 'troisieme': AA.TP, 'mains': AA.MAINS}
ORDRE = b'weapon_msg_do_act'                      # message qui transmet un ordre a l'arme
H_MESSAGES = W.name_hash('track_messages')
H_TEMPS, H_MESSAGE, H_ARG1, H_ARG2 = 0x420ff89e, 0xc769e43b, 0xf19016d5, 0x27e5dbbf      # champs d'un message
CHOIX, EFFETS = ('table', 'gestes', 'ids', 'envoie'), ('vitesse', 'messages', 'ordre')


@dataclass
class GestesJoueur:
    pistes: Mapping = field(default_factory=dict)
    fichiers: Dict[str, bytes] = field(default_factory=dict)
    retouches: List[dict] = field(default_factory=list)


def _nombre(v, haut: float) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= haut


def valider(gestes: GestesJoueur) -> None:
    for i, r in enumerate(gestes.retouches):
        quoi = 'player, rule {}: '.format(i + 1)
        if not isinstance(r, dict) or set(r) - set(CHOIX + EFFETS):
            raise EClone(quoi + 'fields {} expected'.format(', '.join(CHOIX + EFFETS)))
        if not set(r) & set(EFFETS):
            raise EClone(quoi + 'no effect ({})'.format(', '.join(EFFETS)))
        if r.get('table', 'mains') not in TABLES:
            raise EClone(quoi + 'unknown table "{}" ({})'.format(r['table'], ', '.join(TABLES)))
        for k in ('gestes', 'ids'):
            if k in r and (not isinstance(r[k], list) or not all(isinstance(x, str) for x in r[k])):
                raise EClone(quoi + '"{}": list of names expected'.format(k))
        if 'vitesse' in r:
            AA.valider_facteur(r['vitesse'])
        if not all(_nombre(v, 60) for v in r.get('messages', {}).values()):
            raise EClone(quoi + '"messages": {argument: seconds} expected')
        o = r.get('ordre')
        if o is not None and not (isinstance(o, list) and len(o) == 3 and isinstance(o[0], str) and isinstance(o[1], int)
                                  and _nombre(o[2], 60)):
            raise EClone(quoi + '"ordre": [name, layer, seconds] expected')


def _octets(noeud, prop: int) -> Optional[bytes]:
    v = getattr(W.node_get_prop(noeud, prop), 'data', None)
    return bytes(v) if isinstance(v, (bytes, bytearray)) else None


class Retoucheur:
    """Ce que animations_arme.copier appelle sur chaque animation copiee d'une table (cle de TABLES)."""

    def __init__(self, table: str, chemins: Dict[str, str], retouches: List[dict], facteur: float = 1.0):
        self.chemins, self.facteur = chemins, facteur
        self.regles = [(i, r) for i, r in enumerate(retouches) if r.get('table', table) == table]
        self.renommes = {a: 0 for a in chemins}
        self.faits = {i: 0 for i, _ in self.regles}
        self.rearmements = 0
        self._noms_messages: Optional[List[int]] = None

    def __call__(self, base: str, animation, table) -> None:
        tous = list(AA.noeuds(animation))
        geste = next((AA.texte(n, GA.H_CHEMIN) for n in tous if W.node_get_prop(n, GA.H_CHEMIN) is not None), None)
        geste = geste.rsplit('/', 1)[-1].rsplit('.', 1)[0] if geste else ''
        for a, n in GA.renommer(tous, self.chemins).items():
            self.renommes[a] += n
        if AA.REARMEMENT in base:
            self.rearmements += 1
            if self.facteur != 1.0:
                W.node_get_prop(animation, AA.H_VITESSE).data *= self.facteur
        for i, r in self.regles:
            if self._choisie(r, base, geste, animation):
                self.faits[i] += self._appliquer(r, base, animation, table)

    @staticmethod
    def _ordres(animation) -> List[Tuple[str, object]]:
        messages = W.node_get_child(animation, H_MESSAGES)
        return [((_octets(n, H_ARG1) or b'').decode('utf-8', 'replace'), W.node_get_prop(n, H_ARG2).data)
                for n in (messages.child_table if messages is not None else []) if _octets(n, H_MESSAGE) == ORDRE]

    def _choisie(self, r: dict, base: str, geste: str, animation) -> bool:
        parmi = lambda nom, motifs: any(fnmatch.fnmatchcase(nom, m) for m in motifs)
        return (('gestes' not in r or parmi(geste, r['gestes'])) and ('ids' not in r or parmi(base, r['ids']))
                and ('envoie' not in r or any(parmi(o, [r['envoie']]) for o, _ in self._ordres(animation))))

    def _appliquer(self, r: dict, base: str, animation, table) -> int:
        """Nombre d'effets poses (0 si l'ordre demande est deja envoye et que la regle ne fait rien d'autre)."""
        n = 0
        if 'vitesse' in r and W.node_get_prop(animation, AA.H_VITESSE) is not None:
            W.node_get_prop(animation, AA.H_VITESSE).data *= r['vitesse']
            n += 1
        messages = W.node_get_child(animation, H_MESSAGES)
        for m in (messages.child_table if messages is not None and 'messages' in r else []):
            quand = r['messages'].get((_octets(m, H_ARG2) or b'').decode('utf-8', 'replace'))
            if quand is not None:
                W.node_get_prop(m, H_TEMPS).data = float(quand)
                n += 1
        if 'ordre' in r and (r['ordre'][0], r['ordre'][1]) not in self._ordres(animation):
            self._envoyer(r['ordre'], base, messages, table)
            n += 1
        return n

    def _envoyer(self, ordre, base: str, messages, table) -> None:
        """Ajoute un message, copie d'un ordre que le geste envoie deja : meme destinataire."""
        modele = next((m for m in (messages.child_table if messages is not None else [])
                       if _octets(m, H_MESSAGE) == ORDRE), None)
        if modele is None:
            raise EClone('player: the animation {} sends no order to the weapon, nothing to copy for "{}"'.format(
                base, ordre[0]))
        neuf = W.clone_node(modele)
        for prop, v in ((H_ARG1, ordre[0].encode('utf-8')), (H_ARG2, ordre[1]), (H_TEMPS, float(ordre[2]))):
            W.node_get_prop(neuf, prop).data = v
        pris = {m.name_hash for m in messages.child_table}
        libres = [x for x in self._messages_du_jeu(table) if x not in pris]
        if not libres:
            raise EClone('player: the animation {} already has as many messages as the game allows'.format(base))
        neuf.name_hash = libres[0]
        AA.ranger(messages, list(messages.child_table) + [neuf])

    def _messages_du_jeu(self, table) -> List[int]:
        """Hash des noms que le jeu donne aux messages d'un geste : ceux du geste qui en a le plus."""
        if self._noms_messages is None:
            listes = [W.node_get_child(n, H_MESSAGES) for n in table.child_table]
            self._noms_messages = max(([m.name_hash for m in l.child_table] for l in listes if l is not None),
                                      key=len, default=[])
        return self._noms_messages


def archive(octets: bytes, ancien: str, nouveau: str, corps: str, gestes: GestesJoueur
            ) -> Tuple[Optional[bytes], Dict[str, str], Retoucheur, int, int]:
    """Archive du joueur avec les gestes neufs, la table des doigts et les automates completes. Renvoie (octets, ou None
    si rien n'y change ; {chemin du geste remplace: chemin du neuf} ; retoucheur de la table des doigts ; positions
    copiees ; transitions d'automate ajoutees)."""
    sarc = S.parse(octets)
    noms_os = SE.noms_os(AA.entree(sarc.entries, SQUELETTE).data)
    if GA.os_neufs(gestes.pistes):
        raise EClone('player: no new bones, the player skeleton is shared by all weapons')
    copies = GA.nouvelles(sarc.entries, noms_os, gestes.pistes, gestes.fichiers, corps)
    chemins = {a: n for a, (n, _d) in copies.items()}
    retoucheur = Retoucheur('mains', chemins, gestes.retouches)
    completees, positions, transitions = AA.completer_archive(sarc.entries, ancien, nouveau, retoucheur)
    if not copies and not positions and not transitions:
        return None, chemins, retoucheur, 0, 0
    entrees = []
    for e in completees:
        entrees.append(e)
        if e.path in copies:
            entrees.append(S.Entry(copies[e.path][0], copies[e.path][1], len(copies[e.path][1])))
    return S.reecrire(sarc.version, entrees, EClone), chemins, retoucheur, positions, transitions


def regler(ee: bytes, source: str, nom: str, corps: str, gestes: GestesJoueur, facteur: Optional[float],
           lire: Callable[[str], Tuple[bytes, str]], modificateur: Optional[str] = None
           ) -> Tuple[bytes, Dict[str, bytes], List[str]]:
    """Gestes du joueur propres a l'arme clonee ``nom``, et sa cadence si ``facteur`` est donne (animations_arme.py).
    ``lire(chemin)`` -> (octets, origine) d'un fichier du jeu. Renvoie (entite, {chemin: octets} des tables et, si elle
    change, de l'archive du joueur ; rapport)."""
    valider(gestes)
    if facteur is None:
        ancien, couche, _ = AA.reperes(W.rtpc_from_bytes(SON.epe_de(S.parse(ee).entries).data))
    else:
        AA.valider_facteur(facteur)
        ancien, couche = AA.verifier_rearmement(ee)
    modificateur, neuve = AA.noms_propres(source, nom, couche, modificateur)
    rapport = ['', 'Player animations of this weapon: {} -> {}'.format(ancien, modificateur)]
    if facteur is None:
        s = S.parse(ee)
        ee = S.reecrire(s.version, AA.rebaptiser(s.entries, {ancien: modificateur}), EClone)
    else:
        ee, lignes = AA.arme(ee, modificateur, neuve, facteur)
        rapport += ['  rate of fire: {:g} times the cycling speed of {}'.format(facteur, source)] + lignes
    octets, origine = lire(JOUEUR)
    neuf, chemins, retoucheur, positions, transitions = archive(octets, ancien, modificateur, corps, gestes)
    fichiers: Dict[str, bytes] = {}
    if neuf is not None:
        rapport += ['Origin: ' + origine, '  {} finger position(s) copied, {} new animation(s), {} automaton '
                                            'transition(s) added'.format(positions, len(chemins), transitions)]
        rapport += ['  {} -> {}'.format(a, n) for a, n in chemins.items()]
    if AA.suit_le_premier_geste(octets, ancien):
        rapport.append('  first take-out: the game keeps one "already taken out" memory for this weapon and {}; the '
                       'first take-out gesture may play for only one of the two'.format(source))
    reseau, lignes = AA.completer_reseau(ancien, modificateur, lire)
    fichiers.update(reseau)
    rapport += lignes
    retoucheurs = [retoucheur]
    for cle in ('premiere', 'troisieme'):
        octets, origine = lire(TABLES[cle])
        r = Retoucheur(cle, chemins, gestes.retouches, 1.0 if facteur is None else facteur)
        fichiers[TABLES[cle]], neuves = AA.copier(octets, ancien, modificateur, r)
        if not neuves or facteur is not None and not r.rearmements:
            raise EClone('player table: no {}animation for "{}"'.format('cycling ' if neuves else '', ancien))
        retoucheurs.append(r)
        rapport += ['Origin: ' + origine, '  {} animations added; read back, identical to the original without '
                                            'them'.format(
            neuves)]
    if neuf is not None:
        fichiers[JOUEUR] = neuf
    jamais = [a for a in chemins if not sum(r.renommes[a] for r in retoucheurs)]
    if jamais:
        raise EClone('player: no animation of the copied weapon plays {}'.format(', '.join(jamais)))
    for i, regle in enumerate(gestes.retouches):
        n = sum(r.faits.get(i, 0) for r in retoucheurs)
        if not n:
            raise EClone('player: rule {} changes nothing ({})'.format(i + 1, regle))
        rapport.append('  rule {}: {} effect(s)'.format(i + 1, n))
    return ee, fichiers, rapport
