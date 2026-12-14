import sys,time,copy; sys.path.insert(0,'/home/claude/p/aux2note/CODE')
import numpy as np, project_io, warnings; warnings.filterwarnings('ignore')
from spatial_scene import SpatialSceneV2
SR=48000
def render_slice(path,a,b,mg=0.1):
    tracks,tr=project_io.load_project(path,SR)
    sc=SpatialSceneV2(); sc.from_dict(tr['spatial_scene'])
    from effects import EffectsChain
    mfx=EffectsChain(SR)
    if tr.get('master_fx'): mfx.from_dict(tr['master_fx'])
    A=int(a*SR); Bn=int(b*SR); keep=[]
    for t in tracks:
        buf=t.buffer; o=t.offset; e=o+len(buf)
        if e<=A or o>=Bn: continue
        s0=max(A,o); s1=min(Bn,e); nb=buf[s0-o:s1-o].copy(); t.buffer=nb; t.offset=s0-A
        sp=t.spatial
        if sp.mode=='recorded' and sp.recorded_path:
            pts=[(max(0.0,p[0]-a),p[1],p[2],p[3]) for p in sp.recorded_path if p[0]>=a-1.0]
            if not pts or pts[0][0]>0:
                # hold the position at the slice start
                pts=[(0.0,)+tuple(sp._eval_recorded(a))]+pts
            sp.recorded_path=pts
        elif sp.mode.startswith('orbit') or sp.mode in ('figure8','pendulum','spiral'):
            sp.phase_deg=float(sp.phase_deg)+float(sp.speed_rpm)*6.0*a*(1 if sp.mode!='orbit_ccw' else -1)
        keep.append(t)
    t0=time.time()
    st=project_io.render_mix(keep,SR,master_gain=mg,master_fx=mfx,extra_tail_sec=2.5,spatial_scene=sc,listening_mode='headphones')
    print('slice %.0f-%.0fs: %d tracks, %.0fs, peak %.3f'%(a,b,len(keep),time.time()-t0,float(np.abs(st).max())),flush=True)
    return st
if __name__=='__main__':
    path,a,b,out=sys.argv[1],float(sys.argv[2]),float(sys.argv[3]),sys.argv[4]
    np.save(out,render_slice(path,a,b))
