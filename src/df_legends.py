#!/usr/bin/env python3
"""
df_legends.py - turn Dwarf Fortress legends exports into a readable, linked chronicle.

Usage:
    python df_legends.py "region3-00100-01-01-legends.xml"
    (or skip the terminal: open legends_reader.html in a browser and pick your files there)
        -> writes region3-00100-01-01-chronicle.html next to it
    options:
        --out PATH       where to write the chronicle html
        --db PATH        also write a SQLite database of everything (for your own queries)
        --json PATH      also write the narrated data as JSON

The matching *-legends_plus.xml (from DFHack's exportlegends) is picked up
automatically if it sits next to the legends.xml. It is optional but strongly
recommended: it adds sexes, races, relationships, item types and much more.

Standard library only. Python 3.8+.
"""
import sys, os, re, io, json, gzip, base64, argparse, collections, html, time
import xml.etree.ElementTree as ET

# ----------------------------------------------------------------------------
# 1. Loading
# ----------------------------------------------------------------------------

CTRL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f]')


def el_to_obj(el):
    """XML element -> dict/str. Repeated child tags become lists. Empty leaf -> True."""
    if len(el) == 0:
        t = el.text
        return t.strip() if t and t.strip() else True
    out = {}
    for c in el:
        out.setdefault(c.tag, []).append(el_to_obj(c))
    return {k: (v[0] if len(v) == 1 else v) for k, v in out.items()}


def load_xml(path, encoding):
    """Returns {section: [obj, ...]} plus top-level scalars (name, altname)."""
    raw = path if isinstance(path, (bytes, bytearray)) else open(path, 'rb').read()
    txt = bytes(raw).decode(encoding, errors='replace')
    del raw
    txt = re.sub(r'<\?xml[^>]*\?>', '', txt, count=1)
    txt = CTRL.sub('', txt)
    data = collections.defaultdict(list)
    depth = 0
    stack = []
    for ev, el in ET.iterparse(io.BytesIO(txt.encode('utf-8')), events=('start', 'end')):
        if ev == 'start':
            depth += 1
            stack.append(el.tag)
            continue
        depth -= 1
        stack.pop()
        if depth == 2:           # df_world > section > item
            data[stack[-1]].append(el_to_obj(el))
            el.clear()
        elif depth == 1:         # df_world > section (or scalar like <name>)
            if len(el) == 0 and el.text and el.text.strip():
                data['_' + el.tag] = el.text.strip()
            el.clear()
    return data


def as_list(v):
    if v is None or v is True:
        return []
    return v if isinstance(v, list) else [v]


def merge(a, b):
    """Merge plus-dict b into legends-dict a. Conflicting keys from b get a p_ prefix."""
    out = dict(a)
    for k, v in b.items():
        if k not in out:
            out[k] = v
        elif out[k] != v:
            out['p_' + k] = v
    return out


def merged_section(L, P, name):
    la = L.get(name, [])
    pa = P.get(name, []) if P else []
    byid = collections.OrderedDict()
    for o in la:
        byid[str(o.get('id'))] = o
    for o in pa:
        i = str(o.get('id'))
        byid[i] = merge(byid[i], o) if i in byid else o
    return byid


# ----------------------------------------------------------------------------
# 2. Text helpers
# ----------------------------------------------------------------------------

SMALL = {'of', 'the', 'a', 'an', 'and', 'in', 'to', 'at', 'on', 'by', 'for'}


def title(s):
    if not s or s is True:
        return ''
    words = str(s).split(' ')
    out = []
    for i, w in enumerate(words):
        if i > 0 and w in SMALL:
            out.append(w)
        else:
            out.append(w[:1].upper() + w[1:])
    return ' '.join(out)


def nice(s):
    """token-ish -> words: 'beast_hunter' -> 'beast hunter'"""
    if s is None or s is True:
        return ''
    return str(s).replace('_', ' ').lower().strip()


def a_an(word):
    return ('an ' if word[:1].lower() in 'aeiou' else 'a ') + word


MONTHS = ['Granite', 'Slate', 'Felsite', 'Hematite', 'Malachite', 'Galena',
          'Limestone', 'Sandstone', 'Timber', 'Moonstone', 'Opal', 'Obsidian']
SEASONS = ['spring', 'summer', 'autumn', 'winter']


def when(year, s72):
    try:
        y = int(year)
        s = int(s72)
    except (TypeError, ValueError):
        return 'In an unknown year'
    if s < 0:
        return 'In %d' % y
    m = min(11, s // 33600)
    part = ['early', 'mid', 'late'][m % 3]
    return 'In %s %s of %d' % (part, SEASONS[m // 3], y)


def ival(v, default=-1):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


DEATH = {
    'struck': 'was struck down', 'struck_down': 'was struck down',
    'murdered': 'was murdered', 'murder': 'was murdered',
    'shot': 'was shot and killed', 'old age': 'died of old age', 'old_age': 'died of old age',
    'exec fed to beasts': 'was executed by being fed to beasts',
    'exec generic': 'was executed', 'suicide leaping': 'leapt to their death',
    'exec hacked to pieces': 'was hacked to pieces in execution',
    'exec burned alive': 'was burned alive in execution', 'thirst': 'died of thirst',
    'exec drowned': 'was drowned in execution', 'exec buried alive': 'was buried alive in execution',
    'exec crucified': 'was crucified', 'exec beheaded': 'was beheaded',
    'drown': 'drowned', 'bleed': 'bled to death', 'burned': 'burned to death',
    'starve': 'starved', 'infection': 'died of infection', 'collision': 'died in a collision',
    'drawbridge': 'was crushed by a drawbridge', 'cavein': 'was crushed in a cave-in',
    'scuttle': 'went down with a ship', 'behead': 'was beheaded', 'impale': 'was impaled',
    'hunger': 'starved', 'suffocate': 'suffocated', 'vanish': 'vanished',
    'scared to death': 'was scared to death', 'trap': 'was killed by a trap',
    'obstacle': 'was killed by an obstacle', 'leapt from height': 'fell to their death',
    'blood drained': 'had their blood drained', 'encase ice': 'was encased in ice',
    'freezing': 'froze to death', 'melt': 'melted', 'quit': 'gave up and died',
    'spike': 'was impaled on spikes', 'heat': 'died of heat',
}

STATE = {
    'settled': 'settled', 'wandering': 'began wandering', 'visiting': 'visited',
    'refugee': 'fled as a refugee', 'scouting': 'went scouting', 'snatcher': 'went hunting for children',
    'thief': 'went thieving', 'hunting': 'went hunting',
}
STATE_REASON = {
    'be_with_master': 'to be with their master', 'scholarship': 'in pursuit of scholarship',
    'flight': 'in flight', 'gather_information': 'to gather information',
    'on_a_pilgrimage': 'on a pilgrimage', 'exiled_after_conviction': 'after being exiled',
    'failed_mood': 'after a failed mood', 'lack_of_sleep': 'from lack of sleep',
    'great_deal_of_stress': 'under great stress',
}

# how an intriguer tried to win someone over ("..., using threats")
INTRIGUE_METHOD = {
    'intimidate': 'threats', 'bribe': 'bribery', 'flatter': 'flattery', 'religious sympathy': 'an appeal to shared faith',
    'precedence': 'rank', 'blackmail over embezzlement': 'blackmail', 'revenge on grudge': 'an old grudge',
    'offer immortality': 'a promise of immortality',
}
# An intrigue attempt records the target's trait, value and feeling that weighed most, each with its rating and
# whether it helped (modifier > 0) or hindered (< 0) the attempt.
SWAY_VALUE = {'law': ('little regard for the law', 'respect for the law'), 'power': ('disdain for power', 'hunger for power')}
SWAY_FACET = {'fearlessness': ('timidity', 'fearlessness'), 'greed': ('lack of greed', 'greed'), 'vanity': ('modesty', 'vanity')}
SWAY_FEEL = {'fear': ('lack of fear of', 'fear of'), 'trust': ('distrust of', 'trust in'), 'love': ('dislike of', 'fondness for'),
             'respect': ('lack of respect for', 'respect for'), 'loyalty': ('disloyalty to', 'loyalty to')}


def sway(e, corruptor):
    """What tipped an intrigue attempt: ([phrases that helped], [phrases that hindered])."""
    helped, hindered = [], []
    for key, table in (('top_value', SWAY_VALUE), ('top_facet', SWAY_FACET), ('top_relationship_factor', SWAY_FEEL)):
        v = str(e.get(key) or '')
        if not v:
            continue
        rating, mod = ival(e.get(key.replace('_factor', '') + '_rating'), 0), ival(e.get(key.replace('_factor', '') + '_modifier'), 0)
        if not mod:
            continue
        low, high = table.get(v, ('weak ' + nice(v), nice(v)))
        if table is SWAY_FACET:
            phrase = high if rating >= 50 else low
        else:
            phrase = high if rating > 0 else low
        if table is SWAY_FEEL:
            phrase += ' ' + corruptor
        (helped if mod > 0 else hindered).append(phrase)
    return helped, hindered


def circumstance(w, c):
    """A thing recorded as happening 'during' something: a war, a fight, a death."""
    if not isinstance(c, dict):
        return ''
    ty = str(c.get('type', ''))
    if ty == 'histeventcollection':
        col = w.C(c.get('hist_event_collection'))
        return (' during ' + col) if col else ''
    who = w.H(c.get(ty))
    if who and ty in ('defeated', 'murdered'):
        return ' after %s %s' % ('defeating' if ty == 'defeated' else 'murdering', who)
    return ''

BATTLE_SUB = {
    'attacked': '{a} attacked {b}', 'scuffle': '{a} and {b} got into a scuffle',
    'confront': '{a} confronted {b}', 'happen upon': '{a} happened upon {b}',
    'ambushed': '{a} ambushed {b}', 'surprised': '{a} surprised {b}',
    'got into a brawl': '{a} got into a brawl with {b}',
    '2 lost after receiving wounds': '{a} attacked {b}, who fled bleeding',
    '2 lost after giving wounds': '{a} attacked {b}, who drew blood and got away',
    '2 lost after mutual wounds': '{a} and {b} bloodied each other before {b} broke away',
    'corner': '{a} cornered {b}', 'subdued': '{a} subdued {b}',
}

# ---- wounds ----
# A wound names its body part only by number: its place in the creature's body as the game assembles it from
# the body templates in its raws. The export doesn't carry bodies, so the standard humanoid body is written out
# here (HUMANOID_NECK:2EYES:2EARS:NOSE:2LUNGS:HEART:GUTS:ORGANS:HUMANOID_JOINTS:THROAT:NECK:SPINE:BRAIN:SKULL:
# 5FINGERS:5TOES:MOUTH:TONGUE:FACIAL_FEATURES:TEETH:RIBCAGE). Fingers and toes are made once per hand and foot,
# in an order that isn't certain, so they're only ever "a finger" or "a toe".
_BODY_HEAD = ['upper body', 'lower body', 'neck', 'head', 'right upper arm', 'left upper arm', 'right lower arm',
              'left lower arm', 'right hand', 'left hand', 'right upper leg', 'left upper leg', 'right lower leg',
              'left lower leg', 'right foot', 'left foot', 'right eye', 'left eye', 'right ear', 'left ear', 'nose',
              'right lung', 'left lung', 'heart', 'guts', 'liver', 'stomach', 'pancreas', 'spleen', 'right kidney',
              'left kidney', 'right shoulder', 'left shoulder', 'right elbow', 'left elbow', 'right wrist',
              'left wrist', 'right hip', 'left hip', 'right knee', 'left knee', 'right ankle', 'left ankle',
              'throat', 'upper spine', 'middle spine', 'lower spine', 'brain', 'skull']
_BODY_TAIL = ['mouth', 'tongue', 'left cheek', 'right cheek', 'left eyelid', 'right eyelid', 'lower lip',
              'upper lip'] + ['#tooth'] * 6 + ['#rib'] * 6


def _humanoid(toes):
    return _BODY_HEAD + ['#finger'] * 10 + ['#toe'] * (2 * toes) + _BODY_TAIL


HUMANOID_5, HUMANOID_3 = _humanoid(5), _humanoid(3)
# creatures whose raws begin with exactly that body (trolls add horns and tusks after it, which don't shift it)
BODY_PLAN = {'DWARF': HUMANOID_5, 'HUMAN': HUMANOID_5, 'ELF': HUMANOID_5, 'GOBLIN': HUMANOID_5,
             'GREMLIN': HUMANOID_5, 'TROLL': HUMANOID_5, 'OGRE': HUMANOID_5, 'KOBOLD': HUMANOID_3}
PLURAL_PART = {'#finger': 'fingers', '#toe': 'toes', '#tooth': 'teeth', '#rib': 'ribs'}


def body_part(w, e):
    """The wounded part's name, or None when the creature's body isn't one we know."""
    i = ival(e.get('body_part'), -1)
    r = ival(e.get('woundee_race'), -1)
    ids = getattr(w, 'creature_ids', [])
    plan = BODY_PLAN.get(ids[r]) if 0 <= r < len(ids) else None
    if plan is None:
        f = w.figs.get(str(g(e, 'woundee_hfid', 'woundee')), {})
        plan = BODY_PLAN.get(str(f.get('race', '')).upper())
    return plan[i] if plan and 0 <= i < len(plan) else None


def wound_sentence(w, e, a, b):
    inj = str(g(e, 'injury_type') or '')
    lost = g(e, 'part_lost') == 'true'
    pick = lambda opts: opts[ival(e.get('id'), 0) % len(opts)]
    part = body_part(w, e)
    if not part:
        verb = {'bludgeon': 'battered', 'slash': 'slashed', 'pierce': 'stabbed', 'gore': 'mauled', 'bite': 'bit',
                'smash': 'smashed', 'burn': 'burned', 'tear': 'tore at'}.get(inj, 'wounded')
        pos = w.pro(g(e, 'woundee_hfid', 'woundee'), 'pos')
        return '%s %s %s%s' % (a, verb, b, (', tearing away part of %s body' % pos) if lost else '')
    if part in PLURAL_PART:
        poss, the = "one of %s's %s" % (b, PLURAL_PART[part]), 'a ' + part[1:]
    else:
        poss, the = "%s's %s" % (b, part), 'the ' + part
    if lost:
        if 'eye' in part and 'lid' not in part:
            v = {'bludgeon': 'burst', 'pierce': 'put out', 'slash': 'cut out'}.get(inj, 'gouged out')
        elif part == '#tooth':
            v = 'knocked out' if inj == 'bludgeon' else 'broke out'
        elif inj == 'slash':
            v = pick(['cut off', 'hacked off', 'severed'])
        elif inj == 'bludgeon':
            return '%s smashed %s to ruin' % (a, poss)
        elif inj == 'pierce':
            v = 'tore away'
        else:
            v = pick(['tore off', 'ripped away'])
        return '%s %s %s' % (a, v, poss)
    if inj == 'bludgeon':
        return pick(['%s smashed %s' % (a, poss), '%s battered %s' % (a, poss),
                     '%s landed a crushing blow on %s' % (a, poss)])
    if inj == 'pierce':
        return pick(['%s stabbed %s in %s' % (a, b, the), '%s drove a point deep into %s' % (a, poss)])
    if inj == 'slash':
        return pick(['%s slashed %s across %s' % (a, b, the), '%s laid open %s' % (a, poss)])
    if inj == 'gore':
        return pick(['%s tore into %s' % (a, poss), '%s ripped open %s' % (a, poss), '%s mauled %s' % (a, poss)])
    return '%s wounded %s in %s' % (a, b, the)


REL = {
    'lover': 'became lovers', 'former_lover': 'stopped being lovers',
    'childhood_friend': 'became childhood friends', 'war_buddy': 'became war buddies',
    'jealous_obsession': 'developed a jealous obsession', 'scholar_buddy': 'became scholarly companions',
    'artistic_buddy': 'became artistic companions', 'athlete_buddy': 'became athletic rivals and friends',
    'jealous_relationship_grudge': 'developed a jealous grudge', 'religious_persecution_grudge':
    'formed a grudge over religious persecution', 'grudge': 'formed a grudge', 'lieutenant': 'became a lieutenant',
}


# ----------------------------------------------------------------------------
# 3. The world model
# ----------------------------------------------------------------------------

class World:
    def __init__(self, L, P):
        self.L, self.P = L, P
        self.name = title(P.get('_name', '') if P else '') or 'Unnamed World'
        self.altname = (P.get('_altname', '') if P else '')
        self.figs = merged_section(L, P, 'historical_figures')
        self.ents = merged_section(L, P, 'entities')
        self.sites = merged_section(L, P, 'sites')
        self.arts = merged_section(L, P, 'artifacts')
        self.regions = merged_section(L, P, 'regions')
        self.uregions = merged_section(L, P, 'underground_regions')
        self.events = merged_section(L, P, 'historical_events')
        self.cols = merged_section(L, P, 'historical_event_collections')
        self.written = merged_section(L, P, 'written_contents')
        self.wcons = merged_section(L, P, 'world_constructions')
        self.identities = merged_section(L, P, 'identities')
        self.pops = merged_section(L, P, 'entity_populations')
        self.forms = {}
        for kind in ('poetic_forms', 'musical_forms', 'dance_forms'):
            self.forms[kind] = merged_section(L, P, kind)
        self.eras = L.get('historical_eras', [])
        # creature token -> name
        self.creature = {}
        for c in (P.get('creature_raw', []) if P else []):
            cid = c.get('creature_id')
            if cid:
                self.creature[cid.upper()] = (nice(c.get('name_singular')), nice(c.get('name_plural')))
        self.creature_list = [(nice(c.get('name_singular')), nice(c.get('name_plural'))) for c in (P.get('creature_raw', []) if P else [])]
        self.creature_ids = [str(c.get('creature_id') or '').upper() for c in (P.get('creature_raw', []) if P else [])]
        self.rels = (P.get('historical_event_relationships', []) if P else [])
        self.last_year = max((ival(e.get('year')) for e in self.events.values()), default=0)
        self._now = None          # (year, seconds) of the event being narrated, so races read as they were then
        self.transforms = collections.defaultdict(list)   # hid -> [(year, s72, old race, new race, changer)]
        for e in self.events.values():
            if e.get('type') == 'changed creature type':
                h = str(e.get('changee_hfid', e.get('changee')))
                self.transforms[h].append((ival(e.get('year')), ival(e.get('seconds72')),
                                           nice(e.get('p_old_race')) or self.race_name(e.get('old_race')),
                                           nice(e.get('p_new_race')) or self.race_name(e.get('new_race')),
                                           ival(e.get('changer_hfid', e.get('changer')))))
        for v in self.transforms.values():
            v.sort()
        self._ev_cols = collections.defaultdict(list)
        for cid, c in self.cols.items():
            for e in as_list(c.get('event')):
                self._ev_cols[str(e)].append(cid)

    # ---- naming --------------------------------------------------------
    def race_name(self, token, plural=False):
        if not token or token is True:
            return 'creature'
        t = str(token)
        if t.upper() in self.creature:
            return self.creature[t.upper()][1 if plural else 0]
        n = nice(t)
        if ':' in n:
            n = n.split(':')[0]
        return n + ('s' if plural else '')

    def creature_by_index(self, idx, plural=False):
        i = ival(idx)
        if 0 <= i < len(self.creature_list):
            return self.creature_list[i][1 if plural else 0]
        return 'creatures' if plural else 'creature'

    def fig_race(self, hid, at=None):
        """The figure's race; with `at` = (year, seconds), the race they were at that moment."""
        tf = self.transforms.get(str(hid)) if at else None
        if tf:
            for y, s72, old, new, _ in tf:
                if (at[0], at[1]) < (y, s72):
                    return old
        f = self.figs.get(str(hid))
        if not f:
            return 'creature'
        if 'p_race' in f:
            return nice(f['p_race'])
        return self.race_name(f.get('race'))

    def fig_sex(self, hid):
        f = self.figs.get(str(hid), {})
        s = f.get('sex')
        if s is not None:
            return {'1': 'm', '0': 'f'}.get(str(s), 'n')
        c = str(f.get('caste', '')).upper()
        return 'm' if c == 'MALE' else 'f' if c == 'FEMALE' else 'n'

    def fig_name(self, hid):
        f = self.figs.get(str(hid))
        if not f:
            return 'someone'
        n = f.get('name')
        return title(n) if n and n is not True else 'an unnamed ' + self.fig_race(hid)

    def ent_name(self, eid):
        e = self.ents.get(str(eid))
        if not e:
            return 'an unknown group'
        n = e.get('name')
        if n and n is not True:
            return title(n)
        t = nice(e.get('type', 'group'))
        r = nice(e.get('race', ''))
        return 'an unnamed %s%s' % ((r + ' ') if r else '', t or 'group')

    def site_name(self, sid):
        s = self.sites.get(str(sid))
        if not s:
            return 'an unknown place'
        return title(s.get('name')) or 'an unnamed ' + nice(s.get('type', 'site'))

    def art_name(self, aid):
        a = self.arts.get(str(aid))
        if not a:
            return 'an unknown artifact'
        n = a.get('name')
        if n and n is not True:
            return title(n)
        return 'an unnamed ' + nice(a.get('item_type', 'artifact'))

    def region_name(self, rid):
        r = self.regions.get(str(rid))
        return title(r.get('name')) if r else ''

    def structure_name(self, sid, stid):
        s = self.sites.get(str(sid))
        if not s:
            return None
        for st in as_list((s.get('structures') or {}).get('structure') if isinstance(s.get('structures'), dict) else None):
            if str(st.get('local_id', st.get('id'))) == str(stid):
                return title(st.get('name')) or nice(st.get('type'))
        return None

    def position_name(self, eid, pid, hid=None):
        e = self.ents.get(str(eid))
        if not e:
            return 'a position'
        for p in as_list(e.get('entity_position')):
            if str(p.get('id')) == str(pid):
                sex = self.fig_sex(hid) if hid is not None else 'n'
                if sex == 'm' and p.get('name_male'):
                    return p['name_male']
                if sex == 'f' and p.get('name_female'):
                    return p['name_female']
                return p.get('name') or 'a position'
        return 'a position'

    # ---- link tokens (rendered as links in the viewer) ------------------
    def H(self, hid, race=False):
        hid = ival(hid)
        if hid < 0 or str(hid) not in self.figs:
            return None
        return ('the %s {h:%d}' % (self.fig_race(hid, self._now), hid)) if race else '{h:%d}' % hid

    def S(self, sid):
        sid = ival(sid)
        return '{s:%d}' % sid if sid >= 0 and str(sid) in self.sites else None

    def E(self, eid):
        eid = ival(eid)
        return '{e:%d}' % eid if eid >= 0 and str(eid) in self.ents else None

    def A(self, aid):
        aid = ival(aid)
        return '{a:%d}' % aid if aid >= 0 and str(aid) in self.arts else None

    def C(self, cid):
        cid = ival(cid)
        return '{c:%d}' % cid if cid >= 0 and str(cid) in self.cols else None

    def W(self, wid):
        wid = ival(wid)
        return '{w:%d}' % wid if wid >= 0 and str(wid) in self.written else None

    def R(self, rid):
        n = self.region_name(rid) if ival(rid) >= 0 else ''
        return n or None

    def pro(self, hid, kind='sub'):
        s = self.fig_sex(hid)
        return {'sub': {'m': 'he', 'f': 'she', 'n': 'it'},
                'obj': {'m': 'him', 'f': 'her', 'n': 'it'},
                'pos': {'m': 'his', 'f': 'her', 'n': 'its'}}[kind][s]


# ----------------------------------------------------------------------------
# 4. Event narration
# ----------------------------------------------------------------------------

def g(e, *keys):
    for k in keys:
        v = e.get(k)
        if v is not None and v is not True and str(v) != '-1':
            return v
    return None


def where(w, e):
    s = w.S(g(e, 'site_id', 'site'))
    if s:
        st = g(e, 'structure_id', 'structure')
        stn = w.structure_name(g(e, 'site_id', 'site'), st) if st else None
        return (' in %s at %s' % (stn, s)) if stn else (' in %s' % s)
    r = w.R(g(e, 'subregion_id'))
    if r:
        return ' in ' + r
    return ''


def join_names(items):
    items = [i for i in items if i]
    if not items:
        return ''
    if len(items) == 1:
        return items[0]
    return ', '.join(items[:-1]) + ' and ' + items[-1]


def narrate(w, e):
    """Return sentence text (without date) for an event, with {x:id} link tokens."""
    w._now = (ival(e.get('year')), ival(e.get('seconds72')))
    try:
        return _narrate(w, e)
    finally:
        w._now = None


def _narrate(w, e):
    t = e.get('type', '')
    H, S, E, A = w.H, w.S, w.E, w.A
    loc = where(w, e)

    if t == 'hf died':
        v = H(g(e, 'hfid', 'victim_hf'), race=True) or 'someone'
        cause = g(e, 'cause', 'death_cause') or ''
        verb = DEATH.get(cause, DEATH.get(cause.replace('_', ' '), 'died (%s)' % nice(cause)))
        slayer = H(g(e, 'slayer_hfid', 'slayer_hf'), race=True)
        if not slayer and g(e, 'slayer_race'):
            slayer = a_an(w.race_name(e.get('slayer_race')))
        art = g(e, 'artifact_id')
        if slayer and art and ival(art) >= 0 and A(art):
            slayer += ' with ' + A(art)
        by = ''
        if slayer and verb.startswith('was'):
            by = ' by ' + slayer
        elif slayer:
            by = ', killed by ' + slayer
        s = '%s %s%s%s.' % (v, verb, by, loc)
        return s[0].upper() + s[1:]

    if t == 'change hf state':
        h = H(g(e, 'hfid')) or 'Someone'
        st = g(e, 'state') or nice(g(e, 'p_state')) or 'changed'
        reason = STATE_REASON.get(str(g(e, 'reason')), '')
        verb = STATE.get(st, nice(st))
        if not loc:
            return None if verb == 'settled' and not reason else '%s %s%s.' % (h, verb, (' ' + reason) if reason else '')
        if verb == 'visited':
            return '%s visited%s%s.' % (h, loc.replace(' in ', ' ', 1), (' ' + reason) if reason else '')
        return '%s %s%s%s.' % (h, verb, loc, (' ' + reason) if reason else '')

    if t == 'change hf job':
        h = H(g(e, 'hfid')) or 'Someone'
        nj, oj = nice(g(e, 'new_job')), nice(g(e, 'old_job'))
        if nj and nj != 'standard':
            return '%s became %s%s.' % (h, a_an(nj), loc)
        if oj and oj != 'standard':
            return '%s stopped being %s%s.' % (h, a_an(oj), loc)
        return None

    if t in ('add hf entity link', 'remove hf entity link'):
        h = H(g(e, 'hfid', 'histfig')) or 'Someone'
        ent = E(g(e, 'civ_id', 'civ'))
        link = g(e, 'link', 'link_type') or 'member'
        add = t.startswith('add')
        if link == 'position':
            pos = g(e, 'position') if isinstance(g(e, 'position'), str) and not str(g(e, 'position')).isdigit() else \
                w.position_name(g(e, 'civ_id', 'civ'), g(e, 'position_id'), g(e, 'hfid', 'histfig'))
            if add:
                ap = H(g(e, 'appointer_hfid'))
                return '%s became %s of %s%s.' % (h, pos, ent or 'a group', (' at the appointment of ' + ap) if ap else '')
            return '%s ceased to be %s of %s.' % (h, pos, ent or 'a group')
        if link == 'prisoner':
            return ('%s was taken prisoner by %s.' if add else '%s escaped or was released by %s.') % (h, ent or 'a group')
        if link == 'slave':
            return ('%s was enslaved by %s.' if add else '%s was freed from slavery to %s.') % (h, ent or 'a group')
        if link == 'enemy':
            return ('%s became an enemy of %s.' if add else '%s was no longer an enemy of %s.') % (h, ent or 'a group')
        return ('%s joined %s.' if add else '%s left %s.') % (h, ent or 'a group')

    if t == 'add hf site link' or t == 'remove hf site link':
        h = H(g(e, 'histfig', 'hfid'))
        if not h:
            return None
        s = S(g(e, 'site_id', 'site'))
        st = w.structure_name(g(e, 'site_id', 'site'), g(e, 'structure'))
        lt = g(e, 'link_type') or ''
        add = t.startswith('add')
        place = ('%s in %s' % (st, s)) if st else s
        if lt == 'seat_of_power':
            return ('%s made %s %s seat of power.' if add else '%s abandoned %s as %s seat of power.') % (h, place, w.pro(ival(g(e, 'histfig', 'hfid')), 'pos'))
        if lt == 'occupation':
            return ('%s began working at %s.' if add else '%s stopped working at %s.') % (h, place)
        if lt == 'home_site_abstract_building':
            return ('%s took up residence at %s.' if add else '%s moved out of %s.') % (h, place)
        return ('%s became linked to %s.' if add else '%s left %s.') % (h, place)

    if t == 'hf simple battle event':
        a = H(g(e, 'group_1_hfid'), race=True) or 'someone'
        bs = [H(x, race=True) for x in as_list(e.get('group_2_hfid'))]
        b = join_names(bs) or 'someone'
        tmpl = BATTLE_SUB.get(str(e.get('subtype')), '{a} fought {b}')
        s = tmpl.format(a=a, b=b)
        return s[0].upper() + s[1:] + loc + '.'

    if t == 'add hf hf link' or t == 'remove hf hf link':
        a = H(g(e, 'hfid', 'hf')) or 'Someone'
        b = H(g(e, 'hfid_target', 'hf_target')) or 'someone'
        lt = g(e, 'link_type') or ''
        add = t.startswith('add')
        if lt == 'spouse':
            return ('%s married %s.' if add else '%s and %s divorced.') % (a, b)
        if lt == 'master':
            return ('%s became the master of %s.' if add else '%s stopped teaching %s.') % (a, b)
        if lt == 'apprentice':
            return ('%s became the apprentice of %s.' if add else '%s stopped being the apprentice of %s.') % (a, b)
        if lt == 'former_master':
            return '%s finished an apprenticeship under %s.' % (b, a) if add else None
        if lt == 'prisoner':
            return ('%s imprisoned %s.' if add else '%s released %s.') % (a, b)
        if lt == 'deity':
            return ('%s began worshipping %s.' if add else '%s stopped worshipping %s.') % (a, b)
        if not lt:
            return ('%s formed a bond with %s.' if add else '%s and %s parted ways.') % (a, b)
        return ('%s became %s of %s.' if add else '%s ceased to be %s of %s.') % (a, a_an(nice(lt)), b)

    if t == 'written content composed':
        h = H(g(e, 'hist_figure_id')) or 'Someone'
        wc = w.written.get(str(g(e, 'wc_id')), {})
        form = nice(wc.get('form') or wc.get('type') or 'work')
        c, who = str(g(e, 'circumstance') or ''), H(g(e, 'circumstance_id'))
        why = {'nightmare': ' after a nightmare', 'dream': ' after a dream',
               'pray to hf': (' after praying to ' + who) if who else ' after a prayer',
               'dream about hf': (' after dreaming of ' + who) if who else ' after a dream',
               'is entity subordinate': ''}.get(c, (' after ' + nice(c)) if c else '')
        hon = H(g(e, 'reason_id'))
        if g(e, 'reason') == 'glorify hf' and hon:
            why += (', to glorify ' if why else ' to glorify ') + hon
        return '%s wrote %s, %s%s%s.' % (h, w.W(g(e, 'wc_id')) or 'a work', a_an(form), loc, why)

    if t == 'creature devoured':
        eater = H(g(e, 'eater'), race=True) or 'a creature'
        vic = H(g(e, 'victim'), race=True)
        if not vic:
            r = g(e, 'race')
            vic = a_an((nice(g(e, 'caste')) + ' ' if g(e, 'caste') in ('male', 'female') else '') + nice(r)) if r else 'a creature'
        return '%s devoured %s%s.' % (eater[0].upper() + eater[1:], vic, loc)

    if t == 'hf wounded':
        a = H(g(e, 'wounder_hfid', 'wounder'), race=True) or 'someone'
        b = H(g(e, 'woundee_hfid', 'woundee'), race=True) or 'someone'
        s = wound_sentence(w, e, a, b) + loc + '.'
        return s[0].upper() + s[1:]

    if t in ('ceremony', 'performance', 'procession', 'competition'):
        civ = E(g(e, 'civ_id')) or 'a civilization'
        if t == 'competition':
            win = H(g(e, 'winner_hfid'))
            comps = [H(x) for x in as_list(e.get('competitor_hfid'))]
            s = '%s held a competition%s' % (civ, loc)
            if comps:
                s += ' between %s' % join_names(comps)
            if win:
                s += '; %s won' % win
            return s + '.'
        return '%s held a %s%s.' % (civ, t, loc)

    if t == 'item stolen':
        thief = H(g(e, 'histfig'))
        item = nice(g(e, 'item_type')) or 'an item'
        mat = nice(g(e, 'mat'))
        thing = a_an((mat + ' ' if mat else '') + item) if g(e, 'item_type') else 'an item'
        ent = E(g(e, 'entity'))
        verb = {'looted': 'looted', 'recovered': 'recovered'}.get(str(g(e, 'theft_method')), 'stole')
        s = '%s %s %s' % (thief or 'Someone', verb, thing)
        if ent:
            s += ' from %s' % ent
        s += loc + circumstance(w, e.get('p_circumstance'))
        stash = S(g(e, 'stash_site'))
        if stash:
            s += ' and brought it to %s' % stash
        return s + '.'

    if t == 'hf abducted':
        a = H(g(e, 'snatcher_hfid'), race=True) or 'someone'
        b = H(g(e, 'target_hfid'), race=True) or 'someone'
        s = '%s abducted %s%s.' % (a, b, loc)
        return s[0].upper() + s[1:]

    if t == 'created site':
        civ = E(g(e, 'civ_id')) or E(g(e, 'site_civ_id')) or 'Someone'
        b = H(g(e, 'builder_hfid'))
        s = S(g(e, 'site_id')) or 'a site'
        site = w.sites.get(str(g(e, 'site_id')), {})
        kind = nice(site.get('type', 'site'))
        return '%s founded %s (%s).' % (b or civ, s, kind)

    if t == 'created structure':
        b = H(g(e, 'builder_hfid', 'builder_hf')) or E(g(e, 'civ_id')) or E(g(e, 'site_civ_id')) or 'Someone'
        stn = w.structure_name(g(e, 'site_id'), g(e, 'structure_id', 'structure'))
        return '%s built %s in %s.' % (b, stn or 'a structure', S(g(e, 'site_id')) or 'a site')

    if t == 'razed structure':
        stn = w.structure_name(g(e, 'site_id'), g(e, 'structure_id'))
        return '%s razed %s in %s.' % (E(g(e, 'civ_id')) or 'Someone', stn or 'a structure', S(g(e, 'site_id')) or 'a site')

    if t == 'replaced structure':
        return '%s replaced a structure in %s.' % (E(g(e, 'civ_id')) or 'Someone', S(g(e, 'site_id')) or 'a site')

    if t == 'create entity position':
        h = H(g(e, 'histfig'))
        civ = E(g(e, 'civ')) or 'a group'
        pos = g(e, 'position') or 'a new position'
        r = str(g(e, 'reason') or '')
        reason = {'force': ' by force', 'threat_of_violence': ' under threat of violence',
                  'force_of_argument': ' by force of argument', 'wave_of_popular_support': ' on a wave of popular support',
                  'collaboration': ' through collaboration', 'as_a_matter_of_course': ' as a matter of course'}.get(
            r, (' by ' + nice(r)) if r else '')
        if not h:
            return 'The position of %s was created in %s%s.' % (pos, civ, reason)
        return '%s created the position of %s in %s%s.' % (h, pos, civ, reason)

    if t == 'assume identity':
        h = H(g(e, 'trickster_hfid', 'trickster')) or 'Someone'
        ident = w.identities.get(str(g(e, 'identity_id')), {})
        name = title(g(e, 'identity_name') or ident.get('name')) or 'a false name'
        tgt = E(g(e, 'target_enid', 'target'))
        guise = ' '.join(x for x in (nice(g(e, 'identity_caste')) if g(e, 'identity_caste') in ('male', 'female') else '',
                                     nice(g(e, 'identity_race'))) if x)
        own = w.fig_race(g(e, 'trickster_hfid', 'trickster'))
        as_ = (', posing as %s' % a_an(guise)) if guise and nice(g(e, 'identity_race')) != own else ''
        return '%s assumed the identity "%s"%s%s.' % (h, name, as_, (' to fool ' + tgt) if tgt else '')

    if t == 'artifact created':
        h = H(g(e, 'hist_figure_id', 'creator_hfid')) or 'Someone'
        a = A(g(e, 'artifact_id')) or 'an artifact'
        art = w.arts.get(str(g(e, 'artifact_id')), {})
        it = nice(art.get('item_type'))
        mat = nice(art.get('mat'))
        desc = (' (%s)' % a_an((mat + ' ' if mat else '') + it)) if it else ''
        why = circumstance(w, e.get('circumstance'))
        if str(g(e, 'reason')) in ('sanctify_hf', 'sanctify hf') and H(g(e, 'sanctify_hf')):
            why += ' to sanctify ' + H(g(e, 'sanctify_hf'))
        verb = 'named' if e.get('name_only') is not None else 'created'
        return '%s %s %s%s%s%s.' % (h, verb, a, desc, loc, why)

    if t in ('artifact stored', 'artifact possessed', 'artifact found', 'artifact recovered', 'artifact lost'):
        h = H(g(e, 'hist_figure_id'))
        a = A(g(e, 'artifact_id')) or 'an artifact'
        verb = {'artifact stored': 'stored', 'artifact possessed': 'claimed', 'artifact found': 'found',
                'artifact recovered': 'recovered', 'artifact lost': 'lost'}[t]
        if t == 'artifact lost':
            return '%s was lost%s.' % (a, loc)
        return '%s %s %s%s.' % (h or 'Someone', verb, a, loc)

    if t == 'artifact given':
        a = A(g(e, 'artifact_id')) or 'an artifact'
        giver = H(g(e, 'giver_hist_figure_id')) or E(g(e, 'giver_entity_id')) or 'Someone'
        rec = H(g(e, 'receiver_hist_figure_id')) or E(g(e, 'receiver_entity_id')) or 'someone'
        return '%s gave %s to %s.' % (giver, a, rec)

    if t == 'artifact claim formed':
        a = A(g(e, 'artifact_id')) or 'an artifact'
        who = H(g(e, 'hist_figure_id')) or E(g(e, 'entity_id')) or 'Someone'
        claim = nice(g(e, 'claim'))
        office = ''
        if ival(g(e, 'position_profile_id')) >= 0 and E(g(e, 'entity_id')) and H(g(e, 'hist_figure_id')):
            office = ', as %s of %s,' % (w.position_name(g(e, 'entity_id'), g(e, 'position_profile_id'), ival(g(e, 'hist_figure_id'))),
                                         E(g(e, 'entity_id')))
        return '%s%s laid claim to %s%s%s.' % (who, office, a, (' as ' + a_an(claim)) if claim else '',
                                               ' from afar' if g(e, 'circumstance') == 'from afar' else '')

    if t == 'artifact copied':
        a = A(g(e, 'artifact_id')) or 'an artifact'
        src, src_site = E(g(e, 'source_entity_id')), S(g(e, 'source_site_id'))
        frm = ''
        if src or src_site:
            frm = ' from %s held by %s%s' % ('the original' if e.get('from_original') is not None else 'a copy',
                                            src or 'others', (' in ' + src_site) if src_site else '')
            frm += ',' if S(g(e, 'dest_site_id')) else ''
        return '%s made a copy of %s%s%s.' % (E(g(e, 'dest_entity_id')) or 'Someone', a, frm,
                                             (' and brought it to ' + S(g(e, 'dest_site_id'))) if S(g(e, 'dest_site_id')) else '')

    if t == 'item stolen':
        pass

    if t == 'agreement formed':
        return None

    if t == 'regionpop incorporated into entity':
        n = g(e, 'pop_number_moved') or 'some'
        r = w.creature_by_index(g(e, 'pop_race'), plural=True)
        return '%s %s joined %s%s.' % (n, r, E(g(e, 'join_entity_id')) or 'a group', loc)

    if t == 'attacked site':
        att = E(g(e, 'attacker_civ_id')) or 'Someone'
        s = S(g(e, 'site_id')) or 'a site'
        gen = H(g(e, 'attacker_general_hfid'))
        dgen = H(g(e, 'defender_general_hfid'))
        out = '%s attacked %s' % (att, s)
        if E(g(e, 'defender_civ_id')):
            out += ', held by %s' % E(g(e, 'defender_civ_id'))
        if gen:
            out += '. %s led the attack' % gen
            if dgen:
                out += ' and %s led the defense' % dgen
        return out + '.'

    if t == 'field battle':
        att = E(g(e, 'attacker_civ_id')) or 'Someone'
        dfn = E(g(e, 'defender_civ_id')) or 'their enemies'
        gen = H(g(e, 'attacker_general_hfid'))
        dgen = H(g(e, 'defender_general_hfid'))
        out = '%s met %s in battle%s' % (att, dfn, loc)
        if gen:
            out += '. %s led the attack' % gen
            if dgen:
                out += ' and %s led the defense' % dgen
        return out + '.'

    if t in ('plundered site', 'destroyed site', 'site taken over', 'reclaim site', 'new site leader'):
        att = E(g(e, 'attacker_civ_id', 'civ_id')) or 'Someone'
        s = S(g(e, 'site_id')) or 'a site'
        if t == 'plundered site':
            return '%s plundered %s.' % (att, s)
        if t == 'destroyed site':
            return '%s destroyed %s.' % (att, s)
        if t == 'site taken over':
            return '%s took over %s, placing it under %s.' % (att, s, E(g(e, 'new_site_civ_id')) or 'new rule')
        if t == 'reclaim site':
            return '%s reclaimed %s.' % (att, s)
        lead = H(g(e, 'new_leader_hfid'))
        return '%s conquered %s%s.' % (att, s, ('; %s became its new leader' % lead) if lead else '')

    if t == 'hf attacked site':
        return '%s attacked %s.' % (H(g(e, 'attacker_hfid'), race=True) or 'Someone', S(g(e, 'site_id')) or 'a site')

    if t == 'hf destroyed site':
        return '%s ravaged %s.' % (H(g(e, 'attacker_hfid'), race=True) or 'Someone', S(g(e, 'site_id')) or 'a site')

    if t == 'site dispute':
        return '%s and %s fell into a dispute over %s.' % (
            E(g(e, 'entity_id_1')) or 'one group', E(g(e, 'entity_id_2')) or 'another', nice(g(e, 'dispute')) or 'something')

    if t == 'hf relationship denied':
        a = H(g(e, 'seeker_hfid')) or 'Someone'
        b = H(g(e, 'target_hfid')) or 'someone'
        rel = nice(g(e, 'relationship')) or 'a relationship'
        reason = nice(g(e, 'reason'))
        return '%s was refused as %s by %s%s.' % (a, a_an(rel), b, (', who ' + reason) if reason else '')

    if t == 'hf travel':
        grp = [H(x) for x in as_list(e.get('group_hfid'))]
        ret = e.get('return') is not None
        return '%s %s%s.' % (join_names(grp) or 'Someone', 'returned' if ret else 'journeyed',
                             (loc.replace(' in ', ' to ', 1) if ret else loc) or ' into the wilds')

    if t == 'hf new pet':
        grp = [H(x) for x in as_list(e.get('group_hfid', e.get('group')))]
        pets = ', '.join(nice(p) for p in as_list(e.get('pets'))) or 'a creature'
        return '%s tamed %s%s.' % (join_names(grp) or 'Someone', a_an(pets) if pets != 'a creature' else pets, loc)

    if t == 'hf equipment purchase':
        grp = [H(x) for x in as_list(e.get('group_hfid'))]
        return '%s purchased equipment%s.' % (join_names(grp) or 'Someone', loc)

    if t == 'agreement formed':
        return None

    if t == 'hf recruited unit type for entity':
        return '%s recruited %s for %s%s.' % (H(g(e, 'hfid')) or 'Someone', nice(g(e, 'unit_type')) + 's',
                                              E(g(e, 'entity_id')) or 'a group', loc)

    if t == 'hfs formed reputation relationship':
        a, b = H(g(e, 'hfid1')) or 'Someone', H(g(e, 'hfid2')) or 'someone'
        return '%s came to see %s as %s%s.' % (b, a, a_an(nice(g(e, 'hf_rep_1_of_2')) or 'an acquaintance'), loc)

    if t == 'hfs formed intrigue relationship':
        a, b = H(g(e, 'corruptor_hfid')) or 'Someone', H(g(e, 'target_hfid')) or 'someone'
        s = '%s drew %s into a web of intrigue%s, posing as %s %s' % (
            a, b, loc, w.pro(ival(g(e, 'corruptor_hfid')), 'pos'),
            {'possibly unknown director': 'hidden master'}.get(str(g(e, 'corruptor_seen_as')), nice(g(e, 'corruptor_seen_as')) or 'ally'))
        tpos = w.pro(ival(g(e, 'target_hfid')), 'pos') if H(g(e, 'target_hfid')) else 'their'
        how = INTRIGUE_METHOD.get(str(g(e, 'method')), nice(g(e, 'method')))
        helped, hindered = sway(e, a)
        if how:
            s += '. It took %s' % how
            if helped:
                s += ', and %s %s won out' % (b + "'s", join_names(helped))
            if hindered:
                s += (', despite %s %s' % (b + "'s", join_names(hindered))) if not helped else (' over %s %s' % (tpos, join_names(hindered)))
        elif helped:
            s += ', playing on %s %s' % (b + "'s", join_names(helped))
        lure = H(g(e, 'lure_hfid'))
        if lure:
            s += ', with %s as the lure' % lure
        return s + '.'

    if t == 'failed intrigue corruption':
        a, b = H(g(e, 'corruptor_hfid')) or 'Someone', H(g(e, 'target_hfid')) or 'someone'
        pos = w.pro(ival(g(e, 'corruptor_hfid')), 'pos') if H(g(e, 'corruptor_hfid')) else 'their'
        act = {'bribe official': 'get %s to take bribes', 'induce to embezzle': 'talk %s into embezzling',
               'corrupt in place': 'turn %s into a secret agent', 'bring into network': 'draw %s into ' + pos + ' network'}.get(
            str(g(e, 'action')), 'corrupt %s')
        how = INTRIGUE_METHOD.get(str(g(e, 'method')), nice(g(e, 'method')))
        s = '%s tried to %s%s%s' % (a, act % b, loc, (', using ' + how) if how else '')
        lure = H(g(e, 'lure_hfid'))
        if lure:
            s += ' and %s as the lure' % lure
        helped, hindered = sway(e, a)
        if hindered:
            s += ', but %s %s undid the attempt' % (b + "'s", join_names(hindered))
            if helped:
                s += ', for all %s %s' % (w.pro(ival(g(e, 'target_hfid')), 'pos') if H(g(e, 'target_hfid')) else 'their', join_names(helped))
            return s + '.'
        return s + ', but failed.'

    if t == 'hf convicted':
        h = H(g(e, 'convicted_hfid')) or 'Someone'
        crime = nice(g(e, 'crime')) or 'a crime'
        ent = E(g(e, 'convicter_enid'))
        out = '%s was %sconvicted of %s%s' % (h, 'wrongly ' if e.get('wrongful_conviction') is not None else '', crime,
                                              (' by ' + ent) if ent else '')
        framer, fooled = H(g(e, 'framer_hfid')), H(g(e, 'fooled_hfid'))
        frame = ('; %s had framed %s%s' % (framer, w.pro(ival(g(e, 'convicted_hfid')), 'obj'),
                                           (', fooling ' + fooled) if fooled else '')) if framer else ''
        m = ival(g(e, 'prison_months'), 0)
        if m:
            out += ' and sentenced to %s in prison' % (('%d years' % (m // 12)) if m >= 24 else '%d months' % m)
        if e.get('death_penalty') is not None:
            out += ' and sentenced to death'
        if e.get('exiled') is not None:
            out += ' and exiled'
        if e.get('beating') is not None:
            out += ' and beaten'
        return out + frame + '.'

    if t == 'failed frame attempt':
        fooled, court = H(g(e, 'fooled_hfid')), E(g(e, 'convicter_enid'))
        return '%s tried to frame %s for %s%s, but failed.' % (
            H(g(e, 'framer_hfid')) or 'Someone', H(g(e, 'target_hfid')) or 'someone', nice(g(e, 'crime')) or 'a crime',
            (' by fooling %s%s' % (fooled, (' of ' + court) if court else '')) if fooled else (' before ' + court) if court else '')

    if t == 'hf gains secret goal':
        return '%s became obsessed with %s.' % (H(g(e, 'hfid')) or 'Someone', nice(g(e, 'secret_goal')) or 'a secret goal')

    if t == 'hf learns secret':
        a = H(g(e, 'student_hfid', 'student')) or 'Someone'
        secret = g(e, 'secret_text') or nice(g(e, 'interaction'))
        src = H(g(e, 'teacher_hfid', 'teacher')) or A(g(e, 'artifact_id', 'artifact'))
        return '%s learned %s%s.' % (a, secret or 'a secret', (' from ' + src) if src else '')

    if t == 'knowledge discovered':
        k = nice(g(e, 'knowledge')).split(':')
        what = k[-1] if k else 'something'
        field = k[0] if len(k) > 1 else ''
        return '%s %s %s%s.' % (H(g(e, 'hfid')) or 'Someone', 'first discovered' if e.get('first') is not None else 'discovered',
                                what, (' (%s)' % field) if field else '')

    if t == 'entity alliance formed':
        return '%s and %s formed an alliance.' % (E(g(e, 'initiating_enid')) or 'One group', E(g(e, 'joining_enid')) or 'another')

    if t in ('peace accepted', 'peace rejected'):
        a, b = E(g(e, 'source')) or 'One side', E(g(e, 'destination')) or 'the other'
        if t == 'peace accepted':
            return '%s and %s made peace.' % (a, b)
        return '%s refused a peace offer from %s.' % (b, a)

    if t == 'entity created':
        return '%s was founded%s.' % (E(g(e, 'entity_id')) or 'A new group', loc)

    if t == 'entity dissolved':
        return '%s dissolved%s.' % (E(g(e, 'entity_id')) or 'A group', (' after ' + nice(g(e, 'reason'))) if g(e, 'reason') else '')

    if t == 'entity overthrown':
        ent = E(g(e, 'entity_id')) or 'a group'
        over = H(g(e, 'overthrown_hfid')) or 'its ruler'
        taker = H(g(e, 'pos_taker_hfid'))
        cons = [H(x) for x in as_list(e.get('conspirator_hfid')) if str(x) != str(g(e, 'pos_taker_hfid'))]
        s = '%s was overthrown as ruler of %s' % (over, ent)
        if taker:
            s += '; %s seized power' % taker
        if cons:
            s += ' with the help of %s' % join_names(cons)
        return s + '.'

    if t == 'entity incorporated':
        return '%s was absorbed into %s.' % (E(g(e, 'joiner_entity_id')) or 'A group', E(g(e, 'joined_entity_id')) or 'another')

    if t == 'entity persecuted':
        p = H(g(e, 'persecutor_hfid')) or E(g(e, 'persecutor_enid')) or 'Someone'
        tgt = E(g(e, 'target_enid')) or 'a group'
        exp = [x for x in (H(x) for x in as_list(e.get('expelled_hfid'))) if x]
        s = '%s persecuted %s%s' % (p, tgt, loc)
        did = []
        if exp:
            did.append('expelling %s' % join_names(exp))
        took = [x for x in (H(x) for x in as_list(e.get('property_confiscated_from_hfid'))) if x]
        if took:
            did.append('seizing the property of %s' % join_names(took))
        n = ival(g(e, 'shrine_amount_destroyed'), 0)
        if n > 0:
            did.append('destroying %s' % ('a shrine' if n == 1 else '%d shrines' % n))
        st = w.structure_name(g(e, 'site_id'), g(e, 'destroyed_structure_id')) if ival(g(e, 'destroyed_structure_id')) >= 0 else None
        if st:
            did.append('tearing down ' + st)
        if did:
            s += ', ' + join_names(did)
        return s + '.'

    if t == 'entity relocate':
        return '%s relocated%s.' % (E(g(e, 'entity_id')) or 'A group', loc.replace(' in ', ' to ', 1))

    if t == 'entity primary criminals':
        return '%s became the primary criminal organization%s.' % (E(g(e, 'entity_id')) or 'A group', loc)

    if t == 'entity law':
        add, rem = nice(g(e, 'law_add')), nice(g(e, 'law_remove'))
        h = H(g(e, 'hist_figure_id')) or 'Someone'
        ent = E(g(e, 'entity_id')) or 'a group'
        if add:
            return '%s laid down %s laws in %s.' % (h, add, ent)
        return '%s repealed the %s laws of %s.' % (h, rem or 'old', ent)

    if t == 'entity breach feature layer':
        return '%s broke through into the caverns below %s.' % (E(g(e, 'civ_entity_id')) or 'Someone', S(g(e, 'site_id')) or 'their home')

    if t == 'gamble':
        h = H(g(e, 'gambler_hfid')) or 'Someone'
        d = ival(g(e, 'new_account'), 0) - ival(g(e, 'old_account'), 0)
        return '%s gambled%s and %s %d coins.' % (h, loc, 'won' if d >= 0 else 'lost', abs(d))

    if t == 'change hf body state':
        if 'entombed' in str(g(e, 'body_state')):
            stn = w.structure_name(g(e, 'site_id'), g(e, 'structure_id'))
            return '%s was entombed%s%s.' % (H(g(e, 'hfid')) or 'Someone', (' in ' + stn) if stn else '',
                                             (' at ' + S(g(e, 'site_id'))) if S(g(e, 'site_id')) else '')
        return '%s was %s%s.' % (H(g(e, 'hfid')) or 'Someone', nice(g(e, 'body_state')) or 'laid to rest', loc.replace(' in ', ' at ', 1) if 'entombed' in str(g(e, 'body_state')) else loc)

    if t == 'body abused':
        bodies = [H(x) for x in as_list(e.get('bodies'))]
        ab = nice(g(e, 'abuse_type'))
        pile = nice(g(e, 'pile_type'))
        who = E(g(e, 'civ')) or H(g(e, 'histfig')) or 'Someone'
        verb = {'piled': 'piled the bodies of %s into %s' % (join_names(bodies) or 'the dead', a_an(pile) if pile else 'a heap'),
                'impaled': 'impaled the bodies of %s' % (join_names(bodies) or 'the dead'),
                'hung': 'hung the bodies of %s' % (join_names(bodies) or 'the dead'),
                'flayed': 'flayed the bodies of %s' % (join_names(bodies) or 'the dead'),
                'mutilated': 'mutilated the bodies of %s' % (join_names(bodies) or 'the dead'),
                'animated': 'raised the bodies of %s from death' % (join_names(bodies) or 'the dead')}.get(
            ab, 'desecrated the bodies of %s' % (join_names(bodies) or 'the dead'))
        return '%s %s%s.' % (who, verb, loc)

    if t == 'changed creature type':
        a = H(g(e, 'changer_hfid', 'changer'), race=True) or 'Something'
        b = H(g(e, 'changee_hfid', 'changee')) or 'someone'
        old = nice(g(e, 'p_old_race')) or w.race_name(g(e, 'old_race'))
        new = nice(g(e, 'p_new_race')) or w.race_name(g(e, 'new_race'))
        return '%s transformed %s from %s into %s.' % (a[0].upper() + a[1:], b, a_an(old), a_an(new))

    if t == 'hf revived':
        a = H(g(e, 'actor_hfid'))
        return '%s rose from death%s%s.' % (H(g(e, 'hfid'), race=True) or 'Someone', (' at the hand of ' + a) if a else '', loc)

    if t == 'hf reunion':
        a = H(g(e, 'group_1_hfid')) or 'Someone'
        b = join_names([H(x) for x in as_list(e.get('group_2_hfid'))]) or 'their kin'
        return '%s was reunited with %s%s.' % (a, b, loc)

    if t == 'hf confronted':
        h = H(g(e, 'hfid')) or 'Someone'
        why = join_names([{'ageless': 'for never growing older', 'murder': 'over a murder'}.get(str(r), 'over ' + nice(r))
                          for r in as_list(e.get('reason')) if r])
        return '%s aroused %s%s%s.' % (h, nice(g(e, 'situation')) or 'suspicion', (' ' + why) if why else '', loc)

    if t == 'hf interrogated':
        tgt, tid = H(g(e, 'target_hfid')) or 'Someone', ival(g(e, 'target_hfid'))
        who = H(g(e, 'interrogator_hfid'))
        ent = E(g(e, 'arresting_enid'))
        s = '%s was %s%s' % (tgt, 'recognized and arrested' if e.get('wanted_and_recognized') is not None else 'arrested',
                             (' by ' + ent) if ent else '')
        named = [H(x) for x in as_list(e.get('implicated_hfid'))]
        named = [x for x in named if x]
        he = w.pro(tid, 'sub') if H(g(e, 'target_hfid')) else 'they'
        if named:
            s += '. Under interrogation%s, %s named %s' % ((' by ' + who) if who else '', he, join_names(named))
        elif e.get('held_firm_in_interrogation') is not None:
            s += '. Despite being interrogated%s, %s revealed nothing' % ((' by ' + who) if who else '', he)
        elif who:
            s += ' and interrogated by %s' % who
        return s + '.'

    if t == 'hf does interaction':
        doer = H(g(e, 'doer_hfid', 'doer')) or 'Someone'
        tgt = H(g(e, 'target_hfid', 'target')) or 'someone'
        act = str(g(e, 'interaction_action') or '').strip()
        if act and loc:  # the place leads, so it isn't read as part of the curse ("...every full moon in X")
            verb, _, rest = act.partition(' ')
            sep = ', ' if rest.split(' ', 1)[0].endswith('ing') else ' '
            return 'In %s, %s %s %s%s.' % (loc[len(' in '):], doer, verb, tgt, (sep + rest) if rest else '')
        if act:
            # DF phrases these as "cursed to prowl the night..." / "bit passing on the ... curse": the target goes after the verb
            verb, _, rest = act.partition(' ')
            if rest.split(' ', 1)[0].endswith('ing'):
                rest = ', ' + rest
            elif rest:
                rest = ' ' + rest
            return '%s %s %s%s%s.' % (doer, verb, tgt, rest, loc)
        kind = str(g(e, 'interaction') or '').upper()
        verb = 'bit' if 'BITE' in kind else 'cursed' if 'CURSE' in kind else 'worked a power upon'
        return '%s %s %s%s.' % (doer, verb, tgt, loc)

    if t == 'hf profaned structure':
        h = H(g(e, 'hist_fig_id', 'histfig')) or 'Someone'
        stn = w.structure_name(g(e, 'site_id', 'site'), g(e, 'structure_id', 'structure'))
        s = S(g(e, 'site_id', 'site'))
        return '%s profaned %s%s.' % (h, stn or 'a holy place', (' in ' + s) if s else '')

    if t == 'modified building':
        h = H(g(e, 'modifier_hfid')) or 'Someone'
        stn = w.structure_name(g(e, 'site_id'), g(e, 'structure_id')) or 'a building'
        s = S(g(e, 'site_id'))
        at = (' in ' + s) if s else ''
        mod = nice(g(e, 'modification'))
        if mod == 'improved fortifications':
            return '%s improved the fortifications of %s%s.' % (h, stn, at)
        return '%s added %s to %s%s.' % (h, a_an(mod) if mod else 'a new wing', stn, at)

    if t == 'hf viewed artifact':
        return '%s viewed %s%s.' % (H(g(e, 'hist_fig_id', 'histfig')) or 'Someone', A(g(e, 'artifact_id')) or 'an artifact', loc)

    if t == 'holy city declaration':
        return '%s declared %s a holy city.' % (E(g(e, 'religion_id')) or 'A religion', S(g(e, 'site_id')) or 'a site')

    if t == 'hf preach':
        return '%s preached%s, setting %s against %s.' % (H(g(e, 'speaker_hfid')) or 'Someone',
                                                          (' in ' + S(g(e, 'site_hfid'))) if S(g(e, 'site_hfid')) else '',
                                                          E(g(e, 'entity_1')) or 'one group', E(g(e, 'entity_2')) or 'another')

    if t == 'hf prayed inside structure':
        stn = w.structure_name(g(e, 'site_id'), g(e, 'structure_id'))
        return '%s prayed inside %s%s.' % (H(g(e, 'hist_fig_id', 'histfig')) or 'Someone', stn or 'a temple',
                                           (' in ' + S(g(e, 'site_id'))) if S(g(e, 'site_id')) else '')

    if t in ('musical form created', 'dance form created', 'poetic form created'):
        kind = t.split()[0]
        fk = {'musical': 'musical_forms', 'dance': 'dance_forms', 'poetic': 'poetic_forms'}[kind]
        f = w.forms[fk].get(str(g(e, 'form_id')), {})
        name = title(f.get('name')) or 'a new form'
        return '%s devised the %s form "%s"%s.' % (H(g(e, 'hist_figure_id')) or 'Someone', kind, name, loc)

    if t == 'add hf entity honor':
        return '%s received an honor from %s.' % (H(g(e, 'hfid')) or 'Someone', E(g(e, 'entity_id')) or 'a group')

    if t == 'trade':
        shift = ival(g(e, 'account_shift'), 0)
        gain = (', gaining {:,} on the venture'.format(shift)) if shift > 0 else (', losing {:,} on the venture'.format(-shift)) if shift < 0 else ''
        return '%s traded goods from %s to %s%s.' % (H(g(e, 'trader_hfid')) or E(g(e, 'trader_entity_id')) or 'Someone',
                                                     S(g(e, 'source_site_id')) or 'afar', S(g(e, 'dest_site_id')) or 'elsewhere', gain)

    if t == 'building profile acquired':
        how = 'inherited' if e.get('inherited') is not None else 'rebuilt' if e.get('rebuilt_ruined') is not None else 'acquired'
        return '%s %s a property%s.' % (H(g(e, 'acquirer_hfid')) or 'Someone', how, loc)

    if t == 'created world construction':
        wc = w.wcons.get(str(g(e, 'wcid')), {})
        name = title(wc.get('name')) or 'a great work'
        return '%s built %s%s between %s and %s.' % (E(g(e, 'civ_id')) or 'Someone', name,
                                                    (' (%s)' % nice(wc.get('type'))) if wc.get('type') else '',
                                                    S(g(e, 'site_id1')) or 'one place', S(g(e, 'site_id2')) or 'another')

    if t == 'entity equipment purchase':
        return None

    # fallback for event types this reader doesn't know yet: say plainly what was recorded, not a raw type name
    actors = [H(v) for k, v in e.items() if 'hfid' in k and not isinstance(v, (list, dict))]
    actors = [a for a in actors if a]
    what = re.sub(r'^hfs? ', '', t) or 'event'
    return '%s took part in an event recorded as "%s"%s.' % (join_names(actors) or 'Someone', what, loc)


def birth_sentence(w, hid, f):
    if ival(f.get('birth_year')) < 1:
        return None
    par = {}
    for l in as_list(f.get('hf_link')):
        if isinstance(l, dict) and l.get('link_type') in ('mother', 'father') and str(l.get('hfid')) in w.figs:
            par.setdefault(l.get('link_type'), w.H(l.get('hfid')))
    if not par:
        return None
    kid = {'f': 'daughter', 'm': 'son'}.get(w.fig_sex(hid), 'child')
    who = join_names([par[k] for k in ('mother', 'father') if k in par])
    return '%s was born, a %s of %s.' % (w.H(hid), kid, who)


def rel_sentence(w, r):
    a, b = w.H(r.get('source_hf')), w.H(r.get('target_hf'))
    if not a or not b:
        return None
    v = REL.get(r.get('relationship'), 'formed a bond (%s)' % nice(r.get('relationship')))
    if r.get('relationship') in ('jealous_obsession',):
        return '%s developed a jealous obsession with %s.' % (a, b)
    if 'grudge' in str(r.get('relationship')):
        return '%s %s against %s.' % (a, v, b)
    return '%s and %s %s.' % (a, b, v)


# ----------------------------------------------------------------------------
# 5. Indexing events against the things they mention
# ----------------------------------------------------------------------------

TOKEN = re.compile(r'\{([hseacw]):(-?\d+)\}')


def index_text(text):
    return set((m.group(1), int(m.group(2))) for m in TOKEN.finditer(text))


# ----------------------------------------------------------------------------
# 6. Summaries (the "who were they" paragraphs)
# ----------------------------------------------------------------------------

def age_str(b, d, now):
    b, d = ival(b, None), ival(d, None)
    if b is None:
        return ''
    end = d if d is not None and d >= 0 else now
    a = end - b
    return a


GOALS = {'rule the world': 'ruling the world', 'immortality': 'immortality', 'start a family': 'starting a family',
         'make a great discovery': 'making a great discovery', 'create a great work of art': 'creating a great work of art',
         'craft a masterwork': 'crafting a masterwork', 'bring peace to the world': 'bringing peace to the world',
         'become a legendary warrior': 'becoming a legendary warrior', 'master a skill': 'mastering a skill',
         'fall in love': 'falling in love', 'see the great natural sites': 'seeing the great natural sites',
         'maintain entity status': 'keeping their standing',
         'attain rank in society': 'rising in society', 'bathe world in chaos': 'bathing the world in chaos'}
SKILLS = {'CUTGEM': 'gem cutting', 'ENCRUSTGEM': 'gem setting', 'GELD': 'gelding', 'LYING': 'lying',
          'JUDGING_INTENT': 'judging intent', 'SITUATIONAL_AWARENESS': 'situational awareness',
          'MELEE_COMBAT': 'fighting', 'RANGED_COMBAT': 'archery', 'WRESTLING': 'wrestling', 'BITE': 'biting',
          'GRASP_STRIKE': 'striking', 'STANCE_STRIKE': 'kicking', 'DODGING': 'dodging', 'WRITING': 'writing',
          'POETRY': 'poetry', 'SPEAKING': 'oratory', 'PROSE': 'prose', 'MUSIC': 'music'}


def uniq(xs):
    out = []
    for x in xs:
        if x and x not in out:
            out.append(x)
    return out


def death_sentence(w, hid):
    """'In late autumn of 74, he was struck down by X with Y in Z, during the Battle of W.' or None."""
    idx = getattr(w, '_death_idx', None)
    if idx is None:
        idx = w._death_idx = {}
        for eid, e in w.events.items():
            if e.get('type') == 'hf died':
                idx.setdefault(str(g(e, 'hfid', 'victim_hf')), (eid, e))
    if str(hid) not in idx:
        return None
    eid, e = idx[str(hid)]
    he, his = w.pro(hid), w.pro(hid, 'pos')
    cause = g(e, 'cause', 'death_cause') or ''
    verb = DEATH.get(cause, DEATH.get(cause.replace('_', ' '), 'died (%s)' % nice(cause) if cause else 'died'))
    verb = verb.replace('their', his)
    w._now = (ival(e.get('year')), ival(e.get('seconds72')))
    slayer = w.H(g(e, 'slayer_hfid', 'slayer_hf'), race=True)
    w._now = None
    if not slayer and g(e, 'slayer_race'):
        slayer = a_an(w.race_name(e.get('slayer_race')))
    art = g(e, 'artifact_id')
    if slayer and art and ival(art) >= 0 and w.A(art):
        slayer += ' with ' + w.A(art)
    by = (' by ' + slayer) if slayer and verb.startswith('was') else (', killed by ' + slayer) if slayer else ''
    rank = {'battle': 0, 'duel': 1, 'beast attack': 2, 'site conquered': 3, 'abduction': 4, 'war': 5}
    cols = sorted((c for c in w._ev_cols.get(str(eid), []) if w.cols[c].get('type') in rank
                   and (w.cols[c].get('type') != 'beast attack' or w.cols[c].get('name'))),   # an unnamed rampage only repeats who and where
                  key=lambda c: rank[w.cols[c].get('type')])
    during = (', during ' + w.C(cols[0])) if cols and w.C(cols[0]) else ''
    season = when(e.get('year'), e.get('seconds72'))      # the blurb already gives the year
    season = season.rsplit(' of ', 1)[0] + ', ' if ' of ' in season else ''
    s = '%s%s %s%s%s%s.' % (season, he, verb, by, where(w, e), during)
    return s[0].upper() + s[1:]


def fig_summary(w, hid, f, kills, held):
    name = w.fig_name(hid)
    race = w.fig_race(hid)
    sex = w.fig_sex(hid)
    sexw = {'m': 'male ', 'f': 'female ', 'n': ''}[sex]
    He = w.pro(hid).capitalize()
    his = w.pro(hid, 'pos')
    b, d = ival(f.get('birth_year')), ival(f.get('death_year'))
    parts = []
    assoc = nice(f.get('associated_type'))
    job = '' if assoc in ('standard', '', 'child', 'baby') else ' ' + assoc
    if f.get('deity') is not None or (f.get('sphere') and assoc in ('standard', '')):
        spheres = as_list(f.get('sphere'))
        if f.get('deity') is not None:
            first = '%s is a deity' % name
        else:
            first = '%s is %s %s%s' % (name, a_an(sexw + race).split(' ')[0], sexw, race)
        if spheres:
            first += ', associated with %s' % join_names(spheres)
        parts.append(first + '.')
    else:
        born = ('born in %d' % b) if b > -1000 else 'of unknown birth' if b == -1 else 'ancient beyond reckoning'
        if b < -1:
            born = 'born in the year %d, before recorded history' % b if b > -1000 else 'ancient beyond reckoning'
        alive = d < 0
        tf = w.transforms.get(str(hid))
        if tf:
            # born one thing, made into another: say so in order
            when_b = born.replace('born ', ' ', 1) if born.startswith('born ') else ', ' + born
            parts.append('%s was born %s%s.' % (name, a_an(sexw + tf[0][2] + job), when_b))
            for y, s72, old, new, by in tf:
                byw = (' by the %s {h:%d}' % (w.fig_race(by, (y, s72)), by)) if str(by) in w.figs else ''
                parts.append('In %d, %s was transformed into %s%s.' % (y, w.pro(hid), a_an(new), byw))
            if alive:
                a = w.last_year - b if b > -1000 else None
                if a is not None:
                    parts.append('%s is %d years old as the chronicle ends.' % (He, a))
            else:
                a = d - b if b > -1000 else None
                parts.append('%s died in %d%s.' % (He, d, (' at the age of %d' % a) if a is not None else ''))
                how = death_sentence(w, hid)
                if how:
                    parts.append(how)
        elif alive:
            a = w.last_year - b if b > -1000 else None
            parts.append('%s is %s%s, %s%s.' % (name, a_an(sexw + race + job), '', born,
                                                (' and is %d years old as the chronicle ends' % a) if a is not None and b > -1000 else ''))
        else:
            a = d - b if b > -1000 else None
            parts.append('%s was %s, %s, and died in %d%s.' % (name, a_an(sexw + race + job), born, d,
                                                              (' at the age of %d' % a) if a is not None else ''))
            how = death_sentence(w, hid)
            if how:
                parts.append(how)
        if f.get('sphere'):
            parts.append('%s is associated with %s.' % (He, join_names(as_list(f.get('sphere')))))
    # family
    links = collections.defaultdict(list)
    for l in as_list(f.get('hf_link')):
        if isinstance(l, dict):
            links[l.get('link_type')].append(l)
    par = [w.H(l['hfid']) for l in links['mother'] + links['father']]
    par = [p for p in par if p]
    if par:
        parts.append('%s was the child of %s.' % (He, join_names(par)))
    sp = [w.H(l['hfid']) for l in links['spouse']]
    if [s for s in sp if s]:
        parts.append('%s %s married to %s.' % (He, 'was' if d >= 0 else 'is', join_names([s for s in sp if s])))
    old = uniq([w.H(l['hfid']) for l in links['former spouse'] + links['deceased spouse']])
    if [s for s in old if s]:
        parts.append('%s had previously been married to %s.' % (He, join_names([s for s in old if s])))
    kids = uniq([w.H(l['hfid']) for l in links['child']])
    kids = [k for k in kids if k]
    if kids:
        parts.append('%s had %d %s: %s.' % (He, len(kids), 'child' if len(kids) == 1 else 'children', join_names(kids)))
    if links['master']:
        m = [w.H(l['hfid']) for l in links['master']]
        parts.append('%s trained under %s.' % (He, join_names([x for x in m if x])))
    # worship
    deities = sorted(links['deity'], key=lambda l: -ival(l.get('link_strength'), 0))
    dn = [w.H(l['hfid']) for l in deities[:3]]
    dn = [x for x in dn if x]
    if dn and f.get('deity') is None:
        parts.append('%s %s %s.' % (He, 'worshipped' if d >= 0 else 'worships', join_names(dn) if len(dn) == 1 else
                                    dn[0] + ' above all' + (', and also ' + join_names(dn[1:]) if len(dn) > 1 else '')))
    # positions
    pos = []
    for pl in as_list(f.get('entity_position_link')):
        if isinstance(pl, dict):
            pos.append('%s of %s since %s' % (w.position_name(pl.get('entity_id'), pl.get('position_profile_id'), hid),
                                              w.E(pl.get('entity_id')) or 'a group', pl.get('start_year')))
    for pl in as_list(f.get('entity_former_position_link')):
        if isinstance(pl, dict):
            pos.append('%s of %s from %s to %s' % (w.position_name(pl.get('entity_id'), pl.get('position_profile_id'), hid),
                                                   w.E(pl.get('entity_id')) or 'a group', pl.get('start_year'), pl.get('end_year')))
    if pos:
        parts.append('%s served as %s.' % (He, join_names(pos)))
    mem = [w.E(l.get('entity_id')) for l in as_list(f.get('entity_link')) if isinstance(l, dict) and l.get('link_type') == 'member']
    mem = [m for m in mem if m]
    if mem:
        parts.append('%s %s a member of %s.' % (He, 'was' if d >= 0 else 'is', join_names(mem)))
    goals = [GOALS.get(nice(x), nice(x)) for x in as_list(f.get('goal')) if x is not True]
    if goals:
        parts.append('%s %s of %s.' % (He, 'dreamed' if d >= 0 else 'dreams', join_names(goals)))
    if f.get('active_interaction') is not None or f.get('interaction_knowledge') is not None:
        ints = ' '.join(str(x) for x in as_list(f.get('active_interaction')) + as_list(f.get('interaction_knowledge')))
        if 'SECRET' in ints:
            parts.append('%s knew the secrets of life and death.' % He)
        elif 'CURSE' in ints or 'WEREBEAST' in ints or 'VAMPIRE' in ints:
            parts.append('%s bore a curse.' % He)
    # identities
    ids = [w.identities.get(str(i), {}).get('name') for i in as_list(f.get('used_identity_id')) + as_list(f.get('current_identity_id'))]
    ids = [title(i) for i in ids if i]
    if ids:
        parts.append('%s went by the false %s %s.' % (He, 'name' if len(set(ids)) == 1 else 'names',
                                                      join_names(['"%s"' % i for i in sorted(set(ids))])))
    homes = fig_homes(w, hid, f, d < 0)
    if homes:
        parts.append(homes)
    # skills
    sk = sorted([(ival(s.get('total_ip'), 0), s.get('skill')) for s in as_list(f.get('hf_skill')) if isinstance(s, dict)], reverse=True)
    if sk and sk[0][0] >= 5000:
        top = [SKILLS.get(str(s[1]), nice(s[1])) for s in sk[:3] if s[0] >= 3000]
        parts.append('%s was most skilled at %s.' % (He, join_names(top)))
    if kills:
        parts.append('%s slew %d %s.' % (He, kills, 'foe' if kills == 1 else 'foes'))
    if held:
        parts.append('%s held %s.' % (He, join_names(held)))
    pets = [nice(p) for p in as_list(f.get('journey_pet'))]
    if pets:
        parts.append('%s traveled with %s.' % (He, join_names([a_an(p) for p in pets])))
    return ' '.join(parts)


# ---- residents and losses over time, for site and realm pages ----
# The export has no population history (sites have no counts at all; realms get one count at the end), so this
# follows what is dated: recorded figures settling in and leaving a site, or joining and leaving a realm; deaths;
# soldiers lost in battle; peoples who arrived; and attacks, raids and conquests.
BLOW = {'attacked site': 'attacked', 'plundered site': 'plundered', 'destroyed site': 'destroyed',
        'site taken over': 'taken over', 'new site leader': 'conquered', 'hf attacked site': 'attacked by a beast',
        'hf destroyed site': 'ravaged by a beast', 'reclaim site': 'reclaimed'}


def populations(w):
    if getattr(w, '_pops_cache', None):
        return w._pops_cache
    last = w.last_year
    evs = sorted(w.events.values(), key=lambda e: (ival(e.get('year')), ival(e.get('seconds72')), ival(e.get('id'))))
    death = {h: ival(f.get('death_year')) for h, f in w.figs.items()}
    res = collections.defaultdict(lambda: collections.Counter())      # site -> year -> residents
    mem = collections.defaultdict(lambda: collections.Counter())      # realm -> year -> members
    died = {'s': collections.defaultdict(collections.Counter), 'e': collections.defaultdict(collections.Counter)}
    fell = {'s': collections.defaultdict(collections.Counter), 'e': collections.defaultdict(collections.Counter)}
    came = {'s': collections.defaultdict(collections.Counter), 'e': collections.defaultdict(collections.Counter)}
    blows = {'s': collections.defaultdict(list), 'e': collections.defaultdict(list)}

    def span(counter, start, end):
        for y in range(max(start, 1), (end if end is not None and end >= 0 else last + 1)):
            counter[y] += 1

    # where each figure lived: from settling somewhere until the next move or death
    home = {}
    member_since = collections.defaultdict(dict)
    for e in evs:
        t, y = e.get('type'), ival(e.get('year'))
        if t == 'change hf state':
            h = str(g(e, 'hfid'))
            st = e.get('state')
            if st == 'visiting':
                continue
            if h in home:
                s0, y0 = home.pop(h)
                span(res[s0], y0, y)
            sid = ival(g(e, 'site_id'))
            if st == 'settled' and sid >= 0:
                home[h] = (str(sid), y)
        elif t in ('add hf entity link', 'remove hf entity link') and e.get('link_type') == 'member':
            h, en = str(g(e, 'hfid', 'histfig')), str(g(e, 'civ_id', 'civ'))
            if t.startswith('add'):
                member_since[h].setdefault(en, y)
            elif en in member_since[h]:
                span(mem[en], member_since[h].pop(en), y)
                member_since[h][en + ':done'] = y
        elif t == 'hf died':
            h = str(g(e, 'hfid', 'victim_hf'))
            sid = ival(g(e, 'site_id', 'site'))
            if sid >= 0:
                died['s'][str(sid)][y] += 1
            for l in as_list(w.figs.get(h, {}).get('entity_link')):
                if isinstance(l, dict) and l.get('link_type') in ('member', 'former member'):
                    died['e'][str(l.get('entity_id'))][y] += 1
        elif t == 'regionpop incorporated into entity':
            n = ival(g(e, 'pop_number_moved'), 0)
            if ival(g(e, 'site_id')) >= 0:
                came['s'][str(g(e, 'site_id'))][y] += n
            if ival(g(e, 'join_entity_id')) >= 0:
                came['e'][str(g(e, 'join_entity_id'))][y] += n
        if t in BLOW and ival(g(e, 'site_id')) >= 0:
            blows['s'][str(g(e, 'site_id'))].append([y, BLOW[t]])
            dfn = ival(g(e, 'defender_civ_id', 'site_civ_id'))
            if dfn >= 0:
                blows['e'][str(dfn)].append([y, BLOW[t] + ' at ' + w.site_name(g(e, 'site_id'))])
    for h, (s0, y0) in home.items():
        span(res[s0], y0, death.get(h))
    # members with no dated joining were members from birth (or from the start of records)
    for h, f in w.figs.items():
        for l in as_list(f.get('entity_link')):
            if not isinstance(l, dict) or l.get('link_type') not in ('member', 'former member'):
                continue
            en = str(l.get('entity_id'))
            if en in member_since[h]:
                continue
            if en + ':done' in member_since[h]:
                continue
            if l.get('link_type') == 'former member' and death.get(h, -1) < 0:
                continue    # left at some unrecorded time
            start = member_since[h].get(en, max(ival(f.get('birth_year')), 1))
            span(mem[en], start, death.get(h))
        for en, y0 in list(member_since[h].items()):
            if not en.endswith(':done'):
                span(mem[en], y0, death.get(h))
    # soldiers lost in battle, by the site fought at and by the realm each squad came from
    pop_civ = {str(k): str(v.get('civ_id')) for k, v in w.pops.items()}
    for c in w.cols.values():
        if c.get('type') != 'battle':
            continue
        y = ival(c.get('start_year'))
        tot = 0
        for side in ('attacking', 'defending'):
            for p, d in zip(as_list(c.get(side + '_squad_entity_pop')), as_list(c.get(side + '_squad_deaths'))):
                d = ival(d, 0)
                tot += d
                if d and pop_civ.get(str(p)):
                    fell['e'][pop_civ[str(p)]][y] += d
        if tot and ival(c.get('site_id')) >= 0:
            fell['s'][str(c.get('site_id'))][y] += tot
    for c in w.cols.values():
        if c.get('type') == 'beast attack' and ival(c.get('site_id')) >= 0:
            blows['s'][str(c.get('site_id'))].append([ival(c.get('start_year')), 'beast attack'])
    now = collections.defaultdict(list)
    for p in w.pops.values():
        for r in as_list(p.get('race')):
            name, _, n = str(r).rpartition(':')
            if name and ival(n, 0) > 0:
                now[str(p.get('civ_id'))].append([w.race_name(name, plural=True), ival(n)])

    def pack(series, kind, key):
        out = {}
        s = series.get(key)
        if s:
            y0 = min(s)
            out['r0'], out['r'] = y0, [s.get(y, 0) for y in range(y0, max(s) + 1)]
        for code, src in (('d', died), ('f', fell), ('in', came)):
            if src[kind].get(key):
                out[code] = sorted([y, n] for y, n in src[kind][key].items() if n)
        if blows[kind].get(key):
            out['x'] = sorted(blows[kind][key])
        return out
    out = {'s': {}, 'e': {}}
    for kind, series in (('s', res), ('e', mem)):
        keys = set(series) | set(died[kind]) | set(fell[kind]) | set(came[kind]) | set(blows[kind])
        for k in keys:
            v = pack(series, kind, k)
            if kind == 'e' and now.get(k):
                v['now'] = sorted(now[k], key=lambda x: -x[1])
            if v:
                out[kind][k] = v
    w._pops_cache = out
    return out


# ---- a figure's loves and children over time, for the relationship timeline ----
def pair_index(w):
    """Years of the events that start and end bonds between two figures, keyed by frozenset({a, b})."""
    wed, split, love, unlove, bonds = {}, {}, {}, {}, collections.defaultdict(list)
    taken = {}    # a night creature's bride or groom has no wedding: the marriage begins when they were taken or changed
    for e in w.events.values():
        t = e.get('type')
        if t in ('hf abducted', 'changed creature type'):
            a, b = (g(e, 'snatcher_hfid'), g(e, 'target_hfid')) if t == 'hf abducted' else (g(e, 'changer_hfid', 'changer'), g(e, 'changee_hfid', 'changee'))
            if a is not None and b is not None:
                k, y = frozenset((str(a), str(b))), ival(e.get('year'))
                taken[k] = min(taken.get(k, y), y)
        if t in ('add hf hf link', 'remove hf hf link'):
            a, b = str(g(e, 'hfid', 'hf')), str(g(e, 'hfid_target', 'hf_target'))
            k = frozenset((a, b))
            y = ival(e.get('year'))
            if t == 'add hf hf link' and e.get('link_type') == 'spouse':
                wed.setdefault(k, y)
            elif t == 'remove hf hf link' and e.get('link_type') in (None, 'spouse'):
                split.setdefault(k, y)
    for r in w.rels:
        a, b, y, rel = str(r.get('source_hf')), str(r.get('target_hf')), ival(r.get('year')), r.get('relationship')
        k = frozenset((a, b))
        if rel == 'lover':
            love.setdefault(k, []).append(y)
        elif rel == 'former_lover':
            unlove.setdefault(k, []).append(y)
        elif rel in BOND:
            for x, o in ((a, b), (b, a)):
                bonds[x].append([int(o), y, BOND[rel]])
    return wed, split, love, unlove, bonds, taken


def fig_timeline(w, h, f, idx):
    """{'p': [[partner, [[kind, start, end, how_it_ended], ...]], ...], 'k': [[child, born, died, other parent]], 'b': bonds}.
    kind: m married, x married then divorced, l lovers. start None = before records began.
    how it ended: d partner died, s this figure died, v divorced, p parted (lovers), None still going."""
    wed, split, love, unlove, bonds, taken = idx
    me = str(h)
    my_d = ival(f.get('death_year'))
    links = collections.defaultdict(set)
    for l in as_list(f.get('hf_link')):
        if isinstance(l, dict) and str(l.get('hfid')) in w.figs:
            links[l.get('link_type')].add(str(l.get('hfid')))
    kids = []
    for c in links['child']:
        cf = w.figs[c]
        other = [str(l.get('hfid')) for l in as_list(cf.get('hf_link'))
                 if isinstance(l, dict) and l.get('link_type') in ('mother', 'father') and str(l.get('hfid')) != me]
        o = other[0] if other and other[0] in w.figs else None
        kids.append([int(c), ival(cf.get('birth_year')), ival(cf.get('death_year')), int(o) if o else -1])
    kids.sort(key=lambda k: k[1])
    partners = list(dict.fromkeys(sorted(links['spouse']) + sorted(links['former spouse']) + sorted(links['deceased spouse'])
                                  + sorted(links['lover']) + [str(k[3]) for k in kids if k[3] >= 0]))
    for k in love:
        if me in k and len(k) == 2:
            o = next(x for x in k if x != me)
            if o in w.figs and o not in partners:
                partners.append(o)
    rows = []
    for p in partners:
        k = frozenset((me, p))
        pd = ival(w.figs[p].get('death_year'))

        def ends(after):
            """The first death after `after`, as (year, how)."""
            cands = [(y, how) for y, how in ((pd, 'd'), (my_d, 's')) if y >= 0 and (after is None or y >= after)]
            return min(cands) if cands else (None, None)
        segs = []
        married = p in links['spouse'] or p in links['former spouse'] or p in links['deceased spouse'] or k in wed
        ms = wed.get(k)
        if ms is None and married and k in taken:
            ms = taken[k]
        dv = split.get(k) if married and p in links['former spouse'] else None
        # each time they fell in love is its own span, ended by parting (or by marriage, or by death)
        spans, open_ = [], None
        wedding = [(ms, 0)] if married and ms is not None else []
        for y, on in sorted([(y, 1) for y in love.get(k, [])] + [(y, 0) for y in unlove.get(k, [])] + wedding):
            if on and open_ is None:
                open_ = y
            elif not on and open_ is not None:
                spans.append([open_, y, 'p'])
                open_ = None
        if open_ is not None:
            spans.append([open_, None, None])
        for ls, le, how in spans:
            if married and ms is not None and ls <= ms:          # courtship before the wedding
                segs.append(['l', ls, min(le, ms) if le is not None else ms, how if le is not None and le < ms else None])
            elif married and not (dv is not None and ls >= dv):  # during the marriage, or before records began
                continue
            elif le is not None:
                segs.append(['l', ls, le, how])
            else:
                y, how = ends(ls)
                segs.append(['l', ls, y, how])
        if married:
            if dv is not None and (ms is None or dv >= ms):
                segs.append(['x', ms, dv, 'v'])
            else:
                y, how = ends(ms)
                segs.append(['m', ms, y, how])
        segs.sort(key=lambda g: -1e9 if g[1] is None else g[1])
        rows.append([int(p), segs])
    out = {}
    if rows:
        out['p'] = rows
    if kids:
        out['k'] = kids
    if bonds.get(me):
        out['b'] = sorted(bonds[me], key=lambda b: b[1])
    if w.transforms.get(me):
        out['t'] = [[y, a_an(new)] for y, s72, old, new, by in w.transforms[me]]
    return {'rt': out} if 'p' in out or 'k' in out else {}


# ---- homes, schemes, and how a figure sees others (legends_plus figure records) ----
HOME = {  # link type -> (living, dead) verb phrase before the place
    'lair': ('makes %s lair in', 'made %s lair in'), 'seat of power': ('holds court at', 'held court at'),
    'home structure': ('lives in', 'lived in'), 'occupation': ('works at', 'worked at'),
    'hangout': ('spends %s days at', 'spent %s days at'),
}


def fig_homes(w, hid, f, alive):
    """One sentence on where a figure lives, rules or works."""
    bits = []
    for l in as_list(f.get('site_link')):
        if not isinstance(l, dict) or l.get('link_type') not in HOME:
            continue
        place = w.S(l.get('site_id'))
        if not place:
            continue
        st = w.structure_name(l.get('site_id'), l.get('sub_id')) if ival(l.get('sub_id')) >= 0 else None
        if st:
            place = '%s in %s' % (st, place)
        verb = HOME[l['link_type']][0 if alive else 1]
        bit = (verb % w.pro(hid, 'pos') if '%s' in verb else verb) + ' ' + place
        if bit not in bits:
            bits.append(bit)
    return ('%s %s.' % (w.pro(hid).capitalize(), join_names(bits))) if bits else ''


PLOT = {
    'grow funding network': 'building a network of funders', 'grow asset network': 'building a network of agents',
    'grow corruption network': 'corrupting officials', 'attain rank': 'scheming to rise in rank',
    'counterintelligence': 'hunting for spies in {t}', 'become immortal': 'seeking to become immortal',
    'assassinate actor': 'plotting to assassinate {t}', 'kidnap actor': 'plotting to kidnap {t}',
    'frame actor': 'plotting to frame {t}', "corrupt actor's government": "corrupting {t}'s government",
    'infiltrate society': 'infiltrating {t}', 'undead world conquest': 'raising the dead to conquer the world',
    'direct war to actor': 'steering a war against {t}', 'acquire artifact': 'scheming to take {t}',
}
ROLE = {'possibly unknown director': 'possibly the hidden hand behind them', 'rebuffed': 'turned them down',
        'source of funds for master': "their master's source of funds", 'corrupt position holder': 'an official they have corrupted',
        'master': 'their master', 'asset': 'an asset', 'enemy': 'an enemy', 'possible threat': 'a possible threat',
        'suspected criminal': 'a suspected criminal', 'source of funds': 'a source of funds', 'handler': 'their handler',
        'potential employer': 'a potential employer', 'usable assassin': 'an assassin they can use',
        'usable thief': 'a thief they can use', 'underworld contact': 'an underworld contact', 'lieutenant': 'their lieutenant',
        'delivery target': 'someone to deliver to'}
AIM = {'corrupt and pacify': 'corrupt and pacify', 'obey': 'obey', 'monitor': 'keep watch on', 'avoid': 'avoid',
       'use': 'use', 'neutralize': 'neutralize', 'torment': 'torment', 'work if suited': 'work for, if it suits',
       'tax': 'tax'}
BOND = {'childhood_friend': 'childhood friend', 'war_buddy': 'war buddy', 'athlete_buddy': 'sporting friend',
        'scholar_buddy': 'fellow scholar', 'artistic_buddy': 'fellow artist', 'jealous_obsession': 'jealous obsession',
        'religious_persecution_grudge': 'grudge over religious persecution', 'jealous_relationship_grudge': 'jealous grudge',
        'grudge': 'grudge', 'lover': 'lover', 'former_lover': 'former lover', 'lieutenant': 'lieutenant'}
FEEL = [  # field, threshold, word; a positive threshold means at or above it, a negative one at or below it
    ('love', 75, 'love'), ('love', 25, 'fondness'), ('love', -75, 'hatred'), ('love', -25, 'dislike'),
    ('trust', 50, 'trust'), ('trust', -50, 'distrust'), ('trust', -25, 'wariness'),
    ('respect', 50, 'respect'), ('respect', -50, 'scorn'), ('fear', 25, 'fear'), ('loyalty', 50, 'loyalty'),
]


def feelings(p):
    out = []
    for fld, th, word in FEEL:
        if fld in [o[0] for o in out]:
            continue
        v = ival(p.get(fld), 0)
        if (th > 0 and v >= th) or (th < 0 and v <= th):
            out.append((fld, word))
    return [wd for _, wd in out]


def fig_intrigue(w, hid, f):
    """Schemes in progress ('pl'), how the figure sees others in its intrigues ('net'), and personal ties ('ties')."""
    out = {}
    actors = {}
    for a in as_list(f.get('intrigue_actor')):
        if isinstance(a, dict):
            actors[str(a.get('local_id'))] = a

    def actor(lid):
        a = actors.get(str(lid)) or {}
        return w.H(a.get('hfid')) or w.E(a.get('entity_id'))

    plots = []
    for p in as_list(f.get('intrigue_plot')):
        if not isinstance(p, dict):
            continue
        ty = str(p.get('type') or '')
        target = actor(p.get('actor_id')) or w.E(p.get('entity_id')) or w.A(p.get('artifact_id'))
        tmpl = PLOT.get(ty, nice(ty))
        if '{t}' in tmpl:
            if not target:
                continue
            s = tmpl.format(t=target)
        else:
            s = tmpl + (' for %s' % w.E(p.get('entity_id')) if ty == 'attain rank' and w.E(p.get('entity_id')) else '')
        helpers = collections.defaultdict(list)
        for pa in as_list(p.get('plot_actor')):
            if isinstance(pa, dict) and actor(pa.get('actor_id')):
                helpers[str(pa.get('plot_role') or 'helper')].append(actor(pa.get('actor_id')))
        for role, who in helpers.items():
            s += ', with %s as %s' % (join_names(who), 'funders' if role == 'source of funds' and len(who) > 1 else
                                     'funder' if role == 'source of funds' else nice(role))
        if w.H(p.get('parent_plot_hfid')):
            s += ', on behalf of ' + w.H(p.get('parent_plot_hfid'))
        if w.H(p.get('delegated_plot_hfid')):
            s += ', handed to ' + w.H(p.get('delegated_plot_hfid'))
        if p.get('on_hold') is not None:
            s += ' (on hold)'
        plots.append(s[0].upper() + s[1:])
    if plots:
        out['pl'] = plots

    net = []
    for lid, a in actors.items():
        who = actor(lid)
        if not who or not (a.get('role') or a.get('strategy')):
            continue
        role = ROLE.get(str(a.get('role')), nice(a.get('role'))) if a.get('role') else ''
        aim = AIM.get(str(a.get('strategy')), nice(a.get('strategy'))) if a.get('strategy') else ''
        via = actor(a.get('handle_actor_id')) if ival(a.get('handle_actor_id')) >= 0 else None
        net.append([who, role, aim + ((', through ' + via) if via else '')])
    if net:
        out['net'] = net

    ties = collections.OrderedDict()   # hfid -> [bonds, feelings, notes, strength]

    def row(h):
        return ties.setdefault(str(h), [[], [], [], 0])
    def bond(o, k):
        r = row(o)
        for a, b in (('lover', 'former lover'), ('former lover', 'lover')):   # the latest word on a love affair wins
            if BOND[k] == a and b in r[0]:
                r[0].remove(b)
        if BOND[k] not in r[0]:
            r[0].append(BOND[k])
            r[3] += 0 if k == 'childhood_friend' else 40
    for v in as_list(f.get('vague_relationship')):
        if isinstance(v, dict) and w.H(v.get('hfid')):
            for k in v:
                if k in BOND:
                    bond(v['hfid'], k)
    # most exports keep bonds only as relationship events (legends_plus)
    idx = getattr(w, '_rel_idx', None)
    if idx is None:
        idx = w._rel_idx = collections.defaultdict(list)
        for r in w.rels:
            a, b, k = str(r.get('source_hf')), str(r.get('target_hf')), r.get('relationship')
            if k in BOND:
                idx[a].append((b, k))
                idx[b].append((a, k))
    for o, k in idx.get(str(hid), []):
        if w.H(o):
            bond(o, k)
    for key, met in (('relationship_profile_hf_visual', True), ('relationship_profile_hf_historical', False)):
        for p in as_list(f.get(key)):
            if not isinstance(p, dict) or not w.H(p.get('hf_id')):
                continue
            feel = feelings(p)
            notes = []
            if met and ival(p.get('meet_count'), 0) > 0:
                ly = ival(p.get('last_meet_year'))
                notes.append('met often' + (', last in %d' % ly if ly >= 0 else ''))
            if not met:
                notes.append('known only by reputation')
            ident = w.identities.get(str(p.get('known_identity_id')), {}).get('name')
            if ident:
                notes.append('knew them as "%s"' % title(ident))
            if p.get('rep_information_source') is not None:
                notes.append('a source of information')
            if p.get('rep_friendly') is not None:
                notes.append('on friendly terms')
            if not feel and not ident and not (met and ival(p.get('meet_count'), 0) > 0):
                continue
            r = row(p['hf_id'])
            r[1] += [x for x in feel if x not in r[1]]
            r[2] += [x for x in notes if x not in r[2]]
            r[3] += sum(abs(ival(p.get(k), 0)) for k in ('love', 'trust', 'respect', 'fear', 'loyalty'))
    if ties:
        rows = sorted(ties.items(), key=lambda kv: -kv[1][3])
        out['ties'] = [[w.H(h), ', '.join(r[0]), ', '.join(r[1]), '; '.join(r[2])] for h, r in rows]
    return out


# ----------------------------------------------------------------------------
# 7. Build everything
# ----------------------------------------------------------------------------

MINOR = {'change hf state', 'change hf job', 'hf travel', 'hf equipment purchase', 'hfs formed reputation relationship',
         'ceremony', 'performance', 'procession', 'add hf site link', 'remove hf site link', 'trade', 'gamble',
         'hf relationship denied', 'building profile acquired', 'hf prayed inside structure', 'hf recruited unit type for entity',
         'hf new pet', 'regionpop incorporated into entity', 'replaced structure', 'entity relocate'}


def is_minor(e):
    t = e.get('type')
    if t in MINOR:
        return True
    if t in ('add hf entity link', 'remove hf entity link') and (e.get('link') or e.get('link_type')) == 'member':
        return True
    if t == 'hf simple battle event' and e.get('subtype') == 'scuffle':
        return True
    return False


# ---- what makes a life compelling ----
# code -> (points per occurrence, theme). The viewer holds the matching wording.
DRAMA = {
    'coup': (14, 'power'), 'deposed': (8, 'tragedy'), 'conspirator': (4, 'intrigue'), 'office': (5, 'power'),
    'newpos': (3, 'power'), 'sitelead': (6, 'power'), 'persecutor': (5, 'power'),
    'cursed': (10, 'uncanny'), 'curser': (5, 'uncanny'), 'bitten': (8, 'uncanny'), 'biter': (4, 'uncanny'),
    'power': (5, 'uncanny'), 'transformed': (9, 'uncanny'), 'transformer': (4, 'uncanny'), 'revived': (9, 'uncanny'),
    'raiser': (4, 'uncanny'), 'secret': (8, 'uncanny'), 'teacher': (4, 'uncanny'), 'profaned': (6, 'uncanny'),
    'ageless': (5, 'uncanny'), 'suspect': (4, 'intrigue'), 'identity': (6, 'intrigue'), 'spymaster': (3, 'intrigue'),
    'recruited': (3, 'intrigue'), 'corrupt': (2, 'intrigue'), 'framer': (3, 'intrigue'), 'goal': (6, 'intrigue'),
    'thief': (4, 'intrigue'), 'convicted': (6, 'captivity'), 'interrogated': (5, 'captivity'),
    'prisoner': (7, 'captivity'), 'enslaved': (7, 'captivity'), 'abducted': (8, 'captivity'), 'abductor': (4, 'violence'),
    'slain': (6, 'tragedy'), 'rampage': (5, 'violence'), 'general': (4, 'violence'), 'reunion': (3, 'tragedy'),
    'artifact': (6, 'creation'), 'work': (2, 'creation'), 'form': (4, 'creation'), 'discovery': (4, 'creation'),
    'founder': (5, 'creation'),
}
DRAMA_CAP = 5        # occurrences of one kind that count, so a hundred of the same deed doesn't swamp everything else
THEME_BONUS = 6      # for each theme beyond the first that a life touches


def drama_roles(e):
    """[(figure id, drama code), ...] for one raw event: who did or suffered something worth a story."""
    t = e.get('type', '')
    out = []

    def add(code, *keys):
        for k in keys:
            for v in as_list(e.get(k)):
                h = ival(v)
                if h >= 0:
                    out.append((h, code))

    if t == 'entity overthrown':
        add('coup', 'pos_taker_hfid'); add('deposed', 'overthrown_hfid')
        tk = ival(e.get('pos_taker_hfid'))
        out += [(ival(c), 'conspirator') for c in as_list(e.get('conspirator_hfid')) if ival(c) >= 0 and ival(c) != tk]
    elif t == 'add hf entity link':
        lk = g(e, 'link', 'link_type')
        code = {'position': 'office', 'prisoner': 'prisoner', 'slave': 'enslaved'}.get(lk)
        if code:
            add(code, 'hfid', 'histfig')
    elif t == 'add hf hf link' and g(e, 'link_type') == 'prisoner':
        add('prisoner', 'hfid_target', 'hf_target')
    elif t == 'create entity position':
        add('newpos', 'histfig')
    elif t == 'new site leader':
        add('sitelead', 'new_leader_hfid')
    elif t == 'entity persecuted':
        add('persecutor', 'persecutor_hfid')
    elif t == 'hf does interaction':
        kind = str(g(e, 'interaction') or '').upper()
        if 'BITE' in kind:
            add('bitten', 'target_hfid'); add('biter', 'doer_hfid')
        elif 'CURSE' in kind:
            add('cursed', 'target_hfid'); add('curser', 'doer_hfid')
        else:
            add('power', 'target_hfid')
    elif t == 'changed creature type':
        add('transformed', 'changee_hfid', 'changee'); add('transformer', 'changer_hfid', 'changer')
    elif t == 'hf revived':
        add('revived', 'hfid'); add('raiser', 'actor_hfid')
    elif t == 'body abused' and g(e, 'abuse_type') == 'animated':
        add('raiser', 'histfig')
    elif t == 'hf learns secret':
        add('secret', 'student_hfid', 'student'); add('teacher', 'teacher_hfid', 'teacher')
    elif t == 'hf profaned structure':
        add('profaned', 'hist_fig_id', 'histfig')
    elif t == 'hf confronted':
        add('ageless' if 'ageless' in [str(r) for r in as_list(e.get('reason'))] else 'suspect', 'hfid')
    elif t == 'assume identity':
        add('identity', 'trickster_hfid', 'trickster')
    elif t == 'hfs formed intrigue relationship':
        add('spymaster', 'corruptor_hfid'); add('recruited', 'target_hfid')
    elif t == 'failed intrigue corruption':
        add('corrupt', 'corruptor_hfid')
    elif t == 'failed frame attempt':
        add('framer', 'framer_hfid')
    elif t == 'hf gains secret goal':
        add('goal', 'hfid')
    elif t == 'item stolen':
        add('thief', 'histfig')
    elif t == 'hf convicted':
        add('convicted', 'convicted_hfid')
    elif t == 'hf interrogated':
        add('interrogated', 'target_hfid')
    elif t == 'hf abducted':
        add('abducted', 'target_hfid'); add('abductor', 'snatcher_hfid')
    elif t == 'hf died' and ival(g(e, 'slayer_hfid', 'slayer_hf')) >= 0:
        add('slain', 'hfid', 'victim_hf')
    elif t in ('hf attacked site', 'hf destroyed site'):
        add('rampage', 'attacker_hfid')
    elif t in ('attacked site', 'field battle'):
        add('general', 'attacker_general_hfid', 'defender_general_hfid')
    elif t == 'artifact created':
        add('artifact', 'hist_figure_id', 'creator_hfid')
    elif t == 'written content composed':
        add('work', 'hist_figure_id')
    elif t in ('musical form created', 'dance form created', 'poetic form created'):
        add('form', 'hist_figure_id')
    elif t == 'knowledge discovered' and e.get('first') is not None:
        add('discovery', 'hfid')
    elif t == 'created site':
        add('founder', 'builder_hfid')
    elif t == 'hf reunion':
        add('reunion', 'group_1_hfid', 'group_2_hfid')
    return out


def compelling(w, kills):
    """figure id -> (score, [[code, count], ...] strongest reasons first). Only figures with something to tell."""
    counts = collections.defaultdict(collections.Counter)
    for e in w.events.values():
        seen = set()
        for h, code in drama_roles(e):
            if (h, code) not in seen and str(h) in w.figs:
                seen.add((h, code))
                counts[h][code] += 1
    for h, k in kills.items():
        if str(h) in w.figs:
            counts[h]['kills'] = k
    out = {}
    for h, c in counts.items():
        parts, themes = [], set()
        for code, n in c.items():
            if code == 'kills':
                pts, theme = min(40, 6 * n ** 0.5), 'violence'
            else:
                per, theme = DRAMA[code]
                pts = per * min(n, DRAMA_CAP)
            parts.append((pts, code, n))
            themes.add(theme)
        score = sum(p for p, _, _ in parts) + THEME_BONUS * max(0, len(themes) - 1)
        parts.sort(key=lambda x: -x[0])
        out[h] = (round(score), [[code, n] for _, code, n in parts[:4]])
    return out


def dark_powers(w):
    """What curses and powers each figure bears, from the figure records: figure id -> [kind, ...]."""
    major = {}   # DEITY_MAJOR_CURSE_n -> what the curse does, from the events that laid it
    for e in w.events.values():
        if e.get('type') == 'hf does interaction':
            act = str(e.get('interaction_action') or '')
            major[str(e.get('interaction'))] = 'vampire' if 'blood' in act else 'curse'
    out = collections.defaultdict(set)
    # the records only list curses still active, so the dead are found through the events that cursed them
    for e in w.events.values():
        if e.get('type') == 'hf does interaction' and str(e.get('target_hfid')) in w.figs:
            x = str(e.get('interaction') or '')
            m = re.match(r'DEITY_CURSE_WEREBEAST_([A-Za-z]+)', x)
            if m:
                out[int(e['target_hfid'])].add('were:' + m.group(1).lower())
            elif 'CURSE' in x.upper():
                out[int(e['target_hfid'])].add(major.get(x, 'curse'))
    for hid, f in w.figs.items():
        kinds = []
        for x in as_list(f.get('active_interaction')):
            x = str(x)
            m = re.match(r'DEITY_CURSE_WEREBEAST_([A-Za-z]+)', x)
            if m:
                kinds.append('were:' + m.group(1).lower())
            elif x.startswith('DEITY_MAJOR_CURSE') or x.startswith('DEITY_CURSE'):
                kinds.append(major.get(x, 'curse'))
            elif x.startswith('SECRET_UNDEAD_RES') or x.startswith('SECRET_ANIMATE'):
                kinds.append('undead')
            elif x.startswith('SECRET'):
                kinds.append('necro')
            elif x.startswith('MYTHICAL'):
                kinds.append('myth')
            elif x.startswith('REGIONAL'):
                kinds.append('regional')
        if any(str(x).startswith('SECRET') for x in as_list(f.get('interaction_knowledge'))):
            kinds.append('necro')
        out[int(hid)].update(kinds)
    return {h: sorted(k) for h, k in out.items() if k}


# kinds of event the curses page lists, from the raw event
def uncanny_kind(e):
    t = e.get('type', '')
    if t == 'hf does interaction':
        kind = str(g(e, 'interaction') or '').upper()
        return 'bite' if 'BITE' in kind else 'curse' if 'CURSE' in kind else 'power'
    if t == 'body abused' and g(e, 'abuse_type') == 'animated':
        return 'animated'
    if t == 'hf confronted':
        return 'ageless' if 'ageless' in [str(r) for r in as_list(e.get('reason'))] else None
    return {'changed creature type': 'transform', 'hf revived': 'revived', 'hf learns secret': 'secret',
            'hf profaned structure': 'profane'}.get(t)


def build(w, log=print):
    t0 = time.time()
    # --- events ---
    ev_out = {}           # id -> [year, s72, text, col ids]
    refs = collections.defaultdict(list)   # ('h', id) -> [event ids]
    kills = collections.Counter()
    victims = collections.defaultdict(collections.Counter)
    skipped = 0
    for eid, e in w.events.items():
        try:
            txt = narrate(w, e)
        except Exception as ex:   # never die on an odd event
            txt = '%s (could not narrate: %s).' % (title(e.get('type', 'event')), ex)
        if not txt:
            skipped += 1
            continue
        y, s = ival(e.get('year')), ival(e.get('seconds72'))
        cols = [int(c) for c in w._ev_cols.get(eid, [])]
        ev_out[int(eid)] = [y, s, txt, cols, 1 if is_minor(e) else 0]
        for r in index_text(txt):
            refs[r].append(int(eid))
        if e.get('type') == 'hf died':
            k = ival(g(e, 'slayer_hfid', 'slayer_hf'))
            if k >= 0:
                kills[k] += 1
                victims[k][w.fig_race(g(e, 'hfid', 'victim_hf'))] += 1
    # relationships (from legends_plus) become events too, with synthetic ids
    rid = 10 ** 7
    for r in w.rels:
        txt = rel_sentence(w, r)
        if not txt:
            continue
        rid += 1
        y = ival(r.get('year'))
        kind = r.get('relationship')
        ev_out[rid] = [y, -1, txt, [], 0 if kind in ('jealous_obsession', 'grudge', 'religious_persecution_grudge',
                                                    'jealous_relationship_grudge', 'lieutenant') else 2 if kind in ('lover', 'former_lover') else 1]
        for x in index_text(txt):
            refs[x].append(rid)
    # births have no event of their own: each child born to known parents gets one.
    # Flag 2 = family: always shown on the figures' own pages, an everyday event elsewhere.
    for hid, f in w.figs.items():
        txt = birth_sentence(w, hid, f)
        if not txt:
            continue
        rid += 1
        ev_out[rid] = [ival(f.get('birth_year')), ival(f.get('birth_seconds72')), txt, [], 2]
        for x in index_text(txt):
            refs[x].append(rid)
    log('  narrated %d events (%d routine ones skipped) in %.1fs' % (len(ev_out), skipped, time.time() - t0))

    # --- collections (wars, battles, beast attacks ...) ---
    cols = {}
    col_parent = {}
    for cid, c in w.cols.items():
        for sub in as_list(c.get('eventcol')):
            col_parent[str(sub)] = cid
    for cid, c in w.cols.items():
        ty = c.get('type', '')
        name = title(c.get('name'))
        if not name:
            if ty == 'beast attack':
                atk = [w.fig_name(h) for h in col_beasts(w, c)]
                name = 'Rampage of %s at %s (%s)' % (join_names(atk) or 'a beast', w.site_name(c.get('site_id')), c.get('start_year'))
            elif ty == 'site conquered':
                name = 'Conquest of %s (%s)' % (w.site_name(c.get('site_id')), c.get('start_year'))
            elif ty == 'duel':
                name = 'Duel: %s vs %s (%s)' % (w.fig_name(c.get('attacking_hfid')), w.fig_name(c.get('defending_hfid')), c.get('start_year'))
            else:
                name = episode_name(w, cid, c, col_parent) or '%s (%s)' % (title(ty), c.get('start_year'))
        desc = episode_summary(w, cid, c, col_parent) or col_summary(w, cid, c)
        evs = [int(x) for x in as_list(c.get('event')) if int(x) in ev_out]
        subs = [int(x) for x in as_list(c.get('eventcol'))]
        extra = {}
        if ty == 'battle':
            def sq(side):
                tot = collections.OrderedDict()
                for r, n, dd in zip(as_list(c.get(side + '_squad_race')), as_list(c.get(side + '_squad_number')), as_list(c.get(side + '_squad_deaths'))):
                    k = w.race_name(r, plural=True)
                    a = tot.setdefault(k, [0, 0])
                    a[0] += ival(n, 0)
                    a[1] += ival(dd, 0)
                for hh in as_list(c.get('attacking_hfid' if side == 'attacking' else 'defending_hfid')):
                    pass
                return [[k, v[0], v[1]] for k, v in sorted(tot.items(), key=lambda kv: -kv[1][0])]
            extra['sq'] = {'a': sq('attacking'), 'd': sq('defending')}
            extra['o'] = nice(c.get('outcome'))
            extra['hfa'] = [ival(x) for x in as_list(c.get('attacking_hfid'))]
            extra['hfd'] = [ival(x) for x in as_list(c.get('defending_hfid'))]
        if c.get('coords') and ',' in str(c.get('coords')):
            xy = [ival(v) for v in str(c.get('coords')).split(',')[:2]]
            if xy[0] >= 0:
                extra['xy'] = xy
        if 'xy' not in extra and ival(c.get('site_id')) >= 0:
            sc = (w.sites.get(str(c.get('site_id'))) or {}).get('coords')
            if sc:
                extra['xy'] = [ival(v) for v in str(sc).split(',')[:2]]
        if ty == 'war':
            extra['ag'] = ival(c.get('aggressor_ent_id'))
            extra['df'] = ival(c.get('defender_ent_id'))
        cols[int(cid)] = {'n': name, 't': ty, 'y': [ival(c.get('start_year')), ival(c.get('end_year'))], **extra,
                          'd': desc, 'ev': evs, 'sub': subs,
                          'p': ival(c.get('war_eventcol', c.get('parent_eventcol', col_parent.get(cid))))}
        for r in index_text(desc):
            if r[0] in 'hse':
                refs[r].append(-int(cid) - 1)   # negative = collection ref
    # --- figures ---
    held = collections.defaultdict(list)
    for aid, a in w.arts.items():
        h = ival(a.get('holder_hfid'))
        if h >= 0:
            held[h].append(w.A(aid))
    figs = {}
    pairs = pair_index(w)
    for hid, f in w.figs.items():
        h = int(hid)
        figs[h] = {'n': w.fig_name(h), 'r': w.fig_race(h), 'x': w.fig_sex(h),
                   'b': ival(f.get('birth_year')), 'd': ival(f.get('death_year')),
                   'k': kills.get(h, 0), 'god': 1 if f.get('deity') is not None else 0,
                   'ev': sorted(set(refs.get(('h', h), [])), key=lambda i: sort_key(ev_out, cols, i)),
                   's': fig_summary(w, h, f, kills.get(h, 0), held.get(h, []))}
        fam = family(f)
        if fam:
            figs[h]['fam'] = fam
        if victims.get(h):
            figs[h]['kr'] = dict(victims[h].most_common(12))
        figs[h].update(fig_intrigue(w, h, f))
        figs[h].update(fig_timeline(w, h, f, pairs))
        figs[h]['ev'] = [i for i in figs[h]['ev']]
    log('  wrote %d biographies' % len(figs))
    # --- the most compelling lives, and curses and dark powers ---
    for h, (sc, why) in compelling(w, kills).items():
        if h in figs and sc > 0:
            figs[h]['sc'], figs[h]['why'] = sc, why
    for h, kinds in dark_powers(w).items():
        if h in figs:
            figs[h]['dk'] = kinds
    uncanny = collections.defaultdict(list)
    for eid, e in w.events.items():
        k = uncanny_kind(e)
        if k and int(eid) in ev_out:
            uncanny[k].append(int(eid))
    for k in uncanny:
        uncanny[k].sort(key=lambda i: (ev_out[i][0], ev_out[i][1], i))
    # --- sites ---
    sites = {}
    for sid, s in w.sites.items():
        i = int(sid)
        sts = []
        stru = s.get('structures')
        for st in as_list(stru.get('structure') if isinstance(stru, dict) else None):
            if isinstance(st, dict):
                sts.append('%s (%s)' % (title(st.get('name')) or 'unnamed', nice(st.get('type'))))
        owner = w.E(s.get('cur_owner_id')) or w.E(s.get('civ_id'))
        parts = ['%s is %s' % (w.site_name(i), a_an(nice(s.get('type', 'site'))))]
        if owner:
            parts[0] += ' held by %s' % owner
        if w.E(s.get('civ_id')) and w.E(s.get('civ_id')) != owner:
            parts[0] += ', of the civilization %s' % w.E(s.get('civ_id'))
        parts[0] += '.'
        if sts:
            parts.append('Notable places: %s.' % '; '.join(sts))
        xy = [ival(v) for v in str(s.get('coords', '')).split(',')[:2]] if s.get('coords') else None
        civ = ival(s.get('civ_id', s.get('cur_owner_id')))
        own = ival(s.get('cur_owner_id', s.get('civ_id')))
        orace = nice((w.ents.get(str(own)) or w.ents.get(str(civ)) or {}).get('race', ''))
        sites[i] = {'n': w.site_name(i), 't': nice(s.get('type')), 's': ' '.join(parts), 'xy': xy, 'cv': civ, 'ow': own, 'rc': orace,
                    'ev': sorted(set(refs.get(('s', i), [])), key=lambda x: sort_key(ev_out, cols, x))}
    # --- office holders over time ---
    tenures = collections.defaultdict(list)
    for hid, f in w.figs.items():
        for key, current in (('entity_position_link', True), ('entity_former_position_link', False)):
            for l in as_list(f.get(key)):
                if isinstance(l, dict) and ival(l.get('entity_id')) >= 0:
                    tenures[ival(l.get('entity_id'))].append([ival(l.get('position_profile_id')), int(hid), ival(l.get('start_year')),
                                                             -1 if current else ival(l.get('end_year'))])
    # offices share one numbering per people: a realm's town governments (and other realms of the same race) name the rest
    race_pos = {}
    child_pos = collections.defaultdict(dict)
    for eid_, e_ in w.ents.items():
        for p in as_list(e_.get('entity_position')):
            if isinstance(p, dict) and p.get('name'):
                race_pos.setdefault((nice(e_.get('race')), ival(p.get('id'))), p['name'])
                for l in as_list(e_.get('entity_link')):
                    if isinstance(l, dict) and l.get('type') == 'PARENT':
                        child_pos[ival(l.get('target'))].setdefault(ival(p.get('id')), p['name'])
    ousted = set()
    old_pos = {}   # names of offices a realm has since abolished, from appointment events
    for e in w.events.values():
        if e.get('type') in ('add hf entity link', 'remove hf entity link') and ival(e.get('position_id')) >= 0:
            pn = e.get('position')
            if isinstance(pn, str) and not pn.lstrip('-').isdigit():
                old_pos.setdefault((ival(e.get('civ_id', e.get('civ'))), ival(e.get('position_id'))), pn)
        if e.get('type') == 'create entity position' and isinstance(e.get('position'), str):
            pass
        if e.get('type') == 'entity overthrown':
            ousted.add((ival(e.get('entity_id')), ival(e.get('overthrown_hfid'))))

    # --- entities ---
    ents = {}
    for eid, e in w.ents.items():
        i = int(eid)
        typ = nice(e.get('type', 'group'))
        race = nice(e.get('race', ''))
        parts = ['%s is %s' % (w.ent_name(i), a_an(((race + ' ') if race else '') + (typ or 'group')))]
        par = [w.E(l.get('target')) for l in as_list(e.get('entity_link')) if isinstance(l, dict) and l.get('type') == 'PARENT']
        par = [p for p in par if p]
        if par:
            parts[0] += ' belonging to %s' % join_names(par)
        parts[0] += '.'
        holders = []
        posmap = {str(p.get('id')): p for p in as_list(e.get('entity_position')) if isinstance(p, dict)}
        for asg in as_list(e.get('entity_position_assignment')):
            if isinstance(asg, dict) and asg.get('histfig'):
                p = posmap.get(str(asg.get('position_id')), {})
                pn = p.get('name') or 'officer'
                sx = w.fig_sex(asg['histfig'])
                pn = p.get('name_male') if sx == 'm' and p.get('name_male') else p.get('name_female') if sx == 'f' and p.get('name_female') else pn
                hh = w.H(asg['histfig'])
                if hh:
                    holders.append('%s (%s)' % (hh, pn))
        if holders:
            parts.append('Office holders as the chronicle ends: %s.' % ', '.join(holders))
        worship = [w.H(x) for x in as_list(e.get('worship_id'))]
        worship = [x for x in worship if x]
        if worship:
            parts.append('It worships %s.' % join_names(worship))
        n_mem = len(as_list(e.get('histfig_id')))
        if n_mem:
            parts.append('%d historical figures have belonged to it.' % n_mem)
        kids = [w.E(l.get('target')) for l in as_list(e.get('entity_link')) if isinstance(l, dict) and l.get('type') == 'CHILD']
        kids = [k for k in kids if k]
        if kids:
            parts.append('Its member groups: %s.' % ', '.join(kids[:60]) + (' and %d more' % (len(kids) - 60) if len(kids) > 60 else ''))
        off, ten = [], []
        if tenures.get(i):
            pos_names = {ival(p.get('id')): p for p in as_list(e.get('entity_position')) if isinstance(p, dict)}
            for pid in sorted(set(t[0] for t in tenures[i])):
                p = pos_names.get(pid, {})
                off.append([pid, p.get('name') or old_pos.get((i, pid)) or child_pos[i].get(pid) or race_pos.get((race, pid)) or 'office %d' % pid])
            for pid, hid, sy, ey in sorted(tenures[i], key=lambda t: (t[0], t[2])):
                f = w.figs.get(str(hid), {})
                how = 'o' if (i, hid) in ousted else 'd' if ey >= 0 and ival(f.get('death_year')) == ey else ''
                p = pos_names.get(pid, {})
                sx = w.fig_sex(hid)
                tl = p.get('name_male') if sx == 'm' and p.get('name_male') else p.get('name_female') if sx == 'f' and p.get('name_female') else ''
                ten.append([pid, hid, sy, ey, how] + ([tl] if tl and tl != p.get('name') else []))
            # offices that only survive in old appointment events

        ents[i] = {'n': w.ent_name(i), 't': typ, 'r': race, 's': ' '.join(parts), 'off': off, 'ten': ten,
                   'ev': sorted(set(refs.get(('e', i), [])), key=lambda x: sort_key(ev_out, cols, x))}
    # --- artifacts ---
    art_chain = collections.defaultdict(list)
    CH = {'artifact created': 'Made', 'artifact stored': 'Stored', 'artifact possessed': 'Claimed', 'artifact found': 'Found',
          'artifact recovered': 'Recovered', 'artifact lost': 'Lost', 'artifact given': 'Given', 'artifact claim formed': 'Coveted',
          'artifact copied': 'Copied'}
    for eid, e in w.events.items():
        t = e.get('type')
        if t not in CH:
            continue
        a = ival(g(e, 'artifact_id'))
        if a < 0:
            continue
        who = w.H(g(e, 'receiver_hist_figure_id')) or w.E(g(e, 'receiver_entity_id')) if t == 'artifact given' else \
            w.E(g(e, 'dest_entity_id')) if t == 'artifact copied' else \
            w.H(g(e, 'hist_figure_id', 'creator_hfid')) or w.E(g(e, 'entity_id'))
        where_ = w.S(g(e, 'site_id', 'site', 'dest_site_id'))
        art_chain[a].append([ival(e.get('year')), CH[t], who or '', where_ or (w.R(g(e, 'subregion_id')) or ''), int(eid)])
    for v in art_chain.values():
        v.sort(key=lambda r: (r[0], r[4]))
    arts = {}
    for aid, a in w.arts.items():
        i = int(aid)
        it = nice(a.get('item_type')) or 'object'
        mat = nice(a.get('mat'))
        parts = ['%s is %s' % (w.art_name(i), a_an(((mat + ' ') if mat else '') + it))]
        if a.get('item_description') and a.get('item_description') is not True:
            parts[0] += ' bearing the words "%s"' % str(a['item_description']).strip()
        parts[0] += '.'
        h = w.H(a.get('holder_hfid'))
        if h:
            parts.append('It is held by %s.' % h)
        elif w.S(a.get('site_id')):
            parts.append('It rests in %s.' % w.S(a.get('site_id')))
        wr = [w.W(x) for x in as_list(a.get('writing'))]
        wr = [x for x in wr if x]
        if wr:
            parts.append('It contains %s.' % join_names(wr))
        arts[i] = {'n': w.art_name(i), 't': it, 's': ' '.join(parts), 'chain': art_chain.get(i, []),
                   'ev': sorted(set(refs.get(('a', i), [])), key=lambda x: sort_key(ev_out, cols, x))}
    # --- written works ---
    written = {}
    for wid, wc in w.written.items():
        i = int(wid)
        written[i] = {'n': wc.get('title') if wc.get('title') not in (None, True) else 'Untitled',
                      'f': nice(wc.get('form') or wc.get('type')), 'a': ival(wc.get('author_hfid', wc.get('author'))),
                      'st': [nice(str(x).split(':')[0]) for x in as_list(wc.get('style'))],
                      'ref': [str(x) for x in as_list(wc.get('reference'))][:0]}
    # --- world map ---
    TERR = ['Ocean', 'Lake', 'Glacier', 'Tundra', 'Forest', 'Grassland', 'Hills', 'Mountains', 'Desert', 'Wetland']
    tiles = {}
    mw = mh = 0
    for r in w.regions.values():
        ti = TERR.index(r.get('type')) if r.get('type') in TERR else 0
        for c in str(r.get('coords', '')).split('|'):
            if ',' in c:
                x, y = (ival(v) for v in c.split(',')[:2])
                tiles[(x, y)] = ti
                mw, mh = max(mw, x + 1), max(mh, y + 1)
    wmap = None
    if tiles:
        grid = ''.join(str(tiles.get((x, y), 0)) for y in range(mh) for x in range(mw))
        def pts(path):
            out = []
            for p in str(path).split('|'):
                v = p.split(',')
                if len(v) >= 2 and v[0].lstrip('-').isdigit():
                    out += [ival(v[0]), ival(v[1])]
            return out
        rivers = [pts(r.get('path')) for r in (w.P.get('rivers', []) if w.P else [])]
        rivers = [r for r in rivers if len(r) >= 4]
        roads = [[nice(c.get('type')), title(c.get('name')), pts(c.get('coords'))] for c in w.wcons.values()]
        peaks = [[title(p.get('name')), *[ival(v) for v in str(p.get('coords', '-1,-1')).split(',')[:2]], 1 if p.get('is_volcano') else 0]
                 for p in (w.P.get('mountain_peaks', []) if w.P else [])]
        wmap = {'w': mw, 'h': mh, 't': grid, 'types': TERR, 'riv': rivers, 'roads': roads, 'peaks': peaks}

    # --- years ---
    years = collections.defaultdict(list)
    for i, ev in ev_out.items():
        years[ev[0]].append(i)
    for y in years:
        years[y].sort(key=lambda i: (ev_out[i][1], i))
    # --- residents and losses over time ---
    for kind, table in (('s', sites), ('e', ents)):
        for k, v in populations(w)[kind].items():
            if int(k) in table:
                table[int(k)]['pop'] = v
    # --- highlights ---
    era = [{'n': title(x.get('name')), 'y': ival(x.get('start_year'))} for x in w.eras]
    return {
        'world': {'n': w.name, 'alt': w.altname, 'last': w.last_year, 'eras': era}, 'map': wmap,
        'ev': ev_out, 'figs': figs, 'sites': sites, 'ents': ents, 'arts': arts, 'cols': cols,
        'written': written, 'years': {str(k): v for k, v in years.items()}, 'unc': uncanny,
    }


def family(f):
    out = {}
    for l in as_list(f.get('hf_link')):
        if not isinstance(l, dict):
            continue
        t, h = l.get('link_type'), ival(l.get('hfid'))
        if h < 0:
            continue
        if t == 'mother':
            out['mo'] = h
        elif t == 'father':
            out['fa'] = h
        elif t == 'spouse':
            out.setdefault('sp', []).append(h)
        elif t in ('former spouse', 'deceased spouse'):
            if h not in out.get('xs', []):
                out.setdefault('xs', []).append(h)
        elif t == 'child':
            if h not in out.get('ch', []):
                out.setdefault('ch', []).append(h)
    return out


def sort_key(ev_out, cols, i):
    if i < 0:
        c = cols.get(-i - 1)
        return (c['y'][0] if c else 0, -1, i)
    e = ev_out.get(i)
    return (e[0], e[1], i) if e else (0, 0, i)


# ---- titles for the everyday episodes: festivals and their parts, journeys, thefts, abductions ----

def col_events(w, c):
    return [w.events.get(str(e), {}) for e in as_list(c.get('event'))]


def occasion_of(w, c, col_parent):
    """(occasion dict, schedule dict or None, civ id, site id) for an occasion or one of its parts."""
    evs = col_events(w, c)
    occ_col = c if c.get('type') == 'occasion' else w.cols.get(str(col_parent.get(str(c.get('id')), '')), {})
    civ = ival(occ_col.get('civ_id', c.get('civ_id')))
    oid = ival(occ_col.get('occasion_id', c.get('occasion_id')))
    site = -1
    sched_id = None
    for e in evs:
        site = ival(e.get('site_id', e.get('site')), site) if site < 0 else site
        if e.get('schedule_id') is not None:
            sched_id = str(e.get('schedule_id'))
            civ = civ if civ >= 0 else ival(e.get('civ_id'))
            oid = oid if oid >= 0 else ival(e.get('occasion_id'))
    if site < 0:   # an occasion: take the place from its first part
        for sub in as_list(c.get('eventcol')):
            for e in col_events(w, w.cols.get(str(sub), {})):
                if ival(e.get('site_id')) >= 0:
                    site = ival(e.get('site_id'))
                    break
            if site >= 0:
                break
    occ = None
    for o in as_list((w.ents.get(str(civ)) or {}).get('occasion')):
        if isinstance(o, dict) and str(o.get('id')) == str(oid):
            occ = o
    sched = None
    if occ and sched_id is not None:
        for sc in as_list(occ.get('schedule')):
            if isinstance(sc, dict) and str(sc.get('id')) == sched_id:
                sched = sc
    return occ, sched, civ, site


def schedule_label(sc, fallback):
    if not sc:
        return fallback
    t = nice(sc.get('type'))
    sub = nice(sc.get('item_subtype')) if sc.get('item_subtype') not in (None, True, '-1') else ''
    if sub and 'competition' in t:
        return '%s %s' % (sub, t)
    return t or fallback


def episode_name(w, cid, c, col_parent):
    ty = c.get('type', '')
    y = c.get('start_year')
    if ty in ('occasion', 'competition', 'procession', 'performance', 'ceremony'):
        occ, sched, civ, site = occasion_of(w, c, col_parent)
        oname = title(occ.get('name')) if occ else ''
        place = w.site_name(site) if site >= 0 else ''
        if ty == 'occasion':
            return '%s%s (%s)' % (oname or 'A festival of ' + w.ent_name(civ), (' at ' + place) if place else '', y)
        label = schedule_label(sched, ty)
        return '%s%s (%s)' % (label[:1].upper() + label[1:], (' at ' + oname) if oname else (' at ' + place) if place else '', y)
    if ty == 'journey':
        who = []
        for e in col_events(w, c):
            for h in as_list(e.get('group_hfid')):
                n = w.fig_name(h)
                if n not in who:
                    who.append(n)
        return 'Journey of %s (%s)' % (join_names(who[:2]) + (' and companions' if len(who) > 2 else '') or 'travellers', y)
    if ty == 'theft':
        thief = next((w.fig_name(e.get('histfig')) for e in col_events(w, c) if ival(e.get('histfig')) >= 0), None)
        return 'Theft%s at %s (%s)' % ((' by ' + thief) if thief else '', w.site_name(c.get('site_id')), y)
    if ty == 'abduction':
        ev = next((e for e in col_events(w, c) if e.get('type') == 'hf abducted'), {})
        tgt = w.fig_name(ev.get('target_hfid')) if ival(ev.get('target_hfid')) >= 0 else None
        return 'Abduction%s from %s (%s)' % ((' of ' + tgt) if tgt else '', w.site_name(c.get('site_id')), y)
    if ty == 'persecution':
        return 'Persecution of %s (%s)' % (w.ent_name(c.get('target_entity_id')), y)
    if ty == 'entity overthrown':
        return 'Overthrow in %s (%s)' % (w.ent_name(c.get('target_entity_id')), y)
    return None


def episode_summary(w, cid, c, col_parent):
    ty = c.get('type', '')
    y = c.get('start_year')
    if ty in ('occasion', 'competition', 'procession', 'performance', 'ceremony'):
        occ, sched, civ, site = occasion_of(w, c, col_parent)
        oname = title(occ.get('name')) if occ else 'a festival'
        where_ = (' at ' + w.S(site)) if w.S(site) else ''
        if ty == 'occasion':
            parts = [schedule_label(sc, '') for sc in as_list((occ or {}).get('schedule')) if isinstance(sc, dict)]
            parts = [p for p in parts if p]
            return '%s held %s%s in %s%s.' % (w.E(civ) or 'A civilization', oname, where_, y,
                                              (', with ' + join_names([a_an(p) for p in parts])) if parts else '')
        label = schedule_label(sched, ty)
        pc = w.C(col_parent.get(str(cid)))
        return '%s held during %s%s in %s.' % (a_an(label)[0].upper() + a_an(label)[1:], pc or oname, where_, y)
    if ty == 'journey':
        who = []
        for e in col_events(w, c):
            for h in as_list(e.get('group_hfid')):
                if w.H(h) and w.H(h) not in who:
                    who.append(w.H(h))
        return '%s set out on a journey in %s.' % (join_names(who) or 'Travellers', y)
    return None


def col_beasts(w, c):
    hs = as_list(c.get('attacking_hfid'))
    if hs:
        return hs
    cnt = collections.Counter()
    for eid in as_list(c.get('event')):
        e = w.events.get(str(eid), {})
        for k in ('attacker_hfid', 'slayer_hfid', 'eater', 'wounder_hfid', 'group_1_hfid', 'snatcher_hfid', 'histfig', 'hfid'):
            v = ival(e.get(k))
            if v >= 0:
                cnt[v] += 1
    return [h for h, _ in cnt.most_common(2)][:1]


def col_summary(w, cid, c):
    ty = c.get('type', '')
    sy, ey = ival(c.get('start_year')), ival(c.get('end_year'))
    span = ('in %d' % sy) if sy == ey or ey < 0 else ('from %d to %d' % (sy, ey))
    if ty == 'war':
        a, d = w.E(c.get('aggressor_ent_id')) or 'one side', w.E(c.get('defender_ent_id')) or 'another'
        nb = len(as_list(c.get('eventcol')))
        return '%s was fought between %s and %s %s, spanning %d %s.' % (
            title(c.get('name')) or 'This war', a, d, span, nb, 'engagement' if nb == 1 else 'battles and engagements')
    if ty == 'battle':
        out = '%s was fought %s%s.' % (title(c.get('name')) or 'This battle', span,
                                       (' at ' + w.S(c.get('site_id'))) if w.S(c.get('site_id')) else
                                       (' in ' + w.R(c.get('subregion_id'))) if w.R(c.get('subregion_id')) else '')
        def squads(side):
            rs = as_list(c.get(side + '_squad_race'))
            ns = as_list(c.get(side + '_squad_number'))
            ds = as_list(c.get(side + '_squad_deaths'))
            tot = collections.Counter()
            dead = collections.Counter()
            for r, n, dd in zip(rs, ns, ds):
                tot[w.race_name(r, plural=True)] += ival(n, 0)
                dead[w.race_name(r, plural=True)] += ival(dd, 0)
            return ', '.join('%d %s (%d fell)' % (tot[k], k, dead[k]) for k in tot)
        at, df = squads('attacking'), squads('defending')
        ah = [w.H(h) for h in as_list(c.get('attacking_hfid'))]
        dh = [w.H(h) for h in as_list(c.get('defending_hfid'))]
        if at or ah:
            out += ' The attackers: %s.' % '; '.join(x for x in [at, ('led by notables ' + join_names([h for h in ah if h])) if ah else ''] if x)
        if df or dh:
            out += ' The defenders: %s.' % '; '.join(x for x in [df, ('including ' + join_names([h for h in dh if h])) if dh else ''] if x)
        if c.get('outcome'):
            out += ' Outcome: the %s.' % nice(c.get('outcome'))
        wc = w.C(c.get('war_eventcol'))
        if wc:
            out += ' Part of %s.' % wc
        return out
    if ty == 'beast attack':
        atk = [w.H(h, race=True) for h in col_beasts(w, c)]
        return '%s attacked %s %s.' % (join_names([a for a in atk if a]) or 'A beast',
                                       w.S(c.get('site_id')) or 'a settlement', span)
    if ty == 'site conquered':
        return '%s conquered %s from %s %s.' % (w.E(c.get('attacking_enid')) or 'Someone', w.S(c.get('site_id')) or 'a site',
                                                w.E(c.get('defending_enid')) or 'its holders', span)
    if ty == 'duel':
        return '%s fought a duel with %s %s.' % (w.H(c.get('attacking_hfid')) or 'Someone', w.H(c.get('defending_hfid')) or 'someone', span)
    if ty == 'occasion':
        return '%s held a festival %s.' % (w.E(c.get('civ_id')) or 'A civilization', span)
    if ty in ('theft', 'abduction'):
        by = w.E(c.get('attacking_enid'))
        frm = w.E(c.get('defending_enid'))
        return '%s%s%s %s%s.' % (a_an(ty).capitalize(), (' by agents of ' + by) if by else '', (' against ' + frm) if frm else '', span,
                                 (' at ' + w.S(c.get('site_id'))) if w.S(c.get('site_id')) else '')
    if ty == 'journey':
        return 'A journey %s.' % span
    if ty == 'persecution':
        return '%s was persecuted %s%s.' % (w.E(c.get('target_entity_id')) or 'A group', span, (' at ' + w.S(c.get('site_id'))) if w.S(c.get('site_id')) else '')
    if ty == 'entity overthrown':
        return 'The ruler of %s was overthrown %s%s.' % (w.E(c.get('target_entity_id')) or 'a realm', span, (' at ' + w.S(c.get('site_id'))) if w.S(c.get('site_id')) else '')
    return '%s %s.' % (title(ty), span)


# ----------------------------------------------------------------------------
# 8. Output
# ----------------------------------------------------------------------------

def write_db(w, path):
    import sqlite3
    if os.path.exists(path):
        os.remove(path)
    db = sqlite3.connect(path)
    c = db.cursor()
    c.execute('create table figures (id integer primary key, name text, race text, sex text, birth int, death int, data json)')
    c.execute('create table entities (id integer primary key, name text, type text, race text, data json)')
    c.execute('create table sites (id integer primary key, name text, type text, data json)')
    c.execute('create table artifacts (id integer primary key, name text, item_type text, data json)')
    c.execute('create table events (id integer primary key, year int, seconds72 int, type text, data json)')
    c.execute('create table collections (id integer primary key, type text, name text, start_year int, end_year int, data json)')
    c.execute('create table written (id integer primary key, title text, form text, author int, data json)')
    c.execute('create table relationships (event int, year int, relationship text, source_hf int, target_hf int)')
    c.executemany('insert into figures values (?,?,?,?,?,?,?)',
                  [(int(i), w.fig_name(i), w.fig_race(i), w.fig_sex(i), ival(f.get('birth_year')), ival(f.get('death_year')), json.dumps(f))
                   for i, f in w.figs.items()])
    c.executemany('insert into entities values (?,?,?,?,?)',
                  [(int(i), w.ent_name(i), nice(e.get('type')), nice(e.get('race')), json.dumps(e)) for i, e in w.ents.items()])
    c.executemany('insert into sites values (?,?,?,?)', [(int(i), w.site_name(i), nice(s.get('type')), json.dumps(s)) for i, s in w.sites.items()])
    c.executemany('insert into artifacts values (?,?,?,?)', [(int(i), w.art_name(i), nice(a.get('item_type')), json.dumps(a)) for i, a in w.arts.items()])
    c.executemany('insert into events values (?,?,?,?,?)',
                  [(int(i), ival(e.get('year')), ival(e.get('seconds72')), e.get('type'), json.dumps(e)) for i, e in w.events.items()])
    c.executemany('insert into collections values (?,?,?,?,?,?)',
                  [(int(i), x.get('type'), title(x.get('name')), ival(x.get('start_year')), ival(x.get('end_year')), json.dumps(x)) for i, x in w.cols.items()])
    c.executemany('insert into written values (?,?,?,?,?)',
                  [(int(i), x.get('title') if x.get('title') is not True else '', nice(x.get('form') or x.get('type')),
                    ival(x.get('author_hfid', x.get('author'))), json.dumps(x)) for i, x in w.written.items()])
    c.executemany('insert into relationships values (?,?,?,?,?)',
                  [(ival(r.get('event')), ival(r.get('year')), r.get('relationship'), ival(r.get('source_hf')), ival(r.get('target_hf'))) for r in w.rels])
    c.execute('create index ev_year on events(year)')
    c.execute('create index ev_type on events(type)')
    db.commit()
    db.close()


def write_html(data, path, template_path=None):
    tpl = None
    here = os.path.dirname(os.path.abspath(__file__))
    for p in [template_path, os.path.join(here, 'chronicle_template.html')]:
        if p and os.path.exists(p):
            tpl = open(p, encoding='utf-8').read()
            break
    if tpl is None:
        tpl = TEMPLATE
    blob = base64.b64encode(gzip.compress(json.dumps(data, separators=(',', ':')).encode('utf-8'), 9, mtime=0)).decode('ascii')
    out = tpl.replace('__PYSRC__', '').replace('__TITLE__', html.escape(data['world']['n'])).replace('__DATA__', blob)
    open(path, 'w', encoding='utf-8').write(out)
    return len(out)


TEMPLATE = None  # filled in from chronicle_template.html when bundled


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('legends', help='path to *-legends.xml')
    ap.add_argument('--plus', help='path to *-legends_plus.xml (auto-detected)')
    ap.add_argument('--out', help='output chronicle .html')
    ap.add_argument('--db', help='also write a SQLite database here')
    ap.add_argument('--json', help='also write narrated JSON here')
    ap.add_argument('--template', help=argparse.SUPPRESS)
    a = ap.parse_args()
    base = re.sub(r'-legends\.xml$', '', a.legends)
    plus = a.plus or base + '-legends_plus.xml'
    print('Reading', a.legends)
    L = load_xml(a.legends, 'cp437')
    P = {}
    if os.path.exists(plus):
        print('Reading', plus)
        P = load_xml(plus, 'utf-8')
    else:
        print('  (no legends_plus.xml found - output will be thinner. Use DFHack exportlegends for the full data.)')
    w = World(L, P)
    print('World: %s (%s), %d figures, %d events, up to year %d' % (w.name, w.altname, len(w.figs), len(w.events), w.last_year))
    data = build(w)
    out = a.out or base + '-chronicle.html'
    n = write_html(data, out, a.template)
    print('Wrote %s (%.1f MB)' % (out, n / 1e6))
    if a.db:
        write_db(w, a.db)
        print('Wrote', a.db)
    if a.json:
        json.dump(data, open(a.json, 'w', encoding='utf-8'))
        print('Wrote', a.json)


if __name__ == '__main__':
    main()
