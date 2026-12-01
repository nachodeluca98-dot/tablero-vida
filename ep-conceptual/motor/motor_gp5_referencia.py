import guitarpro as gp
from guitarpro import models as m

GTR7 = [64, 59, 55, 50, 45, 40, 33]          # Drop A 7 cuerdas
BASS5 = [43, 38, 33, 28, 21]                 # bajo 5 en Drop A
DUR = {16: (1, False), 12: (2, True), 8: (2, False), 6: (4, True), 4: (4, False),
       3: (8, True), 2: (8, False), 1: (16, False)}

def split(n):
    out = []
    for d in (16, 12, 8, 6, 4, 3, 2, 1):
        while n >= d:
            out.append(d); n -= d
    return out

# ============================================================ FORMA
# (nombre de sección, compás inicial, cantidad, modo)
PD, AE, PV = "PD", "AE", "PV"   # frigio dominante, eólico/lidio (mismas notas), pivote
FORM = [
    ("Intro · A frigio dominante", 8, PD),
    ("Intro heavy · A frigio dominante", 3, PD),
    ("Pivote · Dm", 1, PV),
    ("Verso 1 · A eólico", 8, AE),
    ("Pre-coro 1 · 7/8 · A eólico", 4, AE),
    ("Coro 1 · F lidio", 8, AE),
    ("Interludio polirrítmico · ciclo de 5 sobre 4/4", 4, AE),
    ("Verso 2 · A eólico · agrupación 3-3-3-3-2-2", 8, AE),
    ("Pre-coro 2 · 7/8", 4, AE),
    ("Coro 2 · F lidio", 8, AE),
    ("Suspensión · 6/4", 1, AE),
    ("Bajada · A frigio dominante (ambiente)", 7, PD),
    ("Pivote · Dm(maj7) > Dm7", 1, PD),
    ("Buildup · Dm–Em–F–G (bajo ascendente)", 8, AE),
    ("CLÍMAX · F lidio", 7, AE),
    ("Pivote · Dm", 1, PV),
    ("Breakdown · A frigio dominante", 8, PD),
    ("Outro · A frigio dominante", 4, PD),
]
START = {}
bar_mode, bar_marker = {}, {}
n = 1
for name, cnt, mode in FORM:
    START[name.split(" ·")[0]] = n
    bar_marker[n] = name
    for k in range(cnt):
        bar_mode[n + k] = mode
    n += cnt
NBARS = n - 1
S = lambda key: START[key]

TS = {}  # compás -> (num, den)
for b in range(S("Pre-coro 1"), S("Pre-coro 1") + 3): TS[b] = (7, 8)
for b in range(S("Pre-coro 2"), S("Pre-coro 2") + 3): TS[b] = (7, 8)
TS[S("Suspensión")] = (6, 4)

song = m.Song(title="Frigio - Eolico - Lidio", artist="Nacho",
              subtitle="Estructura completa: bajada, buildup y climax", tempo=100)
song.tracks, song.measureHeaders = [], []
for i in range(1, NBARS + 1):
    h = m.MeasureHeader(number=i)
    if i in bar_marker:
        h.marker = m.Marker(title=bar_marker[i], color=m.Color(200, 40, 40))
    h.keySignature = m.KeySignature.DMinor if bar_mode[i] == PD else m.KeySignature.CMajor
    num, den = TS.get(i, (4, 4))
    h.timeSignature = m.TimeSignature(numerator=num, denominator=m.Duration(value=den))
    song.addMeasureHeader(h)

def blen(bar):
    num, den = TS.get(bar, (4, 4))
    return num * 16 // den

def new_track(name, tuning, ch, program, color, perc=False):
    t = m.Track(song, number=len(song.tracks) + 1, name=name, isPercussionTrack=perc)
    t.strings = [m.GuitarString(i + 1, v) for i, v in enumerate(tuning)]
    t.channel = m.MidiChannel(channel=ch, effectChannel=ch if perc else ch + 1, instrument=program)
    t.color = m.Color(*color)
    t.measures = [m.Measure(t, h) for h in song.measureHeaders]
    song.tracks.append(t)
    return t

START_SL = (m.SlideType.intoFromBelow, m.SlideType.intoFromAbove)

def write_bar(track, bar, events, fade=False):
    voice = track.measures[bar - 1].voices[0]
    voice.beats = []
    total = sum(e[0] for e in events)
    assert total == blen(bar), (track.name, bar, total, blen(bar))
    for length, notes, text, tie in events:
        first = True
        pieces = split(length)
        for pi, piece in enumerate(pieces):
            lastp = pi == len(pieces) - 1
            v, dot = DUR[piece]
            b = m.Beat(voice, duration=m.Duration(value=v, isDotted=dot))
            if first and text: b.text = text
            if notes:
                b.status = m.BeatStatus.normal
                if fade and first and not tie: b.effect.fadeIn = True
                for (s, f, vel, eff) in notes:
                    nt = m.Note(b, value=f, string=s, velocity=vel,
                                type=m.NoteType.tie if (tie or not first) else m.NoteType.normal)
                    for k, val in eff.items():
                        if k in ("harmonic", "bend", "grace") and not first: continue
                        if k == "hammer" and not lastp: continue
                        if k == "slides":
                            val = [sl for sl in val if (first and sl in START_SL) or (lastp and sl not in START_SL)]
                            if not val: continue
                        setattr(nt.effect, k, val() if callable(val) else val)
                    b.notes.append(nt)
            else:
                b.status = m.BeatStatus.rest
            voice.beats.append(b)
            first = False

def rest(track, bar):
    write_bar(track, bar, [(blen(bar), None, None, False)])

def pattern_events(pat, cmap, texts=None, last=None):
    ev, i = [], 0
    if pat[0] == '-': pat = '~' + pat[1:]
    while i < len(pat):
        c = pat[i]; j = i + 1
        while j < len(pat) and pat[j] == '-': j += 1
        if c == '.':
            while j < len(pat) and pat[j] == '.': j += 1
            ev.append((j - i, None, None, False))
        elif c == '~':
            ev.append((j - i, last, None, True))
        else:
            ev.append((j - i, cmap[c], texts.get(c) if texts else None, False)); last = cmap[c]
        i = j
    return ev, last

def N(*sf, vel=100, **eff):
    return [(s, f, vel, eff) for s, f in sf]

# ============================================================ RIFFS (guitarra dist + bajo)
# token = cuerpo[,duración en 16avos][:flags]
# cuerpo: a d h f g = chug con palm mute (A D E F G graves) | A B C D E F G = power chord |
#         e = tritono E-Bb | 1-5 = acordes del coro | s/f = nota suelta (cuerda/traste) | r = silencio | ~ = ligadura
# flags: > acento  < suave  v vibrato  L let ring  s slide al siguiente  i slide desde abajo  o slide de salida
#        h hammer/pull al siguiente  p pinch harmonic  b bend 1 tono  q bend 1/2 tono  m palm mute
RIFF = {}
def T(s):
    out = []
    for tok in s.split():
        body, _, flags = tok.partition(':')
        body, _, ln = body.partition(',')
        out.append((body, int(ln) if ln else 1, flags))
    return out
def put(start, bars):
    for k, s in enumerate(bars): RIFF[start + k] = T(s) if isinstance(s, str) else s

IH = S("Intro heavy")
put(IH, ["a:> a a a A,4:>v a a a:> a B,2:>s A,2:>",
         "a:> a a a A,3:> 5/1:h 5/4,2 4/0,2 5/4,2:v 5/1 a",
         "a:> a a a A,4:>v a a a:> a e,2:>v 4/7,2:pq",
         "D,6:>Lv a a D,4:>L r,4"])
V1 = ["a:> a a a a:> a a a A,3:>v a a a 7/3:h 7/5",
      "a:> a a A,2:>L a a C,3:> a a D,2:>s C,2:>",
      "f:> f f f F,4:>v f f f:> f E,2:>s F,2:>",
      "g:> g g g G,4:>v g g g:> g 5/10,2:pb 5/8,2"]
put(S("Verso 1"), V1 + V1[:3] + ["g:> g g g G,6:>v g g a,2 a,2:>"])
PRE = ["D,2:> d d D,2:> d d D,3:>v d d d", "E,2:> h h E,2:> h h E,3:>v h h h",
       "F,2:> f f F,2:> f f F,3:>v f f f", "G,2:> g g G,2:> g g G,4:>v g g 1,2:>"]
put(S("Pre-coro 1"), PRE); put(S("Pre-coro 2"), PRE)

def coro_t(chords, tied_first, last):
    out = []
    for k in range(len(chords) - 1):
        head = "~,8:v" if (k or tied_first) else f"{chords[0]},8:>v"
        if k == 3:   # respiro con machaque antes de la segunda mitad
            out.append(f"{head} f:> f f f {chords[k]},2:> {chords[k + 1]},2:>")
        else:
            out.append(f"{head} {chords[k]},6:>L {chords[k + 1]},2:>")
    out.append(last)
    return out
CH = ['1', '2', '3', '2', '4', '5', '2', '1']
put(S("Coro 1"), coro_t(CH, True, "~,8:v a:> a a a A,4:>v"))

def split_bars(tokens, lengths):
    bars, cur, room, i = [], [], lengths[0], 0
    tokens = list(tokens)
    while tokens:
        body, ln, fl = tokens.pop(0)
        if ln <= room:
            cur.append((body, ln, fl)); room -= ln
        else:
            cur.append((body, room, fl)); tokens.insert(0, ('~', ln - room, ''))
            room = 0
        if room == 0:
            bars.append(cur); cur = []; i += 1
            if i < len(lengths): room = lengths[i]
    return bars
cycle = T("A,2:> a a 7/3") * 12 + T("C,2:> D,2:>v")      # ciclo de 5 x 12 + cola = 64
put(S("Interludio polirrítmico"), split_bars(cycle, [16] * 4))
V2 = ["A:> a a A:> a a A:> a a A:> a a C,2:>s D,2:v",
      "A:> a a A:> a a A:> a a 7/3:> a a 7/5,2:h 7/3 a",
      "F:> f f F:> f f F:> f f F:> f f E,2:>s F,2:v",
      "G:> g g G:> g g G:> g g G:> g g 5/10,2:pb 5/8,2"]
put(S("Verso 2"), V2 + V2[:3] + ["G:> g g G:> g g G,6:>v g g a,2:>"])
put(S("Coro 2"), coro_t(CH, True, "~,8:v 1,8:>Lv"))
RIFF[S("Suspensión")] = T("1,24:>Lv")
BU = S("Buildup")
put(BU, ["r,16", "r,16",
         "h,2:< h,2:< h,2:< h,2:< h,2 h,2 h,2:> h,2:>",
         "h h h h h h h h h h h h h:> h:> h:> h:>",
         "f:> f f f f:> f f f f:> f f f f:> f f f",
         "f:> f f f f:> f f f f:> f f f f:> f f f",
         "G,2:> G,2 G,2:> G,2 G:> G G G G:> G:> G:> G:>",
         "G,4:>v r,12"])
RAMP = {BU + 2: (-25, -15), BU + 3: (-15, -5), BU + 4: (-8, 0), BU + 5: (0, 8), BU + 6: (4, 16)}
put(S("CLÍMAX"), coro_t(['1', '2', '3', '2', '4', '5', '2', 'D'], False, "~,8:v D,4:>v r,4"))
BD = S("Breakdown")
B1 = "A,3:>v a a A,2:> a a a a a B,4:>v"
B2 = "A,3:>v a a A,2:> a a a a a e,2:>v 4/7,2:pq"
put(BD, [B1, B2, B1, "a:> a a a a:> a a a 5/1:h 5/4 4/0 5/4 5/1,2 A,2:>",
         B1, B2, "A,3:>v a a A,2:> a a a G,2:>s A,2:> B,2:>", "B,4:>v a:> a a a A,8:>Lv"])

def attacks(b):
    pos, out = 0, []
    for body, ln, fl in RIFF.get(b, []):
        if body not in ('r', '~'): out.append(pos)
        pos += ln
    return out

# ============================================================ GUITARRA LIMPIA
clean = new_track("Guitarra limpia / ambiente (7c Drop A)", GTR7, 0, 27, (60, 140, 220))
V = {
    "A": [(7, 0), (4, 7), (3, 6), (2, 5), (1, 5)],
    "Bbmaj7/A": [(7, 0), (4, 8), (3, 7), (2, 6), (1, 5)],
    "Gm/A": [(7, 0), (4, 8), (3, 7), (2, 8), (1, 6)],
    "Fmaj7#5": [(6, 1), (4, 7), (3, 6), (2, 5), (1, 1)],
    "Dm(maj7)": [(5, 5), (4, 7), (3, 6), (2, 6), (1, 5)],
    "C#dim7": [(5, 4), (4, 5), (3, 3), (2, 5), (1, 3)],
    "Fmaj7#11": [(4, 3), (3, 2), (2, 0), (1, 0)],
    "G/F": [(4, 3), (3, 4), (2, 3), (1, 3)],
    "Fmaj7": [(4, 3), (3, 2), (2, 1), (1, 0)],
    "Dm7": [(5, 5), (4, 3), (3, 2), (2, 1)],
    "Em7": [(4, 2), (3, 0), (2, 3), (1, 3)],
    "G": [(4, 5), (3, 4), (2, 3), (1, 3)],
    "Dm": [(5, 5), (4, 7), (3, 7), (2, 6)],
    "Am(add9)": [(4, 7), (3, 5), (2, 5), (1, 7)],
    "Fmaj7 ": [(4, 3), (3, 5), (2, 5), (1, 5)],
}

SCALE = {PD: {9, 10, 1, 2, 4, 5, 7}, AE: {9, 11, 0, 2, 4, 5, 7}}
SCALE[PV] = SCALE[PD] & SCALE[AE]
# Células rítmicas (dieciseisavos). int = índice del voicing (0 = grave),
# 'd' = doble cuerda con las dos agudas, 'h' = hammer-on a la nota de escala vecina, '.' = silencio
C1 = [(3, 0), (3, 2), (2, 3), (2, 'h'), (2, 4), (2, 3), (2, 2)]                  # 3-3-2 + hammer
C2 = [(2, 0), (1, 2), (1, 3), (2, 4), (2, 3), (1, '.'), (1, 2), (2, 'd'), (2, 1), (2, 3)]
C3 = [(4, 0), (2, 'd'), (2, 3), (1, 2), (1, 3), (2, 4), (2, 'h'), (2, 2)]
C4 = [(2, 0), (2, 3), (2, 2), (1, 4), (1, 3), (3, 1), (3, 'd'), (2, 4)]
C5 = [(6, 0), (2, 3), (4, 'd'), (2, 'h'), (2, '.')]                              # ambiente, con aire
C6 = [(3, 0), (3, 2), (2, 3), (2, 4), (2, 3)]                                     # 12 dieciseisavos
CD = [(1, 0), (1, 2), (1, 3), (1, 4), (2, 'h'), (1, 3), (1, 2), (1, 1), (1, 3), (1, 2), (1, 4), (2, 'd'), (1, 3), (1, 2)]
CD2 = [(2, 0), (1, 3), (1, 2), (1, 4), (1, 3), (2, 'd'), (1, 1), (1, 3), (1, 2), (1, 4), (2, 'h'), (1, 3), (1, 2)]

def arp(chord, cell, bar, vel=78):
    vo = V[chord]; sc = SCALE[bar_mode[bar]]; ev = []
    lr = {"letRing": True}
    for k, (ln, kind) in enumerate(cell):
        txt = chord.strip() if k == 0 else None
        v = vel + 12 if k == 0 else vel - (6 if ln == 1 else 0)
        if kind == '.':
            ev.append((ln, None, txt, False))
        elif kind == 'd':
            ev.append((ln, [(s, f, v, dict(lr)) for s, f in vo[-2:]], txt, False))
        elif kind == 'h':
            s, f = vo[-1]; p = GTR7[s - 1] + f
            p2 = next(q for q in (p + 1, p + 2, p + 3) if q % 12 in sc)
            h1 = ln // 2
            ev.append((h1, [(s, f, v, {"letRing": True, "hammer": True})], txt, False))
            ev.append((ln - h1, [(s, f + p2 - p, v - 8, dict(lr))], None, False))
        else:
            s, f = vo[kind % len(vo)]
            ev.append((ln, [(s, f, v, dict(lr))], txt, False))
    return ev

def block(chord, length, vel=80):
    return [(length, [(s, f, vel, {"letRing": True}) for s, f in V[chord]], chord.strip(), False)]

for b in range(1, NBARS + 1): rest(clean, b)
for b, (ch, cell) in enumerate(zip(["A", "Bbmaj7/A", "Gm/A", "A", "A", "Fmaj7#5", "Dm(maj7)"],
                                   [C5, C1, C2, C3, C1, C4, C2]), 1):
    write_bar(clean, b, arp(ch, cell, b))
write_bar(clean, 8, arp("C#dim7", C6, 8) + [(4, None, None, False)])
CORO_C = ["Fmaj7#11", "G/F", "Fmaj7", "G/F", "Dm7", "Em7", "G/F", "Fmaj7#11"]
for base in (S("Coro 1"), S("Coro 2")):
    for k, ch in enumerate(CORO_C):
        write_bar(clean, base + k, arp(ch, [C1, C3, C2, C4][k % 4], base + k, vel=68))
for k, ch in enumerate(["Am(add9)", "Am(add9)", "Fmaj7 ", "G"] * 2):   # capa ambiente verso 2
    b = S("Verso 2") + k
    write_bar(clean, b, arp(ch, C5 if k % 2 == 0 else C3, b, vel=58))
write_bar(clean, S("Suspensión"), block("Fmaj7#11", 24, 85))
BJ = S("Bajada")                                                          # swells (fade in)
for k, ch in enumerate(["A", "Bbmaj7/A", "A", "Gm/A", "A", "Fmaj7#5", "Dm(maj7)"]):
    write_bar(clean, BJ + k, block(ch, 16, 75), fade=True)
write_bar(clean, BJ + 7, block("Dm(maj7)", 8, 72) + block("Dm7", 8, 72), fade=True)
BU_CELLS = [C5, C2, C3, C4, CD, CD2, CD]
for k, ch in enumerate(["Dm7", "Dm7", "Em7", "Em7", "Fmaj7", "Fmaj7", "G"]):
    write_bar(clean, BU + k, arp(ch, BU_CELLS[k], BU + k, vel=58 + 6 * k))
write_bar(clean, BU + 7, block("G", 4, 100) + [(12, None, None, False)])
CL = S("CLÍMAX")
for k, ch in enumerate(CORO_C[:7]):
    write_bar(clean, CL + k, arp(ch, CD if k % 2 == 0 else CD2, CL + k, vel=80))
write_bar(clean, CL + 7, arp("Dm", C6, CL + 7) + [(4, None, None, False)])
OU = S("Outro")
for k, (ch, cell) in enumerate(zip(["A", "Bbmaj7/A", "Gm/A"], [C1, C3, C5])):
    write_bar(clean, OU + k, arp(ch, cell, OU + k, vel=70 - 6 * k))
write_bar(clean, OU + 3, block("Bbmaj7/A", 16, 60))

# ============================================================ GUITARRA DISTORSIÓN
dist = new_track("Guitarra distorsión (7c Drop A)", GTR7, 2, 30, (220, 60, 60))
pc = lambda f: [(7, f), (6, f), (5, f)]
SH = {'a': [(7, 0)], 'd': [(7, 5)], 'h': [(7, 7)], 'f': [(7, 8)], 'g': [(7, 10)],
      'A': pc(0), 'B': pc(1), 'C': pc(3), 'D': pc(5), 'E': pc(7), 'F': pc(8), 'G': pc(10),
      'e': [(6, 0), (5, 1)],
      '1': [(7, 8), (6, 8), (5, 8), (4, 9), (3, 9)], '2': [(7, 8), (5, 10), (4, 9), (3, 7)],
      '3': [(7, 8), (6, 8), (5, 7), (4, 7), (3, 5)], '4': [(7, 5), (6, 5), (5, 3), (4, 3), (3, 2)],
      '5': [(7, 7), (6, 7), (5, 5), (4, 5), (3, 4)]}
DT = {'A': 'A5', 'B': 'Bb5', 'C': 'C5', 'D': 'D5', 'E': 'E5', 'F': 'F5', 'G': 'G5',
      'e': 'E-Bb', '1': 'Fmaj7#11', '2': 'G/F', '3': 'Fmaj7', '4': 'Dm7', '5': 'Em7'}
def bend(semis):
    return m.BendEffect(type=m.BendType.bend, value=50 * semis,
                        points=[m.BendPoint(0, 0), m.BendPoint(4, semis), m.BendPoint(12, semis, vibrato=True)])

def shape(body):
    if '/' in body:
        s, f = body.split('/'); return [(int(s), int(f))]
    return SH[body]

def tok_events(b, toks, last, for_bass=False):
    ev, pos = [], 0
    r0, r1 = RAMP.get(b, (0, 0)); L = blen(b)
    shown = None
    for body, ln, fl in toks:
        if body == 'r':
            ev.append((ln, None, None, False)); pos += ln; continue
        if body == '~':
            ev.append((ln, last, None, True)); pos += ln; continue
        sh = shape(body)
        chug = body in 'adhfg' or 'm' in fl
        vel = 90 if chug else (100 if len(sh) == 1 else 108)
        if '>' in fl: vel += 16
        if '<' in fl: vel -= 18
        if chug and '>' not in fl and pos % 2: vel -= 7               # 16avos débiles más suaves
        vel += round(r0 + (r1 - r0) * pos / L)
        vel = max(30, min(127, vel))
        eff = {}
        if not for_bass:
            if chug: eff["palmMute"] = True
            if 'L' in fl: eff["letRing"] = True
            if 'v' in fl: eff["vibrato"] = True
            if 'h' in fl: eff["hammer"] = True
            if 'p' in fl: eff["harmonic"] = m.PinchHarmonic
            if 'b' in fl: eff["bend"] = bend(2)
            if 'q' in fl: eff["bend"] = bend(1)
        sl = []
        if 's' in fl: sl.append(m.SlideType.shiftSlideTo)
        if 'i' in fl: sl.append(m.SlideType.intoFromBelow)
        if 'o' in fl: sl.append(m.SlideType.outDownwards)
        if sl: eff["slides"] = sl
        if for_bass:
            low = min(GTR7[s - 1] + f for s, f in sh)
            p = low - 12 if low - 12 >= 21 else low
            while p > 45: p -= 12
            s_, f_ = next((i + 1, p - v) for i, v in sorted(enumerate(BASS5), key=lambda x: x[1])
                          if 0 <= p - v <= 12)
            notes = [(s_, f_, vel, dict(eff))]
        else:
            notes = [(s, f, vel, dict(eff)) for s, f in sh]
        txt = DT.get(body) if (not for_bass and DT.get(body) and DT.get(body) != shown) else None
        if txt: shown = txt
        ev.append((ln, notes, txt, False)); last = notes; pos += ln
    return ev, last

bass = new_track("Bajo (5c Drop A)", BASS5, 4, 34, (80, 180, 90))
BN = lambda s, f: [(s, f, 100, {})]
for tr in (dist, bass):
    for b in range(1, NBARS + 1): rest(tr, b)
ld = lb = None
for b in sorted(RIFF):
    ev, ld = tok_events(b, RIFF[b], ld); write_bar(dist, b, ev)
    evb, lb = tok_events(b, RIFF[b], lb, for_bass=True); write_bar(bass, b, evb)

# bajo en secciones limpias
ib = [BN(5, 0)] * 5 + [BN(4, 1), BN(5, 5)]
for b, nn in enumerate(ib, 1):
    write_bar(bass, b, [(12, nn, None, False), (2, None, None, False), (2, nn, None, False)])
write_bar(bass, 8, [(12, BN(5, 4), None, False), (4, None, None, False)])
for k, nn in enumerate([BN(5, 0), BN(5, 0), BN(4, 1), BN(5, 5), BN(5, 5)]):   # bajada: entra en la mitad
    b = BJ + 3 + k
    write_bar(bass, b, [(16, nn, None, False)], fade=True)
for k, nn in enumerate([BN(5, 5), BN(5, 5)]):                                 # buildup: corcheas
    write_bar(bass, BU + k, [(2, nn, None, False)] * 8)
for k, nn in enumerate([BN(5, 0), BN(5, 1), BN(5, 0), BN(5, 0)]):            # outro pedal
    write_bar(bass, OU + k, [(16, nn, None, False)])

# ============================================================ LEAD / GUÍA MELÓDICA
lead = new_track("Lead / guía melódica (rango voz A2–C5)", GTR7, 6, 29, (170, 90, 210))
for b in range(1, NBARS + 1): rest(lead, b)
H = {"harmonic": m.NaturalHarmonic}
write_bar(lead, BJ, [(16, N((5, 12), vel=80, **H), "armónicos", False)])
write_bar(lead, BJ + 1, [(8, N((4, 12), vel=80, **H), None, False), (8, N((3, 12), vel=80, **H), None, False)])
write_bar(lead, BJ + 2, [(16, N((3, 7), vel=80, **H), None, False)])
write_bar(lead, BJ + 3, [(16, N((4, 7), vel=80, **H), None, False)])
FR = {"E4": 0, "F4": 1, "G4": 3, "A4": 5, "B4": 7, "C5": 8}
MEL = [[("A4", 6), ("G4", 2), ("A4", 4), ("B4", 4)],
       [("B4", 6), ("A4", 2), ("G4", 8)],
       [("E4", 4), ("F4", 4), ("G4", 4), ("A4", 4)],
       [("B4", 12), ("A4", 2), ("B4", 2)],
       [("C5", 12), ("B4", 2), ("A4", 2)],
       [("B4", 8), ("G4", 4), ("E4", 4)],
       [("A4", 6), ("B4", 2), ("C5", 8)],
       [("A4", 12), (None, 4)]]
for k, phrase in enumerate(MEL):
    ev = []
    for i, (nm, ln) in enumerate(phrase):
        if nm is None:
            ev.append((ln, None, None, False)); continue
        eff = {"vibrato": True} if ln >= 8 else {}
        ev.append((ln, N((1, FR[nm]), vel=105, **eff), "melodía clímax" if (k == 0 and i == 0) else None, False))
    write_bar(lead, CL + k, ev)

# ============================================================ ORQUESTACIÓN
ORCH_TUN = [76, 69, 62, 55, 48, 41, 34]
GLOCK_TUN = [98, 91, 84, 77, 70, 63]

def place(pitches, tun):
    """Asigna cada altura a una 'cuerda' distinta (backtracking)."""
    ps = sorted(pitches); res = {}
    def bt(i, used):
        if i == len(ps): return True
        for si in sorted(range(len(tun)), key=lambda j: tun[j]):
            if si in used: continue
            f = ps[i] - tun[si]
            if 0 <= f <= 24:
                res[ps[i]] = (si + 1, f)
                if bt(i + 1, used | {si}): return True
        return False
    assert bt(0, frozenset()), pitches
    return [res[p] for p in ps]

def onotes(pitches, tun, vel, **eff):
    return [(s, f, vel, dict(eff)) for s, f in place(pitches, tun)]

OV = {  # voicings orquestales (MIDI) con conducción de voces suave
    "Fmaj7#11": [41, 48, 57, 64, 71], "G/F": [41, 55, 59, 62, 67], "Fmaj7": [41, 48, 57, 64, 69],
    "Dm7": [38, 50, 57, 60, 65], "Em7": [40, 52, 59, 62, 67], "Dm": [38, 50, 57, 62, 65],
    "G": [43, 55, 59, 62, 67],
}
SYM = {'1': "Fmaj7#11", '2': "G/F", '3': "Fmaj7", '4': "Dm7", '5': "Em7", 'D': "Dm"}

strings = new_track("Cuerdas (ensemble)", ORCH_TUN, 8, 48, (120, 200, 200))
choir = new_track("Coro (aahs)", ORCH_TUN, 10, 52, (200, 200, 120))
brass = new_track("Metales", ORCH_TUN, 11, 61, (230, 130, 40))
glock = new_track("Glockenspiel", GLOCK_TUN, 12, 9, (240, 240, 160))
for t in (strings, choir, brass, glock):
    t.channel.effectChannel = t.channel.channel
    for b in range(1, NBARS + 1): rest(t, b)

def pad(track, bar, chord, vel, length=None, tun=ORCH_TUN, sel=slice(None), **eff):
    L = length or blen(bar)
    write_bar(track, bar, [(L, onotes(OV[chord][sel], tun, vel, **eff), chord, False)])

C1b, C2b = S("Coro 1"), S("Coro 2")
# Coro 1: cuerdas solas, blancas con movimiento en la voz superior
for k, ch in enumerate(CORO_C):
    b = C1b + k
    vo = OV[ch]
    top2 = vo[-1] + (2 if (vo[-1] + 2) % 12 in SCALE[AE] else 1)
    write_bar(strings, b, [(12, onotes(vo, ORCH_TUN, 66), ch, False),
                           (4, onotes(vo[:-1] + [top2], ORCH_TUN, 62), None, False)])
# Coro 2: cuerdas más presentes con anticipaciones + glockenspiel con motivo lidio
for k, ch in enumerate(CORO_C):
    b = C2b + k
    nxt = CORO_C[k + 1] if k < 7 else ch
    write_bar(strings, b, [(14, onotes(OV[ch], ORCH_TUN, 76), ch, False),
                           (2, onotes(OV[nxt], ORCH_TUN, 82), None, False)])
def glock_motif(ch, vel):
    pcs = sorted({p % 12 for p in OV[ch]})
    tones = sorted((77 + ((pc - 77) % 12)) for pc in pcs)        # F5..E6
    order = [0, 2, 1, 3, '.', 2, 4, 1]
    ev = []
    for i, o in enumerate(order):
        if o == '.': ev.append((2, None, None, False)); continue
        ev.append((2, onotes([tones[o % len(tones)]], GLOCK_TUN, vel - (0 if i % 2 == 0 else 15)),
                   ch if i == 0 else None, False))
    return ev
for k, ch in enumerate(CORO_C):
    write_bar(glock, C2b + k, glock_motif(ch, 80))
# Suspensión: cuerdas + coro sosteniendo el Fmaj7#11
SU = S("Suspensión")
pad(strings, SU, "Fmaj7#11", 85); pad(choir, SU, "Fmaj7#11", 75, sel=slice(1, None))
# Buildup: trémolo de cuerdas en crescendo hacia el clímax
for k, ch in enumerate(["Fmaj7", "Fmaj7", "G"]):
    b = BU + 4 + k
    write_bar(strings, b, [(16, onotes(OV[ch], ORCH_TUN, 70 + 15 * k,
                                       tremoloPicking=m.TremoloPickingEffect(duration=m.Duration(value=16))),
                            ch, False)])
write_bar(strings, BU + 7, [(4, onotes(OV["G"], ORCH_TUN, 115), "G", False), (12, None, None, False)])
# Clímax: todo junto
CLC = CORO_C[:7] + ["Dm"]
for k, ch in enumerate(CLC):
    b = CL + k
    if k < 7:
        pad(strings, b, ch, 98)
        pad(choir, b, ch, 88, sel=slice(1, None))
    else:
        write_bar(strings, b, [(12, onotes(OV[ch], ORCH_TUN, 95), ch, False), (4, None, None, False)])
        write_bar(choir, b, [(12, onotes(OV[ch][1:], ORCH_TUN, 85), ch, False), (4, None, None, False)])
lb_ = None
for k in range(8):
    b = CL + k; ev = []
    for body, ln, fl in RIFF[b]:
        if body in SYM:
            lb_ = onotes(OV[SYM[body]][1:], ORCH_TUN, 115 if '>' in fl else 100)
            ev.append((ln, lb_, SYM[body], False))
        elif body == '~' and lb_:
            ev.append((ln, lb_, None, True))
        else:
            ev.append((ln, None, None, False)); lb_ = None
    write_bar(brass, b, ev)
for k, phrase in enumerate(MEL):                                     # glock dobla la melodía +1 octava
    ev = []
    for nm, ln in phrase:
        if nm is None: ev.append((ln, None, None, False)); continue
        p = GTR7[0] + FR[nm] + 12
        ev.append((ln, onotes([p], GLOCK_TUN, 90), None, False))
    write_bar(glock, CL + k, ev)

# ============================================================ BATERÍA
drums = new_track("Batería", [0] * 6, 9, 0, (230, 180, 40), perc=True)
KICK, SNR, STICK, HH, OHH, CRASH, RIDE, BELL, CHINA = 36, 38, 37, 42, 46, 49, 51, 53, 52
TOMH, TOMM, TOML, FLOOR = 48, 47, 45, 43

def drum_bar(bar, g):
    L = blen(bar); ev, i = [], 0
    while i < L:
        hits = g.get(i, []); j = i + 1
        while j < L and not g.get(j): j += 1
        if hits:
            seen, notes = set(), []
            for h in hits:
                p, vel = h[0], h[1]
                if p in seen: continue
                seen.add(p)
                eff = {"ghostNote": True} if vel < 50 else {}
                if len(h) > 2 and h[2] == "flam":
                    eff["grace"] = m.GraceEffect(duration=32, fret=p, velocity=75)
                notes.append((len(notes) + 1, p, vel, eff))
            first = split(j - i)[0]
            ev.append((first, notes[:6], None, False))
            if j - i - first: ev.append((j - i - first, None, None, False))
        else:
            ev.append((j - i, None, None, False))
        i = j
    write_bar(drums, bar, ev)

def add(g, slots, p, vel, flam=False):
    for s in slots: g.setdefault(s, []).append((p, vel, "flam") if flam else (p, vel))
SPLASH, CRASH2 = 55, 57
hits = lambda pat: [i for i, c in enumerate(pat) if c not in '.-~']

for b in range(1, NBARS + 1): drum_bar(b, {})

def intro_groove(b, variant):
    g = {}
    add(g, range(0, 16, 2), HH, 70)
    if variant: add(g, [1, 5, 9, 13], HH, 40)
    add(g, [0, 7, 10], KICK, 95); add(g, [8], STICK, 100); add(g, [5, 13], SNR, 35)
    return g
for b in range(1, 8):
    g = intro_groove(b, b % 2 == 0)
    if b == 1: add(g, [0], CRASH, 90)
    if b == 4: add(g, [14], OHH, 80)
    drum_bar(b, g)
g = {}; add(g, [0, 2, 4, 6], HH, 70); add(g, [0, 7], KICK, 95); add(g, [5], SNR, 35)
for s, p in zip((8, 9, 10, 11), (TOMH, TOMH, TOML, FLOOR)): add(g, [s], p, 108)
drum_bar(8, g)

def apply_fill(g, fill):
    if fill == "linear":       # caja-tom-bombo-floor, ningún golpe superpuesto
        g = {s: v for s, v in g.items() if s < 12}
        for s, p in zip((12, 13, 14, 15), (SNR, TOMH, KICK, FLOOR)): add(g, [s], p, 118, flam=(p == SNR))
    elif fill == "gallop":
        g = {s: v for s, v in g.items() if s < 12}
        add(g, [12, 13], KICK, 112); add(g, [12], OHH, 105)
        add(g, [14], SNR, 125, flam=True); add(g, [15], KICK, 110); add(g, [15], SPLASH, 95)
    elif fill == "toms":
        g = {s: v for s, v in g.items() if s < 8}
        for s, p in zip(range(8, 16), (SNR, TOMH, KICK, TOMH, TOMM, KICK, TOML, FLOOR)):
            add(g, [s], p, 112, flam=(p == SNR))
        add(g, [15], CRASH, 110)
    return g

KF = [[0, 3, 7, 10], [0, 6, 9, 10], [0, 2, 7, 11, 14]]          # bombo propio, no calca el riff
KH = [[0, 3, 10], [0, 6, 11], [0, 2, 3, 10, 11]]

def full(var, crash=False, fill=None):
    """Full-time groovero: backbeat 2 y 4, hi-hat abierto en el 'y' del 2 y del 4."""
    g = {}
    add(g, [s for s in (0, 2, 4, 8, 10, 12) if not (crash and s == 0)], HH, 0)
    g = {s: [(HH, 100 if s % 4 == 0 else 78)] for s in g}
    add(g, [6, 14], OHH, 108)
    add(g, KF[var], KICK, 112)
    add(g, [4], SNR, 122); add(g, [12], SNR, 125, flam=True)
    add(g, [s for s in (9, 13, 15) if s not in KF[var]][:2], SNR, 40)
    if crash: add(g, [0], CRASH, 125)
    return apply_fill(g, fill)

def half(var, crash=False, china=False, fill=None):
    """Half-time con aire: caja solo en el 3, bombo espaciado, aperturas largas de hi-hat."""
    g = {}
    if china:
        add(g, [0, 4, 12], CHINA, 112); add(g, [8], CHINA, 118)
        add(g, [6, 14], OHH, 100)
    else:
        add(g, [2, 10], HH, 80); add(g, [0, 8], HH, 98)
        add(g, [4, 12], OHH, 105); add(g, [6, 14], PHH if 'PHH' in globals() else HH, 60)
    add(g, KH[var], KICK, 114)
    add(g, [8], SNR, 125, flam=True)
    add(g, [s for s in (5, 13) if s not in KH[var]][:1], SNR, 40)
    if crash: add(g, [0], CRASH, 125)
    return apply_fill(g, fill)
PHH = 44

IH = S("Intro heavy")
drum_bar(IH, half(0, crash=True))
drum_bar(IH + 1, half(1))
drum_bar(IH + 2, half(2, fill="linear"))
g = {}; add(g, attacks(IH + 3), KICK, 115); add(g, [0, 8], CRASH, 122); add(g, [8], SNR, 125, flam=True)
add(g, [4], OHH, 100); drum_bar(IH + 3, {s: v for s, v in g.items() if s < 12})

VERSE_PLAN = {
    S("Verso 1"): [("F", 0, True, None), ("F", 1, False, None), ("F", 2, False, None), ("H", 0, False, "gallop"),
                   ("F", 0, True, None), ("F", 1, False, None), ("H", 1, False, None), ("F", 2, False, "toms")],
    S("Verso 2"): [("F", 0, True, None), ("H", 0, False, None), ("F", 1, False, None), ("H", 2, False, "gallop"),
                   ("F", 0, True, None), ("F", 2, False, None), ("H", 1, False, "linear"), ("F", 1, False, "toms")],
}
for base, plan in VERSE_PLAN.items():
    for k, (kind, var, cr, fl) in enumerate(plan):
        drum_bar(base + k, full(var, cr, fl) if kind == "F" else half(var, cr, fill=fl))

def pre(b, k):
    g = {}
    if k < 3:
        add(g, [s for s in range(0, 14, 2) if s != 10], HH, 85); add(g, [10], OHH, 105)
        add(g, [0, 8, 10], KICK, 108)
        add(g, [4, 12], SNR, 118); add(g, [6], SNR, 38)
        if k == 0: add(g, [0], CRASH, 110)
    else:
        add(g, [0, 4], RIDE, 90); add(g, [0, 6, 14], KICK, 110)
        for i, s in enumerate(range(8, 14, 1)): add(g, [s], SNR, 70 + 9 * i)
        add(g, [14], CRASH, 120)
    return g
for base in (S("Pre-coro 1"), S("Pre-coro 2")):
    for k in range(4): drum_bar(base + k, pre(base + k, k))

def chorus(b, first=False):
    g = {}
    add(g, [s for s in range(0, 16, 2) if s != 14], RIDE, 90); add(g, [2, 6, 10], BELL, 70)
    add(g, [0, 3, 8, 14], KICK, 108); add(g, [4, 12], SNR, 120); add(g, [11], SNR, 40)
    add(g, [14], CRASH, 112)
    if first: add(g, [0], CRASH, 120)
    return g
for base in (S("Coro 1"), S("Coro 2")):
    for k in range(7): drum_bar(base + k, chorus(base + k, k == 0))
b = S("Coro 1") + 7
g = {}; add(g, [0], RIDE, 90); add(g, [0], KICK, 108); add(g, [4], SNR, 120)
for s in (8, 10, 12, 14): add(g, [s], SNR, 90 + 2 * s); add(g, [s], KICK, 105)
drum_bar(b, g)
g = chorus(S("Coro 2") + 7); g = {s: v for s, v in g.items() if s < 14}; drum_bar(S("Coro 2") + 7, g)

IP = S("Interludio polirrítmico")   # solo el acento de cada ciclo va al bombo+china; el resto respira
for k in range(4):
    b = IP + k; g = {}
    pos, acc = 0, []
    for body, ln, fl in RIFF[b]:
        if body.isupper(): acc.append(pos)
        pos += ln
    add(g, acc, KICK, 115); add(g, acc, CHINA, 115)
    add(g, [8], SNR, 125, flam=True); add(g, [3, 13], SNR, 40)
    add(g, [s for s in (0, 2, 4, 10, 12) if s not in acc], HH, 88)
    add(g, [s for s in (6, 14) if s not in acc], OHH, 102)
    if k == 0: add(g, [0], CRASH, 125)
    if k == 3: g = apply_fill(g, "linear")
    drum_bar(b, g)

g = {}; add(g, [0], CRASH, 120); add(g, [0], KICK, 115); drum_bar(S("Suspensión"), g)

for k in range(4, 8):                               # bajada: la batería entra a la mitad, mínima
    b = BJ + k; g = {}
    add(g, [0, 4, 8, 12], HH, 45 + 6 * (k - 4)); add(g, [8], STICK, 70)
    if k >= 6: add(g, [0, 10], KICK, 80)
    drum_bar(b, g)

for k in range(8):                                  # buildup gradual
    b = BU + k; g = {}
    if k < 2:
        add(g, range(0, 16, 2), HH, 60); add(g, [0, 10], KICK, 90); add(g, [8], STICK, 95)
    elif k < 4:
        add(g, range(0, 16, 2), HH, 80); add(g, [0, 6, 10], KICK, 100); add(g, [8], SNR, 110)
        add(g, [3, 13], SNR, 38)
        if k == 3: add(g, [12], TOMM, 100); add(g, [14], FLOOR, 105)
    elif k < 6:
        add(g, [0, 4, 8, 12], KICK, 108); add(g, [0, 4, 8, 12], RIDE, 90)
        for s in range(0, 16, 2): add(g, [s], SNR, 60 + (k - 4) * 25 + s * 2)
        if k == 4: add(g, [0], CRASH, 115)
    elif k == 6:
        add(g, range(0, 16, 2), KICK, 110)
        for s in range(16): add(g, [s], SNR, min(127, 70 + s * 4))
    else:
        add(g, [0], KICK, 120); add(g, [0], CRASH, 125)   # golpe + 3 tiempos de silencio
    drum_bar(b, g)

for k in range(8):                                  # clímax: doble bombo, crash/china en negras
    b = CL + k; g = {}
    if k < 7:
        add(g, range(16), KICK, 95); add(g, [4, 12], SNR, 125)
        add(g, [0, 8], CRASH, 118); add(g, [4, 12], CHINA, 105)
        add(g, [2, 6, 10, 14], BELL, 85)
        if k == 6: add(g, [14], CRASH, 125)
    else:
        add(g, attacks(b), KICK, 115); add(g, [0, 8], CRASH, 120); add(g, [4], SNR, 125)
    drum_bar(b, g)

BD_PLAN = [lambda: half(0, crash=True, china=True),
           lambda: half(1, china=True, fill="linear"),
           lambda: half(2, china=True),
           None,                                              # corrida oriental
           lambda: half(0, crash=True),                       # mismo riff, sin china: más aire
           lambda: full(1, fill="gallop"),                    # contraste: vuelve el full-time
           lambda: half(2, china=True),
           None]                                              # final
for k in range(8):
    b = BD + k
    if k == 3:
        g = half(0, china=True); g = {s: v for s, v in g.items() if s < 8}
        for s, p in zip((8, 9, 10, 11, 12), (TOMH, TOMH, TOMM, TOML, FLOOR)): add(g, [s], p, 115)
        add(g, [8], SNR, 125, flam=True); add(g, [14], KICK, 115); add(g, [14], CHINA, 120)
    elif k == 7:
        g = {}
        add(g, [0, 4, 8], KICK, 118); add(g, [0], CRASH, 125); add(g, [4], CRASH2, 120)
        add(g, [4], SNR, 125, flam=True); add(g, [8], CHINA, 125); add(g, [8], SNR, 125, flam=True)
        add(g, [12], OHH, 100)
    else:
        g = BD_PLAN[k]()
    drum_bar(b, g)

for k in range(2):                                  # outro: se apaga
    b = OU + k; g = {}
    add(g, [0, 4, 8, 12], HH, 55 - 10 * k); add(g, [8], STICK, 70 - 10 * k)
    if k == 0: add(g, [0], CRASH, 80)
    drum_bar(b, g)

import os; os.makedirs("out", exist_ok=True)
out = "out/frigio_eolico_lidio_v4.gp5"
gp.write(song, out)

# ============================================================ verificación
s2 = gp.parse(out)
SC = {PD: {9, 10, 1, 2, 4, 5, 7}, AE: {9, 11, 0, 2, 4, 5, 7}}
SC[PV] = SC[PD] & SC[AE]
bad = 0
for t in [t for t in s2.tracks if not t.isPercussionTrack]:
    tun = {st.number: st.value for st in t.strings}
    for i, ms in enumerate(t.measures, 1):
        pcs = {(tun[nn.string] + nn.value) % 12 for bt in ms.voices[0].beats for nn in bt.notes}
        extra = pcs - SC[bar_mode[i]]
        if extra: bad += 1; print("fuera de modo:", t.name, i, extra)
print("compases:", len(s2.measureHeaders), "pistas:", [t.name for t in s2.tracks], "errores:", bad)
for name, cnt, mode in FORM: print(f"{START[name.split(' ·')[0]]:>3}  {name}")
