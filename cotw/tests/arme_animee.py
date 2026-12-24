"""
arme_animee.py -- fichiers synthetiques pour tester le son de tir et la cadence d'une arme : entite avec ses effets, sa
table de sons, sa liste .fmod_guids, sa couche d'animation (.asb, .afsmb), et tables d'animations du joueur. Meme
structure que dans le jeu, en tout petit.
"""
import animations_arme as AA
import cloner_arme as CA
import test_cloner_arme as TC
import test_cloner_munition as T
import deca.ff_rtpc_write as W
from deca.ff_rtpc import Rtpc, k_type_array_u8, k_type_f32, k_type_str

S = CA.E.S
MOD = 'MOD_WEAPON_W018_243'
COUCHE = 'animations/hp_statemachine/weapons/w001/rifle_243_01'
TIR, AUTRE, PERCUTEUR = bytes(range(1, 17)), bytes(range(101, 117)), bytes(range(50, 66))
MOD_LONG = 'MOD_WEAPON_IS_ARMED_WITH_A_VERY_LONG_NAME'      # la variante depasse 50 caracteres : nom coupe


def texte(nom, valeur):
    return W.make_prop(nom, k_type_str, valeur.encode())


def octets(racine) -> bytes:
    r = Rtpc()
    r.version = 2
    r.root_node = racine
    return W.rtpc_to_binary(r)


def noeud(nom, props, enfants=()):
    return T.raw_node(W.name_hash(nom), props, enfants)


def epe(tir=TIR, son_dans_table=True, additive=None, enfant=False):
    """.epe d'une arme. ``enfant`` : chemin .al range dans un noeud SAnimationLayerInfo, comme la 6.5 mm."""
    couche = texte('file' if enfant else 'animation_layer', COUCHE + '.al')
    base = [texte('name', TC.WEAPON), texte('tuning_file', TC.TUNING), texte('animation_modifier', MOD)]
    if additive:
        base.append(texte('animation_layer_additive', additive + '.al'))
    if not enfant:
        base.append(couche)
    effets = [noeud('e0', [texte('name', 'ZoomIn'), W.make_prop('Sound', k_type_array_u8, list(PERCUTEUR))])]
    if tir:
        effets.append(noeud('e1', [texte('name', 'Fire'), W.make_prop('Sound', k_type_array_u8, list(tir))]))
    sons = [noeud('s0', [texte('name', 'dry_fire'), W.make_prop('fmod_event', k_type_array_u8, list(PERCUTEUR))])]
    if son_dans_table and tir:
        sons.append(noeud('s1', [texte('name', 'etiquette perimee'), W.make_prop('fmod_event', k_type_array_u8, list(tir))]))
    enfants = [noeud('SEffects', [], effets), noeud('sons', [], sons)]
    if enfant:
        enfants.append(noeud('couche', [texte('name', 'main_layer'), couche]))
    return octets(T.raw_node(0, [], [noeud('arme', base, enfants)]))


def animation(nom, vitesse, variantes=()):
    """``variantes`` : listes de modificateurs."""
    liens = [noeud(str(i), [texte('animation_id', AA.nom_animation(nom, mods))] +
                   [texte(str(k), m) for k, m in enumerate(mods)]) for i, mods in enumerate(variantes)]
    return noeud(nom, [texte('animation_id', nom), W.make_prop('playback_speed', k_type_f32, vitesse)],
                 [noeud('ordered_modifiers', [], sorted(liens, key=lambda n: n.name_hash))])


def table(animations) -> bytes:
    return octets(T.raw_node(0, [], [noeud('table', [], [
        noeud('AnimFiles', [], sorted(animations, key=lambda n: n.name_hash))])]))


def asb_arme(rearmement=True) -> bytes:
    noms = {'ANIM_IDLE': 1.0}
    if rearmement:
        noms.update({'ANIM_RELOAD_CYCLE': 1.0, 'ANIM_RELOAD_CYCLE_WHILE_AIMING_FAST': 1.5})
    return table([animation(n, v) for n, v in noms.items()])


def table_joueur() -> bytes:
    """Deux gestes, chacun decline pour l'arme (seule, et avec un autre modificateur) et pour une autre arme."""
    variantes = [[MOD], ['MOD_WEAPON_W031'], ['MOD_PRONE', MOD_LONG, MOD]]
    out = []
    for base, vitesse in (('UB_AIM', 1.0), ('UB_RELOAD_CYCLE', 1.5)):
        out.append(animation(base, vitesse, variantes))
        out += [animation(AA.nom_animation(base, m), vitesse) for m in variantes]
    return table(out)


def entite(epe_octets=None, asb=None, additive=None, guids=(PERCUTEUR, TIR)) -> bytes:
    dossier = TC.FOLDER + '/'
    contenus = [(dossier + TC.WEAPON + '.fmod_guids', b'\x02' + bytes(5) + bytes([len(guids), 0]) + b''.join(guids)),
                (COUCHE + '.asb', asb or asb_arme()), (COUCHE + '.afsmb', octets(noeud('automate', [])))]
    if additive:
        contenus.append((additive[0] + '.asb', additive[1]))
    contenus += [(dossier + 'tuning/weapon_rifles_243.wtunec', TC.F.armetune()),
                 (dossier + TC.WEAPON + '.epe', epe_octets or epe())]
    entrees = [S.Entry(v, d, len(d)) for v, d in contenus] + [S.Entry('effects/textures/smoke.ddsc', None, 5592560)]
    return S.build(S.Sarc(2, entrees))[0]


def lire_de(fichiers):
    """Fonction ``lire`` d'animations_arme sur un dictionnaire ; les fichiers de CITATIONS absents sont vides."""
    def lire(chemin):
        return fichiers.get(chemin, b'') if chemin in AA.CITATIONS else fichiers[chemin], 'test : ' + chemin
    return lire


def vitesses(asb: bytes):
    """{animation_id: vitesse} des animations d'une table."""
    liste = AA._table(W.rtpc_from_bytes(asb)).child_table
    return {AA._texte(n, AA.H_ID): W.node_get_prop(n, AA.H_VITESSE).data for n in liste}
