import sys, os, time, json, csv, numpy as np
sys.path.insert(0,'/home/claude/p2/aux2note/CODE'); sys.path.insert(0,'/home/claude/arr')
import warnings; warnings.filterwarnings('ignore')
import assemble_hq as H
from assemble_hq import *      # build_path, family, DESC, fn_, seat, SPECIAL, jit, X, B, SR, sa, TW, BD, RoomSpec, SurfaceSpec, Track, make_engine, project_io
from effects import EffectsChain
def has_(n,*k): n=n.lower(); return any(x in n for x in k)
def group_of(name):
    n=name.lower()
    if has_(n,'timpani','bass drum','taiko','snare','floor tom','tom','cymbal','piatti','gong','tam-tam','triangle','tambourine','shaker','claves','castanets','cabasa','guiro','block','sleigh','hi-hat','ride','bongos','congas','cajon','djembe','ocean','mark tree','wind chimes','singing bowl','manjira','dhol','tabla','mridangam','ghatam','dholak'): return 'perc'
    if has_(n,'tubular','bells','chimes','marimba','xylophone','vibraphone','glockenspiel','crotales','handbells','kalimba','celesta','toy piano','music box','hang drum','steel drum','glass harmonica','dulcimer','cimbalom'): return 'mallet'
    if has_(n,'choir','soprano','alto ','altos','tenor','baritone','vocal','humming','monks','children','boys','mezzo','bass voice','(aah)','(ooh)') and not has_(n,'saxophone','clarinet'): return 'voice'
    if has_(n,'violin','viola','cello','double bass','basses b','pizzicato','tremolo','col legno','gamba','erhu','fiddle'): return 'strings'
    if has_(n,'trumpet','horn','trombone','tuba','cornet','flugel','euphonium','sousaphone','mellophone','wagner') and not has_(n,'english horn','basset horn'): return 'brass'
    if has_(n,'flute','piccolo','oboe','clarinet','bassoon','recorder','whistle','shakuhachi','ney','bansuri','duduk','heckelphone','basset','english horn','saxophone','harmonica','pan flute','shehnai'): return 'wind'
    if has_(n,'piano','harpsichord','clavinet','organ','accordion','harp','harmonium'): return 'keys'
    if has_(n,'sitar','santoor','sarod','veena','rubab','sarangi','tanpura','guitar','ukulele','mandolin','banjo','lute','oud','bouzouki','charango','koto','pipa','shamisen'): return 'folk'
    return 'color'
ORDER=['wind','brass','perc','mallet','keys','folk','voice','strings','color']       # score order, top to bottom
GCOL={'wind':'#2ca02c','brass':'#ff9900','perc':'#a0522d','mallet':'#ffd700','keys':'#00cfff','folk':'#33ffdd','voice':'#b266ff','strings':'#ff3388','color':'#9aa0a6'}
LOWINST=('double bass','basses b','tuba','bass trombone','contrabassoon','bass synth','electric bass','sousaphone','timpani','bass drum','taiko','basses (aah)','bass voice','euphonium','wagner','bass clarinet','baritone sax','solo double bass')
def fx_for(name,g):
    n=name.lower(); low=any(k in n for k in LOWINST)
    # EQ: [60 Hz low shelf, 250 Hz, 1 kHz, 4 kHz, 12 kHz high shelf]  gains in dB
    eq={'strings':(-9,-1.5,0,1,1.5),'wind':(-9,-1,0,1,1),'brass':(-6,-1.5,0,-.5,0),'perc':(-12,-3,0,0,1),'mallet':(-12,-2,0,0,.5),'keys':(-4,-1,0,.5,.5),
        'voice':(-9,-2,.5,.5,-1),'folk':(-9,-2,0,1,.5),'color':(-9,-1,0,0,0)}[g]
    if low: eq=(0,-1,0,0,0)
    if g=='perc' and has_(n,'timpani','bass drum','taiko','floor tom','tam-tam','gong','dhol'): eq=(0,-2,0,1,0)
    comp=None
    if g=='brass': comp=(-12,2.0,20,200,.5)
    elif g=='voice': comp=(-14,1.8,25,220,.5)
    elif g=='folk': comp=(-12,2.0,5,120,.5)
    elif g=='perc' and has_(n,'timpani','bass drum','taiko','floor tom','snare','congas','bongos','cajon','djembe','dhol'): comp=(-10,2.5,8,140,.5)
    elif low: comp=(-12,2.0,15,180,.5)
    elif has_(n,'piano'): comp=(-14,1.8,15,160,0.0)
    d={'eq':{'enabled':True,'bands':[{'freq':f,'gain_db':float(gn),'q':q,'kind':k} for (f,k),gn,q in zip([(60,'lowshelf'),(250,'peak'),(1000,'peak'),(4000,'peak'),(12000,'highshelf')],eq,[.9,.9,.9,.9,.9])]},
       'compressor':{'enabled':comp is not None,'threshold_db':comp[0] if comp else -18.0,'ratio':comp[1] if comp else 3.0,'attack_ms':comp[2] if comp else 8.0,'release_ms':comp[3] if comp else 120.0,'makeup_db':comp[4] if comp else 0.0},
       'distortion':{'enabled':False,'drive':1.0,'mix':1.0},'delay':{'enabled':False,'time_sec':.35,'feedback':.35,'mix':.25},'reverb':{'enabled':False,'room_size':.6,'damping':.3,'mix':.25}}
    return d,eq,comp
MASTER={'eq':{'enabled':True,'bands':[{'freq':60,'gain_db':0.0,'q':.9,'kind':'lowshelf'},{'freq':250,'gain_db':-.8,'q':.9,'kind':'peak'},{'freq':1000,'gain_db':0.0,'q':.9,'kind':'peak'},{'freq':4000,'gain_db':.5,'q':.9,'kind':'peak'},{'freq':12000,'gain_db':1.0,'q':.9,'kind':'highshelf'}]},
        'compressor':{'enabled':True,'threshold_db':-6.0,'ratio':1.5,'attack_ms':30.0,'release_ms':300.0,'makeup_db':0.5},
        'distortion':{'enabled':False,'drive':1.0,'mix':1.0},'delay':{'enabled':False,'time_sec':.35,'feedback':.35,'mix':.25},'reverb':{'enabled':False,'room_size':.6,'damping':.3,'mix':.25}}
if __name__=='__main__':
    OUT=sys.argv[1]; total=B.total; ts=np.arange(total,dtype=np.float32)/SR; curve=np.ones(total,np.float32)
    for b in BD:
        tb=TW(b); curve+=.22*np.clip((ts-(tb-3))/3,0,1)*(ts<tb); curve+=.22*np.exp(-np.clip(ts-tb,0,None)/.7)*(ts>=tb)
    tbs=[TW(b) for b in BD]; endt=total/SR
    curve*=np.interp(ts,[0,tbs[0]-3,tbs[0],tbs[1]-3,tbs[1],tbs[2]-3,tbs[2],endt],[.5,.5,.8,.8,1.0,1.0,1.2,1.2]).astype(np.float32)
    LAB2=json.load(open('/home/claude/arr/real2_labels.json')); from vsco_stage import MAP as VM, F as VF; VFOLD={n:VF[k].replace('/',' / ') for n,k in VM.items()}
    from stems_stage import M
    e=make_engine(SR,64); t0=time.time(); rows=[]; end_sample=0
    items=sorted(X.ALL,key=lambda r:(ORDER.index(group_of(r[0])),r[0]))
    for name,fn,gain,pan,rv in items:
        p2='/home/claude/arr/stems_real2/'+fn_(name); pv='/home/claude/arr/stems_vsco/'+fn_(name)
        if os.path.exists(p2): st=np.load(p2); src='REAL: '+LAB2[name]
        elif os.path.exists(pv): st=np.load(pv); src='REAL: VSCO 2 CE '+VFOLD[name]
        else:
            st=np.load('/home/claude/arr/stems/'+fn_(name))
            src='FluidR3 SoundFont (sampled GM)' if (name in M.P_ or name in M.FIXED or name in M.KIT or name in ('Suspended Cymbal','Temple Blocks')) else 'own synthesis (no real recording found)'
        pk=float(np.abs(st).max()); b=(st*(.6/pk)*curve).astype(np.float32); nz=np.nonzero(b)[0]; a0,a1=int(nz[0]),int(nz[-1])+1; end_sample=max(end_sample,a1)
        g=group_of(name); az0,d0,el0,spr=seat(name)
        tk=Track(name,SR); tk.load_from_array(b[a0:a1].copy(),a0); tk.gain=gain*(d0/5.0)**.5; tk.pan=0.0; tk.color=GCOL[g]
        fxd,eq,comp=fx_for(name,g); tk.effects.from_dict(fxd)
        sp=tk.spatial; sp.enabled=True; sp.azimuth_deg=float(az0); sp.elevation_deg=float(el0); sp.distance=float(d0)
        sp.room_send=float(np.clip(.12+.026*d0,.13,.42)); sp.spread=float(spr)
        if name in SPECIAL:
            m,rpm,rad=SPECIAL[name]; sp.mode=m; sp.speed_rpm=rpm; sp.orbit_radius=rad; sp.phase_deg=jit(name)*360; sp.height_amp=.8; sp.height_freq_hz=.08; fam='orbit/sweep (%s, %.1f rpm)'%(m,rpm); prof='continuous 3D orbit around the listener'
        else:
            sp.mode='recorded'; sp.path_loop=False; sp.recorded_path,fam=build_path(name,st,az0,d0,el0); prof=DESC[fam]
        e.add_track(tk)
        rows.append((len(rows)+1,name,g,src,round(az0,1),round(d0,1),round(el0,1),fam,prof,len(sp.recorded_path) if sp.mode=='recorded' else 0,
                     'EQ %s dB @60/250/1k/4k/12k'%list(eq),('compressor thr %d dB ratio %.1f:1'%(comp[0],comp[1])) if comp else 'no compressor'))
    sc=e.spatial_scene; sc.enabled=True; sc.listening_mode='headphones'
    sc.room_b=RoomSpec(shape='cuboid',L=44.0,W=30.0,H=16.0,surfaces=[SurfaceSpec('left','plaster'),SurfaceSpec('right','plaster'),SurfaceSpec('front','plaster'),
        SurfaceSpec('back','curtain'),SurfaceSpec('floor','wood_floor'),SurfaceSpec('ceiling','plaster')])
    for k,v in (('room_b_enabled',True),('wet',.24),('ref_distance_m',5.0),('distance_law_exp',.5),('air_absorption_mode','simple'),('er_order',2),('er_auto_lod',True),
                ('limiter_enabled',True),('limiter_ceiling_dbtp',-1.0),('limiter_lookahead_ms',5.0),('doppler_enabled',False),('near_field_enabled',True),('ambisonic_order',3)): sc.params[k]=v
    e.master_fx_l.from_dict(MASTER); e.master_fx_r.from_dict(MASTER)
    e.loop_enabled=False; e.loop_start=0; e.loop_end=int(end_sample)
    e.master_gain=0.1; project_io.save_project(OUT,e)
    with open('/home/claude/arr/ultimate_sources_and_paths.csv','w',newline='') as f:
        w=csv.writer(f); w.writerow(['track #','instrument','section group','sound source','seat azimuth deg (- left / + right)','seat distance m','seat height deg','motion family','custom 3D path','keyframes','EQ','dynamics']); w.writerows(rows)
    print('assembled %d tracks in %.0fs; size MB %.0f; end sample %d'%(len(e.tracks),time.time()-t0,os.path.getsize(OUT)/1e6,end_sample))
