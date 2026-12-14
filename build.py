import sys, numpy as np, math, time
sys.path.insert(0,'/home/claude/arr'); sys.path.insert(0,'/home/claude/p/aux2note/CODE')
from analysis import R,L,END,BLOCKS,chord_at,NBLK
import synth as S
from synth import SR,mtof
from tests.fake_stream import make_engine
from track import Track
import project_io

SPB=.25
SCALE={7,9,10,0,2,3,5}
def sec(b): return 0 if b<96 else 1 if b<192 else 2 if b<240 else 3   # A,B,C,D = verse1, verse2, verse3a, verse3b
# make the final chord G minor if the melody ends on G
last=max(R,key=lambda n:n[1])
if last[2]%12==7: BLOCKS[-1]=(BLOCKS[-1][0],BLOCKS[-1][1],dict(root=7,q='m',pcs=[7,10,2],name='Gm'))

# ---------- melody (legato) ----------
MEL=[]
for i,(s,e,p,v) in enumerate(R):
    d=e-s
    if i+1<len(R) and 0<R[i+1][0]-e<=.12: d=R[i+1][0]-s+.06
    MEL.append((s,d,p,.8))
def step_up(p):
    q=p+1
    while q%12 not in SCALE: q+=1
    return q
def harm_below(p,ch):
    c=[q for q in range(p-9,p-2) if q%12 in ch['pcs']]; return max(c) if c else p-4
def harm_above(p,ch):
    c=[q for q in range(p+3,p+10) if q%12 in ch['pcs']]; return min(c) if c else p+4
def pitch_in(pc,lo,hi):
    for q in range(lo,hi+1):
        if q%12==pc: return q
def pitches(pcs,lo,hi): return [q for q in range(lo,hi+1) if q%12 in pcs]
def smooth(f,up=6,down=3):
    # orchestral entries/exits: crescendo into an entry (up beats), decay out after an exit (down beats)
    def g(b):
        v=f(b)
        for t in range(1,up+1): v=max(v,f(b+t)*(1-t/(up+1)))
        for t in range(1,down+1): v=max(v,f(b-t)*(1-t/(down+1)))
        return v
    return g
_LC={}
def lv(levels,b):
    if callable(levels): return levels(b)
    k=id(levels)
    if k not in _LC: _LC[k]=smooth(lambda x,L=levels:L[sec(x)])
    return _LC[k](b)
RIT=12
def TW(b):
    # beats -> seconds, with a ritardando over the last RIT beats
    r0=END-RIT
    if b<=r0: return b*SPB
    x=b-r0
    return r0*SPB+SPB*(x+0.5*x*x/RIT)

def melody_part(shift,levels,mode='plain',ornament=False,slide=0.,doubles=False):
    ev=[]; prev=None
    for s,d,p,v in MEL:
        l=lv(levels,s); pp=prev; prev=(s,d,p)
        if l<=0: continue
        auto=0.
        if pp is not None and s-(pp[0]+pp[1])<=.1: auto=max(-1.,min(1.,(p-pp[2])*.5))   # smooth portamento between connected notes
        if not slide and auto: slide_=auto
        else: slide_=slide
        ch=chord_at(s); q=p
        if mode=='below': q=harm_below(p,ch)
        elif mode=='above': q=harm_above(p,ch)
        q+=shift
        if ornament and d>=1.9:
            ev+= [(s,d-.5,q,v*l,{}),(s+d-.5,.25,step_up(q-shift)+shift,v*l*.8,{}),(s+d-.25,.25,q,v*l,{})]
        else: ev.append((s,d,q,v*l,{'slide':slide_} if slide_ else {}))
    return ev
def block_part(levels,fn):
    ev=[]
    for s,e,ch in BLOCKS:
        l=lv(levels,s)
        if l>0: ev+=fn(s,e,ch,l)
    return ev
def bar_part(levels,fn):
    ev=[]; b=0
    while b*3<END:
        s=b*3; l=lv(levels,s)
        if l>0: ev+=fn(s,b,chord_at(s),l)
        b+=1
    return ev

# ---------- parts ----------
P={}
# piano: original notes, both hands
P['Piano']=[(a,b-a,p,.8*[1,.85,.8,.9][sec(a)],{}) for a,b,p,v in R+L]
# strings
P['Violins I']=[(s,d,p+(12 if s>=192 else 0),v,k) for s,d,p,v,k in melody_part(0,[0,.75,.95,1.0])]
P['Violins II']=melody_part(0,[0,.5,.75,.85],'below')
P['Violas']=block_part([.35,.55,.75,.85],lambda s,e,ch,l:[(s,e-s+.15,q,.7*l,{}) for q in [pitch_in(ch['pcs'][1 if (s//6)%2 else 2],58,69)]])
def cello(s,e,ch,l): return [(s,e-s+.1,pitch_in(ch['root'],38,49),.8*l,{})]
P['Cellos']=block_part([.5,0,0,0],cello)+melody_part(-12,[0,.7,.9,1.0])
def bass(s,b,ch,l):
    ev=[(s,2.6,pitch_in(ch['root'],28,39),.9*l,{})]
    if sec(s)>=2: ev.append((s+2,.8,pitch_in(ch['pcs'][2],33,44),.6*l,{}))
    return ev
P['Double Basses']=bar_part([.55,.65,.8,.9],bass)
# woodwinds
P['Flute']=[(s,d,p+12,v,k) for s,d,p,v,k in melody_part(0,[.8,0,.85,1.0],ornament=True)]
P['Oboe']=melody_part(0,[0,.65,.55,0],'above')
# clarinet: echo/answer phrases in the melody gaps + gentle thirds
gaps=[(R[i][1],R[i+1][0]) for i in range(len(R)-1) if R[i+1][0]-R[i][1]>=1.5]
cl=[]
for a,b in gaps:
    ch=chord_at(a+.5); ps=sorted(pitches(ch['pcs'],60,76))
    seq=[ps[1],ps[2],ps[3] if len(ps)>3 else ps[2]]
    for k,q in enumerate(seq[:int(b-a)]): cl.append((a+.05+k,.95,q,.7,{}))
P['Clarinet']=cl
def cl_thirds(s,e,ch,l):
    q=pitch_in(ch['pcs'][2],62,73); return [(s,e-s+.1,q,.45*l,{})]
P['Clarinet']+=block_part([0,.7,.7,.8],cl_thirds)
def bsn(s,b,ch,l):
    q=pitch_in(ch['pcs'][2 if b%2 else 1],46,58)
    return [(s+1,.5,q,.8*l,{}),(s+2,.5,q,.7*l,{})]
P['Bassoon']=bar_part([0,.6,.7,.8],bsn)
P['Bansuri']=melody_part(12,[0,.7,0,0],slide=1.0)+melody_part(0,[0,0,0,.6],slide=1.0)
# brass
def horn(s,e,ch,l): return [(s,e-s+.2,pitch_in(ch['root'],50,61),.7*l,{}),(s,e-s+.2,pitch_in(ch['pcs'][2],54,65),.6*l,{})]
P['French Horn']=block_part([0,.45,.8,1.0],horn)
P['Trumpet']=melody_part(0,[0,0,0,.85])
def tbn(s,e,ch,l): return [(s,e-s+.1,pitch_in(ch['root'],40,51),.7*l,{}),(s,e-s+.1,pitch_in(ch['pcs'][2],45,56),.55*l,{})]
P['Trombone']=block_part([0,0,.7,.9],tbn)
# percussion
def timp_f(s,b,ch,l):
    if b%2: return []
    return [(s,1.5,pitch_in(ch['root'],36,47),.8*l,{})]
P['Timpani']=bar_part([0,0,.6,.85],timp_f)+[(96-3,1.5,43,.5,{}),(192-3,1.5,43,.7,{}),(240-3,1.5,43,.8,{})]
tail=END-3
P['Timpani']+=[(tail+k*.25,.5,43,.35+.08*k,{}) for k in range(12)]
def tabla_f(s,b,ch,l):
    ev=[(s,0,'dha',1.0*l,{}),(s+1,0,'tin',.6*l,{}),(s+2,0,'na',.7*l,{}),(s+2.5,0,'ge',.5*l,{})]
    if b%4==3: ev+=[(s+1.5,0,'na',.5*l,{}),(s+2.25,0,'na',.5*l,{}),(s+2.75,0,'ge',.6*l,{})]
    return ev
P['Tabla']=bar_part([0,.6,.8,.9],tabla_f)
# keys / plucked
cel=[]
for s,d,p,v in MEL:
    l=lv([0,.4,.55,.65],s)
    if l>0 and d>=1.9: cel.append((s,d,p+24,v*l,{}))
P['Celesta']=cel
def harp(s,b,ch,l):
    ps=pitches(ch['pcs'],48,81); pat=[0,1,2,3,2,1] if sec(s)<3 else [0,1,2,3,4,3]
    return [(s+k*.5,2.0,ps[pat[k]+(2 if sec(s)==0 else 0)],.7*l,{}) for k in range(6)]
P['Harp']=bar_part([.5,.6,.7,.8],harp)
sitar=[]
for s,d,p,v in MEL:
    l=lv([.8,0,.7,.5],s)
    if l<=0: continue
    sitar.append((s,min(d,1.0),p,v*l,{'slide':.6}))
    for k in range(1,int(d)): sitar.append((s+k,.9,p,v*l*.55,{}))
P['Sitar']=sitar
def guitar(s,b,ch,l):
    ev=[(s,1.5,pitch_in(ch['root'],40,51),.8*l,{})]
    tri=sorted(pitches(ch['pcs'],55,67))[:3]
    for beat in (1,2):
        for i,q in enumerate(tri): ev.append((s+beat+i*.04,1.2,q,.55*l,{}))
    return ev
P['Acoustic Guitar']=bar_part([.4,.6,.7,.7],guitar)
# choir: pad chords, plus the melody on "aah" in the final lift
def chpad(s,e,ch,l): return [(s,e-s+.3,q,.55*l,{}) for q in [pitch_in(ch['root'],55,66),pitch_in(ch['pcs'][1],58,70),pitch_in(ch['pcs'][2],62,74)]]
P['Choir (Aah)']=block_part([0,.3,.6,.8],chpad)+[(s,d,p,v,k) for s,d,p,v,k in melody_part(0,[0,0,0,.9])]

# ---------- instrument definitions: renderer, track gain, pan, reverb ----------
H_VIOLIN=[1,.8,.6,.5,.4,.3,.22,.15,.1,.06]
INS=[ # name, renderer(freq,dur,vel,kw), gain, pan, reverb mix
('Piano',lambda f,d,v,k:S.piano(f,d,v),1.0,0.0,.18),
('Flute',lambda f,d,v,k:S.sustained(f,d,v,[1,.35,.12,.05,.02],atk=.06,rel=.15,vib=(5,.006,.25),noise=.05),1.0,-.2,.3),
('Oboe',lambda f,d,v,k:S.sustained(f,d,v,[1,.9,.8,.6,.4,.3,.2,.12],atk=.05,rel=.15,vib=(5.5,.005,.2)),.9,-.1,.28),
('Clarinet',lambda f,d,v,k:S.sustained(f,d,v,[1,0,.5,0,.3,0,.2,0,.1],atk=.05,rel=.15,vib=(5,.003,.3)),.9,.2,.28),
('Bassoon',lambda f,d,v,k:S.sustained(f,d,v,[1,.8,.6,.4,.3,.2,.1],atk=.03,rel=.1,vib=(4.5,.002,.3)),.9,.4,.25),
('Bansuri',lambda f,d,v,k:S.sustained(f,d,v,[1,.5,.2,.1,.05],atk=.07,rel=.2,vib=(5,.007,.2),noise=.08,slide=k.get('slide',0)),.9,.3,.35),
('French Horn',lambda f,d,v,k:S.sustained(f,d,v,[1,.6,.4,.3,.2,.1,.05],atk=.15,rel=.3,vib=(4.5,.002,.4),swell=(.35,.6)),.9,.45,.3),
('Trumpet',lambda f,d,v,k:S.sustained(f,d,v,[1,.9,.8,.7,.6,.5,.4,.3,.2,.12],atk=.06,rel=.12,vib=(5,.003,.4),swell=(.3,.2)),.8,.25,.3),
('Trombone',lambda f,d,v,k:S.sustained(f,d,v,[1,.8,.7,.55,.4,.3,.2,.1],atk=.12,rel=.25,vib=(4.5,.002,.5),swell=(.4,.5)),.85,.35,.3),
('Timpani',lambda f,d,v,k:S.timp(f,v),1.0,.1,.25),
('Tabla',None,1.0,-.1,.15),
('Celesta',lambda f,d,v,k:S.plucked(f,d,v,[1,.35,.15,.07],1.2,.35,ratios=[1,2.76,5.4,8.9],rel=.5,click=.02),.7,.2,.3),
('Harp',lambda f,d,v,k:S.plucked(f,d,v,[1,.5,.25,.12,.06],1.4,.6,rel=.3,click=.03),.9,-.7,.3),
('Sitar',lambda f,d,v,k:S.plucked(f,d,v,[1,.9,.8,.7,.6,.5,.45,.4,.3,.25,.2,.15],1.8,.18,rel=.3,buzz=3.0,slide=k.get('slide',0),click=.05),.8,-.25,.25),
('Acoustic Guitar',lambda f,d,v,k:S.plucked(f,d,v,[1,.7,.5,.35,.25,.18,.12,.08],2.2,.9,rel=.25,click=.06),.85,-.4,.22),
('Choir (Aah)',lambda f,d,v,k:S.choir(f,d,v),.9,0.0,.4),
('Violins I',lambda f,d,v,k:S.sustained(f,d,v,H_VIOLIN,atk=.07,rel=.2,vib=(5.5,.004,.25),swell=(.5,.4),noise=.01),1.0,-.55,.3),
('Violins II',lambda f,d,v,k:S.sustained(f,d,v,H_VIOLIN,atk=.08,rel=.2,vib=(5.3,.004,.3),swell=(.5,.4),noise=.01),.9,-.3,.3),
('Violas',lambda f,d,v,k:S.sustained(f,d,v,H_VIOLIN[:8],atk=.1,rel=.25,vib=(5,.004,.3),swell=(.45,.5)),.9,.15,.3),
('Cellos',lambda f,d,v,k:S.sustained(f,d,v,[1,.8,.6,.45,.3,.2,.12,.07],atk=.1,rel=.25,vib=(4.8,.004,.3),swell=(.45,.5)),1.0,.35,.3),
('Double Basses',lambda f,d,v,k:S.sustained(f,d,v,[1,.7,.4,.25,.12],atk=.1,rel=.25,vib=(4.5,.002,.4)),.95,.5,.25),
]
assert len(INS)==21 and set(P)|{'Tabla'}==set(n for n,*_ in INS), (set(P)^set(n for n,*_ in INS))

total=int((END*SPB+8)*SR)
def render(name,fn):
    buf=np.zeros(total,np.float32)
    if name=='Tabla':
        for s,_,kind,v,_k in P['Tabla']:
            if kind=='dha':
                b1,d1=S.bayan(v),S.dayan(v); w=b1.copy(); w[:len(d1)]+=d1[:len(w)]
            elif kind=='ge': w=S.bayan(v,bend=.5)
            elif kind=='tin': w=S.dayan(v,freq=196*1.0,decay=20)
            else: w=S.dayan(v,freq=196,decay=14)
            a=int(TW(s)*SR); w=w[:total-a]; buf[a:a+len(w)]+=w
        return buf
    for s,d,p,v,k in sorted(P[name],key=lambda e:e[0]):
        S.CTX['slide']=k.get('slide',0.)
        w=fn(mtof(p),max(TW(s+d)-TW(s),.06),float(v),k)
        S.CTX['slide']=0.
        a=int(TW(s)*SR); w=w[:total-a]; buf[a:a+len(w)]+=w
    return buf

if __name__=='__main__':
    OUT=sys.argv[1] if len(sys.argv)>1 else '/mnt/user-data/outputs/Janam_Janam_Dilwale_Orchestra_21.llproj'
    import soundfile as _sf
    _orig=_sf.write
    project_io.sf.write=lambda f,a,sr,format=None,subtype=None,**k:_orig(f,a,sr,format=format,subtype='PCM_16')
    e=make_engine(SR,64); bufs={}
    for name,fn,gain,pan,rv in INS:
        t0=time.time(); b=render(name,fn); bufs[name]=b
        print(f'{name:16s} notes={len(P[name]):4d} peak={np.abs(b).max():.2f} {time.time()-t0:.1f}s',flush=True)
    # level: each track to peak .6 then role gain; master gain so mix peak ~.8
    mix=np.zeros(total,np.float32)
    for name,fn,gain,pan,rv in INS:
        b=bufs[name]; b=b*(.6/max(np.abs(b).max(),1e-6))
        nz=np.nonzero(b)[0]; a0,a1=int(nz[0]),int(nz[-1])+1
        tk=Track(name,SR); tk.load_from_array(b[a0:a1].copy(),a0); tk.gain=gain; tk.pan=pan
        tk.effects.reverb.enabled=True; tk.effects.reverb.room_size=.75; tk.effects.reverb.damping=.4; tk.effects.reverb.mix=rv
        e.add_track(tk); mix[:]=mix+b*gain
    pk=float(np.abs(mix).max()); rms=float(np.sqrt(np.mean(mix**2)))
    print('sum peak',pk,'rms',rms)
    e.master_gain=0.22
    np.save('/home/claude/arr/_mastergain.npy',np.array([e.master_gain]))
    project_io.save_project(OUT,e)
    print('saved',OUT,'master_gain',e.master_gain)
