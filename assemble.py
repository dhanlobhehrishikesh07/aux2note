import sys, os, time, zlib, json, numpy as np
sys.path.insert(0,'/home/claude/p/aux2note/CODE'); sys.path.insert(0,'/home/claude/arr')
import warnings; warnings.filterwarnings('ignore')
import build208 as X, build as B
from synth import SR
import spatial_audio as sa
from spatial_scene import SpatialSceneV2, RoomSpec, SurfaceSpec
from tests.fake_stream import make_engine
from track import Track
import project_io, soundfile as _sf
TW=B.TW; BD=(96,192,240)
def jit(name,k=0): return ((zlib.crc32((name+str(k)).encode())%10000)/10000.0)
def lerp(a,b,u): return a+(b-a)*u
def has(n,*ks): return any(k in n for k in ks)
def seat(name):
    n=name.lower(); j=jit(name); j2=jit(name,1)
    # -------- (az, dist, el, spread) ; listener = conductor's podium, +Y toward the orchestra, az<0 left --------
    if has(n,'sitar','santoor','sarod','veena','rubab','tanpura','sarangi','harmonium','shehnai','tabla','dholak','dhol','mridangam','ghatam','manjira','tambura'):
        return (lerp(60,88,j),lerp(4.2,6.6,j2),lerp(0,8,j2),.2)
    if n=='lute' or has(n,'guitar','ukulele','mandolin','banjo','oud','bouzouki','charango','koto','pipa','shamisen','cimbalom','dulcimer','kalimba','cajon','djembe','congas','bongos'):
        return (-lerp(60,88,j),lerp(4.5,6.8,j2),lerp(0,8,j2),.2)
    if has(n,'violins ii'): return (lerp(-32,-12,j),lerp(4.6,5.6,j2),6,.4)
    if has(n,'violin','fiddle','erhu'): return (lerp(-54,-34,j),lerp(3.8,5.0,j2),6,.4)
    if has(n,'viola'): return (lerp(8,26,j),lerp(4.4,5.4,j2),6,.4)
    if has(n,'cello','gamba'): return (lerp(30,48,j),lerp(4.0,5.2,j2),6,.4)
    if has(n,'double bass','basses b','pizzicato basses','bass (aah)') and not has(n,'aah'): return (lerp(56,70,j),lerp(5.5,6.5,j2),6,.3)
    if has(n,'harp iii'): return (80,6.0,4,.2)
    if has(n,'harp ii'): return (70,6.3,4,.2)
    if has(n,'harp') and 'harpsichord' not in n: return (-74,5.5,4,.2)
    if has(n,'piano','harpsichord','celesta','clavinet','toy piano','electric piano','honky'): return (lerp(-10,10,j),lerp(3.0,3.8,j2),0,.1)
    if has(n,'saxophone'): return (lerp(34,44,j),7.4,10,.2)
    if has(n,'flute','piccolo','recorder','whistle','shakuhachi','ney','bansuri'): return (lerp(-22,-8,j),lerp(6.6,7.2,j2),10,.25)
    if has(n,'oboe','english horn','heckelphone','duduk'): return (lerp(-6,6,j),lerp(6.8,7.4,j2),10,.25)
    if has(n,'clarinet','basset'): return (lerp(8,18,j),lerp(6.8,7.4,j2),10,.25)
    if has(n,'bassoon'): return (lerp(20,30,j),lerp(6.8,7.4,j2),10,.25)
    if has(n,'harmonica','accordion','reed organ','pipe organ'): return (lerp(-30,30,j),lerp(5,7,j2),6,.2)
    if has(n,'horn','mellophone','wagner'): return (lerp(-34,-20,j),lerp(8.8,9.6,j2),14,.3)
    if has(n,'trumpet','cornet','flugel'): return (lerp(0,16,j),lerp(9.6,10.2,j2),16,.25)
    if has(n,'trombone'): return (lerp(22,34,j),lerp(9.4,10.0,j2),14,.3)
    if has(n,'tuba','sousaphone','euphonium'): return (lerp(40,48,j),lerp(9.6,10.4,j2),12,.3)
    if has(n,'timpani'): return (lerp(-10,-4,j),11.2,18,.2)
    if has(n,'bass drum','taiko','gong','tam-tam','tubular','piatti','cymbal'): return (lerp(12,22,j),11.4,20,.2)
    if has(n,'snare','floor tom'): return (lerp(-24,-16,j),10.6,14,.15)
    if has(n,'marimba','xylophone','vibraphone','glockenspiel','crotales','handbells','steel drum','hang drum','music box'): return (-lerp(48,40,j),lerp(8.0,9.0,j2),6,.2)
    if has(n,'triangle','tambourine','shaker','claves','castanets','cabasa','guiro','wood block','temple','sleigh','hi-hat','ride','mark tree','wind chimes'): return (lerp(26,44,j),lerp(9.0,10.0,j2),10,.15)
    if has(n,'sopranos','boys','boy soprano','children'): return (lerp(-40,-18,j),11.6,30,.4)
    if has(n,'altos','mezzo','female','solo alto'): return (lerp(-14,-2,j),11.8,30,.4)
    if has(n,'tenor','male','baritone','monks'): return (lerp(6,18,j),11.8,30,.4)
    if has(n,'basses (aah)','bass voice'): return (lerp(26,38,j),11.8,30,.4)
    if has(n,'choir','vocal','humming','solo soprano','aah'): return (lerp(-12,12,j),11.8,30,.4)
    if has(n,'synth','pad','theremin','ondes','glass harmonica','ocean','singing bowl'): return (lerp(-70,70,j),lerp(5.5,9.0,j2),lerp(45,70,j2),.5)
    return (lerp(-40,40,j),7.5,8,.25)
SPECIAL={'Ambient Pad (Shimmer)':('orbit_cw',1.2,8.0),'Ocean Drum':('orbit_ccw',1.0,7.5),'Wind Chimes':('spiral',2.0,7.0),
 'Synth Arpeggio':('figure8',4.0,6.0),'Glass Harmonica':('orbit_ccw',1.5,6.5),'Vocalise Choir':('orbit_cw',.6,9.0),'Theremin':('pendulum',3.0,6.0),
 'Singing Bowl':('orbit_cw',.8,5.5),'Mark Tree':('pendulum',2.0,8.0)}
def is_solo(name): return name.startswith('Solo ') or name=='Boy Soprano Solo'
def presence_curve(stem,grid):
    hop=int(.25*SR); n=len(stem)//hop; r=np.sqrt(np.add.reduceat(stem[:n*hop]**2,np.arange(0,n*hop,hop))/hop)
    thr=.05*max(float(r.max()),1e-9); act=(r>thr).astype(np.float32)
    act=np.convolve(act,np.ones(5)/5,mode='same')>.2    # bridge short rests (~1 s)
    p=np.zeros(len(grid),np.float32); a=np.interp(grid,(np.arange(n)+.5)*.25,act.astype(np.float32)); y=0.
    for i,v in enumerate(a):                      # attack ~1 s, release ~1.5 s (one-pole on 0.5 s grid)
        c=.5 if v>y else .28; y+=(v-y)*c; p[i]=y
    return p
def build_path(name,stem,az0,d0,el0):
    T=len(stem)/SR; grid=np.arange(0,T,.5); pres=presence_curve(stem,grid); pts=[]
    ph=jit(name,2)*6.283; ph2=jit(name,3)*6.283; Pa=9+8*jit(name,4); Pd=11+9*jit(name,5)
    solo=is_solo(name)
    for t,pr in zip(grid,pres):
        az=az0+1.0*np.sin(6.283*t/Pa+ph); d=d0+.12*np.sin(6.283*t/Pd+ph2); el=el0+.6*np.sin(6.283*t/(13+jit(name,6)*5)+ph)
        d+=1.5*(1-pr)                                        # arrives from a little further back as it enters
        for b in BD:                                         # the whole orchestra leans in before each new section, then relaxes
            tb=TW(b)
            if tb-3<=t<tb: d-=.5*(t-(tb-3))/3
            elif tb<=t<tb+2: d-=.5*(1-(t-tb)/2)
        if solo:                                             # soloists step forward to the front of the stage while they play
            w=pr*pr*(3-2*pr)
            az=lerp(az,az0*.2,w); d=lerp(d,3.3,w); el=lerp(el,2,w)
        d=float(np.clip(d,.5,11.9)); x,y,z=sa.spherical_to_cartesian(float(az),float(el),d)
        pts.append((float(t),float(x),float(y),float(z)))
    return pts
if __name__=='__main__':
    OUT=sys.argv[1]; SUB=sys.argv[2] if len(sys.argv)>2 else 'FLAC24'
    FMT,SUBT=('FLAC','PCM_24') if SUB=='FLAC24' else (('FLAC','PCM_16') if SUB=='FLAC16' else ('WAV','FLOAT'))
    _o=_sf.write; project_io.sf.write=lambda f,a,sr,format=None,subtype=None,**k:_o(f,a,sr,format=FMT,subtype=SUBT)
    total=B.total; ts=np.arange(total,dtype=np.float32)/SR; curve=np.ones(total,np.float32)
    for b in BD:
        tb=TW(b); curve+=.22*np.clip((ts-(tb-3))/3,0,1)*(ts<tb); curve+=.22*np.exp(-np.clip(ts-tb,0,None)/.7)*(ts>=tb)
    tb=[TW(b) for b in BD]; endt=total/SR
    base=np.interp(ts,[0,tb[0]-3,tb[0],tb[1]-3,tb[1],tb[2]-3,tb[2],endt],[.5,.5,.8,.8,1.0,1.0,1.2,1.2]).astype(np.float32)   # pp/p -> mp -> f -> ff
    curve*=base
    e=make_engine(SR,64); t0=time.time(); layout={}
    for name,fn,gain,pan,rv in X.ALL:
        st=np.load('/home/claude/arr/stems/'+name.replace('/','_').replace(' ','_')+'.npy')
        pk=float(np.abs(st).max()); b=(st*(.6/pk)*curve).astype(np.float32); nz=np.nonzero(b)[0]; a0,a1=int(nz[0]),int(nz[-1])+1
        az0,d0,el0,spr=seat(name)
        tk=Track(name,SR); tk.load_from_array(b[a0:a1].copy(),a0); tk.gain=gain*(d0/5.0)**.5   # offsets the mild distance law so loudness stays musical
        tk.pan=0.0; tk.effects.reverb.enabled=False                                          # the virtual hall provides the depth
        sp=tk.spatial; sp.enabled=True; sp.azimuth_deg=float(az0); sp.elevation_deg=float(el0); sp.distance=float(d0)
        sp.room_send=float(np.clip(.14+.03*d0,.15,.5)); sp.spread=float(spr)
        if name in SPECIAL:
            m,rpm,rad=SPECIAL[name]; sp.mode=m; sp.speed_rpm=rpm; sp.orbit_radius=rad; sp.phase_deg=jit(name)*360; sp.height_amp=.8; sp.height_freq_hz=.08
        else:
            sp.mode='recorded'; sp.path_loop=False; sp.recorded_path=build_path(name,st,az0,d0,el0)
        e.add_track(tk); layout[name]=(round(az0,1),round(d0,1),round(el0,1))
    sc=e.spatial_scene; sc.enabled=True; sc.listening_mode='headphones'
    sc.room_b=RoomSpec(shape='cuboid',L=44.0,W=30.0,H=16.0,surfaces=[SurfaceSpec('left','plaster'),SurfaceSpec('right','plaster'),SurfaceSpec('front','plaster'),
        SurfaceSpec('back','curtain'),SurfaceSpec('floor','wood_floor'),SurfaceSpec('ceiling','plaster')])
    for k,v in (('room_b_enabled',True),('wet',.30),('ref_distance_m',5.0),('distance_law_exp',.5),('air_absorption_mode','simple')): sc.params[k]=v
    e.master_gain=0.1
    project_io.save_project(OUT,e)
    json.dump(layout,open('/home/claude/arr/seating.json','w'),indent=1)
    print('assembled %d tracks in %.0fs; size MB %.0f'%(len(e.tracks),time.time()-t0,os.path.getsize(OUT)/1e6))
