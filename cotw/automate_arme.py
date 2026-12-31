"""
automate_arme.py -- fait connaitre aux automates du joueur (.afsmb) le nom d'animations neuf d'une arme clonee.

Un automate du joueur ecrit le nom d'animations (animation_modifier) de quelques armes dans une condition : le .308 et le
7 mm se rechargent par le haut parce que l'arme est MOD_WEAPON_BA_TOPLOADED. Une copie sous un nom neuf (voir
animations_arme.py) ne remplirait plus cette condition et perdrait ses gestes. On ajoute la meme condition pour le nouveau
nom et, juste apres chaque transition qui demande l'ancien, la meme transition qui demande le nouveau. L'arme copiee et
les autres ne voient aucune difference.

Format lu dans les fichiers du jeu (noeud StateMachine, enfant unique de la racine) :
  * listes enfants : au rang 2 les transitions, au rang 3 les conditions, au rang 4 les etats, chacune rangee par
    name_hash ; les tableaux les designent par leur rang ;
  * 42a539b5 (u16, octet fort en tete) : des conditions a la suite. Une transition en prend une tranche :
    ec7e8e68 = [debut, nombre, attendu], un bit de "attendu" par condition, toutes exigees ;
  * 4c2b5478 et 6f151ddc (u16) : deux valeurs par transition ;
  * a3b244fc (u16) : les transitions de chaque etat, dans l'ordre ou le jeu les essaie. Un etat en prend la tranche
    133a0d9f = [debut, nombre] ; d6a235dd, s'il existe, est celle des transitions communes a tous les etats ;
  * 8943ee06 : type de chaque condition ; 32afa704 : (type, nombre de conditions de ce type).

Les semi-automatiques ont en plus une memoire « deja sortie » au nom de leurs animations (MOD_EQUIPPED_FIRSTTIME). Elle
est ecrite par les etats de premiere sortie, que la copie emprunte : on n'y touche pas, la copie la partage avec l'arme
copiee.
"""
import bisect
import struct
from typing import List, Optional, Tuple

import deca.ff_rtpc_write as W
from objets import EClone

H_REFS = 0x42a539b5
H_PAR_TRANSITION = (0x4c2b5478, 0x6f151ddc)
H_LISTES = 0xa3b244fc
H_COMMUNES = 0xd6a235dd
H_TYPES, H_COMPTES = 0x8943ee06, 0x32afa704
H_CONDITIONS_DE = 0xec7e8e68
H_TRANCHE = 0x133a0d9f
H_NOM = 0x3a4ca003
H_MODIFICATEUR = 0x9ff8c74a
H_CLE = 0x786ebfaa          # nom que suit une condition « cette cle existe »
PREFIXE_CONDITION = 'C_IS_MODIFIER_COTWED_'


def _prop(noeud, prop: int):
    p = W.node_get_prop(noeud, prop)
    if p is None:
        raise EClone('player automaton: property {:08x} missing'.format(prop))
    return p


def _ranger(noeud, enfants: list) -> None:
    noeud.child_table = enfants
    noeud.child_map = {n.name_hash: n for n in enfants}
    noeud.child_count = len(enfants)


class _Automate:
    """Les tableaux d'un automate en listes, le temps de le changer."""

    def __init__(self, octets: bytes):
        self.arbre = W.rtpc_from_bytes(octets)
        racine = self.arbre.root_node.child_table
        if len(racine) != 1 or len(racine[0].child_table) != 6:
            raise EClone('player automaton: unexpected structure')
        self.machine = racine[0]
        _, _, self._transitions, self._conditions, etats, _ = self.machine.child_table
        self.transitions = list(self._transitions.child_table)
        self.conditions = list(self._conditions.child_table)
        for liste in (self.transitions, self.conditions):
            if any(a.name_hash >= b.name_hash for a, b in zip(liste, liste[1:])):
                raise EClone('player automaton: lists not sorted by hash')
        self.refs = self._u16(H_REFS)
        self.par_transition = [self._u16(h) for h in H_PAR_TRANSITION]
        self.types = list(_prop(self.machine, H_TYPES).data)
        self.comptes = list(_prop(self.machine, H_COMPTES).data)
        self.porteurs = [_prop(e, H_TRANCHE) for e in etats.child_table]
        communes = W.node_get_prop(self.machine, H_COMMUNES)
        self.porteurs += [communes] if communes is not None else []
        self.porteurs.sort(key=lambda p: tuple(p.data))
        listes = self._u16(H_LISTES)
        self.listes, position = [], 0
        for p in self.porteurs:
            debut, nombre = p.data
            if debut != position:
                raise EClone('player automaton: transition lists not expected')
            position += nombre
            self.listes.append(listes[debut:position])
        if position != len(listes) or len(self.types) != len(self.conditions) \
                or any(len(v) != len(self.transitions) for v in self.par_transition):
            raise EClone('player automaton: arrays of unexpected sizes')

    def _u16(self, prop: int) -> List[int]:
        data = bytes(_prop(self.machine, prop).data)
        return list(struct.unpack('>{}H'.format(len(data) // 2), data))

    def condition(self, modificateur: str) -> Optional[int]:
        """Rang de la condition « l'arme porte ``modificateur`` », ou None."""
        voulu = modificateur.encode('utf-8')
        rangs = [i for i, c in enumerate(self.conditions)
                 if W.node_get_prop(c, H_MODIFICATEUR) is not None and bytes(_prop(c, H_MODIFICATEUR).data) == voulu]
        if len(rangs) > 1:
            raise EClone('player automaton: {} conditions for {}'.format(len(rangs), modificateur))
        return rangs[0] if rangs else None

    def suit_une_cle(self, modificateur: str) -> bool:
        """Une condition employee attend-elle une cle de memoire au nom de ``modificateur`` ?"""
        voulu = modificateur.encode('utf-8')
        employees = set(self.refs)
        return any(i in employees and W.node_get_prop(c, H_CLE) is not None and bytes(_prop(c, H_CLE).data) == voulu
                   for i, c in enumerate(self.conditions))

    def tranche(self, transition) -> Tuple[List[int], int]:
        """(rangs des conditions, bits attendus) d'une transition."""
        p = W.node_get_prop(transition, H_CONDITIONS_DE)
        if p is None:
            return [], 0
        debut, nombre, attendu = p.data
        return self.refs[debut:debut + nombre], attendu

    def compter(self, type_: int, de_plus: int) -> None:
        self.comptes[2 * self.comptes[::2].index(type_) + 1] += de_plus

    def octets(self) -> bytes:
        def ecrire(prop, valeurs):
            _prop(self.machine, prop).data = struct.pack('>{}H'.format(len(valeurs)), *valeurs)

        _ranger(self._transitions, self.transitions)
        _ranger(self._conditions, self.conditions)
        ecrire(H_REFS, self.refs)
        for prop, valeurs in zip(H_PAR_TRANSITION, self.par_transition):
            ecrire(prop, valeurs)
        a_la_suite = []
        for porteur, liste in zip(self.porteurs, self.listes):
            porteur.data = [len(a_la_suite), len(liste)]
            a_la_suite += liste
        ecrire(H_LISTES, a_la_suite)
        _prop(self.machine, H_TYPES).data = self.types
        _prop(self.machine, H_COMPTES).data = self.comptes
        return W.rtpc_to_binary(self.arbre)


def _completer(a: _Automate, vieille: int, ancien: str, nouveau: str) -> int:
    """Ajoute la condition du nouveau nom et les copies des transitions ; renvoie leur nombre."""
    condition = W.clone_node(a.conditions[vieille])
    nom = PREFIXE_CONDITION + nouveau
    condition.name_hash = W.name_hash(nom)
    _prop(condition, H_NOM).data = nom.encode('utf-8')
    _prop(condition, H_MODIFICATEUR).data = nouveau.encode('utf-8')
    hashes = [c.name_hash for c in a.conditions]
    if condition.name_hash in hashes:
        raise EClone('player automaton: "{}" has the hash of another condition'.format(nom))
    rang = bisect.bisect(hashes, condition.name_hash)
    type_ = a.types[vieille]
    a.conditions.insert(rang, condition)          # les conditions restent rangees : les rangs suivants avancent
    a.types.insert(rang, type_)
    a.compter(type_, 1)
    a.refs = [r + (r >= rang) for r in a.refs]
    vieille += vieille >= rang

    copies = {}
    premiere, dernier_hash = len(a.transitions), a.transitions[-1].name_hash
    for i in range(premiere):
        rangs, attendu = a.tranche(a.transitions[i])
        if vieille not in rangs:
            continue
        place = rangs.index(vieille)
        if not attendu >> place & 1:
            raise EClone('player automaton: a transition is only taken if the weapon is not {}; this case is not '
                         'handled yet'.format(ancien))
        copie = W.clone_node(a.transitions[i])
        copie.name_hash = dernier_hash + 1 + len(copies)
        if copie.name_hash > 0xFFFFFFFF:
            raise EClone('player automaton: no free hash left for a transition')
        _prop(copie, H_CONDITIONS_DE).data = [len(a.refs), len(rangs), attendu]
        rangs[place] = rang
        a.refs += rangs
        copies[i] = len(a.transitions)
        a.transitions.append(copie)
        for valeurs in a.par_transition:
            valeurs.append(valeurs[i])
    a.listes = [[x for t in liste for x in ([t, copies[t]] if t in copies else [t])] for liste in a.listes]
    return len(copies)


def _retirer(produit: bytes, nouveau: str) -> bytes:
    """L'inverse de _completer, retrouve d'apres le seul fichier produit."""
    a = _Automate(produit)
    rang = a.condition(nouveau)
    avec = [i for i, t in enumerate(a.transitions) if rang in a.tranche(t)[0]]
    premiere = avec[0] if avec else len(a.transitions)
    if rang is None or avec != list(range(premiere, len(a.transitions))):
        raise EClone('check: automaton read back without the new name')
    if avec:
        del a.refs[_prop(a.transitions[premiere], H_CONDITIONS_DE).data[0]:]
    del a.transitions[premiere:]
    a.par_transition = [v[:premiere] for v in a.par_transition]
    a.listes = [[t for t in liste if t < premiere] for liste in a.listes]
    a.compter(a.types.pop(rang), -1)
    a.conditions.pop(rang)
    a.refs = [r - (r > rang) for r in a.refs]
    return a.octets()


def suit_une_cle(octets: bytes, modificateur: str) -> bool:
    """L'automate retient-il, sous le nom ``modificateur``, que l'arme a deja ete sortie (semi-automatiques) ?"""
    return _Automate(octets).suit_une_cle(modificateur)


def ajouter(octets: bytes, ancien: str, nouveau: str) -> Tuple[bytes, int]:
    """Automate ou toute transition demandee a l'arme ``ancien`` existe aussi pour ``nouveau``. Renvoie (octets,
    transitions ajoutees) ; les octets d'origine si l'automate ne demande rien a ``ancien``."""
    a = _Automate(octets)
    vieille = a.condition(ancien)
    if vieille is None:
        return octets, 0
    if a.condition(nouveau) is not None:
        raise EClone('player automaton: "{}" is already in it'.format(nouveau))
    ajoutees = _completer(a, vieille, ancien, nouveau)
    produit = a.octets()
    if _retirer(produit, nouveau) != octets:
        raise EClone('check: the automaton does not give back the original without the new name')
    return produit, ajoutees


def _dernier_ajout(origine: _Automate, produit: bytes) -> Optional[Tuple[str, str, bytes]]:
    """(ancien, nouveau, automate sans lui) du dernier nom que ``ajouter`` a pose sur ``produit``, ou None."""
    a = _Automate(produit)
    deja = {c.name_hash for c in origine.conditions}
    ajoutes = {}                            # premiere transition -> (rang de la condition, nouveau nom)
    for rang, c in enumerate(a.conditions):
        if c.name_hash in deja or not bytes(_prop(c, H_NOM).data).startswith(PREFIXE_CONDITION.encode()):
            continue
        avec = [i for i, t in enumerate(a.transitions) if rang in a.tranche(t)[0]]
        if avec:
            ajoutes[avec[0]] = (rang, bytes(_prop(c, H_MODIFICATEUR).data).decode('utf-8'))
    if not ajoutes:
        return None
    premiere = max(ajoutes)
    rang, nouveau = ajoutes[premiere]
    rangs, attendu = a.tranche(a.transitions[premiere])
    place = rangs.index(rang)
    for i in range(premiere):
        autres, bits = a.tranche(a.transitions[i])
        if bits != attendu or len(autres) != len(rangs) or any(x != y for k, (x, y) in enumerate(zip(autres, rangs))
                                                              if k != place):
            continue
        p = W.node_get_prop(a.conditions[autres[place]], H_MODIFICATEUR)
        if p is None or any(v[i] != v[premiere] for v in a.par_transition):
            continue
        ancien = bytes(p.data).decode('utf-8')
        sans = _retirer(produit, nouveau)
        if ajouter(sans, ancien, nouveau)[0] == produit:
            return ancien, nouveau, sans
    raise EClone('player automaton: cannot tell which weapon "{}" was copied from'.format(nouveau))


def reunir(origine: bytes, versions: List[bytes], remplaces: Optional[List[str]] = None) -> bytes:
    """Automate qui connait les noms ajoutes par chacune des ``versions`` (mods), chacune faite de l'original par
    ``ajouter``. EClone si une version change autre chose. Si deux emploient le meme nom pour des armes copiees
    differentes, la derniere l'emporte pour ce nom seul, et il est ajoute a ``remplaces``."""
    depart = _Automate(origine)
    pris = {}                                           # nom ajoute -> nom de l'arme copiee
    for data in versions:
        ajouts = []
        while data != origine:
            dernier = _dernier_ajout(depart, data)
            if dernier is None:
                raise EClone('player automaton: a mod changes more than the names it adds')
            ancien, nouveau, data = dernier
            ajouts.append((ancien, nouveau))
        for ancien, nouveau in reversed(ajouts):
            if pris.get(nouveau, ancien) != ancien:
                if remplaces is None:
                    raise EClone('player automaton: two mods use "{}" for different weapons'.format(nouveau))
                if nouveau not in remplaces:
                    remplaces.append(nouveau)
            pris[nouveau] = ancien
    fini = origine
    for nouveau, ancien in pris.items():
        fini = ajouter(fini, ancien, nouveau)[0]
    return fini
