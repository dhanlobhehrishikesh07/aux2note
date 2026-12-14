import sys,time; sys.path.insert(0,'/home/claude/p2/aux2note/CODE')
import numpy as np, project_io, warnings; warnings.filterwarnings('ignore')
from spatial_scene import SpatialSceneV2
import spatial_export as se
SR=48000
def prep(path,a,b):
    tracks,tr=project_io.load_project(path,SR); sc=SpatialSceneV2(); sc.from_dict(tr['spatial_scene']); A=int(a*SR); Bn=int(b*SR); keep=[]
    for t in tracks:
        buf=t.buffer; o=t.offset; e=o+len(buf)
        if e<=A or o>=Bn: continue
        s0=max(A,o); s1=min(Bn,e); t.buffer=buf[s0-o:s1-o].copy(); t.offset=s0-A; sp=t.spatial
        if sp.mode=='recorded' and sp.recorded_path:
            pts=[(max(0.0,p[0]-a),p[1],p[2],p[3]) for p in sp.recorded_path if p[0]>=a-1.0]
            if not pts or pts[0][0]>0: pts=[(0.0,)+tuple(sp._eval_recorded(a))]+pts
            sp.recorded_path=pts
        elif sp.mode.startswith('orbit') or sp.mode in ('figure8','pendulum','spiral'):
            sp.phase_deg=float(sp.phase_deg)+float(sp.speed_rpm)*6.0*a*(1 if sp.mode!='orbit_ccw' else -1)
        keep.append(t)
    return keep,sc,tr
def run(kind,path,a,b,mg):
    keep,sc,tr=prep(path,a,b); t0=time.time()
    if kind=='714': arr=se.render_surround_bed(keep,SR,scene=sc,layout_name='7.1.4',master_gain=mg,extra_tail_sec=2.5)
    elif kind=='51': arr=se.render_surround_bed(keep,SR,scene=sc,layout_name='5.1',master_gain=mg,extra_tail_sec=2.5)
    elif kind=='foa': arr=se.render_ambix_foa(keep,SR,scene=sc,master_gain=mg,extra_tail_sec=2.5)
    print(kind,'slice %.0f-%.0fs: %d tracks, shape %s, %.0fs, peak %.3f'%(a,b,len(keep),arr.shape,time.time()-t0,float(np.abs(arr).max())),flush=True); return arr
if __name__=='__main__':
    kind,path,a,b,mg,out=sys.argv[1],sys.argv[2],float(sys.argv[3]),float(sys.argv[4]),float(sys.argv[5]),sys.argv[6]
    np.save(out,run(kind,path,a,b,mg))
