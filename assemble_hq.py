import sys, os, time, json, numpy as np
sys.path.insert(0,'/home/claude/p/aux2note/CODE'); sys.path.insert(0,'/home/claude/arr')
import warnings; warnings.filterwarnings('ignore')
import build208 as X, build as B
from synth import SR
import spatial_audio as sa
from spatial_scene import SpatialSceneV2, RoomSpec, SurfaceSpec
from tests.fake_stream import make_engine
from track import Track
import project_io
from assemble import seat, SPECIAL, jit, lerp, has, BD, TW
def fn_(n): return n.replace('/','_').replace(' ','_')+'.npy'
def level_curve(stem,grid):
    hop=int(.25*SR); n=len(stem)//hop; r=np.sqrt(np.add.reduceat(stem[:n*hop]**2,np.arange(0,n*hop,hop))/hop)
    ref=np.percentile(r[r>1e-6],95) if (r>1e-6).any() else 1.0
    e=np.clip(r/max(ref,1e-9),0,1.2); a=np.interp(grid,(np.arange(n)+.5)*.25,e); y=0.; o=np.zeros(len(grid),np.float32)
    for i,v in enumerate(a): c=.45 if v>y else .25; y+=(v-y)*c; o[i]=y
    return np.clip(o,0,1)
def presence(e):
    act=(e>.04).astype(np.float32); act=np.convolve(act,np.ones(7)/7,mode='same')>.2; y=0.; p=np.zeros(len(e),np.float32)
    for i,v in enumerate(act.astype(np.float32)): c=.5 if v>y else .28; y+=(v-y)*c; p[i]=y
    return p
def family(n):
    n=n.lower()
    if n.startswith('solo ') or n=='boy soprano solo': return 'solo'
    if has(n,'violin','viola','cello','double bass','basses b','pizzicato','tremolo','col legno','gamba'): return 'strings'
    if has(n,'trumpet','horn','trombone','tuba','cornet','flugel','euphonium','sousaphone','mellophone','wagner','synth brass'): return 'brass'
    if has(n,'flute','piccolo','oboe','clarinet','bassoon','recorder','whistle','shakuhachi','ney','bansuri','duduk','heckelphone','basset','saxophone','harmonica','pan flute'): return 'wind'
    if has(n,'harp'): return 'harp'
    if has(n,'choir','sopranos','altos','tenors','basses (aah)','vocal','humming','monks','children','boys'): return 'choir'
    if has(n,'timpani','bass drum','taiko','snare','floor tom'): return 'drum'
    if has(n,'cymbal','piatti','gong','tam-tam','tubular','bells','chimes'): return 'metal'
    if has(n,'sitar','santoor','sarod','veena','rubab','sarangi','harmonium','shehnai','tabla','dhol','mridangam','ghatam','manjira','guitar','ukulele','mandolin','banjo','oud','bouzouki','charango','koto','pipa','shamisen','cimbalom','dulcimer','kalimba','cajon','djembe','congas','bongos'): return 'player'
    if has(n,'piano','harpsichord','celesta','clavinet','organ','accordion'): return 'keys'
    return 'other'
DESC={'strings':'bow-sway wave across the section, leans in with level, breathes with phrases','solo':'steps from seat to front-centre arc while playing, leans toward you, sways, returns',
 'brass':'bells lift on loud passages and push forward with level','wind':'figure-eight sway and breath-driven lean','harp':'glissando sweep across the stage at section changes, lean on arpeggios',
 'choir':'slow riser wave, rises and leans on swells','drum':'recoils forward on every roll/hit build and sets back after','metal':'pendulum swing after each crash/strike','player':'performer rocking sway with phrase lean',
 'keys':'near-static with light lean','other':'gentle breathing'}
def build_path(name,stem,az0,d0,el0):
    T=len(stem)/SR; grid=np.arange(0,T,.25); e=level_curve(stem,grid); pres=presence(e); fam=family(name)
    ph=jit(name,2)*6.283; ph2=jit(name,3)*6.283; Pa=7+6*jit(name,4); Pd=9+7*jit(name,5); pts=[]
    wave=az0*.025   # phase offset by seat position -> motion ripples across the stage
    for i,t in enumerate(grid):
        pr=pres[i]; ei=e[i]
        az=az0+.9*np.sin(6.283*t/Pa+ph); d=d0+.1*np.sin(6.283*t/Pd+ph2); el=el0+.5*np.sin(6.283*t/(12+5*jit(name,6))+ph)
        d+=1.5*(1-pr)                                              # arrives from further back when it enters
        for b in BD:                                               # whole orchestra leans in before each new section
            tb=TW(b)
            if tb-3<=t<tb: d-=.5*(t-(tb-3))/3
            elif tb<=t<tb+2: d-=.5*(1-(t-tb)/2)
        if fam=='strings':
            az+=1.8*np.sin(6.283*t/6.0+ph-wave); d-=.5*ei; el+=.4*np.sin(6.283*t/3.0+ph)
        elif fam=='solo':
            w=pr*pr*(3-2*pr); arc=np.sin(np.pi*min(1,w))*6.0   # curved path, not a straight line
            az=lerp(az,az0*.2,w)+arc*np.sign(az0 if az0!=0 else 1)*.0+arc*.5; d=lerp(d,3.3-.3*ei,w); el=lerp(el,2,w); az+=1.2*np.sin(6.283*t/4.5+ph)*w
        elif fam=='brass':
            el+=4*ei**2; d-=.6*ei; az+=.8*np.sin(6.283*t/8+ph)
        elif fam=='wind':
            az+=1.3*np.sin(6.283*t/5.0+ph); el+=.8*np.sin(6.283*t/10.0+ph+1.5); d-=.3*ei+.15*np.sin(6.283*t/3.5+ph)
        elif fam=='harp':
            for b in BD:
                tb=TW(b)
                if tb-3.5<=t<tb+.5: u=(t-(tb-3.5))/4.0; az+=14*np.sin(np.pi*u)*(1 if az0<0 else -1)*(1-u*.2); el+=2.5*np.sin(np.pi*u)
            d-=.25*ei
        elif fam=='choir':
            az+=2.5*np.sin(6.283*t/10.0+ph-wave); el+=2*ei; d-=.4*ei
        elif fam=='drum':
            d-=.8*ei**2; el+=1.5*ei
        elif fam=='metal':
            az+=3.0*np.sin(6.283*t/2.4+ph)*ei
        elif fam=='player':
            az+=2.0*np.sin(6.283*t/3.2+ph); d-=.4*ei
        elif fam=='keys':
            d-=.15*ei
        d=float(np.clip(d,.5,11.9)); x,y,z=sa.spherical_to_cartesian(float(az),float(el),d); pts.append((float(t),float(x),float(y),float(z)))
    return pts,fam
if __name__=='__main__':
    OUT=sys.argv[1]; total=B.total; ts=np.arange(total,dtype=np.float32)/SR; curve=np.ones(total,np.float32)
    for b in BD:
        tb=TW(b); curve+=.22*np.clip((ts-(tb-3))/3,0,1)*(ts<tb); curve+=.22*np.exp(-np.clip(ts-tb,0,None)/.7)*(ts>=tb)
    tbs=[TW(b) for b in BD]; endt=total/SR
    curve*=np.interp(ts,[0,tbs[0]-3,tbs[0],tbs[1]-3,tbs[1],tbs[2]-3,tbs[2],endt],[.5,.5,.8,.8,1.0,1.0,1.2,1.2]).astype(np.float32)
    e=make_engine(SR,64); t0=time.time(); rows=[]; src_count={'real recordings':0,'FluidR3 sampled':0,'own synthesis':0}
    import json as _j; from vsco_stage import MAP as VM, F as VF; LAB2=_j.load(open('/home/claude/arr/real2_labels.json')); VFOLD={n:VF[k].replace('/',' / ') for n,k in VM.items()}
    for name,fn,gain,pan,rv in X.ALL:
        p2='/home/claude/arr/stems_real2/'+fn_(name); pv='/home/claude/arr/stems_vsco/'+fn_(name)
        if os.path.exists(p2): st=np.load(p2); src='REAL: '+LAB2[name]
        elif os.path.exists(pv): st=np.load(pv); src='REAL: VSCO 2 CE '+VFOLD[name]
        else:
            st=np.load('/home/claude/arr/stems/'+fn_(name))
            from stems_stage import M
            src='FluidR3 SoundFont (sampled GM)' if (name in M.P_ or name in M.FIXED or name in M.KIT or name in ('Suspended Cymbal','Temple Blocks')) else 'own synthesis (no real recording found)'
        src_count['real recordings' if src.startswith('REAL') else ('FluidR3 sampled' if src.startswith('Fluid') else 'own synthesis')]+=1
        pk=float(np.abs(st).max()); b=(st*(.6/pk)*curve).astype(np.float32); nz=np.nonzero(b)[0]; a0,a1=int(nz[0]),int(nz[-1])+1
        az0,d0,el0,spr=seat(name)
        tk=Track(name,SR); tk.load_from_array(b[a0:a1].copy(),a0); tk.gain=gain*(d0/5.0)**.5; tk.pan=0.0; tk.effects.reverb.enabled=False
        sp=tk.spatial; sp.enabled=True; sp.azimuth_deg=float(az0); sp.elevation_deg=float(el0); sp.distance=float(d0)
        sp.room_send=float(np.clip(.12+.026*d0,.13,.42)); sp.spread=float(spr)
        if name in SPECIAL:
            m,rpm,rad=SPECIAL[name]; sp.mode=m; sp.speed_rpm=rpm; sp.orbit_radius=rad; sp.phase_deg=jit(name)*360; sp.height_amp=.8; sp.height_freq_hz=.08; fam='orbit/sweep (%s, %.1f rpm)'%(m,rpm); prof='continuous 3D orbit around the listener'
        else:
            sp.mode='recorded'; sp.path_loop=False; sp.recorded_path,fam=build_path(name,st,az0,d0,el0); prof=DESC[fam]
        e.add_track(tk); rows.append((name,src,round(az0,1),round(d0,1),round(el0,1),fam,prof,len(sp.recorded_path) if sp.mode=='recorded' else 0))
    sc=e.spatial_scene; sc.enabled=True; sc.listening_mode='headphones'
    sc.room_b=RoomSpec(shape='cuboid',L=44.0,W=30.0,H=16.0,surfaces=[SurfaceSpec('left','plaster'),SurfaceSpec('right','plaster'),SurfaceSpec('front','plaster'),
        SurfaceSpec('back','curtain'),SurfaceSpec('floor','wood_floor'),SurfaceSpec('ceiling','plaster')])
    for k,v in (('room_b_enabled',True),('wet',.24),('ref_distance_m',5.0),('distance_law_exp',.5),('air_absorption_mode','simple')): sc.params[k]=v
    e.master_gain=0.1; project_io.save_project(OUT,e)       # native 32-bit float WAV, exactly as the app writes it
    import csv
    with open('/home/claude/arr/instrument_paths.csv','w',newline='') as f:
        w=csv.writer(f); w.writerow(['instrument','sound source','seat azimuth deg (- left / + right)','seat distance m','seat height deg','motion family','custom 3D path','keyframes']); w.writerows(rows)
    print(src_count,flush=True); print('assembled %d tracks in %.0fs; size MB %.0f'%(len(e.tracks),time.time()-t0,os.path.getsize(OUT)/1e6))
