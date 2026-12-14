import sys, numpy as np, time, os, json, zipfile
sys.path.insert(0,'/home/claude/arr'); sys.path.insert(0,'/home/claude/p/aux2note/CODE')
import build141 as X, build108 as B8, build as B
import synth as S
from synth import SR
from analysis import END
P=X.P; TW=B.TW
BD=(96,192,240)
# ---- transition decorations at each new section ----
G=sorted(q for q in range(55,92) if q%12 in {7,9,10,0,2,3,6})
last=max(i for i,q in enumerate(G) if q<=79)
for b in BD:
    run=G[last-13:last+1]
    for k,q in enumerate(run): P['Harp'].append((b-3.5+k*.25,2.5,q,.35+.45*k/13,{}))
    P['Celesta']+= [(b,4,91,.6,{}),(b,4,86,.5,{})]
    P['Glockenspiel']+=[(b,4,98,.5,{})]
    P['Suspended Cymbal'].append((b,0,'crash',.6,{}))
    n=24 if b>96 else 16
    for k in range(n): P['Timpani'].append((b-n*.25+k*.25,.5,43,(.15 if b==96 else .2)+(.35 if b==96 else .6)*k/n,{}))
for k in range(14): P['Harp II'].append((240-3.5+k*.25,2.5,G[last-13+k]+0,.3+.4*k/13,{}))
# ---- render ----
if __name__=='__main__':
    import soundfile as _sf, project_io
    from tests.fake_stream import make_engine
    from track import Track
    OUT=sys.argv[1]
    _o=_sf.write; project_io.sf.write=lambda f,a,sr,format=None,subtype=None,**k:_o(f,a,sr,format=format,subtype='PCM_16')
    total=B.total; ts=np.arange(total,dtype=np.float32)/SR
    curve=np.ones(total,np.float32)
    for b in BD:
        tb=TW(b)
        curve+=.22*np.clip((ts-(tb-3))/3,0,1)*(ts<tb)          # crescendo into the new section
        curve+=.22*np.exp(-np.clip(ts-tb,0,None)/.7)*(ts>=tb)   # accent on the downbeat, relaxing
    e=make_engine(SR,64); t00=time.time(); samples=0
    for name,fn,gain,pan,rv in X.ALL:
        b=B8.render(name,fn)
        pkv=float(np.abs(b).max())
        if pkv<=0: print('EMPTY',name); continue
        b=(b*(.6/pkv)*curve).astype(np.float32)
        nz=np.nonzero(b)[0]; a0,a1=int(nz[0]),int(nz[-1])+1; samples+=a1-a0
        tk=Track(name,SR); tk.load_from_array(b[a0:a1].copy(),a0); tk.gain=gain; tk.pan=pan
        if rv is None: tk.effects.reverb.enabled=False
        else:
            tk.effects.reverb.enabled=True; tk.effects.reverb.room_size=.75; tk.effects.reverb.damping=.4; tk.effects.reverb.mix=rv
        e.add_track(tk); del b
    print('rendered in %.0fs'%(time.time()-t00),flush=True)
    print('tracks',len(e.tracks),'RAM ~%.0f MB'%(samples*4/1e6),flush=True)
    e.master_gain=0.1; project_io.save_project(OUT,e)
    tracks,tr=project_io.load_project(OUT,SR)
    st=project_io.render_mix(tracks,SR,master_gain=.1,master_fx=None,extra_tail_sec=3.0)
    pk=float(np.abs(st).max()); print('probe peak at .1:',pk,flush=True)
    open('/home/claude/arr/_mg.txt','w').write(str(round(0.1*.88/pk,3)))
