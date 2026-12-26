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

Pas refaite : la vue qu'ont les autres joueurs des doigts et des automates (network_player_character.ee, AUTRES_JOUEURS).
Elle ne se verrait que chez un joueur qui a le meme mod.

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
        raise EClone('table du joueur : pas de noeud {}'.format(quoi))
    return enfant


def valider_facteur(facteur) -> None:
    if isinstance(facteur, bool) or not isinstance(facteur, (int, float)) or not math.isfinite(facteur) \
            or not FACTEURS[0] <= facteur <= FACTEURS[1]:
        raise EClone('cadence {} refusee : un nombre entre {} et {} (1 = vitesse de l\'arme copiee)'.format(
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
        raise EClone('table du joueur : structure inattendue')
    return _enfant(arbre.root_node.child_table[0], H_ANIMATIONS, 'AnimFiles')


def ranger(noeud, enfants) -> None:
    noeud.child_table = sorted(enfants, key=lambda n: n.name_hash)
    noeud.child_map = {n.name_hash: n for n in noeud.child_table}
    noeud.child_count = len(noeud.child_table)
    if len(noeud.child_map) != len(noeud.child_table):
        raise EClone('table du joueur : deux animations auraient le meme hash')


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
                raise EClone('le jeu d\'animations "{}" existe deja'.format(nouveau))
            if ancien not in mods:
                continue
            cible = texte(lien, H_ID)
            if cible != nom_animation(base, mods) or cible not in par_nom:
                raise EClone('table du joueur : variante "{}" de {} non prevue'.format(cible, base))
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


def _verifier_joueur(origine: bytes, produit: bytes, nouveau: str, neuves: int) -> None:
    """Le fichier relu, une fois le nouveau jeu d'animations retire, doit redonner l'original a l'octet pres."""
    arbre = W.rtpc_from_bytes(produit)
    table = _table(arbre)
    retirees = set()
    for noeud in table.child_table:
        liste = _enfant(noeud, H_VARIANTES, 'ordered_modifiers')
        gardes = []
        for lien, mods in _variantes(liste):
            if nouveau in mods:
                retirees.add(texte(lien, H_ID))
            else:
                gardes.append(lien)
        if len(gardes) != len(liste.child_table):
            ranger(liste, gardes)
    ranger(table, [n for n in table.child_table if texte(n, H_ID) not in retirees])
    if len(retirees) != neuves or W.rtpc_to_binary(arbre) != origine:
        raise EClone('verification : la table du joueur ne redonne pas l\'original sans le nouveau jeu d\'animations')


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
        raise EClone('table du joueur : aucun geste de rearmement pour "{}"'.format(ancien))
    return produit, neuves, len(rapides)


# ---------------------------------------------------------------------------
# Archive du joueur
# ---------------------------------------------------------------------------

def cite(modificateur: str, octets: bytes) -> bool:
    return modificateur.encode('utf-8') + b'\0' in octets


def completer_archive(entrees: List[S.Entry], ancien: str, nouveau: str, retoucher: Retouche = lambda *_: None
                      ) -> Tuple[List[S.Entry], int, int]:
    """Entrees de l'archive du joueur ou tout ce que la table des doigts (MAINS) et les automates disent de ``ancien``
    vaut aussi pour ``nouveau``. ``retoucher`` : voir copier, pour la table des doigts. Renvoie (entrees, positions de
    doigts copiees, transitions d'automate ajoutees)."""
    out, positions, transitions = [], 0, 0
    for e in entrees:
        data = e.data
        if e.path in CITATIONS and not e.is_link and cite(ancien, data):
            if e.path == MAINS:
                data, positions = copier(data, ancien, nouveau, retoucher)
            else:
                data, ajoutees = AU.ajouter(data, ancien, nouveau)
                transitions += ajoutees
        out.append(e if data is e.data else S.Entry(e.path, data, len(data)))
    return out, positions, transitions


def autres_joueurs(ancien: str, lire: Callable[[str], Tuple[bytes, str]]) -> List[str]:
    """Ligne de rapport si les autres joueurs ont aussi ``ancien`` dans des fichiers que l'outil ne refait pas."""
    noms = [c.rsplit('/', 1)[-1] for c in AUTRES_JOUEURS if cite(ancien, lire(c)[0])]
    return ['  vue des autres joueurs : {} nomme aussi {}, pas refait (ne se verrait que chez un joueur qui a le '
            'mod)'.format(', '.join(noms), ancien)] if noms else []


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
        raise EClone('entite : {} jeu(x) d\'animations et {} couche(s) d\'animation, 1 et 1 attendus'.format(
            len(noms), len(couches)))
    return noms.pop(), couches.pop(), additives.pop() if additives else None


def squelette_de(arbre) -> str:
    """Chemin .bsk du squelette que designe l'arbre du .epe."""
    trouves = {bytes(p.data).decode('utf-8', 'replace') for n in noeuds(arbre.root_node) for p in n.prop_table
               if p.type == k_type_str and bytes(p.data).endswith(b'.skeleton')}
    if len(trouves) != 1:
        raise EClone('entite : {} squelette(s) nomme(s) par le .epe, 1 attendu'.format(len(trouves)))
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
        raise EClone('entite : {} n\'y est pas embarque'.format(chemin))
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
        raise EClone('modificateur "{}" refuse : {}NOM, en majuscules, chiffres et _'.format(modificateur, PREFIXE_NOM))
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
                raise EClone('entite : la couche {} existe deja'.format(neuve))
    out = []
    for e in entrees:
        data = neuf if e is epe else e.data
        out.append(S.Entry(chemins.get(e.path, e.path), data, e.length if e.is_link else len(data)))
    trouves = {x for x in reperes(W.rtpc_from_bytes(neuf)) if x}
    if not set(noms.values()) <= trouves or set(noms) & trouves:
        raise EClone('verification : le .epe relu ne porte pas {}'.format(', '.join(noms.values())))
    return out


def arme(ee: bytes, modificateur: str, couche: str, facteur: float) -> Tuple[bytes, List[str]]:
    """Entite qui utilise le jeu d'animations ``modificateur`` et sa propre couche ``couche`` (chemin .al), avec une
    culasse ``facteur`` fois plus rapide. Renvoie (octets, rapport)."""
    sarc = S.parse(ee)
    ancien, vieille, _ = reperes(W.rtpc_from_bytes(SON.epe_de(sarc.entries).data))
    entrees = rebaptiser(sarc.entries, {ancien: modificateur, vieille: couche})
    table = entree(entrees, couche[:-len('.al')] + '.asb')
    arbre, gestes = _rearmements(table.data)
    lignes = ['  jeu d\'animations : {} -> {}'.format(ancien, modificateur),
              '  couche d\'animation : {} -> {}'.format(vieille, couche)]
    for n in gestes:
        p = W.node_get_prop(n, H_VITESSE)
        lignes.append('  culasse, {} : vitesse {:g} -> {:g}'.format(texte(n, H_ID), p.data, p.data * facteur))
        p.data *= facteur
    neuve = W.rtpc_to_binary(arbre)
    if len(neuve) != len(table.data):
        raise EClone('verification : la taille de {} a change'.format(table.path))
    table.data = neuve
    return S.reecrire(sarc.version, entrees, EClone), lignes


def verifier_rearmement(ee: bytes) -> Tuple[str, str]:
    """(nom du jeu d'animations, couche) de l'arme, ou EClone si aucun geste de rearmement ne regle sa cadence."""
    entrees = S.parse(ee).entries
    ancien, couche, additive = reperes(W.rtpc_from_bytes(SON.epe_de(entrees).data))
    if not _rearmements(entree(entrees, couche[:-len('.al')] + '.asb').data)[1]:
        raise EClone('cadence : cette arme n\'a pas de geste de rearmement entre deux coups, rien a accelerer')
    if additive is not None and _rearmements(entree(entrees, additive[:-len('.al')] + '.asb').data)[1]:
        raise EClone('cadence : la deuxieme couche d\'animation de l\'arme ({}) suit aussi le rearmement ; ce cas '
                     'n\'est pas encore gere'.format(additive))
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
    rapport = ['', 'Cadence : {:g} fois la vitesse de rearmement de {}'.format(facteur, source)] + rapport
    tables = {}
    for chemin in (FP, TP):
        octets, origine = lire(chemin)
        tables[chemin], neuves, rapides = joueur(octets, ancien, modificateur, facteur)
        rapport += ['Origine : ' + origine, '  {} animations ajoutees, dont {} de rearmement ; relu, identique a '
                    'l\'original sans elles'.format(neuves, rapides)]
    if any(cite(ancien, lire(c)[0]) for c in CITATIONS):
        octets, origine = lire(JOUEUR)
        sarc = S.parse(octets)
        entrees, positions, transitions = completer_archive(sarc.entries, ancien, modificateur)
        tables[JOUEUR] = S.reecrire(sarc.version, entrees, EClone)
        rapport += ['Origine : ' + origine, '  {} position(s) de doigts copiee(s), {} transition(s) d\'automate '
                    'ajoutee(s)'.format(positions, transitions)]
    rapport += autres_joueurs(ancien, lire)
    return out, tables, rapport
