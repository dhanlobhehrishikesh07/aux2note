import numpy as np, mido, subprocess, os, tempfile, soundfile as sf
SF='/usr/share/sounds/sf2/FluidR3_GM.sf2'
def render_events(events, program=None, kit=None, sr=48000, tail=3.0, gain=1.0, cc11=None):
    """events: list of (start_sec, dur_sec, note, vel127). Returns mono float32 at sr (or None if silent)."""
    mid=mido.MidiFile(type=0,ticks_per_beat=1000); tr=mido.MidiTrack(); mid.tracks.append(tr)
    tr.append(mido.MetaMessage('set_tempo',tempo=500000))   # 120 bpm * 1000 tpb -> 1 tick = 0.5 ms
    ch=9 if kit is not None else 0
    if kit is None: tr.append(mido.Message('program_change',channel=0,program=int(program),time=0))
    else:
        tr.append(mido.Message('control_change',channel=9,control=0,value=0,time=0))
        tr.append(mido.Message('program_change',channel=9,program=int(kit),time=0))
    for cc,val in ((7,127),(10,64),(91,0),(93,0)): tr.append(mido.Message('control_change',channel=ch,control=cc,value=val,time=0))
    ev=[]
    for s,d,n,v in events:
        n=int(round(n))
        if not 0<=n<=127: continue
        t0=int(round(s*2000)); t1=int(round((s+max(d,0.04))*2000))
        ev.append((t0,1,mido.Message('note_on',channel=ch,note=n,velocity=int(np.clip(v,1,127)))))
        ev.append((t1,0,mido.Message('note_off',channel=ch,note=n,velocity=0)))
    if cc11:
        for s,val in cc11: ev.append((int(round(s*2000)),2,mido.Message('control_change',channel=ch,control=11,value=int(np.clip(val,0,127)))))
    if not ev: return None
    ev.sort(key=lambda e:(e[0],e[1]))
    end=ev[-1][0]+int(tail*2000)
    last=0
    for t,_,m in ev:
        m.time=t-last; last=t; tr.append(m)
    tr.append(mido.MetaMessage('end_of_track',time=end-last))
    with tempfile.TemporaryDirectory() as td:
        mp=os.path.join(td,'a.mid'); wp=os.path.join(td,'a.wav'); mid.save(mp)
        subprocess.run(['fluidsynth','-ni','-F',wp,'-r',str(sr),'-R','0','-C','0','-g',str(gain),'-O','float','-T','wav',
                        '-o','synth.polyphony=1024','-o','synth.cpu-cores=1',SF,mp],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=280)
        if not os.path.exists(wp): return None
        a,_=sf.read(wp,dtype='float32',always_2d=True)
    m=a.mean(axis=1).astype(np.float32)
    return m if float(np.abs(m).max())>1e-6 else None
def f0(x,sr=48000,lo=35,hi=2200):
    x=x[:int(sr*1.2)]; x=x-x.mean()
    if len(x)<4096 or np.abs(x).max()<1e-5: return None
    seg=x[int(.25*sr):int(.25*sr)+16384]
    n=len(seg); F=np.fft.rfft(seg*np.hanning(n),2*n); ac=np.fft.irfft(np.abs(F)**2)[:n]
    a=int(sr/hi); b=int(sr/lo); k=a+int(np.argmax(ac[a:b])); return sr/k
