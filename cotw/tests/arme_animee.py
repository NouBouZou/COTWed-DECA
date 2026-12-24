"""
arme_animee.py -- fichiers synthetiques pour tester le son de tir, la cadence et les animations d'une arme : entite avec ses
effets, sa table de sons, sa liste .fmod_guids, sa couche d'animation (.asb, .afsmb), son squelette (.bsk) et ses
animations (.ban), tables d'animations et archive du joueur. Meme structure que dans le jeu, en tout petit.
"""
import animations_arme as AA
import ban_ecriture as BE
import cloner_arme as CA
import gestes_arme as GA
import havok_fabrique as HF
import joueur_arme as JA
import squelette_ecriture as SE
import test_cloner_arme as TC
import test_cloner_munition as T
import deca.ff_rtpc_write as W
from deca.ff_rtpc import Rtpc, k_type_array_u8, k_type_f32, k_type_str, k_type_u32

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


def epe(tir=TIR, son_dans_table=True, additive=None, enfant=False, squelette=None):
    """.epe d'une arme. ``enfant`` : chemin .al range dans un noeud SAnimationLayerInfo, comme la 6.5 mm ;
    ``squelette`` : chemin sans extension."""
    couche = texte('file' if enfant else 'animation_layer', COUCHE + '.al')
    base = [texte('name', TC.WEAPON), texte('tuning_file', TC.TUNING), texte('animation_modifier', MOD)]
    if additive:
        base.append(texte('animation_layer_additive', additive + '.al'))
    if squelette:
        base.append(texte('skeleton', squelette + '.skeleton'))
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


def message(nom, temps, quoi, arg1, arg2):
    p2 = texte('x', arg2) if isinstance(arg2, str) else W.make_prop('x', k_type_u32, arg2)
    p1, p2, p3, p4 = (W.make_prop('x', k_type_f32, temps), texte('x', quoi), texte('x', arg1), p2)
    for p, h in ((p1, JA.H_TEMPS), (p2, JA.H_MESSAGE), (p3, JA.H_ARG1), (p4, JA.H_ARG2)):
        p.name_hash = h
    return noeud(nom, [p1, p2, p3, p4])


def geste(chemin_ban):
    """Noeud d'une table qui nomme une animation, comme le jeu : chemin en .fbx et hash32 du .ban."""
    a, b = texte('x', GA.fbx(chemin_ban)), W.make_prop('x', k_type_u32, W.name_hash(chemin_ban))
    a.name_hash, b.name_hash = GA.H_CHEMIN, GA.H_HASH
    return noeud('anim', [a, b])


def animation(nom, vitesse, variantes=(), ban_=None, messages=None):
    """``variantes`` : listes de modificateurs ; ``ban_`` : chemin de l'animation jouee ; ``messages`` : noeuds."""
    liens = [noeud(str(i), [texte('animation_id', AA.nom_animation(nom, mods))] +
                   [texte(str(k), m) for k, m in enumerate(mods)]) for i, mods in enumerate(variantes)]
    enfants = [noeud('ordered_modifiers', [], sorted(liens, key=lambda n: n.name_hash))]
    props = [texte('animation_id', nom), W.make_prop('playback_speed', k_type_f32, vitesse)]
    if ban_:
        enfants.append(geste(ban_))
        props.append(W.make_prop('transition_to_time', k_type_f32, 0.0))
    if messages is not None:
        enfants.append(noeud('track_messages', [], sorted(messages, key=lambda n: n.name_hash)))
    return noeud(nom, props, enfants)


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


def entite(epe_octets=None, asb=None, additive=None, guids=(PERCUTEUR, TIR), autres=()) -> bytes:
    """``autres`` : (chemin, octets) en plus, ranges avant le .epe."""
    dossier = TC.FOLDER + '/'
    contenus = [(dossier + TC.WEAPON + '.fmod_guids', b'\x02' + bytes(5) + bytes([len(guids), 0]) + b''.join(guids)),
                (COUCHE + '.asb', asb or asb_arme()), (COUCHE + '.afsmb', octets(noeud('automate', [])))]
    if additive:
        contenus.append((additive[0] + '.asb', additive[1]))
    contenus += list(autres)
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
    return {AA.texte(n, AA.H_ID): W.node_get_prop(n, AA.H_VITESSE).data for n in liste}


# ---------------------------------------------------------------------------
# Squelette et animations, a la disposition du jeu
# ---------------------------------------------------------------------------

OS = ('Reference', 'weapon_handle', 'bolt', 'trigger')
SQUELETTE = 'animations/skeletons/hp_weapons/essai'
DOSSIER = 'animations/hp_weapons/essai_01/'
IMAGES = 12


def bsk(noms=OS) -> bytes:
    """Squelette en chaine : l'os i est l'enfant de l'os i - 1, a 10 cm."""
    vide = HF.build(lambda d: [(d.reserve(16), c) for c in ('hkRootLevelContainer', 'hkaAnimationContainer', 'hkaSkeleton')])
    pf = SE.H.Packfile(vide)
    os_ = [(n, i - 1, 0, (0.0, 0.0, 0.1 * i, 0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0, 0.0)) for i, n in enumerate(noms)]
    return SE._ecrire(SE._Squelette('Reference', os_, bytes(pf.data[:pf.data_section.start])))


def ban(noms=OS, images=IMAGES, par_bloc=8, prises=1) -> bytes:
    """Animation : chaque os glisse sur x et tourne autour de x, sur une ligne brisee a deux points par bloc."""
    def objets(d):
        objs = []
        racine = d.reserve(16)
        nv = d.reserve(24)
        d.array(racine, nv, 1)
        d.align()
        objs.append((racine, 'hkRootLevelContainer'))
        cont = d.reserve(96)
        refs = d.reserve(16 * prises)
        d.array(cont + 32, refs, prises)
        d.array(cont + 48, refs + 8 * prises, prises)
        d.align()
        d.glob.append((nv + 16, cont))
        objs.append((cont, 'hkaAnimationContainer'))
        for k in range(prises):
            blocs, debut = [], 0
            while debut < images - 1 or not blocs:
                n = min(par_bloc, images - debut)
                pistes = []
                for i in range(len(noms)):
                    a, b = ((debut + j) * 0.01 * (i + 1) for j in (0, n - 1))
                    noeuds_ = [0, 0, n - 1, n - 1]
                    pistes.append({'position': ('spline', 1, noeuds_, [(a, 0.0, 0.0), (b, 0.0, 0.0)]),
                                   'rotation': ('static', (0.0, 0.0, 0.0, 1.0), 5)})
                blocs.append(HF.encode_block(pistes))
                debut += par_bloc - 1
            an = d.reserve(176)
            d.put(an + 16, '<IfII', 3, (images - 1) / 30, len(noms), 0)
            d.put(an + 56, '<4I3f', images, len(blocs), par_bloc, 4 * len(noms), (par_bloc - 1) / 30, 30 / (par_bloc - 1),
                  1 / 30)
            d.array(an + 40, d.reserve(24 * len(noms)), len(noms))
            for i, nom in enumerate(noms):
                d.local.append((an + 176 + 24 * i, d.string(nom)))
                d.align()
            debuts, donnees = [], b''
            for b in blocs:
                debuts.append(len(donnees))
                donnees += b + bytes(-len(b) % 16)
            for champ, valeurs in ((88, debuts), (104, [len(b) for b in blocs])):
                ou = d.reserve(4 * len(valeurs))
                d.put(ou, '<{}I'.format(len(valeurs)), *valeurs)
                d.array(an + champ, ou, len(valeurs))
                d.align()
            d.array(an + 152, d.here(), len(donnees))
            d.buf += donnees
            d.glob.append((refs + 8 * k, an))
            objs.append((an, BE.SPLINE))
            objs.append((d.reserve(96), BE.REPERE))
            liaison = d.reserve(96)
            d.glob += [(liaison + 24, an), (refs + 8 * (prises + k), liaison)]
            rangs = d.reserve(2 * len(noms))
            d.put(rangs, '<{}H'.format(len(noms)), *[HF.bone_hash16(n) for n in noms])
            d.array(liaison + 32, rangs, len(noms))
            d.align()
            objs.append((liaison, BE.LIAISON))
        return objs
    return HF.build(objets)


def entite_animee(**autres) -> bytes:
    """Entite d'arme avec son squelette et deux animations : le repos (ANIM_IDLE) et le rearmement (deux gestes)."""
    asb = table([animation('ANIM_IDLE', 1.0, ban_=DOSSIER + 'essai_idle.ban'),
                 animation('ANIM_RELOAD_CYCLE', 1.0, ban_=DOSSIER + 'essai_cycle.ban'),
                 animation('ANIM_RELOAD_CYCLE_WHILE_AIMING_FAST', 1.5, ban_=DOSSIER + 'essai_cycle.ban')])
    return entite(epe(squelette=SQUELETTE), asb, autres=[
        (SQUELETTE + '.bsk', bsk()), (DOSSIER + 'essai_idle.ban', ban()), (DOSSIER + 'essai_cycle.ban', ban())], **autres)


# ---------------------------------------------------------------------------
# Joueur
# ---------------------------------------------------------------------------

OS_JOUEUR = ('Reference', 'Spine', 'RightHand')
DOSSIER_JOUEUR = 'animations/hp_characters/elmer_essai/'


def table_gestes() -> bytes:
    """Table du joueur ou les gestes jouent une animation et envoient des ordres a l'arme : le rearmement (couche 0) et le
    debut du rechargement (un declic, un ordre)."""
    ordre = lambda nom, quoi, couche: message(nom, 0.0, 'weapon_msg_do_act', quoi, couche)
    out = []
    for base, vitesse, fichier, messages in (
            ('UB_AIM', 1.0, 'aim', [ordre('m0', 'UB_ACT_AIM', 0)]),
            ('UB_RELOAD_CYCLE', 1.5, 'cycle', [ordre('m0', 'UB_ACT_RELOAD_CYCLE', 0)]),
            ('UB_RELOAD_MAGAZINE_INTO', 1.0, 'to_reload', [
                ordre('m0', 'UB_ACT_TO_RELOAD', 0), message('m1', 0.9, 'play_sound', 'x', 'fp_weapon_to_aim')]),
            ('UB_LONG', 1.0, 'long', [ordre(m, 'UB_ACT_LONG', i) for i, m in enumerate(('m0', 'm1', 'm2'))])):
        out.append(animation(base, vitesse, [[MOD]], DOSSIER_JOUEUR + 'autre.ban', messages))
        out.append(animation(AA.nom_animation(base, [MOD]), vitesse, (), DOSSIER_JOUEUR + fichier + '.ban',
                             [W.clone_node(m) for m in messages]))
    return table(out)


def table_mains(modificateur=MOD) -> bytes:
    return table([animation('HANDS_IDLE', 1.0, [[modificateur]]),
                  animation(AA.nom_animation('HANDS_IDLE', [modificateur]), 1.0)])


def archive_joueur(modificateur=MOD) -> bytes:
    contenus = [(JA.SQUELETTE, bsk(OS_JOUEUR)), (AA.MAINS, table_mains(modificateur))] + [
        (DOSSIER_JOUEUR + n + '.ban', ban(OS_JOUEUR)) for n in ('aim', 'autre', 'cycle', 'long', 'to_reload')]
    return S.build(S.Sarc(2, [S.Entry(v, d, len(d)) for v, d in contenus]))[0]
