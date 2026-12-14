import sys, os, time, json, csv, numpy as np
sys.path.insert(0,'/home/claude/p2/aux2note/CODE'); sys.path.insert(0,'/home/claude/arr')
import warnings; warnings.filterwarnings('ignore')
import assemble_ultimate as U
from assemble_ultimate import *      # group_of, fx_for, MASTER, GCOL, ORDER + assemble_hq names (build_path, family, DESC, fn_, seat, SPECIAL, jit, X, B, SR, sa, TW, BD, RoomSpec, SurfaceSpec, Track, make_engine, project_io)
SEL=json.load(open('/home/claude/arr/final72.json'))
TARGET_DB={'strings':0,'wind':-4.5,'brass':-3.5,'perc':-8,'mallet':-11,'keys':-6,'voice':-6,'folk':-9,'color':-12}   # real-orchestra balance relative to the strings
if __name__=='__main__':
    OUT=sys.argv[1]; total=B.total; ts=np.arange(total,dtype=np.float32)/SR; curve=np.ones(total,np.float32)
    for b in BD:
        tb=TW(b); curve+=.22*np.clip((ts-(tb-3))/3,0,1)*(ts<tb); curve+=.22*np.exp(-np.clip(ts-tb,0,None)/.7)*(ts>=tb)
    tbs=[TW(b) for b in BD]; endt=total/SR
    curve*=np.interp(ts,[0,tbs[0]-3,tbs[0],tbs[1]-3,tbs[1],tbs[2]-3,tbs[2],endt],[.5,.5,.8,.8,1.0,1.0,1.2,1.2]).astype(np.float32)
    LAB2=json.load(open('/home/claude/arr/real2_labels.json')); from vsco_stage import MAP as VM, F as VF; VFOLD={n:VF[k].replace('/',' / ') for n,k in VM.items()}
    from stems_stage import M
    items=sorted([r for r in X.ALL if r[0] in SEL],key=lambda r:(ORDER.index(group_of(r[0])),SEL.index(r[0])))
    assert len(items)==72
    W0,W1=int(60*SR),int(72*SR); recs=[]; P={g:0.0 for g in TARGET_DB}
    for name,fn,gain,pan,rv in items:
        p2='/home/claude/arr/stems_real2/'+fn_(name); pv='/home/claude/arr/stems_vsco/'+fn_(name)
        if os.path.exists(p2): st=np.load(p2); src='REAL: '+LAB2[name]
        elif os.path.exists(pv): st=np.load(pv); src='REAL: VSCO 2 CE '+VFOLD[name]
        else:
            st=np.load('/home/claude/arr/stems/'+fn_(name))
            src='FluidR3 SoundFont (sampled GM)' if (name in M.P_ or name in M.FIXED or name in M.KIT or name in ('Suspended Cymbal','Temple Blocks')) else 'own synthesis (no real recording found)'
        pk=float(np.abs(st).max()); b=(st*(.6/pk)*curve).astype(np.float32); g=group_of(name); az0,d0,el0,spr=seat(name); g0=gain*(d0/5.0)**.5
        P[g]+=float(np.mean((b[W0:W1]*g0)**2)); recs.append(dict(name=name,fn=fn,g=g,src=src,b=b,st=st,g0=g0,seat=(az0,d0,el0,spr)))
    ref=P['strings']; corr={}
    for g,t in TARGET_DB.items():
        if P[g]>0: corr[g]=float(np.clip(10**((t+10*np.log10(ref)-10*np.log10(P[g]))/20),.25,4.0))
    print('group balance correction (x):',{k:round(v,2) for k,v in corr.items()},flush=True)
    rng=np.random.RandomState(72); e=make_engine(SR,64); rows=[]; end_sample=0; t0=time.time()
    for r in recs:
        name=r['name']; g=r['g']; b=r['b']; nz=np.nonzero(b)[0]; a0,a1=int(nz[0]),int(nz[-1])+1; end_sample=max(end_sample,a1)
        shift=int(rng.uniform(0,.014)*SR)                   # players in a real hall are never perfectly together: 0-14 ms of natural spread per section
        az0,d0,el0,spr=r['seat']; tk=Track(name,SR); tk.load_from_array(b[a0:a1].copy(),a0+shift); tk.gain=r['g0']*corr.get(g,1.0); tk.pan=0.0; tk.color=GCOL[g]
        fxd,eq,comp=fx_for(name,g); tk.effects.from_dict(fxd)
        sp=tk.spatial; sp.enabled=True; sp.azimuth_deg=float(az0); sp.elevation_deg=float(el0); sp.distance=float(d0); sp.room_send=float(np.clip(.12+.026*d0,.13,.42)); sp.spread=float(spr)
        if name in SPECIAL:
            m,rpm,rad=SPECIAL[name]; sp.mode=m; sp.speed_rpm=rpm; sp.orbit_radius=rad; sp.phase_deg=jit(name)*360; fam='orbit'; prof='continuous 3D orbit around the listener'
        else:
            sp.mode='recorded'; sp.path_loop=False; sp.recorded_path,fam=build_path(name,r['st'],az0,d0,el0); prof=DESC[fam]
        e.add_track(tk)
        rows.append((len(rows)+1,name,g,r['src'],round(az0,1),round(d0,1),round(el0,1),fam,prof,len(sp.recorded_path) if sp.mode=='recorded' else 0,'EQ %s dB @60/250/1k/4k/12k'%list(eq),('compressor thr %d dB ratio %.1f:1'%(comp[0],comp[1])) if comp else 'no compressor',round(20*np.log10(tk.gain),1),round(shift/SR*1000,1)))
    sc=e.spatial_scene; sc.enabled=True; sc.listening_mode='headphones'
    sc.room_b=RoomSpec(shape='cuboid',L=44.0,W=30.0,H=16.0,surfaces=[SurfaceSpec('left','plaster'),SurfaceSpec('right','plaster'),SurfaceSpec('front','plaster'),SurfaceSpec('back','curtain'),SurfaceSpec('floor','wood_floor'),SurfaceSpec('ceiling','plaster')])
    for k,v in (('room_b_enabled',True),('wet',.24),('ref_distance_m',5.0),('distance_law_exp',.5),('air_absorption_mode','simple'),('er_order',2),('er_auto_lod',True),('limiter_enabled',True),('limiter_ceiling_dbtp',-1.0),('limiter_lookahead_ms',5.0),('doppler_enabled',False),('near_field_enabled',True),('ambisonic_order',3)): sc.params[k]=v
    e.master_fx_l.from_dict(MASTER); e.master_fx_r.from_dict(MASTER); e.loop_enabled=False; e.loop_start=0; e.loop_end=int(end_sample)
    e.master_gain=0.1; project_io.save_project(OUT,e)
    with open('/home/claude/arr/final72_track_list.csv','w',newline='') as f:
        w=csv.writer(f); w.writerow(['track #','instrument','section group','sound source','seat azimuth deg (- left / + right)','seat distance m','seat height deg','motion family','custom 3D path','keyframes','EQ','dynamics','mix gain dB','section timing offset ms']); w.writerows(rows)
    print('assembled %d tracks in %.0fs; size MB %.0f'%(len(e.tracks),time.time()-t0,os.path.getsize(OUT)/1e6))
