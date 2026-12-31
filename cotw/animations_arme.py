"""
animations_arme.py -- donne a une arme clonee son propre jeu d'animations, donc sa propre cadence.

La cadence n'est ni dans le .epe ni dans le .wtunec : le deuxieme coup attend la fin du geste de rearmement. Ce geste
est joue par deux tables d'animations (.asb, RTPC), qui doivent changer de vitesse (playback_speed) ensemble :
  * celle de l'arme (la culasse), embarquee dans son .ee ; le .epe la designe par un chemin .al ;
  * celles du joueur (les mains), vue subjective et vue des autres : FP et TP ci-dessous, environ 25 Mo chacune. Le
    .epe y choisit ses gestes par un nom (animation_modifier, ex : MOD_WEAPON_W018_243).
Quelques noms sont aussi ecrits dans la table des doigts et dans les automates du joueur (CITATIONS) : ces fichiers sont
dans son archive (JOUEUR, 118 Mo), refaite dans ce cas pour qu'ils connaissent aussi le nouveau nom (automate_arme.py).
Le nom et le chemin sont partages par plusieurs armes, et un clone garde ceux de sa source. On cree donc un nom et un
chemin neufs : toutes les animations de la source sont copiees sous le nouveau nom, et seules les copies du rearmement
(..._RELOAD_CYCLE...) changent de vitesse. La source et les autres armes gardent les leurs.

Valide en jeu le 2026-12-23 (la Patriot .243 a 0,94 fois la vitesse de la Ranger, qui garde la sienne).

Refuses :
  * une arme sans geste de rearmement (semi-automatique, arc, canon double) ;
  * une arme dont une deuxieme couche d'animation (animation_layer_additive) suit aussi le rearmement.

La vue qu'ont les autres joueurs des doigts et des automates est dans une autre archive (RESEAU, 107 Mo), refaite de
la meme facon quand elle ecrit le nom. Elle ne se voit que chez un joueur qui a le meme mod.

Deux armes maison dont la cadence est reglee ecrivent les memes fichiers du joueur : fabriquer la deuxieme avec --base
sur le dropzone de la premiere.
"""
import gc
import math
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _projet  # noqa: E402,F401
import automate_arme as AU  # noqa: E402
import sarc as S  # noqa: E402
import son_arme as SON  # noqa: E402
import deca.ff_rtpc_write as W  # noqa: E402
from deca.ff_rtpc import k_type_f32, k_type_str  # noqa: E402
from objets import EClone  # noqa: E402

DOSSIER = 'animations/hp_statemachine/humans/elmer/'
FP = DOSSIER + 'ub_hunter_male_first_person.asb'
TP = DOSSIER + 'ub_hunter_male_third_person.asb'
MAINS = DOSSIER + 'ub_hunter_male_hands.asb'        # position des doigts a l'arret, dans l'archive du joueur
AUTOMATES = (DOSSIER + 'ub_hunter_male_first_person.afsmb', DOSSIER + 'ub_hunter_male_hands.afsmb')
CITATIONS = (MAINS,) + AUTOMATES      # fichiers de l'archive du joueur qui peuvent ecrire le nom d'animations d'une arme
AUTRES_JOUEURS = tuple(DOSSIER + n for n in (
    'ub_hunter_male_third_person.afsmb', 'ub_hunter_male_hands_tp.asb', 'ub_hunter_male_hands_tp.afsmb'))
JOUEUR = 'editor/entities/hp_characters/main_characters/local_player_character.ee'
RESEAU = 'editor/entities/hp_characters/main_characters/network_player_character.ee'     # les autres joueurs
PREFIXE = 'equipment_weapon_'
PREFIXE_NOM = 'MOD_WEAPON_'
REARMEMENT = 'RELOAD_CYCLE'
FACTEURS = (0.1, 5.0)            # au-dela, c'est une faute de frappe (94 pour 0.94)

H_ID = W.name_hash('animation_id')
H_VITESSE = W.name_hash('playback_speed')
H_NOM = W.name_hash('animation_modifier')
H_ADDITIVE = W.name_hash('animation_layer_additive')
H_ANIMATIONS = W.name_hash('AnimFiles')
H_VARIANTES = W.name_hash('ordered_modifiers')
RANGS = [W.name_hash(str(i)) for i in range(16)]
Retouche = Callable[[str, object, object], None]       # voir copier


def texte(noeud, prop: int) -> Optional[str]:
    p = W.node_get_prop(noeud, prop)
    return bytes(p.data).decode('utf-8') if p is not None and p.type == k_type_str else None


def _ecrire(noeud, prop: int, texte: str) -> None:
    W.node_get_prop(noeud, prop).data = texte.encode('utf-8')


def _enfant(noeud, nom: int, quoi: str):
    enfant = W.node_get_child(noeud, nom)
    if enfant is None:
        raise EClone('player table: no node {}'.format(quoi))
    return enfant


def valider_facteur(facteur) -> None:
    if isinstance(facteur, bool) or not isinstance(facteur, (int, float)) or not math.isfinite(facteur) \
            or not FACTEURS[0] <= facteur <= FACTEURS[1]:
        raise EClone('rate of fire {} refused: a number between {} and {} (1 = speed of the copied weapon)'.format(
            facteur, *FACTEURS))


# ---------------------------------------------------------------------------
# Tables du joueur
# ---------------------------------------------------------------------------

def nom_animation(base: str, modificateurs: List[str]) -> str:
    """Nom d'une variante, selon la regle du jeu : au-dela de 50 caracteres, la liste des modificateurs est coupee
    et suivie de son hash32 en decimal."""
    suite = '_'.join(modificateurs)
    return base + '_ORDMOD_' + (suite if len(suite) <= 50 else suite[:50] + str(W.name_hash(suite)))


def _table(arbre):
    if len(arbre.root_node.child_table) != 1:
        raise EClone('player table: unexpected structure')
    return _enfant(arbre.root_node.child_table[0], H_ANIMATIONS, 'AnimFiles')


def ranger(noeud, enfants) -> None:
    noeud.child_table = sorted(enfants, key=lambda n: n.name_hash)
    noeud.child_map = {n.name_hash: n for n in noeud.child_table}
    noeud.child_count = len(noeud.child_table)
    if len(noeud.child_map) != len(noeud.child_table):
        raise EClone('player table: two animations would have the same hash')


def _variantes(liste):
    """[(noeud, modificateurs)] d'une liste ordered_modifiers."""
    return [(c, [texte(c, r) for r in RANGS if W.node_get_prop(c, r) is not None]) for c in liste.child_table]


def _copier_joueur(octets: bytes, ancien: str, nouveau: str, retoucher: Retouche) -> Tuple[bytes, int]:
    arbre = W.rtpc_from_bytes(octets)
    table = _table(arbre)
    par_nom = {texte(n, H_ID): n for n in table.child_table}
    neuves = []
    for base, noeud in par_nom.items():
        liste = _enfant(noeud, H_VARIANTES, 'ordered_modifiers')
        ajouts = []
        for lien, mods in _variantes(liste):
            if nouveau in mods:
                raise EClone('the animation set "{}" already exists'.format(nouveau))
            if ancien not in mods:
                continue
            cible = texte(lien, H_ID)
            if cible != nom_animation(base, mods) or cible not in par_nom:
                raise EClone('player table: variant "{}" of {} not expected'.format(cible, base))
            nom = nom_animation(base, [nouveau if m == ancien else m for m in mods])
            copie = W.clone_node(lien)
            copie.name_hash = W.name_hash(str(len(liste.child_table) + len(ajouts)))
            _ecrire(copie, H_ID, nom)
            _ecrire(copie, RANGS[mods.index(ancien)], nouveau)
            ajouts.append(copie)
            animation = W.clone_node(par_nom[cible])
            animation.name_hash = W.name_hash(nom)
            _ecrire(animation, H_ID, nom)
            retoucher(base, animation, table)
            neuves.append(animation)
        if ajouts:
            ranger(liste, list(liste.child_table) + ajouts)
    ranger(table, list(table.child_table) + neuves)
    return W.rtpc_to_binary(arbre), len(neuves)


def _jeux(table) -> set:
    """Noms des jeux d'animations qu'une table du joueur connait."""
    return {m for noeud in table.child_table
            for _lien, mods in _variantes(_enfant(noeud, H_VARIANTES, 'ordered_modifiers')) for m in mods}


def _sans(produit: bytes, noms: set) -> Tuple[bytes, int]:
    """Table du joueur sans rien de ce qui porte un des jeux ``noms``. Renvoie (octets, animations retirees)."""
    arbre = W.rtpc_from_bytes(produit)
    table = _table(arbre)
    retirees = set()
    for noeud in table.child_table:
        liste = _enfant(noeud, H_VARIANTES, 'ordered_modifiers')
        gardes = []
        for lien, mods in _variantes(liste):
            if noms & set(mods):
                retirees.add(texte(lien, H_ID))
            else:
                gardes.append(lien)
        if len(gardes) != len(liste.child_table):
            ranger(liste, gardes)
    ranger(table, [n for n in table.child_table if texte(n, H_ID) not in retirees])
    return W.rtpc_to_binary(arbre), len(retirees)


def _verifier_joueur(origine: bytes, produit: bytes, nouveau: str, neuves: int) -> None:
    """Le fichier relu, une fois le nouveau jeu d'animations retire, doit redonner l'original a l'octet pres."""
    if _sans(produit, {nouveau}) != (origine, neuves):
        raise EClone('check: the player table does not give back the original without the new animation set')


def reunir(origine: bytes, versions: List[bytes], remplaces: Optional[List[str]] = None) -> bytes:
    """Table du joueur qui porte les jeux d'animations ajoutes par chacune des ``versions`` (mods), chacune faite de
    l'originale par ``copier``. EClone si une version change autre chose. Si deux donnent au meme jeu des animations
    differentes (deux versions d'un mod), la derniere l'emporte pour ce jeu seul, et son nom est ajoute a
    ``remplaces``."""
    actif = gc.isenabled()
    gc.disable()
    try:
        fini = W.rtpc_from_bytes(origine)
        table = _table(fini)
        d_origine = _jeux(table)
        par_nom = {texte(n, H_ID): n for n in table.child_table}
        listes = {nom: _enfant(n, H_VARIANTES, 'ordered_modifiers') for nom, n in par_nom.items()}
        pris: Dict[str, tuple] = {}                 # jeu ajoute -> (contenu, {animation: (base, lien, noeud)})
        neuves = []
        for data in versions:
            arbre = W.rtpc_from_bytes(data)
            donneur = _table(arbre)
            neufs = _jeux(donneur) - d_origine
            if _sans(data, neufs)[0] != origine:
                raise EClone('player table: a mod changes animations of the game, not only its own')
            animations = {texte(n, H_ID): n for n in donneur.child_table}
            a_prendre: Dict[str, dict] = {}
            for noeud in donneur.child_table:
                base = texte(noeud, H_ID)
                liens = _variantes(_enfant(noeud, H_VARIANTES, 'ordered_modifiers'))
                rangs = {W.name_hash(str(i)): i for i in range(len(liens))}      # l'ordre dans lequel copier les a poses
                for lien, mods in sorted(liens, key=lambda x: rangs.get(x[0].name_hash, len(liens))):
                    for jeu in neufs & set(mods):
                        a_prendre.setdefault(jeu, {})[texte(lien, H_ID)] = (base, lien)
            for jeu, variantes in sorted(a_prendre.items()):
                contenu = {nom: tuple((p.name_hash, repr(p.data)) for n in noeuds(animations[nom]) for p in n.prop_table)
                           for nom in variantes}
                if jeu in pris and pris[jeu][0] != contenu:
                    if remplaces is None:
                        raise EClone('player table: two mods give different animations to "{}"'.format(jeu))
                    if jeu not in remplaces:
                        remplaces.append(jeu)
                pris[jeu] = contenu, {nom: (base, lien, animations[nom]) for nom, (base, lien) in variantes.items()}
        for _contenu, variantes in pris.values():
            for nom, (base, lien, animation) in variantes.items():
                if base not in listes or nom in par_nom:
                    raise EClone('player table: animation "{}" cannot be added'.format(nom))
                liste = listes[base]
                copie = W.clone_node(lien)
                copie.name_hash = W.name_hash(str(len(liste.child_table)))
                ranger(liste, list(liste.child_table) + [copie])
                par_nom[nom] = W.clone_node(animation)
                neuves.append(par_nom[nom])
        ranger(table, list(table.child_table) + neuves)
        sortie = W.rtpc_to_binary(fini)
        if _sans(sortie, set(pris)) != (origine, len(neuves)):
            raise EClone('check: the merged player table does not give back the original')
        return sortie
    finally:
        if actif:
            gc.enable()


def copier(octets: bytes, ancien: str, nouveau: str, retoucher: Retouche) -> Tuple[bytes, int]:
    """Table du joueur ou tout ce qui existe pour ``ancien`` existe aussi pour ``nouveau``. ``retoucher(base, animation,
    table)`` recoit chaque copie (un noeud) avec le nom de son geste et la table (noeud AnimFiles) encore intacte. Renvoie
    (octets, animations ajoutees)."""
    actif = gc.isenabled()
    gc.disable()                 # arbres de 600 000 noeuds : le ramasse-miettes triple la duree
    try:
        produit, neuves = _copier_joueur(octets, ancien, nouveau, retoucher)
        _verifier_joueur(octets, produit, nouveau, neuves)
    finally:
        if actif:
            gc.enable()
    return produit, neuves


def joueur(octets: bytes, ancien: str, nouveau: str, facteur: float) -> Tuple[bytes, int, int]:
    """``copier``, avec un rearmement ``facteur`` fois plus rapide. Renvoie (octets, animations ajoutees, dont
    rearmements)."""
    rapides = []

    def accelerer(base, animation, _table_):
        if REARMEMENT in base:
            W.node_get_prop(animation, H_VITESSE).data *= facteur
            rapides.append(base)

    produit, neuves = copier(octets, ancien, nouveau, accelerer)
    if not rapides:
        raise EClone('player table: no cycling animation for "{}"'.format(ancien))
    return produit, neuves, len(rapides)


# ---------------------------------------------------------------------------
# Archive du joueur
# ---------------------------------------------------------------------------

def cite(modificateur: str, octets: bytes) -> bool:
    return modificateur.encode('utf-8') + b'\0' in octets


def completer_archive(entrees: List[S.Entry], ancien: str, nouveau: str, retoucher: Retouche = lambda *_: None,
                      fichiers: Tuple[str, ...] = CITATIONS) -> Tuple[List[S.Entry], int, int]:
    """Entrees de l'archive d'un joueur ou tout ce que la table des doigts et les automates (``fichiers``) disent de
    ``ancien`` vaut aussi pour ``nouveau``. ``retoucher`` : voir copier, pour la table des doigts. Renvoie (entrees,
    positions de doigts copiees, transitions d'automate ajoutees)."""
    out, positions, transitions = [], 0, 0
    for e in entrees:
        data = e.data
        if e.path in fichiers and not e.is_link and cite(ancien, data):
            if e.path.endswith('.asb'):
                data, positions = copier(data, ancien, nouveau, retoucher)
            else:
                data, ajoutees = AU.ajouter(data, ancien, nouveau)
                transitions += ajoutees
        out.append(e if data is e.data else S.Entry(e.path, data, len(data)))
    return out, positions, transitions


def suit_le_premier_geste(octets: bytes, ancien: str) -> bool:
    """Un automate de cette archive de joueur retient-il la premiere sortie de l'arme ``ancien`` ?"""
    return any(e.path in CITATIONS and e.path.endswith('.afsmb') and not e.is_link and cite(ancien, e.data)
               and AU.suit_une_cle(e.data, ancien) for e in S.parse(octets).entries)


def completer_reseau(ancien: str, nouveau: str, lire: Callable[[str], Tuple[bytes, str]]
                     ) -> Tuple[Dict[str, bytes], List[str]]:
    """L'archive que voient les autres joueurs, completee comme celle du joueur quand leurs fichiers ecrivent
    ``ancien``. Renvoie ({RESEAU: octets} ou {}, rapport)."""
    if not any(cite(ancien, lire(c)[0]) for c in AUTRES_JOUEURS):
        return {}, []
    octets, origine = lire(RESEAU)
    sarc = S.parse(octets)
    entrees, positions, transitions = completer_archive(sarc.entries, ancien, nouveau, fichiers=AUTRES_JOUEURS)
    if not positions and not transitions:
        return {}, []
    return {RESEAU: S.reecrire(sarc.version, entrees, EClone)}, [
        'Origin: ' + origine, '  view of other players: {} finger position(s) copied, {} automaton transition(s) added '
                              '(only seen by a player who has the mod)'.format(positions, transitions)]


# ---------------------------------------------------------------------------
# Entite de l'arme
# ---------------------------------------------------------------------------

def noeuds(noeud):
    yield noeud
    for c in noeud.child_table:
        yield from noeuds(c)


def reperes(arbre) -> Tuple[str, str, Optional[str]]:
    """(nom du jeu d'animations du joueur, chemin .al de l'arme, chemin .al de la deuxieme couche ou None) d'apres
    l'arbre du .epe. Selon l'arme, le chemin est dans animation_layer ou dans un noeud SAnimationLayerInfo (file)."""
    noms, couches, additives = set(), set(), set()
    for n in noeuds(arbre.root_node):
        for p in n.prop_table:
            if p.type != k_type_str:
                continue
            v = bytes(p.data).decode('utf-8', 'replace')
            if p.name_hash == H_NOM and v:
                noms.add(v)
            elif v.endswith('.al'):
                (additives if p.name_hash == H_ADDITIVE else couches).add(v)
    if len(noms) != 1 or len(couches) != 1 or len(additives) > 1:
        raise EClone('entity: {} animation set(s) and {} animation layer(s), 1 and 1 expected'.format(
            len(noms), len(couches)))
    return noms.pop(), couches.pop(), additives.pop() if additives else None


def squelette_de(arbre) -> str:
    """Chemin .bsk du squelette que designe l'arbre du .epe."""
    trouves = {bytes(p.data).decode('utf-8', 'replace') for n in noeuds(arbre.root_node) for p in n.prop_table
               if p.type == k_type_str and bytes(p.data).endswith(b'.skeleton')}
    if len(trouves) != 1:
        raise EClone('entity: {} skeleton(s) named by the .epe, 1 expected'.format(len(trouves)))
    return trouves.pop()[:-len('.skeleton')] + '.bsk'


def _rearmements(asb: bytes):
    """(arbre, noeuds) : animations de rearmement d'une table .asb d'arme."""
    arbre = W.rtpc_from_bytes(asb)
    trouves = []
    for n in noeuds(arbre.root_node):
        vitesse = W.node_get_prop(n, H_VITESSE)
        if REARMEMENT in (texte(n, H_ID) or '') and vitesse is not None and vitesse.type == k_type_f32:
            trouves.append(n)
    return arbre, trouves


def entree(entrees: List[S.Entry], chemin: str) -> S.Entry:
    trouvees = [e for e in entrees if e.path == chemin and not e.is_link]
    if len(trouvees) != 1:
        raise EClone('entity: {} is not embedded in it'.format(chemin))
    return trouvees[0]


def noms_propres(source: str, nom: str, couche: str, modificateur: Optional[str] = None) -> Tuple[str, str]:
    """(nom du nouveau jeu d'animations, chemin de la nouvelle couche). La couche de la Ranger .243
    (equipment_weapon_ba_rifle_243_01) s'appelle rifle_243_01.al : un clone equipment_weapon_ba_rifle_243_patriot_01
    recoit rifle_243_patriot_01.al, et le nom MOD_WEAPON_RIFLE_243_PATRIOT_01."""
    dossier, _, fichier = couche.rpartition('/')
    tronc = fichier[:-len('.al')]
    prefixe = source[:-len(tronc)] if source.endswith(tronc) else PREFIXE
    court = nom[len(prefixe):] if nom.startswith(prefixe) else nom
    modificateur = modificateur or PREFIXE_NOM + court.upper()
    if not modificateur.startswith(PREFIXE_NOM) or not modificateur.isascii() \
            or not modificateur.replace('_', '').isalnum() or modificateur != modificateur.upper():
        raise EClone('modifier "{}" refused: {}NAME, in capitals, digits and _'.format(modificateur, PREFIXE_NOM))
    return modificateur, (dossier + '/' if dossier else '') + court + '.al'


def rebaptiser(entrees: List[S.Entry], noms: Dict[str, str]) -> List[S.Entry]:
    """Entrees d'une entite dont le .epe designe un autre jeu d'animations du joueur ou une autre couche (chemin .al) :
    ``noms`` = {ancien: nouveau}. La table (.asb) et l'automate (.afsmb) embarques de la couche prennent son nom."""
    epe = SON.epe_de(entrees)
    arbre = W.rtpc_from_bytes(epe.data)
    for n in noeuds(arbre.root_node):
        for p in n.prop_table:
            if p.type == k_type_str and (p.name_hash == H_NOM or bytes(p.data).endswith(b'.al')):
                v = bytes(p.data).decode('utf-8')
                p.data = noms.get(v, v).encode('utf-8')
    neuf = W.rtpc_to_binary(arbre)
    chemins = {}
    for vieille, neuve in noms.items():
        if vieille.endswith('.al'):
            for ext in ('.asb', '.afsmb'):
                chemins[entree(entrees, vieille[:-len('.al')] + ext).path] = neuve[:-len('.al')] + ext
            if any(e.path in chemins.values() for e in entrees):
                raise EClone('entity: layer {} already exists'.format(neuve))
    out = []
    for e in entrees:
        data = neuf if e is epe else e.data
        out.append(S.Entry(chemins.get(e.path, e.path), data, e.length if e.is_link else len(data)))
    trouves = {x for x in reperes(W.rtpc_from_bytes(neuf)) if x}
    if not set(noms.values()) <= trouves or set(noms) & trouves:
        raise EClone('check: the .epe read back does not carry {}'.format(', '.join(noms.values())))
    return out


def arme(ee: bytes, modificateur: str, couche: str, facteur: float) -> Tuple[bytes, List[str]]:
    """Entite qui utilise le jeu d'animations ``modificateur`` et sa propre couche ``couche`` (chemin .al), avec une
    culasse ``facteur`` fois plus rapide. Renvoie (octets, rapport)."""
    sarc = S.parse(ee)
    ancien, vieille, _ = reperes(W.rtpc_from_bytes(SON.epe_de(sarc.entries).data))
    entrees = rebaptiser(sarc.entries, {ancien: modificateur, vieille: couche})
    table = entree(entrees, couche[:-len('.al')] + '.asb')
    arbre, gestes = _rearmements(table.data)
    lignes = ['  animation set: {} -> {}'.format(ancien, modificateur),
              '  animation layer: {} -> {}'.format(vieille, couche)]
    for n in gestes:
        p = W.node_get_prop(n, H_VITESSE)
        lignes.append('  bolt, {}: speed {:g} -> {:g}'.format(texte(n, H_ID), p.data, p.data * facteur))
        p.data *= facteur
    neuve = W.rtpc_to_binary(arbre)
    if len(neuve) != len(table.data):
        raise EClone('check: the size of {} changed'.format(table.path))
    table.data = neuve
    return S.reecrire(sarc.version, entrees, EClone), lignes


def verifier_rearmement(ee: bytes) -> Tuple[str, str]:
    """(nom du jeu d'animations, couche) de l'arme, ou EClone si aucun geste de rearmement ne regle sa cadence."""
    entrees = S.parse(ee).entries
    ancien, couche, additive = reperes(W.rtpc_from_bytes(SON.epe_de(entrees).data))
    if not _rearmements(entree(entrees, couche[:-len('.al')] + '.asb').data)[1]:
        raise EClone('rate of fire: this weapon has no cycling animation between two shots, nothing to speed up')
    if additive is not None and _rearmements(entree(entrees, additive[:-len('.al')] + '.asb').data)[1]:
        raise EClone('rate of fire: the second animation layer of the weapon ({}) also follows the cycling; this '
                     'case is not handled yet'.format(additive))
    return ancien, couche


def regler_cadence(ee: bytes, source: str, nom: str, facteur: float, lire: Callable[[str], Tuple[bytes, str]],
                   modificateur: Optional[str] = None) -> Tuple[bytes, Dict[str, bytes], List[str]]:
    """Cadence propre a l'arme clonee ``nom`` : ``facteur`` fois la vitesse de rearmement de ``source``.
    ``lire(chemin)`` -> (octets, origine) d'un fichier du jeu. Renvoie (entite, {chemin: octets} des tables du joueur et,
    si elle change, de son archive ; rapport)."""
    valider_facteur(facteur)
    ancien, couche = verifier_rearmement(ee)
    modificateur, neuve = noms_propres(source, nom, couche, modificateur)
    out, rapport = arme(ee, modificateur, neuve, facteur)
    rapport = ['', 'Rate of fire: {:g} times the cycling speed of {}'.format(facteur, source)] + rapport
    tables = {}
    for chemin in (FP, TP):
        octets, origine = lire(chemin)
        tables[chemin], neuves, rapides = joueur(octets, ancien, modificateur, facteur)
        rapport += ['Origin: ' + origine, '  {} animations added, {} of them for cycling; read back, identical '
                                            'to the original without them'.format(neuves, rapides)]
    if any(cite(ancien, lire(c)[0]) for c in CITATIONS):
        octets, origine = lire(JOUEUR)
        sarc = S.parse(octets)
        entrees, positions, transitions = completer_archive(sarc.entries, ancien, modificateur)
        tables[JOUEUR] = S.reecrire(sarc.version, entrees, EClone)
        rapport += ['Origin: ' + origine, '  {} finger position(s) copied, {} automaton transition(s) added'.format(positions, transitions)]
    reseau, lignes = completer_reseau(ancien, modificateur, lire)
    tables.update(reseau)
    rapport += lignes
    return out, tables, rapport
