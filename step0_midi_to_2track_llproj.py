import sys, numpy as np, mido
sys.path.insert(0, '/home/claude/p/aux2note/CODE')
from tests.fake_stream import make_engine
from track import Track
import project_io

SR = 48000
MID = '/mnt/user-data/uploads/janam-janam-dilwale-arijit-singh-janam-janam-dilwale.mid'
OUT = '/mnt/user-data/outputs/Janam_Janam_Dilwale.llproj'

def notes_of(track, tpb, tempo_map):
    # returns list of (start_sec, end_sec, pitch, vel)
    def sec(tick):
        s, last_t, tempo = 0.0, 0, 500000
        for tt, tp in tempo_map:
            if tt >= tick: break
            s += (tt - last_t) * tempo / 1e6 / tpb; last_t, tempo = tt, tp
        return s + (tick - last_t) * tempo / 1e6 / tpb
    t = 0; on = {}; out = []
    for m in track:
        t += m.time
        if m.type == 'note_on' and m.velocity > 0:
            on.setdefault(m.note, []).append((t, m.velocity))
        elif m.type in ('note_off', 'note_on') and m.note in on and on[m.note]:
            st, v = on[m.note].pop(0)
            out.append((sec(st), sec(t), m.note, v))
    return out

def piano(freq, dur, vel):
    n = int((dur + 0.6) * SR)
    t = np.arange(n) / SR
    y = np.zeros(n)
    for h, a in enumerate([1, .5, .3, .18, .1, .06, .04], 1):
        if freq * h < SR / 2 - 1000:
            y += a * np.sin(2 * np.pi * freq * h * t) * np.exp(-t * (2.0 + 1.2 * h) / (1 + freq / 700))
    atk = np.minimum(t / 0.004, 1)
    rel = np.ones(n); r0 = int(dur * SR); rl = n - r0
    rel[r0:] = np.exp(-np.arange(rl) / SR * 18)
    return (y * atk * rel * (vel / 127) ** 1.2).astype(np.float32)

m = mido.MidiFile(MID)
tpb = m.ticks_per_beat
tmap = []; t = 0
for msg in m.tracks[0]:
    t += msg.time
    if msg.type == 'set_tempo': tmap.append((t, msg.tempo))

e = make_engine(SR, 64)
names = ['Piano - Right Hand', 'Piano - Left Hand']
for i, tr in enumerate(m.tracks):
    ns = notes_of(tr, tpb, tmap)
    total = int((max(n[1] for n in ns) + 1.0) * SR)
    buf = np.zeros(total, dtype=np.float32)
    for s, en, p, v in ns:
        w = piano(440 * 2 ** ((p - 69) / 12), en - s, v)
        a = int(s * SR); buf[a:a + len(w)] += w[:total - a]
    pk = np.abs(buf).max()
    buf *= 0.7 / pk
    # right hand = higher pitched track -> pan slightly right
    tk = Track(names[i], SR)
    tk.load_from_array(buf, 0)
    tk.pan = 0.15 if np.mean([n[2] for n in ns]) > 55 else -0.15
    e.add_track(tk)
    print(names[i], len(ns), 'notes', round(total / SR, 1), 's', 'avg pitch', round(np.mean([n[2] for n in ns])))
project_io.save_project(OUT, e)
tracks, tr = project_io.load_project(OUT, SR)
print('reload OK:', [(x.name, x.length) for x in tracks])
