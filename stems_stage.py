import sys, os, time, numpy as np
sys.path.insert(0,'/home/claude/p/aux2note/CODE'); sys.path.insert(0,'/home/claude/arr')
import warnings; warnings.filterwarnings('ignore')
import build208 as X, build as B, build108 as B8, synth as S
from synth import SR
import real_map as M
from realsynth import render_events
TW=B.TW
def vel(v): return int(np.clip(28+float(v)*125,14,127))
SHIFT={111:12}   # programs whose samples sound an octave low (measured)
def stem_real(name):
    ev=X.P[name]
    if name in M.P_:
        prog=M.P_[name]; sh=SHIFT.get(prog,0)
        L=[(TW(s),TW(s+d)-TW(s),p+sh,vel(v)) for s,d,p,v,k in ev]
        return render_events(L,program=prog,tail=3.5)
    if name in M.FIXED:
        prog,note=M.FIXED[name]
        if name=='Ocean Drum': L=[(TW(s),k[1]*B.SPB,note,vel(v)) for s,d,k,v,_ in ev]
        else: L=[(TW(s),.25,note,vel(v)) for s,d,k,v,_ in ev]
        return render_events(L,program=prog,tail=3.5)
    if name in M.KIT:
        kit,mp=M.KIT[name]; L=[(TW(s),.1,mp[k],vel(v)) for s,d,k,v,_ in ev if k in mp]
        w=render_events(L,kit=kit,tail=3.0)
        if w is None and kit!=0: w=render_events(L,kit=0,tail=3.0)
        return w
    if name=='Suspended Cymbal':
        a=render_events([(TW(s),.1,49,vel(v)) for s,d,k,v,_ in ev if k=='crash'],kit=48,tail=3.5)
        b=render_events([(TW(s),TW(s+d)-TW(s),60,vel(v)) for s,d,k,v,_ in ev if k=='swell'],program=119,tail=3.0)
        out=np.zeros(max(len(a) if a is not None else 0,len(b) if b is not None else 0),np.float32)
        if a is not None: out[:len(a)]+=a
        if b is not None: out[:len(b)]+=b
        return out
    if name=='Temple Blocks':
        return render_events([(TW(s),.2,M.TEMPLE[k],vel(v)) for s,d,k,v,_ in ev],program=115,tail=1.5)
    return None
if __name__=='__main__':
    lo,hi=int(sys.argv[1]),int(sys.argv[2]); names=[n for n,*_ in X.ALL][lo:hi]; t0=time.time()
    for n in names:
        fn=n.replace('/','_').replace(' ','_')+'.npy'; path='/home/claude/arr/stems/'+fn
        if os.path.exists(path): continue
        w=stem_real(n); src='sf2'
        if w is None:
            fn_synth=[x for x in X.ALL if x[0]==n][0][1]; w=B8.render(n,fn_synth); src='synth'
        total=B.total
        w=w[:total] if len(w)>=total else np.pad(w,(0,total-len(w)))
        np.save(path,w.astype(np.float32)); print(f'{n:30s} {src:5s} peak {float(np.abs(w).max()):.2f}',flush=True)
    print('batch done %.0fs'%(time.time()-t0))
